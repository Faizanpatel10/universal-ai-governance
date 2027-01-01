"""CI: the gate, the comparison with the trusted revision, the sandbox, and the verdict from GitHub's API.

GitHub's API is a labelled stand-in. The gate's results are built by hand; scripts/verify_phase3b.py runs
the real checks on real revisions.
"""
import contextlib
import copy
import hashlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import ci  # noqa: E402
import ci_results as cr  # noqa: E402
import local_ci  # noqa: E402
import runner_check  # noqa: E402
import test_results as results  # noqa: E402

POLICY = {"schema": cr.POLICY_SCHEMA, "owners": ["owner", "second"], "protected": ["scripts/", "*uag-profile.json"], "projects": ["."],
          "checks": {"changes": {"timeout_minutes": 5}, "tests": {"timeout_minutes": 5}}}
COMMIT = "c" * 40
BLOB = "c1b0730e0133447badcfd47fd144e254807b06e1"  # Git's id of a file or link that contains x
EXPECTED = {"candidate": {"commit": COMMIT, "tree": "t"}, "trusted": {"commit": "b", "policy": "p"}, "run": "7"}


def result(name, code=0, **changes):
    status = {0: "PASS", 2: "BLOCKED"}.get(code, "FAIL")
    return {"schema": cr.SCHEMA, "check": name, "status": status, "candidate": {**EXPECTED["candidate"], "clean": True},
            "trusted": {**EXPECTED["trusted"], "clean": True}, "run": "7", "steps": [{"name": "s", "exit_code": code, "output": "x"}],
            "problems": [], "needs_approval": [], **changes}


def review(state="APPROVED", user="owner", commit=COMMIT, at="2026-01-01"):
    return {"user": user, "state": state, "commit": commit, "submitted_at": at}


class GateTests(unittest.TestCase):
    def gate(self, found, verdict, *codes, jobs=None, reviews=()):
        jobs = {"changes": "success", "tests": "success"} if jobs is None else jobs
        value = cr.gate(POLICY, EXPECTED, found, jobs, reviews)
        self.assertEqual((value["verdict"], {c for c, _ in value["problems"]}), (verdict, set(codes)), value["problems"])
        return value

    def test_all_required_checks_passing_is_a_pass(self):
        self.gate([result("changes"), result("tests")], "PASS")
        self.gate([result("changes"), result("tests")], "PASS", jobs={"*": "success"})

    def test_a_missing_failed_or_blocked_check_keeps_the_gate_closed(self):
        self.gate([result("changes")], "BLOCKED", "E_CHECK_MISSING", jobs={"*": "success"})
        self.gate([], "BLOCKED", "E_CHECK_MISSING")
        self.gate([result("changes"), result("tests", 1)], "FAIL", "E_CHECK_FAILED", jobs={"changes": "success", "tests": "failure"})
        self.gate([result("changes"), result("tests", 2)], "BLOCKED", "E_CHECK_BLOCKED", jobs={"changes": "success", "tests": "failure"})
        self.gate([result("changes"), result("tests", steps=[], status="BLOCKED")], "BLOCKED", "E_CHECK_BLOCKED", jobs={"changes": "success", "tests": "failure"})

    def test_a_cancelled_or_skipped_job_does_not_count_even_with_a_result(self):
        both = [result("changes"), result("tests")]
        for conclusion, verdict, code in (("cancelled", "BLOCKED", "E_CHECK_CANCELLED"), ("timed_out", "BLOCKED", "E_CHECK_CANCELLED"), ("skipped", "FAIL", "E_CHECK_SKIPPED")):
            self.gate(both, verdict, code, jobs={"changes": "success", "tests": conclusion})

    def test_not_applicable_is_no_answer_to_a_required_check(self):
        self.gate([result("changes"), result("tests", 4)], "FAIL", "E_CHECK_SKIPPED", "E_CHECK_FAILED", jobs={"changes": "success", "tests": "failure"})

    def test_contradictions_are_refused(self):
        good = result("changes")
        self.gate([good, result("tests", 1)], "FAIL", "E_CONTRADICTION", "E_CHECK_FAILED")
        self.gate([good, result("tests")], "FAIL", "E_CONTRADICTION", jobs={"changes": "success", "tests": "failure"})
        self.gate([good, result("tests")], "FAIL", "E_CONTRADICTION", jobs={"*": "failure"})
        self.gate([good, result("tests"), result("tests")], "FAIL", "E_CONTRADICTION")
        self.gate([good, result("tests"), result("other")], "FAIL", "E_CONTRADICTION")
        self.gate([good, result("tests", 1, status="PASS")], "FAIL", "E_CONTRADICTION")
        self.gate([good, result("tests", problems=[["E_X", "x"]])], "FAIL", "E_CONTRADICTION")

    def test_a_report_is_judged_again(self):
        report = {"schema": "uag-supply-chain-report/1", "database": {"state": "MISSING", "detail": "x"}, "scans": []}
        step = {"name": "s", "exit_code": 0, "output": "", "report": {"format": "supply_chain", "policy": {}, "data": report}}
        self.gate([result("changes"), result("tests", steps=[step])], "FAIL", "E_CONTRADICTION")

    def test_a_log_is_read_again(self):
        def with_log(log, *expected):
            return [result("changes"), result("tests", steps=[{"name": "s", "exit_code": 0, "output": "", "log": log, "expected": list(expected)}])]
        log = "test_a (m.T.test_a) ... ok\ntest_b (m.T.test_b) ... ok\n\nRan 2 tests in 0.1s\n\nOK\n"
        self.gate(with_log(log), "PASS")
        self.gate(with_log(log, "test_x.T.test_gone"), "FAIL", "E_CONTRADICTION")
        self.gate(with_log(log.replace("Ran 2", "Ran 3")), "FAIL", "E_CONTRADICTION")
        self.gate(with_log("nothing"), "FAIL", "E_CONTRADICTION")

    def test_results_belong_to_one_commit_policy_and_run(self):
        for change in ({"candidate": {"commit": "x", "tree": "t", "clean": True}}, {"candidate": {"commit": COMMIT, "tree": "x", "clean": True}},
                       {"candidate": {"commit": COMMIT, "tree": "t", "clean": False}}, {"trusted": {"commit": "x", "policy": "p"}},
                       {"trusted": {"commit": "b", "policy": "x"}}, {"run": "8"}):
            self.gate([result("changes"), result("tests", **change)], "FAIL", "E_STALE")

    def test_unreadable_results_are_refused(self):
        self.gate([result("changes"), result("tests"), None, {"schema": "x"}], "FAIL", "E_RESULT")
        broken = result("tests")
        del broken["steps"]
        self.gate([result("changes"), broken], "FAIL", "E_RESULT")

    def test_a_protected_change_needs_the_owner_s_approval_of_this_commit(self):
        found = [result("changes", needs_approval=[["E_POLICY_WEAKENED", "x"]]), result("tests")]
        self.assertEqual(self.gate(found, "PASS", reviews=[review()])["approved_by"], ["owner"])
        for reviews in ([], [review(user="agent")], [review(commit="d" * 40)], [review("COMMENTED")], [review(), review("DISMISSED", at="2026-01-02")],
                        [review(), review("CHANGES_REQUESTED", at="2026-01-02")], [review(), review("CHANGES_REQUESTED", user="second")]):
            self.gate(found, "FAIL", "E_NOT_APPROVED", reviews=reviews)

    def test_an_unusable_policy_is_reported(self):
        self.assertEqual(cr.policy_problems(POLICY), [])
        for change in ({"schema": "x"}, {"checks": {}}, {"checks": {"tests": {}}}, {"checks": {"tests": {"timeout_minutes": 600}}}, {"owners": "owner"}):
            self.assertTrue(cr.policy_problems({**POLICY, **change}), change)
        self.assertEqual(cr.policy_problems(ci.load_policy(ROOT)), [])
        self.assertEqual(set(ci.load_policy(ROOT)["checks"]), set(ci.CHECKS))


class ChangeTests(unittest.TestCase):
    """What a candidate changed, on real Git repositories."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp, self.base = Path(tmp.name), Path(tmp.name) / "base"
        self.profile = {"enforcement": {"approvers": ["owner"], "exceptions": [], "checks": {"secrets": {"mandatory": True, "history": True}}},
                        "supply_chain": {"fail_on": ["HIGH", "CRITICAL", "MEDIUM"], "images": ["x"], "database_max_age_hours": 24}}
        self.requirements = {"requirements": {"R": {"required_tests": ["a", "b"], "required_checks": ["mutation"], "red_green": True}}}
        self.write(self.base, {ci.POLICY: json.dumps(POLICY), "uag-profile.json": json.dumps(self.profile), "requirements.json": json.dumps(self.requirements),
                               "scripts/x.py": "1", "tests/test_a.py": "import unittest\nclass T(unittest.TestCase):\n    def test_one(self): pass\n    def test_two(self): pass\n"})
        self.git(self.base, "init", "-q")
        self.commit(self.base)

    def git(self, cwd, *args):
        subprocess.run(["git", "-c", "user.name=f", "-c", "user.email=f@localhost", *args], cwd=cwd, check=True, capture_output=True)

    def commit(self, project):
        self.git(project, "add", "-A")
        self.git(project, "commit", "-q", "--allow-empty", "-m", "x")

    def write(self, project, files):
        for name, text in files.items():
            (project / name).parent.mkdir(parents=True, exist_ok=True)
            (project / name).write_text(text)

    def changes(self, files=(), remove=()):
        candidate = Path(tempfile.mkdtemp(dir=self.tmp)) / "c"
        self.git(self.tmp, "clone", "-q", str(self.base), str(candidate))
        self.write(candidate, dict(files))
        for name in remove:
            (candidate / name).unlink()
        self.commit(candidate)
        policy = {**POLICY, "protected": [*POLICY["protected"], "governance/", "*requirements.json"]}
        check = ci.Check(self.base, candidate, None, policy, "changes", self.tmp)
        ci.changes(check)
        return [tuple(e) for e in check.needs_approval]

    def codes(self, *args, **kwargs):
        return {code for code, _ in self.changes(*args, **kwargs)}

    def test_an_ordinary_change_needs_no_approval(self):
        self.assertEqual(self.changes({"app.py": "x", "tests/test_b.py": "import unittest\nclass U(unittest.TestCase):\n    def test_three(self): pass\n"}), [])

    def test_a_protected_file_changed_added_or_removed_needs_one(self):
        self.assertEqual(self.changes({"scripts/x.py": "2"}), [("E_PROTECTED_CHANGE", "scripts/x.py")])
        self.assertEqual(self.changes({"scripts/y.py": "2"}), [("E_PROTECTED_CHANGE", "scripts/y.py")])
        self.assertEqual(self.changes(remove=["scripts/x.py"]), [("E_PROTECTED_CHANGE", "scripts/x.py")])
        self.assertEqual(self.changes({"sub/uag-profile.json": "{}"}), [("E_PROTECTED_CHANGE", "sub/uag-profile.json")])

    def test_a_check_owner_or_protected_path_changed_in_the_policy_is_named(self):
        policy = copy.deepcopy(POLICY)
        del policy["checks"]["tests"]
        self.assertIn(("E_CHECK_REMOVED", f"{ci.POLICY}: the check tests"), self.changes({ci.POLICY: json.dumps(policy)}))
        for change in ({"owners": ["owner", "agent"]}, {"protected": []}, {"projects": []}):
            self.assertIn("E_POLICY_WEAKENED", self.codes({ci.POLICY: json.dumps({**POLICY, **change})}), change)
        self.assertIn("E_CHECK_REMOVED", self.codes({ci.POLICY: "{"}))

    def test_each_way_to_weaken_a_profile_is_named(self):
        def without(*path):
            value = copy.deepcopy(self.profile)
            place = value
            for name in path[:-1]:
                place = place[name]
            del place[path[-1]]
            return value

        def changed(section, **values):
            return {**self.profile, section: {**self.profile[section], **values}}
        for value in (without("enforcement"), without("supply_chain"), without("enforcement", "checks", "secrets"), changed("enforcement", exceptions=[{"rule": "x"}]),
                      changed("enforcement", approvers=["owner", "agent"]), changed("enforcement", checks={"secrets": {"mandatory": False, "history": True}}),
                      changed("enforcement", checks={"secrets": {"mandatory": True}}), changed("supply_chain", fail_on=["HIGH", "CRITICAL"]),
                      changed("supply_chain", images=[]), changed("supply_chain", database_max_age_hours=100), changed("supply_chain", exceptions=[{"id": "x"}])):
            self.assertIn("E_POLICY_WEAKENED", self.codes({"uag-profile.json": json.dumps(value)}), value)
        self.assertEqual(self.codes({"uag-profile.json": json.dumps(self.profile, indent=1)}), {"E_PROTECTED_CHANGE"})

    def test_each_way_to_weaken_a_requirement_is_named(self):
        spec = self.requirements["requirements"]["R"]
        for value in ({}, {"R": {**spec, "required_tests": ["a"]}}, {"R": {**spec, "required_checks": []}}, {"R": {**spec, "red_green": False}},
                      {"R": {**spec, "allowed_skips": {"a": "why"}}}):
            self.assertIn("E_POLICY_WEAKENED", self.codes({"requirements.json": json.dumps({"requirements": value})}), value)

    def test_removed_and_skipped_tests_are_named(self):
        text = "import unittest\nclass T(unittest.TestCase):\n    def test_one(self): pass\n"
        self.assertEqual(self.changes({"tests/test_a.py": text}), [("E_TEST_REMOVED", "test_a.T.test_two")])
        self.assertEqual(self.codes({"tests/test_a.py": text + "    @unittest.skip('x')\n    def test_two(self): pass\n"}), {"E_TEST_SKIPPED"})
        self.assertEqual(self.codes({"tests/test_a.py": "not python ("}), {"E_TEST_REMOVED"})

    def test_a_result_is_bound_to_the_commit_and_a_dirty_tree_is_noticed(self):
        self.assertTrue(ci.revision(self.base)["clean"])
        (self.base / "new").write_text("x")
        self.assertFalse(ci.revision(self.base)["clean"])

    def test_reading_a_candidate_leaves_its_index_alone(self):
        index, file = self.base / ".git/index", self.base / "scripts/x.py"
        before = index.read_bytes()
        os.utime(file, (1, 1))  # "git status" would now write the index again, under a lock file that a parallel copy trips over
        self.assertTrue(ci.revision(self.base)["clean"])
        self.assertEqual(index.read_bytes(), before)

    def test_without_a_trusted_policy_nothing_is_decided(self):
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(ci.main(["plan", "--base", tmp]), 2)
        self.assertIn("E_NO_TRUSTED_REVISION", out.getvalue())


class SandboxTests(unittest.TestCase):
    """The real sandbox. The programs in it try to reach what they must not."""

    def run_in(self, script, keep=(), timeout=30, place=None):
        with tempfile.TemporaryDirectory(dir=place) as tmp:
            project = Path(tmp) / "p"
            project.mkdir()
            (project / "file").write_text("candidate")
            Path(tmp, "result.json").write_text("result")
            return ci.sandbox(["sh", "-c", script.replace("@TMP@", tmp).replace("@REPO@", str(ROOT))], project, list(keep), timeout, tmp)[:2]

    def test_it_sees_its_files_and_passes_on_the_exit_code(self):
        self.assertEqual(self.run_in("cat file; exit 3"), (3, "candidate"))

    def test_results_home_and_environment_are_out_of_reach(self):
        for place in ("/tmp", "/var/tmp"):
            with self.subTest(place=place), mock.patch.dict("os.environ", GITHUB_TOKEN="none", GITHUB_ENV="/x"):
                _, out = self.run_in("ls @TMP@/result.json 2>/dev/null; ls -A /home /root | grep -v '^/' | grep -c .; ls -A /run | grep -vxc mount; "
                                     "env | grep -c GITHUB; umount /tmp 2>/dev/null && echo unmounted", place=place)
                self.assertEqual(out, "0\n0\n0\n")  # entries in home directories, in /run, and variables of the runner

    def test_there_is_no_network_no_capability_and_no_other_process(self):
        code, out = self.run_in("grep CapEff /proc/self/status; tail -n +3 /proc/net/dev | grep -vc ' lo:'; ls /proc | grep -c '^[0-9]'; id -u")
        caps, others, processes, uid = out.splitlines()
        self.assertEqual((caps.split()[1], others, uid), ("0" * 16, "0", "1000"))
        self.assertLess(int(processes), 8)

    def test_the_node_of_this_computer_is_found_inside(self):
        """Without it every claim that rests on Mocha is BLOCKED in CI. The program is a stand-in; it only says its name."""
        with tempfile.TemporaryDirectory(dir=Path.home()) as home:
            node = Path(home) / "bin/node"
            node.parent.mkdir()
            node.write_text("#!/bin/sh\necho the node of this computer\n")
            node.chmod(0o755)
            with mock.patch.dict("os.environ", PATH=f"{node.parent}:{os.environ['PATH']}"):
                keep = ci.tools_for(mock.Mock(cache=None))
            self.assertEqual(self.run_in("node", keep=keep), (0, "the node of this computer\n"))
        with mock.patch("shutil.which", return_value=None):
            self.assertEqual(ci.tools_for(mock.Mock(cache=None)), [ci.FRAMEWORK])

    def test_what_is_kept_is_read_only(self):
        with tempfile.TemporaryDirectory(dir=Path.home()) as kept:
            (Path(kept) / "tool").write_text("tool")
            code, out = self.run_in(f"cat {kept}/tool; (echo changed > {kept}/tool) 2>/dev/null || echo refused", keep=[Path(kept)])
            self.assertEqual((out, (Path(kept) / "tool").read_text()), ("toolrefused\n", "tool"))

    def test_time_is_limited(self):
        with self.assertRaisesRegex(ci.Blocked, "longer than 1 seconds"):
            self.run_in("sleep 20", timeout=1)


def github_answer(project):
    """STAND-IN for GitHub's recursive tree of HEAD: with folders, as the recorded answer has them, from real Git objects."""
    listed = subprocess.run(["git", "ls-tree", "-r", "-t", "-z", "HEAD"], cwd=project, check=True, capture_output=True, text=True).stdout
    rows = [(*line.partition("\t")[0].split(), line.partition("\t")[2]) for line in listed.split("\0") if line]
    return {"sha": ci.revision(project)["tree"], "url": "u", "truncated": False,
            "tree": [{"mode": mode, "type": kind, "sha": sha, "path": path, "url": "u"} for mode, kind, sha, path in rows]}


class VerdictTests(unittest.TestCase):
    """The privileged workflow's part, with a stand-in for GitHub's API."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.base = self.tmp / "base"
        for name, text in {ci.POLICY: json.dumps(POLICY), ".github/workflows/governance.yml": "on: x", ".github/actions/a/action.yml": "x", "a.txt": "x"}.items():
            (self.base / name).parent.mkdir(parents=True, exist_ok=True)
            (self.base / name).write_text(text)
        (self.base / ".github/link").symlink_to("workflows")
        self.git(self.base, "init", "-q")
        self.git(self.base, "add", "-A")
        self.git(self.base, "update-index", "--add", "--cacheinfo", f"160000,{'5' * 40},.github/module")
        self.git(self.base, "commit", "-q", "-m", "x")
        self.candidate = self.tmp / "candidate"
        self.git(self.tmp, "clone", "-q", str(self.base), str(self.candidate))
        self.statuses, self.reviews = [], []
        self.run_info = {"id": 7, "head_sha": COMMIT, "path": ".github/workflows/governance.yml", "event": "pull_request", "html_url": "u"}
        self.jobs = [{"name": f"checks / check ({n})", "conclusion": "success"} for n in POLICY["checks"]]
        self.digest, self.missing_jobs = None, 0
        self.change(lambda: (self.candidate / "a.txt").write_text("harmless"))

    def git(self, project, *args):
        subprocess.run(["git", "-c", "user.name=f", "-c", "user.email=f@localhost", *args], cwd=project, check=True, capture_output=True)

    def change(self, do, *index):
        """A commit of the candidate, GitHub's answer for its tree, and results made for it."""
        do()
        self.git(self.candidate, "add", "-A", ".github/workflows", ".github/actions", "a.txt") if not index else self.git(self.candidate, *index)
        self.git(self.candidate, "commit", "-q", "-m", "y")
        self.answer = github_answer(self.candidate)
        trusted = ci.revision(self.base)["commit"]
        bound = {"candidate": {"commit": COMMIT, "tree": self.answer["sha"], "clean": True},
                 "trusted": {"commit": trusted, "clean": True, "policy": hashlib.sha256((self.base / ci.POLICY).read_bytes()).hexdigest()}}
        self.results = {n: result(n, **bound) for n in POLICY["checks"]}

    def artifact(self, name):
        data = io.BytesIO()
        with zipfile.ZipFile(data, "w") as bundle:
            bundle.writestr(f"{name}.json", json.dumps(self.results[name]))
        return data.getvalue()

    def request(self, path, data=None, raw=False):
        if path.startswith("/statuses/"):
            return self.statuses.append((path, data["state"], data["context"]))
        if raw:
            return self.artifact(path.split("/")[3])
        path = path.partition("per_page")[0].rstrip("?&")
        artifacts = [{"name": f"uag-result-{n}", "expired": False, "id": n, "digest": self.digest or f"sha256:{hashlib.sha256(self.artifact(n)).hexdigest()}"} for n in self.results]
        return {"/actions/runs/7": self.run_info, f"/commits/{COMMIT}/pulls": [{"state": "open", "number": 3, "head": {"sha": COMMIT}}],
                "/actions/runs/7/jobs?filter=latest": {"total_count": len(self.jobs) + self.missing_jobs, "jobs": self.jobs},
                "/actions/runs/7/artifacts": {"total_count": len(artifacts), "artifacts": artifacts},
                f"/git/commits/{COMMIT}": {"tree": {"sha": self.results["changes"]["candidate"]["tree"]}},
                f"/git/trees/{self.results['changes']['candidate']['tree']}?recursive=1": self.answer, f"/git/trees/{COMMIT}?recursive=1": self.answer,
                "/pulls/3/reviews": self.reviews}[path]

    def verdict(self):
        github = ci.GitHub("example/none", "stand-in")
        with mock.patch.object(github, "request", self.request), contextlib.redirect_stdout(io.StringIO()) as out:
            return ci.verdict(github, self.base, "7", self.tmp / "out"), out.getvalue()

    def test_a_good_run_sets_success_on_the_exact_commit(self):
        self.assertEqual(self.verdict()[0], 0)
        self.assertEqual(self.statuses, [(f"/statuses/{COMMIT}", "success", "uag/verdict")])

    def test_the_folders_that_github_lists_are_no_change_of_a_workflow(self):
        self.assertIn(("040000", "tree", ".github/workflows"), [(e["mode"], e["type"], e["path"]) for e in self.answer["tree"]])
        self.assertEqual(self.verdict()[0], 0)
        files = ci.github_tree(self.answer, self.answer["sha"])
        self.assertEqual(files, ci.tree(self.candidate))
        self.assertEqual({p: v.split()[0] for p, v in ci.steering(files).items()}, {".github/actions/a/action.yml": "100644", ".github/link": "120000",
                                                                                      ".github/module": "160000", ".github/workflows/governance.yml": "100644"})

    def test_every_kind_of_change_in_the_github_folder_is_noticed(self):
        folder, workflow = self.candidate / ".github", self.candidate / ".github/workflows/governance.yml"

        def replaced_by_link():
            workflow.unlink()
            workflow.symlink_to("../../a.txt")
        cases = {
            "content": (lambda: workflow.write_text("on: y"),), "added": (lambda: (folder / "workflows/new.yml").write_text("on: x"),),
            "added in a new folder": (lambda: None, "update-index", "--add", "--cacheinfo", f"100644,{BLOB},.github/other/x"),
            "removed": (workflow.unlink,), "moved": (lambda: workflow.rename(folder / "workflows/b.yml"),), "made a program": (lambda: workflow.chmod(0o755),),
            "file replaced by a link": (replaced_by_link,),
            "link changed": (lambda: None, "update-index", "--cacheinfo", f"120000,{BLOB},.github/link"),
            "link added": (lambda: None, "update-index", "--add", "--cacheinfo", f"120000,{BLOB},.github/workflows/l.yml"),
            "submodule moved on": (lambda: None, "update-index", "--cacheinfo", f"160000,{'6' * 40},.github/module"),
            "submodule added": (lambda: None, "update-index", "--add", "--cacheinfo", f"160000,{'6' * 40},.github/workflows/m"),
            "folder removed": (lambda: None, "rm", "-r", "-q", "--cached", ".github")}
        start = subprocess.run(["git", "rev-parse", "HEAD"], cwd=self.candidate, check=True, capture_output=True, text=True).stdout.strip()
        for label, (do, *index) in cases.items():
            with self.subTest(label):
                self.git(self.candidate, "reset", "-q", "--hard", start)
                self.change(do, *index)
                code, out = self.verdict()
                self.assertEqual((code, self.statuses[-1][1], "E_WORKFLOW_CHANGED" in out), (1, "failure", True), out)

    def test_a_link_in_place_of_the_github_folder_is_noticed(self):
        self.git(self.candidate, "rm", "-r", "-q", "--cached", ".github")
        self.change(lambda: None, "update-index", "--add", "--cacheinfo", f"120000,{BLOB},.github")
        code, out = self.verdict()
        self.assertEqual((code, "E_WORKFLOW_CHANGED" in out, list(ci.steering(ci.github_tree(self.answer, self.answer["sha"])))), (1, True, [".github"]))

    def assert_refused(self, answer, label):
        with self.subTest(label):
            self.answer = answer
            with self.assertRaisesRegex(ci.Blocked, "E_TREE"):
                self.verdict()
            self.assertEqual(self.statuses, [])

    def test_a_malformed_cut_off_or_altered_list_of_files_is_refused(self):
        good = self.answer

        def edited(change):
            answer = copy.deepcopy(good)
            change(answer)
            return answer
        entry = next(i for i, e in enumerate(good["tree"]) if e["path"] == ".github/workflows/governance.yml")
        folder = next(i for i, e in enumerate(good["tree"]) if e["path"] == ".github/workflows")
        for label, answer in {"no object": [], "nothing": None, "error": {"message": "x"}, "no list": {**good, "tree": {}}, "empty": {**good, "tree": []},
                              "truncated": {**good, "truncated": True}, "truncated unknown": {k: v for k, v in good.items() if k != "truncated"},
                              "truncated as text": {**good, "truncated": "false"}, "another tree": {**good, "sha": "0" * 40}}.items():
            self.assert_refused(answer, label)
        for label, change in {
                "entry no object": lambda a: a["tree"].__setitem__(entry, "x"), "entry missing": lambda a: a["tree"].pop(entry), "folder missing": lambda a: a["tree"].pop(folder),
                "entry twice": lambda a: a["tree"].append(a["tree"][entry]), "entry added": lambda a: a["tree"].append({**a["tree"][entry], "path": "more"}),
                "folder without contents": lambda a: a["tree"].append({"mode": "040000", "type": "tree", "sha": "4b825dc642cb6eb9a060e54bf8d69288fbee4904", "path": "e"}),
                "other content": lambda a: a["tree"][entry].update(sha="0" * 40), "no id": lambda a: a["tree"][entry].update(sha="x"), "id is no text": lambda a: a["tree"][entry].update(sha=1),
                "path renamed": lambda a: a["tree"][entry].update(path=".github/workflows/other.yml"), "type of a folder": lambda a: a["tree"][entry].update(type="tree"),
                "file called a submodule": lambda a: a["tree"][entry].update(type="commit"), "called a folder": lambda a: a["tree"][entry].update(type="tree", mode="040000"), "unknown mode": lambda a: a["tree"][entry].update(mode="100600"),
                "program called a file": lambda a: a["tree"][entry].update(mode="100755"), "no path": lambda a: a["tree"][entry].pop("path")}.items():
            self.assert_refused(edited(change), label)

    def test_the_answer_recorded_from_github_is_read_as_git_reads_the_tree(self):
        recorded = json.loads((ROOT / "tests/recorded_github_tree.json").read_text(encoding="utf-8"))
        files = ci.github_tree(recorded, recorded["sha"])
        self.assertEqual([f"{v}\t{p}" for p, v in sorted(ci.steering(files).items())], recorded["git_ls_tree_of_the_workflows"])
        folders = {e["path"] for e in recorded["tree"] if e["type"] == "tree"}
        self.assertIn(".github/workflows", folders)
        self.assertEqual({e["path"] for e in recorded["tree"]} - set(files), folders)
        for number in range(0, len(recorded["tree"]), 50):
            with self.assertRaises(ci.Blocked):
                ci.github_tree({**recorded, "tree": recorded["tree"][:number] + recorded["tree"][number + 1:]}, recorded["sha"])

    def test_an_incomplete_list_of_jobs_or_a_malformed_one_is_refused(self):
        self.missing_jobs = 1
        with self.assertRaisesRegex(ci.Blocked, "2 of 3 entries"):
            self.verdict()
        self.missing_jobs, self.jobs = 0, ["x"]
        with self.assertRaisesRegex(ci.Blocked, "not a list of entries"):
            self.verdict()
        self.assertEqual(self.statuses, [])

    def test_results_from_changed_workflow_files_need_the_owner(self):
        self.change(lambda: (self.candidate / ".github/workflows/governance.yml").write_text("on: y"))
        code, out = self.verdict()
        self.assertEqual((code, self.statuses[-1][1]), (1, "failure"))
        self.assertIn("E_WORKFLOW_CHANGED", out)
        self.reviews = [{"user": {"login": "owner"}, "state": "APPROVED", "commit_id": COMMIT, "submitted_at": "2026-01-01"}]
        self.assertEqual((self.verdict()[0], self.statuses[-1][1]), (0, "success"))

    def test_a_job_that_failed_contradicts_a_result_that_passed(self):
        self.jobs[1]["conclusion"] = "failure"
        code, out = self.verdict()
        self.assertEqual((code, self.statuses[-1][1], "E_CONTRADICTION" in out), (1, "failure", True))

    def test_an_artifact_that_github_did_not_record_is_refused(self):
        self.digest = "sha256:0"
        with self.assertRaises(ci.Blocked):
            self.verdict()
        self.assertEqual(self.statuses, [])

    def test_results_made_against_an_older_trusted_revision_are_stale(self):
        (self.base / "more").write_text("x")
        subprocess.run(["git", "add", "-A"], cwd=self.base, check=True)
        subprocess.run(["git", "-c", "user.name=f", "-c", "user.email=f@localhost", "commit", "-q", "-m", "y"], cwd=self.base, check=True)
        code, out = self.verdict()
        self.assertEqual((code, "E_STALE" in out), (1, True))

    def test_another_workflow_or_event_sets_no_status(self):
        for change in ({"path": ".github/workflows/other.yml"}, {"event": "push"}):
            self.run_info.update(change)
            self.assertIn("NOT_APPLICABLE", self.verdict()[1])
        self.assertEqual(self.statuses, [])

    def test_text_of_the_candidate_cannot_give_github_a_command(self):
        self.assertNotIn("::", ci.printable("::set-env name=x::y\n::add-mask::"))
        self.assertNotIn("\n", ci.printable("a\nb"))


class LocalJudgeTests(unittest.TestCase):
    """The judges of the act and runner adapters."""

    def act(self, code=0, jobs=None, required=("a",), **changes):
        jobs = {"a": {"result": "success", "steps": [["s", "success"]]}} if jobs is None else jobs
        report = {"exit_code": code, "jobs": jobs, "required": list(required), "workflow_problems": [], "still_there": [],
                  "containers": [{"started": True, "removed": True, "left_over": False, "unsafe": []}], **changes}
        verdict, problems, _ = local_ci.judge(report)
        return verdict, {c for c, _ in problems}

    def test_act_passes_only_with_every_job_present_and_successful(self):
        failed = {"a": {"result": "failure", "steps": [["s", "failure"]]}}
        self.assertEqual(self.act(), ("PASS", set()))
        self.assertEqual(self.act(1, failed), ("FAIL", {"E_JOB_FAILED"}))
        self.assertEqual(self.act(0, failed), ("FAIL", {"E_JOB_FAILED", "E_CONTRADICTION"}))
        self.assertEqual(self.act(1), ("FAIL", {"E_CONTRADICTION"}))
        self.assertEqual(self.act(required=("a", "b")), ("FAIL", {"E_JOB_MISSING"}))
        self.assertEqual(self.act(jobs={}, required=(), containers=[]), ("FAIL", {"E_JOB_MISSING"}))

    def test_act_must_not_get_power_over_the_host_or_leave_anything(self):
        container = {"started": True, "removed": True, "left_over": False, "unsafe": ["privileged"]}
        self.assertEqual(self.act(containers=[container]), ("FAIL", {"E_UNSAFE_CONTAINER"}))
        self.assertEqual(self.act(still_there=["x"]), ("FAIL", {"E_NOT_CLEANED_UP"}))
        self.assertEqual(self.act(workflow_problems=[["E_WORKFLOW_SECRET", "x"]]), ("FAIL", {"E_WORKFLOW_SECRET"}))

    def test_act_s_log_is_read_by_job(self):
        log = "\n".join(["noise", json.dumps({"jobID": "a", "stage": "Main", "step": "s", "stepResult": "failure"}), json.dumps({"jobID": "a", "jobResult": "failure"}), "[]"])
        self.assertEqual(local_ci.jobs_of(log), {"a": {"result": "failure", "steps": [["s", "failure"]]}})

    def test_no_completion_claim_can_cite_a_local_rehearsal(self):
        self.assertFalse({"act", "local_ci", "runner"} & set(results.REPORT_FORMATS))

    def test_the_runner_must_be_the_pinned_one_unregistered_and_report_both_ways(self):
        job = {"success": {"exit_code": 100, "conclusion": "succeeded", "step_ran": True}, "failure": {"exit_code": 102, "conclusion": "failed", "step_ran": True}}
        good = {"version": "1", "commit": "c", "pinned_version": "1", "pinned_commit": "c", "credentials": [],
                "unregistered_start": {"exit_code": 1, "says_not_configured": True}, "jobs": job}
        self.assertEqual(runner_check.judge(good)[0], "PASS")
        for change, code in (({"commit": "d"}, "E_IDENTITY"), ({"credentials": [".credentials"]}, "E_REGISTRATION"),
                             ({"unregistered_start": {"exit_code": 0, "says_not_configured": True}}, "E_REGISTRATION"),
                             ({"jobs": {**job, "failure": job["success"]}}, "E_JOB"), ({"jobs": {**job, "success": {**job["success"], "step_ran": False}}}, "E_JOB")):
            verdict, problems, _ = runner_check.judge({**good, **change})
            self.assertEqual((verdict, {c for c, _ in problems}), ("FAIL", {code}), change)


if __name__ == "__main__":
    unittest.main()
