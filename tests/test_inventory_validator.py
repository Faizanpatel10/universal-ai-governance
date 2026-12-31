"""Tests for the registry validator.

Negative tests assert the specific error code, so a test cannot pass merely
because the input was rejected for an unrelated reason. All broken inventories
are built in memory or in a temporary directory, never in the repository.
"""
import copy
import json
import re
import subprocess
import sys
import tempfile
import unittest
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import validate_inventory as vi  # noqa: E402

SCRIPT = ROOT / "scripts" / "validate_inventory.py"
REAL = vi.load(vi.DEFAULT_REGISTRY)  # the registry in this tree, judged with its evidence
# Mutation tests start from the registry of the Phase 0 merge (every entry INVENTORIED, no
# evidence), so each one isolates the error it introduces. Later claims cite evidence files that
# the temporary directories used here do not contain.
PHASE0_MERGE = "3bffb7ea339af3cc38265ac56d28afd7c89603e1"
BASE = json.loads(subprocess.run(["git", "show", f"{PHASE0_MERGE}:governance/upstream-registry.json"], cwd=ROOT,
                                 check=True, capture_output=True, text=True).stdout)
CATEGORIES = tuple(vi.EXPECTED_COUNTS)


class Base(unittest.TestCase):
    def setUp(self):
        self.data = copy.deepcopy(BASE)
        self.repos = self.data["repositories"]
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.root = self.tmp / "repo"
        self.root.mkdir()

    def codes(self):
        return {code for code, _ in vi.validate(self.data, self.root)}

    def assert_rejected(self, *expected):
        errors = vi.validate(self.data, self.root)
        found = {code for code, _ in errors}
        for code in expected:
            self.assertIn(code, found, errors)


class ValidInventoryTests(Base):
    def test_real_registry_is_valid(self):
        self.assertEqual(vi.validate(REAL, ROOT), [])

    def test_approved_inventory_has_21_split_6_7_8(self):
        self.assertEqual(len(vi.REQUIRED), 21)
        counts = Counter(vi.REQUIRED.values())
        self.assertEqual([counts[c] for c in CATEGORIES], [6, 7, 8])


class InventoryRejectionTests(Base):
    def test_removing_any_one_repository_is_rejected(self):
        for index, entry in enumerate(BASE["repositories"]):
            with self.subTest(removed=entry["id"]):
                self.data = copy.deepcopy(BASE)
                del self.data["repositories"][index]
                self.assert_rejected("E_MISSING", "E_TOTAL", "E_CATEGORY_COUNT")

    def test_duplicated_entry_is_rejected(self):
        self.repos.append(copy.deepcopy(self.repos[0]))
        self.assert_rejected("E_DUP_ID", "E_DUP_URL", "E_TOTAL")

    def test_duplicated_id_alone_is_rejected(self):
        self.repos[1]["id"] = self.repos[0]["id"]
        self.assertEqual(self.codes(), {"E_DUP_ID", "E_ID"})

    def test_ids_are_bound_to_their_repository(self):
        first, second = self.repos[0], self.repos[1]
        first["id"], second["id"] = second["id"], first["id"]
        self.assertEqual(self.codes(), {"E_ID"})
        for variant in ("gov-01", "GOV-01 ", "GOV-99"):
            with self.subTest(variant=variant):
                self.data = copy.deepcopy(BASE)
                self.data["repositories"][0]["id"] = variant
                self.assert_rejected("E_ID")

    def test_unknowns_must_be_marked_on_every_inventoried_entry(self):
        for value in (None, [], ["overlap"], "overlap"):
            with self.subTest(value=value):
                self.data = copy.deepcopy(BASE)
                entry = self.data["repositories"][0]
                if value is None:
                    entry.pop("not_yet_assessed", None)
                else:
                    entry["not_yet_assessed"] = value
                self.assert_rejected("E_UNKNOWNS")

    def test_an_inventoried_entry_has_no_findings_yet(self):
        entry = self.repos[0]
        entry["not_yet_assessed"].remove("overlap")
        entry["assessment"] = {"overlap": "a finding"}
        self.assertEqual(self.codes(), {"E_UNKNOWNS"})

    def test_duplicated_url_spellings_are_rejected(self):
        url = self.repos[0]["url"]
        for variant in (url, url + "/", url + ".git", url.upper(), url.replace("https", "http")):
            with self.subTest(variant=variant):
                self.data = copy.deepcopy(BASE)
                self.data["repositories"][1]["url"] = variant
                self.assert_rejected("E_DUP_URL")

    def test_every_wrong_category_is_rejected(self):
        for index, entry in enumerate(BASE["repositories"]):
            for category in CATEGORIES:
                if category == entry["category"]:
                    continue
                with self.subTest(entry=entry["id"], category=category):
                    self.data = copy.deepcopy(BASE)
                    self.data["repositories"][index]["category"] = category
                    self.assert_rejected("E_CATEGORY", "E_CATEGORY_COUNT")

    def test_swapped_categories_are_rejected_even_though_counts_match(self):
        first, second = self.repos[0], self.repos[6]
        first["category"], second["category"] = second["category"], first["category"]
        self.assertEqual(self.codes(), {"E_CATEGORY"})

    def test_substituted_repository_is_rejected(self):
        self.repos[0]["url"] = "https://github.com/example/substitute"
        self.assert_rejected("E_UNEXPECTED", "E_MISSING")

    def test_non_canonical_url_is_rejected(self):
        self.repos[0]["url"] += "/"
        self.assert_rejected("E_UNEXPECTED", "E_MISSING")

    def test_extra_repository_is_rejected(self):
        extra = copy.deepcopy(self.repos[0])
        extra.update(id="GOV-99", url="https://github.com/example/extra")
        self.repos.append(extra)
        self.assert_rejected("E_TOTAL", "E_UNEXPECTED")

    def test_each_missing_text_field_is_rejected(self):
        for field in vi.TEXT_FIELDS:
            with self.subTest(field=field):
                self.data = copy.deepcopy(BASE)
                del self.data["repositories"][0][field]
                self.assert_rejected("E_SCHEMA")

    def test_unknown_schema_version_is_rejected(self):
        self.data["schema_version"] = 2
        self.assertEqual(self.codes(), {"E_SCHEMA"})

    def test_evidence_must_be_a_list(self):
        self.repos[0]["evidence"] = "record.json"
        self.assert_rejected("E_SCHEMA")

    def test_invalid_statuses_are_rejected(self):
        for field in ("integration_status", "verification_status", "license_status"):
            for value in ("DONE", "pass"):
                with self.subTest(field=field, value=value):
                    self.data = copy.deepcopy(BASE)
                    self.data["repositories"][0][field] = value
                    self.assert_rejected("E_STATUS")

    def test_license_status_must_agree_with_spdx(self):
        self.repos[0]["license_spdx"] = None
        self.assert_rejected("E_LICENSE")
        self.repos[0].update(license_status="UNKNOWN", license_spdx="MIT")
        self.assert_rejected("E_LICENSE")

    def test_wrong_top_level_shape_is_rejected(self):
        for data in ([], {}, {"schema_version": 1, "repositories": {}}):
            with self.subTest(data=data):
                self.data = data
                self.assert_rejected("E_SCHEMA")

    def test_empty_inventory_is_rejected(self):
        self.data["repositories"] = []
        self.assert_rejected("E_TOTAL", "E_MISSING")


class EvidenceTests(Base):
    def setUp(self):
        super().setUp()
        self.entry = self.repos[0]

    def record(self, name="record.json", directory=None, **overrides):
        record = {
            "subject": self.entry["id"],
            "supports": "VERIFIED",
            "command": "example-tool --version",
            "commit": "1" * 40,
            "timestamp": "2026-01-01T00:00:00Z",
            "exit_code": 0,
            "status": "PASS",
        }
        record.update(overrides)
        (Path(directory or self.root) / name).write_text(json.dumps(record))
        return name

    def steps(self, status="VERIFIED"):
        """One usable record for each step up to a status."""
        reached = vi.STAGES[1:vi.STAGES.index(status) + 1]
        return [self.record(f"{step}.json", supports=step) for step in reached]

    def claim(self, integration="VERIFIED", verification="PASS", evidence=()):
        assessed = integration != "INVENTORIED"
        self.entry.update(
            integration_status=integration,
            verification_status=verification,
            evidence=list(evidence),
            not_yet_assessed=[] if assessed else list(vi.ASSESSMENT_FIELDS),
            assessment={field: "a finding" for field in vi.ASSESSMENT_FIELDS} if assessed else {},
        )

    def test_success_claims_without_evidence_are_rejected(self):
        for integration, verification in (
            ("VERIFIED", "PASS"),
            ("INTEGRATED", "NOT_RUN"),
            ("CONFIGURED", "NOT_RUN"),
            ("PLANNED", "NOT_RUN"),
            ("RESEARCHED", "NOT_RUN"),
            ("INVENTORIED", "PASS"),
        ):
            with self.subTest(integration=integration, verification=verification):
                self.claim(integration, verification)
                self.assert_rejected("E_EVIDENCE_REQUIRED")

    def test_failure_claims_without_evidence_are_rejected(self):
        for verification in ("FAIL", "PARTIAL"):
            with self.subTest(verification=verification):
                self.claim("CONFIGURED", verification, self.steps("CONFIGURED"))
                self.assertEqual(self.codes(), {"E_EVIDENCE_REQUIRED"})

    def test_claim_with_usable_evidence_is_accepted(self):
        for status in vi.STAGES[1:]:
            with self.subTest(status=status):
                verified = "PASS" if status in ("INTEGRATED", "VERIFIED") else "NOT_RUN"
                self.claim(status, verified, self.steps(status))
                self.assertEqual(vi.validate(self.data, self.root), [])

    def test_every_step_up_to_a_status_needs_its_own_evidence(self):
        for index, step in enumerate(vi.STAGES[1:]):
            with self.subTest(missing=step):
                refs = self.steps()
                del refs[index]
                self.claim(evidence=refs)
                self.assertEqual(self.codes(), {"E_EVIDENCE_REQUIRED"})

    def test_evidence_must_say_which_status_it_supports(self):
        for value in ("INVENTORIED", "DONE", None):
            with self.subTest(supports=value):
                self.claim(evidence=[*self.steps(), self.record("extra.json", supports=value)])
                self.assertEqual(self.codes(), {"E_EVIDENCE"})

    def test_something_only_inventoried_cannot_be_verified(self):
        self.claim("INVENTORIED", "PASS", [self.record()])
        self.assertEqual(self.codes(), {"E_CONTRADICTION"})

    def test_unknowns_cannot_be_cleared_without_a_finding(self):
        self.claim("RESEARCHED", "NOT_RUN", self.steps("RESEARCHED"))
        for value in ("", "  ", None):
            with self.subTest(finding=value):
                self.entry["assessment"]["overlap"] = value
                self.assertEqual(self.codes(), {"E_UNKNOWNS"})
        self.entry["not_yet_assessed"] = ["overlap"]
        self.assertEqual(self.codes(), {"E_UNKNOWNS"}, "RESEARCHED means nothing is left unassessed")
        self.entry["assessment"] = "all done"
        self.assert_rejected("E_SCHEMA")

    def test_blocked_and_not_applicable_need_a_reason(self):
        for status in ("BLOCKED", "NOT_APPLICABLE"):
            with self.subTest(status=status):
                self.claim(status, "NOT_RUN")
                self.entry.pop("status_reason", None)
                self.assertEqual(self.codes(), {"E_REASON"})
                self.entry["status_reason"] = "needs a paid account"
                self.assertEqual(self.codes(), set())

    def test_audited_status_inflation_is_rejected(self):
        """Closure audit: 19 entries marked CONFIGURED with nothing recorded used to pass."""
        for status in ("CONFIGURED", "RESEARCHED"):
            with self.subTest(status=status):
                self.data = copy.deepcopy(BASE)
                for entry in self.data["repositories"][2:]:
                    entry.update(integration_status=status, not_yet_assessed=[])
                self.assertEqual(self.codes(), {"E_EVIDENCE_REQUIRED", "E_UNKNOWNS"})

    def test_unusable_evidence_does_not_support_a_claim(self):
        (self.root / "README.md").write_text("it works")
        self.record("outside.json", directory=self.tmp)
        cases = {
            "nonexistent": "missing.json",
            "not json": "README.md",
            "traversal": "../outside.json",
            "absolute": str(self.tmp / "outside.json"),
            "wrong subject": self.record("subject.json", subject="TEST-07"),
            "nonzero exit": self.record("exit.json", exit_code=1),
            "boolean exit": self.record("bool.json", exit_code=False),
            "no command": self.record("command.json", command=""),
            "bad status": self.record("status.json", status="DONE"),
        }
        for label, ref in cases.items():
            with self.subTest(case=label):
                self.claim(evidence=[ref])
                self.assert_rejected("E_EVIDENCE", "E_EVIDENCE_REQUIRED")

    def test_absolute_path_inside_the_repository_is_rejected(self):
        self.claim(evidence=[str(self.root / self.record())])
        self.assert_rejected("E_EVIDENCE")

    def test_record_that_is_not_an_object_is_rejected(self):
        (self.root / "list.json").write_text("[1]")
        self.claim(evidence=["list.json"])
        self.assert_rejected("E_EVIDENCE")

    def test_each_required_record_field_must_be_present(self):
        for field in ("command", "commit", "timestamp", "exit_code", "status", "subject", "supports"):
            with self.subTest(field=field):
                name = self.record()
                record = json.loads((self.root / name).read_text())
                del record[field]
                (self.root / name).write_text(json.dumps(record))
                self.claim(evidence=[name])
                self.assert_rejected("E_EVIDENCE")

    def test_failing_evidence_cannot_accompany_a_success_claim(self):
        refs = [self.record(), self.record("fail.json", status="FAIL", exit_code=1)]
        self.claim(evidence=refs)
        self.assert_rejected("E_CONTRADICTION")

    def test_success_claim_rejects_any_record_that_is_not_pass(self):
        for status in ("PARTIAL", "BLOCKED", "NOT_RUN", "NOT_APPLICABLE"):
            with self.subTest(status=status):
                self.claim(evidence=[self.record(), self.record("other.json", status=status)])
                self.assert_rejected("E_CONTRADICTION")

    def test_placeholder_commit_and_timestamp_are_rejected(self):
        for field, value in (("commit", "x"), ("commit", "0" * 12), ("commit", "0" * 40), ("timestamp", "x"),
                             ("timestamp", "yesterday")):
            with self.subTest(field=field, value=value):
                self.claim(evidence=[self.record(**{field: value})])
                self.assert_rejected("E_EVIDENCE")

    def test_malformed_values_are_reported_without_crashing(self):
        nul, surrogate = "a" + chr(0) + "b.json", chr(0xD800) + ".json"
        cases = {
            "list status": self.record("list.json", status=["PASS"]),
            "object status": self.record("object.json", status={"a": 1}),
            "nul in path": nul,
            "surrogate in path": surrogate,
            "very long path": "a" * 5000,
        }
        for label, ref in cases.items():
            with self.subTest(case=label):
                self.claim(evidence=[ref])
                self.assert_rejected("E_EVIDENCE")

    def test_verified_integration_requires_verification_pass(self):
        self.claim("VERIFIED", "NOT_RUN", self.steps())
        self.assertEqual(self.codes(), {"E_CONTRADICTION"})


class CommandLineTests(Base):
    def run_cli(self, text, root=None):
        path = self.tmp / "registry.json"
        if text is not None:
            path.write_text(text)
        return subprocess.run(
            [sys.executable, "-B", str(SCRIPT), str(path), "--root", str(root or self.root)],
            capture_output=True,
            text=True,
        )

    def test_valid_registry_exits_0(self):
        result = self.run_cli(json.dumps(REAL), ROOT)  # with the evidence and the lock files it is compared with
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("VALID: 21 repositories", result.stdout)

    def test_invalid_registry_exits_1(self):
        del self.repos[0]
        result = self.run_cli(json.dumps(self.data))
        self.assertEqual(result.returncode, 1)
        self.assertIn("E_MISSING", result.stderr)

    def test_unparseable_or_absent_registry_exits_2(self):
        for label, text in (("absent", None), ("malformed", "{not json")):
            with self.subTest(case=label):
                self.assertEqual(self.run_cli(text).returncode, 2)

    def test_duplicate_json_keys_exit_2(self):
        text = json.dumps(BASE).replace('"schema_version": 1', '"schema_version": 1, "schema_version": 1')
        result = self.run_cli(text)
        self.assertEqual(result.returncode, 2)
        self.assertIn("duplicate JSON key", result.stderr)


class DocumentationTests(unittest.TestCase):
    ROW = re.compile(r"^\| ((?:GOV|TEST|ENF)-\d\d) \| \[[^\]]+\]\((https://github\.com/[^)]+)\)", re.M)

    def test_each_group_readme_lists_exactly_its_registry_entries(self):
        for category in CATEGORIES:
            with self.subTest(category=category):
                text = (ROOT / category / "README.md").read_text(encoding="utf-8")
                listed = sorted(self.ROW.findall(text))
                expected = sorted(
                    (e["id"], e["url"]) for e in REAL["repositories"] if e["category"] == category
                )
                self.assertEqual(listed, expected)


if __name__ == "__main__":
    unittest.main()
