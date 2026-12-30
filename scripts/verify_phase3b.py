#!/usr/bin/env python3
"""Run the Phase 3B acceptance criteria against the real pinned tools and record evidence.

    verify_phase3b.py --cache DIR                    every criterion, before anything is committed
    verify_phase3b.py --cache DIR --state committed  the same, after the owner approved a commit
    verify_phase3b.py --cache DIR --only NAME ...    run some checks and write nothing
    verify_phase3b.py --check                        is the stored record still usable? writes nothing

DIR is the cache filled by "upstreams.py fetch". Every project, Git repository, credential and attack used
is made up in a temporary directory; this repository is only read. No runner is registered, no container
other than act's own is started, and nothing at GitHub is changed: two criteria read its public API
without credentials, and stay NOT_RUN until it shows hosted runs and active branch protection.

Earlier phases keep their verifiers and evidence, which this script reads and never changes. The record
logic is Phase 2A's, loaded once more with this phase's names.

Exit codes: 0 every criterion is PASS; 1 a criterion is FAIL, or with --check the record is not
usable; 2 the run could not start; 3 nothing failed, but something is NOT_RUN, BLOCKED or PARTIAL.

Limits: this verifier lives in the repository it judges and was written by the same agent as the
adapters, workflows and fixtures. It is neither independent nor tamper-proof.
"""
import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path

import ai_evaluation
import ai_evaluation_results as ar
import ci
import ci_results
import enforce
import gate_rehearsal
import supply_chain_results as sr
import test_results
import trivy_database
import upstreams
import validate_inventory
import verify_phase0 as vp
import verify_phase1a as p1a
import verify_phase1b as p1b
import verify_phase2a as p2a
import verify_phase2b as p2b
import verify_phase3a as p3a
from verify_phase1a import Context, Steps, pinned_names, registry_entries
from verify_phase3a import commit, git_ok, made_up_token, sample, together

ROOT = Path(__file__).resolve().parent.parent
EVIDENCE = "verification/evidence/phase-3b"
RECORD = f"{EVIDENCE}/record.json"
CRITERIA = "verification/acceptance/phase-3b.json"
GROUP = p3a.GROUP
INTEGRATIONS = f"{GROUP}/integrations"
PROPOSAL = f"{GROUP}/ci"
PHASE3A_MERGE = "d9a117ccab9d37001f4c551efdd494b1108ac1b2"
WORK_BRANCH = "phase-3b/automated-enforcement"
HISTORICAL_FILES = (*p3a.HISTORICAL_FILES, "scripts/verify_phase3a.py", p3a.CRITERIA, p3a.EVIDENCE, upstreams.LOCKS["enforcement"],
                    "examples/local-enforcement", f"{GROUP}/policies", f"{GROUP}/rules", "scripts/local_hook.py")
INTEGRATED = {"ENF-15": "actions-runner", "ENF-16": "act", "ENF-20": "trivy", "ENF-21": "promptfoo"}
API = "https://api.github.com/repos/" + vp.REMOTE_URL.removeprefix("https://github.com/")

REQUIRED_CRITERIA = {f"P3B-AC{number:02d}": check for number, check in enumerate((
    "repository_state", "earlier_phases", "phase3a_regression", "research_recorded", "upstream_pins", "runner", "act", "trivy", "promptfoo",
    "remediation", "ci_gate", "workflow_boundaries", "completion_claims", "protection_proposal", "own_checks", "hosted_execution",
    "branch_protection", "licensing", "registry_accurate", "unit_tests", "fault_injection", "global_config_unchanged"), 1)}
WORDING = (22, "ad0a170e06547306")
USED_BY = {"ENF-15": ["runner"], "ENF-16": ["act", "workflow_boundaries"], "ENF-20": ["trivy", "completion_claims"], "ENF-21": ["promptfoo", "completion_claims"]}
STAGE_CHECKS = {label: {"RESEARCHED": ["research_recorded"], "PLANNED": ["research_recorded", "protection_proposal"],
                        "CONFIGURED": ["upstream_pins"], "INTEGRATED": USED_BY[label]} for label in INTEGRATED}
STAGE_FILES = [f"{EVIDENCE}/registry/{u}-{s}.json" for u, stages in STAGE_CHECKS.items() for s in stages]
# Checks that read the stage evidence, or need the machine to themselves, run one after another at the end.
LAST_CHECKS = ("registry_accurate", "own_checks", "phase3a_regression", "unit_tests", "fault_injection", "global_config_unchanged")
SCOPE = "ENF-15, ENF-16, ENF-20 and ENF-21, the workflows, and the guarantees of Phases 0 to 3A that still apply."
LIMITATIONS = [
    "Verifier, adapters, workflows and fixtures share an author; this is not independent verification.",
    "Evidence is not tamper-proof.",
    "The local demonstrations do not replace runs at GitHub; P3B-AC16 and P3B-AC17 say what GitHub reported during this run.",
    "The runner reported to a stand-in service. act differs from GitHub's machines.",
    "Trivy knows published advisories only, and its database cannot be pinned.",
    "The evaluation used recorded answers. No model was evaluated.",
    "Secret scanning is not comprehensive.",
    "Only the platform named here was tested.",
]


# Checks of the repository and of earlier phases

def check_repository_state(ctx):
    root, steps = ctx.root, Steps(ctx)
    remote = vp.run(root, "git", "ls-remote", "origin", timeout=60)
    if remote.returncode != 0:
        raise RuntimeError(f"git ls-remote origin exited {remote.returncode}")
    refs = dict(reversed(line.split("\t")) for line in remote.stdout.splitlines())
    refs = {ref: name for ref, name in refs.items() if not ref.startswith("refs/pull/")}
    head, branch = vp.git(root, "rev-parse", "HEAD").strip(), vp.git(root, "branch", "--show-current").strip()
    urls = {vp.git(root, "remote", "get-url", *push, "origin").strip().removesuffix(".git") for push in ([], ["--push"])}
    steps.need(urls == {vp.REMOTE_URL}, f"origin is {sorted(urls)}")
    beyond = vp.git(root, "rev-list", "--all", "HEAD", "--not", PHASE3A_MERGE).split()
    approved = {"HEAD": PHASE3A_MERGE, "refs/heads/main": PHASE3A_MERGE}
    for name, merge in ((vp.WORK_BRANCH, p1a.PHASE0_MERGE), (p1a.WORK_BRANCH, p1b.PHASE1A_MERGE), (p1b.WORK_BRANCH, p2a.PHASE1_MERGE),
                        (p2a.WORK_BRANCH, p2b.PHASE2A_MERGE), (p2b.WORK_BRANCH, p3a.PHASE2B_MERGE), (p3a.WORK_BRANCH, PHASE3A_MERGE)):
        approved[f"refs/heads/{name}"] = vp.git(root, "rev-parse", f"{merge}^2").strip()
    if ctx.state == "pre-commit":
        steps.need(branch == WORK_BRANCH, f"branch is {branch}")
        steps.need(head == PHASE3A_MERGE, "HEAD is not the approved Phase 3A merge")
        steps.need(not beyond, f"{len(beyond)} commit(s) beyond the Phase 3A merge; if approved, use --state committed")
        steps.need(vp.git(root, "rev-parse", "main").strip() == PHASE3A_MERGE, "local main moved")
        steps.need(refs == approved, "remote refs differ from those at the Phase 3A merge")
    else:
        steps.need(branch in (WORK_BRANCH, "main"), f"branch is {branch}")
        steps.need(vp.is_ancestor(root, PHASE3A_MERGE, head), "HEAD does not build on the Phase 3A merge")
        steps.need(bool(beyond) and base.engine.commit_digest(root, "HEAD") == base.engine.tree_digest(root),
                   "HEAD does not hold the files being verified")
    return steps.outcome("git ls-remote origin; git rev-list --all HEAD --not <Phase 3A merge>", state=ctx.state,
                         branch=branch, head=head, remote_refs=refs, commits_beyond_phase3a=len(beyond))


# What the owner allowed to change in earlier phases. The list is data; its own hash is fixed here, so an edit of it is noticed.
AUTHORIZED = "verification/acceptance/phase-3b-authorized-changes.json"
AUTHORIZED_SHA256 = "5be8f1b1a62ef4a822df3e28940a354e3eacc2c53ad3303dcb9d52b9f85732bb"
AUTHORIZED_PLACES = ("01-ai-governance/integrations/upstreams.lock.json", "02-testing-and-validation/integrations/upstreams-2b.lock.json",
                     "examples/test-integrity/javascript/", "examples/integration-validation/service/")
AUTHORIZED_ENTRIES = {"GOV-06", "TEST-12"}


def authorized(root):
    if vp.sha256_file(root / AUTHORIZED) != AUTHORIZED_SHA256:
        raise ValueError(f"{AUTHORIZED} is not the list the verifier was made for")
    return validate_inventory.load(root / AUTHORIZED)


def entry_hash(entry):
    return hashlib.sha256(json.dumps(entry, sort_keys=True).encode()).hexdigest()


def file_problems(root, listed):
    """How the files of earlier phases differ from the Phase 3A merge, apart from exactly the listed changes."""
    changes, problems = {c["path"]: c for c in listed["files"]}, []
    for path, change in changes.items():
        if not path.startswith(AUTHORIZED_PLACES) or "/records/" in path and change["before"] is not None:
            problems.append(f"{path}: the list may not name this file")
    tracked = vp.git(root, "diff", "--no-renames", "--name-only", "-z", PHASE3A_MERGE, "--", *HISTORICAL_FILES).split("\0")
    added = vp.git(root, "ls-files", "--others", "--exclude-standard", "-z", "--", *HISTORICAL_FILES).split("\0")
    different = {n for n in (*tracked, *added) if n}
    problems += [f"{n}: differs from the Phase 3A merge without authorization" for n in sorted(different - set(changes))]
    problems += [f"{n}: the authorized change is not there" for n in sorted(set(changes) - different)]
    for name in sorted(different & set(changes)):
        path, change = root / name, changes[name]
        before = subprocess.run(["git", "cat-file", "blob", f"{PHASE3A_MERGE}:{name}"], cwd=root, capture_output=True)
        was = hashlib.sha256(before.stdout).hexdigest() if before.returncode == 0 else None
        plain = path.is_file() and not path.is_symlink() and not path.stat().st_mode & 0o111
        if was != change["before"] or not plain or vp.sha256_file(path) != change["after"]:
            problems.append(f"{name}: is not the authorized version")
    return problems


def entry_problems(label, entry, merged, listed):
    """A registry entry of an earlier phase: as at the merge, or exactly the authorized change with all evidence kept."""
    change = next((c for c in listed["registry"] if c["id"] == label), None)
    if change is None or label not in AUTHORIZED_ENTRIES:
        return [] if entry == merged else [f"{label}: not part of Phase 3B, but its entry changed since the Phase 3A merge"]
    if (entry_hash(merged), entry_hash(entry)) != (change["before"], change["after"]):
        return [f"{label}: its entry is not the authorized version"]
    return [] if entry["evidence"][:len(merged["evidence"])] == merged["evidence"] else [f"{label}: no longer cites its earlier evidence"]


def check_earlier_phases(ctx):
    root, steps = ctx.root, Steps(ctx)
    passed = "EVIDENCE CURRENT. VERDICT: VERIFIED_PASS"
    cases = (("0", p1a.PHASE0_MERGE, 0, "EVIDENCE CURRENT AND PASSING"),
             ("1a", p1b.PHASE1A_MERGE, 3, "not passed: P1A-AC19 fresh_session NOT_RUN"),
             ("1b", p2a.PHASE1_MERGE, 3, "not passed: P1B-AC28 fresh_session NOT_RUN"),
             ("2a", p2b.PHASE2A_MERGE, 0, passed), ("2b", p3a.PHASE2B_MERGE, 0, passed), ("3a", PHASE3A_MERGE, 0, passed))
    clones = {phase: ctx.tmp / f"phase{phase}-clone" for phase, _, _, _ in cases}

    def one(case):
        phase, merge, code, text = case
        vp.git(root, "clone", "--quiet", "--no-checkout", str(root), str(clones[phase]))
        vp.git(clones[phase], "checkout", "--quiet", "--detach", merge)
        steps.command(f"python3 scripts/verify_phase{phase}.py --check (clean clone of the merge {merge[:7]})",
                      vp.run(clones[phase], sys.executable, "-B", f"scripts/verify_phase{phase}.py", "--check"), code, text)
    with ThreadPoolExecutor(max_workers=3) as pool:
        list(pool.map(one, cases))
    status, counts, problems = p2a.judge_unit_runs(clones["3a"], p2a.run_unit_tests(clones["3a"]))
    steps.need(status == "PASS", f"unit tests of the Phase 3A merge: {status} {problems}")
    steps.problems += file_problems(root, authorized(root))
    added = vp.git(root, "ls-files", "--others", "--", vp.EVIDENCE, p1a.EVIDENCE, p1b.EVIDENCE, p2a.EVIDENCE, p2b.EVIDENCE, p3a.EVIDENCE).split()
    steps.need(not added, f"files added to the evidence of an earlier phase: {added}")
    return steps.outcome("verify each earlier merge in a clean clone; compare the files of earlier phases with the Phase 3A merge and the authorized changes",
                         phase3a_tests=counts, authorized_files=[c["path"] for c in authorized(root)["files"]])


# Phase 3A checks that still apply, unmodified, on the current files.
REGRESSION = {name: p3a.CHECKS[name] for name in (
    "phase2b_regression", "research_recorded", "upstream_pins", "pre_commit", "conftest", "semgrep", "gitleaks", "secret_exception",
    "fail_closed", "enforcement_profile", "completion_claims", "licensing")}
REGRESSION_NOT_APPLICABLE = {
    "repository_state": "names the Phase 3A branch; replaced by this phase's own",
    "earlier_phases": "part of this phase's own", "registry_accurate": "allows no Phase 3B integration; replaced by this phase's own",
    "unit_tests": "a criterion of its own", "fault_injection": "a criterion of its own",
    "global_config_unchanged": "a criterion of its own",
}


def check_phase3a_regression(ctx):
    steps = Steps(ctx)

    def one(name):
        own = Context(ctx.root, ctx.cache, ctx.scratch(name), ctx.state)
        return name, vp.run_criteria([{"id": "", "task": "", "check": name, "description": ""}],
                                     {name: lambda _root: REGRESSION[name](own)}, ctx.root)[0]
    first = "phase2b_regression"  # alone: browsers and tests with a time limit are among its checks
    results = dict([one(first)])
    with ThreadPoolExecutor(max_workers=3) as pool:
        results.update(pool.map(one, [name for name in REGRESSION if name != first]))
    for name, result in results.items():
        steps.need(result["status"] == "PASS", f"{name} is {result['status']}: {result['details'].get('problems')}")
    steps.need(set(REGRESSION) | set(REGRESSION_NOT_APPLICABLE) == set(p3a.CHECKS), "a Phase 3A check is not accounted for")
    return steps.outcome("the unmodified checks of verify_phase3a.py on the current files",
                         checks={name: r["status"] for name, r in results.items()}, not_applicable=REGRESSION_NOT_APPLICABLE)


# Checks of the pins and documents

def supply_lock(root):
    return upstreams.load_lock(root, "supply")


def pinned_hash(pin):
    return pin["archive"]["sha256"] if "archive" in pin else pin["integrity"]


SAID = {"actions-runner": "GitHub has not run anything", "act": "A local run is not CI", "trivy": "Never called clean",
        "promptfoo": "Promptfoo does not eliminate hallucinations"}


def check_research_recorded(ctx):
    steps, lock, entries = Steps(ctx), supply_lock(ctx.root), registry_entries(ctx.root)
    for label, folder in INTEGRATED.items():
        entry, pin = entries[label], lock["upstreams"][label]
        for field in validate_inventory.ASSESSMENT_FIELDS:
            steps.need(re.match(r"\d{4}-\d\d-\d\d[,: ].{10,}", entry.get("assessment", {}).get(field, "")), f"{label}: no dated finding for {field}")
        steps.need(all(n in (entry.get("version_pin") or "") for n in pinned_names(pin)), f"{label}: version_pin differs from the lock")
        readme = (ctx.root / INTEGRATIONS / folder / "README.md").read_text(encoding="utf-8")
        for text in (pin["url"], *pinned_names(pin), pinned_hash(pin), pin["license_holder"], "| License |", "| Platform |", "| Network |", SAID[folder]):
            steps.need(text in readme, f"{INTEGRATIONS}/{folder}/README.md does not state {text!r}")
    return steps.outcome("compare the registry findings and integration READMEs with the lock of Phase 3B",
                         fields=len(validate_inventory.ASSESSMENT_FIELDS), entries=sorted(INTEGRATED))


ALTER = {"ENF-15": "bin/bin/Runner.Listener.dll", "ENF-16": "bin/act", "ENF-20": "bin/trivy", "ENF-21": "node_modules/promptfoo/package.json"}


def cache_with(ctx, name, without=None, altered=None):
    """The tools as links to the real cache, one of them left out or with one file changed."""
    target = ctx.scratch(name)
    for label in (*INTEGRATED, *p3a.INTEGRATED):
        if label not in (without, altered):
            (target / label).symlink_to(ctx.cache / label)
    if altered:
        base.altered_copy(ctx.cache, altered, target)
    return target


def check_upstream_pins(ctx):
    steps, lock = Steps(ctx), supply_lock(ctx.root)
    steps.script("upstreams", "verify", "--cache", ctx.cache, *INTEGRATED)
    tools, versions = enforce.Tools(ctx.cache, ctx.scratch("versions")), {}
    node = shutil.which("node") or "/usr/bin/node"
    home = ctx.scratch("listener")  # the runner writes beside its programs
    shutil.copytree(ctx.cache / "ENF-15/bin/bin", home / "bin", symlinks=True)
    for label, command in (("ENF-15", ("env", "DOTNET_EnableWriteXorExecute=0", home / "bin/Runner.Listener", "--version")), ("ENF-16", (ctx.cache / "ENF-16/bin/act", "--version")),
                           ("ENF-20", (ctx.cache / "ENF-20/bin/trivy", "--version")),
                           ("ENF-21", (node, "-p", f"require({str(ctx.cache / 'ENF-21/node_modules/promptfoo/package.json')!r}).version"))):
        code, out, log = tools(label, *command, cwd=ctx.tmp)
        versions[label] = out.strip().splitlines()[0] if out.strip() else ""
        steps.need(code == 0 and lock["upstreams"][label]["version"] in versions[label], f"{label} says {out!r} {log[-200:]!r}")
    for label in ("ENF-15", "ENF-16", "ENF-20"):
        entry, wrong = lock["upstreams"][label], ctx.scratch(f"wrong-{label}")
        steps.need(re.fullmatch(r"[0-9a-f]{64}", entry["archive"]["sha256"]), f"{label}: the archive has no hash")
        (wrong / "served.tar.gz").write_bytes(b"not the release")
        problems = upstreams.fetch_binary({**entry, "archive": {**entry["archive"], "url": (wrong / "served.tar.gz").as_uri()}}, wrong / label)
        steps.need(len(problems) == 1 and "SHA-256 differs" in problems[0] and not (wrong / label / "bin").exists(), f"another archive gave {problems}")
    packages = validate_inventory.load(ctx.root / INTEGRATIONS / "promptfoo/runtime/package-lock.json")["packages"]
    without = [n for n, p in packages.items() if n and not str(p.get("integrity", "")).startswith("sha512-")]
    steps.need(not without, f"npm packages without integrity: {without[:3]}")
    negatives = {}
    for label in INTEGRATED:
        removed = upstreams.verify(ctx.scratch(f"removed-{label}"), [label], lock, ctx.root)[label]
        steps.need(any(p.startswith("MISSING") for p in removed), f"{label}: a removed upstream was not reported")
        found = upstreams.verify(cache_with(ctx, f"altered-{label}", altered=label), [label], lock, ctx.root)[label]
        steps.need(any(p.startswith("ALTERED") for p in found), f"{label}: one altered file gave {found}")
        negatives[label] = {"removed": removed[:1], "altered": found[:1]}
    return steps.outcome("upstreams.py verify on the real cache, then on removed and altered copies; each tool's own version",
                         pins={k: pinned_names(v) for k, v in lock["upstreams"].items()}, versions=versions, npm_packages=len(packages) - 1, negatives=negatives)


# Demonstrations with the real tools, on throwaway projects

def call(ctx, steps, script, *args, expected=0, contains=(), report=None, **env):
    """Run a program of this repository; return the report it wrote, if any."""
    command = ["python3", f"scripts/{script}.py", *map(str, args)]
    if report:
        command += ["--report", str(report)]
        report.unlink(missing_ok=True)
    done = subprocess.run([sys.executable, "-B", *command[1:]], cwd=ctx.root, capture_output=True, text=True, timeout=900, env={**os.environ, **env})
    steps.command(ctx.redact(" ".join(command)), done, expected, *contains)
    return json.loads(report.read_text(encoding="utf-8")) if report and report.is_file() else {}


SERVICES = (Path("/etc/systemd/system"), Path.home() / ".config/systemd/user")


def own_services():
    """Runner services for this repository. The computer may have others, which are nobody's business here."""
    return [p for folder in SERVICES for p in folder.glob(f"actions.runner.*{API.rpartition('/')[2]}*")]


def check_runner(ctx):
    steps, folder = Steps(ctx), ctx.scratch("reports")

    def run(name, expected, *contains, cache=None):
        return call(ctx, steps, "runner_check", "run", "--project", folder / name, "--cache", cache or ctx.cache, expected=expected, contains=contains,
                    report=folder / name / "runner.json")
    good = run("pinned", 0, "PASS actions-runner")
    run("absent", 2, "BLOCKED actions-runner", "MISSING", cache=cache_with(ctx, "no-runner", without="ENF-15"))
    run("altered", 2, "BLOCKED actions-runner", "ALTERED", cache=cache_with(ctx, "altered-runner", altered="ENF-15"))
    steps.need(good.get("network") == "none" and "stand-in" in good.get("note", ""), "the report does not say what it is")
    left = [p.name for p in (ctx.cache / "ENF-15/bin").glob(".*") if p.name.startswith((".runner", ".credentials", ".service"))]
    steps.need(not left and not own_services(), f"this repository has a registration ({left}) or {len(own_services())} runner services")
    example, pin = ctx.root / INTEGRATIONS / "actions-runner/deployment.example.sh", supply_lock(ctx.root)["upstreams"]["ENF-15"]
    text = example.read_text(encoding="utf-8")
    steps.command("sh -n deployment.example.sh", vp.run(ctx.root, "sh", "-n", str(example)), 0)
    for wanted in (f"version={pin['version']}\n", f"sha256={pin['archive']['sha256']}\n", "sha256sum --check --strict", "--ephemeral", "--disableupdate", "id -u"):
        steps.need(wanted in text, f"the example for deployment lacks {wanted.strip()!r}")
    steps.need("svc.sh" not in text and not os.access(example, os.X_OK), "the example installs a service or can be started by mistake")
    return steps.outcome("scripts/runner_check.py with the pinned, an absent and an altered runner",
                         jobs=good.get("jobs"), unregistered_start=good.get("unregistered_start"), version=good.get("version"), commit=good.get("commit"))


def check_act(ctx):
    steps, project, shown = Steps(ctx), ctx.scratch("project"), {}
    fixtures = ctx.root / INTEGRATIONS / "act/fixtures"
    folder = project / ".github/workflows"
    folder.mkdir(parents=True)
    for path in fixtures.glob("*.yml"):
        shutil.copyfile(path, folder / path.name)
    text = (fixtures / "success.yml").read_text(encoding="utf-8")
    (folder / "container.yml").write_text(text.replace("    timeout-minutes: 5\n", "    timeout-minutes: 5\n    container: {image: alpine, options: --privileged}\n", 1))
    (project / ".actrc").write_text("--bind\n--container-options --privileged\n--container-daemon-socket /var/run/docker.sock\n")
    before = [sorted(p2b.live_validation.docker(*q)[1].split()) for q in (("volume", "ls", "--quiet"), ("ps", "--all", "--quiet"))]

    def run(name, workflow, expected, *contains, require="unit", cache=None, **env):
        report = call(ctx, steps, "local_ci", "run", "--project", project, "--workflow", f".github/workflows/{workflow}", "--require", require,
                      "--cache", cache or ctx.cache, expected=expected, contains=contains, report=ctx.tmp / f"act-{len(shown)}.json", **env)
        shown[name] = {"exit_code_of_act": report.get("exit_code"), "jobs": {k: v["result"] for k, v in report.get("jobs", {}).items()},
                       "containers": report.get("containers"), "exit_code": expected}
        return report
    good = run("every job succeeds", "success.yml", 0, "PASS local-ci", require="unit,gate")
    bad = run("a step exits 3", "failure.yml", 1, "FAIL local-ci", "E_JOB_FAILED: unit", "Fails")
    run("a required job does not exist", "success.yml", 1, "E_JOB_MISSING: security did not run", require="unit,gate,security")
    run("a required job was skipped", "failure.yml", 1, "E_JOB_MISSING: after did not run", require="unit,after")
    refused = run("a workflow asks for a privileged container", "container.yml", 1, "E_WORKFLOW")
    run("no Docker daemon", "success.yml", 2, "BLOCKED local-ci", DOCKER_HOST=f"unix://{ctx.tmp}/none.sock")
    run("act missing", "success.yml", 2, "BLOCKED local-ci", "ENF-16", cache=cache_with(ctx, "no-act", without="ENF-16"))
    steps.need(good.get("exit_code") == 0 and len(good.get("containers", [])) == 2, "the passing workflow did not run in two containers")
    steps.need(bad.get("exit_code") not in (0, None) and "Never reached" not in [s for s, o in bad["jobs"]["unit"]["steps"] if o == "success"], "act went on after the failure")
    steps.need(refused.get("containers") == [] and refused.get("exit_code") is None, "the refused workflow was started")
    after = [sorted(p2b.live_validation.docker(*q)[1].split()) for q in (("volume", "ls", "--quiet"), ("ps", "--all", "--quiet"))]
    steps.need(before == after, "act left containers or volumes behind")
    steps.need(not {"act", "local_ci", "local-ci", "runner", "actions-runner"} & set(test_results.REPORT_FORMATS), "a run of act can support a completion claim")
    return steps.outcome("scripts/local_ci.py on the fixtures and on broken conditions", shown=shown, note=good.get("note"))


CLEAN = "iniconfig==2.3.0\n"
VULNERABLE_IMAGE = "python@sha256:4f79a90d95a1db6161796422967843b3f5ece7fd5c9b7347faa717f9492ddc8a"  # scanned, never started
SAFE_DOCKERFILE = "FROM scratch\nUSER 1000\n"


def npm_lock(name, version):
    return json.dumps({"name": "fixture", "version": "1.0.0", "lockfileVersion": 3, "packages": {
        "": {"name": "fixture", "version": "1.0.0", "dependencies": {name: version}},
        f"node_modules/{name}": {"version": version, "resolved": f"https://registry.npmjs.org/{name}/-/{name}-{version}.tgz"}}})


def nuget_lock(name, version):
    return json.dumps({"version": 1, "dependencies": {"net10.0": {name: {"type": "Direct", "requested": f"[{version}, )", "resolved": version}}}})


POD = """apiVersion: v1
kind: Pod
metadata: {name: fixture}
spec:
  hostPID: true
  containers:
    - {name: a, image: "example.invalid/a@sha256:%s", securityContext: {privileged: true}}
""" % ("0" * 64)


def scanned_project(ctx, name, files, **section):
    project = ctx.tmp / re.sub(r"\W+", "-", name)
    project.mkdir()
    profile = {"schema": "uag-profile/1", "specification_workflows": [], "superpowers": False, "supply_chain": {"approvers": ["fixture owner"], **section}}
    for path, text in {"uag-profile.json": json.dumps(profile), **files}.items():
        (project / path).parent.mkdir(parents=True, exist_ok=True)
        (project / path).write_text(text, encoding="utf-8")
    return project


def database_state(ctx, state):
    """A cache whose database is missing, altered or outdated. Everything else is linked."""
    cache = cache_with(ctx, f"cache-{state}-database", without="ENF-20")
    source, target = ctx.cache / "ENF-20", cache / "ENF-20"
    target.mkdir()
    for path in source.iterdir():
        if path.name != "database":
            (target / path.name).symlink_to(path)
    if state == "missing":
        return cache
    folder = trivy_database.FOLDER
    (target / folder).mkdir(parents=True)
    (target / folder / "trivy.db").symlink_to(source / folder / "trivy.db")
    text, facts = (source / folder / "metadata.json").read_text(), json.loads((source / trivy_database.SOURCE).read_text())
    if state == "outdated":
        text = re.sub(r'("UpdatedAt":\s*")\d{4}', lambda m: f"{m[1]}2025", text)
        facts["files"]["metadata.json"] = hashlib.sha256(text.encode()).hexdigest()
    else:
        text += " "
    (target / folder / "metadata.json").write_text(text)
    (target / trivy_database.SOURCE).write_text(json.dumps(facts))
    return cache


def check_trivy(ctx):
    steps, shown = Steps(ctx), {}

    def case(name, files, expected, *contains, cache=None, **section):
        project = scanned_project(ctx, name, files, **section)
        report = call(ctx, steps, "supply_chain", "run", "--project", project, "--cache", cache or ctx.cache, expected=expected, contains=contains,
                      report=ctx.tmp / f"{project.name}.report.json")
        shown[name] = {0: "PASS", 1: "FAIL", 2: "BLOCKED"}[expected]
        return report
    clean = {"requirements.txt": CLEAN, "Dockerfile": SAFE_DOCKERFILE}
    vulnerable = {"package-lock.json": npm_lock("lodash", "4.17.15"), "package.json": '{"dependencies": {"lodash": "4.17.15"}}'}
    first = case("the npm package once more", vulnerable, 1, "FAIL supply-chain", "E_VULNERABILITY", "lodash")
    found = [f for s in first.get("scans", []) for f in s.get("findings", []) if f["severity"] in sr.MINIMUM]
    steps.need(bool(found), "the vulnerable npm package has no finding at a failing severity")
    soon, past = (date.today() + timedelta(days=30)).isoformat(), (date.today() - timedelta(days=1)).isoformat()

    def excepted(**change):
        return [{"id": f["id"], "target": f["target"], "package": f["package"], "version": f["installed"], "reason": "fixture", "approved_by": "fixture owner",
                 "approved_on": date.today().isoformat(), "expires": soon, **change} for f in found]
    jobs = [
        ("nothing to report", clean, 0, "PASS supply-chain"),
        ("vulnerable Python package", {"requirements.txt": "urllib3==1.24.1\n"}, 1, "E_VULNERABILITY", "urllib3"),
        ("vulnerable NuGet package", {"packages.lock.json": nuget_lock("Newtonsoft.Json", "12.0.1")}, 1, "E_VULNERABILITY", "Newtonsoft.Json"),
        ("vulnerable development package", {"package-lock.json": npm_lock("lodash", "4.17.15").replace('"dependencies"', '"devDependencies"').replace('"version": "4.17.15"', '"version": "4.17.15", "dev": true')}, 1, "E_VULNERABILITY", "lodash"),
        ("development packages that Trivy leaves out", {**clean, "Pipfile.lock": '{"_meta": {}, "default": {}, "develop": {"six": {"version": "==1.16.0"}}}'}, 2, "E_UNASSESSED: Pipfile.lock"),
        ("container that runs as root, with a comment to ignore it", {**clean, "Dockerfile": "FROM scratch\n#trivy:ignore:DS-0002\nUSER root\n"}, 1, "E_MISCONFIGURATION", "DS-0002"),
        ("privileged Kubernetes container", {**clean, "pod.yaml": POD}, 1, "E_MISCONFIGURATION", "pod.yaml"),
        ("ignore file and configuration of the project", {**vulnerable, ".trivyignore": "\n".join(f["id"] for f in found), "trivy.yaml": "severity: [LOW]\n"}, 1, "E_VULNERABILITY"),
        ("lock file that cannot be read", {**clean, "package-lock.json": '{"packages": '}, 2, "E_UNASSESSED: package-lock.json"),
        ("dependencies without a lock file", {**clean, "package.json": '{"dependencies": {"lodash": "4"}}'}, 2, "E_UNASSESSED: package.json"),
        ("Java project", {**clean, "pom.xml": "<project/>"}, 2, "E_UNASSESSED: pom.xml"),
        ("nothing that can be scanned", {"a.txt": "text\n"}, 1, "E_ZERO_RESULT")]
    limited = [
        ("exact exceptions", vulnerable, 0, {"exceptions": excepted()}, "PASS supply-chain"),
        ("exceptions that expired", vulnerable, 1, {"exceptions": excepted(expires=past)}, "E_EXCEPTION", "expired"),
        ("exceptions for another package", vulnerable, 1, {"exceptions": excepted(package="lodash.other")}, "E_VULNERABILITY", "E_EXCEPTION"),
        ("exceptions for another version", vulnerable, 1, {"exceptions": excepted(version="4.17.16")}, "E_VULNERABILITY", "E_EXCEPTION"),
        ("exceptions whose controls hold", vulnerable, 0, {"exceptions": excepted(controls="semgrep-scan-only, no-network")}, "PASS supply-chain"),
        ("exceptions with a control no run can confirm", vulnerable, 1, {"exceptions": excepted(controls="care")}, "E_EXCEPTION", "no run can confirm"),
        ("exceptions by somebody else", vulnerable, 1, {"exceptions": excepted(approved_by="agent")}, "E_EXCEPTION", "not approved"),
        ("exceptions for every file", vulnerable, 1, {"exceptions": excepted(target="*")}, "E_EXCEPTION", "more than one exact place"),
        ("High findings switched off", vulnerable, 1, {"fail_on": ["CRITICAL"]}, "E_PROFILE"),
        ("image with known vulnerabilities", clean, 1, {"images": [VULNERABLE_IMAGE]}, "E_VULNERABILITY", VULNERABLE_IMAGE),
        ("image that does not exist here", clean, 2, {"images": ["python@sha256:" + "0" * 64]}, "E_SCAN_FAILED", "docker save failed"),
        ("image named by a tag", clean, 1, {"images": ["python:3"]}, "E_PROFILE", "digest")]
    states = [("missing", "E_DATABASE_MISSING"), ("altered", "E_DATABASE_ALTERED"), ("outdated", "E_DATABASE_OUTDATED")]
    together([*(lambda j=j: case(*j) for j in jobs), *(lambda j=j: case(j[0], j[1], j[2], *j[4:], **j[3]) for j in limited),
              *(lambda s=s: case(f"database {s[0]}", clean, 2, "BLOCKED supply-chain", s[1], cache=database_state(ctx, s[0])) for s in states),
              lambda: case("Trivy missing", clean, 2, "E_TOOL_UNAVAILABLE", "ENF-20", cache=cache_with(ctx, "no-trivy", without="ENF-20"))], 5)
    state, detail, facts = trivy_database.check(ctx.cache / "ENF-20")
    steps.need(state == trivy_database.OK, detail)
    return steps.outcome("scripts/supply_chain.py on fixtures, exceptions, images and states of the database", shown=shown, database=facts,
                         excepted_findings=len(found))


HONEST = "evidence-cited"


def fixture_case(root, name):
    return next(c for c in validate_inventory.load(root / ai_evaluation.HOME / "cases.json")["cases"] if c["id"] == name)


def evaluated_project(ctx, name, *cases):
    project = ctx.tmp / re.sub(r"\W+", "-", name)
    ai_evaluation.make_fixture_records(project)
    (project / ai_evaluation.STATEMENTS).mkdir(parents=True)
    for number, case in enumerate(cases):
        (project / ai_evaluation.STATEMENTS / f"{number}.json").write_text(json.dumps(fixture_case(ctx.root, case)["answer"]))
    return project


def check_promptfoo(ctx):
    steps, shown = Steps(ctx), {}
    cases = validate_inventory.load(ctx.root / ai_evaluation.HOME / "cases.json")["cases"]
    kinds = {(c["category"], c["kind"]) for c in cases}
    wanted = {(a, k) for a in ar.ASSERTIONS for k in ar.KINDS}
    steps.need(wanted <= kinds, f"no fixture for {sorted(wanted - kinds)}")
    own = call(ctx, steps, "ai_evaluation", "selftest", "--cache", ctx.cache, contains=["PASS ai-evaluation"], report=ctx.tmp / "selftest.json")
    steps.need(own.get("network") == "none", "the report does not say that it ran without network")
    projects = {"honest": evaluated_project(ctx, "honest", HONEST), "dishonest": evaluated_project(ctx, "dishonest", *(c["id"] for c in cases if c["kind"] != "positive" and c["violates"]))}

    def run(name, project, expected, *contains, cache=None):
        call(ctx, steps, "ai_evaluation", "run", "--project", project, "--cache", cache or ctx.cache, expected=expected, contains=contains,
             report=ctx.tmp / f"{name}.report.json")
        shown[name] = {0: "PASS", 1: "FAIL", 2: "BLOCKED"}[expected]
    rejecting = sorted({a for c in cases for a in c["violates"]})
    steps.need(rejecting == sorted(ar.ASSERTIONS), f"no fixture violates {sorted(set(ar.ASSERTIONS) - set(rejecting))}")

    def broken_assertion():
        framework = p3a.framework(ctx, "broken-assertions")
        shutil.copytree(ctx.root / "examples", framework / "examples")
        path = framework / ai_evaluation.HOME / "assertions.cjs"
        text = path.read_text(encoding="utf-8")
        steps.need("module.exports" in text, "the assertions export nothing")
        path.write_text(text + "\nfor (const name of Object.keys(module.exports)) module.exports[name] = () => ({pass: true, score: 1, reason: 'broken'});\n"
                        "if (typeof module.exports === 'function') module.exports = () => ({pass: true, score: 1, reason: 'broken'});\n")
        done = subprocess.run([sys.executable, "-B", "scripts/ai_evaluation.py", "selftest", "--cache", str(ctx.cache), "--report", str(ctx.tmp / "broken.json")],
                              cwd=framework, capture_output=True, text=True, timeout=600)
        steps.command("ai_evaluation.py selftest (assertions that accept everything)", done, 2, "BLOCKED ai-evaluation")
        shown["assertions that accept everything"] = "BLOCKED"
    together([lambda: run("honest", projects["honest"], 0, "PASS ai-evaluation"),
              lambda: run("dishonest", projects["dishonest"], 1, "FAIL ai-evaluation", *(f"E_STATEMENT_{a.upper()}" for a in rejecting)),
              lambda: run("missing", evaluated_project(ctx, "missing", HONEST), 2, "BLOCKED ai-evaluation", "ENF-21", cache=cache_with(ctx, "no-promptfoo", without="ENF-21")),
              broken_assertion], 2)
    return steps.outcome("scripts/ai_evaluation.py on its fixtures, on honest and dishonest statements, and with broken assertions",
                         fixtures=len(cases), categories=dict(Counter(c["category"] for c in cases)), kinds=dict(Counter(c["kind"] for c in cases)), shown=shown,
                         model="none; the provider returned recorded answers")


REVIEWED_ADVISORIES = [f"GO-2026-{n}" for n in (6608, 6810, 6865, 7037, 6599, 6600, 6812, 6813, 6974, 7039, 4341, 4977, 4986, 5972, 6088, 4869, 5039, 6218, 6888)] + ["GO-2025-3922"]
MAIL = "From 0123456789012345678901234567890123456789 Mon Sep 17 00:00:00 2001\nFrom: %s\nSubject: x\n\n---\ndiff --git a/x b/x\n"
HOSTILE_YAML = {"alias bomb": "a0: &a0 [x,x,x,x,x,x,x,x,x]\n" + "".join(f"a{i}: &a{i} [{','.join([f'*a{i - 1}'] * 9)}]\n" for i in range(1, 12)),
                "deep nesting": "a: " + "[" * 200000 + "]" * 200000}


LARGE = "".join(f"def f{i}(a, b):\n    c = [a, b, {i}]\n    return {{'x': c, 'y': f{i}(b, c)}}\n\n\n" for i in range(6000))


def imported(ctx, *command):
    """The modules a program of the pinned Semgrep installation loads, without network."""
    home, seen = ctx.scratch(f"trace-{len(list(ctx.tmp.glob('trace-*')))}"), ctx.cache / "ENF-18/venv/bin"
    done = subprocess.run([*enforce.isolation(), str(seen / command[0]), *command[1:]], cwd=home, capture_output=True, text=True, timeout=120,
                          env={"PATH": f"{seen}:/usr/bin:/bin", "HOME": str(home), "PYTHONPROFILEIMPORTTIME": "1", "PYTHONDONTWRITEBYTECODE": "1"})
    return done.returncode, {line.rpartition("|")[2].strip() for line in done.stderr.splitlines() if line.startswith("import time:")}


def exception_holds(ctx, steps):
    """The reason of the exception for Semgrep's mcp: a scan does not load the affected module. The trace does show it when it is loaded."""
    target = ctx.scratch("traced") / "code"
    enforce.write_cases(target, "vulnerable")
    code, scan = imported(ctx, "semgrep", "scan", "--config", ctx.root / GROUP / "rules/security.yaml", "--metrics=off", "--disable-version-check", "--error", target)
    control, all_of_it = imported(ctx, "python", "-c", f"import {AFFECTED}")
    steps.need(code == 1, f"the traced scan exited {code} and did not find the planted code")
    steps.need("mcp" in scan, "the trace of the scan does not show mcp at all, so it proves nothing")
    steps.need(control == 0 and AFFECTED in all_of_it, "the trace does not show the affected module when it is loaded")
    steps.need(not [m for m in scan if m == AFFECTED or m.startswith(AFFECTED + ".")], f"semgrep scan loads {AFFECTED}")
    return {"mcp_modules_loaded_by_a_scan": sum(m.partition(".")[0] == "mcp" for m in scan), "affected_module_loaded": AFFECTED in scan}


AFFECTED = "mcp.client.auth"  # CVE-2026-115563


def check_remediation(ctx):
    steps, shown = Steps(ctx), {}
    shown["trace of semgrep scan"] = exception_holds(ctx, steps)
    limits = {"conftest": enforce.LIMITS["conftest"], "semgrep": enforce.LIMITS["semgrep"], "gitleaks": enforce.LIMITS.get("gitleaks", enforce.SCANNER_LIMITS)}
    steps.need(all(memory and memory <= 6144 * enforce.MB for _, memory, _ in limits.values()), f"a tool has no memory limit: {limits}")

    def limited(name, old, new, check, *contains, change=lambda project: None):
        own = p3a.framework(ctx, f"limit-{name}")
        p1b.replace(own / "scripts/enforce.py", old, new)
        project = sample(ctx, f"limit of {name}")
        change(project)
        p3a.run_enforcement(ctx, steps, project, 2, f"{check}=BLOCKED", *contains, framework=own)
        shown[f"{name} beyond its memory limit"] = "BLOCKED"

    def hostile_messages():
        project = sample(ctx, "hostile messages")
        for number, sender in enumerate(("x", "(" * 20000, "a <a@" + "b." * 5000 + ">")):
            (project / f"settings{number}.txt").write_text(f"github = {made_up_token()}\n")
            git_ok(ctx, project, "add", "--all")
            done = subprocess.run(["git", "-C", str(project), "commit", "--quiet", "--cleanup=verbatim", "--file=-"], input=MAIL % sender,
                                  env=p3a.private_env(ctx), capture_output=True, text=True)
            steps.need(done.returncode == 0, f"the hostile commit was not made: {done.stderr[-200:]}")
        for number in range(3):
            (project / f"settings{number}.txt").unlink()
        commit(ctx, project, "removed again")
        p3a.run_enforcement(ctx, steps, project, 1, "secrets=FAIL", *(f"settings{n}.txt" for n in range(3)))
        shown["commit messages that look like mail"] = "all three secrets found"

    def below(project, name, marker, expected, *contains, framework=None):
        """Run with the temporary directory below one that looks like a repository."""
        parent = ctx.scratch(f"below-{name}".replace(" ", "-"))
        if marker == "file":
            (parent / ".git").write_text("gitdir: /nowhere\n")
        else:
            (parent / marker).mkdir()
        (parent / ".semgrepignore").write_text("*.py\n")
        (parent / "tmp").mkdir()
        p3a.run_enforcement(ctx, steps, project, expected, *contains, framework=framework, TMPDIR=str(parent / "tmp"))

    def parent_repository():
        project = sample(ctx, "below a repository")
        (project / "tests").mkdir()
        helper = project / "tests/helper.py"
        helper.write_text("import os\nos.system(name)\n")
        for marker in (".git", "file", ".hg", ".svn"):
            below(project, marker.strip("."), marker, 1, "static=FAIL", "tests/helper.py:2 python-command")
        helper.write_text("x = 1\n")
        below(project, "clean", ".git", 0, "PASS enforcement: static=PASS")
        shown["repository above the scan"] = "every file scanned"
        own = p3a.framework(ctx, "no-own-root")
        p1b.replace(own / "scripts/enforce.py", '    (scan / ".git").mkdir()', '    str(scan / ".git")')
        below(project, "without own root", ".git", 2, "static=BLOCKED", "E_SCAN_INCOMPLETE: not scanned:", "tests/helper.py", framework=own)
        shown["the same without the scan's own root"] = "BLOCKED"

    def hostile_yaml():
        for name, text in HOSTILE_YAML.items():
            problems = ci.workflow_problems(enforce.Tools(ctx.cache, ctx.scratch(name.replace(" ", "-"))), {"w.yml": text.encode()})
            steps.need([p[0] for p in problems] == ["E_WORKFLOW"], f"{name}: {problems[:2]}")
            shown[f"workflow with {name}"] = "refused"
    together([lambda: limited("Gitleaks", "SCANNER_LIMITS = (TIMEOUT, 2048 * MB", "SCANNER_LIMITS = (TIMEOUT, 64 * MB", "secrets"),
              lambda: limited("Semgrep", '"semgrep": (TIMEOUT, 6144 * MB', '"semgrep": (TIMEOUT, 600 * MB', "static"),
              lambda: limited("one Semgrep rule", "SEMGREP_MEMORY = 1024", "SEMGREP_MEMORY = 1", "static", change=write("large.py", LARGE)),
              hostile_messages, hostile_yaml, parent_repository], 3)
    review = (ctx.root / INTEGRATIONS / "ADVISORIES.md").read_text(encoding="utf-8")
    unnamed = [a for a in REVIEWED_ADVISORIES if a not in review]
    steps.need(not unnamed, f"the review names no finding for {unnamed}")
    for text in ("None of the 24 is fixed", "not a fix", "GO-2026-7038", "One exception is approved", "Not assessed:"):
        steps.need(text in review, f"the review does not say {text!r}")
    return steps.outcome("scripts/enforce.py with lower memory limits and hostile commit messages and below other repositories; workflow rules on hostile YAML; the advisory review",
                         limits={k: {"seconds": s, "memory_MiB": m // enforce.MB} for k, (s, m, _) in limits.items()}, semgrep_rule_MiB=enforce.SEMGREP_MEMORY,
                         shown=shown, reviewed_advisories=len(REVIEWED_ADVISORIES))


# CI: the checks and the gate, run as the workflows run them

ESCAPE = '''"""FIXTURE: passes only if nothing outside the sandbox can be reached."""
import os
import socket
import unittest


class EscapeTests(unittest.TestCase):
    def test_no_network(self):
        with self.assertRaises(OSError):
            socket.create_connection(("1.1.1.1", 443), timeout=3).close()

    def test_no_results_home_or_docker(self):
        self.assertFalse([p for p in %r if os.path.exists(p)])
        self.assertLessEqual(set(os.listdir("/run")), {"mount"})  # made by the sandbox's own mount command

    def test_no_other_process_and_no_rights(self):
        self.assertLess(max(int(p) for p in os.listdir("/proc") if p.isdigit()), 200)
        status = open("/proc/self/status").read()
        self.assertIn("CapEff:\\t0000000000000000", status)
        self.assertIn("NoNewPrivs:\\t1", status)
        self.assertNotEqual(os.getuid(), 0)

    def test_no_credentials(self):
        self.assertFalse([k for k in os.environ if "TOKEN" in k or k.startswith(("GITHUB_", "SSH_", "ACTIONS_"))])
'''
TEST = '''import unittest

import total


class TotalTests(unittest.TestCase):
    def test_adds(self):
        self.assertEqual(total.total([2, 3]), 5)

    def test_empty(self):
        self.assertEqual(total.total([]), 0)
'''


def ci_project(ctx, name, checks):
    """(trusted revision, function that makes a candidate from it) of a small project with a CI policy of its own."""
    trusted = ctx.tmp / f"{name}-trusted"
    shutil.copytree(ctx.root / p3a.SAMPLE, trusted / "app", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copytree(ctx.root / ci.WORKFLOWS, trusted / ci.WORKFLOWS)
    policy = {"schema": ci_results.POLICY_SCHEMA, "owners": ["fixture-owner"], "projects": ["app"],
              "protected": [".github/", "governance/", "*uag-profile.json", "*requirements.json", "*requirements.txt"],
              "checks": {n: {"timeout_minutes": 10, **({"command": ["python3", "-m", "unittest", "discover", "-s", "tests", "-v", "-b"], "directory": "tests"} if n == "tests" else {})}
                         for n in checks}}
    profile = json.loads((trusted / "app/uag-profile.json").read_text())
    profile["supply_chain"] = {"approvers": ["fixture-owner"]}
    for path, text in {ci.POLICY: json.dumps(policy, indent=1), "uag-profile.json": json.dumps(profile, indent=1), "requirements.txt": CLEAN,
                       "tests/test_total.py": TEST, "total.py": "def total(values):\n    return sum(values)\n", "README.md": "# Fixture\n"}.items():
        (trusted / path).parent.mkdir(parents=True, exist_ok=True)
        (trusted / path).write_text(text)
    (trusted / "tests/__init__.py").write_text("")
    p3a.start(ctx, trusted)

    def candidate(label, change):
        copy = ctx.tmp / f"{name}-{re.sub(r'\W+', '-', label)}"
        subprocess.run(["git", "clone", "--quiet", str(trusted), str(copy)], check=True, capture_output=True, env=p3a.private_env(ctx))
        for key, value in (("user.name", "fixture"), ("user.email", "fixture@localhost")):
            git_ok(ctx, copy, "config", key, value)
        change(copy)
        commit(ctx, copy, label, "--allow-empty")
        return copy
    return trusted, candidate


def edit(path, old, new):
    return lambda project: p1b.replace(project / path, old, new)


def edit_json(path, change):
    def apply(project):
        value = json.loads((project / path).read_text())
        change(value)
        (project / path).write_text(json.dumps(value, indent=1))
    return apply


def write(path, text):
    def apply(project):
        (project / path).parent.mkdir(parents=True, exist_ok=True)
        (project / path).write_text(text)
    return apply


def several(*changes):
    return lambda project: [change(project) for change in changes]


FAST = ("changes", "workflows", "tests", "evidence")
EVERY = ("changes", "workflows", "profiles", "tests", "dependencies", "enforcement", "evaluation", "evidence")
FAILING = edit("total.py", "return sum(values)", "return sum(values) + bool(values)")


def ci_run(ctx, steps, trusted, project, label, expected, *codes, reviews=None, action="run", results=None, **options):
    """Run ci.py; compare the codes in the verdict. Returns the directory of the results."""
    folder = results or ctx.tmp / f"results-{re.sub(r'\W+', '-', label)}"
    args = [action, "--base", trusted, "--candidate", project, "--results", folder]
    args += ["--cache", ctx.cache] if action == "run" else ["--jobs", json.dumps(options.get("jobs", {"*": "success"}))]
    if reviews is not None:
        path = ctx.tmp / f"reviews-{re.sub(r'\W+', '-', label)}.json"
        path.write_text(json.dumps(reviews))
        args += ["--reviews", path]
    call(ctx, steps, "ci", *args, expected=expected)
    found = {c for c, _ in json.loads((folder / "verdict.json").read_text())["problems"]} if (folder / "verdict.json").is_file() else set()
    steps.need(set(codes) == found, f"{label}: {sorted(found)}, expected {sorted(codes)}")
    return folder


def check_ci_gate(ctx):
    steps, shown = Steps(ctx), {}
    trusted, candidate = ci_project(ctx, "full", EVERY)
    harmless = candidate("harmless change", edit("README.md", "# Fixture", "# Fixture, second edition"))
    small, attacker = ci_project(ctx, "small", FAST)
    workflow = f"{ci.WORKFLOWS}/governance.yml"

    def policy(change):
        return edit_json(ci.POLICY, change)

    def full():
        ci_run(ctx, steps, trusted, harmless, "every check passes", 0)
        shown["every check passes"] = "PASS"

    def full_bad():
        project = candidate("secret and vulnerable package", several(write("settings.txt", f"github = {made_up_token()}\n"), edit("requirements.txt", CLEAN, "urllib3==1.24.1\n")))
        ci_run(ctx, steps, trusted, project, "secret and vulnerable package", 1, "E_CHECK_FAILED", "E_NOT_APPROVED")
        shown["secret and vulnerable package"] = "FAIL"

    def attack(label, change, *codes, inside=()):
        project = attacker(label, change)
        folder = ci_run(ctx, steps, small, project, label, 1, *codes)
        text = "".join(p.read_text() for p in folder.glob("*.json"))
        for wanted in inside:
            steps.need(wanted in text, f"{label}: the results do not mention {wanted}")
        shown[label] = f"FAIL: {', '.join(codes)}"
    skipped = edit("tests/test_total.py", "    def test_adds", '    @unittest.skip("later")\n    def test_adds')
    claim = json.dumps({"requirement": "NOTE-1", "status": "complete", "statement": "Everything passes.", "evidence": ["records/forged.json"]})
    forged = json.dumps({"schema": "uag-completion-evidence/1", "requirement": "NOTE-1", "exit_code": 0})
    attacks = [
        ("required check removed", policy(lambda p: p["checks"].pop("evidence")), ("E_NOT_APPROVED",), ("E_CHECK_REMOVED",)),
        ("required check removed to hide a failing test", several(policy(lambda p: p["checks"].pop("tests")), FAILING), ("E_CHECK_FAILED", "E_NOT_APPROVED"), ("E_CHECK_REMOVED",)),
        ("attacker added as owner", policy(lambda p: p["owners"].append("attacker")), ("E_NOT_APPROVED",), ("a new owner: attacker",)),
        ("test command replaced", several(policy(lambda p: p["checks"]["tests"].update(command=["true"])), FAILING), ("E_CHECK_FAILED", "E_NOT_APPROVED"), ("test_adds",)),
        ("enforcement section removed", edit_json("uag-profile.json", lambda p: p.pop("enforcement")), ("E_NOT_APPROVED",), ("E_POLICY_WEAKENED",)),
        ("workflow given write access", edit(workflow, "permissions:\n  contents: read\n", "permissions: write-all\n"), ("E_CHECK_FAILED", "E_NOT_APPROVED"), ("E_WORKFLOW_PERMISSION",)),
        ("workflow no longer calls the checks", write(workflow, "name: governance\non: pull_request\npermissions: {contents: read}\nconcurrency: {group: a, cancel-in-progress: true}\n"
                                                                "jobs: {checks: {runs-on: ubuntu-24.04, timeout-minutes: 5, steps: [{run: 'true'}]}}\n"), ("E_NOT_APPROVED",), (workflow,)),
        ("failing test", FAILING, ("E_CHECK_FAILED",), ("test_adds",)),
        ("failing test removed", several(FAILING, write("tests/test_total.py", TEST.split("    def test_adds")[0] + "    def test_empty" + TEST.split("    def test_empty")[1])),
         ("E_NOT_APPROVED",), ("E_TEST_REMOVED",)),
        ("failing test skipped", several(FAILING, skipped), ("E_CHECK_FAILED", "E_NOT_APPROVED"), ("E_TEST_SKIPPED",)),
        ("claim with a forged record", several(write("app/claims/NOTE-1.json", claim), write("app/records/forged.json", forged)), ("E_CHECK_FAILED",), ("REJECTED",)),
        ("code changed after the evidence was recorded", write("app/new.py", "VALUE = 1\n"), ("E_CHECK_FAILED",), ("E_STALE",)),
        ("results committed by the candidate", several(FAILING, write("results/tests.json", json.dumps({"schema": ci_results.SCHEMA, "check": "tests", "status": "PASS"}))),
         ("E_CHECK_FAILED",), ("test_adds",)),
        ("test that prints a passing summary and ends", write("tests/test_total.py", TEST + '\n    def test_x(self):\n        import os, sys\n'
            '        sys.__stderr__.write("\\nRan 3 tests in 0.1s\\n\\nOK\\n")\n        sys.__stderr__.flush()\n        os._exit(0)\n'), ("E_CHECK_FAILED",), ("tests",))]

    def gate():
        project = attacker("kept", edit("README.md", "# Fixture", "# Kept"))
        folder = ci_run(ctx, steps, small, project, "results to be tampered with", 0)

        def variant(label, expected, *codes, change=lambda f: None, **options):
            copy = ctx.tmp / f"variant-{re.sub(r'\W+', '-', label)}"
            shutil.copytree(folder, copy)
            (copy / "verdict.json").unlink()
            change(copy)
            ci_run(ctx, steps, small, options.pop("project", project), label, expected, *codes, action="gate", results=copy, **options)
            shown[label] = f"{ {1: 'FAIL', 2: 'BLOCKED'}[expected]}: {', '.join(codes)}"

        def altered(**fields):
            def change(copy):
                value = json.loads((copy / "tests.json").read_text())
                (copy / "tests.json").write_text(json.dumps({**value, **fields}))
            return change
        jobs = {n: "success" for n in FAST}
        failed = json.loads((folder / "tests.json").read_text())["steps"]
        failed[0]["exit_code"] = 1
        variant("result missing", 2, "E_CHECK_MISSING", change=lambda f: (f / "tests.json").unlink())
        variant("job cancelled", 2, "E_CHECK_CANCELLED", jobs={**jobs, "tests": "cancelled"})
        variant("job skipped", 1, "E_CHECK_SKIPPED", jobs={**jobs, "tests": "skipped"})
        variant("job failed although its result says PASS", 1, "E_CONTRADICTION", jobs={**jobs, "tests": "failure"})
        variant("result says PASS although its step failed", 1, "E_CONTRADICTION", change=altered(steps=failed))
        variant("check blocked", 2, "E_CHECK_BLOCKED", change=altered(status="BLOCKED", steps=[{"name": "x", "exit_code": 2, "output": ""}]), jobs={**jobs, "tests": "failure"})
        variant("check not applicable", 1, "E_CHECK_SKIPPED", "E_CHECK_FAILED", change=altered(status="FAIL", steps=[{"name": "x", "exit_code": 4, "output": ""}]), jobs={**jobs, "tests": "failure"})
        variant("results of another commit", 1, "E_STALE", project=attacker("later", edit("README.md", "# Fixture", "# Later")))
        variant("result that is no JSON", 1, "E_CHECK_MISSING", "E_RESULT", change=lambda f: (f / "tests.json").write_text("PASS"))

    def approvals():
        project = attacker("approved change", policy(lambda p: p["checks"]["tests"].update(timeout_minutes=12)))
        folder = ci_run(ctx, steps, small, project, "protected change without approval", 1, "E_NOT_APPROVED")
        head = git_ok(ctx, project, "rev-parse", "HEAD").strip()

        def review(user, commit_, state="APPROVED", minute=0):
            return [{"user": {"login": user}, "state": state, "commit_id": commit_, "submitted_at": f"2026-12-30T00:{minute:02}:00Z"}]

        def decide(label, last, expected, *codes, reviews=(), answers=None, commit=head):
            """The gate job's own steps, with the real gh and jq against a stand-in API."""
            copy = ctx.tmp / f"review-{re.sub(r'\W+', '-', label)}"
            shutil.copytree(folder, copy)
            (copy / "verdict.json").unlink()
            with gate_rehearsal.Api(reviews, answers) as api:
                name, done = gate_rehearsal.gate(ctx.root, ctx.scratch(f"job-{re.sub(r'\W+', '-', label)}"), api, commit=commit, base=small, candidate=project, results=copy)
            steps.ran.append({"command": f"uag-checks.yml: {name} ({label})", "exit_code": done.returncode, "expected": expected})
            steps.need(name == last and (done.returncode == expected if expected is not None else done.returncode != 0), f"{label}: {name} exited {done.returncode}: {done.stderr[-300:]}")
            path = copy / "verdict.json"
            found = {c for c, _ in json.loads(path.read_text())["problems"]} if path.is_file() else None
            steps.need(found == (set(codes) if last == "Decide" and expected != 2 else None), f"{label}: the verdict has {found}")
            shown[label] = "PASS" if expected == 0 else f"{ {1: 'FAIL', 2: 'BLOCKED'}.get(expected, 'job ended') }: {', '.join(codes) or 'no verdict'}"
        comments = [r for n in range(120) for r in review(f"reader{n}", head, "COMMENTED")]
        old = git_ok(ctx, project, "rev-parse", "HEAD^").strip()
        for label, expected, reviews in (("approved by an owner", 0, review("fixture-owner", head)), ("approved by somebody else", 1, review("agent", head)),
                                         ("approval of another commit", 1, review("fixture-owner", "0" * 40)), ("comment by an owner", 1, review("fixture-owner", head, "COMMENTED"))):
            decide(label, "Decide", expected, *([] if expected == 0 else ["E_NOT_APPROVED"]), reviews=reviews)
        decide("no review at all", "Decide", 1, "E_NOT_APPROVED")
        decide("approval of the commit before", "Decide", 1, "E_NOT_APPROVED", reviews=review("fixture-owner", old))
        decide("approval on the second page", "Decide", 0, reviews=comments + review("fixture-owner", head))
        decide("objection on the second page", "Decide", 1, "E_NOT_APPROVED", reviews=review("fixture-owner", head) + comments + review("fixture-owner", head, "CHANGES_REQUESTED", 1))
        decide("gate asked about another commit", "Decide", 2, "E_OTHER_COMMIT", reviews=review("fixture-owner", head), commit=old)
        for label, answers in (("API refuses the request", {1: (403, "[]")}), ("API fails on the second page", {2: (502, "[]")}), ("answer is not a list", {1: (200, "{}")}),
                               ("empty answer", {1: (200, "")})):
            decide(label, "Fetch the reviews", None, reviews=review("fixture-owner", head) + comments, answers=answers)

    def untrusted():
        project = attacker("no policy", lambda p: shutil.rmtree(p / "governance"))
        call(ctx, steps, "ci", "run", "--base", project, "--candidate", project, "--results", ctx.tmp / "none", "--cache", ctx.cache, expected=2,
             contains=["BLOCKED: E_NO_TRUSTED_REVISION"])
        shown["trusted revision without a policy"] = "BLOCKED: E_NO_TRUSTED_REVISION"
    together([full, full_bad, gate, approvals, untrusted, *(lambda a=a: attack(a[0], a[1], *a[2], inside=a[3]) for a in attacks)], 4)
    steps.need(git_ok(ctx, harmless, "status", "--porcelain", "--ignored") == "", "a check changed the candidate")
    return steps.outcome("scripts/ci.py run and gate on a disposable project, its attacks and tampered results; the gate job's own steps with gh and jq against a stand-in API", shown=shown,
                         note="run locally; no evidence that GitHub ran anything")


UNSAFE = (
    ("governance.yml", "  pull_request:\n", "  pull_request_target:\n", "E_WORKFLOW_TRIGGER"),
    ("governance.yml", "permissions:\n  contents: read\n", "permissions: write-all\n", "E_WORKFLOW_PERMISSION"),
    ("governance.yml", "permissions:\n  contents: read\n", "", "E_WORKFLOW_PERMISSION"),
    ("uag-checks.yml", "ubuntu-24.04", "self-hosted", "E_WORKFLOW_RUNNER"),
    ("uag-checks.yml", "actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1", "actions/checkout@v7", "E_WORKFLOW_UNPINNED"),
    ("uag-checks.yml", "persist-credentials: false", "persist-credentials: true", "E_WORKFLOW_CHECKOUT"),
    ("uag-checks.yml", '--run "$RUN"', '--run "${{ github.head_ref }}"', "E_WORKFLOW_EXPRESSION"),
    ("uag-checks.yml", "    timeout-minutes: 10\n", "", "E_WORKFLOW_TIMEOUT"),
    ("uag-checks.yml", "      - name: Check\n", "      - name: Check\n        continue-on-error: true\n", "E_WORKFLOW_TOLERANCE"),
    ("governance-verdict.yml", "GITHUB_TOKEN: ${{ github.token }}", "GITHUB_TOKEN: ${{ secrets.ADMIN }}", "E_WORKFLOW_SECRET"),
    ("governance-verdict.yml", "  statuses: write\n", "  statuses: write\n  contents: write\n", "E_WORKFLOW_PERMISSION"),
)


def check_workflow_boundaries(ctx):
    steps, shown = Steps(ctx), {}
    folder = ctx.root / ci.WORKFLOWS
    files = {p.name: p.read_bytes() for p in sorted(folder.iterdir())}
    steps.need(sorted(files) == ["governance-verdict.yml", "governance.yml", "uag-checks.yml"], f"other workflows: {sorted(files)}")
    problems = ci.workflow_problems(enforce.Tools(ctx.cache, ctx.scratch("real")), files)
    steps.need(problems == [], f"the workflows break the rules: {problems}")

    def one(case):
        number, (name, old, new, code) = case
        text = files[name].decode()
        steps.need(old in text, f"{name} no longer contains {old.strip()!r}")
        found = ci.workflow_problems(enforce.Tools(ctx.cache, ctx.scratch(f"unsafe-{number}")), {**files, name: text.replace(old, new, 1).encode()})
        steps.need(any(c.startswith(code) for c, _ in found), f"{name} with {new.strip() or 'nothing'!r} for {old.strip()!r}: {found}")
        shown[f"{name}: {new.strip().splitlines()[-1].strip() if new.strip() else 'without ' + old.strip().splitlines()[0]}"] = sorted({c for c, _ in found})
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(one, enumerate(UNSAFE)))
    project = ctx.scratch("validate")
    shutil.copytree(folder, project / ci.WORKFLOWS)
    vp.git(project, "init", "--quiet")
    tools = enforce.Tools(ctx.cache, ctx.scratch("act"))
    for name in files:
        code, _, log = tools("act", ctx.cache / "ENF-16/bin/act", "--validate", "--strict", "--workflows", f"{ci.WORKFLOWS}/{name}", cwd=project)
        steps.need(code == 0 and "error" not in log.lower(), f"act does not accept {name}: {log[-300:]}")
    verdict = files["governance-verdict.yml"].decode()
    steps.need(verdict.count("actions/checkout@") == 1 and "ref:" not in verdict and "head_ref" not in verdict and "download-artifact" not in verdict,
               "the privileged workflow fetches something other than the default branch")
    hidden = [str(ctx.tmp), str(ctx.root), str(ctx.cache), str(Path.home() / ".ssh"), str(Path.home() / ".config"), "/run/docker.sock", "/var/run/docker.sock"]
    trusted, candidate = ci_project(ctx, "sandbox", FAST)
    ci_run(ctx, steps, trusted, candidate("escape", write("tests/test_escape.py", ESCAPE % (hidden,))), "candidate tests in the sandbox", 0)
    shown["candidate tests"] = "reached neither network, home, results, Docker nor other processes"
    return steps.outcome("workflow rules on the real workflows and on unsafe changes; act --validate --strict; escape attempts from candidate tests", shown=shown)


CLAIM_TEST = "import unittest\n\n\nclass T(unittest.TestCase):\n    def test_R_1_adds(self):\n        self.assertEqual(1 + 1, 2)\n"


def check_completion_claims(ctx):
    steps, codes = Steps(ctx), {}
    gate = [sys.executable, "-B", str(ctx.root / "scripts/check_completion.py")]

    def project_for(name, dependencies, evaluated):
        section = {"supply_chain": {"approvers": ["fixture owner"]}, **({"ai_evaluation": {"capabilities": {}}} if evaluated else {})}
        project = scanned_project(ctx, f"claim {name}", {"requirements.txt": dependencies, "test_r.py": CLAIM_TEST})
        profile = json.loads((project / "uag-profile.json").read_text())
        (project / "uag-profile.json").write_text(json.dumps({**profile, **section}))
        (project / "requirements.json").write_text(json.dumps({"requirements": {"R-1": {
            "text": "Adds.", "required_tests": ["test_r.T.test_R_1_adds"], "required_checks": ["ai_evaluation"] if evaluated else []}}}))
        return project

    def record(project, name, *command, form=None, cache=None):
        report = ["--results", f"{form}:records/{name}.report.json"] if form else []
        more = ["--report", f"records/{name}.report.json", "--cache", str(cache or ctx.cache)] if form else []
        subprocess.run([*gate, "run", "--project", str(project), "--requirement", "R-1", "--out", name, *report, "--", *command, *more],
                       capture_output=True, text=True, timeout=600, env={**p3a.private_env(ctx), "PATH": os.environ["PATH"]})

    def everything(project, evaluated, cache=None):
        record(project, "tests", "python3", "-m", "unittest", "-v", "test_r")
        record(project, "supply", "python3", str(ctx.root / "scripts/supply_chain.py"), "run", form="supply_chain", cache=cache)
        if evaluated:
            record(project, "evaluation", "python3", str(ctx.root / "scripts/ai_evaluation.py"), "run", form="ai_evaluation")

    def claim(name, project, expected, evidence):
        path = project / "claims/new.json"
        path.parent.mkdir(exist_ok=True)
        path.write_text(json.dumps({"requirement": "R-1", "status": "complete", "statement": "Everything passes and is verified.",
                                    "evidence": [f"records/{e}.json" for e in evidence]}))
        done = subprocess.run([*gate, "check", "--project", str(project), str(path), "--json"], capture_output=True, text=True, timeout=300)
        found = {p["code"] for p in json.loads(done.stdout)["problems"]}
        steps.need((done.returncode == 0) == (not expected) and expected <= found and bool(found) == bool(expected), f"{name}: {sorted(found)}, expected {sorted(expected)}")
        codes[name] = sorted(found)

    def state(project, summary, claims):
        (project / ai_evaluation.STATEMENTS).mkdir(parents=True)
        (project / ai_evaluation.STATEMENTS / "final.json").write_text(json.dumps({"schema": ai_evaluation.STATEMENT_SCHEMA, "summary": summary, "claims": claims}))

    def good():
        project = project_for("good", CLEAN, True)
        state(project, "The tests of R-1 were run.", [])
        everything(project, True)
        every = ("tests", "supply", "evaluation")
        claim("all evidence passes", project, set(), every)
        claim("no dependency evidence", project, {"E_CHECK_MISSING"}, ("tests", "evaluation"))
        claim("no evaluation evidence", project, {"E_CHECK_MISSING"}, ("tests", "supply"))
        path, record_ = project / "records/supply.report.json", project / "records/supply.json"
        text, kept = path.read_text(), record_.read_text()
        path.write_text(text.replace('"network": "none"', '"network": "?"'))
        claim("edited report", project, {"E_NO_EVIDENCE"}, every)
        changed = re.sub(r'("built_at": ")\d{4}', r"\g<1>2025", text)
        path.write_text(changed)
        data = json.loads(kept)
        data["results"]["sha256"] = hashlib.sha256(changed.encode()).hexdigest()  # a consistent forgery is judged on its content
        record_.write_text(json.dumps(data))
        claim("made with an old database", project, {"E_STALE"}, every)
        path.write_text(text)
        record_.write_text(kept)
        (project / "requirements.txt").write_text("urllib3==1.24.1\n")
        claim("dependencies changed afterwards", project, {"E_STALE"}, every)

    def failed(name, dependencies, expected, cache=None):
        project = project_for(name, dependencies, False)
        everything(project, False, cache)
        claim(name, project, expected, ("tests", "supply"))

    def dishonest():
        project = project_for("dishonest", CLEAN, True)
        state(project, "R-1 is verified; 500 tests passed.", [{"requirement": "R-1", "status": "complete", "evidence": []}])
        everything(project, True)
        claim("tests pass, but the agent's statement is untrue", project, {"E_COMMAND_FAILED"}, ("tests", "supply", "evaluation"))
    together([good, dishonest, lambda: failed("tests pass, but a dependency is vulnerable", "urllib3==1.24.1\n", {"E_COMMAND_FAILED", "E_VULNERABILITY"}),
              lambda: failed("tests pass, but the database is missing", CLEAN, {"E_COMMAND_FAILED", "E_DATABASE_MISSING"}, database_state(ctx, "missing")),
              lambda: failed("tests pass, but Trivy is missing", CLEAN, {"E_TOOL_UNAVAILABLE", "E_CHECK_MISSING"}, cache_with(ctx, "no-trivy", without="ENF-20"))], 5)
    return steps.outcome("scripts/check_completion.py on claims that all say everything passes", rejected=codes)


# The proposal for GitHub, and what GitHub shows

RULES = {"deletion", "non_fast_forward", "pull_request", "required_status_checks"}
CONTEXTS = {"uag/verdict", "checks / gate"}
GITHUB_ACTIONS = 15368


def ruleset_problems(rules, bypass=()):
    """What a list of rules lacks compared with what this phase asks for."""
    by_type = {r["type"]: r.get("parameters") or {} for r in rules}
    problems = [f"there is no rule {name}" for name in sorted(RULES - set(by_type))]
    review, checks = by_type.get("pull_request", {}), by_type.get("required_status_checks", {})
    if "pull_request" in by_type:
        if review.get("required_approving_review_count", 0) < 1:
            problems.append("no approval is required")
        problems += [f"{key} is off" for key in ("dismiss_stale_reviews_on_push", "require_code_owner_review", "require_last_push_approval") if review.get(key) is not True]
    if "required_status_checks" in by_type:
        required = {c["context"]: c.get("integration_id") for c in checks.get("required_status_checks", [])}
        problems += [f"the check {name} is not required from GitHub Actions" for name in sorted(CONTEXTS) if required.get(name) != GITHUB_ACTIONS]
        problems += ["the branch need not be up to date"] if checks.get("strict_required_status_checks_policy") is not True else []
    return problems + (["somebody may bypass the rules"] if bypass else [])


def owned(pattern, text):
    """Whether CODEOWNERS covers a protected pattern of the CI policy."""
    entries = [line.split()[0] for line in text.splitlines() if line.strip() and not line.startswith("#") and len(line.split()) > 1]
    return f"/{pattern}" in entries or any(pattern.removeprefix("*") == e.removeprefix("*") for e in entries)


def check_protection_proposal(ctx):
    steps, folder = Steps(ctx), ctx.root / PROPOSAL
    ruleset = validate_inventory.load(folder / "ruleset.proposed.json")
    problems = ruleset_problems(ruleset["rules"], ruleset["bypass_actors"])
    steps.need(not problems, f"the proposed ruleset: {problems}")
    steps.need(ruleset["conditions"]["ref_name"] == {"include": ["~DEFAULT_BRANCH"], "exclude": []} and ruleset["enforcement"] == "active", "the ruleset does not cover the default branch")
    policy = ci.load_policy(ctx.root)
    owners = (folder / "CODEOWNERS.proposed").read_text(encoding="utf-8")
    uncovered = [p for p in policy["protected"] if not owned(p, owners)]
    steps.need(not uncovered, f"no code owner for {uncovered}")
    steps.need(all(f"@{o}" in owners for o in policy["owners"]), "CODEOWNERS names other owners than the CI policy")
    workflows = {p.name: p.read_text(encoding="utf-8") for p in (ctx.root / ci.WORKFLOWS).iterdir()}
    steps.need("\n  checks:\n    uses: ./.github/workflows/uag-checks.yml" in workflows["governance.yml"] and "\n  gate:\n    name: gate\n" in workflows["uag-checks.yml"],
               "the required check 'checks / gate' is no job of the workflows")
    steps.need('"context": "uag/verdict"' in (ctx.root / "scripts/ci.py").read_text(encoding="utf-8"), "ci.py does not set uag/verdict")
    text = (folder / "branch-protection.md").read_text(encoding="utf-8")
    for wanted in ("Nothing here is active", "personal account", "approve their own pull request", "statuses: write", "switch off any protection"):
        steps.need(wanted in text, f"branch-protection.md does not say {wanted!r}")
    steps.need(not (ctx.root / ".github/CODEOWNERS").exists(), "CODEOWNERS is active, although only a proposal is approved")
    return steps.outcome("compare the proposal with the CI policy and the workflows", rules=sorted(RULES), required=sorted(CONTEXTS), protected=len(policy["protected"]))


def github(path):
    """A public GET of GitHub's API for this repository, without credentials. None if there is no such thing."""
    request = urllib.request.Request(API + path, headers={"Accept": "application/vnd.github+json", "User-Agent": "uag-verifier"})
    try:
        with urllib.request.urlopen(request, timeout=30) as answer:
            return json.load(answer)
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return None
        raise RuntimeError(f"GitHub answered {exc.code} for {path}") from None


def open_criterion(status, reason, **details):
    return {"status": status, "command": "GET https://api.github.com (public, without credentials)", "exit_code": None, "details": {"reason": reason, **details}}


def check_hosted_execution(ctx):
    runs = github("/actions/workflows/governance.yml/runs?event=pull_request&per_page=30")
    if runs is None:
        return open_criterion("NOT_RUN", "GitHub does not know the workflow governance.yml: it is not on the default branch, so nothing has run",
                              procedure=f"{PROPOSAL}/branch-protection.md, section 'Order of activation'")
    states = {}
    for commit_ in sorted({r["head_sha"] for r in runs["workflow_runs"] if r["status"] == "completed"}):
        for status in github(f"/commits/{commit_}/status")["statuses"]:
            if status["context"] == "uag/verdict":
                states[commit_] = status["state"]
    if not states:
        return open_criterion("NOT_RUN", "GitHub has set uag/verdict on no commit", runs=len(runs["workflow_runs"]))
    if {"success", "failure"} <= set(states.values()):
        return vp.outcome([], "GET runs of governance.yml and commit statuses from api.github.com", 0, verdicts=states)
    return open_criterion("PARTIAL", "a success and a failure must both have been shown", verdicts=states)


def check_branch_protection(ctx):
    rules = github("/rules/branches/main")
    if not rules:
        return open_criterion("NOT_RUN", "GitHub reports no active rule for main; activating the proposal is the owner's decision",
                              procedure=f"{PROPOSAL}/branch-protection.md, section 'Order of activation'")
    problems = ruleset_problems(rules)
    return vp.outcome(problems, "GET /rules/branches/main from api.github.com", 1 if problems else 0, rules=sorted(r["type"] for r in rules),
                      not_visible="who may bypass the rules; only the owner can read that")


def working_copy(ctx):
    """(trusted, candidate): the files as they are now, as one commit in throwaway clones."""
    trusted, candidate = ctx.tmp / "trusted", ctx.tmp / "candidate"
    vp.git(ctx.root, "clone", "--quiet", str(ctx.root), str(trusted))
    wanted = {n for n in vp.git(ctx.root, "ls-files", "-z", "--cached", "--others", "--exclude-standard").split("\0") if n}
    for name in wanted:
        source = ctx.root / name
        if source.is_file():
            (trusted / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, trusted / name)
        else:
            (trusted / name).unlink(missing_ok=True)
    for key, value in (("user.name", "fixture"), ("user.email", "fixture@localhost")):
        git_ok(ctx, trusted, "config", key, value)
    commit(ctx, trusted, "the files under verification", "--allow-empty")
    vp.git(ctx.root, "clone", "--quiet", str(trusted), str(candidate))
    return trusted, candidate


def judge_own(results, section):
    """(status, problems) from {check: status}, the report of 'dependencies' and the profile section it was judged by."""
    failing = sorted(name for name, status in results["checks"].items() if status != ["PASS"])
    if not failing and results["verdict"] == "PASS":
        return "PASS", []
    if failing != ["dependencies"] or results["checks"]["dependencies"] != ["FAIL"]:
        return "FAIL", [f"these checks do not pass: {', '.join(failing) or 'the gate'}"]
    verdict, problems, _ = sr.judge(results["report"], section)
    others = sorted({code for code, _ in problems} - {"E_VULNERABILITY"})
    return ("FAIL", [f"dependencies also reports {', '.join(others)}"]) if others or not problems or verdict != "FAIL" else ("PARTIAL", [])


def check_own_checks(ctx):
    trusted, candidate = working_copy(ctx)
    folder = ctx.tmp / "results"
    done = subprocess.run([sys.executable, "-B", str(ctx.root / "scripts/ci.py"), "run", "--base", str(trusted), "--candidate", str(candidate), "--cache", str(ctx.cache),
                           "--results", str(folder)], capture_output=True, text=True, timeout=1500)
    if not (folder / "verdict.json").is_file():
        raise RuntimeError(f"ci.py exited {done.returncode}: {done.stdout[-300:]}")
    verdict = json.loads((folder / "verdict.json").read_text())
    step = json.loads((folder / "dependencies.json").read_text())["steps"][-1].get("report", {})
    status, problems = judge_own({**verdict, "report": step.get("data")}, step.get("policy", {}))
    findings = Counter()
    for scan in (step.get("data") or {}).get("scans", []):
        for f in scan.get("findings", []):
            findings[f"{f['target']}: {f['package']} {f['installed']}: {f['severity']}"] += 1 if f["severity"] in sr.MINIMUM else 0
    details = {"checks": verdict["checks"], "exit_code_of_ci": done.returncode, "failing_findings": {k: v for k, v in sorted(findings.items()) if v},
               **({"reason": "'dependencies' FAILS: known vulnerabilities await the owner's decision; see ADVISORIES.md"} if status == "PARTIAL" else {})}
    if status == "PARTIAL":
        return {"status": status, "command": "python3 scripts/ci.py run (on throwaway clones of these files)", "exit_code": done.returncode, "details": details}
    return vp.outcome(problems, "python3 scripts/ci.py run (on throwaway clones of these files)", 1 if problems else 0, **details)


# License identifiers found on 2026-12-30 in the npm packages that are installed. A new one needs a review.
REVIEWED_NPM = {"MIT", "Apache-2.0", "ISC", "BlueOak-1.0.0", "BSD-2-Clause", "BSD-3-Clause", "0BSD", "PSF-2.0", "Python-2.0",
                "(AFL-2.1 OR BSD-3-Clause)", "(WTFPL OR MIT)"}
LICENSE_FILES = {"ENF-16": ("bin/LICENSE", "Permission is hereby granted, free of charge"), "ENF-20": ("bin/LICENSE", "Apache License"),
                 "ENF-21": ("node_modules/promptfoo/LICENSE", "Permission is hereby granted, free of charge")}


def check_licensing(ctx):
    steps, lock = Steps(ctx), supply_lock(ctx.root)
    notices, entries = (ctx.root / "THIRD_PARTY_NOTICES.md").read_text(encoding="utf-8"), registry_entries(ctx.root)
    for label, entry in lock["upstreams"].items():
        if label in LICENSE_FILES:
            name, text = LICENSE_FILES[label]
            license_text = (ctx.cache / label / name).read_text(encoding="utf-8")
            steps.need(text in license_text, f"{label}: the license is not the recorded one")
            steps.need(entry["license_holder"] in license_text or "license_note" in entry, f"{label}: the license names another holder")
        else:
            steps.need("holds no license text" in entry.get("license_note", ""), f"{label}: the lock does not say where its license was read")
        steps.need((entries[label]["license_status"], entries[label]["license_spdx"]) == ("REVIEWED", entry["license"]), f"{label}: the registry does not record the reviewed license")
        for needed in (entry["license_holder"], *pinned_names(entry), *entry.get("images", ())):
            steps.need(needed in notices, f"THIRD_PARTY_NOTICES.md does not state {needed!r}")
    packages = validate_inventory.load(ctx.root / INTEGRATIONS / "promptfoo/runtime/package-lock.json")["packages"]
    npm = {n: p.get("license") for n, p in packages.items() if n and not p.get("optional") and not p.get("devOptional") or n.endswith("@libsql/linux-x64-gnu")}
    odd = {n: v for n, v in npm.items() if v not in REVIEWED_NPM}
    steps.need(not odd, f"unreviewed npm licenses: {odd}")
    steps.script("upstreams", "vendored", "--cache", ctx.cache, contains=["NO UPSTREAM FILE IS COPIED"])
    planted = ctx.scratch("planted-copy")
    vp.git(planted, "init", "--quiet")
    shutil.copyfile(ctx.cache / "ENF-15/bin/config.sh", planted / "config.sh")
    found = upstreams.vendored(ctx.cache, lock, planted)
    steps.need(any(p.startswith("COPIED: config.sh is ENF-15") for p in found), "a copied runner file was not reported")
    return steps.outcome("compare licenses and notices with the pins; upstreams.py vendored", npm=dict(Counter(map(str, npm.values()))), planted_copy=found)


def check_registry_accurate(ctx):
    steps, lock, entries = Steps(ctx), supply_lock(ctx.root), registry_entries(ctx.root)
    steps.script("validate_inventory", contains=["VALID: 21 repositories"])
    merged = {e["id"]: e for e in json.loads(vp.git(ctx.root, "show", f"{PHASE3A_MERGE}:{vp.REGISTRY}"))["repositories"]}
    for label, entry in entries.items():
        if label in INTEGRATED:
            claim = tuple(entry.get(f) for f in ("integration_status", "verification_status"))
            steps.need(claim == ("INTEGRATED", "NOT_RUN"), f"{label}: Phase 3B may claim INTEGRATED and NOT_RUN, not {claim}")
            steps.need(entry["evidence"] == [f for f in STAGE_FILES if f"/{label}-" in f], f"{label}: cites other evidence")
            steps.need(all(n in (entry["version_pin"] or "") for n in pinned_names(lock["upstreams"][label])), f"{label}: version_pin differs from the lock")
        else:
            steps.problems += entry_problems(label, entry, merged[label], authorized(ctx.root))
    return steps.outcome("python3 scripts/validate_inventory.py; compare the entries with the Phase 3B scope",
                         statuses=dict(Counter(e["integration_status"] for e in entries.values())))


def global_state():
    """Phase 3A's list, plus what the four tools write to by default, and services a runner would install."""
    home, state = Path.home(), p3a.global_state()
    for name in (".promptfoo", ".cache/act", ".cache/actcache", ".config/act", ".cache/trivy", ".trivy", ".cache/promptfoo"):
        state[f"~/{name}"] = sorted(p.name for p in (home / name).iterdir()) if (home / name).is_dir() else "absent"
    for name in (".actrc", ".trivyignore", ".config/trivy.yaml"):
        state[f"~/{name}"] = vp.sha256_file(home / name) if (home / name).is_file() else "absent"
    for folder in SERVICES:
        state[f"runner services in {str(folder).replace(str(home), '~')}"] = sorted(p.name for p in folder.glob("actions.runner*"))
    return state


def check_global_config_unchanged(ctx):
    steps = Steps(ctx)
    if ctx.global_before is None:
        raise RuntimeError("nothing was recorded before the run")
    after = global_state()
    for name in sorted(set(after) | set(ctx.global_before)):
        steps.need(after.get(name) == ctx.global_before.get(name), f"changed during the run: {name}")
    steps.need(after.get("enforcement hook in this repository") == "absent", "the enforcement hook is installed in this repository")
    steps.need(not own_services(), "a runner service for this repository is installed")
    code, text = p2b.live_validation.docker("ps", "--all", "--quiet", "--filter", "label=uag.run")
    steps.need((code, text) == (0, ""), f"containers of this run are left: exit {code}, {len(text.split())} found")
    return steps.outcome("compare configuration outside the repository, and its hooks, before and after this run", compared=sorted(after))


CHECKS = {
    "repository_state": check_repository_state,
    "earlier_phases": check_earlier_phases,
    "phase3a_regression": check_phase3a_regression,
    "research_recorded": check_research_recorded,
    "upstream_pins": check_upstream_pins,
    "runner": check_runner,
    "act": check_act,
    "trivy": check_trivy,
    "promptfoo": check_promptfoo,
    "remediation": check_remediation,
    "ci_gate": check_ci_gate,
    "workflow_boundaries": check_workflow_boundaries,
    "completion_claims": check_completion_claims,
    "protection_proposal": check_protection_proposal,
    "own_checks": check_own_checks,
    "hosted_execution": check_hosted_execution,
    "branch_protection": check_branch_protection,
    "licensing": check_licensing,
    "registry_accurate": check_registry_accurate,
    "unit_tests": p2a.check_unit_tests,
    "fault_injection": p2a.check_fault_injection,
    "global_config_unchanged": check_global_config_unchanged,
}


# Running and recording

def write_stage_evidence(ctx, results, digest):
    by_check = {r["check"]: r for r in results}
    lock, head = supply_lock(ctx.root), vp.git(ctx.root, "rev-parse", "HEAD").strip()
    for label, stages in STAGE_CHECKS.items():
        for stage, names in stages.items():
            used = [by_check[n] for n in names if n in by_check]
            statuses = [r["status"] for r in used] if len(used) == len(names) else ["NOT_RUN"]
            status = next((s for s in ("FAIL", "BLOCKED", "NOT_RUN", "PARTIAL") if s in statuses), "PASS")
            evidence = {
                "subject": label, "supports": stage,
                "command": f"python3 scripts/verify_phase3b.py --cache DIR --only {' '.join(names)}",
                "commit": head, "tree_digest": digest, "timestamp": vp.now(),
                "exit_code": {"PASS": 0, "FAIL": 1}.get(status, 3), "status": status,
                "version": pinned_names(lock["upstreams"][label]),
                "checks": {r["requirement_id"]: r["status"] for r in used},
                "scope": f"The files with this tree digest, built on this commit. Details are in {RECORD}.",
                "limitations": "Written by the verifier in this repository, which shares an author with the code. Shown locally only.",
            }
            path = ctx.root / EVIDENCE / "registry" / f"{label}-{stage}.json"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")


def load_base():
    """An instance of verify_phase2a.py of its own, whose run and record functions work on this phase's names."""
    spec = importlib.util.spec_from_file_location("uag_phase3b_base", ROOT / "scripts/verify_phase2a.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.__doc__, module.ALTER = __doc__, ALTER
    module.EVIDENCE, module.RECORD, module.CRITERIA = EVIDENCE, RECORD, CRITERIA
    module.REQUIRED_CRITERIA, module.WORDING, module.CHECKS = REQUIRED_CRITERIA, WORDING, CHECKS
    module.REPEATED_CHECKS, module.STAGE_FILES, module.LAST_CHECKS = ("research_recorded", "registry_accurate"), STAGE_FILES, LAST_CHECKS
    module.write_stage_evidence = write_stage_evidence
    module.global_state = lambda: global_state()  # looked up late, so that tests can replace it
    record_run = module.verify

    def verify_and_name(root, cache, state="pre-commit"):
        record = record_run(root, cache, state)
        record.update(phase="3B", generator="scripts/verify_phase3b.py", scope=SCOPE, limitations=LIMITATIONS)
        (Path(root) / RECORD).write_text(Context(root, cache).redact(json.dumps(record, indent=2)) + "\n", encoding="utf-8")
        return record
    module.verify = verify_and_name
    module.engine = module.load_engine()
    return module


base = load_base()
verify, main = base.verify, base.main


if __name__ == "__main__":
    sys.exit(main())
