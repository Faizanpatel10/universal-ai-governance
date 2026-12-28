"""test_results.py: what each supported result file means, and what must never pass as success.

The starting points are the files the real tools wrote for examples/test-integrity; each test
changes one thing in a copy held in memory. Small synthetic files are used where the samples have
no such case, and say so.
"""
import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import test_results as tr  # noqa: E402

SAMPLES = ROOT / "examples" / "test-integrity"
JUNIT = (SAMPLES / "python/records/tests-SPLIT-1.xml").read_text(encoding="utf-8")
MOCHA = (SAMPLES / "javascript/records/tests-PARCEL-1.report.json").read_text(encoding="utf-8")
TRX = (SAMPLES / "dotnet/records/tests-FEE-1.trx").read_text(encoding="utf-8")
REPORTS = {name: json.loads((SAMPLES / f"{name}/records/mutation-{claim}.report.json").read_text(encoding="utf-8"))
           for name, claim in (("python", "SPLIT-1"), ("javascript", "PARCEL-1"), ("dotnet", "FEE-1"))}
POLICIES = {name: json.loads((SAMPLES / name / "uag-profile.json").read_text(encoding="utf-8"))["testing"]["mutation"]
            for name in REPORTS}
PROPERTIES = json.loads((SAMPLES / "python/records/properties-SPLIT-1.report.json").read_text(encoding="utf-8"))
SUMS = "tests/test_splitbill.py::test_shares_add_up_to_the_total"


def codes(problems):
    return {code for code, _ in problems}


class TestReportTests(unittest.TestCase):
    def test_the_real_reports_are_read_with_every_test(self):
        for form, text, count in (("pytest-junit", JUNIT, 5), ("mocha-json", MOCHA, 4), ("vstest-trx", TRX, 3)):
            parsed = tr.read_tests(form, text)
            self.assertEqual((parsed["verdict"], parsed["counts"]["ran"], parsed["contradictions"]), ("OK", count, []), form)
            self.assertEqual(set(parsed["outcomes"].values()), {"ok"}, form)

    def test_a_file_of_another_kind_is_unsupported_not_empty(self):
        for form, text in (("pytest-junit", TRX), ("vstest-trx", JUNIT), ("mocha-json", JUNIT), ("pytest-junit", MOCHA),
                           ("pytest-junit", JUNIT.replace('name="pytest"', 'name="other runner"')),
                           ("jest-json", MOCHA), ("mocha-json", "{}"), ("vstest-trx", ""),
                           ("pytest-junit", '<!DOCTYPE x [<!ENTITY a "b">]>' + JUNIT)):
            with self.subTest(form=form, text=text[:30]), self.assertRaises(tr.Unsupported):
                tr.read_tests(form, text)

    def test_a_summary_that_differs_from_the_listed_tests_is_a_contradiction(self):
        for form, text, old, new in (("pytest-junit", JUNIT, 'tests="5"', 'tests="6"'),
                                     ("mocha-json", MOCHA, '"tests": 4', '"tests": 5'),
                                     ("vstest-trx", TRX, 'total="3"', 'total="4"')):
            self.assertIn(old, text)
            self.assertTrue(tr.read_tests(form, text.replace(old, new, 1))["contradictions"], form)

    def test_pytest_failures_errors_skips_and_expected_failures_stay_apart(self):
        # Synthetic, in pytest's layout.
        text = ('<testsuites><testsuite name="pytest" tests="5" failures="1" errors="1" skipped="2">'
                '<testcase classname="t" name="a"/><testcase classname="t" name="b"><failure/></testcase>'
                '<testcase classname="t" name="c"><error/></testcase>'
                '<testcase classname="t" name="d"><skipped type="pytest.skip"/></testcase>'
                '<testcase classname="t" name="e"><skipped type="pytest.xfail"/></testcase></testsuite></testsuites>')
        parsed = tr.read_tests("pytest-junit", text)
        self.assertEqual(parsed["outcomes"], {"t::a": "ok", "t::b": "FAIL", "t::c": "ERROR", "t::d": "skipped",
                                              "t::e": "expected failure"})
        self.assertEqual((parsed["verdict"], parsed["contradictions"]), ("FAILED", []))

    def test_only_skipped_or_no_tests_is_not_ok(self):
        # Synthetic, in the layout of each runner.
        empty = {"stats": {"tests": 0, "failures": 0, "pending": 0}, "tests": [], "passes": [], "failures": [], "pending": []}
        skipped = {"stats": {"tests": 1, "failures": 0, "pending": 1}, "tests": [{"fullTitle": "a"}], "passes": [],
                   "failures": [], "pending": [{"fullTitle": "a"}]}
        for report in (empty, skipped):
            self.assertEqual(tr.read_tests("mocha-json", json.dumps(report))["verdict"], "NO TESTS RAN")

    def test_a_failing_mocha_hook_is_a_failure(self):
        report = json.loads(MOCHA)
        report["failures"].append({"fullTitle": 'PARCEL-1 "before all" hook'})
        report["stats"]["failures"] = 1
        parsed = tr.read_tests("mocha-json", json.dumps(report))
        self.assertEqual((parsed["verdict"], parsed["counts"]["failures"], parsed["contradictions"]), ("FAILED", 1, []))

    def test_a_mocha_test_without_a_result_is_not_a_pass(self):
        report = json.loads(MOCHA)
        report["passes"].pop()
        parsed = tr.read_tests("mocha-json", json.dumps(report))
        self.assertEqual((parsed["verdict"], bool(parsed["contradictions"])), ("FAILED", True))

    def test_trx_skips_and_unknown_outcomes_are_not_passes(self):
        first = TRX.replace('outcome="Passed"', 'outcome="NotExecuted"', 1).replace('executed="3"', 'executed="2"')
        parsed = tr.read_tests("vstest-trx", first)
        self.assertEqual((parsed["counts"]["skipped"], parsed["contradictions"]), (1, []))
        odd = tr.read_tests("vstest-trx", TRX.replace('outcome="Passed"', 'outcome="Inconclusive"', 1))
        self.assertEqual(odd["verdict"], "FAILED")

    def test_two_tests_with_one_name_are_reported(self):
        report = json.loads(MOCHA)
        report["tests"][1]["fullTitle"] = report["tests"][0]["fullTitle"]
        found = tr.read_tests("mocha-json", json.dumps(report))["contradictions"]
        self.assertTrue(any("share a name" in text for text in found), found)


class MutationTests(unittest.TestCase):
    def judge(self, name, change=None, **policy):
        report = copy.deepcopy(REPORTS[name])
        if change:
            change(report)
        return tr.judge_mutation(report, {**POLICIES[name], **policy})

    def status(self, name, index, status, **extra):
        """A change that gives one Stryker mutant another status."""
        def change(report):
            entry = next(iter(report["tool_report"]["files"].values()))
            entry["mutants"][index].update(status=status, **extra)
        return change

    def killed_index(self, name):
        mutants = next(iter(REPORTS[name]["tool_report"]["files"].values()))["mutants"]
        return next(i for i, m in enumerate(mutants) if m["status"] == "Killed")

    def test_the_real_reports_pass_under_the_sample_policies(self):
        for name in REPORTS:
            verdict, problems, counts = self.judge(name)
            self.assertEqual((verdict, problems), (tr.PASS, []), name)
            self.assertGreaterEqual(counts["killed"], POLICIES[name]["min_mutants"], name)

    def test_a_survivor_fails_and_is_described(self):
        for status in ("Survived", "NoCoverage"):
            verdict, problems, _ = self.judge("javascript", self.status("javascript", self.killed_index("javascript"), status))
            self.assertEqual((verdict, codes(problems)), (tr.FAIL, {"E_MUTANT_SURVIVED"}), status)
        self.assertIn("src/parcels.ts:", problems[0][1])

    def test_an_unreviewed_equivalent_mutant_fails_too(self):
        verdict, problems, _ = self.judge("dotnet", reviewed=[])
        self.assertEqual((verdict, codes(problems)), (tr.FAIL, {"E_MUTANT_SURVIVED"}))
        self.assertIn("'fee > Cap' -> 'fee >= Cap'", problems[0][1])

    def test_a_timeout_is_inconclusive_and_never_a_detection(self):
        verdict, problems, counts = self.judge("javascript", reviewed=[])
        self.assertEqual((verdict, codes(problems), len(problems)), (tr.INCONCLUSIVE, {"E_INCONCLUSIVE"}, 2))
        self.assertEqual((counts["killed"], counts["timeout"]), (11, 2))
        self.assertLess(self.judge("javascript")[2]["detected_percent"], 100)

    def test_runtime_errors_and_unknown_statuses_are_inconclusive(self):
        for status in ("RuntimeError", "Pending", "SomethingNew"):
            verdict, problems, _ = self.judge("dotnet", self.status("dotnet", self.killed_index("dotnet"), status))
            self.assertEqual((verdict, codes(problems)), (tr.INCONCLUSIVE, {"E_INCONCLUSIVE"}), status)

    def test_only_the_tools_own_filter_may_ignore_a_mutant(self):
        change = self.status("dotnet", self.killed_index("dotnet"), "Ignored", statusReason="Ignored via code comment.")
        verdict, problems, counts = self.judge("dotnet", change)
        self.assertEqual((verdict, codes(problems)), (tr.FAIL, {"E_IGNORED"}))
        self.assertEqual(counts["ignored"], 2)  # the sample's own filtered mutant is still counted

    def test_a_comment_that_hides_python_code_is_reported(self):
        verdict, problems, _ = self.judge("python", lambda r: r.update(suppressions=["splitbill.py:11"]))
        self.assertEqual((verdict, codes(problems)), (tr.FAIL, {"E_IGNORED"}))

    def test_a_review_must_name_one_mutant_in_that_state_with_a_reason(self):
        real = POLICIES["dotnet"]["reviewed"][0]
        killed = {"file": "LateFees/LateFee.cs", "original": "daysLate <= GraceDays", "replacement": "daysLate < GraceDays",
                  "as": "equivalent", "reason": "claimed"}
        for entry in ({**real, "reason": " "}, {**real, "as": "fine"}, {**real, "replacement": "fee == Cap"},
                      {**real, "as": "timeout"}, {**real, "line": 1}):
            verdict, problems, _ = self.judge("dotnet", reviewed=[entry])
            self.assertEqual((verdict, codes(problems)), (tr.FAIL, {"E_REVIEW", "E_MUTANT_SURVIVED"}), entry)
        self.assertEqual(codes(self.judge("dotnet", reviewed=[real, killed])[1]), {"E_REVIEW"})

    def test_too_few_mutants_or_an_untouched_file_fail(self):
        self.assertEqual(codes(self.judge("python", min_mutants=22)[1]), {"E_NO_MUTANTS"})
        self.assertEqual(codes(self.judge("python", files=["splitbill.py", "other.py"])[1]), {"E_NO_MUTANTS"})
        verdict, problems, _ = self.judge("dotnet", lambda r: r.update(tool_report={"files": {}}), files=[], min_mutants=0, reviewed=[])
        self.assertEqual((verdict, codes(problems)), (tr.FAIL, {"E_NO_MUTANTS"}))

    def test_a_failed_tool_or_a_blocked_run_is_not_a_result(self):
        self.assertEqual(codes(self.judge("javascript", lambda r: r.update(tool_exit_code=1))[1]), {"E_TOOL_FAILED"})
        verdict, problems, _ = tr.judge_mutation({"blocked": "node is not installed"}, {})
        self.assertEqual((verdict, codes(problems)), (tr.BLOCKED, {"E_TOOL_UNAVAILABLE"}))

    def test_mutmut_exit_codes_and_its_own_totals_must_agree(self):
        def set_code(code, **stats):
            def change(report):
                meta = report["tool_report"]["files"]["splitbill.py"]
                meta["exit_code_by_key"][next(iter(meta["exit_code_by_key"]))] = code
                report["tool_report"]["stats"].update(stats)
            return change
        self.assertEqual(codes(self.judge("python", set_code(0))[1]), {"E_CONTRADICTION", "E_MUTANT_SURVIVED"})
        self.assertEqual(self.judge("python", set_code(0, killed=20, survived=1))[0], tr.FAIL)
        # An internal error of pytest: Mutmut counts it as killed, no assertion failed.
        self.assertEqual(self.judge("python", set_code(3))[0], tr.INCONCLUSIVE)
        self.assertEqual(self.judge("python", set_code(36, killed=20, timeout=1))[0], tr.INCONCLUSIVE)
        self.assertEqual(self.judge("python", set_code(-11, killed=20, segfault=1))[0], tr.INCONCLUSIVE)

    def test_unusable_reports_are_refused(self):
        for text in ("", "[]", "{}", '{"schema": "uag-mutation-report/1", "tool": "stryker-js"}',
                     json.dumps({**REPORTS["dotnet"], "tool": "other"})):
            with self.assertRaises(tr.Unsupported):
                tr.judge("mutation", text, {})


class PropertyTests(unittest.TestCase):
    def judge(self, change=None, code=0, **policy):
        report = copy.deepcopy(PROPERTIES)
        report["tool_exit_code"] = code
        if change:
            report["properties"][SUMS].update(change)
        return tr.judge_properties(report, {"min_examples": 100, "required": [SUMS], **policy})

    def test_the_real_report_passes(self):
        verdict, problems, counts = self.judge()
        self.assertEqual((verdict, problems, counts["properties"], counts["examples_passed"]), (tr.PASS, [], 4, 400))

    def test_a_failing_property_shows_its_example(self):
        failed = {"failed": 3, "outcome": "failed", "counterexample": "f(\n    total=1,\n)"}
        verdict, problems, _ = self.judge(failed, code=1)
        self.assertEqual((verdict, problems), (tr.FAIL, [("E_PROPERTY_FAILED", f"{SUMS}: f( total=1, )")]))

    def test_an_exit_code_that_hides_or_invents_a_failure_is_a_contradiction(self):
        self.assertIn("E_CONTRADICTION", codes(self.judge({"failed": 1, "outcome": "failed"}, code=0)[1]))
        self.assertEqual(codes(self.judge(code=1)[1]), {"E_CONTRADICTION"})
        self.assertEqual(codes(self.judge(code=2)[1]), {"E_TOOL_FAILED"})

    def test_too_few_examples_are_inconclusive(self):
        verdict, problems, _ = self.judge({"passed": 3, "gave_up": 97})
        self.assertEqual((verdict, codes(problems)), (tr.INCONCLUSIVE, {"E_INCONCLUSIVE"}))

    def test_skipped_missing_or_no_properties_fail(self):
        self.assertEqual(codes(self.judge({"outcome": "skipped"})[1]), {"E_TESTS_NOT_RUN"})
        self.assertEqual(codes(self.judge(required=["tests/x.py::gone"])[1]), {"E_TESTS_NOT_RUN"})
        self.assertEqual(tr.judge_properties({**PROPERTIES, "properties": {}}, {})[0], tr.FAIL)


if __name__ == "__main__":
    unittest.main()
