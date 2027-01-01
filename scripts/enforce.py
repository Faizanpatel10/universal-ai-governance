#!/usr/bin/env python3
"""Run the enforcement checks a project's profile requires, with the real pinned tools.

    enforce.py profile --project DIR [--cache DIR]     which checks apply, and are their tools there?
    enforce.py run     --project DIR --report FILE     Semgrep, Gitleaks and Conftest on the project
    enforce.py run     --project DIR --report FILE --staged   the same on what "git commit" would record

The profile and the meaning of each result are described in enforcement_results.py. FILE is relative to
the project. Tools come from the cache (--cache, or UAG_CACHE; filled by upstreams.py fetch), run on a
throwaway copy with a private home and nothing of the caller's environment, in a network namespace that
holds only a loopback interface. Where that namespace cannot be made, the result is BLOCKED; there is no
fallback. A project's own .semgrepignore, .gitleaks.toml, .gitleaksignore, conftest.toml, "nosemgrep"
and "gitleaks:allow" are not honoured: only an exception in the profile leaves a finding out.

  static    every tracked or untracked, not ignored file in Python, JavaScript, TypeScript or C#
  secrets   the same files of any type, and with "history" every commit of every ref, merges included
  policy    uag-profile.json, requirements.json, claims/ and records/, with the results of the other two.
            Each is checked by safe_documents.py first, and Conftest gets the bytes that were checked

--staged reads the index, so neither unstaged nor untracked files matter. It leaves the history out and
instead compares every completion claim with its records, as check_completion.py --recorded does. The hook of local_hook.py uses it.

Exit codes: 0 PASS; 1 FAIL or an unusable profile; 2 BLOCKED; 4 NOT_APPLICABLE, the project has no
enforcement section. Only 0 is a success.

Limits: only Linux x86-64 was tested. Files that Git ignores are not scanned. Outside a Git repository
every file is, except installed dependencies. The rules find patterns, not every vulnerability.
"""
if __name__ == "__main__":  # before any other import, so that no file of a project is loaded: see secure_start.py
    import os
    import sys
    sys.dont_write_bytecode = True  # a cache file would make a checkout unclean
    sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
    import secure_start
    secure_start.isolate()

import argparse
import json
import os
import re
import secrets
import shutil
import signal
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import enforcement_results as er
import safe_documents
import safe_files
import test_integrity as ti
import test_results as results
import upstreams
from test_integrity import Blocked

LANGUAGES = {".py": "Python", ".js": "JavaScript", ".mjs": "JavaScript", ".cjs": "JavaScript", ".jsx": "JavaScript",
             ".ts": "TypeScript", ".mts": "TypeScript", ".cts": "TypeScript", ".tsx": "TypeScript", ".cs": "C#"}
NOT_THE_PROJECT = {".git", "node_modules", ".venv", "__pycache__"}
FILES, CONTROL, FACTS = "files", "uag-control", "uag-facts.json"
TIMEOUT = 600
MB = 1024 * 1024
# (seconds, bytes of private memory per process, bytes per written file, which includes the captured output).
# On this repository Gitleaks used 0.1 GB. semgrep-core reserves 3 GB when it starts and uses 0.14 GB of it, so its
# real limit is SEMGREP_MEMORY, which it applies itself and reports as an error; the limit here is for what that misses.
LIMITS = {"conftest": (60, 1024 * MB, 8 * MB), "semgrep": (TIMEOUT, 6144 * MB, 256 * MB)}
SCANNER_LIMITS = (TIMEOUT, 2048 * MB, 256 * MB)
SEMGREP_MEMORY = 1024  # MiB for one rule on one file
LOG_OPTIONS = "--full-history --all --diff-merges=first-parent --diff-filter=tuxdb"


# The project's files

def git(project, *args, env=None, **kwargs):
    done = subprocess.run(["git", "-C", str(project), *args], capture_output=True, env=env, timeout=TIMEOUT, **kwargs)
    if done.returncode != 0:
        raise Blocked(f"git {args[0]} failed: {done.stderr.decode(errors='replace').strip()[-200:]}")
    return done.stdout


def plain_env():
    """The environment without Git's variables, so that a hook's repository is not mistaken for another."""
    return {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}


def in_repository(project):
    done = subprocess.run(["git", "-C", str(project), "rev-parse", "--is-inside-work-tree"], capture_output=True, env=plain_env())
    return done.returncode == 0


def snapshot(project, target, staged):
    """Copy the files to check into target. Returns their names; links are not followed."""
    project = Path(project).resolve()
    target.mkdir(parents=True)
    if staged:
        env = {**plain_env(), **({"GIT_INDEX_FILE": str(Path(os.environ["GIT_INDEX_FILE"]).absolute())} if "GIT_INDEX_FILE" in os.environ else {})}
        prefix = git(project, "rev-parse", "--show-prefix", env=env).decode().strip()
        if prefix:
            raise Blocked("--staged needs the top directory of the repository")
        git(project, "checkout-index", "--all", "--force", f"--prefix={target}/", env=env)
        names = [p.relative_to(target).as_posix() for p in target.rglob("*") if p.is_file() and not p.is_symlink()]
        return sorted(names)
    if in_repository(project):
        listed = git(project, "ls-files", "-z", "--cached", "--others", "--exclude-standard", env=plain_env()).decode()
        names = sorted(set(filter(None, listed.split("\0"))))
    else:
        names = sorted(p.relative_to(project).as_posix() for p in project.rglob("*")
                       if not NOT_THE_PROJECT & set(p.relative_to(project).parts))
    kept = [n for n in names if (project / n).is_file() and not (project / n).is_symlink()]
    for name in kept:
        (target / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(project / name, target / name)
    return kept


# Running a tool

def isolation():
    """The command prefix for a namespace without network. Blocked where it cannot be made or does not isolate."""
    prefix = ti.isolated()
    if prefix:
        try:
            seen = subprocess.run([*prefix, "sh", "-c", "readlink /proc/self/ns/net && cat /proc/self/net/dev"],
                                  capture_output=True, text=True, timeout=20)
            namespace, _, devices = seen.stdout.partition("\n")
            interfaces = {line.split(":")[0].strip() for line in devices.splitlines() if ":" in line}
            if seen.returncode == 0 and interfaces == {"lo"} and namespace != os.readlink("/proc/self/ns/net"):
                return prefix
        except (OSError, subprocess.SubprocessError):
            pass
    raise Blocked("the tools cannot be isolated from the network (unshare -rn), and they do not run without that")


class NotAllowed(Blocked):
    """A command that UAG never needs and that nothing here may start."""


SEMGREP_COMMANDS = ("scan", "--version")  # "semgrep mcp" and others reach code that is known to be vulnerable; see ADVISORIES.md


class Tools:
    """Runs pinned tools from the cache: no network, a private home, none of the caller's settings, fixed limits."""

    def __init__(self, cache, tmp):
        self.cache, self.tmp, self.prefix = Path(cache).resolve(), Path(tmp), isolation()

    def need(self, upstream):
        found = ti.missing(self.cache, upstream)
        if found:
            raise Blocked(f"{upstream} is unavailable: {'; '.join(found[:3])}")

    def __call__(self, name, *command, cwd):
        if Path(command[0]).name in ("semgrep", "pysemgrep") and command[1:2] not in [(c,) for c in SEMGREP_COMMANDS]:
            raise NotAllowed(f"only 'semgrep scan' may be started, not 'semgrep {' '.join(map(str, command[1:2]))}'")
        home = self.tmp / f"home-{name}"
        (home / "tmp").mkdir(parents=True, exist_ok=True)
        env = {"PATH": f"{self.cache / 'ENF-18/venv/bin'}:/usr/local/bin:/usr/bin:/bin", "HOME": str(home), "LANG": "C.UTF-8",
               "TMPDIR": str(home / "tmp"), "NO_COLOR": "1", "GIT_CONFIG_NOSYSTEM": "1", "PYTHONDONTWRITEBYTECODE": "1"}
        return limited(name, [*self.prefix, *limits(name), *map(str, command)], cwd, env, home)

    def clean(self, text):
        for path, label in ((self.tmp, "[tmp]"), (self.cache, "[cache]"), (Path.home(), "~")):
            text = text.replace(str(path), label)
        return " ".join(text.split())[:300]


def limits(name):
    """The prlimit prefix. Every process of the tool inherits it."""
    seconds, memory, written = LIMITS.get(name, SCANNER_LIMITS)
    # The scanners use several processors at once, so for them only the elapsed time is limited.
    return ["prlimit", "--core=0", f"--fsize={written}", *([f"--data={memory}"] if memory else []), *([f"--cpu={seconds}"] if name == "conftest" else []), "--"]


def limited(name, command, cwd, env, home):
    """(exit code, output, error output). Over a limit the tool and everything it started are stopped: Blocked.

    The output goes to files, so that it is limited like any other file and never collects in memory."""
    seconds, _, written = LIMITS.get(name, SCANNER_LIMITS)
    paths = [home / "stdout", home / "stderr"]
    with paths[0].open("wb") as out, paths[1].open("wb") as err:
        process = subprocess.Popen(command, cwd=cwd, env=env, stdin=subprocess.DEVNULL, stdout=out, stderr=err, start_new_session=True)
        try:
            code = process.wait(timeout=seconds)
        except subprocess.TimeoutExpired as exc:
            raise Blocked(f"{name} ran longer than {seconds} seconds") from exc
        finally:
            try:
                os.killpg(process.pid, signal.SIGKILL)  # also what the tool left running
            except ProcessLookupError:
                pass
            process.wait()
    if any(path.stat().st_size >= written for path in paths):
        raise Blocked(f"{name} wrote more than {written} bytes of output")
    if code < 0:
        raise Blocked(f"{name} was stopped by signal {-code}, perhaps at a limit")
    return code, *(path.read_text(encoding="utf-8", errors="replace") for path in paths)


def read_report(path, tool, code):
    """The JSON a scanner wrote. A missing or malformed file is no clean result."""
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise Blocked(f"{tool} exited {code} without writing its report") from None
    except ValueError as exc:
        raise Blocked(f"{tool} exited {code} and wrote a report that is not JSON") from exc


# Semgrep

def write_cases(target, kind):
    """The code of cases.json as files. {file: rule}. The credential is made up here, not stored."""
    cases = json.loads((er.ROOT / er.CASES).read_text(encoding="utf-8"))["rules"]
    made_up, written = secrets.token_hex(12), {}
    for rule, case in cases.items():
        for number, code in enumerate(case[kind]):
            name = f"{rule}-{number}{case['suffix']}"
            target.mkdir(parents=True, exist_ok=True)
            (target / name).write_text(code.replace("@VALUE@", made_up) + "\n", encoding="utf-8")
            written[name] = rule
    return written


def static(tools, source, names, section):
    tools.need("ENF-18")
    scan = tools.tmp / "semgrep"
    covered = [n for n in names if Path(n).suffix in LANGUAGES]
    for name in covered:
        (scan / FILES / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source / name, scan / FILES / name)
    controls = write_cases(scan / CONTROL, "vulnerable")
    (scan / ".git").mkdir()  # Semgrep's project root. Without it, one in a parent directory decides which files are left out
    (scan / ".semgrepignore").write_text("")  # replaces Semgrep's default list, which leaves out tests/ and more
    out = tools.tmp / "semgrep.json"
    code, _, _ = tools("semgrep", "semgrep", "scan", "--config", er.ROOT / er.RULES, "--json", f"--output={out}", "--quiet",
                       "--metrics=off", "--disable-version-check", "--error", "--strict", "--disable-nosem", "--no-git-ignore",
                       "--max-target-bytes=0", "--timeout=60", f"--max-memory={SEMGREP_MEMORY}", "--jobs=2", ".", cwd=scan)
    raw = read_report(out, "Semgrep", code)
    exceptions, found, fired = section.get("exceptions", []), [], {}
    for r in raw["results"]:
        where, _, name = r["path"].partition("/")
        rule = r["check_id"].rpartition(".")[2]
        if where == CONTROL:
            fired.setdefault(name, set()).add(rule)
            continue
        line = (source / name).read_text(encoding="utf-8", errors="replace").splitlines()[r["start"]["line"] - 1].strip()
        found.append({"rule": rule, "file": name, "line": r["start"]["line"], "message": r["extra"]["message"],
                      "exception": next((i for i, e in enumerate(exceptions) if e["check"] == "static" and
                                         (e["rule"], e["file"], e["line"].strip()) == (rule, name, line)), None)})
    working = {rule for rule in set(controls.values()) if all(rule in fired.get(n, ()) for n, r in controls.items() if r == rule)}
    return {"tool": "semgrep", "version": raw["version"], "exit_code": code, "control": sorted(working), "expected_files": covered,
            "scanned": sorted(p.partition("/")[2] for p in raw["paths"]["scanned"] if p.startswith(f"{FILES}/")), "results": found,
            "errors": [tools.clean(f"{e['type']} {e.get('path', '')} {e.get('message', e.get('long_msg', ''))}") for e in raw["errors"]]}


# Gitleaks

def toml_text(value):
    if "'''" in value:
        raise Blocked("an exception holds ''', which cannot be written to the Gitleaks configuration")
    return f"'''{value}'''"


def gitleaks_config(exceptions, prefix):
    """Gitleaks' own rules, and its narrowest exception: one rule AND one file AND one exact match."""
    lines = ["[extend]", "useDefault = true"]
    for entry in exceptions:
        match = f"^{re.escape(entry['context'])}[\"' :=]{{1,5}}{re.escape(entry['value'])}[\"']?$"
        lines += ["[[allowlists]]", f"targetRules = [{toml_text(entry['rule'])}]", 'condition = "AND"',
                  f"paths = [{toml_text('^' + re.escape(prefix + entry['file']) + '$')}]",
                  'regexTarget = "match"', f"regexes = [{toml_text(match)}]"]
    return "\n".join(lines) + "\n"


def leak_scan(tools, scope, target, prefix, section):
    """One scan, and one more for each exception, so that the report shows which finding it leaves out."""
    entries = [(i, e) for i, e in enumerate(section.get("exceptions", [])) if e["check"] == "secrets"]
    kind = ["git", target, f"--log-opts={LOG_OPTIONS}"] if scope == "history" else ["dir", "."]

    def scan(label, exceptions):
        config, out = tools.tmp / f"{scope}-{label}.toml", tools.tmp / f"{scope}-{label}.json"
        config.write_text(gitleaks_config(exceptions, prefix), encoding="utf-8")
        code, _, log = tools(f"gitleaks-{scope}-{label}", tools.cache / "ENF-19/bin/gitleaks", *kind, "--config", config, "--redact",
                             "--ignore-gitleaks-allow", "--no-banner", "--no-color", "--exit-code", str(er.LEAKS),
                             "--report-format", "json", "--report-path", out, cwd=tools.tmp if scope == "history" else target)
        if code not in (0, er.LEAKS):
            raise Blocked(f"Gitleaks ({scope}) exited {code}: {tools.clean(log)}")
        return code, log, {(f["Commit"], f["File"], f["StartLine"], f["StartColumn"], f["RuleID"]) for f in read_report(out, "Gitleaks", code)}
    code, log, found = scan("all", [])
    left_out = {number: found - scan(f"exception-{number}", [entry])[2] for number, entry in entries}
    control = {f for f in found if CONTROL in f[1]}
    ours = sorted(f for f in found - control if f[1].startswith(prefix))
    commits = re.search(r"(\d+) commits scanned", log)
    return {"exit_code": code, "control": bool(control), "commits": int(commits[1]) if commits else 0,
            "errors": [tools.clean(line) for line in log.splitlines() if re.search(r"\b(ERR|FTL)\b", line)],
            "outside_the_project": len(found - control) - len(ours),
            "findings": [{"rule": f[4], "file": f[1].removeprefix(prefix), "line": f[2], "commit": f[0],
                          "exception": next((n for n, gone in left_out.items() if f in gone), None)} for f in ours]}


def planted():
    return f"github = \"ghp_{secrets.token_hex(18)}\"\n"


def history_copy(tools, project):
    """A throwaway mirror with every ref, plus one commit that holds a planted token. The project is only read."""
    env = {**plain_env(), "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
           **{f"GIT_{who}_{what}": value for who in ("AUTHOR", "COMMITTER") for what, value in (("NAME", "uag"), ("EMAIL", "uag@localhost"))}}
    if not in_repository(project):
        raise Blocked("the profile wants the history scanned, but the project is in no Git repository")
    if git(project, "rev-parse", "--is-shallow-repository", env=env).strip() == b"true":
        raise Blocked("the repository is a shallow clone, so its history is incomplete")
    top, mirror = git(project, "rev-parse", "--show-toplevel", env=env).decode().strip(), tools.tmp / "history.git"
    commits = int(git(project, "rev-list", "--all", "--count", env=env))
    git(tools.tmp, "clone", "--quiet", "--mirror", "--shared", top, str(mirror), env=env)
    blob = git(mirror, "hash-object", "-w", "--stdin", env=env, input=planted().encode()).decode().strip()
    tree = git(mirror, "mktree", env=env, input=f"100644 blob {blob}\t{CONTROL}.txt\n".encode()).decode().strip()
    commit = git(mirror, "commit-tree", tree, "-m", "control", env=env).decode().strip()
    git(mirror, "update-ref", f"refs/heads/{CONTROL}", commit, env=env)
    return mirror, git(project, "rev-parse", "--show-prefix", env=env).decode().strip(), commits


def leaks(tools, source, names, section, project, staged):
    tools.need("ENF-19")
    scan = tools.tmp / "gitleaks"
    shutil.copytree(source, scan / FILES, symlinks=True)
    (scan / CONTROL).mkdir()
    (scan / CONTROL / "planted.txt").write_text(planted(), encoding="utf-8")
    found = leak_scan(tools, "files", scan, f"{FILES}/", section)
    del found["commits"]
    scans = [{"scope": "files", "scanned": len(names), **found}]
    if section["checks"].get("secrets", {}).get("history") is True and not staged:
        mirror, prefix, commits = history_copy(tools, project)
        found = leak_scan(tools, "history", mirror, prefix, section)
        # Gitleaks counts commits with a difference it can read; the control is one of them
        scans.append({"scope": "history", "scanned": found.pop("commits") - 1, "commits_in_repository": commits, **found})
    version = tools("gitleaks-version", tools.cache / "ENF-19/bin/gitleaks", "version", cwd=scan)[1].strip()
    return {"tool": "gitleaks", "version": version, "scans": scans}


# Conftest

def documents(source, names):
    """{name: the checked bytes} of what the policies read. Refused if one is unsafe or there are too many."""
    kinds = {er.PROFILE: "profile", "requirements.json": "requirements"}
    found = {}
    for name in names:
        kind = kinds.get(name) or ("claim" if re.fullmatch(r"claims/[^/]+\.json", name)
                                   else "record" if re.fullmatch(r"records/[^/]+\.json", name) else None)
        if kind is None:
            continue
        try:
            checked = safe_documents.read_record(source / name) if kind == "record" else safe_documents.read(source / name, kind)
        except safe_documents.Refused as exc:
            raise safe_documents.Refused(exc.kind, f"{name}: {exc.text}") from None
        if checked:
            found[name] = checked[0]
        if len(found) > safe_documents.MAX_DOCUMENTS or sum(map(len, found.values())) > safe_documents.MAX_TOTAL:
            raise safe_documents.Refused("size", "too many documents for one run")
    return found


def own(contents, kind):
    """A document this program writes, under the same checks."""
    data = json.dumps(contents).encode()
    safe_documents.check_types(safe_documents.parse(data), kind)
    return data


def conftest(tools, folder, contents):
    """(exit code, error text, result) for {name: checked bytes}, which are written here and read by nobody else.

    Without --show-builtin-errors a rule that fails to evaluate would count as passed."""
    for name, data in contents.items():
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        with (folder / name).open("xb") as file:
            file.write(data)
    code, out, log = tools("conftest", tools.cache / "ENF-17/bin/conftest", "test", "--combine", "--output", "json", "--strict",
                           "--show-builtin-errors", "--no-color", "--policy", er.ROOT / er.POLICIES, *contents, cwd=folder)
    if any((folder / name).read_bytes() != data for name, data in contents.items()):
        raise Blocked("a document changed while Conftest ran")
    try:
        return code, tools.clean(log), json.loads(out)
    except ValueError:
        raise Blocked(f"Conftest exited {code} without a result: {tools.clean(log or out)}") from None


def policy(tools, source, names, told, repository):
    tools.need("ENF-17")
    wanted = documents(source, names)
    languages = sorted({LANGUAGES[Path(n).suffix] for n in names if Path(n).suffix in LANGUAGES})
    facts = own({"schema": "uag-enforcement-facts/1", "languages": languages, "git_repository": repository, "results": told}, "facts")
    controls = json.loads((er.ROOT / er.POLICY_CONTROL).read_text(encoding="utf-8"))["documents"]
    code, error, report = conftest(tools, tools.tmp / "documents", {FACTS: facts, **wanted})
    kinds = {er.PROFILE: "profile", "requirements.json": "requirements", FACTS: "facts"}
    rejected = conftest(tools, tools.tmp / CONTROL, {name: own(contents, kinds.get(name) or name.partition("/")[0].removesuffix("s"))
                                                     for name, contents in controls.items()})[2]
    return {"tool": "conftest", "version": upstreams.load_lock(group="enforcement")["upstreams"]["ENF-17"]["version"], "exit_code": code,
            "error": error, "documents": list(wanted), "told": told, "report": report,
            "control": sorted({f["metadata"]["query"].rpartition(".")[2] for f in rejected[0].get("failures") or []})}


# Putting them together

def attempt(check, *args):
    try:
        return check(*args)
    except safe_documents.Refused as exc:
        return {"refused": str(exc)}
    except (Blocked, upstreams.Unusable, OSError, subprocess.SubprocessError, KeyError, TypeError) as exc:
        return {"blocked": str(exc).replace(str(Path.home()), "~") if isinstance(exc, (Blocked, upstreams.Unusable)) else f"{type(exc).__name__}: {exc}".replace(str(Path.home()), "~")}


def claims_of(source, names):
    """{claim: codes of the problems} that the completion gate finds in the records. The project's tests are
    not run here, since this check only reads the project; check_completion.py decides on a claim by running them."""
    import check_completion  # it imports this module's judge
    found = {}
    for name in (n for n in names if re.fullmatch(r"claims/[^/]+\.json", n)):
        try:
            found[name] = sorted({code for code, _ in check_completion.recorded(source, source / name)[1]})
        except (ValueError, RecursionError):
            found[name] = ["UNREADABLE"]
    return found


def perform(project, cache, staged=False):
    """The report of one run. Which checks run is decided by the profile that is being checked."""
    with tempfile.TemporaryDirectory(prefix="uag-enforce-") as tmp:
        tools = Tools(cache, tmp)
        source = tools.tmp / "project"
        names = snapshot(project, source, staged)
        section, problems = er.load(source)  # of the copy, so that every check sees the same profile
        if section is None or problems:
            raise ValueError("; ".join(d for _, d in problems) or f"the {'staged ' if staged else ''}{er.PROFILE} has no enforcement section")
        jobs = {"static": lambda: attempt(static, tools, source, names, section),
                "secrets": lambda: attempt(leaks, tools, source, names, section, project, staged)}
        skipped = {name: {"not_applicable": str(section["checks"][name].get("reason", ""))} for name in jobs if not er.mandatory(section, name)}
        with ThreadPoolExecutor(max_workers=2) as pool:
            running = {name: pool.submit(job) for name, job in jobs.items() if name not in skipped}
            checks = {**skipped, **{name: future.result() for name, future in running.items()}}
        judged_as = staged_section(section) if staged else section
        told = {name: er.judge_check(name, checks[name], judged_as)[0] for name in jobs}
        checks["policy"] = attempt(policy, tools, source, names, told, in_repository(project))
        report = {"schema": er.SCHEMA, "scope": "staged" if staged else "project", "configuration": er.configuration_digest(),
                  "network": "none", "checks": {name: checks[name] for name in er.CHECKS},
                  **({"claims": claims_of(source, names)} if staged else {})}
        report = json.loads(json.dumps(report))
        return *er.judge(report, judged_as), report


def staged_section(section):
    """The section for a run on staged files: the history is left out."""
    checks = section["checks"]
    return {**section, "checks": {**checks, "secrets": {**checks.get("secrets", {}), "history": False}}}


def show(verdict, problems, counts):
    print(f"{verdict} enforcement: {', '.join(f'{k}={v}' for k, v in counts.items())}".rstrip(": "))
    for code, detail in problems:
        print(f"  {code}: {detail}")
    return results.EXIT_CODES[verdict]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("action", choices=("profile", "run"))
    parser.add_argument("--project", default=".", type=Path)
    parser.add_argument("--cache", default=os.environ.get("UAG_CACHE"), type=Path)
    parser.add_argument("--report", help="where to write the result, relative to the project")
    parser.add_argument("--staged", action="store_true", help="check the index instead of the files")
    args = parser.parse_args(argv)
    if args.action == "run" and not (args.report and args.cache):
        parser.error("give --report FILE and --cache DIR (or set UAG_CACHE)")
    section, problems = er.load(args.project)
    if args.action == "profile":
        for name in er.CHECKS if section and not problems and args.cache else ():
            if er.mandatory(section, name):
                problems += [("E_MISSING_DEPENDENCY", f"{name}: {p}") for p in ti.missing(args.cache, er.TOOLS[name])]
        if problems:
            return show(results.FAIL, problems, {})
        if section is None:
            return show(results.NOT_APPLICABLE, [("E_NOT_APPLICABLE", "the profile has no enforcement section")], {})
        print("VALID: " + "; ".join(f"{n} {'mandatory' if er.mandatory(section, n) else 'NOT_APPLICABLE'}" for n in er.CHECKS)
              + ("" if args.cache else " (not checked whether the tools are available; give --cache)"))
        return 0
    try:
        with safe_files.Report(args.project, args.report) as report:  # an earlier one does not outlive a run that dies
            return publish_run(args, report, section, problems)
    except OSError as exc:
        return safe_files.refused(exc)


def publish_run(args, destination, section, problems):
    if problems and not args.staged:
        return show(results.FAIL, problems, {})
    if section is None and not args.staged:
        verdict, problems, counts = results.NOT_APPLICABLE, [("E_NOT_APPLICABLE", "the profile has no enforcement section")], {}
        report = {"schema": "uag-not-applicable/1", "not_applicable": problems[0][1]}
    else:
        try:
            verdict, problems, counts, report = perform(args.project, args.cache, args.staged)
        except ValueError as exc:
            return show(results.FAIL, [("E_PROFILE", str(exc))], {})
        except (Blocked, upstreams.Unusable, OSError, subprocess.SubprocessError) as exc:
            reason = str(exc).replace(str(Path.home()), "~")
            verdict, problems, counts = results.BLOCKED, [("E_TOOL_UNAVAILABLE", reason)], {}
            report = {"schema": "uag-blocked/1", "blocked": reason}
    destination.publish(json.dumps(report, indent=1, ensure_ascii=False) + "\n")
    return show(verdict, problems, counts)


if __name__ == "__main__":
    sys.exit(main())
