#!/usr/bin/env python3
"""Run the Phase 1B acceptance criteria against the real pinned upstreams and record evidence.

    verify_phase1b.py --cache DIR                    every criterion, before anything is committed
    verify_phase1b.py --cache DIR --state committed  the same, after the owner approved a commit
    verify_phase1b.py --cache DIR --only NAME ...    run some checks and write nothing
    verify_phase1b.py --check                        is the stored record still usable? writes nothing

DIR is the cache filled by "upstreams.py fetch". A full run needs the network (GitHub, and one
public-library question to context7.com), Node.js 24, Claude Code and util-linux unshare. Spec Kit,
GSD Core and OpenSpec run only inside a network namespace with no network (unshare -rn), from
throwaway homes and throwaway copies of the sample projects.

The generative steps of the three workflows (writing a specification, plan, tasks and code) are
prompts for a coding agent. They were carried out once by the implementing agent; their results are
the committed sample projects. This verifier re-runs the upstream tools' own deterministic gates on
those results, replays the GSD Core continuation onto the saved paused state, and calls no model.

Exit codes: 0 every criterion is PASS; 1 a criterion is FAIL, or with --check the record is not
usable; 2 the run could not start; 3 nothing failed, but something is NOT_RUN, BLOCKED or
PARTIAL. The owner's manual session check is always NOT_RUN here, so 3 is the best result.

Phase 0 and Phase 1A keep their own verifiers and evidence, which this script reads and never
changes.

Limits: this verifier lives in the repository it judges and was written by the same agent as the
code and the sample projects under test. It is neither independent nor tamper-proof. It shows that
the workflows' artifacts pass the upstream gates and the UAG checks, not that an agent will follow
the workflow's prompts.
"""
import argparse
import fnmatch
import hashlib
import json
import os
import platform
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

import agent_instructions
import upstreams
import validate_inventory
import verify_phase0 as vp
import verify_phase1a as p1a
from verify_phase1a import Context, Steps, pinned_names, registry_entries

ROOT = Path(__file__).resolve().parent.parent
EVIDENCE = "verification/evidence/phase-1b"
RECORD = f"{EVIDENCE}/record.json"
CRITERIA = "verification/acceptance/phase-1b.json"
INTEGRATIONS = p1a.INTEGRATIONS
PHASE1A_MERGE = "5790ccb33755e5d466ee7d8c14d6a76de53e69ab"
WORK_BRANCH = "phase-1b/specification-governance"
# Files that describe Phase 0 and Phase 1A and must stay as they were merged.
HISTORICAL_FILES = (*p1a.PHASE0_FILES, "scripts/verify_phase1a.py", p1a.CRITERIA, p1a.EVIDENCE)
INTEGRATED = {"GOV-01": "superpowers", "GOV-02": "spec-kit", "GOV-03": "context7", "GOV-04": "gsd-core",
              "GOV-05": "agents-md", "GOV-06": "openspec"}
NEW = ("GOV-02", "GOV-04", "GOV-06")
DEMOS = {"spec-kit": "examples/spec-kit-demo", "gsd-core": "examples/gsd-core-demo", "openspec": "examples/openspec-demo"}

REQUIRED_CRITERIA = {f"P1B-AC{number:02d}": check for number, check in enumerate((
    "repository_state", "phase1a_baseline", "phase0_baseline", "research_recorded", "upstream_pins",
    "spec_kit_workflow", "gsd_core_workflow", "gsd_core_recovery", "openspec_workflow", "workflow_profile",
    "missing_upstream", "offline_exposure", "install_uninstall", "licensing", "registry_accurate",
    "superpowers_plugin", "completion_gate", "agent_instructions", "agent_compatibility", "claude_code_loading",
    "context7_lookup", "context7_failure", "context7_exposure", "phase0_guarantees", "unit_tests",
    "fault_injection", "global_config_unchanged", "fresh_session"), 1)}
WORDING = (28, "84667bfcf724d92f")
LOGGED_CHECKS = p1a.LOGGED_CHECKS
REPEATED_CHECKS = ("research_recorded", "agent_compatibility", "registry_accurate", "phase0_guarantees",
                   "workflow_profile")
MANUAL_CHECK = p1a.MANUAL_CHECK
STAGE_CHECKS = {
    "GOV-01": {"INTEGRATED": ["superpowers_plugin", "completion_gate", "install_uninstall"]},
    "GOV-02": {"PLANNED": ["research_recorded", "workflow_profile"],
               "INTEGRATED": ["spec_kit_workflow", "install_uninstall", "offline_exposure"]},
    "GOV-03": {"INTEGRATED": ["context7_lookup", "context7_failure", "context7_exposure"]},
    "GOV-04": {"PLANNED": ["research_recorded", "workflow_profile"],
               "INTEGRATED": ["gsd_core_workflow", "gsd_core_recovery", "install_uninstall", "offline_exposure"]},
    "GOV-05": {"INTEGRATED": ["agent_instructions", "claude_code_loading"]},
    "GOV-06": {"PLANNED": ["research_recorded", "workflow_profile"],
               "INTEGRATED": ["openspec_workflow", "install_uninstall", "offline_exposure"]},
}
for _stages in STAGE_CHECKS.values():
    _stages.setdefault("RESEARCHED", ["research_recorded"])
    _stages.setdefault("PLANNED", ["research_recorded"])
    _stages.setdefault("CONFIGURED", ["upstream_pins"])
STAGE_FILES = [f"{EVIDENCE}/registry/{u}-{s}.json" for u, stages in STAGE_CHECKS.items()
               for s in validate_inventory.STAGES[1:5] if s in stages]
REQUIRED_ARTIFACTS = {*STAGE_FILES, *(f"{EVIDENCE}/logs/{name}.log" for name in LOGGED_CHECKS)}
NEEDS_STAGES = p1a.NEEDS_STAGES
LAST_CHECKS = ("global_config_unchanged", "fresh_session")


# Content identity: as in Phase 1A, but this phase's evidence is what is left out.

def digest_of(contents):
    digest = hashlib.sha256()
    for name in sorted(contents):
        if not name.startswith(f"{EVIDENCE}/"):
            digest.update(f"{name}\0{contents[name]}\n".encode())
    return digest.hexdigest()


def tree_digest(root):
    contents = {}
    for name in vp.project_files(root):
        target = root / name
        if target.is_symlink():
            contents[name] = f"LINK:{os.readlink(target)}"
        else:
            contents[name] = vp.sha256_file(target) if target.is_file() else "DELETED"
    return digest_of(contents)


def commit_digest(root, commit):
    contents = {}
    for mode, blob, name in vp.commit_entries(root, commit):
        data = vp.blob_bytes(root, blob)
        contents[name] = f"LINK:{data.decode()}" if mode == "120000" else hashlib.sha256(data).hexdigest()
    return digest_of(contents)


# Running the upstream tools: offline, from a throwaway home, never with the caller's configuration.

# The UAG configuration of the workflow tools: each variable is the upstream's own documented switch.
UAG_NETWORK_OPT_OUTS = {"OPENSPEC_TELEMETRY": "0", "DO_NOT_TRACK": "1", "OPENSPEC_NO_UPDATE_CHECK": "1",
                        "npm_config_update_notifier": "false"}


class Tools:
    """The pinned Spec Kit, GSD Core and OpenSpec, run inside a network namespace with no network."""

    def __init__(self, ctx, steps, home=None):
        if shutil.which("unshare") is None or subprocess.run(["unshare", "-rn", "true"]).returncode != 0:
            raise RuntimeError("unshare -rn is unavailable, so the tools cannot be run without network")
        node = shutil.which("node")
        if node is None:
            raise RuntimeError("Node.js is not installed")
        self.ctx, self.steps = ctx, steps
        self.home = home or ctx.scratch(f"home-{secrets.token_hex(4)}")
        self.path = ":".join([str(ctx.cache / "GOV-02/venv/bin"), str(Path(node).parent), "/usr/bin", "/bin"])
        self.specify = ctx.cache / "GOV-02/venv/bin/specify"
        self.gsd_package = ctx.cache / "GOV-04/node_modules/@opengsd/gsd-core"
        self.gsd_tools = self.gsd_package / "gsd-core/bin/gsd-tools.cjs"
        self.openspec_bin = ctx.cache / "GOV-06/node_modules/@fission-ai/openspec/bin/openspec.js"

    def env(self, defaults=False, **extra):
        """defaults=True leaves out the opt-outs that UAG documents, to observe upstream defaults."""
        env = {"PATH": self.path, "HOME": str(self.home), "CLAUDE_CONFIG_DIR": str(self.home / ".claude"),
               "TERM": "dumb", "NO_COLOR": "1", "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
        if not defaults:
            env.update(UAG_NETWORK_OPT_OUTS)
        return {**env, **extra}

    def raw(self, command, cwd, env=None, stdin=None):
        return subprocess.run(["unshare", "-rn", "env", "-i", *(f"{k}={v}" for k, v in (env or self.env()).items()),
                               *map(str, command)], cwd=cwd, input=stdin, capture_output=True, text=True, timeout=600)

    def run(self, shown, command, cwd, expected=0, contains=(), env=None, stdin=None):
        return self.steps.command(self.ctx.redact(shown), self.raw(command, cwd, env, stdin), expected, *contains)

    def spec_kit(self, cwd, *args, **kw):
        return self.run(f"specify {' '.join(args)}", [self.specify, *args], cwd, **kw)

    def gsd(self, cwd, *args, tools=None, **kw):
        return self.run(f"gsd-tools {' '.join(args)}", ["node", tools or self.gsd_tools, *args], cwd, **kw)

    def gsd_json(self, cwd, *args, **kw):
        return parse_json(self.steps, self.gsd(cwd, *args, **kw), f"gsd-tools {' '.join(args)}")

    def openspec(self, cwd, *args, **kw):
        return self.run(f"openspec {' '.join(args)}", ["node", self.openspec_bin, *args], cwd, **kw)


def parse_json(steps, text, shown):
    try:
        return json.loads(text)
    except ValueError:
        steps.problems.append(f"{shown}: output is not JSON: {text.strip()[:200]}")
        return {}


def require_upstream(ctx, steps, label):
    """A missing upstream makes the check BLOCKED; an altered one makes it FAIL."""
    found = upstreams.verify(ctx.cache, [label], upstreams.load_lock(ctx.root), ctx.root)[label]
    if any(p.startswith("MISSING") for p in found):
        raise RuntimeError(f"{label} is not in the cache: {found[0]}")
    steps.problems += [f"{label}: {p}" for p in found]


def copy_project(ctx, source, name, git=False, ignore=("__pycache__",)):
    dest = ctx.tmp / "projects" / name
    shutil.copytree(source, dest, symlinks=True, ignore=shutil.ignore_patterns(*ignore))
    if git:
        vp.git(dest, "init", "--quiet")
    return dest


def replace(path, old, new):
    text = path.read_text(encoding="utf-8")
    if old not in text:
        raise RuntimeError(f"{path.name} lacks {old!r}")
    path.write_text(text.replace(old, new, 1), encoding="utf-8")


def unittest_run(steps, project, *modules, expected=0, contains=()):
    result = vp.run(project, sys.executable, "-B", "-m", "unittest", "-v", *modules)
    return steps.command(f"python3 -m unittest -v {' '.join(modules)} ({project.name})", result, expected, *contains) \
        + result.stderr


def evidence_accepted(steps, demo, workflow, count):
    steps.script("spec_trace", "check", "--project", demo, contains=[f"TRACED: {count} requirement(s), workflow {workflow}"])
    for claim in sorted((demo / "claims").glob("*.json")):
        steps.script("check_completion", "check", "--project", demo, claim, contains=["ACCEPTED"])
    steps.script("workflow_profile", "check", "--project", demo, contains=["VALID"])


def trace_rejects(ctx, steps, demo, cases):
    """Each case breaks a copy of the sample one way; spec_trace.py must reject it with that code."""
    rejected = {}
    for name, (mutate, code) in cases.items():
        copy = copy_project(ctx, demo, f"trace-{re.sub(r'\W+', '-', name)}-{secrets.token_hex(3)}")
        mutate(copy)
        answer = parse_json(steps, steps.script("spec_trace", "check", "--project", copy, "--json", expected=1),
                            f"spec_trace {name}")
        codes = sorted({p["code"] for p in answer.get("problems", [])})
        steps.need(answer.get("verdict") == "UNTRACED" and code in codes, f"{name}: verdict {answer.get('verdict')} {codes}")
        rejected[name] = codes
    return rejected


# Checks

def check_repository_state(ctx):
    root, steps = ctx.root, Steps(ctx)
    remote = vp.run(root, "git", "ls-remote", "origin", timeout=60)
    if remote.returncode != 0:
        raise RuntimeError(f"git ls-remote origin exited {remote.returncode}")
    refs = dict(reversed(line.split("\t")) for line in remote.stdout.splitlines())
    refs = {ref: commit for ref, commit in refs.items() if not ref.startswith("refs/pull/")}
    head, branch = vp.git(root, "rev-parse", "HEAD").strip(), vp.git(root, "branch", "--show-current").strip()
    urls = {vp.git(root, "remote", "get-url", *push, "origin").strip().removesuffix(".git") for push in ([], ["--push"])}
    steps.need(urls == {vp.REMOTE_URL}, f"origin is {sorted(urls)}")
    beyond = vp.git(root, "rev-list", "--all", "HEAD", "--not", PHASE1A_MERGE).split()
    approved = {"HEAD": PHASE1A_MERGE, "refs/heads/main": PHASE1A_MERGE,
                f"refs/heads/{vp.WORK_BRANCH}": vp.git(root, "rev-parse", f"{p1a.PHASE0_MERGE}^2").strip(),
                f"refs/heads/{p1a.WORK_BRANCH}": vp.git(root, "rev-parse", f"{PHASE1A_MERGE}^2").strip()}
    if ctx.state == "pre-commit":
        steps.need(branch == WORK_BRANCH, f"branch is {branch}")
        steps.need(head == PHASE1A_MERGE, "HEAD is not the approved Phase 1A merge")
        steps.need(not beyond, f"{len(beyond)} commit(s) beyond the Phase 1A merge; if approved, use --state committed")
        steps.need(vp.git(root, "rev-parse", "main").strip() == PHASE1A_MERGE, "local main moved")
        steps.need(refs == approved, "remote refs differ from those at the Phase 1A merge")
    else:
        steps.need(branch in (WORK_BRANCH, "main"), f"branch is {branch}")
        steps.need(vp.is_ancestor(root, PHASE1A_MERGE, head), "HEAD does not build on the Phase 1A merge")
        steps.need(bool(beyond) and commit_digest(root, "HEAD") == tree_digest(root),
                   "HEAD does not hold the files being verified")
    return steps.outcome("git ls-remote origin; git rev-list --all HEAD --not <Phase 1A merge>", state=ctx.state,
                         branch=branch, head=head, remote_refs=refs, commits_beyond_phase1a=len(beyond))


def check_phase1a_baseline(ctx):
    root, steps = ctx.root, Steps(ctx)
    clone = ctx.tmp / "phase1a-clone"
    vp.git(root, "clone", "--quiet", "--no-checkout", str(root), str(clone))
    vp.git(clone, "checkout", "--quiet", "--detach", PHASE1A_MERGE)
    steps.command("python3 scripts/verify_phase1a.py --check (clean clone of the Phase 1A merge)",
                  vp.run(clone, sys.executable, "-B", "scripts/verify_phase1a.py", "--check"), 3,
                  "EVIDENCE CURRENT. VERDICT: PARTIAL", "not passed: P1A-AC19 fresh_session NOT_RUN")
    tests = vp.run(clone, sys.executable, "-B", "-m", "unittest", "discover", "-s", "tests", "-v")
    steps.command("python3 -m unittest discover -s tests -v (same clone)", tests, 0)
    status, counts, problems = vp.judge_unit_tests(clone, tests.stdout + tests.stderr, tests.returncode)
    steps.need(status == "PASS", f"Phase 1A unit tests: {status}")
    steps.problems += problems
    steps.command("git diff --quiet <Phase 1A merge> -- Phase 0 and Phase 1A verifiers, criteria and evidence",
                  vp.run(root, "git", "diff", "--quiet", PHASE1A_MERGE, "--", *HISTORICAL_FILES), 0)
    added = vp.git(root, "ls-files", "--others", "--", vp.EVIDENCE, p1a.EVIDENCE).split()
    steps.need(not added, f"files added to the Phase 0 or Phase 1A evidence: {added}")
    return steps.outcome("verify the Phase 1A merge in a clean clone; compare its verifiers and evidence", counts=counts)


def check_research_recorded(ctx):
    steps, lock, entries = Steps(ctx), upstreams.load_lock(ctx.root), registry_entries(ctx.root)
    for label, folder in INTEGRATED.items():
        entry, pin = entries[label], lock["upstreams"][label]
        for field in validate_inventory.ASSESSMENT_FIELDS:
            steps.need(re.match(r"\d{4}-\d\d-\d\d[,: ].{10,}", entry.get("assessment", {}).get(field, "")),
                       f"{label}: no dated finding for {field}")
        steps.need(all(n in (entry.get("version_pin") or "") for n in pinned_names(pin)),
                   f"{label}: version_pin differs from the lock")
        readme = (ctx.root / INTEGRATIONS / folder / "README.md").read_text(encoding="utf-8")
        for text in (pin["url"], *pinned_names(pin), pin["license_holder"], "| License |", "service"):
            steps.need(text in readme, f"{INTEGRATIONS}/{folder}/README.md does not state {text!r}")
    return steps.outcome("compare the registry findings and integration READMEs with upstreams.lock.json",
                         fields=len(validate_inventory.ASSESSMENT_FIELDS), entries=sorted(INTEGRATED))


UPSTREAM_TARGETS = {
    "GOV-01": "GOV-01/skills/verification-before-completion/SKILL.md",
    "GOV-02": "GOV-02/venv/lib/python*/site-packages/specify_cli/core_pack/scripts/bash/check-prerequisites.sh",
    "GOV-03": "GOV-03/node_modules/@upstash/context7-mcp/dist/index.js",
    "GOV-04": "GOV-04/node_modules/@opengsd/gsd-core/gsd-core/bin/gsd-tools.cjs",
    "GOV-05": "GOV-05/README.md",
    "GOV-06": "GOV-06/node_modules/@fission-ai/openspec/dist/cli/index.js",
}


def check_upstream_pins(ctx):
    steps, lock = Steps(ctx), upstreams.load_lock(ctx.root)
    steps.script("upstreams", "verify", "--cache", ctx.cache)
    for folder in ("context7", "gsd-core", "openspec"):
        package_lock = validate_inventory.load(ctx.root / INTEGRATIONS / folder / "runtime/package-lock.json")
        scripts = [name for name, meta in package_lock["packages"].items() if meta.get("hasInstallScript")]
        steps.need(not scripts, f"{folder}: locked packages with install scripts: {scripts}")
    wheels = upstreams.pinned_wheels(ctx.root, lock["upstreams"]["GOV-02"])  # each line needs a sha256 hash
    steps.need(lock["upstreams"]["GOV-02"]["package"] in wheels, "the Spec Kit lock does not pin specify-cli")
    altered, negatives = ctx.scratch("altered-upstreams"), {}
    for label, target in UPSTREAM_TARGETS.items():
        removed = upstreams.verify(altered, [label], lock, ctx.root)[label]
        steps.need(any(p.startswith("MISSING") for p in removed), f"{label}: a removed upstream was not reported")
        shutil.copytree(ctx.cache / label, altered / label, symlinks=True)
        matches = sorted(altered.glob(target))
        if len(matches) != 1:
            raise RuntimeError(f"{label}: {target} matched {len(matches)} files")
        with matches[0].open("a", encoding="utf-8") as handle:
            handle.write("\naltered by the verifier\n")
        found = upstreams.verify(altered, [label], lock, ctx.root)[label]
        steps.need(any(p.startswith("ALTERED") for p in found), f"{label}: an altered upstream was not reported")
        negatives[label] = {"removed": removed[:1], "altered": found}
        shutil.rmtree(altered / label)
    return steps.outcome("upstreams.py verify on the real cache, then on removed and altered copies of each",
                         pins={k: pinned_names(v) for k, v in lock["upstreams"].items()}, spec_kit_wheels=len(wheels),
                         negatives=negatives)


def check_spec_kit_workflow(ctx):
    steps = Steps(ctx)
    require_upstream(ctx, steps, "GOV-02")
    tools, demo = Tools(ctx, steps), ctx.root / DEMOS["spec-kit"]
    init = ("init", "--here", "--force", "--non-interactive", "--integration", "claude", "--script", "sh",
            "--ignore-agent-tools")
    work = copy_project(ctx, demo, "spec-kit")
    tools.spec_kit(work, *init)
    for name in (".specify/memory/constitution.md", ".specify/feature.json"):
        steps.need((work / name).read_bytes() == (demo / name).read_bytes(), f"specify init changed {name}")
    skills = sorted(p.parent.name for p in (work / ".claude/skills").glob("speckit-*/SKILL.md"))
    for skill in ("speckit-constitution", "speckit-specify", "speckit-plan", "speckit-tasks", "speckit-implement"):
        steps.need(skill in skills, f"specify init did not install the {skill} skill")
    gate = ["bash", ".specify/scripts/bash/check-prerequisites.sh", "--json", "--require-tasks", "--include-tasks"]
    found = parse_json(steps, tools.run(" ".join(gate), gate, work), "check-prerequisites.sh")
    steps.need(str(found.get("FEATURE_DIR", "")).endswith("specs/001-celsius-converter")
               and "tasks.md" in found.get("AVAILABLE_DOCS", []), f"check-prerequisites.sh found {found}")
    feature = demo / "specs/001-celsius-converter"
    for name in ("spec.md", "plan.md", "tasks.md", "research.md", "data-model.md", "quickstart.md",
                 "checklists/requirements.md", "contracts/api.md"):
        steps.need((feature / name).is_file(), f"the Spec Kit sample lacks {name}")
    unittest_run(steps, work, "test_tempconv")
    evidence_accepted(steps, demo, "spec-kit", 3)
    no_tasks = copy_project(ctx, demo, "spec-kit-no-tasks")
    tools.spec_kit(no_tasks, *init)
    (no_tasks / "specs/001-celsius-converter/tasks.md").unlink()
    tools.run(" ".join(gate) + " (tasks.md removed)", gate, no_tasks, expected="non-zero", contains=["tasks.md not found"])
    spec = "specs/001-celsius-converter"
    rejected = trace_rejects(ctx, steps, demo, {
        "requirement with no entry": (lambda p: replace(p / spec / "spec.md", "- **FR-003**",
                                                        "- **FR-004**: The library MUST round to two places.\n- **FR-003**"),
                                      "E_UNTRACED"),
        "task not done": (lambda p: replace(p / spec / "tasks.md", "- [x] T008", "- [ ] T008"), "E_TASK_OPEN"),
        "claim removed": (lambda p: (p / "claims/FR-002.json").unlink(), "E_NO_EVIDENCE"),
        "test that does not name it": (lambda p: replace(p / "test_tempconv.py", "FR-002", "FR-0O2"), "E_TEST_UNLINKED"),
    })
    return steps.outcome("specify init and check-prerequisites.sh on copies of examples/spec-kit-demo; "
                         "spec_trace.py and check_completion.py", skills=skills, rejected=rejected)


GSD_PHASES = (("1", "01-core-list", "01-01"), ("2", "02-reporting", "02-01"))


def gsd_phase_gates(tools, steps, work):
    for number, folder, plan in GSD_PHASES:
        phase = f".planning/phases/{folder}"
        tools.gsd(work, "verify", "phase-completeness", number, contains=['"complete": true'])
        status = tools.gsd_json(work, "verification", "status", phase)
        steps.need(status.get("status") == "passed", f"phase {number} verification is {status.get('status')}")
        tools.gsd(work, "verify", "plan-structure", f"{phase}/{plan}-PLAN.md", "--raw", contains=["valid"])
        tools.gsd(work, "verify-summary", f"{phase}/{plan}-SUMMARY.md", "--raw", contains=["passed"])
        tools.gsd(work, "verify", "artifacts", f"{phase}/{plan}-PLAN.md", "--raw", contains=["valid"])
        tools.gsd(work, "verify", "key-links", f"{phase}/{plan}-PLAN.md", "--raw", contains=["valid"])


def check_gsd_core_workflow(ctx):
    steps = Steps(ctx)
    require_upstream(ctx, steps, "GOV-04")
    tools, demo = Tools(ctx, steps), ctx.root / DEMOS["gsd-core"]
    work = copy_project(ctx, demo, "gsd-core", git=True, ignore=("__pycache__", "recovery"))
    tools.run("node bin/install.js --claude --local --no-legacy-cleanup",
              ["node", tools.gsd_package / "bin/install.js", "--claude", "--local", "--no-legacy-cleanup"], work)
    local = work / ".claude/gsd-core/bin/gsd-tools.cjs"
    steps.need(local.is_file(), "the local install did not place gsd-tools in the project")
    health = tools.gsd_json(work, "validate", "health", tools=local)
    steps.need(health.get("status") == "healthy" and not health.get("errors") and not health.get("warnings"),
               f"validate health: {health.get('status')} {health.get('errors')} {health.get('warnings')}")
    analysis = tools.gsd_json(work, "roadmap", "analyze")
    steps.need((analysis.get("completed_phases"), analysis.get("progress_percent")) == (2, 100),
               f"roadmap analyze: {analysis.get('completed_phases')} phases, {analysis.get('progress_percent')}%")
    gsd_phase_gates(tools, steps, work)
    unittest_run(steps, work, "test_todo", "test_report")
    evidence_accepted(steps, demo, "gsd-core", 3)
    gaps = {}
    copy = copy_project(ctx, demo, "gsd-no-summary", git=True, ignore=("__pycache__", "recovery"))
    (copy / ".planning/phases/02-reporting/02-01-SUMMARY.md").unlink()
    found = parse_json(steps, tools.gsd(copy, "verify", "phase-completeness", "2", expected=1,
                                        contains=["Plans without summaries"]), "phase-completeness")
    gaps["plan without summary"] = found.get("incomplete_plans")
    copy = copy_project(ctx, demo, "gsd-changed-code", git=True, ignore=("__pycache__", "recovery"))
    replace(copy / "report.py", "return f\"", "return \"changed \" + f\"")
    stale = tools.gsd_json(copy, "verification", "status", ".planning/phases/02-reporting")
    steps.need(stale.get("status") == "stale", f"changed code after verification is {stale.get('status')}, not stale")
    gaps["code changed after verification"] = stale.get("status")
    copy = copy_project(ctx, demo, "gsd-milestone", git=True, ignore=("__pycache__", "recovery"))
    done = tools.gsd_json(copy, "milestone", "complete", "v1.0", "--name", "Todo list", "--confirm")
    steps.need(done.get("archived", {}).get("phases") is True
               and (copy / ".planning/milestones/v1.0-phases/02-reporting/02-VERIFICATION.md").is_file(),
               f"milestone complete did not archive the phases: {done.get('archived')}")
    rejected = trace_rejects(ctx, steps, demo, {
        "requirement with no entry": (lambda p: replace(p / ".planning/REQUIREMENTS.md", "### Reporting",
                                                        "### Reporting\n\n- [ ] **TODO-04**: User can export the list"),
                                      "E_UNTRACED"),
        "no plan names it": (lambda p: replace(p / ".planning/phases/02-reporting/02-01-PLAN.md",
                                               "requirements: [TODO-03]", "requirements: []"), "E_NO_TASK"),
        "plan not summarized": (lambda p: (p / ".planning/phases/02-reporting/02-01-SUMMARY.md").unlink(), "E_TASK_OPEN"),
    })
    return steps.outcome("GSD Core local install and gsd-tools gates on copies of examples/gsd-core-demo; "
                         "spec_trace.py and check_completion.py", health=health.get("status"), gaps=gaps,
                         milestone=done.get("version"), rejected=rejected)


# Files that the continuation of the paused session changes or removes, and the two it adds.
RESUME_CHANGES = {".planning/STATE.md", ".planning/ROADMAP.md", ".planning/REQUIREMENTS.md", ".planning/state.json",
                  ".planning/HANDOFF.json", ".planning/phases/02-reporting/.continue-here.md", "report.py"}
RESUME_ADDS = {".planning/phases/02-reporting/02-01-SUMMARY.md", ".planning/phases/02-reporting/02-VERIFICATION.md"}


def files_of(base, skip=()):
    return {p.relative_to(base).as_posix() for p in base.rglob("*")
            if p.is_file() and "__pycache__" not in p.parts and p.relative_to(base).parts[0] not in skip}


def check_gsd_core_recovery(ctx):
    steps = Steps(ctx)
    require_upstream(ctx, steps, "GOV-04")
    tools, demo = Tools(ctx, steps), ctx.root / DEMOS["gsd-core"]
    paused = copy_project(ctx, demo / "recovery/paused", "gsd-paused", git=True)
    snapshot = tools.gsd_json(paused, "state-snapshot")
    session = snapshot.get("session") or {}
    steps.need((snapshot.get("current_phase"), snapshot.get("status")) == ("2", "executing"),
               f"state-snapshot: phase {snapshot.get('current_phase')}, {snapshot.get('status')}")
    steps.need("next task 2" in str(session.get("stopped_at")), f"stopped at {session.get('stopped_at')!r}")
    resume_file = session.get("resume_file") or "none"
    steps.need((paused / resume_file).is_file(), f"the resume file {resume_file} is missing")
    sessions = tools.gsd_json(paused, "state", "sessions")
    steps.need([h.get("file") for h in sessions.get("handoffs", [])] == ["HANDOFF.json"], "the handoff is not found")
    handoff = json.loads((paused / ".planning/HANDOFF.json").read_text(encoding="utf-8"))
    steps.need(handoff.get("status") == "paused" and handoff.get("phase") == "2"
               and [t["name"] for t in handoff.get("remaining_tasks", [])] == ["Implement summary"],
               "HANDOFF.json does not name the remaining task")
    found = parse_json(steps, tools.gsd(paused, "verify", "phase-completeness", "2", expected=1), "phase-completeness")
    steps.need(found.get("incomplete_plans") == ["02-01-PLAN.md"], f"gap found: {found.get('incomplete_plans')}")
    for number, folder, _plan in GSD_PHASES:
        status = tools.gsd_json(paused, "verification", "status", f".planning/phases/{folder}").get("status")
        steps.need(status == ("passed" if number == "1" else "missing"), f"paused phase {number} verification is {status}")
    # records/, claims/ and README.md are UAG's additions to the sample, not part of the GSD Core project.
    final = files_of(demo, skip=("records", "claims", "recovery", "README.md"))
    saved = files_of(demo / "recovery/paused")
    for name in sorted(saved - RESUME_CHANGES):
        steps.need(name in final and (demo / name).read_bytes() == (demo / "recovery/paused" / name).read_bytes(),
                   f"{name} differs between the paused state and the finished project")
    steps.need(final - saved == RESUME_ADDS, f"the continuation added {sorted(final - saved)}")
    tools.gsd(paused, "state", "session-resume", "--action", "execute plan 02-01 task 2", "--handoff", "HANDOFF.json")
    for name in (".planning/HANDOFF.json", ".planning/phases/02-reporting/.continue-here.md"):
        (paused / name).unlink()
    for name in ("report.py", *sorted(RESUME_ADDS)):
        shutil.copy(demo / name, paused / name)
    unittest_run(steps, paused, "test_todo", "test_report")
    tools.gsd(paused, "state", "advance-plan")
    tools.gsd(paused, "verify", "phase-completeness", "2", contains=['"complete": true'])
    completed = tools.gsd_json(paused, "phase", "complete", "2")
    steps.need((completed.get("completed_phase"), completed.get("is_last_phase")) == ("2", True),
               f"phase complete: {completed.get('completed_phase')} last {completed.get('is_last_phase')}")
    analysis = tools.gsd_json(paused, "roadmap", "analyze")
    steps.need((analysis.get("completed_phases"), analysis.get("progress_percent")) == (2, 100),
               f"after resuming: {analysis.get('completed_phases')} phases, {analysis.get('progress_percent')}%")
    return steps.outcome("gsd-tools on a copy of the saved paused state, then the continuation replayed onto it",
                         stopped_at=session.get("stopped_at"), next_action=handoff.get("next_action"),
                         gap=found.get("incomplete_plans"))


def check_openspec_workflow(ctx):
    steps = Steps(ctx)
    require_upstream(ctx, steps, "GOV-06")
    tools, demo = Tools(ctx, steps), ctx.root / DEMOS["openspec"]
    change = "openspec/changes/handle-blank-names"
    work = copy_project(ctx, demo, "openspec", git=True)
    tools.openspec(work, "init", "--tools", "claude", "--scope", "project")
    steps.need(files_of(work / "openspec") == files_of(demo / "openspec") and all(
        (work / "openspec" / n).read_bytes() == (demo / "openspec" / n).read_bytes() for n in files_of(demo / "openspec")),
        "openspec init changed the existing openspec/ directory")
    steps.need((work / ".claude/skills/openspec-propose/SKILL.md").is_file(), "the project-scope skills are missing")
    tools.openspec(work, "validate", "handle-blank-names", "--strict", contains=["is valid"])
    status = parse_json(steps, tools.openspec(work, "status", "--change", "handle-blank-names", "--json"), "status")
    steps.need(status.get("isComplete") is True, f"openspec status: {str(status)[:200]}")
    apply = parse_json(steps, tools.openspec(work, "instructions", "apply", "--change", "handle-blank-names", "--json"),
                       "instructions apply")
    steps.need(apply.get("state") == "all_done", f"apply state is {apply.get('state')}: {apply.get('progress')}")
    baseline = copy_project(ctx, demo / "baseline", "openspec-baseline")
    unittest_run(steps, baseline, "test_greet")
    shutil.copy(demo / "test_greet.py", baseline / "test_greet.py")
    before = unittest_run(steps, baseline, "test_greet", expected="non-zero")
    steps.need("test_greets_by_name (test_greet.ExistingGreetingTests.test_greets_by_name) ... ok" in before,
               "the existing test does not pass on the existing code")
    steps.need((demo / "greet.py").read_bytes() != (demo / "baseline/greet.py").read_bytes(), "greet.py was not changed")
    unittest_run(steps, work, "test_greet")
    evidence_accepted(steps, demo, "openspec", 2)
    tools.openspec(work, "archive", "handle-blank-names", "--yes", contains=["Specs updated successfully"])
    spec = work / "openspec/specs/greeting/spec.md"
    merged = spec.read_text(encoding="utf-8") if spec.is_file() else ""
    steps.need("### Requirement: Greeting by name" in merged and "### Requirement: Blank name fallback" in merged,
               "archive did not merge the requirements into openspec/specs/greeting/spec.md")
    tools.openspec(work, "validate", "--all", "--strict")
    refused = {}
    copy = copy_project(ctx, demo, "openspec-open-task", git=True)
    replace(copy / change / "tasks.md", "- [x] 2.2", "- [ ] 2.2")
    # Non-interactive archive refuses open tasks; --yes would only warn and archive anyway.
    answer = parse_json(steps, tools.openspec(copy, "archive", "handle-blank-names", "--json", expected=1), "archive")
    refused["incomplete task"] = [s.get("code") for s in answer.get("status", [])]
    steps.need("archive_tasks_incomplete" in refused["incomplete task"] and (copy / change).is_dir(),
               f"a change with an open task was not refused: {refused['incomplete task']}")
    copy = copy_project(ctx, demo, "openspec-no-scenario", git=True)
    path = copy / change / "specs/greeting/spec.md"
    path.write_text(path.read_text(encoding="utf-8").replace("#### Scenario:", "Scenario:"), encoding="utf-8")
    refused["requirement without scenario"] = tools.openspec(copy, "validate", "handle-blank-names", "--strict",
                                                             expected="non-zero")[-200:]
    rejected = trace_rejects(ctx, steps, demo, {
        "requirement with no entry": (lambda p: replace(p / change / "specs/greeting/spec.md", "### Requirement: Blank",
                                                        "### Requirement: Shouting\nThe system SHALL shout.\n\n"
                                                        "#### Scenario: Loud\n- **WHEN** asked\n- **THEN** it shouts\n\n"
                                                        "### Requirement: Blank"), "E_UNTRACED"),
        "claim removed": (lambda p: (p / "claims/blank-name-fallback.json").unlink(), "E_NO_EVIDENCE"),
        "task not done": (lambda p: replace(p / change / "tasks.md", "- [x] 2.2", "- [ ] 2.2"), "E_TASK_OPEN"),
    })
    return steps.outcome("openspec init, validate, status, instructions and archive on copies of examples/openspec-demo; "
                         "the baseline project; spec_trace.py and check_completion.py", refused=refused, rejected=rejected)


def write_profile(base, name, workflows, extra=()):
    project = base / name
    project.mkdir(parents=True)
    (project / "uag-profile.json").write_text(json.dumps(
        {"schema": "uag-profile/1", "specification_workflows": workflows, "superpowers": True}))
    for folder in extra:
        (project / folder).mkdir(parents=True)
    return project


OWNER_PREFIX = {"spec-kit": "spec kit", "gsd-core": "gsd core", "openspec": "openspec"}


def check_workflow_profile(ctx):
    steps, base = Steps(ctx), Path(tempfile.mkdtemp(dir=ctx.tmp)) if ctx.tmp else Path(tempfile.mkdtemp())
    owners = {}
    for workflow, demo in DEMOS.items():
        answer = parse_json(steps, steps.script("workflow_profile", "ownership", "--project", ctx.root / demo, "--json"),
                            workflow)
        steps.need(answer.get("verdict") == "VALID" and answer.get("selected") == workflow, f"{demo}: {answer.get('verdict')}")
        owners[workflow] = owner = answer.get("ownership") or {}
        steps.need(owner.get("test-first development") == "Superpowers test-driven-development"
                   and owner.get("debugging") == "Superpowers systematic-debugging"
                   and str(owner.get("completion claims")).startswith("UAG check_completion.py")
                   and str(owner.get("traceability")).startswith("UAG spec_trace.py"), f"{workflow}: ownership {owner}")
        for step in ("specification", "planning", "workflow verification"):
            steps.need(str(owner.get(step)).lower().startswith(OWNER_PREFIX[workflow]), f"{workflow} does not own {step}")
    steps.need("not Superpowers" in str(owners.get("gsd-core", {}).get("workflow verification")),
               "the GSD Core and Superpowers split of verification is not recorded")
    rejected = {}
    for name, workflows, extra, code in (("two selected", ["spec-kit", "openspec"], (), "E_CONFLICT"),
                                         ("three selected", ["spec-kit", "gsd-core", "openspec"], (), "E_CONFLICT"),
                                         ("unknown name", ["speckit"], (), "E_UNKNOWN_WORKFLOW"),
                                         ("other workflow's files", ["openspec"], (".planning",), "E_UNSELECTED_PRESENT")):
        project = write_profile(base, re.sub(r"\W+", "-", name), workflows, extra)
        answer = parse_json(steps, steps.script("workflow_profile", "check", "--project", project, "--json", expected=1), name)
        codes = sorted({p["code"] for p in answer.get("problems", [])})
        steps.need(code in codes, f"{name}: rejected for {codes}, not {code}")
        rejected[name] = codes
    project = base / "no-profile"
    project.mkdir()
    steps.script("workflow_profile", "check", "--project", project, expected=1, contains=["E_PROFILE"])
    project = write_profile(base, "none-selected", [])
    steps.script("workflow_profile", "check", "--project", project, contains=["VALID: specification workflow none"])
    return steps.outcome("workflow_profile.py on the three samples and on rejected profiles", rejected=rejected,
                         gsd_core_owners=owners.get("gsd-core"))


WORKFLOW_CHECKS = ("spec_kit_workflow", "gsd_core_workflow", "gsd_core_recovery", "openspec_workflow", "offline_exposure")


def check_missing_upstream(ctx):
    steps, empty = Steps(ctx), ctx.scratch("missing-upstreams")
    shown = steps.script("upstreams", "verify", "--cache", empty, expected=1)
    found = upstreams.verify(empty, list(INTEGRATED), upstreams.load_lock(ctx.root), ctx.root)
    for label in INTEGRATED:
        steps.need(f"FAILED   {label}" in shown and any(p.startswith("MISSING") for p in found[label]),
                   f"{label}: absence was not reported")
    without = Context(ctx.root, empty, ctx.scratch("missing-run"), ctx.state)
    statuses = {}
    for name in WORKFLOW_CHECKS:
        criterion = {"id": name, "task": "", "check": name, "description": ""}
        result = vp.run_criteria([criterion], {name: lambda _root, n=name: CHECKS[n](without)}, ctx.root)[0]
        statuses[name] = result["status"]
        steps.need(result["status"] in ("BLOCKED", "FAIL"), f"{name} is {result['status']} with no upstream")
    project = write_profile(ctx.scratch("missing-workflow"), "openspec-selected", ["openspec"])
    steps.script("spec_trace", "check", "--project", project, expected=1, contains=["E_NO_REQUIREMENTS"])
    return steps.outcome("upstreams.py verify and every workflow check against an empty cache", statuses=statuses)


CAPTURE_JS = r"""// Records every outbound request a Node process attempts, and lets none through.
const fs = require('fs'), log = process.env.UAG_CAPTURE_LOG;
const note = (kind, data) => { try { fs.appendFileSync(log, JSON.stringify({ kind, ...data }) + '\n'); } catch {} };
const text = (b) => (b == null ? '' : typeof b === 'string' ? b : Buffer.isBuffer(b) ? b.toString() : (() => { try { return JSON.stringify(b); } catch { return String(b); } })());
globalThis.fetch = async (url, options = {}) => { note('fetch', { url: String(url), method: options.method || 'GET', body: text(options.body) }); throw new TypeError('fetch failed (blocked by the UAG capture)'); };
for (const name of ['http', 'https']) {
  const mod = require(name);
  for (const fn of ['request', 'get']) {
    mod[fn] = function (...args) {
      const a = args.find((x) => x && typeof x === 'object' && !(x instanceof URL)) || {}; const u = args.find((x) => typeof x === 'string' || x instanceof URL);
      note(name, { url: u ? String(u) : `${a.protocol || name + ':'}//${a.hostname || a.host}${a.path || ''}`, method: a.method || 'GET' });
      const req = new (require('events'))(); req.end = req.write = req.setTimeout = req.destroy = () => req;
      process.nextTick(() => req.emit('error', new Error('blocked by the UAG capture'))); return req; };
  }
}
const net = require('net'); const connect = net.Socket.prototype.connect;
net.Socket.prototype.connect = function (...args) { const o = args[0]; if (!(o && o.path) && typeof o !== 'string') note('socket', { target: typeof o === 'object' ? `${o.host}:${o.port}` : String(o) }); return connect.apply(this, args); };
const cp = require('child_process');
for (const fn of ['spawn', 'execFile', 'exec', 'spawnSync', 'execFileSync', 'execSync']) { const orig = cp[fn]; cp[fn] = function (...args) { note('spawn', { command: [args[0], ...(Array.isArray(args[1]) ? args[1] : [])].map(String).join(' ').slice(0, 300) }); return orig.apply(this, args); }; }
"""
CAPTURE_PY = r'''"""Records every outbound connection a Python process attempts, and lets none through."""
import json, os, socket
def _note(kind, **data):
    with open(os.environ["UAG_CAPTURE_LOG"], "a") as handle:
        handle.write(json.dumps({"kind": kind, **data}) + "\n")
_connect = socket.socket.connect
def _blocked(self, address):
    if self.family in (socket.AF_INET, socket.AF_INET6):
        _note("socket", target=str(address))
        raise OSError("blocked by the UAG capture")
    return _connect(self, address)
def _lookup(host, *args, **kwargs):
    _note("dns", host=str(host))
    raise socket.gaierror("blocked by the UAG capture")
socket.socket.connect, socket.getaddrinfo = _blocked, _lookup
'''
# What each tool was found to contact in its default configuration, as stated in its README. npm's own
# update notifier, started by GSD Core's hook, checks at most once a day, so it may or may not appear.
EXPECTED_DESTINATIONS = {"GOV-02": {"dns api.github.com"}, "GOV-04": {"spawn npm view @opengsd/gsd-core version"},
                         "GOV-06": {"fetch POST https://edge.openspec.dev/batch/"}}
ALLOWED_DESTINATIONS = {**EXPECTED_DESTINATIONS,
                        "GOV-04": {*EXPECTED_DESTINATIONS["GOV-04"], "https https://registry.npmjs.org/npm",
                                   "https https://registry.npmjs.org/@opengsd%2fgsd-core"}}
# GSD Core's SessionStart update check has no upstream switch (hooks/gsd-check-update.js at 1.26.0).
UAG_RESIDUAL = {"GOV-02": set(), "GOV-06": set(), "GOV-04": {
    "spawn npm view @opengsd/gsd-core version", "https https://registry.npmjs.org/@opengsd%2fgsd-core"}}
# The spawn is always seen; npm's request only when npm reaches it before the capture stops waiting.
UAG_RESIDUAL_SEEN = {**UAG_RESIDUAL, "GOV-04": {"spawn npm view @opengsd/gsd-core version"}}


def destination(entry):
    kind = entry["kind"]
    if kind == "spawn":
        return f"spawn {entry['command']}" if entry["command"].startswith("npm ") else None
    value = entry.get("url") or entry.get("host") or entry.get("target")
    return f"{kind} {entry['method']} {value}" if kind == "fetch" else f"{kind} {value}"


def check_offline_exposure(ctx):
    steps = Steps(ctx)
    for label in NEW:
        require_upstream(ctx, steps, label)
    tools = Tools(ctx, steps)
    marker = f"UAGMARKER{secrets.token_hex(8)}"
    capture = ctx.scratch("capture")
    (capture / "capture.cjs").write_text(CAPTURE_JS, encoding="utf-8")
    (capture / "sitecustomize.py").write_text(CAPTURE_PY, encoding="utf-8")
    probe = tools.raw([sys.executable, "-c", "import socket; socket.create_connection(('192.0.2.1', 443), 3)"], capture)
    steps.need(probe.returncode != 0, "the network namespace allowed a connection")
    observed, sent = {}, {}
    for label, configuration in ((label, c) for label in NEW for c in ("upstream default", "UAG configuration")):
        project = ctx.scratch(f"exposure-{label}-{configuration.split()[0].lower()}")
        (project / f"notes_{marker}.py").write_text("API_TOKEN" + f" = '{marker}'\n", encoding="utf-8")  # split, as in Phase 0's own scanner samples
        vp.git(project, "init", "--quiet")
        log = capture / f"{label}-{configuration.split()[0]}.jsonl"
        log.write_text("")
        tools.home = ctx.scratch(f"exposure-home-{label}-{configuration.split()[0].lower()}")
        env = tools.env(defaults=configuration == "upstream default", UAG_CAPTURE_LOG=log,
                        NODE_OPTIONS=f"--require={capture / 'capture.cjs'}", PYTHONPATH=capture)
        if label == "GOV-02":
            commands = [["specify", "init", "--here", "--force", "--non-interactive", "--integration", "claude",
                         "--script", "sh", "--ignore-agent-tools"], ["specify", "version"],
                        ["bash", ".specify/scripts/bash/check-prerequisites.sh", "--json", "--paths-only"]]
            if configuration == "upstream default":  # an explicit update command, which UAG does not use
                commands.append(["specify", "self", "check"])
        elif label == "GOV-04":
            commands = [["node", tools.gsd_package / "bin/install.js", "--claude", "--local", "--no-legacy-cleanup"],
                        ["node", ".claude/gsd-core/bin/gsd-tools.cjs", "validate", "health"],
                        ["bash", "-c", "node .claude/hooks/gsd-check-update.js; sleep 3"]]
        else:
            once = [["node", tools.openspec_bin, *args] for args in
                    (["init", "--tools", "claude", "--scope", "project"], ["list"], ["validate", "--all"])]
            commands = once + once  # the first run only shows the telemetry notice
        for command in commands:
            tools.raw(command, project, env, stdin=json.dumps({"session_id": "uag", "cwd": str(project)}))
        entries = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
        found = sorted({d for d in map(destination, entries) if d})
        observed[f"{label} {configuration}"] = found
        sent[f"{label} {configuration}"] = [re.sub(r"phc_\w+", "phc_[public project key, withheld]", e["body"])[:300]
                                            for e in entries if e.get("body")]
        steps.need(marker not in log.read_text(encoding="utf-8"), f"{label} {configuration}: the planted marker was sent")
        steps.need(set(found) <= ALLOWED_DESTINATIONS[label], f"{label} {configuration}: undocumented destination {found}")
        if configuration == "upstream default":  # also shows that the capture saw the documented call
            steps.need(EXPECTED_DESTINATIONS[label] <= set(found), f"{label} default: contacted only {found}")
        else:  # under UAG's configuration only what no upstream option turns off may remain, and it does run
            steps.need(set(found) <= UAG_RESIDUAL[label], f"{label} with the UAG opt-outs: contacted {found}")
            steps.need(UAG_RESIDUAL_SEEN[label] <= set(found), f"{label} with the UAG opt-outs: the capture missed {found}")
    for body in sent.get("GOV-06 upstream default", []):
        steps.need('"event":"command_executed"' in body and "properties" in body, f"unexpected telemetry body: {body}")
    for label in INTEGRATED:
        readme = (ctx.root / INTEGRATIONS / INTEGRATED[label] / "README.md").read_text(encoding="utf-8")
        for item in ALLOWED_DESTINATIONS.get(label, ()):
            host = re.search(r"[\w.-]+\.(?:dev|com|org)|npm view", item)[0]
            steps.need(host in readme, f"{INTEGRATED[label]}/README.md does not record {host}")
    return steps.outcome("the three tools with a planted marker, in their default and UAG configurations, "
                         "with every outbound call recorded and blocked, inside a namespace with no network",
                         destinations=observed, telemetry_bodies=sent.get("GOV-06 upstream default", [])[:2])


# Install and uninstall: before-and-after comparisons against the leftovers each README documents.

def snapshot(base):
    """{relative path: content digest, "dir" or "link:<target>"}; .git is left out."""
    found = {}
    for top, dirs, files in os.walk(base):
        rel_top = Path(top).relative_to(base)
        if rel_top.parts[:1] == (".git",):
            continue
        for name in dirs + files:
            path, rel = Path(top) / name, (rel_top / name).as_posix()
            if rel == ".git":
                continue
            found[rel] = f"link:{os.readlink(path)}" if path.is_symlink() else "dir" if path.is_dir() \
                else vp.sha256_file(path)
    return found


def changes(before, after, ignored=()):
    left = {p: v for p, v in after.items() if before.get(p) != v
            and not any(fnmatch.fnmatchcase(p, pattern) for pattern in ignored)}
    lost = sorted(p for p in before if p not in after)
    return left, lost


def documented(root, folder):
    """{"project": [...], "home": [...]}: the patterns in the README's 'Left after removal' list."""
    text = (root / INTEGRATIONS / folder / "README.md").read_text(encoding="utf-8")
    section = re.split(r"^#+ ", text.split("### Left after removal", 1)[-1], maxsplit=1, flags=re.M)[0] \
        if "### Left after removal" in text else ""
    patterns = {"project": [], "home": []}
    for where, pattern in re.findall(r"^- `(project|home):([^`]+)`", section, re.M):
        patterns[where].append(pattern)
    return patterns


def compare(steps, label, where, left, patterns):
    covered = {p for p in left if any(fnmatch.fnmatchcase(p, pat) for pat in patterns)}
    covered |= {p for p, v in left.items() if v == "dir" and any(c.startswith(p + "/") for c in covered)}
    unexplained = sorted(set(left) - covered)
    unused = [pat for pat in patterns if not any(fnmatch.fnmatchcase(p, pat) for p in left)]
    steps.need(not unexplained, f"{label}: undocumented {where} leftovers: {unexplained[:8]}")
    steps.need(not unused, f"{label}: documented {where} leftovers that did not occur: {unused}")
    return {"entries": len(left), "documented": patterns}


def check_install_uninstall(ctx):
    steps, results = Steps(ctx), {}
    for label in ("GOV-01", *NEW):
        require_upstream(ctx, steps, label)
    tools = Tools(ctx, steps)

    def project(name):
        base = ctx.scratch(f"install-{name}")
        (base / "app.py").write_text("print('theirs')\n")
        vp.git(base, "init", "--quiet")
        return base

    # GOV-01 Superpowers, in a throwaway Claude Code configuration.
    home = ctx.scratch("install-superpowers-home")

    def claude(*args):
        return steps.command(ctx.redact(" ".join(["claude", *map(str, args)])), p1a.claude(home, *args), 0)
    claude("plugin", "list", "--json")
    before = snapshot(home)
    claude("plugin", "marketplace", "add", ctx.cache / "GOV-01")
    claude("plugin", "install", "superpowers@superpowers-dev")
    installed = len(snapshot(home)) - len(before)
    claude("plugin", "uninstall", "superpowers@superpowers-dev")
    claude("plugin", "marketplace", "remove", "superpowers-dev")
    left, lost = changes(before, snapshot(home), ignored=(".claude/.claude.json", ".claude/backups/*"))
    steps.need(not lost, f"GOV-01: removal deleted {lost}")
    cache = ".claude/plugins/cache/superpowers-dev/"
    for name in left:
        path = home / name
        steps.need(name.startswith(cache) or not path.is_file() or "superpowers" not in path.read_text(errors="replace"),
                   f"GOV-01: {name} still names the plugin")
    results["GOV-01"] = {"installed_entries": installed,
                         "left": compare(steps, "GOV-01", "home", left, documented(ctx.root, "superpowers")["home"])}

    def measure(label, folder, base, install, remove, complete):
        tools.home = ctx.scratch(f"install-{folder}-home")
        before_project, before_home = snapshot(base), snapshot(tools.home)
        install(base)
        installed = len(snapshot(base)) - len(before_project)
        remove(base)
        patterns = documented(ctx.root, folder)
        left, lost = changes(before_project, snapshot(base))
        steps.need(not lost, f"{label}: removal deleted {lost}")
        home_left, home_lost = changes(before_home, snapshot(tools.home))
        steps.need(not home_lost, f"{label}: removal deleted {home_lost} from the home directory")
        result = {"installed_entries": installed, "left": compare(steps, label, "project", left, patterns["project"]),
                  "home_left": compare(steps, label, "home", home_left, patterns["home"])}
        complete(base)
        after, _ = changes(before_project, snapshot(base))
        steps.need(not after, f"{label}: the complete removal in the README leaves {sorted(after)[:8]}")
        results[label] = result

    def remove_paths(*names):
        def remove(base):
            for name in names:
                for path in sorted(base.glob(name), reverse=True):
                    if path.is_dir() and not path.is_symlink():
                        shutil.rmtree(path)
                    else:
                        path.unlink()
        return remove

    init = ("init", "--here", "--force", "--non-interactive", "--integration", "claude", "--script", "sh",
            "--ignore-agent-tools")
    measure("GOV-02", "spec-kit", project("spec-kit"), lambda b: tools.spec_kit(b, *init),
            lambda b: tools.spec_kit(b, "integration", "uninstall", "claude"), remove_paths(".specify"))
    installer = tools.gsd_package / "bin/install.js"
    measure("GOV-04", "gsd-core", project("gsd-core"),
            lambda b: tools.run("node bin/install.js --claude --local --no-legacy-cleanup",
                                ["node", installer, "--claude", "--local", "--no-legacy-cleanup"], b),
            lambda b: tools.run("node bin/install.js --claude --local --uninstall",
                                ["node", installer, "--claude", "--local", "--uninstall"], b),
            remove_paths(".claude/settings.local.json", ".claude/agents", ".claude/commands", ".claude"))
    measure("GOV-06", "openspec", project("openspec"),
            lambda b: tools.openspec(b, "init", "--tools", "claude", "--scope", "project"),
            remove_paths("openspec", ".claude/skills/openspec-*"),  # the upstream guide's steps 2 and 3
            remove_paths(".claude/skills/openspec", ".agents/skills/openspec*", ".agents/skills/.openspec-target",
                         ".agents/skills", ".agents", ".claude/skills", ".claude"))
    return steps.outcome("install and remove each tool in throwaway projects and homes; compare before and after "
                         "with the leftovers each integration README documents", results=results)


def check_licensing(ctx):
    steps, lock = Steps(ctx), upstreams.load_lock(ctx.root)
    notices = (ctx.root / "THIRD_PARTY_NOTICES.md").read_text(encoding="utf-8")
    texts = {}
    for label, entry in lock["upstreams"].items():
        if entry["kind"] == "git":
            license_file = ctx.cache / label / "LICENSE"
        elif entry["kind"] == "npm":
            license_file = ctx.cache / label / "node_modules" / entry["package"] / "LICENSE"
        else:
            license_file = upstreams.site_packages(ctx.cache / label) / \
                f"{entry['module']}-{entry['version']}.dist-info/licenses/LICENSE"
        texts[label] = license_file.read_text(encoding="utf-8")
        steps.need(entry["license"] == "MIT" and "Permission is hereby granted, free of charge" in texts[label],
                   f"{label}: the license is not the recorded MIT license")
        steps.need(entry["license_holder"] in texts[label], f"{label}: the license names another holder")
        for text in (entry["license_holder"], *pinned_names(entry)):
            steps.need(text in notices, f"THIRD_PARTY_NOTICES.md does not state {text!r}")
    sdk = validate_inventory.load(ctx.root / INTEGRATIONS / "gsd-core/runtime/package-lock.json")["packages"]
    sdk = sdk.get("node_modules/@anthropic-ai/claude-agent-sdk", {})
    readme = (ctx.root / INTEGRATIONS / "gsd-core/README.md").read_text(encoding="utf-8")
    steps.need(sdk.get("license") == "SEE LICENSE IN README.md" and "claude-agent-sdk" in readme,
               "the Claude Agent SDK license is not as recorded in the GSD Core README")
    for folder in DEMOS.values():
        text = (ctx.root / folder / "README.md").read_text(encoding="utf-8")
        steps.need("License" in text and "MIT" in text, f"{folder}/README.md does not state the template license")
    steps.script("upstreams", "vendored", "--cache", ctx.cache, contains=["NO UPSTREAM FILE IS COPIED"])
    planted = ctx.scratch("planted-copy")
    vp.git(planted, "init", "--quiet")
    template = upstreams.site_packages(ctx.cache / "GOV-02") / "specify_cli/core_pack/templates/spec-template.md"
    (planted / "spec-template.md").write_bytes(template.read_bytes())
    found = upstreams.vendored(ctx.cache, lock, planted)
    steps.need(any(p.startswith("COPIED: spec-template.md") for p in found), "a copied Spec Kit template was not reported")
    return steps.outcome("compare licenses and notices with the pins; upstreams.py vendored", planted_copy=found)


def check_registry_accurate(ctx):
    steps, lock, entries = Steps(ctx), upstreams.load_lock(ctx.root), registry_entries(ctx.root)
    steps.script("validate_inventory", contains=["VALID: 21 repositories"])
    for label, entry in entries.items():
        claim = tuple(entry.get(f) for f in ("integration_status", "verification_status"))
        if label in INTEGRATED:
            steps.need(claim == ("INTEGRATED", "NOT_RUN"), f"{label}: Phase 1 may claim INTEGRATED and NOT_RUN, not {claim}")
            steps.need(entry["evidence"] == [f for f in STAGE_FILES if f"/{label}-" in f], f"{label}: cites other evidence")
            steps.need(all(n in entry["version_pin"] for n in pinned_names(lock["upstreams"][label])),
                       f"{label}: version_pin differs from the lock")
        else:
            steps.need(claim == ("INVENTORIED", "NOT_RUN") and not entry["evidence"] and entry["version_pin"] is None,
                       f"{label}: not part of Phase 1, so it may claim nothing")
    return steps.outcome("python3 scripts/validate_inventory.py; compare the statuses with the Phase 1 scope",
                         statuses=dict(Counter(e["integration_status"] for e in entries.values())))


def global_state():
    """Phase 1A's list, plus the places Spec Kit, GSD Core and OpenSpec write to by default."""
    home, state = Path.home(), p1a.global_state()
    for name in (".agents", ".config/openspec", ".local/share/openspec", ".claude/gsd-core", ".claude/skills",
                 ".claude/commands", ".claude/agents", ".claude/hooks", ".config/specify", ".specify"):
        path = home / name
        entries = sorted(snapshot(path).items()) if path.is_dir() else "absent"
        state[f"~/{name}"] = hashlib.sha256(json.dumps(entries).encode()).hexdigest()
    return state


def check_global_config_unchanged(ctx):
    steps = Steps(ctx)
    if ctx.global_before is None:
        raise RuntimeError("nothing was recorded before the run")
    after = global_state()
    for name in sorted(set(after) | set(ctx.global_before)):
        steps.need(after.get(name) == ctx.global_before.get(name), f"changed during the run: {name}")
    return steps.outcome("compare configuration outside the repository before and after this run", compared=sorted(after))


def check_fresh_session(ctx):
    return {"status": "NOT_RUN", "command": None, "exit_code": None, "details": {
        "reason": "needs the owner in an interactive session",
        "procedure": "verification/phase-1-assessment.md, section 'Manual check for the owner'"}}


CHECKS = {
    "repository_state": check_repository_state,
    "phase1a_baseline": check_phase1a_baseline,
    "phase0_baseline": p1a.check_phase0_baseline,
    "research_recorded": check_research_recorded,
    "upstream_pins": check_upstream_pins,
    "spec_kit_workflow": check_spec_kit_workflow,
    "gsd_core_workflow": check_gsd_core_workflow,
    "gsd_core_recovery": check_gsd_core_recovery,
    "openspec_workflow": check_openspec_workflow,
    "workflow_profile": check_workflow_profile,
    "missing_upstream": check_missing_upstream,
    "offline_exposure": check_offline_exposure,
    "install_uninstall": check_install_uninstall,
    "licensing": check_licensing,
    "registry_accurate": check_registry_accurate,
    "superpowers_plugin": p1a.check_superpowers_plugin,
    "completion_gate": p1a.check_completion_gate,
    "agent_instructions": p1a.check_agent_instructions,
    "agent_compatibility": p1a.check_agent_compatibility,
    "claude_code_loading": p1a.check_claude_code_loading,
    "context7_lookup": p1a.check_context7_lookup,
    "context7_failure": p1a.check_context7_failure,
    "context7_exposure": p1a.check_context7_exposure,
    "phase0_guarantees": p1a.check_phase0_guarantees,
    "unit_tests": lambda ctx: vp.check_unit_tests(ctx.root),
    "fault_injection": lambda ctx: check_fault_injection(ctx.root),
    "global_config_unchanged": check_global_config_unchanged,
    MANUAL_CHECK: check_fresh_session,
}


# Running, recording and judging the record: the Phase 1A logic with this phase's names.

def run_checks(ctx, criteria):
    for criterion in criteria:
        check = CHECKS.get(criterion["check"])
        yield vp.run_criteria([criterion], {criterion["check"]: (lambda _root: check(ctx)) if check else None}, ctx.root)[0]


# Phase 0's helper stops a command after 600 seconds. With the Phase 1B faults the list takes longer,
# so this phase runs it with its own limit; the judgement of the result is Phase 0's, unchanged.
FAULT_INJECTION_TIMEOUT = 3600


def check_fault_injection(root):
    result = vp.run(root, sys.executable, "-B", "scripts/fault_inject.py", timeout=FAULT_INJECTION_TIMEOUT)
    log = result.stdout + result.stderr
    details, problems = vp.judge_fault_injection(log, result.returncode)
    check = vp.outcome(problems, "python3 scripts/fault_inject.py", result.returncode, **details)
    check["log"] = log
    return check


def write_stage_evidence(ctx, results, digest):
    by_check = {r["check"]: r for r in results}
    lock, head = upstreams.load_lock(ctx.root), vp.git(ctx.root, "rev-parse", "HEAD").strip()
    for label, stages in STAGE_CHECKS.items():
        for stage, names in stages.items():
            used = [by_check[n] for n in names if n in by_check]
            statuses = [r["status"] for r in used] if len(used) == len(names) else ["NOT_RUN"]
            status = next((s for s in ("FAIL", "BLOCKED", "NOT_RUN", "PARTIAL") if s in statuses), "PASS")
            evidence = {
                "subject": label, "supports": stage,
                "command": f"python3 scripts/verify_phase1b.py --cache DIR --only {' '.join(names)}",
                "commit": head, "tree_digest": digest, "timestamp": vp.now(),
                "exit_code": {"PASS": 0, "FAIL": 1}.get(status, 3), "status": status,
                "version": pinned_names(lock["upstreams"][label]),
                "checks": {r["requirement_id"]: r["status"] for r in used},
                "scope": f"The files with this tree digest, built on this commit. Details are in {RECORD}.",
                "limitations": "Written by the verifier in this repository, which shares an author with the code.",
            }
            path = ctx.root / EVIDENCE / "registry" / f"{label}-{stage}.json"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")


def criteria_problems(criteria):
    if [(c["id"], c["check"]) for c in criteria] != list(REQUIRED_CRITERIA.items()):
        return ["the criteria file differs from the required set"]
    return vp.wording_problems(CRITERIA, [c["description"] for c in criteria], WORDING)


def verify(root, cache, state="pre-commit"):
    root = Path(root)
    shutil.rmtree(root / EVIDENCE, ignore_errors=True)  # a run that dies must not leave an earlier pass
    criteria = validate_inventory.load(root / CRITERIA)["criteria"]
    digest, started, results = tree_digest(root), vp.now(), []
    with tempfile.TemporaryDirectory(prefix="uag-phase1b-") as tmp:
        ctx = Context(root, cache, tmp, state)
        ctx.global_before = global_state()
        # Stage evidence cites checks that come after registry_accurate in the criteria, so those run
        # first; the global configuration is compared last. The record keeps the criteria's order.
        order = sorted(range(len(criteria)), key=lambda i: (
            criteria[i]["check"] in LAST_CHECKS, criteria[i]["check"] in NEEDS_STAGES, i))
        by_index, written = {}, False
        for i in order:
            if criteria[i]["check"] in NEEDS_STAGES and not written:
                write_stage_evidence(ctx, list(by_index.values()), digest)
                written = True
            result = next(run_checks(ctx, [criteria[i]]))
            print(f"{result['status']:8} {result['requirement_id']}  {result['check']}", flush=True)
            by_index[i] = result
        results = [by_index[i] for i in range(len(criteria))]
    changed = criteria_problems(criteria)
    if tree_digest(root) != digest:
        changed.append("files changed while verification ran")
    if changed:
        results[0]["status"] = "FAIL"
        results[0]["details"].setdefault("problems", []).extend(changed)
    logs = root / EVIDENCE / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    for result in results:
        log = result.pop("log", None)
        if log is not None:
            cleaned = vp.clean_log(root, ctx.redact(log))
            leaks = sorted({kind for kind, _ in vp.scan_text(cleaned)})
            if leaks:
                cleaned = f"[withheld: output matched {', '.join(leaks)}]\n"
                result["status"] = "FAIL"
                result["details"].setdefault("problems", []).append(f"log contains: {', '.join(leaks)}")
            (logs / f"{result['check']}.log").write_text(cleaned, encoding="utf-8")
            result["artifact"] = f"{EVIDENCE}/logs/{result['check']}.log"
        found = sorted({kind for kind, _ in vp.scan_text(ctx.redact(json.dumps(result, indent=2)))})
        if found:
            result.update(status="FAIL", details={"problems": [f"details withheld: matched {', '.join(found)}"]})
    record = {
        "schema_version": 1, "phase": "1B", "generator": "scripts/verify_phase1b.py",
        "started_at": started, "finished_at": vp.now(), "state": state,
        "commit": vp.git(root, "rev-parse", "HEAD").strip(), "tree_digest": digest,
        "platform": {"system": platform.system(), "machine": platform.machine()}, "tools": p1a.tool_versions(root),
        "results": results,
        "artifacts": {name: vp.sha256_file(root / name) for name in sorted(evidence_files(root))},
        "summary": dict(Counter(r["status"] for r in results)), "verdict": vp.compute_verdict(results),
        "scope": "Phase 1 as a whole: GOV-01 to GOV-06. Phase 1A's own record is kept unchanged and checked in a "
                 "clean clone of its merge.",
        "limitations": [
            "Verifier, code and sample projects share an author; this is not independent verification.",
            "Evidence is not tamper-proof.",
            "The workflows' generative steps were carried out once by the implementing agent; this run re-checks "
            "their results with the upstream gates and does not show that another agent would follow the prompts.",
            "Loading instructions is not following them; skills and workflow prompts are instructions that nothing enforces.",
            "Context7 results describe one moment of a hosted service and do not guarantee correct code.",
            "Secret scanning is not comprehensive.",
            "Only the platform named here was tested.",
        ],
        "human_approval": None,
    }
    (root / RECORD).write_text(ctx.redact(json.dumps(record, indent=2)) + "\n", encoding="utf-8")
    return record


def evidence_files(root):
    return {p.relative_to(root).as_posix() for p in (root / EVIDENCE).rglob("*")
            if (p.is_file() or p.is_symlink()) and p != root / RECORD}


def commit_problems(root, record):
    recorded, head = record.get("commit"), vp.git(root, "rev-parse", "HEAD").strip()
    if recorded == head:
        return []
    if not isinstance(recorded, str) or not validate_inventory.COMMIT_ID.fullmatch(recorded):
        return ["record names no usable commit"]
    if not vp.is_ancestor(root, recorded, head):
        return ["record was made for another commit, which HEAD does not build on"]
    if commit_digest(root, head) != record.get("tree_digest"):
        return ["record was made for another commit, and HEAD does not hold the verified files"]
    if vp.git(root, "status", "--porcelain", "--untracked-files=all", "--", EVIDENCE):
        return ["the evidence on disk is not the evidence committed at HEAD"]
    return []


def result_problems(ctx, result):
    label, name, code = result["requirement_id"], result["check"], result["exit_code"]
    if name == MANUAL_CHECK:
        return [] if result["status"] == "NOT_RUN" else [f"{label} is manual, but recorded as {result['status']}"]
    if result["status"] in ("NOT_RUN", "BLOCKED", "PARTIAL"):
        return []
    if result["status"] != "PASS":
        return [f"{label} is {result['status']}"]
    problems = [f"{label} is PASS but lists problems"] if result["details"].get("problems") else []
    if type(code) is not int or code != 0:
        problems.append(f"{label} is PASS but its exit code is {code}")
    if name in LOGGED_CHECKS:
        path = ctx.root / EVIDENCE / "logs" / f"{name}.log"
        log = path.read_text(encoding="utf-8") if path.is_file() else ""
        if name == "unit_tests":
            status, counts, _ = vp.judge_unit_tests(ctx.root, log, code)
            supported = status == "PASS" and counts == result["details"].get("counts")
        else:
            details, found = vp.judge_fault_injection(log, code)
            supported = not found and details == result["details"]
        if not supported:
            problems.append(f"{label}: the log does not support the recorded result")
    elif name in REPEATED_CHECKS:
        again = next(run_checks(ctx, [{"id": label, "task": "", "check": name, "description": ""}]))
        if again["status"] != "PASS":
            problems.append(f"{label} is {again['status']} when repeated: {again['details'].get('problems')}")
    return problems


def check_record(root):
    root = Path(root)
    record = None
    try:
        record = validate_inventory.load(root / RECORD)
        criteria = validate_inventory.load(root / CRITERIA)["criteria"]
        results, artifacts = record["results"], record["artifacts"]
        problems = criteria_problems(criteria) + commit_problems(root, record)
        if [(r["requirement_id"], r["check"]) for r in results] != list(REQUIRED_CRITERIA.items()):
            problems.append("record does not cover exactly the required criteria")
        if record.get("tree_digest") != tree_digest(root):
            problems.append("STALE: files have changed since verification")
        problems += [f"required artifact not in the record: {n}" for n in sorted(REQUIRED_ARTIFACTS - set(artifacts))]
        problems += [f"evidence file not in the record: {n}" for n in sorted(evidence_files(root) - set(artifacts))]
        problems += [f"artifact missing or altered: {n}" for n, digest in artifacts.items()
                     if not (root / n).is_file() or vp.sha256_file(root / n) != digest]
        if record["verdict"] != vp.compute_verdict(results):
            problems.append("recorded verdict does not follow from the results")
        if record.get("summary") != dict(Counter(r["status"] for r in results)):
            problems.append("recorded summary does not follow from the results")
        with tempfile.TemporaryDirectory(prefix="uag-phase1b-check-") as tmp:
            ctx = Context(root, tmp=tmp)
            for result in results:
                problems += result_problems(ctx, result)
    except (*vp.UNUSABLE, upstreams.Unusable, agent_instructions.Unusable) as exc:
        return [f"no usable record: {type(exc).__name__}: {exc}"], record
    return problems, record


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="validate the stored record; writes nothing")
    parser.add_argument("--cache", type=Path, help="directory outside the repository, filled by upstreams.py fetch")
    parser.add_argument("--state", choices=vp.STATES, default=vp.STATES[0],
                        help="use 'committed' only after the owner approved a commit")
    parser.add_argument("--only", nargs="+", choices=sorted(CHECKS), metavar="NAME", help="run these checks, record nothing")
    args = parser.parse_args(argv)
    if args.check:
        problems, record = check_record(ROOT)
        for problem in problems:
            print(problem, file=sys.stderr)
        if problems:
            print("EVIDENCE NOT USABLE")
            return 1
        open_items = [f"{r['requirement_id']} {r['check']} {r['status']}" for r in record["results"] if r["status"] != "PASS"]
        print(f"EVIDENCE CURRENT. VERDICT: {record['verdict']}  {record['summary']}")
        print("\n".join(f"  not passed: {item}" for item in open_items))
        return p1a.exit_code(record["results"])
    if args.cache is None or args.cache.resolve().is_relative_to(ROOT):
        print("BLOCKED: give --cache DIR, a directory outside the repository", file=sys.stderr)
        return 2
    if args.only:
        criteria = [c for c in validate_inventory.load(ROOT / CRITERIA)["criteria"] if c["check"] in args.only]
        with tempfile.TemporaryDirectory(prefix="uag-phase1b-") as tmp:
            ctx = Context(ROOT, args.cache, tmp, args.state)
            ctx.global_before = global_state()
            results = json.loads(ctx.redact(json.dumps(list(run_checks(ctx, criteria)))))
        p1a.show(results)
        return p1a.exit_code(results)
    try:
        record = verify(ROOT, args.cache, args.state)
    except (*vp.UNUSABLE, upstreams.Unusable) as exc:
        print(f"BLOCKED: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    p1a.show(record["results"])
    print(f"VERDICT: {record['verdict']}  {record['summary']}")
    return p1a.exit_code(record["results"])


if __name__ == "__main__":
    sys.exit(main())
