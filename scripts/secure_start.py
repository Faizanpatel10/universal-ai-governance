"""Start the framework's programs so that no file of a checked project is loaded into them.

    python3 -I -S scripts/NAME.py ...                    the supported way to start a program of the framework
    python3 -I -S scripts/secure_start.py NAME ...       the same for one that does not isolate itself: the phase verifiers

Python takes modules from the folders in PYTHONPATH, where an empty entry means the current directory, and
"python -m" from the current directory. At its start it also runs sitecustomize.py, usercustomize.py and the .pth
files of its environment. A project's json.py or sitecustomize.py could so answer in the framework's place.
-I leaves out the PYTHON* variables, the current directory and the user's packages, -S the start-up files.

Two variables work even with -I: PYTHONEXECUTABLE and __PYVENV_LAUNCHER__ decide what Python takes for its own program
(sys.executable), and so which program would run the framework's tools, and where it looks for its own library. So the
interpreter is the one that the kernel names, and a program that finds one of them set starts itself again without it.

Each program calls isolate() before it imports anything else. If it was started without these options, it starts
itself again with them, and none of these variables is passed on to what it starts. The programs need no packages.

Limit: whatever the caller's own Python runs before the first line of a program cannot be prevented from here. Started
without -I -S, that includes a sitecustomize.py on PYTHONPATH and the .pth files of an active .venv. Even with them it
includes a whole copy of Python's library, made for the purpose, beside the program that one of the two variables names:
where others may have set variables, start with "env -u PYTHONEXECUTABLE -u __PYVENV_LAUNCHER__ python3 -I -S". The same
holds for a "python3" that is itself a file of the project. Only os and sys may be imported at the top of
this file: both are loaded when Python starts, so no file can take their place here.
"""
import os
import sys

KEPT = "PYTHONDONTWRITEBYTECODE"
OPTIONS = ("-I", "-S")
FOLLOWED = ("PYTHONEXECUTABLE", "__PYVENV_LAUNCHER__")  # by Python, in spite of -I


def unwanted(name):
    """Whether this environment variable changes what a Python loads, or which one it takes itself for."""
    return name in FOLLOWED or name.startswith("PYTHON") and name != KEPT


def running():
    """The program file of this process, which the kernel knows and no variable changes. None where there is no /proc."""
    path = os.path.realpath("/proc/self/exe")
    return path if path != "/proc/self/exe" and os.path.isfile(path) else None


def trusted():
    """This interpreter: sys.executable only where it is the program that runs, and that program otherwise."""
    actual = running()
    return actual if actual and os.path.realpath(sys.executable or "") != actual else sys.executable


def python():
    """How one program of the framework starts another."""
    return [trusted(), *OPTIONS, *(["-B"] if sys.dont_write_bytecode else [])]


def interpreter(project):
    """This interpreter, or what it links to if PROJECT holds the link, as in its .venv: the project could change it."""
    program = trusted()
    folder, project = os.path.realpath(os.path.dirname(os.path.abspath(program))), os.path.realpath(project)
    return os.path.realpath(program) if os.path.commonpath([folder, project]) == project else program


def isolate():
    """Return if this process is isolated, or start the program again so that it is."""
    followed = [n for n in FOLLOWED if os.environ.get(n)]
    for name in [n for n in os.environ if unwanted(n)]:
        del os.environ[name]
    if followed and not running():
        sys.stderr.write(f"BLOCKED: {' and '.join(followed)} may name another Python, and this system does not say which one runs. Unset it.\n")
        sys.exit(2)
    sys.dont_write_bytecode = True  # nothing of the framework leaves a cache in a checkout; -I ignores the variable that would say so
    given = [value for option, value in zip(sys.argv, sys.argv[1:]) if option == "--project"] + [a[10:] for a in sys.argv if a.startswith("--project=")]
    wanted = running() if followed else interpreter(given[0] if given else os.getcwd())
    if sys.flags.isolated and sys.flags.no_site and wanted == sys.executable and not followed:
        return
    os.execv(wanted, [wanted, *python()[1:], os.path.realpath(sys.argv[0]), *sys.argv[1:]])


def main():
    isolate()
    folder = os.path.dirname(os.path.realpath(__file__))
    program = os.path.join(folder, f"{sys.argv[1]}.py") if len(sys.argv) > 1 and sys.argv[1].isidentifier() else ""
    if not os.path.isfile(program):
        sys.exit("usage: python3 -I -S scripts/secure_start.py NAME ARGUMENTS...")
    sys.path.insert(0, folder)
    sys.argv = [program, *sys.argv[2:]]
    import runpy
    runpy.run_path(program, run_name="__main__")


if __name__ == "__main__":
    main()
