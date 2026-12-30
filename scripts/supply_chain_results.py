#!/usr/bin/env python3
"""Judge what Trivy found, from the report supply_chain.py writes.

A project switches the check on with a "supply_chain" section in its uag-profile.json:

    "supply_chain": {
      "approvers": ["owner"],
      "fail_on": ["HIGH", "CRITICAL"],      severities that fail; CRITICAL and HIGH must be among them
      "database_max_age_hours": 72,         at most 168
      "images": ["postgres@sha256:..."],    by digest, or "file:PATH" for a saved image in the project
      "exceptions": [],
      "unassessed": []}

Results, each with a code of its own:

  PASS     every target was assessed with a recent database, and nothing at a failing severity was found
  FAIL     E_VULNERABILITY, E_MISCONFIGURATION: a finding the policy does not allow
           E_EXCEPTION, E_PROFILE, E_CONTRADICTION, E_ZERO_RESULT: the policy or the report is unusable
  BLOCKED  E_DATABASE_MISSING, E_DATABASE_ALTERED, E_DATABASE_OUTDATED: findings would mean nothing
           E_TOOL_UNAVAILABLE, E_SCAN_FAILED: Trivy is missing or did not finish, or missed its control
           E_UNASSESSED: a target Trivy could not read or does not support

"Nothing found" is accepted only from a scan that also reported every planted control. A target that was
not assessed is never clean; it blocks unless the profile lists it under "unassessed" with a reason,
an approver and a date, and it is then counted as unassessed.

An exception names one finding (id), one target, one package and its installed version, or "-" for both in a
configuration finding, with reason, approved_by, approved_on and expires. It covers nothing else, must match
something, and ends on its expiry date. It may name "controls", separated by commas: conditions that the run
itself has to confirm. If one is not confirmed, the exception does not count and the finding fails. Findings below the failing severities are counted and listed, not hidden.

Limits: this reads a report and cannot tell a genuine one from a forged one. Trivy knows published
advisories only: no finding is no proof that a dependency is safe. Whether vulnerable code is reachable
is not assessed.
"""
import re
from collections import Counter
from datetime import date, datetime, timedelta, timezone

import enforcement_results
import safe_documents
from test_results import BLOCKED, FAIL, PASS, Unsupported
from trivy_database import MAX_AGE_HOURS

PROFILE = enforcement_results.PROFILE
SCHEMA = "uag-supply-chain-report/1"
SEVERITIES = ("UNKNOWN", "LOW", "MEDIUM", "HIGH", "CRITICAL")
MINIMUM = {"HIGH", "CRITICAL"}
LONGEST_AGE = 168
FOUND = 7  # the exit code Trivy is told to use for findings; its own errors are 1
KNOWN = {"approvers", "fail_on", "database_max_age_hours", "images", "exceptions", "unassessed"}
EXCEPTION = ("id", "target", "package", "version", "reason", "approved_by", "approved_on", "expires")
ACCEPTED = ("target", "reason", "approved_by", "approved_on")
CONFIRMABLE = {"semgrep-scan-only", "no-network"}  # what supply_chain.py can confirm in a run, for the "controls" of an exception
IMAGE = re.compile(r"[a-z0-9][a-z0-9._/:-]*@sha256:[0-9a-f]{64}")
# what each planted control must report: {control: finding}
CONTROLS = {"pip": "CVE-2019-11324", "npm": "CVE-2020-8203", "npm-dev": "CVE-2020-8203", "nuget": "CVE-2024-21907", "dockerfile": "DS-0002"}
DATABASE = {"MISSING": "E_DATABASE_MISSING", "ALTERED": "E_DATABASE_ALTERED", "OUTDATED": "E_DATABASE_OUTDATED"}
UNKNOWN = ("E_TOOL_UNAVAILABLE", "E_SCAN_FAILED", "E_UNASSESSED", *DATABASE.values())


def load(project):
    """(section or None, problems), as enforcement_results.load."""
    profile, problems = enforcement_results.load_profile(project)
    if profile is None or "supply_chain" not in profile:
        return None, problems
    section = profile["supply_chain"]
    if not isinstance(section, dict):
        return None, [("E_PROFILE", "'supply_chain' must be an object")]
    try:
        safe_documents.check_types(profile, "profile")
    except safe_documents.Refused as exc:
        return section, [("E_PROFILE", f"{PROFILE} is refused: {exc}")]
    return section, profile_problems(section)


def is_date(text):
    try:
        return date.fromisoformat(text)
    except (TypeError, ValueError):
        return None


def profile_problems(section, today=None):
    today, problems = today or date.today(), []
    if set(section) - KNOWN:
        problems.append(("E_PROFILE", f"'supply_chain' may have only {', '.join(sorted(KNOWN))}"))
    failing = set(section.get("fail_on", MINIMUM))
    if not MINIMUM <= failing <= set(SEVERITIES):
        problems.append(("E_PROFILE", f"'fail_on' must hold HIGH and CRITICAL, and only {', '.join(SEVERITIES)}"))
    if not 1 <= section.get("database_max_age_hours", 1) <= LONGEST_AGE:
        problems.append(("E_PROFILE", f"'database_max_age_hours' must be from 1 to {LONGEST_AGE}"))
    for image in section.get("images", []):
        path = image.removeprefix("file:")
        if not IMAGE.fullmatch(image) if path == image else path.startswith("/") or ".." in path.split("/"):
            problems.append(("E_PROFILE", f"image {image!r} is neither named by its digest nor a file in the project"))
    for name, wanted in (("exceptions", EXCEPTION), ("unassessed", ACCEPTED)):
        for number, entry in enumerate(section.get(name, [])):
            missing = [k for k in wanted if not entry.get(k, "").strip()]
            if missing:
                problems.append(("E_EXCEPTION", f"{name} {number}: needs {', '.join(missing)}"))
            elif entry["approved_by"] not in section.get("approvers", []) or not is_date(entry["approved_on"]):
                problems.append(("E_EXCEPTION", f"{name} {number}: is not approved by a listed approver, with a date"))
            elif any(c in entry["target"] + entry.get("id", "") for c in "*?"):
                problems.append(("E_EXCEPTION", f"{name} {number}: names more than one exact place"))
            elif name == "exceptions" and controls(entry) - CONFIRMABLE:
                problems.append(("E_EXCEPTION", f"exceptions {number}: no run can confirm {', '.join(sorted(controls(entry) - CONFIRMABLE))}"))
            elif name == "exceptions" and (is_date(entry["expires"]) or date.min) <= today:
                problems.append(("E_EXCEPTION", f"exceptions {number}: {entry['id']} expired on {entry['expires']}"))
    return problems


def required(project):
    """Whether a completion claim in this project needs this evidence. An unreadable section counts as yes."""
    section, problems = load(project)
    return section is not None or bool(problems)


def controls(entry):
    """The conditions an exception depends on."""
    return {c.strip() for c in entry["controls"].split(",")} if "controls" in entry else set()


def unconfirmed(report, entry):
    """{control: why the run did not confirm it}. A report that does not mention a control did not confirm it."""
    said = {c: report.get("controls", {}).get(c, "the run did not check it") for c in sorted(controls(entry))}
    return {c: why for c, why in said.items() if why != "confirmed"}


def matching(exceptions, finding):
    wanted = (finding["id"], finding["target"], finding["package"], finding.get("installed", "-"))
    return next((n for n, e in exceptions if (e["id"], e["target"], e["package"], e["version"]) == wanted), None)


def judge(report, section):
    """(verdict, [(code, detail)], counts) of a report under a project's supply_chain section."""
    if not isinstance(report, dict) or report.get("schema") != SCHEMA:
        raise Unsupported("not a UAG supply chain report")
    problems = list(profile_problems(section))
    state = report.get("database", {}).get("state")
    if state != "OK":
        problems.append((DATABASE.get(state, "E_DATABASE_MISSING"), report.get("database", {}).get("detail", "the report names no database")))
        return finish(problems, {"assessed": 0})
    try:
        return finish(*judge_scans(report, section, problems))
    except (KeyError, TypeError, AttributeError, ValueError) as exc:
        return finish([*problems, ("E_SCAN_FAILED", f"the report is incomplete ({type(exc).__name__}: {exc})")], {"assessed": 0})


def judge_evidence(report, section, now=None):
    """As judge, for a report that is to support a completion claim: the database must still be recent."""
    verdict, problems, counts = judge(report, section)
    try:
        age = (now or datetime.now(timezone.utc)) - datetime.fromisoformat(report["database"]["built_at"])
        if age > timedelta(hours=section.get("database_max_age_hours", MAX_AGE_HOURS)):
            problems.append(("E_STALE", "the vulnerability database of this run is too old by now"))
    except (KeyError, TypeError, ValueError):
        problems.append(("E_NO_EVIDENCE", "the report does not say how old its database was"))
    return verdict, problems, counts


def finish(problems, counts):
    codes = {code for code, _ in problems}
    return FAIL if codes - set(UNKNOWN) else BLOCKED if codes else PASS, problems, counts


def judge_scans(report, section, problems):
    failing, accepted = set(section.get("fail_on", MINIMUM)), {e["target"] for e in section.get("unassessed", [])}
    seen, findings, unassessed, assessed = set(), [], [], 0
    scopes = [scan["scope"] for scan in report["scans"]]
    for wanted in ("project", *section.get("images", [])):
        if scopes.count(wanted) != 1:
            problems.append(("E_SCAN_FAILED", f"{wanted} was not scanned once but {scopes.count(wanted)} times"))
    for scan in report["scans"]:
        if "failed" in scan:
            problems.append(("E_SCAN_FAILED", f"{scan['scope']}: {scan['failed']}"))
            continue
        silent = sorted(set(CONTROLS) - set(scan["control"])) if scan["scope"] == "project" else []
        if silent:
            problems.append(("E_SCAN_FAILED", f"these planted findings were not reported: {', '.join(silent)}"))
        if scan["exit_code"] not in (0, FOUND):
            problems.append(("E_SCAN_FAILED", f"{scan['scope']}: Trivy exited {scan['exit_code']}"))
        elif (scan["exit_code"] == FOUND) != bool(scan["findings"] or scan["control"]):
            problems.append(("E_CONTRADICTION", f"{scan['scope']}: Trivy exited {scan['exit_code']} with {len(scan['findings'])} findings"))
        assessed += len(scan["assessed"])
        unassessed += scan["unassessed"]
        findings += scan["findings"]
    for entry in unassessed:
        if entry["target"] not in accepted:
            problems.append(("E_UNASSESSED", f"{entry['target']}: {entry['reason']}"))
    for target in sorted(accepted - {e["target"] for e in unassessed}):
        problems.append(("E_EXCEPTION", f"{target} is listed as unassessed, but it was assessed or is not there"))
    counts, exceptions = Counter(), list(enumerate(section.get("exceptions", [])))
    for number, entry in exceptions:
        for control, why in unconfirmed(report, entry).items():
            problems.append(("E_EXCEPTION", f"exceptions {number}: {entry['id']} does not count without {control}: {why}"))
    exceptions = [(n, e) for n, e in exceptions if not unconfirmed(report, e)]
    for finding in findings:
        if finding["severity"] not in SEVERITIES or finding["kind"] not in ("vulnerability", "misconfiguration"):
            raise ValueError(f"unknown severity or kind of {finding['id']}")
        number = matching(exceptions, finding)
        counts["excepted" if number is not None else finding["severity"].lower()] += 1
        seen.add(number)
        if number is None and finding["severity"] in failing:
            fixed = f", fixed in {finding['fixed']}" if finding.get("fixed") else ""
            problems.append((f"E_{finding['kind'].upper()}", f"{finding['target']}: {finding['id']} {finding['severity']} {finding['package']}{fixed}"))
    for number, entry in exceptions:
        if number not in seen:
            problems.append(("E_EXCEPTION", f"exceptions {number}: {entry['id']} in {entry['target']} matches nothing"))
    if not assessed and not unassessed and not problems:
        problems.append(("E_ZERO_RESULT", "the project has nothing this check can assess; remove the section if that is right"))
    return problems, {"assessed": assessed, "unassessed": len(unassessed), **{s.lower(): counts[s.lower()] for s in reversed(SEVERITIES)},
                      "excepted": counts["excepted"]}
