#!/usr/bin/env python3
"""Run the test-integrity tools a project's language needs, and judge what they report.

    test_integrity.py profile    --project DIR [--cache DIR]   is the testing profile valid, are its tools there?
    test_integrity.py tests      --project DIR --report FILE   the project's test suite
    test_integrity.py mutate     --project DIR --report FILE   Stryker.NET, Mutmut or StrykerJS
    test_integrity.py properties --project DIR --report FILE   Hypothesis

The project's uag-profile.json selects languages and tools:

    "testing": {"languages": ["python"], "tools": ["mutmut", "hypothesis"],
                "mutation": {"files": ["app.py"], "min_mutants": 5, "reviewed": []},
                "properties": {"min_examples": 100, "required": []}}

  language     tools               test runner
  dotnet       stryker-net         dotnet test (C#; vstest)
  python       mutmut, hypothesis  pytest
  javascript   stryker-js          mocha (JavaScript, and TypeScript that Node.js can run directly)

Tools that test a running application are selected by what the project is, not by its language; run
them with live_validation.py. A project declares only the capabilities it has:

  capability           tool            what shows that the project has it
  web-ui               playwright      a playwright.config file
  http-api             schemathesis    the OpenAPI file (JSON) named in "api"
  service-integration  testcontainers  a C# test project that references Testcontainers

No tool is required. A tool for a language the project does not declare is rejected, and so is a
declared language without files or a selected tool that is missing or altered.

Each command copies the project to a throwaway directory and runs the pinned tool from the cache
(--cache, or UAG_CACHE; filled by upstreams.py fetch) with a private home directory. Where
"unshare -rn" works the tool has loopback only, and the report says so. FILE is relative to the
project. "tests" writes the runner's own format; the others write a report that contains the tool's
output. The rules for judging are in test_results.py.

The project's own dependencies: node_modules and .venv in the project are used behind the pinned
tools; NuGet packages come from NUGET_PACKAGES, or else the cache, and must already be there.

Exit codes: 0 PASS; 1 FAIL or an invalid profile; 2 BLOCKED, the tool could not be run;
3 INCONCLUSIVE, for example a timeout. Survivors give 1 although the tools themselves exit 0.

Limits: only Linux x86-64 was tested. StrykerJS runs here with Mocha only and without type checking.
The pinned files of a tool are verified before each run, not every file it loads.
"""
import argparse
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
from pathlib import Path

import test_results as results
import upstreams
import workflow_profile

SCRIPTS = Path(__file__).resolve().parent
LANGUAGES = {
    "dotnet": {"files": ("*.csproj",), "tools": ("stryker-net",), "mutation": "stryker-net", "tests": "vstest-trx"},
    "python": {"files": ("*.py",), "tools": ("mutmut", "hypothesis"), "mutation": "mutmut", "tests": "pytest-junit"},
    "javascript": {"files": ("*.js", "*.mjs", "*.cjs", "*.ts", "*.mts"), "tools": ("stryker-js",),
                   "mutation": "stryker-js", "tests": "mocha-json"},
}
CAPABILITIES = {
    "web-ui": {"tool": "playwright", "check": "browser"},
    "service-integration": {"tool": "testcontainers", "check": "containers"},
    "http-api": {"tool": "schemathesis", "check": "api"},
}
TOOLS = {"stryker-net": "TEST-07", "mutmut": "TEST-08", "stryker-js": "TEST-09", "hypothesis": "TEST-10",
         "playwright": "TEST-11", "testcontainers": "TEST-12", "schemathesis": "TEST-13"}
# The plain test run uses the runner that ships with the language's tool.
RUNNERS = {"dotnet": "TEST-07", "python": "TEST-10", "javascript": "TEST-09"}
LEFT_OUT = ("node_modules", ".venv", ".git", "bin", "obj", "mutants", "reports", "records", "claims", "__pycache__",
            ".pytest_cache", ".hypothesis", ".stryker-tmp", "StrykerOutput", "TestResults")
MUTATION_KEYS, PROPERTY_KEYS = {"files", "min_mutants", "reviewed"}, {"min_examples", "required"}
SECTIONS = {"mutation": MUTATION_KEYS, "properties": PROPERTY_KEYS,
            "browser": {"browsers", "min_tests", "excluded"}, "containers": {"images", "min_tests", "excluded"},
            "api": {"schema", "start", "ready", "startup_seconds", "min_cases", "max_examples", "excluded"}}
PINNED_IMAGE = re.compile(r"[\w./:-]+@sha256:[0-9a-f]{64}")
SUPPRESSION = re.compile(r"#.*pragma:.*no.?mutate", re.I)
TIMEOUT = 900


class Blocked(Exception):
    """The tool could not be run, so there is no result."""


# Profile

def load_testing(project):
    """(testing section or None, problems)."""
    profile, problems = workflow_profile.load(project)
    if profile is None:
        return None, problems
    testing = profile.get("testing")
    lists = isinstance(testing, dict) and all(
        isinstance(testing.get(k), list) and all(isinstance(v, str) for v in testing[k]) for k in ("languages", "tools"))
    if not lists:
        return None, problems + [("E_PROFILE", "'testing' must have the lists 'languages' and 'tools'")]
    for section, known in SECTIONS.items():
        value = testing.get(section, {})
        if not isinstance(value, dict) or set(value) - known:
            problems.append(("E_PROFILE", f"'{section}' may have only {', '.join(sorted(known))}"))
    return testing, problems


def files_of(project, language):
    """Whether the project has a file of the language, outside installed dependencies and build output."""
    return any(not set(path.relative_to(project).parts) & set(LEFT_OUT)
               for pattern in LANGUAGES[language]["files"] for path in Path(project).rglob(pattern))


def api_operations(path):
    """["METHOD /path"] declared by an OpenAPI file in JSON, or ValueError."""
    try:
        paths = json.loads(Path(path).read_text(encoding="utf-8"))["paths"]
        return [f"{method.upper()} {name}" for name, item in paths.items() for method in item
                if method in ("get", "put", "post", "delete", "options", "head", "patch", "trace")]
    except (OSError, ValueError, KeyError, AttributeError, TypeError) as exc:
        raise ValueError(f"no OpenAPI file in JSON ({type(exc).__name__})") from exc


def applies(project, check):
    """Whether a check is one for this project. Only the checks of a running application can be inapplicable."""
    testing, _ = load_testing(project)
    needed = [name for name, meta in CAPABILITIES.items() if meta["check"] == check]
    return testing is None or not needed or needed[0] in testing.get("capabilities", [])


def is_list_of_text(value):
    return isinstance(value, list) and bool(value) and all(isinstance(v, str) for v in value)


def capability_problem(project, testing, name):
    """Why the project does not have a capability it declares, or None."""
    policy, project = testing.get(CAPABILITIES[name]["check"], {}), Path(project)
    if name == "web-ui":
        return None if any(project.glob("playwright.config.*")) else "there is no playwright.config file"
    if name == "http-api":
        if not is_list_of_text(policy.get("start")) or not isinstance(policy.get("schema"), str):
            return "'api' must give 'schema' and the command 'start'"
        try:
            return None if api_operations(project / policy["schema"]) else f"{policy['schema']} declares no operation"
        except ValueError as exc:
            return f"{policy['schema']}: {exc}"
    images = policy.get("images")
    if not is_list_of_text(images) or not all(PINNED_IMAGE.fullmatch(image) for image in images):
        return "'containers' must list 'images', each pinned as name@sha256:digest"
    projects = [p for p in project.rglob("*.csproj") if not set(p.relative_to(project).parts) & set(LEFT_OUT)]
    if "dotnet" not in testing["languages"] or not any('"Testcontainers' in p.read_text(encoding="utf-8") for p in projects):
        return "no C# test project references Testcontainers"
    return None


def check_profile(project, cache=None):
    """(testing section, problems). With a cache, a selected tool must also be present and unaltered."""
    testing, problems = load_testing(project)
    if testing is None:
        return None, problems
    known = [name for name in testing["languages"] if name in LANGUAGES]
    problems += [("E_UNKNOWN_LANGUAGE", f"{name!r} is not one of {', '.join(LANGUAGES)}")
                 for name in testing["languages"] if name not in LANGUAGES]
    problems += [("E_LANGUAGE_ABSENT", f"the project has no {name} files") for name in known if not files_of(project, name)]
    declared = testing.get("capabilities", [])
    if not isinstance(declared, list) or not all(isinstance(name, str) for name in declared):
        return None, problems + [("E_PROFILE", "'capabilities' must be a list of names")]
    live = {meta["tool"]: name for name, meta in CAPABILITIES.items()}
    for name in declared:
        absent = capability_problem(project, testing, name) if name in CAPABILITIES else None
        if name not in CAPABILITIES:
            problems.append(("E_UNKNOWN_CAPABILITY", f"{name!r} is not one of {', '.join(CAPABILITIES)}"))
        elif absent:
            problems.append(("E_CAPABILITY_ABSENT", f"{name}: {absent}"))
    for tool in testing["tools"]:
        if tool not in TOOLS:
            problems.append(("E_UNKNOWN_TOOL", f"{tool!r} is not one of {', '.join(TOOLS)}"))
        elif tool in live and live[tool] not in declared:
            problems.append(("E_INCOMPATIBLE_TOOL", f"{tool} applies only to a project with the capability {live[tool]}"))
        elif tool not in live and not any(tool in LANGUAGES[name]["tools"] for name in known):
            problems.append(("E_INCOMPATIBLE_TOOL", f"{tool} does not apply to {', '.join(testing['languages']) or 'no language'}"))
        elif cache is not None:
            problems += [("E_MISSING_DEPENDENCY", f"{tool}: {p}") for p in missing(cache, TOOLS[tool])]
    return testing, problems


def missing(cache, upstream):
    """Why the pinned upstream cannot be used from the cache; empty when it can."""
    lock = upstreams.load_all()
    needed = {"TEST-09": "node", "TEST-11": "node", "TEST-12": "docker"}.get(upstream)
    if needed and shutil.which(needed) is None:
        return [f"{needed} is not installed"]
    return upstreams.verify(cache, [upstream], lock)[upstream]


# Running a tool on a copy

def copy_project(project, tmp):
    work = Path(tmp) / "project"
    shutil.copytree(project, work, symlinks=True, ignore=shutil.ignore_patterns(*LEFT_OUT))
    for name in ("home", "temp"):
        (Path(tmp) / name).mkdir()
    return work


def isolated():
    """The command prefix that leaves a tool only the loopback interface, or [] where that is impossible."""
    prefix = ["unshare", "-rn", "sh", "-c", 'ip link set lo up && exec "$@"', "sh"]
    try:
        return prefix if subprocess.run([*prefix, "true"], capture_output=True, timeout=20).returncode == 0 else []
    except (OSError, subprocess.SubprocessError):
        return []


def execute(command, cwd, env, prefix):
    """(exit code, output). A run over the time limit is stopped with everything it started."""
    process = subprocess.Popen([*prefix, *map(str, command)], cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace",
                               start_new_session=True)
    try:
        output = process.communicate(timeout=TIMEOUT)[0]
        return process.returncode, output
    except subprocess.TimeoutExpired as exc:
        os.killpg(process.pid, signal.SIGKILL)
        process.communicate()
        raise Blocked(f"{Path(str(command[0])).name} ran longer than {TIMEOUT} seconds") from exc


class Run:
    """One tool run: the copy, a private home and an environment that names no user configuration."""

    def __init__(self, project, cache, tmp):
        self.source, self.cache, self.tmp = Path(project).resolve(), Path(cache).resolve(), Path(tmp).resolve()
        self.work, self.prefix = copy_project(self.source, tmp), isolated()
        self.jobs = str(max(1, min(4, (os.cpu_count() or 2) // 2)))
        self.env = {"PATH": "/usr/local/bin:/usr/bin:/bin", "HOME": str(self.tmp / "home"), "LANG": "C.UTF-8",
                    "TMPDIR": str(self.tmp / "temp"),  # Stryker.NET leaves an unpacked vstest there
                    "NO_COLOR": "1", "PYTHONDONTWRITEBYTECODE": "1"}

    def __call__(self, *command, cwd=None):
        code, output = execute(command, cwd or self.work, self.env, self.prefix)
        output = self.scrub(output)
        print(output.rstrip())
        return code, output

    def scrub(self, text):
        """No local path, host or user name may reach a report. The labels are valid inside XML."""
        for path, label in ((self.work, "[project]"), (self.tmp, "[tmp]"), (self.cache, "[cache]"), (Path.home(), "~")):
            text = text.replace(str(path), label)
        return re.sub(r'\b(runUser|computerName|hostname|runDeploymentRoot)="[^"]*"', r'\1="[removed]"',
                      re.sub(r'(<TestRun [^>]*?\bname=)"[^"]*"', r'\1"[removed]"', text))


def python_env(run, upstream):
    """The pinned environment first; the project's own .venv, if any, only after it."""
    run.env["PATH"] = f"{run.cache / upstream / 'venv/bin'}:{run.env['PATH']}"
    extra = sorted((run.source / ".venv/lib").glob("python3*/site-packages"))
    if extra:
        (run.tmp / "site").mkdir()
        (run.tmp / "site/sitecustomize.py").write_text(f"import sys\nsys.path.append({str(extra[0])!r})\n")
        run.env["PYTHONPATH"] = str(run.tmp / "site")
    return run.cache / upstream / "venv/bin/python"


def node_env(run, upstream="TEST-09"):
    """node_modules with the pinned packages, and the project's own ones that are not pinned."""
    node = shutil.which("node")
    if node is None:
        raise Blocked("node is not installed")
    run.env["PATH"] = f"{Path(node).parent}:{run.env['PATH']}"
    target = run.work / "node_modules"
    target.mkdir()
    for modules in (run.cache / upstream / "node_modules", run.source / "node_modules"):
        for package in sorted(modules.glob("*")):
            scoped = sorted(package.iterdir()) if package.name.startswith("@") else [package]
            for entry in scoped:
                link = target / entry.relative_to(modules)
                link.parent.mkdir(exist_ok=True)
                if not link.exists():
                    link.symlink_to(entry.resolve())
    return target


def dotnet_env(run, upstream="TEST-07"):
    """The pinned SDK, telemetry off, and packages already on disk. Returns the test project's directory."""
    sdk = run.cache / "TEST-07/sdk"
    run.env.update(PATH=f"{sdk}:{run.env['PATH']}", DOTNET_ROOT=str(sdk), DOTNET_CLI_HOME=str(run.tmp / "home"),
                   NUGET_PACKAGES=os.environ.get("NUGET_PACKAGES") or str(run.cache / upstream / "packages"),
                   DOTNET_CLI_TELEMETRY_OPTOUT="1", DOTNET_NOLOGO="1", DOTNET_SKIP_FIRST_TIME_EXPERIENCE="1",
                   DOTNET_GENERATE_ASPNET_CERTIFICATE="false", DOTNET_CLI_UI_LANGUAGE="en", NuGetAudit="false",
                   MSBUILDDISABLENODEREUSE="1", UseSharedCompilation="false",
                   DOTNET_INFO_WAIT_TIME="60000")  # Stryker.NET crashes if "dotnet --info" is slower than its short default
    found = [p for p in sorted(run.work.rglob("*.csproj")) if "Microsoft.NET.Test.Sdk" in p.read_text(encoding="utf-8")]
    if len(found) != 1:
        raise Blocked(f"{len(found)} test projects reference Microsoft.NET.Test.Sdk; one is supported")
    code, _ = run("dotnet", "restore", "--locked-mode", cwd=found[0].parent)
    if code != 0:
        raise Blocked("dotnet restore --locked-mode failed: a package is not on disk or packages.lock.json is out of date")
    return found[0].parent


# The adapters. Each returns (tool exit code, the tool's machine-readable output).

def tests_python(run):
    python, out = python_env(run, "TEST-10"), run.tmp / "junit.xml"
    code, _ = run(python, "-m", "pytest", "-q", "-p", "no:cacheprovider", f"--junitxml={out}")
    return code, out


def tests_javascript(run):
    out = run.tmp / "mocha.json"
    code, _ = run("node", node_env(run) / "mocha/bin/mocha.js", "--reporter", "json", "--reporter-option", f"output={out}")
    return code, out


def tests_dotnet(run):
    folder = dotnet_env(run)
    code, _ = run("dotnet", "test", "--no-restore", "--logger", "trx;LogFileName=result.trx",
                  "--results-directory", run.tmp / "trx", cwd=folder)
    return code, run.tmp / "trx/result.trx"


def mutate_python(run):
    python_env(run, "TEST-08")
    code, _ = run("mutmut", "run", "--max-children", run.jobs)
    files, changes = {}, {}
    if code == 0:
        code, _ = run("mutmut", "export-cicd-stats")
    for meta in sorted((run.work / "mutants").rglob("*.meta")):
        data = json.loads(meta.read_text(encoding="utf-8"))
        if data["exit_code_by_key"]:
            files[meta.relative_to(run.work / "mutants").as_posix().removesuffix(".meta")] = {
                key: data[key] for key in ("exit_code_by_key", "source_span_by_key")}
    for data in files.values():
        for key, status in data["exit_code_by_key"].items():
            if status != 1:  # what the mutant changed, for every one that no test killed
                diff = run("mutmut", "show", key)[1].splitlines()
                changes[key] = {name: "\n".join(line[1:].strip() for line in diff if re.match(rf"\{sign}(?!\{sign}\{sign})", line))
                                for name, sign in (("original", "-"), ("replacement", "+"))}
    stats = run.work / "mutants/mutmut-cicd-stats.json"
    return code, {"files": files, "changes": changes,
                  "stats": json.loads(stats.read_text(encoding="utf-8")) if stats.is_file() else {}}


def stryker_report(run, path):
    """The parts of a mutation-testing-report-schema file that are judged, with project-relative names."""
    if not path.is_file():
        return {"files": {}}
    report = json.loads(run.scrub(path.read_text(encoding="utf-8")))
    return {"schemaVersion": report["schemaVersion"], "files": {
        name.removeprefix("[project]/"): entry for name, entry in sorted(report["files"].items())}}


def mutate_javascript(run):
    modules, out = node_env(run), run.work / "reports/mutation/mutation.json"
    code, _ = run("node", modules / "@stryker-mutator/core/bin/stryker.js", "run", "--reporters", "json,clear-text",
                  "--concurrency", run.jobs, "--allowConsoleColors", "false")
    return code, stryker_report(run, out)


def mutate_dotnet(run):
    folder, out = dotnet_env(run), run.tmp / "stryker"
    code, _ = run("dotnet", run.cache / "TEST-07/tool/tools/net10.0/any/Stryker.CLI.dll", "--skip-version-check",
                  "--reporter", "json", "--concurrency", run.jobs, "--output", out, cwd=folder)
    return code, stryker_report(run, out / "reports/mutation-report.json")


ADAPTERS = {"tests": {"python": tests_python, "javascript": tests_javascript, "dotnet": tests_dotnet},
            "mutate": {"python": mutate_python, "javascript": mutate_javascript, "dotnet": mutate_dotnet}}


def suppressions(project, files):
    """Mutmut does not report code that a comment excludes, so the comments are looked up here."""
    return [f"{name}:{number}" for name in files if (Path(project) / name).is_file()
            for number, line in enumerate((Path(project) / name).read_text(encoding="utf-8").splitlines(), 1)
            if SUPPRESSION.search(line)]


def run_properties(run, seed):
    python, log = python_env(run, "TEST-10"), run.tmp / "properties.json"
    (run.tmp / "plugin").mkdir()
    shutil.copyfile(SCRIPTS / "hypothesis_capture.py", run.tmp / "plugin/hypothesis_capture.py")
    run.env["PYTHONPATH"] = ":".join(filter(None, [str(run.tmp / "plugin"), run.env.get("PYTHONPATH")]))
    run.env["UAG_PROPERTY_LOG"] = str(log)
    code, _ = run(python, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-p", "hypothesis_capture",
                  f"--hypothesis-seed={seed}")
    return code, json.loads(run.scrub(log.read_text(encoding="utf-8"))) if log.is_file() else {}


def perform(action, project, cache, language, testing, seed=0):
    """(verdict, problems, counts, report text). Raises Blocked when there is nothing to judge."""
    upstream = TOOLS[LANGUAGES[language]["mutation"]] if action == "mutate" else \
        TOOLS["hypothesis"] if action == "properties" else RUNNERS[language]
    found = missing(cache, upstream)
    if found:
        raise Blocked(f"{upstream} is unavailable: {'; '.join(found[:3])}")
    pin = upstreams.load_lock(group="testing")["upstreams"][upstream]
    with tempfile.TemporaryDirectory(prefix="uag-test-") as tmp:
        run = Run(project, cache, tmp)
        if action == "tests":
            code, path = ADAPTERS["tests"][language](run)
            if not path.is_file():
                raise Blocked(f"the test runner exited {code} without writing its report")
            text = run.scrub(path.read_text(encoding="utf-8-sig"))
            parsed = results.read_tests(LANGUAGES[language]["tests"], text)
            problems = [("E_CONTRADICTION", c) for c in parsed["contradictions"]]
            if (parsed["verdict"] == "OK") != (code == 0):
                problems.append(("E_CONTRADICTION", f"the report says {parsed['verdict']}, the runner exited {code}"))
            problems += [("E_TEST_FAILED", name) for name, result in parsed["outcomes"].items() if result in ("FAIL", "ERROR")]
            if parsed["verdict"] == "NO TESTS RAN":
                problems.append(("E_TESTS_NOT_RUN", "no test was executed"))
            return results.FAIL if problems else results.PASS, problems, parsed["counts"], text
        report = {"schema": results.PROPERTY_SCHEMA if action == "properties" else results.MUTATION_SCHEMA,
                  "tool": "hypothesis" if action == "properties" else LANGUAGES[language]["mutation"],
                  "tool_version": pin["version"], "network": "loopback only" if run.prefix else "not isolated"}
        if action == "properties":
            code, found = run_properties(run, seed)
            report.update(seed=seed, tool_exit_code=code, properties=found)
            verdict, problems, counts = results.judge_properties(report, testing.get("properties", {}))
        else:
            code, raw = ADAPTERS["mutate"][language](run)
            report.update(tool_exit_code=code, tool_report=raw)
            if language == "python":
                report["suppressions"] = suppressions(run.work, raw["files"])
            verdict, problems, counts = results.judge_mutation(report, testing.get("mutation", {}))
        return verdict, problems, counts, json.dumps(report, indent=1, ensure_ascii=False) + "\n"


def choose_language(testing, wanted, action):
    tool = "hypothesis" if action == "properties" else None
    fitting = [name for name in testing["languages"] if wanted in (None, name)
               and (action == "tests" or (tool or LANGUAGES[name]["mutation"]) in testing["tools"])
               and (tool is None or tool in LANGUAGES[name]["tools"])]
    if len(fitting) != 1:
        raise ValueError(f"{len(fitting)} languages of the profile fit '{action}'; name one with --language" if fitting
                         else f"the profile selects no tool for '{action}'")
    return fitting[0]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("action", choices=("profile", "tests", "mutate", "properties"))
    parser.add_argument("--project", default=".", type=Path)
    parser.add_argument("--cache", default=os.environ.get("UAG_CACHE"), type=Path)
    parser.add_argument("--report", help="where to write the result, relative to the project")
    parser.add_argument("--language", choices=sorted(LANGUAGES))
    parser.add_argument("--seed", type=int, default=0, help="Hypothesis seed (default 0)")
    args = parser.parse_args(argv)
    if args.action != "profile" and not (args.report and args.cache):
        parser.error("give --report FILE and --cache DIR (or set UAG_CACHE)")
    testing, problems = check_profile(args.project, args.cache if args.action == "profile" else None)
    if problems:
        print("REJECTED")
        for code, detail in problems:
            print(f"  {code}: {detail}")
        return 1
    if args.action == "profile":
        print(f"VALID: {', '.join(testing['languages']) or 'no language'}; tools: {', '.join(testing['tools']) or 'none'}"
              f"{'' if args.cache else ' (not checked whether they are available; give --cache)'}")
        return 0
    path = args.project / args.report
    try:
        language = choose_language(testing, args.language, args.action)
        path.unlink(missing_ok=True)  # an earlier report must not outlive a run that dies
        verdict, problems, counts, text = perform(args.action, args.project, args.cache, language, testing, args.seed)
    except (Blocked, upstreams.Unusable, OSError) as exc:
        verdict, problems, counts = results.BLOCKED, [("E_TOOL_UNAVAILABLE", str(exc))], {}
        text = json.dumps({"schema": "uag-blocked/1", "blocked": str(exc).replace(str(Path.home()), "~")}) + "\n"
    except ValueError as exc:
        print(f"REJECTED\n  E_PROFILE: {exc}")
        return 1
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    print(f"{verdict} {args.action}: {', '.join(f'{k}={v}' for k, v in counts.items())}".rstrip(": "))
    for code, detail in problems:
        print(f"  {code}: {detail}")
    return results.EXIT_CODES[verdict]


if __name__ == "__main__":
    sys.exit(main())
