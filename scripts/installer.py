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
  - Before the first write the earlier state is kept in a new directory of its own in the clone's
    .git/uag-previous: content and mode of each file, the directories, the setting uag.home. If a write fails,
    everything is put back. "rollback" does the same later, once, and only if nobody changed the files since.
  - A rollback first checks the kept state as a whole. The kept state is removed only after files, directories
    and settings were found to be back. An action that was interrupted, at whatever point, is undone by
    "rollback"; until then nothing else starts. Temporary files carry the random name of their action, and only
    those are removed. Two actions cannot run in one clone at the same time.
  - Nothing outside the project is written. Links are never followed, and a file with several names (a hard
    link) is not replaced. Only files that are recorded as the framework's are removed, and only directories
    that it made and that are empty.

Limits: only Linux was tested. Rolling back brings back the project's files, not an earlier checkout of
the framework. The kept state is protected against damage, not against somebody who rewrites it on purpose.
"""
import contextlib
import fcntl
import hashlib
import importlib
import json
import os
import re
import secrets
import stat
import subprocess
from pathlib import Path

import agent_instructions as ai
import enforce
import local_hook
import safe_files
import supply_chain
import test_integrity as ti
import test_results
import workflow_profile

FRAMEWORK_ROOT = Path(__file__).resolve().parent.parent
LAUNCHER, LAUNCHER_SOURCE = "governance/uag.py", "scripts/project_launcher.py"
PROFILE, LOCK = workflow_profile.PROFILE, ai.LOCK
SEEDS = (ai.PROJECT, PROFILE)
CHECKS = ("testing", "enforcement", "supply-chain")
PREVIOUS = "uag-previous"
KEPT, KEPT_SCHEMA = re.compile(r"(open|done)-(\d{6})-[0-9a-f]{16}"), "uag-kept-state/2"
HOME, HOME_BEFORE = "uag.home", "uag.homeBefore"  # the second holds a value that was there before "install"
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
    # Marker locations are candidates, not a runner configuration or proof of support.
    components = {}
    for path in files:
        for pattern, kind in MARKERS.items():
            if path.match(pattern):
                components.setdefault(path.parent.as_posix(), []).append({"kind": kind, "marker": path.as_posix()})
    hints = []
    if any(f.match("playwright.config.*") and len(f.parts) == 1 for f in files):
        hints.append("web-ui: there is a Playwright configuration; the capability 'web-ui' with the tool 'playwright' can use it")
    for f in files:
        if f.name in OPENAPI:
            hints.append(f"http-api: {f} can be tested with the capability 'http-api' and the tool 'schemathesis'; it needs the command that starts the API")
    if any(f.suffix == ".csproj" and '"Testcontainers' in (project / f).read_text(encoding="utf-8", errors="replace") for f in files):
        hints.append("service-integration: Testcontainers is used; the capability 'service-integration' needs the images by digest")
    return {"kinds": kinds, "components": dict(sorted(components.items())), "hints": hints,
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


def parents(paths):
    """Every directory above the paths, inside the project."""
    return {d.as_posix() for path in paths for d in Path(path).parents if str(d) != "."}


def own_directories(setup):
    """The directories that the framework made. A lock of the first version does not say, so there they all stay."""
    return set(setup.get("directories", ()))


def finish(project, lines, changes, lock, setup):
    """Add the lock, and refuse every path that leads through a link."""
    if changes or lock is not None:
        if lock is not None:
            files = (*lock["files"], LAUNCHER, LOCK, *SEEDS)
            made = own_directories(setup) | {d for d in parents(p for p, data in changes.items() if data is not None) | parents([LOCK]) if not (project / d).exists()}
            setup = {**setup, "directories": sorted(made & parents(files))}
        changes[LOCK] = None if lock is None else ai.lock_text({**lock, "setup": setup}).encode()
    lines += [f"CONFLICT {path}: a directory on the way is a link or a file" for path in changes if linked(project, path)]
    lines += [f"CONFLICT {path}: it is a hard link, the same file has other names" for path in changes
              if (project / path).is_file() and not (project / path).is_symlink() and (project / path).stat().st_nlink > 1]
    unchanged = [p for p, data in changes.items() if data is not None and (project / p).is_file() and (project / p).read_bytes() == data]
    for path in unchanged:
        del changes[path]
    same = {f"update {p}" for p in unchanged} | {f"update block in {p}" for p in unchanged}
    return [line for line in lines if line not in same], changes


def plan_install(project, agents, checks, merge=False, instructions=None):
    not_interrupted(project)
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
        lines += [f"CONFLICT {PROFILE}: it cannot be used: {code}: {detail}" for code, detail in profile_problems(project)]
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
    not_interrupted(project)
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
    not_interrupted(project)
    lock = installed(project)
    if lock is None:
        raise Refused("E_NOT_INSTALLED", "nothing is installed here")
    if local_hook.traces(project):
        raise Refused("E_HOOK", "the commit hook is installed; remove it first: python3 -I -S governance/uag.py run local_hook remove")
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


# Carrying out a plan. The kept state of one action is a directory open-N-ID while it is under way, then done-N-ID.

def container(project):
    path = Path(os.path.abspath(project / git(project, "rev-parse", "--git-path", PREVIOUS).stdout.strip()))
    return path.parent.resolve() / path.name


def kept_states(project, kind):
    """The names of the kept states, oldest first. Whatever else is in the directory is not ours."""
    store = container(project)
    if store.is_symlink() or store.exists() and not store.is_dir():
        raise Refused("E_NOT_OURS", f".git/{PREVIOUS} is a link or a file; move it away")
    return sorted(p.name for p in store.glob(f"{kind}-*") if KEPT.fullmatch(p.name) and (p / "state.json").is_file()) if store.is_dir() else []


def previous(project):
    """The directory with the state that "rollback" would bring back. It need not exist."""
    found = kept_states(project, "open") or kept_states(project, "done")
    return container(project) / (found[-1] if found else "none")


def transaction(name):
    """The random part of a kept state's name. It also marks the temporary files of that action."""
    return name.rpartition("-")[2]


@contextlib.contextmanager
def only_one(project):
    """One action at a time in a clone. The lock is on the directory that holds the kept states; it ends with the process."""
    fd = os.open(container(project).parent, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise Refused("E_BUSY", "another install, upgrade, uninstall or rollback is running in this clone") from None
        yield
    finally:
        os.close(fd)


def clear_unbegun(project):
    """Remove what an action left that was killed before its state was complete, so before it changed anything: its
    copies, which are named after their content, and its directory. Whatever else is in there stays."""
    store = container(project)
    if store.is_symlink() or not store.is_dir():
        return
    for name in sorted(p.name for p in store.iterdir() if KEPT.fullmatch(p.name) and p.is_dir() and not p.is_symlink()):
        with safe_files.Folder(store, name) as folder:
            if folder.look("state.json") is not None:
                continue
            folder.remove_leftovers(transaction(name))
            for file in os.listdir(folder.fd):
                try:
                    if re.fullmatch(r"[0-9a-f]{64}", file) and sha(folder.read(file)) == file:
                        folder.remove(file)
                except OSError:  # a link or anything else that is not ours
                    pass
        safe_files.remove_empty(store, [name])


def not_interrupted(project):
    if kept_states(project, "open"):
        raise Refused("E_INTERRUPTED", "an earlier action was interrupted; undo it with 'rollback --write'")


def settings(project):
    """{name: values} of the clone's own settings that an action changes."""
    return {name: git(project, "config", "--local", "-z", "--get-all", name).stdout.split("\0")[:-1] for name in (HOME, HOME_BEFORE)}


def set_settings(project, wanted):
    for name, values in wanted.items():
        if settings(project)[name] == values:
            continue
        # Git carries out each of these whole or not at all. So the setting is never gone in between, and if this
        # process is killed, it holds the first few of the new values.
        steps = [["--replace-all", name, values[0]], *(["--add", name, v] for v in values[1:])] if values else [["--unset-all", name]]
        for step in steps:
            done = git(project, "config", "--local", *step)
            if done.returncode not in ((0,) if values else (0, 5)):  # 5: it was not set
                raise OSError(f"git config exited {done.returncode}: {done.stderr.strip()[-200:]}")


def setting_is(name, now, state):
    """before, after, partly (one of the two, not completely written), or other: what a setting is like, compared with an action."""
    before, after = state["settings"]["before"][name], state["settings"]["after"][name]
    if now == before:
        return "before"
    if now == after or name == HOME and after and now == [str(FRAMEWORK_ROOT)]:  # the framework was moved since
        return "after"
    return "partly" if now and any(now == values[:len(now)] for values in (before, after)) else "other"


def settings_after(project, before, stays):
    """The clone points at this framework while the project is set up. Afterwards it has the value from before."""
    if not stays:
        return {HOME: before[HOME_BEFORE], HOME_BEFORE: []}
    return {HOME: [str(FRAMEWORK_ROOT)], HOME_BEFORE: before[HOME] if installed(project) is None else before[HOME_BEFORE]}


def present(project, path, owner=None):
    """(content, mode) of a file, or (None, None). Raises OSError for a link and anything else that is not simply a file."""
    try:
        with safe_files.Folder(project, Path(path).parent) as folder:
            data = folder.read(Path(path).name, owner)
            return data, None if data is None else stat.S_IMODE(folder.look(Path(path).name).st_mode)
    except FileNotFoundError:
        return None, None


def put(project, path, data, owner, mode=None):
    """Write or remove one file for the transaction OWNER. Its mode stays as it is; MODE is for a file that is not there."""
    now, _ = present(project, path)
    if data is None:
        if now is not None:
            with safe_files.Folder(project, Path(path).parent) as folder:
                folder.remove(Path(path).name, now)
        return
    with safe_files.Folder(project, Path(path).parent, create=True) as folder:
        folder.put(Path(path).name, data, now, mode if now is None else None, owner)


def digest(state):
    return sha(json.dumps({k: v for k, v in state.items() if k != "digest"}, sort_keys=True).encode())


def keep(project, action, changes, older):
    """Keep the state before an action. Returns the name of the new directory and what is written in it."""
    store = container(project)
    old = kept_states(project, "done")
    made = not store.exists()
    name = f"open-{int(KEPT.fullmatch(old[-1])[2]) + 1 if old else 1:06d}-{secrets.token_hex(8)}"
    lock = installed(project)
    ours = own_directories(lock["setup"]) if lock else set()
    before = settings(project)
    files, contents = {}, {}
    for path, data in changes.items():
        now, mode = present(project, path)
        files[path] = {"before": None if now is None else sha(now), "mode": mode, "after": None if data is None else sha(data)}
        if now is not None:
            contents[sha(now)] = now
    leaving = {d: stat.S_IMODE((project / d).stat().st_mode) for d in sorted(ours & parents(p for p, data in changes.items() if data is None)) if (project / d).is_dir()}
    creating = sorted(d for d in parents(p for p, data in changes.items() if data is not None) if not (project / d).exists())
    state = {"schema": KEPT_SCHEMA, "action": action, "files": files, "directories": {"created": creating, "removed": leaving},
             "settings": {"before": before, "after": settings_after(project, before, changes.get(LOCK, b"") is not None)},
             "container_made": made or any(s.get("container_made") is True for _, s in older)}
    state["digest"] = digest(state)
    try:
        with safe_files.Folder(store.parent, store.name, create=True) as folder:
            os.mkdir(name, 0o700, dir_fd=folder.fd)
        with safe_files.Folder(store, name) as folder:
            for key, content in contents.items():
                folder.put(key, content, None, owner=transaction(name))
            folder.put("state.json", (json.dumps(state, indent=1) + "\n").encode(), None, owner=transaction(name))  # last: without it nothing was begun
    except OSError:
        give_up(project, name, state, older)
        raise
    return name, state


def give_up(project, name, state, older):
    """Remove the kept state of an action that changed nothing in the end."""
    if (container(project) / name).is_dir():
        discard(project, name, state)
    if state["container_made"] and not older:
        safe_files.remove_empty(container(project).parent, [PREVIOUS])


def read_state(project, name):
    """What a kept state says, or Refused if it is not complete and as it was written."""
    try:
        with safe_files.Folder(container(project), name) as folder:
            state = json.loads(folder.read("state.json", transaction(name)))
        if state["schema"] == KEPT_SCHEMA and state["digest"] == digest(state) and state["files"]:
            return state
    except (OSError, ValueError, KeyError, TypeError):
        pass
    raise Refused("E_KEPT_STATE", f"the kept state in .git/{PREVIOUS}/{name} is incomplete or was altered, so nothing was changed; use Git to go back, then remove that directory")


def kept_copy(project, name, entry):
    """The earlier content of a file, or None if the kept copy is missing or altered."""
    try:
        with safe_files.Folder(container(project), name) as folder:
            data = folder.read(entry["before"], transaction(name))
    except OSError:
        return None
    return data if data is not None and sha(data) == entry["before"] else None


def now_as(project, path, entry, owner=None):
    """before, after, or other: what the file is like, compared with an action."""
    try:
        data, _ = present(project, path, owner)
    except OSError:
        return "other"
    seen = None if data is None else sha(data)
    return "before" if seen == entry["before"] else "after" if seen == entry["after"] else "other"


def remove_leftovers(project, name, state):
    """Take away the temporary files that this action, or an earlier attempt to undo it, left when it was killed."""
    for base, folders in ((project, {Path(path).parent for path in state["files"]}), (container(project), {Path(name)})):
        for folder in sorted(folders):
            try:
                with safe_files.Folder(base, folder) as opened:
                    opened.remove_leftovers(transaction(name))
            except FileNotFoundError:
                pass


def restore(project, name, state):
    """Put back what an action changed. A file that is neither as before nor as the action left it stays as it is."""
    remove_leftovers(project, name, state)
    for path, entry in state["files"].items():
        if now_as(project, path, entry) == "after":
            old = None if entry["before"] is None else kept_copy(project, name, entry)
            if old is None and entry["before"] is not None:
                raise OSError(f"the kept copy of {path} is missing or altered")
            put(project, path, old, transaction(name), entry["mode"] if entry["after"] is None else None)  # a file that is there keeps its mode
    for folder, mode in sorted(state["directories"]["removed"].items()):
        with safe_files.Folder(project, folder, create=True) as made:
            if stat.S_IMODE(os.fstat(made.fd).st_mode) != mode:
                os.fchmod(made.fd, mode)
    safe_files.remove_empty(project, state["directories"]["created"])
    now = settings(project)
    set_settings(project, {key: values for key, values in state["settings"]["before"].items() if setting_is(key, now[key], state) != "other"})


def not_back(project, state, files=None):
    """What is not as it was before the action: files (only FILES, if given), directories and settings."""
    found = [path for path, entry in state["files"].items() if (files is None or path in files) and now_as(project, path, entry) != "before"]
    found += [f"{d}/" for d, mode in state["directories"]["removed"].items() if not (project / d).is_dir() or stat.S_IMODE((project / d).stat().st_mode) != mode]
    found += [f"{d}/" for d in state["directories"]["created"] if (project / d).is_dir() and not (project / d).is_symlink() and not any((project / d).iterdir())]
    now = settings(project)
    return found + [f"the setting {key}" for key, values in state["settings"]["before"].items() if now[key] != values]


def discard(project, name, state):
    """Remove a kept state: its own files, and its directory unless somebody put something else there."""
    with safe_files.Folder(container(project), name) as folder:
        for file in (*{e["before"] for e in state["files"].values() if e["before"]}, "state.json"):
            if folder.look(file) is not None:
                folder.remove(file)
    safe_files.remove_empty(container(project), [name])


def rename(project, name, kind):
    new = f"{kind}-{name.partition('-')[2]}"
    with safe_files.Folder(container(project).parent, PREVIOUS) as folder:
        os.rename(name, new, src_dir_fd=folder.fd, dst_dir_fd=folder.fd)
    return new


def apply(project, action, changes):
    """Write everything or nothing. The state before is kept for one rollback."""
    with only_one(project):
        not_interrupted(project)
        clear_unbegun(project)
        carry_out(project, action, changes)


def carry_out(project, action, changes):
    older, touched = [], set()
    for name in kept_states(project, "done"):
        try:
            older.append((name, read_state(project, name)))
        except Refused:  # damaged: what is in it is not known, so it stays
            pass
    name, state = keep(project, action, changes, older)
    try:
        for path, data in changes.items():
            if now_as(project, path, state["files"][path]) != "before":
                raise OSError(f"{path} was changed meanwhile")
            touched.add(path)
            put(project, path, data, transaction(name))
        safe_files.remove_empty(project, state["directories"]["removed"])
        set_settings(project, state["settings"]["after"])
        if wrong := [path for path, entry in state["files"].items() if now_as(project, path, entry) != "after"]:
            raise OSError(f"not as written: {', '.join(wrong)}")
        if settings(project) != state["settings"]["after"]:
            raise OSError("the settings are not as written")
    except BaseException as exc:
        try:
            restore(project, name, state)
            if wrong := not_back(project, state, touched):  # then the kept state must stay
                raise OSError(f"not back: {', '.join(wrong)}")
        except OSError as failed:
            raise OSError(f"{exc}; putting the files back failed too ({failed}). Run 'rollback --write' when the cause is gone") from exc
        give_up(project, name, state, older)
        raise
    rename(project, name, "done")
    for old, its_state in older:
        discard(project, old, its_state)


def rollback(project, write):
    """(action undone, plan lines). Only the last action, and only while its files are as it left them."""
    with only_one(project):
        if write:
            clear_unbegun(project)
        return undo(project, write)


def undo(project, write):
    name = previous(project).name
    if name == "none":
        old = " (.git/uag-previous/state.json was written by an earlier version, which this one does not read)" if (container(project) / "state.json").is_file() else ""
        raise Refused("E_NO_PREVIOUS", f"no earlier state is kept in this clone{old}; use Git to go back")
    state, lines = read_state(project, name), []
    if name.startswith("open"):
        lines.append("It was interrupted; what is back already stays")
    for path, entry in state["files"].items():
        now = now_as(project, path, entry, transaction(name))
        if now == "other" or linked(project, path):
            lines.append(f"CONFLICT {path}: it was changed since")
        elif now == "after" and entry["before"] is not None and kept_copy(project, name, entry) is None:
            lines.append(f"CONFLICT {path}: the kept copy was altered")
        else:
            lines.append(f"as before {path}" if now == "before" else f"{'remove' if entry['before'] is None else 'restore'} {path}")
    lines += [f"CONFLICT {d}: it is a link or a file" for d in state["directories"]["removed"] if (project / d).is_symlink() or (project / d).is_file()]
    for key, values in settings(project).items():
        now, wanted = setting_is(key, values, state), " ".join(state["settings"]["before"][key]) or "not set"
        if now == "other":
            lines.append(f"CONFLICT the setting {key}: it was changed since; before the action it was: {wanted}. Set it to that yourself, then repeat this")
        elif now != "before":
            lines.append(f"restore the setting {key}: {wanted}")
    if write and not any(line.startswith("CONFLICT") for line in lines):
        name = rename(project, name, "open")  # until everything is back, the kept state stays and nothing else may start
        restore(project, name, state)
        if wrong := not_back(project, state):
            raise OSError(f"not back: {', '.join(wrong)}. The kept state is still there; run 'rollback --write' again")
        discard(project, name, state)
        if state["container_made"]:
            safe_files.remove_empty(container(project).parent, [PREVIOUS])
    return state["action"], lines


# Is the setup valid?

def problems_of(project):
    """[(code, detail)] of an installed project's setup and configuration. Runs no tool."""
    try:
        not_interrupted(project)
        lock = installed(project)
        if lock is None:
            return [("E_NOT_INSTALLED", "nothing is installed here")]
        found, commit = [], framework_commit()
        if lock["setup"].get("framework") != commit:
            wanted = str(lock["setup"].get("framework"))
            found.append(("E_FRAMEWORK", f"the project was set up with {wanted[:12]}, the framework is at {commit[:12]}; run 'upgrade' with the framework's own scripts/uag.py, or check out {wanted[:12]} there"))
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
    """Everything that makes the profile unusable, by the validators that the checks themselves use."""
    profile, _ = workflow_profile.load(project)
    found = list(workflow_profile.check(project)[1])
    if profile is None:
        return found
    if "testing" in profile:
        found += ti.check_profile(project)[1]
    for module in test_results.PROFILE_CHECKS.values():
        found += importlib.import_module(module).load(project)[1]
    return list(dict.fromkeys(found))
