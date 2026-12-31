#!/usr/bin/env python3
"""Run the Phase 4 acceptance criteria on throwaway projects and record evidence.

    verify_phase4.py --cache DIR                    every criterion, before anything is committed
    verify_phase4.py --cache DIR --state committed  the same, after the owner approved a commit
    verify_phase4.py --cache DIR --only NAME ...    run some checks and write nothing
    verify_phase4.py --check                        is the stored record still usable? writes nothing

DIR is the cache filled by "upstreams.py fetch". The framework under test is a throwaway clone that holds
these files as one commit. Projects are set up with the real command line and checked with the real tools,
in directories of their own and with an empty home directory.

Earlier phases are not run again. Phase 3B's evidence is checked in a clean clone of its merge, and what
decides about them has to be unchanged. The record logic is Phase 2A's, loaded once more with these names.

Exit codes: 0 every criterion is PASS; 1 a criterion is FAIL, or with --check the record is not
usable; 2 the run could not start; 3 nothing failed, but something is NOT_RUN, BLOCKED or PARTIAL.

Limits: this verifier lives in the repository it judges and was written by the same agent as the
installer. It is neither independent nor tamper-proof. The sample projects are small.
"""
import importlib.util
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path

import fault_inject
import installer
import upstreams
import verify_phase0 as vp
import verify_phase1a as p1a
import verify_phase2a as p2a
import verify_phase3a as p3a
import verify_phase3b as p3b
from verify_phase1a import Context, Steps
from verify_phase3a import commit, git_ok, made_up_token, together

ROOT = Path(__file__).resolve().parent.parent
EVIDENCE = "verification/evidence/phase-4"
RECORD = f"{EVIDENCE}/record.json"
CRITERIA = "verification/acceptance/phase-4.json"
GUIDE = "docs/GETTING_STARTED.md"
PHASE3B_MERGE = "e10cfd972d0d2b6c376a439683939cf5e9ca0127"
WORK_BRANCH = "phase-4/universal-integration"
# What decided about earlier phases, and every control in force. None of it may change in this phase.
UNCHANGED = (*p3b.HISTORICAL_FILES, "scripts/verify_phase3b.py", "scripts/verify_remediation.py", p3b.CRITERIA, p3b.AUTHORIZED, p3b.EVIDENCE,
             "verification/evidence/remediation-2026-12-30", "governance/RULES.md", vp.REGISTRY, "governance/ci-policy.json", "uag-profile.json", ".github",
             *upstreams.LOCKS.values(), f"{p3b.GROUP}/workflow-policies", f"{p3b.GROUP}/evaluation", "scripts/enforce.py", "scripts/enforcement_results.py",
             "scripts/supply_chain.py", "scripts/supply_chain_results.py", "scripts/safe_documents.py", "scripts/check_completion.py", "scripts/ci.py", "scripts/ci_results.py")

REQUIRED_CRITERIA = {f"P4-AC{number:02d}": check for number, check in enumerate((
    "repository_state", "earlier_phases", "clean_install", "existing_project", "global_separate", "upgrade_rollback", "working_project", "configuration",
    "agent_loading", "documentation", "own_checks", "unit_tests", "fault_injection", "global_config_unchanged"), 1)}
WORDING = (14, "12db4d85f52a70c3")
LAST_CHECKS = ("own_checks", "unit_tests", "fault_injection", "global_config_unchanged")
SCOPE = "Setting up other projects with scripts/uag.py, on throwaway sample projects."
LIMITATIONS = [
    "Verifier, installer and samples share an author; this is not independent verification.",
    "Evidence is not tamper-proof.",
    "The sample projects are small; no real project was set up.",
    "Only Claude Code was started. For the other agents the files are written as their vendors document.",
    "Earlier phases were not repeated, except as P4-AC02 says.",
    "Branch protection (P3B-AC17) is not active. Nothing here can block a merge.",
    "Only the platform named here was tested.",
]
SAMPLES = {"python": ("examples/test-integrity/python", ["python"]), "javascript": ("examples/test-integrity/javascript", ["javascript"]),
           "dotnet": ("examples/test-integrity/dotnet", ["dotnet"])}
MADE_UP = {"go": {"go.mod": "module sample\n\ngo 1.27\n", "main.go": "package main\n\nfunc main() {}\n"}, "documents": {"README.md": "# Notes\n"}}


# Checks of the repository

def check_repository_state(ctx):
    root, steps = ctx.root, Steps(ctx)
    remote = vp.run(root, "git", "ls-remote", vp.REMOTE_URL, "refs/heads/main", timeout=60)
    if remote.returncode != 0:
        raise RuntimeError(f"git ls-remote exited {remote.returncode}")
    main, head = remote.stdout.split("\t")[0], vp.git(root, "rev-parse", "HEAD").strip()
    branch = vp.git(root, "branch", "--show-current").strip()
    beyond = vp.git(root, "rev-list", "--branches", "--tags", "HEAD", "--not", PHASE3B_MERGE).split()
    if ctx.state == "pre-commit":
        steps.need((branch, head) == (WORK_BRANCH, PHASE3B_MERGE), f"{branch} is at {head[:7]}, not {WORK_BRANCH} at the Phase 3B merge")
        steps.need(not beyond, f"{len(beyond)} commit(s) beyond the Phase 3B merge; if approved, use --state committed")
        steps.need(main == PHASE3B_MERGE, "main on the official remote moved")
    else:
        steps.need(branch in (WORK_BRANCH, "main"), f"branch is {branch}")
        steps.need(vp.is_ancestor(root, PHASE3B_MERGE, head), "HEAD does not build on the Phase 3B merge")
        steps.need(bool(beyond) and base.engine.commit_digest(root, "HEAD") == base.engine.tree_digest(root), "HEAD does not hold the files being verified")
    return steps.outcome("git ls-remote; git rev-list --branches --tags HEAD --not <Phase 3B merge>", state=ctx.state, branch=branch, head=head, remote_main=main,
                         commits_beyond_phase3b=len(beyond))


def changed_controls(root):
    """The files of UNCHANGED that differ from the Phase 3B merge, or were added to it."""
    tracked = vp.git(root, "diff", "--no-renames", "--name-only", "-z", PHASE3B_MERGE, "--", *UNCHANGED).split("\0")
    added = vp.git(root, "ls-files", "--others", "--exclude-standard", "-z", "--", *UNCHANGED).split("\0")
    return sorted({n for n in (*tracked, *added) if n})


def check_earlier_phases(ctx):
    steps, clone = Steps(ctx), ctx.tmp / "phase3b"
    vp.git(ctx.root, "clone", "--quiet", "--no-checkout", str(ctx.root), str(clone))
    vp.git(clone, "checkout", "--quiet", "--detach", PHASE3B_MERGE)
    shown = steps.command(f"python3 scripts/verify_phase3b.py --check (clean clone of the merge {PHASE3B_MERGE[:7]})",
                          vp.run(clone, sys.executable, "-B", "scripts/verify_phase3b.py", "--check"), 3, "EVIDENCE CURRENT", "P3B-AC17 branch_protection NOT_RUN")
    steps.need(shown.count("not passed:") == 1, "more than branch protection is open in the Phase 3B evidence")
    steps.problems += [f"{n}: changed since the Phase 3B merge" for n in changed_controls(ctx.root)]
    again = p1a.check_agent_instructions(ctx)
    steps.need(again["status"] == "PASS", f"Phase 1A's check of the agent files: {again['details'].get('problems')}")
    return steps.outcome("verify_phase3b.py --check in a clean clone; compare the controls with the merge; Phase 1A's agent_instructions check", unchanged=len(UNCHANGED))


# Projects to set up

class Place:
    """A framework at one commit, an empty home directory, and projects beside them."""

    def __init__(self, ctx, steps):
        self.ctx, self.steps = ctx, steps
        self.framework, unused = p3b.working_copy(ctx)
        shutil.rmtree(unused)
        self.home = ctx.scratch("empty home")
        self.env = {**{k: v for k, v in os.environ.items() if not k.startswith(("UAG_", "XDG_", "GIT_"))}, "HOME": str(self.home), "PYTHONDONTWRITEBYTECODE": "1"}

    def project(self, name, files=None, source=None):
        """A Git repository with one commit, in a directory with a space in its name."""
        folder = self.ctx.tmp / "other projects" / name
        if source:
            shutil.copytree(self.ctx.root / source, folder, ignore=shutil.ignore_patterns("records", "claims", "uag-profile.json", "node_modules", "bin", "obj", "__pycache__"))
        for path, text in (files or {}).items():
            (folder / path).parent.mkdir(parents=True, exist_ok=True)
            (folder / path).write_bytes(text if isinstance(text, bytes) else text.encode())
        p3a.start(self.ctx, folder)
        return folder

    def uag(self, project, *args, expected=0, contains=(), launcher=False, **env):
        program = ["governance/uag.py"] if launcher else [str(self.framework / "scripts/uag.py"), "--project", str(project)]
        done = subprocess.run([sys.executable, *program, *map(str, args)], cwd=project, env={**self.env, **env}, capture_output=True, text=True, timeout=900)
        shown = self.ctx.redact(f"{'governance/uag.py' if launcher else 'uag.py'} {' '.join(map(str, args))} ({project.name})")
        return self.steps.command(shown, done, expected, *contains)


def snapshot(folder):
    """{path: content and mode, or link target} of all files. Of .git only the names at its top and the configuration."""
    found = {}
    for path in sorted(Path(folder).rglob("*")):
        name = path.relative_to(folder)
        if name.parts[0] == ".git" and name.as_posix() != ".git/config":
            if len(name.parts) == 2 and name.name not in ("index", "COMMIT_EDITMSG"):
                found[name.as_posix()] = "there"
            continue
        found[name.as_posix()] = os.readlink(path) if path.is_symlink() else (path.stat().st_mode, vp.sha256_file(path)) if path.is_file() else "directory"
    return found


def differences(before, after):
    return sorted(k for k in set(before) | set(after) if before.get(k) != after.get(k))


KEPT = f".git/{installer.PREVIOUS}"


def check_clean_install(ctx):
    steps = Steps(ctx)
    place, shown = Place(ctx, steps), {}
    projects = {name: (place.project(name, source=source), languages) for name, (source, languages) in SAMPLES.items()}
    projects |= {name: (place.project(name, files=files), []) for name, files in MADE_UP.items()}

    def one(name):
        project, languages = projects[name]
        before, found = snapshot(project), installer.detect(project)
        steps.need(found["languages"] == languages, f"{name}: recognised as {found['languages']}")
        checks = installer.fitting(found)
        place.uag(project, "detect", contains=[f"--checks {','.join(checks)}"])
        place.uag(project, "install", "--checks", ",".join(checks), contains=["PLAN ONLY"])
        steps.need(snapshot(project) == before, f"{name}: a plan changed something")
        place.uag(project, "install", "--checks", ",".join(checks), "--write", contains=["DONE"])
        added = [n for n in differences(before, snapshot(project)) if not n.startswith(".git/") and (project / n).is_file()]
        place.uag(project, "check", launcher=True, contains=["VALID"])
        place.uag(project, "uninstall", "--write", contains=["DONE"])
        left = differences(before, snapshot(project))
        steps.need(left == [KEPT], f"{name}: after uninstalling these differ: {left}")
        shown[name] = {"kinds": list(found["kinds"]), "checks": checks, "files_added": added, "left_after_uninstall": left}
    together([lambda name=name: one(name) for name in projects])
    steps.need(not list(place.home.iterdir()), "something was written to the home directory")
    return steps.outcome("uag.py detect, install, check and uninstall on five clean projects; compare every file", projects=dict(sorted(shown.items())))


def check_existing_project(ctx):
    steps = Steps(ctx)
    place = Place(ctx, steps)
    own = {"AGENTS.md": b"# House rules\r\n\r\nUse tabs.", "CLAUDE.md": b"Be brief.\n\n\n", "opencode.json": b'{"theme": "x"}\n', "app.py": b"x = 1\n"}
    project = place.project("existing", files=own)
    before = snapshot(project)
    place.uag(project, "install", "--write", expected=3, contains=["CONFLICT AGENTS.md", "CONFLICT CLAUDE.md", "CONFLICT opencode.json", "nothing was written"])
    place.uag(project, "install", "--merge", "--write", expected=3, contains=["CONFLICT opencode.json", "nothing was written"])
    steps.need(snapshot(project) == before, "a refused installation changed something")
    place.uag(project, "install", "--merge", "--agents", "claude,codex", "--write", contains=["merge AGENTS.md", "merge CLAUDE.md"])
    for name in ("AGENTS.md", "CLAUDE.md"):
        steps.need((project / name).read_bytes().startswith(own[name]), f"{name}: the existing text changed")
    steps.need((project / "opencode.json").read_bytes() == own["opencode.json"], "opencode.json changed")
    place.uag(project, "check", launcher=True, contains=["VALID"])
    place.uag(project, "uninstall", "--write")
    steps.need(differences(before, snapshot(project)) == [KEPT], "uninstalling did not restore the project")
    kept = {"uag-profile.json": '{"schema": "uag-profile/1", "specification_workflows": ["openspec"], "superpowers": true}\n', "openspec/project.md": "x\n",
            "governance/instructions/project.md": "# Ours\n\nRun make.\n"}
    configured = place.project("configured", files=kept)
    place.uag(configured, "install", "--write", contains=["keep uag-profile.json", "keep governance/instructions/project.md"])
    steps.need(all((configured / n).read_text() == text for n, text in kept.items()), "an existing profile or instruction changed")
    steps.need("Run make." in (configured / "AGENTS.md").read_text(), "the project's instructions did not reach AGENTS.md")
    place.uag(configured, "check", launcher=True, contains=["VALID"])
    return steps.outcome("uag.py install on projects with files of their own, refused and with --merge")


def release(ctx, framework):
    """A later version of the framework, as a commit."""
    for name, text in (("governance/instructions/framework.md", "\nA later version.\n"), (installer.LAUNCHER_SOURCE, "# a later version\n")):
        with (framework / name).open("a", encoding="utf-8") as file:
            file.write(text)
    commit(ctx, framework, "a later version")
    return git_ok(ctx, framework, "rev-parse", "HEAD").strip()


def check_global_separate(ctx):
    steps = Steps(ctx)
    place = Place(ctx, steps)
    project, neighbour = place.project("one", files={"a.py": "x = 1\n"}), place.project("two", files={"a.py": "x = 1\n"})
    place.uag(project, "install", "--checks", "enforcement", "--write")
    release(ctx, place.framework)
    watched = {"framework": place.framework, "neighbour": neighbour}
    before = {name: snapshot(folder) for name, folder in watched.items()}
    for action in ("upgrade", "rollback", "upgrade", "uninstall"):
        place.uag(project, action, "--write", contains=["DONE"])
    for name, folder in watched.items():
        steps.need(snapshot(folder) == before[name], f"the {name} changed: {differences(before[name], snapshot(folder))}")
    steps.need(not list(place.home.iterdir()), f"written to the home directory: {[p.name for p in place.home.iterdir()]}")
    folder = ctx.scratch("bin")
    place.uag(project, "command", "install", expected=2, contains=["--bin"])
    place.uag(project, "command", "install", "--bin", folder, contains=["INSTALLED"])
    steps.need([p.name for p in folder.iterdir()] == ["uag"], "the command is not one file")
    steps.command("uag detect (the command for all projects)", subprocess.run([str(folder / "uag"), "detect"], cwd=neighbour, env=place.env, capture_output=True, text=True), 0, "python")
    place.uag(project, "command", "remove", "--bin", folder, contains=["REMOVED"])
    (folder / "uag").write_text("someone else's\n")
    place.uag(project, "command", "install", "--bin", folder, expected=1, contains=["was not written by this framework"])
    steps.need((folder / "uag").read_text() == "someone else's\n" and not list(place.home.iterdir()), "a foreign command or the home directory changed")
    return steps.outcome("uag.py on one project, with an empty home, the framework and a neighbour compared; uag.py command")


def check_upgrade_rollback(ctx):
    steps = Steps(ctx)
    place = Place(ctx, steps)
    project = place.project("upgraded", files={"AGENTS.md": "# Ours\n", "a.py": "x = 1\n"})
    place.uag(project, "install", "--merge", "--checks", "enforcement", "--write")
    first, one = git_ok(ctx, place.framework, "rev-parse", "HEAD").strip(), snapshot(project)
    second = release(ctx, place.framework)
    place.uag(project, "check", launcher=True, expected=1, contains=["E_FRAMEWORK"])
    place.uag(project, "verify", "--cache", ctx.cache, launcher=True, expected=2, contains=["E_FRAMEWORK"])
    with (project / "AGENTS.md").open("a") as file:
        file.write("Added later.\n")
    place.uag(project, "upgrade", contains=["PLAN ONLY", f"upgrade from {first[:12]} to {second[:12]}"])
    written = snapshot(project)
    place.uag(project, "upgrade", "--write", launcher=True, contains=["DONE"])
    changed = [n for n in differences(written, snapshot(project)) if not n.startswith(".git/")]
    steps.need(changed == ["AGENTS.md", "governance/instructions/generated.lock.json", "governance/uag.py"], f"the upgrade changed {changed}")
    text = (project / "AGENTS.md").read_text()
    steps.need(text.startswith("# Ours\n") and text.endswith("Added later.\n") and "A later version." in text, "AGENTS.md lost text or was not upgraded")
    place.uag(project, "check", launcher=True, contains=["VALID"])
    place.uag(project, "rollback", "--write", contains=[f"checkout {first[:12]}"])
    steps.need(not [n for n in differences(written, snapshot(project)) if n != KEPT], "the rollback did not restore the files")
    git_ok(ctx, place.framework, "checkout", "--quiet", first)
    place.uag(project, "check", launcher=True, contains=["VALID"])
    git_ok(ctx, place.framework, "checkout", "--quiet", second)
    place.uag(project, "upgrade", "--write")
    with (project / "AGENTS.md").open("a") as file:
        file.write("Later work.\n")
    place.uag(project, "rollback", "--write", expected=3, contains=["CONFLICT AGENTS.md"])
    steps.need((project / "AGENTS.md").read_text().endswith("Later work.\n"), "a refused rollback changed later work")
    two = snapshot(project)
    place.uag(project, "uninstall", "--write")
    place.uag(project, "rollback", "--write", contains=["'uninstall'"])
    steps.need(not [n for n in differences(two, snapshot(project)) if n != KEPT], "undoing the uninstall did not restore the files")
    return steps.outcome("uag.py upgrade and rollback between two commits of the framework", versions=[first[:12], second[:12]], first_files=len(one))


def without_code(line):
    """A reported finding without its code: "E_SECRET: FILE:1" itself looks like a credential to the scan of the record."""
    return re.sub(r"^\s*E_[A-Z_]+: ", "", line).strip()


CLAIM = {"requirement": "R-1", "status": "complete", "statement": "The sum is right.", "evidence": ["records/sum.json"]}


def check_working_project(ctx):
    steps, shown = Steps(ctx), {}
    place, cache = Place(ctx, steps), ("--cache", ctx.cache)
    projects = {name: place.project(name, source=source) for name, (source, _) in SAMPLES.items()}

    def good(name):
        project = projects[name]
        checks = installer.fitting(installer.detect(project))
        place.uag(project, "install", "--checks", ",".join(checks), "--write")
        commit(ctx, project, "set up")
        before = snapshot(project)
        out = place.uag(project, "verify", *cache, launcher=True, contains=[f"PASS           tests {name}", "PASS           enforcement", "selected checks passed"])
        steps.need(snapshot(project) == before, f"{name}: verify changed the project")
        shown[name] = [line for line in out.splitlines() if line.startswith("PASS")]
    together([lambda name=name: good(name) for name in projects], workers=2)

    def planted(name, check, reason, change):
        source = projects[name]
        project = ctx.tmp / "other projects" / f"{name} {check} {reason.strip('_: ').lower()}"
        shutil.copytree(source, project, symlinks=True)
        change(project)
        out = place.uag(project, "verify", "--only", check, *cache, launcher=True, expected=1, contains=[f"FAIL           {check}", reason])
        shown[f"{name}: {reason}"] = [without_code(line)[:160] for line in out.splitlines() if reason in line][:1]

    def fail_a_test(project):
        (project / "tests/test_planted.py").write_text("def test_planted():\n    assert 1 + 1 == 3\n")
    unsafe = "import os\n\n\ndef remove(name):\n    os.system('rm ' + name)\n"
    together([
        lambda: planted("python", "tests", "test_planted", fail_a_test),
        lambda: planted("python", "enforcement", "E_SECRET", lambda p: (p / "deploy.txt").write_text(f"token = {made_up_token()}\n")),
        lambda: planted("python", "enforcement", "python-command", lambda p: (p / "unsafe.py").write_text(unsafe)),
        lambda: planted("javascript", "supply-chain", "CVE-2020-8203", lambda p: (p / "package-lock.json").write_text(p3b.npm_lock("lodash", "4.17.15")))], workers=2)
    place.uag(projects["python"], "verify", "--cache", ctx.tmp / "empty cache", launcher=True, expected=2, contains=["BLOCKED        enforcement", "BLOCKED: 0 of"])
    lost = place.project("lost", files={"a.py": "x = 1\n"})
    place.uag(lost, "install", "--write")
    git_ok(ctx, lost, "config", "--local", "--unset", "uag.home")
    place.uag(lost, "verify", launcher=True, expected=2, contains=["nothing was checked"])

    claimed = place.project("claimed", files={"total.py": "def total(a, b):\n    return a + b\n", "test_total.py":
                            "import unittest\n\nfrom total import total\n\n\nclass T(unittest.TestCase):\n    def test_R_1_sum(self):\n        self.assertEqual(total(1, 2), 3)\n",
                            "requirements.json": json.dumps({"requirements": {"R-1": {"description": "total(a, b) is the sum.", "required_tests": ["test_total.T.test_R_1_sum"]}}})})
    place.uag(claimed, "install", "--write")
    place.uag(claimed, "run", "check_completion", "run", "--requirement", "R-1", "--out", "sum", "--", sys.executable, "-B", "-m", "unittest", "-v", launcher=True)
    (claimed / "claims").mkdir()
    (claimed / "claims/R-1.json").write_text(json.dumps(CLAIM))
    place.uag(claimed, "run", "check_completion", "check", "claims/R-1.json", launcher=True, contains=["ACCEPTED R-1"])
    place.uag(claimed, "verify", launcher=True, contains=["PASS           claim R-1"])
    (claimed / "total.py").write_text("def total(a, b):\n    return a - b\n")
    place.uag(claimed, "verify", launcher=True, expected=1, contains=["FAIL           claim R-1", "E_STALE"])
    return steps.outcome("governance/uag.py verify and run in projects outside this repository, with the real tools", results=dict(sorted(shown.items())))


def check_configuration(ctx):
    steps = Steps(ctx)
    place = Place(ctx, steps)
    project = place.project("configured", files={"a.py": "x = 1\n"})
    place.uag(project, "install", "--checks", "testing,enforcement", "--write")
    profile = json.loads((project / "uag-profile.json").read_text())

    def section(**changes):
        return lambda: (project / "uag-profile.json").write_text(json.dumps({**profile, **changes}))
    cases = (("'enforcment' is not a section", section(enforcment={})), ("E_UNKNOWN_WORKFLOW", section(specification_workflows=["waterfall"])),
             ("E_CONFLICT", section(specification_workflows=["openspec", "gsd-core"])), ("E_INCOMPATIBLE_TOOL", section(testing={"languages": ["python"], "tools": ["stryker-net"]})),
             ("'fail_on' must hold", section(supply_chain={"fail_on": ["CRITICAL"]})), ("MODIFIED governance/RULES.md", lambda: (project / "governance/RULES.md").write_text("No rules.\n")),
             ("MISSING CLAUDE.md", lambda: (project / "CLAUDE.md").unlink()))
    good = {n: (project / n).read_bytes() for n in ("uag-profile.json", "governance/RULES.md", "CLAUDE.md")}
    for reason, breaks in cases:
        breaks()
        place.uag(project, "check", launcher=True, expected=1, contains=[reason, "INVALID"])
        out = place.uag(project, "verify", "--cache", ctx.cache, launcher=True, expected=1, contains=["REFUSED"])
        steps.need("PASS" not in out, f"{reason}: checks ran on a broken setup")
        for name, content in good.items():
            (project / name).write_bytes(content)
    place.uag(project, "check", launcher=True, contains=["VALID"])
    release(ctx, place.framework)
    place.uag(project, "verify", "--cache", ctx.cache, launcher=True, expected=2, contains=["E_FRAMEWORK"])
    return steps.outcome("governance/uag.py check and verify on broken configurations", cases=[reason for reason, _ in cases])


def check_agent_loading(ctx):
    steps = Steps(ctx)
    place = Place(ctx, steps)
    mark = f"marker-{secrets.token_hex(8)}"
    project = place.project("loaded", files={"governance/instructions/project.md": f"# Ours\n\n{mark}\n", "a.py": "x = 1\n"})
    place.uag(project, "install", "--agents", "claude", "--write")
    steps.need(not any((project / n).exists() for n in ("GEMINI.md", "opencode.json", ".agents")), "files of agents that were not chosen were written")
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), p1a._Capture)
    httpd.bodies = []
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        home = ctx.scratch("claude-home")
        done = p1a.claude(home, "-p", "Reply OK", "--max-turns", "1", cwd=project, ANTHROPIC_API_KEY="capture",
                          ANTHROPIC_BASE_URL=f"http://127.0.0.1:{httpd.server_address[1]}")
    finally:
        httpd.shutdown()
        httpd.server_close()
    steps.command("claude -p 'Reply OK' (the local endpoint answers with an error)", done, "non-zero")
    sent = "\n".join(httpd.bodies)
    rule = re.search(r"^\| T-01 \| (.+?) \|", (ctx.root / "governance/RULES.md").read_text(encoding="utf-8"), re.M)[1]
    for what, text in (("the prompt", "Reply OK"), ("the project's instructions", mark), ("the binding rules", rule), ("the framework's workflow", "governance/uag.py verify")):
        steps.need(text in sent, f"the request does not hold {what}")
    return steps.outcome("start Claude Code in a project that was set up, against a local capture endpoint", claude_code=p1a.claude_version(home), model_called=False)


TOPICS = ("Install", "existing project", "Configure", "Upgrade", "Roll back", "Uninstall", "all projects", "Not verified")


def guide_problems(root):
    """Commands and options of the guide that do not exist, and topics it lacks."""
    text = (root / GUIDE).read_text(encoding="utf-8")
    problems = [f"{GUIDE} says nothing on {topic!r}" for topic in TOPICS if topic.lower() not in text.lower()]
    helps = {}
    for line in re.findall(r"^python3 \S*uag\.py (.+)$", text, re.M):
        words = line.split("#")[0].split()
        words = words[2:] if words[0] == "--project" else words
        name = words[0]
        if name not in helps:
            done = vp.run(root, sys.executable, "-B", "scripts/uag.py", name, "--help")
            helps[name] = done.stdout if done.returncode == 0 else ""
        options = [] if name == "run" else [w for w in words[1:] if w.startswith("--")]
        problems += [f"{GUIDE}: 'uag.py {name}' has no {o or 'such command'}" for o in ([""] if not helps[name] else [o for o in options if o not in helps[name]])]
    problems += [f"{GUIDE} does not show 'uag.py {name}'" for name in ("detect", "install", "check", "fetch", "verify", "run", "upgrade", "rollback", "uninstall", "command") if name not in helps]
    return problems


def check_documentation(ctx):
    steps = Steps(ctx)
    steps.problems += guide_problems(ctx.root)
    proposal = (ctx.root / f"{p3b.PROPOSAL}/branch-protection.md").read_text(encoding="utf-8")
    steps.need("**Nothing here is active.**" in proposal and "optional" in proposal.lower(), "branch protection is not described as optional and not active")
    links = vp.check_group_directories(ctx.root)
    steps.need(links["status"] == "PASS", f"links: {links['details'].get('problems')}")
    steps.script("uag", "--project", ctx.root, "check", expected=1, contains=["this is the framework itself"])
    return steps.outcome("compare the guide with uag.py --help; follow the links in the documents")


def judge_faults(root, log, code):
    """Every selected fault, by name and in order, must be reported as detected."""
    expected = [f[0] for f in fault_inject.since(PHASE3B_MERGE, root)]
    summary = re.findall(r"^DETECTED (\d+)/(\d+) injected faults$", log, re.M)
    good = code == 0 and expected and summary == [(str(len(expected)),) * 2] and re.findall(r"^detected  (.+)$", log, re.M) == expected
    details = {"detected": summary[-1][0] if summary else None, "injected": summary[-1][1] if summary else None, "not_repeated": len(fault_inject.FAULTS) - len(expected)}
    return details, [] if good else ["not every selected fault was reported as detected"]


def check_fault_injection(ctx):
    done = vp.run(ctx.root, sys.executable, "-B", "scripts/fault_inject.py", "--since", PHASE3B_MERGE, timeout=1800)
    log = done.stdout + done.stderr
    details, problems = judge_faults(ctx.root, log, done.returncode)
    return dict(vp.outcome(problems, f"python3 scripts/fault_inject.py --since {PHASE3B_MERGE[:7]}", done.returncode, **details), log=log)


CHECKS = {
    "repository_state": check_repository_state,
    "earlier_phases": check_earlier_phases,
    "clean_install": check_clean_install,
    "existing_project": check_existing_project,
    "global_separate": check_global_separate,
    "upgrade_rollback": check_upgrade_rollback,
    "working_project": check_working_project,
    "configuration": check_configuration,
    "agent_loading": check_agent_loading,
    "documentation": check_documentation,
    "own_checks": p3b.check_own_checks,
    "unit_tests": p2a.check_unit_tests,
    "fault_injection": check_fault_injection,
    "global_config_unchanged": p3b.check_global_config_unchanged,
}


# Running and recording

def load_base():
    """An instance of verify_phase2a.py of its own, whose run and record functions work on this phase's names."""
    spec = importlib.util.spec_from_file_location("uag_phase4_base", ROOT / "scripts/verify_phase2a.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.__doc__, module.EVIDENCE, module.RECORD, module.CRITERIA = __doc__, EVIDENCE, RECORD, CRITERIA
    module.REQUIRED_CRITERIA, module.WORDING, module.CHECKS = REQUIRED_CRITERIA, WORDING, CHECKS
    module.REPEATED_CHECKS, module.STAGE_FILES, module.LAST_CHECKS = ("documentation",), [], LAST_CHECKS
    module.write_stage_evidence = lambda *_: None  # this phase integrates no upstream
    module.global_state = lambda: p3b.global_state()  # looked up late, so that tests can replace it
    record_run = module.verify

    def verify_and_name(root, cache, state="pre-commit"):
        record = record_run(root, cache, state)
        record.update(phase="4", generator="scripts/verify_phase4.py", scope=SCOPE, limitations=LIMITATIONS)
        (Path(root) / RECORD).write_text(Context(root, cache).redact(json.dumps(record, indent=2)) + "\n", encoding="utf-8")
        return record
    module.verify = verify_and_name
    module.engine = module.load_engine()
    judge_other = module.engine.result_problems

    def result_problems(ctx, result):
        if result["check"] != "fault_injection" or result["status"] != "PASS":
            return judge_other(ctx, result)
        path = ctx.root / EVIDENCE / "logs/fault_injection.log"
        details, found = judge_faults(ctx.root, path.read_text(encoding="utf-8") if path.is_file() else "", result["exit_code"])
        return [f"{result['requirement_id']}: the log does not support the recorded result"] if found or details != result["details"] else []
    module.engine.result_problems = result_problems
    return module


base = load_base()
verify, main = base.verify, base.main


if __name__ == "__main__":
    sys.exit(main())
