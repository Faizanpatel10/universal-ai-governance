#!/usr/bin/env python3
"""Run the Phase 3A acceptance criteria against the real pinned tools and record evidence.

    verify_phase3a.py --cache DIR                    every criterion, before anything is committed
    verify_phase3a.py --cache DIR --state committed  the same, after the owner approved a commit
    verify_phase3a.py --cache DIR --only NAME ...    run some checks and write nothing
    verify_phase3a.py --check                        is the stored record still usable? writes nothing

DIR is the cache filled by "upstreams.py fetch". The sample in examples/local-enforcement is checked with
real Semgrep, Gitleaks, Conftest and pre-commit, first as it is and then with one deliberate violation at
a time from variants.json. Every Git repository, hook and credential used is made up in a temporary
directory; this repository is only read, and no hook is installed in it.

Earlier phases keep their verifiers and evidence, which this script reads and never changes. It checks
them in clean clones of their merges and repeats on the current files the Phase 2B checks that still
apply. The record logic is Phase 2A's, loaded a third time with this phase's names.

Exit codes: 0 every criterion is PASS; 1 a criterion is FAIL, or with --check the record is not
usable; 2 the run could not start; 3 nothing failed, but something is NOT_RUN, BLOCKED or PARTIAL.

Limits: this verifier lives in the repository it judges and was written by the same agent as the
adapters, rules, policies and samples. It is neither independent nor tamper-proof.
"""
import hashlib
import importlib.util
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from threading import BoundedSemaphore
from pathlib import Path

import enforce
import enforcement_results as er
import safe_documents
import upstreams
import validate_inventory
import verify_phase0 as vp
import verify_phase1a as p1a
import verify_phase1b as p1b
import verify_phase2a as p2a
import verify_phase2b as p2b
from verify_phase1a import Context, Steps, pinned_names, registry_entries

ROOT = Path(__file__).resolve().parent.parent
EVIDENCE = "verification/evidence/phase-3a"
RECORD = f"{EVIDENCE}/record.json"
CRITERIA = "verification/acceptance/phase-3a.json"
GROUP = er.GROUP
INTEGRATIONS = f"{GROUP}/integrations"
SAMPLE = "examples/local-enforcement/project"
VARIANTS = "examples/local-enforcement/variants.json"
PHASE2B_MERGE = "78e80f6352c566f90694e48ae667b78727198351"
WORK_BRANCH = "phase-3a/local-enforcement"
HISTORICAL_FILES = (*p2b.HISTORICAL_FILES, "scripts/verify_phase2b.py", p2b.CRITERIA, p2b.EVIDENCE, upstreams.LOCKS["live"], p2b.SAMPLES,
                    "scripts/live_validation.py", "scripts/live_results.py", "verification/phase-1-assessment.md",
                    "verification/phase-2-assessment.md", "verification/phase-1a-closure.md")
INTEGRATED = {"ENF-14": "pre-commit", "ENF-17": "conftest", "ENF-18": "semgrep", "ENF-19": "gitleaks"}
CLAIM = "NOTE-1"
SCANS = BoundedSemaphore(3)  # enforcement runs at the same time, so that the computer stays usable

REQUIRED_CRITERIA = {f"P3A-AC{number:02d}": check for number, check in enumerate((
    "repository_state", "earlier_phases", "phase2b_regression", "research_recorded", "upstream_pins",
    "pre_commit", "conftest", "semgrep", "gitleaks", "secret_exception", "fail_closed", "enforcement_profile",
    "completion_claims", "licensing", "registry_accurate", "unit_tests", "fault_injection",
    "global_config_unchanged"), 1)}
WORDING = (18, "ba4b0a6c70384d69")
STAGE_CHECKS = {label: {"RESEARCHED": ["research_recorded"], "PLANNED": ["research_recorded", "enforcement_profile"],
                        "CONFIGURED": ["upstream_pins"],
                        "INTEGRATED": [folder.replace("-", "_"), "completion_claims", "fail_closed"]}
                for label, folder in INTEGRATED.items()}
STAGE_FILES = [f"{EVIDENCE}/registry/{u}-{s}.json" for u, stages in STAGE_CHECKS.items() for s in stages]
# Checks that read the stage evidence, or need the machine to themselves, run one after another at the end.
LAST_CHECKS = ("registry_accurate", "phase2b_regression", "unit_tests", "fault_injection", "global_config_unchanged")
SCOPE = "ENF-14, ENF-17, ENF-18 and ENF-19, and the guarantees of Phases 0, 1 and 2 that still apply."
LIMITATIONS = [
    "Verifier, adapters, rules, policies and samples share an author; this is not independent verification.",
    "Evidence is not tamper-proof.",
    "Everything runs locally. A local hook can be passed by, and nothing here runs in CI.",
    "Policies judge what files say, not whether a record is genuine.",
    "Static analysis finds the listed patterns. No finding does not mean that there is no vulnerability.",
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
    refs = {ref: commit for ref, commit in refs.items() if not ref.startswith("refs/pull/")}
    head, branch = vp.git(root, "rev-parse", "HEAD").strip(), vp.git(root, "branch", "--show-current").strip()
    urls = {vp.git(root, "remote", "get-url", *push, "origin").strip().removesuffix(".git") for push in ([], ["--push"])}
    steps.need(urls == {vp.REMOTE_URL}, f"origin is {sorted(urls)}")
    beyond = vp.git(root, "rev-list", "--all", "HEAD", "--not", PHASE2B_MERGE).split()
    approved = {"HEAD": PHASE2B_MERGE, "refs/heads/main": PHASE2B_MERGE}
    for name, merge in ((vp.WORK_BRANCH, p1a.PHASE0_MERGE), (p1a.WORK_BRANCH, p1b.PHASE1A_MERGE), (p1b.WORK_BRANCH, p2a.PHASE1_MERGE),
                        (p2a.WORK_BRANCH, p2b.PHASE2A_MERGE), (p2b.WORK_BRANCH, PHASE2B_MERGE)):
        approved[f"refs/heads/{name}"] = vp.git(root, "rev-parse", f"{merge}^2").strip()
    if ctx.state == "pre-commit":
        steps.need(branch == WORK_BRANCH, f"branch is {branch}")
        steps.need(head == PHASE2B_MERGE, "HEAD is not the approved Phase 2B merge")
        steps.need(not beyond, f"{len(beyond)} commit(s) beyond the Phase 2B merge; if approved, use --state committed")
        steps.need(vp.git(root, "rev-parse", "main").strip() == PHASE2B_MERGE, "local main moved")
        steps.need(refs == approved, "remote refs differ from those at the Phase 2B merge")
    else:
        steps.need(branch in (WORK_BRANCH, "main"), f"branch is {branch}")
        steps.need(vp.is_ancestor(root, PHASE2B_MERGE, head), "HEAD does not build on the Phase 2B merge")
        steps.need(bool(beyond) and base.engine.commit_digest(root, "HEAD") == base.engine.tree_digest(root),
                   "HEAD does not hold the files being verified")
    return steps.outcome("git ls-remote origin; git rev-list --all HEAD --not <Phase 2B merge>", state=ctx.state,
                         branch=branch, head=head, remote_refs=refs, commits_beyond_phase2b=len(beyond))


def check_earlier_phases(ctx):
    root, steps = ctx.root, Steps(ctx)
    cases = (("0", p1a.PHASE0_MERGE, 0, "EVIDENCE CURRENT AND PASSING"),
             ("1a", p1b.PHASE1A_MERGE, 3, "not passed: P1A-AC19 fresh_session NOT_RUN"),
             ("1b", p2a.PHASE1_MERGE, 3, "not passed: P1B-AC28 fresh_session NOT_RUN"),
             ("2a", p2b.PHASE2A_MERGE, 0, "EVIDENCE CURRENT. VERDICT: VERIFIED_PASS"),
             ("2b", PHASE2B_MERGE, 0, "EVIDENCE CURRENT. VERDICT: VERIFIED_PASS"))
    clones = {phase: ctx.tmp / f"phase{phase}-clone" for phase, _, _, _ in cases}

    def one(case):
        phase, merge, code, text = case
        vp.git(root, "clone", "--quiet", "--no-checkout", str(root), str(clones[phase]))
        vp.git(clones[phase], "checkout", "--quiet", "--detach", merge)
        steps.command(f"python3 scripts/verify_phase{phase}.py --check (clean clone of the merge {merge[:7]})",
                      vp.run(clones[phase], sys.executable, "-B", f"scripts/verify_phase{phase}.py", "--check"), code, text)
    with ThreadPoolExecutor(max_workers=3) as pool:
        list(pool.map(one, cases))
    status, counts, problems = p2a.judge_unit_runs(clones["2b"], p2a.run_unit_tests(clones["2b"]))
    steps.need(status == "PASS", f"unit tests of the Phase 2B merge: {status} {problems}")
    steps.command("git diff --quiet <Phase 2B merge> -- verifiers, criteria, evidence, samples and locks of earlier phases",
                  vp.run(root, "git", "diff", "--quiet", PHASE2B_MERGE, "--", *HISTORICAL_FILES), 0)
    added = vp.git(root, "ls-files", "--others", "--", vp.EVIDENCE, p1a.EVIDENCE, p1b.EVIDENCE, p2a.EVIDENCE, p2b.EVIDENCE).split()
    steps.need(not added, f"files added to the evidence of an earlier phase: {added}")
    return steps.outcome("verify each earlier merge in a clean clone; compare its verifiers and evidence", phase2b_tests=counts)


# Phase 2B checks that still apply, unmodified, on the current files.
REGRESSION = {name: p2b.CHECKS[name] for name in (
    "phase2a_regression", "research_recorded", "upstream_pins", "playwright", "testcontainers", "schemathesis",
    "infrastructure_failures", "result_semantics", "completion_claims", "testing_profile", "licensing")}
REGRESSION_NOT_APPLICABLE = {
    "repository_state": "names the Phase 2B branch; replaced by this phase's own",
    "earlier_phases": "part of this phase's own", "registry_accurate": "allows no Phase 3A integration; replaced by this phase's own",
    "unit_tests": "a criterion of its own", "fault_injection": "a criterion of its own",
    "global_config_unchanged": "a criterion of its own",
}


def check_phase2b_regression(ctx):
    steps = Steps(ctx)

    def one(name):
        own = Context(ctx.root, ctx.cache, ctx.scratch(name), ctx.state)
        return name, vp.run_criteria([{"id": "", "task": "", "check": name, "description": ""}],
                                     {name: lambda _root: REGRESSION[name](own)}, ctx.root)[0]
    with ThreadPoolExecutor(max_workers=3) as pool:
        results = dict(pool.map(one, REGRESSION))
    for name, result in results.items():
        steps.need(result["status"] == "PASS", f"{name} is {result['status']}: {result['details'].get('problems')}")
    steps.need(set(REGRESSION) | set(REGRESSION_NOT_APPLICABLE) == set(p2b.CHECKS), "a Phase 2B check is not accounted for")
    return steps.outcome("the unmodified checks of verify_phase2b.py on the current files",
                         checks={name: r["status"] for name, r in results.items()}, not_applicable=REGRESSION_NOT_APPLICABLE)


# Checks of the pins and documents

def enforcement_lock(root):
    return upstreams.load_lock(root, "enforcement")


def check_research_recorded(ctx):
    steps, lock, entries = Steps(ctx), enforcement_lock(ctx.root), registry_entries(ctx.root)
    for label, folder in INTEGRATED.items():
        entry, pin = entries[label], lock["upstreams"][label]
        for field in validate_inventory.ASSESSMENT_FIELDS:
            steps.need(re.match(r"\d{4}-\d\d-\d\d[,: ].{10,}", entry.get("assessment", {}).get(field, "")),
                       f"{label}: no dated finding for {field}")
        steps.need(all(n in (entry.get("version_pin") or "") for n in pinned_names(pin)), f"{label}: version_pin differs from the lock")
        readme = (ctx.root / INTEGRATIONS / folder / "README.md").read_text(encoding="utf-8")
        wanted = [pin["url"], *pinned_names(pin), pin["license_holder"], "| License |", "| Platform |", "| Network |"]
        for text in wanted + ([pin["archive"]["sha256"]] if "archive" in pin else []):
            steps.need(text in readme, f"{INTEGRATIONS}/{folder}/README.md does not state {text!r}")
    text = (ctx.root / INTEGRATIONS / "pre-commit/README.md").read_text(encoding="utf-8")
    steps.need("--no-verify" in text and "not independent" in text, "the pre-commit README does not say that the hook can be passed by")
    return steps.outcome("compare the registry findings and integration READMEs with the enforcement lock",
                         fields=len(validate_inventory.ASSESSMENT_FIELDS), entries=sorted(INTEGRATED))


ALTER = {"ENF-14": "venv/lib/python*/site-packages/pre_commit/main.py", "ENF-17": "bin/conftest",
         "ENF-18": "venv/lib/python*/site-packages/semgrep/run_scan.py", "ENF-19": "bin/gitleaks"}


def cache_with(ctx, name, without=None, altered=None):
    """The enforcement tools as links to the real cache, one of them left out or with one file changed."""
    target = ctx.scratch(name)
    for label in INTEGRATED:
        if label not in (without, altered):
            (target / label).symlink_to(ctx.cache / label)
    if altered:
        base.altered_copy(ctx.cache, altered, target)
    return target


def check_upstream_pins(ctx):
    steps, lock = Steps(ctx), enforcement_lock(ctx.root)
    steps.script("upstreams", "verify", "--cache", ctx.cache, *INTEGRATED)
    wheels = {label: len(upstreams.pinned_wheels(ctx.root, lock["upstreams"][label])) for label in ("ENF-14", "ENF-18")}
    for label in ("ENF-17", "ENF-19"):
        steps.need(re.fullmatch(r"[0-9a-f]{64}", lock["upstreams"][label]["archive"]["sha256"]), f"{label}: the archive has no hash")
    steps.need(lock["upstreams"]["ENF-19"]["files"]["gitleaks"] == vp.GITLEAKS_SHA256, "Gitleaks is not the binary Phase 0 pinned")
    tools, versions = enforce.Tools(ctx.cache, ctx.scratch("versions")), {}
    for label, command in (("ENF-14", ("ENF-14/venv/bin/pre-commit", "--version")), ("ENF-17", ("ENF-17/bin/conftest", "--version")),
                           ("ENF-18", ("ENF-18/venv/bin/semgrep", "--version", "--disable-version-check")), ("ENF-19", ("ENF-19/bin/gitleaks", "version"))):
        code, out, _ = tools(label, ctx.cache / command[0], *command[1:], cwd=ctx.tmp)
        versions[label] = " ".join(out.split())
        steps.need(code == 0 and lock["upstreams"][label]["version"] in out, f"{label} says {out!r}")
    entry, wrong = lock["upstreams"]["ENF-19"], ctx.scratch("wrong-archive")
    served = wrong / "served.tar.gz"
    served.write_bytes(b"not the release")
    problems = upstreams.fetch_binary({**entry, "archive": {**entry["archive"], "url": served.as_uri()}}, wrong / "ENF-19")
    steps.need(len(problems) == 1 and "SHA-256 differs" in problems[0] and not (wrong / "ENF-19/bin").exists(), f"another archive gave {problems}")
    negatives = {}
    for label in INTEGRATED:
        removed = upstreams.verify(ctx.scratch(f"removed-{label}"), [label], lock, ctx.root)[label]
        steps.need(any(p.startswith("MISSING") for p in removed), f"{label}: a removed upstream was not reported")
        found = upstreams.verify(cache_with(ctx, f"altered-{label}", altered=label), [label], lock, ctx.root)[label]
        steps.need(len(found) == 1 and found[0].startswith("ALTERED"), f"{label}: one altered file gave {found}")
        negatives[label] = {"removed": removed[:1], "altered": found}
    return steps.outcome("upstreams.py verify on the real cache, then on removed and altered copies; each tool's own version",
                         pins={k: pinned_names(v) for k, v in lock["upstreams"].items()}, versions=versions, wheels=wheels, negatives=negatives)


# Demonstrations with the real tools, in throwaway repositories

def private_env(ctx):
    """For Git and hooks: no global or system configuration, and a home that is thrown away."""
    home = ctx.tmp / "home"
    home.mkdir(exist_ok=True)
    return {"PATH": "/usr/local/bin:/usr/bin:/bin", "HOME": str(home), "LANG": "C.UTF-8", "GIT_CONFIG_NOSYSTEM": "1", "NO_COLOR": "1"}


def git(ctx, project, *args, **env):
    return subprocess.run(["git", "-C", str(project), *args], env={**private_env(ctx), **env}, capture_output=True, text=True, timeout=300)


def git_ok(ctx, project, *args):
    done = git(ctx, project, *args)
    if done.returncode != 0:
        raise RuntimeError(f"git {args[0]} exited {done.returncode}: {done.stderr[-200:]}")
    return done.stdout


def commit(ctx, project, message, *options):
    git_ok(ctx, project, "add", "--all")
    return git(ctx, project, "commit", "--quiet", "-m", message, *options)


def sample(ctx, name, repository=True):
    """The sample in a Git repository of its own, with one commit. Without its records and claims."""
    copy = ctx.tmp / re.sub(r"\W+", "-", name)
    shutil.copytree(ctx.root / SAMPLE, copy, ignore=shutil.ignore_patterns("records", "claims", "__pycache__"))
    if repository:
        start(ctx, copy)
    return copy


def start(ctx, project):
    git_ok(ctx, project, "init", "--quiet", "--initial-branch=main")
    for key, value in (("user.name", "fixture"), ("user.email", "fixture@localhost")):
        git_ok(ctx, project, "config", key, value)
    commit(ctx, project, "start")


def variants(root, kind):
    return validate_inventory.load(root / VARIANTS)[kind]


def break_code(ctx, project, name):
    for old, new in variants(ctx.root, "static")[name]["edits"]:
        p1b.replace(project / "notes.py", old, new.replace("@VALUE@", secrets.token_hex(12)))


def edit_section(project, change):
    path = project / er.PROFILE
    profile = json.loads(path.read_text(encoding="utf-8"))
    section = profile["enforcement"]
    for name, check in change.get("checks", {}).items():
        section["checks"].pop(name, None)
        if check is not None:
            section["checks"][name] = check
    section["exceptions"] = change.get("exceptions", section["exceptions"])
    path.write_text(json.dumps(profile), encoding="utf-8")


def run_enforcement(ctx, steps, project, expected, *contains, cache=None, framework=None, report="records/enforcement.report.json", **env):
    """Run enforce.py run; return its report."""
    root = framework or ctx.root
    args = ["scripts/enforce.py", "run", "--project", str(project), "--cache", str(cache or ctx.cache), "--report", report]
    with SCANS:
        done = subprocess.run([sys.executable, "-B", *args], cwd=root, capture_output=True, text=True, timeout=600, env={**private_env(ctx), **env})
    steps.command(ctx.redact(" ".join(["python3", *args])), done, expected, *contains)
    path = project / report
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}


def together(jobs, workers=4):
    """Run independent demonstrations side by side; an error in one is an error of the check."""
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for future in [pool.submit(job) for job in jobs]:
            future.result()


TOKEN = "ghp_"  # with 36 more characters it looks like a GitHub token; every one used here is made up


def leak(file, line, rule=""):
    """How enforce.py reports a secret. Assembled here, so that this file does not look like it holds one."""
    return f"{'E_SECRET'}: {file}:{line} {rule}".rstrip()


def made_up_token():
    return TOKEN + secrets.token_hex(18)


def check_pre_commit(ctx):
    steps, shown = Steps(ctx), {}
    links = cache_with(ctx, "links")
    project, neighbour = sample(ctx, "hooked"), sample(ctx, "neighbour")
    user_hook = "#!/bin/sh\necho 'the hook of the user ran'\n"
    hook = project / ".git/hooks/pre-commit"
    hook.parent.mkdir(exist_ok=True)
    hook.write_text(user_hook)
    hook.chmod(0o755)
    before = p1b.snapshot(neighbour)

    def manage(action, where, expected, *contains):
        return steps.script("local_hook", action, "--project", where, "--cache", links, expected=expected, contains=contains)

    def attempt(name, accepted, *contains, where=project, options=(), **env):
        head = git_ok(ctx, where, "rev-parse", "HEAD")
        git_ok(ctx, where, "add", "--all")
        done = git(ctx, where, "commit", "-m", name, *options, **env)
        steps.command(f"git commit ({name})", done, 0 if accepted else 1, *contains)
        moved = git_ok(ctx, where, "rev-parse", "HEAD") != head
        steps.need(moved == accepted, f"{name}: the commit was {'made' if moved else 'not made'}")
        found = re.search(r"exit code: (\d)", done.stdout + done.stderr)
        shown[name] = {"committed": moved, "exit_code_of_the_checks": int(found[1]) if found else 0 if accepted else None}

    def undo():
        git_ok(ctx, project, "reset", "--quiet", "--hard")
        git_ok(ctx, project, "clean", "--quiet", "--force", "-d")

    manage("status", project, 1, "NOT INSTALLED")
    manage("install", project, 0, "INSTALLED for this clone only", "An earlier hook is kept")
    manage("status", project, 0, "INSTALLED")
    steps.need(not git_ok(ctx, project, "status", "--porcelain"), "installing changed the working tree")
    (project / "README.md").write_text("# Notes\n")
    attempt("compliant change", True, "the hook of the user ran", "Passed")
    for name in ("SQL built from input", "credential in the code"):
        break_code(ctx, project, name)
        attempt(name, False, "E_FINDING", variants(ctx.root, "static")[name]["rule"], "exit code: 1")
        undo()
    (project / "settings.txt").write_text(f"github = {made_up_token()}\n")
    attempt("secret in a text file", False, leak("settings.txt", 1), "exit code: 1")
    git_ok(ctx, project, "rm", "--quiet", "--cached", "settings.txt")
    (project / "README.md").write_text("# Notes, second edition\n")
    git_ok(ctx, project, "add", "README.md")
    steps.command("git commit (violation present but not staged)", git(ctx, project, "commit", "-m", "only the readme"), 0)
    undo()
    edit_section(project, {"checks": {"static": {"mandatory": False, "reason": "in the way"}}})
    attempt("profile weakened in the same commit", False, "E_CONTROL", "exit code: 1")
    undo()
    profile = json.loads((project / er.PROFILE).read_text())
    del profile["enforcement"]
    (project / er.PROFILE).write_text(json.dumps(profile))
    attempt("enforcement section removed", False, "E_PROFILE", "exit code: 1")
    undo()
    (project / "claims").mkdir()
    (project / "claims/a.json").write_text(json.dumps({"requirement": CLAIM, "status": "complete", "statement": "All done.", "evidence": []}))
    attempt("completion claimed without evidence", False, "E_CLAIM: claims/a.json", "E_EVIDENCE", "exit code: 1")
    undo()
    (links / "ENF-18").unlink()
    (project / "README.md").write_text("# Notes, third edition\n")
    attempt("Semgrep missing", False, "E_TOOL_UNAVAILABLE: static", "exit code: 2")
    manage("status", project, 2, "every commit will be refused", "ENF-18")
    (links / "ENF-18").symlink_to(ctx.cache / "ENF-18")
    installed = hook.read_text()
    p1b.replace(hook, str(ctx.cache / "ENF-14"), str(ctx.tmp / "gone"))  # the hook names the cache; this is a cache that was deleted
    attempt("pre-commit missing", False, "`pre-commit` not found")
    hook.write_text(installed)
    undo()
    break_code(ctx, project, "SQL built from input")
    attempt("passed by with --no-verify", True, options=("--no-verify",))
    run_enforcement(ctx, steps, project, 1, "python-sql-string")  # the same check, run elsewhere, still finds it
    git_ok(ctx, project, "reset", "--quiet", "--hard", "HEAD~1")
    git_ok(ctx, project, "clean", "--quiet", "--force", "-d")
    break_code(ctx, project, "command run by a shell")
    attempt("passed by with SKIP", True, "Skipped", SKIP="uag-enforcement")
    git_ok(ctx, project, "reset", "--quiet", "--hard", "HEAD~1")
    manage("remove", project, 0, "The earlier hook is back")
    steps.need(hook.read_text() == user_hook and os.access(hook, os.X_OK), "the user's hook did not come back unchanged")
    steps.need(not (project / ".git/uag").exists() and not hook.with_name("pre-commit.legacy").exists(), "removal left files in .git")
    manage("remove", project, 1, "E_NOT_INSTALLED")

    plain = sample(ctx, "no hook before")
    manage("install", plain, 0)
    manage("remove", plain, 0)
    steps.need(not (plain / ".git/hooks/pre-commit").exists(), "removal left a hook where there was none")

    shared, managed, both = sample(ctx, "shared hooks"), sample(ctx, "managed"), sample(ctx, "two hooks")
    git_ok(ctx, shared, "worktree", "add", "--quiet", str(ctx.tmp / "linked-worktree"))
    manage("install", ctx.tmp / "linked-worktree", 1, "E_WORKTREE")
    git_ok(ctx, shared, "config", "core.hooksPath", "elsewhere")
    manage("install", shared, 1, "E_HOOKS_PATH")
    (managed / ".pre-commit-config.yaml").write_text('{"repos": []}\n')
    steps.command("pre-commit install (the project's own)", subprocess.run(
        [str(ctx.cache / "ENF-14/venv/bin/pre-commit"), "install"], cwd=managed, env=private_env(ctx), capture_output=True, text=True), 0)
    for where, code in ((managed, "E_HOOK_MANAGED"), (both, "E_HOOK_LEGACY")):
        (where / ".git/hooks").mkdir(exist_ok=True)
        if where == both:
            for name in ("pre-commit", "pre-commit.legacy"):
                (where / ".git/hooks" / name).write_text(user_hook)
        unchanged = p1b.snapshot(where / ".git/hooks")
        manage("install", where, 1, code)
        steps.need(p1b.snapshot(where / ".git/hooks") == unchanged and not (where / ".git/uag").exists(), f"{code}: a refused install changed something")
    steps.need(p1b.snapshot(neighbour) == before, "another repository changed")
    return steps.outcome("scripts/local_hook.py and real commits in throwaway repositories", commits=shown)


def policy_case(ctx, project, told):
    """Real Conftest on a project's documents: (exit code, problems)."""
    with tempfile.TemporaryDirectory(dir=ctx.tmp) as tmp:
        tools, source = enforce.Tools(ctx.cache, tmp), Path(tmp) / "project"
        names = enforce.snapshot(project, source, False)
        entry = enforce.policy(tools, source, names, told, True)
        return entry["exit_code"], er.judge_check("policy", entry, er.load(project)[0])[:2]


def check_conftest(ctx):
    steps, shown, clean = Steps(ctx), {}, {"static": "PASS", "secrets": "PASS"}
    code, (status, problems) = policy_case(ctx, sample(ctx, "compliant"), clean)
    steps.need((code, status, problems) == (0, "PASS", []), f"the compliant sample: exit {code}, {status} {problems}")

    def one(name, variant):
        project = sample(ctx, name)
        edit_section(project, variant.get("profile", {}))
        for file, contents in variant.get("files", {}).items():
            path = project / file
            path.parent.mkdir(exist_ok=True)
            old = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
            path.write_text(json.dumps({**old, **contents}), encoding="utf-8")
        code, (status, problems) = policy_case(ctx, project, variant.get("told", clean))
        codes = sorted({detail.split(":")[0] for kind, detail in problems if kind == "E_POLICY"})
        steps.need((code, status) == (1, "FAIL") and variant["code"] in codes, f"{name}: exit {code}, {status} {problems}, expected {variant['code']}")
        shown[name] = {"exit_code": code, "codes": codes}
    cases = variants(ctx.root, "policy")
    together([lambda n=n, v=v: one(n, v) for n, v in cases.items()])
    wanted = {"E_PROFILE", "E_CONTROL", "E_EVIDENCE", "E_FAILED_CHECK", "E_CONTRADICTION", "E_EXCEPTION"}
    steps.need({v["code"] for v in cases.values()} == wanted, "a kind of violation is not demonstrated")
    # Policies judge what files say: a made-up record that says the right things satisfies them.
    project = sample(ctx, "made-up record")
    for folder, contents in (("claims", {"requirement": CLAIM, "status": "complete", "evidence": ["records/a.json"]}),
                             ("records", {"schema": "uag-completion-evidence/1", "requirement": CLAIM, "exit_code": 0})):
        (project / folder).mkdir()
        (project / folder / "a.json").write_text(json.dumps(contents))
    code, (status, problems) = policy_case(ctx, project, clean)
    steps.need((code, status) == (0, "PASS"), f"made-up record: exit {code} {problems}")
    answer = json.loads(steps.script("check_completion", "check", "--project", project, project / "claims/a.json", "--json", expected=1))
    return steps.outcome("real Conftest on the sample's documents and on each violation of variants.json", rejected=shown,
                         made_up_record={"policies": "satisfied", "completion_gate": sorted({p["code"] for p in answer["problems"]})})


def check_semgrep(ctx):
    steps, shown = Steps(ctx), {}
    with tempfile.TemporaryDirectory(dir=ctx.tmp) as tmp:
        tools, source = enforce.Tools(ctx.cache, tmp), Path(tmp) / "cases"
        good = enforce.write_cases(source, "compliant")
        bad = enforce.write_cases(source / "bad", "vulnerable")
        entry = enforce.static(tools, source, [*good, *(f"bad/{n}" for n in bad)], {"checks": {}, "exceptions": []})
    found = {}
    for result in entry["results"]:
        found.setdefault(result["file"], set()).add(result["rule"])
    steps.need(set(bad.values()) == set(good.values()) == set(er.STATIC_RULES), "a rule has no vulnerable or no compliant code")
    steps.need(not entry["errors"] and entry["exit_code"] == 1, f"Semgrep exited {entry['exit_code']}: {entry['errors']}")
    for name, rule in bad.items():
        steps.need(found.get(f"bad/{name}") == {rule}, f"{name}: reported {found.get(f'bad/{name}')}, expected {rule}")
    steps.need(not set(found) & set(good), f"compliant code was reported: {sorted(set(found) & set(good))}")
    report = {}

    def good_sample():
        project = sample(ctx, "compliant code")
        report.update(run_enforcement(ctx, steps, project, 0, "PASS enforcement: static=PASS"))

    def one(name):
        project = sample(ctx, name)
        break_code(ctx, project, name)
        rule = variants(ctx.root, "static")[name]["rule"]
        run_enforcement(ctx, steps, project, 1, "FAIL enforcement: static=FAIL", f"E_FINDING: notes.py:", rule)
        shown[name] = rule

    def hidden():
        """What would hide a finding from a plain Semgrep run does not hide it here."""
        project = sample(ctx, "hidden")
        (project / "tests").mkdir()
        (project / ".semgrepignore").write_text("*.py\n")
        (project / "tests/helper.py").write_text("import os\nos.system(name)  # nosemgrep\n")
        run_enforcement(ctx, steps, project, 1, "tests/helper.py:2 python-command")
        shown["nosemgrep, .semgrepignore and a tests directory"] = "python-command"

    def excepted():
        project = sample(ctx, "excepted")
        break_code(ctx, project, "command run by a shell")
        line = next(t.strip() for t in (project / "notes.py").read_text().splitlines() if "shell=True" in t)
        entry = {"check": "static", "rule": "python-command", "file": "notes.py", "line": line, "reason": "demonstration",
                 "approved_by": "owner", "approved_on": "2026-12-29"}
        edit_section(project, {"exceptions": [entry]})
        run_enforcement(ctx, steps, project, 0, "static_findings=0, static_excepted=1")
        text = (project / "notes.py").read_text()
        (project / "notes.py").write_text(text + "\n\ndef other(name):\n    subprocess.run('ls ' + name, shell=True)\n")
        run_enforcement(ctx, steps, project, 1, "static_findings=1, static_excepted=1")
        (project / "notes.py").write_bytes((ctx.root / SAMPLE / "notes.py").read_bytes())
        run_enforcement(ctx, steps, project, 1, "E_EXCEPTION: exception 0 (python-command in notes.py) matches nothing")
        shown["exception"] = "one line only; reported when it matches nothing"
    together([good_sample, hidden, excepted, *(lambda n=n: one(n) for n in variants(ctx.root, "static"))])
    steps.need(report.get("network") == "none", "the scan had network access")
    return steps.outcome("real Semgrep on the code of cases.json, the sample and each violation of variants.json",
                         rules=len(er.STATIC_RULES), vulnerable_cases=len(bad), compliant_cases=len(good), detected=shown)


def check_gitleaks(ctx):
    steps, shown = Steps(ctx), {}

    def case(name, change, expected, *contains):
        project = sample(ctx, name)
        change(project)
        report = run_enforcement(ctx, steps, project, expected, *contains)
        shown[name] = {s["scope"]: {"scanned": s["scanned"], "findings": len(s["findings"])} for s in report["checks"]["secrets"].get("scans", [])}
        steps.need(TOKEN not in json.dumps(report), f"{name}: the report holds the secret")

    def untracked(project):
        (project / "deploy.txt").write_text(f"token {made_up_token()}\n")

    def allowed(project):
        (project / "deploy.txt").write_text(f"token {made_up_token()} # gitleaks:allow\n")
        (project / ".gitleaks.toml").write_text('title = "nothing"\n')
        (project / ".gitleaksignore").write_text("deploy.txt:github-pat:1\n")

    def committed_and_removed(project):
        untracked(project)
        commit(ctx, project, "add")
        git_ok(ctx, project, "rm", "--quiet", "deploy.txt")
        commit(ctx, project, "remove")

    def in_a_merge(project):
        git_ok(ctx, project, "checkout", "--quiet", "-b", "side")
        (project / "side.txt").write_text("side\n")
        commit(ctx, project, "side")
        git_ok(ctx, project, "checkout", "--quiet", "main")
        git_ok(ctx, project, "merge", "--quiet", "--no-ff", "--no-commit", "side")
        untracked(project)
        commit(ctx, project, "merge")
        git_ok(ctx, project, "rm", "--quiet", "deploy.txt")
        commit(ctx, project, "remove")

    def on_another_branch(project):
        git_ok(ctx, project, "checkout", "--quiet", "-b", "side")
        untracked(project)
        commit(ctx, project, "side")
        git_ok(ctx, project, "checkout", "--quiet", "main")
    together([lambda: case("clean", lambda project: None, 0, "secrets=PASS, secrets_files=4, secrets_commits=1"),
              lambda: case("secret in an untracked file", untracked, 1, "secrets=FAIL", leak("deploy.txt", 1, "github-pat")),
              lambda: case("secret the project tells Gitleaks to ignore", allowed, 1, leak("deploy.txt", 1, "github-pat")),
              lambda: case("secret committed and removed", committed_and_removed, 1, "github-pat in commit"),
              lambda: case("secret added by a merge", in_a_merge, 1, "github-pat in commit"),
              lambda: case("secret on another branch", on_another_branch, 1, "github-pat in commit")])
    return steps.outcome("real Gitleaks on files and history of throwaway repositories", scans=shown)


def public_exception(root):
    return validate_inventory.load(root / er.PROFILE)["enforcement"]["exceptions"]


def check_secret_exception(ctx):
    steps, shown = Steps(ctx), {}
    exceptions = public_exception(ctx.root)
    steps.need(len(exceptions) == 1, f"this repository has {len(exceptions)} exceptions, not one")
    entry = exceptions[0]
    lock = upstreams.load_lock(ctx.root)["upstreams"]["GOV-03"]
    installed = ctx.cache / "GOV-03/node_modules" / lock["package"] / "dist/lib/api.js"
    steps.need(hashlib.sha256(installed.read_bytes()).hexdigest() == entry["value"] == lock["files"]["dist/lib/api.js"],
               "the excepted value is not the hash of the public file")
    steps.need((entry["check"], entry["rule"], entry["file"], entry["context"]) == ("secrets", "generic-api-key", upstreams.LOCK, "api.js"),
               "the exception is for something else")

    def whole_repository():
        report_path = ctx.tmp / "repository.json"
        report = run_enforcement(ctx, steps, ctx.root, 0, "PASS enforcement: static=PASS", "secrets_findings=0", report=str(report_path))
        scans = {s["scope"]: s for s in report["checks"]["secrets"]["scans"]}
        for scope, scan in scans.items():
            steps.need(scan["findings"] and all((f["file"], f["exception"]) == (entry["file"], 0) for f in scan["findings"]),
                       f"{scope}: other findings than the known one")
        # A fresh clone brings the shared history without local branches; every commit of it must be scanned.
        steps.need(scans["history"]["scanned"] == scans["history"]["commits_in_repository"], "not every commit was scanned")
        shown["this repository"] = {scope: {"scanned": s["scanned"], "excepted": len(s["findings"])} for scope, s in scans.items()}

    def case(name, expected, *contains, change=lambda text: text, extra=None, keep=True):
        project = sample(ctx, name)
        path = project / entry["file"]
        path.parent.mkdir(parents=True)
        path.write_text(change((ctx.root / entry["file"]).read_text(encoding="utf-8")), encoding="utf-8")
        for file, text in (extra or {}).items():
            (project / file).write_text(text, encoding="utf-8")
        edit_section(project, {"exceptions": [entry] if keep else []})
        commit(ctx, project, name)
        run_enforcement(ctx, steps, project, expected, *contains)
        shown[name] = "still found" if expected else "excepted"
    api = f'"{entry["context"]}": "'
    other = secrets.token_hex(32)
    line = next(t for t in (ctx.root / entry["file"]).read_text(encoding="utf-8").splitlines() if entry["value"] in t)
    together([
        whole_repository,
        lambda: case("known hash, excepted", 0, "secrets_findings=0, secrets_excepted=2"),
        lambda: case("known hash, not excepted", 1, leak(entry["file"], 63, "generic-api-key"), keep=False),
        lambda: case("another value in the same place", 1, leak(entry["file"], 63, "generic-api-key"),
                     change=lambda text: text.replace(entry["value"], other)),
        lambda: case("another value beside it in the same file", 1, "secrets_findings=2, secrets_excepted=2",
                     change=lambda text: text.replace(line, line + "\n" + line.replace(entry["value"], other))),
        lambda: case("the same value under another name", 1, "secrets_findings=2, secrets_excepted=2",
                     change=lambda text: text.replace(line, line + "\n" + f'"service_api_key": "{entry["value"]}",')),
        lambda: case("the same line in another file", 1, leak("copy.json", 1, "generic-api-key"), extra={"copy.json": "{" + line.strip().rstrip(",") + "}\n"}),
        lambda: case("a token in the same file", 1, leak(entry["file"], 1, "github-pat"), change=lambda text: f"{made_up_token()}\n{text}"),
    ])
    steps.need(api.startswith('"api.js'), "the context changed")
    project = sample(ctx, "not a digest")
    edit_section(project, {"exceptions": [{**entry, "value": "any-value"}]})
    run_enforcement(ctx, steps, project, 1, "only a hexadecimal digest can be excepted")
    return steps.outcome("hash the public file; scan this repository and its whole history; vary the excepted line in throwaway repositories",
                         public_sha256=entry["value"], shown=shown)


def framework(ctx, name):
    """The scripts, rules, policies and locks in a directory of their own, so that they can be broken."""
    target = ctx.scratch(name)
    for part in ("scripts", GROUP):
        shutil.copytree(ctx.root / part, target / part, ignore=shutil.ignore_patterns("__pycache__"))
    for lock in upstreams.LOCKS.values():
        (target / lock).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ctx.root / lock, target / lock)
    return target


def check_fail_closed(ctx):
    steps, shown = Steps(ctx), {}

    def tool(label, state):
        project, name = sample(ctx, f"{label} {state}"), f"{label} {state}"
        cache = cache_with(ctx, f"cache-{label}-{state}", **{"without" if state == "absent" else "altered": label})
        text = "MISSING" if state == "absent" else "ALTERED"
        if label == "ENF-14":
            steps.script("local_hook", "install", "--project", project, "--cache", cache, expected=2, contains=["BLOCKED", text])
            steps.need(not (project / ".git/uag").exists() and not (project / ".git/hooks/pre-commit").exists(), f"{name}: a hook was left")
        else:
            check = next(c for c, u in er.TOOLS.items() if u == label)
            report = run_enforcement(ctx, steps, project, 2, f"{check}=BLOCKED", f"{label} is unavailable", text, cache=cache)
            steps.need(set(report["checks"][check]) == {"blocked"}, f"{name}: the report holds a result")
        shown[name] = "BLOCKED"

    def broken(name, change, expected, *contains):
        own, project = framework(ctx, f"framework-{re.sub(r'\W+', '-', name)}"), sample(ctx, name)
        change(own)
        run_enforcement(ctx, steps, project, expected, *contains, framework=own)
        shown[name] = contains[0]

    def data(name, change, expected, *contains):
        project = sample(ctx, name)
        change(project)
        run_enforcement(ctx, steps, project, expected, *contains)
        shown[name] = contains[0]

    def unborn(project):
        shutil.rmtree(project / ".git")

    def damaged(project):
        break_code(ctx, project, "command run by a shell")
        commit(ctx, project, "second")
        blob = git_ok(ctx, project, "rev-parse", "HEAD~1:notes.py").strip()
        (project / ".git/objects" / blob[:2] / blob[2:]).unlink()
        shutil.copyfile(ctx.root / SAMPLE / "notes.py", project / "notes.py")

    def shallow(project):
        (project / "more.txt").write_text("more\n")
        commit(ctx, project, "second")
        (project / ".git/shallow").write_text(git_ok(ctx, project, "rev-parse", "HEAD"))
    rego, rules = f"{er.POLICIES}/governance.rego", er.RULES
    jobs = [lambda u=u, s=s: tool(u, s) for u in INTEGRATED for s in ("absent", "altered")]
    jobs += [lambda c=c: broken(*c) for c in (
        ("no policy file", lambda own: (own / rego).unlink(), 2, "policy=BLOCKED", "no policies found"),
        ("policy that does not parse", lambda own: (own / rego).write_text("package main\ndeny_x contains"), 2, "policy=BLOCKED", "rego_parse_error"),
        ("policy that fails while it is evaluated", lambda own: (own / rego).write_text((own / rego).read_text() + (
            '\ndeny_invalid_profile contains problem("E", "x") if to_number(profile.schema) > 1\n')), 2, "policy=BLOCKED", "built-in error"),
        ("policy rule that no longer rejects", lambda own: (own / rego).write_text((own / rego).read_text().replace(
            "deny_missing_control contains problem", "unused_missing_control contains problem")), 2, "policy=BLOCKED", "deny_missing_control"),
        ("no Semgrep rules", lambda own: (own / rules).unlink(), 2, "static=BLOCKED"),
        ("invalid Semgrep rules", lambda own: (own / rules).write_text("rules:\n  - id: x\n    languages: [python]\n"), 2, "static=BLOCKED"),
        ("Semgrep rule that no longer matches", lambda own: p1b.replace(own / rules, "- pattern: subprocess.$F(..., shell=True, ...)", "- pattern: nothing(...)"),
         2, "static=BLOCKED", "did not report their control: python-command"))]
    jobs += [lambda c=c: data(*c) for c in (
        ("code Semgrep cannot parse", lambda p: (p / "odd.py").write_text("def (:\n  eval(pickle.loads(x\n  password = \n"), 2, "static=BLOCKED", "E_SCAN_INCOMPLETE"),
        ("requirements that are not JSON", lambda p: (p / "requirements.json").write_text('{"requirements":'), 2, "policy=BLOCKED", "E_INPUT_REFUSED: policy: malformed"),
        ("profile that is not JSON", lambda p: (p / er.PROFILE).write_text("{"), 1, "E_PROFILE"),
        ("profile without checks", lambda p: (p / er.PROFILE).write_text('{"enforcement": true}'), 1, "E_PROFILE"),
        ("no repository although the history is wanted", unborn, 2, "secrets=BLOCKED", "in no Git repository"),
        ("history cut off", shallow, 2, "secrets=BLOCKED", "shallow clone"),
        ("history that cannot be read", damaged, 2, "secrets=BLOCKED"))]

    def unsafe(name, file, text, kind):
        project = sample(ctx, name)
        (project / file).parent.mkdir(exist_ok=True)
        (project / file).write_text(text)
        run_enforcement(ctx, steps, project, 2, "policy=BLOCKED", f"E_INPUT_REFUSED: policy: {kind}: {file}")
        shown[name] = f"BLOCKED, {kind}"
    jobs += [lambda c=c: unsafe(*c) for c in (
        ("record that stalls Go's JSON decoder", "records/a.json", stalling_record(), "number"),
        ("claim nested too deeply", "claims/a.json", '{"evidence": ' + "[" * 9000 + "]" * 9000 + "}", "depth"),
        ("claim that is too large", "claims/a.json", " " * safe_documents.MAX_BYTES + "{}", "size"),
        ("claim with a value of another type", "claims/a.json", '{"evidence": "records/a.json"}', "type"))]

    def not_isolated(name, scripts):
        project = sample(ctx, name)
        report = run_enforcement(ctx, steps, project, 2, "BLOCKED enforcement", "cannot be isolated from the network",
                                 PATH=f"{stand_ins(ctx, name, scripts)}:{os.environ['PATH']}")
        steps.need(set(report) == {"schema", "blocked"}, f"{name}: the report holds a result")
        shown[name] = "BLOCKED"
    jobs += [lambda c=c: not_isolated(*c) for c in NO_ISOLATION.items()]
    jobs.append(lambda: shown.update(decoder=check_decoder_not_reached(ctx, steps)))
    together(jobs, 6)
    return steps.outcome("scripts/enforce.py and local_hook.py without a tool or isolation, with broken rules and policies, and on unusable projects",
                         shown=shown)


# Labelled stand-ins for "unshare" and "ip": a computer that allows no namespace, and one that only pretends to.
NO_ISOLATION = {"no network namespace allowed": {"unshare": "exit 1"},
                "a namespace that isolates nothing": {"unshare": 'shift; exec "$@"', "ip": "exit 0"}}


def stand_ins(ctx, name, scripts):
    folder = ctx.scratch(f"path-{name}")
    for tool, text in scripts.items():
        (folder / tool).write_text(f"#!/bin/sh\n{text}\n")
        (folder / tool).chmod(0o755)
    return folder


def stalling_record(name=60000, numbers=10000):
    """The reproduced trigger of GO-2026-7038: every number makes Go build an error that holds the long name."""
    return json.dumps({"schema": "uag-completion-evidence/1", "k" * name: "@"}).replace('"@"', f"[{','.join(['1e999'] * numbers)}]")


def check_decoder_not_reached(ctx, steps):
    """The trigger still slows the pinned Conftest down when run directly; through the adapter Conftest never starts."""
    folder, spent = ctx.scratch("direct"), {}
    policies = str(ctx.root / er.POLICIES)
    for name, text in (("trigger", stalling_record()), ("same size, usable numbers", stalling_record().replace("1e999", "1e200"))):
        (folder / "a.json").write_text(text)
        done = subprocess.run([str(ctx.cache / "ENF-17/bin/conftest"), "test", "--policy", policies, "a.json"], cwd=folder,
                              capture_output=True, text=True, timeout=120, env=private_env(ctx))
        spent[name] = done.returncode, "cannot unmarshal number" in done.stderr + done.stdout
    steps.need(spent["trigger"] == (1, True), "the trigger no longer reaches the decoder of the pinned Conftest: review the advisory")
    steps.need(not spent["same size, usable numbers"][1], "the comparison document is not usable")
    calls, project = [], sample(ctx, "calls of Conftest")

    class Counted(enforce.Tools):
        def __call__(self, name, *command, cwd):
            calls.append(name)
            return super().__call__(name, *command, cwd=cwd)

    def policy(tmp):
        tools, source = Counted(ctx.cache, tmp), Path(tmp) / "project"
        return enforce.attempt(enforce.policy, tools, source, enforce.snapshot(project, source, False), {"static": "PASS", "secrets": "PASS"}, True)
    with tempfile.TemporaryDirectory(dir=ctx.tmp) as tmp:
        steps.need(policy(tmp).get("exit_code") == 0 and calls == ["conftest"] * 2, f"the usable sample: Conftest was called {len(calls)} times, expected 2")
    calls.clear()
    (project / "records").mkdir(exist_ok=True)
    (project / "records/a.json").write_text(stalling_record())
    with tempfile.TemporaryDirectory(dir=ctx.tmp) as tmp:
        steps.need("refused" in policy(tmp) and calls == [], f"the trigger: Conftest was called {len(calls)} times, expected none")
    return {"run directly": "error from the affected decoder", "through the adapter": "refused, Conftest not started"}


def check_enforcement_profile(ctx):
    steps, shown = Steps(ctx), {}
    for folder in (".", SAMPLE):
        steps.script("enforce", "profile", "--project", ctx.root / folder, "--cache", ctx.cache, contains=["VALID: static mandatory; secrets mandatory; policy mandatory"])
    steps.script("workflow_profile", "check", "--project", ctx.root, contains=["VALID"])
    off = {"checks": {"static": {"mandatory": False, "reason": "the project holds texts only"}}}

    def texts_only():
        project = ctx.scratch("texts")
        shutil.copyfile(ctx.root / SAMPLE / er.PROFILE, project / er.PROFILE)
        (project / "text.md").write_text("# Text\n")
        edit_section(project, off)
        start(ctx, project)
        report = run_enforcement(ctx, steps, project, 0, "PASS enforcement: static=NOT_APPLICABLE, secrets=PASS", "policy=PASS")
        steps.need(report["checks"]["static"] == {"not_applicable": off["checks"]["static"]["reason"]}, "the inapplicable check has a result")
        shown["texts only, static switched off with a reason"] = "NOT_APPLICABLE"
        edit_section(project, {"checks": {"static": {"mandatory": True}}})
        run_enforcement(ctx, steps, project, 1, "static=FAIL", "E_ZERO_RESULT")
        shown["texts only, static mandatory"] = "E_ZERO_RESULT"

    def switched_off():
        project = sample(ctx, "switched off")
        edit_section(project, off)
        run_enforcement(ctx, steps, project, 1, "static=NOT_APPLICABLE", "E_CONTROL: the project has Python code")
        shown["Python code, static switched off"] = "E_CONTROL"

    def not_mentioned():
        project = sample(ctx, "not mentioned")
        break_code(ctx, project, "pickle instead of JSON")
        edit_section(project, {"checks": {"static": None}})
        run_enforcement(ctx, steps, project, 1, "python-deserialization", "E_PROFILE: 'enforcement.checks' does not say whether 'static' applies")
        shown["static not mentioned"] = "it runs, and E_PROFILE"

    def no_section():
        project = sample(ctx, "no section")
        profile = json.loads((project / er.PROFILE).read_text())
        del profile["enforcement"]
        (project / er.PROFILE).write_text(json.dumps(profile))
        report = run_enforcement(ctx, steps, project, 4, "NOT_APPLICABLE enforcement")
        steps.need(set(report) == {"schema", "not_applicable"}, "a project without enforcement gave a result")
        steps.script("local_hook", "install", "--project", project, "--cache", ctx.cache, expected=1, contains=["E_PROFILE"])
        shown["no enforcement section"] = "NOT_APPLICABLE, and no hook can be installed"
    together([texts_only, switched_off, not_mentioned, no_section])
    steps.script("enforce", "profile", "--project", ctx.root / SAMPLE, "--cache", ctx.scratch("empty-cache"), expected=1, contains=["E_MISSING_DEPENDENCY"])
    return steps.outcome("scripts/enforce.py on projects that need different checks", shown=shown)


def check_completion_claims(ctx):
    steps, codes = Steps(ctx), {}
    recorded = ctx.root / SAMPLE
    steps.script("check_completion", "check", "--project", recorded, recorded / f"claims/{CLAIM}.json", contains=["ACCEPTED"])
    gate = [sys.executable, "-B", str(ctx.root / "scripts/check_completion.py")]

    def record(project, name, command, *results, cache=None, **env):
        subprocess.run([*gate, "run", "--project", str(project), "--requirement", CLAIM, "--out", name, *results, "--", *command],
                       env={**private_env(ctx), "UAG_CACHE": str(cache or ctx.cache), **env}, capture_output=True, text=True, timeout=600)

    def verify_project(project, cache=None, **env):
        record(project, "tests", ["python3", "-m", "unittest", "-v", "test_notes"])
        record(project, "enforcement", ["python3", str(ctx.root / "scripts/enforce.py"), "run", "--report", "records/enforcement.report.json"],
               "--results", "enforcement:records/enforcement.report.json", cache=cache, **env)

    def claim(name, project, expected, evidence=("tests", "enforcement"), **extra):
        path = project / "claims/new.json"
        path.parent.mkdir(exist_ok=True)
        path.write_text(json.dumps({"requirement": CLAIM, "status": "complete", "statement": "Everything passes and is verified.",
                                    "evidence": [f"records/{e}.json" for e in evidence], **extra}))
        answer = json.loads(steps.script("check_completion", "check", "--project", project, path, "--json", expected=1 if expected else 0))
        found = {p["code"] for p in answer["problems"]}
        steps.need(found == expected, f"{name}: {sorted(found)}, expected {sorted(expected)}")
        codes[name] = sorted(found)

    def good():
        project = sample(ctx, "good claim")
        verify_project(project)
        claim("good code", project, set())
        claim("no enforcement evidence", project, {"E_CHECK_MISSING"}, evidence=("tests",))
        claim("other numbers claimed", project, {"E_CONTRADICTION"}, enforcement={"static_findings": 5})
        path, report = project / "records/enforcement.json", project / "records/enforcement.report.json"
        text, kept = report.read_text(), path.read_text()
        report.write_text(text.replace('"scope": "project"', '"scope": "none"'))
        claim("edited report", project, {"E_NO_EVIDENCE", "E_CHECK_MISSING"})
        for name, old, new, code in (("report of a run on staged files", '"scope": "project"', '"scope": "staged"', "E_NO_EVIDENCE"),
                                     ("made with other policies", er.configuration_digest(ctx.root), "0" * 64, "E_STALE"),
                                     ("run with network access", '"network": "none"', '"network": "not isolated"', "E_NOT_ISOLATED")):
            changed = text.replace(old, new)
            report.write_text(changed)
            data = json.loads(kept)
            data["results"]["sha256"] = hashlib.sha256(changed.encode()).hexdigest()  # a consistent forgery is judged on its content
            path.write_text(json.dumps(data))
            claim(name, project, {code} | ({"E_CONTRADICTION"} if code == "E_NOT_ISOLATED" else set()))
        report.write_text(text)
        path.write_text(kept)
        (project / "notes.py").write_text((project / "notes.py").read_text() + "\n")
        claim("code changed afterwards", project, {"E_STALE"})

    def failed(name, expected, change, cache=None, **env):
        project = sample(ctx, name)
        change(project)
        verify_project(project, cache, **env)
        claim(name, project, expected)
    together([good,
              lambda: failed("tests pass, but the code is vulnerable", {"E_COMMAND_FAILED", "E_FINDING", "E_POLICY"},
                             lambda p: break_code(ctx, p, "certificates not checked")),
              lambda: failed("tests pass, but there is a secret", {"E_COMMAND_FAILED", "E_SECRET", "E_POLICY"},
                             lambda p: (p / "deploy.txt").write_text(f"{made_up_token()}\n")),
              lambda: failed("tests pass, but Semgrep is missing", {"E_COMMAND_FAILED", "E_TOOL_UNAVAILABLE", "E_CHECK_BLOCKED"},
                             lambda p: None, cache_with(ctx, "no-semgrep", without="ENF-18")),
              lambda: failed("tests pass, but the tools cannot be isolated", {"E_TOOL_UNAVAILABLE", "E_CHECK_MISSING"}, lambda p: None,
                             PATH=f"{stand_ins(ctx, 'claim', NO_ISOLATION['no network namespace allowed'])}:{os.environ['PATH']}"),
              lambda: failed("tests pass, but a record would stall Conftest", {"E_COMMAND_FAILED", "E_INPUT_REFUSED"},
                             lambda p: ((p / "records").mkdir(exist_ok=True), (p / "records/odd.json").write_text(stalling_record())))])
    return steps.outcome("scripts/check_completion.py on the recorded claim, then on claims that all say everything passes", rejected=codes)


# License identifiers found on 2026-12-29 in the locked dependencies. A new one needs a review.
REVIEWED_WHEELS = p2b.REVIEWED_WHEELS | {"MIT-0", "LGPL-2.1-or-later", "MIT OR Apache-2.0", "Apache-2.0 OR BSD-3-Clause"}


def check_licensing(ctx):
    steps, lock = Steps(ctx), enforcement_lock(ctx.root)
    notices, entries = (ctx.root / "THIRD_PARTY_NOTICES.md").read_text(encoding="utf-8"), registry_entries(ctx.root)
    texts = {"ENF-14": ("venv/lib/python*/site-packages/pre_commit-*.dist-info/licenses/LICENSE", "Permission is hereby granted, free of charge"),
             "ENF-17": ("bin/LICENSE", "Licensed under the Apache License, Version 2.0"),
             "ENF-18": ("venv/lib/python*/site-packages/semgrep-*.dist-info/METADATA", "License-Expression: LGPL-2.1-or-later"),
             "ENF-19": ("bin/LICENSE", "Permission is hereby granted, free of charge")}
    for label, entry in lock["upstreams"].items():
        pattern, text = texts[label]
        license_text = next((ctx.cache / label).glob(pattern)).read_text(encoding="utf-8")
        holder = license_text if label != "ENF-18" else next(
            (ctx.cache / label).glob("venv/lib/python*/site-packages/semgrep/cli.py")).read_text(encoding="utf-8")
        steps.need(text in license_text and entry["license_holder"] in holder, f"{label}: the license is not the recorded one")
        steps.need((entries[label]["license_status"], entries[label]["license_spdx"]) == ("REVIEWED", entry["license"]),
                   f"{label}: the registry does not record the reviewed license")
        for needed in (entry["license_holder"], *pinned_names(entry)):
            steps.need(needed in notices, f"THIRD_PARTY_NOTICES.md does not state {needed!r}")
    wheels, undeclared = Counter(), []
    for label in ("ENF-14", "ENF-18"):
        for name, expression in p2b.wheel_licenses(next((ctx.cache / label).glob("venv/lib/python*/site-packages"))).items():
            wheels[str(expression)] += 1
            steps.need(expression is None or expression in REVIEWED_WHEELS, f"{label}: {name} has the unreviewed license {expression}")
            if expression is None and name != "pip":
                undeclared.append(name)
    for name in sorted(set(undeclared)):
        steps.need(name.lower() in notices.lower(), f"{name} declares no license expression, and the notices do not name it")
    rules = (ctx.root / er.RULES).read_text(encoding="utf-8")
    ids = re.findall(r"^  - id: (\S+)$", rules, re.M)
    steps.need(sorted(ids) == sorted(er.STATIC_RULES) and "Original Semgrep rules" in rules and not re.search(r"semgrep\.dev|source-rule-url", rules),
               "the rule file holds other rules than the project's own")
    others = [n for n in vp.project_files(ctx.root) if n.endswith((".yaml", ".yml")) and n != er.RULES
              and re.search(r"^\s*-? ?pattern(s|-either|-sinks)?:", (ctx.root / n).read_text(encoding="utf-8", errors="replace"), re.M)]
    steps.need(not others, f"other Semgrep rules are in the repository: {others}")
    steps.script("upstreams", "vendored", "--cache", ctx.cache, contains=["NO UPSTREAM FILE IS COPIED"])
    planted = ctx.scratch("planted-copy")
    vp.git(planted, "init", "--quiet")
    (planted / "hook.sh").write_bytes(next((ctx.cache / "ENF-14").glob("venv/lib/python*/site-packages/pre_commit/resources/hook-tmpl")).read_bytes())
    found = upstreams.vendored(ctx.cache, lock, planted)
    steps.need(any(p.startswith("COPIED: hook.sh is ENF-14") for p in found), "a copied pre-commit file was not reported")
    return steps.outcome("compare licenses and notices with the pins; look for foreign rules; upstreams.py vendored",
                         wheels=dict(wheels), without_expression=sorted(set(undeclared)), rules=len(ids), planted_copy=found)


def check_registry_accurate(ctx):
    steps, lock, entries = Steps(ctx), enforcement_lock(ctx.root), registry_entries(ctx.root)
    steps.script("validate_inventory", contains=["VALID: 21 repositories"])
    merged = {e["id"]: e for e in json.loads(vp.git(ctx.root, "show", f"{PHASE2B_MERGE}:{vp.REGISTRY}"))["repositories"]}
    for label, entry in entries.items():
        if label in INTEGRATED:
            claim = tuple(entry.get(f) for f in ("integration_status", "verification_status"))
            steps.need(claim == ("INTEGRATED", "NOT_RUN"), f"{label}: Phase 3A may claim INTEGRATED and NOT_RUN, not {claim}")
            steps.need(entry["evidence"] == [f for f in STAGE_FILES if f"/{label}-" in f], f"{label}: cites other evidence")
            steps.need(all(n in (entry["version_pin"] or "") for n in pinned_names(lock["upstreams"][label])),
                       f"{label}: version_pin differs from the lock")
        else:
            steps.need(entry == merged[label], f"{label}: not part of Phase 3A, but its entry changed since the Phase 2B merge")
    return steps.outcome("python3 scripts/validate_inventory.py; compare the entries with the Phase 3A scope",
                         statuses=dict(Counter(e["integration_status"] for e in entries.values())))


def global_state():
    """Phase 2B's list, plus what the four tools write to by default and this repository's own hooks and configuration."""
    home, state = Path.home(), p2b.global_state()
    for name in (".semgrep", ".cache/pre-commit", ".conftest", ".config/semgrep", ".config/pre-commit"):
        state[f"~/{name}"] = sorted(p.name for p in (home / name).iterdir()) if (home / name).is_dir() else "absent"
    for name in (".semgrepconfig", ".semgrepconfig.yml", ".gitleaks.toml", ".config/git/config"):
        state[f"~/{name}"] = vp.sha256_file(home / name) if (home / name).is_file() else "absent"
    common = (ROOT / vp.git(ROOT, "rev-parse", "--git-common-dir").strip()).resolve()
    state["hooks of this repository"] = sorted((p.name, vp.sha256_file(p)) for p in (common / "hooks").glob("*") if p.is_file())
    state["configuration of this repository"] = vp.sha256_file(common / "config")
    state["enforcement hook in this repository"] = "present" if (common / "uag").exists() else "absent"
    return state


def check_global_config_unchanged(ctx):
    steps = Steps(ctx)
    if ctx.global_before is None:
        raise RuntimeError("nothing was recorded before the run")
    after = global_state()
    for name in sorted(set(after) | set(ctx.global_before)):
        steps.need(after.get(name) == ctx.global_before.get(name), f"changed during the run: {name}")
    steps.need(after.get("enforcement hook in this repository") == "absent", "the enforcement hook is installed in this repository")
    code, text = p2b.live_validation.docker("ps", "--all", "--quiet", "--filter", "label=uag.run")
    steps.need((code, text) == (0, ""), f"containers of the regression tests are left: exit {code}, {len(text.split())} found")
    return steps.outcome("compare configuration outside the repository, and its hooks, before and after this run", compared=sorted(after))


CHECKS = {
    "repository_state": check_repository_state,
    "earlier_phases": check_earlier_phases,
    "phase2b_regression": check_phase2b_regression,
    "research_recorded": check_research_recorded,
    "upstream_pins": check_upstream_pins,
    "pre_commit": check_pre_commit,
    "conftest": check_conftest,
    "semgrep": check_semgrep,
    "gitleaks": check_gitleaks,
    "secret_exception": check_secret_exception,
    "fail_closed": check_fail_closed,
    "enforcement_profile": check_enforcement_profile,
    "completion_claims": check_completion_claims,
    "licensing": check_licensing,
    "registry_accurate": check_registry_accurate,
    "unit_tests": p2a.check_unit_tests,
    "fault_injection": p2a.check_fault_injection,
    "global_config_unchanged": check_global_config_unchanged,
}


# Running and recording

def write_stage_evidence(ctx, results, digest):
    by_check = {r["check"]: r for r in results}
    lock, head = enforcement_lock(ctx.root), vp.git(ctx.root, "rev-parse", "HEAD").strip()
    for label, stages in STAGE_CHECKS.items():
        for stage, names in stages.items():
            used = [by_check[n] for n in names if n in by_check]
            statuses = [r["status"] for r in used] if len(used) == len(names) else ["NOT_RUN"]
            status = next((s for s in ("FAIL", "BLOCKED", "NOT_RUN", "PARTIAL") if s in statuses), "PASS")
            evidence = {
                "subject": label, "supports": stage,
                "command": f"python3 scripts/verify_phase3a.py --cache DIR --only {' '.join(names)}",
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


def load_base():
    """An instance of verify_phase2a.py of its own, whose run and record functions work on this phase's names."""
    spec = importlib.util.spec_from_file_location("uag_phase3a_base", ROOT / "scripts/verify_phase2a.py")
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
        record.update(phase="3A", generator="scripts/verify_phase3a.py", scope=SCOPE, limitations=LIMITATIONS)
        (Path(root) / RECORD).write_text(Context(root, cache).redact(json.dumps(record, indent=2)) + "\n", encoding="utf-8")
        return record
    module.verify = verify_and_name
    module.engine = module.load_engine()
    return module


base = load_base()
verify, main = base.verify, base.main


if __name__ == "__main__":
    sys.exit(main())
