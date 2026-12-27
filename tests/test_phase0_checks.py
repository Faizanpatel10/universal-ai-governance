"""Each Phase 0 check must be able to fail.

Every test works on a throwaway copy of the repository (including its Git
directory), shows the check passing, breaks one thing and shows it failing.
The "remote" is a local bare repository, so no network is used.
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
import verify_phase0 as vp  # noqa: E402


def run_git(cwd, *args):
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout


# These tests judge the Phase 0 checks against the files they were written for: the approved
# Phase 0 merge. Later phases change the registry and documents on purpose; they have their own
# verifier, which reruns the Phase 0 checks that still apply on the current files.
PHASE0_MERGE = "3bffb7ea339af3cc38265ac56d28afd7c89603e1"


def restore_phase0_content(root):
    """Make a copy's working tree exactly the Phase 0 merge, whatever the real checkout holds."""
    run_git(root, "checkout", "-q", "--force", "--detach", PHASE0_MERGE)
    run_git(root, "clean", "-q", "-d", "--force")
    shutil.rmtree(root / "verification" / "evidence", ignore_errors=True)


def normalize_git_state(root):
    """Give a copy the pre-review state, whatever the real checkout looks like."""
    run_git(root, "reset", "-q", "--mixed", vp.BASELINE_COMMIT)
    run_git(root, "checkout", "-q", "-B", vp.WORK_BRANCH)
    run_git(root, "branch", "-q", "-f", "main", vp.BASELINE_COMMIT)
    for ref in run_git(root, "for-each-ref", "--format=%(refname)").split():
        if ref not in ("refs/heads/main", f"refs/heads/{vp.WORK_BRANCH}"):
            run_git(root, "update-ref", "--no-deref", "-d", ref)
    for name in run_git(root, "remote").split():
        run_git(root, "remote", "remove", name)
    run_git(root, "remote", "add", "origin", vp.REMOTE_URL)


class CopyCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        """Prepare one copy per class. Each test then works on its own copy of that."""
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.template = Path(tmp.name) / "repo"
        shutil.copytree(ROOT, cls.template, ignore=shutil.ignore_patterns("__pycache__", "evidence", "hooks"))
        restore_phase0_content(cls.template)
        normalize_git_state(cls.template)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.root = self.tmp / "repo"
        shutil.copytree(self.template, self.root)

    def commit(self, message="fixture"):
        self.git("-c", "user.name=fixture", "-c", "user.email=fixture@localhost",
                 "commit", "-q", "--allow-empty", "-m", message)

    def git(self, *args, cwd=None):
        run_git(cwd or self.root, *args)

    def edit(self, name, old, new):
        path = self.root / name
        text = path.read_text(encoding="utf-8")
        self.assertIn(old, text, f"fixture no longer matches {name}")
        path.write_text(text.replace(old, new, 1), encoding="utf-8")

    def append(self, name, text):
        with (self.root / name).open("a", encoding="utf-8") as handle:
            handle.write(text)

    def status(self, check):
        return check(self.root)["status"]

    def assert_breaks(self, check, breaker):
        self.assertEqual(self.status(check), "PASS", check(self.root)["details"])
        breaker()
        self.assertEqual(self.status(check), "FAIL")


class RecordCase(CopyCase):
    """Runs verify() with stand-in checks, so the writer and the reader of a record must agree."""

    def setUp(self):
        super().setUp()
        self.write(vp.SNAPSHOT, "{}\n")
        self.checks = fixtures.stub_checks()
        patcher = mock.patch.object(vp, "CHECKS", self.checks)
        patcher.start()
        self.addCleanup(patcher.stop)

    def write(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    def verify(self, **overrides):
        self.checks.update(overrides)
        return vp.verify(self.root)

    def save(self, record):
        self.write(vp.RECORD, json.dumps(record))

    def problems(self):
        return vp.check_record(self.root)

    def assert_problem(self, text):
        found = self.problems()
        self.assertTrue(any(text in p for p in found), found)


class FileCheckTests(CopyCase):
    def test_changed_license_fails(self):
        self.assert_breaks(vp.check_license_preserved, lambda: self.append("LICENSE", "extra\n"))

    def test_deleted_baseline_file_fails(self):
        self.assert_breaks(vp.check_existing_files_preserved, (self.root / "LICENSE").unlink)

    def test_rewritten_readme_fails(self):
        self.assert_breaks(vp.check_existing_files_preserved,
                           lambda: (self.root / "README.md").write_text("# New\n"))

    def test_trailing_whitespace_in_untracked_file_fails(self):
        self.assert_breaks(vp.check_diff_clean,
                           lambda: (self.root / "new.md").write_text("trailing   \n"))

    def test_conflict_marker_in_tracked_file_fails(self):
        self.assert_breaks(vp.check_diff_clean,
                           lambda: self.append("README.md", "<" * 7 + " ours\n"))

    def test_planted_secret_fails(self):
        value = vp.canaries()["github-token"]
        self.assert_breaks(vp.check_secret_scan,
                           lambda: (self.root / "notes.txt").write_text(value + "\n"))

    def test_broken_registry_fails(self):
        self.assert_breaks(
            vp.check_registry_valid,
            lambda: self.edit("governance/upstream-registry.json", '"INVENTORIED"', '"VERIFIED"'))

    def test_group_readme_drift_fails(self):
        self.assert_breaks(
            vp.check_group_directories,
            lambda: self.edit("01-ai-governance/README.md", "obra/superpowers", "example/other"))

    def test_missing_or_altered_group_readme_row_fails(self):
        name = "01-ai-governance/README.md"
        row = next(line for line in (self.root / name).read_text().splitlines() if line.startswith("| GOV-06 | ["))
        for changed in ("", row.replace("| MIT |", "| Apache-2.0 |"), row.replace("[OpenSpec]", "[Other]")):
            with self.subTest(row=changed):
                shutil.copy(self.template / name, self.root / name)
                self.assert_breaks(vp.check_group_directories, lambda: self.edit(name, row, changed))

    def test_missing_group_readme_fails(self):
        self.assert_breaks(vp.check_group_directories,
                           (self.root / "03-independent-enforcement" / "README.md").unlink)

    def test_removed_rule_fails(self):
        self.assert_breaks(vp.check_governance_documents,
                           lambda: self.edit("governance/RULES.md", "| V-08 |", "| removed |"))

    def test_unlinked_claude_file_fails(self):
        self.assert_breaks(vp.check_governance_documents,
                           lambda: self.edit("CLAUDE.md", "@AGENTS.md", "AGENTS"))

    def test_missing_state_section_fails(self):
        self.assert_breaks(vp.check_state_and_plan_documents,
                           lambda: self.edit("docs/PROJECT_STATE.md", "## Open blockers", "Blockers"))

    def test_unlisted_notice_fails(self):
        self.assert_breaks(
            vp.check_notices_cover_inventory,
            lambda: self.edit("THIRD_PARTY_NOTICES.md", "obra/superpowers", "example/other"))


class UpstreamSnapshotTests(CopyCase):
    def setUp(self):
        super().setUp()
        entries = json.loads((self.root / vp.REGISTRY).read_text())["repositories"]
        self.snapshot = {
            "gsd_lineage": {"predecessor_archived": True, "readme_links_to_successor": True},
            "repositories": [
                {"id": e["id"], "url": e["url"], "archived": False,
                 "full_name": e["url"].removeprefix("https://github.com/"),
                 "license": {"spdx_reported_by_github": e["license_spdx"]}}
                for e in entries
            ],
        }

    def check(self):
        path = self.root / vp.SNAPSHOT
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self.snapshot))
        return vp.check_upstream_observed(self.root)["status"]

    def test_each_adverse_observation_fails(self):
        first = self.snapshot["repositories"][0]
        cases = {
            "archived": {"archived": True},
            "renamed": {"full_name": "example/renamed"},
            "license changed": {"license": {"spdx_reported_by_github": "GPL-3.0"}},
            "no license": {"license": None},
            "fetch error": {"error": "RuntimeError: unreachable"},
            "other url": {"url": "https://github.com/example/other"},
        }
        self.assertEqual(self.check(), "PASS")
        original = dict(first)
        for label, change in cases.items():
            with self.subTest(case=label):
                first.clear()
                first.update(original, **change)
                self.assertEqual(self.check(), "FAIL")

    def test_noassertion_license_is_pinned_to_the_reviewed_file(self):
        entry = next(r for r in self.snapshot["repositories"] if r["id"] == "TEST-10")
        reviewed_spdx, blob = vp.REVIEWED_LICENSES["TEST-10"]
        entry["license"] = {"spdx_reported_by_github": "NOASSERTION", "blob_sha": blob}
        self.assertEqual(self.check(), "PASS")
        entry["license"]["blob_sha"] = "0" * 40
        self.assertEqual(self.check(), "FAIL")
        entry["license"]["blob_sha"] = blob
        self.edit(vp.REGISTRY, f'"{reviewed_spdx}"', '"WTFPL"')
        self.assertEqual(self.check(), "FAIL")

    def test_unarchived_predecessor_fails(self):
        self.snapshot["gsd_lineage"]["predecessor_archived"] = False
        self.assertEqual(self.check(), "FAIL")

    def test_missing_repository_or_unconfirmed_lineage_fails(self):
        self.snapshot["gsd_lineage"]["readme_links_to_successor"] = False
        self.assertEqual(self.check(), "FAIL")
        self.snapshot["gsd_lineage"]["readme_links_to_successor"] = True
        del self.snapshot["repositories"][0]
        self.assertEqual(self.check(), "FAIL")


class GitStateTests(CopyCase):
    def setUp(self):
        super().setUp()
        self.remote = self.tmp / "remote.git"
        self.git("clone", "-q", "--bare", "--single-branch", "-b", "main",
                 str(self.root), str(self.remote), cwd=self.tmp)

    def test_wrong_remote_or_branch_fails(self):
        self.assert_breaks(vp.check_repository_identity,
                           lambda: self.git("remote", "set-url", "origin", str(self.remote)))
        self.git("remote", "set-url", "origin", vp.REMOTE_URL)
        self.git("switch", "-q", "-c", "elsewhere")
        self.assertEqual(self.status(vp.check_repository_identity), "FAIL")

    def test_new_remote_branch_counts_as_publication(self):
        self.git("remote", "set-url", "origin", str(self.remote))
        self.assert_breaks(
            vp.check_publication_state,
            lambda: self.git("update-ref", "refs/heads/other", vp.BASELINE_COMMIT, cwd=self.remote))

    def test_local_commit_fails(self):
        self.git("remote", "set-url", "origin", str(self.remote))
        self.assert_breaks(
            vp.check_publication_state,
            lambda: self.git("-c", "user.name=fixture", "-c", "user.email=fixture@localhost",
                             "commit", "-q", "--allow-empty", "-m", "fixture"))

    def test_unreachable_remote_is_blocked_not_passed(self):
        self.git("remote", "set-url", "origin", str(self.tmp / "absent.git"))
        self.assertEqual(self.status(vp.check_publication_state), "BLOCKED")


class RecordRoundTripTests(RecordCase):
    def test_a_fresh_record_is_accepted_by_check(self):
        record = self.verify()
        self.assertEqual(record["verdict"], "VERIFIED_PASS")
        self.assertEqual(vp.check_record(self.root), [])
        self.assertIsNone(record["human_approval"])

    def test_altering_a_recorded_log_is_noticed(self):
        self.verify()
        self.append(f"{vp.EVIDENCE}/logs/unit_tests.log", "edited\n")
        self.assertTrue(any("artifact" in p for p in vp.check_record(self.root)))

    def test_secret_in_check_output_fails_the_run(self):
        def leaking(root):
            return {"status": "PASS", "command": "stub", "exit_code": 0, "details": {},
                    "log": vp.canaries()["github-token"] + "\n"}

        self.assertEqual(self.verify(unit_tests=leaking)["verdict"], "FAIL")
        self.assert_not_written(vp.canaries()["github-token"])

    def test_secret_in_check_details_fails_the_run_and_is_not_written(self):
        def leaking(root):
            return {"status": "PASS", "command": "stub", "exit_code": 0,
                    "details": {"note": vp.canaries()["github-token"]}}

        self.assertEqual(self.verify(unit_tests=leaking)["verdict"], "FAIL")
        self.assert_not_written(vp.canaries()["github-token"])

    def assert_not_written(self, value):
        for path in (self.root / vp.EVIDENCE).rglob("*"):
            if path.is_file():
                self.assertNotIn(value, path.read_text(), path.name)

    def test_files_changed_during_the_run_fail_it(self):
        def mutating(root):
            (root / "changed-during-run.txt").write_text("x\n")
            return {"status": "PASS", "command": "stub", "exit_code": 0, "details": {}}

        self.assertEqual(self.verify(diff_clean=mutating)["verdict"], "FAIL")


class SurvivingMutantTests(RecordCase):
    """Behaviour that could be removed without any earlier test noticing."""

    def test_missing_result_is_reported_even_with_a_consistent_verdict(self):
        record = self.verify()
        del record["results"][0]
        record["summary"] = {"PASS": len(record["results"])}
        self.save(record)
        self.assertEqual(vp.check_record(self.root),
                         ["record does not cover exactly the required criteria"])

    def test_license_mode_change_fails(self):
        self.assert_breaks(vp.check_license_preserved, lambda: (self.root / "LICENSE").chmod(0o755))

    def test_history_without_the_baseline_fails_identity(self):
        def orphan():
            self.git("checkout", "-q", "--orphan", "unrelated")
            self.commit()
            self.git("branch", "-q", "-M", vp.WORK_BRANCH)

        self.assert_breaks(vp.check_repository_identity, orphan)

    def test_every_file_is_covered_by_the_digest_and_the_scan(self):
        on_disk = sorted(
            path.relative_to(self.root).as_posix() for path in self.root.rglob("*")
            if path.is_file() and ".git" not in path.relative_to(self.root).parts)
        self.assertIn("governance/RULES.md", on_disk)
        self.assertEqual(vp.project_files(self.root), on_disk)


class ReviewRegressionTests(RecordCase):
    """Defects found by a second-agent review, each reproduced before its fix."""

    def test_trimmed_criteria_cannot_verify(self):
        path = self.root / vp.CRITERIA
        data = json.loads(path.read_text())
        data["criteria"] = data["criteria"][:1]
        path.write_text(json.dumps(data))
        self.assertEqual(self.verify()["verdict"], "FAIL")
        self.assertTrue(vp.check_record(self.root))

    def test_secret_left_only_in_the_index_fails(self):
        def stage_then_clean():
            (self.root / "notes.txt").write_text(vp.canaries()["github-token"] + "\n")
            self.git("add", "notes.txt")
            (self.root / "notes.txt").write_text("clean\n")

        self.assert_breaks(vp.check_secret_scan, stage_then_clean)

    def test_symlink_fails_the_scan(self):
        self.assert_breaks(vp.check_secret_scan,
                           lambda: (self.root / "link").symlink_to("elsewhere"))

    def test_type_change_of_a_baseline_file_fails(self):
        def replace_with_link():
            (self.root / "LICENSE").unlink()
            (self.root / "LICENSE").symlink_to("README.md")

        self.assert_breaks(vp.check_existing_files_preserved, replace_with_link)

    def test_record_from_another_commit_is_rejected(self):
        self.verify()
        self.assertEqual(vp.check_record(self.root), [])
        self.commit()
        self.assertTrue(any("commit" in p for p in vp.check_record(self.root)))

    def test_unlisted_evidence_files_are_rejected(self):
        for name in (f"{vp.EVIDENCE}/extra.json", "verification/evidence/other/extra.json"):
            with self.subTest(file=name):
                self.verify()
                self.assertEqual(vp.check_record(self.root), [])
                path = self.root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("{}\n")
                self.assertTrue(vp.check_record(self.root))
                path.unlink()

    def test_commit_on_a_side_branch_counts(self):
        remote = self.tmp / "remote.git"
        self.git("clone", "-q", "--bare", "--single-branch", "-b", "main",
                 str(self.root), str(remote), cwd=self.tmp)
        self.git("remote", "set-url", "origin", str(remote))

        def side_commit():
            self.git("switch", "-q", "-c", "side")
            self.commit()
            self.git("switch", "-q", vp.WORK_BRANCH)

        self.assert_breaks(vp.check_publication_state, side_commit)

    def test_extra_remote_or_push_url_fails_identity(self):
        other = "https://github.com/example/other"
        self.assert_breaks(vp.check_repository_identity,
                           lambda: self.git("remote", "set-url", "--push", "origin", other))
        self.git("config", "--unset", "remote.origin.pushurl")
        self.assert_breaks(vp.check_repository_identity,
                           lambda: self.git("remote", "add", "second", other))

    def test_failed_run_leaves_no_earlier_pass_behind(self):
        self.verify()
        (self.root / vp.CRITERIA).write_text("{broken")
        with mock.patch.object(vp, "ROOT", self.root), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(vp.main([]), 2)
        self.assertFalse((self.root / vp.RECORD).exists())

    def test_malformed_record_is_reported_without_crashing(self):
        record = self.verify()
        for field, value in (("artifacts", []), ("results", {}), ("results", [1])):
            with self.subTest(field=field, value=value):
                (self.root / vp.RECORD).write_text(json.dumps(dict(record, **{field: value})))
                self.assertTrue(vp.check_record(self.root))

    def test_snapshot_hash_is_recorded(self):
        self.assertIn(vp.SNAPSHOT, self.verify()["artifacts"])
        self.write(vp.SNAPSHOT, '{"edited": true}\n')
        self.assertTrue(any("artifact" in p for p in vp.check_record(self.root)))

    def test_pattern_that_stops_matching_fails_the_scan(self):
        with mock.patch.dict(vp.SECRET_PATTERNS, {"aws-access-key": r"(?!x)x"}):
            result = vp.check_secret_scan(self.root)
        self.assertEqual(result["status"], "FAIL")
        self.assertEqual(result["details"]["problems"],
                         ["scanner failed to detect its aws-access-key canary"])


class EvidenceIntegrityTests(RecordCase):
    """Closure audit, finding 1: evidence that is missing or contradicts itself."""

    def rewrite(self, record, name, text):
        """Replace a log and record its new hash, as someone editing the evidence would."""
        path = f"{vp.EVIDENCE}/logs/{name}.log"
        self.write(path, text)
        record["artifacts"][path] = vp.sha256_file(self.root / path)

    def result(self, record, check):
        return next(r for r in record["results"] if r["check"] == check)

    def test_deleting_all_evidence_is_rejected(self):
        record = self.verify()
        shutil.rmtree(self.root / vp.EVIDENCE / "logs")
        (self.root / vp.SNAPSHOT).unlink()
        self.save(dict(record, artifacts={}))
        self.assertEqual(sum("required artifact" in p for p in self.problems()), 4)

    def test_each_required_artifact_must_be_recorded(self):
        for name in sorted(vp.REQUIRED_ARTIFACTS):
            with self.subTest(artifact=name):
                self.write(vp.SNAPSHOT, "{}\n")
                record = self.verify()
                (self.root / name).unlink()
                record["artifacts"].pop(name, None)
                self.save(record)
                self.assert_problem(f"required artifact not in the record: {name}")

    def test_contradictory_exit_code_is_rejected(self):
        original = json.dumps(self.verify())
        for check in sorted(vp.MOMENTARY_CHECKS):
            for code in (1, None, False):
                with self.subTest(check=check, code=code):
                    record = json.loads(original)
                    self.result(record, check)["exit_code"] = code
                    self.save(record)
                    self.assert_problem(f"but its exit code is {code}")

    def test_pass_with_listed_problems_or_an_edited_summary_is_rejected(self):
        record = self.verify()
        self.save(dict(record, summary={"PASS": 99}))
        self.assertEqual(self.problems(), ["recorded summary does not follow from the results"])
        self.result(record, "diff_clean")["details"]["problems"] = ["bad"]
        self.save(record)
        self.assert_problem("is PASS but lists problems")

    def test_edited_test_counts_are_rejected(self):
        record = self.verify()
        self.result(record, "unit_tests")["details"]["counts"].update(ran=9999, passed=9999)
        self.save(record)
        self.assert_problem("the log does not support the recorded result")

    def test_log_that_contradicts_the_result_is_rejected_even_with_a_new_hash(self):
        ran = vp.defined_tests(self.root)
        labels = [fault[0] for fault in fixtures.fault_inject.FAULTS]
        for name, text in (
            ("unit_tests", f"Ran {ran} tests in 1s\n\nFAILED (failures={ran})\n"),
            ("unit_tests", fixtures.unit_log(ran - 1)),
            ("fault_injection", fixtures.fault_log(labels[1:])),
        ):
            with self.subTest(log=name, text=text[-60:]):
                record = self.verify()
                self.rewrite(record, name, text)
                self.save(record)
                self.assert_problem("the log does not support the recorded result")

    def test_a_recorded_pass_must_pass_again(self):
        self.verify()
        self.assertEqual(self.problems(), [])
        self.checks["upstream_observed"] = lambda root: fixtures.result("FAIL", problems=["archived"])
        self.assert_problem("P0-AC04 is FAIL when repeated")


class CommitLifecycleTests(RecordCase):
    """Closure audit, finding 3: evidence made before a commit, checked after it."""

    def commit_all(self):
        self.git("add", "-A")
        self.commit()

    def test_evidence_stays_usable_when_exactly_the_verified_files_are_committed(self):
        self.verify()
        self.assertEqual(self.problems(), [])
        self.commit_all()
        self.assertEqual(self.problems(), [], "after the commit")
        self.git("clone", "-q", str(self.root), str(self.tmp / "clone"), cwd=self.tmp)
        self.assertEqual(vp.check_record(self.tmp / "clone"), [], "in a fresh clone")
        self.git("switch", "-q", "main")
        self.git("-c", "user.name=fixture", "-c", "user.email=fixture@localhost",
                 "merge", "-q", "--no-ff", "-m", "fixture", vp.WORK_BRANCH)
        self.assertEqual(self.problems(), [], "after a merge")

    def test_evidence_is_stale_when_anything_else_is_committed(self):
        self.verify()
        self.append("README.md", "changed after verification\n")
        self.commit_all()
        self.assert_problem("HEAD does not hold the verified files")
        self.assert_problem("STALE")

    def test_a_partial_commit_does_not_carry_the_evidence(self):
        self.verify()
        self.git("add", "README.md", "verification")
        self.commit()
        self.assert_problem("HEAD does not hold the verified files")

    def test_later_edits_and_later_commits_make_it_stale(self):
        self.verify()
        self.commit_all()
        self.append("README.md", "later edit\n")
        self.assert_problem("STALE")
        self.commit_all()
        self.assert_problem("HEAD does not hold the verified files")

    def test_evidence_edited_after_the_commit_is_rejected(self):
        record = self.verify()
        self.commit_all()
        self.save(record)
        self.assertEqual(self.problems(), ["the evidence on disk is not the evidence committed at HEAD"])

    def test_unrelated_history_with_the_same_files_is_rejected(self):
        self.verify()
        self.git("checkout", "-q", "--orphan", "unrelated")
        self.commit_all()
        self.assert_problem("HEAD does not build on")

    def test_rerun_after_a_commit_gives_a_usable_record(self):
        self.verify()
        self.commit_all()
        record = vp.verify(self.root, "committed")
        self.assertEqual((record["state"], record["verdict"]), ("committed", "VERIFIED_PASS"))
        self.assertEqual(self.problems(), [])


class PublicationStateTests(CopyCase):
    def setUp(self):
        super().setUp()
        self.remote = self.tmp / "remote.git"
        self.git("clone", "-q", "--bare", "--single-branch", "-b", "main",
                 str(self.root), str(self.remote), cwd=self.tmp)
        self.git("remote", "set-url", "origin", str(self.remote))

    def committed(self):
        return vp.check_publication_state(self.root, state="committed")["status"]

    def commit_all(self):
        self.git("add", "-A")
        self.commit()

    def test_a_commit_fails_by_default_and_passes_only_when_declared(self):
        self.assertEqual(self.committed(), "FAIL", "nothing is committed yet")
        self.commit_all()
        self.assertEqual(self.status(vp.check_publication_state), "FAIL")
        self.assertEqual(self.committed(), "PASS")
        self.git("push", "-q", "origin", vp.WORK_BRANCH)
        self.assertEqual(self.committed(), "PASS", "after a push of the same commit")
        self.append("README.md", "not committed\n")
        self.assertEqual(self.committed(), "FAIL")

    def test_commits_on_other_branches_fail(self):
        self.commit_all()
        self.git("branch", "stray")
        self.assertEqual(self.committed(), "FAIL")

    def test_unknown_remote_commit_or_ref_fails(self):
        self.commit_all()
        self.assertEqual(self.committed(), "PASS")
        self.git("update-ref", "refs/heads/other", vp.BASELINE_COMMIT, cwd=self.remote)
        self.assertEqual(self.committed(), "FAIL")
        self.git("update-ref", "-d", "refs/heads/other", cwd=self.remote)
        other = self.tmp / "other"
        self.git("clone", "-q", str(self.remote), str(other), cwd=self.tmp)
        self.git("-c", "user.name=fixture", "-c", "user.email=fixture@localhost",
                 "commit", "-q", "--allow-empty", "-m", "elsewhere", cwd=other)
        self.git("push", "-q", "origin", "main", cwd=other)
        self.assertEqual(self.committed(), "FAIL")

    def test_main_is_accepted_only_after_a_commit(self):
        self.git("remote", "set-url", "origin", vp.REMOTE_URL)
        self.git("switch", "-q", "main")
        self.assertEqual(self.status(vp.check_repository_identity), "FAIL")
        self.assertEqual(vp.check_repository_identity(self.root, state="committed")["status"], "PASS")


class ConsistencyTests(CopyCase):
    """Closure audit, findings 2 and 6: documents that disagree with the registry or lost content."""

    README = "01-ai-governance/README.md"

    def test_phase_0_may_not_claim_integration_even_with_evidence(self):
        def claim():
            path = self.root / vp.REGISTRY
            data = json.loads(path.read_text())
            fields = vp.validate_inventory.ASSESSMENT_FIELDS
            data["repositories"][0].update(integration_status="RESEARCHED", not_yet_assessed=[],
                                           assessment={f: "a finding" for f in fields}, evidence=["proof.json"])
            path.write_text(json.dumps(data))
            (self.root / "proof.json").write_text(json.dumps({
                "subject": "GOV-01", "supports": "RESEARCHED", "command": "example", "commit": "1" * 40,
                "timestamp": "2026-01-01T00:00:00Z", "exit_code": 0, "status": "PASS"}))

        self.assert_breaks(vp.check_registry_valid, claim)
        self.assertEqual(vp.validate_inventory.validate(
            vp.validate_inventory.load(self.root / vp.REGISTRY), self.root), [], "valid, but not in Phase 0")

    def test_readme_status_must_match_the_registry(self):
        self.assert_breaks(vp.check_group_directories,
                           lambda: self.edit(self.README, "| INVENTORIED |", "| CONFIGURED |"))

    def test_readme_prose_may_not_claim_another_status(self):
        self.assert_breaks(vp.check_group_directories,
                           lambda: self.append(self.README, "\nGOV-01 is INTEGRATED.\n"))

    def test_repository_outside_the_registry_fails_in_any_document(self):
        link = "\n- [Extra](https://github.com/example/extra)\n"
        self.assert_breaks(vp.check_group_directories, lambda: self.append(self.README, link))
        self.git("checkout", "-q", "--", "README.md")
        shutil.copy(self.template / self.README, self.root / self.README)
        self.assertEqual(self.status(vp.check_group_directories), "PASS")
        self.append("docs/ARCHITECTURE.md", link)
        self.assertEqual(self.status(vp.check_group_directories), "FAIL")

    def test_extra_notice_fails(self):
        self.assert_breaks(vp.check_notices_cover_inventory, lambda: self.append(
            "THIRD_PARTY_NOTICES.md", "| [Extra](https://github.com/example/extra) | MIT |\n"))

    def test_removed_or_reworded_rule_fails(self):
        self.assert_breaks(vp.check_governance_documents,
                           lambda: self.edit("governance/RULES.md", "Never fabricate facts.", "Anything is allowed."))
        shutil.copy(self.template / "governance/RULES.md", self.root / "governance/RULES.md")
        self.assert_breaks(vp.check_governance_documents,
                           lambda: self.edit("governance/RULES.md", "| X-01 |", "| gone |"))

    def test_removed_hard_stop_fails(self):
        self.assert_breaks(vp.check_governance_documents, lambda: self.edit(
            "AGENTS.md", "- Do not start a phase the owner has not authorized.\n", ""))

    def test_removed_or_reworded_roadmap_criterion_fails(self):
        self.assert_breaks(vp.check_state_and_plan_documents,
                           lambda: self.edit("docs/ROADMAP.md", "4. Every tool is pinned to an exact version.\n", ""))
        shutil.copy(self.template / "docs/ROADMAP.md", self.root / "docs/ROADMAP.md")
        self.assert_breaks(vp.check_state_and_plan_documents,
                           lambda: self.edit("docs/ROADMAP.md", "pinned to an exact version", "recent enough"))

    def test_emptied_section_fails(self):
        def empty():
            path = self.root / "docs/PROJECT_STATE.md"
            before, rest = path.read_text().split("## Outstanding gaps\n", 1)
            path.write_text(before + "## Outstanding gaps\n\n## " + rest.split("\n## ", 1)[1])

        self.assert_breaks(vp.check_state_and_plan_documents, empty)

    def test_swapped_or_reworded_phase_0_criteria_are_noticed(self):
        criteria = json.loads((self.root / vp.CRITERIA).read_text())["criteria"]
        self.assertEqual(vp.criteria_problems(criteria), [])
        criteria[0]["check"], criteria[1]["check"] = criteria[1]["check"], criteria[0]["check"]
        self.assertEqual(vp.criteria_problems(criteria), ["the criteria file differs from the required set"])
        criteria[0]["check"], criteria[1]["check"] = criteria[1]["check"], criteria[0]["check"]
        criteria[0]["description"] = "Anything passes."
        self.assertTrue(vp.criteria_problems(criteria))


class SecretScopeTests(CopyCase):
    """Closure audit, finding 5: what is scanned, and with which program."""

    def test_secret_removed_in_a_later_commit_fails(self):
        def leak_then_remove():
            path = self.root / "notes.txt"
            path.write_text(vp.canaries()["unquoted-credential"] + "\n")
            self.git("add", "notes.txt")
            self.commit()
            self.git("rm", "-q", "-f", "notes.txt")
            self.commit()

        self.assert_breaks(vp.check_secret_scan, leak_then_remove)

    def test_only_the_pinned_gitleaks_binary_is_executed(self):
        marker, binary = self.tmp / "executed", self.tmp / "gitleaks"
        binary.write_text(f"#!/bin/sh\ntouch '{marker}'\necho '[]'\n")
        binary.chmod(0o755)
        criterion = {"id": "X", "task": "T", "check": "secret_scan", "description": ""}
        result = vp.run_criteria([criterion], vp.CHECKS, self.root, {"secret_scan": {"gitleaks": binary}})[0]
        self.assertEqual(result["status"], "BLOCKED")
        self.assertFalse(marker.exists())
        self.assertEqual(vp.check_secret_scan(self.root)["details"]["gitleaks"], {"status": "NOT_RUN"})


class UnitTestCheckTests(unittest.TestCase):
    """check_unit_tests against a tiny suite of its own, so nothing recurses."""

    def status(self, body):
        with tempfile.TemporaryDirectory() as tmp:
            tests = Path(tmp) / "tests"
            tests.mkdir()
            (tests / "test_sample.py").write_text(
                "import unittest\n\nclass T(unittest.TestCase):\n" + body)
            return vp.check_unit_tests(Path(tmp))["status"]

    def test_outcomes(self):
        self.assertEqual(self.status("    def test_a(self):\n        pass\n"), "PASS")
        self.assertEqual(self.status("    def test_a(self):\n        self.fail()\n"), "FAIL")
        self.assertEqual(self.status("    def test_a(self):\n        self.skipTest('x')\n"), "PARTIAL")

    def test_a_defined_test_that_does_not_run_fails(self):
        replaced = "    def test_a(self):\n        self.fail()\n\n    def test_a(self):\n        pass\n"
        self.assertEqual(self.status(replaced), "FAIL")

    def test_a_summary_without_the_listed_tests_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            status, _, problems = vp.judge_unit_tests(Path(tmp), "Ran 5 tests in 1s\n\nOK\n", 0)
        self.assertEqual(status, "FAIL")
        self.assertTrue(any("listed as ok" in p for p in problems), problems)
        self.assertTrue(any("are defined" in p for p in problems), problems)


class ExitCodeTests(unittest.TestCase):
    def main(self, argv, **patches):
        with mock.patch.multiple(vp, **patches), contextlib.redirect_stdout(io.StringIO()), \
                contextlib.redirect_stderr(io.StringIO()):
            return vp.main(argv)

    def test_exit_code_follows_the_verdict(self):
        for verdict, code in (("VERIFIED_PASS", 0), ("PARTIAL", 1), ("FAIL", 1), ("BLOCKED", 1)):
            with self.subTest(verdict=verdict):
                record = {"results": [], "verdict": verdict, "summary": {}}
                self.assertEqual(self.main([], verify=lambda *args: record), code)

    def test_check_exit_code_follows_the_problems(self):
        self.assertEqual(self.main(["--check"], check_record=lambda root: []), 0)
        self.assertEqual(self.main(["--check"], check_record=lambda root: ["stale"]), 1)


if __name__ == "__main__":
    unittest.main()
