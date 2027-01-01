#!/usr/bin/env python3
"""Read the machine-readable results of the test tools UAG supports, and judge them.

Test results, each the runner's own format:

  pytest-junit   pytest --junitxml
  mocha-json     mocha --reporter json
  vstest-trx     dotnet test --logger trx

Reports written by test_integrity.py around a tool's own output:

  mutation       Stryker.NET, StrykerJS (mutation-testing-report-schema) or Mutmut
  properties     what Hypothesis executed, from its observability callback

and by live_validation.py, judged in live_results.py: browser, containers, api. The report of
enforce.py, enforcement, is judged in enforcement_results.py, that of supply_chain.py, supply_chain, in
supply_chain_results.py, and that of ai_evaluation.py, ai_evaluation, in ai_evaluation_results.py.

Nothing else is supported. An unknown format or a file that is not in the named format raises
Unsupported; it is never read as "no failures". unittest's text output stays in check_completion.py.

A mutant counts as detected only when a test failed because of it ("killed"). Timeouts, mutants
the tool ignored, mutants that do not compile and results without a conclusion are counted
separately and never as detection. A project may record a review of a surviving mutant as
equivalent, or of a timeout, in uag-profile.json; the counts still show it as what it is.

Limits: this reads what a tool reported. It cannot tell a genuine report from a forged one, and a
review saying that a mutant is equivalent is a person's or agent's judgement that nothing checks.
"""
import importlib
import json
import xml.etree.ElementTree as ET
from collections import Counter

TEST_FORMATS = ("pytest-junit", "mocha-json", "vstest-trx")
REPORT_FORMATS = ("mutation", "properties", "browser", "containers", "api", "enforcement", "supply_chain", "ai_evaluation")
# Checks that have a section of their own in the profile, and the module that reads and judges it.
PROFILE_CHECKS = {"enforcement": "enforcement_results", "supply_chain": "supply_chain_results", "ai_evaluation": "ai_evaluation_results"}
MUTATION_SCHEMA, PROPERTY_SCHEMA = "uag-mutation-report/1", "uag-property-report/1"
PASS, FAIL, INCONCLUSIVE, BLOCKED, NOT_APPLICABLE = "PASS", "FAIL", "INCONCLUSIVE", "BLOCKED", "NOT_APPLICABLE"
EXIT_CODES = {PASS: 0, FAIL: 1, BLOCKED: 2, INCONCLUSIVE: 3, NOT_APPLICABLE: 4}


class Unsupported(ValueError):
    """Not a result file in the named format."""


# Test results. Each reader returns what check_completion.parse_unittest returns, plus
# "contradictions": places where the file disagrees with itself.

def _tests(outcomes, declared, contradictions):
    """outcomes is a list of (test id, ok | FAIL | ERROR | skipped | expected failure | unexpected success)."""
    seen = Counter(result for _, result in outcomes)
    counts = {"ran": len(outcomes), "failures": seen["FAIL"], "errors": seen["ERROR"], "skipped": seen["skipped"],
              "expected_failures": seen["expected failure"], "unexpected_successes": seen["unexpected success"]}
    contradictions += [f"the summary says {name}={value}, the listed tests give {counts[name]}"
                       for name, value in declared.items() if counts[name] != value]
    repeated = sorted(name for name, n in Counter(name for name, _ in outcomes).items() if n > 1)
    if repeated:
        contradictions.append(f"several tests share a name: {', '.join(repeated)}")
    # A test that is skipped or expected to fail shows nothing, so without one that passed there is no result.
    verdict = "FAILED" if counts["failures"] or counts["errors"] or counts["unexpected_successes"] else "OK" if seen["ok"] else "NO TESTS RAN"
    return {"verdict": verdict, "counts": counts, "outcomes": dict(outcomes), "contradictions": contradictions}


def _xml(text):
    if "<!DOCTYPE" in text or "<!ENTITY" in text:
        raise Unsupported("the XML declares a document type, which no supported tool writes")
    try:
        return ET.fromstring(text.lstrip("\ufeff").encode("utf-8"))
    except ET.ParseError as exc:
        raise Unsupported(f"not XML: {exc}") from exc


def read_pytest_junit(text):
    root = _xml(text)
    suites = root.findall("testsuite")
    if root.tag != "testsuites" or not suites or any(s.get("name") != "pytest" for s in suites):
        raise Unsupported("not a JUnit file written by pytest")
    outcomes, declared = [], Counter()
    for suite in suites:
        for name, attribute in (("ran", "tests"), ("failures", "failures"), ("errors", "errors")):
            declared[name] += int(suite.get(attribute, -1))
        declared["skipped"] += int(suite.get("skipped", -1))
        for case in suite.iter("testcase"):
            parts = {child.tag: child for child in case}
            if "error" in parts:
                result = "ERROR"
            elif "failure" in parts:
                # with strict pytest's own text, otherwise that of isolated_runner.py
                result = "unexpected success" if str(parts["failure"].get("message")).startswith("[XPASS") else "FAIL"
            elif "skipped" in parts:
                result = "expected failure" if parts["skipped"].get("type") == "pytest.xfail" else "skipped"
            else:
                result = "ok"
            outcomes.append((f"{case.get('classname')}::{case.get('name')}", result))
    # pytest counts an expected failure as skipped, and an unexpected pass as a failure
    declared["failures"] -= sum(result == "unexpected success" for _, result in outcomes)
    declared["skipped"] -= sum(result == "expected failure" for _, result in outcomes)
    return _tests(outcomes, declared, [])


def read_mocha_json(text):
    try:
        report = json.loads(text)
        stats = report["stats"]
        groups = {name: [t["fullTitle"] for t in report[name]] for name in ("tests", "passes", "failures", "pending")}
        declared = {"ran": stats["tests"], "failures": stats["failures"], "skipped": stats["pending"]}
    except (ValueError, KeyError, TypeError) as exc:
        raise Unsupported(f"not a Mocha JSON report ({type(exc).__name__})") from exc
    passed, failed, pending = (set(groups[name]) for name in ("passes", "failures", "pending"))
    outcomes, contradictions = [], []
    for title in groups["tests"]:
        states = [result for result, names in (("ok", passed), ("FAIL", failed), ("skipped", pending)) if title in names]
        if len(states) != 1:
            contradictions.append(f"{title!r} is listed under {states or 'no result'}")
        outcomes.append((title, "ERROR" if len(states) != 1 else states[0]))
    hooks = sorted(failed - set(groups["tests"]))  # a failing hook is a failure without a test
    outcomes += [(title, "FAIL") for title in hooks]
    declared["ran"] += len(hooks)
    return _tests(outcomes, declared, contradictions)


TRX = "{http://microsoft.com/schemas/VisualStudio/TeamTest/2010}"
TRX_OUTCOMES = {"Passed": "ok", "Failed": "FAIL", "NotExecuted": "skipped"}


def read_vstest_trx(text):
    root = _xml(text)
    summary = root.find(f"{TRX}ResultSummary")
    counters = summary.find(f"{TRX}Counters") if summary is not None else None
    if root.tag != f"{TRX}TestRun" or counters is None:
        raise Unsupported("not a TRX file with a result summary")
    outcomes = [(r.get("testName"), TRX_OUTCOMES.get(r.get("outcome"), "ERROR"))
                for r in root.iter(f"{TRX}UnitTestResult")]
    # vstest leaves notExecuted at 0 for skipped tests; total minus executed is what it skipped
    total, executed = int(counters.get("total")), int(counters.get("executed"))
    contradictions = []
    if summary.get("outcome") not in ("Completed", "Failed"):
        contradictions.append(f"the run ended as {summary.get('outcome')}")
    return _tests(outcomes, {"ran": total, "failures": int(counters.get("failed")), "skipped": total - executed},
                  contradictions)


def read_tests(form, text):
    readers = {"pytest-junit": read_pytest_junit, "mocha-json": read_mocha_json, "vstest-trx": read_vstest_trx}
    if form not in readers:
        raise Unsupported(f"{form!r} is not one of {', '.join(TEST_FORMATS)}")
    try:
        return readers[form](text)
    except (TypeError, ValueError) as exc:
        raise exc if isinstance(exc, Unsupported) else Unsupported(f"{form}: a count is missing or not a number") from exc


# Mutation results

DETECTED, OPEN = "killed", ("survived", "no_coverage")
STATES = ("killed", "survived", "no_coverage", "timeout", "inconclusive", "ignored", "invalid")
STRYKER_STATES = {"Killed": "killed", "Survived": "survived", "NoCoverage": "no_coverage", "Timeout": "timeout",
                  "CompileError": "invalid", "RuntimeError": "inconclusive", "Pending": "inconclusive",
                  "Ignored": "ignored"}
# Exit codes of Mutmut 3.10 (src/mutmut/stats.py). Mutmut counts 3, an internal error of pytest, as
# killed; no test assertion failed there, so it is inconclusive here. Any other code is inconclusive.
MUTMUT_STATES = {1: "killed", 0: "survived", 5: "no_coverage", 33: "no_coverage", 34: "ignored", 37: "invalid",
                 36: "timeout", 24: "timeout", -24: "timeout", 152: "timeout", 255: "timeout"}
# Stryker.NET drops a mutant whose statements are already covered by smaller mutants. Nobody chose that.
TOOL_OWN_FILTERS = ("Removed by block already covered filter",)


def _slice(source, start, end):
    """The text at a location of the Stryker schema: lines and columns from 1, the end excluded."""
    lines = source.split("\n")[start["line"] - 1:end["line"]]
    lines[-1] = lines[-1][:end["column"] - 1]
    lines[0] = lines[0][start["column"] - 1:]
    return "\n".join(lines)


def _stryker_mutants(raw):
    for name, entry in raw["files"].items():
        for mutant in entry["mutants"]:
            where = mutant["location"]
            yield {"file": name, "line": where["start"]["line"], "mutator": mutant["mutatorName"],
                   "original": _slice(entry["source"], where["start"], where["end"]),
                   "replacement": mutant.get("replacement", ""),
                   "state": STRYKER_STATES.get(mutant["status"], "inconclusive"),
                   "detail": mutant.get("statusReason") if mutant["status"] == "Ignored" else None}


def _mutmut_mutants(raw):
    for name, meta in raw["files"].items():
        for key, code in meta["exit_code_by_key"].items():
            change = raw["changes"].get(key, {})
            yield {"file": name, "line": meta["source_span_by_key"][key][0], "mutator": key,
                   "original": change.get("original", ""), "replacement": change.get("replacement", ""),
                   "state": MUTMUT_STATES.get(code, "inconclusive"), "detail": f"exit code {code}"}


def _mutmut_contradictions(raw):
    """Mutmut exports its own totals; they must agree with the per-mutant exit codes."""
    codes = Counter(code for meta in raw["files"].values() for code in meta["exit_code_by_key"].values())
    stats = raw["stats"]
    expected = {"killed": codes[1] + codes[3], "survived": codes[0], "total": sum(codes.values()),
                "no_tests": codes[5] + codes[33], "timeout": sum(codes[c] for c in (36, 24, -24, 152, 255))}
    return [f"Mutmut's totals say {name}={stats.get(name)}, its per-mutant results give {value}"
            for name, value in expected.items() if stats.get(name) != value]


def read_mutants(report):
    """(mutants, contradictions) from the tool's own output inside a mutation report."""
    try:
        if report["schema"] != MUTATION_SCHEMA:
            raise Unsupported("not a UAG mutation report")
        raw = report["tool_report"]
        if report["tool"] in ("stryker-net", "stryker-js"):
            return list(_stryker_mutants(raw)), []
        if report["tool"] == "mutmut":
            return list(_mutmut_mutants(raw)), _mutmut_contradictions(raw)
    except (KeyError, TypeError, IndexError, AttributeError) as exc:
        raise Unsupported(f"the mutation report is incomplete ({type(exc).__name__}: {exc})") from exc
    raise Unsupported(f"no reader for the mutation tool {report['tool']!r}")


def _where(mutant):
    return f"{mutant['file']}:{mutant['line']} {mutant['original']!r} -> {mutant['replacement']!r}"


def _reviews(mutants, reviewed):
    """({index of mutant: review}, problems). A review names exactly one mutant, in the state it claims."""
    applies, problems = {}, []
    for entry in reviewed:
        about = f"{entry.get('file')} {entry.get('original')!r} -> {entry.get('replacement')!r}"
        found = [i for i, m in enumerate(mutants) if all(m[k] == entry.get(k) for k in ("file", "original", "replacement"))
                 and entry.get("line", m["line"]) == m["line"]]
        wanted = {"equivalent": ("survived",), "timeout": ("timeout",), "ignored": ("ignored",)}.get(entry.get("as"))
        if wanted is None or not str(entry.get("reason") or "").strip():
            problems.append(("E_REVIEW", f"{about}: needs a reason, and 'as' equivalent, timeout or ignored"))
        elif len(found) != 1:
            problems.append(("E_REVIEW", f"{about}: matches {len(found)} mutants, not one"))
        elif mutants[found[0]]["state"] not in wanted:
            problems.append(("E_REVIEW", f"{about}: reviewed as {entry['as']}, but it was {mutants[found[0]]['state']}"))
        else:
            applies[found[0]] = entry
    return applies, problems


def judge_mutation(report, policy):
    """(verdict, [(code, detail)], counts) for a mutation report under a project's policy.

    policy: {"files": [must be mutated], "min_mutants": n, "reviewed": [{file, original, replacement,
    as, reason[, line]}]}. PASS needs every mutant that could be tested to be killed or reviewed."""
    if report.get("blocked"):
        return BLOCKED, [("E_TOOL_UNAVAILABLE", str(report["blocked"]))], {}
    mutants, contradictions = read_mutants(report)
    reviews, problems = _reviews(mutants, policy.get("reviewed", []))
    problems += [("E_CONTRADICTION", text) for text in contradictions]
    counts = {state: sum(m["state"] == state for m in mutants) for state in STATES}
    counts["reviewed_equivalent"] = sum(r["as"] == "equivalent" for r in reviews.values())
    counts["reviewed_timeout"] = sum(r["as"] == "timeout" for r in reviews.values())
    if report.get("tool_exit_code") != 0:
        problems.append(("E_TOOL_FAILED", f"{report['tool']} exited {report.get('tool_exit_code')}"))
    conclusive = counts["killed"] + counts["survived"] + counts["no_coverage"]
    if conclusive < max(1, policy.get("min_mutants", 1)):
        problems.append(("E_NO_MUTANTS", f"{conclusive} mutants have a result, "
                                         f"{max(1, policy.get('min_mutants', 1))} are required"))
    for name in policy.get("files", []):
        if not any(m["file"] == name and m["state"] not in ("ignored", "invalid") for m in mutants):
            problems.append(("E_NO_MUTANTS", f"no mutant of {name} was tested"))
    for place in report.get("suppressions", []):
        problems.append(("E_IGNORED", f"{place}: a comment hides code from mutation"))
    unclear = []
    for i, mutant in enumerate(mutants):
        if i in reviews:
            continue
        if mutant["state"] in OPEN:
            problems.append(("E_MUTANT_SURVIVED", f"{_where(mutant)} ({mutant['state']})"))
        elif mutant["state"] == "ignored" and mutant["detail"] not in TOOL_OWN_FILTERS:
            problems.append(("E_IGNORED", f"{_where(mutant)}: {mutant['detail']}"))
        elif mutant["state"] in ("timeout", "inconclusive"):
            unclear.append(("E_INCONCLUSIVE", f"{_where(mutant)} ({mutant['state']}) is not a detection"))
    testable = conclusive + counts["timeout"] + counts["inconclusive"] - counts["reviewed_equivalent"]
    counts["detected_percent"] = round(100 * counts["killed"] / testable, 1) if testable > 0 else 0.0
    verdict = FAIL if problems else INCONCLUSIVE if unclear else PASS
    return verdict, problems + unclear, counts


# Property-based testing results

def judge_properties(report, policy):
    """(verdict, [(code, detail)], counts). policy: {"min_examples": n, "required": [test ids]}."""
    if report.get("blocked"):
        return BLOCKED, [("E_TOOL_UNAVAILABLE", str(report["blocked"]))], {}
    try:
        if report["schema"] != PROPERTY_SCHEMA:
            raise Unsupported("not a UAG property report")
        found = {name: {k: int(p[k]) for k in ("passed", "failed", "gave_up")} | {"outcome": p["outcome"],
                 "counterexample": p.get("counterexample")} for name, p in report["properties"].items()}
        code = report["tool_exit_code"]
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        raise exc if isinstance(exc, Unsupported) else Unsupported(f"the property report is incomplete ({exc})") from exc
    least, problems, unclear = max(1, policy.get("min_examples", 100)), [], []
    if not found:
        problems.append(("E_TESTS_NOT_RUN", "no property ran"))
    problems += [("E_TESTS_NOT_RUN", f"required property {name} did not run")
                 for name in policy.get("required", []) if name not in found]
    for name, p in found.items():
        if p["failed"] or p["outcome"] == "failed":
            shown = " ".join(str(p["counterexample"]).split())
            problems.append(("E_PROPERTY_FAILED", f"{name}: {shown}"))
        elif p["outcome"] != "passed":
            problems.append(("E_TESTS_NOT_RUN", f"{name} was {p['outcome']}"))
        elif p["passed"] < least:
            unclear.append(("E_INCONCLUSIVE", f"{name}: {p['passed']} examples ran ({p['gave_up']} discarded), "
                                              f"{least} are required"))
    failed = any(p["failed"] or p["outcome"] == "failed" for p in found.values())
    if (code == 0) == failed or code not in (0, 1):
        problems.append(("E_CONTRADICTION" if code in (0, 1) else "E_TOOL_FAILED",
                         f"pytest exited {code}, with {'a' if failed else 'no'} failing property"))
    counts = {"properties": len(found), "failed": sum(bool(p["failed"]) for p in found.values()),
              "examples_passed": sum(p["passed"] for p in found.values()),
              "examples_discarded": sum(p["gave_up"] for p in found.values())}
    return FAIL if problems else INCONCLUSIVE if unclear else PASS, problems + unclear, counts


def judge(form, text, policy):
    """Judge a report of one of REPORT_FORMATS from its text."""
    report = load_report(form, text)
    if form in ("mutation", "properties"):
        return {"mutation": judge_mutation, "properties": judge_properties}[form](report, policy)
    if form in PROFILE_CHECKS:
        return importlib.import_module(PROFILE_CHECKS[form]).judge_evidence(report, policy)  # it imports this module
    import live_results  # it imports this module
    return live_results.judge(form, report, policy)


def report_outcomes(form, text):
    """{test id: result} of a report whose tests may be named in required_tests; {} for the others."""
    if form in ("mutation", "properties", *PROFILE_CHECKS):
        return {}
    import live_results
    return live_results.outcomes(form, load_report(form, text))


def load_report(form, text):
    try:
        report = json.loads(text)
        assert isinstance(report, dict)
        return report
    except (ValueError, AssertionError) as exc:
        raise Unsupported(f"not a JSON {form} report") from exc
