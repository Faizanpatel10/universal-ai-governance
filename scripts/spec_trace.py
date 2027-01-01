#!/usr/bin/env python3
"""Requirement traceability: every requirement traces to a task, a test and accepted evidence.

    spec_trace.py check --project DIR [--json] [--cache DIR]

The project's uag-profile.json selects one specification workflow. Its requirements and tasks
are read from that workflow's own files:

  spec-kit   requirements  **FR-001** in specs/<feature>/spec.md (feature from .specify/feature.json,
                           or the only specs/<feature>/ when that file is absent)
             tasks         "- [x] T001 ..." lines in specs/<feature>/tasks.md that name the requirement
  gsd-core   requirements  **ABC-01** in .planning/REQUIREMENTS.md
             tasks         .planning/phases/*/*-PLAN.md whose frontmatter 'requirements' names it,
                           done when the plan has a SUMMARY.md that is not blocked
  openspec   requirements  "### Requirement: <name>" in the spec deltas of every change
             tasks         "- [x] 1.1 ..." lines in that change's tasks.md that name the requirement

Each requirement then needs: a matching entry in requirements.json with required tests; each
required test defined in the project and naming the requirement; and a claim in claims/ for it
that scripts/check_completion.py accepts, which it does only after running the evidence again; the
pinned tools for that are in --cache (or UAG_CACHE). A problem is reported with one of these codes:

  E_PROFILE            no valid profile, or no specification workflow selected
  E_NO_REQUIREMENTS    the workflow's files name no requirement
  E_UNTRACED           a requirement with no entry in requirements.json
  E_UNKNOWN            an entry in requirements.json that the specification does not contain
  E_NO_TASK            no task names the requirement
  E_TASK_OPEN          a task for it is not done
  E_NO_TEST            no required test, or a required test that is not defined
  E_TEST_UNLINKED      a required test whose code does not name the requirement
  E_NO_EVIDENCE        no claim for it, or check_completion.py rejects the claim
  E_BLOCKED            the evidence of its claim could not be run again

Exit codes: 0 TRACED, 1 UNTRACED, 2 BLOCKED (nothing but E_BLOCKED was found) or unusable arguments.

Limits: this checks that the links exist and that the evidence passes the completion gate. It
does not judge whether a task or a test really covers its requirement. "Names the requirement"
means the identifier appears in the task line or the test's code. Only unittest tests are found.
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
import sys
from pathlib import Path

import check_completion
import workflow_profile


def read(path):
    return Path(path).read_text(encoding="utf-8") if Path(path).is_file() else ""


def checklist(text, pattern):
    """[(done, line)] for checkbox lines whose id matches pattern."""
    return [(mark.lower() == "x", line) for mark, line in re.findall(rf"^\s*- \[([ xX])\] ({pattern}.*)$", text, re.M)]


def names(text, requirement):
    """Whether text names the requirement as a whole word or phrase."""
    return re.search(rf"(?<![\w-]){re.escape(requirement)}(?![\w-])", text) is not None


def spec_kit(project):
    """Spec Kit keeps the active feature in .specify/feature.json, which its own .gitignore
    excludes; without that file a project with exactly one specs/<feature>/spec.md uses it."""
    if (project / ".specify/feature.json").is_file():
        try:
            feature = (project / json.loads(read(project / ".specify/feature.json"))["feature_directory"]).resolve()
        except (ValueError, KeyError, TypeError):
            return [], []
        if not feature.is_relative_to(project.resolve()):
            return [], []
    else:
        specs = sorted(project.glob("specs/*/spec.md"))
        if len(specs) != 1:
            return [], []
        feature = specs[0].parent
    requirements = list(dict.fromkeys(re.findall(r"\*\*(FR-\d{3})\*\*", read(feature / "spec.md"))))
    return requirements, checklist(read(feature / "tasks.md"), r"T\d{3}\b")


def frontmatter(text):
    match = re.match(r"^---\n(.*?)\n---\n", text, re.S)
    return match[1] if match else ""


def gsd_core(project):
    planning = project / ".planning"
    requirements = list(dict.fromkeys(re.findall(r"^\s*- \[[ xX]\] \*\*([A-Z][A-Z0-9]*-\d+)\*\*",
                                                 read(planning / "REQUIREMENTS.md"), re.M)))
    tasks = []
    for plan in sorted(planning.glob("phases/*/*-PLAN.md")):
        listed = re.search(r"^requirements:\s*\[([^\]]*)\]", frontmatter(read(plan)), re.M)
        summary = plan.with_name(plan.name.replace("-PLAN.md", "-SUMMARY.md"))
        done = summary.is_file() and not re.search(r"^status:\s*blocked", frontmatter(read(summary)), re.M)
        tasks.append((done, f"{plan.relative_to(project).as_posix()} {listed[1] if listed else ''}"))
    return requirements, tasks


def openspec(project):
    requirements, tasks = [], []
    for change in sorted(p.parent for p in (project / "openspec/changes").glob("**/tasks.md")):
        for spec in sorted(change.glob("specs/**/spec.md")):
            requirements += re.findall(r"^### Requirement: (.+?)\s*$", read(spec), re.M)
        tasks += checklist(read(change / "tasks.md"), r"\d+(?:\.\d+)*\s")
    return list(dict.fromkeys(requirements)), tasks


ADAPTERS = {"spec-kit": spec_kit, "gsd-core": gsd_core, "openspec": openspec}


def test_code(project, test_id):
    """The source of one unittest method, from an id like 'module.Class.method', or None."""
    *module, cls, method = test_id.split(".")
    source = read(project.joinpath(*module).with_suffix(".py")) if module else ""
    if not re.search(rf"^class {re.escape(cls)}\b", source, re.M):
        return None
    match = re.search(rf"^(    def {re.escape(method)}\(.*?)(?=^    def |^class |\Z)", source, re.M | re.S)
    return match[1] if match else None


def claims(project):
    """{requirement: [claim path]} for every readable claim in claims/."""
    found = {}
    for path in sorted((project / "claims").glob("*.json")):
        try:
            found.setdefault(json.loads(path.read_text(encoding="utf-8")).get("requirement"), []).append(path)
        except (OSError, ValueError, AttributeError):
            continue
    return found


def trace(project, cache=None):
    """(workflow, {requirement: {...}}, problems)."""
    project = Path(project).resolve()
    workflow, problems = workflow_profile.check(project)
    if problems or workflow is None:
        return workflow, {}, problems + ([("E_PROFILE", "no specification workflow is selected")] if not problems else [])
    requirements, tasks = ADAPTERS[workflow](project)
    if not requirements:
        return workflow, {}, [("E_NO_REQUIREMENTS", f"the {workflow} files name no requirement")]
    try:
        approved = json.loads(read(project / check_completion.REQUIREMENTS))["requirements"]
        assert isinstance(approved, dict)
    except (ValueError, KeyError, TypeError, AssertionError):
        approved = {}
    problems += [("E_UNKNOWN", f"{name}: in requirements.json but not in the specification")
                 for name in approved if name not in requirements]
    found, table = claims(project), {}
    for requirement in requirements:
        own = [(done, line) for done, line in tasks if names(line, requirement)]
        row = table[requirement] = {"tasks": len(own), "tests": [], "claim": None}
        if not own:
            problems.append(("E_NO_TASK", f"{requirement}: no task names it"))
        problems += [("E_TASK_OPEN", f"{requirement}: task not done: {line.strip()[:80]}") for done, line in own if not done]
        spec = approved.get(requirement)
        if not isinstance(spec, dict):
            problems.append(("E_UNTRACED", f"{requirement}: no entry in requirements.json, so no test or evidence"))
            continue
        row["tests"] = list(spec.get("required_tests") or [])
        if not row["tests"]:
            problems.append(("E_NO_TEST", f"{requirement}: requirements.json lists no required test"))
        for test in row["tests"]:
            code = test_code(project, test)
            if code is None:
                problems.append(("E_NO_TEST", f"{requirement}: {test} is not defined"))
            elif not names(code, requirement):
                problems.append(("E_TEST_UNLINKED", f"{requirement}: {test} does not name the requirement"))
        verdicts = []
        for path in found.get(requirement, []):
            verdict, rejected, _ = check_completion.check(project, path, cache)
            verdicts.append(verdict)
            if verdict == "ACCEPTED":
                row["claim"] = path.relative_to(project).as_posix()
                break
            problems += [("E_BLOCKED" if verdict == "BLOCKED" else "E_NO_EVIDENCE", f"{requirement}: {path.name} {verdict.lower()}: {code} {detail}")
                         for code, detail in rejected]
        if not verdicts:
            problems.append(("E_NO_EVIDENCE", f"{requirement}: no claim in claims/"))
    return workflow, table, problems


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("action", choices=("check",))
    parser.add_argument("--project", required=True, type=Path)
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--cache", default=os.environ.get("UAG_CACHE"), type=Path, help="the pinned tools, to run evidence again")
    args = parser.parse_args(argv)
    if not args.project.is_dir():
        print(f"UNUSABLE: {args.project} is not a directory", file=sys.stderr)
        return 2
    try:
        workflow, table, problems = trace(args.project, args.cache)
    except ValueError as exc:
        print(f"UNUSABLE: {exc}", file=sys.stderr)
        return 2
    verdict = "TRACED" if not problems else "BLOCKED" if all(code == "E_BLOCKED" for code, _ in problems) else "UNTRACED"
    if args.json:
        print(json.dumps({"verdict": verdict, "workflow": workflow, "requirements": table,
                          "problems": [{"code": c, "detail": d} for c, d in problems]}, indent=2))
    else:
        print(f"{verdict}: {len(table)} requirement(s), workflow {workflow}")
        for requirement, row in table.items():
            print(f"  {requirement}: {row['tasks']} task(s), {len(row['tests'])} test(s), claim {row['claim']}")
        for code, detail in problems:
            print(f"  {code}: {detail}")
    return {"TRACED": 0, "UNTRACED": 1, "BLOCKED": 2}[verdict]


if __name__ == "__main__":
    sys.exit(main())
