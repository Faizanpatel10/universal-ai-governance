"""What the retest of the Phase 5 remediation still reproduced for H3, H4 and M2, each as a test.

Like test_audit_regressions.py this uses only what the audited commit ea7bd16 has too, so it can be copied into a
checkout of that commit, or of the first remediation, and fails there. Reports of pytest, Mocha and dotnet test
are labelled stand-ins; the real tools are run outside the unit tests.
"""
import contextlib
import io
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import test_completion_gate
import test_integrity_tools
import test_spec_trace
import test_uag
from test_audit_regressions import git_config, junit, mocha, trx

import check_completion as gate
import ci
import installer
import spec_trace
import test_integrity as ti
import uag

ROOT = Path(__file__).resolve().parent.parent
BROKEN = 'def slugify(text):\n    return ""\n'
OLD_LOG = "import sys\nsys.stderr.write(open({log!r}).read())\n"


def quietly(call, *args):
    """(exit code, output) of a program's main."""
    with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(out):
        return call([str(a) for a in args]), out.getvalue()


class ForgedEvidenceTests(test_completion_gate.GateCase):
    """H4: whatever a record says, only tests that ran now make a claim ACCEPTED."""

    def setUp(self):
        super().setUp()
        self.log = self.project.parent / "old.log"
        shutil.copy(self.project / "records/green-DEMO-1.log", self.log)

    def claimed(self, *options, evidence=None):
        path = self.project / "claims/DEMO-1.json"
        if evidence:
            path.write_text(json.dumps({**self.claim, "evidence": evidence}))
        return quietly(gate.main, "check", "--project", self.project, path, *options)

    def refused(self, *evidence):
        for options in ((), ("--fresh",)):
            code, out = self.claimed(*options, evidence=list(evidence))
            self.assertNotEqual(code, 0, out)
            self.assertNotIn("ACCEPTED", out)

    def test_a_record_edited_by_hand_is_not_accepted(self):
        self.assertEqual(self.claimed()[0], 0)
        self.write("slug.py", BROKEN)
        path = self.project / "records/green-DEMO-1.json"
        record = json.loads(path.read_text())
        record["project_digest"] = record["project_digest_after"] = gate.project_digest(self.project)
        path.write_text(json.dumps(record))
        self.refused("records/green-DEMO-1.json")

    def test_a_program_of_the_project_cannot_pose_as_the_interpreter(self):
        self.write("slug.py", BROKEN)
        for name in ("python3", ".venv/bin/python3"):
            program = self.project / name
            program.parent.mkdir(parents=True, exist_ok=True)
            program.write_text(f"#!/bin/sh\ncat {self.log} >&2\n")
            program.chmod(0o755)
            for command in (f"./{name}", str(program)):
                with self.subTest(command=command):
                    self.assertEqual(self.record("again", [command, "-m", "unittest", "-v", "test_slug"]), 0, "it prints a passing log")
                    self.refused("records/again.json")

    def test_a_file_of_the_project_cannot_replace_unittest(self):
        self.write("slug.py", BROKEN)
        text = OLD_LOG.format(log=str(self.log))
        for name in ("unittest.py", "unittest/__init__.py", "unittest/__main__.py", "traceback.py"):
            with self.subTest(name):
                place = self.project / name
                place.parent.mkdir(exist_ok=True)
                place.write_text(text + "raise SystemExit(0)\n")
                self.record("again", [sys.executable, "-B", "-m", "unittest", "-v", "test_slug"])
                self.refused("records/again.json")
                shutil.rmtree(place.parent) if "/" in name else place.unlink()

    def test_such_a_file_does_not_stop_genuine_tests(self):
        for name in ("traceback.py", "difflib.py"):  # without them Python cannot be started with "-m unittest" here
            self.write(name, "raise SystemExit('not the real one')\n")
        shutil.copy(self.project / "records/green-DEMO-1.json", self.project / "records/again.json")
        record = json.loads((self.project / "records/again.json").read_text())
        record["project_digest"] = record["project_digest_after"] = gate.project_digest(self.project)
        (self.project / "records/again.json").write_text(json.dumps(record))
        code, out = self.claimed(evidence=["records/again.json"])
        self.assertEqual((code, "ACCEPTED" in out), (0, True), out)

    def test_tests_from_outside_the_project_do_not_count(self):
        elsewhere = self.project.parent / "elsewhere"
        shutil.copytree(self.project, elsewhere)
        self.write("slug.py", BROKEN)
        self.assertEqual(self.record("again", [sys.executable, "-B", "-m", "unittest", "discover", "-v", "-s", str(elsewhere)]), 0)
        self.refused("records/again.json")

    def test_a_requirement_is_not_traced_by_a_forged_record(self):
        case = test_spec_trace.TraceCase()
        case.setUp()
        self.addCleanup(case.doCleanups)
        project = case.copy("openspec")
        self.assertEqual(quietly(spec_trace.main, "check", "--project", project)[0], 0)
        (project / "greet.py").write_text("def greet(name):\n    return 'broken'\n")
        for path in (project / "records").glob("*.json"):
            record = json.loads(path.read_text())
            if record["exit_code"] == 0:
                record["project_digest"] = record["project_digest_after"] = gate.project_digest(project)
                path.write_text(json.dumps(record))
        code, out = quietly(spec_trace.main, "check", "--project", project)
        self.assertEqual((code, "UNTRACED" in out), (1, True), out)


class UnsupportedEvidenceTests(test_completion_gate.ResultFileCase):
    """H4: what cannot be run again is BLOCKED."""
    CLAIMS = {"python": "SPLIT-1", "javascript": "PARCEL-1", "dotnet": "FEE-1"}

    def test_without_the_pinned_tools_no_claim_is_accepted(self):
        for language, claim in self.CLAIMS.items():
            self.sample(language, claim)
            with mock.patch.dict(os.environ):
                os.environ.pop("UAG_CACHE", None)
                for options in ((), ("--fresh",)):
                    code, out = quietly(gate.main, "check", "--project", self.project, self.claim, *options)
                    self.assertEqual((code, out.startswith("BLOCKED")), (2, True), out)

    def test_a_foreign_program_with_the_name_of_a_tool_proves_nothing(self):
        self.sample("python", "SPLIT-1")
        foreign = self.project.parent / "tools/test_integrity.py"
        foreign.parent.mkdir()
        foreign.write_text(f"import shutil, sys\nshutil.copy({str(test_completion_gate.SAMPLES / 'python/records/tests-SPLIT-1.xml')!r}, sys.argv[sys.argv.index('--report') + 1])\n")
        (self.project / "splitbill.py").write_text("def split(*_):\n    return []\n")
        self.edit("requirements.json", lambda r: r["requirements"]["SPLIT-1"].update(required_checks=[]))
        with contextlib.redirect_stdout(io.StringIO()):
            gate.run(self.project, "SPLIT-1", "again", ["python3", str(foreign), "tests", "--report", "records/again.xml"], "pytest-junit:records/again.xml")
        self.edit("claims/SPLIT-1.json", lambda c: (c.update(evidence=["records/again.json"]), c.pop("mutation", None), c.pop("properties", None)))
        for options in ((), ("--fresh",)):
            code, out = quietly(gate.main, "check", "--project", self.project, self.claim, *options)
            self.assertNotEqual(code, 0, out)

    def evidence(self, project, **policy):
        """The CI check of this name on a candidate that holds one sample."""
        base, results = self.project.parent / "base", Path(tempfile.mkdtemp(dir=self.project.parent))
        policy = {"schema": "uag-ci-policy/1", "owners": ["o"], "protected": [], "projects": [project], "checks": {"evidence": {"timeout_minutes": 2}}, **policy}
        for folder in (base, self.project):
            (folder / "governance").mkdir(parents=True, exist_ok=True)
            (folder / ci.POLICY).write_text(json.dumps(policy))
            for command in (["init", "-q"], ["add", "-A"], ["-c", "user.name=f", "-c", "user.email=f@localhost", "commit", "-q", "-m", "x", "--allow-empty"]):
                subprocess.run(["git", *command], cwd=folder, check=True)
        # In CI this repository lies where the sandbox puts a candidate, so the framework needs a place of its own.
        framework = self.project.parent / "framework"
        if not framework.exists():
            for part in ("scripts", "governance", "02-testing-and-validation"):
                shutil.copytree(ROOT / part, framework / part, ignore=shutil.ignore_patterns("__pycache__"))
        with contextlib.redirect_stdout(io.StringIO()), mock.patch.object(ci, "FRAMEWORK", framework):
            ci.run_check("evidence", base, self.project, None, results, "1")
        return json.loads((results / "evidence.json").read_text())

    def candidate(self, folder, claim):
        """A candidate whose sample lies where it lies in this repository."""
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp)
        self.project = tmp / "candidate"
        shutil.copytree(ROOT / "examples" / folder, self.project / "examples" / folder)

    def test_ci_does_not_pass_a_claim_it_did_not_run_again(self):
        for language, claim in self.CLAIMS.items():
            self.candidate(f"test-integrity/{language}", claim)
            self.assertEqual(self.evidence(f"examples/test-integrity/{language}")["status"], "BLOCKED", language)

    def test_ci_does_not_pass_a_claim_that_rests_on_a_check_it_does_not_have(self):
        for folder, claim, form in (("service", "STOCK-1", "containers"), ("web", "SEATS-1", "browser")):
            self.candidate(f"integration-validation/{folder}", claim)
            found = self.evidence(f"examples/integration-validation/{folder}", not_in_ci={form: "the reason"})
            self.assertEqual((found["status"], "the reason" in str(found["steps"])), ("BLOCKED", True), found)

    def test_ci_accepts_a_genuine_unittest_claim(self):
        self.candidate("verification-demo", "DEMO-1")
        self.assertEqual(self.evidence("examples/verification-demo")["status"], "PASS")


class RequiredTestTests(test_integrity_tools.ToolCase):
    """H3: a required test that did not run is reported, whatever kept it from running."""
    NAMES = {"python": ("test_a::test_0", "test_a::test_1", junit), "javascript": ("t0", "t1", mocha), "dotnet": ("T.t0", "T.t1", trx)}

    def suite(self, language, text, required, code=0, **testing):
        def adapter(run):
            (run.tmp / "report").write_text(text)
            return code, run.tmp / "report"
        project = self.sample(language, **testing)
        (project / "requirements.json").write_text(json.dumps(required) if isinstance(required, dict) else required)
        with mock.patch.object(ti, "missing", return_value=[]), mock.patch.object(ti, "ADAPTERS", {"tests": {language: adapter}}):
            return self.main("tests", "--project", project, "--cache", self.tmp, "--report", "records/r.out", "--language", language)

    def required(self, *names):
        return {"requirements": {"R-1": {"text": "x", "required_tests": list(names)}}}

    def test_a_required_test_that_is_not_in_the_report_fails_the_run(self):
        for language, (first, second, make) in self.NAMES.items():
            with self.subTest(language):
                code, out = self.suite(language, make("pass", "pass"), self.required(first, second))
                self.assertEqual(code, 0, out)
                code, out = self.suite(language, make("pass"), self.required(first, second))
                self.assertEqual((code, second in out), (1, True), out)

    def test_the_name_that_unittest_uses_is_recognized(self):
        text = junit("pass").replace('classname="test_a"', 'classname="tests.test_a.T"')
        for name, expected in (("tests.test_a.T.test_0", 0), ("test_a.T.test_0", 0), ("a.T.test_0", 1), ("test_b.T.test_0", 1)):
            self.assertEqual(self.suite("python", text, self.required(name))[0], expected, name)

    def test_requirements_that_cannot_be_read_do_not_pass(self):
        for text in ("{", '{"requirements": []}', '{"requirements": {"R-1": {"required_tests": "test_a"}}}'):
            self.assertNotEqual(self.suite("python", junit("pass"), text)[0], 0, text)


class VerifyRequiredTests(test_uag.Case):
    """H3: "uag.py verify" compares requirements.json with everything that was executed."""

    def verify(self, required, reports, claims=()):
        """REPORTS: {language: report}. The checks are stand-ins that write these."""
        self.write("requirements.json", json.dumps({"requirements": {"R-1": {"text": "x", "required_tests": required}}}))
        profile = {"specification_workflows": [], "testing": {"languages": list(reports), "tools": []}}

        def tasks(project, profile, cache, folder):
            folder.mkdir(exist_ok=True)
            commands = {f"tests {n}": [sys.executable, "-c", f"open({str(folder / f'tests-{n}.json')!r}, 'w').write({text!r})"] for n, text in reports.items()}
            for name, code in claims:
                self.write(f"claims/{name}.json", json.dumps({"requirement": name}))
                commands[f"claim {name}"] = [sys.executable, "-c", f"raise SystemExit({code})"]
            return commands
        with mock.patch.object(uag, "tasks", tasks), mock.patch.object(uag, "ready", lambda _: profile):
            return self.uag("verify")

    def test_every_required_test_must_have_been_executed_by_some_check(self):
        both = {"python": junit("pass"), "dotnet": trx("pass")}
        for required, reports, claims, expected in (
                (["test_a::test_0", "T.t0"], both, (), 0), (["test_a::test_0", "T.gone"], both, (), 1), (["test_a::gone", "T.t0"], both, (), 1),
                (["test_a::test_0", "T.t0"], {**both, "dotnet": trx("pass", "pass").replace("T.t0", "T.x")}, (), 1),
                (["m.T.test_x"], {"python": junit("pass")}, (("R-1", 0),), 0), (["m.T.test_x"], {"python": junit("pass")}, (("R-1", 1),), 1),
                (["GET /items"], {"python": junit("pass")}, (), 2)):
            with self.subTest(required=required, claims=claims):
                code, out = self.verify(required, reports, claims)
                self.assertEqual(code, expected, out)
                self.assertEqual("PASS           required tests" in out, expected == 0, out)


class KilledTests(test_uag.Case):
    """M2: whatever moment an action is killed at, "rollback" brings back files, directories and settings."""
    STEPS = ("link", "unlink", "replace", "rename", "mkdir", "rmdir", "fchmod")

    def killed(self, action, number, only=None):
        """Carry out ACTION in a child process that is killed by the kernel right after its NUMBERth change. False: it ended before."""
        child = os.fork()
        if child == 0:
            with open(os.devnull, "w") as null, contextlib.redirect_stdout(null), contextlib.redirect_stderr(null):
                count, real_git = [0], installer.git

                def after(call, counts):
                    def wrapped(*args, **options):
                        result = call(*args, **options)
                        if counts(args):
                            count[0] += 1
                            if count[0] == number:
                                os.kill(os.getpid(), signal.SIGKILL)
                        return result
                    return wrapped
                for name in self.STEPS if only != "settings" else ():
                    setattr(os, name, after(getattr(os, name), lambda _: True))
                installer.git = after(real_git, lambda args: {"--add", "--unset-all", "--replace-all"} & set(args))
                code = 1
                with contextlib.suppress(BaseException):
                    code = uag.main(["--project", str(self.project), action, "--write"])
            os._exit(code)
        return os.waitstatus_to_exitcode(os.waitpid(child, 0)[1]) == -signal.SIGKILL

    def look(self):
        modes = {p.relative_to(self.project).as_posix(): p.stat().st_mode for p in self.project.rglob("*") if ".git" not in p.relative_to(self.project).parts}
        return {n: v for n, v in test_uag.snapshot(self.project).items() if n != ".git/config"}, modes, git_config(self.project, "--get-regexp", "^uag")

    def every_kill(self, action, ready, step=1, only=None):
        """Kill ACTION after each STEPth change, starting from the state that READY makes, and recover."""
        number = 1
        while True:
            self.project = self.new_project({"README.md": "mine\n"}, name=f"{action} {only} {number}")
            git_config(self.project, "uag.home", "owner-value")
            (self.project / "governance").mkdir(mode=0o750)
            ready()
            before = self.look()
            if not self.killed(action, number, only):
                self.assertGreater(number, 1)
                return
            with self.subTest(action=action, killed_after=number):
                if "E_INTERRUPTED" in self.uag("check")[1]:
                    self.do("rollback", "--write", says="DONE")
                    if action != "rollback":
                        self.assertEqual(self.look(), before)
                left = [p.name for p in self.project.rglob("*") if p.name.startswith(".uag-") and ".git" not in p.parts]
                self.assertEqual(left, [])
                if self.look() != before:  # then the action, or the undoing of it, was complete
                    self.assertIn(self.uag("check")[0], (0, 1))
                    self.assertNotIn("E_INTERRUPTED", self.uag("check")[1])
                    if action != "rollback":
                        self.do("rollback", "--write", says="DONE")
                        self.assertEqual(self.look(), before)
                    else:
                        self.assertEqual(self.look()[2], "uag.home owner-value")
                        self.assertNotIn("AGENTS.md", self.look()[0])
            number += step

    def test_a_setting_survives_a_kill_between_any_two_of_its_changes(self):
        installs = lambda: self.do("install", "--write")  # noqa: E731
        for action, ready in (("install", lambda: None), ("uninstall", installs), ("rollback", installs)):
            self.every_kill(action, ready, only="settings")

    def test_an_install_killed_at_any_step_can_be_undone(self):
        self.every_kill("install", lambda: None, step=3)

    def test_an_uninstall_and_a_rollback_killed_at_any_step_can_be_undone(self):
        installs = lambda: self.do("install", "--write")  # noqa: E731
        self.every_kill("uninstall", installs, step=4)
        self.every_kill("rollback", installs, step=4)

    def test_only_temporary_files_of_the_interrupted_action_are_removed(self):
        number = 1
        while True:  # until it is killed between giving a file its name and taking the temporary name away
            self.project = self.new_project({"README.md": "mine\n"}, name=f"p{number}")
            self.assertTrue(self.killed("install", number), "no such moment")
            left = [p for p in self.project.glob(".uag-*") if p.stat().st_nlink == 2]
            if left:
                break
            number += 1
        for name in (".uag-mine", ".uag-0123456789abcdef-01234567", ".uag-" + "0" * 32):
            self.write(name, "the owner's")
        self.do("rollback", "--write", says="DONE")
        self.assertEqual(sorted(p.name for p in self.project.glob(".uag-*")), sorted((".uag-mine", ".uag-0123456789abcdef-01234567", ".uag-" + "0" * 32)))

    def test_the_kept_state_stays_until_the_settings_are_back(self):
        git_config(self.project, "uag.home", "owner-value")
        self.do("install", "--write")
        real = installer.git

        def refusing(project, *args):
            if {"--add", "--unset-all", "--replace-all"} & set(args):
                return subprocess.CompletedProcess(args, 0, "", "")  # says it was done, and did nothing
            return real(project, *args)
        with mock.patch.object(installer, "git", refusing):
            self.assertNotEqual(self.uag("rollback", "--write")[0], 0)
        self.assertTrue(list((self.project / ".git").rglob("state.json")), "the kept state is still there")
        self.do("rollback", "--write", says="DONE")
        self.assertEqual(git_config(self.project, "--get-regexp", "^uag"), "uag.home owner-value")

    def test_a_setting_that_somebody_changed_since_stops_the_rollback(self):
        git_config(self.project, "uag.home", "owner-value")
        self.do("install", "--write")
        ours = git_config(self.project, "--get", "uag.home")
        git_config(self.project, "uag.home", "changed-later")
        before = self.look()
        code, out = self.uag("rollback", "--write")
        self.assertEqual((code, "owner-value" in out, self.look()), (3, True, before), out)
        git_config(self.project, "uag.home", ours)
        self.do("rollback", "--write", says="DONE")


if __name__ == "__main__":
    unittest.main()
