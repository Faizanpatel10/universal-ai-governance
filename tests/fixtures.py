"""Stand-ins for the Phase 0 checks, so tests of the evidence record stay fast.

Everything here is fake and is used only on throwaway copies.
"""
import fault_inject
import verify_phase0 as vp


def result(status="PASS", exit_code=None, **details):
    return {"status": status, "command": "stub", "exit_code": exit_code, "details": details}


def unit_log(count):
    listed = "".join(f"test_{n} (stub) ... ok\n" for n in range(count))
    return f"{listed}\n{'-' * 70}\nRan {count} tests in 0.1s\n\nOK\n"


def fault_log(labels=None):
    labels = [fault[0] for fault in fault_inject.FAULTS] if labels is None else labels
    listed = "".join(f"detected  {label}\n" for label in labels)
    return f"{listed}DETECTED {len(labels)}/{len(labels)} injected faults\n"


def unit_tests(root):
    log = unit_log(vp.defined_tests(root))
    return dict(result(exit_code=0, counts=vp.judge_unit_tests(root, log, 0)[1]), log=log)


def fault_injection(root):
    log = fault_log()
    return dict(result(exit_code=0, **vp.judge_fault_injection(log, 0)[0]), log=log)


def stub_checks():
    """A passing stand-in for every check, consistent enough for check_record to accept."""
    checks = {name: lambda root, **options: result() for name in vp.CHECKS}
    for name in ("repository_identity", "publication_state"):
        checks[name] = lambda root, **options: result(exit_code=0)
    checks["registry_valid"] = lambda root: dict(result(exit_code=0), log="VALID: stub\n")
    checks["unit_tests"] = unit_tests
    checks["fault_injection"] = fault_injection
    return checks


ENFORCEMENT = {"approvers": ["owner"], "exceptions": [], "checks": {
    "static": {"mandatory": True}, "secrets": {"mandatory": True, "history": True}, "policy": {"mandatory": True}}}


def enforcement_report():
    """A hand-made report of enforce.py in which nothing was found."""
    import enforcement_results as er
    scan = {"scanned": 2, "exit_code": er.LEAKS, "control": True, "errors": [], "findings": []}
    return {"schema": er.SCHEMA, "scope": "project", "configuration": er.configuration_digest(), "network": "none", "checks": {
        "static": {"exit_code": 1, "control": list(er.STATIC_RULES), "expected_files": ["a.py"], "scanned": ["a.py"], "results": [], "errors": []},
        "secrets": {"scans": [{"scope": "files", **scan}, {"scope": "history", **scan}]},
        "policy": {"exit_code": 0, "error": "", "documents": [er.PROFILE], "told": {"static": "PASS", "secrets": "PASS"},
                   "report": [{"namespace": "main", "successes": 6}], "control": list(er.POLICY_RULES)}}}
