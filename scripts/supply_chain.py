#!/usr/bin/env python3
"""Scan a project's dependencies, configuration files and container images with the pinned Trivy.

    supply_chain.py run --project DIR --report FILE [--cache DIR]

The profile section and the meaning of each result are described in supply_chain_results.py. FILE is
relative to the project. Trivy comes from the cache, and so does its vulnerability database, which
trivy_database.py checks before each run. Trivy runs as the tools of enforce.py do: on a throwaway copy,
without network, with a private home and fixed limits, or not at all.

  project   lock files and pinned requirements of the files Git knows (tracked, or untracked and not
            ignored), and Dockerfiles, Kubernetes, Terraform and other configuration files
  images    each image of the profile, exported by "docker save" or read from a file. No container is
            created or started

What a project could use to hide a finding has no effect: .trivyignore, trivy.yaml and VEX files are not
read, and "trivy:ignore" comments are defused in the copy. Only an exception in the profile leaves a
finding out. Vulnerable lock files and a bad Dockerfile are planted in every project scan, and a scan
that does not report them is no result.

Exit codes: 0 PASS; 1 FAIL or an unusable profile; 2 BLOCKED; 4 NOT_APPLICABLE, the project has no
supply_chain section. Only 0 is a success.

Limits: only Linux x86-64 was tested. Java archives, dependencies without a lock file and files Trivy
does not support are reported as unassessed, as far as this script knows their names; one it does not know
is not mentioned. Trivy's configuration rules are those built into the pinned version.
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
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import enforce
import safe_files
import supply_chain_results as judge
import test_results as results
import trivy_database
import upstreams
from test_integrity import Blocked

FILES, CONTROL = "files", "uag-control"
# File names Trivy reads a dependency list from, by what it calls them.
LOCKS = {"package-lock.json": "npm", "yarn.lock": "yarn", "pnpm-lock.yaml": "pnpm", "bun.lock": "bun", "poetry.lock": "poetry",
         "Pipfile.lock": "pipenv", "uv.lock": "uv", "packages.lock.json": "nuget", "packages.config": "nuget", "go.mod": "gomod",
         "Cargo.lock": "cargo", "composer.lock": "composer", "Gemfile.lock": "bundler", "mix.lock": "hex", "pubspec.lock": "pub"}
REQUIREMENTS = re.compile(r"(?:.*[-_.])?requirements(?:[-_.].*)?\.(?:txt|lock)")
# Files that name dependencies without fixing them, and the lock that would: assessed only through that lock.
UNLOCKED = {"package.json": ("package-lock.json", "yarn.lock", "pnpm-lock.yaml", "bun.lock"), "Pipfile": ("Pipfile.lock",),
            "Cargo.toml": ("Cargo.lock",), "composer.json": ("composer.lock",), "Gemfile": ("Gemfile.lock",)}
UNSUPPORTED = {"pom.xml": "needs Trivy's Java database, which is not used", "build.gradle": "Trivy reads only gradle.lockfile",
               "docker-compose.yml": "Trivy has no rules for Compose files", "docker-compose.yaml": "Trivy has no rules for Compose files",
               "compose.yml": "Trivy has no rules for Compose files", "compose.yaml": "Trivy has no rules for Compose files"}
IGNORES = re.compile(rb"(trivy|tfsec):ignore", re.I)
PLANTED = {
    "pip/requirements.txt": "urllib3==1.24.1\n",
    "npm/package-lock.json": json.dumps({"name": "c", "version": "1.0.0", "lockfileVersion": 3, "packages": {
        "": {"name": "c", "version": "1.0.0", "dependencies": {"lodash": "4.17.15"}}, "node_modules/lodash": {"version": "4.17.15"}}}),
    "npm-dev/package-lock.json": json.dumps({"name": "c", "version": "1.0.0", "lockfileVersion": 3, "packages": {
        "": {"name": "c", "version": "1.0.0", "devDependencies": {"lodash": "4.17.15"}}, "node_modules/lodash": {"version": "4.17.15", "dev": True}}}),
    "nuget/packages.lock.json": json.dumps({"version": 1, "dependencies": {"net8.0": {
        "Newtonsoft.Json": {"type": "Direct", "requested": "[12.0.3, )", "resolved": "12.0.3", "contentHash": "x"}}}}),
    "dockerfile/Dockerfile": "FROM scratch\nUSER root\n"}
OFFLINE = ("--skip-db-update", "--skip-java-db-update", "--offline-scan", "--skip-version-check", "--disable-telemetry",
           "--cache-backend", "memory", "--ignorefile", "", "--format", "json", "--exit-code", str(judge.FOUND))

PROJECT_SCAN = ("fs", "--scanners", "vuln,misconfig", "--skip-check-update", "--include-dev-deps", "--file-patterns", r"pip:requirements[^/]*\.(txt|lock)$")


def dependency_file(name):
    base = name.rpartition("/")[2]
    return base in LOCKS or bool(REQUIREMENTS.fullmatch(base))


def names_nothing(path):
    """Whether a lock file or package.json lists no dependency at all, so that there is nothing to report."""
    base, data = path.name, path.read_bytes()
    if REQUIREMENTS.fullmatch(base):
        return not any(line.strip() and not line.lstrip().startswith("#") for line in data.decode(errors="replace").splitlines())
    if base not in ("packages.lock.json", "package-lock.json", "package.json"):
        return False
    try:
        value = json.loads(data)
        if base == "packages.lock.json":
            return not any(value["dependencies"].values())
        if base == "package-lock.json":
            return set(value["packages"]) <= {""}
        return not any(value.get(k) for k in ("dependencies", "devDependencies", "optionalDependencies", "peerDependencies", "bundledDependencies", "workspaces"))
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
        return False  # unreadable: then Trivy must show what it makes of it


def develops(path):
    """Whether a Pipfile.lock has development packages. Trivy 0.77.0 leaves them out, even with --include-dev-deps."""
    try:
        return bool(json.loads(path.read_bytes()).get("develop"))
    except (ValueError, AttributeError, RecursionError):
        return False  # unreadable: then Trivy must show what it makes of it


def expectations(source, names):
    """(files Trivy must report a dependency list for, [files it cannot assess, with the reason])."""
    present, unassessed = set(names), []
    names = [n for n in names if not names_nothing(source / n)]
    for name in names:
        folder, _, base = name.rpartition("/")
        beside = [f"{folder}/{lock}" if folder else lock for lock in UNLOCKED.get(base, ())]
        if beside and not present & set(beside):
            unassessed.append({"target": name, "reason": "names dependencies, but no lock file beside it fixes their versions"})
        elif base.endswith((".csproj", ".fsproj")) and (f"{folder}/packages.lock.json" if folder else "packages.lock.json") not in present:
            unassessed.append({"target": name, "reason": "names dependencies, but there is no packages.lock.json"})
        elif base == "Pipfile.lock" and develops(source / name):
            unassessed.append({"target": name, "reason": "Trivy leaves out its development packages"})
        elif base in UNSUPPORTED or base.endswith((".jar", ".war")):
            unassessed.append({"target": name, "reason": UNSUPPORTED.get(base, "needs Trivy's Java database, which is not used")})
    return {n for n in names if dependency_file(n)}, unassessed


def dockerfile(name):
    base = name.rpartition("/")[2].lower()
    return base in ("dockerfile", "containerfile") or base.startswith("dockerfile.") or base.endswith(".dockerfile")


def scan_copy(tools, source, names):
    """The files under FILES and the planted ones under CONTROL. Comments that switch rules off are defused."""
    scan = tools.tmp / "trivy"
    for name in names:
        target = scan / FILES / name
        target.parent.mkdir(parents=True, exist_ok=True)
        data = (source / name).read_bytes()
        target.write_bytes(IGNORES.sub(rb"\1-ignore", data))
    for name, text in PLANTED.items():
        (scan / CONTROL / name).parent.mkdir(parents=True, exist_ok=True)
        (scan / CONTROL / name).write_text(text)
    return scan


def trivy(tools, label, command, target, cwd):
    """(exit code, report). The database is linked into a cache directory of this run's own."""
    cache, out = tools.tmp / f"trivy-cache-{label}", tools.tmp / f"trivy-{label}.json"
    cache.mkdir()
    (cache / "trivy.yaml").write_text("{}\n")
    (cache / "db").symlink_to(tools.cache / "ENF-20" / trivy_database.FOLDER)
    code, _, log = tools("trivy", tools.cache / "ENF-20/bin/trivy", *command, *OFFLINE, "--cache-dir", cache, "--config", cache / "trivy.yaml",
                         "--output", out, *target, cwd=cwd)
    if code not in (0, judge.FOUND):
        raise Blocked(f"Trivy exited {code}: {tools.clean(log[-600:])}")
    return code, enforce.read_report(out, "Trivy", code)


def findings_of(result, target):
    """The findings of one entry of Trivy's report."""
    found = [{"kind": "vulnerability", "id": v["VulnerabilityID"], "severity": v["Severity"], "target": target, "package": v["PkgName"],
              "installed": v["InstalledVersion"], "fixed": v.get("FixedVersion", ""), "title": v.get("Title", "")[:120]}
             for v in result.get("Vulnerabilities") or []]
    return found + [{"kind": "misconfiguration", "id": m["ID"], "severity": m["Severity"], "target": target, "package": "-",
                     "line": m.get("CauseMetadata", {}).get("StartLine", 0), "title": m["Title"][:120]}
                    for m in result.get("Misconfigurations") or [] if m["Status"] == "FAIL"]


def scan_project(tools, source, names):
    scan = scan_copy(tools, source, names)
    code, report = trivy(tools, "project", PROJECT_SCAN, ["."], scan)
    expected, unassessed = expectations(source, names)
    assessed, control, findings = set(), set(), []
    for result in report.get("Results") or []:
        place, _, name = result["Target"].partition("/")
        found = findings_of(result, name)
        if place == CONTROL:
            kind = name.partition("/")[0]
            control |= {kind} if judge.CONTROLS.get(kind) in {f["id"] for f in found} else set()
            continue
        if result["Class"] == "config" or result.get("Packages"):
            assessed.add(name)
        findings += found
    expected |= {n for n in names if dockerfile(n)}
    for name in sorted(expected - assessed):
        unassessed.append({"target": name, "reason": "Trivy reported nothing it read from this file"})
    return {"scope": "project", "exit_code": code, "control": sorted(control), "assessed": sorted(assessed), "unassessed": unassessed,
            "findings": sorted(findings, key=lambda f: (f["target"], f["id"], f["package"])),
            "defused_comments": sum(bool(IGNORES.search((source / n).read_bytes())) for n in names)}


def export(image, project, target):
    """The image as an archive. "docker save" reads it; nothing is created or started."""
    if image.startswith("file:"):
        path = Path(project) / image.removeprefix("file:")
        if path.is_symlink() or not path.resolve().is_relative_to(Path(project).resolve()) or not path.is_file():
            raise Blocked("there is no such file in the project")
        shutil.copyfile(path, target)
        return
    try:
        done = subprocess.run(["docker", "save", "--output", str(target), image], capture_output=True, text=True, timeout=enforce.TIMEOUT)
    except (OSError, subprocess.SubprocessError) as exc:
        raise Blocked(f"docker save could not be run ({type(exc).__name__})") from exc
    if done.returncode != 0:
        raise Blocked(f"docker save failed: {' '.join(done.stderr.split())[-200:]}")


def scan_image(tools, image, number, project):
    archive = tools.tmp / f"image-{number}.tar"
    export(image, project, archive)
    code, report = trivy(tools, f"image-{number}", ("image", "--scanners", "vuln", "--input", archive), [], tools.tmp)
    archive.unlink()
    system, assessed, unassessed, findings = report.get("Metadata", {}).get("OS") or {}, [], [], []
    packages = 0
    for result in report.get("Results") or []:
        packages += len(result.get("Packages") or [])
        assessed.append(f"{image} {result['Type']}")
        findings += findings_of(result, image)
    if not system.get("Family") or not any(r["Class"] == "os-pkgs" and r.get("Packages") for r in report.get("Results") or []):
        unassessed.append({"target": image, "reason": "Trivy recognised no operating system packages in it"})
    elif system.get("EOSL"):
        unassessed.append({"target": image, "reason": f"{system['Family']} {system['Name']} is no longer supported, so new advisories are missing"})
    unique = {(f["id"], f["package"], f["installed"]): f for f in findings}
    return {"scope": image, "exit_code": code, "control": [], "system": f"{system.get('Family', '?')} {system.get('Name', '?')}", "packages": packages,
            "assessed": sorted(set(assessed)), "unassessed": unassessed, "findings": [unique[k] for k in sorted(unique)]}


def attempt(scope, scan, *args):
    try:
        return scan(*args)
    except (Blocked, OSError, subprocess.SubprocessError, KeyError, TypeError) as exc:
        text = str(exc) if isinstance(exc, Blocked) else f"{type(exc).__name__}: {exc}"
        return {"scope": scope, "failed": text.replace(str(Path.home()), "~")}


def semgrep_scan_only(tools):
    """Whether this repository's way of starting tools refuses every Semgrep command but a scan."""
    for command in ("mcp", "ci", "login", "lsp"):
        try:
            tools("semgrep", "semgrep", command, cwd=tools.tmp)
        except enforce.NotAllowed:
            continue
        except (Blocked, OSError):
            pass
        return f"'semgrep {command}' was not refused"
    return CONFIRMED


def no_network(tools):
    """Whether a program started like every tool sees the loopback interface only."""
    code, out, _ = tools("probe", "cat", "/proc/self/net/dev", cwd=tools.tmp)
    seen = sorted(line.split(":")[0].strip() for line in out.splitlines() if ":" in line)
    return CONFIRMED if (code, seen) == (0, ["lo"]) else f"a tool sees the interfaces {seen}"


CONFIRMED = "confirmed"
CONFIRM = {"semgrep-scan-only": semgrep_scan_only, "no-network": no_network}


def perform(project, cache):
    """(verdict, problems, counts, report)."""
    with tempfile.TemporaryDirectory(prefix="uag-supply-") as tmp:
        tools = enforce.Tools(cache, tmp)
        tools.need("ENF-20")
        source = tools.tmp / "project"
        names = enforce.snapshot(project, source, False)
        section, problems = judge.load(source)
        if section is None or problems:
            raise ValueError("; ".join(d for _, d in problems) or f"the {judge.PROFILE} has no supply_chain section")
        state, detail, facts = trivy_database.check(tools.cache / "ENF-20", section.get("database_max_age_hours", trivy_database.MAX_AGE_HOURS))
        report = {"schema": judge.SCHEMA, "tool": "trivy", "version": upstreams.load_lock(group="supply")["upstreams"]["ENF-20"]["version"],
                  "network": "none", "database": {"state": state, "detail": detail, **facts}, "scans": [],
                  "controls": {c: CONFIRM[c](tools) for c in sorted({c for e in section.get("exceptions", []) for c in judge.controls(e)})}}
        if state == trivy_database.OK:
            report["scans"] = [attempt("project", scan_project, tools, source, names),
                               *(attempt(image, scan_image, tools, image, n, project) for n, image in enumerate(section.get("images", [])))]
        report = json.loads(json.dumps(report).replace(str(tools.tmp), "[tmp]"))
        return *judge.judge(report, section), report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("action", choices=("run",))
    parser.add_argument("--project", default=".", type=Path)
    parser.add_argument("--cache", default=os.environ.get("UAG_CACHE"), type=Path)
    parser.add_argument("--report", required=True, help="where to write the result, relative to the project")
    args = parser.parse_args(argv)
    if not args.cache:
        parser.error("give --cache DIR (or set UAG_CACHE)")
    return report_run("supply-chain", args.project, args.report, judge.load(args.project), lambda: perform(args.project, args.cache))


def report_run(name, project, path, loaded, run):
    """Run a check, write its report and print its verdict. The earlier report never outlives the run."""
    try:
        with safe_files.Report(project, path) as report:
            return publish_run(name, report, loaded, run)
    except OSError as exc:
        return safe_files.refused(exc)


def publish_run(name, destination, loaded, run):
    section, problems = loaded
    if problems:
        return show(name, results.FAIL, problems, {})
    if section is None:
        verdict, problems, counts = results.NOT_APPLICABLE, [("E_NOT_APPLICABLE", "the profile has no section for this check")], {}
        report = {"schema": "uag-not-applicable/1", "not_applicable": problems[0][1]}
    else:
        try:
            verdict, problems, counts, report = run()
        except ValueError as exc:
            return show(name, results.FAIL, [("E_PROFILE", str(exc))], {})
        except (Blocked, upstreams.Unusable, OSError, subprocess.SubprocessError) as exc:
            reason = str(exc).replace(str(Path.home()), "~")
            verdict, problems, counts = results.BLOCKED, [("E_TOOL_UNAVAILABLE", reason)], {}
            report = {"schema": "uag-blocked/1", "blocked": reason}
    destination.publish(json.dumps(report, indent=1, ensure_ascii=False) + "\n")
    return show(name, verdict, problems, counts)


def show(name, verdict, problems, counts):
    print(f"{verdict} {name}: {', '.join(f'{k}={v}' for k, v in counts.items())}".rstrip(": "))
    for code, detail in problems:
        print(f"  {code}: {detail}")
    return results.EXIT_CODES[verdict]


if __name__ == "__main__":
    sys.exit(main())
