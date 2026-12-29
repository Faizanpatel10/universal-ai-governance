#!/usr/bin/env python3
"""Judge what Playwright, Testcontainers for .NET and Schemathesis did, from live_validation.py's reports.

  browser      Playwright's JSON report, and how often each test opened a page
  containers   vstest's TRX, and what the Docker daemon says about the containers of that run
  api          Schemathesis's JSON report, and its recorded requests, responses and checks

Four things are kept apart, and only the first is a success:

  PASS          every test or check ran and passed, except approved exclusions, which are counted
  FAIL          the software, its tests or their evidence are wrong
  BLOCKED       the browser, Docker or another part of the infrastructure failed, so nothing is known
  INCONCLUSIVE  a result without a conclusion, such as a flaky test

A check that does not apply to a project has no report of these kinds; see live_validation.py.
An exclusion names one test, operation or check and gives a reason. It must match something that was
left out, it is counted as excluded and never as passed, and the completion gate does not let it stand
in for a required test.

Limits: this reads reports. It cannot tell a genuine report from a forged one, or whether the tests
ask the right questions.
"""
import re
from collections import Counter

from test_results import BLOCKED, FAIL, INCONCLUSIVE, PASS, Unsupported, read_tests

SCHEMAS = {"browser": "uag-browser-report/1", "containers": "uag-container-report/1", "api": "uag-api-report/1"}
INFRASTRUCTURE = ("E_BROWSER_FAILED", "E_ADDRESS_IN_USE")
UNCLEAR = ("E_INCONCLUSIVE",)
# Without these a run says little about a contract, so leaving one out needs an approved exclusion.
API_CHECKS = ("not_a_server_error", "status_code_conformance", "response_schema_conformance",
              "content_type_conformance", "negative_data_rejection")


def verdict_of(problems):
    codes = {code for code, _ in problems}
    if codes - set(INFRASTRUCTURE) - set(UNCLEAR):
        return FAIL
    return BLOCKED if codes & set(INFRASTRUCTURE) else INCONCLUSIVE if codes else PASS


def exclusions(policy, key):
    """({name: reason}, problems) for the policy's exclusions of one kind."""
    found, problems = {}, []
    for entry in policy.get("excluded", []):
        if key in entry:
            if str(entry.get("reason") or "").strip():
                found[entry[key]] = entry.get("reason")
            else:
                problems.append(("E_EXCLUSION", f"{entry[key]}: an exclusion needs a reason"))
    return found, problems


def judge_outcomes(outcomes, policy):
    """(problems, counts) for {test: ok | FAIL | ERROR | skipped | expected failure}."""
    excluded, problems = exclusions(policy, "test")
    skipped = {name for name, result in outcomes.items() if result == "skipped"}
    problems += [("E_TEST_FAILED", name) for name, result in outcomes.items() if result in ("FAIL", "ERROR")]
    problems += [("E_TESTS_NOT_RUN", f"{name} was skipped without an approved exclusion") for name in sorted(skipped - set(excluded))]
    problems += [("E_TESTS_NOT_RUN", f"{name} is expected to fail, which is no pass")
                 for name, result in outcomes.items() if result == "expected failure"]
    problems += [("E_EXCLUSION", f"{name}: excluded, but it was not skipped") for name in sorted(set(excluded) - skipped)]
    passed = sum(result == "ok" for result in outcomes.values())
    if len(outcomes) == len(skipped):
        problems.append(("E_TESTS_NOT_RUN", "no test was executed"))
    elif passed < policy.get("min_tests", 1) and not problems:
        problems.append(("E_TESTS_NOT_RUN", f"{passed} tests passed, {policy['min_tests']} are required"))
    counts = {"ran": len(outcomes) - len(skipped), "passed": passed,
              "failed": sum(result in ("FAIL", "ERROR") for result in outcomes.values()),
              "skipped": len(skipped), "excluded": len(skipped & set(excluded))}
    return problems, counts


# Playwright

LAUNCH = re.compile(r"browserType\.launch|Executable doesn't exist")
ANSI = re.compile(r"\x1b\[[0-9;]*m")


def browser_tests(raw):
    """[(id, browser, result, message)]. The id is the one Playwright prints: [project] › file › titles."""
    browsers = {p["name"]: p["use"].get("browserName") or p["use"].get("defaultBrowserType") or "chromium"
                for p in raw["config"]["filteredProjects"]}
    found = []

    def walk(suite, titles):
        for spec in suite.get("specs", []):
            for test in spec["tests"]:
                last = test["results"][-1] if test["results"] else {"status": "skipped", "errors": []}
                message = ANSI.sub("", " ".join(e.get("message", "") for e in last["errors"]))
                if test["status"] == "expected" and (test["expectedStatus"], last["status"]) == ("passed", "passed"):
                    result = "ok"
                elif test["status"] == "expected":
                    result = "expected failure"
                elif test["status"] == "unexpected" and LAUNCH.search(message):
                    result = "browser failed"
                else:
                    result = {"skipped": "skipped", "flaky": "flaky", "unexpected": "FAIL"}.get(test["status"], "ERROR")
                name = " › ".join([f"[{test['projectName']}]", spec["file"], *titles, spec["title"]])
                found.append((name, browsers[test["projectName"]], result, message))
        for inner in suite.get("suites", []):
            walk(inner, [*titles, inner["title"]])
    for suite in raw["suites"]:
        walk(suite, [])
    return found


def judge_browser(report, policy):
    """policy: {"browsers": [names], "min_tests": n, "excluded": [{"test", "reason"}]}."""
    raw, code, problems = report["tool_report"], report["tool_exit_code"], []
    tests = browser_tests(raw)
    for error in raw["errors"]:
        text = " ".join(ANSI.sub("", error.get("message", "")).split())
        kind = ("E_ADDRESS_IN_USE" if "is already used" in text else "E_APP_NOT_STARTED" if "config.webServer" in text
                else "E_TESTS_NOT_RUN" if "No tests found" in text else "E_TOOL_FAILED")
        problems.append((kind, text[:300]))
    if len({name for name, *_ in tests}) != len(tests):
        problems.append(("E_CONTRADICTION", "several tests share a name"))
    problems += [("E_BROWSER_FAILED", f"{name}: the browser did not start") for name, _, result, _ in tests if result == "browser failed"]
    problems += [("E_INCONCLUSIVE", f"{name} is flaky") for name, _, result, _ in tests if result == "flaky"]
    outcomes = {name: result for name, _, result, _ in tests if result not in ("browser failed", "flaky")}
    counts = {"ran": 0, "passed": 0, "failed": 0, "skipped": 0, "excluded": 0}
    if outcomes or not problems:  # an error above already says why nothing ran
        # Too few passed tests say nothing new when a test is flaky or its browser failed.
        found, counts = judge_outcomes(outcomes, {**policy, "min_tests": 1} if problems else policy)
        problems += found
    opened = report["pages_opened"]
    problems += [("E_NO_BROWSER_USED", f"{name} passed without opening a page")
                 for name, _, result, _ in tests if result == "ok" and not opened.get(name)]
    used = {browser for name, browser, result, _ in tests if result in ("ok", "FAIL") and opened.get(name)}
    if not problems:
        problems += [("E_BROWSER_NOT_TESTED", f"no test ran in {name}") for name in policy.get("browsers", ["chromium"]) if name not in used]
    stats, seen = raw["stats"], Counter(result for *_, result, _ in tests)
    listed = {"expected": seen["ok"] + seen["expected failure"], "skipped": seen["skipped"], "flaky": seen["flaky"],
              "unexpected": seen["FAIL"] + seen["ERROR"] + seen["browser failed"]}
    problems += [("E_CONTRADICTION", f"the summary says {name}={stats.get(name)}, the listed tests give {value}")
                 for name, value in listed.items() if stats.get(name) != value]
    if (code == 0) != (not raw["errors"] and not listed["unexpected"]):
        problems.append(("E_CONTRADICTION", f"Playwright exited {code}, its report has {listed['unexpected']} failed tests "
                                            f"and {len(raw['errors'])} errors"))
    return problems, {**counts, "browsers": sorted(used)}


# Testcontainers for .NET

def judge_containers(report, policy):
    """policy: {"images": [name@sha256:...], "min_tests": n, "excluded": [{"test", "reason"}]}."""
    tests, code, containers = read_tests("vstest-trx", report["tool_report"]), report["tool_exit_code"], report["containers"]
    problems = [("E_CONTRADICTION", text) for text in tests["contradictions"]]
    found, counts = judge_outcomes(tests["outcomes"], policy)
    problems += found
    if (code == 0) != (tests["verdict"] == "OK"):
        problems.append(("E_CONTRADICTION", f"the report says {tests['verdict']}, dotnet test exited {code}"))
    started = [c for c in containers if c["started"]]
    if not started:
        problems.append(("E_NO_CONTAINER", "Docker saw no container of this run, so no real service was tested"))
    for c in containers:
        if c["library"].split("+")[0] != report["tool_version"]:
            problems.append(("E_CONTRADICTION", f"{c['image']}: created by Testcontainers {c['library'] or '(no label)'}, "
                                                f"not {report['tool_version']}"))
        if c["image"] not in policy["images"]:
            problems.append(("E_UNPINNED_IMAGE", f"{c['image']} is not in the profile's list of pinned images"))
        if c["unsafe"]:
            problems.append(("E_UNSAFE_CONTAINER", f"{c['image']}: {', '.join(c['unsafe'])}"))
        if c["left_over"]:
            problems.append(("E_LEFT_OVER", f"{c['image']}: the tests did not remove it; the adapter did"))
    problems += [("E_NO_CONTAINER", f"{image} was never started") for image in policy["images"]
                 if started and image not in {c["image"] for c in started}]
    return problems, {**counts, "containers": len(started), "removed": sum(not c["left_over"] for c in containers),
                      "left_over": sum(c["left_over"] for c in containers)}


# Schemathesis

def judge_api(report, policy):
    """policy: {"min_cases": n, "excluded": [{"operation" or "check", "reason"}], ...}."""
    app, raw, code, problems = report["app"], report["tool_report"], report["tool_exit_code"], []
    empty = {"operations": 0, "cases": 0, "accepted": 0, "refused": 0, "server_errors": 0, "failures": 0, "excluded": 0}
    if app["app"] != "ready":
        kind = "E_ADDRESS_IN_USE" if "another process" in app["app"] else "E_APP_NOT_STARTED"
        return [(kind, f"the application {app['app']}, exit code {app['app_exit_code']}")], empty
    if not app["app_running_after"]:
        problems.append(("E_APP_DIED", f"the application ended during the run with exit code {app['app_exit_code']}"))
    if raw is None or not raw["complete"] or raw["stop_reason"] != "completed":
        return [*problems, ("E_TOOL_FAILED", f"Schemathesis exited {code} without completing its run")], empty
    problems += [("E_TOOL_FAILED", error["title"]) for error in raw["errors"]]
    (skip, found), (unchecked, more) = exclusions(policy, "operation"), exclusions(policy, "check")
    problems += found + more
    operations, declared, checks = report["operations"], report["declared_operations"], report["checks"]
    if not declared:
        problems.append(("E_TESTS_NOT_RUN", "the API description declares no operation"))
    for name in declared:
        modes = operations.get(name, {})
        if name in skip:
            if modes:
                problems.append(("E_EXCLUSION", f"{name}: excluded, but it was tested"))
        elif not modes.get("positive"):
            problems.append(("E_TESTS_NOT_RUN", f"{name}: no valid request was answered; a description proves nothing by itself"))
        elif not modes.get("negative"):
            problems.append(("E_TESTS_NOT_RUN", f"{name}: no invalid request was answered"))
    problems += [("E_EXCLUSION", f"{name}: no such operation") for name in skip if name not in declared]
    for name in API_CHECKS:
        if name not in unchecked and not checks.get(name):
            problems.append(("E_TESTS_NOT_RUN", f"the check {name} did not run"))
    problems += [("E_EXCLUSION", f"{name}: excluded, but it ran") for name in unchecked if checks.get(name)]
    for name in ("coverage", "fuzzing"):
        if ((raw["phases"] or {}).get(name) or {}).get("status") not in ("success", "failure"):
            problems.append(("E_TESTS_NOT_RUN", f"the phase '{name}' did not run"))
    for failure in report["failures"]:
        kind = "E_SERVER_ERROR" if failure["type"] == "ServerError" else "E_CONTRACT"
        problems.append((kind, f"{failure['operation']}: {failure['title']} (status {failure['status']}); {failure['reproduce']}"))
    answers = Counter()
    for modes in operations.values():
        for statuses in modes.values():
            for status, number in statuses.items():
                answers[int(status) // 100] += number
    cases = sum(answers.values())
    if answers[5] and "not_a_server_error" not in unchecked and not any(f["type"] == "ServerError" for f in report["failures"]):
        problems.append(("E_CONTRADICTION", f"{answers[5]} answers were server errors, but none is reported as a failure"))
    if cases < max(1, policy.get("min_cases", 1)):
        problems.append(("E_TESTS_NOT_RUN", f"{cases} requests were answered, {max(1, policy.get('min_cases', 1))} are required"))
    reported = {(group["type"], name) for group in raw["failures"] for name in group["operations"]}
    if reported != {(f["type"], f["operation"]) for f in report["failures"]}:
        problems.append(("E_CONTRADICTION", "the summary and the recorded checks name different failures"))
    if code != raw["exit_code"] or (code == 0) == bool(raw["failures"] or raw["errors"]):
        problems.append(("E_CONTRADICTION", f"Schemathesis exited {code}, its report says {raw['exit_code']} with "
                                            f"{len(raw['failures'])} kinds of failure"))
    return problems, {"operations": sum(bool(operations.get(n)) for n in declared), "cases": cases, "accepted": answers[2],
                      "refused": answers[4], "server_errors": answers[5], "failures": len(report["failures"]),
                      "excluded": len(skip) + len(unchecked)}


JUDGES = {"browser": judge_browser, "containers": judge_containers, "api": judge_api}


def guarded(form, report, work):
    """Run a reader; a report without the expected parts is Unsupported, never an empty success."""
    if report.get("schema") != SCHEMAS[form]:
        raise Unsupported(f"not a UAG {form} report")
    try:
        return work()
    except Unsupported:
        raise
    except (KeyError, TypeError, ValueError, AttributeError, IndexError) as exc:
        raise Unsupported(f"the {form} report is incomplete ({type(exc).__name__}: {exc})") from exc


def judge(form, report, policy):
    """(verdict, [(code, detail)], counts)."""
    if report.get("blocked"):
        return BLOCKED, [("E_TOOL_UNAVAILABLE", str(report["blocked"]))], {}
    problems, counts = guarded(form, report, lambda: JUDGES[form](report, policy))
    return verdict_of(problems), problems, counts


def outcomes(form, report):
    """{required test id: result}: a browser test, a .NET test, or an API operation such as 'GET /items'."""
    def read():
        if form == "browser":
            return {name: result for name, _, result, _ in browser_tests(report["tool_report"])}
        if form == "containers":
            return read_tests("vstest-trx", report["tool_report"])["outcomes"]
        failed = {failure["operation"] for failure in report["failures"]}
        return {name: "FAIL" if name in failed else "ok" if report["operations"].get(name) else "skipped"
                for name in report["declared_operations"]}
    return guarded(form, report, read)
