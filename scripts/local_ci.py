#!/usr/bin/env python3
"""Run one workflow of a trusted project on this machine with the pinned act, and judge what its jobs did.

    local_ci.py run --project DIR --workflow FILE --report FILE [--require JOB,JOB] [--cache DIR]

FILE is a workflow relative to DIR. It must first satisfy the rules for workflows (ci.py). act copies the
project into a container of the pinned image for each job; the project itself is not mounted.

  PASS     act exited 0 and every job, and every job named with --require, reports success
  FAIL     E_WORKFLOW...: the workflow breaks a rule; E_JOB_FAILED; E_JOB_MISSING: a job was skipped, was
           never started or does not exist; E_CONTRADICTION: exit code and jobs disagree;
           E_UNSAFE_CONTAINER; E_NOT_CLEANED_UP: something of the run could not be removed
  BLOCKED  E_TOOL_UNAVAILABLE: no act, no image, no usable local Docker daemon, or act could not run it

Containers: no network, no capability, no way to gain privileges, limited memory, processors and processes,
no Docker socket, no host directory. The Docker daemon reports what was really created, and that is
judged. Containers carry a label of this run; only they, and volumes that came with them, are removed.
act itself runs without network, so it can neither pull images nor download actions.

A local run is a rehearsal. It proves nothing about GitHub: act has another machine image, no token with
real permissions, no "permissions", "concurrency" or "timeout-minutes" enforcement, no protected branches,
and the person running it controls it. That is why the completion gate accepts no report of this kind.

Exit codes: 0 PASS, 1 FAIL, 2 BLOCKED.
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
import sys
import tempfile
from pathlib import Path

import ci
import enforce
import live_validation as live
import safe_documents
import test_results as results
import upstreams
from supply_chain import report_run
from test_integrity import Blocked

SCHEMA = "uag-local-ci-report/1"
NOTE = "A local rehearsal with act. It is no evidence that GitHub ran anything."
CONTAINER = ("--cap-drop=ALL", "--security-opt=no-new-privileges", "--memory=512m", "--cpus=1", "--pids-limit=256")
enforce.LIMITS["act"] = (300, 4096 * enforce.MB, 64 * enforce.MB)


def jobs_of(log):
    """{job: {"result", "steps": [[name, result]]}} from act's JSON log."""
    found = {}
    for line in log.splitlines():
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        if not isinstance(entry, dict) or not entry.get("jobID"):
            continue
        job = found.setdefault(entry["jobID"], {"result": None, "steps": []})
        if entry.get("stepResult") and entry.get("stage") == "Main":
            job["steps"].append([str(entry.get("step"))[:100], entry["stepResult"]])
        if entry.get("jobResult"):
            job["result"] = entry["jobResult"]
    return found


def judge(report):
    """(verdict, problems, counts)"""
    problems, jobs, code = [], report["jobs"], report["exit_code"]
    if report["workflow_problems"]:
        return results.FAIL, [tuple(p) for p in report["workflow_problems"]], {}
    for name in sorted(set(report["required"]) | set(jobs)):
        result = jobs.get(name, {}).get("result")
        if result is None:
            problems.append(("E_JOB_MISSING", f"{name} did not run"))
        elif result != "success":
            failed = [f"{step} ({outcome})" for step, outcome in jobs[name]["steps"] if outcome != "success"]
            problems.append(("E_JOB_FAILED", f"{name}: {result}: {', '.join(failed) or 'no step failed'}"))
    bad = any(j["result"] != "success" for j in jobs.values())
    if code == 0 and bad or code != 0 and not bad and jobs:
        problems.append(("E_CONTRADICTION", f"act exited {code}, but {'not every' if bad else 'every'} job succeeded"))
    for container in report["containers"]:
        problems += [("E_UNSAFE_CONTAINER", text) for text in container["unsafe"]]
    problems += [("E_NOT_CLEANED_UP", name) for name in report["still_there"]]
    if not jobs or not report["containers"]:
        problems.append(("E_JOB_MISSING", "no job ran in a container"))
    counts = {"jobs": len(jobs), "steps": sum(len(j["steps"]) for j in jobs.values()), "containers": len(report["containers"]),
              "removed_by_adapter": sum(c["left_over"] for c in report["containers"])}
    return results.FAIL if problems else results.PASS, problems, counts


def perform(project, workflow, required, cache):
    with tempfile.TemporaryDirectory(prefix="uag-act-") as tmp:
        tools = enforce.Tools(cache, tmp)
        pin = upstreams.load_lock(group="supply")["upstreams"]["ENF-16"]
        endpoint, server = live.docker_ready()  # first, or an unreachable daemon would look like a missing image
        tools.need("ENF-16")
        data = safe_documents.read_bounded(Path(project) / workflow)
        report = {"schema": SCHEMA, "note": NOTE, "tool": "act", "version": pin["version"], "image": pin["images"][0], "docker_server": server,
                  "workflow": workflow, "required": required, "workflow_problems": ci.workflow_problems(tools, {Path(workflow).name: data}),
                  "exit_code": None, "jobs": {}, "containers": [], "still_there": []}
        if not report["workflow_problems"]:
            copy = tools.tmp / "project"
            shutil.copytree(project, copy, symlinks=True, ignore=shutil.ignore_patterns(".actrc"))  # it would change act's options
            ci.git(copy, "init", "--quiet") if not (copy / ".git").exists() else None
            label = f"uag.run=act-{secrets.token_hex(6)}"
            watch = live.Watch(label)
            try:
                code, out, log = tools("act", "env", f"DOCKER_HOST={endpoint}", tools.cache / "ENF-16/bin/act", "push", "--workflows", copy / workflow,
                                       "--platform", f"ubuntu-24.04={pin['images'][0]}", "--pull=false", "--container-daemon-socket", "-", "--network", "none",
                                       "--container-architecture", "linux/amd64", "--no-cache-server", "--rm", "--json",
                                       "--container-options", " ".join((*CONTAINER, f"--label={label}")), cwd=copy)
            finally:
                containers = watch.finish()  # act keeps the container of a failed setup, and always a volume for tools
            volumes = {v for names in watch.volumes.values() for v in names}
            report["still_there"] = [*live.docker("ps", "--all", "--quiet", "--filter", f"label={label}")[1].split(),
                                     *(v for v in live.docker("volume", "ls", "--quiet")[1].split() if v in volumes)]
            report.update(exit_code=code, jobs=jobs_of(out + log), containers=[{k: c[k] for k in ("started", "removed", "left_over", "unsafe")} for c in containers])
            if code != 0 and not containers:
                raise Blocked(f"act started no container: {tools.clean(re.sub(r'time=.*?msg=', '', (log or out)[-600:]))}")
        return *judge(report), report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("action", choices=("run",))
    parser.add_argument("--project", default=".", type=Path)
    parser.add_argument("--workflow", required=True)
    parser.add_argument("--require", default="", help="jobs that must have run, separated by commas")
    parser.add_argument("--cache", default=os.environ.get("UAG_CACHE"), type=Path)
    parser.add_argument("--report", required=True, help="where to write the result, relative to the project")
    args = parser.parse_args(argv)
    if not args.cache:
        parser.error("give --cache DIR (or set UAG_CACHE)")
    required = [name for name in args.require.split(",") if name]
    return report_run("local-ci", args.project, args.report, ({}, []), lambda: perform(args.project, args.workflow, required, args.cache))


if __name__ == "__main__":
    sys.exit(main())
