#!/usr/bin/env python3
"""Completion-claim gate: the machine-checked part of Superpowers' verification-before-completion.

    check_completion.py run --project DIR --requirement ID --out NAME [--results FORMAT:FILE] -- COMMAND...
    check_completion.py check --project DIR CLAIM.json [--json] [--cache DIR]
    check_completion.py check --project DIR CLAIM.json [--json] --recorded

run executes a verification command inside the project, keeps its full output and records
the exit code, the tests the output says ran, and a digest of the project's files before and
after. With --results it also keeps the machine-readable file the command wrote (FORMAT is one of
pytest-junit, mocha-json, vstest-trx, mutation, properties, browser, containers, api, enforcement,
supply_chain, ai_evaluation; see test_results.py and the modules it names) and judges that
file instead of the output. FILE is relative to the project and must be under records/.

check first judges the records, then runs everything they cite again: on a copy of today's files, with the
interpreter that runs this program and the framework's own copy of each tool, never with a program the record
or the project names. Only that new run can make a claim ACCEPTED. A record is history: --recorded judges the
records alone and says CONSISTENT, never ACCEPTED, and never exits 0. The reasons for a rejection:

  E_UNSUPPORTED_CLAIM  the requirement is not approved, or the claim says something else
  E_NO_EVIDENCE        no evidence, a missing record or log, or a log that was altered
  E_OBSERVATION        the recorded command is no authorized test runner. run keeps the transcript of any
                       command, but only these can support a claim: "python3 -m unittest", and
                       test_integrity.py, live_validation.py, enforce.py, supply_chain.py or ai_evaluation.py,
                       directly or as "governance/uag.py run", with the report of the recorded format
  E_OTHER_REQUIREMENT  evidence recorded for a different requirement
  E_COMMAND_FAILED     the verification command exited non-zero
  E_CONTRADICTION      exit code, single tests, summary, recorded counts and claimed counts disagree, a test
                       is listed twice, or a log holds more than one summary
  E_TESTS_NOT_RUN      no tests ran, a test was skipped, or a required test did not pass
  E_CHECK_MISSING      a check in required_checks (mutation, properties, browser, containers, api,
                       enforcement, supply_chain, ai_evaluation) has no evidence in the claim. In a
                       project whose profile has an enforcement or supply_chain section, every claim
                       needs evidence of that kind, listed or not
  E_NOT_APPLICABLE     the check does not apply to the project, so it can support no claim
  E_STALE              project files changed after the evidence was recorded, or, for a container or browser check,
                       a program or pin of the framework that runs or judges it (RUNTIME_INPUTS)
  E_NO_FAILING_FIRST   a red_green requirement without a recorded failing run before the change. That run
                       must be consistent in itself, have exited non-zero and have finished before the other
  E_NOT_REPRODUCED     run again on today's files, the check failed or gave another result than the record

BLOCKED, never ACCEPTED, is the verdict if something cannot be run again, for example without --cache or Docker:

  E_TOOL_UNAVAILABLE   the reason. The same code stands for a recorded run whose tool was missing

and the codes of the modules that judge the other reports, among them
E_MUTANT_SURVIVED, E_SERVER_ERROR, E_BROWSER_FAILED and E_INCONCLUSIVE. A browser test, a .NET test in a
containers report and an API operation ("GET /items") may be named in required_tests. The policy for these
reports is read from the project's uag-profile.json, not from the claim.
Of a test run, the result of every single test must be the recorded one. A mutation, properties, enforcement,
supply_chain or ai_evaluation report must pass again, with the counts the claim names. Without --cache only
unittest can be run again. A failing run for red_green is about files that are gone: it stays a record.

A skipped test is accepted only if requirements.json lists it with a reason in the requirement's
allowed_skips, and it is still reported as skipped, never as passed. A test in required_tests may never
be skipped, in any cited run, even if allowed_skips names it.

Exit codes. check: 0 ACCEPTED, 1 REJECTED, 2 BLOCKED or unreadable input, 3 CONSISTENT (--recorded). run: 0 the
command exited 0, 1 it did not, 2 it could not be started.

The behaviour this enforces comes from the upstream skill skills/verification-before-completion
(and the red-green cycle of skills/test-driven-development) in Superpowers, at the commit pinned
in 01-ai-governance/integrations/upstreams.lock.json. The skill text is an instruction to the
agent; this script is the part that a machine checks.

run never replaces a file that it did not write itself: another file with the name of the record, the log or
the report is refused before the command starts.

Limits: records and logs are ordinary files, so whoever writes them by hand can make them CONSISTENT, and red
evidence is no more than that. The tests, the packages in a project's .venv and requirements.json belong to the
project: they run in the test runner's own process, so whoever controls them decides what a passing test means,
and a test can report a false result. Whoever controls the framework's files or its interpreter controls the
verdict. Only unittest's verbose output and the formats named above are understood. The gate does not judge whether the tests are meaningful or whether the requirement is the right one.
"""
if __name__ == "__main__":  # before any other import, so that no file of a project is loaded: see secure_start.py
    import os
    import sys
    sys.dont_write_bytecode = True  # a cache file would make a checkout unclean
    sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
    import secure_start
    secure_start.isolate()

import argparse
import hashlib
import importlib
import json
import os
import re
import subprocess
import sys
import tempfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import enforcement_results
import safe_files
import secure_start
import supply_chain_results
import test_integrity
import test_results
import upstreams

SCRIPTS = Path(__file__).resolve().parent
RECORDS = "records"
REQUIREMENTS = "requirements.json"
SCHEMA = "uag-completion-evidence/1"
CLAIMS = ("complete", "fixed", "passing")
SKIPPED_PARTS = {".git", "__pycache__", RECORDS, "claims"}

RESULT = r"(ok|FAIL|ERROR|skipped[^\n]*|expected failure|unexpected success)$"
RESULT_LINE = re.compile(r"^(\w+) \(([\w.]+)\)(?:\n[^\n]*)? \.\.\. " + RESULT, re.M)
SUBTEST_LINE = re.compile(r"^  (\w+) \(([\w.]+)\) [\[(][^\n]*(?:\n[^\n]*)? \.\.\. " + RESULT, re.M)

# What may support a claim: {(script, action): formats of its report}. unittest is the only runner without a report.
RUNNERS = {("test_integrity", "tests"): test_results.TEST_FORMATS, ("test_integrity", "mutate"): ("mutation",),
           ("test_integrity", "properties"): ("properties",), ("enforce", "run"): ("enforcement",), ("supply_chain", "run"): ("supply_chain",),
           ("ai_evaluation", "run"): ("ai_evaluation",), **{("live_validation", form): (form,) for form in ("browser", "containers", "api")}}
LAUNCHER = "governance/uag.py"
# What runs and judges the checks that CI cannot repeat, besides the project's own files. A record of one is stale
# as soon as one of these files changes. tests/test_completion_gate.py compares the list with what is imported.
LIVE_SCRIPTS = tuple(f"scripts/{name}.py" for name in ("live_validation", "live_results", "test_integrity", "test_results", "safe_documents",
                                                       "safe_files", "secure_start", "upstreams", "trivy_database", "workflow_profile"))
PINS = "02-testing-and-validation/integrations/"
RUNTIME_INPUTS = {"containers": (*LIVE_SCRIPTS, f"{PINS}upstreams.lock.json", f"{PINS}upstreams-2b.lock.json"),
                  "browser": (*LIVE_SCRIPTS, "scripts/playwright_capture.cjs", f"{PINS}upstreams-2b.lock.json", f"{PINS}playwright/runtime/package.json",
                              f"{PINS}playwright/runtime/package-lock.json")}
PYTHON, PYTHON_FLAGS = re.compile(r"python3?(\.\d+)?"), {"-B", "-E", "-I", "-P", "-S", "-s", "-u"}
UNITTEST_FLAGS, UNITTEST_OPTIONS = {"-v", "--verbose", "-b", "--buffer"}, {"-s", "--start-directory", "-t", "--top-level-directory", "-p", "--pattern", "-k"}


def now():
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def project_digest(project):
    """One digest for every file in the project except records, claims, caches and Git's own files."""
    digest = hashlib.sha256()
    for path in sorted(Path(project).rglob("*")):
        relative = path.relative_to(project)
        if SKIPPED_PARTS & set(relative.parts) or path.suffix == ".pyc":
            continue
        if path.is_symlink():
            content = "LINK:" + os.readlink(path)
        elif path.is_file():
            content = sha256(path.read_bytes())
        else:
            continue
        digest.update(f"{relative.as_posix()}\0{content}\n".encode())
    return digest.hexdigest()


def runtime_digest(form, framework):
    """One digest for the files of the framework in the folder FRAMEWORK that run and judge a container or browser check."""
    digest = hashlib.sha256()
    for name in RUNTIME_INPUTS[form]:
        path = Path(framework) / name
        digest.update(f"{name}\0{sha256(path.read_bytes()) if path.is_file() and not path.is_symlink() else 'absent'}\n".encode())
    return digest.hexdigest()


def parse_unittest(log):
    """Counts, per-test outcomes and contradictions from 'python3 -m unittest -v' output. None without a summary."""
    ran = list(re.finditer(r"^Ran (\d+) tests? in ", log, re.M))
    verdict = re.findall(r"^(OK|FAILED|NO TESTS RAN)(?: \((.*)\))?$", log[ran[-1].start():], re.M) if ran else []
    if not verdict:
        return None
    counts = {"ran": int(ran[-1][1]), "failures": 0, "errors": 0, "skipped": 0,
              "expected_failures": 0, "unexpected_successes": 0}
    for name, value in re.findall(r"([a-z][a-z ]+)=(\d+)", verdict[-1][1] or ""):
        counts[name.strip().replace(" ", "_")] = int(value)
    short = lambda result: result.split()[0] if result.startswith("skipped") else result  # noqa: E731
    lines = [(name, test_id, short(result)) for name, test_id, result in RESULT_LINE.findall(log)]
    subtests = [(test_id, short(result)) for _, test_id, result in SUBTEST_LINE.findall(log)]
    tests = [(test_id, result) for name, test_id, result in lines if test_id.endswith("." + name)]  # the others are setUpClass and the like
    outcomes, own = dict(tests), {test_id for test_id, _ in tests}
    for test_id, result in subtests:  # unittest prints no result of its own for a test with such a part
        if test_id not in own and outcomes.get(test_id) != "ERROR" and (result != "skipped" or test_id not in outcomes):
            outcomes[test_id] = result
    found = [f"the log holds {len(ran)} summaries"] if len(ran) > 1 else []
    if len(verdict) > 1:
        found.append("the log holds several verdicts")
    if repeated := sorted(t for t, n in Counter(t for t, _ in tests).items() if n > 1):
        found.append(f"listed more than once: {', '.join(repeated)}")
    listed = Counter([result for _, _, result in lines] + [result for _, result in subtests])
    failing, passing = ("failures", "errors", "unexpected_successes"), verdict[-1][0] != "FAILED"
    if passing == any(counts[k] for k in failing):
        found.append(f"the verdict {verdict[-1][0]} does not fit the counts {counts}")
    for name, result in (("failures", "FAIL"), ("errors", "ERROR"), ("skipped", "skipped"), ("expected_failures", "expected failure"), ("unexpected_successes", "unexpected success")):
        # In a failed run one test can fail twice, in its body and in its clean-up, and is then listed once.
        if listed[result] > counts[name] or passing and listed[result] != counts[name]:
            found.append(f"the summary says {name}={counts[name]}, the log lists {listed[result]}")
    return {"verdict": verdict[-1][0], "counts": counts, "outcomes": outcomes, "contradictions": found}


def redact(text, project):
    """The log as stored: local paths replaced, and trailing whitespace removed from each line
    so the log passes the repository's whitespace check. log_sha256 covers this stored text."""
    text = text.replace(str(Path(project).resolve()), "<project>").replace(str(Path.home()), "~")
    return "".join(line.rstrip() + "\n" for line in text.splitlines())


def results_path(project, value):
    """(format, path) of a --results argument, or ValueError."""
    form, _, name = value.partition(":")
    if form not in test_results.TEST_FORMATS + test_results.REPORT_FORMATS:
        raise ValueError(f"unsupported result format {form!r}")
    if Path(name).parts[:1] != (RECORDS,) or ".." in Path(name).parts or len(Path(name).parts) < 2:
        raise ValueError(f"the result file must be under {RECORDS}/")
    return form, project / name


def arguments_after(words, name):
    """The value of the option NAME, or None."""
    return next((words[n + 1] for n, word in enumerate(words[:-1]) if word == name), None)


def authorized_runner(project, record):
    """What the recorded command ran: {"unittest": arguments} or {"script", "action", "options"}. ValueError: no authorized runner."""
    words, kept = record.get("command"), record.get("results")
    if not isinstance(words, list) or not words or not all(isinstance(w, str) for w in words):
        raise ValueError("no command is recorded")
    if not PYTHON.fullmatch(Path(words[0]).name):
        raise ValueError(f"{Path(words[0]).name!r} is no authorized test runner")
    python, rest = words[0], words[1:]
    if "/" in python:
        program = Path(os.path.abspath(project / python))
        if (program.is_relative_to(project) or program.resolve().is_relative_to(project)) and program.resolve() != Path(secure_start.trusted()).resolve():
            raise ValueError(f"{python} is a file of the project, not the interpreter that runs this framework")
    while rest and rest[0] in PYTHON_FLAGS:
        rest = rest[1:]
    if rest[:2] == ["-m", "unittest"]:
        if kept is not None:
            raise ValueError("unittest writes no report")
        left = iter(rest[2:])
        for word in left:
            if word in UNITTEST_OPTIONS:
                next(left, None)
            elif word.startswith("-") and word not in UNITTEST_FLAGS:
                raise ValueError(f"unittest option {word!r} is not accepted")
        return {"unittest": rest[2:]}
    script, options = (rest[0], rest[1:]) if rest else ("", [])
    if Path(script).name == "uag.py":
        launcher = (project / script).resolve() == (project / LAUNCHER).resolve()
        if options[:1] == ["--project"]:
            options = options[2:]
        if options[:1] != ["run"] or len(options) < 2:
            raise ValueError("uag.py ran no test tool")
        name, options = options[1], options[2:]
    else:
        launcher, name = False, Path(script).stem if script.endswith(".py") else ""
    action, form = options[0] if options else None, kept.get("format") if isinstance(kept, dict) else None
    if (name, action) not in RUNNERS:
        raise ValueError(f"{' '.join(filter(None, (Path(script).name or python, action)))!r} is no authorized test runner")
    where = (project / script).resolve()
    if not launcher and where.is_relative_to(project) and where.parent != Path(__file__).resolve().parent:
        raise ValueError(f"{script} is a file of the project, not the framework's")
    if form not in RUNNERS[name, action]:
        raise ValueError(f"{name}.py {action} writes no {form} report")
    if kept.get("file") and os.path.normpath(arguments_after(options, "--report") or "") != os.path.normpath(str(kept["file"])):
        raise ValueError("the recorded report is not the one that the command was told to write")
    if (other := arguments_after(options, "--project")) and (project / other).is_dir() and (project / other).resolve() != project:
        raise ValueError("the command checked another project")
    return {"script": name, "action": action, "options": options[1:]}


def own_files(records, out):
    """{file name: digest} of what an earlier run under the same name wrote. ValueError if that place is taken by something else."""
    before = records.read(f"{out}.json")
    if before is None:
        earlier = {}
    else:
        try:
            earlier = json.loads(before)
            assert earlier["schema"] == SCHEMA
        except (ValueError, KeyError, TypeError, AssertionError):
            raise ValueError(f"{RECORDS}/{out}.json exists and is no completion record; choose another name") from None
    kept = earlier.get("results") if isinstance(earlier.get("results"), dict) else {}
    own = {f"{RECORDS}/{out}.log": earlier.get("log_sha256"), kept.get("file"): kept.get("sha256")}
    log = records.read(f"{out}.log")
    if log is not None and sha256(log) != own[f"{RECORDS}/{out}.log"]:
        raise ValueError(f"{RECORDS}/{out}.log exists and is not the log of an earlier record; choose another name")
    return own


def run(project, requirement, out, command, results=None):
    project = Path(project).resolve()
    form, result_file = results_path(project, results) if results else (None, None)
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    with safe_files.Folder(project, RECORDS, create=True) as records:
        own = own_files(records, out)
        if result_file:
            name = result_file.relative_to(project)
            with safe_files.Folder(project, name.parent, create=True) as folder:  # only a file this command writes may count
                earlier = folder.read(name.name)
                if earlier is not None:
                    if not safe_files.is_report(earlier) and sha256(earlier) != own.get(name.as_posix()):
                        raise ValueError(f"{name} exists and is no report of this framework; name another file, or move it away")
                    folder.remove(name.name, earlier)
        before, started = project_digest(project), now()
        tools = runtime_digest(form, SCRIPTS.parent) if form in RUNTIME_INPUTS else None
        try:
            done = subprocess.run(command, cwd=project, capture_output=True, text=True, env=env, timeout=600)
        except (OSError, subprocess.SubprocessError) as exc:
            print(f"could not run: {type(exc).__name__}", file=sys.stderr)
            return 2
        finished, after = now(), project_digest(project)
        log = redact(done.stdout + done.stderr, project)
        parsed = None if form else parse_unittest(log)
        record = {
            "schema": SCHEMA, "requirement": requirement, "command": command, "exit_code": done.returncode,
            "started_at": started, "finished_at": finished, "project_digest": before,
            "project_digest_after": after, "log": f"{RECORDS}/{out}.log",
            "log_sha256": sha256(log.encode("utf-8")),
            "tests": parsed and {"framework": "unittest", **parsed},
        }
        if form:
            record["results"] = {"format": form, "file": None, "sha256": None}
            if form in RUNTIME_INPUTS:
                record["runtime_digest"] = tools
            with safe_files.Folder(project, name.parent) as folder:
                written = folder.read(name.name)
                if written is not None:
                    text = redact(written.decode("utf-8-sig"), project)
                    folder.put(name.name, text.encode("utf-8"), written)
                    record["results"].update(file=name.as_posix(), sha256=sha256(text.encode("utf-8")))
                    if form in test_results.TEST_FORMATS:
                        try:
                            parsed = test_results.read_tests(form, text)
                            record["tests"] = {"framework": form, **parsed}
                        except test_results.Unsupported as exc:
                            print(f"unusable result file: {exc}", file=sys.stderr)
        records.put(f"{out}.log", log.encode("utf-8"))
        records.put(f"{out}.json", (json.dumps(record, indent=2) + "\n").encode("utf-8"))
    reported = f"{form} report {'kept' if record['results']['file'] else 'MISSING'}" if form in test_results.REPORT_FORMATS \
        else f"{parsed['counts']['ran'] if parsed else 'no'} tests reported"
    print(f"recorded {RECORDS}/{out}.json: exit {done.returncode}, {reported}")
    try:
        authorized_runner(project, record)
    except ValueError as exc:
        print(f"kept as an observation, which supports no claim: {exc}")
    return 0 if done.returncode == 0 else 1


def load_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def read_evidence(project, ref):
    """(record, parsed log, problems) for one evidence reference."""
    if not isinstance(ref, str) or Path(ref).is_absolute() or ".." in Path(ref).parts:
        return None, None, [("E_NO_EVIDENCE", f"{ref!r} is not a path inside the project")]
    try:
        record = load_json(project / ref)
        log_text = (project / record["log"]).read_text(encoding="utf-8")
    except (OSError, ValueError, KeyError, TypeError) as exc:
        return None, None, [("E_NO_EVIDENCE", f"{ref}: record or log missing or unreadable ({type(exc).__name__})")]
    if record.get("schema") != SCHEMA:
        return None, None, [("E_NO_EVIDENCE", f"{ref}: not a completion evidence record")]
    if sha256(log_text.encode("utf-8")) != record.get("log_sha256"):
        return None, None, [("E_NO_EVIDENCE", f"{ref}: the log is not the one recorded (altered or replaced)")]
    if "results" not in record:
        return record, parse_unittest(log_text), []
    return read_results(project, ref, record)


def read_results(project, ref, record):
    """As read_evidence, for a record with a result file. parsed is None for a mutation or property
    report; judge_report judges those."""
    kept = record["results"] if isinstance(record["results"], dict) else {}
    form, name = kept.get("format"), kept.get("file")
    if not isinstance(name, str) or Path(name).is_absolute() or ".." in Path(name).parts:
        return None, None, [("E_NO_EVIDENCE", f"{ref}: the command wrote no result file")]
    try:
        text = (project / name).read_text(encoding="utf-8")
    except (OSError, ValueError) as exc:
        return None, None, [("E_NO_EVIDENCE", f"{ref}: {name} is missing or unreadable ({type(exc).__name__})")]
    if sha256(text.encode("utf-8")) != kept.get("sha256"):
        return None, None, [("E_NO_EVIDENCE", f"{ref}: {name} is not the file recorded (altered or replaced)")]
    blocked = blocked_reason(text)
    if blocked:
        return None, None, [(blocked[0], f"{ref}: {blocked[1]}")]
    if form in test_results.REPORT_FORMATS:
        return record, None, []
    try:
        return record, test_results.read_tests(form, text), []
    except test_results.Unsupported as exc:
        return None, None, [("E_NO_EVIDENCE", f"{ref}: {name}: {exc}")]


def blocked_reason(text):
    """(code, reason) when there is no result because the tool could not run or does not apply, or None."""
    try:
        report = json.loads(text)
        for key, code in (("blocked", "E_TOOL_UNAVAILABLE"), ("not_applicable", "E_NOT_APPLICABLE")):
            if report.get(key):
                return code, report[key]
    except (ValueError, AttributeError):  # test reports in XML are never that
        pass
    return None


def judge_report(project, ref, record):
    """(problems, counts, test outcomes) of such a report, judged again from it and today's policy."""
    form = record["results"]["format"]
    if form in test_results.PROFILE_CHECKS:
        policy, problems = importlib.import_module(test_results.PROFILE_CHECKS[form]).load(project)
        problems = problems or ([] if policy is not None else [("E_NOT_APPLICABLE", f"the profile has no {form} section")])
    else:
        testing, problems = test_integrity.load_testing(project)
        policy = testing.get(form, {}) if testing else {}
    if problems:
        return [(code, f"{ref}: {detail}") for code, detail in problems], None, {}
    try:
        text = (project / record["results"]["file"]).read_text(encoding="utf-8")
        verdict, found, counts = test_results.judge(form, text, policy)
        outcomes = test_results.report_outcomes(form, text)
    except test_results.Unsupported as exc:
        return [("E_NO_EVIDENCE", f"{ref}: {exc}")], None, {}
    if test_results.EXIT_CODES[verdict] != record.get("exit_code"):
        found.append(("E_CONTRADICTION", f"the report is {verdict}, but the exit code is {record.get('exit_code')}"))
    return [(code, f"{ref}: {detail}") for code, detail in found], counts, outcomes


def judge_run(ref, record, parsed):
    """Problems with one recorded run, judged from its log rather than from the record."""
    problems = []
    if parsed is None:
        return [("E_TESTS_NOT_RUN", f"{ref}: the log has no unittest summary")]
    counts, outcomes, code = parsed["counts"], parsed["outcomes"], record.get("exit_code")
    problems += [("E_CONTRADICTION", f"{ref}: {text}") for text in parsed.get("contradictions", [])]
    stored = record.get("tests") or {}
    recorded = stored.get("counts")
    if recorded != counts:
        problems.append(("E_CONTRADICTION", f"{ref}: recorded counts {recorded} differ from the log {counts}"))
    if stored.get("outcomes") != outcomes or stored.get("verdict") != parsed["verdict"]:
        problems.append(("E_CONTRADICTION", f"{ref}: the recorded results of single tests differ from the log"))
    if (parsed["verdict"] == "OK") != (code == 0):
        problems.append(("E_CONTRADICTION", f"{ref}: log says {parsed['verdict']} but the exit code is {code}"))
    if len(outcomes) != counts["ran"]:
        problems.append(("E_CONTRADICTION", f"{ref}: log reports {counts['ran']} tests but lists {len(outcomes)}"))
    return problems


def skip_problems(ref, parsed, allowed):
    """A skipped test needs an approved reason. Nothing makes it a passed one."""
    skipped = {t for t, result in parsed["outcomes"].items() if result == "skipped"}
    unexplained = sorted(t for t in skipped if not str(allowed.get(t) or "").strip())
    if unexplained or parsed["counts"]["skipped"] != len(skipped) or parsed["counts"]["expected_failures"]:
        return [("E_TESTS_NOT_RUN", f"{ref}: skipped or expected-failure tests are not a pass: {', '.join(unexplained)}")]
    return []


def recorded(project, claim_path, framework=None):
    """(CONSISTENT or REJECTED, problems, summary) from the records alone. Nothing is run, so nothing is accepted.
    FRAMEWORK is the folder whose files must be those that a container or browser check was recorded with."""
    project = Path(project).resolve()
    problems = []
    try:
        claim = load_json(claim_path)
        approved = load_json(project / REQUIREMENTS)["requirements"]
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise ValueError(f"unreadable claim or requirements: {type(exc).__name__}: {exc}") from exc
    requirement = claim.get("requirement")
    spec = approved.get(requirement) if isinstance(approved, dict) else None
    if not isinstance(spec, dict):
        return "REJECTED", [("E_UNSUPPORTED_CLAIM", f"{requirement!r} is not an approved requirement")], None
    if claim.get("status") not in CLAIMS:
        problems.append(("E_UNSUPPORTED_CLAIM", f"claim status {claim.get('status')!r} is not one of {CLAIMS}"))
    required = spec.get("required_tests") or []
    if not required:
        problems.append(("E_UNSUPPORTED_CLAIM", f"{requirement} lists no required tests, so no claim can be checked"))
    wanted = set(spec.get("required_checks") or [])
    if wanted - set(test_results.REPORT_FORMATS):
        problems.append(("E_UNSUPPORTED_CLAIM", f"{requirement} requires unknown checks {sorted(wanted)}"))
    # The profile decides these, not the claim or the requirement.
    wanted |= {form for form, judge in (("enforcement", enforcement_results), ("supply_chain", supply_chain_results)) if judge.required(project)}
    refs = claim.get("evidence")
    if not isinstance(refs, list) or not refs:
        return "REJECTED", problems + [("E_NO_EVIDENCE", "the claim cites no evidence")], None

    current = project_digest(project)
    passed, reported = set(), {}
    summary = None
    for ref in refs:
        record, parsed, found = read_evidence(project, ref)
        problems += found
        if record is None:
            continue
        if record.get("requirement") != requirement:
            problems.append(("E_OTHER_REQUIREMENT", f"{ref} was recorded for {record.get('requirement')!r}"))
        try:
            authorized_runner(project, record)
        except ValueError as exc:
            problems.append(("E_OBSERVATION", f"{ref}: {exc}"))
        if record.get("exit_code") != 0:
            problems.append(("E_COMMAND_FAILED", f"{ref}: the command exited {record.get('exit_code')}"))
        if record.get("project_digest") != current:
            problems.append(("E_STALE", f"{ref}: project files changed after it was recorded"))
        if record.get("project_digest") != record.get("project_digest_after"):
            problems.append(("E_STALE", f"{ref}: project files changed while the command ran"))
        form = (record.get("results") or {}).get("format")
        if form in RUNTIME_INPUTS and record.get("runtime_digest") != runtime_digest(form, framework or SCRIPTS.parent):
            problems.append(("E_STALE", f"{ref}: the program or the pins of the {form} check changed after it was recorded, or it does not say which they were"))
        if form in test_results.REPORT_FORMATS:
            judged, reported[form], outcomes = judge_report(project, ref, record)
            problems += judged
            left_out = sorted(t for t in required if outcomes.get(t) == "skipped")
            if left_out:
                problems.append(("E_TESTS_NOT_RUN", f"{ref}: a required test may not be left out: {', '.join(left_out)}"))
            passed |= {t for t, result in outcomes.items() if result == "ok"}
            continue
        problems += judge_run(ref, record, parsed)
        if parsed:
            counts = parsed["counts"]
            if counts["ran"] == counts["skipped"]:
                problems.append(("E_TESTS_NOT_RUN", f"{ref}: no tests ran"))
            optional = {t: why for t, why in (spec.get("allowed_skips") or {}).items() if t not in required}
            problems += skip_problems(ref, parsed, optional)
            passed |= {t for t, result in parsed["outcomes"].items() if result == "ok"}
            summary = counts
    missing = [t for t in required if t not in passed]
    if missing:
        problems.append(("E_TESTS_NOT_RUN", f"required tests without a passing run: {', '.join(missing)}"))
    for form in sorted(wanted - set(reported)):
        applies = test_integrity.applies(project, form)
        problems.append(("E_CHECK_MISSING", f"the claim cites no usable {form} report") if applies else
                        ("E_NOT_APPLICABLE", f"{requirement} requires {form}, which does not apply to this project's profile"))
    for form, counts in reported.items():
        wrong = {k: v for k, v in (claim.get(form) or {}).items() if counts is None or counts.get(k) != v}
        if wrong:
            problems.append(("E_CONTRADICTION", f"claimed {form} {wrong} but the evidence shows {counts}"))
    claimed = claim.get("tests")
    if claimed is not None and summary is not None:
        actual = {"ran": summary["ran"], "passed": len(passed),
                  "failed": summary["failures"] + summary["errors"], "skipped": summary["skipped"]}
        wrong = {k: v for k, v in claimed.items() if actual.get(k) != v}
        if wrong:
            problems.append(("E_CONTRADICTION", f"claimed {wrong} but the evidence shows {actual}"))
    if spec.get("red_green"):
        problems += red_problems(project, claim, required, refs)
    if reported:
        summary = {"tests": summary, **reported}
    return ("REJECTED" if problems else "CONSISTENT"), problems, summary


def when(record, field):
    """A recorded time, or None. One without a time zone says nothing."""
    try:
        time = datetime.fromisoformat(record.get(field))
    except (TypeError, ValueError):
        return None
    return time if time.tzinfo else None


def red_problems(project, claim, required, green_refs):
    """The red half of red-green: a required test failed before the change that made it pass."""
    ref = claim.get("red_evidence")
    if not ref:
        return [("E_NO_FAILING_FIRST", "red_green requirement, but no failing run before the change is cited")]
    record, parsed, found = read_evidence(project, ref)
    if record is None:
        return [("E_NO_FAILING_FIRST", problem) for _, problem in found]
    problems = [("E_NO_FAILING_FIRST", problem) for _, problem in judge_run(ref, record, parsed)]
    try:
        authorized_runner(project, record)
    except ValueError as exc:
        problems.append(("E_NO_FAILING_FIRST", f"{ref}: {exc}"))
    if record.get("requirement") != claim.get("requirement"):
        problems.append(("E_NO_FAILING_FIRST", f"{ref} was recorded for {record.get('requirement')!r}"))
    if type(record.get("exit_code")) is not int or record["exit_code"] == 0:
        problems.append(("E_NO_FAILING_FIRST", f"{ref}: exit code {record.get('exit_code')} is not that of a failing run"))
    if record.get("project_digest") != record.get("project_digest_after"):
        problems.append(("E_NO_FAILING_FIRST", f"{ref}: project files changed while the command ran"))
    failed = {t for t, result in (parsed or {}).get("outcomes", {}).items() if result == "FAIL"}
    if not failed & set(required):
        problems.append(("E_NO_FAILING_FIRST", f"{ref}: no required test failed by assertion (an error is not a red test)"))
    started, finished = when(record, "started_at"), when(record, "finished_at")
    if started is None or finished is None or started > finished:
        problems.append(("E_NO_FAILING_FIRST", f"{ref}: the times of the run are missing or impossible"))
    for green in green_refs:
        try:
            later = load_json(project / green)
        except (OSError, ValueError, TypeError):
            continue
        if later.get("project_digest") == record.get("project_digest"):
            problems.append(("E_NO_FAILING_FIRST", f"{ref} and {green} ran on the same files, so nothing changed in between"))
        begun, ended = when(later, "started_at"), when(later, "finished_at")
        if finished is None or begun is None or ended is None or not finished < begun <= ended <= datetime.now(timezone.utc):
            problems.append(("E_NO_FAILING_FIRST", f"{ref} was not recorded before {green}"))
    return problems


# Running it again


def unittest_again(project, arguments, tmp):
    """(exit code, {test: result}, output) of the recorded selection of tests on today's files."""
    tools = test_integrity.Run(project, tmp, tmp)
    test_integrity.project_packages(tools)
    command = test_integrity.isolated_python(test_integrity.framework_python(project), "unittest", *arguments)
    code, log = test_integrity.execute(command, tools.work, tools.env, tools.prefix, apart=True)
    parsed = parse_unittest(log)
    if parsed is None:
        return code or 1, {}, log
    clean = not parsed["contradictions"] and len(parsed["outcomes"]) == parsed["counts"]["ran"]
    return code if clean else code or 1, parsed["outcomes"], log


def tool_again(project, record, ran, cache, tmp):
    """(exit code, {test: result}, output, counts) of a tool of the framework, started from the framework's own files."""
    if cache is None:
        raise test_integrity.Blocked("the pinned tools are needed; give --cache DIR (or set UAG_CACHE)")
    form, report = record["results"]["format"], Path(tmp).resolve() / "report"
    language = next((n for n, meta in test_integrity.LANGUAGES.items() if meta["tests"] == form), None) or arguments_after(ran["options"], "--language")
    seed = arguments_after(ran["options"], "--seed")
    done = subprocess.run([str(test_integrity.framework_python(project)), *secure_start.OPTIONS, "-B", str(SCRIPTS / f"{ran['script']}.py"), ran["action"], "--project", str(project),
                           "--cache", str(cache), "--report", str(report), *(["--language", language] if language else []), *(["--seed", seed] if seed else [])],
                          capture_output=True, text=True, errors="replace", env=test_integrity.plain_environment())
    output = done.stdout + done.stderr
    if done.returncode == test_results.EXIT_CODES[test_results.BLOCKED]:
        raise test_integrity.Blocked(" ".join(output.split())[-300:])
    if not report.is_file():
        return done.returncode or 1, {}, output, None
    text = report.read_text(encoding="utf-8")
    if form in test_results.TEST_FORMATS:
        try:
            return done.returncode, test_results.read_tests(form, text)["outcomes"], output, None
        except test_results.Unsupported:  # the runner refused the tests
            return done.returncode or 1, {}, output, None
    record = {**record, "exit_code": done.returncode, "results": {"format": form, "file": str(report)}}
    problems, counts, outcomes = judge_report(project, "the new report", record)
    return done.returncode or bool(problems), outcomes, output, counts


def run_again(project, claim, ref, cache, tmp):
    """The problems of running what one consistent record describes again. Blocked if that is impossible."""
    record, parsed, found = read_evidence(project, ref)
    if record is None:
        return found
    ran, form = authorized_runner(project, record), (record.get("results") or {}).get("format")
    if "unittest" in ran:
        code, outcomes, output = unittest_again(project, ran["unittest"], tmp)
        counts = None
    else:
        code, outcomes, output, counts = tool_again(project, record, ran, cache, tmp)
    before = parsed["outcomes"] if parsed else test_results.report_outcomes(form, (project / record["results"]["file"]).read_text(encoding="utf-8"))
    differing = [f"{t} ({outcomes.get(t, 'did not run')})" for t in sorted({*outcomes, *before}) if outcomes.get(t) != before.get(t)]
    differing += [f"{k}={(counts or {}).get(k)}" for k, v in (claim.get(form) or {}).items() if (counts or {}).get(k) != v] if form in test_results.REPORT_FORMATS else []
    if code == 0 and not differing and (outcomes or form in test_results.REPORT_FORMATS):
        return []
    shown = f"differs from the record: {', '.join(differing[:5])}" if differing else " ".join(output.split())[-300:]
    return [("E_NOT_REPRODUCED", f"{ref}: run again now, it exited {int(code)}; {shown}")]


def fresh(project, claim_path, cache=None, running=()):
    """(problems, what could not be run again, notes) of running everything a claim cites. RUNNING names checks
    that are being carried out by the caller at this moment and give their own verdict."""
    project, problems, blocked, notes = Path(project).resolve(), [], [], []
    claim = load_json(claim_path)
    for ref in dict.fromkeys(claim["evidence"]):
        form = (load_json(project / ref).get("results") or {}).get("format")
        if form in running:
            notes.append(f"judged from the record, because this {form} run is the new one: {ref}")
            continue
        try:
            with tempfile.TemporaryDirectory(prefix="uag-again-") as tmp:
                found = run_again(project, claim, ref, cache, tmp)
        except (test_integrity.Blocked, upstreams.Unusable, OSError, subprocess.SubprocessError) as exc:
            blocked.append(("E_TOOL_UNAVAILABLE", f"{ref} could not be run again: {exc}"))
            continue
        problems += found
        if not found:
            notes.append(f"run again now with the same result: {ref}")
    if claim.get("red_evidence"):
        notes.append(f"a record only, which cannot be run again: {claim['red_evidence']}")
    return problems, blocked, notes


def judge(project, claim_path, cache=None, running=()):
    """(ACCEPTED, REJECTED or BLOCKED, problems, summary, notes). ACCEPTED only after a new run of all evidence."""
    verdict, problems, summary = recorded(project, claim_path)
    if verdict != "CONSISTENT":
        return verdict, problems, summary, []
    problems, blocked, notes = fresh(project, claim_path, cache, running)
    return "REJECTED" if problems else "BLOCKED" if blocked else "ACCEPTED", problems + blocked, summary, notes


def check(project, claim_path, cache=None, running=()):
    """Return (verdict, problems, summary), as judge."""
    return judge(project, claim_path, cache, running)[:3]


VERDICTS = {"ACCEPTED": 0, "REJECTED": 1, "BLOCKED": 2, "CONSISTENT": 3}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="action", required=True)
    runner = sub.add_parser("run", help="run a verification command and record evidence")
    runner.add_argument("--project", required=True)
    runner.add_argument("--requirement", required=True)
    runner.add_argument("--out", required=True, help="record name, without extension")
    runner.add_argument("--results", metavar="FORMAT:FILE", help="the machine-readable file the command writes")
    runner.add_argument("command", nargs=argparse.REMAINDER)
    checker = sub.add_parser("check", help="accept or reject a completion claim")
    checker.add_argument("--project", required=True)
    checker.add_argument("claim")
    checker.add_argument("--json", action="store_true")
    how = checker.add_mutually_exclusive_group()
    how.add_argument("--fresh", action="store_true", help="run everything again; this is always done, unless --recorded is given")
    how.add_argument("--recorded", action="store_true", help="only judge the records; this accepts nothing")
    checker.add_argument("--cache", default=os.environ.get("UAG_CACHE"), type=Path, help="the pinned tools, to run the checks again")
    args = parser.parse_args(argv)
    if args.action == "run":
        command = args.command[1:] if args.command[:1] == ["--"] else args.command
        if not command or not re.fullmatch(r"[\w.-]+", args.out):
            parser.error("give a record name of letters, digits, '.', '-' or '_' and a command after --")
        try:
            return run(args.project, args.requirement, args.out, command, args.results)
        except (ValueError, OSError) as exc:
            parser.error(str(exc))
    try:
        if args.recorded:
            verdict, problems, summary = recorded(args.project, args.claim)
            notes = ["historical records only: nothing was run, so nothing is accepted"] if verdict == "CONSISTENT" else []
        else:
            verdict, problems, summary, notes = judge(args.project, args.claim, args.cache)
    except ValueError as exc:
        print(f"UNREADABLE: {exc}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps({"verdict": verdict, "problems": [{"code": c, "detail": d} for c, d in problems],
                          "tests": summary, "notes": notes}, indent=2))
    else:
        claim = load_json(args.claim)
        print(f"{verdict} {claim.get('requirement')}: {claim.get('statement', '')}".rstrip(": "))
        for code, detail in problems:
            print(f"  {code}: {detail}")
        for line in notes:
            print(f"  {line}")
    return VERDICTS[verdict]


if __name__ == "__main__":
    sys.exit(main())
