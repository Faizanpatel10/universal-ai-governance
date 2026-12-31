"""Setting up other projects: nothing of theirs is lost, everything can be undone, and a broken setup is noticed.

The framework used here is a small Git repository with this repository's real rules, instructions and launcher.
The projects are throwaway repositories. The tools themselves do not run; scripts/verify_phase4.py runs them.
"""
import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import agent_instructions as ai  # noqa: E402
import installer  # noqa: E402
import local_hook  # noqa: E402
import secure_start  # noqa: E402
import uag  # noqa: E402

ALL = ["AGENTS.md", "CLAUDE.md", "GEMINI.md", "opencode.json", ".agents/rules/uag-governance.md", "governance/RULES.md", "governance/uag.py",
       "governance/instructions/project.md", "governance/instructions/generated.lock.json", "uag-profile.json"]


def git(cwd, *args):
    return subprocess.run(["git", "-c", "user.name=fixture", "-c", "user.email=fixture@localhost", *args],
                          cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


def snapshot(folder, private=()):
    """Every file with its content, link target or mode. Of .git only the configuration."""
    found = {}
    for path in sorted(Path(folder).rglob("*")):
        name = path.relative_to(folder).as_posix()
        if name.startswith(".git/") and name not in (".git/config", *private):
            continue
        found[name] = os.readlink(path) if path.is_symlink() else (path.read_bytes(), path.stat().st_mode) if path.is_file() else "directory"
    return found


class Case(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.framework = self.tmp / "frame work"
        for name in (ai.RULES, ai.FRAMEWORK, installer.LAUNCHER_SOURCE):
            (self.framework / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(ROOT / name, self.framework / name)
        git(self.framework, "init", "-q", "-b", "main")
        self.release("one")
        for module in (installer, ai):
            patcher = mock.patch.object(module, "FRAMEWORK_ROOT", self.framework)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.project = self.new_project({"README.md": "mine\n", "app.py": "x = 1\n"})

    def release(self, text):
        """A new framework version with other instructions and another launcher."""
        for name, line in ((ai.FRAMEWORK, f"\nVersion {text}.\n"), (installer.LAUNCHER_SOURCE, f"# version {text}\n")):
            with (self.framework / name).open("a") as file:
                file.write(line)
        git(self.framework, "add", "-A")
        git(self.framework, "commit", "-q", "-m", text)

    def new_project(self, files, name="my project"):
        project = self.tmp / name
        project.mkdir()
        git(project, "init", "-q", "-b", "main")
        for path, content in files.items():
            self.write(path, content, project)
        return project

    def write(self, path, content, project=None):
        file = (project or self.project) / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(content if isinstance(content, bytes) else content.encode())

    def uag(self, *args, project=None):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = uag.main(["--project", str(project or self.project), *map(str, args)])
        return code, out.getvalue()

    def do(self, *args, code=0, says=""):
        got, out = self.uag(*args)
        self.assertEqual(got, code, out)
        self.assertIn(says, out)
        return out


class InstallTests(Case):
    def test_without_write_there_is_only_a_plan(self):
        before = snapshot(self.project)
        out = self.do("install", "--checks", "enforcement", says="PLAN ONLY")
        self.assertIn("create CLAUDE.md", out)
        self.assertEqual(snapshot(self.project), before)
        self.assertFalse(installer.previous(self.project).exists())

    def test_install_and_uninstall_leave_the_project_as_it_was(self):
        before, framework = snapshot(self.project), snapshot(self.framework)
        self.do("install", "--checks", "enforcement,testing", "--write", says="DONE")
        self.assertEqual({n for n, v in snapshot(self.project).items() if v != "directory"} - set(before), set(ALL))
        self.do("check", says="VALID")
        self.do("uninstall", says="PLAN ONLY")
        self.do("check", says="VALID")
        self.do("uninstall", "--write", says="DONE")
        self.assertEqual(snapshot(self.project), before)
        self.assertEqual(snapshot(self.framework), framework)

    def test_a_file_that_is_there_already_is_never_replaced(self):
        def link(name, target):
            def make():
                (self.project / name).parent.mkdir(parents=True, exist_ok=True)
                (self.project / name).symlink_to(target)
            return make
        outside = self.tmp / "outside"
        outside.mkdir()
        cases = {"AGENTS.md": lambda: self.write("AGENTS.md", "mine"), "CLAUDE.md": lambda: self.write("CLAUDE.md", "mine"),
                 "opencode.json": lambda: self.write("opencode.json", "{}"), "governance/RULES.md": lambda: self.write("governance/RULES.md", "mine"),
                 "governance/uag.py": lambda: self.write("governance/uag.py", "mine"), "GEMINI.md": lambda: (self.project / "GEMINI.md").mkdir(),
                 "CLAUDE.md: is a link": link("CLAUDE.md", "README.md"), "governance/uag.py: exists": link("governance/uag.py", "nowhere"),
                 "governance/RULES.md: a directory on the way": link("governance", outside), ".agents/rules/uag-governance.md": lambda: self.write(".agents", "a file")}
        for conflict, make in cases.items():
            git(self.project, "clean", "-q", "-fdx", "-e", "README.md", "-e", "app.py")
            with self.subTest(conflict):
                make()
                before = snapshot(self.project)
                self.assertIn(f"CONFLICT {conflict}", self.do("install", "--write", code=3, says="nothing was written"))
                self.assertEqual((snapshot(self.project), list(outside.iterdir())), (before, []))

    def test_a_merge_comes_out_again_byte_for_byte(self):
        for number, text in enumerate((b"# Mine\r\n\r\nUse tabs.", b"# Mine\n", b"# Mine\n\n\n", b"no newline", b"", b"\xef\xbb\xbfwith a mark\r\n")):
            with self.subTest(text=text):
                self.write("CLAUDE.md", text)
                before = snapshot(self.project)
                self.do("install", "--write", code=3, says="With --merge")
                self.do("install", "--merge", "--write")
                merged = (self.project / "CLAUDE.md").read_bytes()
                self.assertTrue(merged.startswith(text) and ai.BEGIN.encode() in merged)
                self.do("check", says="VALID")
                self.release(f"for merge {number}")
                self.do("upgrade", "--write", says="DONE")
                self.assertTrue((self.project / "CLAUDE.md").read_bytes().startswith(text))
                self.do("uninstall", "--write")
                self.assertEqual(snapshot(self.project), before)

    def test_text_added_around_a_merged_block_survives(self):
        self.write("AGENTS.md", "first\n")
        self.do("install", "--merge", "--write")
        file = self.project / "AGENTS.md"
        file.write_text("new start\n" + file.read_text() + "new end\n")
        self.release("two")
        self.do("upgrade", "--write", says="update block in AGENTS.md")
        self.assertIn("Version two.", file.read_text())
        self.do("uninstall", "--write", says="remove the block from AGENTS.md")
        self.assertEqual(file.read_text(), "new start\nfirst\nnew end\n")

    def test_the_project_s_own_profile_and_instructions_are_kept(self):
        own = {"uag-profile.json": '{"schema": "uag-profile/1", "specification_workflows": [], "superpowers": true}\n', ai.PROJECT: "# Ours\n\nRun make.\n"}
        for path, text in own.items():
            self.write(path, text)
        before = snapshot(self.project)
        self.do("install", "--checks", "enforcement", "--write", says="the checks enforcement are not added")
        self.assertIn("Run make.", (self.project / "AGENTS.md").read_text())
        self.do("check", says="VALID")
        self.do("uninstall", "--write", says="KEPT uag-profile.json")
        self.assertEqual(snapshot(self.project), before)

    def test_only_the_chosen_agents_get_files(self):
        self.do("install", "--agents", "codex,claude", "--write")
        self.assertEqual({p for p in ai.AGENTS.values() if p and (self.project / p).exists()}, {"CLAUDE.md"})
        self.assertTrue((self.project / "AGENTS.md").exists())
        self.do("check", says="VALID")
        with self.assertRaises(SystemExit):
            self.uag("install", "--agents", "claude,unknown")

    def test_a_failed_write_puts_everything_back(self):
        self.write("AGENTS.md", "mine\n")
        before, real, calls = snapshot(self.project), installer.put, []

        def failing(project, path, data, *more):
            calls.append(path)
            if len(calls) == 5:
                raise OSError("disk full")
            real(project, path, data, *more)
        with mock.patch.object(installer, "put", failing):
            self.do("install", "--merge", "--write", code=2, says="disk full")
        self.assertEqual(snapshot(self.project), before)
        self.do("rollback", code=1, says="E_NO_PREVIOUS")

    def test_two_actions_do_not_run_at_the_same_time(self):
        with installer.only_one(self.project):
            self.do("install", "--write", code=1, says="E_BUSY")
        self.do("install", "--write", says="DONE")
        with installer.only_one(self.project):
            self.do("rollback", "--write", code=1, says="E_BUSY")

    def test_what_an_action_left_that_never_began_is_cleared_away(self):
        """It was killed while it copied files, so before its state was complete. A file of somebody else stays."""
        store = self.project / ".git/uag-previous"
        for name, other in (("open-000001-0123456789abcdef", None), ("open-000002-0123456789abcdef", "note.txt")):
            (store / name).mkdir(parents=True)
            (store / name / installer.sha(b"x")).write_bytes(b"x")
            (store / name / ".uag-0123456789abcdef-01234567").write_bytes(b"h")
            if other:
                (store / name / other).write_text("mine")
        self.do("install", "--write", says="DONE")
        left = sorted(p.relative_to(store).as_posix() for p in store.glob("open-*/*"))
        self.assertEqual((left, (store / "open-000001-0123456789abcdef").exists()), (["open-000002-0123456789abcdef/note.txt"], False))

    def test_unusable_places_are_refused(self):
        plain = self.tmp / "plain"
        plain.mkdir()
        (self.project / "sub").mkdir()
        for place in (plain, self.project / "sub", self.framework, self.tmp / "absent"):
            with self.subTest(place.name):
                code, out = self.uag("install", "--write", project=place)
                self.assertEqual((code, "E_PROJECT" in out), (1, True), out)
        self.do("uninstall", code=1, says="E_NOT_INSTALLED")
        self.do("upgrade", code=1, says="E_NOT_INSTALLED")
        self.write(ai.LOCK, "{}")
        self.do("install", "--write", code=2)
        (self.project / ai.LOCK).unlink()
        self.do("install", "--write")
        self.do("install", "--write", code=1, says="E_INSTALLED")

    def test_a_framework_with_local_changes_or_without_a_version_is_refused(self):
        self.write(ai.RULES, "changed", self.framework)
        self.do("install", "--write", code=2, says="local changes")
        git(self.framework, "checkout", "-q", ".")
        shutil.rmtree(self.framework / ".git")
        self.do("install", "--write", code=2, says="not a Git checkout")
        self.assertFalse((self.project / "AGENTS.md").exists())


class UpgradeTests(Case):
    def setUp(self):
        super().setUp()
        self.do("install", "--write")
        self.one = snapshot(self.project)

    def test_upgrade_and_rollback(self):
        self.do("upgrade", says="UP TO DATE")
        old = git(self.framework, "rev-parse", "HEAD")
        self.release("two")
        self.do("check", code=1, says="E_FRAMEWORK")
        self.do("upgrade", says="PLAN ONLY")
        self.assertEqual(snapshot(self.project), self.one)
        self.do("upgrade", "--write", says=f"upgrade from {old[:12]}")
        self.assertIn("Version two.", (self.project / "AGENTS.md").read_text())
        self.assertIn("# version two", (self.project / "governance/uag.py").read_text())
        self.do("check", says="VALID")
        two = snapshot(self.project)
        self.do("rollback", says="PLAN ONLY")
        self.assertEqual(snapshot(self.project), two)
        self.do("rollback", "--write", says=f"checkout {old[:12]}")
        self.assertEqual(snapshot(self.project), self.one)
        self.do("rollback", "--write", code=1, says="E_NO_PREVIOUS")
        git(self.framework, "checkout", "-q", old)
        self.do("check", says="VALID")

    def test_going_back_to_an_older_framework_is_called_that(self):
        self.release("two")
        self.do("upgrade", "--write")
        git(self.framework, "checkout", "-q", "HEAD~1")
        self.do("upgrade", says="DOWNGRADE from")

    def test_edited_generated_files_stop_an_upgrade(self):
        self.release("two")
        for path in ("AGENTS.md", "governance/RULES.md", "governance/uag.py", ai.PROJECT):
            with self.subTest(path):
                original = (self.project / path).read_bytes()
                (self.project / path).write_bytes(original + b"edited\n") if path != ai.PROJECT else (self.project / path).unlink()
                before = snapshot(self.project)
                self.do("upgrade", "--write", code=3, says=f"CONFLICT {path}")
                self.assertEqual(snapshot(self.project), before)
                (self.project / path).write_bytes(original)

    def test_new_project_instructions_reach_the_agent_files(self):
        self.write(ai.PROJECT, "# Ours\n\nRun make.\n")
        self.do("check", code=1, says="STALE AGENTS.md")
        self.do("upgrade", "--write", says="update AGENTS.md")
        self.assertIn("Run make.", (self.project / "AGENTS.md").read_text())
        self.do("check", says="VALID")

    def test_agents_can_be_dropped_and_added(self):
        self.do("upgrade", "--agents", "claude", "--write", says="remove GEMINI.md")
        self.assertFalse((self.project / ".agents").exists())
        self.do("check", says="VALID")
        self.do("upgrade", "--agents", "claude,gemini", "--write", says="create GEMINI.md")
        self.do("check", says="VALID")
        self.write("GEMINI.md", "edited")
        self.do("upgrade", "--agents", "claude", "--write", code=3, says="CONFLICT GEMINI.md: it was edited")
        self.assertEqual((self.project / "GEMINI.md").read_text(), "edited")

    def test_a_rollback_never_overwrites_later_work(self):
        self.release("two")
        self.do("upgrade", "--write")
        two = snapshot(self.project)
        self.write("AGENTS.md", "later work")
        self.do("rollback", "--write", code=3, says="CONFLICT AGENTS.md: it was changed since")
        self.assertEqual((self.project / "AGENTS.md").read_text(), "later work")
        (self.project / "AGENTS.md").write_bytes(two["AGENTS.md"][0])
        kept = installer.previous(self.project)
        name = json.loads((kept / "state.json").read_text())["files"]["AGENTS.md"]["before"]
        (kept / name).write_text("altered")
        self.do("rollback", "--write", code=3, says="CONFLICT AGENTS.md: the kept copy was altered")
        self.assertEqual(snapshot(self.project), two)

    def test_uninstall_keeps_what_is_the_project_s_own_and_can_be_undone(self):
        self.write("CLAUDE.md", "edited")
        self.write(ai.PROJECT, "# Ours\n")
        self.write("records/r.json", "{}")
        before = snapshot(self.project)
        out = self.do("uninstall", "--write")
        for line in ("KEPT CLAUDE.md: it was edited", f"KEPT {ai.PROJECT}", "KEPT records/", "remove uag-profile.json"):
            self.assertIn(line, out)
        left = {n for n, v in snapshot(self.project).items() if v != "directory"}
        self.assertEqual(left, {".git/config", "README.md", "app.py", "CLAUDE.md", ai.PROJECT, "records/r.json"})
        self.assertEqual(subprocess.run(["git", "config", "--local", "uag.home"], cwd=self.project).returncode, 1)
        self.do("rollback", "--write", says="Undo the last action, 'uninstall'")
        self.assertEqual(snapshot(self.project), before)

    def test_uninstall_keeps_a_merged_block_that_was_edited(self):
        self.do("uninstall", "--write")
        self.write("CLAUDE.md", "mine\n")
        self.do("install", "--merge", "--write")
        self.write("CLAUDE.md", edited := (self.project / "CLAUDE.md").read_text().replace("# Claude Code", "# Claude Code, edited"))
        self.do("uninstall", "--write", says="KEPT CLAUDE.md: its generated block was edited")
        self.assertEqual((self.project / "CLAUDE.md").read_text(), edited)

    def test_uninstall_waits_for_the_hook_to_be_removed(self):
        self.write(f".git/{local_hook.CONFIG}", "{}")
        self.do("uninstall", "--write", code=1, says="E_HOOK")
        self.assertEqual(snapshot(self.project), self.one)


class DetectTests(Case):
    def test_projects_are_recognised(self):
        cases = {
            "python": ({"pyproject.toml": "", "a.py": "", "uv.lock": ""}, ["python"], ["Python"], "Python package", ["testing", "enforcement", "supply-chain"]),
            "node": ({"package.json": "{}", "a.ts": "", "package-lock.json": "{}", "node_modules/x/a.py": ""}, ["javascript"], ["TypeScript"], "Node.js",
                     ["testing", "enforcement", "supply-chain"]),
            "dotnet": ({"src/A.csproj": "<Project/>", "src/A.cs": "", "App.sln": ""}, ["dotnet"], ["C#"], ".NET solution", ["testing", "enforcement"]),
            "rust": ({"Cargo.toml": "", "Cargo.lock": "", "src/main.rs": ""}, [], [], "Rust", ["enforcement", "supply-chain"]),
            "go": ({"go.mod": "module x", "main.go": ""}, [], [], "Go", ["enforcement", "supply-chain"]),
            "terraform": ({"main.tf": ""}, [], [], "Terraform", ["enforcement", "supply-chain"]),
            "documents": ({"README.md": ""}, [], [], None, ["enforcement"]),
            "ignored": ({".gitignore": "build\n", "build/a.py": "", "go.mod": ""}, [], [], "Go", ["enforcement", "supply-chain"])}
        for name, (files, languages, analysed, kind, checks) in cases.items():
            with self.subTest(name):
                project = self.new_project(files, name)
                found = installer.detect(project)
                self.assertEqual((found["languages"], found["analysed"], installer.fitting(found)), (languages, analysed, checks))
                self.assertEqual(kind in found["kinds"], kind is not None)
                before = snapshot(project)
                code, out = self.uag("detect", project=project)
                self.assertEqual((code, "no other test runner is supported" in out), (0, "testing" in checks))
                self.assertEqual(snapshot(project), before)
                code, out = self.uag("install", "--checks", ",".join(checks), "--write", project=project)
                self.assertEqual(code, 0, out)
                self.assertEqual(installer.problems_of(project), [])
                self.assertEqual(installer.detect(project)["languages"], languages)

    def test_a_check_with_nothing_to_check_is_refused(self):
        project = self.new_project({"README.md": ""}, "empty")
        for check in ("testing", "supply-chain"):
            code, out = self.uag("install", "--checks", check, "--write", project=project)
            self.assertEqual((code, f"nothing to check for {check}" in out, (project / "AGENTS.md").exists()), (1, True, False), out)

    def test_running_applications_are_hinted_at_and_workflows_selected(self):
        self.write("playwright.config.ts", "")
        self.write("docs/openapi.json", "{}")
        self.write("t/T.csproj", '<PackageReference Include="Testcontainers" />')
        self.write("openspec/project.md", "")
        out = self.do("detect")
        for text in ("web-ui", "http-api: docs/openapi.json", "service-integration", "openspec"):
            self.assertIn(text, out)
        self.do("install", "--write")
        self.assertEqual(json.loads((self.project / "uag-profile.json").read_text())["specification_workflows"], ["openspec"])
        self.do("uninstall", "--write")
        self.write(".planning/x", "")
        self.do("install", "--write", code=1, says="E_CONFLICT")


class CheckTests(Case):
    def test_a_broken_setup_or_configuration_is_named(self):
        self.do("install", "--checks", "enforcement,testing", "--write")
        good = snapshot(self.project)
        profile = json.loads((self.project / "uag-profile.json").read_text())

        def changed(**changes):
            return lambda: self.write("uag-profile.json", json.dumps({**profile, **changes}))

        def lock(change):
            data = json.loads((self.project / ai.LOCK).read_text())
            change(data)
            self.write(ai.LOCK, json.dumps(data))
        cases = {
            "'enforcment' is not a section": changed(enforcment={}), "E_UNKNOWN_WORKFLOW": changed(specification_workflows=["x"]),
            "E_CONFLICT": changed(specification_workflows=["openspec", "spec-kit"]), "E_UNKNOWN_LANGUAGE": changed(testing={"languages": ["cobol"], "tools": []}),
            "E_INCOMPATIBLE_TOOL": changed(testing={"languages": ["python"], "tools": ["stryker-js"]}), "wrong type at profile.enforcement": changed(enforcement=[]),
            "'fail_on' must hold": changed(supply_chain={"fail_on": ["LOW"]}), "missing or not JSON": lambda: self.write("uag-profile.json", "{"),
            "E_DRIFT: MODIFIED CLAUDE.md": lambda: self.write("CLAUDE.md", "x"), "E_DRIFT: MISSING GEMINI.md": lambda: (self.project / "GEMINI.md").unlink(),
            "governance/uag.py is missing or was edited": lambda: self.write("governance/uag.py", "x"),
            "E_DRIFT: governance/instructions/generated.lock.json: 'agents'": lambda: lock(lambda d: d.update(agents=["x"])),
            "E_NOT_OURS": lambda: lock(lambda d: d.pop("setup")), "E_FRAMEWORK: the project was set up with 000000000000": lambda: lock(lambda d: d["setup"].update(framework="0" * 40))}
        for text, breaks in cases.items():
            with self.subTest(text):
                breaks()
                self.do("check", code=1, says=text)
                if "E_" in text or "is not a section" in text:
                    self.assertIn(self.uag("verify")[0], (1, 2))
                for name, value in good.items():
                    if isinstance(value, tuple):
                        self.write(name, value[0])
        self.do("check", says="VALID")


class VerifyTests(Case):
    def setUp(self):
        super().setUp()
        self.do("install", "--write")

    def verify(self, results, *args):
        commands = {name: [sys.executable, "-c", f"print('output of {name}'); raise SystemExit({code})"] for name, code in results.items()}
        with mock.patch.object(uag, "tasks", lambda *_: commands):
            return self.uag("verify", *args)

    def test_the_worst_result_decides(self):
        for results, code, verdict in (({"a": 0, "b": 0}, 0, "PASS: 2 of 2"), ({"a": 0, "b": 3}, 3, "INCONCLUSIVE: 1 of 2"), ({"a": 3, "b": 2}, 2, "BLOCKED: 0 of 2"),
                                       ({"a": 2, "b": 1, "c": 0}, 1, "FAIL: 1 of 3"), ({"a": 77}, 2, "BLOCKED: 0 of 1"), ({"a": -9}, 2, "BLOCKED: 0 of 1")):
            with self.subTest(results):
                got, out = self.verify(results)
                self.assertEqual((got, verdict in out), (code, True), out)
        self.assertIn("output of b", self.verify({"a": 0, "b": 1})[1])

    def test_what_was_not_run_is_said(self):
        code, out = self.verify({"tests python": 0, "tests dotnet": 0, "enforcement": 1}, "--only", "tests")
        self.assertEqual((code, "NOT_RUN        enforcement" in out, "PASS: 2 of 3 selected checks passed; the others were not run" in out), (0, True, True), out)
        code, out = self.verify({"enforcement": 0}, "--only", "mutation")
        self.assertEqual((code, "E_NOT_SELECTED" in out), (1, True), out)
        code, out = self.verify({})
        self.assertEqual((code, "only the setup was checked" in out), (0, True), out)

    def test_nothing_runs_on_a_broken_setup(self):
        self.write("CLAUDE.md", "edited")
        code, out = self.verify({"a": 0})
        self.assertEqual((code, "E_DRIFT" in out, "PASS" in out), (1, True, False), out)
        self.do("run", "enforce", "profile", code=1, says="E_DRIFT")
        self.do("fetch", code=1, says="E_DRIFT")

    def test_the_profile_decides_what_runs_and_what_is_fetched(self):
        profile = {"specification_workflows": ["openspec"], "enforcement": {}, "supply_chain": {}, "ai_evaluation": {},
                   "testing": {"languages": ["python", "dotnet"], "tools": ["mutmut", "hypothesis", "playwright"]}}
        self.write("claims/R-1.json", "{}")
        found = uag.tasks(self.project, profile, Path("/c"), Path("/r"))
        self.assertEqual(list(found), ["traceability", "claim R-1", "tests python", "mutation python", "tests dotnet", "properties", "browser", "enforcement",
                                       "supply-chain", "ai-evaluation"])
        self.assertEqual(found["mutation python"], [*secure_start.python(), str(uag.SCRIPTS / "test_integrity.py"), "mutate", "--project", str(self.project), "--cache", "/c",
                                                        "--report", "/r/mutation-python.json", "--language", "python"])
        self.assertEqual(uag.upstreams_for(profile), ["ENF-17", "ENF-18", "ENF-19", "ENF-20", "ENF-21", "TEST-07", "TEST-08", "TEST-10", "TEST-11"])
        nothing = {"specification_workflows": []}
        self.assertEqual((uag.tasks(self.project / "none", nothing, Path("/c"), Path("/r")), uag.upstreams_for(nothing)), ({}, []))

    def test_only_missing_tools_are_fetched(self):
        calls = []
        runner = mock.Mock(run=lambda command: calls.append(command) or subprocess.CompletedProcess(command, 0))
        with mock.patch.object(uag, "upstreams_for", lambda profile: ["ENF-17", "ENF-18"]), \
                mock.patch.object(uag.ti, "missing", lambda cache, name: ["gone"] if name == "ENF-18" else []), \
                mock.patch.object(uag, "subprocess", runner), mock.patch.object(uag, "ready", lambda project: {}):
            self.do("fetch", "--cache", "/c", says="to fetch: ENF-18")
        self.assertEqual([c[len(secure_start.python()) + 1:] for c in calls], [["fetch", "--cache", "/c", "ENF-18"]])

    def test_an_outdated_vulnerability_database_is_renewed(self):
        for state, tools_code, renewed in (("OK", 0, False), ("OUTDATED", 0, True), ("MISSING", 0, True), ("OUTDATED", 2, False)):
            with self.subTest(state=state, tools_code=tools_code):
                calls = []
                runner = mock.Mock(run=lambda command: calls.append(Path(command[len(secure_start.python())]).name) or subprocess.CompletedProcess(command, tools_code))
                with mock.patch.object(uag, "ready", lambda project: {"supply_chain": {"database_max_age_hours": 5}}), \
                        mock.patch.object(uag.ti, "missing", lambda cache, name: ["gone"] if tools_code else []), mock.patch.object(uag, "subprocess", runner), \
                        mock.patch.object(uag.trivy_database, "check", lambda dest, hours: (state, f"{dest.name} within {hours}", {})):
                    out = self.do("fetch", "--cache", "/c", code=tools_code)
                self.assertEqual(calls, ["upstreams.py"] * bool(tools_code) + ["trivy_database.py"] * renewed)
                self.assertEqual("ENF-20 within 5" in out, not tools_code)


class LauncherTests(Case):
    """The launcher as a program of its own, with a whole copy of the framework's scripts."""

    def setUp(self):
        super().setUp()
        shutil.rmtree(self.framework / "scripts")
        shutil.copytree(ROOT / "scripts", self.framework / "scripts", ignore=shutil.ignore_patterns("__pycache__"))
        for name in ("01-ai-governance/integrations", "02-testing-and-validation/integrations", "03-independent-enforcement"):
            shutil.copytree(ROOT / name, self.framework / name, ignore=shutil.ignore_patterns("node_modules", "__pycache__"))
        self.release("whole")

    def launch(self, *args, **env):
        done = subprocess.run([sys.executable, "governance/uag.py", *args], cwd=self.project, capture_output=True, text=True,
                              env={**{k: v for k, v in os.environ.items() if k != "UAG_HOME"}, "PYTHONDONTWRITEBYTECODE": "1", **env})
        return done.returncode, done.stdout + done.stderr

    def test_the_project_finds_its_framework_or_says_how(self):
        self.do("install", "--write")
        self.assertEqual(self.launch("check"), (0, "VALID: the setup is complete and current, and the profile can be used\n"))
        self.assertEqual(self.launch("run", "workflow_profile", "check"), (0, "VALID: specification workflow none\n"))
        self.write("requirements.json", '{"requirements": {"R-1": {"description": "x", "required_tests": []}}}')
        code, out = self.launch("run", "check_completion", "run", "--requirement", "R-1", "--out", "one", "--", sys.executable, "-c", "print('ran')")
        self.assertEqual((code, (self.project / "records/one.json").is_file()), (0, True), out)
        self.write("CLAUDE.md", "edited")
        self.assertEqual(self.launch("check")[0], 1)
        git(self.project, "config", "--local", "--unset", "uag.home")
        code, out = self.launch("verify")
        self.assertEqual((code, "nothing was checked" in out and "git config uag.home" in out), (2, True), out)
        self.assertEqual(self.launch("rollback", UAG_HOME=str(self.framework))[0], 3)

    def test_the_command_for_all_projects_is_separate_and_optional(self):
        folder = self.tmp / "bin"
        self.do("command", "install", "--bin", folder, code=1, says="is not a directory")
        folder.mkdir()
        with self.assertRaises(SystemExit):
            self.uag("command", "install")
        with mock.patch.object(uag, "SCRIPTS", self.framework / "scripts"):
            self.do("command", "install", "--bin", folder, says="INSTALLED")
        done = subprocess.run([str(folder / "uag"), "detect"], cwd=self.project, capture_output=True, text=True, env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
        self.assertEqual((done.returncode, "python" in done.stdout), (0, True), done.stderr)
        self.do("command", "install", "--bin", folder, says="INSTALLED")
        self.do("command", "remove", "--bin", folder, says="REMOVED")
        self.assertEqual(list(folder.iterdir()), [])
        self.do("command", "remove", "--bin", folder, code=1, says="does not exist")
        (folder / "uag").write_text("someone else's")
        for change in ("install", "remove"):
            self.do("command", change, "--bin", folder, code=1, says="was not written by this framework")
        self.assertEqual((folder / "uag").read_text(), "someone else's")


if __name__ == "__main__":
    unittest.main()
