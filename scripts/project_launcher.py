#!/usr/bin/env python3
"""Run Universal AI Governance on this project.

    python3 -I -S governance/uag.py check       is the setup complete, current and valid?
    python3 -I -S governance/uag.py verify      run every check that uag-profile.json selects
    python3 -I -S governance/uag.py run NAME    one tool, for example: run check_completion check claims/R-1.json
    python3 -I -S governance/uag.py --help      everything else

-I -S keep Python from loading files of this project, or named by PYTHONPATH, in the place of its own. Without
them this file starts itself again with them, but a sitecustomize.py on PYTHONPATH or a .pth file of an active
.venv has then already run, and could have answered instead. "python3" must be one from outside the project.
It takes PYTHONEXECUTABLE and __PYVENV_LAUNCHER__, which name another Python, out of the environment as well.

This file was put here by the framework's scripts/uag.py and is replaced by "upgrade": do not edit it.
The framework itself is not part of the project. It is a Git checkout of its own, found through the
environment variable UAG_HOME or else the setting uag.home of this clone, which "install" makes.

Exit code: that of the command, or 2 if the framework is not there. "verify --json" and "status --json" then
still print one JSON result, with the verdict BLOCKED.
"""
import sys

if __name__ == "__main__":
    if not sys.flags.isolated:
        del sys.path[:]  # its first entry is this folder, which belongs to the project
    import os  # already loaded when Python started
    followed = [v for v in ("PYTHONEXECUTABLE", "__PYVENV_LAUNCHER__") if os.environ.get(v)]  # by Python, in spite of -I
    for variable in [v for v in os.environ if v in followed or v.startswith("PYTHON") and v != "PYTHONDONTWRITEBYTECODE"]:
        del os.environ[variable]
    python = os.path.realpath("/proc/self/exe")  # the kernel knows which program runs, whatever sys.executable says
    if not os.path.isfile(python):
        if followed:
            sys.stderr.write("BLOCKED: " + " and ".join(followed) + " may name another Python, and this system does not say which one runs. Unset it.\n")
            sys.exit(2)
        python = sys.executable
    elif not followed and os.path.realpath(sys.executable or "") == python:
        python = sys.executable  # the same one, by the name it was started with
    if followed or python != sys.executable or not (sys.flags.isolated and sys.flags.no_site):
        os.execv(python, [python, "-I", "-S", os.path.abspath(__file__)] + sys.argv[1:])

import json
import os
import subprocess
from pathlib import Path

PROJECT = Path(__file__).resolve().parent.parent


def home():
    """The framework's directory, or None. Only this clone's own Git configuration is read."""
    named = os.environ.get("UAG_HOME")
    if not named:
        try:
            named = subprocess.run(["git", "-C", str(PROJECT), "config", "--local", "--get", "uag.home"],
                                   stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, universal_newlines=True).stdout.strip()
        except OSError:
            named = ""
    return Path(named) if named and (Path(named) / "scripts" / "uag.py").is_file() else None


def main():
    framework = home()
    if framework is None:
        reason = ("the Universal AI Governance framework was not found, so nothing was checked.\n"
                  "  1. Clone it once, outside this project. The commit this project uses is in\n"
                  "     governance/instructions/generated.lock.json under setup.framework.\n"
                  "  2. Tell this clone where it is:  git config uag.home /path/to/universal-ai-governance\n"
                  "     or set the environment variable UAG_HOME.")
        # The fields of a refusal by the framework's scripts/uag.py, which accepts a shortened --json as well
        if sys.argv[1:2] in (["status"], ["verify"]) and any(len(a) > 2 and "--json".startswith(a) for a in sys.argv[2:]):
            print(json.dumps({"schema": "uag-" + sys.argv[1] + "/1", "scope": "NOT_RUN", "setup": "NOT_CONFIRMED", "verdict": "BLOCKED",
                              "exit_code": 2, "error": "E_FRAMEWORK: " + reason}, indent=2))
            return 2
        print("BLOCKED: " + reason, file=sys.stderr)
        return 2
    return subprocess.run([sys.executable, "-I", "-S", str(framework / "scripts" / "uag.py"), "--project", str(PROJECT)] + sys.argv[1:]).returncode


if __name__ == "__main__":
    sys.exit(main())
