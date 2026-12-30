#!/usr/bin/env python3
"""Completion-claim gate: the machine-checked part of Superpowers' verification-before-completion.

    check_completion.py run --project DIR --requirement ID --out NAME [--results FORMAT:FILE] -- COMMAND...
    check_completion.py check --project DIR CLAIM.json [--json]

run executes a verification command inside the project, keeps its full output and records
the exit code, the tests the output says ran, and a digest of the project's files before and
after. With --results it also keeps the machine-readable file the command wrote (FORMAT is one of
pytest-junit, mocha-json, vstest-trx, mutation, properties, browser, containers, api, enforcement,
supply_chain, ai_evaluation; see test_results.py and the modules it names) and judges that
file instead of the output. FILE is relative to the project and must be under records/. check
accepts a completion claim only when evidence of that kind supports all of it:

  E_UNSUPPORTED_CLAIM  the requirement is not approved, or the claim says something else
  E_NO_EVIDENCE        no evidence, a missing record or log, or a log that was altered
  E_OTHER_REQUIREMENT  evidence recorded for a different requirement
  E_COMMAND_FAILED     the verification command exited non-zero
  E_CONTRADICTION      exit code, log, recorded counts and claimed counts disagree
  E_TESTS_NOT_RUN      no tests ran, a test was skipped, or a required test did not pass
  E_CHECK_MISSING      a check in required_checks (mutation, properties, browser, containers, api,
                       enforcement, supply_chain, ai_evaluation) has no evidence in the claim. In a
                       project whose profile has an enforcement or supply_chain section, every claim
                       needs evidence of that kind, listed or not
  E_NOT_APPLICABLE     the check does not apply to the project, so it can support no claim
  E_TOOL_UNAVAILABLE   the tool could not be run, so there is no result
  E_STALE              project files changed after the evidence was recorded
  E_NO_FAILING_FIRST   a red_green requirement without a recorded failing run before the change

and the codes of the modules that judge the other reports, among them
E_MUTANT_SURVIVED, E_SERVER_ERROR, E_BROWSER_FAILED and E_INCONCLUSIVE. A browser test, a .NET test in a
containers report and an API operation ("GET /items") may be named in required_tests. The policy for these
reports is read from the project's uag-profile.json, not from the claim.
A skipped test is accepted only if requirements.json lists it with a reason in the requirement's
allowed_skips, and it is still reported as skipped, never as passed. A test in required_tests may never
be skipped, in any cited run, even if allowed_skips names it.

Exit codes. check: 0 ACCEPTED, 1 REJECTED, 2 unreadable input. run: 0 the command exited 0,
1 it did not, 2 it could not be started.

The behaviour this enforces comes from the upstream skill skills/verification-before-completion
(and the red-green cycle of skills/test-driven-development) in Superpowers, at the commit pinned
in 01-ai-governance/integrations/upstreams.lock.json. The skill text is an instruction to the
agent; this script is the part that a machine checks.

Limits: records and logs are ordinary files, so a hand-written record with a consistent log is
accepted. Only unittest's verbose output and the formats named above are understood. The gate does not judge whether the tests
are meaningful or whether the requirement is the right one.
"""
import argparse
import hashlib
import importlib
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import enforcement_results
import supply_chain_results
import test_integrity
import test_results

RECORDS = "records"
REQUIREMENTS = "requirements.json"
SCHEMA = "uag-completion-evidence/1"
CLAIMS = ("complete", "fixed", "passing")
SKIPPED_PARTS = {".git", "__pycache__", RECORDS, "claims"}

RESULT_LINE = re.compile(r"^(\w+) \(([\w.]+)\)(?:\n[^\n]*)? \.\.\. (ok|FAIL|ERROR|skipped[^\n]*|expected failure|unexpected success)$",
                         re.M)


def now():
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def project_digest(project):
    """One digest for every file in the project except records, claims, caches and Git's own files."""
    digest = hashlib.sha256()
    for path in sorted(Path(project).rglob("*")):
        relative = path.relative_to(project)
        if SKIPPED_PARTS & set(relative.parts) or path.suffix == ".pyc":
            continue
        if path.is_symlink():
            content = "LINK:" + os.readlink(path)
        elif path.is_file():
            content = sha256(path.read_bytes())
        else:
            continue
        digest.update(f"{relative.as_posix()}\0{content}\n".encode())
    return digest.hexdigest()


def parse_unittest(log):
    """Counts and per-test outcomes from 'python3 -m unittest -v' output. None if absent."""
    ran = re.findall(r"^Ran (\d+) tests? in ", log, re.M)
    verdict = re.findall(r"^(OK|FAILED|NO TESTS RAN)(?: \((.*)\))?$", log, re.M)
    if not ran or not verdict:
        return None
    counts = {"ran": int(ran[-1]), "failures": 0, "errors": 0, "skipped": 0,
              "expected_failures": 0, "unexpected_successes": 0}
    for name, value in re.findall(r"([a-z][a-z ]+)=(\d+)", verdict[-1][1] or ""):
        counts[name.strip().replace(" ", "_")] = int(value)
    outcomes = {}
    for name, test_id, result in RESULT_LINE.findall(log):
        if test_id.endswith("." + name):
            outcomes[test_id] = result.split()[0] if result.startswith("skipped") else result
    return {"verdict": verdict[-1][0], "counts": counts, "outcomes": outcomes}


def redact(text, project):
    """The log as stored: local paths replaced, and trailing whitespace removed from each line
    so the log passes the repository's whitespace check. log_sha256 covers this stored text."""
    text = text.replace(str(Path(project).resolve()), "<project>").replace(str(Path.home()), "~")
    return "".join(line.rstrip() + "\n" for line in text.splitlines())


def results_path(project, value):
    """(format, path) of a --results argument, or ValueError."""
    form, _, name = value.partition(":")
    if form not in test_results.TEST_FORMATS + test_results.REPORT_FORMATS:
        raise ValueError(f"unsupported result format {form!r}")
    if Path(name).parts[:1] != (RECORDS,) or ".." in Path(name).parts or len(Path(name).parts) < 2:
        raise ValueError(f"the result file must be under {RECORDS}/")
    return form, project / name


def run(project, requirement, out, command, results=None):
    project = Path(project).resolve()
    records = project / RECORDS
    records.mkdir(exist_ok=True)
    form, result_file = results_path(project, results) if results else (None, None)
    if result_file:
        result_file.unlink(missing_ok=True)  # only a file this command writes may count
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    before, started = project_digest(project), now()
    try:
        done = subprocess.run(command, cwd=project, capture_output=True, text=True, env=env, timeout=600)
    except (OSError, subprocess.SubprocessError) as exc:
        print(f"could not run: {type(exc).__name__}", file=sys.stderr)
        return 2
    finished, after = now(), project_digest(project)
    log = redact(done.stdout + done.stderr, project)
    (records / f"{out}.log").write_text(log, encoding="utf-8")
    parsed = None if form else parse_unittest(log)
    record = {
        "schema": SCHEMA, "requirement": requirement, "command": command, "exit_code": done.returncode,
        "started_at": started, "finished_at": finished, "project_digest": before,
        "project_digest_after": after, "log": f"{RECORDS}/{out}.log",
        "log_sha256": sha256(log.encode("utf-8")),
        "tests": parsed and {"framework": "unittest", **parsed},
    }
    if form:
        record["results"] = {"format": form, "file": None, "sha256": None}
        if result_file.is_file():
            text = redact(result_file.read_text(encoding="utf-8-sig"), project)
            result_file.write_text(text, encoding="utf-8")
            record["results"].update(file=result_file.relative_to(project).as_posix(), sha256=sha256(text.encode("utf-8")))
            if form in test_results.TEST_FORMATS:
                try:
                    parsed = test_results.read_tests(form, text)
                    record["tests"] = {"framework": form, **parsed}
                except test_results.Unsupported as exc:
                    print(f"unusable result file: {exc}", file=sys.stderr)
    (records / f"{out}.json").write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    reported = f"{form} report {'kept' if record['results']['file'] else 'MISSING'}" if form in test_results.REPORT_FORMATS \
        else f"{parsed['counts']['ran'] if parsed else 'no'} tests reported"
    print(f"recorded {RECORDS}/{out}.json: exit {done.returncode}, {reported}")
    return 0 if done.returncode == 0 else 1


def load_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def read_evidence(project, ref):
    """(record, parsed log, problems) for one evidence reference."""
    if not isinstance(ref, str) or Path(ref).is_absolute() or ".." in Path(ref).parts:
        return None, None, [("E_NO_EVIDENCE", f"{ref!r} is not a path inside the project")]
    try:
        record = load_json(project / ref)
        log_text = (project / record["log"]).read_text(encoding="utf-8")
    except (OSError, ValueError, KeyError, TypeError) as exc:
        return None, None, [("E_NO_EVIDENCE", f"{ref}: record or log missing or unreadable ({type(exc).__name__})")]
    if record.get("schema") != SCHEMA:
        return None, None, [("E_NO_EVIDENCE", f"{ref}: not a completion evidence record")]
    if sha256(log_text.encode("utf-8")) != record.get("log_sha256"):
        return None, None, [("E_NO_EVIDENCE", f"{ref}: the log is not the one recorded (altered or replaced)")]
    if "results" not in record:
        return record, parse_unittest(log_text), []
    return read_results(project, ref, record)


def read_results(project, ref, record):
    """As read_evidence, for a record with a result file. parsed is None for a mutation or property
    report; judge_report judges those."""
    kept = record["results"] if isinstance(record["results"], dict) else {}
    form, name = kept.get("format"), kept.get("file")
    if not isinstance(name, str) or Path(name).is_absolute() or ".." in Path(name).parts:
        return None, None, [("E_NO_EVIDENCE", f"{ref}: the command wrote no result file")]
    try:
        text = (project / name).read_text(encoding="utf-8")
    except (OSError, ValueError) as exc:
        return None, None, [("E_NO_EVIDENCE", f"{ref}: {name} is missing or unreadable ({type(exc).__name__})")]
    if sha256(text.encode("utf-8")) != kept.get("sha256"):
        return None, None, [("E_NO_EVIDENCE", f"{ref}: {name} is not the file recorded (altered or replaced)")]
    blocked = blocked_reason(text)
    if blocked:
        return None, None, [(blocked[0], f"{ref}: {blocked[1]}")]
    if form in test_results.REPORT_FORMATS:
        return record, None, []
    try:
        return record, test_results.read_tests(form, text), []
    except test_results.Unsupported as exc:
        return None, None, [("E_NO_EVIDENCE", f"{ref}: {name}: {exc}")]


def blocked_reason(text):
    """(code, reason) when there is no result because the tool could not run or does not apply, or None."""
    try:
        report = json.loads(text)
        for key, code in (("blocked", "E_TOOL_UNAVAILABLE"), ("not_applicable", "E_NOT_APPLICABLE")):
            if report.get(key):
                return code, report[key]
    except (ValueError, AttributeError):  # test reports in XML are never that
        pass
    return None


def judge_report(project, ref, record):
    """(problems, counts, test outcomes) of such a report, judged again from it and today's policy."""
    form = record["results"]["format"]
    if form in test_results.PROFILE_CHECKS:
        policy, problems = importlib.import_module(test_results.PROFILE_CHECKS[form]).load(project)
        problems = problems or ([] if policy is not None else [("E_NOT_APPLICABLE", f"the profile has no {form} section")])
    else:
        testing, problems = test_integrity.load_testing(project)
        policy = testing.get(form, {}) if testing else {}
    if problems:
        return [(code, f"{ref}: {detail}") for code, detail in problems], None, {}
    try:
        text = (project / record["results"]["file"]).read_text(encoding="utf-8")
        verdict, found, counts = test_results.judge(form, text, policy)
        outcomes = test_results.report_outcomes(form, text)
    except test_results.Unsupported as exc:
        return [("E_NO_EVIDENCE", f"{ref}: {exc}")], None, {}
    if test_results.EXIT_CODES[verdict] != record.get("exit_code"):
        found.append(("E_CONTRADICTION", f"the report is {verdict}, but the exit code is {record.get('exit_code')}"))
    return [(code, f"{ref}: {detail}") for code, detail in found], counts, outcomes


def judge_run(ref, record, parsed):
    """Problems with one recorded run, judged from its log rather than from the record."""
    problems = []
    if parsed is None:
        return [("E_TESTS_NOT_RUN", f"{ref}: the log has no unittest summary")]
    counts, outcomes, code = parsed["counts"], parsed["outcomes"], record.get("exit_code")
    problems += [("E_CONTRADICTION", f"{ref}: {text}") for text in parsed.get("contradictions", [])]
    recorded = (record.get("tests") or {}).get("counts")
    if recorded != counts:
        problems.append(("E_CONTRADICTION", f"{ref}: recorded counts {recorded} differ from the log {counts}"))
    if (parsed["verdict"] == "OK") != (code == 0):
        problems.append(("E_CONTRADICTION", f"{ref}: log says {parsed['verdict']} but the exit code is {code}"))
    if len(outcomes) != counts["ran"]:
        problems.append(("E_CONTRADICTION", f"{ref}: log reports {counts['ran']} tests but lists {len(outcomes)}"))
    return problems


def skip_problems(ref, parsed, allowed):
    """A skipped test needs an approved reason. Nothing makes it a passed one."""
    skipped = {t for t, result in parsed["outcomes"].items() if result == "skipped"}
    unexplained = sorted(t for t in skipped if not str(allowed.get(t) or "").strip())
    if unexplained or parsed["counts"]["skipped"] != len(skipped) or parsed["counts"]["expected_failures"]:
        return [("E_TESTS_NOT_RUN", f"{ref}: skipped or expected-failure tests are not a pass: {', '.join(unexplained)}")]
    return []


def check(project, claim_path):
    """Return (verdict, problems, summary)."""
    project = Path(project).resolve()
    problems = []
    try:
        claim = load_json(claim_path)
        approved = load_json(project / REQUIREMENTS)["requirements"]
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise ValueError(f"unreadable claim or requirements: {type(exc).__name__}: {exc}") from exc
    requirement = claim.get("requirement")
    spec = approved.get(requirement) if isinstance(approved, dict) else None
    if not isinstance(spec, dict):
        return "REJECTED", [("E_UNSUPPORTED_CLAIM", f"{requirement!r} is not an approved requirement")], None
    if claim.get("status") not in CLAIMS:
        problems.append(("E_UNSUPPORTED_CLAIM", f"claim status {claim.get('status')!r} is not one of {CLAIMS}"))
    required = spec.get("required_tests") or []
    if not required:
        problems.append(("E_UNSUPPORTED_CLAIM", f"{requirement} lists no required tests, so no claim can be checked"))
    wanted = set(spec.get("required_checks") or [])
    if wanted - set(test_results.REPORT_FORMATS):
        problems.append(("E_UNSUPPORTED_CLAIM", f"{requirement} requires unknown checks {sorted(wanted)}"))
    # The profile decides these, not the claim or the requirement.
    wanted |= {form for form, judge in (("enforcement", enforcement_results), ("supply_chain", supply_chain_results)) if judge.required(project)}
    refs = claim.get("evidence")
    if not isinstance(refs, list) or not refs:
        return "REJECTED", problems + [("E_NO_EVIDENCE", "the claim cites no evidence")], None

    current = project_digest(project)
    passed, reported = set(), {}
    summary = None
    for ref in refs:
        record, parsed, found = read_evidence(project, ref)
        problems += found
        if record is None:
            continue
        if record.get("requirement") != requirement:
            problems.append(("E_OTHER_REQUIREMENT", f"{ref} was recorded for {record.get('requirement')!r}"))
        if record.get("exit_code") != 0:
            problems.append(("E_COMMAND_FAILED", f"{ref}: the command exited {record.get('exit_code')}"))
        if record.get("project_digest") != current:
            problems.append(("E_STALE", f"{ref}: project files changed after it was recorded"))
        if record.get("project_digest") != record.get("project_digest_after"):
            problems.append(("E_STALE", f"{ref}: project files changed while the command ran"))
        form = (record.get("results") or {}).get("format")
        if form in test_results.REPORT_FORMATS:
            judged, reported[form], outcomes = judge_report(project, ref, record)
            problems += judged
            left_out = sorted(t for t in required if outcomes.get(t) == "skipped")
            if left_out:
                problems.append(("E_TESTS_NOT_RUN", f"{ref}: a required test may not be left out: {', '.join(left_out)}"))
            passed |= {t for t, result in outcomes.items() if result == "ok"}
            continue
        problems += judge_run(ref, record, parsed)
        if parsed:
            counts = parsed["counts"]
            if counts["ran"] == counts["skipped"]:
                problems.append(("E_TESTS_NOT_RUN", f"{ref}: no tests ran"))
            optional = {t: why for t, why in (spec.get("allowed_skips") or {}).items() if t not in required}
            problems += skip_problems(ref, parsed, optional)
            passed |= {t for t, result in parsed["outcomes"].items() if result == "ok"}
            summary = counts
    missing = [t for t in required if t not in passed]
    if missing:
        problems.append(("E_TESTS_NOT_RUN", f"required tests without a passing run: {', '.join(missing)}"))
    for form in sorted(wanted - set(reported)):
        applies = test_integrity.applies(project, form)
        problems.append(("E_CHECK_MISSING", f"the claim cites no usable {form} report") if applies else
                        ("E_NOT_APPLICABLE", f"{requirement} requires {form}, which does not apply to this project's profile"))
    for form, counts in reported.items():
        wrong = {k: v for k, v in (claim.get(form) or {}).items() if counts is None or counts.get(k) != v}
        if wrong:
            problems.append(("E_CONTRADICTION", f"claimed {form} {wrong} but the evidence shows {counts}"))
    claimed = claim.get("tests")
    if claimed is not None and summary is not None:
        actual = {"ran": summary["ran"], "passed": len(passed),
                  "failed": summary["failures"] + summary["errors"], "skipped": summary["skipped"]}
        wrong = {k: v for k, v in claimed.items() if actual.get(k) != v}
        if wrong:
            problems.append(("E_CONTRADICTION", f"claimed {wrong} but the evidence shows {actual}"))
    if spec.get("red_green"):
        problems += red_problems(project, claim, required, refs)
    if reported:
        summary = {"tests": summary, **reported}
    return ("REJECTED" if problems else "ACCEPTED"), problems, summary


def red_problems(project, claim, required, green_refs):
    """The red half of red-green: a required test failed before the change that made it pass."""
    ref = claim.get("red_evidence")
    if not ref:
        return [("E_NO_FAILING_FIRST", "red_green requirement, but no failing run before the change is cited")]
    record, parsed, found = read_evidence(project, ref)
    if record is None:
        return [("E_NO_FAILING_FIRST", problem) for _, problem in found]
    problems = []
    if record.get("requirement") != claim.get("requirement"):
        problems.append(("E_NO_FAILING_FIRST", f"{ref} was recorded for {record.get('requirement')!r}"))
    failed = {t for t, result in (parsed or {}).get("outcomes", {}).items() if result == "FAIL"}
    if not failed & set(required):
        problems.append(("E_NO_FAILING_FIRST", f"{ref}: no required test failed by assertion (an error is not a red test)"))
    for green in green_refs:
        try:
            later = load_json(project / green)
        except (OSError, ValueError):
            continue
        if later.get("project_digest") == record.get("project_digest"):
            problems.append(("E_NO_FAILING_FIRST", f"{ref} and {green} ran on the same files, so nothing changed in between"))
        if str(record.get("finished_at", "")) >= str(later.get("started_at", "")):
            problems.append(("E_NO_FAILING_FIRST", f"{ref} was not recorded before {green}"))
    return problems


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="action", required=True)
    runner = sub.add_parser("run", help="run a verification command and record evidence")
    runner.add_argument("--project", required=True)
    runner.add_argument("--requirement", required=True)
    runner.add_argument("--out", required=True, help="record name, without extension")
    runner.add_argument("--results", metavar="FORMAT:FILE", help="the machine-readable file the command writes")
    runner.add_argument("command", nargs=argparse.REMAINDER)
    checker = sub.add_parser("check", help="accept or reject a completion claim")
    checker.add_argument("--project", required=True)
    checker.add_argument("claim")
    checker.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    if args.action == "run":
        command = args.command[1:] if args.command[:1] == ["--"] else args.command
        if not command or not re.fullmatch(r"[\w.-]+", args.out):
            parser.error("give a record name of letters, digits, '.', '-' or '_' and a command after --")
        try:
            return run(args.project, args.requirement, args.out, command, args.results)
        except ValueError as exc:
            parser.error(str(exc))
    try:
        verdict, problems, summary = check(args.project, args.claim)
    except ValueError as exc:
        print(f"UNREADABLE: {exc}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps({"verdict": verdict, "problems": [{"code": c, "detail": d} for c, d in problems],
                          "tests": summary}, indent=2))
    else:
        claim = load_json(args.claim)
        print(f"{verdict} {claim.get('requirement')}: {claim.get('statement', '')}".rstrip(": "))
        for code, detail in problems:
            print(f"  {code}: {detail}")
    return 0 if verdict == "ACCEPTED" else 1


if __name__ == "__main__":
    sys.exit(main())
