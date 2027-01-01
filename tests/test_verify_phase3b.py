"""The Phase 3B verifier: the ways its record could claim more than was shown.

Record tests use a small throwaway repository and labelled stand-in checks. The file check tests run
the real offline checks on a copy of this repository. The checks that run the real tools are exercised
by scripts/verify_phase3b.py itself.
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
import supply_chain_results as sr  # noqa: E402
import upstreams  # noqa: E402
import validate_inventory as vi  # noqa: E402
import verify_phase0 as vp  # noqa: E402
import verify_phase1a as v1a  # noqa: E402
import verify_phase1b as v1b  # noqa: E402
import verify_phase2a as v2a  # noqa: E402
import verify_phase2b as v2b  # noqa: E402
import verify_phase3a as v3a  # noqa: E402
import verify_phase3b as v3b  # noqa: E402
from verify_phase4 import PHASE3B_MERGE  # noqa: E402


def git(cwd, *args):
    return subprocess.run(["git", "-c", "user.name=fixture", "-c", "user.email=fixture@localhost", *args],
                          cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


def unit_tests(ctx):
    runs = {"test_one": (0, fixtures.unit_log(1))}
    return dict(fixtures.result(exit_code=0, counts=v2a.judge_unit_runs(ctx.root, runs)[1]), log=v2a.unit_log(runs))


class RecordTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp, self.root = Path(tmp.name), Path(tmp.name) / "repo"
        self.root.mkdir()
        git(self.root, "init", "-q", "-b", "main")
        git(self.root, "commit", "-q", "--allow-empty", "-m", "start")
        stubs = {name: lambda ctx: fixtures.result(exit_code=0) for name in v3b.CHECKS}
        stubs.update(unit_tests=unit_tests, fault_injection=lambda ctx: fixtures.fault_injection(ctx.root))
        for patcher in (mock.patch.dict(v3b.CHECKS, stubs), mock.patch.object(v3b, "global_state", lambda: {"stub": "same"})):
            patcher.start()
            self.addCleanup(patcher.stop)
        (self.root / "tests").mkdir()
        (self.root / "tests/test_one.py").write_text("class T:\n    def test_a(self):\n        pass\n")
        for name in (v3b.CRITERIA, *upstreams.LOCKS.values()):
            (self.root / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(ROOT / name, self.root / name)

    def verify(self, **overrides):
        v3b.CHECKS.update(overrides)
        with contextlib.redirect_stdout(io.StringIO()):
            self.record = v3b.verify(self.root, self.tmp / "cache")
        return self.record

    def problems(self, root=None):
        return v3b.base.engine.check_record(root or self.root)[0]

    def stage(self, name):
        return json.loads((self.root / v3b.EVIDENCE / f"registry/{name}.json").read_text())

    def test_a_complete_run_passes_under_this_phase_s_names(self):
        record = self.verify()
        self.assertEqual((record["phase"], record["generator"], record["verdict"]), ("3B", "scripts/verify_phase3b.py", "VERIFIED_PASS"))
        self.assertEqual(json.loads((self.root / v3b.RECORD).read_text()), record)
        self.assertEqual(self.problems(), [])
        self.assertEqual({self.stage(Path(f).stem)["status"] for f in v3b.STAGE_FILES}, {"PASS"})
        self.assertFalse((self.root / v2b.EVIDENCE).exists() or (self.root / v2a.EVIDENCE).exists())

    def test_a_missing_tool_blocks_and_never_passes(self):
        def blocked(ctx):
            raise FileNotFoundError("stand-in: no Trivy")
        record = self.verify(trivy=blocked)
        self.assertNotEqual(record["verdict"], "VERIFIED_PASS")
        self.assertEqual(self.stage("ENF-20-INTEGRATED")["status"], "BLOCKED")
        self.assertEqual(self.stage("ENF-15-INTEGRATED")["status"], "PASS")

    def test_a_failed_shared_check_fails_the_integrations_that_use_it(self):
        self.verify(completion_claims=lambda ctx: fixtures.result("FAIL", exit_code=1))
        self.assertEqual([self.stage(f"ENF-{n}-INTEGRATED")["status"] for n in (15, 16, 20, 21)], ["PASS", "PASS", "FAIL", "FAIL"])

    def test_open_criteria_leave_the_verdict_partial_and_the_record_usable(self):
        record = self.verify(hosted_execution=lambda ctx: v3b.open_criterion("NOT_RUN", "stand-in"))
        self.assertEqual((record["verdict"], self.problems()), ("PARTIAL", []))

    def test_a_changed_file_reworded_criteria_or_edited_log_are_noticed(self):
        self.verify()
        log = self.root / v3b.EVIDENCE / "logs/unit_tests.log"
        text = log.read_text()
        log.write_text(text.replace("Ran 1 test", "Ran 2 tests"))
        self.assertTrue(any("altered" in p for p in self.problems()))
        log.write_text(text)
        (self.root / "new.py").write_text("")
        self.assertTrue(any("STALE" in p for p in self.problems()))
        path = self.root / v3b.CRITERIA
        path.write_text(path.read_text().replace("Genuine Trivy passes a project without findings", "Trivy is mentioned"))
        self.assertTrue(any("wording differs" in p for p in self.problems()))
        self.assertEqual(self.verify()["results"][0]["status"], "FAIL")

    def test_after_commit_and_clone_the_record_stays_usable(self):
        self.verify()
        git(self.root, "checkout", "-q", "-b", "work")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "-m", "work")
        self.assertEqual(self.problems(), [])
        git(self.tmp, "clone", "-q", str(self.root), str(self.tmp / "clone"))
        self.assertEqual(self.problems(self.tmp / "clone"), [])

    def test_a_runner_service_or_another_change_is_noticed(self):
        ctx, same = v3b.Context(self.root), {"enforcement hook in this repository": "absent", "~/.promptfoo": "absent"}
        for after, services, status in ((same, [], "PASS"), ({**same, "~/.promptfoo": []}, [], "FAIL"), (same, ["actions.runner.x"], "FAIL")):
            ctx.global_before = same
            with mock.patch.object(v3b, "global_state", lambda: after), mock.patch.object(v3b, "own_services", lambda: services), \
                    mock.patch.object(v2b.live_validation, "docker", return_value=(0, "")):
                self.assertEqual(v3b.check_global_config_unchanged(ctx)["status"], status, (after, services))


class RealCheckTests(unittest.TestCase):
    """Each offline check passes on a copy of this repository, then fails when one thing is broken."""

    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.template = Path(tmp.name) / "repo"
        shutil.copytree(ROOT, cls.template, ignore=shutil.ignore_patterns("__pycache__", "hooks"))
        shutil.rmtree(cls.template / v3b.EVIDENCE, ignore_errors=True)
        if not (cls.template / vp.EVIDENCE).exists():  # fault_inject.py leaves it out of its copies
            git(cls.template, "checkout", v3b.PHASE3A_MERGE, "--", vp.EVIDENCE)
        passed = [{"requirement_id": "stub", "check": name, "status": "PASS"} for name in v3b.CHECKS]
        v3b.write_stage_evidence(v3b.Context(cls.template), passed, "stand-in")

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp, self.root = Path(tmp.name), Path(tmp.name) / "repo"
        shutil.copytree(self.template, self.root)
        self.ctx = v3b.Context(self.root, tmp=self.tmp)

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
        self.assert_breaks(v3b.check_registry_accurate, lambda: self.edit_entry("ENF-16", integration_status="VERIFIED"),
                           "ENF-16: Phase 3B may claim INTEGRATED and NOT_RUN")

    def test_changing_another_entry_is_rejected(self):
        self.assert_breaks(v3b.check_registry_accurate, lambda: self.edit_entry("ENF-19", version_pin="0.1"),
                           "ENF-19: not part of Phase 3B")

    def test_an_authorized_entry_is_fixed_too_and_keeps_its_evidence(self):
        for label in sorted(v3b.AUTHORIZED_ENTRIES):
            with self.subTest(label=label):
                self.edit_entry(label, status_note="something else")
                problems = v3b.check_registry_accurate(self.ctx)["details"].get("problems", [])
                self.assertIn(f"{label}: its entry is not the authorized version", problems)
        old, new = {"evidence": ["a", "b"]}, {"evidence": ["b", "c"]}
        listed = {"registry": [{"id": "GOV-06", "before": v3b.entry_hash(old), "after": v3b.entry_hash(new)},
                               {"id": "ENF-19", "before": v3b.entry_hash(old), "after": v3b.entry_hash(new)}]}
        self.assertEqual(v3b.entry_problems("GOV-06", new, old, listed), ["GOV-06: no longer cites its earlier evidence"])
        self.assertEqual(v3b.entry_problems("ENF-19", new, old, listed), ["ENF-19: not part of Phase 3B, but its entry changed since the Phase 3A merge"])

    def test_only_the_authorized_changes_of_earlier_files_are_accepted(self):
        """On the files of the merge that the list describes. Phase 5 changed some of them later, as its audit asked."""
        self.root = self.tmp / "merge"
        git(self.tmp, "clone", "-q", "--no-checkout", str(ROOT), str(self.root))
        git(self.root, "checkout", "-q", PHASE3B_MERGE)
        listed = v3b.authorized(self.root)
        self.assertEqual(v3b.file_problems(self.root, listed), [])
        lock, record = "01-ai-governance/integrations/upstreams.lock.json", "examples/integration-validation/service/records/containers-STOCK-1.json"
        without = "differs from the Phase 3A merge without authorization"
        for name, text, expected in ((lock, " ", "is not the authorized version"), (record, " ", without), (v3a.CRITERIA, " ", without),
                                     ("scripts/verify_phase2b.py", "#", without), ("verification/evidence/phase-1b/record.json", " ", without),
                                     ("examples/test-integrity/javascript/extra.json", "{}", without), ("verification/evidence/phase-2a/extra.json", "{}", without)):
            with self.subTest(name=name):
                path = self.root / name
                kept = path.read_bytes() if path.exists() else None
                path.write_bytes((kept or b"") + text.encode())
                self.assertEqual(v3b.file_problems(self.root, listed), [f"{name}: {expected}"])
                path.unlink() if kept is None else path.write_bytes(kept)
        (self.root / lock).write_text(git(self.root, "show", f"{v3b.PHASE3A_MERGE}:{lock}") + "\n")
        self.assertEqual(v3b.file_problems(self.root, listed), [f"{lock}: the authorized change is not there"])

    def test_the_list_cannot_be_edited_or_name_evidence(self):
        for name, before in (("verification/evidence/phase-1b/record.json", "x"), ("scripts/verify_phase1b.py", "x"),
                             ("examples/integration-validation/service/records/containers-STOCK-1.json", "x"), ("examples/test-integrity/python/x", None)):
            listed = {"files": [{"path": name, "before": before, "after": "y"}]}
            self.assertIn(f"{name}: the list may not name this file", v3b.file_problems(self.root, listed))
        path = self.root / v3b.AUTHORIZED
        path.write_text(path.read_text().replace("GOV-06", "GOV-05"))
        with self.assertRaises(ValueError):
            v3b.authorized(self.root)

    def test_a_readme_with_another_hash_or_a_wrong_claim_is_rejected(self):
        path = self.root / v3b.INTEGRATIONS / "trivy/README.md"
        pin = v3b.pinned_hash(v3b.supply_lock(ROOT)["upstreams"]["ENF-20"])
        self.assert_breaks(v3b.check_research_recorded, lambda: path.write_text(path.read_text().replace(pin, "0" * 64)), "trivy/README.md does not state")
        path = self.root / v3b.INTEGRATIONS / "actions-runner/README.md"
        path.write_text(path.read_text().replace("GitHub has not run anything", "GitHub runs everything"))
        self.assertTrue(any("actions-runner/README.md does not state" in p for p in v3b.check_research_recorded(self.ctx)["details"]["problems"]))

    def test_the_proposal_must_cover_every_protected_path_and_stay_a_proposal(self):
        path = self.root / v3b.PROPOSAL / "CODEOWNERS.proposed"
        self.assert_breaks(v3b.check_protection_proposal, lambda: path.write_text(path.read_text().replace("/governance/ ", "/other/ ")), "no code owner for ['governance/']")
        shutil.copy(path, self.root / ".github/CODEOWNERS")
        self.assertIn("CODEOWNERS is active, although only a proposal is approved", v3b.check_protection_proposal(self.ctx)["details"]["problems"])

    def test_a_proposal_with_a_bypass_is_rejected(self):
        path = self.root / v3b.PROPOSAL / "ruleset.proposed.json"
        self.assert_breaks(v3b.check_protection_proposal, lambda: path.write_text(path.read_text().replace('"bypass_actors": []', '"bypass_actors": [{"actor_id": 5}]')), "somebody may bypass the rules")

    def test_an_unapproved_commit_is_noticed(self):
        """The remote is a stand-in answer, so no network is used."""
        merge = v3b.PHASE3A_MERGE
        refs = {"HEAD": merge, "refs/heads/main": merge}
        for name, parent in ((vp.WORK_BRANCH, v1a.PHASE0_MERGE), (v1a.WORK_BRANCH, v1b.PHASE1A_MERGE),
                             (v1b.WORK_BRANCH, v2a.PHASE1_MERGE), (v2a.WORK_BRANCH, v2b.PHASE2A_MERGE),
                             (v2b.WORK_BRANCH, v3a.PHASE2B_MERGE), (v3a.WORK_BRANCH, merge)):
            refs[f"refs/heads/{name}"] = git(self.root, "rev-parse", f"{parent}^2")
        answer = subprocess.CompletedProcess([], 0, "".join(f"{c}\t{r}\n" for r, c in refs.items()), "")
        git(self.root, "checkout", "-q", "-f", "-B", v3b.WORK_BRANCH, merge)
        git(self.root, "branch", "-q", "-f", "main", merge)
        for ref in git(self.root, "for-each-ref", "--format=%(refname)").split():
            if ref not in ("refs/heads/main", f"refs/heads/{v3b.WORK_BRANCH}"):
                git(self.root, "update-ref", "--no-deref", "-d", ref)
        git(self.root, "remote", "set-url", "origin", vp.REMOTE_URL)
        with mock.patch.object(vp, "run", return_value=answer), \
                mock.patch.object(vp, "git", side_effect=lambda root, *args: git(root, *args) + "\n"):
            self.assert_breaks(v3b.check_repository_state,
                               lambda: git(self.root, "commit", "-q", "--allow-empty", "-m", "unapproved"),
                               "1 commit(s) beyond the Phase 3A merge")


class GitHubTests(unittest.TestCase):
    """GitHub's answers are labelled stand-ins."""

    def ask(self, check, answers):
        with mock.patch.object(v3b, "github", side_effect=lambda path: next(v for k, v in answers.items() if path.startswith(k))):
            return check(None)["status"]

    def test_hosted_execution_needs_a_success_and_a_failure(self):
        runs = {"workflow_runs": [{"head_sha": c, "status": "completed"} for c in ("a", "b")]}

        def status(a, b):
            return {"/actions": runs, "/commits/a": {"statuses": [{"context": "uag/verdict", "state": a}]}, "/commits/b": {"statuses": [{"context": "other" if b is None else "uag/verdict", "state": b}]}}
        for answers, wanted in (({"/actions": None}, "NOT_RUN"), ({"/actions": {"workflow_runs": []}}, "NOT_RUN"), (status("success", None), "PARTIAL"),
                                (status("success", "success"), "PARTIAL"), (status("success", "failure"), "PASS")):
            self.assertEqual(self.ask(v3b.check_hosted_execution, answers), wanted, answers)

    def test_branch_protection_needs_every_proposed_rule(self):
        rules = vi.load(ROOT / v3b.PROPOSAL / "ruleset.proposed.json")["rules"]
        without = [r for r in rules if r["type"] != "non_fast_forward"]
        other = json.loads(json.dumps(rules).replace(str(v3b.GITHUB_ACTIONS), "1"))
        unreviewed = json.loads(json.dumps(rules).replace('"required_approving_review_count": 1', '"required_approving_review_count": 0'))
        for answer, wanted in (([], "NOT_RUN"), (rules, "PASS"), (without, "FAIL"), (other, "FAIL"), (unreviewed, "FAIL")):
            self.assertEqual(self.ask(v3b.check_branch_protection, {"/rules": answer}), wanted)


class OwnCheckTests(unittest.TestCase):
    """Only known vulnerabilities may leave the criterion about this repository's own checks open."""

    def judge(self, verdict, problems, **checks):
        value = {"verdict": verdict, "checks": {"tests": ["PASS"], "dependencies": ["PASS"], **checks}, "report": {}}
        with mock.patch.object(sr, "judge", return_value=("FAIL", problems, {})):
            return v3b.judge_own(value, {})[0]

    def test_only_vulnerabilities_are_partial(self):
        known, unknown = ("E_VULNERABILITY", "x"), ("E_UNASSESSED", "x")
        self.assertEqual(self.judge("PASS", []), "PASS")
        self.assertEqual(self.judge("FAIL", [known], dependencies=["FAIL"]), "PARTIAL")
        self.assertEqual(self.judge("FAIL", [known, unknown], dependencies=["FAIL"]), "FAIL")
        self.assertEqual(self.judge("FAIL", [], dependencies=["FAIL"]), "FAIL")
        self.assertEqual(self.judge("FAIL", [known], dependencies=["FAIL"], tests=["FAIL"]), "FAIL")
        self.assertEqual(self.judge("BLOCKED", [known], dependencies=["BLOCKED"]), "FAIL")
        self.assertEqual(self.judge("FAIL", [known]), "FAIL")


class DefinitionTests(unittest.TestCase):
    def test_the_cache_must_be_given_and_outside_the_repository(self):
        for argv in ([], ["--cache", str(ROOT / "cache")]):
            with self.subTest(argv=argv), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(v3b.main(argv), 2)

    def test_every_criterion_has_a_check_and_every_roadmap_criterion_is_named(self):
        criteria = vi.load(ROOT / v3b.CRITERIA)["criteria"]
        self.assertEqual(sorted(v3b.REQUIRED_CRITERIA.values()), sorted(v3b.CHECKS))
        self.assertEqual(v3b.base.engine.criteria_problems(criteria), [])
        self.assertEqual({n for c in criteria for n in c["roadmap"]}, {1, 2, 3, 4, 5})

    def test_every_phase_3a_check_is_repeated_or_explained(self):
        self.assertEqual(set(v3b.REGRESSION) | set(v3b.REGRESSION_NOT_APPLICABLE), set(v3a.CHECKS))
        self.assertFalse(set(v3b.REGRESSION) & set(v3b.REGRESSION_NOT_APPLICABLE))

    def test_earlier_phases_keep_their_own_names_checks_and_locks(self):
        self.assertEqual((v2b.EVIDENCE, v3a.EVIDENCE), ("verification/evidence/phase-2b", "verification/evidence/phase-3a"))
        self.assertEqual((v3a.base.engine.RECORD, len(v3a.CHECKS), len(v2b.CHECKS)), (v3a.RECORD, 18, 17))
        for name in ("scripts/verify_phase3a.py", v3a.CRITERIA, v3a.EVIDENCE, *(upstreams.LOCKS[g] for g in ("governance", "testing", "live", "enforcement"))):
            self.assertIn(name, v3b.HISTORICAL_FILES)


if __name__ == "__main__":
    unittest.main()
