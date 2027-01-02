#!/usr/bin/env python3
"""Use Universal AI Governance in a project.

    uag.py --project DIR detect                    what the project is and which checks fit; changes nothing
    uag.py --project DIR install [--write]         rules, agent files, uag-profile.json and a launcher
        --agents claude,codex                      only for these agents; otherwise for all six
        --checks enforcement,supply-chain,testing  switch on optional checks in the new profile
        --merge                                    append a marked block to an existing agent file
        --project-instructions FILE                start governance/instructions/project.md with this text
    uag.py --project DIR check                     is the setup complete, current and valid? runs no tool
    uag.py --project DIR status [--json]          report selection and local cache presence for all 21 upstreams
    uag.py --project DIR fetch                     download the pinned tools the profile selects, no others, and
                                                   renew an outdated vulnerability database
    uag.py --project DIR verify [--only NAME ...] [--verbose] [--json]
                                                   run what the profile selects, and compare the required
                                                   tests with what was executed; writes nothing to the project
    uag.py --project DIR run NAME ACTION ...       one of the framework's tools on this project
    uag.py --project DIR upgrade [--write]         bring the project to this checkout's version
    uag.py --project DIR rollback [--write]        undo the last install, upgrade or uninstall in this clone
    uag.py --project DIR uninstall [--write]       take out what install put in; keep what is the project's own
    uag.py command install|remove --bin DIR        optional: a "uag" command for all projects, in DIR

In an installed project "python3 -I -S governance/uag.py COMMAND" does the same without --project. install,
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
import shlex
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import agent_instructions as ai
import check_completion
import enforcement_results
import installer
import safe_files
import secure_start
import test_integrity as ti
import test_results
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
    print("Test languages detected: " + (", ".join(found["languages"]) or "none; the framework has test tools for " + ", ".join(ti.LANGUAGES)))
    print("Static analysis:   " + (", ".join(found["analysed"]) or "no covered language"))
    print("Workflow in use:   " + (", ".join(found["workflows"]) or "none"))
    print("Agent files there: " + (", ".join(found["agent files"]) or "none"))
    print("Dependencies in:   " + (", ".join(found["dependencies"][:5]) + (" and more" if len(found["dependencies"]) > 5 else "") or "no lock file or container file"))
    for root, markers in found["components"].items():
        print(f"Component candidate {root}: " + ", ".join(f"{m['kind']} ({m['marker']})" for m in markers))
    if len(found["components"]) > 1 or len(found["languages"]) > 1:
        print("Mixed layout: multiple component roots or test languages detected. "
              "Detection does not establish runner compatibility or monorepo support. "
              "Review each component's test setup separately; do not assume root-level verification covers them all.")
    for hint in found["hints"]:
        print(f"Also possible:     {hint}")
    print(f"\nRules and agent files fit every project. Optional checks for this one: --checks {','.join(installer.fitting(found))}")
    if "testing" in installer.fitting(found):
        print("Choose 'testing' only if the tests run with pytest, Mocha or 'dotnet test'; no other test runner is supported.")
        print("These are candidate checks, not confirmed runners. Check the configuration and actual results before relying on them.")
    return 0


def install(project, args):
    code = carry_out(project, "install", installer.plan_install(project, args.agents, args.checks, args.merge, args.project_instructions), args.write)
    if code == 0 and args.write:
        print("Next: write the project's own instructions in governance/instructions/project.md, run 'upgrade --write' to\n"
              "include them, then 'python3 -I -S governance/uag.py check', and commit the new files.")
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


def status(project, args):
    """Describe the installed profile and pinned inventory without running or fetching any upstream."""
    problems = installer.problems_of(project)
    setup = ("VALID" if not problems else "NOT_INSTALLED" if problems[0][0] == "E_NOT_INSTALLED" else "INVALID")
    profile = workflow_profile.load(project)[0] if setup == "VALID" else None
    needed = set(upstreams_for(profile)) if profile is not None else set()
    workflows = {meta["id"]: name for name, meta in workflow_profile.WORKFLOWS.items()}
    manual = {
        "GOV-03": "Optional hosted documentation lookup; requires separate opt-in.",
        "ENF-14": "Optional commit hook; separate opt-in and installation.",
        "ENF-15": "GitHub-hosted or separately configured runner; not installed by UAG.",
        "ENF-16": "Optional local CI simulation; separate activation.",
    }
    tools = []
    for ident, entry in sorted(upstreams.load_all()["upstreams"].items()):
        if ident in manual:
            selection, reason = "MANUAL_OPTIONAL", manual[ident]
        elif ident == "GOV-05":
            selection = "INSTRUCTIONS_ONLY" if profile is not None else "NOT_CONFIGURED"
            reason = "Agent instruction convention; not a runtime check."
        elif profile is None:
            selection, reason = "UNKNOWN", "No valid installed profile; selection has not been established."
        elif ident == "GOV-01":
            selection = "MANUAL_SELECTED" if profile["superpowers"] else "NOT_SELECTED"
            reason = "Optional agent plugin; UAG does not install or test agent compliance."
        elif ident in workflows:
            selection = "MANUAL_SELECTED" if workflows[ident] in profile["specification_workflows"] else "NOT_SELECTED"
            reason = "Alternative specification workflow; follow its separate setup instructions."
        else:
            selection = "SELECTED" if ident in needed else "NOT_SELECTED"
            reason = "Needed by the configured checks." if ident in needed else "Not needed by the configured checks."
        path = args.cache / ident
        # Presence alone is not pin integrity, installed plugin state or a runnable binary.
        cache = ("LINK_UNINSPECTED" if path.is_symlink() else
                 "PRESENT_UNVERIFIED" if path.is_dir() else
                 "UNEXPECTED_ENTRY" if path.exists() else "MISSING")
        tools.append({"id": ident, "name": entry["name"], "kind": entry["kind"],
                      "pin": {key: entry[key] for key in ("version", "ref", "commit") if key in entry},
                      "selection": selection, "reason": reason, "cache": cache,
                      "runtime": "NOT_RUN"})
    data = {"schema": "uag-status/1", "setup": setup,
            "problems": [{"code": code, "detail": detail} for code, detail in problems],
            "tools": tools, "runtime_availability": "NOT_CHECKED",
            "note": "Inventory and cache presence only; no upstream was executed, verified or fetched."}
    if args.json:
        print(json.dumps(data, indent=2))
    else:
        print(f"Setup: {setup}")
        for code, detail in problems:
            print(f"  {code}: {detail}")
        for tool in tools:
            pin = ", ".join(tool["pin"].values())
            print(f"{tool['id']:<8} {tool['name']} ({pin}): {tool['selection']} | {tool['cache']} | {tool['runtime']}")
            print(f"  {tool['reason']}")
        print(data["note"])
        print("Runtime availability: NOT_CHECKED. Use fetch and verify separately for selected checks.")
    return 0


def fetch(project, args):
    profile = ready(project)
    needed = upstreams_for(profile)
    absent = [name for name in needed if ti.missing(args.cache, name)]
    print(f"The profile needs {', '.join(needed) or 'no tool'}; to fetch: {', '.join(absent) or 'nothing'}")
    code = subprocess.run([*secure_start.python(), str(SCRIPTS / "upstreams.py"), "fetch", "--cache", str(args.cache), *absent]).returncode if absent else 0
    if code == 0 and "ENF-20" in needed:  # the vulnerability database is of use for a few days only
        hours = profile["supply_chain"].get("database_max_age_hours", trivy_database.MAX_AGE_HOURS)
        state, detail, _ = trivy_database.check(args.cache / "ENF-20", hours)
        print(f"Vulnerability database: {state} ({detail})")
        if state != trivy_database.OK:
            code = subprocess.run([*secure_start.python(), str(SCRIPTS / "trivy_database.py"), "fetch", "--cache", str(args.cache)]).returncode
    return code


def tasks(project, profile, cache, reports):
    """{name: command} for every check the profile selects."""
    def script(name, action, *options):
        return [*secure_start.python(), str(SCRIPTS / f"{name}.py"), action, "--project", str(project), *map(str, options)]

    def report(name, *options):
        return "--cache", cache, "--report", reports / f"{name}.json", *options
    found, testing = {}, profile.get("testing", {})
    if profile["specification_workflows"]:
        found["traceability"] = script("spec_trace", "check", "--cache", cache)
    for claim in sorted((project / "claims").glob("*.json")):
        found[f"claim {claim.stem}"] = script("check_completion", "check", claim, "--cache", cache)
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


def required_tests(project, profile, selected, done, reports):
    """(verdict, summary, details) of comparing requirements.json with what the checks executed, or None if there is
    nothing to compare. One check by itself cannot tell that a test is missing which another one could have run."""
    testing = profile.get("testing", {})
    formats = {**{f"tests {n}": ti.LANGUAGES[n]["tests"] for n in testing.get("languages", [])}, **{m["check"]: m["check"] for m in ti.CAPABILITIES.values()}}
    runners = [n for n in selected if n in formats or n.startswith("claim ")]
    try:
        needed = {name: spec["required_tests"] for name, spec in ti.requirements_of(project).items() if spec.get("required_tests")}
    except ValueError as exc:
        return "FAIL", str(exc), []
    if not needed or not runners:
        return None
    if set(runners) - set(done):
        return "NOT_RUN", "not compared, because not every check that runs tests was chosen", []
    outcomes, accepted = {}, set()
    for name in runners:
        if name.startswith("claim "):  # accepted only after its tests, among them all required ones, ran again and passed
            if done[name][0] == "PASS":
                accepted.add(check_completion.load_json(project / f"claims/{name.partition(' ')[2]}.json")["requirement"])
            continue
        try:
            text = (reports / f"{name.replace(' ', '-')}.json").read_text(encoding="utf-8-sig")
            outcomes.update(test_results.read_tests(formats[name], text)["outcomes"] if name.startswith("tests ") else test_results.report_outcomes(formats[name], text))
        except (OSError, ValueError, KeyError, TypeError, AttributeError):  # no usable report: its own verdict says why
            pass
    unmet = [(requirement, test, ti.result_in(outcomes, test)) for requirement, tests in needed.items() if requirement not in accepted for test in tests]
    unmet = [entry for entry in unmet if entry[2] != "ok"]
    if not unmet:
        return "PASS", "each of them was executed and passed", []
    unknown = [entry for entry in unmet if entry[2] is None and (any(v == "BLOCKED" for v, _ in done.values()) or not ti.reported_by(entry[1]) & ti.sources(testing))]
    verdict = "BLOCKED" if len(unknown) == len(unmet) else "FAIL"
    return verdict, f"{len(unmet)} were not executed and passed", [f"{r}: {t}: {result or 'not executed'}" for r, t, result in unmet[:12]]


def verify(project, args):
    profile = ready(project)
    if not args.json:
        print("PASS           setup: complete, current and valid")
    with tempfile.TemporaryDirectory(prefix="uag-verify-") as tmp:
        reports = Path(os.path.abspath(args.reports)) if args.reports else Path(tmp).resolve()
        selected = tasks(project, profile, args.cache.resolve(), reports)
        for command in selected.values():
            if "--report" in command and (why := safe_files.report_problem(project, command[command.index("--report") + 1])):
                raise Refused("E_REPORT", f"nothing was run: {why}")
        kinds = {name.split()[0] for name in selected}
        if unknown := set(args.only or ()) - set(selected) - kinds:
            raise Refused("E_NOT_SELECTED", f"the profile does not select {', '.join(sorted(unknown))}; it selects {', '.join(selected) or 'nothing'}")
        chosen = {n: c for n, c in selected.items() if not args.only or n in args.only or n.split()[0] in args.only}

        def one(command):
            done = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace", env=ti.plain_environment())
            return VERDICTS.get(done.returncode, "BLOCKED"), done.stdout
        with ThreadPoolExecutor(max_workers=3) as pool:
            done = dict(zip(chosen, pool.map(one, chosen.values())))
        required = required_tests(project, profile, selected, done, reports)
    left = [n for n in selected if n not in chosen]
    found = [verdict for verdict, _ in done.values()]
    overall = next((v for v in WORST if v in [*found, *([required[0]] if required else [])]), "PASS")
    code = {v: k for k, v in VERDICTS.items()}[overall]
    scope = "SETUP_ONLY" if not selected else "PARTIAL" if left else "ALL_SELECTED"
    # Keep the established exit-code contract; separately report the project-check coverage.
    if overall != "PASS":
        coverage = overall
    elif not selected:
        coverage = "NOT_RUN"
    elif left or ("NOT_APPLICABLE" in found and "PASS" in found):
        coverage = "PARTIAL"
    elif found and all(v == "NOT_APPLICABLE" for v in found):
        coverage = "NOT_APPLICABLE"
    else:
        coverage = "PASS"
    checks = []
    for name in selected:
        verdict, output = done.get(name, ("NOT_RUN", ""))
        entry = {"name": name, "verdict": verdict}
        if verdict not in ("PASS", "NOT_RUN"):
            lines = output.rstrip().splitlines()  # blank lines at the end would push the reason out of the last 12
            entry["diagnostics"] = output.splitlines() if args.verbose else lines[-12:]
            entry["diagnostics_truncated"] = not args.verbose and len(lines) > 12
        checks.append(entry)
    comparison = None if required is None else {"verdict": required[0], "summary": required[1], "details": required[2]}
    if args.json:
        print(json.dumps({"schema": "uag-verify/1", "setup": "PASS", "scope": scope,
                          "verdict": overall, "checks_verdict": coverage, "exit_code": code,
                          "counts": {v: sum(c["verdict"] == v for c in checks)
                                     for v in (*VERDICTS.values(), "NOT_RUN")},
                          "checks": checks, "required_tests": comparison}, indent=2))
    else:
        for entry in checks:
            if entry["verdict"] == "NOT_RUN":
                continue
            print(f"{entry['verdict']:<14} {entry['name']}")
            if "diagnostics" in entry:
                if entry["diagnostics_truncated"]:
                    print("    [showing last 12 lines; use --verbose for complete captured output]")
                for line in entry["diagnostics"]:
                    print(f"    {line}")
        if required:
            print(f"{required[0]:<14} required tests: {required[1]}")
            print("".join(f"    {line}\n" for line in required[2]), end="")
        if left:
            print(f"{'NOT_RUN':<14} {', '.join(left)}")
        print(f"Scope: {scope}; a successful result is limited to the checks that ran.")
        print(f"Project-check coverage: {coverage}")
        if not selected:
            print("No project checks executed.")
        summary = "only the setup was checked, because the profile selects no check" if not selected else f"{found.count('PASS')} of {len(selected)} selected checks passed"
        print(f"{overall}: {summary}" + ("" if overall != "PASS" or not left else "; the others were not run"))
    return code


def run(project, args):
    ready(project)
    env = {**ti.plain_environment(), "UAG_CACHE": str(args.cache.resolve())}
    return subprocess.run([*secure_start.python(), str(SCRIPTS / f"{args.tool}.py"), args.action, "--project", str(project), *args.rest], env=env).returncode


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
    text = f'#!/bin/sh\n{MARK}\nunset {" ".join(secure_start.FOLLOWED)}\nexec python3 -I -S {shlex.quote(str(SCRIPTS / "uag.py"))} "$@"\n'
    with safe_files.Folder(target.parent) as folder:
        folder.put(target.name, text.encode(), target.read_bytes() if ours else None, 0o755)
    print(f"INSTALLED {target}\nWithout --project it works on the current directory. Remove it with: uag command remove --bin {shlex.quote(str(args.bin))}")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 2)[2], formatter_class=argparse.RawDescriptionHelpFormatter, usage="uag.py [--project DIR] COMMAND ...")
    parser.add_argument("--project", default=".", type=Path)
    sub = parser.add_subparsers(dest="name", required=True, metavar="COMMAND")
    commands = {f.__name__: sub.add_parser(f.__name__) for f in (detect, install, check, status, fetch, verify, run, upgrade, rollback, uninstall, command)}
    for name in ("install", "upgrade", "rollback", "uninstall"):
        commands[name].add_argument("--write", action="store_true", help="do it; without this only the plan is printed")
    for name in ("install", "upgrade"):
        commands[name].add_argument("--agents", type=ai.agent_list, help=f"only for these: {', '.join(ai.AGENTS)}")
    commands["install"].add_argument("--checks", type=names(installer.CHECKS), default=[], help=f"optional checks: {', '.join(installer.CHECKS)}")
    commands["install"].add_argument("--merge", action="store_true", help="append a block to an existing AGENTS.md, CLAUDE.md or GEMINI.md")
    commands["install"].add_argument("--project-instructions", type=Path)
    for name in ("status", "fetch", "verify", "run"):
        commands[name].add_argument("--cache", type=Path, default=default_cache())
    for name in ("status", "verify"):
        commands[name].add_argument("--json", action="store_true", help="print one machine-readable result")
    commands["verify"].add_argument("--verbose", action="store_true", help="include complete captured diagnostics of non-passing checks")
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
        code, reason = (2 if exc.args[0] == "E_FRAMEWORK" else 1), f"{exc.args[0]}: {exc.args[1]}"
        result = "REFUSED"
    except (ai.Unusable, upstreams.Unusable, ti.Blocked, OSError) as exc:
        code, reason, result = 2, str(exc), "BLOCKED"
    if getattr(args, "json", False):
        print(json.dumps({"schema": f"uag-{args.name}/1",
                          "scope": "NOT_RUN" if result == "REFUSED" else "INCOMPLETE",
                          "setup": "NOT_CONFIRMED", "verdict": "BLOCKED" if code == 2 else "FAIL",
                          "exit_code": code, "error": reason}, indent=2))
    else:
        print(f"{result}\n  {reason}")
    return code


if __name__ == "__main__":
    sys.exit(main())
