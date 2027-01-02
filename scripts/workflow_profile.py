#!/usr/bin/env python3
"""Project profile: select at most one specification workflow, and say who owns each step.

    workflow_profile.py check [--project DIR] [--json]   is DIR/uag-profile.json valid for DIR?
    workflow_profile.py ownership [--project DIR]        who owns each step under that profile

GitHub Spec Kit, GSD Core and OpenSpec are alternatives. A project names at most one of them in
uag-profile.json:

    {"schema": "uag-profile/1", "specification_workflows": ["openspec"], "superpowers": true}

check rejects, each with its own code:

  E_PROFILE              no profile, unreadable JSON, wrong schema, wrong field types, or a field that no
                         check knows, in any section
  E_UNKNOWN_WORKFLOW     a workflow that is not one of the three
  E_CONFLICT             more than one workflow selected (or one selected twice)
  E_UNSELECTED_PRESENT   the project holds the files of a workflow the profile does not select

The selected workflow owns specification and planning. Superpowers, when enabled, provides only
the practices that do not duplicate it. Universal AI Governance keeps its own completion gate
(check_completion.py) and traceability check (spec_trace.py) whatever is selected.

Exit codes: 0 valid, 1 rejected, 2 unusable arguments.

Limits: this reads the profile and looks for each workflow's directories and agent files. It
cannot stop an agent from running a workflow's commands anyway; the instructions say not to.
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
import sys
from pathlib import Path

import safe_documents

SCHEMA = "uag-profile/1"
PROFILE = "uag-profile.json"
# What each workflow writes into a project: its own directory and its Claude Code commands or skills.
WORKFLOWS = {
    "spec-kit": {"name": "GitHub Spec Kit", "id": "GOV-02", "markers": (".specify",),
                 "agent_files": (".claude/skills/speckit-*", ".claude/commands/speckit*")},
    "gsd-core": {"name": "GSD Core", "id": "GOV-04", "markers": (".planning",),
                 "agent_files": (".claude/gsd-core", ".claude/commands/gsd*", ".claude/skills/gsd-*")},
    "openspec": {"name": "OpenSpec", "id": "GOV-06", "markers": ("openspec",),
                 "agent_files": (".claude/skills/openspec*", ".claude/commands/opsx*",
                                 ".agents/skills/openspec*")},
}
# Who owns each step. The owner decided in the Phase 1B directive that the selected workflow owns
# specification and planning; the split where Superpowers and GSD Core overlap is recorded here.
STEPS = ("specification", "planning", "task tracking", "implementation", "workflow verification",
         "session state and recovery", "test-first development", "debugging", "completion claims", "traceability")
SUPERPOWERS = {"test-first development": "Superpowers test-driven-development",
               "debugging": "Superpowers systematic-debugging"}
UAG = {"completion claims": "UAG check_completion.py (Superpowers verification-before-completion is the instruction)",
       "traceability": "UAG spec_trace.py"}
OWNERS = {
    None: {"specification": "UAG requirements.json", "planning": "Superpowers writing-plans",
           "task tracking": "Superpowers executing-plans", "implementation": "agent, following the plan",
           "workflow verification": "UAG check_completion.py", "session state and recovery": "docs/PROJECT_STATE.md"},
    "spec-kit": {"specification": "Spec Kit /speckit-constitution, /speckit-specify", "planning": "Spec Kit /speckit-plan",
                 "task tracking": "Spec Kit /speckit-tasks (tasks.md)", "implementation": "Spec Kit /speckit-implement",
                 "workflow verification": "Spec Kit /speckit-analyze and /speckit-converge",
                 "session state and recovery": "Spec Kit specs/ and .specify/feature.json"},
    "gsd-core": {"specification": "GSD Core /gsd-new-project (REQUIREMENTS.md)", "planning": "GSD Core /gsd-plan-phase",
                 "task tracking": "GSD Core PLAN.md and SUMMARY.md", "implementation": "GSD Core /gsd-execute-phase",
                 "workflow verification": "GSD Core /gsd-verify-work (VERIFICATION.md), not Superpowers",
                 "session state and recovery": "GSD Core STATE.md, /gsd-pause-work and /gsd-resume-work"},
    "openspec": {"specification": "OpenSpec proposal and spec deltas", "planning": "OpenSpec design.md",
                 "task tracking": "OpenSpec tasks.md", "implementation": "OpenSpec apply",
                 "workflow verification": "openspec validate --strict, then openspec archive",
                 "session state and recovery": "OpenSpec openspec/changes/"},
}


def load(project):
    """(profile, problems). The profile is None when it cannot be used at all."""
    path = Path(project) / PROFILE
    try:
        profile = safe_documents.parse(safe_documents.read_bounded(path.resolve()))
    except (OSError, ValueError) as exc:
        return None, [("E_PROFILE", f"{PROFILE}: missing or not JSON ({type(exc).__name__})")]
    problems = []
    if not isinstance(profile, dict) or profile.get("schema") != SCHEMA:
        return None, [("E_PROFILE", f"{PROFILE}: 'schema' must be {SCHEMA!r}")]
    selected = profile.get("specification_workflows")
    if not isinstance(selected, list) or not all(isinstance(w, str) for w in selected):
        return None, [("E_PROFILE", "'specification_workflows' must be a list of workflow names")]
    if not isinstance(profile.get("superpowers"), bool):
        problems.append(("E_PROFILE", "'superpowers' must be true or false"))
    for name in selected:
        if name not in WORKFLOWS:
            problems.append(("E_UNKNOWN_WORKFLOW", f"{name!r} is not one of {', '.join(WORKFLOWS)}"))
    if len(selected) > 1:
        problems.append(("E_CONFLICT", f"{len(selected)} specification workflows selected ({', '.join(selected)}); "
                                       "select at most one"))
    problems += [("E_PROFILE", f"{PROFILE} is refused: {text}") for text in safe_documents.profile_problems(profile)]
    return profile, problems


def present(project, workflow):
    """Paths in the project that belong to a workflow."""
    project, meta = Path(project), WORKFLOWS[workflow]
    found = [m for m in meta["markers"] if (project / m).exists()]
    found += sorted(p.relative_to(project).as_posix() for pattern in meta["agent_files"] for p in project.glob(pattern))
    return found


def check(project):
    """(selected workflow or None, problems)."""
    profile, problems = load(project)
    if profile is None:
        return None, problems
    selected = profile["specification_workflows"]
    for workflow in WORKFLOWS:
        if workflow not in selected:
            found = present(project, workflow)
            if found:
                problems.append(("E_UNSELECTED_PRESENT", f"{WORKFLOWS[workflow]['name']} files are present but not "
                                                         f"selected: {', '.join(found)}"))
    chosen = selected[0] if len(selected) == 1 and selected[0] in WORKFLOWS else None
    return chosen, problems


def ownership(workflow, superpowers=True):
    """{step: owner} for a selected workflow (or None)."""
    owners = {**OWNERS[workflow], **UAG}
    if not superpowers:
        owners["completion claims"] = "UAG check_completion.py"
        if workflow is None:
            owners["planning"] = "agent, under governance/RULES.md"
            owners["task tracking"] = "agent, following the plan and governance/RULES.md"
    for step, skill in SUPERPOWERS.items():
        owners[step] = skill if superpowers else "agent, under governance/RULES.md"
    return {step: owners[step] for step in STEPS}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("action", choices=("check", "ownership"))
    parser.add_argument("--project", default=".", type=Path)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    if not args.project.is_dir():
        print(f"UNUSABLE: {args.project} is not a directory", file=sys.stderr)
        return 2
    selected, problems = check(args.project)
    profile, _ = load(args.project)
    owners = None if problems else ownership(selected, profile["superpowers"])
    if args.json:
        print(json.dumps({"verdict": "REJECTED" if problems else "VALID", "selected": selected,
                          "problems": [{"code": c, "detail": d} for c, d in problems], "ownership": owners}, indent=2))
    elif problems:
        print("REJECTED")
        for code, detail in problems:
            print(f"  {code}: {detail}")
    elif args.action == "check":
        print(f"VALID: specification workflow {WORKFLOWS[selected]['name'] if selected else 'none'}")
    else:
        for step, owner in owners.items():
            print(f"{step:28} {owner}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
