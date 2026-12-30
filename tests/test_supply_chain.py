"""Trivy's adapter, its judge and the database check. No Trivy runs here; reports are built by hand."""
import copy
import hashlib
import io
import json
import sys
import tarfile
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import supply_chain as sc  # noqa: E402
import supply_chain_results as judge  # noqa: E402
import test_results as results  # noqa: E402
import trivy_database as db  # noqa: E402

IMAGE = "db@sha256:" + "a" * 64
FINDING = {"kind": "vulnerability", "id": "CVE-1", "severity": "HIGH", "target": "a/package-lock.json", "package": "tar", "installed": "1", "fixed": "2"}
EXCEPTION = {"id": "CVE-1", "target": "a/package-lock.json", "package": "tar", "version": "1", "reason": "not reachable", "approved_by": "owner",
             "approved_on": "2026-01-01", "expires": "2999-01-01"}


def scan(scope="project", *findings, **changes):
    control = sorted(judge.CONTROLS) if scope == "project" else []
    return {"scope": scope, "exit_code": 7 if findings or control else 0, "control": control, "assessed": ["a/package-lock.json"],
            "unassessed": [], "findings": list(findings), **changes}


def report(*scans, **changes):
    return {"schema": judge.SCHEMA, "database": {"state": "OK", "built_at": datetime.now(timezone.utc).isoformat()}, "scans": list(scans) or [scan()], **changes}


class JudgeTests(unittest.TestCase):
    def check(self, value, section, verdict, *codes):
        found, problems, counts = judge.judge(value, {"approvers": ["owner"], **section})
        self.assertEqual((found, {c for c, _ in problems}), (verdict, set(codes)), problems)
        return counts

    def test_a_scan_that_found_only_its_controls_passes(self):
        self.assertEqual(self.check(report(), {}, results.PASS)["assessed"], 1)

    def test_a_finding_at_a_failing_severity_fails_and_a_lower_one_is_counted(self):
        self.check(report(scan("project", FINDING)), {}, results.FAIL, "E_VULNERABILITY")
        self.check(report(scan("project", {**FINDING, "kind": "misconfiguration"})), {}, results.FAIL, "E_MISCONFIGURATION")
        low = {**FINDING, "severity": "MEDIUM"}
        self.assertEqual(self.check(report(scan("project", low)), {}, results.PASS)["medium"], 1)
        self.check(report(scan("project", low)), {"fail_on": ["MEDIUM", "HIGH", "CRITICAL"]}, results.FAIL, "E_VULNERABILITY")

    def test_each_state_of_the_database_has_its_own_code_and_blocks(self):
        for state, code in judge.DATABASE.items():
            self.check(report(database={"state": state, "detail": "x"}, scans=[]), {}, results.BLOCKED, code)
        self.check(report(database={}, scans=[]), {}, results.BLOCKED, "E_DATABASE_MISSING")

    def test_a_scan_that_did_not_finish_is_never_clean(self):
        self.check(report({"scope": "project", "failed": "stopped"}), {}, results.BLOCKED, "E_SCAN_FAILED")
        self.check(report(scan(exit_code=1)), {}, results.BLOCKED, "E_SCAN_FAILED")
        self.check(report(scan(control=["npm"])), {}, results.BLOCKED, "E_SCAN_FAILED")
        self.check(report(scans=[]), {}, results.BLOCKED, "E_SCAN_FAILED")
        self.check(report({"scope": "project"}), {}, results.BLOCKED, "E_SCAN_FAILED")
        self.check(report(), {"images": [IMAGE]}, results.BLOCKED, "E_SCAN_FAILED")

    def test_an_exit_code_that_the_findings_do_not_bear_out_is_a_contradiction(self):
        self.check(report(scan(exit_code=0)), {}, results.FAIL, "E_CONTRADICTION")

    def test_an_unassessed_target_blocks_unless_it_is_accepted(self):
        value = report(scan(unassessed=[{"target": "pom.xml", "reason": "no"}]))
        self.check(value, {}, results.BLOCKED, "E_UNASSESSED")
        accepted = {"target": "pom.xml", "reason": "sample", "approved_by": "owner", "approved_on": "2026-01-01"}
        self.assertEqual(self.check(value, {"unassessed": [accepted]}, results.PASS)["unassessed"], 1)
        self.check(report(), {"unassessed": [accepted]}, results.FAIL, "E_EXCEPTION")

    def test_an_exception_covers_one_exact_finding_and_must_match(self):
        section = {"exceptions": [EXCEPTION]}
        self.assertEqual(self.check(report(scan("project", FINDING)), section, results.PASS)["excepted"], 1)
        for change in ({"id": "CVE-2"}, {"target": "b/package-lock.json"}, {"package": "other"}, {"installed": "1.0"}):
            self.check(report(scan("project", {**FINDING, **change})), section, results.FAIL, "E_VULNERABILITY", "E_EXCEPTION")

    def test_unusable_exceptions_are_refused(self):
        for change in ({"expires": "2020-01-01"}, {"expires": "soon"}, {"approved_by": "agent"}, {"approved_on": "yes"}, {"reason": " "}, {"target": "a/*"},
                       {"version": ""}, {"controls": "good intentions"}, {"controls": ""}, {"controls": "no-network, good intentions"}):
            problems = judge.profile_problems({"approvers": ["owner"], "exceptions": [{**EXCEPTION, **change}]})
            self.assertEqual({c for c, _ in problems}, {"E_EXCEPTION"}, change)
        on_its_day = judge.profile_problems({"approvers": ["owner"], "exceptions": [{**EXCEPTION, "expires": "2026-06-01"}]}, date(2026, 6, 1))
        self.assertEqual(len(on_its_day), 1)

    def test_an_exception_counts_only_while_the_run_confirms_its_controls(self):
        section = {"exceptions": [{**EXCEPTION, "controls": "semgrep-scan-only, no-network"}]}
        both = {"semgrep-scan-only": "confirmed", "no-network": "confirmed"}
        self.assertEqual(self.check(report(scan("project", FINDING), controls=both), section, results.PASS)["excepted"], 1)
        for said in ({}, {"no-network": "confirmed"}, {**both, "no-network": "a tool sees the interfaces ['eth0', 'lo']"}):
            self.check(report(scan("project", FINDING), controls=said), section, results.FAIL, "E_VULNERABILITY", "E_EXCEPTION")
        self.check(report(scan("project", FINDING)), section, results.FAIL, "E_VULNERABILITY", "E_EXCEPTION")

    def test_controls_are_confirmed_by_trying_them(self):
        def tools(answer):
            def start(name, *command, cwd):
                if isinstance(answer, Exception):
                    raise answer
                return answer
            return mock.Mock(side_effect=start, tmp="/")
        self.assertEqual(set(sc.CONFIRM), judge.CONFIRMABLE)
        self.assertEqual(sc.semgrep_scan_only(tools(sc.enforce.NotAllowed("x"))), "confirmed")
        for answer in ((0, "", ""), sc.Blocked("stopped"), FileNotFoundError()):
            self.assertIn("was not refused", sc.semgrep_scan_only(tools(answer)))
        head = "Inter-|   Receive\n face |bytes\n"
        self.assertEqual(sc.no_network(tools((0, head + "    lo: 0 0\n", ""))), "confirmed")
        for answer in ((0, head + "    lo: 0\n  eth0: 5\n", ""), (1, "", "")):
            self.assertIn("sees the interfaces", sc.no_network(tools(answer)))

    def test_a_policy_cannot_be_made_lax(self):
        for section in ({"fail_on": ["CRITICAL"]}, {"fail_on": []}, {"database_max_age_hours": 1000}, {"database_max_age_hours": 0}, {"images": ["db:latest"]},
                        {"images": ["file:../x.tar"]}, {"images": ["file:/x.tar"]}, {"enabled": False}):
            self.assertEqual({c for c, _ in judge.profile_problems(section)}, {"E_PROFILE"}, section)
        self.assertEqual(judge.profile_problems({"images": [IMAGE, "file:images/x.tar"]}), [])

    def test_nothing_to_assess_is_no_pass(self):
        self.check(report(scan(assessed=[])), {}, results.FAIL, "E_ZERO_RESULT")

    def test_as_evidence_the_database_must_still_be_recent(self):
        value = report()
        self.assertEqual(judge.judge_evidence(value, {})[1], [])
        later = datetime.now(timezone.utc) + timedelta(hours=100)
        self.assertEqual([c for c, _ in judge.judge_evidence(value, {}, later)[1]], ["E_STALE"])
        self.assertEqual([c for c, _ in judge.judge_evidence(report(database={"state": "OK"}), {})[1]], ["E_NO_EVIDENCE"])

    def test_a_malformed_section_still_requires_the_check(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / judge.PROFILE
            self.assertFalse(judge.required(tmp))
            for text, wanted in (('{"supply_chain": {}}', True), ('{"supply_chain": 3}', True), ("{", True), ("{}", False)):
                path.write_text(text)
                self.assertEqual(judge.required(tmp), wanted, text)


class AdapterTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)

    def write(self, **files):
        for name, text in files.items():
            path = self.tmp / name.replace("__", "/").replace("_DOT_", ".")
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
        return sorted(p.relative_to(self.tmp).as_posix() for p in self.tmp.rglob("*") if p.is_file())

    def test_comments_that_switch_rules_off_are_defused_in_the_copy_only(self):
        (self.tmp / "source").mkdir()
        (self.tmp / "source/Dockerfile").write_text("#trivy:ignore:DS-0002\n# tfsec:ignore:x\nUSER root\n")
        scan_dir = sc.scan_copy(mock.Mock(tmp=self.tmp), self.tmp / "source", ["Dockerfile"])
        text = (scan_dir / sc.FILES / "Dockerfile").read_text()
        self.assertNotIn(":ignore", text)
        self.assertIn("USER root", text)
        self.assertIn("trivy:ignore", (self.tmp / "source/Dockerfile").read_text())
        self.assertEqual({p.name for p in (scan_dir / sc.CONTROL).iterdir()}, set(judge.CONTROLS))

    def test_dependencies_without_a_lock_and_unsupported_files_are_unassessed(self):
        names = self.write(a__package_DOT_json='{"dependencies": {"x": "1"}}', b__package_DOT_json='{"dependencies": {"x": "1"}}', c__package_DOT_json="{}",
                           b__yarn_DOT_lock="x", pom_DOT_xml="x", d__X_DOT_csproj="x", lib_DOT_jar="x", requirements_DOT_txt="x==1", compose_DOT_yaml="x")
        expected, unassessed = sc.expectations(self.tmp, names)
        self.assertEqual({u["target"] for u in unassessed}, {"a/package.json", "pom.xml", "d/X.csproj", "lib.jar", "compose.yaml"})
        self.assertEqual(expected, {"b/yarn.lock", "requirements.txt"})

    def test_a_lock_that_lists_nothing_needs_no_result_but_an_unreadable_one_does(self):
        names = self.write(a__packages_DOT_lock_DOT_json='{"dependencies": {"net10.0": {}}}', b__packages_DOT_lock_DOT_json="{", c__requirements_DOT_txt="# none\n")
        self.assertEqual(sc.expectations(self.tmp, names)[0], {"b/packages.lock.json"})

    def test_development_packages_are_scanned_or_reported_as_unassessed(self):
        self.assertIn("--include-dev-deps", sc.PROJECT_SCAN)
        names = self.write(a__Pipfile_DOT_lock='{"default": {}, "develop": {"x": {"version": "==1"}}}', b__Pipfile_DOT_lock='{"default": {}, "develop": {}}')
        self.assertEqual([u["target"] for u in sc.expectations(self.tmp, names)[1]], ["a/Pipfile.lock"])

    def test_only_a_file_of_the_project_can_be_an_image(self):
        (self.tmp / "p").mkdir()
        (self.tmp / "secret").write_text("x")
        (self.tmp / "p/link").symlink_to(self.tmp / "secret")
        for name in ("file:link", "file:absent"):
            with self.assertRaises(sc.Blocked):
                sc.export(name, self.tmp / "p", self.tmp / "out")

    def test_findings_keep_what_the_policy_needs(self):
        raw = {"Vulnerabilities": [{"VulnerabilityID": "CVE-1", "Severity": "HIGH", "PkgName": "x", "InstalledVersion": "1"}],
               "Misconfigurations": [{"ID": "DS-1", "Severity": "LOW", "Title": "t", "Status": "FAIL"}, {"ID": "DS-2", "Severity": "LOW", "Title": "t", "Status": "PASS"}]}
        self.assertEqual([(f["kind"], f["id"], f["package"]) for f in sc.findings_of(raw, "t")], [("vulnerability", "CVE-1", "x"), ("misconfiguration", "DS-1", "-")])


class DatabaseTests(unittest.TestCase):
    """The registry is a labelled stand-in; the files, digests and dates are checked for real."""

    SPEC = {"registry": "registry.invalid", "repository": "x/db", "tag": "2"}

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)

    def fetch(self, built=None, manifest_digest=None, layer=None):
        built = built or datetime.now(timezone.utc)
        archive = io.BytesIO()
        with tarfile.open(fileobj=archive, mode="w:gz") as bundle:
            for name, data in (("trivy.db", b"data"), ("metadata.json", json.dumps({"UpdatedAt": built.strftime("%Y-%m-%dT%H:%M:%S.123456789Z")}).encode())):
                info = tarfile.TarInfo(name)
                info.size = len(data)
                bundle.addfile(info, io.BytesIO(data))
        data = archive.getvalue()
        manifest = json.dumps({"layers": [{"mediaType": db.LAYER, "digest": f"sha256:{hashlib.sha256(data).hexdigest()}"}]}).encode()

        def get(url, token=None, accept=None):
            body = b'{"token": "t"}' if "/token" in url else manifest if "/manifests/" in url else layer or data
            answer = io.BytesIO(body)
            answer.headers = {"docker-content-digest": manifest_digest or f"sha256:{hashlib.sha256(manifest).hexdigest()}"}
            return answer
        with mock.patch.object(db, "get", get):
            return db.fetch(self.tmp, self.SPEC)

    def state(self, **options):
        return db.check(self.tmp, **options)[0]

    def test_a_fetched_database_is_usable_until_it_is_too_old(self):
        self.assertEqual(self.state(), db.MISSING)
        self.fetch()
        self.assertEqual(self.state(), db.OK)
        self.assertEqual(self.state(now=datetime.now(timezone.utc) + timedelta(hours=73)), db.OUTDATED)
        self.assertEqual(self.state(max_age_hours=1, now=datetime.now(timezone.utc) + timedelta(hours=2)), db.OUTDATED)

    def test_an_altered_or_incomplete_database_is_noticed(self):
        self.fetch()
        path = self.tmp / db.FOLDER / "trivy.db"
        path.write_bytes(b"other")
        self.assertEqual(self.state(), db.ALTERED)
        path.unlink()
        self.assertEqual(self.state(), db.MISSING)

    def test_a_database_from_the_future_is_not_believed(self):
        self.fetch(built=datetime.now(timezone.utc) + timedelta(days=3))
        self.assertEqual(self.state(), db.ALTERED)

    def test_a_wrong_digest_is_refused_and_the_earlier_database_stays(self):
        self.fetch()
        for change in ({"manifest_digest": "sha256:0"}, {"layer": b"other"}):
            with self.assertRaisesRegex(db.Failed, "registry announced|digest of the manifest"):
                self.fetch(**change)
            self.assertEqual(self.state(), db.OK)


class ReportTests(unittest.TestCase):
    def test_the_repository_s_own_section_is_valid_and_has_only_the_approved_exception(self):
        section, problems = judge.load(ROOT)
        self.assertEqual((problems, section["unassessed"]), ([], []))
        self.assertEqual([{k: v for k, v in e.items() if k not in ("reason", "approval")} for e in section["exceptions"]], [
            {"id": "CVE-2026-115563", "target": "03-independent-enforcement/integrations/semgrep/runtime/requirements.lock", "package": "mcp",
             "version": "1.29.0", "controls": "semgrep-scan-only, no-network", "approved_by": "owner", "approved_on": "2026-12-30", "expires": "2027-03-30"}])

    def test_a_report_judged_again_from_its_text_gives_the_same_verdict(self):
        value = report(scan("project", FINDING))
        self.assertEqual(results.judge("supply_chain", json.dumps(value), {})[0], results.FAIL)
        clean = copy.deepcopy(value)
        clean["scans"][0]["findings"] = []
        self.assertEqual(results.judge("supply_chain", json.dumps(clean), {})[0], results.PASS)


if __name__ == "__main__":
    unittest.main()
