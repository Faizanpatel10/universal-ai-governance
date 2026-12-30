"""live_results.py: what the reports of a running application mean, and what must never pass.

The starting points are the reports that the real tools gave for examples/integration-validation;
each test changes one thing in a copy held in memory.
"""
import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import live_results as lr  # noqa: E402
import test_results as tr  # noqa: E402

SAMPLES = ROOT / "examples" / "integration-validation"
CASES = {"browser": ("web", "SEATS-1"), "containers": ("service", "STOCK-1"), "api": ("api", "QUOTE-1")}


def cited(folder, claim):
    """The report behind the record that the sample's claim cites."""
    record = json.loads((SAMPLES / folder / f"claims/{claim}.json").read_text(encoding="utf-8"))["evidence"][0]
    return json.loads((SAMPLES / folder / record.replace(".json", ".report.json")).read_text(encoding="utf-8"))


REPORTS = {form: cited(folder, claim)
           for form, (folder, claim) in CASES.items()}
POLICIES = {form: json.loads((SAMPLES / folder / "uag-profile.json").read_text(encoding="utf-8"))["testing"][form]
            for form, (folder, _) in CASES.items()}


class Case(unittest.TestCase):
    form = None

    def judge(self, change=None, **policy):
        """(verdict, codes, counts) of the real report after change(report)."""
        report = copy.deepcopy(REPORTS[self.form])
        if change:
            change(report)
        verdict, problems, counts = tr.judge(self.form, json.dumps(report), {**POLICIES[self.form], **policy})
        return verdict, {code for code, _ in problems}, counts

    def assert_judged(self, verdict, codes, change=None, **policy):
        self.assertEqual(self.judge(change, **policy)[:2], (verdict, set(codes)))


class SharedTests(unittest.TestCase):
    def test_the_real_reports_pass_and_name_every_required_test(self):
        for form, (folder, claim) in CASES.items():
            verdict, problems, _ = lr.judge(form, REPORTS[form], POLICIES[form])
            self.assertEqual((verdict, problems), ("PASS", []), form)
            required = json.loads((SAMPLES / folder / "requirements.json").read_text(encoding="utf-8"))["requirements"][claim]
            self.assertEqual({t: "ok" for t in required["required_tests"]}, lr.outcomes(form, REPORTS[form]), form)

    def test_a_blocked_run_is_blocked(self):
        for form in CASES:
            verdict, problems, _ = lr.judge(form, {"schema": "uag-blocked/1", "blocked": "no tool"}, {})
            self.assertEqual((verdict, problems), ("BLOCKED", [("E_TOOL_UNAVAILABLE", "no tool")]))

    def test_missing_and_malformed_reports_are_unsupported_not_empty(self):
        for form in CASES:
            other = "api" if form != "api" else "browser"
            texts = ["", "[]", "not json", "{}", json.dumps(REPORTS[other]), json.dumps({"schema": lr.SCHEMAS[form]})]
            texts += [json.dumps({k: v for k, v in REPORTS[form].items() if k != name}) for name in ("tool_report", "tool_exit_code")]
            for text in texts:
                with self.subTest(form=form, text=text[:40]), self.assertRaises(tr.Unsupported):
                    tr.judge(form, text, POLICIES[form])

    def test_infrastructure_and_unclear_results_never_hide_a_failure(self):
        infra, unclear, failed = ("E_BROWSER_FAILED", ""), ("E_INCONCLUSIVE", ""), ("E_TEST_FAILED", "")
        for problems, verdict in (([], "PASS"), ([infra], "BLOCKED"), ([unclear], "INCONCLUSIVE"), ([infra, unclear], "BLOCKED"),
                                  ([infra, failed], "FAIL"), ([unclear, failed], "FAIL")):
            self.assertEqual(lr.verdict_of(problems), verdict)


def playwright_tests(report):
    return [test for spec in report["tool_report"]["suites"][0]["specs"] for test in spec["tests"]]


def end(report, number, status, last, message=""):
    """Give one recorded test another result, with the summary and exit code Playwright would write."""
    test = playwright_tests(report)[number]
    test["status"], test["results"][-1]["status"] = status, last
    test["results"][-1]["errors"] = [{"message": message}] if message else []
    report["tool_report"]["stats"]["expected"] -= 1
    report["tool_report"]["stats"][status] += 1
    report["tool_exit_code"] = 1 if status == "unexpected" else 0


class BrowserTests(Case):
    form = "browser"
    CLOSES = "[chromium] › seats.spec.mjs › SEATS-1 the form closes when the last seat is taken"

    def test_a_failed_test_fails(self):
        self.assert_judged("FAIL", ["E_TEST_FAILED"], lambda r: end(r, 1, "unexpected", "failed", "expected 4, received 6"))

    def test_a_browser_that_does_not_start_is_blocked_not_failed(self):
        def all_fail(report):
            for number in range(5):
                end(report, number, "unexpected", "failed", "browserType.launch: Target page, context or browser has been closed")
            report["pages_opened"] = {}
        self.assert_judged("BLOCKED", ["E_BROWSER_FAILED"], all_fail)
        self.assert_judged("BLOCKED", ["E_BROWSER_FAILED"],  # and also when only one test is affected
                           lambda r: end(r, 2, "unexpected", "failed", "browserType.launch: Executable doesn't exist at x"))

    def test_a_flaky_test_is_inconclusive(self):
        self.assert_judged("INCONCLUSIVE", ["E_INCONCLUSIVE"], lambda r: end(r, 1, "flaky", "passed"))

    def test_an_application_that_does_not_start_and_no_tests_fail(self):
        for message, code in (("Error: Process from config.webServer was not able to start. Exit code: 3", "E_APP_NOT_STARTED"),
                              ("Error: No tests found", "E_TESTS_NOT_RUN"), ("SyntaxError: x", "E_TOOL_FAILED")):
            def change(report, message=message):
                report["tool_report"].update(suites=[], errors=[{"message": message}], stats={"expected": 0, "skipped": 0, "unexpected": 0, "flaky": 0})
                report.update(tool_exit_code=1, pages_opened={})
            self.assert_judged("FAIL", [code], change)

    def test_an_empty_run_without_any_error_fails(self):
        def change(report):
            report["tool_report"].update(suites=[], stats={"expected": 0, "skipped": 0, "unexpected": 0, "flaky": 0})
        self.assert_judged("FAIL", ["E_TESTS_NOT_RUN"], change)

    def test_a_skipped_test_needs_an_approved_exclusion_and_is_never_counted_as_passed(self):
        def skip(report):
            end(report, 4, "skipped", "skipped")
        self.assert_judged("FAIL", ["E_TESTS_NOT_RUN"], skip)
        excluded = [{"test": self.CLOSES, "reason": "known gap"}]
        verdict, codes, counts = self.judge(skip, excluded=excluded, min_tests=4)
        self.assertEqual((verdict, codes, counts["passed"], counts["excluded"]), ("PASS", set(), 4, 1))
        self.assert_judged("FAIL", ["E_EXCLUSION", "E_TESTS_NOT_RUN"], skip, min_tests=4, excluded=[{"test": self.CLOSES, "reason": " "}])
        self.assert_judged("FAIL", ["E_EXCLUSION"], excluded=excluded)  # it ran
        self.assertEqual(lr.outcomes("browser", json.loads(self.text(skip)))[self.CLOSES], "skipped")

    def text(self, change):
        report = copy.deepcopy(REPORTS["browser"])
        change(report)
        return json.dumps(report)

    def test_an_expected_failure_is_no_pass(self):
        def change(report):
            playwright_tests(report)[1]["expectedStatus"] = playwright_tests(report)[1]["results"][-1]["status"] = "failed"
        self.assert_judged("FAIL", ["E_TESTS_NOT_RUN"], change)

    def test_one_test_is_needed_whatever_the_profile_says(self):
        self.assertEqual({code for code, _ in lr.judge_outcomes({}, {"min_tests": 0})[0]}, {"E_TESTS_NOT_RUN"})
        skipped = {"min_tests": 0, "excluded": [{"test": "t", "reason": "later"}]}
        self.assertEqual({code for code, _ in lr.judge_outcomes({"t": "skipped"}, skipped)[0]}, {"E_TESTS_NOT_RUN"})

    def test_too_few_tests_fail(self):
        self.assert_judged("FAIL", ["E_TESTS_NOT_RUN"], min_tests=6)

    def test_a_test_that_opened_no_page_is_no_browser_test(self):
        self.assert_judged("FAIL", ["E_NO_BROWSER_USED"], lambda r: r["pages_opened"].update({self.CLOSES: 0}))
        self.assert_judged("FAIL", ["E_NO_BROWSER_USED"], lambda r: r["pages_opened"].clear())

    def test_a_browser_that_was_not_tested_is_not_claimed(self):
        self.assert_judged("FAIL", ["E_BROWSER_NOT_TESTED"], browsers=["chromium", "firefox"])

    def test_summary_exit_code_and_listed_tests_must_agree(self):
        self.assert_judged("FAIL", ["E_CONTRADICTION"], lambda r: r["tool_report"]["stats"].update(expected=6))
        self.assert_judged("FAIL", ["E_CONTRADICTION"], lambda r: r.update(tool_exit_code=1))
        self.assert_judged("FAIL", ["E_CONTRADICTION", "E_TEST_FAILED"],
                           lambda r: (end(r, 1, "unexpected", "failed", "x"), r.update(tool_exit_code=0)))


class ContainerTests(Case):
    form = "containers"

    def test_a_failed_test_fails(self):
        def change(report):
            text = report["tool_report"]
            self.assertIn('passed="5" failed="0"', text)
            text = text.replace('outcome="Passed"', 'outcome="Failed"', 1).replace('passed="5" failed="0"', 'passed="4" failed="1"')
            report.update(tool_exit_code=1, tool_report=text)
        self.assert_judged("FAIL", ["E_TEST_FAILED"], change)

    def test_a_run_without_a_started_container_fails(self):
        self.assert_judged("FAIL", ["E_NO_CONTAINER"], lambda r: r.update(containers=[]))
        self.assert_judged("FAIL", ["E_NO_CONTAINER"], lambda r: [c.update(started=False) for c in r["containers"]])

    def test_a_declared_service_that_was_never_started_fails(self):
        self.assert_judged("FAIL", ["E_NO_CONTAINER"], images=[*POLICIES["containers"]["images"], "redis@sha256:" + "0" * 64])

    def test_each_defect_of_one_container_fails(self):
        for change, code in (({"image": "postgres:17"}, "E_UNPINNED_IMAGE"), ({"unsafe": ["privileged"]}, "E_UNSAFE_CONTAINER"),
                             ({"left_over": True}, "E_LEFT_OVER"), ({"library": "4.0.0+abc"}, "E_CONTRADICTION"),
                             ({"library": ""}, "E_CONTRADICTION")):
            self.assert_judged("FAIL", [code], lambda r, change=change: r["containers"][0].update(change))

    def test_the_exit_code_must_agree_with_the_report(self):
        self.assert_judged("FAIL", ["E_CONTRADICTION"], lambda r: r.update(tool_exit_code=1))


POST = "POST /quotes"


def fail(report, kind="ServerError", status=500, listed=True):
    """Add one failure, in the recorded checks and in Schemathesis's own summary."""
    report["failures"].append({"operation": POST, "type": kind, "check": "x", "title": kind, "message": "", "status": status,
                               "answer": "", "reproduce": "curl ..."})
    if listed:
        report["tool_report"]["failures"].append({"type": kind, "operations": [POST]})
        report["tool_report"]["exit_code"] = report["tool_exit_code"] = 1


class ApiTests(Case):
    form = "api"

    def test_server_errors_and_contract_violations_have_codes_of_their_own(self):
        self.assert_judged("FAIL", ["E_SERVER_ERROR"], fail)
        self.assert_judged("FAIL", ["E_CONTRACT"], lambda r: fail(r, "JsonSchemaError", 200))

    def test_refusing_invalid_requests_is_no_failure(self):
        verdict, _, counts = self.judge()
        self.assertEqual((verdict, counts["server_errors"]), ("PASS", 0))
        self.assertGreater(counts["refused"], 0)

    def test_a_server_error_that_nothing_reports_is_a_contradiction(self):
        self.assert_judged("FAIL", ["E_CONTRADICTION"], lambda r: r["operations"][POST]["negative"].update({"500": 1}))

    def test_an_application_that_did_not_start_or_ended_early_fails(self):
        self.assert_judged("FAIL", ["E_APP_NOT_STARTED"], lambda r: r["app"].update(app="did not answer", app_exit_code=3))
        self.assert_judged("FAIL", ["E_APP_DIED"], lambda r: r["app"].update(app_running_after=False, app_exit_code=1))
        self.assert_judged("BLOCKED", ["E_ADDRESS_IN_USE"], lambda r: r["app"].update(app="another process already answers at its address"))

    def test_a_description_without_requests_proves_nothing(self):
        self.assert_judged("FAIL", ["E_TESTS_NOT_RUN"], lambda r: r["operations"].pop(POST))
        for mode in ("positive", "negative"):
            self.assert_judged("FAIL", ["E_TESTS_NOT_RUN"], lambda r, mode=mode: r["operations"][POST].pop(mode))
        self.assert_judged("FAIL", ["E_TESTS_NOT_RUN"], lambda r: r.update(declared_operations=[]))
        self.assert_judged("FAIL", ["E_TESTS_NOT_RUN"], min_cases=100000)

    def test_a_missing_check_or_phase_fails(self):
        for name in lr.API_CHECKS:
            self.assert_judged("FAIL", ["E_TESTS_NOT_RUN"], lambda r, name=name: r["checks"].pop(name))
        self.assert_judged("FAIL", ["E_TESTS_NOT_RUN"], lambda r: r["tool_report"]["phases"].pop("fuzzing"))

    def test_a_run_that_was_cut_short_fails(self):
        self.assert_judged("FAIL", ["E_TOOL_FAILED"], lambda r: r.update(tool_report=None, tool_exit_code=2))
        self.assert_judged("FAIL", ["E_TOOL_FAILED"], lambda r: r["tool_report"].update(complete=False))
        self.assert_judged("FAIL", ["E_TOOL_FAILED"], lambda r: r["tool_report"].update(stop_reason="interrupted"))

    def test_exit_code_summary_and_recorded_checks_must_agree(self):
        self.assert_judged("FAIL", ["E_CONTRADICTION"], lambda r: r.update(tool_exit_code=1))
        self.assert_judged("FAIL", ["E_CONTRADICTION", "E_CONTRACT"], lambda r: fail(r, "JsonSchemaError", 200, listed=False))
        self.assert_judged("FAIL", ["E_CONTRADICTION", "E_SERVER_ERROR"], lambda r: (fail(r), r.update(tool_exit_code=0)))

    def test_exclusions_are_counted_and_must_match(self):
        def without(report):
            report["operations"].pop(POST)
        reason = {"reason": "not deployed yet"}
        verdict, codes, counts = self.judge(without, excluded=[{"operation": POST, **reason}])
        self.assertEqual((verdict, codes, counts["operations"], counts["excluded"]), ("PASS", set(), 1, 1))
        self.assert_judged("FAIL", ["E_EXCLUSION"], excluded=[{"operation": POST, **reason}])  # it was tested
        self.assert_judged("FAIL", ["E_EXCLUSION"], excluded=[{"operation": "GET /none", **reason}])
        self.assert_judged("FAIL", ["E_EXCLUSION", "E_TESTS_NOT_RUN"], without, excluded=[{"operation": POST}])
        check = {"check": "negative_data_rejection", **reason}
        self.assert_judged("FAIL", ["E_EXCLUSION"], excluded=[check])
        self.assert_judged("PASS", [], lambda r: r["checks"].pop("negative_data_rejection"), excluded=[check])


if __name__ == "__main__":
    unittest.main()
