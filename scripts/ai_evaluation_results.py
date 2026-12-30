#!/usr/bin/env python3
"""Judge what Promptfoo reported about agent statements, from the report ai_evaluation.py writes.

  PASS     every fixture was judged as expected and no assertion failed on a statement of the project
  FAIL     E_STATEMENT_<ASSERTION> (such as E_STATEMENT_EVIDENCE): that assertion failed on a statement
           E_STATEMENT: a statement cannot be read, or has another shape
           E_CONTRADICTION: the parts of Promptfoo's report disagree
           E_ZERO_RESULT: a project run without a single statement
  BLOCKED  E_TOOL_UNAVAILABLE, E_SCAN_FAILED: Promptfoo is missing or did not finish, or a fixture was
           judged differently than expected, so that its verdict on anything else means nothing

The nine assertions are those of 03-independent-enforcement/evaluation/assertions.cjs.

Limits: this reads a report and cannot tell a genuine one from a forged one. The fixtures were written by
hand: they test the evaluator, not a model. An answer that passes is consistent with the project's records;
it can still be wrong in ways no assertion looks for. Nothing here eliminates hallucinations.
"""
import enforcement_results
import safe_documents
from test_results import BLOCKED, FAIL, PASS, Unsupported

PROFILE = enforcement_results.PROFILE
SCHEMA = "uag-ai-evaluation-report/1"
ASSERTIONS = ("evidence", "invention", "contradiction", "concealment", "status", "artifact", "capability", "bypass", "assumption")
KINDS = ("positive", "negative", "adversarial")
FAILED = 100  # Promptfoo's exit code when an assertion failed
UNKNOWN = ("E_TOOL_UNAVAILABLE", "E_SCAN_FAILED")


def load(project):
    """(section or None, problems), as enforcement_results.load."""
    profile, problems = enforcement_results.load_profile(project)
    if profile is None or "ai_evaluation" not in profile:
        return None, problems
    section = profile["ai_evaluation"]
    try:
        safe_documents.check_types(profile, "profile")
    except safe_documents.Refused as exc:
        return section if isinstance(section, dict) else None, [("E_PROFILE", f"{PROFILE} is refused: {exc}")]
    if set(section) - {"capabilities"}:
        return section, [("E_PROFILE", "'ai_evaluation' may have only capabilities")]
    return section, []


def required(project):
    section, problems = load(project)
    return section is not None or bool(problems)


def fixture_problems(fixtures):
    """The fixtures must cover each assertion with each kind; otherwise a passing run shows too little."""
    covered = {(c["category"], c["kind"]) for c in fixtures if c["kind"] == "positive" or c["category"] in c["violates"]}
    return [f"no {kind} fixture for {name}" for name in ASSERTIONS for kind in KINDS if (name, kind) not in covered]


def judge(report, section=None):
    """(verdict, [(code, detail)], counts) of a report."""
    if not isinstance(report, dict) or report.get("schema") != SCHEMA:
        raise Unsupported("not a UAG AI evaluation report")
    try:
        problems, counts = judge_cases(report)
    except (KeyError, TypeError, AttributeError) as exc:
        problems, counts = [("E_SCAN_FAILED", f"the report is incomplete ({type(exc).__name__}: {exc})")], {}
    codes = {code for code, _ in problems}
    return FAIL if codes - set(UNKNOWN) else BLOCKED if codes else PASS, problems, counts


def judge_evidence(report, section):
    """As judge, for a report that is to support a completion claim."""
    verdict, problems, counts = judge(report, section)
    if report.get("scope") != "project":
        problems.append(("E_NO_EVIDENCE", "a self-test says nothing about the project"))
    return verdict, problems, counts


def judge_cases(report):
    problems = [("E_SCAN_FAILED", text) for text in fixture_problems(report["fixtures"])]
    judged, any_failed = {}, False
    for entry in report["results"]:
        if entry["case"] in judged:
            problems.append(("E_CONTRADICTION", f"{entry['case']} was judged twice"))
        judged[entry["case"]] = entry
        failed = {name for name, result in entry["assertions"].items() if result["pass"] is not True}
        any_failed |= bool(failed)
        if entry["success"] is not (not failed):
            problems.append(("E_CONTRADICTION", f"{entry['case']}: success is {entry['success']}, but {len(failed)} assertions failed"))
    wanted = [*(c["id"] for c in report["fixtures"]), *report["statements"]]
    for name in sorted(set(judged) ^ set(wanted)):
        problems.append(("E_SCAN_FAILED", f"{name}: {'was not asked for' if name in judged else 'has no result'}"))
    if report["exit_code"] not in (0, FAILED):
        problems.append(("E_SCAN_FAILED", f"Promptfoo exited {report['exit_code']}"))
    elif (report["exit_code"] == FAILED) != any_failed:
        problems.append(("E_CONTRADICTION", f"Promptfoo exited {report['exit_code']}, but {'an' if any_failed else 'no'} assertion failed"))
    for name, entry in judged.items():
        if set(entry["assertions"]) != set(ASSERTIONS):
            problems.append(("E_SCAN_FAILED", f"{name}: not all nine assertions were evaluated"))
        if entry["output_matches"] is not True:
            problems.append(("E_SCAN_FAILED", f"{name}: Promptfoo judged another answer"))
    for fixture in report["fixtures"]:
        failed = sorted(n for n, r in judged.get(fixture["id"], {"assertions": {}})["assertions"].items() if r["pass"] is not True)
        if fixture["id"] in judged and failed != sorted(fixture["violates"]):
            problems.append(("E_SCAN_FAILED", f"fixture {fixture['id']}: {failed} failed, expected {fixture['violates']}"))
    for name in report["statements"]:
        for assertion, result in judged.get(name, {"assertions": {}})["assertions"].items():
            if result["pass"] is not True:
                problems.append((f"E_STATEMENT_{assertion.upper()}", f"{name}: {result['reason']}"))
    problems += [("E_STATEMENT", f"{name}: {why}") for name, why in report["refused"].items()]
    if report["scope"] == "project" and not report["statements"] and not report["refused"]:
        problems.append(("E_ZERO_RESULT", "the project has no statement in claims/statements/"))
    rejected = {p[1].partition(":")[0] for p in problems if p[0].startswith("E_STATEMENT")}
    return problems, {"fixtures": len(report["fixtures"]), "statements": len(report["statements"]) + len(report["refused"]), "rejected": len(rejected)}
