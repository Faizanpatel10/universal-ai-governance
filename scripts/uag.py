#!/usr/bin/env python3
"""Use Universal AI Governance in a project.

    uag.py --project DIR detect                    what the project is and which checks fit; changes nothing
    uag.py --project DIR install [--write]         rules, agent files, uag-profile.json and a launcher
        --agents claude,codex                      only for these agents; otherwise for all six
        --checks enforcement,supply-chain,testing  switch on optional checks in the new profile
        --merge                                    append a marked block to an existing agent file
        --project-instructions FILE                start governance/instructions/project.md with this text
    uag.py --project DIR check                     is the setup complete, current and valid? runs no tool
    uag.py --project DIR fetch                     download the pinned tools the profile selects, no others, and
                                                   renew an outdated vulnerability database
    uag.py --project DIR verify [--only NAME ...]  run what the profile selects; writes nothing to the project
    uag.py --project DIR run NAME ACTION ...       one of the framework's tools on this project
    uag.py --project DIR upgrade [--write]         bring the project to this checkout's version
    uag.py --project DIR rollback [--write]        undo the last install, upgrade or uninstall in this clone
    uag.py --project DIR uninstall [--write]       take out what install put in; keep what is the project's own
    uag.py command install|remove --bin DIR        optional: a "uag" command for all projects, in DIR

In an installed project "python3 governance/uag.py COMMAND" does the same without --project. install,
upgrade, rollback and uninstall print a plan and change nothing until --write is given. What they do, and
never do, is described in installer.py. A project uses exactly the commit of the framework it was set up
with; verify, fetch and run refuse to work with another one.

fetch, verify and run keep the tools in --cache, or UAG_CACHE, or ~/.cache/universal-ai-governance/upstreams.
Only fetch uses the network, and only when you call it. "command" is the one action that writes outside a
project; nothing else needs it.

Exit codes: 0 done, valid or passed; 1 problems found or refused; 2 blocked, a tool or the framework is
missing; 3 conflicts, nothing was written; for verify, 3 inconclusive.

Limits: only Linux x86-64 was tested. verify runs the checks on this computer, where whoever can change the
project can also change the checks. It is not independent, and passing is no proof that software is correct.
"""
import argparse
import os
import shlex
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import agent_instructions as ai
import enforcement_results
import installer
import test_integrity as ti
import trivy_database
import upstreams
import workflow_profile
from installer import Refused

SCRIPTS = Path(__file__).resolve().parent
TOOLS = ("ai_evaluation", "check_completion", "enforce", "live_validation", "local_hook", "spec_trace", "supply_chain", "test_integrity", "workflow_profile")
MARK = "# Written by Universal AI Governance: scripts/uag.py command install"
VERDICTS = {0: "PASS", 1: "FAIL", 2: "BLOCKED", 3: "INCONCLUSIVE", 4: "NOT_APPLICABLE"}
WORST = ("FAIL", "BLOCKED", "INCONCLUSIVE")


def default_cache():
    base = os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache"
    return Path(os.environ.get("UAG_CACHE") or Path(base) / "universal-ai-governance/upstreams")


def names(known):
    def parse(text):
        given = [n.strip() for n in text.split(",") if n.strip()]
        if not given or set(given) - set(known):
            raise argparse.ArgumentTypeError(f"name one or more of {', '.join(known)}, separated by commas")
        return list(dict.fromkeys(given))
    return parse


# Changing a project

def carry_out(project, action, plan, write):
    lines, changes = plan
    for line in lines:
        print(line)
    if any(line.startswith("CONFLICT") for line in lines):
        print("CONFLICTS: nothing was written")
        if action == "install" and any(line.startswith(f"CONFLICT {path}: exists and") for line in lines for path in ai.MERGEABLE):
            print("With --merge a marked block is appended to an existing AGENTS.md, CLAUDE.md or GEMINI.md. --agents leaves out agents you do not use.")
        return 3
    if not changes:
        print("UP TO DATE: there is nothing to change")
        return 0
    if not write:
        print("PLAN ONLY: run it again with --write to do this")
        return 0
    installer.apply(project, action, changes)
    print("DONE. 'rollback' undoes it as long as these files stay as they are.")
    return 0


def detect(project, args):
    found = installer.detect(project)
    print("Kind of project:   " + ("; ".join(f"{kind} ({where})" for kind, where in found["kinds"].items()) or "nothing recognised"))
    print("Test tools fit:    " + (", ".join(found["languages"]) or "none; the framework has test tools for " + ", ".join(ti.LANGUAGES)))
    print("Static analysis:   " + (", ".join(found["analysed"]) or "no covered language"))
    print("Workflow in use:   " + (", ".join(found["workflows"]) or "none"))
    print("Agent files there: " + (", ".join(found["agent files"]) or "none"))
    print("Dependencies in:   " + (", ".join(found["dependencies"][:5]) + (" and more" if len(found["dependencies"]) > 5 else "") or "no lock file or container file"))
    for hint in found["hints"]:
        print(f"Also possible:     {hint}")
    print(f"\nRules and agent files fit every project. Optional checks for this one: --checks {','.join(installer.fitting(found))}")
    if "testing" in installer.fitting(found):
        print("Choose 'testing' only if the tests run with pytest, Mocha or 'dotnet test'; no other test runner is supported.")
    return 0


def install(project, args):
    code = carry_out(project, "install", installer.plan_install(project, args.agents, args.checks, args.merge, args.project_instructions), args.write)
    if code == 0 and args.write:
        print("Next: write the project's own instructions in governance/instructions/project.md, run 'upgrade --write' to\n"
              "include them, then 'python3 governance/uag.py check', and commit the new files.")
    return code


def upgrade(project, args):
    return carry_out(project, "upgrade", installer.plan_upgrade(project, args.agents), args.write)


def uninstall(project, args):
    return carry_out(project, "uninstall", installer.plan_uninstall(project), args.write)


def rollback(project, args):
    action, lines = installer.rollback(project, args.write)
    print(f"Undo the last action, '{action}':")
    for line in lines:
        print(line)
    if any(line.startswith("CONFLICT") for line in lines):
        print("CONFLICTS: nothing was written")
        return 3
    print("DONE." if args.write else "PLAN ONLY: run it again with --write to do this")
    if args.write and (lock := installer.installed(project)) and lock["setup"]["framework"] != (now := installer.framework_commit()):
        print(f"The framework is at {now[:12]}. To use the project as it is now: git -C {shlex.quote(str(installer.FRAMEWORK_ROOT))} checkout {lock['setup']['framework'][:12]}")
    return 0


# Checking a project

def check(project, args=None):
    problems = installer.problems_of(project)
    for code, detail in problems:
        print(f"  {code}: {detail}")
    print("INVALID" if problems else "VALID: the setup is complete and current, and the profile can be used")
    return 1 if problems else 0


def ready(project):
    """The profile of a project that is set up correctly, or Refused with the first reason."""
    for problem in installer.problems_of(project):
        raise Refused(*problem)
    return workflow_profile.load(project)[0]


def upstreams_for(profile):
    """The upstreams the selected checks need."""
    testing, needed = profile.get("testing", {}), set()
    needed |= {ti.RUNNERS[name] for name in testing.get("languages", [])} | {ti.TOOLS[name] for name in testing.get("tools", [])}
    needed |= set(enforcement_results.TOOLS.values()) if "enforcement" in profile else set()
    return sorted(needed | ({"ENF-20"} if "supply_chain" in profile else set()) | ({"ENF-21"} if "ai_evaluation" in profile else set()))


def fetch(project, args):
    profile = ready(project)
    needed = upstreams_for(profile)
    absent = [name for name in needed if ti.missing(args.cache, name)]
    print(f"The profile needs {', '.join(needed) or 'no tool'}; to fetch: {', '.join(absent) or 'nothing'}")
    code = subprocess.run([sys.executable, str(SCRIPTS / "upstreams.py"), "fetch", "--cache", str(args.cache), *absent]).returncode if absent else 0
    if code == 0 and "ENF-20" in needed:  # the vulnerability database is of use for a few days only
        hours = profile["supply_chain"].get("database_max_age_hours", trivy_database.MAX_AGE_HOURS)
        state, detail, _ = trivy_database.check(args.cache / "ENF-20", hours)
        print(f"Vulnerability database: {state} ({detail})")
        if state != trivy_database.OK:
            code = subprocess.run([sys.executable, str(SCRIPTS / "trivy_database.py"), "fetch", "--cache", str(args.cache)]).returncode
    return code


def tasks(project, profile, cache, reports):
    """{name: command} for every check the profile selects."""
    def script(name, action, *options):
        return [sys.executable, str(SCRIPTS / f"{name}.py"), action, "--project", str(project), *map(str, options)]

    def report(name, *options):
        return "--cache", cache, "--report", reports / f"{name}.json", *options
    found, testing = {}, profile.get("testing", {})
    if profile["specification_workflows"]:
        found["traceability"] = script("spec_trace", "check")
    for claim in sorted((project / "claims").glob("*.json")):
        found[f"claim {claim.stem}"] = script("check_completion", "check", claim)
    for language in testing.get("languages", []):
        found[f"tests {language}"] = script("test_integrity", "tests", *report(f"tests-{language}", "--language", language))
        if ti.LANGUAGES[language]["mutation"] in testing["tools"]:
            found[f"mutation {language}"] = script("test_integrity", "mutate", *report(f"mutation-{language}", "--language", language))
    if "hypothesis" in testing.get("tools", []):
        found["properties"] = script("test_integrity", "properties", *report("properties"))
    for meta in ti.CAPABILITIES.values():
        if meta["tool"] in testing.get("tools", []):
            found[meta["check"]] = script("live_validation", meta["check"], *report(meta["check"]))
    for section, name in (("enforcement", "enforce"), ("supply_chain", "supply_chain"), ("ai_evaluation", "ai_evaluation")):
        if section in profile:
            found[section.replace("_", "-")] = script(name, "run", *report(section))
    return found


def verify(project, args):
    profile = ready(project)
    print("PASS           setup: complete, current and valid")
    with tempfile.TemporaryDirectory(prefix="uag-verify-") as tmp:
        reports = args.reports.resolve() if args.reports else Path(tmp)
        selected = tasks(project, profile, args.cache.resolve(), reports)
        kinds = {name.split()[0] for name in selected}
        if unknown := set(args.only or ()) - set(selected) - kinds:
            raise Refused("E_NOT_SELECTED", f"the profile does not select {', '.join(sorted(unknown))}; it selects {', '.join(selected) or 'nothing'}")
        chosen = {n: c for n, c in selected.items() if not args.only or n in args.only or n.split()[0] in args.only}

        def one(command):
            done = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace")
            return VERDICTS.get(done.returncode, "BLOCKED"), done.stdout
        with ThreadPoolExecutor(max_workers=3) as pool:
            done = dict(zip(chosen, pool.map(one, chosen.values())))
    for name, (verdict, output) in done.items():
        print(f"{verdict:<14} {name}")
        if verdict != "PASS":
            print("\n".join(f"    {line}" for line in output.strip().splitlines()[-12:]))
    left = [n for n in selected if n not in chosen]
    if left:
        print(f"{'NOT_RUN':<14} {', '.join(left)}")
    found = [verdict for verdict, _ in done.values()]
    overall = next((v for v in WORST if v in found), "PASS")
    scope = "only the setup was checked, because the profile selects no check" if not selected else f"{found.count('PASS')} of {len(selected)} selected checks passed"
    print(f"{overall}: {scope}" + ("" if overall != "PASS" or not left else "; the others were not run"))
    return {v: k for k, v in VERDICTS.items()}[overall]


def run(project, args):
    ready(project)
    env = {**os.environ, "UAG_CACHE": str(args.cache.resolve())}
    return subprocess.run([sys.executable, str(SCRIPTS / f"{args.tool}.py"), args.action, "--project", str(project), *args.rest], env=env).returncode


# The optional command for all projects

def command(args):
    """Write or remove one small file in a directory the caller names. Nothing else is touched."""
    target = args.bin.resolve() / "uag"
    ours = target.is_file() and not target.is_symlink() and MARK in target.read_text(encoding="utf-8", errors="replace")
    if not args.bin.is_dir():
        raise Refused("E_BIN", f"{args.bin} is not a directory; create it first")
    if (target.exists() or target.is_symlink()) and not ours or args.change == "remove" and not ours:
        raise Refused("E_BIN", f"{target} was not written by this framework" if target.exists() or target.is_symlink() else f"{target} does not exist")
    if args.change == "remove":
        target.unlink()
        print(f"REMOVED {target}")
        return 0
    target.write_text(f'#!/bin/sh\n{MARK}\nexec python3 {shlex.quote(str(SCRIPTS / "uag.py"))} "$@"\n', encoding="utf-8")
    target.chmod(0o755)
    print(f"INSTALLED {target}\nWithout --project it works on the current directory. Remove it with: uag command remove --bin {shlex.quote(str(args.bin))}")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 2)[2], formatter_class=argparse.RawDescriptionHelpFormatter, usage="uag.py [--project DIR] COMMAND ...")
    parser.add_argument("--project", default=".", type=Path)
    sub = parser.add_subparsers(dest="name", required=True, metavar="COMMAND")
    commands = {f.__name__: sub.add_parser(f.__name__) for f in (detect, install, check, fetch, verify, run, upgrade, rollback, uninstall, command)}
    for name in ("install", "upgrade", "rollback", "uninstall"):
        commands[name].add_argument("--write", action="store_true", help="do it; without this only the plan is printed")
    for name in ("install", "upgrade"):
        commands[name].add_argument("--agents", type=ai.agent_list, help=f"only for these: {', '.join(ai.AGENTS)}")
    commands["install"].add_argument("--checks", type=names(installer.CHECKS), default=[], help=f"optional checks: {', '.join(installer.CHECKS)}")
    commands["install"].add_argument("--merge", action="store_true", help="append a block to an existing AGENTS.md, CLAUDE.md or GEMINI.md")
    commands["install"].add_argument("--project-instructions", type=Path)
    for name in ("fetch", "verify", "run"):
        commands[name].add_argument("--cache", type=Path, default=default_cache())
    commands["verify"].add_argument("--only", nargs="+", metavar="NAME", help="some of the selected checks; the others are listed as NOT_RUN")
    commands["verify"].add_argument("--reports", type=Path, help="keep the tools' reports in this directory")
    commands["run"].add_argument("tool", choices=TOOLS)
    commands["run"].add_argument("action")
    commands["run"].add_argument("rest", nargs=argparse.REMAINDER)
    commands["command"].add_argument("change", choices=("install", "remove"))
    commands["command"].add_argument("--bin", type=Path, required=True, help="an existing directory, for example one on your PATH")
    args = parser.parse_args(argv)
    try:
        if args.name == "command":
            return command(args)
        return globals()[args.name](installer.project_root(args.project), args)
    except Refused as exc:
        print(f"REFUSED\n  {exc.args[0]}: {exc.args[1]}")
        return 2 if exc.args[0] == "E_FRAMEWORK" else 1
    except (ai.Unusable, upstreams.Unusable, ti.Blocked, OSError) as exc:
        print(f"BLOCKED\n  {exc}")
        return 2


if __name__ == "__main__":
    sys.exit(main())
