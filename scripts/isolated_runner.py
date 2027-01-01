#!/usr/bin/env python3
"""Start unittest or pytest so that no file of the tested project can take the runner's place.

    python -P isolated_runner.py unittest|pytest ARGUMENTS...

"python -m unittest" puts the current directory first on the import path, so a project file unittest.py,
pytest.py or traceback.py would be loaded instead of the real module. Here the runner and what it is made
of are loaded before the project's directory is on the path, and their files must be in the directories the
interpreter came with. test_integrity.py and check_completion.py start their runs with this program.

It also refuses a run whose tests come from somewhere else than the project, and a pytest configuration
that lists tests as passed without executing them (--setup-only, --setup-plan, --collect-only). A pytest test
that is marked xfail and passes counts as failed, whatever its strict says: pytest itself reports it as an ordinary pass.

Limit: the project's tests, and with pytest its conftest.py and plugins, run in the runner's process. They
are what is trusted to test; this program does not protect the result from them.
"""
import importlib
import os
import pkgutil
import sys
from pathlib import Path

UNEXPECTED_PASS = "[XPASS] marked as expected to fail, but passed."
NOT_EXECUTED = ("collectonly", "setuponly", "setupplan")
ALSO = {"unittest": ("traceback", "linecache", "difflib", "pprint", "warnings", "time", "signal", "inspect", "contextlib", "asyncio"),
        "pytest": ("_pytest", "pluggy", "iniconfig", "xml.sax.saxutils", "traceback", "linecache", "inspect", "json")}


def inside(path, folders):
    path = Path(path).resolve()
    return any(path.is_relative_to(Path(folder).resolve()) for folder in folders if folder)


def load(name, trusted):
    """The runner, with everything it consists of already imported from the TRUSTED directories."""
    loaded = [importlib.import_module(n) for n in (name, *ALSO[name])]
    for package in [m for m in loaded if m.__name__ in ("unittest", "_pytest")]:
        loaded += [importlib.import_module(f"{package.__name__}.{m.name}") for m in pkgutil.iter_modules(package.__path__) if m.name != "__main__"]
    for module in loaded:
        file = getattr(module, "__file__", None)
        if module.__name__ in sys.builtin_module_names and file is None:
            continue  # part of the interpreter itself
        if not file or not inside(file, trusted) or inside(file, [os.getcwd()]):
            sys.exit(f"E_RUNNER_ORIGIN: {module.__name__} would be loaded from the project or an unknown place, so nothing was run")
    return loaded[0]


def refuse_foreign(files, trusted):
    """FILES: {test: the file that defines it}."""
    foreign = sorted(test for test, file in files.items() if file and not inside(file, [os.getcwd(), *trusted]))
    return f"E_TEST_ORIGIN: these tests are not in the project: {', '.join(foreign[:5])}" if foreign else None


def run_unittest(unittest, arguments, trusted):
    def flat(suite):
        for test in suite:
            if isinstance(test, unittest.TestSuite):
                yield from flat(test)
            else:
                yield test

    class Runner(unittest.TextTestRunner):
        def run(self, suite):
            if refused := refuse_foreign({str(t): getattr(sys.modules.get(type(t).__module__), "__file__", None) for t in flat(suite)}, trusted):
                sys.exit(refused)
            return super().run(suite)
    unittest.main(module=None, argv=["python3 -m unittest", *arguments], testRunner=Runner)


def run_pytest(pytest, arguments, trusted):
    class Guard:
        @pytest.hookimpl(trylast=True)
        def pytest_collection_finish(self, session):
            options = [o for o in NOT_EXECUTED if session.config.getoption(o, False)]
            if options:
                raise pytest.UsageError(f"E_NOT_EXECUTED: the project's configuration sets {', '.join(options)}, so its tests would be listed but not executed")
            if refused := refuse_foreign({item.nodeid: str(item.path) for item in session.items}, []):
                raise pytest.UsageError(refused)

        @pytest.hookimpl(wrapper=True, tryfirst=True)  # around pytest's own, and before anything counts the failures
        def pytest_runtest_makereport(self):
            report = yield
            if report.outcome == "passed" and hasattr(report, "wasxfail"):
                report.outcome, report.longrepr = "failed", f"{UNEXPECTED_PASS} {report.wasxfail}".strip()
                del report.wasxfail
            return report
    sys.exit(pytest.main(arguments, plugins=[Guard()]))


def main(argv):
    if not sys.flags.safe_path or argv[:1] not in (["unittest"], ["pytest"]):
        sys.exit("usage: python -P isolated_runner.py unittest|pytest ARGUMENTS...")
    trusted = [entry for entry in sys.path if entry]
    runner = load(argv[0], trusted)
    sys.path.insert(0, os.getcwd())  # as "python -m" does, but only now
    {"unittest": run_unittest, "pytest": run_pytest}[argv[0]](runner, argv[1:], trusted)


if __name__ == "__main__":
    main(sys.argv[1:])
