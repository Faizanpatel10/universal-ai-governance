"""Documentation grounding: NOT_GROUNDED instead of guessing, refusals before sending, isolation.

These tests use tests/fake_context7_server.py, a labelled stand-in for the server, and no network.
The real pinned server is exercised by scripts/verify_phase1a.py.
"""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import context7_lookup as c7  # noqa: E402
import verify_phase0  # noqa: E402

FAKE = [sys.executable, "-B", str(ROOT / "tests" / "fake_context7_server.py")]
QUERY = "How to mount an HTTPAdapter with retries on a Session"


class Case(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.log = self.tmp / "calls.jsonl"

    def lookup(self, mode, version="2.32.0", **options):
        env = {"FAKE_MODE": mode, "FAKE_LOG": str(self.log), **options.pop("extra_env", {})}
        return c7.lookup(FAKE, "requests", version, options.pop("query", QUERY), extra_env=env, timeout=5, **options)

    def calls(self):
        return [json.loads(line) for line in self.log.read_text().splitlines()] if self.log.exists() else []


class GroundingTests(Case):
    def test_exact_version_is_grounded_and_symbols_are_checked(self):
        result = self.lookup("exact", symbols=["requests.Session.mount", "requests.Session.mount_with_retries"])
        self.assertEqual(result["status"], "GROUNDED")
        self.assertEqual(result["version"]["served"], "v2.32.0")
        self.assertEqual(result["symbols"], {"requests.Session.mount": "FOUND_IN_SOURCED_DOCS",
                                             "requests.Session.mount_with_retries": "NOT_FOUND"})
        self.assertEqual(result["library"]["id"], "/psf/requests")
        self.assertRegex(result["content_sha256"], r"^[0-9a-f]{64}$")

    def test_another_version_is_not_grounded(self):
        result = self.lookup("older")
        self.assertEqual((result["status"], result["version"]["served"]), ("NOT_GROUNDED", "v2.31.0"))
        self.assertIn("not the requested 2.32.0", result["reason"])

    def test_an_unstated_version_is_not_grounded(self):
        result = self.lookup("current")
        self.assertEqual((result["status"], result["version"]["served"]), ("NOT_GROUNDED", None))
        self.assertIn("whether it matches v2.32.0 is not known", result["version"]["note"])

    def test_documentation_without_sources_is_not_grounded(self):
        result = self.lookup("nosource")
        self.assertEqual(result["status"], "NOT_GROUNDED")
        self.assertEqual(result["reason"], "no sourced documentation in the answer")

    def test_a_server_error_is_not_grounded(self):
        result = self.lookup("error")
        self.assertEqual(result["status"], "NOT_GROUNDED")
        self.assertIn("Library not found", result["reason"])

    def test_an_exiting_or_silent_server_is_not_grounded(self):
        for mode in ("exit", "hang"):
            with self.subTest(mode=mode):
                result = c7.lookup(FAKE, "requests", "2.32.0", QUERY, extra_env={"FAKE_MODE": mode}, timeout=2)
                self.assertEqual(result["status"], "NOT_GROUNDED")
                self.assertTrue(result["reason"])

    def test_a_server_that_cannot_start_is_not_grounded(self):
        result = c7.lookup([str(self.tmp / "no-such-server")], "requests", "2.32.0", QUERY)
        self.assertEqual(result["status"], "NOT_GROUNDED")


class RefusalTests(Case):
    def test_risky_queries_are_refused_before_anything_starts(self):
        canary = verify_phase0.canaries()
        cases = {
            "path": "why does /srv/app/main.py fail",
            "home path": "error in ~/projects/app",
            "multi-line": "first line\nsecond line",
            "code": "def f(): return {'a': 1}",
            "secret": "use " + canary["github-token"],
            "personal data": "mail " + canary["email-address"],
            "too long": "x " * 150,
            "empty": " ",
        }
        for label, query in cases.items():
            with self.subTest(case=label):
                with self.assertRaises(c7.Unusable):
                    self.lookup("exact", query=query)
        self.assertEqual(self.calls(), [], "the server was never asked anything")

    def test_an_ordinary_question_is_sent(self):
        self.assertEqual(self.lookup("exact")["status"], "GROUNDED")
        self.assertEqual([c["arguments"] for c in self.calls()][1],
                         {"libraryId": "/psf/requests", "query": QUERY, "version": "2.32.0"})


class IsolationTests(Case):
    def test_the_server_sees_only_path_and_a_temporary_home(self):
        with mock.patch.dict(os.environ, {"UAG_TEST_CANARY": "must-not-reach-the-server"}):
            self.lookup("exact")
        call = self.calls()[0]
        names = set(call["env"]) - {"FAKE_MODE", "FAKE_LOG"}
        self.assertTrue(names <= {"PATH", "HOME", "OTEL_SDK_DISABLED", "PWD", "SHLVL", "_", "LC_CTYPE"}, names)
        self.assertNotIn("CONTEXT7_API_KEY", call["env"])
        self.assertEqual(call["cwd"], call["env"]["HOME"])
        self.assertNotEqual(Path(call["cwd"]).resolve(), ROOT)

    def test_an_api_key_is_passed_only_when_given(self):
        self.lookup("exact", api_key="k" * 12)
        self.assertEqual(self.calls()[0]["env"]["CONTEXT7_API_KEY"], "k" * 12)


class ExposureProbeTests(Case):
    def test_the_probe_catches_a_server_that_leaks_project_content(self):
        project = self.tmp / "project"
        project.mkdir()
        (project / "README.md").write_text("project text MARKER123\n")
        seen, results = c7.exposure_probe(FAKE, project, "MARKER123", timeout=10, extra_env={"FAKE_MODE": "leak"})
        self.assertTrue(any("MARKER123" in json.dumps(request) for request in seen))
        self.assertTrue(all(r["status"] == "NOT_GROUNDED" for r in results))


if __name__ == "__main__":
    unittest.main()
