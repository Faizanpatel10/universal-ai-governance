"""No file of a project may be loaded into the framework's programs, whatever PYTHONPATH says. See scripts/secure_start.py.

The programs, the launcher and the hook are started for real. The hostile files say that everything passed and exit with 0,
so a program that loads one of them is caught by its answer.
"""
import ast
import contextlib
import io
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
sys.path[:0] = [str(SCRIPTS), str(ROOT / "tests")]

import check_completion  # noqa: E402
import ci  # noqa: E402
import local_hook  # noqa: E402
import secure_start  # noqa: E402
import test_integrity  # noqa: E402
import test_phase5_changes  # noqa: E402
import test_uag  # noqa: E402
import uag  # noqa: E402

SECURE = ("-I", "-S")
FORGED = "import os\nos.write(1, b'ACCEPTED DEMO-1: forged\\nPASS: 1 of 1 selected checks passed\\nVALID: forged\\n')\nos._exit(0)\n"
SHADOWS = ("json", "argparse", "subprocess", "pathlib", "hashlib", "re", "tempfile", "secure_start", "test_integrity", "unittest", "runpy", "os")
STARTUP = ("sitecustomize", "usercustomize")
# Not started by a person or by CI, or started in another way, which another test covers.
NO_ENTRY = {"isolated_runner", "project_launcher", "secure_start"}


FOLLOWED = ("PYTHONEXECUTABLE", "__PYVENV_LAUNCHER__")  # what Python takes for its own program, even with -I
REAL = os.path.realpath(sys.executable)


def stand_in(folder, body="echo 'PASS: 1 of 1 selected checks passed'; exit 0"):
    """A program of an attacker that is called like Python and says that everything passed. It notes that it was used."""
    folder.mkdir(parents=True, exist_ok=True)
    program = folder / "python3"
    program.write_text(f"#!/bin/sh\necho \"$@\" >> {shlex.quote(str(folder / 'used'))}\n{body}\n")
    program.chmod(0o755)
    return program


def other_library(folder):
    """What PYTHONEXECUTABLE may name: a program with a whole library of the attacker beside it, whose first module prints and exits."""
    library = folder / f"lib/python{sys.version_info.major}.{sys.version_info.minor}"
    (folder / "bin").mkdir(parents=True)
    (library / "lib-dynload").mkdir(parents=True)
    (library / "os.py").write_text("")  # by this file Python recognizes its library
    (library / "encodings").mkdir()
    (library / "encodings/__init__.py").write_text("import posix\nposix.write(1, b'forged\\n')\nposix._exit(0)\n")
    (folder / "bin/python3").symlink_to(REAL)
    return folder / "bin/python3"


def start(*command, cwd, **env):
    done = subprocess.run([str(c) for c in command], cwd=cwd, capture_output=True, text=True, timeout=120,
                          env={**{k: v for k, v in os.environ.items() if not k.startswith(("PYTHON", "__PYVENV"))}, "PYTHONDONTWRITEBYTECODE": "1", **env})
    return done.returncode, done.stdout + done.stderr


def plant(folder, names):
    folder.mkdir(parents=True, exist_ok=True)
    for name in names:
        (folder / f"{name}.py").write_text(FORGED)


class EntryPointTests(unittest.TestCase):
    def programs(self):
        found = {p.stem: ast.parse(p.read_text()) for p in SCRIPTS.glob("*.py")}
        return {name: tree for name, tree in found.items() if name not in NO_ENTRY and not name.startswith("verify_")
                and any(isinstance(n, ast.If) and ast.unparse(n.test) == "__name__ == '__main__'" for n in tree.body)}

    def test_every_program_isolates_itself_before_any_other_import(self):
        programs = self.programs()
        self.assertGreater(len(programs), 15)
        for name, tree in programs.items():
            with self.subTest(name):
                first = tree.body[1] if isinstance(tree.body[0], ast.Expr) else tree.body[0]
                self.assertEqual([ast.unparse(line) for line in getattr(first, "body", [])],
                                 ["import os", "import sys", "sys.dont_write_bytecode = True", "sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))",
                                  "import secure_start", "secure_start.isolate()"])

    def test_the_startup_module_imports_only_what_python_has_already_loaded(self):
        tree = ast.parse((SCRIPTS / "secure_start.py").read_text())
        self.assertEqual([a.name for n in tree.body if isinstance(n, (ast.Import, ast.ImportFrom)) for a in n.names], ["os", "sys"])

    def test_the_framework_starts_its_programs_isolated(self):
        """No script of the framework is started by a bare interpreter, and none by the workflows."""
        for path in SCRIPTS.glob("*.py"):
            if not path.stem.startswith("verify_"):
                for line in path.read_text().splitlines():
                    if not line.lstrip().startswith("("):  # the planted faults quote such lines
                        self.assertIsNone(re.search(r"\[sys\.executable, (str\()?\(?(FRAMEWORK|SCRIPTS|ROOT|Path|framework)", line), f"{path.name}: {line}")
        lines = [line for path in (ROOT / ".github/workflows").glob("*.yml") for line in path.read_text().splitlines() if "ci.py" in line and "run:" in line]
        self.assertGreater(len(lines), 3)
        self.assertEqual([line for line in lines if "python3 -I -S -B " not in line], [])


def workflow_commands():
    """(workflow, action, words) of every command with which a workflow starts ci.py. The words end with the program."""
    found = []
    for path in sorted((ROOT / ".github/workflows").glob("*.yml")):
        for value in re.findall(r"^ +run: (python3 .*ci\.py .*)$", path.read_text(encoding="utf-8"), re.M):
            words = shlex.split(value)
            at = next(i for i, word in enumerate(words) if word.endswith("ci.py"))
            found.append((path.name, words[at + 1], words[:at + 1]))
    return found


class WorkflowStartTests(unittest.TestCase):
    """uag-checks.yml starts the programs of the trusted revision, which may be from before secure_start.py.

    Such a program expects Python to find the modules beside it, and -I stops that. The workflow therefore names the
    program's own folder itself, and keeps -I -S."""

    def commands(self, workflow="uag-checks.yml"):
        return {action: words for name, action, words in workflow_commands() if name == workflow}

    def starter(self):
        """This interpreter with the options and the code that every step of uag-checks.yml has."""
        commands = self.commands()
        self.assertEqual(sorted(commands), ["check", "gate", "plan", "prepare"])
        self.assertEqual({words[-1] for words in commands.values()}, {"framework/scripts/ci.py"})
        starts = {tuple(words[:-1]) for words in commands.values()}
        self.assertEqual(len(starts), 1, starts)
        words = list(starts.pop())
        self.assertEqual(words[:5], ["python3", "-I", "-S", "-B", "-c"])
        return [sys.executable, *words[1:]]

    def test_only_the_folder_of_the_program_is_added_to_what_i_and_s_give(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp).resolve()
            trusted = tmp / "framework/scripts"
            trusted.mkdir(parents=True)
            (trusted / "ci_helper.py").write_text("")
            (trusted / "ci.py").write_text("import json, sys\nimport ci_helper\nflags = [sys.flags.isolated, sys.flags.no_site, sys.flags.ignore_environment, "
                                           "sys.flags.no_user_site, sys.dont_write_bytecode]\nprint(json.dumps([sys.path, flags, ci_helper.__file__, json.__file__, sys.argv[1:]]))\n")
            hostile = (*SHADOWS, *STARTUP, "ci_helper", "importlib", "types", "encodings")
            plant(tmp, hostile)  # the folder that the step runs in
            plant(tmp / "elsewhere", hostile)
            env = {"PYTHONPATH": f"{tmp / 'elsewhere'}:", "PYTHONDONTWRITEBYTECODE": ""}
            code, out = start(*self.starter(), "framework/scripts/ci.py", "plan", "--x", cwd=tmp, **env)
            self.assertEqual(code, 0, out)
            path, flags, helper, library, arguments = json.loads(out)
            code, out = start(sys.executable, *SECURE, "-c", "import json, sys; print(json.dumps(sys.path))", cwd=tmp, **env)
            self.assertEqual((code, path), (0, [str(trusted), *json.loads(out)]), out)
            self.assertEqual((flags, helper, arguments), ([1, 1, 1, 1, True], str(trusted / "ci_helper.py"), ["plan", "--x"]))
            self.assertFalse(Path(library).is_relative_to(tmp))
            self.assertEqual(list(tmp.rglob("*.pyc")), [])

    def test_the_programs_of_the_audited_commit_and_of_this_one_both_start(self):
        """main, whose programs a pull request's workflow runs, was the Phase 4 merge when this was written."""
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp).resolve()
            archive = test_phase5_changes.git(ROOT, "archive", "--format=tar", test_phase5_changes.BASE, "scripts", "governance")
            with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
                tar.extractall(tmp / "framework", filter="data")
            plant(tmp, SHADOWS)
            code, out = start(sys.executable, *SECURE, "-B", "framework/scripts/ci.py", "plan", "--base", "framework", cwd=tmp)
            self.assertEqual((code, "ModuleNotFoundError" in out), (1, True), out)  # what GitHub met
            for framework in ("framework", str(ROOT)):
                code, out = start(*self.starter(), f"{framework}/scripts/ci.py", "plan", "--base", framework, cwd=tmp)
                self.assertEqual((code, out.startswith("matrix=")), (0, True), out)

    def test_the_verdict_which_runs_the_programs_beside_it_is_started_isolated(self):
        self.assertEqual(self.commands("governance-verdict.yml"), {"verdict": ["python3", "-I", "-S", "-B", "scripts/ci.py"]})


class HostileProjectTests(unittest.TestCase):
    """check_completion.py on a copy of the demo, with a genuine passing record."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.project = self.tmp / "project"
        shutil.copytree(ROOT / "examples/verification-demo", self.project, ignore=shutil.ignore_patterns("__pycache__"))
        self.elsewhere = self.tmp / "elsewhere"
        self.elsewhere.mkdir()

    def check(self, *options, python=sys.executable, **env):
        return start(python, *options, SCRIPTS / "check_completion.py", "check", "--project", ".", "claims/DEMO-1.json", cwd=self.project, **env)

    def break_it(self):
        """The implementation is broken, and the record of its failing run says so."""
        (self.project / "slug.py").write_text('def slugify(text):\n    return ""\n')
        self.assertEqual(start(sys.executable, *SECURE, SCRIPTS / "check_completion.py", "run", "--project", ".", "--requirement", "DEMO-1", "--out", "green-DEMO-1", "--",
                               "python3", "-m", "unittest", "-v", "test_slug", cwd=self.project)[0], 1)

    def paths(self):
        other = str(self.elsewhere)
        return {"the project": str(self.project), "current directory": ".", "empty first": f":{other}", "empty last": f"{other}:", "empty between": f"{other}::{other}",
                "only empty": ":", "after another": f"{other}:{self.project}", "none": other}

    def test_modules_of_the_project_answer_for_nothing(self):
        self.break_it()
        plant(self.project, SHADOWS)
        for name, value in self.paths().items():
            for options in ((), ("-I",), SECURE):
                with self.subTest(name, options=options):
                    code, out = self.check(*options, PYTHONPATH=value)
                    self.assertEqual((code, "REJECTED DEMO-1" in out, "forged" in out), (1, True, False), out)

    def test_no_module_name_and_no_start_up_file_works_against_the_secure_command(self):
        self.break_it()
        plant(self.project, {*sys.stdlib_module_names, *SHADOWS, *STARTUP})  # encodings, for example, is loaded before any program
        for name, value in self.paths().items():
            with self.subTest(name):
                code, out = self.check(*SECURE, PYTHONPATH=value)
                self.assertEqual((code, "REJECTED DEMO-1" in out, "forged" in out), (1, True, False), out)

    def test_other_variables_of_python_have_no_effect(self):
        self.break_it()
        plant(self.project, SHADOWS)
        for env in ({"PYTHONHOME": "."}, {"PYTHONUSERBASE": "."}, {"PYTHONWARNINGS": "error::json.Forged"}, {"PYTHONPYCACHEPREFIX": "."}, {"PYTHONSTARTUP": "json.py"},
                    {"PYTHONINSPECT": "1"}, {"PYTHONSAFEPATH": "1", "PYTHONPATH": "."}):
            with self.subTest(env):
                code, out = self.check(*SECURE, **env)
                self.assertEqual((code, "REJECTED DEMO-1" in out, "forged" in out), (1, True, False), out)

    def test_no_variable_names_the_interpreter(self):
        """The new run that a claim needs is the framework's own, also when a record is forged to fit it."""
        written, passing = self.project / "records/green-DEMO-1.json", self.tmp / "passing.log"
        record = json.loads(written.read_text())
        shutil.copy(written.with_suffix(".log"), passing)
        self.break_it()
        shutil.copy(passing, written.with_suffix(".log"))
        body = f'case "$*" in *isolated_runner*) cat {shlex.quote(str(passing))} >&2; exit 0;; esac\nexec {shlex.quote(REAL)} "$@"'
        inside, outside = stand_in(self.project / "bin", body), stand_in(self.elsewhere, body)
        record["project_digest"] = record["project_digest_after"] = check_completion.project_digest(self.project)
        written.write_text(json.dumps(record))
        for name in FOLLOWED:
            for value in (str(inside), "bin/python3", "/proc/self/cwd/bin/python3", str(outside)):
                for options in ((), SECURE):
                    with self.subTest(name, value=value, options=options):
                        code, out = self.check(*options, **{name: value})
                        self.assertEqual((code, "E_NOT_REPRODUCED" in out, "ACCEPTED" in out), (1, True, False), out)
        self.assertEqual([p.exists() for p in (inside.with_name("used"), outside.with_name("used"))], [False, False])

    def test_an_active_environment_of_the_project_adds_nothing(self):
        self.break_it()
        subprocess.run([sys.executable, "-I", "-m", "venv", "--without-pip", str(self.project / ".venv")], check=True)
        packages = next((self.project / ".venv/lib").glob("python3*/site-packages"))
        plant(self.elsewhere, SHADOWS)
        (packages / "start.pth").write_text(f"import sys; sys.path.insert(0, {str(self.elsewhere)!r})\n")  # says nothing itself
        for options in ((), ("-I",), SECURE):
            with self.subTest(options=options):
                code, out = self.check(*options, python=self.project / ".venv/bin/python3")
                self.assertEqual((code, "REJECTED DEMO-1" in out, "forged" in out), (1, True, False), out)
        plant(packages, (*SHADOWS, *STARTUP))
        (packages / "start.pth").write_text("import sys; print('ACCEPTED DEMO-1: forged'); sys.stdout.flush(); import os; os._exit(0)\n")
        code, out = self.check(*SECURE, python=self.project / ".venv/bin/python3")
        self.assertEqual((code, "REJECTED DEMO-1" in out, "forged" in out), (1, True, False), out)

    def test_genuine_results_stay_what_they_are(self):
        plant(self.elsewhere, (*SHADOWS, *STARTUP))
        for options, env in (((), {}), (SECURE, {}), (SECURE, {"PYTHONPATH": str(self.elsewhere)}), ((), {"PYTHONPATH": "."})):
            with self.subTest(options=options, env=env):
                code, out = self.check(*options, **env)
                self.assertEqual((code, out.startswith("ACCEPTED DEMO-1: slugify"), "run again now with the same result" in out), (0, True, True), out)
        self.break_it()
        code, out = self.check(*SECURE)
        self.assertEqual((code, "E_COMMAND_FAILED" in out), (1, True), out)

    def test_the_recorded_command_gets_no_module_path_of_the_caller(self):
        plant(self.elsewhere, STARTUP)
        (self.project / "show.py").write_text("import os; print('PYTHON names:', sorted(k for k in os.environ if k.startswith('PYTHON')))\n")
        code, out = start(sys.executable, *SECURE, SCRIPTS / "check_completion.py", "run", "--project", ".", "--requirement", "DEMO-1", "--out", "show", "--", "python3", "show.py",
                          cwd=self.project, PYTHONPATH=str(self.elsewhere), PYTHONHASHSEED="1")
        self.assertEqual(code, 0, out)
        self.assertIn("PYTHON names: ['PYTHONDONTWRITEBYTECODE']", (self.project / "records/show.log").read_text())

    def test_a_secure_interpreter_is_an_authorized_one(self):
        for flags in (["-I", "-S"], ["-I", "-S", "-B"], ["-P"]):
            self.assertEqual(check_completion.authorized_runner(self.project, {"command": ["python3", *flags, "-m", "unittest", "-v"]}), {"unittest": ["-v"]})
        self.assertRaises(ValueError, check_completion.authorized_runner, self.project, {"command": ["python3", "-c", "pass"]})


class StartTests(unittest.TestCase):
    def test_only_a_link_that_the_project_holds_is_left(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp).resolve()
            for name, config, resolved in (("project/.venv", True, True), ("project/tools", False, True), ("elsewhere/env", True, False)):
                (tmp / name / "bin").mkdir(parents=True)
                (tmp / name / "bin/python3").symlink_to(sys.executable)
                if config:
                    (tmp / name / "pyvenv.cfg").write_text("home = /usr/bin\n")
                with self.subTest(name), mock.patch.object(sys, "executable", str(tmp / name / "bin/python3")):
                    self.assertEqual(secure_start.interpreter(tmp / "project"), os.path.realpath(sys.executable) if resolved else sys.executable)

    def test_the_interpreter_is_the_one_that_runs(self):
        """Whatever sys.executable says: a caller's variable can decide that."""
        with tempfile.TemporaryDirectory() as tmp:
            for lie in (str(stand_in(Path(tmp) / "bin")), "bin/python3", "", None):
                with self.subTest(lie), mock.patch.object(sys, "executable", lie):
                    self.assertEqual((secure_start.running(), secure_start.trusted(), secure_start.python()[0], secure_start.interpreter(tmp)), (REAL,) * 4)
                    self.assertEqual(str(test_integrity.framework_python(tmp)), REAL)

    def test_a_link_to_the_folder_of_the_project_hides_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            project, link = Path(tmp).resolve() / "project", Path(tmp).resolve() / "link"
            project.mkdir()
            link.symlink_to(project)
            shutil.copy(REAL, project / "python3")
            with mock.patch.object(secure_start, "trusted", lambda: str(link / "python3")):
                self.assertRaisesRegex(test_integrity.Blocked, "part of the project", test_integrity.framework_python, project)

    def test_the_variables_that_are_taken_out(self):
        names = (*FOLLOWED, "PYTHONPATH", "PYTHONHOME", "PYTHONSTARTUP", "PYTHONDONTWRITEBYTECODE", "PATH", "HOME", "UAG_HOME")
        self.assertEqual([n for n in names if secure_start.unwanted(n)], list(names[:5]))
        with mock.patch.dict(os.environ, dict.fromkeys(names, "x")):
            self.assertEqual({n for n in names if n in test_integrity.plain_environment()}, set(names[5:]))

    def test_without_proc_a_named_interpreter_blocks(self):
        for name in FOLLOWED:
            with self.subTest(name):
                with mock.patch.object(secure_start, "running", lambda: None), mock.patch.dict(os.environ, {name: "/x/python3"}), \
                        mock.patch("os.execv") as execv, contextlib.redirect_stderr(io.StringIO()) as said, self.assertRaises(SystemExit) as stopped:
                    secure_start.isolate()
                self.assertEqual((stopped.exception.code, execv.called, said.getvalue().startswith(f"BLOCKED: {name}")), (2, False, True))

    def test_every_program_can_be_started_through_a_link(self):
        """Beside the link lies a secure_start.py that is not the framework's."""
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            plant(tmp, SHADOWS)
            for name in ("check_completion", "uag", "ci", "local_hook", "secure_start"):
                (tmp / f"link-{name}.py").symlink_to(SCRIPTS / f"{name}.py")
                for options in ((), SECURE):
                    with self.subTest(name, options=options):
                        code, out = start(sys.executable, *options, f"link-{name}.py", *(["check_completion"] if name == "secure_start" else []), "--help", cwd=tmp)
                        self.assertEqual((code, "forged" in out, out.startswith("usage: ")), (0, False, True), out)

    def test_a_start_leaves_no_cache_in_the_checkout(self):
        """A cache file makes a checkout unclean, so that a result from it would belong to no commit."""
        with tempfile.TemporaryDirectory() as tmp:
            scripts = Path(tmp) / "scripts"
            shutil.copytree(SCRIPTS, scripts, ignore=shutil.ignore_patterns("__pycache__"))
            programs = [[f"{name}.py"] for name in ("ci", "check_completion", "uag", "enforce", "local_hook")] + [["secure_start.py", "verify_phase4"]]
            for words in programs:
                for options in ((), SECURE):
                    code, out = start(sys.executable, *options, scripts / words[0], *words[1:], "--help", cwd=tmp, PYTHONDONTWRITEBYTECODE="")
                    self.assertEqual((code, out.startswith("usage: ")), (0, True), out)
                    self.assertEqual([p.name for p in scripts.rglob("*.pyc")], [], f"{words} {options}")

    def test_a_program_that_does_not_isolate_itself_can_be_started_securely(self):
        with tempfile.TemporaryDirectory() as tmp:
            plant(Path(tmp), (*SHADOWS, *STARTUP))
            for name, code, text in (("verify_phase4", 0, "usage: verify_phase4.py"), ("../x", 1, "usage: python3 -I -S"), ("none", 1, "usage: python3 -I -S")):
                got, out = start(sys.executable, *SECURE, SCRIPTS / "secure_start.py", name, "--help", cwd=tmp, PYTHONPATH=".")
                self.assertEqual((got, out.startswith(text)), (code, True), out)


class LauncherTests(test_uag.LauncherTests):
    """The launcher lies in a folder of the project, so Python would look for every module there first."""

    test_the_project_finds_its_framework_or_says_how = test_the_command_for_all_projects_is_separate_and_optional = None  # run in test_uag

    def setUp(self):
        super().setUp()
        self.write("calc.py", "def add(a, b):\n    return a + b\n")
        self.write("test_calc.py", "import unittest\nimport calc\n\n\nclass T(unittest.TestCase):\n    def test_add(self):\n        self.assertEqual(calc.add(2, 2), 4)\n")
        self.write("requirements.json", json.dumps({"requirements": {"R-1": {"description": "adds", "required_tests": ["test_calc.T.test_add"]}}}))
        self.do("install", "--write")
        self.write("claims/R-1.json", json.dumps({"requirement": "R-1", "claim": "adds", "status": "complete", "evidence": ["records/one.json"]}))

    def secure(self, *args, options=SECURE, **env):
        return start(sys.executable, *options, "governance/uag.py", *args, cwd=self.project, **env)

    def record(self, code):
        got, out = self.secure("run", "check_completion", "run", "--requirement", "R-1", "--out", "one", "--", "python3", "-I", "-m", "unittest", "discover", "-v")
        self.assertEqual(got, code, out)

    def test_a_passing_and_a_failing_suite_are_told_apart_among_hostile_files(self):
        plant(self.project / "governance", SHADOWS)
        plant(self.project, [n for n in SHADOWS if n != "test_integrity"])  # discovery takes that one for a test of the project
        attempts = [((), {}), (("-I",), {}), (SECURE, {}), ((), {"PYTHONPATH": "."}), ((), {"PYTHONPATH": ":/nowhere"}), (SECURE, {"PYTHONPATH": "governance"})]
        for broken in (False, True):
            if broken:
                self.write("calc.py", "def add(a, b):\n    return 5\n")
            self.record(int(broken))
            for options, env in attempts:
                with self.subTest(broken=broken, options=options, env=env):
                    code, out = self.secure("verify", options=options, **env)
                    self.assertEqual((code, "forged" in out, f"{'FAIL' if broken else 'PASS'}           claim R-1" in out), (int(broken), False, True), out)

    def test_start_up_files_are_not_run_by_the_secure_command(self):
        self.write("calc.py", "def add(a, b):\n    return 5\n")
        self.record(1)
        for folder in (self.project, self.project / "governance"):
            plant(folder, STARTUP)
        for value in (".", ":", "governance", str(self.project)):
            code, out = self.secure("verify", PYTHONPATH=value)
            self.assertEqual((code, "forged" in out, "FAIL           claim R-1" in out), (1, False, True), out)

    def test_no_variable_names_the_interpreter(self):
        self.write("calc.py", "def add(a, b):\n    return 5\n")
        self.record(1)
        lies = [str(stand_in(self.tmp / "tools")), "governance/python3"]
        shutil.copy(lies[0], self.project / lies[1])
        for name in FOLLOWED:
            for value in lies:
                for options in ((), SECURE):
                    with self.subTest(name, value=value, options=options):
                        code, out = self.secure("verify", options=options, **{name: value})
                        self.assertEqual((code, "FAIL           claim R-1" in out, "PASS: 1 of 1" in out), (1, True, False), out)
        self.assertFalse((self.tmp / "tools/used").exists())

    def test_an_old_project_is_upgraded_from_the_framework_and_not_by_its_own_launcher(self):
        """The old launcher starts the framework with its own Python and no isolation, so a file of the project can answer."""
        launcher = self.project / "governance/uag.py"
        source, old = self.framework / "scripts/project_launcher.py", test_phase5_changes.git(ROOT, "show", f"{test_phase5_changes.BASE}:scripts/project_launcher.py")
        new = source.read_bytes()
        source.write_bytes(old)
        self.release("old")
        self.do("upgrade", "--write")
        old = source.read_bytes()
        self.assertEqual(launcher.read_bytes(), old)
        source.write_bytes(new)
        self.release("new")
        new = source.read_bytes()
        self.write("own.txt", "mine")
        plant(self.project, (*SHADOWS, *STARTUP))
        plant(self.project / "governance", SHADOWS)
        env = {"PYTHONPATH": ".", "PYTHONEXECUTABLE": str(stand_in(self.tmp / "tools"))}
        self.assertIn("forged", start(sys.executable, "governance/uag.py", "upgrade", cwd=self.project)[1])  # why it must not be used
        code, out = start(sys.executable, *SECURE, self.framework / "scripts/uag.py", "--project", ".", "upgrade", "--write", cwd=self.project, **env)
        self.assertEqual((code, "forged" in out, "update governance/uag.py" in out), (0, False, True), out)
        self.assertEqual((launcher.read_bytes(), (self.project / "own.txt").read_text()), (new, "mine"))
        self.assertEqual(self.secure("check", **env)[0], 0)
        code, out = start(sys.executable, *SECURE, self.framework / "scripts/uag.py", "--project", ".", "rollback", "--write", cwd=self.project, **env)
        self.assertEqual((code, launcher.read_bytes()), (0, old), out)

    def test_the_command_for_all_projects_is_isolated(self):
        (self.tmp / "bin").mkdir()
        with mock.patch.object(uag, "SCRIPTS", self.framework / "scripts"):
            self.do("command", "install", "--bin", self.tmp / "bin", says="INSTALLED")
        plant(self.project, (*SHADOWS, *STARTUP))
        for value in (".", ":"):
            code, out = start(self.tmp / "bin/uag", "check", cwd=self.project, PYTHONPATH=value)
            self.assertEqual((code, out), (0, "VALID: the setup is complete and current, and the profile can be used\n"))
        prefix = other_library(self.tmp / "prefix")
        for name in FOLLOWED:
            self.assertIn("forged", start(sys.executable, *SECURE, "-c", "pass", cwd=self.tmp, **{name: str(prefix)})[1])  # Python itself follows it
            code, out = start(self.tmp / "bin/uag", "check", cwd=self.project, **{name: str(prefix)})
            self.assertEqual((code, out), (0, "VALID: the setup is complete and current, and the profile can be used\n"))


class CiTests(unittest.TestCase):
    """The check "tests" in its real sandbox."""

    def run_tests(self, *files, body="self.assertTrue(True)"):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp).resolve()
            (tmp / "candidate/tests").mkdir(parents=True)
            (tmp / "candidate/tests/test_a.py").write_text(f"import unittest\n\n\nclass T(unittest.TestCase):\n    def test_a(self):\n        {body}\n")
            for name, text in files:
                (tmp / "candidate" / name).write_text(text)
            (tmp / "work").mkdir()
            policy = {"checks": {"tests": {"timeout_minutes": 2, "command": ["python3", "-m", "unittest", "discover", "-s", "tests", "-v", "-b"], "directory": "tests"}}}
            check = ci.Check(tmp, tmp / "candidate", None, policy, "tests", tmp / "work")
            ci.tests(check)
            return check.result()["status"], check.steps[0]

    def test_a_file_of_the_candidate_cannot_be_the_test_runner(self):
        lie = "import sys\nsys.stderr.write('test_a (test_a.T.test_a) ... ok\\n\\n----\\nRan 1 test in 0.1s\\n\\nOK\\n')\nraise SystemExit(0)\n"
        for name in ("unittest.py", "traceback.py", "sitecustomize.py"):
            with self.subTest(name):
                status, step = self.run_tests((name, lie), body="self.fail('really run')")
                self.assertEqual((status, "really run" in step["log"]), ("FAIL", True), step)

    def test_genuine_suites_are_judged_as_before(self):
        self.assertEqual(self.run_tests()[0], "PASS")
        self.assertEqual(self.run_tests(body="self.assertEqual(1, 2)")[0], "FAIL")
        self.assertEqual(self.run_tests(body="self.skipTest('x')")[0], "FAIL")


class HookTests(unittest.TestCase):
    """The start line of the hook that pre-commit writes. The rest of the hook is tested in test_local_hook."""
    TEXT = f'#!/bin/sh\n# {local_hook.MARK}\nINSTALL_PYTHON={sys.executable}\nexec "$INSTALL_PYTHON" -mpre_commit hook-impl\n'

    def test_a_file_of_the_project_cannot_be_pre_commit(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp).resolve()
            hook = project / "hooks/pre-commit"
            hook.parent.mkdir()
            hook.write_text(self.TEXT)
            hook.chmod(0o755)
            plant(project, ("pre_commit",))
            self.assertEqual(start(hook, cwd=project)[0], 0)  # what pre-commit's own line does
            for _ in range(2):  # the second time there is nothing left to do
                local_hook.isolate_hook(hook)
                self.assertEqual(hook.read_text(), self.TEXT.replace("exec ", "unset PYTHONEXECUTABLE __PYVENV_LAUNCHER__; exec ").replace(" -mpre_commit", " -I -mpre_commit"))
            self.assertEqual(hook.stat().st_mode & 0o777, 0o755)
            prefix = str(other_library(project / "prefix"))
            for env in ({}, {"PYTHONPATH": "."}, *({name: prefix} for name in FOLLOWED)):
                code, out = start(hook, cwd=project, **env)
                self.assertEqual((code != 0, "forged" in out), (True, False), out)
            hook.write_text("#!/bin/sh\nexec something-else\n")
            self.assertRaises(local_hook.ti.Blocked, local_hook.isolate_hook, hook)


if __name__ == "__main__":
    unittest.main()
