"""The findings of the Phase 5 audit, H1 to M6, each reproduced as a test that failed on the audited commit.

The tests use only what that commit has too, so the file can be copied into a checkout of ea7bd16 and run there.
Runners and pre-commit are labelled stand-ins; the real ones are run outside the unit tests.
"""
import contextlib
import copy
import io
import json
import os
import shutil
import subprocess
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import test_ci
import test_completion_gate
import test_integrity_tools
import test_local_hook
import test_uag

import check_completion as gate
import ci
import ci_results
import enforcement_results
import installer
import supply_chain
import test_integrity as ti
import validate_inventory as vi

ROOT = Path(__file__).resolve().parent.parent
MINE = "the owner's words"


def git_config(project, *args):
    return subprocess.run(["git", "-C", str(project), "config", "--local", *args], capture_output=True, text=True).stdout.strip()


class H1Tests(test_uag.Case):
    """Links must not lead a write out of the project."""

    def setUp(self):
        super().setUp()
        self.marker = self.tmp / "outside.txt"
        self.marker.write_text(MINE)

    def intact(self):
        self.assertEqual((self.marker.read_text(), self.marker.is_symlink()), (MINE, False))

    def test_a_link_or_file_with_the_old_staging_name_is_left_alone(self):
        for name, make in (("link", lambda p: p.symlink_to(self.marker)), ("hard link", lambda p: os.link(self.marker, p)), ("file", lambda p: p.write_text(MINE))):
            with self.subTest(name):
                project = self.new_project({"a.py": ""}, name)
                staging = project / ".AGENTS.md.uag-new"
                make(staging)
                code, out = self.uag("install", "--write", project=project)
                self.intact()
                self.assertEqual((code, staging.read_text(), staging.is_symlink()), (0, MINE, name == "link"), out)
                self.assertFalse((project / "AGENTS.md").is_symlink())
                self.assertIn("Universal AI Governance", (project / "AGENTS.md").read_text())

    def test_a_hard_linked_destination_is_a_conflict(self):
        os.link(self.marker, self.project / "AGENTS.md")
        self.do("install", "--merge", "--write", code=3, says="CONFLICT AGENTS.md: it is a hard link")
        self.intact()

    def test_a_parent_directory_exchanged_after_the_plan_is_noticed(self):
        self.write("governance/keep.txt", "x")
        outside, plan = self.tmp / "elsewhere", installer.plan_install
        outside.mkdir()

        def exchanged(*args):
            planned = plan(*args)
            (self.project / "governance").rename(self.project / "moved")
            (self.project / "governance").symlink_to(outside)
            return planned
        with mock.patch.object(installer, "plan_install", exchanged):
            code, out = self.uag("install", "--write")
        self.assertEqual((code, list(outside.iterdir())), (2, []), out)
        self.assertFalse((self.project / "AGENTS.md").exists())


class H2Tests(test_uag.Case):
    """Only files of the framework are removed."""
    PLACES = (".AGENTS.md.uag-new", ".git/uag-previous/owner.txt", ".git/uag-previous-new/owner.txt", ".git/uag/owner.txt")

    def test_files_in_the_reserved_places_survive_every_action(self):
        for place in self.PLACES:
            self.write(place, MINE)
        for action in ("install", "upgrade", "uninstall", "rollback", "rollback"):
            if action == "upgrade":
                self.release("two")
            self.uag(action, "--write")
            for place in self.PLACES:
                self.assertTrue((self.project / place).is_file(), f"{place} is gone after {action}")
                self.assertEqual((self.project / place).read_text(), MINE)

    def test_a_directory_that_was_there_stays(self):
        for name in ("uag-previous", "uag"):
            (self.project / ".git" / name).mkdir()
        self.do("install", "--write")
        self.do("rollback", "--write")
        self.assertTrue((self.project / ".git/uag-previous").is_dir())


class H2HookTests(test_local_hook.HookTests):
    def test_another_file_and_an_existing_directory_survive_the_hook(self):
        self.ours.mkdir()
        (self.ours / "owner.txt").write_text(MINE)
        self.hook.write_text("#!/bin/sh\necho mine\n")
        before = self.hooks()
        self.assertEqual(self.do("install"), 0, self.out)
        self.assertEqual(self.do("remove"), 0, self.out)
        self.assertEqual((self.hooks(), [p.name for p in self.ours.iterdir()]), (before, ["owner.txt"]))
        (self.ours / "owner.txt").unlink()
        self.assertEqual((self.do("install"), self.do("remove")), (0, 0))
        self.assertTrue(self.ours.is_dir())

    def test_a_failed_install_removes_nothing_of_the_owner(self):
        self.ours.mkdir()
        (self.ours / "owner.txt").write_text(MINE)
        (self.tmp / "cache/ENF-14/venv/bin/pre-commit").write_text("#!/bin/sh\nexit 3\n")
        self.assertEqual(self.do("install"), 2)
        self.assertEqual([p.name for p in self.ours.iterdir()], ["owner.txt"])

    def test_a_file_under_a_needed_name_is_not_replaced(self):
        self.ours.mkdir()
        for name in ("pre-commit-config.yaml", "last-run.json"):
            with self.subTest(name):
                (self.ours / name).write_text(MINE)
                self.assertEqual(self.do("install"), 1, self.out)
                self.assertEqual((self.ours / name).read_text(), MINE)
                (self.ours / name).unlink()


for inherited in [name for name in dir(test_local_hook.HookTests) if name.startswith("test_")]:
    setattr(H2HookTests, inherited, None)


def junit(*results):
    """A JUnit file as pytest writes it, for tests with these results."""
    inner = {"pass": "", "skip": '<skipped type="pytest.skip" message="x"/>', "xfail": '<skipped type="pytest.xfail" message="x"/>', "fail": "<failure/>"}
    cases = "".join(f'<testcase classname="test_a" name="test_{n}">{inner[r]}</testcase>' for n, r in enumerate(results))
    return (f'<?xml version="1.0"?><testsuites><testsuite name="pytest" errors="0" failures="{results.count("fail")}" '
            f'skipped="{results.count("skip") + results.count("xfail")}" tests="{len(results)}" hostname="[removed]">{cases}</testsuite></testsuites>')


def mocha(*results):
    titles = {kind: [{"fullTitle": f"t{n}", "file": "[project]/a.js"} for n, r in enumerate(results) if r == kind] for kind in ("pass", "skip")}
    return json.dumps({"stats": {"tests": len(results), "failures": 0, "pending": len(titles["skip"])}, "tests": titles["pass"] + titles["skip"],
                       "pending": titles["skip"], "failures": [], "passes": titles["pass"]})


def trx(*results):
    names = {"pass": "Passed", "skip": "NotExecuted"}
    rows = "".join(f'<UnitTestResult testName="T.t{n}" outcome="{names[r]}"/>' for n, r in enumerate(results))
    return (f'<TestRun name="[removed]" xmlns="http://microsoft.com/schemas/VisualStudio/TeamTest/2010"><Results>{rows}</Results><ResultSummary outcome="Completed">'
            f'<Counters total="{len(results)}" executed="{results.count("pass")}" passed="{results.count("pass")}" failed="0"/></ResultSummary></TestRun>')


class SuiteCase(test_integrity_tools.ToolCase):
    def without_requirements(self, language):
        """The stand-in reports hold other tests than the ones the sample requires."""
        project = self.sample(language)
        (project / "requirements.json").unlink()
        return project

    def suite(self, language, text, code=0, project=None, report="records/r.out"):
        """(exit code, output) of "test_integrity.py tests" when the runner writes this report."""
        def adapter(run):
            (run.tmp / "report").write_text(text)
            return code, run.tmp / "report"
        project = project or self.without_requirements(language)
        with mock.patch.object(ti, "missing", return_value=[]), mock.patch.object(ti, "ADAPTERS", {"tests": {language: adapter}}):
            return self.main("tests", "--project", project, "--cache", self.tmp, "--report", report)


class H3Tests(SuiteCase):
    """A suite passes only if tests ran and all of them passed."""

    def test_skipped_expected_to_fail_and_empty_suites_are_no_pass(self):
        for language, make in (("python", junit), ("javascript", mocha), ("dotnet", trx)):
            for results in (("pass", "skip"), ("skip",), ()):
                with self.subTest(language=language, results=results):
                    code, output = self.suite(language, make(*results))
                    self.assertEqual((code, "E_TESTS_NOT_RUN" in output), (1, True), output)
            self.assertEqual(self.suite(language, make("pass", "pass"))[0], 0, language)
        for results in (("xfail",), ("pass", "xfail")):
            code, output = self.suite("python", junit(*results))
            self.assertEqual((code, "E_TESTS_NOT_RUN" in output), (1, True), output)

    def test_only_an_approved_skip_of_an_optional_test_is_allowed(self):
        name = "test_a::test_1"
        for reason, required, expected in (("needs a printer", [], 0), (" ", [], 1), ("needs a printer", [name], 1)):
            project = self.sample("python")
            (project / "requirements.json").write_text(json.dumps({"requirements": {"R": {"required_tests": ["test_a::test_0", *required], "allowed_skips": {name: reason}}}}))
            with self.subTest(reason=reason, required=required):
                code, output = self.suite("python", junit("pass", "skip"), project=project)
                self.assertEqual((code, "E_TESTS_NOT_RUN" in output), (expected, bool(expected)), output)
                self.assertEqual(self.suite("python", junit("pass", "skip", "skip"), project=project)[0], 1)


class H4Tests(test_completion_gate.GateCase):
    """The output of another command is no evidence that tests ran."""

    def test_a_replayed_log_is_an_observation(self):
        shutil.copy(self.project / "records/green-DEMO-1.log", self.project / "recorded-output.txt")
        (self.project / "slug.py").write_text('def slugify(text):\n    return ""\n')
        self.assert_rejected("E_STALE")
        runner = self.project / "runner"
        runner.write_text("#!/bin/sh\ncat recorded-output.txt\n")
        runner.chmod(0o755)
        for command in (["cat", "recorded-output.txt"], ["./runner", "-m", "unittest", "-v"], [sys.executable, "-c", "print(open('recorded-output.txt').read())"], ["sh", "-c", "cat recorded-output.txt"]):
            with self.subTest(command=command[0]):
                self.record("green-DEMO-1", command)
                self.assertTrue((self.project / "records/green-DEMO-1.json").is_file(), "it stays available as an observation")
                self.assertEqual(self.verdict()[0], "REJECTED")

    def test_a_program_of_the_project_is_no_test_runner(self):
        for name, args in (("test_integrity.py", ["tests"]), ("unittest.py", []), ("python3.sh", [])):
            (self.project / name).write_text("print(open('records/green-DEMO-1.log').read())")
            shutil.copy(ROOT / "examples/verification-demo/records/green-DEMO-1.log", self.project / "records/green-DEMO-1.log")
            self.record("again", [sys.executable, name, *args])
            self.assertEqual(self.verdict(evidence=["records/again.json"])[0], "REJECTED", name)

    def test_a_failing_suite_and_a_missing_implementation_are_rejected(self):
        for change in (lambda: (self.project / "slug.py").write_text('def slugify(text):\n    return ""\n'), lambda: (self.project / "slug.py").unlink()):
            change()
            self.assertEqual(self.record("green-DEMO-1"), 1)
            self.assert_rejected("E_COMMAND_FAILED")

    def forge(self):
        """A record that is consistent in itself, for an implementation that fails."""
        (self.project / "slug.py").write_text('def slugify(text):\n    return ""\n')
        path = self.project / "records/green-DEMO-1.json"
        record = json.loads(path.read_text())
        record["project_digest"] = record["project_digest_after"] = gate.project_digest(self.project)
        path.write_text(json.dumps(record))

    def claimed(self, *options):
        with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(out):
            code = gate.main(["check", "--project", str(self.project), str(self.project / "claims/DEMO-1.json"), *options])
        return code, out.getvalue()

    def test_a_fresh_check_runs_the_tests_and_does_not_believe_the_record(self):
        code, out = self.claimed("--fresh")
        self.assertEqual((code, "run again now with the same result" in out), (0, True), out)
        self.forge()
        code, out = self.claimed("--fresh")
        self.assertEqual((code, "E_NOT_REPRODUCED" in out), (1, True), out)


class H5Tests(unittest.TestCase):
    """Every required job has to say that it succeeded."""

    def verdict(self, jobs):
        return ci_results.gate(test_ci.POLICY, test_ci.EXPECTED, [test_ci.result("changes"), test_ci.result("tests")], jobs)["verdict"]

    def test_only_an_explicit_success_of_every_job_passes(self):
        good = {"changes": "success", "tests": "success"}
        self.assertEqual((self.verdict(good), self.verdict({"*": "success"})), ("PASS", "PASS"))
        for jobs in ({}, {"changes": "success"}, {"*": "missing"}, {"*": None}, {**good, "tests": None}, {**good, "tests": "in_progress"}, {**good, "tests": "queued"},
                     {**good, "tests": "anything"}, {**good, "tests": 1}, {**good, "tests": "skipped"}, {**good, "tests": "failure"}, {**good, "tests": "cancelled"},
                     {**good, "tests": ["success", "success"]}, {**good, "tests": []}, {**good, "other": "success"}, {"*": "success", "tests": "success"}, []):
            with self.subTest(jobs=jobs):
                self.assertIn(self.verdict(jobs), ("FAIL", "BLOCKED"))
        self.assertEqual(self.verdict({**good, "tests": ["success", "success"]}), "FAIL", "two jobs for one check contradict the policy; nothing is missing")

    def test_a_check_named_twice_on_the_command_line_is_refused(self):
        with contextlib.redirect_stderr(io.StringIO()), contextlib.redirect_stdout(io.StringIO()), self.assertRaises(SystemExit):
            ci.main(["gate", "--base", ".", "--candidate", ".", "--results", "x", "--jobs", '{"tests": "failure", "tests": "success"}'])


class H5HostedTests(test_ci.VerdictTests):
    def test_missing_open_and_duplicated_jobs_set_no_success(self):
        first = self.jobs[0]
        for name, jobs in (("missing", self.jobs[1:]), ("no conclusion", [{**first, "conclusion": None}, *self.jobs[1:]]), ("twice", [first, *self.jobs]),
                           ("twice, one failed", [{**first, "conclusion": "failure"}, *self.jobs]), ("running", [{**first, "status": "in_progress"}, *self.jobs[1:]]), ("none", [])):
            with self.subTest(name):
                self.jobs, kept, self.statuses = jobs, self.jobs, []
                self.verdict()
                self.assertNotIn("success", [state for _, state, _ in self.statuses])
                self.jobs = kept


for inherited in [name for name in dir(test_ci.VerdictTests) if name.startswith("test_")]:
    setattr(H5HostedTests, inherited, None)


class M1Tests(SuiteCase):
    """A report never replaces another file."""

    def run_all(self, project, name):
        """Every writer of reports, each with this destination. Returns {writer: exit code}."""
        def quiet(call):
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                return call()
        import ai_evaluation
        import enforce
        import live_validation
        common = ["--project", str(project), "--cache", str(self.tmp / "empty"), "--report", str(name)]
        (self.tmp / "empty").mkdir(exist_ok=True)
        return {"tests": self.suite("python", junit("pass"), project=project, report=name)[0], "blocked": self.main("tests", *common)[0],
                "api": quiet(lambda: live_validation.main(["api", *common])), "enforce": quiet(lambda: enforce.main(["run", *common])),
                "supply": quiet(lambda: supply_chain.main(["run", *common])), "evaluation": quiet(lambda: ai_evaluation.main(["selftest", *common]))}

    def test_another_file_is_neither_replaced_nor_removed(self):
        project = self.sample("python")
        outside = project.parent / "unrelated.txt"
        (project / "records").mkdir(exist_ok=True)
        (self.tmp / "real").mkdir()
        (project / "linked").symlink_to(self.tmp / "real")
        for name, file in (("mine.txt", project / "mine.txt"), ("mine.json", project / "mine.json"), ("../unrelated.txt", outside), (outside, outside),
                           ("linked/mine.txt", self.tmp / "real/mine.txt")):
            with self.subTest(str(name)):
                file.write_text('{"mine": true}')
                codes = self.run_all(project, name)
                self.assertEqual(file.read_text() if file.exists() else "GONE", '{"mine": true}')
                self.assertNotIn(0, codes.values())

    def test_nothing_is_written_through_a_linked_directory_or_outside(self):
        project = self.sample("python")
        (self.tmp / "real").mkdir()
        (project / "linked").symlink_to(self.tmp / "real")
        self.run_all(project, "linked/new.xml")
        self.run_all(project, "../new.xml")
        self.assertEqual((list((self.tmp / "real").iterdir()), (project.parent / "new.xml").exists()), ([], False))

    def test_the_place_of_an_earlier_report_can_be_used_again(self):
        project = self.without_requirements("python")
        for text, code in ((junit("pass"), 0), (junit("fail"), 1), (junit("pass"), 0)):
            self.assertEqual(self.suite("python", text, code, project)[0], code)
            self.assertEqual((project / "records/r.out").read_text(), text)
        self.assertEqual(self.main("tests", "--project", project, "--cache", self.tmp, "--report", "records/r.out")[0], 2)
        self.assertIn('"blocked"', (project / "records/r.out").read_text())


class M1RecordTests(test_completion_gate.GateCase):
    def test_a_recording_replaces_only_its_own_files(self):
        def attempt(out, results=None, command=("false",)):
            try:
                with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                    gate.run(self.project, "DEMO-1", out, list(command), results)
            except ValueError:
                pass
        for name in ("mine.json", "mine.log", "x.xml"):
            (self.project / "records" / name).write_text(MINE)
        (self.project / "records/data.json").write_text('{"mine": 1}')
        attempt("mine")
        attempt("data")
        self.assertEqual((self.project / "records/data.json").read_text(), '{"mine": 1}')
        attempt("other", "pytest-junit:records/x.xml")
        self.assertEqual({(self.project / "records" / n).read_text() if (self.project / "records" / n).exists() else "GONE" for n in ("mine.json", "mine.log", "x.xml")}, {MINE})
        self.assertEqual((self.record("again"), self.record("again")), (0, 0), "its own record may be replaced")


class M2Tests(test_uag.Case):
    """A rollback brings back everything, or changes nothing."""

    def state(self):
        return next(p for p in (self.project / ".git").rglob("state.json"))

    def test_an_earlier_setting_and_empty_directories_come_back(self):
        for action in (("rollback",), ("uninstall",), ("uninstall", "rollback", "uninstall")):
            with self.subTest(action):
                git_config(self.project, "uag.home", "owner-local-value")
                for name in ("governance/instructions", ".agents/rules"):
                    (self.project / name).mkdir(parents=True, exist_ok=True)
                    os.chmod(self.project / name, 0o750)
                before = {p: p.stat().st_mode for p in self.project.rglob("*") if ".git" not in p.parts}
                self.do("install", "--write")
                for step in action:
                    self.do(step, "--write")
                self.assertEqual({p: p.stat().st_mode for p in self.project.rglob("*") if ".git" not in p.parts}, before)
                self.assertEqual(git_config(self.project, "--get-regexp", "^uag"), "uag.home owner-local-value")

    def test_a_private_file_stays_private(self):
        self.do("install", "--write")
        file = self.project / "AGENTS.md"
        os.chmod(file, 0o600)
        self.release("two")
        for step in ("upgrade", "rollback", "uninstall", "rollback"):
            self.do(step, "--write")
            if file.exists():
                self.assertEqual(oct(file.stat().st_mode & 0o777), "0o600", step)
        self.assertTrue(file.exists())

    def test_an_incomplete_or_altered_kept_state_changes_nothing(self):
        self.do("install", "--write")
        path, before = self.state(), test_uag.snapshot(self.project)
        original = path.read_text()

        def drop(state):
            del state["files"]["AGENTS.md"]

        def other(state):
            state["files"]["AGENTS.md"]["before"] = state["files"]["CLAUDE.md"]["after"]
        for change in (drop, other, lambda s: s.update(files={}), lambda s: s["files"].update({"README.md": s["files"]["AGENTS.md"]})):
            state = json.loads(original)
            change(state)
            path.write_text(json.dumps(state))
            self.do("rollback", "--write", code=1, says="E_KEPT_STATE")
            self.assertEqual((test_uag.snapshot(self.project), path.exists()), (before, True))
        path.write_text(original[:200])
        self.do("rollback", "--write", code=1, says="E_KEPT_STATE")
        path.write_text(original)
        self.do("rollback", "--write", says="DONE")

    def test_an_interrupted_rollback_can_be_finished(self):
        empty = test_uag.snapshot(self.project)
        self.do("install", "--write")
        real, calls = installer.put, []

        def failing(project, path, data, *mode):
            calls.append(path)
            if len(calls) == 4:
                raise OSError("disk full")
            real(project, path, data, *mode)
        with mock.patch.object(installer, "put", failing):
            self.assertNotEqual(self.uag("rollback", "--write")[0], 0)
        self.assertTrue(list((self.project / ".git").rglob("state.json")), "the kept state is still there")
        self.do("install", "--write", code=1, says="E_")
        self.do("rollback", "--write", says="DONE")
        self.assertEqual(test_uag.snapshot(self.project), empty)

    def test_a_killed_install_can_be_undone(self):
        before = test_uag.snapshot(self.project)
        real, calls = installer.put, []

        class Killed(BaseException):
            pass

        def killed(project, path, data, *mode):
            calls.append(path)
            if len(calls) > 3:
                raise Killed  # also while it tries to put things back, as after a power failure
            real(project, path, data, *mode)
        with mock.patch.object(installer, "put", killed), self.assertRaises(Killed):
            self.uag("install", "--write")
        for action in ("check", "install", "upgrade", "uninstall"):
            self.do(action, *([] if action == "check" else ["--write"]), code=1, says="E_INTERRUPTED")
        self.do("rollback", "--write", says="It was interrupted")
        self.assertEqual(test_uag.snapshot(self.project), before)


class M3Tests(unittest.TestCase):
    """Single tests, summary and exit code have to agree."""
    GOOD = "test_a (m.T.test_a) ... ok\ntest_b (m.T.test_b) ... ok\n\n-----\nRan 2 tests in 0.1s\n\nOK\n"

    def problems(self, log, code=0):
        return ci_results.judge_tests({"log": log, "exit_code": code, "expected": []})

    def test_a_log_that_contradicts_itself_is_refused(self):
        self.assertEqual(self.problems(self.GOOD), [])
        for name, log, code in (
                ("FAIL under OK", self.GOOD.replace("test_b) ... ok", "test_b) ... FAIL"), 0), ("ERROR under OK", self.GOOD.replace("test_b) ... ok", "test_b) ... ERROR"), 0),
                ("skipped under OK", self.GOOD.replace("test_b) ... ok", "test_b) ... skipped 'x'"), 0), ("exit code 1 under OK", self.GOOD, 1),
                ("listed twice", self.GOOD.replace("Ran 2", "Ran 2").replace("test_a (m.T.test_a) ... ok\n", "test_a (m.T.test_a) ... FAIL\ntest_a (m.T.test_a) ... ok\n"), 0),
                ("listed twice, with the right count", self.GOOD.replace("test_b (m.T.test_b)", "test_a (m.T.test_a)"), 0),
                ("two summaries", "Ran 2 tests in 0.1s\n\nFAILED (failures=1)\n" + self.GOOD, 0), ("OK with failures", self.GOOD.replace("OK\n", "OK (failures=1)\n"), 0),
                ("too few", self.GOOD.replace("test_b (m.T.test_b) ... ok\n", ""), 0)):
            with self.subTest(name):
                self.assertTrue(self.problems(log, code))
                self.assertEqual("listed twice" in name, "more than once" in str(self.problems(log, code)))

    def test_a_genuine_verbose_run_is_accepted_and_a_failing_one_understood(self):
        done = subprocess.run([sys.executable, "-B", "-m", "unittest", "-v", "test_slug"], cwd=ROOT / "examples/verification-demo", capture_output=True, text=True)
        self.assertEqual(self.problems(done.stderr, done.returncode), [])


class M4Tests(test_completion_gate.GateCase):
    """The failing run before the change must have been one."""

    def red(self, **changes):
        path = self.project / "records/red-DEMO-1.json"
        original = path.read_text()
        path.write_text(json.dumps({**json.loads(original), **changes}))
        try:
            return self.verdict()
        finally:
            path.write_text(original)

    def test_a_red_record_must_be_a_consistent_failing_run_in_the_past(self):
        self.assertEqual(self.red(), ("ACCEPTED", set()))
        later = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()
        for changes in ({"exit_code": 0}, {"exit_code": None}, {"exit_code": "1"}, {"finished_at": later}, {"finished_at": "yesterday"}, {"started_at": later},
                        {"finished_at": "2026-01-01T00:00:00"}, {"tests": None}, {"command": ["cat", "x"]}, {"project_digest_after": "x"}):
            with self.subTest(changes=changes):
                self.assertEqual(self.red(**changes), ("REJECTED", {"E_NO_FAILING_FIRST"}))

    def test_a_failure_of_another_test_is_no_red_test(self):
        requirements = self.project / "requirements.json"
        data = json.loads(requirements.read_text())
        log = (self.project / "records/red-DEMO-1.log").read_text()
        failed = {t for t, r in gate.parse_unittest(log)["outcomes"].items() if r == "FAIL"}
        spec = data["requirements"]["DEMO-1"]
        spec["required_tests"] = [t for t in spec["required_tests"] if t not in failed] or ["test_slug.Other.test_x"]
        requirements.write_text(json.dumps(data))
        self.assert_rejected("E_NO_FAILING_FIRST")


class M5Tests(test_uag.Case):
    """A setting that nothing reads is an error, wherever the profile is read."""
    BAD = ({"ai_evaluation": {"unexpected": True}}, {"testing": {"languages": ["python"], "tools": [], "toolz": ["mutmut"]}}, {"testing": {"languages": [], "tools": []}},
           {"testing": {"languages": ["python"], "tools": [], "mutation": {"min_mutant": 1}}}, {"testing": {"languages": ["python"], "tools": [], "api": {"excluded": [{"operatoin": "x"}]}}},
           {"enforcement": {"checks": {"static": {"mandatry": False}}}}, {"enforcement": {"checks": {"statik": {}}}}, {"supply_chain": {"failon": ["HIGH", "CRITICAL"]}})

    def test_every_entry_point_refuses_it(self):
        self.do("install", "--write")
        base = json.loads((self.project / "uag-profile.json").read_text())
        for bad in self.BAD:
            with self.subTest(bad=bad):
                self.write("uag-profile.json", json.dumps({**base, **bad}))
                for command in (["check"], ["verify"], ["fetch"], ["run", "workflow_profile", "check"]):
                    self.assertEqual(self.uag(*command)[0], 1, command)
                for script, *args in (("workflow_profile", "check"), *([("test_integrity", "profile")] if "testing" in bad else []), *([("enforce", "profile")] if "enforcement" in bad else [])):
                    done = subprocess.run([sys.executable, "-B", str(ROOT / f"scripts/{script}.py"), *args, "--project", str(self.project)], capture_output=True, text=True)
                    self.assertEqual(done.returncode, 1, (script, done.stdout))

    def test_an_existing_profile_is_checked_before_anything_is_written(self):
        self.write("uag-profile.json", json.dumps({"schema": "uag-profile/1", "specification_workflows": [], "superpowers": False, "testing": {"languages": ["python"], "tools": [], "toolz": []}}))
        self.do("install", "--write", code=3, says="testing.toolz")
        self.assertFalse((self.project / "AGENTS.md").exists())

    def test_selective_profiles_stay_valid(self):
        self.do("install", "--write")
        base = json.loads((self.project / "uag-profile.json").read_text())
        for good in ({}, {"testing": {"languages": ["python"], "tools": []}}, {"testing": {"languages": ["python"], "tools": ["mutmut"], "mutation": {"files": ["app.py"], "min_mutants": 1}}},
                     {"ai_evaluation": {}}, {"ai_evaluation": {"capabilities": {"x": "y"}}}, {"enforcement": {"checks": {"static": {"mandatory": False, "reason": "none"}}}}, {"supply_chain": {}}):
            with self.subTest(good=good):
                self.write("uag-profile.json", json.dumps({**base, **good}))
                self.do("check", says="VALID")

    def test_a_check_refuses_a_misspelled_setting_of_another_section(self):
        self.write("uag-profile.json", json.dumps({"enforcement": {"checks": {}}, "testing": {"languages": ["python"], "tools": [], "toolz": []}}))
        self.assertTrue(enforcement_results.load(self.project)[1])


class M6Tests(unittest.TestCase):
    """The registry names what the lock files pin."""

    def validate(self, change=lambda entry: None):
        data = copy.deepcopy(json.loads((ROOT / "governance/upstream-registry.json").read_text()))
        change(data["repositories"])
        path = self.enterContext(__import__("tempfile").TemporaryDirectory())
        (Path(path) / "registry.json").write_text(json.dumps(data))
        with contextlib.redirect_stderr(io.StringIO()) as err, contextlib.redirect_stdout(io.StringIO()):
            return vi.main([str(Path(path) / "registry.json"), "--root", str(ROOT)]), err.getvalue()

    def test_an_unchanged_registry_is_valid(self):
        self.assertEqual(self.validate(), (0, ""))

    def test_another_version_commit_or_license_is_refused_for_every_entry(self):
        for number in range(21):
            def version(entries):
                pin = entries[number]["version_pin"]
                entries[number]["version_pin"] = "9.9.9" + pin[pin.index(" (") if " (" in pin else 0:]

            def commit(entries):
                entries[number]["version_pin"] = ci.re.sub(r"[0-9a-f]{40}", "0" * 40, entries[number]["version_pin"])
            for name, change in (("version", version), ("commit", commit), ("license", lambda e: e[number].update(license_spdx="GPL-3.0")),
                                 ("no pin", lambda e: e[number].update(version_pin="wrong-version"))):
                with self.subTest(number=number, change=name):
                    self.assertEqual(self.validate(change)[0], 1)

    def test_missing_evidence_is_still_refused(self):
        code, out = self.validate(lambda e: e[0].update(evidence=[]))
        self.assertEqual((code, "E_EVIDENCE_REQUIRED" in out), (1, True), out)


if __name__ == "__main__":
    unittest.main()
