"""The container and browser checks, which CI cannot run: LOCAL_ONLY there, stale after a change, required before a release.

Nothing here starts a container or a browser. Where a program is replaced by a stand-in, it says so.
"""
import ast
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

sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_ci  # noqa: E402

import check_completion as gate  # noqa: E402
import ci  # noqa: E402
import ci_results as cr  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SAMPLES = {"examples/integration-validation/service": ("containers", "STOCK-1", "StockLedger/Ledger.cs"),
           "examples/integration-validation/web": ("browser", "SEATS-1", "index.html")}
LOCAL = {project: form for project, (form, _, _) in SAMPLES.items()}
ENTRIES = [{"project": p, "claim": claim, "check": form, "status": "NOT_RUN"} for p, (form, claim, _) in SAMPLES.items()]


def policy(**changes):
    return {"schema": cr.POLICY_SCHEMA, "owners": ["o"], "protected": [], "projects": list(SAMPLES), "not_in_ci": {"containers": "needs Docker", "browser": "needs a browser"},
            "local_only": LOCAL, "checks": {"profiles": {"timeout_minutes": 2, "framework": True}, "evidence": {"timeout_minutes": 2}}, **changes}


def commit(folder):
    for command in (["init", "-q"], ["add", "-A"], ["-c", "user.name=f", "-c", "user.email=f@localhost", "commit", "-q", "-m", "x", "--allow-empty"]):
        subprocess.run(["git", *command], cwd=folder, check=True)


class RepositoryCase(unittest.TestCase):
    """A trusted revision and a candidate that hold the two samples and the files their checks depend on."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.base, self.candidate = self.tmp / "base", self.tmp / "candidate"
        for project in SAMPLES:
            shutil.copytree(ROOT / project, self.candidate / project, ignore=shutil.ignore_patterns("node_modules", "bin", "obj"))
        for name in {n for names in gate.RUNTIME_INPUTS.values() for n in names}:
            (self.candidate / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(ROOT / name, self.candidate / name)
        for project, (form, claim, _) in SAMPLES.items():  # so that a planted fault in one of the programs is not noticed only here
            self.edit(f"{project}/{self.record(project)}", lambda r: r.update(runtime_digest=gate.runtime_digest(form, self.candidate)))

    def record(self, project):
        return json.loads((self.candidate / project / f"claims/{SAMPLES[project][1]}.json").read_text())["evidence"][0]

    def edit(self, name, change):
        path = self.candidate / name
        data = json.loads(path.read_text())
        change(data)
        path.write_text(json.dumps(data))

    def run_ci(self, name, rules=None):
        """(exit code, output, result) of one check."""
        (self.base / "governance").mkdir(parents=True, exist_ok=True)
        (self.base / ci.POLICY).write_text(json.dumps(rules or policy()))
        commit(self.base)
        if name != "runtime":
            commit(self.candidate)
        results = Path(tempfile.mkdtemp(dir=self.tmp))
        with contextlib.redirect_stdout(io.StringIO()) as out:
            code = ci.run_check(name, self.base, self.candidate, self.tmp, results, "1")
        return code, out.getvalue(), json.loads((results / f"{name}.json").read_text())


class LocalEvidenceTests(RepositoryCase):
    """The check "evidence": records and settings are judged, the runtime check is reported as not run."""

    def test_the_runtime_check_is_reported_as_not_run_and_never_as_passed(self):
        code, out, result = self.run_ci("evidence")
        self.assertEqual((code, result["local_only"]), (0, ENTRIES), out)
        self.assertEqual({s["name"].rpartition(", ")[2] for s in result["steps"]}, {"records"}, "nothing says that it was run")
        self.assertEqual(out.count("runtime verification NOT_RUN"), 2, out)

    def test_a_change_of_a_sample_or_of_its_program_needs_a_new_local_run(self):
        for project, (form, claim, source) in SAMPLES.items():
            for name in (f"{project}/{source}", f"{project}/requirements.json", f"{project}/uag-profile.json", *gate.RUNTIME_INPUTS[form]):
                path = self.candidate / name
                kept = path.read_bytes()
                path.write_bytes(kept + b"\n")
                verdict, problems, _ = gate.recorded(self.candidate / project, self.candidate / project / f"claims/{claim}.json", self.candidate)
                self.assertEqual((verdict, {c for c, _ in problems}), ("REJECTED", {"E_STALE"}), name)
                path.write_bytes(kept)
        shared = self.candidate / "scripts/live_validation.py"  # both depend on it; the trusted revision still has the old one
        shared.write_text(shared.read_text() + "\n")
        code, out, result = self.run_ci("evidence")
        self.assertEqual((code, out.count("E_STALE"), result.get("local_only")), (1, 2, None), out)

    def test_a_record_that_does_not_name_its_program_is_stale(self):
        project = next(iter(SAMPLES))
        self.edit(f"{project}/{self.record(project)}", lambda r: r.pop("runtime_digest"))
        self.assertEqual(self.run_ci("evidence")[0], 1)

    def test_altered_evidence_and_a_dropped_requirement_are_still_noticed(self):
        project = next(iter(SAMPLES))
        report = self.candidate / project / self.record(project).replace(".json", ".report.json")
        report.write_text(report.read_text() + " ")
        code, out, _ = self.run_ci("evidence")
        self.assertEqual((code, "E_NO_EVIDENCE" in out), (1, True), out)

    def test_a_project_without_a_claim_of_its_runtime_check_fails(self):
        shutil.rmtree(self.candidate / next(iter(SAMPLES)) / "claims")
        code, out, _ = self.run_ci("evidence")
        self.assertEqual((code, "has no claim with consistent records" in out), (1, True), out)

    def test_only_the_named_projects_are_local(self):
        code, out, result = self.run_ci("evidence", policy(local_only={k: v for k, v in list(LOCAL.items())[:1]}))
        self.assertEqual((code, result["status"], result["local_only"]), (2, "BLOCKED", ENTRIES[:1]), out)


class RecordTests(unittest.TestCase):
    def test_the_records_of_the_samples_are_current(self):
        for project, (_, claim, _) in SAMPLES.items():
            verdict, problems, _ = gate.recorded(ROOT / project, ROOT / project / f"claims/{claim}.json")
            self.assertEqual((verdict, problems), ("CONSISTENT", []), "run the check again on a computer that has Docker and the browser")

    def test_everything_the_checks_import_is_covered(self):
        found, waiting = set(), ["live_validation"]
        while waiting:
            name = waiting.pop()
            if name in found or not (ROOT / f"scripts/{name}.py").is_file():
                continue
            found.add(name)
            for node in ast.walk(ast.parse((ROOT / f"scripts/{name}.py").read_text())):
                waiting += [a.name for a in node.names] if isinstance(node, ast.Import) else [node.module] if isinstance(node, ast.ImportFrom) else []
        for form, names in gate.RUNTIME_INPUTS.items():
            self.assertLessEqual({f"scripts/{n}.py" for n in found}, set(names), form)
            self.assertEqual([n for n in names if not (ROOT / n).is_file()], [], form)

    def test_a_new_record_names_its_program(self):
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
            gate.run(tmp, "R", "a", [sys.executable, "-c", ""], "browser:records/a.report.json")
            gate.run(tmp, "R", "b", [sys.executable, "-c", ""], "api:records/b.report.json")
            digests = [json.loads(Path(tmp, f"records/{n}.json").read_text()).get("runtime_digest") for n in "ab"]
        self.assertEqual(digests, [gate.runtime_digest("browser", ROOT), None])


class LocalGateTests(unittest.TestCase):
    def gate(self, evidence, **changes):
        rules = policy(**changes)
        found = [test_ci.result("profiles"), test_ci.result("evidence", local_only=evidence) if evidence is not None else test_ci.result("evidence")]
        return cr.gate(rules, test_ci.EXPECTED, found, {"*": "success"})

    def test_the_verdict_repeats_what_was_not_run(self):
        value = self.gate(ENTRIES)
        self.assertEqual((value["verdict"], value["local_only"]), ("PASS", ENTRIES))

    def test_a_result_that_hides_it_or_calls_it_passed_is_refused(self):
        for entries in (None, [], ENTRIES[:1], [{**ENTRIES[0], "status": "PASS"}, ENTRIES[1]], [*ENTRIES, {**ENTRIES[0], "project": "other"}],
                        [{**ENTRIES[0], "check": "browser"}, ENTRIES[1]], ["x"], [{**ENTRIES[0], "claim": None}, ENTRIES[1]]):
            self.assertEqual(self.gate(entries)["verdict"], "FAIL", entries)
        self.assertEqual(self.gate(ENTRIES, local_only={})["verdict"], "FAIL", "the policy decides, not the result")

    def test_the_policy_gives_a_reason_and_names_known_projects(self):
        self.assertEqual(cr.policy_problems(policy()), [])
        for change in ({"not_in_ci": {}}, {"not_in_ci": {"containers": " ", "browser": "x"}}, {"local_only": {"other": "browser"}}, {"local_only": ["x"]},
                       {"local_only": {**LOCAL, next(iter(LOCAL)): "api"}}, {"checks": {"profiles": {"timeout_minutes": 2}}}):
            self.assertTrue(cr.policy_problems(policy(**change)), change)

    def test_making_a_check_local_needs_an_owners_approval(self):
        before = policy(local_only={}, not_in_ci={})
        self.assertEqual(ci.weaker_policy(policy(), policy()), [])
        self.assertEqual([c for c, _ in ci.weaker_policy(before, policy())], ["E_POLICY_WEAKENED"] * 4)

    def test_the_status_at_github_says_so(self):
        case, sent = test_ci.VerdictTests(), []
        rules = {**test_ci.POLICY, "checks": {**test_ci.POLICY["checks"], "evidence": {"timeout_minutes": 5}}, **{k: policy()[k] for k in ("projects", "not_in_ci", "local_only")}}
        self.addCleanup(case.doCleanups)
        with mock.patch.object(test_ci, "POLICY", rules):
            case.setUp()
            case.results["evidence"]["local_only"] = ENTRIES
            request = case.request
            case.request = lambda path, data=None, raw=False: sent.append(data) if path.startswith("/statuses/") else request(path, data, raw)
            code, out = case.verdict()
        self.assertEqual((code, sent[0]["state"], sent[0]["description"].endswith("2 runtime checks LOCAL_ONLY, NOT_RUN here")), (0, "success", True), out)
        self.assertEqual(out.count("LOCAL_ONLY"), 2)


class ReleaseTests(RepositoryCase):
    """ci.py runtime. check_completion.py of the candidate is a labelled stand-in that notes its claim and exits as told."""

    def setUp(self):
        super().setUp()
        patch = mock.patch.dict(os.environ)
        patch.start()
        self.addCleanup(patch.stop)
        os.environ.pop("GITHUB_ACTIONS", None)

    def release(self, *codes, more=""):
        (self.candidate / "scripts/check_completion.py").write_text(
            f"import sys\nfrom pathlib import Path\nnote = Path({str(self.tmp / 'note')!r})\nseen = note.read_text() if note.exists() else ''\n"
            f"note.write_text(seen + sys.argv[4].rpartition('/')[2] + ' ')\n{more}sys.exit({codes}[len(seen.split())])\n")
        commit(self.candidate)
        return self.run_ci("runtime")

    def test_a_release_needs_every_local_check_to_be_accepted(self):
        for codes, status in (((0, 0), "PASS"), ((0, 1), "FAIL"), ((2, 0), "BLOCKED")):
            (self.tmp / "note").unlink(missing_ok=True)
            code, out, result = self.release(*codes)
            self.assertEqual((code, result["status"], (self.tmp / "note").read_text()), ({"PASS": 0, "FAIL": 1, "BLOCKED": 2}[status], status, "STOCK-1.json SEATS-1.json "), out)
            self.assertEqual(result["candidate"], ci.revision(self.candidate))

    def test_it_never_passes_at_github_or_for_uncommitted_files(self):
        with mock.patch.dict(os.environ, GITHUB_ACTIONS="true"):
            code, out, _ = self.release(0, 0)
        self.assertEqual((code, "NOT_RUN at GitHub" in out, (self.tmp / "note").exists()), (2, True, False), out)
        (self.candidate / "new").write_text("x")
        code, out, _ = self.run_ci("runtime")
        self.assertEqual((code, "no clean checkout" in out), (2, True), out)

    def test_a_candidate_that_changes_meanwhile_is_no_pass(self):
        code, out, _ = self.release(0, 0, more=f"Path({str(self.candidate / 'new')!r}).write_text('x')\n")
        self.assertEqual((code, "E_STALE" in out), (1, True), out)

    def test_a_sample_without_a_claim_is_no_pass(self):
        shutil.rmtree(self.candidate / next(iter(SAMPLES)) / "claims")
        self.assertEqual(self.release(0, 0)[0], 1)

    def test_its_result_opens_no_gate(self):
        found = [test_ci.result("profiles"), test_ci.result("evidence", local_only=ENTRIES), test_ci.result("runtime")]
        self.assertEqual(cr.gate(policy(), test_ci.EXPECTED, found, {"*": "success"})["verdict"], "FAIL")


if __name__ == "__main__":
    unittest.main()
