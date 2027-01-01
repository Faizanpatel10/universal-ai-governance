#!/usr/bin/env python3
"""Start an application, wait until it answers, run one tool against it, then stop both.

    serve_and_run.py STATUS.json READY_URL SECONDS APP_JSON TOOL_JSON

APP_JSON and TOOL_JSON are the two commands as JSON lists. live_validation.py runs this inside the
network namespace of a run, because the application and the tool must share one loopback interface.
STATUS.json says what happened: whether the application answered within SECONDS, whether it was
still running when the tool ended, and the tool's exit code. The application's output goes to stdout
after the tool's.

Exit codes: the tool's own; 125 when the application never answered, so the tool was not run.
"""
if __name__ == "__main__":  # before any other import, so that no file of a project is loaded: see secure_start.py
    import os
    import sys
    sys.dont_write_bytecode = True  # a cache file would make a checkout unclean
    sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
    import secure_start
    secure_start.isolate()

import json
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

NOT_READY = 125


def answers(url):
    """Any HTTP answer counts, also an error: the application is listening and speaks HTTP."""
    try:
        urllib.request.build_opener(urllib.request.ProxyHandler({})).open(url, timeout=2).close()
    except urllib.error.HTTPError:
        return True
    except OSError:
        return False
    return True


def main(status_path, url, seconds, app, tool):
    status = {"app": "did not answer", "app_exit_code": None, "app_running_after": False, "tool_exit_code": None}
    with tempfile.TemporaryFile("w+", errors="replace") as output:
        if answers(url):
            status["app"] = "another process already answers at its address"
        else:
            try:
                process = subprocess.Popen(json.loads(app), stdin=subprocess.DEVNULL, stdout=output, stderr=output)
            except OSError as exc:
                status["app"] = f"could not be started ({type(exc).__name__})"
            else:
                run(status, process, url, time.monotonic() + float(seconds), json.loads(tool))
        output.seek(0)
        text = output.read()
    with open(status_path, "w", encoding="utf-8") as handle:
        json.dump(status, handle)
    if text.strip():
        print(f"--- output of the application\n{text[-4000:].rstrip()}", flush=True)
    return NOT_READY if status["app"] != "ready" else status["tool_exit_code"]


def run(status, process, url, deadline, tool):
    try:
        while process.poll() is None and time.monotonic() < deadline:
            if answers(url):
                status["app"] = "ready"
                status["tool_exit_code"] = subprocess.run(tool, stdin=subprocess.DEVNULL).returncode
                break
            time.sleep(0.1)
        status["app_running_after"] = process.poll() is None
        status["app_exit_code"] = process.poll()
    finally:
        process.terminate()
        try:
            process.wait(5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
