"""The Phase 2A verifier: the ways its record could claim more than was shown.

Record tests use a small throwaway repository and labelled stand-in checks. The file check tests run
the real offline checks on a copy of this repository. The checks that run the test tools are exercised
by scripts/verify_phase2a.py itself.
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
import verify_phase1b as v1b  # noqa: E402
import verify_phase2a as v2a  # noqa: E402


PHASE2A_MERGE = "1f4c11416b773b83fbad04f1f7dd12e7751c5519"


def git(cwd, *args):
    return subprocess.run(["git", "-c", "user.name=fixture", "-c", "user.email=fixture@localhost", *args],
                          cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


def unit_tests(ctx):
    runs = {"test_one": (0, fixtures.unit_log(1))}
    return dict(fixtures.result(exit_code=0, counts=v2a.judge_unit_runs(ctx.root, runs)[1]), log=v2a.unit_log(runs))


class RecordCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp, self.root = Path(tmp.name), Path(tmp.name) / "repo"
        self.root.mkdir()
        git(self.root, "init", "-q", "-b", "main")
        git(self.root, "commit", "-q", "--allow-empty", "-m", "start")
        stubs = {name: lambda ctx: fixtures.result(exit_code=0) for name in v2a.CHECKS}
        stubs.update(unit_tests=unit_tests, fault_injection=lambda ctx: fixtures.fault_injection(ctx.root))
        for patcher in (mock.patch.dict(v2a.CHECKS, stubs), mock.patch.object(v2a, "global_state", lambda: {"stub": "same"})):
            patcher.start()
            self.addCleanup(patcher.stop)
        (self.root / "tests").mkdir()
        (self.root / "tests/test_one.py").write_text("class T:\n    def test_a(self):\n        pass\n")
        for name in (v2a.CRITERIA, *upstreams.LOCKS.values()):
            (self.root / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(ROOT / name, self.root / name)

    def verify(self, **overrides):
        v2a.CHECKS.update(overrides)
        with contextlib.redirect_stdout(io.StringIO()):
            self.record = v2a.verify(self.root, self.tmp / "cache")
        return self.record

    def assert_problem(self, text):
        found = v2a.engine.check_record(self.root)[0]
        self.assertTrue(any(text in p for p in found), found)


class RecordTests(RecordCase):
    def test_a_complete_run_passes_and_its_record_is_usable(self):
        record = self.verify()
        self.assertEqual((record["verdict"], record["summary"]), ("VERIFIED_PASS", {"PASS": 17}))
        self.assertEqual([r["requirement_id"] for r in record["results"]], list(v2a.REQUIRED_CRITERIA))
        self.assertEqual(v2a.engine.check_record(self.root)[0], [])
        self.assertIsNone(record["human_approval"])

    def test_a_tool_that_is_unavailable_blocks_and_never_passes(self):
        def crash(ctx):
            raise RuntimeError("TEST-08 is not in the cache")
        record = self.verify(mutmut=crash)
        self.assertEqual((record["verdict"], record["summary"]["BLOCKED"]), ("PARTIAL", 1))
        stage = json.loads((self.root / v2a.EVIDENCE / "registry/TEST-08-INTEGRATED.json").read_text())
        self.assertEqual(stage["status"], "BLOCKED")

    def test_a_failed_demonstration_fails_the_record_and_its_status(self):
        record = self.verify(stryker_net=lambda ctx: fixtures.result("FAIL", exit_code=1, problems=["survivors accepted"]))
        self.assertEqual(record["verdict"], "FAIL")
        self.assert_problem("P2A-AC06 is FAIL")
        stages = {label: json.loads((self.root / v2a.EVIDENCE / f"registry/{label}-INTEGRATED.json").read_text())["status"]
                  for label in v2a.INTEGRATED}
        self.assertEqual(stages, {"TEST-07": "FAIL", "TEST-08": "PASS", "TEST-09": "PASS", "TEST-10": "PASS"})

    def test_reworded_criteria_fail(self):
        path = self.root / v2a.CRITERIA
        path.write_text(path.read_text().replace("exit 1 although Mutmut exits 0", "exit 0 as Mutmut does"))
        self.assertEqual(self.verify()["verdict"], "FAIL")
        self.assertIn("wording differs", " ".join(self.record["results"][0]["details"]["problems"]))

    def test_any_file_change_makes_it_stale(self):
        self.verify()
        (self.root / "new.py").write_text("")
        self.assert_problem("STALE")

    def test_a_log_that_does_not_show_the_recorded_tests_is_rejected(self):
        self.verify()
        log = self.root / v2a.EVIDENCE / "logs/unit_tests.log"
        log.write_text(log.read_text().replace("... ok", "... FAIL"))
        self.assert_problem("P2A-AC15: the log does not support the recorded result")

    def test_after_commit_and_clone_the_record_stays_usable(self):
        self.verify()
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "-m", "work")
        git(self.tmp, "clone", "-q", str(self.root), str(self.tmp / "clone"))
        self.assertEqual(v2a.engine.check_record(self.tmp / "clone")[0], [])

    def test_phase_1b_keeps_its_own_names_and_checks(self):
        self.assertEqual((v1b.EVIDENCE, v2a.engine.EVIDENCE), ("verification/evidence/phase-1b", v2a.EVIDENCE))
        self.assertNotIn("mutmut", v1b.CHECKS)


class UnitTestRunTests(RecordCase):
    def judge(self, **runs):
        return v2a.judge_unit_runs(self.root, runs)

    def test_every_module_needs_its_own_clean_summary(self):
        (self.root / "tests/test_two.py").write_text("class T:\n    def test_b(self):\n        pass\n")
        good = (0, fixtures.unit_log(1))
        self.assertEqual(self.judge(test_one=good, test_two=good)[0], "PASS")
        for name, second in (("absent", None), ("crashed", (1, "Traceback")), ("exit code", (1, good[1])),
                             ("nothing ran", (0, fixtures.unit_log(0)))):
            with self.subTest(name):
                status, _, problems = self.judge(test_one=good, **({"test_two": second} if second else {}))
                self.assertEqual((status, [p for p in problems if p.startswith("test_two: FAIL")] != []), ("FAIL", True), problems)

    def test_a_defined_test_that_did_not_run_is_noticed(self):
        (self.root / "tests/test_one.py").write_text("class T:\n    def test_a(self):\n        pass\n    def test_b(self):\n        pass\n")
        status, _, problems = self.judge(test_one=(0, fixtures.unit_log(1)))
        self.assertEqual((status, problems), ("FAIL", ["2 tests are defined but 1 ran"]))

    def test_a_skipped_test_is_partial(self):
        log = fixtures.unit_log(1).replace("... ok", "... skipped 'x'").replace("\nOK\n", "\nOK (skipped=1)\n")
        self.assertEqual(self.judge(test_one=(0, log))[0], "PARTIAL")

    def test_the_log_can_be_read_back(self):
        runs = {"test_one": (0, "a\nb"), "test_two": (-9, "")}
        self.assertEqual({k: (c, t.strip()) for k, (c, t) in v2a.read_unit_log(v2a.unit_log(runs)).items()}, runs)


class RealCheckTests(unittest.TestCase):
    """Each offline check passes on a copy of this repository, then fails when one thing is broken."""

    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.template = Path(tmp.name) / "repo"
        shutil.copytree(ROOT, cls.template, ignore=shutil.ignore_patterns("__pycache__", "hooks"))
        # These checks describe Phase 2A, so the copy holds exactly the Phase 2A merge, whatever the real
        # checkout holds; later phases are checked by their own verifier.
        git(cls.template, "checkout", "-q", "--force", "--detach", PHASE2A_MERGE)
        git(cls.template, "clean", "-q", "-f", "-d")
        shutil.rmtree(cls.template / v2a.EVIDENCE, ignore_errors=True)
        passed = [{"requirement_id": "stub", "check": name, "status": "PASS"} for name in v2a.CHECKS]
        v2a.write_stage_evidence(v2a.Context(cls.template), passed, "stand-in")

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp, self.root = Path(tmp.name), Path(tmp.name) / "repo"
        shutil.copytree(self.template, self.root)
        self.ctx = v2a.Context(self.root, tmp=self.tmp)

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
        self.assert_breaks(v2a.check_registry_accurate, lambda: self.edit_entry("TEST-08", integration_status="VERIFIED"),
                           "TEST-08: Phase 2A may claim INTEGRATED and NOT_RUN")

    def test_changing_another_entry_is_rejected(self):
        self.assert_breaks(v2a.check_registry_accurate, lambda: self.edit_entry("TEST-11", version_pin="1.0.0"),
                           "TEST-11: not part of Phase 2A")

    def test_an_undated_finding_is_rejected(self):
        def breaker():
            entry = v2a.registry_entries(self.root)["TEST-10"]
            self.edit_entry("TEST-10", assessment={**entry["assessment"], "overlap": "complements Mutmut"})
        self.assert_breaks(v2a.check_research_recorded, breaker, "TEST-10: no dated finding for overlap")

    def test_an_unapproved_commit_is_noticed(self):
        """The remote is a stand-in answer, so no network is used."""
        merge = v2a.PHASE1_MERGE
        refs = {"HEAD": merge, "refs/heads/main": merge}
        for name, parent in ((vp.WORK_BRANCH, v2a.p1a.PHASE0_MERGE), (v2a.p1a.WORK_BRANCH, v1b.PHASE1A_MERGE), (v1b.WORK_BRANCH, merge)):
            refs[f"refs/heads/{name}"] = git(self.root, "rev-parse", f"{parent}^2")
        answer = subprocess.CompletedProcess([], 0, "".join(f"{c}\t{r}\n" for r, c in refs.items()), "")
        git(self.root, "checkout", "-q", "-f", "-B", v2a.WORK_BRANCH, merge)
        git(self.root, "branch", "-q", "-f", "main", merge)
        for ref in git(self.root, "for-each-ref", "--format=%(refname)").split():
            if ref not in ("refs/heads/main", f"refs/heads/{v2a.WORK_BRANCH}"):
                git(self.root, "update-ref", "--no-deref", "-d", ref)
        git(self.root, "remote", "set-url", "origin", vp.REMOTE_URL)
        with mock.patch.object(vp, "run", return_value=answer), \
                mock.patch.object(vp, "git", side_effect=lambda root, *args: git(root, *args) + "\n"):
            self.assert_breaks(v2a.check_repository_state,
                               lambda: git(self.root, "commit", "-q", "--allow-empty", "-m", "unapproved"),
                               "1 commit(s) beyond the Phase 1 merge")

    def test_an_altered_copy_differs_from_the_cache_in_one_file_only(self):
        cache, target = self.tmp / "cache", self.tmp / "altered"
        source = cache / "TEST-09/node_modules/@stryker-mutator/core/bin/stryker.js"
        source.parent.mkdir(parents=True)
        source.write_text("original\n")
        (cache / "TEST-09/node_modules/mocha").mkdir()
        (cache / "TEST-09/node_modules/mocha/index.js").write_text("mocha\n")
        v2a.altered_copy(cache, "TEST-09", target)
        self.assertEqual(source.read_text(), "original\n")
        self.assertNotEqual((target / source.relative_to(cache)).read_text(), "original\n")
        self.assertEqual((target / "TEST-09/node_modules/mocha/index.js").read_text(), "mocha\n")


class DefinitionTests(unittest.TestCase):
    def test_the_cache_must_be_given_and_outside_the_repository(self):
        for argv in ([], ["--cache", str(ROOT / "cache")]):
            with self.subTest(argv=argv), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(v2a.main(argv), 2)

    def test_every_criterion_has_a_check_and_every_approved_roadmap_criterion_is_covered(self):
        criteria = vi.load(ROOT / v2a.CRITERIA)["criteria"]
        self.assertEqual(sorted(v2a.REQUIRED_CRITERIA.values()), sorted(v2a.CHECKS))
        self.assertEqual(v2a.engine.criteria_problems(criteria), [])
        self.assertEqual({n for c in criteria for n in c["roadmap"]}, {1, 2, 3, 4, 5})

    def test_every_phase_1_check_is_repeated_or_explained(self):
        self.assertEqual(set(v2a.REGRESSION) | set(v2a.REGRESSION_NOT_APPLICABLE), set(v1b.CHECKS))
        self.assertFalse(set(v2a.REGRESSION) & set(v2a.REGRESSION_NOT_APPLICABLE))

    def test_historical_files_include_every_earlier_verifier_and_its_evidence(self):
        for phase in ("0", "1a", "1b"):
            self.assertIn(f"scripts/verify_phase{phase}.py", v2a.HISTORICAL_FILES)
            self.assertIn(f"verification/evidence/phase-{phase}", v2a.HISTORICAL_FILES)


if __name__ == "__main__":
    unittest.main()
