#!/usr/bin/env python3
"""Test a running application with the tools that fit what it is, and judge what they report.

    live_validation.py browser    --project DIR --report FILE   Playwright, for a web page
    live_validation.py containers --project DIR --report FILE   Testcontainers for .NET, for a real service
    live_validation.py api        --project DIR --report FILE   Schemathesis, for an HTTP API with an OpenAPI file

The "testing" section of the project's uag-profile.json declares capabilities and selects tools:

    "capabilities": ["web-ui"],              "tools": ["playwright"],
    "browser": {"browsers": ["chromium"], "min_tests": 5, "excluded": []}

    "capabilities": ["service-integration"], "tools": ["testcontainers"], "languages": ["dotnet"],
    "containers": {"images": ["postgres@sha256:..."], "min_tests": 5, "excluded": []}

    "capabilities": ["http-api"],            "tools": ["schemathesis"],
    "api": {"schema": "openapi.json", "start": ["python3", "server.py", "{port}"], "ready": "/",
            "startup_seconds": 10, "min_cases": 100, "max_examples": 25, "excluded": []}

A project declares only the capabilities it has. An action for another capability is NOT_APPLICABLE,
which is neither a pass nor a failure. "test_integrity.py profile" checks the profile.

Every run uses a throwaway copy, a private home and the pinned tool from the cache (--cache, or
UAG_CACHE). Browser and API runs have loopback only where "unshare -rn" works. Container runs need
the Docker daemon, which publishes ports on the host, so they are not isolated from the network;
the report says which it was. No image is pulled: the profile's images must already be there.

The container run starts no Ryuk, because that container mounts the Docker socket. Instead each
test container carries the label uag.run=$UAG_RUN, which the project's tests must set. Docker's own
events and "docker inspect" say what was created, how it was configured and whether it was removed;
what the tests leave behind is removed here and fails the run.

Exit codes: 0 PASS; 1 FAIL or an invalid profile; 2 BLOCKED; 3 INCONCLUSIVE; 4 NOT_APPLICABLE.

Limits: only Linux x86-64 was tested. The only browser is Chromium's headless shell. An OpenAPI file
must be JSON. An unsafe container is reported after it was created, not prevented. Only a local Docker daemon is
accepted. The recorded curl commands need the application to be in the state it was in.
"""
if __name__ == "__main__":  # before any other import, so that no file of a project is loaded: see secure_start.py
    import os
    import sys
    sys.dont_write_bytecode = True  # a cache file would make a checkout unclean
    sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
    import secure_start
    secure_start.isolate()

import argparse
import base64
import json
import os
import re
import secrets
import shlex
import socket
import subprocess
import sys
import tempfile
import threading
import time
from collections import Counter, defaultdict
from pathlib import Path

import live_results
import safe_files
import secure_start
import test_integrity as ti
import test_results as results
import upstreams
from test_integrity import SCRIPTS, Blocked

CHECKS = {meta["check"]: {"capability": name, **meta} for name, meta in ti.CAPABILITIES.items()}
HOST_FACTS = re.compile(r"(Kernel Version|Operating System|Total Memory): [^\n]*")
PLUMBING = ("host", "user-agent", "accept", "accept-encoding", "connection", "content-length")


def free_port():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def read_json(run, path):
    return json.loads(run.scrub(path.read_text(encoding="utf-8"))) if path.is_file() else None


# Playwright

def browser(run, policy, pin, seed):
    wanted = policy.get("browsers", ["chromium"])
    unpinned = sorted(set(wanted) - {pin["browser"]["name"]})
    if unpinned:
        raise Blocked(f"no pinned build of {', '.join(unpinned)}; only {pin['browser']['name']} is available")
    modules, out, log = ti.node_env(run, "TEST-11"), run.tmp / "playwright.json", run.tmp / "pages.json"
    del run.env["NO_COLOR"]  # Node.js warns about it beside FORCE_COLOR, which Playwright sets for its workers
    run.env.update(PLAYWRIGHT_BROWSERS_PATH=str(run.cache / "TEST-11/browsers"), PLAYWRIGHT_JSON_OUTPUT_FILE=str(out),
                   PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD="1", UAG_BROWSER_LOG=str(log), FORCE_COLOR="0", PORT=str(free_port()))
    code, _ = run("node", modules / "@playwright/test/cli.js", "test", f"--reporter=json,line,{SCRIPTS / 'playwright_capture.cjs'}",
                  "--forbid-only", "--retries=0", "--workers=1")
    raw = read_json(run, out)
    if raw is None:
        raise Blocked(f"Playwright exited {code} without writing its report")
    raw["config"] = {"version": raw["config"]["version"], "filteredProjects": [
        {"name": p["name"], "use": p["use"]} for p in raw["config"]["filteredProjects"]]}
    # Playwright writes this file as a prompt for a coding agent; only what it observed is kept.
    pages = {p.parent.name: p.read_text(encoding="utf-8").partition("# Error details")[2].partition("# Test source")[0].strip()
             for p in sorted(run.work.rglob("error-context.md"))[:5]}
    return code, {"browser": f"{pin['browser']['name']} {pin['browser']['version']} (headless shell)", "tool_report": raw,
                  "pages_opened": read_json(run, log) or {},
                  "diagnostics": {name: run.scrub(text)[:4000] for name, text in pages.items()}}


# Testcontainers for .NET

def docker_endpoint():
    """The local Docker socket in use. A remote daemon is refused: its containers would run elsewhere."""
    code, text = (0, os.environ["DOCKER_HOST"]) if os.environ.get("DOCKER_HOST") else \
        docker("context", "inspect", "--format", "{{.Endpoints.docker.Host}}")
    if code != 0 or not text.startswith("unix://"):
        raise Blocked("no local Docker socket is in use; a remote daemon is not accepted")
    return text


def docker_ready():
    """(endpoint, server version) of the local daemon, or Blocked."""
    endpoint = docker_endpoint()
    code, text = docker("version", "--format", "{{.Server.Version}}")
    if code != 0:
        raise Blocked(f"the Docker daemon cannot be used: {text.splitlines()[-1][:200] if text else 'no answer'}")
    return endpoint, text


def docker(*args):
    """(exit code, output). Uses the caller's Docker environment and changes none of its configuration."""
    try:
        done = subprocess.run(["docker", *args], capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError) as exc:
        return 1, type(exc).__name__
    return done.returncode, done.stdout.strip() or done.stderr.strip()


def unsafe(config):
    """What gives a container power over the host, from "docker inspect"."""
    host = config["HostConfig"]
    found = [name for name, value in (("privileged", host.get("Privileged")), ("host network", host.get("NetworkMode") == "host"),
                                      ("host processes", host.get("PidMode") == "host"), ("host devices", host.get("Devices"))) if value]
    found += [f"added capability {name}" for name in host.get("CapAdd") or []]
    return found + [f"host directory {m['Source']}" for m in config.get("Mounts", []) if m["Type"] == "bind"]


class Watch:
    """The containers with this run's label, as the Docker daemon reports them while the tests run."""

    def __init__(self, label):
        code, text = docker("volume", "ls", "--quiet")
        if code != 0:
            raise Blocked("the volumes that exist before the run cannot be listed, so cleanup could not spare them")
        self.label, self.seen, self.volumes, self.earlier = label, {}, {}, set(text.split())
        self.events = subprocess.Popen(["docker", "events", "--since", str(int(time.time())), "--filter", f"label={label}",
                                        "--format", "{{json .}}"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        self.reader = threading.Thread(target=self.read, daemon=True)
        self.reader.start()

    def read(self):
        for line in self.events.stdout:
            event = json.loads(line)
            key, action, labels = event["Actor"]["ID"], event["Action"].split(":")[0], event["Actor"]["Attributes"]
            entry = self.seen.setdefault(key, {
                "image": labels.get("image", ""), "library": labels.get("org.testcontainers.version", ""), "started": False,
                "readiness_checks": 0, "removed": False, "left_over": False, "published_on": [], "unsafe": []})
            if action == "create":
                self.inspect(key, entry)
            entry["started"] |= action == "start"
            entry["readiness_checks"] += action == "exec_create"
            entry["removed"] |= action == "destroy"

    def inspect(self, key, entry):
        code, text = docker("inspect", key)
        if code != 0:
            entry["unsafe"] = ["it was gone before its configuration could be read"]
            return
        config = json.loads(text)[0]
        entry["unsafe"] = unsafe(config)
        entry["published_on"] = sorted({binding["HostIp"] or "every interface" for bindings in
                                        (config["HostConfig"].get("PortBindings") or {}).values() for binding in bindings or []})
        names = [m["Name"] for m in config.get("Mounts", []) if m["Type"] == "volume"]
        entry["unsafe"] += [f"volume {name}, which is not of this run" for name in names if name in self.earlier]
        self.volumes[key] = [name for name in names if name not in self.earlier]

    def finish(self):
        """Remove and report what the tests left: containers with this run's label, and volumes that came with them."""
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline and not all(e["removed"] for e in self.seen.values()):
            time.sleep(0.2)
        code, text = docker("ps", "--all", "--quiet", "--no-trunc", "--filter", f"label={self.label}")
        for key in text.split() if code == 0 else []:
            self.seen.get(key, {})["left_over"] = True
            docker("rm", "--force", "--volumes", key)
        for key, names in self.volumes.items():
            for name in names:
                if docker("volume", "inspect", name)[0] == 0:
                    self.seen[key]["left_over"] = True
                    docker("volume", "rm", name)
        self.events.terminate()
        self.events.wait()
        self.reader.join(5)
        return list(self.seen.values())


def containers(run, policy, pin, seed):
    endpoint, version = docker_ready()
    for image in policy["images"]:
        if docker("image", "inspect", image)[0] != 0:
            raise Blocked(f"the image {image} is not on this machine")
    run.prefix = []  # the published ports are on the host's loopback interface
    folder, label = ti.dotnet_env(run, "TEST-12"), secrets.token_hex(8)
    run.env.update(UAG_RUN=label, TESTCONTAINERS_RYUK_DISABLED="true", DOCKER_HOST=endpoint)
    watch = Watch(f"uag.run={label}")
    try:
        code, path = ti.dotnet_test(run, folder)
    finally:
        seen = watch.finish()
    if not path.is_file():
        raise Blocked(f"dotnet test exited {code} without writing its report")
    return code, {"docker": version, "containers": seen, "tool_report": HOST_FACTS.sub(r"\1: [removed]", run.scrub(path.read_text(encoding="utf-8-sig")))}


# Schemathesis

def payload(part):
    return base64.b64decode((part or {}).get("$base64", ""))


def reproduce(request):
    """The recorded request as a curl command. $URL is the address the application is served at."""
    path = "/" + request["uri"].split("://", 1)[-1].partition("/")[2]
    words = ["curl", "-X", request["method"]]
    for name, values in request["headers"].items():
        if name.lower() not in PLUMBING and not name.lower().startswith("x-schemathesis"):
            words += ["-H", f"{name}: {values[0]}"]
    body = payload(request.get("body"))
    try:
        words += ["--data-binary", body.decode()] if body else []
    except UnicodeDecodeError:
        return f"echo {base64.b64encode(body).decode()} | base64 -d | {shlex.join(words)} --data-binary @- \"$URL\"{shlex.quote(path)}"
    return f"{shlex.join(words)} \"$URL\"{shlex.quote(path)}"


def api_events(lines, declared):
    """What Schemathesis recorded: answers per operation, kind of request and status; checks; failures."""
    operations, checks, scenarios = defaultdict(lambda: defaultdict(Counter)), defaultdict(Counter), Counter()
    failures = {}

    def operation(case, label):
        name = f"{case['method']} {case['path']}"
        return name if name in declared else label if label in declared else \
            next((d for d in declared if d.split(" ", 1)[1] == case["path"]), name)
    for line in lines:
        done = json.loads(line).get("ScenarioFinished")
        for key, exchange in (done["recorder"].get("interactions") or {}).items() if done else ():
            case, response = done["recorder"]["cases"][key]["value"], exchange.get("response")
            if response is None:
                continue
            meta = case.get("meta") or {}
            mode = (meta.get("generation") or {}).get("mode", "positive")
            operations[operation(case, done["recorder"]["label"])][mode][str(response["status_code"])] += 1
            scenario = ((meta.get("phase") or {}).get("data") or {}).get("scenario")
            scenarios.update([scenario] if scenario else [])
            for check in done["recorder"]["checks"].get(key, []):
                checks[check["name"]][check["status"]] += 1
                if check["status"] == "failure":
                    failure = check["failure_info"]["failure"]
                    shown = {"operation": failure["operation"], "type": failure["type"], "check": check["name"],
                             "title": failure["title"], "message": failure["message"][:600], "status": response["status_code"],
                             "answer": payload(response.get("content")).decode(errors="replace")[:300],
                             "reproduce": reproduce(exchange["request"])}
                    kept = failures.setdefault((shown["type"], shown["operation"]), shown)
                    if (len(shown["reproduce"]), shown["reproduce"]) < (len(kept["reproduce"]), kept["reproduce"]):
                        failures[shown["type"], shown["operation"]] = shown  # the shortest is the easiest to read
    return {"operations": operations, "checks": checks, "scenarios": scenarios,
            "failures": [failures[key] for key in sorted(failures)]}


def only_links_excluded(raw, policy):
    """Whether the run's one error is that approved exclusions left no link for a sequence of requests.

    Schemathesis skips sequences for an API without links, but reports an error when a filter removed them."""
    return bool(raw and [e["title"] for e in raw["errors"]] == ["Missing Open API links"] and not raw["failures"]
                and any("operation" in entry for entry in policy.get("excluded", [])))


def api(run, policy, pin, seed):
    code, found = run_api(run, policy, seed, "examples,coverage,fuzzing,stateful")
    if only_links_excluded(found["tool_report"], policy):
        print("--- repeated without sequences of requests: the approved exclusions leave no linked operation")
        code, found = run_api(run, policy, seed, "examples,coverage,fuzzing")
    return code, found


def run_api(run, policy, seed, phases):
    python, port = ti.python_env(run, "TEST-13"), str(free_port())
    status, out, events = (run.tmp / name for name in ("status.json", "schemathesis.json", "schemathesis.ndjson"))
    url, declared = f"http://127.0.0.1:{port}", ti.api_operations(run.work / policy["schema"])
    tool = [str(python), "-P", "-m", "schemathesis.cli", "run", policy["schema"], "--url", url, "--checks", "all", "--mode", "all",
            "--phases", phases, "--seed", str(seed), "--max-examples", str(policy.get("max_examples", 25)),
            "--generation-database", "none", "--no-color", "--report", "json,ndjson", "--report-json-path", str(out),
            "--report-ndjson-path", str(events)]
    for entry in policy.get("excluded", []):
        tool += ["--exclude-name", entry["operation"]] if "operation" in entry else ["--exclude-checks", entry["check"]]
    code, _ = run(python, *secure_start.OPTIONS, "-B", SCRIPTS / "serve_and_run.py", status, url + policy.get("ready", "/"), policy.get("startup_seconds", 10),
                  json.dumps([word.replace("{port}", port) for word in policy["start"]]), json.dumps(tool))
    app, raw = read_json(run, status), read_json(run, out)
    if app is None:
        raise Blocked(f"the supervisor exited {code} without saying what happened")
    lines = run.scrub(events.read_text(encoding="utf-8")).splitlines() if events.is_file() else []
    return app["tool_exit_code"], {"app": app, "seed": seed, "declared_operations": declared, "tool_report": raw,
                                   **api_events(lines, declared)}


ADAPTERS = {"browser": browser, "containers": containers, "api": api}


def perform(action, project, cache, testing, seed=0):
    """(verdict, problems, counts, report text). Raises Blocked when there is nothing to judge."""
    upstream, policy = ti.TOOLS[CHECKS[action]["tool"]], testing.get(action, {})
    if action == "containers":
        docker_ready()  # first, or an unreachable daemon would look like a missing image
    found = ti.missing(cache, upstream)
    if found:
        raise Blocked(f"{upstream} is unavailable: {'; '.join(found[:3])}")
    pin = upstreams.load_all()["upstreams"][upstream]
    with tempfile.TemporaryDirectory(prefix="uag-live-") as tmp:
        run = ti.Run(project, cache, tmp)
        code, found = ADAPTERS[action](run, policy, pin, seed)
        report = {"schema": live_results.SCHEMAS[action], "tool": CHECKS[action]["tool"], "tool_version": pin["version"],
                  "network": "loopback only" if run.prefix else "not isolated", "tool_exit_code": code, **found}
    text = json.dumps(report, indent=1, ensure_ascii=False) + "\n"
    return *live_results.judge(action, json.loads(text), policy), text


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("action", choices=tuple(CHECKS))
    parser.add_argument("--project", default=".", type=Path)
    parser.add_argument("--cache", default=os.environ.get("UAG_CACHE"), type=Path)
    parser.add_argument("--report", required=True, help="where to write the result, relative to the project")
    parser.add_argument("--seed", type=int, default=0, help="Schemathesis seed (default 0)")
    args = parser.parse_args(argv)
    if not args.cache:
        parser.error("give --cache DIR (or set UAG_CACHE)")
    testing, problems = ti.check_profile(args.project)
    meta = CHECKS[args.action]
    applicable = testing is not None and meta["capability"] in testing.get("capabilities", [])
    if not problems and applicable and meta["tool"] not in testing["tools"]:
        problems = [("E_PROFILE", f"the profile selects no tool for '{args.action}'")]
    if problems:
        print("REJECTED")
        for code, detail in problems:
            print(f"  {code}: {detail}")
        return 1
    try:
        with safe_files.Report(args.project, args.report) as report:  # an earlier one does not outlive a run that dies
            return publish_run(args, report, testing, applicable)
    except OSError as exc:
        return safe_files.refused(exc)


def publish_run(args, destination, testing, applicable):
    if not applicable:
        reason = f"the project does not declare the capability '{CHECKS[args.action]['capability']}'"
        verdict, problems, counts = results.NOT_APPLICABLE, [("E_NOT_APPLICABLE", reason)], {}
        text = json.dumps({"schema": "uag-not-applicable/1", "not_applicable": reason}) + "\n"
    else:
        try:
            verdict, problems, counts, text = perform(args.action, args.project, args.cache, testing, args.seed)
        except (Blocked, upstreams.Unusable, OSError) as exc:
            verdict, problems, counts = results.BLOCKED, [("E_TOOL_UNAVAILABLE", str(exc))], {}
            text = json.dumps({"schema": "uag-blocked/1", "blocked": str(exc).replace(str(Path.home()), "~")}) + "\n"
    destination.publish(text)
    print(f"{verdict} {args.action}: {', '.join(f'{k}={v}' for k, v in counts.items())}".rstrip(": "))
    for code, detail in problems:
        print(f"  {code}: {detail}")
    return results.EXIT_CODES[verdict]


if __name__ == "__main__":
    sys.exit(main())
