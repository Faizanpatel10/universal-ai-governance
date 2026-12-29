"""The Phase 2B verifier: the ways its record could claim more than was shown.

Record tests use a small throwaway repository and labelled stand-in checks. The file check tests run
the real offline checks on a copy of this repository. The checks that run the real tools are exercised
by scripts/verify_phase2b.py itself.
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
import verify_phase1a as v1a  # noqa: E402
import verify_phase1b as v1b  # noqa: E402
import verify_phase2a as v2a  # noqa: E402
import verify_phase2b as v2b  # noqa: E402


PHASE2B_MERGE = "78e80f6352c566f90694e48ae667b78727198351"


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
        stubs = {name: lambda ctx: fixtures.result(exit_code=0) for name in v2b.CHECKS}
        stubs.update(unit_tests=unit_tests, fault_injection=lambda ctx: fixtures.fault_injection(ctx.root))
        for patcher in (mock.patch.dict(v2b.CHECKS, stubs), mock.patch.object(v2b, "global_state", lambda: {"stub": "same"})):
            patcher.start()
            self.addCleanup(patcher.stop)
        (self.root / "tests").mkdir()
        (self.root / "tests/test_one.py").write_text("class T:\n    def test_a(self):\n        pass\n")
        for name in (v2b.CRITERIA, *upstreams.LOCKS.values()):
            (self.root / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(ROOT / name, self.root / name)

    def verify(self, **overrides):
        v2b.CHECKS.update(overrides)
        with contextlib.redirect_stdout(io.StringIO()):
            self.record = v2b.verify(self.root, self.tmp / "cache")
        return self.record

    def problems(self, root=None):
        return v2b.base.engine.check_record(root or self.root)[0]

    def stage(self, name):
        return json.loads((self.root / v2b.EVIDENCE / f"registry/{name}.json").read_text())

    def test_a_complete_run_passes_under_this_phase_s_names(self):
        record = self.verify()
        self.assertEqual((record["phase"], record["generator"], record["verdict"]), ("2B", "scripts/verify_phase2b.py", "VERIFIED_PASS"))
        self.assertEqual(json.loads((self.root / v2b.RECORD).read_text()), record)
        self.assertEqual(self.problems(), [])
        self.assertEqual({self.stage(Path(f).stem)["status"] for f in v2b.STAGE_FILES}, {"PASS"})
        self.assertFalse((self.root / v2a.EVIDENCE).exists())

    def test_missing_infrastructure_blocks_and_never_passes(self):
        def blocked(ctx):
            raise FileNotFoundError("stand-in: no Docker")
        record = self.verify(testcontainers=blocked)
        self.assertNotEqual(record["verdict"], "VERIFIED_PASS")
        self.assertEqual(self.stage("TEST-12-INTEGRATED")["status"], "BLOCKED")
        self.assertEqual(self.stage("TEST-13-INTEGRATED")["status"], "PASS")

    def test_a_failed_shared_check_fails_every_integration(self):
        self.verify(completion_claims=lambda ctx: fixtures.result("FAIL", exit_code=1))
        self.assertEqual({self.stage(f"TEST-{n}-INTEGRATED")["status"] for n in (11, 12, 13)}, {"FAIL"})

    def test_a_changed_file_reworded_criteria_or_edited_log_are_noticed(self):
        self.verify()
        log = self.root / v2b.EVIDENCE / "logs/unit_tests.log"
        text = log.read_text()
        log.write_text(text.replace("Ran 1 test", "Ran 2 tests"))
        self.assertTrue(any("altered" in p for p in self.problems()))
        log.write_text(text)
        (self.root / "new.py").write_text("")
        self.assertTrue(any("STALE" in p for p in self.problems()))
        path = self.root / v2b.CRITERIA
        path.write_text(path.read_text().replace("Real Playwright drives a real browser", "Playwright is mentioned"))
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

    def test_a_container_or_volume_that_appears_during_the_run_is_noticed(self):
        ctx = v2b.Context(self.root)
        ctx.global_before = {"Docker containers": ["a"], "Docker volumes": []}
        for after, left, status in (({"Docker containers": ["a"], "Docker volumes": []}, "", "PASS"),
                                    ({"Docker containers": ["a", "b"], "Docker volumes": []}, "", "FAIL"),
                                    ({"Docker containers": ["a"], "Docker volumes": ["v"]}, "", "FAIL"),
                                    (dict(ctx.global_before), "b", "FAIL")):
            with mock.patch.object(v2b, "global_state", lambda: after), \
                    mock.patch.object(v2b.live_validation, "docker", return_value=(0, left)):
                self.assertEqual(v2b.check_global_config_unchanged(ctx)["status"], status, (after, left))


class RealCheckTests(unittest.TestCase):
    """Each offline check passes on a copy of this repository, then fails when one thing is broken."""

    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.template = Path(tmp.name) / "repo"
        shutil.copytree(ROOT, cls.template, ignore=shutil.ignore_patterns("__pycache__", "hooks"))
        # These checks describe Phase 2B, so the copy holds exactly the Phase 2B merge, whatever the real
        # checkout holds; later phases are checked by their own verifier.
        git(cls.template, "checkout", "-q", "--force", "--detach", PHASE2B_MERGE)
        git(cls.template, "clean", "-q", "-f", "-d")
        shutil.rmtree(cls.template / v2b.EVIDENCE, ignore_errors=True)
        passed = [{"requirement_id": "stub", "check": name, "status": "PASS"} for name in v2b.CHECKS]
        v2b.write_stage_evidence(v2b.Context(cls.template), passed, "stand-in")

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp, self.root = Path(tmp.name), Path(tmp.name) / "repo"
        shutil.copytree(self.template, self.root)
        self.ctx = v2b.Context(self.root, tmp=self.tmp)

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
        self.assert_breaks(v2b.check_registry_accurate, lambda: self.edit_entry("TEST-12", integration_status="VERIFIED"),
                           "TEST-12: Phase 2B may claim INTEGRATED and NOT_RUN")

    def test_changing_another_entry_is_rejected(self):
        self.assert_breaks(v2b.check_registry_accurate, lambda: self.edit_entry("TEST-10", version_pin="6.0.0"),
                           "TEST-10: not part of Phase 2B")

    def test_a_readme_that_names_another_image_is_rejected(self):
        path = self.root / v2b.INTEGRATIONS / "testcontainers/README.md"
        self.assert_breaks(v2b.check_research_recorded,
                           lambda: path.write_text(path.read_text().replace("postgres@sha256:", "postgres@sha256:0")),
                           "testcontainers/README.md does not state 'postgres@sha256:")

    def test_an_unapproved_commit_is_noticed(self):
        """The remote is a stand-in answer, so no network is used."""
        merge = v2b.PHASE2A_MERGE
        refs = {"HEAD": merge, "refs/heads/main": merge}
        for name, parent in ((vp.WORK_BRANCH, v1a.PHASE0_MERGE), (v1a.WORK_BRANCH, v1b.PHASE1A_MERGE),
                             (v1b.WORK_BRANCH, v2a.PHASE1_MERGE), (v2a.WORK_BRANCH, merge)):
            refs[f"refs/heads/{name}"] = git(self.root, "rev-parse", f"{parent}^2")
        answer = subprocess.CompletedProcess([], 0, "".join(f"{c}\t{r}\n" for r, c in refs.items()), "")
        git(self.root, "checkout", "-q", "-f", "-B", v2b.WORK_BRANCH, merge)
        git(self.root, "branch", "-q", "-f", "main", merge)
        for ref in git(self.root, "for-each-ref", "--format=%(refname)").split():
            if ref not in ("refs/heads/main", f"refs/heads/{v2b.WORK_BRANCH}"):
                git(self.root, "update-ref", "--no-deref", "-d", ref)
        git(self.root, "remote", "set-url", "origin", vp.REMOTE_URL)
        with mock.patch.object(vp, "run", return_value=answer), \
                mock.patch.object(vp, "git", side_effect=lambda root, *args: git(root, *args) + "\n"):
            self.assert_breaks(v2b.check_repository_state,
                               lambda: git(self.root, "commit", "-q", "--allow-empty", "-m", "unapproved"),
                               "1 commit(s) beyond the Phase 2A merge")

    def test_every_deliberate_defect_still_fits_its_sample(self):
        for folder in v2b.CLAIMS:
            for name, defect in v2b.variants(ROOT, folder).items():
                text = (ROOT / v2b.SAMPLES / folder / defect["file"]).read_text(encoding="utf-8")
                self.assertTrue("content" in defect or text.count(defect["old"]) == 1, f"{folder}: {name}")


class DefinitionTests(unittest.TestCase):
    def test_the_cache_must_be_given_and_outside_the_repository(self):
        for argv in ([], ["--cache", str(ROOT / "cache")]):
            with self.subTest(argv=argv), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(v2b.main(argv), 2)

    def test_every_criterion_has_a_check_and_every_approved_roadmap_criterion_is_covered(self):
        criteria = vi.load(ROOT / v2b.CRITERIA)["criteria"]
        self.assertEqual(sorted(v2b.REQUIRED_CRITERIA.values()), sorted(v2b.CHECKS))
        self.assertEqual(v2b.base.engine.criteria_problems(criteria), [])
        self.assertEqual({n for c in criteria for n in c["roadmap"]}, {1, 2, 3, 4, 5})

    def test_every_phase_2a_check_is_repeated_or_explained(self):
        self.assertEqual(set(v2b.REGRESSION) | set(v2b.REGRESSION_NOT_APPLICABLE), set(v2a.CHECKS))
        self.assertFalse(set(v2b.REGRESSION) & set(v2b.REGRESSION_NOT_APPLICABLE))

    def test_phase_2a_keeps_its_own_names_checks_and_lock(self):
        self.assertEqual((v2a.EVIDENCE, v2a.engine.RECORD, len(v2a.ALTER)), ("verification/evidence/phase-2a", v2a.RECORD, 4))
        for name in ("scripts/verify_phase2a.py", v2a.CRITERIA, v2a.EVIDENCE, upstreams.LOCKS["testing"], v2a.SAMPLES):
            self.assertIn(name, v2b.HISTORICAL_FILES)


if __name__ == "__main__":
    unittest.main()
