#!/usr/bin/env python3
"""Run Universal AI Governance on this project.

    python3 governance/uag.py check       is the setup complete, current and valid?
    python3 governance/uag.py verify      run every check that uag-profile.json selects
    python3 governance/uag.py run NAME    one tool, for example: run check_completion check claims/R-1.json
    python3 governance/uag.py --help      everything else

This file was put here by the framework's scripts/uag.py and is replaced by "upgrade": do not edit it.
The framework itself is not part of the project. It is a Git checkout of its own, found through the
environment variable UAG_HOME or else the setting uag.home of this clone, which "install" makes.

Exit code: that of the command, or 2 if the framework is not there.
"""
import os
import subprocess
import sys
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
        print("BLOCKED: the Universal AI Governance framework was not found, so nothing was checked.\n"
              "  1. Clone it once, outside this project. The commit this project uses is in\n"
              "     governance/instructions/generated.lock.json under setup.framework.\n"
              "  2. Tell this clone where it is:  git config uag.home /path/to/universal-ai-governance\n"
              "     or set the environment variable UAG_HOME.", file=sys.stderr)
        return 2
    return subprocess.run([sys.executable, str(framework / "scripts" / "uag.py"), "--project", str(PROJECT)] + sys.argv[1:]).returncode


if __name__ == "__main__":
    sys.exit(main())
