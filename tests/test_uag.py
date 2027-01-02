"""Setting up other projects: nothing of theirs is lost, everything can be undone, and a broken setup is noticed.

The framework used here is a small Git repository with this repository's real rules, instructions and launcher.
The projects are throwaway repositories. The tools themselves do not run; scripts/verify_phase4.py runs them.
"""
import contextlib
import io
import json
import os
import re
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

    def test_mixed_layout_lists_candidates_without_promising_runner_support(self):
        project = self.new_project({"api/pyproject.toml": "", "api/main.py": "",
                                    "web/package.json": "{}", "web/src/main.js": "",
                                    "client/Client.csproj": "<Project/>", "client/Main.cs": "",
                                    ".gitignore": "generated/\n", "generated/package.json": "{}",
                                    "web/node_modules/dep/package.json": "{}"}, "mixed")
        before = snapshot(project)
        found = installer.detect(project)
        self.assertEqual(set(found["components"]), {"api", "web", "client"})
        for root, marker in (("api", "api/pyproject.toml"), ("web", "web/package.json"), ("client", "client/Client.csproj")):
            self.assertEqual([m["marker"] for m in found["components"][root]], [marker])
        code, out = self.uag("detect", project=project)
        self.assertEqual(code, 0, out)
        for root in found["components"]:
            self.assertIn(f"Component candidate {root}:", out)
        self.assertIn("Detection does not establish runner compatibility or monorepo support", out)
        self.assertEqual(snapshot(project), before)

    def test_components_have_their_own_folder_kind_and_markers(self):
        project = self.new_project({"services/api/pyproject.toml": "", "services/api/requirements.txt": "", "services/api/src/main.py": "",
                                    "web/package.json": "{}", "web/Dockerfile": "", "client/Client.csproj": "<Project/>", "go.mod": "module x"}, "kinds")
        expected = {".": [("Go", "go.mod")], "client": [(".NET project", "client/Client.csproj")],
                    "services/api": [("Python package", "services/api/pyproject.toml"), ("Python", "services/api/requirements.txt")],
                    "web": [("container image", "web/Dockerfile"), ("Node.js", "web/package.json")]}
        found = installer.detect(project)["components"]
        self.assertEqual({root: [(m["kind"], m["marker"]) for m in markers] for root, markers in found.items()}, expected)
        code, out = self.uag("detect", project=project)
        self.assertEqual(code, 0, out)
        self.assertEqual([line for line in out.splitlines() if line.startswith("Component candidate ")],
                         [f"Component candidate {root}: " + ", ".join(f"{kind} ({marker})" for kind, marker in markers) for root, markers in expected.items()])

    def test_only_a_mixed_layout_is_called_mixed(self):
        for name, files, mixed in (
                ("one component", {"pyproject.toml": "", "a.py": ""}, False),
                ("one nested component", {"app/package.json": "{}", "app/a.js": ""}, False),
                ("two components of one language", {"a/pyproject.toml": "", "a/a.py": "", "b/pyproject.toml": "", "b/b.py": ""}, True),
                ("two languages in one component", {"pyproject.toml": "", "a.py": "", "b.js": ""}, True)):
            with self.subTest(name):
                code, out = self.uag("detect", project=self.new_project(files, name))
                self.assertEqual((code, "Mixed layout: " in out, "does not establish runner compatibility" in out), (0, mixed, mixed), out)
                self.assertIn("These are candidate checks, not confirmed runners.", out)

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


class StatusTests(Case):
    def status_report(self, *args):
        before = snapshot(self.project)
        with mock.patch.object(uag.upstreams, "fetch", side_effect=AssertionError("status must never fetch")), \
             mock.patch.object(uag.upstreams, "verify", side_effect=AssertionError("status must never verify pins")), \
             mock.patch.object(uag, "tasks", side_effect=AssertionError("status must never execute tests")), \
             mock.patch.object(uag.ti, "missing", side_effect=AssertionError("status must only inspect cache presence")):
            code, output = self.uag("status", "--json", *args)
        self.assertEqual(code, 0, output)
        self.assertEqual(snapshot(self.project), before)
        data = json.loads(output)
        self.assertEqual(data["schema"], "uag-status/1")
        self.assertEqual(data["runtime_availability"], "NOT_CHECKED")
        self.assertEqual(len(data["tools"]), 21)
        self.assertEqual({t["id"] for t in data["tools"]},
                         {e["id"] for e in json.loads((ROOT / "governance/upstream-registry.json").read_text())["repositories"]})
        self.assertTrue(all(t["runtime"] == "NOT_RUN" and t["pin"] for t in data["tools"]))
        return data, {tool["id"]: tool for tool in data["tools"]}

    def test_uninstalled_status_is_explicit_and_creates_no_cache(self):
        cache = self.tmp / "unused"
        data, tools = self.status_report("--cache", cache)
        self.assertEqual(data["setup"], "NOT_INSTALLED")
        self.assertEqual(tools["TEST-10"]["selection"], "UNKNOWN")
        self.assertEqual(tools["ENF-14"]["selection"], "MANUAL_OPTIONAL")
        self.assertTrue(all(t["cache"] == "MISSING" for t in tools.values()))
        self.assertFalse(cache.exists())

    def test_selection_distinguishes_manual_and_cached_without_verification(self):
        self.do("install", "--checks", "testing,enforcement", "--write")
        cache = self.tmp / "cache"
        (cache / "TEST-10").mkdir(parents=True)
        (cache / "ENF-17").write_text("not a cache directory")
        (cache / "ENF-18").symlink_to(cache / "TEST-10")
        before = snapshot(cache)
        data, tools = self.status_report("--cache", cache)
        self.assertEqual(data["setup"], "VALID")
        self.assertEqual({i for i, t in tools.items() if t["selection"] == "SELECTED"},
                         {"TEST-10", "ENF-17", "ENF-18", "ENF-19"})
        self.assertEqual(tools["GOV-01"]["selection"], "NOT_SELECTED")
        self.assertEqual(tools["GOV-05"]["selection"], "INSTRUCTIONS_ONLY")
        self.assertEqual(tools["TEST-10"]["cache"], "PRESENT_UNVERIFIED")
        self.assertEqual(tools["ENF-17"]["cache"], "UNEXPECTED_ENTRY")
        self.assertEqual(tools["ENF-18"]["cache"], "LINK_UNINSPECTED")
        self.assertEqual(snapshot(cache), before)
        profile = json.loads((self.project / "uag-profile.json").read_text())
        profile.update(superpowers=True, specification_workflows=["openspec"])
        self.write("uag-profile.json", json.dumps(profile))
        data, tools = self.status_report("--cache", cache)
        self.assertEqual(data["setup"], "VALID")
        self.assertEqual(tools["GOV-01"]["selection"], "MANUAL_SELECTED")
        self.assertEqual(tools["GOV-06"]["selection"], "MANUAL_SELECTED")
        self.assertEqual(tools["GOV-02"]["selection"], "NOT_SELECTED")

    def test_invalid_profile_does_not_claim_readiness(self):
        self.do("install", "--write")
        self.write("uag-profile.json", "{")
        data, tools = self.status_report("--cache", self.tmp / "unused")
        self.assertEqual(data["setup"], "INVALID")
        self.assertEqual(tools["ENF-20"]["selection"], "UNKNOWN")
        self.assertTrue(data["problems"])

    def test_nothing_is_selected_without_a_valid_installation(self):
        for setup in ("NOT_INSTALLED", "INVALID"):
            if setup == "INVALID":
                self.do("install", "--checks", "testing,enforcement", "--write")
                self.write("uag-profile.json", "{")
            with self.subTest(setup):
                data, tools = self.status_report("--cache", self.tmp / "unused")
                self.assertEqual(data["setup"], setup)
                manual = {"GOV-03", "ENF-14", "ENF-15", "ENF-16"}
                self.assertEqual({i: t["selection"] for i, t in tools.items()},
                                 {i: "MANUAL_OPTIONAL" if i in manual else "NOT_CONFIGURED" if i == "GOV-05" else "UNKNOWN" for i in tools})

    def test_each_pin_is_the_one_in_the_registry(self):
        """The pins come from the lock files. The registry states them again, in words."""
        registry = {e["id"]: e for e in json.loads((ROOT / "governance/upstream-registry.json").read_text())["repositories"]}
        for ident, tool in self.status_report("--cache", self.tmp / "unused")[1].items():
            with self.subTest(ident):
                self.assertEqual(tool["name"].casefold(), registry[ident]["name"].casefold())
                self.assertTrue(set(tool["pin"]) & {"version", "commit"}, tool["pin"])
                for value in tool["pin"].values():
                    self.assertRegex(registry[ident]["version_pin"], rf"(?<![\w.])v?{re.escape(value)}(?![\w.])")

    def test_the_text_says_the_same_as_the_json(self):
        cache = self.tmp / "cache"
        (cache / "TEST-10").mkdir(parents=True)
        (cache / "ENF-17").write_text("not a cache directory")
        (cache / "ENF-18").symlink_to(cache / "TEST-10")
        for setup in ("NOT_INSTALLED", "VALID", "INVALID"):
            if setup == "VALID":
                self.do("install", "--checks", "testing,enforcement", "--write")
            elif setup == "INVALID":
                self.write("uag-profile.json", "{")
            with self.subTest(setup):
                data, tools = self.status_report("--cache", cache)
                lines = self.do("status", "--cache", cache).splitlines()
                self.assertEqual((data["setup"], lines[0]), (setup, f"Setup: {setup}"))
                self.assertEqual(bool(data["problems"]), setup != "VALID")
                for problem in data["problems"]:
                    self.assertIn(f"  {problem['code']}: {problem['detail']}", lines)
                shown = {line.split()[0]: line for line in lines if line.split()[0] in tools}
                self.assertEqual(set(shown), set(tools))
                for ident, tool in tools.items():
                    self.assertIn(f" {tool['name']} ({', '.join(tool['pin'].values())}): ", shown[ident])
                    self.assertTrue(shown[ident].endswith(f": {tool['selection']} | {tool['cache']} | NOT_RUN"), shown[ident])
                    self.assertEqual(lines[lines.index(shown[ident]) + 1], f"  {tool['reason']}")
                self.assertIn("no upstream was executed, verified or fetched", lines[-2])
                self.assertTrue(lines[-1].startswith("Runtime availability: NOT_CHECKED."), lines[-1])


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

    def test_report_explicitly_distinguishes_setup_partial_and_all_selected(self):
        for results, options, scope, coverage, passed, not_run in (
                ({}, (), "SETUP_ONLY", "NOT_RUN", 0, 0),
                ({"a": 0, "b": 1}, ("--only", "a"), "PARTIAL", "PARTIAL", 1, 1),
                ({"a": 0, "b": 4}, (), "ALL_SELECTED", "PARTIAL", 1, 0),
                ({"a": 4}, (), "ALL_SELECTED", "NOT_APPLICABLE", 0, 0),
                ({"a": 0}, (), "ALL_SELECTED", "PASS", 1, 0)):
            with self.subTest(scope=scope):
                code, out = self.verify(results, "--json", *options)
                data = json.loads(out)
                self.assertEqual((code, data["exit_code"], data["scope"], data["setup"]), (0, 0, scope, "PASS"))
                self.assertEqual(data["counts"]["PASS"], passed)
                self.assertEqual(data["counts"]["NOT_RUN"], not_run)
                self.assertEqual(data["counts"]["NOT_APPLICABLE"], sum(v == 4 for v in results.values()))
                self.assertEqual(data["checks_verdict"], coverage)
                self.assertEqual(len(data["checks"]), len(results))
                _, human = self.verify(results, *options)
                self.assertIn(f"Scope: {scope}", human)
                self.assertIn(f"Project-check coverage: {coverage}", human)
        self.assertIn("No project checks executed", self.verify({})[1])

    def test_complete_diagnostics_are_opt_in_and_json_reports_truncation(self):
        lines = [f"diagnostic {i:02d}" for i in range(20)]
        command = [sys.executable, "-c", f"print({chr(10).join(lines)!r}); raise SystemExit(1)"]
        with mock.patch.object(uag, "tasks", return_value={"a": command}):
            code, short = self.uag("verify")
            self.assertEqual(code, 1)
            self.assertNotIn(lines[0], short)
            self.assertIn(lines[-1], short)
            self.assertIn("use --verbose", short)
            code, verbose = self.uag("verify", "--verbose")
            self.assertEqual(code, 1)
            self.assertTrue(all(line in verbose for line in lines))
            for options, expected, truncated in (((), lines[-12:], True), (("--verbose",), lines, False)):
                code, out = self.uag("verify", "--json", *options)
                data = json.loads(out)
                self.assertEqual((code, data["verdict"], data["exit_code"]), (1, "FAIL", 1))
                self.assertEqual(data["checks"][0]["diagnostics"], expected)
                self.assertEqual(data["checks"][0]["diagnostics_truncated"], truncated)

    def test_blank_lines_at_the_end_do_not_hide_the_reason(self):
        for reason, blank in ((["the reason"], "\n" * 30), (["the reason"], " \t\r\n" * 30), ([f"line {i}" for i in range(20)] + ["the reason"], "\n" * 30)):
            output = "\n".join(reason) + "\n" + blank
            command = [sys.executable, "-c", f"import sys; sys.stdout.buffer.write({output.encode()!r}); raise SystemExit(1)"]
            with self.subTest(lines=len(reason), blank=blank[:4]), mock.patch.object(uag, "tasks", return_value={"a": command}):
                code, short = self.uag("verify")
                self.assertEqual((code, "    the reason\n" in short, "use --verbose" in short), (1, True, len(reason) > 12), short)
                entry = json.loads(self.uag("verify", "--json")[1])["checks"][0]
                self.assertEqual((entry["diagnostics"], entry["diagnostics_truncated"]), (reason[-12:], len(reason) > 12))
                entry = json.loads(self.uag("verify", "--json", "--verbose")[1])["checks"][0]
                self.assertEqual((entry["diagnostics"], entry["diagnostics_truncated"]), (output.splitlines(), False), "--verbose leaves nothing out")

    def test_the_verdict_on_the_checks_repeats_every_problem(self):
        for results, options, code, verdict in (
                ({"a": 0, "b": 1}, (), 1, "FAIL"), ({"a": 0, "b": 2}, (), 2, "BLOCKED"), ({"a": 0, "b": 3}, (), 3, "INCONCLUSIVE"), ({"a": 4, "b": 1}, (), 1, "FAIL"),
                ({"a": 2, "b": 1, "c": 3}, (), 1, "FAIL"), ({"a": 1, "b": 0}, ("--only", "a"), 1, "FAIL"), ({"a": 2, "b": 0}, ("--only", "a"), 2, "BLOCKED")):
            with self.subTest(results=results, options=options):
                got, out = self.verify(results, "--json", *options)
                data = json.loads(out)
                self.assertEqual((got, data["exit_code"], data["verdict"], data["checks_verdict"]), (code, code, verdict, verdict))
                self.assertEqual(data["scope"], "PARTIAL" if options else "ALL_SELECTED")
                self.assertEqual({c["name"]: c["verdict"] for c in data["checks"]},
                                 {n: "NOT_RUN" if options and n != "a" else uag.VERDICTS[c] for n, c in results.items()})
                self.assertIn(f"Project-check coverage: {verdict}\n", self.verify(results, *options)[1])

    def test_passed_checks_are_partial_if_any_other_did_not_apply_or_run(self):
        for results, options, verdict in (({"a": 0, "b": 0}, (), "PASS"), ({"a": 0, "b": 0, "c": 4}, (), "PARTIAL"), ({"a": 4, "b": 4}, (), "NOT_APPLICABLE"),
                                          ({"a": 0, "b": 0}, ("--only", "a"), "PARTIAL"), ({"a": 4, "b": 0}, ("--only", "a"), "PARTIAL"), ({}, (), "NOT_RUN")):
            with self.subTest(results=results, options=options):
                data = json.loads(self.verify(results, "--json", *options)[1])
                self.assertEqual((data["exit_code"], data["verdict"], data["checks_verdict"]), (0, "PASS", verdict))

    def test_json_reports_the_comparison_of_the_required_tests(self):
        """Real comparisons. The checks are stand-ins that write a report like that of pytest, in which test_a::test_0 passed."""
        report = ('<?xml version="1.0"?><testsuites><testsuite name="pytest" errors="0" failures="0" skipped="0" tests="1">'
                  '<testcase classname="test_a" name="test_0"></testcase></testsuite></testsuites>')
        profile = {"specification_workflows": [], "testing": {"languages": ["python"], "tools": []}}

        def tasks(project, profile, cache, reports):
            return {"tests python": [sys.executable, "-c", f"open({str(reports / 'tests-python.json')!r}, 'w').write({report!r})"],
                    "enforcement": [sys.executable, "-c", ""]}
        passed, missing = "each of them was executed and passed", "1 were not executed and passed"
        for required, options, code, verdict, checks, expected in (
                (["test_a::test_0"], (), 0, "PASS", "PASS", {"verdict": "PASS", "summary": passed, "details": []}),
                (["test_a::test_0", "test_a::gone"], (), 1, "FAIL", "FAIL", {"verdict": "FAIL", "summary": missing, "details": ["R-1: test_a::gone: not executed"]}),
                (["GET /items"], (), 2, "BLOCKED", "BLOCKED", {"verdict": "BLOCKED", "summary": missing, "details": ["R-1: GET /items: not executed"]}),
                (["test_a::test_0"], ("--only", "enforcement"), 0, "PASS", "PARTIAL",
                 {"verdict": "NOT_RUN", "summary": "not compared, because not every check that runs tests was chosen", "details": []}),
                ([], (), 0, "PASS", "PASS", None)):
            self.write("requirements.json", json.dumps({"requirements": {"R-1": {"text": "x", "required_tests": required}}}))
            with self.subTest(required=required, options=options), mock.patch.object(uag, "tasks", tasks), mock.patch.object(uag, "ready", lambda _: profile):
                got, out = self.uag("verify", "--json", *options)
                data = json.loads(out)
                self.assertEqual((got, data["exit_code"], data["verdict"], data["checks_verdict"]), (code, code, verdict, checks), out)
                self.assertEqual(data["required_tests"], expected)
                self.assertEqual({c["verdict"] for c in data["checks"] if c["name"] not in ("tests python",) or not options}, {"PASS"}, "no check is to blame")

    def test_json_refusal_never_claims_a_pass(self):
        self.write("CLAUDE.md", "edited")
        code, out = self.uag("verify", "--json")
        data = json.loads(out)
        self.assertEqual((code, data["scope"], data["verdict"]), (1, "NOT_RUN", "FAIL"))
        self.assertIn("E_DRIFT", data["error"])

    def test_an_unusable_framework_is_blocked_in_json_too(self):
        self.release("two")
        code, out = self.uag("verify", "--json")
        data = json.loads(out)
        self.assertEqual((code, data["exit_code"], data["verdict"], data["scope"], data["schema"]), (2, 2, "BLOCKED", "NOT_RUN", "uag-verify/1"))
        self.assertIn("E_FRAMEWORK", data["error"])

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

    def test_without_its_framework_json_is_blocked_and_can_be_read(self):
        self.write("governance/uag.py", (self.framework / installer.LAUNCHER_SOURCE).read_bytes())
        gone = str(self.tmp / "gone")
        for arguments in (("verify", "--json"), ("status", "--json"), ("verify", "--only", "tests", "--json"), ("verify", "--js")):
            with self.subTest(arguments):
                done = subprocess.run([sys.executable, "-I", "-S", "governance/uag.py", *arguments], cwd=self.project, capture_output=True, text=True,
                                      env={**os.environ, "UAG_HOME": gone})
                self.assertEqual((done.returncode, done.stderr), (2, ""), done.stdout)
                self.assertTrue(done.stdout.startswith("{"), "no JSON on standard output")
                data = json.loads(done.stdout)
                self.assertEqual({k: v for k, v in data.items() if k != "error"},
                                 {"schema": f"uag-{arguments[0]}/1", "scope": "NOT_RUN", "setup": "NOT_CONFIRMED", "verdict": "BLOCKED", "exit_code": 2})
                for part in ("E_FRAMEWORK", "nothing was checked", "git config uag.home", "UAG_HOME"):
                    self.assertIn(part, data["error"])
        for arguments in (("verify",), ("check",), ("run", "enforce", "--json")):  # only what has --json answers in JSON
            code, out = self.launch(*arguments, UAG_HOME=gone)
            self.assertEqual((code, out.startswith("BLOCKED: ")), (2, True), out)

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
