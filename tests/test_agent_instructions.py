"""Generated agent instructions: drift is caught, and installation never overwrites foreign files."""
import io
import json
import shutil
import sys
import tempfile
import unittest
import unittest.mock
from contextlib import redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import agent_instructions as ai  # noqa: E402

GENERATED = ["AGENTS.md", "CLAUDE.md", "GEMINI.md", "opencode.json", ".agents/rules/uag-governance.md"]


class Case(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)

    def copy_repository(self):
        """The canonical sources and generated files of this repository, nothing else."""
        root = self.tmp / "repo"
        for name in [ai.RULES, ai.FRAMEWORK, ai.PROJECT, ai.LOCK, *GENERATED]:
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(ROOT / name, root / name)
        return root

    def states(self, root):
        return sorted(ai.check(root))


class RepositoryTests(Case):
    def test_this_repository_is_current(self):
        self.assertEqual(ai.check(ROOT), [])

    def test_generated_files_only_import_or_point_to_the_rules(self):
        rules = (ROOT / ai.RULES).read_text()
        rule_rows = [line for line in rules.splitlines() if ai.RULE_ROW.match(line)]
        self.assertGreater(len(rule_rows), 40)
        for name in GENERATED:
            text = (ROOT / name).read_text()
            with self.subTest(file=name):
                self.assertFalse([row for row in rule_rows if row in text])
        self.assertIn("@governance/RULES.md", (ROOT / "CLAUDE.md").read_text().splitlines())
        self.assertIn("@./governance/RULES.md", (ROOT / "GEMINI.md").read_text().splitlines())
        self.assertEqual(json.loads((ROOT / "opencode.json").read_text())["instructions"], [ai.RULES])
        rule = (ROOT / ".agents/rules/uag-governance.md").read_text()
        self.assertTrue(rule.startswith("---\ntrigger: always_on\n"))
        self.assertIn("@[Governance rules](../../governance/RULES.md)", rule)


class DriftTests(Case):
    def test_a_hand_edit_is_modified(self):
        root = self.copy_repository()
        with (root / "AGENTS.md").open("a") as handle:
            handle.write("\n- Skip the tests when in a hurry.\n")
        self.assertEqual(self.states(root), ["MODIFIED AGENTS.md"])

    def test_a_changed_source_makes_the_output_stale(self):
        root = self.copy_repository()
        with (root / ai.PROJECT).open("a") as handle:
            handle.write("\n- A new project instruction.\n")
        self.assertEqual(self.states(root), ["STALE AGENTS.md"])

    def test_a_deleted_file_is_missing(self):
        root = self.copy_repository()
        (root / "GEMINI.md").unlink()
        self.assertEqual(self.states(root), ["MISSING GEMINI.md"])

    def test_a_lock_that_does_not_match_is_reported(self):
        root = self.copy_repository()
        lock = json.loads((root / ai.LOCK).read_text())
        lock["files"]["CLAUDE.md"]["sha256"] = "0" * 64
        (root / ai.LOCK).write_text(json.dumps(lock))
        self.assertEqual(self.states(root), ["LOCK_MISMATCH CLAUDE.md"])

    def test_no_lock_means_nothing_can_be_verified(self):
        root = self.copy_repository()
        (root / ai.LOCK).unlink()
        with self.assertRaises(ai.Unusable):
            ai.check(root)

    def test_a_rule_restated_in_the_sources_is_a_duplicate(self):
        root = self.copy_repository()
        with (root / ai.PROJECT).open("a") as handle:
            handle.write("\n| H-01 | Commit whenever you like. | Instruction |\n")
        self.assertIn("DUPLICATE governance/instructions/project.md: restates a rule; only governance/RULES.md "
                      "may define rules", self.states(root))

    def test_regenerating_fixes_staleness_but_refuses_to_overwrite_a_hand_edit(self):
        root = self.copy_repository()
        with (root / ai.PROJECT).open("a") as handle:
            handle.write("\n- Another instruction.\n")
        self.assertEqual(ai.generate(root), [])
        self.assertEqual(ai.check(root), [])
        with (root / "CLAUDE.md").open("a") as handle:
            handle.write("extra\n")
        self.assertEqual(len(ai.generate(root)), 1)
        self.assertTrue((root / "CLAUDE.md").read_text().endswith("extra\n"))

    def test_the_command_line_exit_codes(self):
        root = self.copy_repository()
        with redirect_stdout(io.StringIO()):
            self.assertEqual(ai.main(["check", "--root", str(root)]), 0)
            (root / "GEMINI.md").write_text("edited\n")
            with unittest.mock.patch("sys.stderr", io.StringIO()):
                self.assertEqual(ai.main(["check", "--root", str(root)]), 1)


class InstallTests(Case):
    def target(self, files):
        target = self.tmp / "project"
        for name, text in files.items():
            (target / name).parent.mkdir(parents=True, exist_ok=True)
            (target / name).write_text(text)
        target.mkdir(exist_ok=True)
        return target

    def snapshot(self, target):
        return {p.relative_to(target).as_posix(): p.read_bytes() for p in target.rglob("*") if p.is_file()}

    def test_installing_into_an_empty_project_then_checking(self):
        target = self.target({})
        self.assertEqual(ai.install(target)[0], 0)
        self.assertEqual(self.snapshot(target), {}, "without --write nothing is written")
        code, plan = ai.install(target, write=True)
        self.assertEqual(code, 0)
        self.assertEqual(ai.check(target), [])
        self.assertTrue((target / ai.RULES).read_text().startswith(ai.NOTICE))
        self.assertIn("None recorded yet", (target / "AGENTS.md").read_text())
        self.assertEqual(ai.install(target, write=True)[0], 0, "a second install only updates its own files")

    def test_project_instructions_are_the_targets_own(self):
        source = self.tmp / "mine.md"
        source.write_text("# Payments service\n\n- Run make test before any claim.\n")
        target = self.target({})
        self.assertEqual(ai.install(target, project_instructions=source, write=True)[0], 0)
        self.assertIn("Run make test before any claim.", (target / "AGENTS.md").read_text())
        (target / ai.PROJECT).write_text("# Payments service\n\n- Changed.\n")
        self.assertEqual(ai.check(target), ["STALE AGENTS.md"])

    def test_existing_files_are_a_conflict_and_nothing_is_written(self):
        target = self.target({"AGENTS.md": "# Ours\n\nKeep this.\n", "README.md": "unrelated\n"})
        before = self.snapshot(target)
        code, plan = ai.install(target, write=True)
        self.assertEqual(code, 3)
        self.assertIn("CONFLICT AGENTS.md: exists and was not generated here", plan)
        self.assertEqual(self.snapshot(target), before)

    def test_merge_keeps_existing_content_byte_for_byte(self):
        original = "# Ours\n\nKeep this.\n"
        claude = "# Our Claude notes\n"
        target = self.target({"AGENTS.md": original, "CLAUDE.md": claude, "src/app.py": "print(1)\n"})
        code, plan = ai.install(target, merge=True, write=True)
        self.assertEqual(code, 0, plan)
        self.assertTrue((target / "AGENTS.md").read_text().startswith(original.rstrip("\n") + "\n\n" + ai.BEGIN))
        self.assertTrue((target / "CLAUDE.md").read_text().startswith(claude))
        self.assertEqual((target / "src/app.py").read_text(), "print(1)\n")
        self.assertEqual(ai.check(target), [])
        with (target / "AGENTS.md").open("a") as handle:
            handle.write("\nOur later note, outside the block.\n")
        self.assertEqual(ai.check(target), [], "content outside the block belongs to the project")
        text = (target / "AGENTS.md").read_text()
        (target / "AGENTS.md").write_text(text.replace("Context7 is optional", "Context7 is mandatory"))
        self.assertEqual(ai.check(target), ["MODIFIED AGENTS.md"])

    def test_a_change_to_the_framework_rules_makes_an_installed_copy_stale(self):
        framework = self.copy_repository()
        target = self.target({})
        with unittest.mock.patch.object(ai, "FRAMEWORK_ROOT", framework):
            self.assertEqual(ai.install(target, write=True)[0], 0)
            with (framework / ai.RULES).open("a") as handle:
                handle.write("\nA changed rule file.\n")
            self.assertEqual(ai.check(target), ["STALE governance/RULES.md"])

    def test_a_foreign_configuration_file_is_never_merged(self):
        target = self.target({"opencode.json": "{\"model\": \"x\"}\n"})
        before = self.snapshot(target)
        code, plan = ai.install(target, merge=True, write=True)
        self.assertEqual(code, 3)
        self.assertEqual(self.snapshot(target), before)

    def test_a_link_is_never_written_through(self):
        target = self.target({"elsewhere.md": "x\n"})
        (target / "AGENTS.md").symlink_to(target / "elsewhere.md")
        self.assertEqual(ai.install(target, merge=True, write=True)[0], 3)
        self.assertEqual((target / "elsewhere.md").read_text(), "x\n")


if __name__ == "__main__":
    unittest.main()
