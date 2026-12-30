"""Judging enforcement reports: what may not count as a pass. The reports are hand-made fixtures."""
import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import enforcement_results as er  # noqa: E402
import fixtures  # noqa: E402

DIGEST = "ab" * 32
SECTION = fixtures.ENFORCEMENT
EXCEPTIONS = [{"check": "static", "rule": "python-command", "file": "a.py", "line": "run(x)"},
              {"check": "secrets", "rule": "generic-api-key", "file": "lock.json", "value": DIGEST, "context": "api.js"}]


def finding(rule="python-command", file="a.py", exception=None, **extra):
    return {"rule": rule, "file": file, "line": 3, "exception": exception, "message": "text", "commit": "", **extra}


class Case(unittest.TestCase):
    def setUp(self):
        self.report, self.section = fixtures.enforcement_report(), copy.deepcopy(SECTION)

    def codes(self):
        self.verdict, problems, self.counts = er.judge(self.report, self.section)
        return sorted({code for code, _ in problems})

    def assert_judged(self, verdict, *codes):
        self.assertEqual((self.codes(), self.verdict), (sorted(codes), verdict))


class IsolationTests(Case):
    def test_a_report_that_does_not_say_it_was_isolated_is_blocked(self):
        for value in ("not isolated", None, ""):
            with self.subTest(value=value):
                self.report["network"] = value
                self.assert_judged("BLOCKED", "E_NOT_ISOLATED")
        del self.report["network"]
        self.assert_judged("BLOCKED", "E_NOT_ISOLATED")

    def test_a_profile_with_values_of_other_types_or_unsafe_numbers_is_refused(self):
        for change in ({"superpowers": "yes"}, {"specification_workflows": "openspec"}, {"enforcement": {**SECTION, "approvers": "owner"}}):
            with self.subTest(change=change), tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / er.PROFILE
                path.write_text(json.dumps({"enforcement": SECTION}))
                self.assertEqual(er.load(tmp)[1], [])
                path.write_text(json.dumps({"enforcement": SECTION, **change}))
                self.assertEqual([code for code, _ in er.load(tmp)[1]], ["E_PROFILE"])
                self.assertTrue(er.required(tmp))

    def test_a_refused_document_blocks_the_policy_check(self):
        self.report["checks"]["policy"] = {"refused": "number: records/a.json"}
        self.assert_judged("BLOCKED", "E_INPUT_REFUSED")


class StaticTests(Case):
    def test_a_complete_clean_report_passes_with_its_numbers(self):
        self.assert_judged("PASS")
        self.assertEqual((self.counts["static_files"], self.counts["secrets_commits"], self.counts["policy_violations"]), (1, 2, 0))

    def test_a_finding_fails(self):
        self.report["checks"]["static"]["results"] = [finding()]
        self.report["checks"]["policy"]["told"]["static"] = "FAIL"
        self.assert_judged("FAIL", "E_FINDING")

    def test_an_unscanned_file_a_scan_error_or_a_silent_rule_block(self):
        for change, code in (({"scanned": []}, "E_SCAN_INCOMPLETE"), ({"errors": ["Syntax error"]}, "E_SCAN_INCOMPLETE"),
                             ({"control": list(er.STATIC_RULES[1:])}, "E_TOOL_FAILED"), ({"exit_code": 7}, "E_TOOL_FAILED")):
            with self.subTest(change=change):
                self.setUp()
                self.report["checks"]["static"].update(change)
                self.report["checks"]["policy"]["told"]["static"] = "BLOCKED"
                self.assert_judged("BLOCKED", code)

    def test_nothing_to_scan_is_no_pass(self):
        self.report["checks"]["static"].update(expected_files=[], scanned=[])
        self.report["checks"]["policy"]["told"]["static"] = "FAIL"
        self.assert_judged("FAIL", "E_ZERO_RESULT")

    def test_exit_code_0_over_findings_is_a_contradiction(self):
        self.report["checks"]["static"].update(exit_code=0)
        self.report["checks"]["policy"]["told"]["static"] = "FAIL"
        self.assert_judged("FAIL", "E_CONTRADICTION")

    def test_an_exception_must_belong_to_the_finding_and_be_used(self):
        self.section["exceptions"] = EXCEPTIONS[:1]
        self.report["checks"]["static"]["results"] = [finding(exception=0)]
        self.assert_judged("PASS")
        self.assertEqual((self.counts["static_findings"], self.counts["static_excepted"]), (0, 1))
        for results, codes in (([], ["E_EXCEPTION"]), ([finding(exception=0), finding(file="b.py", exception=0)], ["E_CONTRADICTION"]),
                               ([finding(exception=0), finding(exception=1)], ["E_CONTRADICTION"])):
            with self.subTest(results=results):
                self.report["checks"]["static"]["results"] = results
                status, problems, _ = er.judge_check("static", self.report["checks"]["static"], self.section)
                self.assertEqual((status, [code for code, _ in problems]), ("FAIL", codes))


class SecretTests(Case):
    def scan(self, number, **change):
        self.report["checks"]["secrets"]["scans"][number].update(change)

    def test_a_secret_fails_in_files_and_in_history(self):
        for number in (0, 1):
            with self.subTest(scan=number):
                self.setUp()
                self.scan(number, findings=[finding("github-pat", "a.txt", commit="c" * 40)])
                self.report["checks"]["policy"]["told"]["secrets"] = "FAIL"
                self.assert_judged("FAIL", "E_SECRET")

    def test_a_scan_that_proves_nothing_is_no_pass(self):
        for change, verdict, code in (({"errors": ["ERR no repository"]}, "BLOCKED", "E_SCAN_INCOMPLETE"),
                                      ({"exit_code": 1}, "BLOCKED", "E_TOOL_FAILED"), ({"control": False}, "BLOCKED", "E_TOOL_FAILED"),
                                      ({"exit_code": 0}, "FAIL", "E_CONTRADICTION"), ({"scanned": 0}, "FAIL", "E_ZERO_RESULT")):
            with self.subTest(change=change):
                self.setUp()
                self.scan(1, **change)
                self.report["checks"]["policy"]["told"]["secrets"] = verdict
                self.assert_judged(verdict, code)

    def test_a_history_that_cannot_be_read_is_blocked_however_far_the_scan_got(self):
        for scanned in (-1, 0, 1):
            with self.subTest(scanned=scanned):
                self.setUp()
                self.scan(1, errors=["fatal: unable to read an object"], control=False, scanned=scanned)
                self.report["checks"]["policy"]["told"]["secrets"] = "BLOCKED"
                self.assert_judged("BLOCKED", "E_SCAN_INCOMPLETE", "E_TOOL_FAILED")

    def test_the_history_is_needed_only_if_the_profile_says_so(self):
        del self.report["checks"]["secrets"]["scans"][1]
        self.report["checks"]["policy"]["told"]["secrets"] = "BLOCKED"
        self.assert_judged("BLOCKED", "E_SCAN_INCOMPLETE")
        self.section["checks"]["secrets"]["history"] = False
        self.report["checks"]["policy"]["told"]["secrets"] = "PASS"
        self.assert_judged("PASS")


class PolicyTests(Case):
    def test_a_violation_fails_with_its_code(self):
        self.report["checks"]["policy"].update(exit_code=1, report=[{"namespace": "main", "successes": 5, "failures": [
            {"msg": "secrets is mandatory", "metadata": {"code": "E_CONTROL", "query": "data.main.deny_missing_control"}}]}])
        self.assert_judged("FAIL", "E_POLICY")
        self.assertIn("E_CONTROL: secrets is mandatory", er.judge(self.report, self.section)[1][0][1])

    def test_a_policy_that_only_repeats_a_blocked_scan_stays_blocked(self):
        failure = {"msg": "the mandatory check 'static' is BLOCKED", "metadata": {"code": "E_BLOCKED_CHECK"}}
        self.report["checks"]["static"] = {"blocked": "ENF-18 is unavailable"}
        self.report["checks"]["policy"].update(exit_code=1, report=[{"namespace": "main", "failures": [failure]}],
                                               told={"static": "BLOCKED", "secrets": "PASS"})
        self.assert_judged("BLOCKED", "E_CHECK_BLOCKED", "E_TOOL_UNAVAILABLE")

    def test_an_evaluation_that_proves_nothing_is_no_pass(self):
        for change, verdict, code in (({"control": list(er.POLICY_RULES[1:])}, "BLOCKED", "E_TOOL_FAILED"),
                                      ({"exit_code": 2}, "BLOCKED", "E_TOOL_FAILED"), ({"report": None}, "BLOCKED", "E_TOOL_FAILED"),
                                      ({"report": []}, "FAIL", "E_ZERO_RESULT"), ({"documents": []}, "FAIL", "E_ZERO_RESULT"),
                                      ({"exit_code": 1}, "FAIL", "E_CONTRADICTION"),
                                      ({"report": [{"namespace": "main", "warnings": [{}]}]}, "FAIL", "E_CONTRADICTION")):
            with self.subTest(change=change):
                self.setUp()
                self.report["checks"]["policy"].update(change)
                self.assert_judged(verdict, code)

    def test_policies_that_were_told_other_results_are_a_contradiction(self):
        self.report["checks"]["policy"]["told"]["secrets"] = "FAIL"
        self.assert_judged("FAIL", "E_CONTRADICTION")


class WholeReportTests(Case):
    def test_a_missing_or_blocked_check_is_no_pass(self):
        del self.report["checks"]["secrets"]
        self.report["checks"]["policy"]["told"]["secrets"] = "FAIL"
        self.assert_judged("FAIL", "E_CHECK_MISSING")
        self.report["checks"]["secrets"] = {"blocked": "ENF-19 is unavailable"}
        self.report["checks"]["policy"]["told"]["secrets"] = "BLOCKED"
        self.assert_judged("BLOCKED", "E_TOOL_UNAVAILABLE")

    def test_an_incomplete_entry_blocks_instead_of_crashing(self):
        self.report["checks"]["static"] = {"exit_code": 0}
        self.report["checks"]["policy"]["told"]["static"] = "BLOCKED"
        self.assert_judged("BLOCKED", "E_TOOL_FAILED")

    def test_only_the_profile_decides_what_does_not_apply(self):
        self.report["checks"]["static"] = {"not_applicable": "says the report"}
        self.report["checks"]["policy"]["told"]["static"] = "FAIL"
        self.assert_judged("FAIL", "E_CONTRADICTION")
        self.section["checks"]["static"] = {"mandatory": False, "reason": "texts only"}
        self.report["checks"]["policy"]["told"]["static"] = "NOT_APPLICABLE"
        self.assert_judged("PASS")
        self.assertEqual(self.counts["static"], "NOT_APPLICABLE")
        self.report["checks"]["static"] = fixtures.enforcement_report()["checks"]["static"]
        self.report["checks"]["policy"]["told"]["static"] = "FAIL"
        self.assert_judged("FAIL", "E_CONTRADICTION")

    def test_a_check_the_profile_does_not_mention_and_the_policy_check_are_mandatory(self):
        self.assertTrue(er.mandatory({"checks": {}}, "static"))
        self.assertTrue(er.mandatory({"checks": {"policy": {"mandatory": False}}}, "policy"))

    def test_fail_outranks_blocked(self):
        self.report["checks"]["static"]["errors"] = ["x"]
        self.report["checks"]["secrets"]["scans"][0]["findings"] = [finding("github-pat", "a.txt")]
        self.report["checks"]["policy"]["told"] = {"static": "BLOCKED", "secrets": "FAIL"}
        self.assert_judged("FAIL", "E_SCAN_INCOMPLETE", "E_SECRET")

    def test_an_unsupported_claim_fails_a_staged_run(self):
        self.report["claims"] = {"claims/a.json": ["E_STALE"], "claims/b.json": []}
        self.assert_judged("FAIL", "E_CLAIM")

    def test_another_kind_of_report_is_refused(self):
        for report in ([], {"schema": "other"}, {"schema": er.SCHEMA}):
            with self.assertRaises(er.Unsupported):
                er.judge(report, self.section)

    def test_evidence_must_be_of_the_whole_project_and_of_todays_rules(self):
        def codes():
            return [code for code, _ in er.judge_evidence(self.report, self.section)[1]]
        self.assertEqual(codes(), [])
        self.report["scope"] = "staged"
        self.assertEqual(codes(), ["E_NO_EVIDENCE"])
        self.report.update(scope="project", configuration="0" * 64)
        self.assertEqual(codes(), ["E_STALE"])


class ProfileTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.project = Path(tmp.name)

    def load(self, text):
        (self.project / er.PROFILE).write_text(text)
        section, problems = er.load(self.project)
        return section, [code for code, _ in problems]

    def test_a_project_without_the_section_does_not_use_enforcement(self):
        self.assertEqual((er.load(self.project), er.required(self.project)), ((None, []), False))
        self.assertEqual(self.load("{}"), (None, []))
        self.assertFalse(er.required(self.project))

    def test_an_unreadable_profile_never_switches_enforcement_off(self):
        for text in ("{", "[]", '{"enforcement": null}', '{"enforcement": {"checks": []}}', '{"enforcement": {"checks": {"static": true}}}'):
            with self.subTest(text=text):
                self.assertEqual(self.load(text), (None, ["E_PROFILE"]))
                self.assertTrue(er.required(self.project))

    def test_an_exception_names_one_exact_place(self):
        def problems(entry):
            return self.load(json.dumps({"enforcement": {"checks": {}, "exceptions": [entry]}}))[1]
        for entry in EXCEPTIONS:
            self.assertEqual(problems(entry), [])
            for key in entry:
                with self.subTest(without=key, check=entry["check"]):
                    self.assertEqual(problems({k: v for k, v in entry.items() if k != key}), ["E_EXCEPTION"])
        for value in ("changeme-please", DIGEST[:-1], DIGEST.upper(), ".*"):
            with self.subTest(value=value):
                self.assertEqual(problems({**EXCEPTIONS[1], "value": value}), ["E_EXCEPTION"])
        self.assertEqual(problems({**EXCEPTIONS[0], "check": "policy"}), ["E_EXCEPTION"])
        self.assertEqual(self.load('{"enforcement": {"checks": {}, "exceptions": {}}}')[1], ["E_EXCEPTION"])

    def test_the_configuration_digest_follows_policies_rules_and_pins(self):
        for name in er.CONFIGURATION:
            (self.project / name).parent.mkdir(parents=True, exist_ok=True)
        (self.project / er.POLICIES).mkdir()
        (self.project / f"{er.GROUP}/rules").mkdir()
        seen = set()
        for name in (f"{er.POLICIES}/a.rego", er.RULES, er.CONFIGURATION[2]):
            for text in ("one", "two"):
                (self.project / er.CONFIGURATION[2]).touch()
                (self.project / name).write_text(text)
                seen.add(er.configuration_digest(self.project))
        self.assertEqual(len(seen), 6)


if __name__ == "__main__":
    unittest.main()
