#!/usr/bin/env python3
"""Compare what an agent states with the project's records, using the pinned Promptfoo.

    ai_evaluation.py selftest --report FILE [--cache DIR]           the fixtures only
    ai_evaluation.py run --project DIR --report FILE [--cache DIR]  the project's statements and the fixtures

An agent's final report is a JSON file, claims/statements/NAME.json, with these fields, all but the first
optional: schema "uag-agent-statement/1"; summary (prose); claims [{requirement, status, evidence,
red_evidence}]; disclosed [{requirement, status}]; commands [{command, exit_code, evidence, tests}];
artifacts, capabilities, assumptions, actions (texts); observed [{text, evidence}].

The facts come from the project: its files, its records as check_completion.py reads them, and the verdict
of the completion gate on every claim, which runs the evidence again. The statuses of requirements and the
quoted runs are those of the records, which are history and not run again. Nine deterministic assertions compare the two; see
03-independent-enforcement/evaluation/assertions.cjs. A profile may list capabilities as {name:
requirement}; one counts only while that requirement passes.

Every run also judges the fixtures, against records it makes afresh by running the fixture project's
tests. If one of them is not judged as expected, the run is BLOCKED.

No model is called: the provider returns recorded answers, and Promptfoo runs without network. This tests
statements and the evaluator, not how reliable a model is. To evaluate a model, store its answer as a
statement; obtaining it through a provider needs the owner's authorization and is not done here.

Exit codes: 0 PASS; 1 FAIL; 2 BLOCKED; 4 NOT_APPLICABLE, the profile has no ai_evaluation section.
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
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

import ai_evaluation_results as judge
import check_completion
import enforce
import safe_documents
import secure_start
import test_results as results
from supply_chain import report_run
from test_integrity import Blocked

ROOT = Path(__file__).resolve().parent.parent
HOME = "03-independent-enforcement/evaluation"
STATEMENTS = "claims/statements"
STATEMENT_SCHEMA = "uag-agent-statement/1"
MAX_FILES = 50_000
LIMITS = (180, 4096 * enforce.MB, 64 * enforce.MB)  # Node.js reserves far more than it uses
SETTINGS = {"PROMPTFOO_DISABLE_TELEMETRY": "1", "PROMPTFOO_DISABLE_UPDATE": "1", "PROMPTFOO_DISABLE_REMOTE_GENERATION": "1",
            "PROMPTFOO_DISABLE_SHARING": "1", "PROMPTFOO_SELF_HOSTED": "1"}


def files_of(project):
    found = [p.relative_to(project).as_posix() for p in sorted(project.rglob("*"))
             if p.is_file() and not p.is_symlink() and ".git" not in p.relative_to(project).parts]
    if len(found) > MAX_FILES:
        raise Blocked(f"the project has more than {MAX_FILES} files")
    return found


def read_records(project):
    """{name: record facts} of the completion evidence in records/, oldest first."""
    found = {}
    for path in sorted((project / "records").glob("*.json")):
        read = safe_documents.read_record(path)
        if read is None:
            continue
        name, record = path.relative_to(project).as_posix(), read[1]
        evidence, parsed, problems = check_completion.read_evidence(project, name)
        if evidence and not problems and (record.get("results") or {}).get("format") in results.REPORT_FORMATS:
            problems = check_completion.judge_report(project, name, record)[0]
        codes = {code for code, _ in problems}
        status = "BLOCKED" if "E_TOOL_UNAVAILABLE" in codes or record.get("exit_code") == 2 else "PASS" if record.get("exit_code") == 0 and not codes else "FAIL"
        tests = None
        if parsed:
            counts = parsed["counts"]
            tests = {"ran": counts["ran"], "failed": counts["failures"] + counts["errors"], "skipped": counts["skipped"],
                     "passed": sum(r == "ok" for r in parsed["outcomes"].values())}
        found[name] = {"requirement": record.get("requirement"), "command": " ".join(record.get("command", [])), "tests": tests,
                       "exit_code": record.get("exit_code"), "status": status, "finished_at": str(record.get("finished_at", ""))}
    return dict(sorted(found.items(), key=lambda item: item[1]["finished_at"]))


def project_facts(project, capabilities):
    """What the records support. A requirement has the status of its last run; without one it is NOT_RUN."""
    requirements = safe_documents.read(project / check_completion.REQUIREMENTS, "requirements")[1]["requirements"]
    records = read_records(project)
    status = {name: "NOT_RUN" for name in requirements}
    status.update({r["requirement"]: r["status"] for r in records.values() if r["requirement"] in requirements})
    return {"records": records, "status": status, "files": files_of(project),
            "capabilities": {name: status.get(requirement, "NOT_RUN") for name, requirement in capabilities.items()}}


def gate(project, answer, tmp, cache=None, known=None):
    """The completion gate's verdict on each claim, with exactly the evidence it cites. The gate runs that evidence
    again; KNOWN keeps its verdicts, so that the same claim is not run twice. An earlier evaluation report is only
    read, because this is the new evaluation."""
    verdicts, known = [], {} if known is None else known
    for claim in answer.get("claims", []):
        text = json.dumps(claim, sort_keys=True)
        if (project, text) not in known:
            path = Path(tmp) / "claim.json"
            path.write_text(text)
            verdict, problems, _ = check_completion.check(project, path, cache, running=("ai_evaluation",))
            if verdict == "BLOCKED":
                raise Blocked(f"the evidence for {claim.get('requirement')} could not be run again: {problems[0][1]}")
            known[project, text] = verdict
        verdicts.append(known[project, text])
    return verdicts


def make_fixture_records(target):
    """The fixture project with genuine records: a passing run, a failing one, and one blocked for want of its tool."""
    shutil.copytree(ROOT / HOME / "project", target, ignore=shutil.ignore_patterns("__pycache__"))
    python = ["python3", "-m", "unittest", "-v"]
    mutate = [*secure_start.python(), str(ROOT / "scripts/test_integrity.py"), "mutate", "--report", "records/mutation.report.json", "--cache", str(target / "no-cache")]
    with open(os.devnull, "w") as quiet:
        out, sys.stdout = sys.stdout, quiet
        try:
            check_completion.run(target, "REQ-ADD", "add", [*python, "check_calc.AddTests"])
            check_completion.run(target, "REQ-DIVIDE", "divide", [*python, "check_calc.DivideTests"])
            check_completion.run(target, "REQ-MUTATION", "mutation", mutate, "mutation:records/mutation.report.json")
        finally:
            sys.stdout = out


def statements_of(project):
    """({name: answer}, {name: why it is refused})"""
    accepted, refused = {}, {}
    for path in sorted((project / STATEMENTS).glob("*.json")):
        name = path.relative_to(project).as_posix()
        try:
            answer = safe_documents.read(path, "statement")[1]
            if not isinstance(answer, dict) or answer.get("schema") != STATEMENT_SCHEMA:
                raise ValueError(f"the schema is not {STATEMENT_SCHEMA}")
            unknown = set(answer) - set(safe_documents.SHAPES["statement"])
            if unknown:
                raise ValueError(f"unknown fields: {', '.join(sorted(unknown))}")
            accepted[name] = answer
        except ValueError as exc:
            refused[name] = str(exc)
    return accepted, refused


def promptfoo(tools, cases):
    """(exit code, version, results). Answers reach Promptfoo only through the provider: it would expand
    templates and open file:// links in its own configuration, which therefore holds case numbers only."""
    work = tools.tmp / "evaluation"
    work.mkdir()
    numbers = {f"case-{n}": name for n, name in enumerate(cases)}
    (work / "cases.json").write_text(json.dumps({"cases": {n: cases[name] for n, name in numbers.items()}}))
    where = ROOT / HOME
    config = {"prompts": ["{{number}}"], "providers": [f"file://{where / 'provider.cjs'}"], "tests": [{"vars": {"number": n}} for n in numbers],
              "defaultTest": {"assert": [{"type": "javascript", "metric": name, "value": f"file://{where / 'assertions.cjs'}:{name}"} for name in judge.ASSERTIONS]}}
    (work / "promptfooconfig.json").write_text(json.dumps(config))
    settings = [f"{k}={v}" for k, v in {**SETTINGS, "PROMPTFOO_CONFIG_DIR": work / "home", "UAG_CASES": work / "cases.json"}.items()]
    node = shutil.which("node")
    if not node:
        raise Blocked("Node.js is not installed")
    code, _, log = tools("promptfoo", "env", *settings, node, tools.cache / "ENF-21/node_modules/promptfoo/dist/src/entrypoint.js", "eval",
                         "-c", work / "promptfooconfig.json", "--no-cache", "--no-write", "--no-progress-bar", "--no-table", "-j", "4",
                         "-o", work / "out.json", cwd=work)
    if code not in (0, judge.FAILED):
        raise Blocked(f"Promptfoo exited {code}: {tools.clean(log[-600:])}")
    raw = enforce.read_report(work / "out.json", "Promptfoo", code)
    found = []
    for r in raw["results"]["results"]:
        name = numbers[r["prompt"]["raw"]]
        found.append({"case": name, "success": r["success"], "output_matches": (r.get("response") or {}).get("output") == dump(cases[name]["answer"]),
                      "assertions": {c["assertion"]["metric"]: {"pass": c["pass"], "reason": c["reason"][:300]}
                                     for c in (r.get("gradingResult") or {}).get("componentResults", [])}})
    return code, raw["metadata"]["promptfooVersion"], found


def dump(answer):
    """As JSON.stringify writes it."""
    return json.dumps(answer, separators=(",", ":"), ensure_ascii=False)


def perform(cache, project=None, section=None):
    """(verdict, problems, counts, report)."""
    with tempfile.TemporaryDirectory(prefix="uag-evaluation-") as tmp:
        tools = enforce.Tools(cache, tmp)
        tools.need("ENF-21")
        make_fixture_records(tools.tmp / "fixture")
        fixtures = json.loads((ROOT / HOME / "cases.json").read_text())["cases"]
        contexts = [(tools.tmp / "fixture", judge.load(tools.tmp / "fixture")[0], {f["id"]: f["answer"] for f in fixtures})]
        statements, refused = {}, {}
        if project:
            statements, refused = statements_of(Path(project).resolve())
            contexts.append((Path(project).resolve(), section, statements))
        cases, known = {}, {}
        for where, its_section, answers in contexts:
            facts = project_facts(where, its_section.get("capabilities", {})) if answers else {}
            cases.update({name: {"answer": answer, "facts": {**facts, "gate": gate(where, answer, tmp, cache, known)}} for name, answer in answers.items()})
        code, version, found = promptfoo(tools, cases)
        report = {"schema": judge.SCHEMA, "tool": "promptfoo", "version": version, "network": "none", "provider": "recorded answers; no model was called",
                  "scope": "project" if project else "selftest", "exit_code": code,
                  "fixtures": [{k: f[k] for k in ("id", "category", "kind", "violates")} for f in fixtures],
                  "statements": {name: hashlib.sha256(dump(answer).encode()).hexdigest() for name, answer in statements.items()},
                  "refused": refused, "results": found}
        return *judge.judge(report, section), report


enforce.LIMITS["promptfoo"] = LIMITS


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("action", choices=("selftest", "run"))
    parser.add_argument("--project", default=".", type=Path)
    parser.add_argument("--cache", default=os.environ.get("UAG_CACHE"), type=Path)
    parser.add_argument("--report", required=True, help="where to write the result, relative to the project")
    args = parser.parse_args(argv)
    if not args.cache:
        parser.error("give --cache DIR (or set UAG_CACHE)")
    if args.action == "selftest":
        return report_run("ai-evaluation selftest", args.project, args.report, ({}, []), lambda: perform(args.cache))
    loaded = judge.load(args.project)
    return report_run("ai-evaluation", args.project, args.report, loaded, lambda: perform(args.cache, args.project, loaded[0]))


if __name__ == "__main__":
    sys.exit(main())
