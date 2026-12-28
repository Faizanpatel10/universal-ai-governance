"""The Phase 1A verifier: the ways its record could claim more than was shown.

The record tests use a small throwaway repository and labelled stand-in checks. The file check
tests run the real offline checks on a copy of this repository. The checks that need the real
upstreams, Claude Code or the network are exercised by scripts/verify_phase1a.py itself.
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

import fixtures  # noqa: E402
import upstreams  # noqa: E402
import validate_inventory as vi  # noqa: E402
import verify_phase0 as vp  # noqa: E402
import verify_phase1a as v1  # noqa: E402

PHASE1A_MERGE = "5790ccb33755e5d466ee7d8c14d6a76de53e69ab"


def git(cwd, *args):
    return subprocess.run(["git", "-c", "user.name=fixture", "-c", "user.email=fixture@localhost", *args],
                          cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


def stub_checks():
    """Passing stand-ins for every check but the manual one, which stays real."""
    checks = {name: lambda ctx: fixtures.result(exit_code=0) for name in v1.CHECKS}
    checks["unit_tests"] = lambda ctx: fixtures.unit_tests(ctx.root)
    checks["fault_injection"] = lambda ctx: fixtures.fault_injection(ctx.root)
    checks[v1.MANUAL_CHECK] = v1.check_fresh_session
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
            patcher = mock.patch.object(v1, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.put("code.py", "value = 1\n")
        self.put("tests/test_one.py", "class T:\n    def test_a(self):\n        pass\n")
        for name in (v1.CRITERIA, upstreams.LOCK):
            self.put(name, (ROOT / name).read_text(encoding="utf-8"))

    def put(self, name, text, root=None):
        path = (root or self.root) / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def verify(self, **overrides):
        self.checks.update(overrides)
        with contextlib.redirect_stdout(io.StringIO()):
            self.record = v1.verify(self.root, self.tmp / "cache")
        return self.record

    def result(self, check):
        return next(r for r in self.record["results"] if r["check"] == check)

    def save(self):
        self.put(v1.RECORD, json.dumps(self.record))

    def problems(self, root=None):
        return v1.check_record(root or self.root)[0]

    def assert_problem(self, text, root=None):
        found = self.problems(root)
        self.assertTrue(any(text in p for p in found), found)


class VerdictTests(RecordCase):
    def test_the_best_result_is_partial_because_the_owners_check_is_open(self):
        record = self.verify()
        self.assertEqual(record["summary"], {"PASS": 18, "NOT_RUN": 1})
        self.assertEqual((record["verdict"], v1.exit_code(record["results"])), ("PARTIAL", 3))
        self.assertIsNone(record["human_approval"])
        self.assertEqual(self.problems(), [])

    def test_exit_codes_follow_the_statuses(self):
        for statuses, code in ((["PASS"], 0), (["PASS", "BLOCKED"], 3), (["PASS", "NOT_RUN"], 3),
                               (["BLOCKED", "FAIL"], 1), ([], 1)):
            with self.subTest(statuses=statuses):
                self.assertEqual(v1.exit_code([{"status": s} for s in statuses]), code)

    def test_a_crashing_check_is_blocked_not_passed(self):
        def crash(ctx):
            raise RuntimeError("no network")
        self.verify(context7_lookup=crash)
        self.assertEqual(self.result("context7_lookup")["status"], "BLOCKED")

    def test_files_changed_during_the_run_fail_it(self):
        def meddle(ctx):
            (ctx.root / "code.py").write_text("value = 2\n")
            return fixtures.result(exit_code=0)
        self.assertEqual(self.verify(licensing=meddle)["verdict"], "FAIL")

    def test_a_secret_in_the_details_is_withheld_and_fails(self):
        value = vp.canaries()["github-token"]
        self.verify(licensing=lambda ctx: fixtures.result(exit_code=0, note=value))
        self.assertEqual(self.result("licensing")["status"], "FAIL")
        self.assertNotIn(value, (self.root / v1.RECORD).read_text())

    def test_reworded_or_dropped_criteria_fail(self):
        criteria = json.loads((self.root / v1.CRITERIA).read_text())
        reworded = json.loads(json.dumps(criteria))
        reworded["criteria"][4]["description"] = "Something easier."
        dropped = dict(criteria, criteria=criteria["criteria"][:-1])
        for label, changed in (("reworded", reworded), ("dropped", dropped)):
            with self.subTest(case=label):
                self.put(v1.CRITERIA, json.dumps(changed))
                self.assertEqual(self.verify()["verdict"], "FAIL")


class StageEvidenceTests(RecordCase):
    def stage(self, name):
        return json.loads((self.root / v1.EVIDENCE / "registry" / f"{name}.json").read_text())

    def test_a_claimed_status_is_only_as_good_as_its_worst_check(self):
        self.verify(completion_gate=lambda ctx: fixtures.result("FAIL", exit_code=1),
                    context7_lookup=lambda ctx: fixtures.result("BLOCKED"))
        self.assertEqual((self.stage("GOV-01-INTEGRATED")["status"], self.stage("GOV-01-INTEGRATED")["exit_code"]), ("FAIL", 1))
        self.assertEqual((self.stage("GOV-03-INTEGRATED")["status"], self.stage("GOV-03-INTEGRATED")["exit_code"]), ("BLOCKED", 3))
        self.assertEqual(self.stage("GOV-05-INTEGRATED")["status"], "PASS")

    def test_a_check_that_was_not_run_supports_nothing(self):
        v1.write_stage_evidence(v1.Context(self.root), [], "digest")
        self.assertEqual({self.stage(Path(f).stem)["status"] for f in v1.STAGE_FILES}, {"NOT_RUN"})


class StoredRecordTests(RecordCase):
    def setUp(self):
        super().setUp()
        self.verify()

    def test_any_file_change_makes_it_stale(self):
        for name in ("code.py", "new_file.py"):
            with self.subTest(file=name):
                self.verify()
                self.put(name, "changed = True\n")
                self.assert_problem("STALE")

    def test_altered_missing_or_extra_evidence_is_reported(self):
        stage = v1.STAGE_FILES[0]
        text = (self.root / stage).read_text()
        self.put(stage, text + "\n")
        self.assert_problem("artifact missing or altered")
        (self.root / stage).unlink()
        self.assert_problem("artifact missing or altered")
        self.put(stage, text)
        self.put(f"{v1.EVIDENCE}/extra.json", "{}\n")
        self.assert_problem("evidence file not in the record")

    def test_a_required_artifact_cannot_be_dropped_from_the_record(self):
        (self.root / v1.STAGE_FILES[0]).unlink()
        del self.record["artifacts"][v1.STAGE_FILES[0]]
        self.save()
        self.assert_problem("required artifact not in the record")

    def test_the_manual_check_cannot_be_recorded_as_passed(self):
        self.result(v1.MANUAL_CHECK).update(status="PASS", exit_code=0)
        self.record.update(verdict="VERIFIED_PASS", summary={"PASS": 19})
        self.save()
        self.assert_problem("is manual, but recorded as PASS")

    def test_a_pass_that_contradicts_itself_is_reported(self):
        self.result("licensing")["exit_code"] = 1
        self.result("upstream_pins")["details"]["problems"] = ["something"]
        self.save()
        self.assert_problem("P1A-AC13 is PASS but its exit code is 1")
        self.assert_problem("P1A-AC04 is PASS but lists problems")

    def test_an_edited_verdict_summary_or_coverage_is_reported(self):
        self.record.update(verdict="VERIFIED_PASS", summary={"PASS": 19})
        self.record["results"].pop(2)
        self.save()
        for text in ("verdict does not follow", "summary does not follow", "exactly the required criteria"):
            self.assert_problem(text)

    def test_a_stored_failure_is_not_usable(self):
        self.verify(licensing=lambda ctx: fixtures.result("FAIL", exit_code=1))
        self.assert_problem("P1A-AC13 is FAIL")

    def test_a_log_that_does_not_support_the_result_is_reported(self):
        name = f"{v1.EVIDENCE}/logs/unit_tests.log"
        self.put(name, fixtures.unit_log(7))
        self.record["artifacts"][name] = vp.sha256_file(self.root / name)
        self.save()
        self.assert_problem("the log does not support the recorded result")

    def test_checks_that_depend_only_on_files_are_repeated(self):
        self.checks["registry_accurate"] = lambda ctx: fixtures.result("FAIL", exit_code=1)
        self.assert_problem("P1A-AC14 is FAIL when repeated")

    def test_a_missing_record_is_not_usable(self):
        (self.root / v1.RECORD).unlink()
        self.assertTrue(self.problems())


class CommitLifecycleTests(RecordCase):
    """Roadmap criterion 14: before a commit, after it, after a merge and in a fresh clone."""

    def setUp(self):
        super().setUp()
        git(self.root, "checkout", "-q", "-b", "work")
        self.verify()

    def commit(self):
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "-m", "work")

    def merge(self):
        git(self.root, "checkout", "-q", "main")
        git(self.root, "merge", "-q", "--no-ff", "-m", "merge", "work")

    def clone(self):
        clone = self.tmp / "clone"
        git(self.tmp, "clone", "-q", str(self.root), str(clone))
        return clone

    def test_the_record_stays_usable_after_commit_merge_and_clone(self):
        self.assertEqual(self.problems(), [])
        self.commit()
        self.assertEqual(self.problems(), [])
        self.merge()
        self.assertEqual(self.problems(), [])
        self.assertEqual(self.problems(self.clone()), [])

    def test_changed_content_is_stale_at_each_point(self):
        self.commit()
        self.put("code.py", "value = 2\n")
        self.assert_problem("STALE")
        self.commit()
        self.assert_problem("HEAD does not hold the verified files")
        self.merge()
        self.assert_problem("HEAD does not hold the verified files")
        self.assert_problem("STALE", self.clone())

    def test_evidence_replaced_after_a_commit_is_reported(self):
        self.commit()
        self.record["finished_at"] = "2030-01-01T00:00:00+00:00"
        self.save()
        self.assert_problem("not the evidence committed at HEAD")


class RealCheckTests(unittest.TestCase):
    """Each offline check passes on a copy of this repository, then fails when one thing is broken."""

    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.template = Path(tmp.name) / "repo"
        shutil.copytree(ROOT, cls.template, ignore=shutil.ignore_patterns("__pycache__", "hooks"))
        # These checks describe Phase 1A, so the copy holds exactly the Phase 1A merge, whatever the real
        # checkout holds; later phases are checked by their own verifier.
        git(cls.template, "checkout", "-q", "--force", "--detach", PHASE1A_MERGE)
        git(cls.template, "clean", "-q", "-f", "-d")
        shutil.rmtree(cls.template / v1.EVIDENCE, ignore_errors=True)
        git(cls.template, "checkout", "-q", v1.PHASE0_MERGE, "--", vp.EVIDENCE)  # fault_inject.py leaves it out
        passed = [{"requirement_id": "stub", "check": name, "status": "PASS"} for name in v1.CHECKS]
        v1.write_stage_evidence(v1.Context(cls.template), passed, "stand-in")

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.root = self.tmp / "repo"
        shutil.copytree(self.template, self.root)
        self.ctx = v1.Context(self.root, tmp=self.tmp)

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
        self.assert_breaks(v1.check_registry_accurate, lambda: self.edit_entry("GOV-01", integration_status="VERIFIED"),
                           "may claim INTEGRATED and NOT_RUN")

    def test_claiming_a_phase_1b_integration_is_rejected(self):
        self.assert_breaks(v1.check_registry_accurate, lambda: self.edit_entry("GOV-04", version_pin="1.0.0"),
                           "GOV-04: not part of Phase 1A")

    def test_a_version_that_differs_from_the_lock_is_rejected(self):
        self.assert_breaks(v1.check_registry_accurate, lambda: self.edit(vp.REGISTRY, "context7-mcp 4.9.20", "context7-mcp 4.9.21"),
                           "GOV-03: version_pin differs from the lock")

    def test_an_undated_finding_is_rejected(self):
        self.assert_breaks(v1.check_research_recorded,
                           lambda: self.edit(vp.REGISTRY, '"overlap": "2026-12-26: overlaps', '"overlap": "overlaps'),
                           "GOV-01: no dated finding for overlap")

    def test_an_untested_agent_labelled_tested_is_rejected(self):
        self.assert_breaks(v1.check_agent_compatibility,
                           lambda: self.edit(f"{v1.INTEGRATIONS}/agents-md/README.md", "| OpenAI Codex | Documented |", "| OpenAI Codex | Tested |"),
                           "OpenAI Codex is labelled Tested")

    def test_a_missing_import_is_rejected(self):
        self.assert_breaks(v1.check_agent_compatibility, lambda: self.edit("CLAUDE.md", "@governance/RULES.md\n", ""),
                           "CLAUDE.md lacks an import")

    def test_a_broken_phase0_guarantee_is_rejected(self):
        self.assert_breaks(v1.check_phase0_guarantees,
                           lambda: self.edit("governance/RULES.md", "Never fabricate facts.", "Anything is allowed."),
                           "governance_documents is FAIL")

    def test_an_unapproved_commit_is_noticed(self):
        """The remote is a stand-in answer, so no network is used."""
        parent = git(self.root, "rev-parse", f"{v1.PHASE0_MERGE}^2")
        listed = "".join(f"{commit}\t{ref}\n" for commit, ref in (
            (v1.PHASE0_MERGE, "HEAD"), (v1.PHASE0_MERGE, "refs/heads/main"), (parent, f"refs/heads/{vp.WORK_BRANCH}")))
        answer = subprocess.CompletedProcess([], 0, listed, "")
        git(self.root, "checkout", "-q", "-f", "-B", v1.WORK_BRANCH, v1.PHASE0_MERGE)
        git(self.root, "branch", "-q", "-f", "main", v1.PHASE0_MERGE)
        for ref in git(self.root, "for-each-ref", "--format=%(refname)").split():
            if ref not in ("refs/heads/main", f"refs/heads/{v1.WORK_BRANCH}"):
                git(self.root, "update-ref", "--no-deref", "-d", ref)
        git(self.root, "remote", "set-url", "origin", vp.REMOTE_URL)
        with mock.patch.object(vp, "run", return_value=answer):
            with mock.patch.object(vp, "git", side_effect=lambda root, *args: git(root, *args) + "\n"):
                self.assert_breaks(v1.check_repository_state,
                                   lambda: git(self.root, "commit", "-q", "--allow-empty", "-m", "unapproved"),
                                   "1 commit(s) beyond the Phase 0 merge")

    def test_a_changed_global_file_is_noticed(self):
        self.ctx.global_before = {"~/.npmrc": "a", "~/.gitconfig": "b"}
        with mock.patch.object(v1, "global_state", lambda: {"~/.npmrc": "a", "~/.gitconfig": "changed"}):
            result = v1.check_global_config_unchanged(self.ctx)
        self.assertEqual(result["details"].get("problems"), ["changed during the run: ~/.gitconfig"])


class CommandLineTests(unittest.TestCase):
    def test_the_cache_must_be_given_and_outside_the_repository(self):
        for argv in ([], ["--cache", str(ROOT / "cache")]):
            with self.subTest(argv=argv), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(v1.main(argv), 2)

    def test_every_criterion_has_a_check_and_every_check_a_criterion(self):
        self.assertEqual(sorted(v1.REQUIRED_CRITERIA.values()), sorted(v1.CHECKS))
        self.assertEqual(v1.criteria_problems(vi.load(ROOT / v1.CRITERIA)["criteria"]), [])


if __name__ == "__main__":
    unittest.main()
