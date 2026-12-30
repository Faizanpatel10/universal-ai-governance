#!/usr/bin/env python3
"""Run steps of uag-checks.yml as GitHub's runner would, with the real gh and jq against a stand-in API.

FIXTURE for the tests and scripts/verify_phase3b.py. The commands are read from the workflow file, so what
is tried is what GitHub would run. The API is a server on 127.0.0.1; no account and no network are used.
A rehearsal is no evidence that GitHub ran anything.
"""
import http.server
import json
import os
import re
import subprocess
import textwrap
import threading
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

WORKFLOW = ".github/workflows/uag-checks.yml"
HOST = "github.localhost"  # gh uses plain HTTP for this host only
SHELLS = {None: ["bash", "-e"], "bash": ["bash", "--noprofile", "--norc", "-eo", "pipefail"]}  # as GitHub documents them


def step(root, name):
    """{"shell", "script", "condition"} of one step. Raises ValueError unless there is exactly one."""
    text = (Path(root) / WORKFLOW).read_text(encoding="utf-8")
    found = [s for s in re.split(r"^      - ", text, flags=re.M)[1:] if s.startswith(f"name: {name}\n")]
    if len(found) != 1:
        raise ValueError(f"{WORKFLOW} has {len(found)} steps named {name!r}")
    block = re.split(r"^ {0,6}\S", found[0].partition("\n")[2], flags=re.M)[0]
    fields = dict(re.findall(r"^        (shell|if|run): *([^\n#]*[^\n# ])", block, flags=re.M))
    line = re.search(r"^        run: (.*)\n", block, flags=re.M)
    script = textwrap.dedent(block[line.end():]) if line[1] == "|" else line[1]
    return {"shell": fields.get("shell"), "script": script, "condition": fields.get("if")}


class Api:
    """GitHub's list of reviews, in pages with a Link header. ANSWERS replaces pages: {number: (status, body)}."""

    def __init__(self, reviews=(), answers=None, size=100):
        self.reviews, self.answers, self.size, self.requests = list(reviews), answers or {}, size, []

    def __enter__(self):
        api = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                url = urlsplit(self.path)
                page = int(parse_qs(url.query).get("page", ["1"])[0])
                api.requests.append((url.netloc, url.path, page, self.headers.get("Authorization")))
                part = api.reviews[(page - 1) * api.size:page * api.size]
                status, body = api.answers.get(page, (200, json.dumps(part)))
                body = body.encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                if len(api.reviews) > page * api.size or page + 1 in api.answers:
                    self.send_header("Link", f'<http://{url.netloc}{url.path}?page={page + 1}>; rel="next"')
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, args=(0.02,), daemon=True).start()
        return self

    def __exit__(self, *exc):
        self.server.shutdown()
        self.server.server_close()


def run_step(root, name, workspace, **env):
    """subprocess result of the step's own script in WORKSPACE, with the shell GitHub would use."""
    this = step(root, name)
    home = Path(workspace) / "home"
    home.mkdir(exist_ok=True)
    clean = {"PATH": "/usr/local/bin:/usr/bin:/bin", "HOME": str(home), "GH_CONFIG_DIR": str(home), "LANG": "C.UTF-8", "DO_NOT_TRACK": "1",
             "GH_TELEMETRY": "false", "GH_NO_UPDATE_NOTIFIER": "1", "PYTHONDONTWRITEBYTECODE": "1"}
    script = Path(workspace) / "step.sh"
    script.write_text(this["script"], encoding="utf-8")
    return subprocess.run([*SHELLS[this["shell"]], str(script)], cwd=workspace, env={**clean, **env}, stdin=subprocess.DEVNULL,
                          capture_output=True, text=True, timeout=120)


def gate(root, workspace, api, *, commit, base, candidate, results, number="7", run="local", jobs='{"*": "success"}', **env):
    """The two deciding steps of the gate job, one after the other. A failed step ends the job, as at GitHub.

    Returns (name of the last step that ran, its result)."""
    workspace = Path(workspace)
    workspace.mkdir(parents=True, exist_ok=True)
    for name, target in (("framework", root), ("base", base), ("candidate", candidate), ("results", results)):
        os.symlink(Path(target).resolve(), workspace / name)
    common = {"GH_HOST": HOST, "GH_TOKEN": "fixture", "http_proxy": api.url, "GITHUB_REPOSITORY": "fixture/project",
              "PULL_REQUEST": number, "CANDIDATE": commit, "RUN": run, "JOBS": jobs, **env}
    for name in ("Fetch the reviews", "Decide"):
        done = run_step(root, name, workspace, **common)
        if done.returncode != 0:
            break
    return name, done
