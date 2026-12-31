#!/usr/bin/env python3
"""The final gate of CI: judge the results of all checks for one exact candidate revision.

Each check of governance/ci-policy.json leaves one result (written by ci.py check). The gate returns PASS
only if every required check has exactly one result, that result says PASS, its own parts agree, GitHub
says the job succeeded, and it belongs to this candidate, this trusted revision, this policy and this run.

  E_CHECK_MISSING     a required check left no result
  E_CHECK_FAILED      a check found something, or E_CHECK_BLOCKED: it could not be carried out
  E_CHECK_CANCELLED   its job was cancelled or ran out of time
  E_JOB_UNCONFIRMED   nothing says that its job succeeded: no conclusion, one that is still open, or an unknown one
  E_CHECK_SKIPPED     its job was skipped, or a tool said "not applicable" to a required check
  E_CONTRADICTION     two results or two jobs for one check, a result or job for no check, a status that its steps or its job
                      do not bear out, or a report that is judged differently when it is judged again
  E_STALE             made for another commit, tree, trusted revision, policy or run
  E_RESULT            unreadable
  E_NOT_APPROVED      a protected file changed or a policy was weakened, and no owner listed in the trusted
                      policy approved exactly this commit

A policy can name projects under local_only: {project: check}. That check needs something that CI does not give
to untrusted code, so it is LOCAL_ONLY: the result of "evidence" says NOT_RUN for it, and the verdict repeats that.
It is never part of what PASS stands for. A result that leaves it out or says anything else is E_CONTRADICTION.

Verdicts: FAIL for any of these except E_CHECK_MISSING, E_CHECK_BLOCKED, E_CHECK_CANCELLED and
E_JOB_UNCONFIRMED, which alone give BLOCKED. Both keep the gate closed.

Limits: reports and logs come from jobs that also ran the candidate's own tests. Those tests ran in a
sandbox without access to the results, but a test suite can always print what it likes; that is why
changes to the checks need an owner's approval and removed tests are reported.
"""
import json
import re

import check_completion
import test_results
from test_results import BLOCKED, FAIL, PASS

NOT_RUN = "NOT_RUN"
POLICY_SCHEMA, SCHEMA, VERDICT_SCHEMA = "uag-ci-policy/1", "uag-ci-result/1", "uag-ci-verdict/1"
WAITING = ("E_CHECK_MISSING", "E_CHECK_BLOCKED", "E_CHECK_CANCELLED", "E_JOB_UNCONFIRMED")
BINDINGS = (("candidate", "commit"), ("candidate", "tree"), ("trusted", "commit"), ("trusted", "policy"))
CONCLUSIONS = {"cancelled": "E_CHECK_CANCELLED", "timed_out": "E_CHECK_CANCELLED", "skipped": "E_CHECK_SKIPPED", "neutral": "E_CHECK_SKIPPED"}


def policy_problems(policy):
    """Why a policy cannot be used."""
    if not isinstance(policy, dict) or policy.get("schema") != POLICY_SCHEMA:
        return [f"'schema' must be {POLICY_SCHEMA}"]
    checks, found = policy.get("checks"), []
    if not isinstance(checks, dict) or not checks or not all(isinstance(c, dict) for c in checks.values()):
        found.append("'checks' must name at least one check")
    elif any(not isinstance(c.get("timeout_minutes"), int) or not 1 <= c["timeout_minutes"] <= 60 for c in checks.values()):
        found.append("each check needs 'timeout_minutes' from 1 to 60")
    for name in ("owners", "protected", "projects"):
        if not isinstance(policy.get(name), list) or not all(isinstance(e, str) and e for e in policy[name]):
            found.append(f"'{name}' must be a list of names")
    reasons, local = policy.get("not_in_ci", {}), policy.get("local_only", {})
    if not isinstance(reasons, dict) or not all(isinstance(r, str) and r.strip() for r in reasons.values()):
        found.append("'not_in_ci' must give a reason for each check")
    elif not isinstance(local, dict) or not all(isinstance(c, str) and c in reasons for c in local.values()):
        found.append("'local_only' must name one check of 'not_in_ci' for each project")
    elif local and not found and (set(local) - set(policy["projects"]) or "evidence" not in checks):
        found.append("'local_only' may only name entries of 'projects', and needs the check 'evidence'")
    return found


def step_status(step):
    """The status a step has by its exit code. 4 is "not applicable", which no required check may be."""
    return {0: PASS, 2: BLOCKED, 3: BLOCKED}.get(step["exit_code"], FAIL)


def worst(statuses):
    statuses = list(statuses)
    return FAIL if FAIL in statuses else BLOCKED if BLOCKED in statuses or not statuses else PASS


def judge_tests(step):
    """Problems of a run of the candidate's test suite, read from its log."""
    parsed = check_completion.parse_unittest(step["log"])
    if parsed is None:
        return ["the log has no summary of the tests"]
    counts, problems = parsed["counts"], list(parsed["contradictions"])
    if (parsed["verdict"] == "OK") != (step["exit_code"] == 0):
        problems.append(f"the log says {parsed['verdict']}, the exit code is {step['exit_code']}")
    if bad := sorted(t for t, result in parsed["outcomes"].items() if result != "ok"):
        problems.append(f"{len(bad)} tests did not pass: {', '.join(f'{t} ({parsed["outcomes"][t]})' for t in bad[:5])}")
    if parsed["verdict"] != "OK" or not counts["ran"]:
        problems.append(f"{counts['ran']} tests ran, {counts['failures']} failed, {counts['errors']} had errors")
    if counts["skipped"] or counts["expected_failures"]:
        problems.append(f"{counts['skipped']} tests were skipped and {counts['expected_failures']} expected to fail")
    if counts["ran"] != len(parsed["outcomes"]):
        problems.append(f"the summary counts {counts['ran']} tests, the log lists {len(parsed['outcomes'])}")
    absent = sorted(set(step["expected"]) - set(parsed["outcomes"]))
    if absent:
        problems.append(f"{len(absent)} tests that are defined did not run: {', '.join(absent[:5])}")
    return problems


def judge_result(result):
    """[(code, detail)] of one result by itself."""
    name, problems, steps = result["check"], [], result["steps"]
    if result["status"] != worst([*(step_status(s) for s in steps), *([FAIL] if result["problems"] else [])]):
        problems.append(("E_CONTRADICTION", f"{name}: says {result['status']}, which its steps do not bear out"))
    for step in steps:
        if step["exit_code"] == 4:
            problems.append(("E_CHECK_SKIPPED", f"{name}: {step['name']} says that a required check does not apply"))
        if "expected" in step and step["exit_code"] == 0:
            problems += [("E_CONTRADICTION", f"{name}: {step['name']}: {p}") for p in judge_tests(step)]
        if step.get("report"):
            kept = step["report"]
            verdict, _, _ = test_results.judge(kept["format"], json.dumps(kept["data"]), kept["policy"])
            if test_results.EXIT_CODES[verdict] != step["exit_code"]:
                problems.append(("E_CONTRADICTION", f"{name}: {step['name']} exited {step['exit_code']}, but its report is {verdict}"))
    if result["status"] != PASS:
        found = [f"{code}: {detail}" for code, detail in result["problems"]] or \
            [f"{s['name']} exited {s['exit_code']}: {s['output'][:300]}" for s in steps if s["exit_code"] != 0] or ["nothing was done"]
        code = "E_CHECK_BLOCKED" if result["status"] == BLOCKED else "E_CHECK_FAILED"
        problems += [(code, f"{name}: {text}") for text in found]
    return problems


def judge_local(policy, result):
    """Problems of what a result says about the checks that only run locally."""
    entries, name = result.get("local_only", []), result["check"]
    if not isinstance(entries, list) or not all(isinstance(e, dict) and all(isinstance(e.get(k), str) for k in ("project", "claim", "check", "status")) for e in entries):
        raise ValueError("local_only cannot be read")
    said = [(e["project"], e["check"]) for e in entries]
    wanted = set(policy.get("local_only", {}).items()) if name == "evidence" else set()
    problems = [("E_CONTRADICTION", f"{name}: says {e['status']} for a check that only runs locally") for e in entries if e["status"] != NOT_RUN]
    if set(said) - wanted:
        problems.append(("E_CONTRADICTION", f"{name}: treats a check as local that the policy does not"))
    if result["status"] == PASS and wanted - set(said):
        problems.append(("E_CONTRADICTION", f"{name}: does not say that these checks were not run: {', '.join(sorted(p for p, _ in wanted - set(said)))}"))
    return problems


def approved(reviews, owners, commit):
    """The owners whose last decision on the pull request is an approval of this commit; [] if one objects."""
    last = {}
    for review in sorted(reviews, key=lambda r: str(r["submitted_at"])):
        if review["state"] in ("APPROVED", "CHANGES_REQUESTED", "DISMISSED"):
            last[review["user"]] = review
    mine = {user: r for user, r in last.items() if user in owners}
    if any(r["state"] == "CHANGES_REQUESTED" for r in mine.values()):
        return []
    return sorted(user for user, r in mine.items() if r["state"] == "APPROVED" and r["commit"] == commit)


def gate(policy, expected, results, jobs, reviews=()):
    """The verdict. results: list of parsed results; jobs: {check: conclusion, or a list of those of all its jobs}.

    Inside a run GitHub offers only one conclusion for all jobs of the matrix: {"*": conclusion}. It is accepted
    alone, never together with single ones. The verdict on a finished run names every job."""
    problems, required, by_check = [], policy["checks"], {}
    for result in results:
        if not isinstance(result, dict) or result.get("schema") != SCHEMA or not isinstance(result.get("check"), str):
            problems.append(("E_RESULT", "a result cannot be read"))
        else:
            by_check.setdefault(result["check"], []).append(result)
    problems += [("E_CONTRADICTION", f"{re.sub(r'[^a-z_-]', '?', name)[:40]}: a result for a check the policy does not have") for name in sorted(set(by_check) - set(required))]
    if not isinstance(jobs, dict):
        problems, jobs = [*problems, ("E_CONTRADICTION", "the conclusions of the jobs cannot be read")], {}
    strange = set(jobs) - set(required) - {"*"}
    if strange or "*" in jobs and len(jobs) > 1:
        problems.append(("E_CONTRADICTION", f"{len(strange)} jobs are for no check of the policy" if strange else "one conclusion for all jobs is mixed with single ones"))
    needs_approval, local = [], []
    for name in required:
        conclusion, found = jobs.get(name, jobs.get("*")), by_check.get(name, [])
        if isinstance(conclusion, list):
            if len(conclusion) > 1:
                problems.append(("E_CONTRADICTION", f"{name}: {len(conclusion)} jobs"))
            conclusion = conclusion[0] if len(conclusion) == 1 else None
        conclusion = conclusion if isinstance(conclusion, str) else "missing"
        if conclusion in CONCLUSIONS:
            problems.append((CONCLUSIONS[conclusion], f"{name}: its job was {conclusion}"))
        elif conclusion not in ("success", "failure"):
            problems.append(("E_JOB_UNCONFIRMED", f"{name}: its job did not report success, but {re.sub(r'[^a-z_]', '?', conclusion)[:40]}"))
        if not found:
            problems.append(("E_CHECK_MISSING", f"{name}: no result (job: {conclusion})"))
            continue
        if len(found) > 1:
            problems.append(("E_CONTRADICTION", f"{name}: {len(found)} results"))
        for result in found:
            try:
                problems += [("E_STALE", f"{name}: {part} {key} is not the expected one") for part, key in BINDINGS if result[part][key] != expected[part][key]]
                if result["candidate"]["clean"] is not True:
                    problems.append(("E_STALE", f"{name}: the files were not those of the commit"))
                if result["run"] != expected["run"]:
                    problems.append(("E_STALE", f"{name}: made in another run"))
                problems += judge_result(result) + judge_local(policy, result)
                local += result.get("local_only", [])
                needs_approval += result.get("needs_approval", [])
            except (KeyError, TypeError, AttributeError, ValueError, test_results.Unsupported) as exc:
                problems.append(("E_RESULT", f"{name}: cannot be judged ({type(exc).__name__})"))
                continue
            if conclusion == "success" and result["status"] != PASS or name in jobs and conclusion == "failure" and result["status"] == PASS:
                problems.append(("E_CONTRADICTION", f"{name}: the job is {conclusion}, its result {result['status']}"))
    if jobs.get("*") == "failure" and all(r["status"] == PASS for rs in by_check.values() for r in rs):
        problems.append(("E_CONTRADICTION", "a job failed, but every result says PASS"))
    owners = approved(reviews, policy["owners"], expected["candidate"]["commit"])
    if needs_approval and not owners:
        problems += [("E_NOT_APPROVED", f"{code}: {detail}") for code, detail in needs_approval]
    codes = {code for code, _ in problems}
    verdict = FAIL if codes - set(WAITING) else BLOCKED if codes else PASS
    return {"schema": VERDICT_SCHEMA, "verdict": verdict, **expected, "checks": {n: sorted({str(r.get("status")) for r in by_check.get(n, [])}) or ["MISSING"] for n in required},
            "local_only": local, "problems": [list(p) for p in problems], "approved_by": owners, "approved_changes": needs_approval if owners else []}
