"""The hook manager: opt-in, reversible, and never at the cost of another hook.

pre-commit is a labelled stand-in that moves and restores hooks as the real one does, which
scripts/verify_phase3a.py runs. Git is real, in throwaway repositories.
"""
import contextlib
import io
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import enforcement_results as er  # noqa: E402
import fixtures  # noqa: E402
import local_hook  # noqa: E402
import secure_start  # noqa: E402
import test_integrity as ti  # noqa: E402

STAND_IN = f"""#!{sys.executable}
import os, pathlib, sys
hook = pathlib.Path(".git/hooks/pre-commit"); legacy = hook.with_name("pre-commit.legacy")
(pathlib.Path(__file__).parent / "store").write_text(os.environ.get("PRE_COMMIT_HOME", "the home directory"))
config = os.path.relpath(sys.argv[sys.argv.index("--config") + 1])  # as the real one does
if sys.argv[1] == "install":
    hook.parent.mkdir(exist_ok=True)
    if hook.exists() and "{local_hook.MARK}" not in hook.read_text():
        hook.rename(legacy)
    hook.write_text("#!/bin/sh\\n# {local_hook.MARK}\\n# --config=" + config + '\\nexec "$INSTALL_PYTHON" -mpre_commit\\n'); hook.chmod(0o755)
else:
    hook.unlink()
    if legacy.exists():
        legacy.rename(hook)
"""


class HookTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp, self.project = Path(tmp.name), Path(tmp.name) / "a project"
        self.project.mkdir()
        subprocess.run(["git", "init", "-q", str(self.project)], check=True)
        self.hook, self.ours = self.project / ".git/hooks/pre-commit", self.project / ".git/uag"
        self.hook.parent.mkdir(exist_ok=True)
        (self.project / er.PROFILE).write_text(json.dumps({"enforcement": fixtures.ENFORCEMENT}))
        tool = self.tmp / "cache/ENF-14/venv/bin/pre-commit"
        tool.parent.mkdir(parents=True)
        tool.write_text(STAND_IN)
        tool.chmod(0o755)
        (tool.parent / "python").symlink_to(sys.executable)
        patcher = mock.patch.object(ti, "missing", lambda cache, label: [])
        patcher.start()
        self.addCleanup(patcher.stop)

    def do(self, action):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            code = local_hook.main([action, "--project", str(self.project), "--cache", str(self.tmp / "cache")])
        self.out = out.getvalue()
        return code

    def hooks(self):
        return {p.name: p.read_text() for p in self.hook.parent.iterdir() if not p.name.endswith(".sample")}

    def assert_refused(self, code):
        before = self.hooks()
        self.assertEqual(self.do("install"), 1, self.out)
        self.assertIn(code, self.out)
        self.assertEqual((self.hooks(), self.ours.exists()), (before, False))

    def test_install_status_and_remove(self):
        self.assertEqual(self.do("status"), 1)
        self.assertEqual(self.do("install"), 0, self.out)
        self.assertIn("no independent enforcement", self.out)
        self.assertEqual(self.do("status"), 0, self.out)
        self.assertEqual(self.do("remove"), 0, self.out)
        self.assertEqual((self.hooks(), self.ours.exists()), ({}, False))

    def test_an_existing_hook_is_kept_and_comes_back(self):
        self.hook.write_text("#!/bin/sh\necho mine\n")
        before = self.hooks()
        self.assertEqual(self.do("install"), 0, self.out)
        self.assertIn("An earlier hook is kept", self.out)
        self.assertEqual(self.hooks()["pre-commit.legacy"], before["pre-commit"])
        self.assertEqual(self.do("install"), 0, "a second install changes nothing")
        self.do("remove")
        self.assertEqual(self.hooks(), before)

    def test_an_install_that_would_lose_or_share_a_hook_is_refused(self):
        self.hook.write_text("#!/bin/sh\n")
        self.hook.with_name("pre-commit.legacy").write_text("#!/bin/sh\n")
        self.assert_refused("E_HOOK_LEGACY")
        self.hook.with_name("pre-commit.legacy").unlink()
        self.hook.write_text(f"# {local_hook.MARK}\n# --config=.pre-commit-config.yaml\n")
        self.assert_refused("E_HOOK_MANAGED")
        subprocess.run(["git", "-C", str(self.project), "config", "core.hooksPath", "x"], check=True)
        self.assert_refused("E_HOOKS_PATH")

    def test_managing_the_hook_writes_nothing_to_the_home_directory(self):
        store = self.tmp / "cache/ENF-14/venv/bin/store"
        for action in ("install", "remove"):
            self.assertEqual(self.do(action), 0, self.out)
            used = Path(store.read_text())
            self.assertTrue(used.name.startswith("uag-hook-") and not used.exists(), used)

    def test_a_linked_worktree_is_refused(self):
        git = ["git", "-C", str(self.project), "-c", "user.name=fixture", "-c", "user.email=fixture@localhost"]
        subprocess.run([*git, "commit", "-q", "--allow-empty", "-m", "x"], check=True)
        subprocess.run([*git, "worktree", "add", "-q", str(self.tmp / "tree")], check=True, capture_output=True)
        (self.tmp / "tree" / er.PROFILE).write_text((self.project / er.PROFILE).read_text())
        self.project = self.tmp / "tree"
        self.assert_refused("E_WORKTREE")

    def test_a_project_without_a_usable_section_gets_no_hook(self):
        for text in ("{}", "{", '{"enforcement": []}'):
            (self.project / er.PROFILE).write_text(text)
            self.assert_refused("E_PROFILE")

    def test_only_the_top_of_a_repository_is_accepted(self):
        (self.project / "sub").mkdir()
        self.project = self.project / "sub"
        self.assertEqual(self.do("install"), 1)
        self.assertIn("E_PROJECT", self.out)

    def test_another_hook_is_never_removed(self):
        self.hook.write_text("#!/bin/sh\necho mine\n")
        self.assertEqual(self.do("remove"), 1)
        self.assertIn("E_NOT_INSTALLED", self.out)
        self.assertEqual(self.hooks(), {"pre-commit": "#!/bin/sh\necho mine\n"})

    def test_a_missing_or_failing_pre_commit_blocks_and_leaves_nothing(self):
        with mock.patch.object(ti, "missing", lambda cache, label: ["MISSING: x"]):
            self.assertEqual(self.do("install"), 2, self.out)
        self.assertFalse(self.ours.exists())
        (self.tmp / "cache/ENF-14/venv/bin/pre-commit").write_text("#!/bin/sh\nexit 3\n")
        self.assertEqual(self.do("install"), 2, self.out)
        self.assertFalse(self.ours.exists())

    def test_status_reports_missing_tools(self):
        self.do("install")
        with mock.patch.object(ti, "missing", lambda cache, label: ["MISSING: x"] if label == "ENF-19" else []):
            self.assertEqual(self.do("status"), 2)
        self.assertIn("ENF-19: MISSING", self.out)

    def test_an_interpreter_that_a_variable_names_is_never_installed(self):
        """The hook keeps its Python, so one wrong installation would have decided about every later commit."""
        for lie in (str(self.tmp / "cache/ENF-14/venv/bin/pre-commit"), "bin/python3"):
            with self.subTest(lie), mock.patch.object(sys, "executable", lie):
                self.assertEqual(self.do("install"), 0, self.out)
            entry = json.loads((self.ours / "pre-commit-config.yaml").read_text())["repos"][0]["hooks"][0]["entry"]
            self.assertEqual(shlex.split(entry)[0], os.path.realpath(sys.executable))

    def test_a_python_of_the_project_installs_nothing(self):
        copy = self.project / "python3"
        shutil.copy(os.path.realpath(sys.executable), copy)
        with mock.patch.object(secure_start, "trusted", lambda: str(copy)):
            self.assert_refused("E_INTERPRETER")

    def test_status_notices_every_change_of_the_hook_and_its_configuration(self):
        self.do("install")
        config = self.ours / "pre-commit-config.yaml"
        fake = self.tmp / "python3"
        fake.write_text("#!/bin/sh\nexit 0\n")
        fake.chmod(0o755)
        link = self.project / "python3"
        link.symlink_to(sys.executable)
        hook, text = self.hook.read_text(), config.read_text()
        python = json.dumps(shlex.quote(sys.executable))[1:-1]
        self.assertIn(python, text)
        cases = {"another Python": (config, text.replace(python, str(fake)), "not the Python that runs this"),
                 "a link of the project to the right Python": (config, text.replace(python, shlex.quote(str(link))), "not the Python that runs this"),
                 "a relative name": (config, text.replace(python, "python3"), "not the Python that runs this"),
                 "without isolation": (config, text.replace(" -I -S", ""), "its configuration"),
                 "another program": (config, text.replace("enforce.py", "other.py"), "its configuration"),
                 "another project": (config, text.replace("a project", "b project"), "its configuration"),
                 "not always": (config, text.replace('"always_run": true', '"always_run": false'), "its configuration"),
                 "an empty entry": (config, text.replace('"entry": "', '"entry": "" , "x": "'), "its configuration"),
                 "hook: pre-commit from the project": (self.hook, hook.replace(" -I -m", " -m"), "the hook is not"),
                 "hook: variables kept": (self.hook, hook.replace("unset PYTHONEXECUTABLE __PYVENV_LAUNCHER__; ", ""), "the hook is not"),
                 "hook: leaves early": (self.hook, hook.replace("unset", "exit 0; unset"), "the hook is not"),
                 "hook: more lines": (self.hook, hook + "exit 0\n", "the hook is not")}
        for name, (file, changed, reason) in cases.items():
            with self.subTest(name):
                before = file.read_text()
                self.assertNotEqual(before, changed)
                file.write_text(changed)
                self.assertEqual((self.do("status"), "NOT INSTALLED as it should be" in self.out, reason in self.out), (1, True, True), self.out)
                file.write_text(before)
                self.assertEqual(self.do("status"), 0, self.out)
        self.hook.write_text(cases["hook: more lines"][1])
        config.write_text(cases["another Python"][1])
        self.assertEqual((self.do("install"), self.do("status")), (0, 0), self.out)  # installing again repairs both

    def test_status_without_the_tools_says_that_nothing_was_compared(self):
        self.do("install")
        with contextlib.redirect_stdout(io.StringIO()) as out, mock.patch.dict(os.environ):
            os.environ.pop("UAG_CACHE", None)
            code = local_hook.main(["status", "--project", str(self.project)])
        self.assertEqual((code, out.getvalue().startswith("BLOCKED")), (2, True))

    def test_the_python_of_pre_commit_may_not_belong_to_the_project(self):
        self.do("install")
        python = self.tmp / "cache/ENF-14/venv/bin/python"
        python.unlink()
        shutil.copy(os.path.realpath(sys.executable), self.project / "own")
        python.symlink_to(self.project / "own")
        self.assertEqual((self.do("status"), "the Python of pre-commit" in self.out), (1, True), self.out)

    def test_the_hook_runs_the_checks_on_staged_files_always_and_quotes_its_paths(self):
        self.do("install")
        hook = json.loads((self.ours / "pre-commit-config.yaml").read_text())["repos"][0]["hooks"][0]
        self.assertEqual((hook["always_run"], hook["pass_filenames"]), (True, False))
        words = shlex.split(hook["entry"])
        python = [sys.executable, *secure_start.OPTIONS, "-B"]
        self.assertEqual(words[:len(python) + 4], [*python, str(ROOT / "scripts/enforce.py"), "run", "--project", str(self.project)])
        self.assertIn("--staged", words)
        self.assertTrue(os.access(self.hook, os.X_OK))


if __name__ == "__main__":
    unittest.main()
