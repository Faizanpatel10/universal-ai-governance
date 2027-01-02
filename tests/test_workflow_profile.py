"""Workflow selection: at most one specification workflow, and who owns each step. No network."""
import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import workflow_profile as wp  # noqa: E402


class ProfileTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.project = Path(tmp.name)

    def profile(self, workflows, superpowers=True, **extra):
        (self.project / wp.PROFILE).write_text(json.dumps(
            {"schema": wp.SCHEMA, "specification_workflows": workflows, "superpowers": superpowers, **extra}))

    def codes(self):
        return sorted({code for code, _ in wp.check(self.project)[1]})

    def test_one_workflow_is_valid_and_selected(self):
        for workflow in wp.WORKFLOWS:
            with self.subTest(workflow=workflow):
                self.profile([workflow])
                self.assertEqual(wp.check(self.project), (workflow, []))

    def test_selecting_none_is_valid(self):
        self.profile([])
        self.assertEqual(wp.check(self.project), (None, []))

    def test_two_or_three_workflows_conflict(self):
        for chosen in (["spec-kit", "openspec"], ["gsd-core", "spec-kit"], list(wp.WORKFLOWS)):
            with self.subTest(chosen=chosen):
                self.profile(chosen)
                selected, problems = wp.check(self.project)
                self.assertIsNone(selected)
                self.assertIn("E_CONFLICT", [code for code, _ in problems])

    def test_an_unknown_workflow_is_rejected(self):
        self.profile(["speckit"])
        self.assertEqual(self.codes(), ["E_UNKNOWN_WORKFLOW"])

    def test_files_of_a_workflow_that_is_not_selected_are_rejected(self):
        for marker, chosen in ((".planning", "openspec"), (".specify", "gsd-core"), ("openspec", "spec-kit"),
                               (".claude/skills/gsd-plan-phase", "openspec"),
                               (".agents/skills/openspec", "gsd-core")):
            with self.subTest(marker=marker), tempfile.TemporaryDirectory() as tmp:
                self.project = Path(tmp)
                (self.project / marker).mkdir(parents=True)
                self.profile([chosen])
                self.assertEqual(self.codes(), ["E_UNSELECTED_PRESENT"])

    def test_the_selected_workflows_own_files_are_allowed(self):
        (self.project / ".planning").mkdir()
        self.profile(["gsd-core"])
        self.assertEqual(self.codes(), [])

    def test_a_missing_or_malformed_profile_is_rejected(self):
        self.assertEqual(self.codes(), ["E_PROFILE"])
        for bad in ("{not json", json.dumps({"schema": "other"}),
                    json.dumps({"schema": wp.SCHEMA, "specification_workflows": "openspec", "superpowers": True}),
                    json.dumps({"schema": wp.SCHEMA, "specification_workflows": [], "superpowers": "yes"})):
            with self.subTest(bad=bad):
                (self.project / wp.PROFILE).write_text(bad)
                self.assertIn("E_PROFILE", self.codes())

    def test_the_command_line_exit_codes(self):
        self.profile(["spec-kit", "openspec"])
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(wp.main(["check", "--project", str(self.project)]), 1)
        self.assertIn("E_CONFLICT", out.getvalue())
        self.profile(["openspec"])
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(wp.main(["check", "--project", str(self.project)]), 0)
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(wp.main(["check", "--project", str(self.project / "absent")]), 2)

    def test_the_command_names_the_owners_that_the_profile_selects(self):
        def command(*options):
            with contextlib.redirect_stdout(io.StringIO()) as out:
                code = wp.main(["ownership", "--project", str(self.project), *options])
            return code, out.getvalue()
        for workflow in (*wp.WORKFLOWS, None):
            for superpowers in (True, False):
                with self.subTest(workflow=workflow, superpowers=superpowers):
                    self.profile([workflow] if workflow else [], superpowers)
                    code, out = command("--json")
                    data = json.loads(out)
                    self.assertEqual((code, data["verdict"], data["selected"]), (0, "VALID", workflow))
                    self.assertEqual(data["ownership"], wp.ownership(workflow, superpowers))
                    self.assertEqual(any(o.startswith("Superpowers ") for o in data["ownership"].values()), superpowers)
                    code, out = command()
                    self.assertEqual((code, [line.split("  ")[0] for line in out.splitlines()]), (0, list(wp.STEPS)))
                    for line, owner in zip(out.splitlines(), data["ownership"].values()):
                        self.assertTrue(line.endswith(f" {owner}"), line)
        self.profile(["openspec", "spec-kit"])
        code, out = command("--json")
        self.assertEqual((code, json.loads(out)["verdict"], json.loads(out)["ownership"]), (1, "REJECTED", None), "a rejected profile has no owners")


class OwnershipTests(unittest.TestCase):
    def test_the_selected_workflow_owns_specification_planning_and_verification(self):
        prefixes = {"spec-kit": "Spec Kit", "gsd-core": "GSD Core", "openspec": "OpenSpec"}
        for workflow, prefix in prefixes.items():
            owners = wp.ownership(workflow)
            for step in ("specification", "planning", "task tracking", "implementation"):
                with self.subTest(workflow=workflow, step=step):
                    self.assertTrue(owners[step].startswith(prefix), owners[step])
            self.assertTrue(owners["workflow verification"].lower().startswith(prefix.lower()))

    def test_superpowers_keeps_testing_and_debugging_and_uag_keeps_completion(self):
        for workflow in (*wp.WORKFLOWS, None):
            owners = wp.ownership(workflow)
            self.assertEqual(owners["test-first development"], "Superpowers test-driven-development")
            self.assertEqual(owners["debugging"], "Superpowers systematic-debugging")
            self.assertTrue(owners["completion claims"].startswith("UAG check_completion.py"))
            self.assertTrue(owners["traceability"].startswith("UAG spec_trace.py"))

    def test_gsd_core_not_superpowers_verifies_a_phase(self):
        self.assertIn("not Superpowers", wp.ownership("gsd-core")["workflow verification"])

    def test_superpowers_plans_only_when_no_workflow_is_selected(self):
        self.assertEqual(wp.ownership(None)["planning"], "Superpowers writing-plans")
        for workflow in wp.WORKFLOWS:
            self.assertNotIn("Superpowers", wp.ownership(workflow)["planning"])

    def test_without_superpowers_the_agent_follows_the_rules(self):
        self.assertEqual(wp.ownership("openspec", superpowers=False)["debugging"], "agent, under governance/RULES.md")

    def test_optional_superpowers_does_not_own_disabled_steps(self):
        for workflow in (*wp.WORKFLOWS, None):
            with self.subTest(workflow=workflow):
                disabled = wp.ownership(workflow, superpowers=False)
                enabled = wp.ownership(workflow, superpowers=True)
                self.assertEqual(disabled["completion claims"], "UAG check_completion.py")
                self.assertEqual(disabled["traceability"], "UAG spec_trace.py")
                self.assertTrue(enabled["completion claims"].endswith("is the instruction)"))
                for step in ("test-first development", "debugging"):
                    self.assertTrue(disabled[step].startswith("agent,"))
                    self.assertTrue(enabled[step].startswith("Superpowers "))
                for step in ("planning", "task tracking"):
                    if workflow is None:
                        self.assertTrue(disabled[step].startswith("agent,"))
                        self.assertTrue(enabled[step].startswith("Superpowers "))
                    else:
                        self.assertEqual(disabled[step], enabled[step])

    def test_every_step_has_one_owner(self):
        for workflow in (*wp.WORKFLOWS, None):
            self.assertEqual(list(wp.ownership(workflow)), list(wp.STEPS))


if __name__ == "__main__":
    unittest.main()
