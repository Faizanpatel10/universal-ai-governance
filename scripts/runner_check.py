#!/usr/bin/env python3
"""Show that the pinned GitHub Actions Runner is genuine and works, without registering it anywhere.

    runner_check.py run --report FILE [--project DIR] [--cache DIR]

  identity   the files are the pinned ones; Runner.Listener states the pinned version and commit
  refusal    the listener refuses to start, because nothing has registered it
  success    Runner.Worker, the part that executes jobs, runs a job whose step exits 0
  failure    the same with a step that exits 3; the job must be reported as failed

The worker normally gets its job from the listener through two pipes, and reports to GitHub. Here this
script is on the other end of the pipes, and a STAND-IN on the loopback interface answers in GitHub's
place with empty replies. The runner is genuine; the service is not. So this shows that the pinned program
executes jobs and passes on their result on this machine. It does not show that GitHub ran anything:
only a run on GitHub can.

Everything happens on a throwaway copy without network: no account, no token, no registration, no
service. Exit codes: 0 PASS, 1 FAIL, 2 BLOCKED.
"""
if __name__ == "__main__":  # before any other import, so that no file of a project is loaded: see secure_start.py
    import os
    import sys
    sys.dont_write_bytecode = True  # a cache file would make a checkout unclean
    sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
    import secure_start
    secure_start.isolate()

import argparse
import http.server
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import uuid
from pathlib import Path

import enforce
import secure_start
import test_results as results
import upstreams
from supply_chain import report_run

SCHEMA = "uag-runner-report/1"
NOTE = "Genuine runner, stand-in service on the loopback interface. No evidence that GitHub ran anything."
SUCCEEDED, FAILED = 100, 102  # exit codes of Runner.Worker, from TaskResultUtil in the pinned source
enforce.LIMITS["runner"] = (120, None, 256 * enforce.MB)  # .NET reserves far more memory than it uses
SETTINGS = ("DOTNET_EnableWriteXorExecute=0", "DOTNET_CLI_TELEMETRY_OPTOUT=1")  # the first would make a 2 GB file, over the limit
JOBS = {"success": "echo uag-step-ran; exit 0", "failure": "echo uag-step-ran; exit 3"}


def message(url, script):
    """The job as GitHub would send it: one script step."""
    def context(entries):
        return {"t": 2, "d": [{"k": k, "v": v} for k, v in entries.items()]}
    new = lambda: str(uuid.uuid4())  # noqa: E731
    return {"messageType": "RunnerJobRequest",
            "plan": {"scopeIdentifier": new(), "planType": "free", "version": 12, "planId": new(), "planGroup": "", "artifactUri": "",
                     "artifactLocation": None, "definition": {}, "owner": {}},
            "timeline": {"id": new(), "changeId": 0, "location": None}, "jobId": new(), "jobDisplayName": "uag", "jobName": "uag", "requestId": 0,
            "lockedUntil": "0001-01-01T00:00:00",
            "resources": {"endpoints": [{"name": "SystemVssConnection", "url": url, "data": {}, "isShared": False, "isReady": True,
                                         "authorization": {"scheme": "OAuth", "parameters": {"AccessToken": "none"}}}]},
            "contextData": {"github": context({"repository": "example/none", "workspace": "", "job": "uag", "event": context({}), "server_url": "https://github.com",
                                               "api_url": "https://api.github.com", "sha": "0" * 40, "workflow": "uag", "run_id": "1", "run_number": "1"}),
                            "needs": context({}), "strategy": context({}), "matrix": None},
            "variables": {"system.github.job": {"value": "uag"}, "system.runner.lowdiskspacethreshold": {"value": "1"}}, "mask": [],
            "steps": [{"type": "action", "reference": {"type": "script"}, "id": new(), "name": "run", "contextName": "run", "condition": "success()",
                       "inputs": {"type": 2, "map": [{"Key": "script", "Value": script}]}}],
            "workspace": {}, "fileTable": [".github/workflows/uag.yml"], "environmentVariables": [], "defaults": [], "actionsEnvironment": None}


def worker(root, script):
    """Run one job with the real worker. Prints {"exit_code", "conclusion", "step_output"}. Runs inside the isolation."""
    calls = []

    class StandIn(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            calls.append((self.path, self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode(errors="replace")))
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", "2")
            self.end_headers()
            self.wfile.write(b"{}")
        do_GET = do_PUT = do_PATCH = do_POST

        def log_message(self, *args):
            pass
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), StandIn)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}/"
    (root / ".runner").write_text(json.dumps({"agentId": 1, "agentName": "uag-unregistered", "poolId": 1, "poolName": "none", "serverUrl": url,
                                              "gitHubUrl": "https://github.com/example/none", "workFolder": "_work", "useV2Flow": True}))
    to_worker, from_worker = os.pipe(), os.pipe()
    process = subprocess.Popen([root / "bin/Runner.Worker", "spawnclient", str(to_worker[0]), str(from_worker[1])], cwd=root,
                               pass_fds=(to_worker[0], from_worker[1]), stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    os.close(to_worker[0])
    os.close(from_worker[1])
    body = json.dumps(message(url, script)).encode("utf-16-le")

    def send():
        with open(to_worker[1], "wb") as pipe:
            pipe.write(struct.pack("<ii", 1, len(body)) + body)
            pipe.flush()
            process.wait()
    threading.Thread(target=send, daemon=True).start()
    process.communicate()
    done = [json.loads(text) for path, text in calls if path.endswith("/completejob")]
    print(json.dumps({"exit_code": process.returncode, "conclusion": done[0].get("conclusion") if len(done) == 1 else None,
                      "step_ran": any("uag-step-ran" in p.read_text(errors="replace") for p in (root / "_diag").rglob("*") if p.is_file())}))
    server.shutdown()


def judge(report):
    """(verdict, problems, counts)"""
    problems = []
    if (report["version"], report["commit"]) != (report["pinned_version"], report["pinned_commit"]):
        problems.append(("E_IDENTITY", f"the program says {report['version']} at {report['commit']}"))
    if report["unregistered_start"]["exit_code"] == 0 or not report["unregistered_start"]["says_not_configured"]:
        problems.append(("E_REGISTRATION", "the listener did not refuse to start unregistered"))
    if report["credentials"]:
        problems.append(("E_REGISTRATION", f"the runner has credentials: {', '.join(report['credentials'])}"))
    for name, code, conclusion in (("success", SUCCEEDED, "succeeded"), ("failure", FAILED, "failed")):
        job = report["jobs"][name]
        if (job["exit_code"], str(job["conclusion"]).lower()) != (code, conclusion) or not job["step_ran"]:
            problems.append(("E_JOB", f"{name}: the worker exited {job['exit_code']} and reported {job['conclusion']}"))
    return results.FAIL if problems else results.PASS, problems, {"jobs": len(report["jobs"])}


def perform(cache):
    with tempfile.TemporaryDirectory(prefix="uag-runner-") as tmp:
        tools = enforce.Tools(cache, tmp)
        tools.need("ENF-15")
        pin, root = upstreams.load_lock(group="supply")["upstreams"]["ENF-15"], tools.tmp / "runner"
        source = tools.cache / "ENF-15/bin"
        shutil.copytree(source / "bin", root / "bin", symlinks=True)  # it writes beside its programs
        for name in ("externals", "config.sh", "run.sh", "env.sh", "run-helper.sh.template", "safe_sleep.sh"):
            (root / name).symlink_to(source / name)

        def ask(option):
            return tools("runner", "env", *SETTINGS, root / "bin/Runner.Listener", option, cwd=root)
        started = ask("run")
        text = started[1] + started[2]
        report = {"schema": SCHEMA, "note": NOTE, "tool": "actions-runner", "pinned_version": pin["version"], "pinned_commit": pin["source_commit"],
                  "version": ask("--version")[1].strip(), "commit": ask("--commit")[1].strip(), "network": "none",
                  "unregistered_start": {"exit_code": started[0], "says_not_configured": "Not configured" in text}, "jobs": {},
                  "credentials": sorted(p.name for p in root.glob(".*credentials*"))}
        for name, script in JOBS.items():
            code, out, log = tools("runner", "env", *SETTINGS, *secure_start.python(), Path(__file__).resolve(), "_job", "--root", root, "--script", script, cwd=root)
            if code != 0:
                raise enforce.Blocked(f"the job could not be given to the worker: {tools.clean(log[-600:])}")
            report["jobs"][name] = json.loads(out)
            shutil.rmtree(root / "_diag", ignore_errors=True)
        return *judge(report), report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("action", choices=("run", "_job"), metavar="run")
    parser.add_argument("--project", default=".", type=Path)
    parser.add_argument("--cache", default=os.environ.get("UAG_CACHE"), type=Path)
    parser.add_argument("--report", help="where to write the result, relative to the project")
    parser.add_argument("--root", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("--script", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if args.action == "_job":
        worker(args.root, args.script)
        return 0
    if not (args.cache and args.report):
        parser.error("give --report FILE and --cache DIR (or set UAG_CACHE)")
    return report_run("actions-runner", args.project, args.report, ({}, []), lambda: perform(args.cache))


if __name__ == "__main__":
    sys.exit(main())
