#!/usr/bin/env python3
"""Repeat the checks affected by the dependency remediation of 2026-12-30 and record the results.

    python3 scripts/verify_remediation.py --cache DIR

The checks are those of the phase verifiers, unmodified, on the current files. Two are added here: that the
evidence of earlier phases and the samples' old records are untouched and only authorized files differ, and what Trivy still finds in this
repository. The record goes to a directory of its own; no earlier evidence is written. It names the digest
of the files it was made from. It is not a phase verification and replaces none.

Exit codes: 0 every check passed, 1 one did not, 2 the run could not start.
"""
import argparse
import json
import re
import shutil
import sys
import tempfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import upstreams
import validate_inventory
import verify_phase0 as vp
import verify_phase1b as p1b
import verify_phase2a as p2a
import verify_phase2b as p2b
import verify_phase3b as p3b
from verify_phase1a import Context, Steps, registry_entries

ROOT = Path(__file__).resolve().parent.parent
EVIDENCE = "verification/evidence/remediation-2026-12-30"
PHASES = {"1B": p1b, "2A": p2a, "2B": p2b, "3B": p3b}
REPEATED = {
    "1B": ("research_recorded", "upstream_pins", "openspec_workflow", "workflow_profile", "missing_upstream",
           "offline_exposure", "install_uninstall", "licensing"),
    "2A": ("stryker_js", "completion_claims", "testing_profile"),
    "2B": ("research_recorded", "upstream_pins", "testcontainers", "infrastructure_failures", "completion_claims", "testing_profile", "licensing"),
    "3B": ("research_recorded", "upstream_pins", "act", "trivy", "remediation", "licensing"),
}
STAGES = {
    "GOV-06": {"RESEARCHED": ["1B research_recorded"], "PLANNED": ["1B research_recorded", "1B workflow_profile"], "CONFIGURED": ["1B upstream_pins"],
               "INTEGRATED": ["1B openspec_workflow", "1B install_uninstall", "1B offline_exposure"]},
    "TEST-12": {"RESEARCHED": ["2B research_recorded"], "PLANNED": ["2B research_recorded", "2B testing_profile"], "CONFIGURED": ["2B upstream_pins"],
                "INTEGRATED": ["2B testcontainers", "2B completion_claims", "2B infrastructure_failures"]},
}
SAMPLE, SERVICE = "examples/test-integrity/javascript", "examples/integration-validation/service"
KEPT = (*(f"verification/evidence/phase-{p}" for p in ("0", "1a", "1b", "2a", "2b", "3a")), "examples/openspec-demo",
        *(f"{SAMPLE}/records/{kind}-PARCEL-1{end}" for kind in ("tests", "mutation") for end in (".json", ".log", ".report.json")),
        *(f"{SERVICE}/records/containers-STOCK-1{end}" for end in (".json", ".log", ".report.json")))
REMEDIATED = ("01-ai-governance/integrations/openspec/runtime/package-lock.json", f"{SAMPLE}/package-lock.json")
FINDING = re.compile(r"^  E_VULNERABILITY: (\S+): (\S+) (HIGH|CRITICAL) (\S+?)(?:, |$)", re.M)


def earlier_evidence(ctx):
    steps = Steps(ctx)
    steps.command("git diff --quiet <Phase 3A merge> -- evidence of Phases 0 to 3A, the OpenSpec sample, the old records",
                  vp.run(ctx.root, "git", "diff", "--quiet", p3b.PHASE3A_MERGE, "--", *KEPT), 0)
    added = vp.git(ctx.root, "ls-files", "--others", "--", *KEPT[:6]).split()
    steps.need(not added, f"files added to the evidence of an earlier phase: {added}")
    steps.problems += p3b.file_problems(ctx.root, p3b.authorized(ctx.root))
    merged = {e["id"]: e for e in json.loads(vp.git(ctx.root, "show", f"{p3b.PHASE3A_MERGE}:{vp.REGISTRY}"))["repositories"]}
    for label, entry in registry_entries(ctx.root).items():
        if label not in p3b.INTEGRATED:
            steps.problems += p3b.entry_problems(label, entry, merged[label], p3b.authorized(ctx.root))
    return steps.outcome("compare the files and registry entries of earlier phases with the Phase 3A merge and the authorized changes",
                         authorized_files=len(p3b.authorized(ctx.root)["files"]))


def findings(output):
    """What Trivy's adapter printed: a list of (target, advisory, severity, package)."""
    return FINDING.findall(output)


def remaining_findings(ctx):
    """PASS means: everything was assessed, no High or Critical finding is left, and only the approved exceptions were used."""
    steps, project = Steps(ctx), ctx.tmp / "repository"
    vp.git(ctx.root, "clone", "--quiet", "--no-checkout", str(ctx.root), str(project))
    for name in vp.project_files(ctx.root):
        if (ctx.root / name).is_file():
            (project / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ctx.root / name, project / name, follow_symlinks=False)
    report = project / "records/remediation.json"
    result = vp.run(ctx.root, sys.executable, "-B", "scripts/supply_chain.py", "run", "--project", str(project),
                    "--report", "records/remediation.json", "--cache", str(ctx.cache))
    if result.returncode not in (0, 1) or not report.is_file():
        raise RuntimeError(f"supply_chain.py exited {result.returncode}: {result.stdout[:300]}")
    left, first = findings(result.stdout), result.stdout.splitlines()[0]
    approved = validate_inventory.load(ctx.root / "uag-profile.json")["supply_chain"]
    steps.need("unassessed=0" in first and f"excepted={len(approved['exceptions'])}" in first and result.returncode == 0, first)
    steps.need(len(left) == sum(int(n) for n in re.findall(r"(?:critical|high)=(\d+)", first)), "a finding was not read from the output")
    steps.need(not left, f"{len(left)} High or Critical findings are open")
    assessed = {name for scan in json.loads(report.read_text(encoding="utf-8"))["scans"] for name in scan["assessed"]}
    wanted = {*REMEDIATED, *(f"{image} wolfi" for image in approved["images"])}
    steps.need(wanted <= assessed, f"not assessed: {sorted(wanted - assessed)}")
    return steps.outcome("python3 scripts/supply_chain.py run on a copy of this repository", result=first,
                         supply_chain_exit_code=result.returncode, open_findings=[" ".join(f) for f in left],
                         exceptions=[{k: e[k] for k in ("id", "target", "package", "version", "controls", "expires")} for e in approved["exceptions"]],
                         database=json.loads(report.read_text(encoding="utf-8"))["database"])


OWN = {"earlier_evidence": earlier_evidence, "remaining_findings": remaining_findings}


def digest(root):
    """The files, without this evidence and that of the running phase, which a later run writes anew."""
    return p1b.digest_of({n: vp.sha256_file(root / n) if (root / n).is_file() else "ABSENT" for n in vp.project_files(root)
                          if not n.startswith((f"{EVIDENCE}/", f"{p3b.EVIDENCE}/"))})


def run_all(root, cache):
    jobs = [(phase, name) for phase, names in REPEATED.items() for name in names] + [("-", name) for name in OWN]

    def one(job):
        phase, name = job
        with tempfile.TemporaryDirectory(prefix="uag-remediation-") as tmp:
            ctx = (PHASES[phase].Context if phase in PHASES else Context)(root, cache, tmp)
            check = PHASES[phase].CHECKS[name] if phase in PHASES else OWN[name]
            result = vp.run_criteria([{"id": f"{phase} {name}", "task": "", "check": name, "description": ""}],
                                     {name: lambda _: check(ctx)}, root)[0]
            result.pop("log", None)
            result = json.loads(ctx.redact(json.dumps(result)))
        print(f"{result['status']:8} {phase} {name}", flush=True)
        for problem in result["details"].get("problems", []):
            print(f"  {problem}")
        return {"check": f"{phase} {name}", **{k: result[k] for k in ("status", "command", "exit_code", "started_at", "details")}}
    alone = ("3B", "act")  # compares all of Docker's containers and volumes, so no other check may use Docker meanwhile
    first = one(alone)
    with ThreadPoolExecutor(max_workers=3) as pool:
        return [first, *pool.map(one, (job for job in jobs if job != alone))]


def stage_records(label, results, base, version):
    """One record for each registry step of an upstream. A step passes only if every check behind it passed."""
    status = {r["check"]: r["status"] for r in results}
    for stage, names in STAGES[label].items():
        passed = all(status.get(n) == "PASS" for n in names)
        yield stage, {"subject": label, "supports": stage, "command": "python3 scripts/verify_remediation.py --cache DIR",
                      **base, "exit_code": 0 if passed else 1, "status": "PASS" if passed else "FAIL", "version": version,
                      "checks": {n: status.get(n, "NOT_RUN") for n in names},
                      "scope": f"{label} after the change of 2026-12-30. Details are in {EVIDENCE}/record.json.",
                      "limitations": "Written by the verifier in this repository, which shares an author with the code."}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--cache", type=Path, required=True)
    args = parser.parse_args(argv)
    if args.cache.resolve().is_relative_to(ROOT) or not args.cache.is_dir():
        print("BLOCKED: give --cache DIR, a filled directory outside the repository", file=sys.stderr)
        return 2
    before, started = digest(ROOT), vp.now()
    results = run_all(ROOT, args.cache.resolve())
    if digest(ROOT) != before:
        results.append({"check": "- files_unchanged", "status": "FAIL", "command": None, "exit_code": 1, "started_at": vp.now(),
                        "details": {"problems": ["files changed while the checks ran"]}})
    base = {"commit": vp.git(ROOT, "rev-parse", "HEAD").strip(), "tree_digest": before, "timestamp": vp.now()}
    shutil.rmtree(ROOT / EVIDENCE, ignore_errors=True)
    (ROOT / EVIDENCE / "registry").mkdir(parents=True)
    for label, lock in (("GOV-06", "governance"), ("TEST-12", "live")):
        entry = upstreams.load_lock(group=lock)["upstreams"][label]
        for stage, record in stage_records(label, results, base, [entry["version"], entry["source_commit"], *entry.get("images", ())]):
            (ROOT / EVIDENCE / f"registry/{label}-{stage}.json").write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    record = {"schema_version": 1, "generator": "scripts/verify_remediation.py", "started_at": started, **base, "results": results,
              "summary": dict(Counter(r["status"] for r in results)),
              "scope": "The checks affected by the dependency remediation. Not a phase verification. "
                       "Excepted findings are not fixed: see the exceptions under remaining_findings.",
              "limitations": ["Verifier and code share an author; this is not independent verification.", "Evidence is not tamper-proof.",
                              "Trivy knows published advisories only."],
              "human_approval": None}
    (ROOT / EVIDENCE / "record.json").write_text(vp.redact(ROOT, json.dumps(record, indent=2)) + "\n", encoding="utf-8")
    print(record["summary"])
    valid = vp.run(ROOT, sys.executable, "-B", "scripts/validate_inventory.py")  # reads the records written above
    print(valid.stdout.splitlines()[0] if valid.stdout else valid.stderr)
    return 0 if valid.returncode == 0 and set(record["summary"]) == {"PASS"} else 1


if __name__ == "__main__":
    sys.exit(main())
