"""The completion-claim gate must reject each kind of unsupported claim and accept a genuine one.

Every test works on a throwaway copy of examples/verification-demo, whose records were produced
by a real red-green run (see its README).
"""
import io
import json
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import check_completion as gate  # noqa: E402

DEMO = ROOT / "examples" / "verification-demo"
TESTS = ["python3", "-m", "unittest", "-v", "test_slug"]


class GateCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.project = Path(tmp.name) / "demo"
        shutil.copytree(DEMO, self.project, ignore=shutil.ignore_patterns("__pycache__"))
        self.claim = json.loads((self.project / "claims" / "DEMO-1.json").read_text())

    def write(self, name, text):
        (self.project / name).write_text(text, encoding="utf-8")

    def record(self, out, command=TESTS, requirement="DEMO-1"):
        with redirect_stdout(io.StringIO()):
            return gate.run(self.project, requirement, out, command)

    def verdict(self, **changes):
        claim = dict(self.claim, **changes)
        path = self.project / "claims" / "under-test.json"
        path.write_text(json.dumps(claim))
        verdict, problems, _ = gate.check(self.project, path)
        return verdict, {code for code, _ in problems}

    def assert_rejected(self, code, **changes):
        verdict, codes = self.verdict(**changes)
        self.assertEqual(verdict, "REJECTED", codes)
        self.assertIn(code, codes)


class GenuineClaimTests(GateCase):
    def test_the_recorded_red_green_claim_is_accepted(self):
        self.assertEqual(self.verdict(), ("ACCEPTED", set()))

    def test_a_fresh_passing_run_is_accepted_and_the_cli_agrees(self):
        self.assertEqual(self.record("again"), 0)
        self.assertEqual(self.verdict(evidence=["records/again.json"])[0], "ACCEPTED")
        claim = self.project / "claims" / "DEMO-1.json"
        with redirect_stdout(io.StringIO()) as out:
            self.assertEqual(gate.main(["check", "--project", str(self.project), str(claim)]), 0)
        self.assertTrue(out.getvalue().startswith("ACCEPTED DEMO-1"))


class MissingEvidenceTests(GateCase):
    def test_no_evidence_is_rejected(self):
        self.assert_rejected("E_NO_EVIDENCE", evidence=[])

    def test_an_absent_record_is_rejected(self):
        self.assert_rejected("E_NO_EVIDENCE", evidence=["records/never-run.json"])

    def test_a_deleted_log_is_rejected(self):
        (self.project / "records" / "green-DEMO-1.log").unlink()
        self.assert_rejected("E_NO_EVIDENCE")

    def test_an_altered_log_is_rejected(self):
        log = self.project / "records" / "green-DEMO-1.log"
        log.write_text(log.read_text().replace("Ran 4 tests", "Ran 5 tests"))
        self.assert_rejected("E_NO_EVIDENCE")

    def test_evidence_outside_the_project_is_rejected(self):
        self.assert_rejected("E_NO_EVIDENCE", evidence=["../outside.json"])


class FailedCommandTests(GateCase):
    def test_a_failing_run_is_rejected(self):
        self.write("slug.py", "def slugify(text):\n    return text.lower()\n")
        self.assertEqual(self.record("broken"), 1)
        self.assert_rejected("E_COMMAND_FAILED", evidence=["records/broken.json"])

    def test_a_command_that_runs_no_tests_is_rejected(self):
        self.assertNotEqual(self.record("none", TESTS[:-1] + ["-k", "no_such_test", "test_slug"]), 0)
        verdict, codes = self.verdict(evidence=["records/none.json"])
        self.assertEqual(verdict, "REJECTED")
        self.assertTrue({"E_COMMAND_FAILED", "E_TESTS_NOT_RUN"} <= codes, codes)


class ContradictionTests(GateCase):
    def test_recorded_counts_that_differ_from_the_log_are_rejected(self):
        path = self.project / "records" / "green-DEMO-1.json"
        record = json.loads(path.read_text())
        record["tests"]["counts"]["ran"] = 5
        path.write_text(json.dumps(record))
        self.assert_rejected("E_CONTRADICTION")

    def test_claimed_counts_that_differ_from_the_evidence_are_rejected(self):
        self.assert_rejected("E_CONTRADICTION", tests={"ran": 5, "passed": 5, "failed": 0, "skipped": 0})

    def test_a_forged_exit_code_that_contradicts_the_log_is_rejected(self):
        red = json.loads((self.project / "records" / "red-DEMO-1.json").read_text())
        red.update(exit_code=0, project_digest=gate.project_digest(self.project))
        red["project_digest_after"] = red["project_digest"]
        (self.project / "records" / "forged.json").write_text(json.dumps(red))
        self.assert_rejected("E_CONTRADICTION", evidence=["records/forged.json"])


class UnexecutedTestTests(GateCase):
    def test_a_run_of_only_some_required_tests_is_rejected(self):
        self.assertEqual(self.record("partial", TESTS[:-1] + ["test_slug.SlugifyTests.test_lowercases_words"]), 0)
        self.assert_rejected("E_TESTS_NOT_RUN", evidence=["records/partial.json"])

    def test_a_skipped_required_test_is_rejected(self):
        text = (self.project / "test_slug.py").read_text()
        self.write("test_slug.py", text.replace("    def test_only_separators",
                                                "    @unittest.skip('later')\n    def test_only_separators"))
        self.assertEqual(self.record("skipping"), 0)
        self.assert_rejected("E_TESTS_NOT_RUN", evidence=["records/skipping.json"])

    def test_a_skipped_extra_test_is_rejected_although_every_required_test_passed(self):
        text = (self.project / "test_slug.py").read_text()
        self.write("test_slug.py", text.replace("    def test_only_separators",
                                                "    @unittest.skip('later')\n    def test_extra(self):\n        pass\n\n"
                                                "    def test_only_separators"))
        self.assertEqual(self.record("extra"), 0)
        verdict, codes = self.verdict(evidence=["records/extra.json"], tests=None)
        self.assertEqual((verdict, codes), ("REJECTED", {"E_TESTS_NOT_RUN"}))


class StaleEvidenceTests(GateCase):
    def test_changing_the_code_after_the_run_makes_the_evidence_stale(self):
        self.write("slug.py", (self.project / "slug.py").read_text() + "\n# changed\n")
        self.assert_rejected("E_STALE")

    def test_changing_records_or_claims_does_not(self):
        (self.project / "records" / "note.txt").write_text("not project code")
        self.assertEqual(self.verdict()[0], "ACCEPTED")


class UnsupportedClaimTests(GateCase):
    def test_an_unapproved_requirement_is_rejected(self):
        self.assert_rejected("E_UNSUPPORTED_CLAIM", requirement="DEMO-9")

    def test_an_unknown_claim_wording_is_rejected(self):
        self.assert_rejected("E_UNSUPPORTED_CLAIM", status="should work")

    def test_evidence_recorded_for_another_requirement_is_rejected(self):
        self.assertEqual(self.record("other", requirement="DEMO-2"), 0)
        self.assert_rejected("E_OTHER_REQUIREMENT", evidence=["records/other.json"])

    def test_a_red_green_claim_without_a_failing_run_is_rejected(self):
        self.assert_rejected("E_NO_FAILING_FIRST", red_evidence=None)

    def test_a_passing_run_is_not_a_red_run(self):
        self.assert_rejected("E_NO_FAILING_FIRST", red_evidence="records/green-DEMO-1.json")


class CliTests(GateCase):
    def test_unreadable_claim_exits_2(self):
        self.write("claims/bad.json", "{not json")
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            code = gate.main(["check", "--project", str(self.project), str(self.project / "claims" / "bad.json")])
        self.assertEqual(code, 2)

    def test_rejection_exits_1_and_names_the_reason(self):
        self.write("slug.py", (self.project / "slug.py").read_text() + "\n")
        with redirect_stdout(io.StringIO()) as out:
            code = gate.main(["check", "--project", str(self.project), str(self.project / "claims" / "DEMO-1.json")])
        self.assertEqual(code, 1)
        self.assertIn("E_STALE", out.getvalue())



SAMPLES = ROOT / "examples" / "test-integrity"


class RecordTests(GateCase):
    """What the records alone say. check runs the tests as well, which would hide that one of these no longer works."""

    def test_consistent_records_are_reported_as_history(self):
        with redirect_stdout(io.StringIO()) as out:
            code = gate.main(["check", "--recorded", "--project", str(self.project), str(self.project / "claims/DEMO-1.json")])
        self.assertEqual((code, out.getvalue().split()[0]), (3, "CONSISTENT"))

    def test_another_program_supports_no_claim(self):
        path = self.project / "records/green-DEMO-1.json"
        record = json.loads(path.read_text())
        for program in ("cat", "./python3", ".venv/bin/python3"):
            path.write_text(json.dumps({**record, "command": [program, "-m", "unittest", "-v"]}))
            verdict, problems, _ = gate.recorded(self.project, self.project / "claims/DEMO-1.json")
            self.assertEqual((verdict, [code for code, _ in problems]), ("REJECTED", ["E_OBSERVATION"]), program)


class ResultFileCase(unittest.TestCase):
    """A copy of a recorded real run and its claim."""

    def sample(self, language, claim, samples=SAMPLES):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.project = Path(tmp.name) / language
        shutil.copytree(samples / language, self.project)
        self.claim = self.project / "claims" / f"{claim}.json"
        return self.project

    def edit(self, name, change):
        path = self.project / name
        data = json.loads(path.read_text(encoding="utf-8"))
        change(data)
        path.write_text(json.dumps(data), encoding="utf-8")

    def resign(self):
        """Make every record fit the changed project and result files, as a forger could."""
        for path in (self.project / "records").glob("*.json"):
            record = json.loads(path.read_text(encoding="utf-8"))
            if record.get("schema") == gate.SCHEMA:
                record["project_digest"] = record["project_digest_after"] = gate.project_digest(self.project)
                if record.get("results"):
                    record["results"]["sha256"] = gate.sha256((self.project / record["results"]["file"]).read_bytes())
                path.write_text(json.dumps(record), encoding="utf-8")

    def codes(self):
        """What is wrong with the records. If nothing is, that alone still accepts no claim: the tools are not here."""
        verdict, problems, _ = gate.recorded(self.project, self.claim)
        self.assertEqual(verdict, "REJECTED" if problems else "CONSISTENT")
        if not problems:
            self.assertEqual(gate.check(self.project, self.claim)[0], "BLOCKED")
        return {code for code, _ in problems}


class ResultFileTests(ResultFileCase):
    """Claims backed by machine-readable results of the test tools."""

    def test_the_recorded_claims_of_all_three_languages_are_accepted(self):
        for language, claim in (("python", "SPLIT-1"), ("javascript", "PARCEL-1"), ("dotnet", "FEE-1")):
            self.sample(language, claim)
            self.assertEqual(self.codes(), set(), language)

    def test_the_new_report_decides_and_not_the_recorded_one(self):
        """The framework's tools are replaced by labelled stand-ins that report what they are told to."""
        self.sample("dotnet", "FEE-1")
        tests = json.loads((self.project / "records/tests-FEE-1.json").read_text())["tests"]["outcomes"]
        counts = json.loads(self.claim.read_text())["mutation"]
        name = min(tests)
        for new_tests, new_counts, codes, verdict in (
                (tests, counts, (0, 0), "ACCEPTED"), (tests, {**counts, "killed": counts["killed"] - 1}, (0, 0), "REJECTED"), (tests, counts, (0, 1), "REJECTED"),
                (tests, counts, (1, 0), "REJECTED"), ({**tests, name: "FAIL"}, counts, (0, 0), "REJECTED"), ({**tests, "T.new": "ok"}, counts, (0, 0), "REJECTED"),
                ({k: v for k, v in tests.items() if k != name}, counts, (0, 0), "REJECTED"), ({}, counts, (0, 0), "REJECTED")):
            def tool(project, record, ran, cache, tmp):
                return (codes[0], new_tests, "", None) if ran["action"] == "tests" else (codes[1], {}, "", new_counts)
            with mock.patch.object(gate, "tool_again", tool):
                self.assertEqual(gate.check(self.project, self.claim, self.project)[0], verdict)

    def test_a_missing_or_altered_result_file_is_no_evidence(self):
        self.sample("dotnet", "FEE-1")
        report = self.project / "records/mutation-FEE-1.report.json"
        report.write_text(report.read_text().replace('"Survived"', '"Killed"'))
        self.assertEqual(self.codes(), {"E_NO_EVIDENCE", "E_CHECK_MISSING"})
        report.unlink()
        self.assertEqual(self.codes(), {"E_NO_EVIDENCE", "E_CHECK_MISSING"})

    def test_a_required_check_that_is_not_cited_is_missing(self):
        self.sample("python", "SPLIT-1")
        self.edit("claims/SPLIT-1.json", lambda c: c["evidence"].remove("records/properties-SPLIT-1.json"))
        self.assertEqual(self.codes(), {"E_CHECK_MISSING"})

    def test_a_surviving_mutant_rejects_the_claim_even_with_exit_code_0(self):
        self.sample("dotnet", "FEE-1")
        self.edit("uag-profile.json", lambda p: p["testing"]["mutation"].update(reviewed=[]))
        self.resign()
        self.assertEqual(self.codes(), {"E_MUTANT_SURVIVED", "E_CONTRADICTION"})

    def test_a_report_must_fit_the_exit_code_it_was_recorded_with(self):
        self.sample("dotnet", "FEE-1")
        self.edit("records/mutation-FEE-1.json", lambda r: r.update(exit_code=3))
        details = [detail for code, detail in gate.check(self.project, self.claim)[1] if code == "E_CONTRADICTION"]
        self.assertEqual(["the report is PASS, but the exit code is 3" in d for d in details], [True], details)

    def test_an_unreviewed_timeout_rejects_the_claim(self):
        self.sample("javascript", "PARCEL-1")
        self.edit("uag-profile.json", lambda p: p["testing"]["mutation"].update(reviewed=[]))
        self.resign()
        self.assertIn("E_INCONCLUSIVE", self.codes())

    def test_changing_the_policy_makes_the_evidence_stale(self):
        self.sample("javascript", "PARCEL-1")
        self.edit("uag-profile.json", lambda p: p["testing"]["mutation"].update(min_mutants=1))
        self.assertEqual(self.codes(), {"E_STALE"})

    def test_claimed_mutation_counts_must_match(self):
        self.sample("dotnet", "FEE-1")
        self.edit("claims/FEE-1.json", lambda c: c["mutation"].update(survived=0))
        self.assertEqual(self.codes(), {"E_CONTRADICTION"})

    def test_an_unavailable_tool_rejects_the_claim(self):
        self.sample("javascript", "PARCEL-1")
        (self.project / "records/mutation-PARCEL-1-locked.report.json").write_text('{"blocked": "node is not installed"}')
        self.resign()
        self.assertEqual(self.codes(), {"E_TOOL_UNAVAILABLE", "E_CHECK_MISSING"})

    def test_counts_that_differ_inside_the_result_file_are_a_contradiction(self):
        self.sample("dotnet", "FEE-1")
        path = self.project / "records/tests-FEE-1.trx"
        path.write_text(path.read_text().replace('total="3"', 'total="4"', 1))
        self.resign()
        self.assertEqual(self.codes(), {"E_CONTRADICTION"})

    def skip_one(self):
        self.sample("python", "SPLIT-1")
        path = self.project / "records/tests-SPLIT-1.xml"
        head, last = path.read_text().rsplit("/></testsuite>", 1)
        path.write_text(head.replace('skipped="0"', 'skipped="1"') + '><skipped type="pytest.skip"/></testcase></testsuite>' + last)
        self.edit("claims/SPLIT-1.json", lambda c: c.pop("tests"))
        self.edit("records/tests-SPLIT-1.json", lambda r: r["tests"].update(gate.test_results.read_tests("pytest-junit", path.read_text())))

    TEN = "tests.test_splitbill::test_ten_euros_between_three"

    def test_a_skipped_required_test_is_rejected_whatever_the_reason(self):
        self.skip_one()
        self.edit("requirements.json", lambda r: r["requirements"]["SPLIT-1"].update(allowed_skips={self.TEN: "a reason"}))
        self.resign()
        self.assertEqual(self.codes(), {"E_TESTS_NOT_RUN"})

    def test_a_required_test_skipped_in_one_run_is_rejected_although_it_passed_in_another(self):
        self.skip_one()
        for suffix in ("json", "log", "xml"):  # the recorded run, in which every test passed
            shutil.copy(SAMPLES / f"python/records/tests-SPLIT-1.{suffix}", self.project / f"records/passing.{suffix}")
        self.edit("records/passing.json", lambda r: r["results"].update(file="records/passing.xml"))
        self.edit("claims/SPLIT-1.json", lambda c: c["evidence"].append("records/passing.json"))
        self.edit("requirements.json", lambda r: r["requirements"]["SPLIT-1"].update(allowed_skips={self.TEN: "a reason"}))
        self.resign()
        found = [detail for code, detail in gate.check(self.project, self.claim)[1] if code == "E_TESTS_NOT_RUN"]
        self.assertEqual(["skipped or expected-failure tests are not a pass" in d for d in found], [True], found)

    def test_an_optional_test_may_be_skipped_only_with_an_approved_reason(self):
        self.skip_one()
        self.edit("requirements.json", lambda r: r["requirements"]["SPLIT-1"]["required_tests"].remove(self.TEN))
        self.resign()
        self.assertEqual(self.codes(), {"E_TESTS_NOT_RUN"})
        self.edit("requirements.json", lambda r: r["requirements"]["SPLIT-1"].update(allowed_skips={self.TEN: "needs a printer"}))
        self.resign()
        self.assertEqual(self.codes(), set())
        self.assertEqual(gate.check(self.project, self.claim)[2]["tests"]["skipped"], 1)

    def record(self, results, script):
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            return gate.run(self.project, "SPLIT-1", "new", [sys.executable, "-c", script], results)

    def test_only_a_file_the_command_wrote_is_recorded(self):
        self.sample("python", "SPLIT-1")
        self.record("pytest-junit:records/tests-SPLIT-1.xml", "pass")  # an old report is in the way
        self.assertIsNone(json.loads((self.project / "records/new.json").read_text())["results"]["file"])
        self.edit("claims/SPLIT-1.json", lambda c: c.update(evidence=["records/new.json"]))
        self.assertIn("E_NO_EVIDENCE", self.codes())

    def test_unsupported_formats_and_places_are_refused(self):
        self.sample("python", "SPLIT-1")
        for value in ("jest-json:records/x.json", "mocha-json:../x.json", "mocha-json:records/../x", "mocha-json:x.json"):
            with self.assertRaises(ValueError, msg=value):
                gate.run(self.project, "SPLIT-1", "new", ["true"], value)


class LiveReportTests(ResultFileCase):
    """Claims backed by reports of live_validation.py, on copies of the recorded real runs."""
    CASES = {"browser": ("web", "SEATS-1"), "containers": ("service", "STOCK-1"), "api": ("api", "QUOTE-1")}

    def live(self, form):
        folder, claim = self.CASES[form]
        self.sample(folder, claim, ROOT / "examples" / "integration-validation")
        record = json.loads((self.project / f"claims/{claim}.json").read_text(encoding="utf-8"))["evidence"][0]
        self.report = record.replace(".json", ".report.json")
        if form in gate.RUNTIME_INPUTS:  # tests/test_local_runtime.py is about this; here a changed program must not hide anything else
            self.edit(record, lambda r: r.update(runtime_digest=gate.runtime_digest(form, ROOT)))

    def test_the_recorded_claims_are_accepted(self):
        for form in self.CASES:
            self.live(form)
            self.assertEqual(self.codes(), set(), form)

    def test_a_missing_altered_or_malformed_report_is_no_evidence(self):
        for form in self.CASES:
            for change in (lambda p: p.unlink(), lambda p: p.write_text(p.read_text() + " "), lambda p: (p.write_text("{}"), self.resign())):
                self.live(form)
                change(self.project / self.report)
                self.assertLessEqual({"E_NO_EVIDENCE"}, self.codes(), form)
                self.assertLessEqual(self.codes(), {"E_NO_EVIDENCE", "E_CHECK_MISSING", "E_TESTS_NOT_RUN", "E_CONTRADICTION"}, form)

    def test_a_changed_project_makes_the_evidence_stale(self):
        for form, name in (("browser", "index.html"), ("containers", "StockLedger/Ledger.cs"), ("api", "server.py"), ("api", "openapi.json")):
            self.live(form)
            path = self.project / name
            path.write_text(path.read_text() + "\n")
            self.assertEqual(self.codes(), {"E_STALE"}, name)

    def test_an_unavailable_infrastructure_rejects_the_claim(self):
        for form in self.CASES:
            self.live(form)
            (self.project / self.report).write_text('{"blocked": "the Docker daemon cannot be used"}')
            self.resign()
            self.assertEqual(self.codes(), {"E_TOOL_UNAVAILABLE", "E_CHECK_MISSING", "E_TESTS_NOT_RUN"}, form)

    def test_a_check_that_does_not_apply_supports_no_claim(self):
        self.live("api")
        (self.project / self.report).write_text('{"not_applicable": "no such capability"}')
        self.resign()
        self.assertEqual(self.codes(), {"E_NOT_APPLICABLE", "E_CHECK_MISSING", "E_TESTS_NOT_RUN"})
        self.live("api")
        self.edit("requirements.json", lambda r: r["requirements"]["QUOTE-1"]["required_checks"].append("browser"))
        self.resign()
        self.assertEqual(self.codes(), {"E_NOT_APPLICABLE"})

    def test_a_report_must_fit_its_exit_code(self):
        self.live("api")
        self.edit("records/api-QUOTE-1.json", lambda r: r.update(exit_code=1))
        self.assertEqual(self.codes(), {"E_CONTRADICTION", "E_COMMAND_FAILED"})

    def test_a_failed_operation_or_test_supports_no_requirement(self):
        self.live("api")
        failure = {"operation": "POST /quotes", "type": "ServerError", "title": "Server error", "status": 500, "reproduce": "curl"}

        def fail(report):
            report["failures"].append(failure)
            report["tool_report"]["failures"].append({"type": "ServerError", "operations": ["POST /quotes"]})
            report["tool_exit_code"] = report["tool_report"]["exit_code"] = 1
        self.edit(self.report, fail)
        self.resign()
        self.assertEqual(self.codes(), {"E_SERVER_ERROR", "E_CONTRADICTION", "E_TESTS_NOT_RUN"})

    def test_a_required_operation_may_not_be_excluded(self):
        self.live("api")
        self.edit("uag-profile.json", lambda p: p["testing"]["api"].update(excluded=[{"operation": "POST /quotes", "reason": "later"}]))
        self.edit(self.report, lambda r: r["operations"].pop("POST /quotes"))
        self.edit("claims/QUOTE-1.json", lambda c: c["api"].pop("operations"))
        self.resign()
        self.assertEqual(self.codes(), {"E_TESTS_NOT_RUN"})

    def test_a_requirement_for_a_test_that_does_not_exist_is_rejected(self):
        self.live("containers")
        self.edit("requirements.json", lambda r: r["requirements"]["STOCK-1"]["required_tests"].append("LedgerTests.Never_written"))
        self.resign()
        self.assertEqual(self.codes(), {"E_TESTS_NOT_RUN"})

    def test_claimed_counts_must_match(self):
        self.live("browser")
        self.edit("claims/SEATS-1.json", lambda c: c["browser"].update(browsers=["chromium", "firefox", "webkit"]))
        self.assertEqual(self.codes(), {"E_CONTRADICTION"})



class EnforcementTests(ResultFileCase):
    """Claims in a project with an enforcement section, on copies of the recorded real run."""

    def setUp(self):
        super().setUp()
        self.sample("project", "NOTE-1", ROOT / "examples" / "local-enforcement")
        self.report = "records/enforcement.report.json"

    def test_the_recorded_claim_is_accepted(self):
        self.assertEqual(self.codes(), set())

    def test_a_claim_cannot_leave_enforcement_out_whatever_it_says(self):
        self.edit("claims/NOTE-1.json", lambda c: c.update(evidence=["records/tests.json"], statement="Enforcement passed."))
        self.assertEqual(self.codes(), {"E_CHECK_MISSING"})
        for text in ("{", '{"enforcement": true}'):
            (self.project / "uag-profile.json").write_text(text)
            self.resign()
            self.assertIn("E_CHECK_MISSING", self.codes(), text)

    def test_a_finding_in_the_report_rejects_the_claim_although_the_command_says_0(self):
        self.edit(self.report, lambda r: r["checks"]["secrets"]["scans"][0]["findings"].append(
            {"rule": "github-pat", "file": "a.txt", "line": 1, "commit": "", "exception": None}))
        self.resign()
        self.assertIn("E_SECRET", self.codes())

    def test_a_blocked_or_inapplicable_run_rejects_the_claim(self):
        for report in ({"schema": "uag-blocked/1", "blocked": "no tool"}, {"schema": "uag-not-applicable/1", "not_applicable": "x"}):
            (self.project / self.report).write_text(json.dumps(report))
            self.resign()
            self.assertIn("E_CHECK_MISSING", self.codes())

    def test_a_report_of_a_run_with_network_access_rejects_the_claim_although_the_command_says_0(self):
        for change in (lambda r: r.update(network="not isolated"), lambda r: r.pop("network")):
            self.setUp()
            self.edit(self.report, change)
            self.resign()
            self.assertEqual(self.codes(), {"E_NOT_ISOLATED", "E_CONTRADICTION"})

    def test_a_report_with_a_refused_document_rejects_the_claim(self):
        self.edit(self.report, lambda r: r["checks"].update(policy={"refused": "number: records/a.json"}))
        self.resign()
        self.assertEqual(self.codes(), {"E_INPUT_REFUSED", "E_CONTRADICTION"})

    def test_the_report_is_judged_under_todays_profile(self):
        self.edit("uag-profile.json", lambda p: p["enforcement"]["exceptions"].append(
            {"check": "static", "rule": "python-command", "file": "notes.py", "line": "x"}))
        self.resign()
        self.assertIn("E_EXCEPTION", self.codes())

    def test_a_report_of_staged_files_or_other_policies_is_no_evidence(self):
        for change, code in (({"scope": "staged"}, "E_NO_EVIDENCE"), ({"configuration": "0" * 64}, "E_STALE")):
            self.setUp()
            self.edit(self.report, lambda r: r.update(change))
            self.resign()
            self.assertEqual(self.codes(), {code})

    def test_git_s_own_files_are_not_part_of_the_project(self):
        before = gate.project_digest(self.project)
        (self.project / ".git").mkdir()
        (self.project / ".git/index").write_text("changes with every git command")
        self.assertEqual(gate.project_digest(self.project), before)


if __name__ == "__main__":
    unittest.main()
