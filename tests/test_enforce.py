"""The enforcement adapters: what they hand to the tools and what they accept back.

The scanners are labelled stand-ins that answer like the real ones; Git is real. The real scanners are
exercised by scripts/verify_phase3a.py.
"""
import contextlib
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import enforce  # noqa: E402
import enforcement_results as er  # noqa: E402
import fixtures  # noqa: E402
import safe_documents  # noqa: E402
import test_integrity as ti  # noqa: E402

VALUE = "ab" * 32


def git(cwd, *args):
    return subprocess.run(["git", "-c", "user.name=fixture", "-c", "user.email=fixture@localhost", *args],
                          cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


class StandIn:
    """Answers for Semgrep, Gitleaks and Conftest. Tests replace single answers."""

    def __init__(self):
        self.commands, self.semgrep, self.leaks, self.log = [], {}, [], "2 commits scanned"
        self.codes, self.conftest_out, self.write = {}, None, True

    def __call__(self, tools, name, *command, cwd):
        command = [str(c) for c in command]
        self.commands.append(command)
        if name == "semgrep":
            out = Path(next(c for c in command if c.startswith("--output=")).split("=", 1)[1])
            controls = [{"path": f"{enforce.CONTROL}/{p.name}", "check_id": f"x.{p.name.rsplit('-', 1)[0]}", "start": {"line": 1},
                         "extra": {"message": "m"}} for p in sorted((cwd / enforce.CONTROL).iterdir())]
            files = [p.relative_to(cwd).as_posix() for p in (cwd / enforce.FILES).rglob("*") if p.is_file()]
            if self.write:
                out.write_text(json.dumps({"version": "0", "errors": [], "paths": {"scanned": files}, **self.semgrep,
                                           "results": controls + self.semgrep.get("results", [])}))
            return self.codes.get(name, 1), "", ""
        if name.startswith("gitleaks") and "--report-path" in command:
            out, config = Path(command[command.index("--report-path") + 1]), Path(command[command.index("--config") + 1]).read_text()
            history = "git" in command
            found = [{"File": f"{enforce.CONTROL}.txt" if history else f"{enforce.CONTROL}/planted.txt", "RuleID": "github-pat"}] + [
                f for f in self.leaks if not ("allowlists" in config and f.get("excepted"))]
            if self.write:
                out.write_text(json.dumps([{"Commit": "c" * 40 if history else "", "StartLine": 1, "StartColumn": 1, **f} for f in found]))
            return self.codes.get("gitleaks", er.LEAKS), "", self.log
        if name == "conftest":
            fired = [{"msg": "m", "metadata": {"code": "E", "query": f"data.main.{r}"}} for r in er.POLICY_RULES]
            control = cwd.name == enforce.CONTROL
            text = self.conftest_out if self.conftest_out is not None else json.dumps(
                [{"namespace": "main", "failures": fired}] if control else [{"namespace": "main", "successes": 6}])
            return self.codes.get(name, 1 if control else 0), text, ""
        return 0, "0\n", ""


class Case(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp, self.project, self.tools = Path(tmp.name), Path(tmp.name) / "project", StandIn()
        self.project.mkdir()
        self.section = json.loads(json.dumps(fixtures.ENFORCEMENT))
        (self.project / "a.py").write_text("import os\nrun(x)\n")
        self.save()
        git(self.project, "init", "-q", "-b", "main")
        self.commit()
        for patcher in (mock.patch.object(enforce.Tools, "__call__", lambda this, name, *c, cwd: self.tools(this, name, *c, cwd=cwd)),
                        mock.patch.object(ti, "missing", lambda cache, label: []), mock.patch.object(enforce, "isolation", lambda: ["stand-in"])):
            patcher.start()
            self.addCleanup(patcher.stop)

    def save(self):
        (self.project / er.PROFILE).write_text(json.dumps({"schema": "uag-profile/1", "enforcement": self.section}))

    def commit(self):
        git(self.project, "add", "-A")
        git(self.project, "commit", "-q", "-m", "x")

    def run_it(self, *options):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.code = enforce.main(["run", "--project", str(self.project), "--cache", str(self.tmp / "cache"), "--report", "records/r.json", *options])
        self.out, path = out.getvalue(), self.project / "records/r.json"
        self.report = json.loads(path.read_text()) if path.is_file() else None
        return self.code


class RunTests(Case):
    def test_a_clean_project_passes_and_leaves_a_report(self):
        self.assertEqual(self.run_it(), 0, self.out)
        self.assertEqual((self.report["scope"], self.report["checks"]["static"]["expected_files"]), ("project", ["a.py"]))
        self.assertEqual(er.judge_evidence(self.report, self.section)[1], [])

    def test_every_result_has_its_own_exit_code(self):
        self.tools.semgrep = {"errors": [{"type": "Syntax error", "path": "files/a.py"}]}
        self.assertEqual(self.run_it(), 2, self.out)
        self.tools.leaks = [{"File": "files/a.py", "RuleID": "github-pat"}]
        self.assertEqual(self.run_it(), 1, self.out)
        (self.project / er.PROFILE).write_text("{}")
        self.assertEqual(self.run_it(), 4, self.out)
        self.assertEqual(self.report["schema"], "uag-not-applicable/1")

    def test_a_parent_directory_does_not_decide_which_files_are_scanned(self):
        """The stand-in leaves files out as the real Semgrep does; scripts/verify_phase3b.py shows it with the real one."""
        (self.project / "tests").mkdir()
        (self.project / "tests/helper.py").write_text("x = 1\n")
        self.commit()
        answer, roots = self.tools, []

        def like_semgrep(this, name, *command, cwd):
            if name == "semgrep":
                root = next((p for p in (cwd, *cwd.parents) if any((p / n).exists() for n in (".git", ".hg", ".svn"))), cwd)
                roots.append(root == cwd)
                own_list = root == cwd and (cwd / ".semgrepignore").is_file() and (cwd / ".semgrepignore").read_text() == ""
                files = [p.relative_to(cwd).as_posix() for p in (cwd / enforce.FILES).rglob("*") if p.is_file()]
                answer.semgrep = {"paths": {"scanned": [f for f in files if own_list or "/tests/" not in f]}}
            return answer(this, name, *command, cwd=cwd)
        self.tools = like_semgrep
        for number, (marker, folder) in enumerate(((".git", True), (".git", False), (".hg", True), (".svn", True))):
            with self.subTest(marker=marker, folder=folder):
                parent = self.tmp / f"parent{number}"
                parent.mkdir()
                (parent / marker).mkdir() if folder else (parent / marker).write_text("gitdir: /nowhere\n")
                with mock.patch.object(tempfile, "tempdir", str(parent)):
                    self.assertEqual(self.run_it(), 0, self.out)
                entry = self.report["checks"]["static"]
                self.assertEqual((entry["expected_files"], entry["scanned"]), (["a.py", "tests/helper.py"],) * 2)
        self.assertEqual(roots, [True] * 4)

    def test_a_file_that_semgrep_leaves_out_blocks_although_nothing_was_found(self):
        (self.project / "tests").mkdir()
        (self.project / "tests/helper.py").write_text("x = 1\n")
        self.commit()
        self.tools.semgrep = {"paths": {"scanned": ["files/a.py"]}}
        self.assertEqual(self.run_it(), 2, self.out)
        self.assertIn("E_SCAN_INCOMPLETE: not scanned: tests/helper.py", self.out)
        self.assertIn("static=BLOCKED", self.out)

    def test_an_earlier_report_does_not_outlive_a_failed_run(self):
        self.assertEqual(self.run_it(), 0, self.out)
        (self.project / er.PROFILE).write_text("{")
        self.assertEqual((self.run_it(), self.report), (1, None))

    def test_a_missing_or_malformed_result_of_a_tool_blocks(self):
        for change, text in ((dict(write=False), "without writing its report"), (dict(conftest_out="not json"), "without a result"),
                             (dict(codes={"gitleaks": 1}), "Gitleaks (files) exited 1")):
            with self.subTest(change=change):
                self.tools = StandIn()
                vars(self.tools).update(change)
                self.assertEqual(self.run_it(), 2, self.out)
                self.assertIn(text, self.out)

    def test_a_missing_tool_blocks(self):
        with mock.patch.object(ti, "missing", lambda cache, label: ["MISSING: x"] if label == "ENF-18" else []):
            self.assertEqual(self.run_it(), 2, self.out)
        self.assertIn("ENF-18 is unavailable: MISSING", self.out)

    def test_an_error_in_the_gitleaks_log_blocks_although_it_reported_no_leak(self):
        self.tools.log = "2:00PM ERR failed to scan Git repository"
        self.assertEqual(self.run_it(), 2, self.out)
        self.assertIn("E_SCAN_INCOMPLETE", self.out)

    def test_a_static_exception_covers_exactly_one_line_of_code(self):
        def found(line):
            return {"path": "files/a.py", "check_id": "x.python-command", "start": {"line": line}, "extra": {"message": "m"}}
        self.section["exceptions"] = [{"check": "static", "rule": "python-command", "file": "a.py", "line": "run(x)"}]
        self.save()
        self.tools.semgrep = {"results": [found(2)]}
        self.assertEqual(self.run_it(), 0, self.out)
        self.tools.semgrep = {"results": [found(1), found(2)]}
        self.assertEqual(self.run_it(), 1, self.out)
        self.assertEqual([r["exception"] for r in self.report["checks"]["static"]["results"]], [None, 0])

    def test_a_secret_exception_leaves_out_only_what_gitleaks_itself_left_out(self):
        self.section["exceptions"] = [{"check": "secrets", "rule": "generic-api-key", "file": "a.py", "value": VALUE, "context": "api.js"}]
        self.section["checks"]["secrets"]["history"] = False
        self.save()
        known = {"File": "files/a.py", "RuleID": "generic-api-key", "excepted": True}
        self.tools.leaks = [known]
        self.assertEqual(self.run_it(), 0, self.out)
        self.tools.leaks = [known, {**known, "StartLine": 2, "excepted": False}]
        self.assertEqual(self.run_it(), 1, self.out)
        self.assertIn("secrets_findings=1, secrets_excepted=1", self.out)

    def test_the_scanners_get_the_options_that_keep_a_project_from_hiding_findings(self):
        self.run_it()
        semgrep = next(c for c in self.tools.commands if c[0] == "semgrep")
        for option in ("--metrics=off", "--disable-nosem", "--no-git-ignore", "--strict", "--error"):
            self.assertIn(option, semgrep)
        for command in (c for c in self.tools.commands if "--report-path" in c):
            self.assertLessEqual({"--config", "--ignore-gitleaks-allow", "--redact"}, set(command))
        self.assertIn("--show-builtin-errors", next(c for c in self.tools.commands if "--combine" in c))


class DocumentTests(Case):
    """What reaches Conftest. The stand-in records every call."""
    TRIGGER = '{"schema": "uag-completion-evidence/1", "%s": [%s]}' % ("k" * 5000, ",".join(["1e999"] * 1000))

    def put(self, name, text):
        (self.project / name).parent.mkdir(exist_ok=True)
        (self.project / name).write_text(text)

    def conftest_calls(self):
        return [c for c in self.tools.commands if "--combine" in c]

    def test_a_refused_document_blocks_and_conftest_is_never_started(self):
        for name, text, kind in (("records/a.json", self.TRIGGER, "number"), ("claims/a.json", '{"tests": {"ran": 1e999}}', "number"),
                                 ("requirements.json", "[" * 5000, "depth"), ("claims/a.json", '{"evidence": "records/a.json"}', "type"),
                                 ("records/a.json", '{"schema": "uag-completion-evidence/1", "exit_code": "0"}', "type"),
                                 ("requirements.json", '{"requirements":', "malformed"),
                                 ("claims/a.json", " " * (safe_documents.MAX_BYTES + 1), "size")):
            with self.subTest(name=name, kind=kind):
                self.tools = StandIn()
                self.put(name, text)
                self.assertEqual(self.run_it(), 2, self.out)
                self.assertIn(f"E_INPUT_REFUSED: policy: {kind}: {name}", self.out)
                self.assertEqual(self.conftest_calls(), [])
                (self.project / name).unlink()

    def test_an_unsafe_profile_is_refused_before_any_tool_runs(self):
        for text in (self.TRIGGER, "[" * 5000, '{"enforcement": {"checks": {}, "approvers": "owner"}}', "[]"):
            with self.subTest(text=text[:40]):
                self.put(er.PROFILE, text)
                self.assertEqual((self.run_it(), self.report, self.tools.commands), (1, None, []))
                self.assertIn("E_PROFILE", self.out)

    def test_too_many_documents_are_refused(self):
        self.put("claims/a.json", "{}")
        for limit in ("MAX_DOCUMENTS", "MAX_TOTAL"):
            with self.subTest(limit=limit), mock.patch.object(safe_documents, limit, 1):
                self.assertEqual(self.run_it(), 2, self.out)
                self.assertIn("too many documents", self.out)
        self.assertEqual(self.conftest_calls(), [])

    def test_conftest_gets_the_bytes_that_were_checked_even_if_the_file_changes_afterwards(self):
        text, seen, real = '{ "requirement":"R",  "status": "open" }', [], safe_documents.read
        self.put("claims/a.json", text)

        def read_then_change(path, kind):
            checked = real(path, kind)
            if kind == "claim":
                path.write_text(self.TRIGGER)
            return checked

        def look(tools, name, *command, cwd):
            if name == "conftest" and cwd.name != enforce.CONTROL:
                seen.append((cwd / "claims/a.json").read_text())
            return StandIn.__call__(self.tools, tools, name, *command, cwd=cwd)
        with mock.patch.object(safe_documents, "read", read_then_change), mock.patch.object(enforce.Tools, "__call__", look):
            self.assertEqual(self.run_it(), 0, self.out)
        self.assertEqual(seen, [text])

    def test_a_document_that_changes_while_conftest_runs_blocks(self):
        def change(tools, name, *command, cwd):
            if name == "conftest":
                (cwd / er.PROFILE).write_text("{}")
            return StandIn.__call__(self.tools, tools, name, *command, cwd=cwd)
        with mock.patch.object(enforce.Tools, "__call__", change):
            self.assertEqual(self.run_it(), 2, self.out)
        self.assertIn("a document changed while Conftest ran", self.out)

    def test_a_large_report_of_another_tool_is_left_out_and_does_not_block(self):
        self.put("records/big.report.json", json.dumps({"schema": "other", "numbers": ["x" * 100] * 20000}))
        self.put("records/odd.report.json", '{"value": 1e999}')
        self.assertEqual(self.run_it(), 0, self.out)
        self.assertEqual(self.report["checks"]["policy"]["documents"], [er.PROFILE])


class LimitTests(unittest.TestCase):
    """Real processes, stopped at small limits."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)

    def limited(self, limits, *command):
        with mock.patch.dict(enforce.LIMITS, {"tool": limits}):
            return enforce.limited("tool", [*enforce.limits("tool"), *command], self.home, dict(os.environ), self.home)

    def test_a_run_within_the_limits_returns_code_and_output(self):
        self.assertEqual(self.limited((20, None, 10**6), "sh", "-c", "echo out; echo err >&2; exit 3"), (3, "out\n", "err\n"))

    def test_time_is_limited_and_nothing_is_left_running(self):
        mark = self.home / "mark"
        with self.assertRaisesRegex(ti.Blocked, "longer than 1 seconds"):
            self.limited((1, None, 10**6), "sh", "-c", f"(sleep 2; touch {mark}) & sleep 30")
        time.sleep(1.5)
        self.assertFalse(mark.exists())

    def test_output_is_limited(self):
        with self.assertRaisesRegex(ti.Blocked, "bytes of output"):
            self.limited((20, None, 4096), sys.executable, "-c", "import sys\ntry: sys.stdout.write('x' * 10**6); sys.stdout.flush()\nexcept OSError: pass")

    def test_memory_is_limited(self):
        program = (sys.executable, "-c", "x = bytearray(300 * 2**20); print(len(x))")
        self.assertEqual(self.limited((20, 1024 * enforce.MB, 10**6), *program)[0], 0)
        self.assertNotEqual(self.limited((20, 128 * enforce.MB, 10**6), *program)[0], 0)

    def test_every_tool_has_a_limit_of_time_memory_and_output(self):
        for name in ("conftest", "semgrep", "gitleaks-files-all", "gitleaks-history-all", "gitleaks-version", "trivy"):
            options = dict(o.lstrip("-").split("=") for o in enforce.limits(name)[1:-1])
            self.assertTrue(int(options.get("data", 0)) > 0 and int(options.get("fsize", 0)) > 0 and enforce.LIMITS.get(name, enforce.SCANNER_LIMITS)[0], name)
            self.assertLessEqual(int(options["data"]), 6144 * enforce.MB, name)
        self.assertLess(enforce.SEMGREP_MEMORY * enforce.MB, enforce.LIMITS["semgrep"][1])

    def test_conftest_has_a_limit_of_each_kind(self):
        self.assertTrue(all(enforce.LIMITS["conftest"]))
        self.assertEqual({o.split("=")[0] for o in enforce.limits("conftest")}, {"prlimit", "--core", "--fsize", "--data", "--cpu", "--"})


class IsolationTests(unittest.TestCase):
    def run_without(self, prefix):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(ti, "isolated", lambda: prefix), \
                mock.patch.object(enforce, "limited", side_effect=AssertionError("a tool was started")), \
                contextlib.redirect_stdout(io.StringIO()) as out:
            (Path(tmp) / er.PROFILE).write_text(json.dumps({"schema": "uag-profile/1", "enforcement": fixtures.ENFORCEMENT}))
            code = enforce.main(["run", "--project", tmp, "--cache", tmp, "--report", "records/r.json"])
            return code, out.getvalue(), json.loads((Path(tmp) / "records/r.json").read_text())

    def test_only_a_semgrep_scan_can_be_started(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(enforce, "isolation", lambda: ["alone"]), \
                mock.patch.object(enforce, "limited", return_value=(0, "", "")) as started:
            tools = enforce.Tools(tmp, tmp)
            for command in (("semgrep", "mcp"), ("semgrep",), ("/x/venv/bin/semgrep", "ci"), (Path("/x/pysemgrep"), "mcp", "scan")):
                with self.assertRaises(enforce.NotAllowed):
                    tools("anything", *command, cwd=tmp)
            started.assert_not_called()
            tools("semgrep", "semgrep", "scan", cwd=tmp)
            tools("version", Path("/x/semgrep"), "--version", cwd=tmp)
            self.assertEqual(started.call_count, 2)

    def test_without_isolation_the_run_is_blocked_and_no_tool_starts(self):
        for name, prefix in (("no namespace", []), ("a prefix that isolates nothing", ["env"]), ("a prefix that fails", ["false"])):
            with self.subTest(name=name):
                code, out, report = self.run_without(prefix)
                self.assertEqual((code, set(report)), (2, {"schema", "blocked"}), out)
                self.assertIn("cannot be isolated from the network", out)


class SnapshotTests(Case):
    def names(self, staged=False, name="copy"):
        return enforce.snapshot(self.project, self.tmp / name, staged)

    def test_tracked_and_untracked_files_are_checked_but_not_ignored_ones_or_links(self):
        (self.project / ".gitignore").write_text("build/\n")
        (self.project / "build").mkdir()
        (self.project / "build/x.py").write_text("")
        (self.project / "new.py").write_text("")
        (self.project / "link.py").symlink_to("a.py")
        self.assertEqual(self.names(), [".gitignore", "a.py", "new.py", er.PROFILE])

    def test_without_a_repository_every_file_but_installed_ones_is_checked(self):
        plain = self.tmp / "plain"
        (plain / "node_modules").mkdir(parents=True)
        (plain / "node_modules/x.js").write_text("")
        (plain / "b.py").write_text("")
        self.assertEqual(enforce.snapshot(plain, self.tmp / "copy", False), ["b.py"])

    def test_staged_holds_what_a_commit_would_record(self):
        (self.project / "staged.py").write_text("one\n")
        git(self.project, "add", "staged.py")
        (self.project / "staged.py").write_text("two\n")
        (self.project / "untracked.py").write_text("")
        self.assertEqual(self.names(staged=True), ["a.py", "staged.py", er.PROFILE])
        self.assertEqual((self.tmp / "copy/staged.py").read_text(), "one\n")

    def test_staged_reads_the_index_git_names(self):
        index = self.tmp / "index"
        with mock.patch.dict(os.environ, {"GIT_INDEX_FILE": str(index)}):
            git(self.project, "read-tree", "--empty")
            self.assertEqual(self.names(staged=True), [])

    def test_a_staged_run_uses_the_staged_profile(self):
        (self.project / er.PROFILE).write_text("{}")
        git(self.project, "add", "-A")
        self.save()
        self.assertEqual(self.run_it("--staged"), 1, self.out)
        self.assertIn("the staged uag-profile.json has no enforcement section", self.out)

    def test_a_staged_run_puts_claims_through_the_completion_gate(self):
        (self.project / "claims").mkdir()
        (self.project / "claims/a.json").write_text(json.dumps({"requirement": "R", "status": "complete", "evidence": []}))
        git(self.project, "add", "-A")
        self.assertEqual(self.run_it("--staged"), 1, self.out)
        self.assertIn("E_CLAIM: claims/a.json is not supported", self.out)
        self.assertEqual((self.report["scope"], len(self.report["checks"]["secrets"]["scans"])), ("staged", 1))


class HistoryTests(Case):
    def copy(self):
        return enforce.history_copy(enforce.Tools(self.tmp / "cache", self.tmp), self.project)

    def test_the_copy_has_every_ref_and_a_planted_secret_and_the_project_is_untouched(self):
        git(self.project, "checkout", "-q", "-b", "side")
        (self.project / "b.txt").write_text("b")
        self.commit()
        git(self.project, "checkout", "-q", "main")
        refs = git(self.project, "for-each-ref")
        mirror, prefix, commits = self.copy()
        self.assertEqual((prefix, commits, git(self.project, "for-each-ref")), ("", 2, refs))
        self.assertEqual(git(mirror, "rev-list", "--all", "--count"), "3")
        self.assertRegex(git(mirror, "show", f"{enforce.CONTROL}:{enforce.CONTROL}.txt"), r"ghp_[0-9a-f]{36}")

    def test_a_shallow_clone_or_no_repository_is_blocked(self):
        (self.project / "b.txt").write_text("b")
        self.commit()
        (self.project / ".git/shallow").write_text(git(self.project, "rev-parse", "HEAD") + "\n")
        with self.assertRaisesRegex(ti.Blocked, "shallow"):
            self.copy()
        self.project = self.tmp
        with self.assertRaisesRegex(ti.Blocked, "in no Git repository"):
            self.copy()


class ConfigurationTests(unittest.TestCase):
    ENTRY = {"rule": "generic-api-key", "file": "a+b.json", "context": "api.js", "value": VALUE}

    def test_a_secret_exception_needs_rule_and_path_and_exact_match_together(self):
        text = enforce.gitleaks_config([self.ENTRY], "files/")
        self.assertIn('condition = "AND"', text)
        self.assertIn("targetRules = ['''generic-api-key''']", text)
        path, match = (re.search(rf"^{key} = \['''(.*)'''\]$", text, re.M)[1] for key in ("paths", "regexes"))
        self.assertTrue(re.search(path, "files/a+b.json"))
        self.assertFalse(re.search(path, "files/aab.json") or re.search(path, "files/a+b.json.txt"))
        self.assertTrue(re.search(match, f'api.js": "{VALUE}"'))
        for other in (f'api.js": "{VALUE[:-1]}c"', f'apixjs": "{VALUE}"', f'my_api.js": "{VALUE}"', f'api.js": "{VALUE}00"'):
            self.assertFalse(re.search(match, other), other)

    def test_without_an_exception_nothing_is_allowed(self):
        self.assertEqual(enforce.gitleaks_config([], ""), "[extend]\nuseDefault = true\n")

    def test_an_exception_cannot_break_out_of_its_text(self):
        with self.assertRaises(ti.Blocked):
            enforce.gitleaks_config([{**self.ENTRY, "file": "a'''\nx"}], "")

    def test_every_rule_has_cases_of_both_kinds_and_no_credential_is_stored(self):
        text = (ROOT / er.CASES).read_text(encoding="utf-8")
        cases = json.loads(text)["rules"]
        self.assertEqual(sorted(cases), sorted(er.STATIC_RULES))
        self.assertTrue(all(c["vulnerable"] and c["compliant"] for c in cases.values()))
        self.assertTrue(all("@VALUE@" in "".join(c["vulnerable"]) for r, c in cases.items() if r.endswith("credential")))


if __name__ == "__main__":
    unittest.main()
