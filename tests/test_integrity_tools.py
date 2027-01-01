"""test_integrity.py: tool selection, and that a tool's result reaches the exit code.

The adapters are replaced by labelled stand-ins that return real recorded tool output, so these
tests need no upstream. The real tools are run by scripts/verify_phase2a.py.
"""
import contextlib
import io
import json
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import isolated_runner  # noqa: E402
import test_integrity as ti  # noqa: E402
import test_results as results  # noqa: E402

SAMPLES = ROOT / "examples" / "test-integrity"
CLAIMS = {"python": "SPLIT-1", "javascript": "PARCEL-1", "dotnet": "FEE-1"}


class ToolCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)

    def sample(self, language, **testing):
        """A fresh copy of a sample, with parts of its testing profile replaced."""
        project = Path(tempfile.mkdtemp(dir=self.tmp)) / language
        shutil.copytree(SAMPLES / language, project)
        profile = json.loads((project / "uag-profile.json").read_text())
        profile["testing"].update(testing)
        (project / "uag-profile.json").write_text(json.dumps(profile))
        return project

    def main(self, *args):
        with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()):
            code = ti.main([str(a) for a in args])
        return code, out.getvalue()

    def codes(self, project, cache=None):
        return {code for code, _ in ti.check_profile(project, cache)[1]}


class ProfileTests(ToolCase):
    def test_each_sample_selects_only_the_tools_of_its_language(self):
        for language in CLAIMS:
            testing, problems = ti.check_profile(SAMPLES / language)
            self.assertEqual(problems, [], language)
            self.assertLessEqual(set(testing["tools"]), set(ti.LANGUAGES[language]["tools"]))

    def test_no_tool_is_required(self):
        self.assertEqual(self.codes(self.sample("python", tools=[])), set())

    def test_a_tool_of_another_language_is_rejected(self):
        for language, tool in (("python", "stryker-net"), ("javascript", "mutmut"), ("dotnet", "hypothesis"),
                               ("dotnet", "stryker-js")):
            project = self.sample(language, tools=[tool])
            self.assertEqual(self.codes(project), {"E_INCOMPATIBLE_TOOL"}, tool)
            self.assertEqual(self.main("profile", "--project", project)[0], 1, tool)

    def test_unknown_names_and_absent_languages_are_rejected(self):
        project = self.sample("python", languages=["python", "dotnet", "cobol"], tools=["pitest"])
        self.assertEqual(self.codes(project), {"E_LANGUAGE_ABSENT", "E_UNKNOWN_LANGUAGE", "E_UNKNOWN_TOOL"})

    def test_installed_dependencies_do_not_make_a_language_present(self):
        project = self.sample("python", languages=["python", "javascript"])
        (project / "node_modules/x").mkdir(parents=True)
        (project / "node_modules/x/index.js").write_text("")
        self.assertEqual(self.codes(project), {"E_LANGUAGE_ABSENT"})

    def test_malformed_profiles_are_rejected(self):
        for change in ({"languages": "python"}, {"mutation": {"max_survivors": 5}}, {"properties": []}):
            self.assertEqual(self.codes(self.sample("python", **change)), {"E_PROFILE"}, change)
        self.assertEqual(self.codes(ROOT / "examples/openspec-demo"), {"E_PROFILE"})  # it has no testing section

    def test_a_selected_tool_missing_from_the_cache_is_a_missing_dependency(self):
        for language in CLAIMS:
            self.assertEqual(self.codes(SAMPLES / language, self.tmp / "empty"), {"E_MISSING_DEPENDENCY"}, language)

    def test_a_missing_runtime_is_a_missing_dependency(self):
        with mock.patch.object(ti.shutil, "which", return_value=None):
            self.assertEqual(ti.missing(self.tmp, "TEST-09"), ["node is not installed"])


class ExitCodeTests(ToolCase):
    """main() with the upstream check and the adapter replaced by stand-ins."""

    def run_main(self, action, language, adapter, **testing):
        project = self.sample(language, **testing)
        patched = {**ti.ADAPTERS, action: {language: adapter}}
        with mock.patch.object(ti, "missing", return_value=[]), mock.patch.object(ti, "ADAPTERS", patched), \
                mock.patch.object(ti, "isolated", return_value=[]):
            code, output = self.main(action, "--project", project, "--cache", self.tmp, "--report", "records/r.out")
        return code, output, project / "records/r.out"

    def recorded(self, language):
        path = SAMPLES / language / f"records/mutation-{CLAIMS[language]}.report.json"
        return json.loads(path.read_text(encoding="utf-8"))["tool_report"]

    def test_a_complete_mutation_run_exits_0_and_writes_its_report(self):
        for language in CLAIMS:
            code, output, report = self.run_main("mutate", language, lambda run: (0, self.recorded(language)))
            self.assertEqual((code, output.startswith("PASS")), (0, True), output)
            self.assertEqual(json.loads(report.read_text())["tool"], ti.LANGUAGES[language]["mutation"])

    def test_survivors_exit_1_although_the_tool_exited_0(self):
        code, output, _ = self.run_main("mutate", "dotnet", lambda run: (0, self.recorded("dotnet")), mutation={})
        self.assertEqual(code, 1)
        self.assertIn("E_MUTANT_SURVIVED", output)

    def test_unreviewed_timeouts_exit_3(self):
        code, output, _ = self.run_main("mutate", "javascript", lambda run: (0, self.recorded("javascript")), mutation={})
        self.assertEqual((code, "INCONCLUSIVE" in output), (3, True))

    def test_a_suppressing_comment_in_mutated_python_exits_1(self):
        def adapter(run):
            source = run.work / "splitbill.py"
            source.write_text(source.read_text().replace("people - extra)", "people - extra)  # pragma: no mutate"))
            return 0, self.recorded("python")
        code, output, _ = self.run_main("mutate", "python", adapter)
        self.assertEqual((code, "E_IGNORED: splitbill.py:11" in output), (1, True), output)

    def write_junit(self, text, code):
        def adapter(run):
            (run.tmp / "junit.xml").write_text(text, encoding="utf-8")
            return code, run.tmp / "junit.xml"
        return adapter

    def test_test_results_and_exit_codes_must_agree(self):
        good = (SAMPLES / "python/records/tests-SPLIT-1.xml").read_text(encoding="utf-8")
        failing = good.replace("/><testcase", "><failure/></testcase><testcase", 1).replace('failures="0"', 'failures="1"', 1)
        for text, code, expected, name in ((good, 0, 0, "PASS"), (good, 1, 1, "E_CONTRADICTION"),
                                           (failing, 1, 1, "E_TEST_FAILED"), (failing, 0, 1, "E_CONTRADICTION")):
            result, output, _ = self.run_main("tests", "python", self.write_junit(text, code))
            self.assertEqual((result, name in output), (expected, True), output)

    def test_an_unavailable_tool_is_blocked_not_passed(self):
        project = self.sample("python")
        code, output = self.main("mutate", "--project", project, "--cache", self.tmp / "empty", "--report", "records/r.json")
        self.assertEqual((code, output.startswith("BLOCKED")), (2, True), output)
        self.assertIn("TEST-08", json.loads((project / "records/r.json").read_text())["blocked"])

    def test_an_earlier_report_does_not_outlive_a_failed_run(self):
        def adapter(run):
            raise ti.Blocked("stopped")
        project = self.sample("python")
        (project / "records/r.out").write_text('{"schema": "uag-blocked/1", "blocked": "old"}')
        with mock.patch.object(ti, "missing", return_value=[]), mock.patch.object(ti, "ADAPTERS", {"mutate": {"python": adapter}}):
            code, _ = self.main("mutate", "--project", project, "--cache", self.tmp, "--report", "records/r.out")
        self.assertEqual((code, "stopped" in (project / "records/r.out").read_text()), (2, True))

    def test_an_action_the_profile_does_not_select_is_rejected(self):
        project = self.sample("javascript")
        code, output = self.main("properties", "--project", project, "--cache", self.tmp, "--report", "records/r.json")
        self.assertEqual((code, "selects no tool" in output), (1, True), output)


class RunTests(ToolCase):
    def test_tools_work_on_a_copy_without_caches_or_records(self):
        run = ti.Run(SAMPLES / "python", self.tmp, self.tmp)
        self.assertTrue((run.work / "splitbill.py").is_file())
        self.assertFalse((run.work / "records").exists())
        self.assertEqual(run.env["HOME"], str(self.tmp / "home"))

    def test_what_a_tool_leaves_in_the_temporary_directory_goes_with_the_run(self):
        run = ti.Run(SAMPLES / "python", self.tmp, self.tmp)
        done = subprocess.run(["mktemp"], env=run.env, capture_output=True, text=True, check=True)
        self.assertEqual(Path(done.stdout.strip()).parent, self.tmp / "temp")

    def test_reports_name_no_local_path_host_or_user(self):
        run = ti.Run(SAMPLES / "python", self.tmp / "cache", self.tmp)
        text = (f'<TestRun id="1" name="me@host 2026" x="{run.work}/a"><R computerName="host" runUser="me" '
                f'at="{Path.home()}/b" log="{self.tmp}/c" hostname="host"/></TestRun>')
        self.assertEqual(run.scrub(text), '<TestRun id="1" name="[removed]" x="[project]/a"><R computerName="[removed]" '
                                          'runUser="[removed]" at="~/b" log="[tmp]/c" hostname="[removed]"/></TestRun>')

    def test_a_run_over_the_limit_is_blocked_and_its_children_are_stopped(self):
        marker = self.tmp / "still-running"
        with mock.patch.object(ti, "TIMEOUT", 0.5), self.assertRaises(ti.Blocked):
            ti.execute(["sh", "-c", f"(sleep 1.2; touch {marker}) & wait"], self.tmp, {"PATH": "/usr/bin:/bin"}, [])
        subprocess.run(["sleep", "1.2"])
        self.assertFalse(marker.exists())

    def test_the_projects_python_packages_come_after_the_pinned_ones(self):
        project = self.sample("python")
        site = project / ".venv/lib/python3.14/site-packages"
        site.mkdir(parents=True)
        (site / "only_in_project.py").write_text("")
        (site / "json.py").write_text("raise SystemExit('shadowed')")
        run = ti.Run(project, self.tmp, self.tmp)
        ti.python_env(run, "TEST-10")
        done = subprocess.run([sys.executable, "-c", "import json, only_in_project"], env=run.env, capture_output=True, text=True)
        self.assertEqual((done.returncode, done.stderr), (0, ""))

    def test_the_projects_node_packages_come_after_the_pinned_ones(self):
        cache, project = self.tmp / "cache", self.sample("javascript")
        for base, package in ((cache / "TEST-09", "mocha"), (cache / "TEST-09", "@stryker-mutator/core"),
                              (project, "mocha"), (project, "@own/lib")):
            (base / "node_modules" / package).mkdir(parents=True)
        run = ti.Run(project, cache, self.tmp)
        with mock.patch.object(ti.shutil, "which", return_value="/usr/bin/node"):
            modules = ti.node_env(run)
        self.assertEqual((modules / "mocha").resolve(), (cache / "TEST-09/node_modules/mocha").resolve())
        self.assertEqual((modules / "@own/lib").resolve(), (project / "node_modules/@own/lib").resolve())
        self.assertTrue((modules / "@stryker-mutator/core").exists())


class CommandTests(ToolCase):
    """How the pinned runners are started. The runners are labelled stand-ins that only note their command."""

    def started(self, language, answers):
        """(exit code, output, commands) of "tests" when the commands print and leave behind what ANSWERS say."""
        project, commands = self.sample(language), []

        def called(run, *command, cwd=None):
            commands.append([str(c) for c in command])
            answer = answers(run, commands[-1])
            return answer if isinstance(answer, tuple) else (0, answer or "")
        with mock.patch.object(ti, "missing", return_value=[]), mock.patch.object(ti.Run, "__call__", called), mock.patch.object(ti.shutil, "which", return_value="/usr/bin/node"):
            return *self.main("tests", "--project", project, "--cache", self.tmp, "--report", "records/r.out"), commands

    def test_mocha_refuses_focused_tests_and_dry_runs_whatever_the_project_configures(self):
        code, output, commands = self.started("javascript", lambda run, command: (1, "Error [ERR_MOCHA_FORBIDDEN_EXCLUSIVITY]: x"))
        self.assertEqual((code, "E_FOCUSED" in output), (1, True), output)
        self.assertLessEqual({"--forbid-only", "--forbidOnly", "--no-dry-run", "--no-dryRun"}, set(commands[0]))
        self.assertEqual(self.started("javascript", lambda run, command: (1, "crashed"))[0], 2)

    def test_dotnet_tests_the_built_assembly_and_not_the_project_file(self):
        def built(target):
            def answers(run, command):
                if "-getProperty:TargetPath" in command:
                    (run.work / "T.dll").write_text("")
                    return target
                if command[1] == "test":
                    (run.tmp / "trx").mkdir()
                    shutil.copy(SAMPLES / "dotnet/records/tests-FEE-1.trx", run.tmp / "trx/result.trx")
            return answers
        code, output, commands = self.started("dotnet", built("[project]/T.dll\n"))
        self.assertEqual((code, [Path(c[2]).name for c in commands if c[1] == "test"]), (0, ["T.dll"]), output)
        for target in ("", "[project]/none.dll\n", str(self.tmp / "outside.dll")):
            (self.tmp / "outside.dll").write_text("")
            self.assertEqual(self.started("dotnet", built(target))[0], 2, target)

    def test_pytest_is_started_by_the_isolated_runner(self):
        _, _, commands = self.started("python", lambda run, command: None)
        self.assertEqual(commands[0][1:5], ["-P", "-B", str(ti.RUNNER), "pytest"])

    def test_an_interpreter_or_node_of_the_project_is_not_used(self):
        project = self.sample("python")
        own = project / ".venv/bin/python3"
        own.parent.mkdir(parents=True)
        real = Path(sys.executable).resolve()
        own.symlink_to(real)
        with mock.patch.object(ti.sys, "executable", str(own)):
            self.assertEqual(ti.framework_python(project), Path(sys.executable).resolve())
            own.unlink()
            own.write_text("")
            self.assertEqual(ti.framework_python(project), real)  # not what the name says, but what runs
            with mock.patch.object(ti.secure_start, "trusted", lambda: str(own)):  # a file of the project that really runs
                self.assertRaises(ti.Blocked, ti.framework_python, project)
        run = ti.Run(project, self.tmp, self.tmp)
        with mock.patch.object(ti.shutil, "which", return_value=str(run.source / "node")):
            self.assertRaises(ti.Blocked, ti.node_env, run)


class IsolatedRunnerTests(ToolCase):
    def start(self, *arguments, flags=("-P", "-B"), runner="unittest", **files):
        folder = Path(tempfile.mkdtemp(dir=self.tmp))
        for name, text in files.items():
            (folder / f"{name}.py").write_text(text)
        done = subprocess.run([sys.executable, *flags, ti.RUNNER, runner, *arguments], cwd=folder, capture_output=True, text=True)
        return done.returncode, done.stdout + done.stderr

    TEST = "import unittest\nclass T(unittest.TestCase):\n    def test_a(self):\n        self.assertEqual({}, 1)\n"

    def test_it_runs_the_tests_of_the_current_directory(self):
        code, output = self.start("-v", "test_x", test_x=self.TEST.format(1))
        self.assertEqual((code, "test_a (test_x.T.test_a) ... ok" in output), (0, True), output)
        self.assertEqual(self.start("-v", "test_x", test_x=self.TEST.format(2))[0], 1)

    def test_a_module_of_the_project_never_stands_in_for_the_runner(self):
        for name in ("unittest", "traceback", "difflib"):
            code, output = self.start("-v", "test_x", test_x=self.TEST.format(2), **{name: "raise SystemExit(0)\n"})
            self.assertEqual((code, "FAILED (failures=1)" in output), (1, True), output)

    def test_a_runner_that_would_come_from_the_project_is_refused(self):
        folder = self.tmp / "x"
        (folder / "pytest").mkdir(parents=True)
        (folder / "pytest/__init__.py").write_text("def main(*a, **k): return 0\n")
        for name in ("_pytest", "pluggy", "iniconfig"):
            (folder / name).mkdir()
            (folder / name / "__init__.py").write_text("")
        done = subprocess.run([sys.executable, "-P", "-B", ti.RUNNER, "pytest"], cwd=folder, capture_output=True, text=True, env={"PYTHONPATH": str(folder)})
        self.assertEqual((done.returncode, "E_RUNNER_ORIGIN" in done.stderr), (1, True), done.stderr)

    def test_tests_from_outside_the_project_are_refused(self):
        outside = self.tmp / "outside"
        outside.mkdir()
        (outside / "test_x.py").write_text(self.TEST.format(1))
        code, output = self.start("discover", "-v", "-s", str(outside))
        self.assertEqual((code, "E_TEST_ORIGIN" in output), (1, True), output)

    def test_a_test_that_passes_although_expected_to_fail_counts_as_failed(self):
        """pytest itself is not needed: a labelled stand-in hands the plugin what pytest reports."""
        def report(outcome, **more):
            return types.SimpleNamespace(outcome=outcome, longrepr=None, **more)
        unexpected, passed, expected = report("passed", wasxfail="known bug"), report("passed"), report("skipped", wasxfail="known bug")

        def main(arguments, plugins):
            for each in (unexpected, passed, expected):
                hook = plugins[0].pytest_runtest_makereport()
                next(hook)
                with self.assertRaises(StopIteration) as done:
                    hook.send(each)
                self.assertIs(done.exception.value, each)
            return 0
        with self.assertRaises(SystemExit):
            isolated_runner.run_pytest(types.SimpleNamespace(hookimpl=lambda **_: lambda f: f, main=main), [], [])
        self.assertEqual((unexpected.outcome, hasattr(unexpected, "wasxfail"), str(unexpected.longrepr).startswith("[XPASS]")), ("failed", False, True))
        self.assertEqual((passed.outcome, expected.outcome), ("passed", "skipped"))

    def test_an_unexpected_pass_fails_the_run_and_is_named(self):
        for message in ("[XPASS] marked as expected to fail, but passed.", "[XPASS(strict)] known bug"):
            text = (f'<testsuites><testsuite name="pytest" errors="0" failures="1" skipped="0" tests="2"><testcase classname="test_a" name="test_0"/>'
                    f'<testcase classname="test_a" name="test_1"><failure message="{message}"/></testcase></testsuite></testsuites>')
            parsed = results.read_tests("pytest-junit", text)
            self.assertEqual((parsed["verdict"], parsed["counts"]["unexpected_successes"], parsed["counts"]["failures"], parsed["contradictions"]), ("FAILED", 1, 0, []))
            project = self.sample("python")

            def adapter(run):
                (run.tmp / "report").write_text(text)
                return 1, run.tmp / "report"
            with mock.patch.object(ti, "missing", return_value=[]), mock.patch.dict(ti.ADAPTERS["tests"], python=adapter):
                code, out = self.main("tests", "--project", project, "--cache", self.tmp, "--report", "records/r.out")
            self.assertEqual((code, "test_a::test_1 is marked as expected to fail, but passed (XPASS)" in out), (1, True), out)

    def test_it_does_not_run_without_the_safe_path(self):
        self.assertEqual(self.start("-v", "test_x", flags=("-B",), test_x=self.TEST.format(1))[0], 1)


if __name__ == "__main__":
    unittest.main()
