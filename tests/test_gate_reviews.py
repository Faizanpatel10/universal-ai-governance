"""The gate job's own steps: the reviews of a pull request, fetched with the real gh and jq, and the decision.

The commands come from .github/workflows/uag-checks.yml. GitHub's API is a labelled stand-in on 127.0.0.1.
Needs gh and jq, which GitHub's machines have; without them these tests fail, they are not skipped.
"""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import ci  # noqa: E402
import ci_results as cr  # noqa: E402
import gate_rehearsal as rehearsal  # noqa: E402

POLICY = {"schema": cr.POLICY_SCHEMA, "owners": ["owner"], "protected": ["scripts/"], "projects": ["."], "checks": {"changes": {"timeout_minutes": 5}}}
FETCH, DECIDE = "Fetch the reviews", "Decide"


def git(project, *args):
    return subprocess.run(["git", "-C", str(project), "-c", "user.name=fixture", "-c", "user.email=fixture@localhost", *args],
                          check=True, capture_output=True, text=True).stdout.strip()


def review(commit, state="APPROVED", user="owner", at="2026-01-01T00:00:00Z"):
    """A review with the fields of GitHub's answer that matter, and one that does not."""
    return {"id": 1, "user": {"login": user} if user else None, "state": state, "commit_id": commit, "submitted_at": at, "body": "x"}


class Case(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp, self.count = Path(tmp.name), 0

    def fetch(self, api, **env):
        self.count += 1
        workspace = self.tmp / f"fetch{self.count}"
        workspace.mkdir()
        done = rehearsal.run_step(ROOT, FETCH, workspace, **{"GH_HOST": rehearsal.HOST, "GH_TOKEN": "fixture", "http_proxy": api.url,
                                                             "GITHUB_REPOSITORY": "fixture/project", "PULL_REQUEST": "7", **env})
        return done, workspace / "reviews.json"


class FetchTests(Case):
    def test_every_page_is_read_and_reduced_to_four_fields(self):
        reviews = [review(f"{n:040x}", "COMMENTED", f"user{n}") for n in range(250)] + [review("a" * 40, user=None)]
        with rehearsal.Api(reviews) as api:
            done, path = self.fetch(api)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(json.loads(path.read_text()), [{"user": (r["user"] or {}).get("login"), "state": r["state"], "commit": r["commit_id"],
                                                         "submitted_at": r["submitted_at"]} for r in reviews])
        self.assertEqual([(host, path_, page) for host, path_, page, _ in api.requests],
                         [("api.github.localhost", "/repos/fixture/project/pulls/7/reviews", n) for n in (1, 2, 3)])
        self.assertEqual({token for *_, token in api.requests}, {"token fixture"})

    def test_no_reviews_is_an_empty_list(self):
        with rehearsal.Api() as api:
            done, path = self.fetch(api)
        self.assertEqual((done.returncode, path.read_text().strip(), len(api.requests)), (0, "[]", 1), done.stderr)

    def test_a_push_has_no_reviews_and_asks_nothing(self):
        with rehearsal.Api([review("a" * 40)]) as api:
            done, path = self.fetch(api, PULL_REQUEST="")
        self.assertEqual((done.returncode, path.read_text().strip(), api.requests), (0, "[]", []), done.stderr)

    def test_a_malformed_answer_fails(self):
        for body in ("", "not json", "[", "{}", '{"message": "x"}', "null", '"x"', '["x"]', "[7]", '[{"user": "x", "state": "APPROVED"}]'):
            with self.subTest(body=body), rehearsal.Api(answers={1: (200, body)}) as api:
                done, _ = self.fetch(api)
                self.assertNotEqual(done.returncode, 0, done.stdout)

    def test_a_failed_request_fails_also_on_a_later_page(self):
        many = [review("a" * 40)] * 150
        for page, status, body in ((1, 401, '{"message": "x"}'), (1, 403, "[]"), (1, 404, "[]"), (1, 500, "[]"), (2, 502, "[]"), (2, 200, "{}"), (2, 200, "no")):
            with self.subTest(page=page, status=status, body=body), rehearsal.Api(many, {page: (status, body)}) as api:
                done, _ = self.fetch(api)
                self.assertNotEqual(done.returncode, 0, done.stdout)
                self.assertEqual(len(api.requests), page)

    def test_an_unreachable_api_fails(self):
        with rehearsal.Api() as api:
            pass
        self.assertNotEqual(self.fetch(api)[0].returncode, 0)

    def test_the_exit_code_of_gh_counts_although_jq_succeeds(self):
        tools = self.tmp / "tools"
        tools.mkdir()
        (tools / "gh").write_text("#!/bin/sh\n# FIXTURE: a gh that fails after a complete answer\necho '[[]]'\nexit $CODE\n")
        (tools / "gh").chmod(0o755)
        with rehearsal.Api() as api:
            for code in ("0", "1"):
                self.assertEqual(self.fetch(api, PATH=f"{tools}:/usr/bin:/bin", CODE=code)[0].returncode, int(code))


class DecisionTests(Case):
    """Both steps on real Git repositories, with a result that needs the owner's approval."""

    def setUp(self):
        super().setUp()
        self.base, self.candidate = self.tmp / "base", self.tmp / "candidate"
        (self.base / "governance").mkdir(parents=True)
        (self.base / ci.POLICY).write_text(json.dumps(POLICY))
        git(self.tmp, "init", "-q", str(self.base))
        git(self.base, "add", "-A")
        git(self.base, "commit", "-q", "-m", "trusted")
        git(self.tmp, "clone", "-q", str(self.base), str(self.candidate))
        self.old = self.commit("first")
        self.head = self.commit("second")

    def commit(self, text):
        (self.candidate / "a.txt").write_text(text)
        git(self.candidate, "add", "-A")
        git(self.candidate, "commit", "-q", "-m", text)
        return git(self.candidate, "rev-parse", "HEAD")

    def decide(self, reviews=(), answers=None, needs=(("E_PROTECTED_CHANGE", "scripts/x"),), commit=None, **env):
        """(last step, exit code, output, verdict or None)"""
        self.count += 1
        folder = self.tmp / f"results{self.count}"
        folder.mkdir()
        value = {"schema": cr.SCHEMA, "check": "changes", "status": "PASS", **ci.bindings(self.base, self.candidate, "local"),
                 "steps": [{"name": "s", "exit_code": 0, "output": "x"}], "problems": [], "needs_approval": [list(n) for n in needs]}
        (folder / "changes.json").write_text(json.dumps(value))
        with rehearsal.Api(reviews, answers) as api:
            name, done = rehearsal.gate(ROOT, self.tmp / f"job{self.count}", api, commit=self.head if commit is None else commit,
                                        base=self.base, candidate=self.candidate, results=folder, **env)
        path = folder / "verdict.json"
        return name, done.returncode, done.stdout + done.stderr, json.loads(path.read_text()) if path.is_file() else None

    def assert_open(self, *args, **kwargs):
        name, code, output, verdict = self.decide(*args, **kwargs)
        self.assertEqual((name, code), (DECIDE, 0), output)
        self.assertEqual((verdict["verdict"], verdict["candidate"]["commit"]), ("PASS", self.head))
        return verdict

    def assert_not_approved(self, reviews):
        name, code, output, verdict = self.decide(reviews)
        self.assertEqual((name, code), (DECIDE, 1), output)
        self.assertEqual(verdict["verdict"], "FAIL")
        self.assertEqual({c for c, _ in verdict["problems"]}, {"E_NOT_APPROVED"})

    def test_an_owner_s_approval_of_this_commit_opens_the_gate(self):
        self.assertEqual(self.assert_open([review(self.head)])["approved_by"], ["owner"])

    def test_an_approval_on_a_later_page_counts(self):
        self.assert_open([review(self.head, "COMMENTED", f"u{n}") for n in range(120)] + [review(self.head)])

    def test_an_objection_on_a_later_page_counts(self):
        self.assert_not_approved([review(self.head)] + [review(self.head, "COMMENTED", f"u{n}") for n in range(120)]
                                 + [review(self.head, "CHANGES_REQUESTED", at="2026-01-02T00:00:00Z")])

    def test_a_missing_approval_keeps_the_gate_closed(self):
        for reviews in ([], [review(self.head, "COMMENTED")], [review(self.head, user="somebody")], [review(self.head, user=None)],
                        [review(self.head), review(self.head, "DISMISSED", at="2026-01-02T00:00:00Z")]):
            with self.subTest(reviews=reviews):
                self.assert_not_approved(reviews)

    def test_a_stale_approval_keeps_the_gate_closed(self):
        for commit in (self.old, self.head[:12], self.head.upper(), None):
            with self.subTest(commit=commit):
                self.assert_not_approved([review(commit)])

    def test_without_the_reviews_nothing_is_decided(self):
        """Even where no approval is needed: the job ends before the decision and leaves no verdict."""
        for answers in ({1: (500, "[]")}, {1: (200, "{}")}, {1: (200, "")}, {1: (200, json.dumps([review(self.head)] * 100)), 2: (502, "[]")}):
            for needs in ((), (("E_PROTECTED_CHANGE", "scripts/x"),)):
                with self.subTest(answers=list(answers.items())[-1], needs=needs):
                    name, code, output, verdict = self.decide(answers=answers, needs=needs)
                    self.assertEqual((name, code != 0, verdict), (FETCH, True, None), output)

    def test_the_gate_judges_only_the_commit_it_was_asked_about(self):
        self.assert_open(needs=())
        for commit in (self.old, "", "main", self.head[:12]):
            with self.subTest(commit=commit):
                name, code, output, verdict = self.decide([review(self.head), review(self.old)], commit=commit)
                self.assertEqual((name, code, verdict), (DECIDE, 2, None), output)
                self.assertIn("BLOCKED: E_OTHER_COMMIT", output)

    def test_a_list_of_reviews_that_is_not_one_blocks(self):
        good = {"user": "owner", "state": "APPROVED", "commit": self.head, "submitted_at": "2026-01-01"}
        path = self.tmp / "reviews.json"
        path.write_text(json.dumps([good, {**good, "user": None}]))
        self.assertEqual(len(ci.read_reviews(path)), 2)
        for text in ("", "{}", "null", '"x"', '["x"]', "[" * 100000, json.dumps([{**good, "state": None}]), json.dumps([{**good, "commit": 1}]),
                     json.dumps([{k: v for k, v in good.items() if k != "commit"}])):
            path.write_text(text)
            with self.subTest(text=text[:60]):
                done = subprocess.run([sys.executable, "-B", str(ROOT / "scripts/ci.py"), "gate", "--base", str(self.base), "--candidate", str(self.candidate),
                                       "--results", str(self.tmp / "none"), "--reviews", str(path)], capture_output=True, text=True)
                self.assertEqual((done.returncode, done.stdout), (2, "BLOCKED: E_REVIEWS: the list of reviews cannot be read\n"), done.stderr)


class WorkflowTests(unittest.TestCase):
    def test_a_failed_step_ends_the_job_and_the_commit_is_the_requested_one(self):
        text = (ROOT / rehearsal.WORKFLOW).read_text(encoding="utf-8")
        for name in (FETCH, DECIDE):
            self.assertIsNone(rehearsal.step(ROOT, name)["condition"], name)
        self.assertLess(text.index(f"name: {FETCH}"), text.index(f"name: {DECIDE}"))
        self.assertNotIn("continue-on-error", text)
        self.assertIn("      CANDIDATE: ${{ inputs.candidate }}\n", text)
        self.assertIn("candidate: ${{ github.event.pull_request.head.sha || github.sha }}\n", (ROOT / ".github/workflows/governance.yml").read_text(encoding="utf-8"))

    def test_every_step_with_a_pipe_propagates_a_failure(self):
        self.assertEqual({n: rehearsal.step(ROOT, n)["shell"] for n in (FETCH, "Read the required checks from the trusted policy")},
                         {FETCH: "bash", "Read the required checks from the trusted policy": "bash"})
        with tempfile.TemporaryDirectory() as tmp:  # no trusted policy there: the first program of the pipe fails
            (Path(tmp) / "framework").symlink_to(ROOT)
            (Path(tmp) / "base").mkdir()
            done = rehearsal.run_step(ROOT, "Read the required checks from the trusted policy", tmp, GITHUB_OUTPUT=str(Path(tmp) / "output"))
            self.assertEqual(done.returncode, 2, done.stdout + done.stderr)


if __name__ == "__main__":
    unittest.main()
