#!/usr/bin/env python3
"""Put Universal AI Governance into another project, and take it out again. scripts/uag.py is the command.

What a project gets, all of it recorded in governance/instructions/generated.lock.json:

  governance/RULES.md, AGENTS.md and the files of the chosen agents   generated, see agent_instructions.py
  governance/uag.py                                                   the launcher, see project_launcher.py
  governance/instructions/project.md, uag-profile.json                started once, then the project's own
  uag.home in the clone's own Git configuration                       where the framework is, never committed

Rules for every change:

  - Without --write there is only a plan. A conflict stops everything before the first file is written.
  - A file that the framework did not write is never replaced. --merge allows a marked block at the end of
    an existing AGENTS.md, CLAUDE.md or GEMINI.md; nothing allows more.
  - Before the first write the earlier state of each file is kept in the clone's .git/uag-previous. If a write
    fails, the files are put back. "rollback" does the same later, once, and only if nobody changed them since.
  - Nothing outside the project is written. Links are never followed.

Limits: only Linux was tested. Rolling back brings back the project's files, not an earlier checkout of
the framework.
"""
import hashlib
import json
import os
import shutil
import subprocess
from pathlib import Path

import agent_instructions as ai
import enforce
import enforcement_results
import supply_chain
import supply_chain_results
import test_integrity as ti
import workflow_profile

FRAMEWORK_ROOT = Path(__file__).resolve().parent.parent
LAUNCHER, LAUNCHER_SOURCE = "governance/uag.py", "scripts/project_launcher.py"
PROFILE, LOCK = workflow_profile.PROFILE, ai.LOCK
SEEDS = (ai.PROJECT, PROFILE)
SECTIONS = ("schema", "specification_workflows", "superpowers", "testing", "enforcement", "supply_chain", "ai_evaluation")
CHECKS = ("testing", "enforcement", "supply-chain")
PREVIOUS = "uag-previous"
# Files that show what a project is, also where the framework has no test tool for it.
MARKERS = {"package.json": "Node.js", "pyproject.toml": "Python package", "requirements.txt": "Python", "*.sln": ".NET solution", "*.csproj": ".NET project",
           "go.mod": "Go", "Cargo.toml": "Rust", "pom.xml": "Java (Maven)", "build.gradle*": "Java or Kotlin (Gradle)", "Gemfile": "Ruby", "composer.json": "PHP",
           "Package.swift": "Swift", "pubspec.yaml": "Dart or Flutter", "CMakeLists.txt": "C or C++ (CMake)", "*.tf": "Terraform", "Dockerfile": "container image",
           "*.ipynb": "Jupyter notebook"}
OPENAPI = ("openapi.json", "swagger.json")
CONFIGURED = ("Dockerfile", "Dockerfile.*", "*.Dockerfile", "*.tf")  # besides lock files, what the supply-chain check always assesses


class Refused(Exception):
    """(code, reason): doing it would lose or change something, or prove nothing."""


def sha(data):
    return hashlib.sha256(data).hexdigest()


def git(folder, *args):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_") or k.startswith("GIT_CONFIG")}
    return subprocess.run(["git", "-C", str(folder), *args], capture_output=True, text=True, env=env)


# The framework and the project

def framework_commit(root=None):
    """The commit of this checkout. With local changes it would name something else than what is installed."""
    root = root or FRAMEWORK_ROOT
    head, changed = git(root, "rev-parse", "HEAD"), git(root, "status", "--porcelain", "--untracked-files=no")
    if head.returncode != 0 or changed.returncode != 0:
        raise Refused("E_FRAMEWORK", "the framework is not a Git checkout, so its version is unknown; clone it instead of copying it")
    if changed.stdout.strip():
        raise Refused("E_FRAMEWORK", "the framework's checkout has local changes, so its commit does not describe it")
    return head.stdout.strip()


def project_root(path):
    path = Path(path).resolve()
    top = git(path, "rev-parse", "--show-toplevel") if path.is_dir() else None
    if top is None or top.returncode != 0 or Path(top.stdout.strip()).resolve() != path:
        raise Refused("E_PROJECT", "give the top directory of a Git repository; for a new project run 'git init' first")
    if path == FRAMEWORK_ROOT:
        raise Refused("E_PROJECT", "this is the framework itself")
    return path


def files_in(project):
    """Tracked and untracked files that Git does not ignore, without installed dependencies."""
    listed = git(project, "ls-files", "-z", "--cached", "--others", "--exclude-standard").stdout.split("\0")
    return [Path(n) for n in sorted(set(listed)) if n and not set(Path(n).parts) & set(ti.LEFT_OUT) and (project / n).is_file()]


def detect(project):
    """What the project is, from its files. Nothing is run."""
    files = [f for f in files_in(project) if f.as_posix() != LAUNCHER]
    kinds = {kind: next(str(f) for f in files if f.match(pattern)) for pattern, kind in MARKERS.items() if any(f.match(pattern) for f in files)}
    hints = []
    if any(f.match("playwright.config.*") and len(f.parts) == 1 for f in files):
        hints.append("web-ui: there is a Playwright configuration; the capability 'web-ui' with the tool 'playwright' can use it")
    for f in files:
        if f.name in OPENAPI:
            hints.append(f"http-api: {f} can be tested with the capability 'http-api' and the tool 'schemathesis'; it needs the command that starts the API")
    if any(f.suffix == ".csproj" and '"Testcontainers' in (project / f).read_text(encoding="utf-8", errors="replace") for f in files):
        hints.append("service-integration: Testcontainers is used; the capability 'service-integration' needs the images by digest")
    return {"kinds": kinds, "hints": hints,
            "languages": [name for name, meta in ti.LANGUAGES.items() if any(f.match(p) for f in files for p in meta["files"])],
            "analysed": sorted({enforce.LANGUAGES[f.suffix] for f in files if f.suffix in enforce.LANGUAGES}),
            "workflows": [name for name in workflow_profile.WORKFLOWS if workflow_profile.present(project, name)],
            "dependencies": [str(f) for f in files if supply_chain.dependency_file(f.name) or any(f.match(p) for p in CONFIGURED)],
            "agent files": [path for path in ("AGENTS.md", *filter(None, ai.AGENTS.values())) if (project / path).exists()]}


def fitting(found):
    """The optional checks that have something to check in the project."""
    return [c for c in CHECKS if c == "enforcement" or found[{"testing": "languages", "supply-chain": "dependencies"}[c]]]


def make_profile(found, checks):
    """A valid uag-profile.json for what was detected, with only the checks asked for."""
    if len(found["workflows"]) > 1:
        raise Refused("E_CONFLICT", f"files of {' and '.join(found['workflows'])} are present; a project may use one specification workflow")
    if missing := [c for c in checks if c not in fitting(found)]:
        raise Refused("E_NOT_APPLICABLE", f"there is nothing to check for {', '.join(missing)}: 'testing' needs {', '.join(ti.LANGUAGES)} files, "
                                          "'supply-chain' a lock file, pinned requirements, a Dockerfile or Terraform")
    profile = {"schema": workflow_profile.SCHEMA, "specification_workflows": found["workflows"], "superpowers": False}
    if "testing" in checks:
        profile["testing"] = {"languages": found["languages"], "tools": []}
    if "enforcement" in checks:
        # 'static' applies to every project, because the launcher is a Python file.
        profile["enforcement"] = {"approvers": ["owner"], "checks": {"static": {"mandatory": True}, "secrets": {"mandatory": True, "history": True},
                                                                     "policy": {"mandatory": True}}, "exceptions": []}
    if "supply-chain" in checks:
        profile["supply_chain"] = {"approvers": ["owner"], "fail_on": ["HIGH", "CRITICAL"], "database_max_age_hours": 72, "images": [],
                                   "exceptions": [], "unassessed": []}
    return profile


# Plans: (lines, {path: new bytes, or None to remove the file})

def linked(project, path):
    """Whether a directory on the way to the file is a link or not a directory."""
    parents = [project / p for p in Path(path).parents if str(p) != "."]
    return any(p.is_symlink() or p.exists() and not p.is_dir() for p in parents)


def installed(project):
    """The lock of an installed project, or None."""
    if not (project / LOCK).is_file():
        return None
    lock = ai.load_lock(project)
    if lock["mode"] != "install" or not isinstance(lock.get("setup"), dict):
        raise Refused("E_NOT_OURS", f"{LOCK} was not written by uag.py")
    return lock


def finish(project, lines, changes, lock, setup):
    """Add the lock, and refuse every path that leads through a link."""
    if changes or lock is not None:
        changes[LOCK] = None if lock is None else ai.lock_text({**lock, "setup": setup}).encode()
    lines += [f"CONFLICT {path}: a directory on the way is a link or a file" for path in changes if linked(project, path)]
    unchanged = [p for p, data in changes.items() if data is not None and (project / p).is_file() and (project / p).read_bytes() == data]
    for path in unchanged:
        del changes[path]
    same = {f"update {p}" for p in unchanged} | {f"update block in {p}" for p in unchanged}
    return [line for line in lines if line not in same], changes


def plan_install(project, agents, checks, merge=False, instructions=None):
    if installed(project):
        raise Refused("E_INSTALLED", "already installed; use 'upgrade', or edit uag-profile.json to change the checks")
    if (project / LOCK).exists() or (project / LOCK).is_symlink():
        raise Refused("E_NOT_OURS", f"{LOCK} exists and is not a lock of this framework")
    commit = framework_commit()
    lines, writes, lock = ai.plan(project, instructions, merge, agents)
    seeds = {}
    if ai.PROJECT in writes:
        lines.append(f"create {ai.PROJECT}: write your project's own instructions here")
        seeds[ai.PROJECT] = sha(writes[ai.PROJECT].encode())
    else:
        lines.append(f"keep {ai.PROJECT}: it exists")
    if (project / PROFILE).exists() or (project / PROFILE).is_symlink():
        lines.append(f"keep {PROFILE}: it exists" + (f"; the checks {', '.join(checks)} are not added to it" if checks else ""))
    else:
        writes[PROFILE] = json.dumps(make_profile(detect(project), checks), indent=2) + "\n"
        seeds[PROFILE] = sha(writes[PROFILE].encode())
        lines.append(f"create {PROFILE}: {', '.join(checks) or 'no optional checks'}")
    if (project / LAUNCHER).exists() or (project / LAUNCHER).is_symlink():
        lines.append(f"CONFLICT {LAUNCHER}: exists and was not generated here")
    else:
        lines.append(f"create {LAUNCHER}")
    changes = {path: text.encode() for path, text in writes.items()}
    changes[LAUNCHER] = (FRAMEWORK_ROOT / LAUNCHER_SOURCE).read_bytes()
    return finish(project, lines, changes, lock, {"framework": commit, "launcher": sha(changes[LAUNCHER]), "seeds": seeds})


def removal(project, path, entry):
    """(line, new bytes or None, whether it changes) for taking one generated file out."""
    file = project / path
    if not file.is_file() or file.is_symlink():
        return f"gone {path}: it is not there any more", None, False
    if entry["placement"] == "file":
        ours = sha(ai.read(file).encode()) == entry["sha256"]
        return (f"remove {path}", None, True) if ours else (f"KEPT {path}: it was edited", None, False)
    block = ai.find_block(ai.read(file))
    if block is None or ai.sha(block) != entry["sha256"]:
        return f"KEPT {path}: its generated block was edited", None, False
    return f"remove the block from {path}", ai.without_block(ai.raw(file), entry.get("separator", "")).encode(), True


def plan_upgrade(project, agents=None):
    lock = installed(project)
    if lock is None:
        raise Refused("E_NOT_INSTALLED", "nothing is installed here")
    commit, setup = framework_commit(), lock["setup"]
    before = setup["framework"]
    lines, writes, new = ai.plan(project, agents=agents)
    if ai.PROJECT in writes:
        lines.append(f"CONFLICT {ai.PROJECT}: it was deleted; restore it first")
    changes = {path: text.encode() for path, text in writes.items()}
    for path in sorted(set(lock["files"]) - set(new["files"])):  # an agent that is no longer wanted
        line, data, change = removal(project, path, lock["files"][path])
        lines.append(line.replace("KEPT", "CONFLICT", 1))
        if change:
            changes[path] = data
    file = project / LAUNCHER
    if file.is_symlink() or file.exists() and (not file.is_file() or sha(file.read_bytes()) != setup["launcher"]):
        lines.append(f"CONFLICT {LAUNCHER}: it was edited")
    else:
        changes[LAUNCHER] = (FRAMEWORK_ROOT / LAUNCHER_SOURCE).read_bytes()
        lines.append(f"update {LAUNCHER}")
    lines, changes = finish(project, lines, changes, new, {**setup, "framework": commit, "launcher": sha((FRAMEWORK_ROOT / LAUNCHER_SOURCE).read_bytes())})
    if before != commit:
        older = git(FRAMEWORK_ROOT, "merge-base", "--is-ancestor", commit, before).returncode == 0
        lines.insert(0, f"{'DOWNGRADE' if older else 'upgrade'} from {before[:12]} to {commit[:12]}")
    return lines, changes


def plan_uninstall(project):
    lock = installed(project)
    if lock is None:
        raise Refused("E_NOT_INSTALLED", "nothing is installed here")
    hook = project / git(project, "rev-parse", "--git-path", "uag").stdout.strip()
    if hook.is_dir():
        raise Refused("E_HOOK", "the commit hook is installed; remove it first: python3 governance/uag.py run local_hook remove")
    lines, changes = [], {}
    entries = {**lock["files"], LAUNCHER: {"placement": "file", "sha256": lock["setup"]["launcher"]}}
    for path, entry in entries.items():
        line, data, change = removal(project, path, entry)
        lines.append(line)
        if change:
            changes[path] = data
    for path in SEEDS:
        file, seed = project / path, lock["setup"]["seeds"].get(path)
        if file.is_file() and not file.is_symlink() and seed == sha(file.read_bytes()):
            lines.append(f"remove {path}")
            changes[path] = None
        elif file.exists():
            lines.append(f"KEPT {path}: it is the project's own")
    lines += [f"KEPT {name}/: evidence and claims are the project's own" for name in ("records", "claims") if (project / name).is_dir()]
    lines.append(f"remove {LOCK}")
    return finish(project, lines, changes, None, None)


# Carrying out a plan

def previous(project):
    return project / git(project, "rev-parse", "--git-path", PREVIOUS).stdout.strip()


def set_home(project):
    """Point the clone's own configuration at this framework while the project is set up, and not after."""
    if (project / LOCK).is_file():
        done = git(project, "config", "--local", "uag.home", str(FRAMEWORK_ROOT))
    else:
        done = git(project, "config", "--local", "--unset-all", "uag.home")
    if done.returncode not in (0, 5):  # 5: it was not set
        raise OSError(f"git config exited {done.returncode}")


def put(project, path, data):
    file = project / path
    if data is not None:
        file.parent.mkdir(parents=True, exist_ok=True)
        temporary = file.with_name(f".{file.name}.uag-new")
        temporary.write_bytes(data)
        if file.exists():
            shutil.copymode(file, temporary)
        temporary.replace(file)
        return
    file.unlink(missing_ok=True)
    for folder in file.parents:
        if folder == project or folder.is_dir() and any(folder.iterdir()):
            break
        if folder.is_dir():  # after a failed write it may never have been made
            folder.rmdir()


def restore(project, state, store):
    for path, entry in state.items():
        put(project, path, None if entry["before"] is None else (store / entry["before"]).read_bytes())


def apply(project, action, changes):
    """Write everything or nothing. The state before is kept for one rollback."""
    store = previous(project)
    fresh = store.with_name(PREVIOUS + "-new")
    shutil.rmtree(fresh, ignore_errors=True)
    fresh.mkdir(parents=True)
    state = {}
    for path, data in changes.items():
        file = project / path
        old = file.read_bytes() if file.is_file() else None
        state[path] = {"before": None if old is None else sha(old), "after": None if data is None else sha(data)}
        if old is not None:
            (fresh / sha(old)).write_bytes(old)
    (fresh / "state.json").write_text(json.dumps({"action": action, "files": state}, indent=1) + "\n", encoding="utf-8")
    try:
        for path, data in changes.items():
            put(project, path, data)
        set_home(project)
    except OSError:
        restore(project, state, fresh)
        shutil.rmtree(fresh)
        raise
    shutil.rmtree(store, ignore_errors=True)
    fresh.replace(store)


def rollback(project, write):
    """(action undone, plan lines). Only the last action, and only while its files are as it left them."""
    store = previous(project)
    try:
        saved = json.loads((store / "state.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise Refused("E_NO_PREVIOUS", "no earlier state is kept in this clone; use Git to go back") from None
    lines = []
    for path, entry in saved["files"].items():
        file = project / path
        now = sha(file.read_bytes()) if file.is_file() and not file.is_symlink() else "a link" if file.is_symlink() else None
        if now != entry["after"] or linked(project, path):
            lines.append(f"CONFLICT {path}: it was changed since")
        elif entry["before"] is not None and sha((store / entry["before"]).read_bytes()) != entry["before"]:
            lines.append(f"CONFLICT {path}: the kept copy was altered")
        else:
            lines.append(f"{'remove' if entry['before'] is None else 'restore'} {path}")
    if write and not any(line.startswith("CONFLICT") for line in lines):
        restore(project, saved["files"], store)
        set_home(project)
        shutil.rmtree(store)
    return saved["action"], lines


# Is the setup valid?

def problems_of(project):
    """[(code, detail)] of an installed project's setup and configuration. Runs no tool."""
    try:
        lock = installed(project)
        if lock is None:
            return [("E_NOT_INSTALLED", "nothing is installed here")]
        found, commit = [], framework_commit()
        if lock["setup"].get("framework") != commit:
            wanted = str(lock["setup"].get("framework"))
            found.append(("E_FRAMEWORK", f"the project was set up with {wanted[:12]}, the framework is at {commit[:12]}; run 'upgrade', or check out {wanted[:12]} there"))
        else:
            found += [("E_DRIFT", line) for line in ai.check(project)]
        launcher = project / LAUNCHER
        if launcher.is_symlink() or not launcher.is_file() or sha(launcher.read_bytes()) != lock["setup"].get("launcher"):
            found.append(("E_DRIFT", f"{LAUNCHER} is missing or was edited"))
    except Refused as exc:
        return [exc.args]
    except ai.Unusable as exc:
        return [("E_DRIFT", str(exc))]
    return found + profile_problems(project)


def profile_problems(project):
    profile, _ = workflow_profile.load(project)
    found = list(workflow_profile.check(project)[1])
    if profile is None:
        return found
    found += [("E_PROFILE", f"{name!r} is not a section of {PROFILE}; known are {', '.join(SECTIONS)}") for name in profile if name not in SECTIONS]
    if "testing" in profile:
        found += ti.check_profile(project)[1]
    for judge in (enforcement_results, supply_chain_results):
        found += judge.load(project)[1]
    return list(dict.fromkeys(found))
