#!/usr/bin/env python3
"""Validate the upstream repository registry against the approved inventory.

REQUIRED below is the approved requirement: the 21 upstream repositories and the
group each belongs to. It is kept here, apart from the registry it judges, and
changes only with the repository owner's approval.

Exit codes: 0 valid, 1 invalid, 2 registry unreadable or not parseable.

Limits: this checks structure and internal consistency. It does not contact
GitHub, and it cannot tell a genuine evidence record from a hand-written one.
"""
if __name__ == "__main__":  # before any other import, so that no file of a project is loaded: see secure_start.py
    import os
    import sys
    sys.dont_write_bytecode = True  # a cache file would make a checkout unclean
    sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
    import secure_start
    secure_start.isolate()

import argparse
import json
import re
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

import upstreams

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_REGISTRY = ROOT / "governance" / "upstream-registry.json"

GOVERNANCE = "01-ai-governance"
TESTING = "02-testing-and-validation"
ENFORCEMENT = "03-independent-enforcement"
EXPECTED_COUNTS = {GOVERNANCE: 6, TESTING: 7, ENFORCEMENT: 8}
EXPECTED_TOTAL = 21

_REQUIRED_BY_CATEGORY = {
    GOVERNANCE: (
        "obra/superpowers",
        "github/spec-kit",
        "upstash/context7",
        "open-gsd/gsd-core",
        "agentsmd/agents.md",
        "Fission-AI/OpenSpec",
    ),
    TESTING: (
        "stryker-mutator/stryker-net",
        "boxed/mutmut",
        "stryker-mutator/stryker-js",
        "HypothesisWorks/hypothesis",
        "microsoft/playwright",
        "testcontainers/testcontainers-dotnet",
        "schemathesis/schemathesis",
    ),
    ENFORCEMENT: (
        "pre-commit/pre-commit",
        "actions/runner",
        "nektos/act",
        "open-policy-agent/conftest",
        "semgrep/semgrep",
        "gitleaks/gitleaks",
        "aquasecurity/trivy",
        "promptfoo/promptfoo",
    ),
}
REQUIRED = {
    f"https://github.com/{repo}": category
    for category, repos in _REQUIRED_BY_CATEGORY.items()
    for repo in repos
}
# Ids are the directive's numbering, so evidence about "TEST-08" always means one repository.
_ID_PREFIX = {GOVERNANCE: "GOV", TESTING: "TEST", ENFORCEMENT: "ENF"}
REQUIRED_IDS = {
    url: f"{_ID_PREFIX[category]}-{number:02d}"
    for number, (url, category) in enumerate(REQUIRED.items(), 1)
}
ASSESSMENT_FIELDS = (
    "installation_methods",
    "supported_platforms_and_languages",
    "supported_coding_agents",
    "external_service_requirements",
    "free_and_paid_limits",
    "compatibility_requirements",
    "full_integration_risk_review",
    "overlap",
    "integration_strategy",
)
COMMIT_ID = re.compile(r"(?!0+$)[0-9a-f]{40}([0-9a-f]{24})?")
# Each status after the first is a claim, and needs a PASS record for every step up to it.
STAGES = ("INVENTORIED", "RESEARCHED", "PLANNED", "CONFIGURED", "INTEGRATED", "VERIFIED")

INTEGRATION_STATUSES = frozenset(
    "INVENTORIED RESEARCHED PLANNED CONFIGURED INTEGRATED VERIFIED BLOCKED NOT_APPLICABLE".split()
)
VERIFICATION_STATUSES = frozenset("PASS FAIL BLOCKED NOT_RUN NOT_APPLICABLE PARTIAL".split())
LICENSE_STATUSES = frozenset("UNKNOWN IDENTIFIED REVIEWED".split())
TEXT_FIELDS = (
    "id",
    "name",
    "url",
    "category",
    "intended_capability",
    "integration_status",
    "license_status",
    "verification_status",
)


class RegistryUnreadable(Exception):
    """The file cannot be read as unambiguous JSON."""


def _reject_duplicate_keys(pairs):
    repeated = sorted(key for key, n in Counter(key for key, _ in pairs).items() if n > 1)
    if repeated:
        raise ValueError(f"duplicate JSON key(s): {', '.join(repeated)}")
    return dict(pairs)


def load(path):
    try:
        text = Path(path).read_text(encoding="utf-8")
        return json.loads(text, object_pairs_hook=_reject_duplicate_keys)
    except (OSError, ValueError, RecursionError) as exc:
        raise RegistryUnreadable(f"{path}: {exc}") from exc


def normalize_url(url):
    """Collapse spellings of one repository, for duplicate detection only."""
    url = url.strip().lower()
    url = url.removeprefix("https://").removeprefix("http://").removeprefix("www.")
    return url.rstrip("/").removesuffix(".git").rstrip("/")


def _is_timestamp(value):
    try:
        datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return False
    return "T" in value


def read_evidence(ref, subject, root):
    """Return (record, None) for a usable evidence reference, else (None, reason)."""
    if not isinstance(ref, str) or not ref.strip():
        return None, "evidence reference is not a non-empty string"
    if Path(ref).is_absolute():
        return None, f"{ref}: evidence path must be relative to the repository"
    try:
        target = (Path(root) / ref).resolve()
        if not target.is_relative_to(Path(root).resolve()):
            return None, f"{ref}: evidence path leaves the repository"
        record = load(target)
    except (RegistryUnreadable, OSError, ValueError, RuntimeError):
        return None, f"{ref}: not a readable JSON evidence record"
    if not isinstance(record, dict):
        return None, f"{ref}: evidence record must be a JSON object"
    for field in ("command", "commit", "timestamp"):
        if not isinstance(record.get(field), str) or not record[field].strip():
            return None, f"{ref}: evidence record lacks '{field}'"
    if not COMMIT_ID.fullmatch(record["commit"]):
        return None, f"{ref}: 'commit' is not a full commit id"
    if not _is_timestamp(record["timestamp"]):
        return None, f"{ref}: 'timestamp' is not an ISO 8601 date and time"
    if record.get("subject") != subject:
        return None, f"{ref}: evidence is for {record.get('subject')!r}, not {subject!r}"
    if record.get("supports") not in STAGES[1:]:
        return None, f"{ref}: 'supports' must name the status it is evidence for"
    if type(record.get("exit_code")) is not int:
        return None, f"{ref}: evidence record lacks an integer 'exit_code'"
    if not isinstance(record.get("status"), str) or record["status"] not in VERIFICATION_STATUSES:
        return None, f"{ref}: evidence record has no valid 'status'"
    if record["status"] == "PASS" and record["exit_code"] != 0:
        return None, f"{ref}: says PASS but the exit code was {record['exit_code']}"
    return record, None


def _is_text(value):
    return isinstance(value, str) and bool(value.strip())


def _check_assessments(entry, label, add):
    """An unknown stays marked unknown until a finding for it is recorded."""
    unknown = entry.get("not_yet_assessed")
    if not isinstance(unknown, list) or any(item not in ASSESSMENT_FIELDS for item in unknown):
        add("E_UNKNOWNS", f"{label}: 'not_yet_assessed' must list assessment fields")
        return
    integration = entry["integration_status"]
    if integration == "INVENTORIED" and set(unknown) != set(ASSESSMENT_FIELDS):
        add("E_UNKNOWNS", f"{label}: INVENTORIED means every assessment field is still unknown")
    if integration in STAGES[1:] and unknown:
        add("E_UNKNOWNS", f"{label}: {integration} but still unassessed: {', '.join(unknown)}")
    findings = entry.get("assessment", {})
    if not isinstance(findings, dict):
        add("E_SCHEMA", f"{label}: 'assessment' must be an object")
        return
    for field in ASSESSMENT_FIELDS:
        if (field in unknown) == _is_text(findings.get(field)):
            add("E_UNKNOWNS", f"{label}: {field} must be either marked unknown or have a recorded finding")


def _check_claims(entry, label, root, add):
    """A status that claims something was done must be backed by evidence."""
    integration = entry["integration_status"]
    verification = entry["verification_status"]
    refs = entry.get("evidence")
    if not isinstance(refs, list):
        add("E_SCHEMA", f"{label}: 'evidence' must be a list")
        return
    statuses, supported = set(), set()
    for ref in refs:
        record, problem = read_evidence(ref, entry["id"], root)
        if problem:
            add("E_EVIDENCE", f"{label}: {problem}")
        else:
            statuses.add(record["status"])
            if record["status"] == "PASS":
                supported.add(record.get("supports"))
    if integration in STAGES:
        unsupported = [s for s in STAGES[1:STAGES.index(integration) + 1] if s not in supported]
        if unsupported:
            add("E_EVIDENCE_REQUIRED", f"{label}: {integration} needs PASS evidence for {', '.join(unsupported)}")
    elif not _is_text(entry.get("status_reason")):
        add("E_REASON", f"{label}: {integration} needs a 'status_reason'")
    claims_success = integration in ("INTEGRATED", "VERIFIED") or verification == "PASS"
    if claims_success and "PASS" not in statuses:
        add("E_EVIDENCE_REQUIRED", f"{label}: {integration}/{verification} needs a PASS evidence record")
    if claims_success and statuses - {"PASS"}:
        add("E_CONTRADICTION", f"{label}: claims success while citing evidence that is not PASS")
    if verification in ("FAIL", "PARTIAL") and verification not in statuses:
        add("E_EVIDENCE_REQUIRED", f"{label}: {verification} needs a matching evidence record")
    if verification == "PASS" and integration not in ("INTEGRATED", "VERIFIED"):
        add("E_CONTRADICTION", f"{label}: verification PASS on something only {integration}")
    if integration == "VERIFIED" and verification != "PASS":
        add("E_CONTRADICTION", f"{label}: integration VERIFIED requires verification PASS")


def validate(data, root=ROOT):
    """Return a list of (code, message). An empty list means valid."""
    errors = []

    def add(code, message):
        errors.append((code, message))

    if not isinstance(data, dict) or not isinstance(data.get("repositories"), list):
        add("E_SCHEMA", "top level must be an object with a 'repositories' list")
        return errors
    if data.get("schema_version") != 1:
        add("E_SCHEMA", "'schema_version' must be 1")

    entries = data["repositories"]
    if len(entries) != EXPECTED_TOTAL:
        add("E_TOTAL", f"expected {EXPECTED_TOTAL} repositories, found {len(entries)}")

    ids, urls, categories = Counter(), Counter(), Counter()
    present = set()
    for index, entry in enumerate(entries):
        if not isinstance(entry, dict):
            add("E_SCHEMA", f"entry {index}: not an object")
            continue
        bad = [f for f in TEXT_FIELDS if not isinstance(entry.get(f), str) or not entry[f].strip()]
        if bad:
            add("E_SCHEMA", f"entry {index}: missing or empty field(s): {', '.join(bad)}")
            continue
        label = entry["id"]
        ids[label] += 1
        urls[normalize_url(entry["url"])] += 1
        categories[entry["category"]] += 1

        required_category = REQUIRED.get(entry["url"])
        if required_category is None:
            add("E_UNEXPECTED", f"{label}: {entry['url']} is not in the approved inventory")
        else:
            present.add(entry["url"])
            if label != REQUIRED_IDS[entry["url"]]:
                add("E_ID", f"{label}: {entry['url']} must have id {REQUIRED_IDS[entry['url']]}")
            if entry["category"] != required_category:
                add("E_CATEGORY", f"{label}: belongs in {required_category}, not {entry['category']}")

        for field, allowed in (
            ("integration_status", INTEGRATION_STATUSES),
            ("verification_status", VERIFICATION_STATUSES),
            ("license_status", LICENSE_STATUSES),
        ):
            if entry[field] not in allowed:
                add("E_STATUS", f"{label}: invalid {field} {entry[field]!r}")

        spdx = entry.get("license_spdx")
        if entry["license_status"] == "UNKNOWN":
            if spdx is not None:
                add("E_LICENSE", f"{label}: UNKNOWN license must have license_spdx null")
        elif not isinstance(spdx, str) or not spdx.strip():
            add("E_LICENSE", f"{label}: {entry['license_status']} license needs license_spdx")

        _check_assessments(entry, label, add)
        _check_claims(entry, label, root, add)

    for url in sorted(set(REQUIRED) - present):
        add("E_MISSING", f"mandatory repository missing: {url}")
    for value, n in sorted(ids.items()):
        if n > 1:
            add("E_DUP_ID", f"id {value!r} used {n} times")
    for value, n in sorted(urls.items()):
        if n > 1:
            add("E_DUP_URL", f"repository {value!r} listed {n} times")
    for category, expected in EXPECTED_COUNTS.items():
        if categories[category] != expected:
            add("E_CATEGORY_COUNT", f"{category}: expected {expected}, found {categories[category]}")
    return errors


def lock_problems(data, locked):
    """[(code, message)]: whether each entry names what the lock files pin. validate() looks only at the registry itself.

    Neither of them looks at the upstream; that is what "upstreams.py verify" does."""
    errors, seen = [], set()
    for entry in data["repositories"]:
        pin, label = locked.get(entry["id"]), entry["id"]
        seen.add(label)
        if pin is None:
            errors.append(("E_LOCK", f"{label}: no lock file pins it"))
            continue
        text, commit = entry.get("version_pin") or "", pin.get("commit") or pin.get("source_commit")
        head, _, more = text.partition(" (")
        commits = set(re.findall(r"\b[0-9a-f]{40}\b", text))
        if commits != {commit}:
            errors.append(("E_LOCK_COMMIT", f"{label}: the version pin names commit {', '.join(sorted(commits)) or 'none'}, the lock {commit}"))
        if pin.get("version"):
            named = re.fullmatch(r"(?:.*[ @]|)v?([^ @]+)", head)
            stated = [named[1] if named else head, *re.findall(r"\b(?:PyPI|npm|NuGet) [^\s;)]+ (\d[^\s;)]*)", more)]
            wrong = [v for v in stated if v.removeprefix("v") != pin["version"]]
        else:  # pinned as a commit in Git, with the tag or branch it was found at
            wrong = [] if head == pin.get("ref") or head == f"commit {commit}" and re.match(rf"{re.escape(str(pin.get('ref')))}\b", more) else [head]
        if wrong:
            errors.append(("E_LOCK_VERSION", f"{label}: the version pin says {', '.join(wrong)}, the lock {pin.get('version') or pin.get('ref')}"))
        if entry.get("license_spdx") != pin.get("license"):
            errors.append(("E_LOCK_LICENSE", f"{label}: license {entry.get('license_spdx')}, the lock says {pin.get('license')}"))
        if normalize_url(entry["url"]) != normalize_url(str(pin.get("url"))):
            errors.append(("E_LOCK", f"{label}: the lock is for {pin.get('url')}"))
    return errors + [("E_LOCK", f"{name}: pinned by a lock file, but not in the registry") for name in sorted(set(locked) - seen)]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("registry", nargs="?", default=DEFAULT_REGISTRY, type=Path)
    parser.add_argument("--root", default=ROOT, type=Path, help="base for evidence paths and the lock files")
    args = parser.parse_args(argv)
    try:
        data = load(args.registry)
    except RegistryUnreadable as exc:
        print(f"UNREADABLE: {exc}", file=sys.stderr)
        return 2
    errors = validate(data, args.root)
    if not errors:
        try:
            errors = lock_problems(data, upstreams.load_all(args.root)["upstreams"])
        except upstreams.Unusable as exc:
            errors = [("E_LOCK", f"the versions cannot be compared: {exc}")]
    if errors:
        for code, message in errors:
            print(f"{code}: {message}", file=sys.stderr)
        print(f"INVALID: {len(errors)} error(s)")
        return 1
    counts = Counter(entry["category"] for entry in data["repositories"])
    print(f"VALID: {len(data['repositories'])} repositories")
    for category in EXPECTED_COUNTS:
        print(f"  {category}: {counts[category]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
