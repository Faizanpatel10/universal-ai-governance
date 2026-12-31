"""Requirement traceability on the three committed samples, and each way a link can be broken.

The samples' evidence is content-addressed, so a copy keeps its accepted claims until a file
outside records/ and claims/ changes. No network and no upstream tool is needed.
"""
import contextlib
import io
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import spec_trace  # noqa: E402

SAMPLES = {"spec-kit": ("examples/spec-kit-demo", ["FR-001", "FR-002", "FR-003"]),
           "gsd-core": ("examples/gsd-core-demo", ["TODO-01", "TODO-02", "TODO-03"]),
           "openspec": ("examples/openspec-demo", ["Greeting by name", "Blank name fallback"])}
SPEC_KIT_FEATURE = "specs/001-celsius-converter"
OPENSPEC_CHANGE = "openspec/changes/handle-blank-names"


class TraceCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)

    def copy(self, workflow):
        dest = self.tmp / workflow
        shutil.copytree(ROOT / SAMPLES[workflow][0], dest, ignore=shutil.ignore_patterns("__pycache__"))
        return dest

    def edit(self, path, old, new):
        text = path.read_text(encoding="utf-8")
        self.assertIn(old, text)
        path.write_text(text.replace(old, new, 1), encoding="utf-8")

    def codes(self, project):
        return sorted({code for code, _ in spec_trace.trace(project)[2]})


class SampleTests(TraceCase):
    def test_each_sample_traces_every_requirement(self):
        for workflow, (folder, requirements) in SAMPLES.items():
            with self.subTest(workflow=workflow):
                selected, table, problems = spec_trace.trace(ROOT / folder)
                self.assertEqual((selected, problems), (workflow, []))
                self.assertEqual(list(table), requirements)
                for row in table.values():
                    self.assertGreater(row["tasks"], 0)
                    self.assertTrue(row["tests"])
                    self.assertTrue(row["claim"])


class BrokenLinkTests(TraceCase):
    def test_a_requirement_with_no_entry_is_untraced(self):
        project = self.copy("spec-kit")
        self.edit(project / SPEC_KIT_FEATURE / "spec.md", "- **FR-003**", "- **FR-004**: MUST round.\n- **FR-003**")
        self.assertIn("E_UNTRACED", self.codes(project))

    def test_an_entry_the_specification_lacks_is_reported(self):
        project = self.copy("gsd-core")
        path = project / "requirements.json"
        data = json.loads(path.read_text())
        data["requirements"]["TODO-09"] = {"required_tests": ["test_todo.TodoListTests.test_items_keep_their_order"]}
        path.write_text(json.dumps(data))
        self.assertIn("E_UNKNOWN", self.codes(project))

    def test_a_requirement_no_task_names_is_reported(self):
        project = self.copy("gsd-core")
        self.edit(project / ".planning/phases/02-reporting/02-01-PLAN.md", "requirements: [TODO-03]", "requirements: []")
        self.assertIn("E_NO_TASK", self.codes(project))

    def test_an_open_task_is_reported_in_each_workflow(self):
        for workflow, (path, old, new) in {
                "spec-kit": (f"{SPEC_KIT_FEATURE}/tasks.md", "- [x] T008", "- [ ] T008"),
                "openspec": (f"{OPENSPEC_CHANGE}/tasks.md", "- [x] 2.2", "- [ ] 2.2")}.items():
            with self.subTest(workflow=workflow):
                project = self.copy(workflow)
                self.edit(project / path, old, new)
                self.assertIn("E_TASK_OPEN", self.codes(project))

    def test_a_plan_without_summary_or_with_a_blocked_one_is_open(self):
        project = self.copy("gsd-core")
        summary = project / ".planning/phases/02-reporting/02-01-SUMMARY.md"
        self.edit(summary, "completed: 2026-12-27", "status: blocked\ncompleted: 2026-12-27")
        self.assertIn("E_TASK_OPEN", self.codes(project))
        summary.unlink()
        self.assertIn("E_TASK_OPEN", self.codes(project))

    def test_a_missing_or_undefined_test_is_reported(self):
        project = self.copy("openspec")
        path = project / "requirements.json"
        data = json.loads(path.read_text())
        data["requirements"]["Blank name fallback"]["required_tests"] = ["test_greet.NoSuchTests.test_nothing"]
        path.write_text(json.dumps(data))
        self.assertIn("E_NO_TEST", self.codes(project))

    def test_a_test_that_does_not_name_its_requirement_is_reported(self):
        project = self.copy("spec-kit")
        self.edit(project / "test_tempconv.py", "FR-002", "FR-0O2")
        self.assertIn("E_TEST_UNLINKED", self.codes(project))

    def test_a_missing_claim_is_no_evidence(self):
        project = self.copy("openspec")
        (project / "claims/blank-name-fallback.json").unlink()
        self.assertEqual(self.codes(project), ["E_NO_EVIDENCE"])

    def test_changed_code_makes_the_evidence_stale(self):
        project = self.copy("gsd-core")
        with (project / "report.py").open("a") as handle:
            handle.write("\n# changed after the passing run\n")
        problems = spec_trace.trace(project)[2]
        self.assertTrue(problems and all(code == "E_NO_EVIDENCE" and "E_STALE" in detail for code, detail in problems))

    def test_a_workflow_with_no_requirements_is_reported(self):
        project = self.copy("openspec")
        shutil.rmtree(project / "openspec")
        self.assertEqual(self.codes(project), ["E_NO_REQUIREMENTS"])

    def test_a_project_without_a_valid_profile_is_reported(self):
        project = self.copy("spec-kit")
        (project / "uag-profile.json").unlink()
        self.assertEqual(self.codes(project), ["E_PROFILE"])


class SpecKitFeatureTests(TraceCase):
    def test_without_feature_json_the_only_feature_is_used(self):
        project = self.copy("spec-kit")
        (project / ".specify/feature.json").unlink()
        self.assertEqual(list(spec_trace.trace(project)[1]), ["FR-001", "FR-002", "FR-003"])

    def test_without_feature_json_two_features_are_ambiguous(self):
        project = self.copy("spec-kit")
        (project / ".specify/feature.json").unlink()
        shutil.copytree(project / SPEC_KIT_FEATURE, project / "specs/002-other")
        self.assertIn("E_NO_REQUIREMENTS", self.codes(project))

    def test_a_feature_outside_the_project_is_refused(self):
        project = self.copy("spec-kit")
        shutil.copytree(project / SPEC_KIT_FEATURE, self.tmp / "elsewhere")  # a real specification, outside
        (project / ".specify/feature.json").write_text(json.dumps({"feature_directory": "../elsewhere"}))
        self.assertEqual(self.codes(project), ["E_NO_REQUIREMENTS"])


class CommandLineTests(TraceCase):
    def test_exit_codes(self):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(spec_trace.main(["check", "--project", str(ROOT / SAMPLES["openspec"][0])]), 0)
        self.assertIn("TRACED: 2 requirement(s)", out.getvalue())
        project = self.copy("openspec")
        (project / "claims/greeting-by-name.json").unlink()
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(spec_trace.main(["check", "--project", str(project), "--json"]), 1)
        self.assertEqual(json.loads(out.getvalue())["verdict"], "UNTRACED")
        with mock.patch.object(spec_trace.check_completion, "check", return_value=("BLOCKED", [("E_TOOL_UNAVAILABLE", "x")], None)), \
                contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(spec_trace.main(["check", "--project", str(ROOT / SAMPLES["openspec"][0])]), 2)
            self.assertEqual(spec_trace.main(["check", "--project", str(project)]), 1, "a missing claim is worse")
        self.assertTrue(out.getvalue().startswith("BLOCKED"))
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(spec_trace.main(["check", "--project", str(self.tmp / "absent")]), 2)


if __name__ == "__main__":
    unittest.main()
