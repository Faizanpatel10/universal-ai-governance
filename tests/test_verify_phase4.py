"""The Phase 4 verifier: it must notice changed criteria, changed controls, a wrong guide and an unsupported record."""
import contextlib
import io
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import fault_inject  # noqa: E402
import verify_phase0 as vp  # noqa: E402
import verify_phase4 as v4  # noqa: E402


class CriteriaTests(unittest.TestCase):
    def test_the_criteria_are_the_recorded_ones(self):
        criteria = json.loads((ROOT / v4.CRITERIA).read_text())["criteria"]
        self.assertEqual(v4.base.engine.criteria_problems(criteria), [])
        self.assertEqual({n for c in criteria for n in c["roadmap"]}, {1, 2, 3, 4})
        self.assertEqual(set(v4.CHECKS), set(v4.REQUIRED_CRITERIA.values()))
        criteria[2]["description"] += " Mostly."
        self.assertTrue(v4.base.engine.criteria_problems(criteria))
        self.assertTrue(v4.base.engine.criteria_problems(criteria[:-1]))


class RepositoryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.clone = Path(tmp.name) / "clone"
        subprocess.run(["git", "clone", "-q", str(ROOT), str(self.clone)], check=True, capture_output=True)  # newer Git prints a hint here
        subprocess.run(["git", "checkout", "-q", "--detach", v4.PHASE3B_MERGE], cwd=self.clone, check=True)

    def test_a_changed_removed_or_added_control_is_named(self):
        self.assertEqual(v4.changed_controls(self.clone), [])
        (self.clone / "governance/RULES.md").write_text("none")
        (self.clone / "uag-profile.json").unlink()
        (self.clone / ".github/workflows/extra.yml").write_text("on: push\n")
        (self.clone / "README.md").write_text("allowed")
        self.assertEqual(v4.changed_controls(self.clone), [".github/workflows/extra.yml", "governance/RULES.md", "uag-profile.json"])

    def test_faults_are_chosen_by_file_and_by_test(self):
        def chosen():
            return {f[0] for f in fault_inject.since(v4.PHASE3B_MERGE, self.clone)}
        self.assertEqual(chosen(), set())
        (self.clone / "scripts/spec_trace.py").write_text("changed")
        self.assertEqual(chosen(), {f[0] for f in fault_inject.FAULTS if f[1][0] == "scripts/spec_trace.py"})
        (self.clone / "tests/test_uag.py").write_text("added")
        self.assertEqual(chosen(), {f[0] for f in fault_inject.FAULTS if f[1][0] == "scripts/spec_trace.py" or f[1][1].startswith("test_uag")})

    def test_only_a_complete_run_of_the_chosen_faults_counts(self):
        faults = [("one", ("a", "t"), "x", "y"), ("two", ("b", "t"), "x", "y"), ("three", ("c", "t"), "x", "y")]
        good = "detected  one\ndetected  two\nDETECTED 2/2 injected faults\n"
        with mock.patch.object(fault_inject, "FAULTS", faults), mock.patch.object(fault_inject, "since", lambda commit, root: faults[:2]):
            self.assertEqual(v4.judge_faults(ROOT, good, 0), ({"detected": "2", "injected": "2", "not_repeated": 1}, []))
            for log, code in ((good, 1), (good.replace("two", "three"), 0), (good.replace("2/2", "1/2"), 0), ("", 0), ("detected  one\nDETECTED 1/1 injected faults\n", 0)):
                self.assertTrue(v4.judge_faults(ROOT, log, code)[1], log)
        with mock.patch.object(fault_inject, "since", lambda commit, root: []):
            self.assertTrue(v4.judge_faults(ROOT, "DETECTED 0/0 injected faults\n", 0)[1])


class GuideTests(unittest.TestCase):
    def test_a_command_that_does_not_exist_is_named(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            shutil.copytree(ROOT / "scripts", root / "scripts", ignore=shutil.ignore_patterns("__pycache__"))
            for name in ("01-ai-governance/integrations", "02-testing-and-validation/integrations", "03-independent-enforcement/integrations"):
                shutil.copytree(ROOT / name, root / name)
            (root / "docs").mkdir()
            text = (ROOT / v4.GUIDE).read_text().replace("python3 -I -S ", "python3 ")  # the form that the verifier of Phase 4 knows
            for old, new, problem in (("", "", None), ("upgrade --write", "upgrade --force", "'uag.py upgrade' has no --force"), ("uag.py fetch", "uag.py download", "'uag.py download' has no such command"),
                                      ("## Roll back", "## Undo", "says nothing on 'Roll back'")):
                (root / v4.GUIDE).write_text(text.replace(old, new) if old else text)
                found = v4.guide_problems(root)
                self.assertEqual(any(problem in p for p in found) if problem else not found, True, (problem, found))


class RecordTests(unittest.TestCase):
    def test_a_record_must_be_supported_by_its_log(self):
        with tempfile.TemporaryDirectory() as tmp:
            ctx = v4.Context(Path(tmp))
            logs = Path(tmp) / v4.EVIDENCE / "logs"
            logs.mkdir(parents=True)
            details = {"detected": "1", "injected": "1", "not_repeated": 0}
            result = {"requirement_id": "P4-AC13", "check": "fault_injection", "status": "PASS", "exit_code": 0, "details": details}
            fault = [("one", ("a", "t"), "x", "y")]
            with mock.patch.object(fault_inject, "FAULTS", fault), mock.patch.object(fault_inject, "since", lambda commit, root: fault):
                self.assertTrue(v4.base.engine.result_problems(ctx, result))
                (logs / "fault_injection.log").write_text("detected  one\nDETECTED 1/1 injected faults\n")
                self.assertEqual(v4.base.engine.result_problems(ctx, result), [])
                self.assertTrue(v4.base.engine.result_problems(ctx, {**result, "details": {**details, "not_repeated": 5}}))
                self.assertTrue(v4.base.engine.result_problems(ctx, {**result, "status": "FAIL"}))

    def test_a_missing_record_is_not_usable(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(v4.base, "ROOT", Path(tmp)), contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(v4.main(["--check"]), 1)
        self.assertIn("EVIDENCE NOT USABLE", out.getvalue())

    def test_a_recorded_finding_does_not_look_like_a_credential(self):
        line = "  " + "E_SECRET" + ": deploy.txt:1 github-pat"
        self.assertTrue(list(vp.scan_text(line)))
        self.assertEqual((v4.without_code(line), list(vp.scan_text(v4.without_code(line)))), ("deploy.txt:1 github-pat", []))

    def test_differences_name_changed_added_and_removed_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            for name in ("same", "changed", "removed", "mode"):
                (folder / name).write_text(name)
            before = v4.snapshot(folder)
            (folder / "changed").write_text("else")
            (folder / "removed").unlink()
            (folder / "added").write_text("")
            (folder / "mode").chmod(0o755)
            self.assertEqual(v4.differences(before, v4.snapshot(folder)), ["added", "changed", "mode", "removed"])


if __name__ == "__main__":
    unittest.main()
