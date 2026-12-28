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
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import test_integrity as ti  # noqa: E402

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
        (project / "records/r.out").write_text("old")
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


if __name__ == "__main__":
    unittest.main()
