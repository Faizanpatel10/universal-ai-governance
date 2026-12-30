#!/usr/bin/env python3
"""Judge what Semgrep, Gitleaks and Conftest reported, from the report enforce.py writes.

  static    Semgrep, with the rules in 03-independent-enforcement/rules/
  secrets   Gitleaks, on the files and on the Git history
  policy    Conftest, with the policies in 03-independent-enforcement/policies/

A project switches enforcement on with an "enforcement" section in its uag-profile.json:

    "enforcement": {
      "approvers": ["owner"],
      "checks": {"static": {"mandatory": true},
                 "secrets": {"mandatory": true, "history": true},
                 "policy": {"mandatory": true}},
      "exceptions": []}

A check that does not apply says so with "mandatory": false and a reason; the policies reject that where
the project needs the check. A check the profile does not mention counts as mandatory. Results:

  PASS            the tool ran, covered what it had to cover, and found nothing
  FAIL            a finding, a violated policy, or evidence that contradicts itself
  BLOCKED         the tool is missing or failed, or did not cover everything, so nothing is known
  NOT_APPLICABLE  the profile gives a reason why the check does not apply; never counted as a pass

The whole is FAIL if one check is, else BLOCKED if one is, else PASS. "Nothing found" is accepted only
together with proof that the scan worked: every rule reported its planted control, every expected file
was scanned, every policy rule rejected its control.

An exception names one check, one rule and one file, and the exact place: for static the text of the
source line, for secrets a public hexadecimal digest and the text before it. It needs a reason, an
approver and a date, and must match something that was found.

A report of a run that was not isolated from the network, or that does not say so, is BLOCKED. So is the
policy check when a document was refused before Conftest could read it; see safe_documents.py.

Limits: this reads reports. It cannot tell a genuine report from a forged one. No finding is not proof
that the software has no vulnerability or that no secret leaked.
"""
import hashlib
import json
import re
from pathlib import Path

import safe_documents
from test_results import BLOCKED, FAIL, NOT_APPLICABLE, PASS, Unsupported

ROOT = Path(__file__).resolve().parent.parent
GROUP = "03-independent-enforcement"
POLICIES, RULES, CASES = f"{GROUP}/policies", f"{GROUP}/rules/security.yaml", f"{GROUP}/rules/cases.json"
POLICY_CONTROL = f"{GROUP}/rules/policy-control.json"
CONFIGURATION = (POLICIES, f"{GROUP}/rules", f"{GROUP}/integrations/upstreams.lock.json")
PROFILE = "uag-profile.json"
SCHEMA = "uag-enforcement-report/1"
CHECKS = ("static", "secrets", "policy")
TOOLS = {"static": "ENF-18", "secrets": "ENF-19", "policy": "ENF-17"}
POLICY_RULES = ("deny_invalid_profile", "deny_missing_control", "deny_missing_evidence", "deny_failed_check",
                "deny_contradiction", "deny_unauthorized_exception")
STATIC_RULES = tuple(f"{language}-{kind}" for language in ("python", "javascript", "csharp")
                     for kind in ("sql-string", "command", "deserialization", "tls-verification", "hardcoded-credential"))
LEAKS = 3  # the exit code Gitleaks is told to use for findings; its default, 1, also means an error
UNKNOWN = ("E_TOOL_UNAVAILABLE", "E_TOOL_FAILED", "E_SCAN_INCOMPLETE", "E_CHECK_BLOCKED", "E_INPUT_REFUSED", "E_NOT_ISOLATED")
DIGEST = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}|[0-9a-f]{128}")
PLACE = {"static": ("line",), "secrets": ("value", "context")}


# Profile

def load_profile(project):
    """(profile or None, problems). None without a problem: there is no profile."""
    path = Path(project) / PROFILE
    if not path.is_file():
        return None, []
    try:
        profile = safe_documents.parse(safe_documents.read_bounded(path.resolve()))
    except (OSError, ValueError) as exc:
        return None, [("E_PROFILE", f"{PROFILE} is refused: {exc}")]
    if not isinstance(profile, dict):
        return None, [("E_PROFILE", f"{PROFILE} is not a JSON object")]
    return profile, []


def load(project):
    """(enforcement section or None, problems). None without a problem: the project does not use enforcement."""
    profile, problems = load_profile(project)
    if profile is None or "enforcement" not in profile:
        return None, problems
    section = profile["enforcement"]
    checks = section.get("checks") if isinstance(section, dict) else None
    if not isinstance(checks, dict) or not all(isinstance(c, dict) for c in checks.values()):
        return None, [("E_PROFILE", "'enforcement' must have an object 'checks'")]
    problems = exception_problems(section)
    if not problems:
        try:
            safe_documents.check_types(profile, "profile")
        except safe_documents.Refused as exc:
            problems = [("E_PROFILE", f"{PROFILE} is refused: {exc}")]
    return section, problems


def exception_problems(section):
    """What makes an exception unusable. Whether it is approved is for the policies to judge."""
    entries = section.get("exceptions", [])
    if not isinstance(entries, list) or not all(isinstance(e, dict) for e in entries):
        return [("E_EXCEPTION", "'exceptions' must be a list of objects")]
    problems = []
    for number, entry in enumerate(entries):
        wanted = ("rule", "file", *PLACE.get(entry.get("check"), ()))
        if entry.get("check") not in PLACE:
            problems.append(("E_EXCEPTION", f"exception {number}: 'check' must be static or secrets"))
        elif not all(isinstance(entry.get(k), str) and entry[k].strip() for k in wanted):
            problems.append(("E_EXCEPTION", f"exception {number}: needs {', '.join(wanted)}"))
        elif entry["check"] == "secrets" and not DIGEST.fullmatch(entry["value"]):
            problems.append(("E_EXCEPTION", f"exception {number}: only a hexadecimal digest can be excepted"))
    return problems


def required(project):
    """Whether a completion claim in this project needs enforcement evidence. An unreadable profile counts as yes."""
    section, problems = load(project)
    return section is not None or bool(problems)


def mandatory(section, name):
    return name == "policy" or section["checks"].get(name, {}).get("mandatory") is not False


def configuration_digest(root=ROOT):
    """One digest of the policies, the rules and the pins that decide the result."""
    digest = hashlib.sha256()
    for name in CONFIGURATION:
        base = Path(root) / name
        for path in sorted(base.rglob("*")) if base.is_dir() else [base]:
            if path.is_file():
                digest.update(f"{path.relative_to(root).as_posix()}\0{hashlib.sha256(path.read_bytes()).hexdigest()}\n".encode())
    return digest.hexdigest()


# One judge per check: (problems, numbers)

def judge_static(entry, section):
    problems, code = [], entry["exit_code"]
    results, expected, scanned = entry["results"], set(entry["expected_files"]), set(entry["scanned"])
    problems += [("E_SCAN_INCOMPLETE", f"Semgrep: {text}") for text in entry["errors"]]
    if code not in (0, 1) and not entry["errors"]:
        problems.append(("E_TOOL_FAILED", f"Semgrep exited {code}"))
    silent = sorted(set(STATIC_RULES) - set(entry["control"]))
    if silent:
        problems.append(("E_TOOL_FAILED", f"these rules did not report their control: {', '.join(silent)}"))
    if not expected:
        problems.append(("E_ZERO_RESULT", "the check is mandatory, but there is no file it covers"))
    if expected - scanned:
        problems.append(("E_SCAN_INCOMPLETE", f"not scanned: {', '.join(sorted(expected - scanned)[:5])}"))
    if code == 0 and (results or entry["control"]):
        problems.append(("E_CONTRADICTION", "Semgrep exited 0 although it reported findings"))
    problems += [("E_FINDING", f"{r['file']}:{r['line']} {r['rule']}: {r['message']}") for r in results if r["exception"] is None]
    problems += used("static", section, results)
    return problems, {"files": len(expected), "findings": sum(r["exception"] is None for r in results),
                      "excepted": sum(r["exception"] is not None for r in results)}


def used(check, section, found):
    """Each exception must match something that was found, and a finding only its own exception."""
    entries, problems = section.get("exceptions", []), []
    for number, entry in enumerate(entries):
        if entry["check"] == check and not any(f["exception"] == number for f in found):
            problems.append(("E_EXCEPTION", f"exception {number} ({entry['rule']} in {entry['file']}) matches nothing"))
    for f in found:
        number = f["exception"]
        if number is not None and not (0 <= number < len(entries) and entries[number]["check"] == check
                                       and (entries[number]["rule"], entries[number]["file"]) == (f["rule"], f["file"])):
            problems.append(("E_CONTRADICTION", f"{f['file']}:{f['line']} is excepted by an entry the profile does not have"))
    return problems


def judge_secrets(entry, section):
    problems, scans = [], {scan["scope"]: scan for scan in entry["scans"]}
    history = section["checks"].get("secrets", {}).get("history") is True
    for scope in ("files", "history") if history else ("files",):
        scan = scans.get(scope)
        if scan is None:
            problems.append(("E_SCAN_INCOMPLETE", f"the {scope} were not scanned" if scope == "files" else "the history was not scanned"))
            continue
        problems += [("E_SCAN_INCOMPLETE", f"Gitleaks ({scope}): {text}") for text in scan["errors"]]
        if scan["exit_code"] not in (0, LEAKS):
            problems.append(("E_TOOL_FAILED", f"Gitleaks ({scope}) exited {scan['exit_code']}"))
        elif not scan["control"]:
            problems.append(("E_TOOL_FAILED", f"Gitleaks ({scope}) did not report its control"))
        elif scan["exit_code"] == 0:
            problems.append(("E_CONTRADICTION", f"Gitleaks ({scope}) exited 0 although it reported findings"))
        if scan["scanned"] <= 0 and not scan["errors"]:  # after an error the count says how far it got, which varies
            problems.append(("E_ZERO_RESULT", f"Gitleaks ({scope}): nothing was scanned"))
    found = [f for scan in entry["scans"] for f in scan["findings"]]
    problems += [("E_SECRET", f"{f['file']}:{f['line']} {f['rule']}{' in commit ' + f['commit'][:12] if f['commit'] else ''}")
                 for f in found if f["exception"] is None]
    problems += used("secrets", section, found)
    return problems, {"files": scans.get("files", {}).get("scanned", 0), "commits": scans.get("history", {}).get("scanned", 0),
                      "findings": sum(f["exception"] is None for f in found), "excepted": sum(f["exception"] is not None for f in found)}


def judge_policy(entry, section):
    code, report = entry["exit_code"], entry["report"]
    if code not in (0, 1) or not isinstance(report, list):
        return [("E_TOOL_FAILED", f"Conftest exited {code}: {entry['error'] or 'no JSON result'}")], {}
    if len(report) != 1 or report[0].get("namespace") != "main" or PROFILE not in entry["documents"]:
        return [("E_ZERO_RESULT", "Conftest did not evaluate the policies on the project's profile")], {}
    failures = report[0].get("failures") or []
    problems = [("E_CHECK_BLOCKED", f["msg"]) if f["metadata"].get("code") == "E_BLOCKED_CHECK"
                else ("E_POLICY", f"{f['metadata'].get('code')}: {f['msg']}") for f in failures]
    silent = sorted(set(POLICY_RULES) - set(entry["control"]))
    if silent:
        problems.append(("E_TOOL_FAILED", f"these policy rules did not reject their control: {', '.join(silent)}"))
    if (code == 1) != bool(failures):
        problems.append(("E_CONTRADICTION", f"Conftest exited {code} with {len(failures)} violations"))
    if report[0].get("exceptions") or report[0].get("warnings"):
        problems.append(("E_CONTRADICTION", "Conftest reports exceptions or warnings, which these policies do not use"))
    return problems, {"documents": len(entry["documents"]), "violations": len(failures)}


JUDGES = {"static": judge_static, "secrets": judge_secrets, "policy": judge_policy}


def status_of(problems):
    codes = {code for code, _ in problems}
    return FAIL if codes - set(UNKNOWN) else BLOCKED if codes else PASS


def judge_check(name, entry, section):
    """(status, problems, numbers) of one check. An entry in an unexpected form is never a pass."""
    applies = mandatory(section, name)
    if not isinstance(entry, dict):
        return FAIL, [("E_CHECK_MISSING", f"there is no result of '{name}'")], {}
    if not applies:
        if set(entry) != {"not_applicable"}:
            return FAIL, [("E_CONTRADICTION", f"'{name}' does not apply, but the report holds a result")], {}
        return NOT_APPLICABLE, [], {}
    if "not_applicable" in entry:
        return FAIL, [("E_CONTRADICTION", f"'{name}' is mandatory, but the report says it does not apply")], {}
    if "refused" in entry:
        return BLOCKED, [("E_INPUT_REFUSED", f"{name}: {entry['refused']}")], {}
    if "blocked" in entry:
        return BLOCKED, [("E_TOOL_UNAVAILABLE", f"{name}: {entry['blocked']}")], {}
    try:
        problems, numbers = JUDGES[name](entry, section)
    except (KeyError, TypeError, AttributeError, IndexError, ValueError) as exc:
        return BLOCKED, [("E_TOOL_FAILED", f"the result of '{name}' is incomplete ({type(exc).__name__}: {exc})")], {}
    return status_of(problems), problems, numbers


def judge(report, section):
    """(verdict, [(code, detail)], counts) of a report under a project's enforcement section."""
    if not isinstance(report, dict) or report.get("schema") != SCHEMA or not isinstance(report.get("checks"), dict):
        raise Unsupported("not a UAG enforcement report")
    statuses, problems, counts = {}, [], {}
    for name in CHECKS:
        statuses[name], found, numbers = judge_check(name, report["checks"].get(name), section)
        problems += found
        counts.update({name: statuses[name], **{f"{name}_{k}": v for k, v in numbers.items()}})
    told = (report["checks"].get("policy") or {}).get("told")
    seen = {name: status for name, status in statuses.items() if name != "policy"}
    if statuses["policy"] in (PASS, FAIL) and told != seen:
        problems.append(("E_CONTRADICTION", f"the policies were told {told}, but the results are {seen}"))
    if report.get("network") != "none":
        problems.append(("E_NOT_ISOLATED", "the report does not say that the tools ran without network access"))
    for name, codes in (report.get("claims") or {}).items():
        if codes:
            problems.append(("E_CLAIM", f"{name} is not supported: {', '.join(codes)}"))
    values = {*statuses.values(), *([status_of(problems)] if problems else [])}
    return next(s for s in (FAIL, BLOCKED, PASS) if s in values), problems, counts


def judge_evidence(report, section, root=ROOT):
    """As judge, for a report that is to support a completion claim."""
    verdict, problems, counts = judge(report, section)
    if report.get("scope") != "project":
        problems.append(("E_NO_EVIDENCE", "a run on staged files is no evidence for the project as a whole"))
    if report.get("configuration") != configuration_digest(root):
        problems.append(("E_STALE", "the policies, rules or pins changed after the run"))
    return verdict, problems, counts
