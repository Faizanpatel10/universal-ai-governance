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


if __name__ == "__main__":
    unittest.main()
