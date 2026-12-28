"""The Phase 1B verifier: the ways its record could claim more than was shown.

Record tests use a small throwaway repository and labelled stand-in checks. The leftover and
capture tests use synthetic directories and log entries. The file check tests run the real
offline checks on a copy of this repository. Checks that need the upstreams, Claude Code, unshare
or the network are exercised by scripts/verify_phase1b.py itself.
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

import fixtures  # noqa: E402
import upstreams  # noqa: E402
import validate_inventory as vi  # noqa: E402
import verify_phase0 as vp  # noqa: E402
import verify_phase1b as v1b  # noqa: E402

PHASE1_MERGE = "b245f1b73cc9240a49bcc8406fef6225ae592176"


def git(cwd, *args):
    return subprocess.run(["git", "-c", "user.name=fixture", "-c", "user.email=fixture@localhost", *args],
                          cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


def stub_checks():
    checks = {name: lambda ctx: fixtures.result(exit_code=0) for name in v1b.CHECKS}
    checks["unit_tests"] = lambda ctx: fixtures.unit_tests(ctx.root)
    checks["fault_injection"] = lambda ctx: fixtures.fault_injection(ctx.root)
    checks[v1b.MANUAL_CHECK] = v1b.check_fresh_session
    checks["workflow_profile"] = lambda ctx: fixtures.result(exit_code=0)
    return checks


class RecordCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.root = self.tmp / "repo"
        self.root.mkdir()
        git(self.root, "init", "-q", "-b", "main")
        git(self.root, "commit", "-q", "--allow-empty", "-m", "start")
        self.checks = stub_checks()
        for name, value in (("CHECKS", self.checks), ("global_state", lambda: {"stub": "same"})):
            patcher = mock.patch.object(v1b, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        (self.root / "code.py").write_text("value = 1\n")
        (self.root / "tests").mkdir()
        (self.root / "tests/test_one.py").write_text("class T:\n    def test_a(self):\n        pass\n")
        for name in (v1b.CRITERIA, upstreams.LOCK):
            (self.root / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(ROOT / name, self.root / name)

    def verify(self, **overrides):
        self.checks.update(overrides)
        with contextlib.redirect_stdout(io.StringIO()):
            self.record = v1b.verify(self.root, self.tmp / "cache")
        return self.record

    def result(self, check):
        return next(r for r in self.record["results"] if r["check"] == check)

    def problems(self, root=None):
        return v1b.check_record(root or self.root)[0]

    def assert_problem(self, text, root=None):
        found = self.problems(root)
        self.assertTrue(any(text in p for p in found), found)


class VerdictTests(RecordCase):
    def test_the_best_result_is_partial_because_the_owners_check_is_open(self):
        record = self.verify()
        self.assertEqual((record["verdict"], record["summary"]), ("PARTIAL", {"PASS": 27, "NOT_RUN": 1}))
        self.assertEqual(self.problems(), [])
        self.assertIsNone(record["human_approval"])

    def test_a_crashing_workflow_check_is_blocked_not_passed(self):
        def crash(ctx):
            raise RuntimeError("GOV-04 is not in the cache")
        self.verify(gsd_core_recovery=crash)
        self.assertEqual(self.result("gsd_core_recovery")["status"], "BLOCKED")
        self.assertEqual(self.record["verdict"], "PARTIAL")

    def test_a_failed_check_fails_the_record(self):
        self.verify(install_uninstall=lambda ctx: fixtures.result("FAIL", exit_code=1, problems=["undocumented leftover"]))
        self.assertEqual(self.record["verdict"], "FAIL")
        self.assert_problem("P1B-AC13 is FAIL")

    def test_the_manual_check_cannot_be_recorded_as_passed(self):
        self.verify()
        self.result(v1b.MANUAL_CHECK)["status"] = "PASS"
        (self.root / v1b.RECORD).write_text(json.dumps(self.record))
        self.assert_problem("P1B-AC28 is manual")

    def test_reworded_criteria_fail(self):
        path = self.root / v1b.CRITERIA
        data = json.loads(path.read_text())
        data["criteria"][11]["description"] = "The marker may be sent."
        path.write_text(json.dumps(data))
        self.verify()
        self.assertEqual(self.record["verdict"], "FAIL")
        self.assertIn("wording differs", " ".join(self.record["results"][0]["details"]["problems"]))


class StoredRecordTests(RecordCase):
    def setUp(self):
        super().setUp()
        self.verify()

    def test_any_file_change_makes_it_stale(self):
        (self.root / "code.py").write_text("value = 2\n")
        self.assert_problem("STALE")

    def test_altered_or_extra_evidence_is_reported(self):
        stage = self.root / v1b.EVIDENCE / "registry/GOV-06-INTEGRATED.json"
        stage.write_text(stage.read_text().replace('"PASS"', '"FAIL"'))
        (self.root / v1b.EVIDENCE / "extra.json").write_text("{}")
        self.assert_problem("artifact missing or altered")
        self.assert_problem("evidence file not in the record")

    def test_the_phase_1a_evidence_directory_is_not_this_phases(self):
        (self.root / "verification/evidence/phase-1a").mkdir(parents=True)
        (self.root / "verification/evidence/phase-1a/record.json").write_text("{}")
        self.assert_problem("STALE")

    def test_after_commit_and_merge_the_record_stays_usable(self):
        git(self.root, "checkout", "-q", "-b", "work")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "-m", "work")
        self.assertEqual(self.problems(), [])
        clone = self.tmp / "clone"
        git(self.tmp, "clone", "-q", str(self.root), str(clone))
        self.assertEqual(self.problems(clone), [])


class StageEvidenceTests(RecordCase):
    def test_a_new_integration_is_only_as_good_as_its_worst_check(self):
        self.verify(install_uninstall=lambda ctx: fixtures.result("FAIL", exit_code=1))
        stage = json.loads((self.root / v1b.EVIDENCE / "registry/GOV-04-INTEGRATED.json").read_text())
        self.assertEqual(stage["status"], "FAIL")
        planned = json.loads((self.root / v1b.EVIDENCE / "registry/GOV-04-PLANNED.json").read_text())
        self.assertEqual(planned["status"], "PASS")

    def test_every_integration_has_all_four_stages(self):
        for label in v1b.INTEGRATED:
            for stage in ("RESEARCHED", "PLANNED", "CONFIGURED", "INTEGRATED"):
                self.assertIn(f"{v1b.EVIDENCE}/registry/{label}-{stage}.json", v1b.STAGE_FILES)


class LeftoverTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        (self.base / "app.py").write_text("theirs\n")

    def compare(self, patterns):
        steps = v1b.Steps(v1b.Context(self.base))
        left, lost = v1b.changes(self.before, v1b.snapshot(self.base))
        v1b.compare(steps, "fixture", "project", left, patterns)
        return steps.problems, lost

    def test_documented_leftovers_pass_and_anything_else_fails(self):
        self.before = v1b.snapshot(self.base)
        (self.base / ".tool/cache").mkdir(parents=True)
        (self.base / ".tool/cache/copy.txt").write_text("x")
        (self.base / ".tool/empty").mkdir()
        self.assertEqual(self.compare([".tool/cache/**", ".tool/empty"]), ([], []))
        problems, _ = self.compare([".tool/cache/**"])
        self.assertTrue(any("undocumented project leftovers: ['.tool/empty']" in p for p in problems), problems)

    def test_a_documented_leftover_that_did_not_occur_fails(self):
        self.before = v1b.snapshot(self.base)
        problems, _ = self.compare([".tool/settings.json"])
        self.assertTrue(any("did not occur" in p for p in problems), problems)

    def test_a_changed_or_deleted_file_is_noticed(self):
        self.before = v1b.snapshot(self.base)
        (self.base / "app.py").write_text("changed\n")
        problems, _ = self.compare([])
        self.assertTrue(any("app.py" in p for p in problems), problems)
        (self.base / "app.py").unlink()
        self.assertEqual(self.compare([])[1], ["app.py"])

    def test_links_are_recorded_as_links_and_git_is_ignored(self):
        (self.base / ".git").mkdir()
        (self.base / ".git/HEAD").write_text("ref\n")
        os.symlink("../elsewhere", self.base / "link")
        found = v1b.snapshot(self.base)
        self.assertEqual(found["link"], "link:../elsewhere")
        self.assertNotIn(".git", found)
        self.assertNotIn(".git/HEAD", found)

    def test_each_integration_readme_documents_its_leftovers(self):
        expected = {"superpowers": ("home", ".claude/plugins/cache/superpowers-dev/**"),
                    "spec-kit": ("project", ".specify/**"),
                    "gsd-core": ("project", ".claude/settings.local.json"),
                    "openspec": ("home", ".local/share/openspec/projects.json")}
        for folder, (where, pattern) in expected.items():
            with self.subTest(folder=folder):
                self.assertIn(pattern, v1b.documented(ROOT, folder)[where])


class CaptureTests(unittest.TestCase):
    def test_local_processes_are_not_destinations_but_npm_is(self):
        self.assertIsNone(v1b.destination({"kind": "spawn", "command": "/usr/bin/node worker.js"}))
        self.assertEqual(v1b.destination({"kind": "spawn", "command": "npm view @opengsd/gsd-core version"}),
                         "spawn npm view @opengsd/gsd-core version")
        self.assertEqual(v1b.destination({"kind": "fetch", "method": "POST", "url": "https://edge.openspec.dev/batch/"}),
                         "fetch POST https://edge.openspec.dev/batch/")
        self.assertEqual(v1b.destination({"kind": "dns", "host": "api.github.com"}), "dns api.github.com")

    def test_each_expected_destination_is_allowed(self):
        for label, expected in v1b.EXPECTED_DESTINATIONS.items():
            self.assertLessEqual(expected, v1b.ALLOWED_DESTINATIONS[label])


class RealCheckTests(unittest.TestCase):
    """Each offline check passes on a copy of this repository, then fails when one thing is broken."""

    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.template = Path(tmp.name) / "repo"
        shutil.copytree(ROOT, cls.template, ignore=shutil.ignore_patterns("__pycache__", "hooks"))
        # These checks describe Phase 1, so the copy holds exactly the Phase 1 merge, whatever the real
        # checkout holds; later phases are checked by their own verifier.
        git(cls.template, "checkout", "-q", "--force", "--detach", PHASE1_MERGE)
        git(cls.template, "clean", "-q", "-f", "-d")
        shutil.rmtree(cls.template / v1b.EVIDENCE, ignore_errors=True)
        passed = [{"requirement_id": "stub", "check": name, "status": "PASS"} for name in v1b.CHECKS]
        v1b.write_stage_evidence(v1b.Context(cls.template), passed, "stand-in")

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.root = self.tmp / "repo"
        shutil.copytree(self.template, self.root)
        self.ctx = v1b.Context(self.root, tmp=self.tmp / "scratch")
        self.ctx.tmp.mkdir()

    def edit(self, name, old, new):
        path = self.root / name
        text = path.read_text(encoding="utf-8")
        self.assertIn(old, text)
        path.write_text(text.replace(old, new, 1), encoding="utf-8")

    def edit_entry(self, label, **changes):
        path = self.root / vp.REGISTRY
        data = json.loads(path.read_text(encoding="utf-8"))
        next(e for e in data["repositories"] if e["id"] == label).update(changes)
        path.write_text(json.dumps(data), encoding="utf-8")

    def assert_breaks(self, check, breaker, reason):
        before = check(self.ctx)
        self.assertEqual(before["status"], "PASS", before["details"])
        breaker()
        after = check(self.ctx)
        self.assertEqual((after["status"], after["exit_code"]), ("FAIL", 1))
        self.assertTrue(any(reason in p for p in after["details"]["problems"]), after["details"]["problems"])

    def test_claiming_verified_is_rejected(self):
        self.assert_breaks(v1b.check_registry_accurate, lambda: self.edit_entry("GOV-04", integration_status="VERIFIED"),
                           "GOV-04: Phase 1 may claim INTEGRATED and NOT_RUN")

    def test_a_repository_outside_phase_1_may_claim_nothing(self):
        self.assert_breaks(v1b.check_registry_accurate, lambda: self.edit_entry("TEST-07", version_pin="1.0.0"),
                           "TEST-07: not part of Phase 1")

    def test_citing_phase_1a_evidence_is_rejected(self):
        self.assert_breaks(v1b.check_registry_accurate,
                           lambda: self.edit(vp.REGISTRY, "phase-1b/registry/GOV-03-RESEARCHED", "phase-1a/registry/GOV-03-RESEARCHED"),
                           "GOV-03: cites other evidence")

    def test_an_undated_finding_for_a_new_integration_is_rejected(self):
        self.assert_breaks(v1b.check_research_recorded,
                           lambda: self.edit(vp.REGISTRY, '"overlap": "2026-12-27: alternative to Spec Kit (GOV-02)',
                                             '"overlap": "alternative to Spec Kit (GOV-02)'),
                           "GOV-04: no dated finding for overlap")

    def test_a_readme_that_omits_the_pinned_commit_is_rejected(self):
        self.assert_breaks(v1b.check_research_recorded,
                           lambda: self.edit(f"{v1b.INTEGRATIONS}/gsd-core/README.md",
                                             "commit `c155d2a20a4fab25fece28eb36655259b918cd8d`", "commit `c155d2a`"),
                           "gsd-core/README.md does not state 'c155d2a20a4fab25fece28eb36655259b918cd8d'")

    def test_a_sample_that_selects_two_workflows_is_rejected(self):
        self.assert_breaks(v1b.check_workflow_profile,
                           lambda: self.edit("examples/spec-kit-demo/uag-profile.json", '["spec-kit"]', '["spec-kit", "openspec"]'),
                           "examples/spec-kit-demo: REJECTED")

    def test_an_unapproved_commit_is_noticed(self):
        """The remote is a stand-in answer, so no network is used."""
        merge = v1b.PHASE1A_MERGE
        refs = {"HEAD": merge, "refs/heads/main": merge,
                f"refs/heads/{vp.WORK_BRANCH}": git(self.root, "rev-parse", f"{v1b.p1a.PHASE0_MERGE}^2"),
                f"refs/heads/{v1b.p1a.WORK_BRANCH}": git(self.root, "rev-parse", f"{merge}^2")}
        answer = subprocess.CompletedProcess([], 0, "".join(f"{c}\t{r}\n" for r, c in refs.items()), "")
        git(self.root, "checkout", "-q", "-f", "-B", v1b.WORK_BRANCH, merge)
        git(self.root, "branch", "-q", "-f", "main", merge)
        for ref in git(self.root, "for-each-ref", "--format=%(refname)").split():
            if ref not in ("refs/heads/main", f"refs/heads/{v1b.WORK_BRANCH}"):
                git(self.root, "update-ref", "--no-deref", "-d", ref)
        git(self.root, "remote", "set-url", "origin", vp.REMOTE_URL)
        with mock.patch.object(vp, "run", return_value=answer):
            with mock.patch.object(vp, "git", side_effect=lambda root, *args: git(root, *args) + "\n"):
                self.assert_breaks(v1b.check_repository_state,
                                   lambda: git(self.root, "commit", "-q", "--allow-empty", "-m", "unapproved"),
                                   "1 commit(s) beyond the Phase 1A merge")

    def test_a_change_where_a_tool_writes_by_default_is_noticed(self):
        self.ctx.global_before = {"~/.agents": "a", "~/.local/share/openspec": "b"}
        with mock.patch.object(v1b, "global_state", lambda: {"~/.agents": "a", "~/.local/share/openspec": "changed"}):
            result = v1b.check_global_config_unchanged(self.ctx)
        self.assertEqual(result["details"].get("problems"), ["changed during the run: ~/.local/share/openspec"])

    def test_global_state_covers_where_the_new_tools_write(self):
        with mock.patch.object(v1b.p1a, "global_state", lambda: {}):
            names = set(v1b.global_state())
        self.assertLessEqual({"~/.agents", "~/.config/openspec", "~/.local/share/openspec", "~/.claude/gsd-core"}, names)


class CommandLineTests(unittest.TestCase):
    def test_the_cache_must_be_given_and_outside_the_repository(self):
        for argv in ([], ["--cache", str(ROOT / "cache")]):
            with self.subTest(argv=argv), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(v1b.main(argv), 2)

    def test_every_criterion_has_a_check_and_every_check_a_criterion(self):
        self.assertEqual(sorted(v1b.REQUIRED_CRITERIA.values()), sorted(v1b.CHECKS))
        self.assertEqual(v1b.criteria_problems(vi.load(ROOT / v1b.CRITERIA)["criteria"]), [])

    def test_every_roadmap_criterion_is_mapped_or_explained(self):
        data = vi.load(ROOT / v1b.CRITERIA)
        mapped = {n for c in data["criteria"] for n in c["roadmap"]}
        self.assertEqual(mapped | {int(n) for n in data["roadmap_criteria_not_covered"]}, set(range(1, 16)))

    def test_historical_files_include_both_earlier_verifiers(self):
        for name in ("scripts/verify_phase0.py", "scripts/verify_phase1a.py", "verification/evidence/phase-1a"):
            self.assertIn(name, v1b.HISTORICAL_FILES)


if __name__ == "__main__":
    unittest.main()
