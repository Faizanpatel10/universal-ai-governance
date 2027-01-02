#!/usr/bin/env python3
"""Disable one check at a time and confirm that the tests notice.

Each fault is applied to a throwaway copy of the repository. Nothing in the real
tree is modified. A fault counts as detected only if the mutated file still
compiles, the tests run, an assertion fails and nothing crashes. A crash would
show that the code broke, not that a test checks the behaviour.

    fault_inject.py                  every fault
    fault_inject.py --since COMMIT   only the faults whose file or test module differs from COMMIT

Exit codes: 0 all detected, 1 a fault went unnoticed, 2 no conclusion possible.

Limits: --since does not see that a module which a test merely imports has changed. Covers only the faults listed here. This is not mutation testing with
a mutation tool.
"""
if __name__ == "__main__":  # before any other import, so that no file of a project is loaded: see secure_start.py
    import os
    import sys
    sys.dont_write_bytecode = True  # a cache file would make a checkout unclean
    sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
    import secure_start
    secure_start.isolate()

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
V = ("scripts/validate_inventory.py", "test_inventory_validator")
H = ("scripts/verify_phase0.py", "test_verify_phase0")
# The largest test module, split by what a fault can affect so that the run stays short.
_BOTH = ("ReviewRegressionTests", "SurvivingMutantTests")
C = ("scripts/verify_phase0.py", " ".join(f"test_phase0_checks.{name}" for name in (
    "FileCheckTests", "UpstreamSnapshotTests", "GitStateTests", "PublicationStateTests", "ConsistencyTests",
    "SecretScopeTests", "UnitTestCheckTests", "ExitCodeTests", *_BOTH)))
E = ("scripts/verify_phase0.py", " ".join(f"test_phase0_checks.{name}" for name in (
    "RecordRoundTripTests", "EvidenceIntegrityTests", "CommitLifecycleTests", *_BOTH)))
F = ("scripts/fault_inject.py", "test_fault_inject")
G = ("scripts/check_completion.py", "test_completion_gate")
A = ("scripts/agent_instructions.py", "test_agent_instructions")
U = ("scripts/upstreams.py", "test_upstreams")
K = ("scripts/context7_lookup.py", "test_context7_lookup")
W = ("scripts/verify_phase1a.py", "test_verify_phase1a")
P = ("scripts/workflow_profile.py", "test_workflow_profile")
T = ("scripts/spec_trace.py", "test_spec_trace")
B = ("scripts/verify_phase1b.py", "test_verify_phase1b")
R = ("scripts/test_results.py", "test_result_formats")
I = ("scripts/test_integrity.py", "test_integrity_tools")
D = ("scripts/verify_phase2a.py", "test_verify_phase2a")
L = ("scripts/live_results.py", "test_live_results")
Y = ("scripts/live_validation.py", "test_live_validation")
S = ("scripts/serve_and_run.py", "test_live_validation.SupervisorTests")
M = ("scripts/verify_phase2b.py", "test_verify_phase2b")
N = ("scripts/enforcement_results.py", "test_enforcement_results")
O = ("scripts/enforce.py", "test_enforce")
J = ("scripts/local_hook.py", "test_local_hook")
Q = ("scripts/verify_phase3a.py", "test_verify_phase3a")
QB = ("scripts/verify_phase3b.py", "test_verify_phase3b")
Z = ("scripts/check_completion.py", "test_completion_gate.EnforcementTests")
X = ("scripts/safe_documents.py", "test_safe_documents")
SR = ("scripts/supply_chain_results.py", "test_supply_chain")
VR = ("scripts/verify_remediation.py", "test_verify_remediation")
SC = ("scripts/supply_chain.py", "test_supply_chain")
TD = ("scripts/trivy_database.py", "test_supply_chain.DatabaseTests")
AR = ("scripts/ai_evaluation_results.py", "test_ai_evaluation")
AE = ("scripts/ai_evaluation.py", "test_ai_evaluation")
CR = ("scripts/ci_results.py", "test_ci.GateTests")
CC = ("scripts/ci.py", "test_ci.ChangeTests")
CB = ("scripts/ci.py", "test_ci.SandboxTests")
CV = ("scripts/ci.py", "test_ci.VerdictTests")
GW = (".github/workflows/uag-checks.yml", "test_gate_reviews")
GC = ("scripts/ci.py", "test_gate_reviews")
LC = ("scripts/local_ci.py", "test_ci.LocalJudgeTests")
RC = ("scripts/runner_check.py", "test_ci.LocalJudgeTests")
IN = ("scripts/installer.py", "test_uag")
UC = ("scripts/uag.py", "test_uag")
UA = ("scripts/agent_instructions.py", "test_uag")
ID = ("scripts/installer.py", "test_uag.DetectTests")
UD = ("scripts/uag.py", "test_uag.DetectTests")
US = ("scripts/uag.py", "test_uag.StatusTests")  # what "status" says about the upstreams
UR = ("scripts/uag.py", "test_uag.VerifyTests")  # the result of "verify", as text and as JSON
UL = ("scripts/project_launcher.py", "test_uag.LauncherTests")
V4 = ("scripts/verify_phase4.py", "test_verify_phase4")
FI = ("scripts/fault_inject.py", "test_verify_phase4.RepositoryTests")
SF = ("scripts/safe_files.py", "test_safe_files")
AU = "test_audit_regressions."  # the findings of the Phase 5 audit; a class for each
RR = "test_retest_regressions."  # what the retest of their remediation still reproduced
LR = "test_local_runtime."  # the container and browser checks, which only run locally
IR = ("scripts/isolated_runner.py", "test_integrity_tools.IsolatedRunnerTests")
# Integrations added beside the 21, by what the tests look at
XD, XP, XC, XU, XL, XB = (("scripts/integration_registry.py", f"test_integration_registry.{name}Tests") for name in ("Definition", "Pin", "Claim", "Cache", "Command", "BuiltIn"))
XI = ("scripts/ci.py", "test_integration_registry.ContinuousIntegrationTests")

# (description, target, exact original text, replacement)
SS, ST = "scripts/secure_start.py", "test_secure_start."
WS = (GW[0], ST + "WorkflowStartTests")  # how a workflow starts the programs of a trusted revision
START = ('import os, runpy, sys; program = os.path.realpath(sys.argv[1]); sys.argv = [program, *sys.argv[2:]]; '
         'sys.path.insert(0, os.path.dirname(program)); runpy.run_path(program, run_name="__main__")')
NO_CACHE = ST + "StartTests.test_a_start_leaves_no_cache_in_the_checkout"
FAULTS = [
    ("total count not checked", V, "if len(entries) != EXPECTED_TOTAL:", "if False:"),
    ("category counts not checked", V, "if categories[category] != expected:", "if False:"),
    ("duplicate ids accepted", V, 'add("E_DUP_ID",', "str("),
    ("duplicate urls accepted", V, 'add("E_DUP_URL",', "str("),
    ("missing repository accepted", V, 'add("E_MISSING",', "str("),
    ("unapproved repository accepted", V, 'add("E_UNEXPECTED",', "str("),
    ("wrong category accepted", V, 'if entry["category"] != required_category:', "if False:"),
    ("invalid status accepted", V, "if entry[field] not in allowed:", "if False:"),
    ("license mismatch accepted", V, 'add("E_LICENSE", f"{label}: UNKNOWN', 'str(f"{label}: UNKNOWN'),
    ("success claim without evidence", V, 'if claims_success and "PASS" not in statuses:', "if False:"),
    ("evidence for another subject", V, 'if record.get("subject") != subject:', "if False:"),
    ("PASS with nonzero exit", V, 'if record["status"] == "PASS" and record["exit_code"] != 0:', "if False:"),
    ("evidence outside repository", V, "if not target.is_relative_to(Path(root).resolve()):", "if False:"),
    ("duplicate JSON keys accepted", V, "    if repeated:\n", "    if False:\n"),
    ("NOT_RUN counted as success", H, 'if all(status == "PASS" for status in statuses):',
     'if all(status != "FAIL" for status in statuses):'),
    ("skipped tests counted as pass", H, 'if counts["skipped"] or counts["expected_failures"]:', "if False:"),
    ("secret scan matches nothing", H, "if re.search(pattern, line):", "if False:"),
    ("digest ignores file content", H,
     'content = hashlib.sha256(target.read_bytes()).hexdigest() if target.is_file() else "DELETED"',
     'content = "same"'),
    ("stale record accepted", H, 'if record.get("tree_digest") != tree_digest(root):', "if False:"),
    ("unknown check defaults to PASS", H, 'result = {"status": "NOT_RUN",', 'result = {"status": "PASS",'),
    ("changed license accepted", C, "if digest == BASELINE_LICENSE_SHA256 and diff == 0 else", "if True else"),
    ("deleted file accepted", C, 'if c.startswith(("D", "R", "T"))]', 'if False]'),
    ("type change accepted", C, '("D", "R", "T")', '("D", "R")'),
    ("whitespace errors accepted", C, "problems = [line for report in reports", "problems = [line for report in []"),
    ("group README drift accepted", C, "if listed != expected:", "if False:"),
    ("local commit accepted", C, "    if extra:\n", "    if False:\n"),
    ("remote change accepted", C, 'if refs != {"HEAD": BASELINE_COMMIT, "refs/heads/main": BASELINE_COMMIT}:', "if False:"),
    ("archived upstream accepted", C, 'if seen["archived"]:', "if False:"),
    ("partial fault detection accepted", ("scripts/verify_phase0.py", "test_fault_inject"), "summary != [(total, total)]", "False"),
    ("unlisted fault result accepted", ("scripts/verify_phase0.py", "test_fault_inject"), "or detected != expected:", "or False:"),
    ("record omits artifact hashes", E, '        "artifacts": artifacts,\n', '        "artifacts": {},\n'),
    ("changes during the run ignored", E, "if digest_after != digest_before:", "if False:"),
    ("leaking log accepted", E, "        if leaks:  #", "        if False:  #"),
    ("ids not bound to repositories", V, 'if label != REQUIRED_IDS[entry["url"]]:', "if False:"),
    ("unmarked unknowns accepted", V, 'add("E_UNKNOWNS", f"{label}: \'not_yet', 'str(f"{label}: \'not_yet'),
    ("partly unmarked unknowns accepted", V, 'add("E_UNKNOWNS", f"{label}: INVENTORIED', 'str(f"{label}: INVENTORIED'),
    ("non-PASS evidence beside PASS", V, 'if claims_success and statuses - {"PASS"}:', "if False:"),
    ("placeholder commit accepted", V, 'if not COMMIT_ID.fullmatch(record["commit"]):', "if False:"),
    ("placeholder timestamp accepted", V, 'if not _is_timestamp(record["timestamp"]):', "if False:"),
    ("swapped criteria accepted", C, 'if [(c["id"], c["check"]) for c in criteria] != list(REQUIRED_CRITERIA.items()):', "if False:"),
    ("staged content not scanned", C, 'problems += [f"{name} (staged):', 'unused = [f"{name} (staged):'),
    ("links accepted by scan", C, 'problems.append(f"{name}: links are not allowed")', "pass"),
    ("unrelated commit accepted", E, "if not is_ancestor(root, recorded, head):", "if False:"),
    ("other content at HEAD accepted", E, 'if commit_digest(root, head) != record.get("tree_digest"):', "if False:"),
    ("uncommitted evidence accepted", E,
     'if git(root, "status", "--porcelain", "--untracked-files=all", "--", EVIDENCE):', "if False:"),
    ("unlisted evidence accepted", E, "sorted(present - set(artifacts) - {RECORD})", "sorted(set())"),
    ("extra remote accepted", C, 'if remotes != ["origin"]:', "if False:"),
    ("other push URL accepted", C, 'if {url.removesuffix(".git") for url in urls} != {REMOTE_URL}:', "if False:"),
    ("earlier record kept", E, "(root / RECORD).unlink(missing_ok=True)", "None"),
    ("unreviewed license accepted", C, 'if REVIEWED_LICENSES.get(label) != (', 'if False and ('),
    ("lineage not required", C, 'if not (lineage.get("predecessor_archived") and', 'if False and ('),
    ("unit test result ignored", C, 'return {"status": status, "command": "python3 -m unittest',
     'return {"status": "PASS", "command": "python3 -m unittest'),
    ("verdict exit code ignored", C, 'return 0 if record["verdict"] == "VERIFIED_PASS" else 1', "return 0"),
    ("check exit code ignored", C, "return 1 if problems else 0", "return 0"),
    ("snapshot hash not recorded", E, "artifacts[SNAPSHOT] = sha256_file(root / SNAPSHOT)", "pass"),
    ("canary self-check removed", C, 'if name not in {hit for hit, _ in scan_text(value)}]', "if False]"),
    ("unnoticed fault counts as detected", F, "== 0:\n        return False", "== 0:\n        return True"),
    ("crash counts as detected", F, 'if "errors=" in failed[1]:\n', "if False:\n"),
    ("absolute evidence path accepted", V, "if Path(ref).is_absolute():", "if False:"),
    ("record fields not required", V, 'for field in ("command", "commit", "timestamp"):',
     'for field in ("commit", "timestamp"):'),
    ("schema version ignored", V, 'if data.get("schema_version") != 1:', "if False:"),
    ("non-object record accepted", V, 'return None, f"{ref}: evidence record must be a JSON object"',
     'return {"status": "PASS"}, None'),
    ("secret written into record", E, "        if found:\n", "        if False:\n"),
    ("missing results accepted", E, "if covered != sorted(REQUIRED_CRITERIA.items()):", "if False:"),
    ("license mode change accepted", C, "BASELINE_LICENSE_SHA256 and diff == 0 else", "BASELINE_LICENSE_SHA256 else"),
    ("unrelated history accepted", C, "if ancestor != 0:", "if False:"),
    ("file dropped from coverage", C, 'return sorted(set(filter(None, listed.split("\\0"))))',
     'return sorted(set(filter(None, listed.split("\\0"))) - {"governance/RULES.md"})'),
    # Closure audit, finding 1: evidence that is missing or contradicts itself
    ("missing artifact accepted", E, "sorted(REQUIRED_ARTIFACTS - set(artifacts))", "sorted(set())"),
    ("contradictory exit code accepted", E,
     "if name in MOMENTARY_CHECKS and (type(code) is not int or code != 0):", "if False:"),
    ("unsupported test counts accepted", E,
     'if status != "PASS" or counts != result["details"].get("counts"):', "if False:"),
    ("unsupported fault result accepted", E, 'if found or details != result["details"]:', "if False:"),
    ("recorded pass not repeated", E, "elif name not in MOMENTARY_CHECKS:", "elif False:"),
    ("unlisted tests accepted", C, 'if listed != counts["ran"]:', "if False:"),
    ("undiscovered tests accepted", C, 'if counts["defined"] != counts["ran"]:', "if False:"),
    ("edited summary accepted", E, 'if record.get("summary") != dict(Counter(r["status"] for r in results)):',
     "if False:"),
    # Finding 2: statuses that claim more than the evidence
    ("status step without evidence", V, "        if unsupported:\n", "        if False:\n"),
    ("finding not required", V, "if (field in unknown) == _is_text(findings.get(field)):", "if False:"),
    ("unassessed above INVENTORIED", V, "if integration in STAGES[1:] and unknown:", "if False:"),
    ("inventoried but verified", V,
     'if verification == "PASS" and integration not in ("INTEGRATED", "VERIFIED"):', "if False:"),
    ("blocked without a reason", V, 'elif not _is_text(entry.get("status_reason")):', "elif False:"),
    ("all-zero commit accepted", V, 'r"(?!0+$)', 'r"'),
    ("evidence for no status accepted", V, 'if record.get("supports") not in STAGES[1:]:', "if False:"),
    ("integration claimed in Phase 0", C, 'if claim != ["INVENTORIED", "NOT_RUN", [], None]:', "if False:"),
    ("overstated README status accepted", C, "        if overstated:\n", "        if False:\n"),
    # Finding 3: the state after a commit
    ("HEAD content ignored after commit", C,
     'if not extra or commit_digest(root, "HEAD") != tree_digest(root):', "if False:"),
    ("stray branch accepted after commit", C,
     'problems.append(f"{ref} holds commits outside the expected branches")', "pass"),
    ("unknown remote commit accepted", C, "elif not is_ancestor(root, BASELINE_COMMIT, commit):", "elif False:"),
    # Finding 5: secrets
    ("committed content not scanned", C, 'problems += [f"{name} (commit', 'unused = [f"{name} (commit'),
    ("unpinned gitleaks executed", C, "if sha256_file(binary) != GITLEAKS_SHA256:", "if False:"),
    # Finding 6: documents
    ("unregistered repository accepted", C,
     'problems.append(f"{name}: links to {link}, which is not in the registry")', "pass"),
    ("extra notice accepted", C, "for row in listed - expected]", "for row in []]"),
    ("reworded text accepted", C, "return [] if found == digest else", "return [] if True else"),
    ("empty section accepted", C, "in doc_sections(text) if body]", "in doc_sections(text)]"),
    # Phase 1A: completion-claim gate
    ("stale evidence accepted by the gate", G, 'if record.get("project_digest") != current:', "if False:"),
    ("failed command accepted by the gate", G, 'if record.get("exit_code") != 0:', "if False:"),
    ("altered log accepted by the gate", G, 'if sha256(log_text.encode("utf-8")) != record.get("log_sha256"):', "if False:"),
    ("required test left unrun", G, "    if missing:\n", "    if False:\n"),
    ("skipped test accepted by the gate", G,
     '    if unexplained or parsed["counts"]["skipped"] != len(skipped) or parsed["counts"]["expected_failures"]:', "    if False:"),
    ("red run not required", G, '    if spec.get("red_green"):\n', "    if False:\n"),
    ("evidence for another requirement accepted", G, 'if record.get("requirement") != requirement:', "if False:"),
    ("recorded counts not compared with the log", G, "if recorded != counts:", "if False:"),
    # Phase 1A: generated agent instructions
    ("hand edit reported as current", A, '    return "MODIFIED"\n', '    return "OK"\n'),
    ("stale file reported as current", A, '        return "STALE"\n', '        return "OK"\n'),
    ("install overwrites a foreign file", A, '            lines.append(f"CONFLICT {path}: exists and was not generated here")',
     "            writes[path] = content"),
    ("restated rule accepted", A, "if (root / path).is_file() and RULE_ROW.search(read(root / path)):", "if False:"),
    # Phase 1A: pinned upstreams
    ("altered upstream file accepted", U, "        elif git_blob(path.read_bytes()) != blob:", "        elif False:"),
    ("other upstream commit accepted", U, '    if head != entry["commit"]:', "    if False:"),
    ("dependency drift accepted", U, '        if installed != meta.get("version"):', "        if False:"),
    ("copied upstream file accepted", U, "            if source and name not in declared:", "            if False:"),
    # Phase 1A: documentation grounding
    ("other version counted as grounded", K, "    elif bare(served) != bare(version):", "    elif False:"),
    ("code-like query sent", K, "        if CODE_LIKE.search(value):", "        if False:"),
    ("server error counted as an answer", K, "    if failed:\n        result[\"reason\"] = \"the server reported", "    if False:\n        result[\"reason\"] = \"the server reported"),
    ("environment passed to the server", K, 'env = {"PATH": os.environ.get("PATH", ""), "HOME": home,', 'env = {**os.environ, "HOME": home,'),
    # Phase 1A: the verifier and its record
    ("manual check recorded as passed", W, 'return [] if result["status"] == "NOT_RUN" else', "return [] if True else"),
    ("open criterion counted as success", W, '0 if statuses == {"PASS"} else 3', "0"),
    ("stale Phase 1A record accepted", W, 'if record.get("tree_digest") != tree_digest(root):', "if False:"),
    ("altered Phase 1A evidence accepted", W, "if not (root / n).is_file() or vp.sha256_file(root / n) != digest]", "if False]"),
    ("changed files at HEAD accepted", W, 'if commit_digest(root, head) != record.get("tree_digest"):', "if False:"),
    ("failed check still supports a status", W, "status = next((s for s in", 'status = "PASS" or next((s for s in'),
    ("Phase 1A repeat skipped", W, "    elif name in REPEATED_CHECKS:", "    elif False:"),
    ("Phase 1B claim accepted", W, "        if label in INTEGRATED:\n            steps.need(claim", "        if label not in INTEGRATED:\n            continue\n        if True:\n            steps.need(claim"),
    ("unapproved Phase 1A commit accepted", W, "steps.need(not beyond,", "steps.need(True,"),
    ("problems in a check ignored", W, "        if not ok:\n", "        if False:\n"),
    # Phase 1B: workflow selection
    ("two workflows accepted", P, "    if len(selected) > 1:", "    if False:"),
    ("unknown workflow accepted", P, "        if name not in WORKFLOWS:", "        if False:"),
    ("unselected workflow files accepted", P, 'if found:\n                problems.append(("E_UNSELECTED_PRESENT"',
     'if False:\n                problems.append(("E_UNSELECTED_PRESENT"'),
    ("Superpowers verifies a GSD Core phase", P, '"GSD Core /gsd-verify-work (VERIFICATION.md), not Superpowers"',
     '"Superpowers verification-before-completion"'),
    # Phase 1B: requirement traceability
    ("untraced requirement accepted", T, '            problems.append(("E_UNTRACED",', '            str(("E_UNTRACED",'),
    ("open task accepted", T, "for done, line in own if not done]", "for done, line in own if False]"),
    ("unlinked test accepted", T, "            elif not names(code, requirement):", "            elif False:"),
    ("rejected claim counted as evidence", T, '            if verdict == "ACCEPTED":', "            if True:"),
    ("missing claim accepted", T, "        if not verdicts:\n", "        if False:\n"),
    ("feature outside the project accepted", T, "        if not feature.is_relative_to(project.resolve()):", "        if False:"),
    # Phase 1B: pinned Python runtime
    ("pip dependency drift accepted", U, "        if wheels.get(name) != installed.get(name):", "        if False:"),
    ("altered pip file accepted", U, "        elif blob != git_blob(path.read_bytes()):", "        elif False:"),
    ("unhashed pip lock accepted", U, ' --hash=sha256:([0-9a-f]{64})$")', '(?: --hash=sha256:([0-9a-f]{64}))?$")'),
    # Phase 1B: the verifier and its record
    ("undocumented leftover accepted", B, "    steps.need(not unexplained,", "    steps.need(True,"),
    ("documented leftover not required", B, "    steps.need(not unused,", "    steps.need(True,"),
    ("deleted file after removal accepted", B, "    lost = sorted(p for p in before if p not in after)", "    lost = []"),
    ("Phase 1 VERIFIED accepted", B, 'steps.need(claim == ("INTEGRATED", "NOT_RUN"), f"{label}: Phase 1 may',
     'steps.need(True, f"{label}: Phase 1 may'),
    ("other evidence cited for Phase 1", B, 'steps.need(entry["evidence"] ==', 'steps.need(True or entry["evidence"] =='),
    ("undated Phase 1B finding accepted", B, r'            steps.need(re.match(r"\d{4}-\d\d-\d\d[,: ].{10,}"',
     r'            steps.need(True or re.match(r"\d{4}-\d\d-\d\d[,: ].{10,}"'),
    ("manual Phase 1B check recorded as passed", B, 'return [] if result["status"] == "NOT_RUN" else', "return [] if True else"),
    ("stale Phase 1B record accepted", B, 'if record.get("tree_digest") != tree_digest(root):', "if False:"),
    ("unapproved Phase 1B commit accepted", B, "steps.need(not beyond,", "steps.need(True,"),
    ("npm call hidden by the capture", B, 'return f"spawn {entry[\'command\']}" if entry["command"].startswith("npm ") else None',
     "return None"),
    ("default write locations not compared", B, '(".agents", ".config/openspec", ".local/share/openspec",', '(".config/openspec",'),
    ("failed Phase 1B check supports a status", B, "status = next((s for s in", 'status = "PASS" or next((s for s in'),
    # Phase 2A: reading and judging results
    ("surviving mutant accepted", R, '        if mutant["state"] in OPEN:', "        if False:"),
    ("timeout counted as killed", R, '"Timeout": "timeout",', '"Timeout": "killed",'),
    ("pytest crash counted as killed", R, 'MUTMUT_STATES = {1: "killed",', 'MUTMUT_STATES = {1: "killed", 3: "killed",'),
    ("review of a mutant in another state accepted", R, '        elif mutants[found[0]]["state"] not in wanted:', "        elif False:"),
    ("mutant hidden by a comment accepted", R, 'problems.append(("E_IGNORED", f"{place}', 'str(("E_IGNORED", f"{place}'),
    ("run without mutants accepted", R, '    if conclusive < max(1, policy.get("min_mutants", 1)):', "    if False:"),
    ("failed mutation tool accepted", R, '    if report.get("tool_exit_code") != 0:', "    if False:"),
    ("contradictory mutation totals accepted", R, '[("E_CONTRADICTION", text) for text in contradictions]', "[]"),
    ("contradictory test counts accepted", R, "for name, value in declared.items() if counts[name] != value]",
     "for name, value in declared.items() if False]"),
    ("failing property accepted", R, '        if p["failed"] or p["outcome"] == "failed":', "        if False:"),
    ("too few examples accepted", R, '        elif p["passed"] < least:', "        elif False:"),
    ("required property that did not run accepted", R, 'for name in policy.get("required", []) if name not in found]',
     'for name in policy.get("required", []) if False]'),
    # Phase 2A: running the tools
    ("tool of another language accepted", I, '        elif tool not in live and not any(tool in LANGUAGES[name]["tools"] for name in known):', "        elif False:"),
    ("unavailable tool accepted", I, "            problems += [(\"E_MISSING_DEPENDENCY\"", "            str() or [(\"E_MISSING_DEPENDENCY\""),
    ("runner exit code ignored", I, 'if (parsed["verdict"] == "OK") != (code == 0):', "if False:"),
    ("verdict lost in the exit code", I, "    return results.EXIT_CODES[verdict]", "    return 0"),
    ("tools write to the shared temporary directory", I, '"TMPDIR": str(self.tmp / "temp"),', '"TMPDIR": "/tmp",'),
    # Phase 2A: machine-readable evidence for completion claims
    ("missing mutation evidence accepted", G, "    for form in sorted(wanted - set(reported)):", "    for form in []:"),
    ("result file of an earlier run accepted", G, "                    folder.remove(name.name, earlier)", "                    str(folder)"),
    ("altered result file accepted", G, '    if sha256(text.encode("utf-8")) != kept.get("sha256"):', "    if False:"),
    ("report that contradicts the exit code accepted", G,
     '    if test_results.EXIT_CODES[verdict] != record.get("exit_code"):', "    if False:"),
    ("unexplained skip accepted", G, 'if not str(allowed.get(t) or "").strip())', "if False)"),
    ("approved skip of a required test accepted", G, "if t not in required}", "if True}"),
    # Phase 2A: pinned .NET runtime
    ("unpinned download accepted", U, "    if digest.hexdigest() != pinned:", "    if False:"),
    ("NuGet package drift accepted", U, "        if installed != digest:", "        if False:"),
    # Phase 2A: the verifier and its record
    ("missing test module accepted", D, "code, log = runs.get(module, (None, \"\"))",
     "code, log = runs.get(module, (0, \"Ran 1 test in 0s\\nok\\nOK\\n\"))"),
    ("undefined test count accepted", D, "    if counts.get(\"ran\") != counts[\"defined\"]:\n        problems", "    if False:\n        problems"),
    ("Phase 2A VERIFIED accepted", D, 'steps.need(claim == ("INTEGRATED", "NOT_RUN"),', "steps.need(True,"),
    ("entry outside Phase 2A changed", D, "steps.need(entry == merged[label],", "steps.need(True,"),
    ("unapproved Phase 2A commit accepted", D, "steps.need(not beyond,", "steps.need(True,"),
    ("unit test log not judged", D, "        return [] if supported else", "        return [] if True else"),
    ("failed Phase 2A check supports a status", D, "status = next((s for s in", 'status = "PASS" or next((s for s in'),
    # Phase 2B: judging a running application
    ("failed live test accepted", L, 'if result in ("FAIL", "ERROR")]', "if False]"),
    ("unapproved skip accepted", L, "for name in sorted(skipped - set(excluded))]", "for name in []]"),
    ("run of no live tests accepted", L, "    if len(outcomes) == len(skipped):", "    if False:"),
    ("too few live tests accepted", L, '    elif passed < policy.get("min_tests", 1) and not problems:', "    elif False:"),
    ("exclusion without a reason accepted", L, 'if str(entry.get("reason") or "").strip():', "if True:"),
    ("exclusion of a test that ran accepted", L, "for name in sorted(set(excluded) - skipped)]", "for name in []]"),
    ("excluded test counted as passed", L, 'passed = sum(result == "ok" for', 'passed = sum(result in ("ok", "skipped") for'),
    ("browser that did not start is a test failure", L, 'elif test["status"] == "unexpected" and LAUNCH.search(message):', "elif False:"),
    ("infrastructure failure hides a test failure", L, "    if codes - set(INFRASTRUCTURE) - set(UNCLEAR):", "    if codes and not codes & set(INFRASTRUCTURE + UNCLEAR):"),
    ("flaky browser test accepted", L, 'if result == "flaky"]', "if False]"),
    ("browser test without a page accepted", L, 'if result == "ok" and not opened.get(name)]', "if False]"),
    ("untested browser claimed", L, 'for name in policy.get("browsers", ["chromium"]) if name not in used]', "for name in []]"),
    ("contradictory Playwright summary accepted", L, "for name, value in listed.items() if stats.get(name) != value]",
     "for name, value in listed.items() if False]"),
    ("Playwright exit code ignored", L, '    if (code == 0) != (not raw["errors"] and not listed["unexpected"]):', "    if False:"),
    ("run without a container accepted", L, "    if not started:", "    if False:"),
    ("image without a pin accepted", L, 'if c["image"] not in policy["images"]:', "if False:"),
    ("unsafe container accepted", L, '        if c["unsafe"]:', "        if False:"),
    ("container left behind accepted", L, '        if c["left_over"]:', "        if False:"),
    ("application that died accepted", L, '    if not app["app_running_after"]:', "    if False:"),
    ("incomplete API run accepted", L, 'if raw is None or not raw["complete"] or raw["stop_reason"] != "completed":', "if raw is None:"),
    ("API operation without requests accepted", L, '        elif not modes.get("positive"):', "        elif False:"),
    ("API check that did not run accepted", L, "        if name not in unchecked and not checks.get(name):", "        if False:"),
    ("server error counted as a contract violation", L, 'kind = "E_SERVER_ERROR" if failure["type"] == "ServerError" else "E_CONTRACT"', 'kind = "E_CONTRACT"'),
    ("server error that nothing reports accepted", L, 'if answers[5] and "not_a_server_error" not in unchecked and not any(', "if False and not any("),
    ("Schemathesis exit code ignored", L, 'if code != raw["exit_code"] or', "if False and"),
    # Phase 2B: running the tools
    ("tool without its capability accepted", ("scripts/test_integrity.py", "test_live_validation"),
     "        elif tool in live and live[tool] not in declared:", "        elif False:"),
    ("capability the project lacks accepted", ("scripts/test_integrity.py", "test_live_validation"), "        elif absent:", "        elif False:"),
    ("inapplicable check run", Y, 'applicable = testing is not None and meta["capability"] in testing.get("capabilities", [])', "applicable = True"),
    ("verdict of a live run lost in the exit code", Y, "    return results.EXIT_CODES[verdict]", "    return 0"),
    ("earlier report kept", SF, "                self.folder.remove(self.name, before)", "                str(before)"),
    ("privileged container not noticed", Y, '("privileged", host.get("Privileged"))', '("privileged", False)'),
    ("mounted host directory not noticed", Y, 'if m["Type"] == "bind"]', "if False]"),
    ("container left behind not reported", Y, '            self.seen.get(key, {})["left_over"] = True', "            str()"),
    ("container left behind not removed", Y, '            docker("rm", "--force", "--volumes", key)', "            str()"),
    ("volume of another project removed", Y, "for name in names if name not in self.earlier]", "for name in names]"),
    ("volume of another project not noticed", Y, "for name in names if name in self.earlier]", "for name in []]"),
    ("remote Docker daemon accepted", Y, '    if code != 0 or not text.startswith("unix://"):', "    if code != 0:"),
    ("recorded command not quoted", Y, 'return f"{shlex.join(words)} \\"$URL\\"{shlex.quote(path)}"', 'return f"{\' \'.join(words)} \\"$URL\\"{path}"'),
    ("tool run against a foreign application", S, "        if answers(url):\n            status", "        if False:\n            status"),
    ("application left running", S, "        process.terminate()", "        return"),
    # Phase 2B: evidence for completion claims, and the pins
    ("inapplicable report supports a claim", G, '("not_applicable", "E_NOT_APPLICABLE")', '("never", "E_NOT_APPLICABLE")'),
    ("excluded required operation accepted", G, "    if missing:\n        problems", "    if False:\n        problems"),
    ("altered browser accepted", U, 'return altered_files(dest / browser["directory"], browser["files"])', "return []"),
    ("missing service image accepted", U, 'for image in entry["images"] if not has_image(image)]', "for image in []]"),
    # Phase 2B: the verifier
    ("Phase 2B VERIFIED accepted", M, 'steps.need(claim == ("INTEGRATED", "NOT_RUN"),', "steps.need(True,"),
    ("entry outside Phase 2B changed", M, "steps.need(entry == merged[label],", "steps.need(True,"),
    ("unapproved Phase 2B commit accepted", M, "steps.need(not beyond,", "steps.need(True,"),
    ("failed Phase 2B check supports a status", M, "status = next((s for s in", 'status = "PASS" or next((s for s in'),
    ("leftover test containers accepted", M, 'steps.need((code, text) == (0, ""),', "steps.need(True,"),
    ("changed Docker state accepted", M, "steps.need(after.get(name) == ctx.global_before.get(name),", "steps.need(True,"),
    # Phase 3A: judging enforcement reports
    ("static finding ignored", N, '("E_FINDING", f"{r[\'file\']}', '("E_TOOL_FAILED", f"{r[\'file\']}'),
    ("unscanned file ignored", N, "    if expected - scanned:", "    if False:"),
    ("scan error ignored", N, 'for text in entry["errors"]]\n    if code', "for text in []]\n    if code"),
    ("silent Semgrep rule ignored", N, '    silent = sorted(set(STATIC_RULES) - set(entry["control"]))', "    silent = []"),
    ("nothing to scan accepted", N, "    if not expected:", "    if False:"),
    ("secret ignored", N, 'for f in found if f["exception"] is None]\n', "for f in []]\n"),
    ("silent Gitleaks scan ignored", N, '        elif not scan["control"]:', "        elif False:"),
    ("history scan not required", N, '    for scope in ("files", "history") if history else ("files",):', '    for scope in ("files",):'),
    ("verdict on an unreadable history depends on timing", N, ' and not scan["errors"]:', ":"),
    ("Gitleaks log errors ignored", N, 'for text in scan["errors"]]', "for text in []]"),
    ("unused exception accepted", N, 'if entry["check"] == check and not any(', "if False and not any("),
    ("exception for another finding accepted", N, "        if number is not None and not (", "        if False and not ("),
    ("exception for any text accepted", N, 'not DIGEST.fullmatch(entry["value"])', "False"),
    ("policy violation ignored", N, 'else ("E_POLICY",', 'else ("E_CHECK_BLOCKED",'),
    ("silent policy rule ignored", N, '    silent = sorted(set(POLICY_RULES) - set(entry["control"]))', "    silent = []"),
    ("policies told other results", N, "if statuses[\"policy\"] in (PASS, FAIL) and told != seen:", "if False:"),
    ("blocked check counted as pass", N, 'return FAIL if codes - set(UNKNOWN) else BLOCKED if codes else PASS', "return FAIL if codes - set(UNKNOWN) else PASS"),
    ("unmentioned check not mandatory", N, 'get(name, {}).get("mandatory") is not False', 'get(name, {}).get("mandatory") is True'),
    ("unreadable profile switches enforcement off", N, "return section is not None or bool(problems)", "return section is not None"),
    ("report of staged files accepted as evidence", N, '    if report.get("scope") != "project":', "    if False:"),
    ("report made with other policies accepted", N, '    if report.get("configuration") != configuration_digest(root):', "    if False:"),
    ("unsupported claim ignored in a staged run", N, "        if codes:\n            problems.append((\"E_CLAIM\"", "        if False:\n            problems.append((\"E_CLAIM\""),
    # Phase 3A: running the tools, the hook and the gate
    ("enforcement verdict lost in the exit code", O, "    return results.EXIT_CODES[verdict]", "    return 0"),
    ("missing enforcement tool used", O, "        if found:\n            raise Blocked(f\"{upstream}", "        if False:\n            raise Blocked(f\"{upstream}"),
    ("nosemgrep honoured", O, '"--disable-nosem", ', ""),
    ("parent directory decides what Semgrep scans", O, '    (scan / ".git").mkdir()', '    str(scan / ".git")'),
    ("Semgrep's default ignore list used", O, '    (scan / ".semgrepignore").write_text("")', '    str(scan / ".semgrepignore")'),
    ("file left out of the scan not expected", O, '"expected_files": covered,', '"expected_files": [n for n in covered if not n.startswith("tests/")],'),
    ("Gitleaks errors not collected", O, 're.search(r"\\b(ERR|FTL)\\b", line)', "False"),
    ("exception for one condition only", O, "'condition = \"AND\"'", "'condition = \"OR\"'"),
    ("exception for any line", O, '(e["rule"], e["file"], e["line"].strip()) == (rule, name, line)', '(e["rule"], e["file"]) == (rule, name)'),
    ("unstaged content checked instead of staged", O, "    if staged:\n        env =", "    if False:\n        env ="),
    ("shallow history accepted", O, 'env=env).strip() == b"true":', "env=env).strip() == b\"never\":"),
    ("hook installed over another manager", J, '        if MARK in hook.read_text(', '        if False and hook.read_text('),
    ("earlier hook overwritten", J, 'if hook.with_name("pre-commit.legacy").exists():\n            raise', "if False:\n            raise"),
    ("shared hooks changed", J, 'if git(project, "config", "core.hooksPath").returncode == 0:', "if False:"),
    ("hook store written to the home directory", J, '"PRE_COMMIT_HOME": store', '"UNUSED": store'),
    ("foreign hook removed", J, '    if not is_ours(hook):\n        raise Refused("E_NOT', '    if False:\n        raise Refused("E_NOT'),
    ("claim without enforcement evidence accepted", Z, "if judge.required(project)}", "if False}"),
    ("altered Conftest or Gitleaks accepted", U, 'return altered_files(dest / "bin", entry["files"])', "return []"),
    # Phase 3A: documents, limits and isolation
    ("report without isolation accepted", N, 'if report.get("network") != "none":', "if False:"),
    ("refused document counted as something else", N, 'return BLOCKED, [("E_INPUT_REFUSED",', 'return PASS, [("E_INPUT_REFUSED",'),
    ("types and unknown fields in the profile not checked", N, "if found := safe_documents.profile_problems(profile):", "if found := []:"),
    ("tools run without isolation", O, "    raise Blocked(\"the tools cannot be isolated", "    return prefix\n    raise Blocked(\"the tools cannot be isolated"),
    ("isolation not examined", O, 'if seen.returncode == 0 and interfaces == {"lo"} and namespace != os.readlink("/proc/self/ns/net"):', "if True:"),
    ("documents not checked before Conftest", O, "            raise safe_documents.Refused(exc.kind,", "            checked = ((source / name).read_bytes(),)\n        if False:\n            raise safe_documents.Refused(exc.kind,"),
    ("number of documents not limited", O, "if len(found) > safe_documents.MAX_DOCUMENTS or", "if"),
    ("document read again after the check", O, "            found[name] = checked[0]", "            found[name] = (source / name).read_bytes()"),
    ("changed document not noticed", O, "if any((folder / name).read_bytes() != data for name, data in contents.items()):", "if False:"),
    ("output limit not judged", O, "if any(path.stat().st_size >= written for path in paths):", "if False:"),
    ("memory not limited", O, '*([f"--data={memory}"] if memory else []), ', ""),
    ("processes left running", O, "os.killpg(process.pid, signal.SIGKILL)", "process.kill()"),
    ("overflowing number accepted", X, "if not math.isfinite(value) or value == 0", "if value == 0"),
    ("vanishing number accepted", X, "or value == 0 and re.search(", "or False and re.search("),
    ("long number accepted", X, "if len(text) > MAX_DIGITS:", "if False:"),
    ("inexact integer accepted", X, "or abs(int(text)) > MAX_INTEGER:", "or False:"),
    ("NaN accepted", X, "parse_int=integer, parse_float=real, parse_constant=constant", "parse_int=integer, parse_float=real"),
    ("nesting not limited", X, "if depth > MAX_DEPTH:", "if False:"),
    ("number of values not limited", X, "if values > MAX_VALUES:", "if False:"),
    ("length of names not limited", X, "if len(name) > MAX_NAME:", "if False:"),
    ("name given twice accepted", X, "if name in result:", "if False:"),
    ("file size not limited", X, "    if len(data) > limit:", "    if False:"),
    ("link followed", X, "os.O_NOFOLLOW | ", ""),
    ("true accepted as a number", X, "None if type(value) is (type(None) if shape is None else shape)", "None if isinstance(value, type(None) if shape is None else shape)"),
    ("unsafe record left out in silence", X, 'if exc.kind != "malformed" and not mentions(path, RECORD):', 'if exc.kind != "malformed":'),
    # Phase 3A: the verifier
    ("Phase 3A VERIFIED accepted", Q, 'steps.need(claim == ("INTEGRATED", "NOT_RUN"),', "steps.need(True,"),
    ("entry outside Phase 3A changed", Q, "steps.need(entry == merged[label],", "steps.need(True,"),
    ("unapproved Phase 3A commit accepted", Q, "steps.need(not beyond,", "steps.need(True,"),
    ("failed Phase 3A check supports a status", Q, "status = next((s for s in", 'status = "PASS" or next((s for s in'),
    ("installed enforcement hook accepted", Q, 'steps.need(after.get("enforcement hook in this repository") == "absent",', "steps.need(True,"),
    # Phase 3B: vulnerabilities and misconfigurations
    ("severity ignored", SR, 'if number is None and finding["severity"] in failing:', "if False:"),
    ("fail_on may leave out HIGH", SR, "if not MINIMUM <= failing <= set(SEVERITIES):", "if False:"),
    ("silent control accepted", SR, "        if silent:", "        if False:"),
    ("development packages left out unnoticed", SC, 'elif base == "Pipfile.lock" and develops(source / name):', "elif False:"),
    ("Trivy's own errors accepted", SR, 'if scan["exit_code"] not in (0, FOUND):', "if False:"),
    ("scan that failed passed over", SR, """problems.append(("E_SCAN_FAILED", f"{scan['scope']}: {scan['failed']}"))""", "pass"),
    ("step passes with a check that did not", VR, 'passed = all(status.get(n) == "PASS" for n in names)', "passed = any(status.get(n) == \"PASS\" for n in names)"),
    ("finding without a fix not read", VR, "(?:, |$)", "(?:, )"),
    ("missing scan accepted", SR, "if scopes.count(wanted) != 1:", "if False:"),
    ("unusable database accepted", SR, 'if state != "OK":', "if False:"),
    ("unassessed target called clean", SR, 'if entry["target"] not in accepted:', "if False:"),
    ("exception for any target", SR, '(e["id"], e["target"], e["package"], e["version"]) == wanted', '(e["id"], e["package"], e["version"]) == (wanted[0], *wanted[2:])'),
    ("exception for any version", SR, '(e["id"], e["target"], e["package"], e["version"]) == wanted', '(e["id"], e["target"], e["package"]) == wanted[:3]'),
    ("exception without its controls", SR, 'if why != "confirmed"}', "if False}"),
    ("control nobody can confirm accepted", SR, 'elif name == "exceptions" and controls(entry) - CONFIRMABLE:', "elif False:"),
    ("refusal of other Semgrep commands not tried", SC, """        return f"'semgrep {command}' was not refused"\n""", "        continue\n"),
    ("network seen by a tool accepted", SC, '(code, seen) == (0, ["lo"])', "True"),
    ("any Semgrep command started", O, 'raise NotAllowed(f"only', 'str(f"only'),
    ("unlisted change of an earlier file accepted", QB, "for n in sorted(different - set(changes))]", "for n in ()]"),
    ("authorized file changed further", QB, 'or vp.sha256_file(path) != change["after"]', ""),
    ("authorized change missing", QB, "for n in sorted(set(changes) - different)]", "for n in ()]"),
    ("list names evidence", QB, 'if not path.startswith(AUTHORIZED_PLACES) or "/records/" in path and change["before"] is not None:', "if False:"),
    ("edited list accepted", QB, "if vp.sha256_file(root / AUTHORIZED) != AUTHORIZED_SHA256:", "if False:"),
    ("authorized entry changed further", QB, 'if (entry_hash(merged), entry_hash(entry)) != (change["before"], change["after"]):', "if False:"),
    ("earlier evidence dropped from an entry", QB, 'if entry["evidence"][:len(merged["evidence"])] == merged["evidence"] else', "if True else"),
    ("any entry may be listed", QB, "if change is None or label not in AUTHORIZED_ENTRIES:", "if change is None:"),
    ("expired exception accepted", SR, '(is_date(entry["expires"]) or date.min) <= today', "False"),
    ("unused exception accepted", SR, "if number not in seen:", "if False:"),
    ("self-approved exception accepted", SR, 'entry["approved_by"] not in section.get("approvers", []) or ', ""),
    ("image without digest accepted", SR, "if not IMAGE.fullmatch(image) if path == image else", "if False if path == image else"),
    ("old database accepted as evidence", SR, 'if age > timedelta(hours=section.get("database_max_age_hours", MAX_AGE_HOURS)):', "if False:"),
    ("inline ignore comments obeyed", SC, 'target.write_bytes(IGNORES.sub(rb"\\1-ignore", data))', "target.write_bytes(data)"),
    ("dependencies without a lock not mentioned", SC, "if beside and not present & set(beside):", "if False:"),
    ("image outside the project accepted", SC, "if path.is_symlink() or not path.resolve().is_relative_to(Path(project).resolve()) or not path.is_file():", "if not path.is_file():"),
    ("altered database accepted", TD, "        if changed:", "        if False:"),
    ("outdated database accepted", TD, "if now - built > timedelta(hours=max_age_hours):", "if False:"),
    ("database from the future accepted", TD, "if built > now + timedelta(hours=1):", "if False:"),
    ("digest of the manifest not checked", TD, "if digest != announced:", "if False:"),
    ("digest of the database not checked", TD, """if f"sha256:{sha256(archive)}" != layer["digest"]:""", "if False:"),
    # Phase 3B: evaluation of statements
    ("failed assertion on a statement accepted", AR, """problems.append((f"E_STATEMENT_{assertion.upper()}", f"{name}: {result['reason']}"))""", "pass"),
    ("fixture judged otherwise accepted", AR, 'if fixture["id"] in judged and failed != sorted(fixture["violates"]):', "if False:"),
    ("project without statements passes", AR, 'if report["scope"] == "project" and not report["statements"] and not report["refused"]:', "if False:"),
    ("missing assertion accepted", AR, 'if set(entry["assertions"]) != set(ASSERTIONS):', "if False:"),
    ("Promptfoo judged another answer", AR, 'if entry["output_matches"] is not True:', "if False:"),
    ("Promptfoo exit code not compared", AR, 'elif (report["exit_code"] == FAILED) != any_failed:', "elif False:"),
    ("self-test accepted as evidence", AR, 'if report.get("scope") != "project":', "if False:"),
    ("statement with unknown fields accepted", AE, "            if unknown:", "            if False:"),
    ("altered record believed", AE, 'if record.get("exit_code") == 0 and not codes else "FAIL"', 'if record.get("exit_code") == 0 else "FAIL"'),
    ("answer given to Promptfoo as a variable", AE, '"tests": [{"vars": {"number": n}} for n in numbers]', '"tests": [{"vars": {"number": name}} for n, name in numbers.items()]'),
    # Phase 3B: the gate
    ("missing check accepted", CR, 'problems.append(("E_CHECK_MISSING", f"{name}: no result (job: {conclusion})"))', "pass"),
    ("cancelled or skipped job accepted", CR, "        if conclusion in CONCLUSIONS:", "        if False:"),
    ("failed check accepted", CR, '    if result["status"] != PASS:', "    if False:"),
    ("status not derived from the steps", CR, """if result["status"] != worst([*(step_status(s) for s in steps), *([FAIL] if result["problems"] else [])]):""", "if False:"),
    ("two results for one check accepted", CR, "        if len(found) > 1:", "        if False:"),
    ("result for another commit accepted", CR, "if result[part][key] != expected[part][key]]", "if False]"),
    ("result of another run accepted", CR, 'if result["run"] != expected["run"]:', "if False:"),
    ("dirty tree accepted", CR, 'if result["candidate"]["clean"] is not True:', "if False:"),
    ("report not judged again", CR, 'if test_results.EXIT_CODES[verdict] != step["exit_code"]:', "if False:"),
    ("log not read again", CR, 'if "expected" in step and step["exit_code"] == 0:', "if False:"),
    ("job and result not compared", CR, 'if conclusion == "success" and result["status"] != PASS or', "if"),
    ("weakened policy needs no approval", CR, "    if needs_approval and not owners:", "    if False:"),
    ("approval of another commit accepted", CR, ' and r["commit"] == commit)', ")"),
    ("anyone may approve", CR, "for user, r in last.items() if user in owners}", "for user, r in last.items()}"),
    ("objection of an owner ignored", CR, 'if any(r["state"] == "CHANGES_REQUESTED" for r in mine.values()):', "if False:"),
    # Phase 3B: the comparison with the trusted revision
    ("reviews asked for with options gh refuses together", GW, "/reviews\" |\n", "/reviews\" --jq . |\n"),
    ("first page of reviews taken for all", GW, 'gh api --paginate --slurp "repos/$GITHUB_REPOSITORY/pulls/$PULL_REQUEST/reviews" |', 'gh api "repos/$GITHUB_REPOSITORY/pulls/$PULL_REQUEST/reviews" | jq -s . |'),
    ("failed request for the reviews not noticed", GW, '        shell: bash  # with pipefail: a failed request must stop the job, not look like "no reviews"\n', ""),
    ("failed request taken for no reviews", GW, "end' > reviews.json", "end' > reviews.json || echo '[]' > reviews.json"),
    ("answer that is no list of reviews accepted", GW, 'if type == "array" and length > 0 and all(.[]; type == "array")', "if true"),
    ("empty answer for the reviews accepted", GW, "jq -e 'if type == \"array\" and length > 0 and", "jq 'if type == \"array\" and"),
    ("failed plan not noticed", GW, "        shell: bash  # with pipefail, which the default shell lacks\n", ""),
    ("gate not told which commit to judge", GW, ' --commit "$CANDIDATE"', ""),
    ("gate judges another commit", GC, 'if args.commit is not None and revision(args.candidate)["commit"] != args.commit:', "if False:"),
    ("empty commit counts as none given", GC, "if args.commit is not None and", "if args.commit and"),
    ("malformed reviews accepted", GC, "    if not isinstance(reviews, list) or not all(", "    if False and not all("),
    ("protected change not reported", CC, '    found = [("E_PROTECTED_CHANGE", p) for p in protected]', "    found = []"),
    ("removed check not reported", CC, """found = [("E_CHECK_REMOVED", f"{POLICY}: the check {name}") for name in lost(old["checks"], new.get("checks"))]""", "found = []"),
    ("removed test not reported", CC, 'found += [("E_TEST_REMOVED", name) for name in sorted(set(before) - set(after))]', "pass"),
    ("skipped test not reported", CC, 'found += [("E_TEST_SKIPPED", name) for name, skipped in after.items() if skipped and not before.get(name)]', "pass"),
    ("added exception not reported", CC, "for key in lists if lost(new.get(section, {}).get(key), old.get(section, {}).get(key))]", "for key in lists if False]"),
    ("removed section not reported", CC, "if s in old and s not in new]", "if False]"),
    ("dropped required test not reported", CC, "for e in lost(spec.get(key), now.get(key))]", "for e in ()]"),
    # Phase 3B: the sandbox and the privileged workflow
    ("home and results visible in the sandbox", CB, "for path in /home /root /run /var/tmp /tmp; do", "for path in /var/tmp; do"),
    ("home visible in the sandbox", CB, "for path in /home /root /run /var/tmp /tmp; do", "for path in /root /run /var/tmp /tmp; do"),
    ("results in /var/tmp visible in the sandbox", CB, "for path in /home /root /run /var/tmp /tmp; do", "for path in /home /root /run /tmp; do"),
    ("candidate's index rewritten while it is copied", CC, '"GIT_OPTIONAL_LOCKS": "0"', '"GIT_OPTIONAL_LOCKS": "1"'),
    ("tools writable in the sandbox", CB, '; mount -o remount,bind,ro "$path"; done', "; done"),
    ("environment passed into the sandbox", CB, 'env = {"PATH": path', 'env = {**os.environ, "PATH": path'),
    ("node not on the sandbox's path", CB, 'if (k / "bin/node").is_file()', 'if False'),
    ("pytest: unexpected pass taken for a pass", IR, 'if report.outcome == "passed" and hasattr(report, "wasxfail"):', "if False:"),
    ("pytest: unexpected pass not named", (I[0], "test_integrity_tools.IsolatedRunnerTests"), 'elif result == "unexpected success":', "elif False:"),
    ("pytest: unexpected pass counted twice", ("scripts/test_results.py", "test_integrity_tools.IsolatedRunnerTests"), 'declared["failures"] -= sum(result == "unexpected success" for _, result in outcomes)', "pass"),
    ("local: runtime check reported as passed", (CB[0], LR + "LocalEvidenceTests"), '"status": ci_results.NOT_RUN}', '"status": "PASS"}'),
    ("local: trusted program compared instead of the candidate's", (CB[0], LR + "LocalEvidenceTests"), 'return check.candidate if check.policy["checks"].get("profiles", {}).get("framework") is True else FRAMEWORK', "return FRAMEWORK"),
    ("local: project without a runtime claim accepted", (CB[0], LR + "LocalEvidenceTests"), "if project in local and not any(", "if False and not any("),
    ("local: changed program not noticed", (G[0], LR + "LocalEvidenceTests"), 'if form in RUNTIME_INPUTS and record.get("runtime_digest") !=', 'if False and record.get("runtime_digest") !='),
    ("local: record does not name its program", (G[0], LR + "RecordTests"), 'record["runtime_digest"] = tools', "pass"),
    ("local: gate believes a passed status", (CR[0], LR + "LocalGateTests"), 'for e in entries if e["status"] != NOT_RUN]', "for e in entries if False]"),
    ("local: gate lets the result decide what is local", (CR[0], LR + "LocalGateTests"), "    if set(said) - wanted:", "    if False:"),
    ("local: gate accepts a result that hides it", (CR[0], LR + "LocalGateTests"), 'if result["status"] == PASS and wanted - set(said):', "if False:"),
    ("local: policy names an unknown project", (CR[0], LR + "LocalGateTests"), 'set(local) - set(policy["projects"]) or', "False or"),
    ("local: policy without a reason", (CR[0], LR + "LocalGateTests"), "isinstance(r, str) and r.strip() for r in reasons.values()", "isinstance(r, str) for r in reasons.values()"),
    ("local: new local check not named as weaker", (CB[0], LR + "LocalGateTests"), "for name in sorted(after - before)]", "for name in []]"),
    ("local: status at GitHub hides it", (CB[0], LR + "LocalGateTests"), 'runtime checks LOCAL_ONLY, NOT_RUN here" if left else "")', 'runtime checks LOCAL_ONLY, NOT_RUN here" if False else "")'),
    ("release: runtime check run at GitHub", (CB[0], LR + "ReleaseTests"), 'if os.environ.get("GITHUB_ACTIONS"):', "if False:"),
    ("release: uncommitted files accepted", (CB[0], LR + "ReleaseTests"), '    if not before["clean"]:', "    if False:"),
    ("release: exit code ignored", (CB[0], LR + "ReleaseTests"), 'check.step(f"{project}: {claim.stem}, {form}", done.returncode,', 'check.step(f"{project}: {claim.stem}, {form}", 0,'),
    ("release: project without a claim accepted", (CB[0], LR + "ReleaseTests"), "        if not claims:\n            check.problems.append([\"E_NO_EVIDENCE\", f\"{project} has no completion claim with", "        if False:\n            check.problems.append([\"E_NO_EVIDENCE\", f\"{project} has no completion claim with"),
    ("release: candidate changed meanwhile", (CB[0], LR + "ReleaseTests"), "if revision(check.candidate) != before:", "if False:"),
    ("changed workflow files trusted", CV, "    if steering(github_tree(", "    if False and steering(github_tree("),
    ("folders of GitHub's list taken for changes", CV, """for path, e in listed.items() if e["type"] != "tree"}\n\n\ndef steering""", """for path, e in listed.items()}\n\n\ndef steering"""),
    ("links and submodules left out like folders", CV, """for path, e in listed.items() if e["type"] != "tree"}\n\n\ndef steering""", """for path, e in listed.items() if e["mode"][:3] == "100"}\n\n\ndef steering"""),
    ("mode of a file not compared", CV, """return {path: f"{e['mode']} {e['type']} {e['sha']}\"""", """return {path: f"100644 {e['type']} {e['sha']}\""""),
    ("link in place of the .github folder not seen", CV, 'if path.partition("/")[0] == ".github"}', 'if path.startswith(".github/")}'),
    ("list that GitHub cut off accepted", CV, 'answer.get("truncated") is not False or', ""),
    ("list for another tree accepted", CV, ' or answer.get("sha") != root:', ":"),
    ("missing or altered entry not noticed", CV, "usedforsecurity=False).hexdigest() != expected:", "usedforsecurity=False).hexdigest() == 0:"),
    ("mode and type of an entry not compared", CV, 'if KINDS.get(entry["mode"]) != entry["type"] or', "if"),
    ("incomplete list of jobs accepted", CV, 'if key and answer["total_count"] != len(found):', "if False:"),
    ("digest of an artifact not checked", CV, """if f"sha256:{hashlib.sha256(data).hexdigest()}" != digest:""", "if False:"),
    ("run of another workflow accepted", CV, 'if run["path"].partition("@")[0] != f"{WORKFLOWS}/governance.yml" or run["event"] != "pull_request" or not pulls:', "if not pulls:"),
    ("workflow commands in candidate text", CV, '.replace("::", ": :")', ""),
    # Phase 3B: act and the runner
    ("job that did not run accepted", LC, 'problems.append(("E_JOB_MISSING", f"{name} did not run"))', "pass"),
    ("failed job accepted", LC, '        elif result != "success":', "        elif False:"),
    ("container with power over the host accepted", LC, 'problems += [("E_UNSAFE_CONTAINER", text) for text in container["unsafe"]]', "pass"),
    ("leftovers accepted", LC, 'problems += [("E_NOT_CLEANED_UP", name) for name in report["still_there"]]', "pass"),
    ("runner of another commit accepted", RC, 'if (report["version"], report["commit"]) != (report["pinned_version"], report["pinned_commit"]):', "if False:"),
    ("registered runner accepted", RC, '    if report["credentials"]:', "    if False:"),
    ("runner that hides a failure accepted", RC, """if (job["exit_code"], str(job["conclusion"]).lower()) != (code, conclusion) or not job["step_ran"]:""", "if False:"),
    ("scanner memory not limited", O, "SCANNER_LIMITS = (TIMEOUT, 2048 * MB, 256 * MB)", "SCANNER_LIMITS = (TIMEOUT, None, 256 * MB)"),
    ("Phase 3B VERIFIED accepted", QB, 'steps.need(claim == ("INTEGRATED", "NOT_RUN"),', "steps.need(True,"),
    ("entry outside Phase 3B changed", QB, "return [] if entry == merged else", "return [] if True else"),
    ("unapproved Phase 3B commit accepted", QB, "steps.need(not beyond,", "steps.need(True,"),
    ("failed Phase 3B check supports a status", QB, "status = next((s for s in", 'status = "PASS" or next((s for s in'),
    ("missing workflow on GitHub taken for a pass", QB, 'open_criterion("NOT_RUN", "GitHub does not know', 'open_criterion("PASS", "GitHub does not know'),
    ("one verdict on GitHub is enough", QB, 'if {"success", "failure"} <= set(states.values()):', "if states:"),
    ("inactive branch protection taken for a pass", QB, 'open_criterion("NOT_RUN", "GitHub reports no active rule', 'open_criterion("PASS", "GitHub reports no active rule'),
    ("missing rule on GitHub accepted", QB, "for name in sorted(RULES - set(by_type))", "for name in ()"),
    ("status from any app accepted", QB, "if required.get(name) != GITHUB_ACTIONS", "if name not in required"),
    ("bypass in the proposal accepted", QB, '(["somebody may bypass the rules"] if bypass else [])', "[]"),
    ("protected path without code owner accepted", QB, "steps.need(not uncovered,", "steps.need(True,"),
    ("another failing check hidden behind the vulnerabilities", QB, 'if failing != ["dependencies"] or results', "if results"),
    ("unassessed target hidden behind the vulnerabilities", QB, '- {"E_VULNERABILITY"})', '- {"E_VULNERABILITY", "E_UNASSESSED"})'),
    ("runner service for this repository accepted", QB, 'steps.need(not own_services(), "a runner service', 'steps.need(True, "a runner service'),
    ("setup: plan written without being asked", UC, "    if not write:\n        print(\"PLAN ONLY: run it again with --write to do this\")\n        return 0\n    installer", "    installer"),
    ("setup: conflict reported as success", UC, "        return 3\n    if not changes:", "        return 0\n    if not changes:"),
    ("setup: existing launcher replaced", IN, "    if (project / LAUNCHER).exists() or (project / LAUNCHER).is_symlink():", "    if (project / LAUNCHER).is_symlink():"),
    ("setup: existing profile replaced", IN, "    if (project / PROFILE).exists() or (project / PROFILE).is_symlink():", "    if False:"),
    ("setup: linked directory followed", IN, "return any(p.is_symlink() or p.exists() and not p.is_dir()", "return any(p.exists() and not p.is_dir()"),
    ("setup: framework with local changes used", IN, "    if changed.stdout.strip():", "    if False:"),
    ("setup: subdirectory of a repository accepted", IN, "or Path(top.stdout.strip()).resolve() != path:", "or False:"),
    ("setup: framework set up in itself", IN, "    if path == FRAMEWORK_ROOT:", "    if False:"),
    ("setup: second install accepted", IN, "    if installed(project):\n        raise", "    if False:\n        raise"),
    ("setup: failed write not undone", IN, "        try:\n            restore(project, name, state)\n", "        try:\n            str(state)\n"),
    ("setup: empty directories left behind", IN, '        safe_files.remove_empty(project, state["directories"]["removed"])\n', ""),
    ("setup: setting left in the clone after uninstall", IN, '        set_settings(project, state["settings"]["after"])\n', '        set_settings(project, state["settings"]["after"] if changes.get(LOCK) else {})\n'),
    ("setup: edited file removed by uninstall", IN, 'ours = sha(ai.read(file).encode()) == entry["sha256"]', "ours = True"),
    ("setup: edited block removed by uninstall", IN, '    if block is None or ai.sha(block) != entry["sha256"]:', "    if block is None:"),
    ("setup: the project's own profile removed by uninstall", IN, "and seed == sha(file.read_bytes()):", "and True:"),
    ("setup: hook left without its framework", IN, "    if local_hook.traces(project):", "    if False:"),
    ("setup: edited launcher replaced by upgrade", IN, 'or sha(file.read_bytes()) != setup["launcher"]):', "or False):"),
    ("setup: deleted instructions replaced by upgrade", IN, "    if ai.PROJECT in writes:\n        lines.append(f\"CONFLICT", "    if False:\n        lines.append(f\"CONFLICT"),
    ("setup: downgrade called upgrade", IN, "'DOWNGRADE' if older else 'upgrade'", "'upgrade'"),
    ("setup: rollback over later work", IN, '        if now == "other" or linked(project, path):', "        if False:"),
    ("setup: altered copy restored by rollback", IN, 'elif now == "after" and entry["before"] is not None and kept_copy(project, name, entry) is None:', "elif False:"),
    ("setup: rollback possible twice", IN, "run 'rollback --write' again\")\n        discard(project, name, state)\n", "run 'rollback --write' again\")\n"),
    ("setup: other framework version accepted", IN, 'if lock["setup"].get("framework") != commit:', "if False:"),
    ("setup: edited launcher accepted", IN, 'or sha(launcher.read_bytes()) != lock["setup"].get("launcher"):', "or False:"),
    ("setup: drift not reported", IN, 'found += [("E_DRIFT", line) for line in ai.check(project)]', "found += []"),
    ("misspelt setting accepted", (X[0], AU + "M5Tests"), "    found = [f\"unknown field", "    found = [] and [f\"unknown field"),
    ("setup: testing profile not checked", IN, "        found += ti.check_profile(project)[1]\n", "        pass\n"),
    ("setup: profiles of the other checks not checked", IN, "        found += importlib.import_module(module).load(project)[1]\n", "        pass\n"),
    ("setup: check with nothing to check accepted", IN, "    if missing := [c for c in checks if c not in fitting(found)]:", "    if missing := []:"),
    ("setup: two workflows accepted", IN, '    if len(found["workflows"]) > 1:', "    if False:"),
    ("setup: launcher taken for the project's language", IN, " if f.as_posix() != LAUNCHER]", "]"),
    ("ownership: completion claims name Superpowers although it is off", P, '        owners["completion claims"] = "UAG check_completion.py"\n', "        pass\n"),
    ("ownership: planning left to Superpowers although it is off", P, '            owners["planning"] = "agent, under governance/RULES.md"\n', "            pass\n"),
    ("ownership: task tracking left to Superpowers although it is off", P, '            owners["task tracking"] = "agent, following the plan and governance/RULES.md"\n', "            pass\n"),
    ("ownership: selected workflow loses planning without Superpowers", P, "        if workflow is None:\n            owners", "        if True:\n            owners"),
    ("ownership: testing and debugging left to Superpowers although it is off", P, 'owners[step] = skill if superpowers else "agent, under governance/RULES.md"', "owners[step] = skill"),
    ("ownership: Superpowers loses testing and debugging although it is on", P, "skill if superpowers else", "skill if False else"),
    ("ownership: Superpowers loses planning although it is on", P, "    if not superpowers:\n", "    if True:\n"),
    ("ownership: steps of a selected workflow given to others", P, "{**OWNERS[workflow], **UAG}", "{**OWNERS[None], **UAG}"),
    ("ownership: command ignores that Superpowers is off", P, 'ownership(selected, profile["superpowers"])', "ownership(selected)"),
    ("ownership: command ignores the selected workflow", P, 'ownership(selected, profile["superpowers"])', 'ownership(None, profile["superpowers"])'),
    ("detect: components put into the root", ID, "components.setdefault(path.parent.as_posix(), [])", 'components.setdefault(".", [])'),
    ("detect: component named by its top folder", ID, "components.setdefault(path.parent.as_posix(), [])", "components.setdefault(path.parts[0], [])"),
    ("detect: component of the wrong kind", ID, '.append({"kind": kind, "marker"', '.append({"kind": "Node.js", "marker"'),
    ("detect: second marker of a component lost", ID, 'components.setdefault(path.parent.as_posix(), []).append({"kind": kind, "marker": path.as_posix()})', 'components[path.parent.as_posix()] = [{"kind": kind, "marker": path.as_posix()}]'),
    ("detect: ignored folder taken for a component", ID, '"--others", "--exclude-standard")', '"--others")'),
    ("detect: installed dependency taken for a component", ID, " and not set(Path(n).parts) & set(ti.LEFT_OUT)", ""),
    ("detect: component not named", UD, '    for root, markers in found["components"].items():\n', "    for root, markers in ():\n"),
    ("detect: manifest of a component not named", UD, """f"{m['kind']} ({m['marker']})" for m in markers""", """f"{m['kind']}" for m in markers"""),
    ("detect: several components not called mixed", UD, 'if len(found["components"]) > 1 or len(found["languages"]) > 1:', 'if len(found["languages"]) > 1:'),
    ("detect: several languages not called mixed", UD, 'if len(found["components"]) > 1 or len(found["languages"]) > 1:', 'if len(found["components"]) > 1:'),
    ("detect: every layout called mixed", UD, 'if len(found["components"]) > 1 or len(found["languages"]) > 1:', "if True:"),
    ("detect: support for several components promised", UD, "Detection does not establish runner compatibility or monorepo support. ", "Runner compatibility and monorepo support are established. "),
    ("detect: test runners called confirmed", UD, "These are candidate checks, not confirmed runners.", "These runners are confirmed."),
    ("status: upstream that is not needed called selected", US, 'selection = "SELECTED" if ident in needed else "NOT_SELECTED"', 'selection = "SELECTED"'),
    ("status: needed upstream not called selected", US, 'selection = "SELECTED" if ident in needed else "NOT_SELECTED"', 'selection = "NOT_SELECTED"'),
    ("status: selection claimed without a profile", US, 'selection, reason = "UNKNOWN", "No valid', 'selection, reason = "NOT_SELECTED", "No valid'),
    ("status: damaged setup called valid", US, 'if problems[0][0] == "E_NOT_INSTALLED" else "INVALID"', 'if problems[0][0] == "E_NOT_INSTALLED" else "VALID"'),
    ("status: missing setup called damaged", US, '"NOT_INSTALLED" if problems[0][0] == "E_NOT_INSTALLED" else "INVALID"', '"INVALID"'),
    ("status: problems left out", US, "for code, detail in problems],\n", "for code, detail in ()],\n"),
    ("status: Superpowers called selected although it is off", US, '"MANUAL_SELECTED" if profile["superpowers"] else', '"MANUAL_SELECTED" if True else'),
    ("status: Superpowers not called selected although it is on", US, '"MANUAL_SELECTED" if profile["superpowers"] else', '"MANUAL_SELECTED" if False else'),
    ("status: workflow called selected although it is not", US, 'if workflows[ident] in profile["specification_workflows"] else', "if True else"),
    ("status: selected workflow not called selected", US, 'if workflows[ident] in profile["specification_workflows"] else', "if False else"),
    ("status: manual option not named as one", US, 'selection, reason = "MANUAL_OPTIONAL", manual[ident]', 'selection, reason = "NOT_SELECTED", manual[ident]'),
    ("status: instructions called a selected check", US, 'selection = "INSTRUCTIONS_ONLY" if profile is not None', 'selection = "SELECTED" if profile is not None'),
    ("status: instructions claimed without an installation", US, '"INSTRUCTIONS_ONLY" if profile is not None else "NOT_CONFIGURED"', '"INSTRUCTIONS_ONLY"'),
    ("status: link taken for a tool", US, '"LINK_UNINSPECTED" if path.is_symlink() else', '"LINK_UNINSPECTED" if False else'),
    ("status: any entry taken for a tool", US, '"PRESENT_UNVERIFIED" if path.is_dir() else', '"PRESENT_UNVERIFIED" if path.exists() else'),
    ("status: unexpected entry called missing", US, '"UNEXPECTED_ENTRY" if path.exists() else "MISSING")', '"MISSING")'),
    ("status: missing upstream called present", US, '"UNEXPECTED_ENTRY" if path.exists() else "MISSING")', '"UNEXPECTED_ENTRY" if path.exists() else "PRESENT_UNVERIFIED")'),
    ("status: presence in the cache called verified", US, '"PRESENT_UNVERIFIED" if', '"VERIFIED" if'),
    ("status: cache contents verified instead of listed", US, '"PRESENT_UNVERIFIED" if path.is_dir()', '"PRESENT_UNVERIFIED" if not ti.missing(args.cache, ident)'),
    ("status: cache created", US, "        path = args.cache / ident\n", "        path = args.cache / ident\n        args.cache.mkdir(parents=True, exist_ok=True)\n"),
    ("status: runtime called passed in JSON", US, '"runtime": "NOT_RUN"})', '"runtime": "PASS"})'),
    ("status: availability claimed in JSON", US, '"runtime_availability": "NOT_CHECKED"', '"runtime_availability": "AVAILABLE"'),
    ("status: an upstream left out", US, 'sorted(upstreams.load_all()["upstreams"].items()):', 'sorted(upstreams.load_all()["upstreams"].items())[1:]:'),
    ("status: wrong pin", US, "{key: entry[key] for key in", '{key: "latest" for key in'),
    ("status: text hides the selection", US, "{tool['selection']} | {tool['cache']}", "SELECTED | {tool['cache']}"),
    ("status: text hides the cache", US, "{tool['selection']} | {tool['cache']}", "{tool['selection']} | PRESENT_UNVERIFIED"),
    ("status: runtime called passed as text", US, """| {tool['runtime']}")""", '| PASS")'),
    ("status: text hides the setup", US, 'print(f"Setup: {setup}")', 'print("Setup: VALID")'),
    ("status: text hides the problems", US, "        for code, detail in problems:\n            print", "        for code, detail in ():\n            print"),
    ("status: availability claimed as text", US, "Runtime availability: NOT_CHECKED.", "Runtime availability: CHECKED."),
    ("verify: broken setup not noticed", UC, "        raise Refused(*problem)\n    return workflow", "        if problem[0] != \"E_DRIFT\":\n            raise Refused(*problem)\n    return workflow"),
    ("verify: failure not the worst", UC, 'WORST = ("FAIL", "BLOCKED", "INCONCLUSIVE")', 'WORST = ("INCONCLUSIVE", "BLOCKED", "FAIL")'),
    ("verify: unknown exit code passes", UC, 'VERDICTS.get(done.returncode, "BLOCKED")', 'VERDICTS.get(done.returncode, "PASS")'),
    ("verify: checks that did not run not named", UC, "    if left:\n", "    if False:\n"),
    ("verify: verdict on the checks hides a problem", UR, "        coverage = overall\n", '        coverage = "PASS"\n'),
    ("verify: verdict on the checks passes without a check", UR, '        coverage = "NOT_RUN"\n', '        coverage = "PASS"\n'),
    ("verify: verdict on the checks hides what was left out", UR, '    elif left or ("NOT_APPLICABLE" in found', '    elif ("NOT_APPLICABLE" in found'),
    ("verify: verdict on the checks hides what did not apply", UR, 'left or ("NOT_APPLICABLE" in found and "PASS" in found):', "left:"),
    ("verify: verdict on the checks passes although none applied", UR, 'elif found and all(v == "NOT_APPLICABLE" for v in found):', "elif False:"),
    ("verify: missing required test does not decide", UR, "[*found, *([required[0]] if required else [])]", "found"),
    ("verify: JSON without the required tests", UR, '"required_tests": comparison}', '"required_tests": None}'),
    ("verify: JSON calls the required tests passed", UR, '{"verdict": required[0], ', '{"verdict": "PASS", '),
    ("verify: JSON does not say why the required tests failed", UR, '"summary": required[1], ', '"summary": "", '),
    ("verify: JSON does not name the missing required tests", UR, '"details": required[2]}', '"details": []}'),
    ("verify: blank lines at the end hide the reason", UR, "lines = output.rstrip().splitlines()", "lines = output.splitlines()"),
    ("verify: shortened output not said", UR, "not args.verbose and len(lines) > 12", "False"),
    ("verify: unusable framework not blocked", UR, '(2 if exc.args[0] == "E_FRAMEWORK" else 1)', "1"),
    ("verify: JSON calls a blocked run failed", UR, '"verdict": "BLOCKED" if code == 2 else "FAIL"', '"verdict": "FAIL"'),
    ("verify: unselected check ignored", UC, "if unknown := set(args.only or ()) - set(selected) - kinds:", "if unknown := set():"),
    ("verify: claims left out", UC, 'for claim in sorted((project / "claims").glob("*.json")):', "for claim in ():"),
    ("fetch: everything fetched again", UC, "absent = [name for name in needed if ti.missing(args.cache, name)]", "absent = needed"),
    ("Phase 4: added control not noticed", V4, "for n in (*tracked, *added) if n", "for n in tracked if n"),
    ("Phase 4: any fault log accepted", V4, "[] if good else", "[] if True else"),
    ("Phase 4: record without its log accepted", V4, 'if result["check"] != "fault_injection" or result["status"] != "PASS":', "if True:"),
    ("Phase 4: wrong guide accepted", V4, "[o for o in options if o not in helps[name]]", "[]"),
    ("Phase 4: changed file mode not noticed", V4, "(path.stat().st_mode, vp.sha256_file(path))", "vp.sha256_file(path)"),
    ("faults of a changed test not chosen", FI, "if {f[1][0], *(f\"tests/{m.split('.')[0]}.py\" for m in f[1][1].split())} & changed]", "if {f[1][0]} & changed]"),
    ("fetch: outdated vulnerability database kept", UC, "        if state != trivy_database.OK:", "        if state == trivy_database.MISSING:"),
    ("command: foreign file replaced", UC, "    if (target.exists() or target.is_symlink()) and not ours or", "    if"),
    ("launcher: exit code lost", UL, '"--project", str(PROJECT)] + sys.argv[1:]).returncode', '"--project", str(PROJECT)] + sys.argv[1:]).returncode * 0'),
    ("launcher: missing framework passes", UL, "file=sys.stderr)\n        return 2", "file=sys.stderr)\n        return 0"),
    ("launcher: no JSON without the framework", UL, "        if sys.argv[1:2] in", "        if False and sys.argv[1:2] in"),
    ("launcher: missing framework passes in JSON", UL, '"verdict": "BLOCKED"', '"verdict": "PASS"'),
    ("launcher: missing framework succeeds with JSON", UL, "indent=2))\n            return 2", "indent=2))\n            return 0"),
    ("agent files: line endings changed by a merge", UA, "            before = raw(existing)\n", "            before = read(existing)\n"),
    ("agent files: separator not remembered", UA, 'entries[path]["separator"] = (separators or {}).get(path, "\\n\\n")', 'entries[path]["separator"] = "\\n\\n"'),
    ("agent files: selection ignored", UA, "unwanted = {path for name, path in AGENTS.items() if agents is not None and name not in agents}", "unwanted = set()"),
    # Phase 5 audit
    ("files: link on the way followed", SF, "DIRECTORY = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW", "DIRECTORY = os.O_RDONLY | os.O_DIRECTORY"),
    ("files: hard link accepted", SF, "            if state.st_nlink != 1 + own:", "            if False:"),
    ("files: exchanged directory not noticed", SF, "            if not os.path.sameopenfile(now, self.fd):", "            if False:"),
    ("files: existing temporary file used", SF, "os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW", "os.O_WRONLY | os.O_CREAT"),
    ("files: another content replaced", SF, "        if expected is not ANY and now != expected:", "        if False:"),
    ("files: change just before the replacement ignored", SF, "            if self._expect(name, before) is None:", "            if before is None:"),
    ("files: mode lost", SF, "        if mode is None and before is not None:", "        if False:"),
    ("files: private content readable for a moment", SF, "                    os.fchmod(fd, mode)  # before", "                    pass  # before"),
    ("report: foreign file replaced", SF, "                if not is_report(before, schema):", "                if False:"),
    ("report: outside the project", SF, '    if ".." in path.parts or not path.name:', "    if not path.name:"),
    ("report: written into .git", SF, '    if ".git" in path.parts:', "    if False:"),
    ("report: any XML taken for ours", SF, "        return bool(SCRUBBED.search(data))", "        return True"),
    ("report: directories left after a crash", SF, "        if not self.published:", "        if False:"),
    ("setup: hard-linked destination planned", (IN[0], AU + "H1Tests"), ".stat().st_nlink > 1]", ".stat().st_nlink > 9]"),
    ("setup: another file in the kept state removed", (IN[0], AU + "H2Tests"), "    safe_files.remove_empty(container(project), [name])\n", "    __import__('shutil').rmtree(container(project))\n"),
    ("setup: directory of the owner removed", (IN[0], AU + "M2Tests"), "    ours = own_directories(lock[\"setup\"]) if lock else set()\n", "    ours = parents(changes)\n"),
    ("setup: earlier setting forgotten", (IN[0], AU + "M2Tests"), "HOME_BEFORE: before[HOME] if installed(project) is None else before[HOME_BEFORE]}", "HOME_BEFORE: []}"),
    ("claims: accepted from the records alone", (G[0], RR + "ForgedEvidenceTests"), "    problems, blocked, notes = fresh(project, claim_path, cache, running)\n", "    problems, blocked, notes = [], [], []\n"),
    ("claims: what cannot run again accepted", (G[0], RR + "UnsupportedEvidenceTests"), "\"BLOCKED\" if blocked else \"ACCEPTED\"", "\"ACCEPTED\""),
    ("claims: records alone exit 0", (G[0], "test_completion_gate.RecordTests"), "\"BLOCKED\": 2, \"CONSISTENT\": 3}", "\"BLOCKED\": 2, \"CONSISTENT\": 0}"),
    ("claims: unittest started from the project", (G[0], RR + "ForgedEvidenceTests"), "    command = test_integrity.isolated_python(test_integrity.framework_python(project), \"unittest\", *arguments)\n", "    command = [sys.executable, \"-B\", \"-m\", \"unittest\", *arguments]\n"),
    ("claims: interpreter of the project recorded", (G[0], "test_completion_gate.RecordTests"), "and program.resolve() != Path(secure_start.trusted()).resolve():", "and False:"),
    ("claims: claimed counts of the new report not compared", (G[0], "test_completion_gate"), "    differing += [f\"{k}=", "    differing += [] and [f\"{k}="),
    ("runner: project first on the import path", IR, "    runner = load(argv[0], trusted)\n    sys.path.insert(0, os.getcwd())", "    sys.path.insert(0, os.getcwd())\n    runner = load(argv[0], trusted)"),
    ("runner: origin not checked", IR, "        if not file or not inside(file, trusted) or inside(file, [os.getcwd()]):", "        if False:"),
    ("runner: foreign tests run", IR, "    return f\"E_TEST_ORIGIN: these", "    return None and f\"E_TEST_ORIGIN: these"),
    ("runner: safe path not demanded", IR, "    if not sys.flags.safe_path or ", "    if "),
    ("tests: missing required test ignored", (I[0], RR + "RequiredTestTests"), "            problems += missed\n", ""),
    ("tests: unreadable requirements ignored", (I[0], RR + "RequiredTestTests"), "        raise ValueError(f\"requirements.json cannot be read, so", "        return {}\n        raise ValueError(f\"requirements.json cannot be read, so"),
    ("tests: part of a name is enough", (I[0], RR + "RequiredTestTests"), "f\".{n.replace('::', '.')}\".endswith(f\".{name}\")", "n.replace('::', '.').endswith(name)"),
    ("tests: focused Mocha tests not refused", I, "\"--forbid-only\", \"--forbidOnly\", ", ""),
    ("tests: Mocha dry run allowed", I, ", \"--no-dry-run\", \"--no-dryRun\")", ")"),
    ("tests: refused focus is only blocked", I, "\"ERR_MOCHA_FORBIDDEN_EXCLUSIVITY\" in output", "False"),
    ("tests: the project file decides what dotnet test does", I, "run(\"dotnet\", \"test\", assembly,", "run(\"dotnet\", \"test\", \"--no-restore\","),
    ("tests: assembly outside the project accepted", I, " or not assembly.resolve().is_relative_to(run.work):", ":"),
    ("tests: interpreter of the project used", I, "    python = python.resolve() if (python.parent.resolve() / python.name).is_relative_to(project) else python  # the folder may be named through a link\n    if python.resolve().is_relative_to(project):", "    if False:"),
    ("tests: node of the project used", I, "    if Path(os.path.abspath(node)).is_relative_to(run.source):", "    if False:"),
    ("traceability: blocked evidence is traced", T, "\"BLOCKED\" if all(code == \"E_BLOCKED\" for code, _ in problems)", "\"TRACED\" if all(code == \"E_BLOCKED\" for code, _ in problems)"),
    ("verify: required tests not compared", (UC[0], RR + "VerifyRequiredTests"), "        required = required_tests(project, profile, selected, done, reports)\n", "        required = None\n"),
    ("verify: rejected claim covers its tests", (UC[0], RR + "VerifyRequiredTests"), "            if done[name][0] == \"PASS\":", "            if True:"),
    ("CI: claim not run again", (CC[0], RR + "UnsupportedEvidenceTests"), "            check.step(f\"{name}, run again\", code, log)", "            check.step(f\"{name}, run again\", 0, log)"),
    ("CI: missing check passes a claim", (CC[0], RR + "UnsupportedEvidenceTests"), "check.step(f\"{name}, run again\", 2, \"BLOCKED:", "check.step(f\"{name}, run again\", 0, \"BLOCKED:"),
    ("files: left-over name not recognized", SF, "        own = sum(", "        own = 0 * sum("),
    ("files: every temporary file taken for its own", SF, "rf\"\\.uag-{re.escape(owner)}-[0-9a-f]{{8}}\"", "r\"\\.uag-.*\""),
    ("setup: setting removed before it is written", (IN[0], RR + "KilledTests"), "        steps = [[\"--replace-all\", name, values[0]], *([\"--add\", name, v] for v in values[1:])] if values else [[\"--unset-all\", name]]\n",
     "        steps = [[\"--unset-all\", name], *([\"--add\", name, v] for v in values)]\n"),
    ("setup: settings not verified before the kept state goes", (IN[0], RR + "KilledTests"), "    return found + [f\"the setting {key}\" for", "    return found + [] and [f\"the setting {key}\" for"),
    ("setup: changed setting overwritten or left out", (IN[0], RR + "KilledTests"), "        if now == \"other\":\n            lines.append(f\"CONFLICT the setting", "        if now == \"other\":\n            lines.append(f\"keep the setting"),
    ("setup: left-over temporary files stay", (IN[0], RR + "KilledTests"), "    remove_leftovers(project, name, state)\n    for path", "    for path"),
    ("setup: two actions at once", IN, "            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)\n", "            pass\n"),
    ("setup: copies of an action that never began stay", IN, "        clear_unbegun(project)\n        carry_out(", "        carry_out("),
    ("setup: incomplete kept state used", (IN[0], AU + "M2Tests"), 'and state["digest"] == digest(state) and state["files"]:', "and True:"),
    ("setup: action begun after an interrupted one", (IN[0], AU + "M2Tests"), '    if kept_states(project, "open"):', "    if False:"),
    ("setup: kept state gone although not everything is back", (IN[0], AU + "M2Tests"), '        restore(project, name, state)\n        if wrong',
     "        try:\n            restore(project, name, state)\n        except OSError:\n            discard(project, name, state)\n            raise\n        if wrong"),
    ("setup: mode of a removed file not brought back", (IN[0], AU + "M2Tests"), 'entry["mode"] if entry["after"] is None else None)', "None)"),
    ("setup: invalid existing profile adopted", (IN[0], AU + "M5Tests"), "        lines += [f\"CONFLICT {PROFILE}: it cannot be used", "        [f\"CONFLICT {PROFILE}: it cannot be used"),
    ("hook: directory of the owner removed", (J[0], AU + "H2HookTests"), "    if MADE in data.decode(", "    if True or MADE in data.decode("),
    ("hook: foreign configuration replaced", (J[0], AU + "H2HookTests"), "    if hooks != [HOOK_ID]:", "    if False:"),
    ("hook: foreign report replaced", (J[0], AU + "H2HookTests"), "    if last is not None and not safe_files.is_report(last):", "    if False:"),
    ("tests: skipped test passes", (I[0], AU + "H3Tests"), '                if result == "skipped" and name not in allowed:', "                if False:"),
    ("tests: expected failure passes", (I[0], AU + "H3Tests"), '                elif result == "expected failure":', "                elif False:"),
    ("tests: required test allowed to be skipped", (I[0], AU + "H3Tests"), "if reason.strip()} - required", "if reason.strip()}"),
    ("tests: skip without a reason allowed", (I[0], AU + "H3Tests"), ".items() if reason.strip()} - required", ".items()} - required"),
    ("tests: run without a passed test is OK", R, '"OK" if seen["ok"] else', '"OK" if outcomes else'),
    ("claims: any command is evidence", (G[0], "test_completion_gate.RecordTests"), '    if not PYTHON.fullmatch(Path(words[0]).name):', "    if False:"),
    ("claims: observation accepted", (G[0], "test_completion_gate.RecordTests"), '            problems.append(("E_OBSERVATION", f"{ref}: {exc}"))', "            str(exc)"),
    ("claims: fresh result not compared", (G[0], AU + "H4Tests"), "    if code == 0 and not differing and (outcomes or form in test_results.REPORT_FORMATS):", "    if True:"),
    ("claims: foreign record replaced", (G[0], AU + "M1RecordTests"), '            assert earlier["schema"] == SCHEMA\n        except (ValueError, KeyError, TypeError, AssertionError):', "            pass\n        except ():"),
    ("claims: passing red run accepted", (G[0], AU + "M4Tests"), '    if type(record.get("exit_code")) is not int or record["exit_code"] == 0:', "    if False:"),
    ("claims: impossible times accepted", (G[0], AU + "M4Tests"), "    if started is None or finished is None or started > finished:", "    if False:"),
    ("log: repeated test accepted", (G[0], AU + "M3Tests"), "if n > 1):\n        found.append(f\"listed more", "if False):\n        found.append(f\"listed more"),
    ("log: several summaries accepted", (G[0], AU + "M3Tests"), "if len(ran) > 1 else []", "if False else []"),
    ("gate: missing job conclusion accepted", (CR[0], AU + "H5Tests"), '        elif conclusion not in ("success", "failure"):', "        elif False:"),
    ("gate: two jobs for a check accepted", (CR[0], AU + "H5Tests"), "            if len(conclusion) > 1:", "            if False:"),
    ("gate: one conclusion for all mixed with single ones", (CR[0], AU + "H5Tests"), '    if strange or "*" in jobs and len(jobs) > 1:', "    if strange:"),
    ("gate: tests that did not pass not named", (CR[0], AU + "M3Tests"), '    if (parsed["verdict"] == "OK") != (step["exit_code"] == 0):', "    if False:"),
    ("verdict: last of several jobs counts", (CV[0], AU + "H5HostedTests"), "jobs.setdefault(name[1], []).append(job[\"conclusion\"] if done", "jobs.setdefault(name[1], [])[:] = [\"success\"]; (job[\"conclusion\"] if done"),
    ("ci: job named twice on the command line", (CV[0], AU + "H5Tests"), "    jobs = safe_documents.parse(text.encode(\"utf-8\"))", "    jobs = json.loads(text)"),
    ("registry: version not compared", (V[0], AU + "M6Tests"), "        if wrong:\n            errors", "        if False:\n            errors"),
    ("registry: commit not compared", (V[0], AU + "M6Tests"), "        if commits != {commit}:", "        if False:"),
    ("registry: license not compared", (V[0], AU + "M6Tests"), '        if entry.get("license_spdx") != pin.get("license"):', "        if False:"),
    ("start: not isolated", (SS, ST + "HostileProjectTests"), "    if sys.flags.isolated and sys.flags.no_site and wanted == sys.executable and not followed:", "    if True:"),
    ("start: start-up files of the environment run", (SS, ST + "HostileProjectTests"), "    if sys.flags.isolated and sys.flags.no_site and wanted == sys.executable and not followed:", "    if sys.flags.isolated:"),
    ("start: caller's Python variables passed on", (SS, ST + "HostileProjectTests.test_the_recorded_command_gets_no_module_path_of_the_caller"), '        del os.environ[name]', "        pass"),
    ("start: environment of the project kept", (SS, ST + "StartTests"), "return os.path.realpath(program) if os.path.commonpath([folder, project]) == project else program", "return program"),
    ("start: a program imports first", (G[0], ST + "HostileProjectTests"), "    secure_start.isolate()\n", "    pass\n"),
    ("start: a tool started without isolation", (UC[0], ST + "EntryPointTests"), '[*secure_start.python(), str(SCRIPTS / f"{name}.py")', '[sys.executable, str(SCRIPTS / f"{name}.py")'),
    ("start: modules beside the launcher loaded", (UL[0], ST + "LauncherTests"), 'if __name__ == "__main__":\n    if not', 'if __name__ == "none":\n    if not'),
    ("start: command for all projects not isolated", (UC[0], ST + "LauncherTests"), "exec python3 -I -S {", "exec python3 {"),
    ("start: interpreter taken from a variable", (SS, "test_local_hook.HookTests.test_an_interpreter_that_a_variable_names_is_never_installed"), 'return actual if actual and os.path.realpath(sys.executable or "") != actual else sys.executable', "return sys.executable"),
    ("start: named interpreter passed on", (SS, ST + "StartTests"), "    return name in FOLLOWED or name", "    return name"),
    ("start: named interpreter accepted without proof", (SS, ST + "StartTests"), "    if followed and not running():", "    if False:"),
    ("start: modules beside a link loaded", (SS, ST + "StartTests"), "    folder = os.path.dirname(os.path.realpath(__file__))\n    program", "    folder = os.path.dirname(os.path.abspath(__file__))\n    program"),
    ("start: a program loads what lies beside its link", (G[0], ST + "StartTests"), "os.path.dirname(os.path.realpath(__file__))", "os.path.dirname(os.path.abspath(__file__))"),
    ("start: launcher follows a named interpreter", (UL[0], ST + "LauncherTests"), '    if followed or python != sys.executable or not (', "    if not ("),
    ("start: command for all projects keeps the variables", (UC[0], ST + "LauncherTests"), """unset {" ".join(secure_start.FOLLOWED)}""", "true"),
    ("start: a program writes its cache into the checkout", ("scripts/ci.py", NO_CACHE), "    sys.dont_write_bytecode = True  # a cache", "    pass  # a cache"),
    ("start: a verifier writes caches", (SS, NO_CACHE), "    sys.dont_write_bytecode = True  # nothing", "    pass  # nothing"),
    ("workflow: a step starts a program without isolation", WS, f"python3 -I -S -B -c '{START}' framework/scripts/ci.py plan", f"python3 -S -B -c '{START}' framework/scripts/ci.py plan"),
    ("workflow: a step leaves out the folder of the program", WS, f"{START}' framework/scripts/ci.py gate",
     f"{START.replace('sys.path.insert(0, os.path.dirname(program)); ', '')}' framework/scripts/ci.py gate"),
    ("workflow: a step writes a cache", WS, f"-I -S -B -c '{START}' framework/scripts/ci.py prepare", f"-I -S -c '{START}' framework/scripts/ci.py prepare"),
    ("start: linked folder hides that Python is the project's", ("scripts/test_integrity.py", ST + "StartTests"), "    python = python.resolve() if (python.parent.resolve() / python.name).is_relative_to(project) else python  # the folder may be named through a link\n    if python.resolve().is_relative_to(project):", "    if python.is_relative_to(project):"),
    ("CI: file of the candidate runs its tests", (CC[0], ST + "CiTests"), '    if command[:3] == ["python3", "-m", "unittest"]:', "    if False:"),
    ("hook: file of the project taken for pre-commit", (J[0], ST + "HookTests"), "data.replace(STARTS, ISOLATED)", "data"),
    ("hook: installed without isolation", J, "    isolate_hook(hook)\n    kept", "    kept"),
    ("hook: variables kept", (J[0], ST + "HookTests"), """f'unset {" ".join(secure_start.FOLLOWED)}; exec""", "f'exec"),
    ("hook: interpreter of a variable installed", J, "[python or secure_start.trusted(), *secure", "[python or sys.executable, *secure"),
    ("hook: Python of the project installed", J, "    if not outside(project, secure_start.trusted()):", "    if False:"),
    ("hook: another Python not noticed", J, "    if not outside(project, python) or os.path.realpath(python) != os.path.realpath(secure_start.trusted()):", "    if False:"),
    ("hook: changeable link to Python not noticed", J, "    if not outside(project, python) or os", "    if os"),
    ("hook: altered configuration not noticed", J, "    if data not in [", "    if False and data not in ["),
    ("hook: Python of pre-commit not looked at", J, '    if not outside(project, cache / "ENF-14/venv/bin/python"):', "    if False:"),
    ("hook: altered hook not noticed", J, "    if hook.read_bytes() != fresh_hook(cache):", "    if False:"),
    ("hook: status without a comparison", J, "    if not cache:\n        print", "    if False:\n        print"),
    ("profile: empty selection of tests accepted", (X[0], AU + "M5Tests"), '    if "testing" in profile and not', "    if False and not"),
    ("added: any id accepted", XD, 'if not ID.fullmatch(entry["id"]):', "if False:"),
    ("added: any address accepted", XD, 'if not URL.fullmatch(entry["url"]):', "if False:"),
    ("added: dots in an address lead elsewhere", XD, r"(?!\.{1,2}(?:/|\Z))", ""),
    ("added: repository of a built-in one taken", XD, 'core.normalize_url(entry["url"]) in urls or ', ""),
    ("added: name of a built-in one taken", XD, ' or entry["name"].strip().casefold() in names', ""),
    ("added: package of a built-in one pinned again", XD, 'if not wrong and (pin["kind"], pin.get("package")) in packages:', "if False:"),
    ("added: release archive of a built-in one pinned again", XD, 'if not wrong and "archive" in pin and any(', "if False and any("),
    ("added: any group accepted", XD, 'if entry["category"] not in core.EXPECTED_COUNTS:', "if False:"),
    ("added: any status accepted", XD, "if entry[field] not in allowed:", "if False:"),
    ("added: unknown field of an entry accepted", XD, "for name in safe_documents.unknown_fields(entry, ENTRY)]", "for name in ()]"),
    ("added: unknown field of a pin accepted", XD, "for name in safe_documents.unknown_fields(pin, shape)]", "for name in ()]"),
    ("added: unknown field of the registry accepted", XD, 'for name in data if name not in ("schema", "description", "integrations")]', "for name in ()]"),
    ("added: schema not looked at", XD, 'data.get("schema") != SCHEMA or ', ""),
    ("added: text of several lines accepted", XD, "if not entry[f].isprintable()]", "if False]"),
    ("added: evidence path may leave the repository", XD, '(not all(map(inside, entry["evidence"])))', "False"),
    ("added: assessment not checked", XD, "    core._check_assessments(entry, label, add)", "    pass"),
    ("added: pinned before it is assessed", XD, '    if entry["not_yet_assessed"]:', "    if False:"),
    ("added: configured without a pin", XD, 'if entry["integration_status"] in core.STAGES[core.STAGES.index("CONFIGURED"):]:', "if False:"),
    ("added: pinned with an unreviewed license", XD, 'if entry["license_status"] != "REVIEWED" or', "if False or"),
    ("added: two with the same id, repository or name", XD, "sorted(Counter(values).items()) if n > 1]", "sorted(Counter(values).items()) if n > 2]"),
    ("added: README not needed", XD, "if not readme.strip():", "if False:"),
    ("added: inexact pin accepted", XP, "and not re.fullmatch(values[name], pin[name])]", "and False]"),
    ("added: archive without a hash", XP, ' or not re.fullmatch(r"[0-9a-f]{64}", pin["archive"]["sha256"]):', ":"),
    ("added: archive from any address", XP, 'elif not ARCHIVE.fullmatch(pin["archive"]["url"]) or', "elif"),
    ("added: no file to compare a copy by", XP, 'if not pin["files"]:', "if False:"),
    ("added: file outside the upstream accepted", XP, "if not inside(name) or not re", "if not re"),
    ("added: locked runtime not looked at", XP, '    if pin["kind"] in RUNTIME:\n        found', "    if False:\n        found"),
    ("added: Python runtime of another version", XP, 'return [] if wheels.get(pin["package"]) == pin["version"] else', "return [] if True else"),
    ("added: Node.js runtime of another version", XP, 'found = [] if (main.get("version"), main.get("integrity")) == (pin["version"], pin["integrity"]) else', "found = [] if True else"),
    ("added: another npm package under the pinned name", XP, """if not str(main.get("resolved")).startswith(f"{NPM_REGISTRY}{pin['package']}/-/"):""", "if False:"),
    ("added: npm dependency without a strong hash", XP, 'and re.fullmatch(VALUES["integrity"], str(meta.get("integrity"))) and', 'and str(meta.get("integrity")).startswith("sha512-") and'),
    ("added: npm dependency from elsewhere", XP, ' and str(meta.get("resolved")).startswith(NPM_REGISTRY))]', ")]"),
    ("added: npm link accepted", XP, ' and not meta.get("link")', ""),
    ("added: status without evidence", XC, "lambda code, message: found.append((code, message))", "lambda code, message: None"),
    ("added: evidence counts for another definition", XC, 'if record is not None and record.get("definition") != now]', "if False]"),
    ("added: pin not part of the definition", XC, '"license_spdx", "pin")}', '"license_spdx")}'),
    ("added: license not part of the definition", XC, '"category", "license_spdx", "pin")}', '"category", "pin")}'),
    ("added: locked runtime not part of the definition", XC, "json.dumps([what, runtime], sort_keys=True)", "json.dumps([what, {}], sort_keys=True)"),
    ("added: fetched although an entry is refused", XU, "    if found := definitions(data, root):\n", "    if False:\n"),
    ("added: fetched without being named", XU, 'chosen = [name for name in wanted if entries[name]["pin"]]', 'chosen = [name for name in entries if entries[name]["pin"]]'),
    ("added: evidence for an altered or missing copy", XU, "    if any(results.values()) or any(failed.values()):", "    if False:"),
    ("added: evidence beyond CONFIGURED", XU, 'last = min(core.STAGES.index(entry["integration_status"]), core.STAGES.index("CONFIGURED"))', 'last = core.STAGES.index(entry["integration_status"])'),
    ("added: cache inside the repository", XU, "if cache.is_relative_to(root):", "if False:"),
    ("added: copied file not reported", XU, "return 1 if copied else 0", "return 0"),
    ("added: unreadable registry taken for an empty one", XL, '        raise core.RegistryUnreadable(f"{REGISTRY}: {exc}") from None', '        return {"schema": SCHEMA, "integrations": []}'),
    ("added: check ignores what it found", XL, "    if found := problems(data, root):", "    if False:"),
    ("added: list leaves out the added ones", XL, 'for e in data["integrations"]]\n    return [{', "for e in ()]\n    return [{"),
    ("added: list calls an added one built in", XB, 'found += [("added", e,', 'found += [("built-in", e,'),
    ("added: registry not checked in CI", XI, '        check.script("added integrations", "integration_registry.py", "check", "--root", check.candidate)\n', ""),
]


def make_copy(destination):
    """Copy the repository. Phase 0 evidence is left out; later evidence is kept, because the
    registry's claims cite it and the registry tests judge those claims."""
    phase0_evidence = ROOT / "verification" / "evidence" / "phase-0"

    def ignore(directory, names):
        skipped = {name for name in names if name == "__pycache__"}
        return skipped | ({"phase-0"} if Path(directory) / "phase-0" == phase0_evidence else set())

    shutil.copytree(ROOT, destination, ignore=ignore)


def run_tests(copy, module):
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    return subprocess.run(
        [sys.executable, "-B", "-m", "unittest", *module.split()],
        cwd=copy / "tests", capture_output=True, text=True, timeout=300, env=env,
    )


def judge(result):
    """True if an assertion failed, False if no test noticed, else why there is no conclusion."""
    if result.returncode == 0:
        return False  # nothing failed
    failed = re.search(r"^FAILED \((.*)\)$", result.stderr, re.M)
    if not failed or not re.search(r"^Ran [1-9]\d* tests?", result.stderr, re.M):
        return "tests did not run"
    if "errors=" in failed[1]:
        return "crashes the code instead of disabling a check"
    return "failures=" in failed[1]


def inject(number, fault, tmp):
    """Return (outcome, label). Outcome is True, False or a reason it is inconclusive."""
    label, (target, module), original, replacement = fault
    copy = Path(tmp) / f"fault-{number}"
    make_copy(copy)
    path = copy / target
    source = path.read_text(encoding="utf-8")
    if source.count(original) != 1:
        return f"matches {source.count(original)} places", label
    mutated = source.replace(original, replacement)
    try:
        if target.endswith(".py"):  # the shell in a workflow is checked by test_fault_inject.py
            compile(mutated, target, "exec")
    except SyntaxError as exc:
        return f"does not compile: {exc.msg}", label
    path.write_text(mutated, encoding="utf-8")
    outcome = judge(run_tests(copy, module))
    shutil.rmtree(copy, ignore_errors=True)  # hundreds of copies would fill a small temporary directory
    return outcome, label


def since(commit, root=ROOT):
    """The faults whose file or test module is not as at the commit."""
    def names(*args):
        return subprocess.run(["git", *args], cwd=root, check=True, capture_output=True, text=True).stdout.split("\0")
    changed = {*names("diff", "--no-renames", "--name-only", "-z", commit, "--"), *names("ls-files", "--others", "--exclude-standard", "-z")}
    return [f for f in FAULTS if {f[1][0], *(f"tests/{m.split('.')[0]}.py" for m in f[1][1].split())} & changed]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--since", metavar="COMMIT")
    args = parser.parse_args(argv)
    chosen = since(args.since) if args.since else FAULTS
    with tempfile.TemporaryDirectory() as tmp:
        clean = Path(tmp) / "clean"
        make_copy(clean)
        modules = list(dict.fromkeys([V[1], H[1], C[1], E[1], F[1], *(fault[1][1] for fault in chosen)]))
        with ThreadPoolExecutor(max_workers=os.cpu_count() or 2) as pool:
            for module, baseline in zip(modules, pool.map(lambda name: run_tests(clean, name), modules)):
                if baseline.returncode != 0:
                    print(f"INCONCLUSIVE: {module} fails without any fault\n{baseline.stderr}")
                    return 2
            outcomes = list(pool.map(lambda item: inject(*item, tmp), enumerate(chosen)))

        detected = inconclusive = 0
        for outcome, label in outcomes:
            if not isinstance(outcome, bool):
                print(f"INCONCLUSIVE: fault '{label}' {outcome}")
                inconclusive += 1
                continue
            detected += outcome
            print(f"{'detected' if outcome else 'MISSED  '}  {label}")
        if inconclusive:
            return 2
        print(f"DETECTED {detected}/{len(chosen)} injected faults")
        if args.since:
            print(f"NOT RUN: {len(FAULTS) - len(chosen)} faults, because their files and tests are as at {args.since}")
        return 0 if detected == len(chosen) else 1


if __name__ == "__main__":
    sys.exit(main())
