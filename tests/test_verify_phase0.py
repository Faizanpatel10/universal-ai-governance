"""Tests for the Phase 0 evidence harness: the ways it could report a false PASS."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import fixtures  # noqa: E402
import verify_phase0 as vp  # noqa: E402


def summary(ran, verdict):
    return f"...\n----\nRan {ran} tests in 0.1s\n\n{verdict}\n"


class UnittestSummaryTests(unittest.TestCase):
    def test_clean_run_passes_and_counts(self):
        status, counts = vp.parse_unittest(summary(3, "OK"), 0)
        self.assertEqual((status, counts["ran"], counts["passed"]), ("PASS", 3, 3))

    def test_skips_and_expected_failures_are_not_a_pass(self):
        for verdict in ("OK (skipped=1)", "OK (expected failures=1)"):
            with self.subTest(verdict=verdict):
                self.assertEqual(vp.parse_unittest(summary(3, verdict), 0)[0], "PARTIAL")

    def test_failures_errors_and_empty_runs_fail(self):
        cases = {
            "failure": (summary(3, "FAILED (failures=1)"), 1),
            "error": (summary(3, "FAILED (errors=1)"), 1),
            "unexpected success": (summary(3, "FAILED (unexpected successes=1)"), 1),
            "nothing discovered": (summary(0, "NO TESTS RAN"), 5),
            "ok text but bad exit": (summary(3, "OK"), 1),
            "zero tests reported ok": (summary(0, "OK"), 0),
            "no summary": ("Traceback", 0),
        }
        for label, (output, code) in cases.items():
            with self.subTest(case=label):
                self.assertEqual(vp.parse_unittest(output, code)[0], "FAIL")


class VerdictTests(unittest.TestCase):
    def verdict(self, *statuses):
        return vp.compute_verdict([{"status": s} for s in statuses])

    def test_only_all_pass_is_verified(self):
        self.assertEqual(self.verdict("PASS", "PASS"), "VERIFIED_PASS")
        for other in ("FAIL", "BLOCKED", "NOT_RUN", "PARTIAL", "NOT_APPLICABLE"):
            with self.subTest(other=other):
                self.assertNotEqual(self.verdict("PASS", other), "VERIFIED_PASS")

    def test_no_results_is_blocked(self):
        self.assertEqual(self.verdict(), "BLOCKED")

    def test_criterion_without_a_check_is_not_run(self):
        criteria = [{"id": "X", "task": "T", "check": "absent", "description": ""}]
        results = vp.run_criteria(criteria, {}, ROOT)
        self.assertEqual(results[0]["status"], "NOT_RUN")

    def test_crashing_check_is_blocked(self):
        def boom(root):
            raise RuntimeError("tool missing")

        criteria = [{"id": "X", "task": "T", "check": "boom", "description": ""}]
        self.assertEqual(vp.run_criteria(criteria, {"boom": boom}, ROOT)[0]["status"], "BLOCKED")

    def test_every_criterion_has_a_check_and_every_phase0_task_is_covered(self):
        criteria = json.loads((ROOT / vp.CRITERIA).read_text())["criteria"]
        self.assertEqual(sorted(c["check"] for c in criteria), sorted(vp.CHECKS))
        self.assertEqual({c["task"] for c in criteria}, {f"P0.{n}" for n in range(1, 8)})


class SecretScanTests(unittest.TestCase):
    def test_every_pattern_detects_its_canary(self):
        values = vp.canaries()
        self.assertEqual(sorted(values), sorted(vp.SECRET_PATTERNS))
        for name, value in values.items():
            with self.subTest(pattern=name):
                self.assertIn(name, {hit for hit, _ in vp.scan_text("before\n" + value)})

    def test_ordinary_text_is_clean(self):
        for text in (
            "The token budget matters. Pin versions such as name@1.2.3 and use password managers.",
            "token = get_token(request)", "secret_scan: check_secret_scan", "PASSWORD=$DB_PASSWORD",
            "api_key = os.environ['API_KEY']", "password: <your-password-1>", "the bearer of bad news",
            "https://github.com/pre-commit/pre-commit", "http://localhost:8080/a@b",
        ):
            with self.subTest(text=text):
                self.assertEqual(list(vp.scan_text(text)), [])

    def test_audited_gaps_are_detected(self):
        """Closure audit: each of these used to pass. The values are fake and built at run time."""
        key = "wJalr7Fake" * 4
        for text in (
            "password" + "=Hunter2Hunter2", "password" + ": Hunter2Hunter2",
            "aws_secret_access_key" + " = " + key, "aws_secret_access_key" + ' = "' + key + '"',
            "export DB_" + "PASSWORD" + "=onlyletters", "CLIENT_" + "SECRET" + "=onlyletters",
            "Authorization: " + "Bearer " + key, "eyJ" + key + ".eyJ" + key + "." + key,
            "postgres" + "://admin:S3cret" + "@" + "db.internal:5432/x",
        ):
            with self.subTest(text=text[:24]):
                self.assertTrue(list(vp.scan_text(text)))


class StaleEvidenceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        subprocess.run(["git", "init", "-q", str(self.root)], check=True)
        patcher = mock.patch.object(vp, "CHECKS", fixtures.stub_checks())
        patcher.start()
        self.addCleanup(patcher.stop)
        self.put("code.py", "value = 1\n")
        self.put("tests/test_one.py", "class T:\n    def test_a(self):\n        pass\n")
        self.put(vp.SNAPSHOT, "{}\n")
        self.put(vp.CRITERIA, (ROOT / vp.CRITERIA).read_text())
        subprocess.run(["git", "-C", str(self.root), "-c", "user.name=fixture", "-c",
                        "user.email=fixture@localhost", "commit", "-q", "--allow-empty", "-m", "fixture"],
                       check=True)
        self.record = vp.verify(self.root)
        self.log = f"{vp.EVIDENCE}/logs/unit_tests.log"

    def put(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    def save(self):
        self.put(vp.RECORD, json.dumps(self.record))

    def test_matching_record_is_accepted(self):
        self.assertEqual(vp.check_record(self.root), [])

    def test_any_file_change_makes_the_record_stale(self):
        changes = (("code.py", "value = 2\n"), ("new_file.py", "pass\n"))
        for name, text in changes:
            with self.subTest(file=name):
                self.record["tree_digest"] = vp.tree_digest(self.root)
                self.save()
                self.put(name, text)
                self.assertTrue(any("STALE" in p for p in vp.check_record(self.root)))

    def test_deleted_file_makes_the_record_stale(self):
        (self.root / "code.py").unlink()
        self.assertTrue(any("STALE" in p for p in vp.check_record(self.root)))

    def test_altered_artifact_is_reported(self):
        self.put(self.log, "edited\n")
        self.assertTrue(any("artifact" in p for p in vp.check_record(self.root)))

    def test_hand_edited_verdict_is_reported(self):
        self.record["results"][0]["status"] = "FAIL"
        self.save()
        problems = vp.check_record(self.root)
        self.assertIn("P0-AC01 is FAIL", problems)
        self.assertIn("recorded verdict does not follow from the results", problems)

    def test_dropped_criterion_is_reported(self):
        self.record["results"] = []
        self.save()
        self.assertTrue(vp.check_record(self.root))

    def test_missing_record_is_not_usable(self):
        (self.root / vp.RECORD).unlink()
        self.assertTrue(vp.check_record(self.root))


if __name__ == "__main__":
    unittest.main()
