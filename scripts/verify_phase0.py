#!/usr/bin/env python3
"""Run the Phase 0 acceptance criteria and record machine-generated evidence.

    verify_phase0.py                    before anything is committed (the default)
    verify_phase0.py --state committed  after the owner approved a commit
    verify_phase0.py --gitleaks PATH    also scan with the pinned Gitleaks binary
    verify_phase0.py --check            is the stored record still usable? writes nothing

The first three run every criterion and write the evidence record. A record stays
usable after a commit only if HEAD holds exactly the files that were verified.

Exit code 0 means every criterion is PASS (with --check: and the record is
current). Anything else exits 1. A criterion with no check is NOT_RUN.

Limits: this verifier lives in the repository it judges and was written by the
same agent as the code under test. It is neither independent nor tamper-proof.
"""
import argparse
import ast
import hashlib
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import fault_inject
import validate_inventory

ROOT = Path(__file__).resolve().parent.parent
EVIDENCE = "verification/evidence/phase-0"
RECORD = f"{EVIDENCE}/record.json"
SNAPSHOT = f"{EVIDENCE}/upstream-snapshot.json"
CRITERIA = "verification/acceptance/phase-0.json"
REGISTRY = "governance/upstream-registry.json"
LOGGED_CHECKS = ("registry_valid", "unit_tests", "fault_injection")
REQUIRED_ARTIFACTS = {SNAPSHOT, *(f"{EVIDENCE}/logs/{name}.log" for name in LOGGED_CHECKS)}
STATES = ("pre-commit", "committed")

BASELINE_COMMIT = "7b0e4b299f14cf7044d0a9611aa482034d025b66"
BASELINE_LICENSE_SHA256 = "75aa6e7ba0e3635e622ab4874f85177ecb0f5820640499df07bc2400969f05db"
REMOTE_URL = "https://github.com/Faizanpatel10/universal-ai-governance"
WORK_BRANCH = "phase-0/repository-foundation"
# The Phase 0 criteria, derived from the directive and awaiting owner review, held apart
# from the file that lists them.
REQUIRED_CRITERIA = {
    f"P0-AC{number:02d}": check
    for number, check in enumerate((
        "repository_identity", "group_directories", "registry_valid", "upstream_observed",
        "unit_tests", "fault_injection", "governance_documents", "state_and_plan_documents",
        "notices_cover_inventory", "license_preserved", "existing_files_preserved",
        "diff_clean", "secret_scan", "publication_state",
    ), 1)
}
# Number of items and a digest of their text, so that a removed or reworded rule or
# criterion is noticed. This shows that wording changed, not that it is right or obeyed.
# Update an entry only for a change the owner approved.
PHASE0_WORDING = (14, "228d854e674f4f64")
RULE_WORDING = {
    "T": (8, "1a1138864dfb12aa"), "I": (6, "86830785a0770f01"), "R": (5, "defc035002818eef"), "V": (8, "5cb664b963029342"),
    "X": (3, "658d3965ab93be4b"), "H": (7, "dbc672bf922abc06"), "S": (4, "bf6005313e707b69"),
}
ROADMAP_WORDING = {
    1: (15, "42e4344919c5241c"), 2: (5, "30ff698453004681"), 3: (5, "4f9a95ff29bd7e77"),
    4: (4, "b3ba537f005007e3"), 5: (3, "5b3b38737fadc70e"), 6: (4, "c000bf6e71d089a8"),
}
# GitHub cannot classify these two license files. Each was read, and the identifier
# holds only while the file is byte-for-byte the one that was read.
REVIEWED_LICENSES = {
    "TEST-10": ("MPL-2.0", "a37c2bca372e6c2c58fba6ddb50122d0d4536793"),
    "ENF-17": ("Apache-2.0", "079b383dacccbaccc7174faad248a3348dc70a0f"),
}

# The gitleaks binary inside gitleaks_8.30.1_linux_x64.tar.gz, whose SHA-256 is
# 551f6fc83ea457d62a0d98237cbad105af8d557003051f41f3e7ca7b3f2470eb.
GITLEAKS_SHA256 = "88f91962aa2f93ac6ab281d553b9e125f5197bbbce38f9f2437f7299c32e5509"

_CREDENTIAL_NAME = r"[\w-]*(?:password|passwd|secret|token|api[_-]?key|access[_-]?key)[\w-]*"
SECRET_PATTERNS = {
    "aws-access-key": r"\bAKIA[0-9A-Z]{16}\b",
    "github-token": r"\b(?:gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{50,})",
    "private-key": r"-----BEGIN [A-Z ]*PRIVATE KEY-----",
    "slack-token": r"\bxox[abprs]-[A-Za-z0-9-]{10,}",
    "google-api-key": r"\bAIza[0-9A-Za-z_-]{35}",
    "sk-style-api-key": r"\bsk-(?:ant-|proj-)?[A-Za-z0-9_-]{20,}",
    "assigned-credential": rf"(?i)\b{_CREDENTIAL_NAME}[\"']?\s*[:=]\s*[\"'][^\"'\s]{{8,}}[\"']",
    # Unquoted values: with a digit anywhere, or any value on a KEY=value line of its own.
    "unquoted-credential": rf"(?i)\b{_CREDENTIAL_NAME}\s*[:=]\s*(?=\S*\d)[^\s\"'<>(){{}}\[\]$,;]{{8,}}(?=[\s\"',;]|$)",
    "env-credential": rf"(?i)^\s*(?:export\s+)?{_CREDENTIAL_NAME}=[^\s\"'<>(){{}}\[\]$]{{8,}}\s*$",
    "bearer-token": r"(?i)\bbearer\s+[A-Za-z0-9._~+/-]{20,}",
    "json-web-token": r"\beyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}",
    "url-credential": r"(?i)\b[a-z][a-z0-9+.-]*://[^\s/:@]+:[^\s/@]+@",
    "local-home-path": r"/(?:home|Users)/[A-Za-z0-9._-]+",
    "email-address": r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b",
}


def run(root, *command, timeout=600):
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    return subprocess.run(command, cwd=root, capture_output=True, text=True, timeout=timeout, env=env)


def git(root, *args):
    result = run(root, "git", *args)
    if result.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)}: {result.stderr.strip()}")
    return result.stdout


def redact(root, text):
    return text.replace(str(root), "<repo>").replace(str(Path.home()), "~")


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def sha256_file(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def project_files(root):
    """Tracked and untracked files that are not ignored."""
    listed = git(root, "ls-files", "-z", "--cached", "--others", "--exclude-standard")
    return sorted(set(filter(None, listed.split("\0"))))


def digest_of(contents):
    """One digest for {name: content}, leaving out the evidence written about it."""
    digest = hashlib.sha256()
    for name in sorted(contents):
        if not name.startswith(f"{EVIDENCE}/"):
            digest.update(f"{name}\0{contents[name]}\n".encode())
    return digest.hexdigest()


def tree_digest(root):
    """Identity of the working tree."""
    contents = {}
    for name in project_files(root):
        target = root / name
        if target.is_symlink():
            content = f"LINK:{os.readlink(target)}"
        else:
            content = hashlib.sha256(target.read_bytes()).hexdigest() if target.is_file() else "DELETED"
        contents[name] = content
    return digest_of(contents)


def blob_bytes(root, blob):
    return subprocess.run(["git", "cat-file", "blob", blob], cwd=root, check=True,
                          capture_output=True).stdout


def commit_entries(root, commit):
    """(mode, blob id, path) for every file in a commit."""
    for item in filter(None, git(root, "ls-tree", "-r", "-z", commit).split("\0")):
        meta, name = item.split("\t", 1)
        mode, _kind, blob = meta.split()
        yield mode, blob, name


def commit_digest(root, commit):
    """The digest tree_digest() would give for a clean checkout of this commit."""
    contents = {}
    for mode, blob, name in commit_entries(root, commit):
        data = blob_bytes(root, blob)
        contents[name] = f"LINK:{data.decode()}" if mode == "120000" else hashlib.sha256(data).hexdigest()
    return digest_of(contents)


def is_ancestor(root, commit, descendant):
    return run(root, "git", "merge-base", "--is-ancestor", commit, descendant).returncode == 0


def wording_digest(texts):
    return hashlib.sha256("\n".join(" ".join(t.split()) for t in texts).encode()).hexdigest()[:16]


def wording_problems(label, texts, recorded):
    count, digest = recorded
    if len(texts) != count:
        return [f"{label}: {len(texts)} of {count} items present"]
    found = wording_digest(texts)
    return [] if found == digest else [f"{label}: wording differs from the recorded text (now {found})"]


def criteria_problems(criteria):
    """Whether the criteria file still lists exactly the required set, in the same words."""
    if [(c["id"], c["check"]) for c in criteria] != list(REQUIRED_CRITERIA.items()):
        return ["the criteria file differs from the required set"]
    return wording_problems(CRITERIA, [c["description"] for c in criteria], PHASE0_WORDING)


def doc_sections(text):
    """(heading, body) for each ## and ### heading. A ## body includes its ### parts."""
    found = list(re.finditer(r"^(#{2,3}) (.+)$", text, re.M))
    for index, match in enumerate(found):
        ends = (m.start() for m in found[index + 1:] if len(m[1]) <= len(match[1]))
        yield match[2].strip(), text[match.end():next(ends, len(text))].strip()


def outcome(problems, command, exit_code=None, **details):
    """PASS only when there is no problem."""
    if problems:
        details["problems"] = problems
    return {
        "status": "FAIL" if problems else "PASS",
        "command": command,
        "exit_code": exit_code,
        "details": details,
    }


def parse_unittest(output, exit_code):
    """Return (status, counts) from unittest's own summary."""
    ran = re.findall(r"^Ran (\d+) tests? in ", output, re.M)
    verdicts = re.findall(r"^(OK|FAILED|NO TESTS RAN)(?: \((.*)\))?$", output, re.M)
    if not ran or not verdicts:
        return "FAIL", {"ran": None, "note": "no unittest summary found"}
    word, extra = verdicts[-1]
    counts = {"ran": int(ran[-1]), "failures": 0, "errors": 0, "skipped": 0,
              "expected_failures": 0, "unexpected_successes": 0}
    for name, value in re.findall(r"([a-z][a-z ]+)=(\d+)", extra):
        counts[name.strip().replace(" ", "_")] = int(value)
    failed = exit_code != 0 or word != "OK" or counts["ran"] == 0
    if failed or counts["failures"] or counts["errors"] or counts["unexpected_successes"]:
        return "FAIL", counts
    if counts["skipped"] or counts["expected_failures"]:
        return "PARTIAL", counts
    counts["passed"] = counts["ran"]
    return "PASS", counts


def defined_tests(root):
    """How many test methods the test files define."""
    return sum(
        isinstance(item, ast.FunctionDef) and item.name.startswith("test")
        for path in sorted((root / "tests").glob("test*.py"))
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))) if isinstance(node, ast.ClassDef)
        for item in node.body)


def judge_unit_tests(root, log, exit_code):
    """Return (status, counts, problems). The summary must agree with the listed and defined tests."""
    status, counts = parse_unittest(log, exit_code)
    counts["defined"] = defined_tests(root)
    problems = []
    if status == "PASS":
        listed = len(re.findall(r"(?:\.\.\. |^)ok$", log, re.M))
        if listed != counts["ran"]:
            problems.append(f"summary says {counts['ran']} tests ran but {listed} are listed as ok")
        if counts["defined"] != counts["ran"]:
            problems.append(f"{counts['defined']} tests are defined but {counts['ran']} ran")
    return ("FAIL" if problems else status), counts, problems


def judge_fault_injection(log, exit_code):
    """Return (details, problems). Every listed fault must be reported as detected."""
    summary = re.findall(r"^DETECTED (\d+)/(\d+) injected faults$", log, re.M)
    detected = re.findall(r"^detected  (.+)$", log, re.M)
    expected = [fault[0] for fault in fault_inject.FAULTS]
    total = str(len(expected))
    problems = []
    if exit_code != 0 or summary != [(total, total)] or detected != expected:
        problems.append("not every listed fault was reported as detected")
    return {"detected": summary[-1][0] if summary else None,
            "injected": summary[-1][1] if summary else None}, problems


def scan_text(text):
    """Yield (pattern name, line number). Matched values are never returned."""
    for number, line in enumerate(text.splitlines(), 1):
        for name, pattern in SECRET_PATTERNS.items():
            if re.search(pattern, line):
                yield name, number


def canaries():
    """Fake values assembled at run time so this file does not flag itself."""
    return {
        "aws-access-key": "AKIA" + "Q" * 16,
        "github-token": "ghp_" + "a1" * 18,
        "private-key": "-----BEGIN " + "RSA PRIVATE KEY-----",
        "slack-token": "xoxb-" + "1" * 12,
        "google-api-key": "AIza" + "b" * 35,
        "sk-style-api-key": "sk-" + "c" * 24,
        "assigned-credential": "password" + " = " + "'not-a-real-value'",
        "unquoted-credential": "aws_secret_access_key" + " = " + "Zx9/" * 10,
        "env-credential": "DB_PASSWORD" + "=" + "correcthorsebattery",
        "bearer-token": "Authorization: Bearer " + "q7" * 12,
        "json-web-token": ".".join(("eyJ" + "a" * 12, "eyJ" + "b" * 12, "c" * 12)),
        "url-credential": "postgres" + "://admin:" + "example-pass" + "@db/x",
        "local-home-path": "/home/" + "someone",
        "email-address": "person" + "@" + "example.org",
    }


def staged_entries(root):
    """(mode, blob id, path) for everything a commit would publish."""
    for item in filter(None, git(root, "ls-files", "-s", "-z").split("\0")):
        meta, name = item.split("\t", 1)
        mode, blob, _stage = meta.split()
        yield mode, blob, name


def check_repository_identity(root, state="pre-commit"):
    remotes = git(root, "remote").split()
    urls = git(root, "remote", "get-url", "--all", "origin").split()
    urls += git(root, "remote", "get-url", "--push", "--all", "origin").split()
    branch = git(root, "branch", "--show-current").strip()
    head = git(root, "rev-parse", "HEAD").strip()
    ancestor = run(root, "git", "merge-base", "--is-ancestor", BASELINE_COMMIT, "HEAD").returncode
    problems = []
    if remotes != ["origin"]:
        problems.append(f"expected only the origin remote, found {remotes}")
    if {url.removesuffix(".git") for url in urls} != {REMOTE_URL}:
        problems.append(f"origin fetches from or pushes to {sorted(set(urls))}")
    if branch != WORK_BRANCH and not (state == "committed" and branch == "main"):
        problems.append(f"branch is {branch}")
    if ancestor != 0:
        problems.append("baseline commit is not an ancestor of HEAD")
    status = git(root, "status", "--porcelain=v1", "--untracked-files=all").splitlines()
    status = [line for line in status if f"{EVIDENCE}/" not in line]
    return outcome(problems, "git remote; git remote get-url; git branch --show-current; git merge-base --is-ancestor",
                   ancestor, urls=sorted(set(urls)), branch=branch, head=head, working_tree_status=status)


def check_group_directories(root):
    row = re.compile(r"^\| ((?:GOV|TEST|ENF)-\d\d) \| \[([^\]]+)\]\(([^)]+)\) \| (.+?) \| ([^|]+) \| ([A-Z_]+) \|$", re.M)
    entries = validate_inventory.load(root / REGISTRY)["repositories"]
    problems, listed_counts = [], {}
    known = {e["url"].lower() for e in entries} | {REMOTE_URL.lower()}
    for name in project_files(root):
        if name.endswith(".md") and (root / name).is_file():
            for link in re.findall(r"github\.com/[\w.-]+/[\w.-]+", (root / name).read_text(encoding="utf-8"), re.I):
                if f"https://{link.lower().removesuffix('.git').rstrip('.')}" not in known:
                    problems.append(f"{name}: links to {link}, which is not in the registry")
    for category in validate_inventory.EXPECTED_COUNTS:
        readme = root / category / "README.md"
        if not readme.is_file():
            problems.append(f"{category}/README.md is missing")
            continue
        text = readme.read_text(encoding="utf-8")
        listed = sorted(row.findall(text))
        expected = sorted((e["id"], e["name"], e["url"], e["intended_capability"], str(e["license_spdx"]),
                           e["integration_status"]) for e in entries if e["category"] == category)
        claimed = set(re.findall(r"\b[A-Z][A-Z_]+\b", text)) & validate_inventory.INTEGRATION_STATUSES
        overstated = claimed - {e["integration_status"] for e in entries if e["category"] == category}
        if overstated:
            problems.append(f"{category}/README.md mentions {', '.join(sorted(overstated))}, unlike the registry")
        listed_counts[category] = len(listed)
        if listed != expected:
            problems.append(f"{category}/README.md table differs from the registry")
    return outcome(problems, "compare group README tables with the registry", listed=listed_counts)


def check_registry_valid(root):
    command = [sys.executable, "-B", "scripts/validate_inventory.py"]
    result = run(root, *command)
    problems = [] if result.returncode == 0 else [result.stderr.strip() or "validator failed"]
    for entry in validate_inventory.load(root / REGISTRY)["repositories"]:
        claim = [entry.get(f) for f in ("integration_status", "verification_status", "evidence", "version_pin")]
        if claim != ["INVENTORIED", "NOT_RUN", [], None]:
            problems.append(f"{entry.get('id')}: Phase 0 integrates nothing, so it may only be INVENTORIED and NOT_RUN")
    check = outcome(problems, "python3 scripts/validate_inventory.py", result.returncode,
                    output=result.stdout.strip().splitlines())
    check["log"] = result.stdout + result.stderr
    return check


def check_upstream_observed(root):
    snapshot = validate_inventory.load(root / SNAPSHOT)
    entries = validate_inventory.load(root / REGISTRY)["repositories"]
    observed = {r["id"]: r for r in snapshot["repositories"]}
    problems = []
    if sorted(observed) != sorted(e["id"] for e in entries):
        problems.append("snapshot and registry list different ids")
    for entry in entries:
        seen = observed.get(entry["id"])
        if seen is None:
            continue
        label = entry["id"]
        if seen.get("url") != entry["url"]:
            problems.append(f"{label}: snapshot is for another URL")
        elif "error" in seen:
            problems.append(f"{label}: {seen['error']}")
        else:
            if f"https://github.com/{seen['full_name']}" != entry["url"]:
                problems.append(f"{label}: canonical name is now {seen['full_name']}")
            if seen["archived"]:
                problems.append(f"{label}: upstream is archived")
            licence = seen.get("license") or {}
            spdx = licence.get("spdx_reported_by_github")
            if not spdx:
                problems.append(f"{label}: no license file reported")
            elif spdx == "NOASSERTION":
                if REVIEWED_LICENSES.get(label) != (entry["license_spdx"], licence.get("blob_sha")):
                    problems.append(f"{label}: license file or identifier differs from the one reviewed")
            elif spdx != entry["license_spdx"]:
                problems.append(f"{label}: license {entry['license_spdx']} but GitHub reports {spdx}")
    lineage = snapshot.get("gsd_lineage", {})
    if not (lineage.get("predecessor_archived") and lineage.get("readme_links_to_successor")):
        problems.append("GSD Core lineage is not confirmed by the predecessor repository")
    return outcome(problems, "compare upstream-snapshot.json with the registry (offline)",
                   snapshot_fetched_at=snapshot.get("fetched_at"), observed=len(observed), gsd_lineage=lineage)


def check_unit_tests(root):
    result = run(root, sys.executable, "-B", "-m", "unittest", "discover", "-s", "tests", "-v")
    output = result.stdout + result.stderr
    status, counts, problems = judge_unit_tests(root, output, result.returncode)
    details = {"counts": counts, "problems": problems} if problems else {"counts": counts}
    return {"status": status, "command": "python3 -m unittest discover -s tests -v",
            "exit_code": result.returncode, "details": details, "log": output}


def check_fault_injection(root):
    result = run(root, sys.executable, "-B", "scripts/fault_inject.py")
    log = result.stdout + result.stderr
    details, problems = judge_fault_injection(log, result.returncode)
    check = outcome(problems, "python3 scripts/fault_inject.py", result.returncode, **details)
    check["log"] = log
    return check


def check_governance_documents(root):
    path = root / "governance/RULES.md"
    rules = {}
    for letter, number, rule in re.findall(r"^\| ([A-Z])-(\d\d) \| (.+?) \|",
                                           path.read_text(encoding="utf-8") if path.is_file() else "", re.M):
        rules.setdefault(letter, []).append(f"{number} {rule}")
    problems = [f"governance/RULES.md: unrecorded rule group {g}" for g in sorted(set(rules) - set(RULE_WORDING))]
    for letter, recorded in RULE_WORDING.items():
        problems += wording_problems(f"governance/RULES.md group {letter}", rules.get(letter, []), recorded)
    needed = {
        "AGENTS.md": ["governance/RULES.md", "docs/PROJECT_STATE.md",
                      "- Do not commit, push, merge, release, deploy or install anything globally without the owner's approval.",
                      "- Do not start a phase the owner has not authorized."],
        "CLAUDE.md": ["@AGENTS.md", "@governance/RULES.md"],
    }
    for name, fragments in needed.items():
        text = (root / name).read_text(encoding="utf-8") if (root / name).is_file() else ""
        if name == "CLAUDE.md":
            text = set(text.splitlines())  # an import must be a line of its own
        missing = [f for f in fragments if f not in text]
        if missing:
            problems.append(f"{name}: missing {', '.join(missing)}")
    return outcome(problems, "compare rules with their recorded wording; look for required instructions and links")


def check_state_and_plan_documents(root):
    needed = {
        "docs/PROJECT_STATE.md": ["Current phase", "Approved decisions", "Completed requirements",
                                  "Verified implementations", "Outstanding gaps", "Open blockers",
                                  "Git", "Verification evidence", "Next steps"],
        "docs/ROADMAP.md": [f"Phase {n}" for n in range(7)],
        "docs/ARCHITECTURE.md": ["Purpose", "Integration boundaries", "Failure modes",
                                 "Workflow selection", "Agent compatibility", "Evidence"],
    }
    problems = []
    for name, sections in needed.items():
        text = (root / name).read_text(encoding="utf-8") if (root / name).is_file() else ""
        filled = [heading for heading, body in doc_sections(text) if body]
        missing = [s for s in sections if not any(h.startswith(s) for h in filled)]
        if missing:
            problems.append(f"{name}: missing or empty section(s) {', '.join(missing)}")
        if name == "docs/ROADMAP.md":
            for phase, recorded in ROADMAP_WORDING.items():
                body = "".join(b for h, b in doc_sections(text) if h.startswith(f"Phase {phase}:"))
                problems += wording_problems(f"{name} Phase {phase} criteria",
                                             re.findall(r"^\d+\. (.+)$", body, re.M), recorded)
    return outcome(problems, "look for required sections; compare roadmap criteria with their recorded wording")


def check_notices_cover_inventory(root):
    path = root / "THIRD_PARTY_NOTICES.md"
    listed = Counter(re.findall(r"^\| \[([^\]]+)\]\(([^)]+)\) \| ([^|]+) \|$",
                                path.read_text(encoding="utf-8") if path.is_file() else "", re.M))
    expected = Counter((e["name"], e["url"], str(e["license_spdx"]))
                       for e in validate_inventory.load(root / REGISTRY)["repositories"])
    problems = [f"not listed as in the registry: {' '.join(row)}" for row in expected - listed]
    problems += [f"listed but not in the registry: {' '.join(row)}" for row in listed - expected]
    return outcome(problems, "match THIRD_PARTY_NOTICES.md rows to the registry")


def check_license_preserved(root):
    digest = sha256_file(root / "LICENSE")
    diff = run(root, "git", "diff", "--quiet", BASELINE_COMMIT, "--", "LICENSE").returncode
    problems = [] if digest == BASELINE_LICENSE_SHA256 and diff == 0 else ["LICENSE changed"]
    return outcome(problems, f"sha256sum LICENSE; git diff --quiet {BASELINE_COMMIT[:7]} -- LICENSE",
                   diff, sha256=digest)


def check_existing_files_preserved(root):
    baseline = git(root, "ls-tree", "-r", "--name-only", BASELINE_COMMIT).split()
    changes = git(root, "diff", "--name-status", BASELINE_COMMIT).splitlines()
    problems = [f"removed, renamed or retyped: {c}" for c in changes if c.startswith(("D", "R", "T"))]
    original = git(root, "show", f"{BASELINE_COMMIT}:README.md")
    if not (root / "README.md").is_file() or not (root / "README.md").read_text("utf-8").startswith(original):
        problems.append("README.md no longer begins with its original text")
    return outcome(problems, f"git ls-tree; git diff --name-status {BASELINE_COMMIT[:7]}",
                   baseline_files=baseline, tracked_changes=changes)


def check_diff_clean(root):
    reports = [run(root, "git", "diff", "--check", BASELINE_COMMIT).stdout]
    untracked = git(root, "ls-files", "-z", "--others", "--exclude-standard").split("\0")
    for name in filter(None, untracked):
        reports.append(run(root, "git", "diff", "--no-index", "--check", "--", os.devnull, name).stdout)
    problems = [line for report in reports for line in report.splitlines() if re.match(r"\S.*:\d+: ", line)]
    return outcome(problems, "git diff --check (tracked); git diff --no-index --check (untracked)",
                   untracked_files_checked=len(reports) - 1)


def run_gitleaks(root, binary):
    """Return (details, problems) from the pinned Gitleaks release. Anything else is not executed."""
    binary = Path(binary).resolve()
    if sha256_file(binary) != GITLEAKS_SHA256:
        raise RuntimeError("the given Gitleaks binary is not the pinned release, so it was not executed")
    for name in (".gitleaks.toml", ".gitleaksignore"):
        if (root / name).exists():
            raise RuntimeError(f"{name} could hide findings")
    offline = shutil.which("unshare") and run(root, "unshare", "-rn", "true").returncode == 0
    command = [*(["unshare", "-rn"] if offline else []), str(binary)]

    def scan(kind, target):
        result = run(root, *command, kind, "--no-banner", "--redact", "--ignore-gitleaks-allow",
                     "--report-format", "json", "--report-path", "-", str(target))
        findings = json.loads(result.stdout or "[]")
        if result.returncode != (1 if findings else 0):
            raise RuntimeError(f"gitleaks {kind} exited {result.returncode} with {len(findings)} findings")
        return result, findings

    scans, problems = [], []
    with tempfile.TemporaryDirectory() as tmp:
        control, export = Path(tmp) / "control", Path(tmp) / "export"
        control.mkdir()
        (control / "planted.txt").write_text("ghp_" + secrets.token_hex(18) + "\n")
        if not scan("dir", control)[1]:
            raise RuntimeError("gitleaks did not detect a planted token")
        files = [(f"working/{n}", (root / n).read_bytes()) for n in project_files(root)
                 if (root / n).is_file() and not (root / n).is_symlink()]
        files += [(f"staged/{n}", blob_bytes(root, b)) for m, b, n in staged_entries(root) if m != "160000"]
        for name, data in files:
            (export / name).parent.mkdir(parents=True, exist_ok=True)
            (export / name).write_bytes(data)
        for scope, kind, target in (("tracked, staged and untracked files", "dir", export),
                                    ("full Git history", "git", root)):
            result, findings = scan(kind, target)
            commits = re.search(r"(\d+) commits scanned", result.stderr)
            scans.append({"scope": scope, "exit_code": result.returncode, "findings": len(findings),
                          "scanned": f"{commits[1]} commits" if commits else f"{len(files)} files"})
            problems += [f"gitleaks: {f['RuleID']} in {f['File'].removeprefix(str(export) + '/')}:{f['StartLine']}"
                         for f in findings]
    return {"status": "FAIL" if problems else "PASS",
            "version": run(root, *command, "version").stdout.strip(), "binary_sha256": GITLEAKS_SHA256,
            "network": "disabled" if offline else "available",
            "planted_token_detected": True, "scans": scans}, problems


def check_secret_scan(root, gitleaks=None):
    problems = [f"scanner failed to detect its {name} canary"
                for name, value in canaries().items()
                if name not in {hit for hit, _ in scan_text(value)}]
    seen = set()
    for mode, blob, name in staged_entries(root):
        if mode not in ("100644", "100755"):
            problems.append(f"{name}: links and submodules are not allowed")
            continue
        seen.add(blob)
        staged = blob_bytes(root, blob).decode("utf-8", errors="replace")
        problems += [f"{name} (staged):{line}: {kind}" for kind, line in scan_text(staged)]
    commits = git(root, "rev-list", "--all").split()
    for commit in commits:
        for mode, blob, name in commit_entries(root, commit):
            if blob not in seen and mode != "160000":
                seen.add(blob)
                text = blob_bytes(root, blob).decode("utf-8", errors="replace")
                problems += [f"{name} (commit {commit[:12]}):{line}: {kind}" for kind, line in scan_text(text)]
    scanned = 0
    for name in project_files(root):
        if (root / name).is_symlink():
            problems.append(f"{name}: links are not allowed")
            continue
        if name == RECORD or not (root / name).is_file():
            continue
        scanned += 1
        text = (root / name).read_text(encoding="utf-8", errors="replace")
        problems += [f"{name}:{line}: {kind}" for kind, line in scan_text(text)]
    report = {"status": "NOT_RUN"}
    if gitleaks:
        report, found = run_gitleaks(root, gitleaks)
        problems += found
    return outcome(problems, "pattern scan inside verify_phase0.py", files_scanned=scanned,
                   commits_scanned=len(commits), patterns=len(SECRET_PATTERNS), gitleaks=report,
                   limitation="A short pattern list is not comprehensive; no finding is not proof of no secret.")


def check_publication_state(root, state="pre-commit"):
    remote = run(root, "git", "ls-remote", "origin", timeout=60)
    if remote.returncode != 0:
        return {"status": "BLOCKED", "command": "git ls-remote origin", "exit_code": remote.returncode,
                "details": {"problems": [remote.stderr.strip()]}}
    refs = dict(reversed(line.split("\t")) for line in remote.stdout.splitlines())
    extra = git(root, "rev-list", "--all", "--not", BASELINE_COMMIT).split()
    problems = []
    if state == "pre-commit":
        if refs != {"HEAD": BASELINE_COMMIT, "refs/heads/main": BASELINE_COMMIT}:
            problems.append("remote refs differ from the baseline")
        if extra:
            problems.append(f"{len(extra)} commit(s) beyond the baseline on local refs; "
                            "if the owner approved them, use --state committed")
    else:
        if not extra or commit_digest(root, "HEAD") != tree_digest(root):
            problems.append("HEAD does not hold the files being verified")
        branches = {"refs/heads/main", f"refs/heads/{WORK_BRANCH}"}
        tracking = {ref.replace("heads", "remotes/origin") for ref in branches} | {"refs/remotes/origin/HEAD"}
        for ref in git(root, "for-each-ref", "--format=%(refname)").split():
            if ref not in branches | tracking and git(root, "rev-list", "-1", ref, "--not", BASELINE_COMMIT):
                problems.append(f"{ref} holds commits outside the expected branches")
        for ref, commit in refs.items():
            if ref.startswith("refs/pull/"):  # anyone can open one on a public repository
                continue
            if ref not in branches | {"HEAD"}:
                problems.append(f"unexpected remote ref {ref}")
            elif not is_ancestor(root, BASELINE_COMMIT, commit):
                problems.append(f"remote {ref} is at a commit that is unknown here or not built on the baseline")
    return outcome(problems, "git ls-remote origin; git rev-list --all --not <baseline>",
                   remote.returncode, state=state, remote_refs=refs, local_commits_beyond_baseline=len(extra),
                   limitation="Shows what was committed and pushed, not whether the owner approved it.")


CHECKS = {
    "repository_identity": check_repository_identity,
    "group_directories": check_group_directories,
    "registry_valid": check_registry_valid,
    "upstream_observed": check_upstream_observed,
    "unit_tests": check_unit_tests,
    "fault_injection": check_fault_injection,
    "governance_documents": check_governance_documents,
    "state_and_plan_documents": check_state_and_plan_documents,
    "notices_cover_inventory": check_notices_cover_inventory,
    "license_preserved": check_license_preserved,
    "existing_files_preserved": check_existing_files_preserved,
    "diff_clean": check_diff_clean,
    "secret_scan": check_secret_scan,
    "publication_state": check_publication_state,
}
# These depend only on the files and the history, so --check repeats them instead of
# trusting the record. The others depend on the moment or take minutes to run.
MOMENTARY_CHECKS = {"repository_identity", "unit_tests", "fault_injection", "publication_state"}


def run_criteria(criteria, checks, root, options=None):
    """Run each criterion's check. options maps a check name to extra arguments for it."""
    results = []
    for criterion in criteria:
        check = checks.get(criterion["check"])
        started = now()
        if check is None:
            result = {"status": "NOT_RUN", "command": None, "exit_code": None,
                      "details": {"problems": [f"no check named {criterion['check']}"]}}
        else:
            try:
                result = check(root, **(options or {}).get(criterion["check"], {}))
            except Exception as exc:  # a check that cannot run is never a pass
                result = {"status": "BLOCKED", "command": criterion["check"], "exit_code": None,
                          "details": {"problems": [redact(root, f"{type(exc).__name__}: {exc}")]}}
        results.append({"requirement_id": criterion["id"], "task_id": criterion["task"],
                        "check": criterion["check"], "description": criterion["description"],
                        "started_at": started, **result})
    return results


def compute_verdict(results):
    statuses = [r["status"] for r in results]
    if not statuses:
        return "BLOCKED"
    if "FAIL" in statuses:
        return "FAIL"
    if all(status == "PASS" for status in statuses):
        return "VERIFIED_PASS"
    if all(status == "BLOCKED" for status in statuses):
        return "BLOCKED"
    return "PARTIAL"


UNUSABLE = (validate_inventory.RegistryUnreadable, AttributeError, KeyError, TypeError,
            ValueError, OSError, RuntimeError, subprocess.SubprocessError)


def clean_log(root, log):
    return "\n".join(line.rstrip() for line in redact(root, log).rstrip().splitlines()) + "\n"


def result_problems(root, result):
    """Reasons one stored result is not a supported PASS."""
    label, name, code = result["requirement_id"], result["check"], result["exit_code"]
    if result["status"] != "PASS":
        return [f"{label} is {result['status']}"]
    problems = [f"{label} is PASS but lists problems"] if result["details"].get("problems") else []
    path = f"{EVIDENCE}/logs/{name}.log"
    log = ""
    if name in LOGGED_CHECKS:
        if result.get("artifact") != path or not (root / path).is_file():
            return problems + [f"{label} has no log"]
        log = (root / path).read_text(encoding="utf-8")
    if name in MOMENTARY_CHECKS and (type(code) is not int or code != 0):
        problems.append(f"{label} is PASS but its exit code is {code}")
    if name == "unit_tests":
        status, counts, _ = judge_unit_tests(root, log, code)
        if status != "PASS" or counts != result["details"].get("counts"):
            problems.append(f"{label}: the log does not support the recorded result")
    elif name == "fault_injection":
        details, found = judge_fault_injection(log, code)
        if found or details != result["details"]:
            problems.append(f"{label}: the log does not support the recorded result")
    elif name not in MOMENTARY_CHECKS:
        criterion = {"id": label, "task": "", "check": name, "description": ""}
        again = run_criteria([criterion], CHECKS, root)[0]
        if again["status"] != "PASS":
            problems.append(f"{label} is {again['status']} when repeated: {again['details'].get('problems')}")
        elif again["exit_code"] != code or (log and clean_log(root, again["log"]) != log):
            problems.append(f"{label}: repeating the check gives a different exit code or log")
    return problems


def commit_problems(root, record):
    """A record belongs to HEAD if made on it, or if HEAD has since committed the verified files."""
    recorded, head = record.get("commit"), git(root, "rev-parse", "HEAD").strip()
    if recorded == head:
        return []
    if not isinstance(recorded, str) or not validate_inventory.COMMIT_ID.fullmatch(recorded):
        return ["record names no usable commit"]
    if not is_ancestor(root, recorded, head):
        return ["record was made for another commit, which HEAD does not build on"]
    if commit_digest(root, head) != record.get("tree_digest"):
        return ["record was made for another commit, and HEAD does not hold the verified files"]
    if git(root, "status", "--porcelain", "--untracked-files=all", "--", EVIDENCE):
        return ["the evidence on disk is not the evidence committed at HEAD"]
    return []


def check_record(root):
    """Reasons the stored evidence cannot be relied on. Empty means current."""
    try:
        record = validate_inventory.load(root / RECORD)
        criteria = validate_inventory.load(root / CRITERIA)["criteria"]
        results = record["results"]
        artifacts = record["artifacts"]
        if not isinstance(results, list) or not isinstance(artifacts, dict):
            return ["no usable record: wrong types"]
        problems = criteria_problems(criteria) + commit_problems(root, record)
        covered = sorted((r["requirement_id"], r["check"]) for r in results)
        if covered != sorted(REQUIRED_CRITERIA.items()):
            problems.append("record does not cover exactly the required criteria")
        if record.get("tree_digest") != tree_digest(root):
            problems.append("STALE: files have changed since verification")
        problems += [f"required artifact not in the record: {n}" for n in sorted(REQUIRED_ARTIFACTS - set(artifacts))]
        present = {p.relative_to(root).as_posix() for p in (root / EVIDENCE).rglob("*")
                   if p.is_file() or p.is_symlink()}
        problems += [f"evidence file not in the record: {n}" for n in sorted(present - set(artifacts) - {RECORD})]
        for name, digest in artifacts.items():
            if not (root / name).is_file() or sha256_file(root / name) != digest:
                problems.append(f"artifact missing or altered: {name}")
        if record["verdict"] != compute_verdict(results):
            problems.append("recorded verdict does not follow from the results")
        if record.get("summary") != dict(Counter(r["status"] for r in results)):
            problems.append("recorded summary does not follow from the results")
        for result in results:
            problems += result_problems(root, result)
    except UNUSABLE as exc:
        return [f"no usable record: {type(exc).__name__}: {exc}"]
    return problems


def verify(root, state="pre-commit", gitleaks=None):
    (root / RECORD).unlink(missing_ok=True)  # a run that dies must not leave an earlier pass
    criteria = validate_inventory.load(root / CRITERIA)["criteria"]
    digest_before = tree_digest(root)
    started = now()
    options = {}
    if state != "pre-commit":
        options = {name: {"state": state} for name in ("repository_identity", "publication_state")}
    if gitleaks:
        options["secret_scan"] = {"gitleaks": gitleaks}
    results = run_criteria(criteria, CHECKS, root, options)
    changed = criteria_problems(criteria)
    if changed:
        results.append({"requirement_id": "P0-AC00", "task_id": "P0.7", "check": "criteria_unchanged",
                        "description": "The criteria file is the required set.", "started_at": now(),
                        "status": "FAIL", "command": "compare the criteria file with REQUIRED_CRITERIA",
                        "exit_code": None, "details": {"problems": changed}})

    logs = root / EVIDENCE / "logs"
    shutil.rmtree(logs, ignore_errors=True)
    logs.mkdir(parents=True, exist_ok=True)
    artifacts = {}
    if (root / SNAPSHOT).is_file():
        artifacts[SNAPSHOT] = sha256_file(root / SNAPSHOT)
    for result in results:
        log = result.pop("log", None)
        if log is None:
            continue
        name = f"{EVIDENCE}/logs/{result['check']}.log"
        cleaned = clean_log(root, log)
        leaks = sorted({kind for kind, _ in scan_text(cleaned)})
        if leaks:  # fail, and keep the matched text out of a public repository
            cleaned = f"[withheld: output matched {', '.join(leaks)}]\n"
            result["status"] = "FAIL"
            result["details"].setdefault("problems", []).append(f"log contains: {', '.join(leaks)}")
        (root / name).write_text(cleaned, encoding="utf-8")
        result["artifact"] = name
        artifacts[name] = sha256_file(root / name)

    digest_after = tree_digest(root)
    if digest_after != digest_before:
        results[0]["status"] = "FAIL"
        results[0]["details"].setdefault("problems", []).append("files changed while verification ran")

    for result in results:
        found = sorted({kind for kind, _ in scan_text(redact(root, json.dumps(result, indent=2)))})
        if found:
            result.update(status="FAIL", details={"problems": [f"details withheld: matched {', '.join(found)}"]})

    record = {
        "schema_version": 1,
        "phase": 0,
        "generator": "scripts/verify_phase0.py",
        "started_at": started,
        "finished_at": now(),
        "state": state,
        "commit": git(root, "rev-parse", "HEAD").strip(),
        "tree_digest": digest_after,
        "tools": {"python": sys.version.split()[0], "git": git(root, "--version").split()[-1]},
        "results": results,
        "artifacts": artifacts,
        "summary": dict(Counter(r["status"] for r in results)),
        "verdict": compute_verdict(results),
        "scope": "Phase 0 foundation only. No upstream tool was installed, integrated or run.",
        "limitations": [
            "Verifier and code under test share an author; this is not independent verification.",
            "Evidence is not tamper-proof.",
            "Document checks notice missing or changed text, not whether it is right or followed.",
            "Secret scanning is not comprehensive.",
        ],
        "human_approval": None,
    }
    text = redact(root, json.dumps(record, indent=2)) + "\n"
    (root / RECORD).write_text(text, encoding="utf-8")
    return record


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="validate the stored record")
    parser.add_argument("--state", choices=STATES, default=STATES[0],
                        help="use 'committed' only after the owner approved a commit")
    parser.add_argument("--gitleaks", metavar="PATH", help="pinned Gitleaks binary to run as well")
    args = parser.parse_args(argv)
    if args.check:
        problems = check_record(ROOT)
        for problem in problems:
            print(problem, file=sys.stderr)
        print("EVIDENCE CURRENT AND PASSING" if not problems else "EVIDENCE NOT USABLE")
        return 1 if problems else 0
    try:
        record = verify(ROOT, args.state, args.gitleaks)
    except UNUSABLE as exc:
        print(f"BLOCKED: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    for result in record["results"]:
        print(f"{result['status']:8} {result['requirement_id']}  {result['check']}  exit={result['exit_code']}")
        for problem in result["details"].get("problems", []):
            print(f"           - {problem}")
    print(f"VERDICT: {record['verdict']}  {record['summary']}")
    return 0 if record["verdict"] == "VERIFIED_PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
