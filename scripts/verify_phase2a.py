#!/usr/bin/env python3
"""Run the Phase 2A acceptance criteria against the real pinned test tools and record evidence.

    verify_phase2a.py --cache DIR                    every criterion, before anything is committed
    verify_phase2a.py --cache DIR --state committed  the same, after the owner approved a commit
    verify_phase2a.py --cache DIR --only NAME ...    run some checks and write nothing
    verify_phase2a.py --check                        is the stored record still usable? writes nothing

DIR is the cache filled by "upstreams.py fetch". For each language the verifier takes the sample in
examples/test-integrity/ and combines two deliberate faults with it: a weak test suite that passes,
and a broken implementation. The good suite must catch the broken code, the weak suite must miss it,
and mutation testing must expose the weak suite. Every run is the real tool on a throwaway copy, with
no network but loopback.

Phase 0 and Phase 1 keep their own verifiers and evidence, which this script reads and never changes.
It checks them in clean clones of their merges, and repeats on the current files the Phase 1 checks
that still apply. The digest and record logic is Phase 1B's, loaded a second time with this phase's
names, so that file stays as it was merged.

Independent checks run at the same time; the unit tests and the fault injection run after them.

Exit codes: 0 every criterion is PASS; 1 a criterion is FAIL, or with --check the record is not
usable; 2 the run could not start; 3 nothing failed, but something is NOT_RUN, BLOCKED or PARTIAL.

Limits: this verifier lives in the repository it judges and was written by the same agent as the
adapters and samples. It is neither independent nor tamper-proof. The samples are small; they show
that the mechanisms work, not how the tools behave on a large project.
"""
import argparse
import importlib.util
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import agent_instructions
import test_integrity
import test_results
import upstreams
import validate_inventory
import verify_phase0 as vp
import verify_phase1a as p1a
import verify_phase1b as p1b
from verify_phase1a import Context, Steps, pinned_names, registry_entries

ROOT = Path(__file__).resolve().parent.parent
EVIDENCE = "verification/evidence/phase-2a"
RECORD = f"{EVIDENCE}/record.json"
CRITERIA = "verification/acceptance/phase-2a.json"
INTEGRATIONS = "02-testing-and-validation/integrations"
SAMPLES = "examples/test-integrity"
PHASE1_MERGE = "b245f1b73cc9240a49bcc8406fef6225ae592176"
WORK_BRANCH = "phase-2a/test-integrity"
HISTORICAL_FILES = (*p1b.HISTORICAL_FILES, "scripts/verify_phase1b.py", p1b.CRITERIA, p1b.EVIDENCE,
                    upstreams.LOCK, "scripts/context7_lookup.py", "scripts/workflow_profile.py", "scripts/spec_trace.py")
INTEGRATED = {"TEST-07": "stryker-net", "TEST-08": "mutmut", "TEST-09": "stryker-js", "TEST-10": "hypothesis"}
CLAIMS = {"python": "SPLIT-1", "javascript": "PARCEL-1", "dotnet": "FEE-1"}

REQUIRED_CRITERIA = {f"P2A-AC{number:02d}": check for number, check in enumerate((
    "repository_state", "earlier_phases", "phase1_regression", "research_recorded", "upstream_pins",
    "stryker_net", "mutmut", "stryker_js", "hypothesis", "completion_claims", "testing_profile",
    "unavailable_tool", "licensing", "registry_accurate", "unit_tests", "fault_injection",
    "global_config_unchanged"), 1)}
WORDING = (17, "c8c5ae5d06179a83")
REPEATED_CHECKS = ("research_recorded", "registry_accurate")
STAGE_CHECKS = {label: {"RESEARCHED": ["research_recorded"], "PLANNED": ["research_recorded", "testing_profile"],
                        "CONFIGURED": ["upstream_pins"],
                        "INTEGRATED": [folder.replace("-", "_"), "completion_claims", "unavailable_tool"]}
                for label, folder in INTEGRATED.items()}
STAGE_FILES = [f"{EVIDENCE}/registry/{u}-{s}.json" for u, stages in STAGE_CHECKS.items() for s in stages]
# Checks that read the stage evidence, or need the machine to themselves, run one after another at the end.
LAST_CHECKS = ("registry_accurate", "phase1_regression", "unit_tests", "fault_injection", "global_config_unchanged")


# Checks of the repository and of earlier phases

def check_repository_state(ctx):
    root, steps = ctx.root, Steps(ctx)
    remote = vp.run(root, "git", "ls-remote", "origin", timeout=60)
    if remote.returncode != 0:
        raise RuntimeError(f"git ls-remote origin exited {remote.returncode}")
    refs = dict(reversed(line.split("\t")) for line in remote.stdout.splitlines())
    refs = {ref: commit for ref, commit in refs.items() if not ref.startswith("refs/pull/")}
    head, branch = vp.git(root, "rev-parse", "HEAD").strip(), vp.git(root, "branch", "--show-current").strip()
    urls = {vp.git(root, "remote", "get-url", *push, "origin").strip().removesuffix(".git") for push in ([], ["--push"])}
    steps.need(urls == {vp.REMOTE_URL}, f"origin is {sorted(urls)}")
    beyond = vp.git(root, "rev-list", "--all", "HEAD", "--not", PHASE1_MERGE).split()
    approved = {"HEAD": PHASE1_MERGE, "refs/heads/main": PHASE1_MERGE}
    for name, merge in ((vp.WORK_BRANCH, p1a.PHASE0_MERGE), (p1a.WORK_BRANCH, p1b.PHASE1A_MERGE), (p1b.WORK_BRANCH, PHASE1_MERGE)):
        approved[f"refs/heads/{name}"] = vp.git(root, "rev-parse", f"{merge}^2").strip()
    if ctx.state == "pre-commit":
        steps.need(branch == WORK_BRANCH, f"branch is {branch}")
        steps.need(head == PHASE1_MERGE, "HEAD is not the approved Phase 1 merge")
        steps.need(not beyond, f"{len(beyond)} commit(s) beyond the Phase 1 merge; if approved, use --state committed")
        steps.need(vp.git(root, "rev-parse", "main").strip() == PHASE1_MERGE, "local main moved")
        steps.need(refs == approved, "remote refs differ from those at the Phase 1 merge")
    else:
        steps.need(branch in (WORK_BRANCH, "main"), f"branch is {branch}")
        steps.need(vp.is_ancestor(root, PHASE1_MERGE, head), "HEAD does not build on the Phase 1 merge")
        steps.need(bool(beyond) and engine.commit_digest(root, "HEAD") == engine.tree_digest(root),
                   "HEAD does not hold the files being verified")
    return steps.outcome("git ls-remote origin; git rev-list --all HEAD --not <Phase 1 merge>", state=ctx.state,
                         branch=branch, head=head, remote_refs=refs, commits_beyond_phase1=len(beyond))


def run_unit_tests(root):
    """Every test module in a process of its own, several at a time. {module: (exit code, output)}"""
    modules = sorted(p.stem for p in (Path(root) / "tests").glob("test*.py"))

    def one(module):
        done = subprocess.run([sys.executable, "-B", "-m", "unittest", "-v", module], cwd=Path(root) / "tests",
                              capture_output=True, text=True, timeout=600)
        return module, (done.returncode, done.stdout + done.stderr)
    with ThreadPoolExecutor(max_workers=max(2, (os.cpu_count() or 2) // 2)) as pool:
        return dict(pool.map(one, modules))


def judge_unit_runs(root, runs):
    """(status, counts, problems). Each module needs a clean summary of its own; the sum must be all defined tests."""
    total, problems, statuses = Counter(), [], set()
    for module in sorted({p.stem for p in (Path(root) / "tests").glob("test*.py")} | set(runs)):
        code, log = runs.get(module, (None, ""))
        status, counts = vp.parse_unittest(log, code)
        listed = len(re.findall(r"(?:\.\.\. |^)ok$", log, re.M))
        if status == "PASS" and listed != counts["ran"]:
            status = "FAIL"
            problems.append(f"{module}: the summary says {counts['ran']} tests ran, {listed} are listed as ok")
        elif status != "PASS":
            problems.append(f"{module}: {status}, exit code {code}, {counts}")
        statuses.add(status)
        total.update({k: v for k, v in counts.items() if isinstance(v, int)})
    counts = {**total, "modules": len(runs), "defined": vp.defined_tests(Path(root))}
    if counts.get("ran") != counts["defined"]:
        problems.append(f"{counts['defined']} tests are defined but {counts.get('ran')} ran")
    status = "FAIL" if "FAIL" in statuses or counts.get("ran") != counts["defined"] else "PARTIAL" if "PARTIAL" in statuses else "PASS"
    return status, counts, problems


def unit_log(runs):
    return "".join(f"===== {module}: exit code {code}\n{log.rstrip()}\n" for module, (code, log) in sorted(runs.items()))


def read_unit_log(text):
    parts = re.split(r"^===== (\w+): exit code (-?\d+)$\n", text, flags=re.M)[1:]
    return {module: (int(code), log) for module, code, log in zip(parts[::3], parts[1::3], parts[2::3])}


def check_unit_tests(ctx):
    runs = run_unit_tests(ctx.root)
    status, counts, problems = judge_unit_runs(ctx.root, runs)
    return {"status": status, "command": "python3 -m unittest -v MODULE, for every module in tests/", "log": unit_log(runs),
            "exit_code": 0 if status == "PASS" else 1, "details": {"counts": counts, **({"problems": problems} if problems else {})}}


def check_earlier_phases(ctx):
    root, steps, counts = ctx.root, Steps(ctx), {}
    cases = (("0", p1a.PHASE0_MERGE, 0, "EVIDENCE CURRENT AND PASSING"),
             ("1a", p1b.PHASE1A_MERGE, 3, "not passed: P1A-AC19 fresh_session NOT_RUN"),
             ("1b", PHASE1_MERGE, 3, "not passed: P1B-AC28 fresh_session NOT_RUN"))
    for phase, merge, code, text in cases:
        clone = ctx.tmp / f"phase{phase}-clone"
        vp.git(root, "clone", "--quiet", "--no-checkout", str(root), str(clone))
        vp.git(clone, "checkout", "--quiet", "--detach", merge)
        steps.command(f"python3 scripts/verify_phase{phase}.py --check (clean clone of the merge {merge[:7]})",
                      vp.run(clone, sys.executable, "-B", f"scripts/verify_phase{phase}.py", "--check"), code, text)
    status, counts, problems = judge_unit_runs(clone, run_unit_tests(clone))
    steps.need(status == "PASS", f"unit tests of the Phase 1 merge: {status} {problems}")
    steps.command("git diff --quiet <Phase 1 merge> -- verifiers, criteria, evidence and lock of Phases 0 and 1",
                  vp.run(root, "git", "diff", "--quiet", PHASE1_MERGE, "--", *HISTORICAL_FILES), 0)
    added = vp.git(root, "ls-files", "--others", "--", vp.EVIDENCE, p1a.EVIDENCE, p1b.EVIDENCE).split()
    steps.need(not added, f"files added to the evidence of an earlier phase: {added}")
    return steps.outcome("verify each earlier merge in a clean clone; compare its verifiers and evidence", phase1_tests=counts)


# Phase 1 checks that still apply, unmodified, on the current files.
REGRESSION = {name: p1b.CHECKS[name] for name in (
    "research_recorded", "upstream_pins", "spec_kit_workflow", "gsd_core_workflow", "gsd_core_recovery",
    "openspec_workflow", "workflow_profile", "missing_upstream", "offline_exposure", "install_uninstall", "licensing",
    "superpowers_plugin", "completion_gate", "agent_instructions", "agent_compatibility", "claude_code_loading",
    "context7_failure", "context7_exposure", "phase0_guarantees")}
REGRESSION_NOT_APPLICABLE = {
    "repository_state": "names the Phase 1B branch; replaced by this phase's own",
    "phase1a_baseline": "part of earlier_phases", "phase0_baseline": "part of earlier_phases",
    "registry_accurate": "allows no Phase 2 integration; replaced by this phase's own",
    "context7_lookup": "asks a hosted service; the script is unchanged since the merge, see earlier_phases",
    "unit_tests": "a criterion of its own", "fault_injection": "a criterion of its own",
    "global_config_unchanged": "a criterion of its own", "fresh_session": "the owner's manual check of Phase 1",
}


def check_phase1_regression(ctx):
    steps = Steps(ctx)

    def one(name):
        own = Context(ctx.root, ctx.cache, ctx.scratch(name), ctx.state)
        return name, vp.run_criteria([{"id": "", "task": "", "check": name, "description": ""}],
                                     {name: lambda _root: REGRESSION[name](own)}, ctx.root)[0]
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = dict(pool.map(one, REGRESSION))
    for name, result in results.items():
        steps.need(result["status"] == "PASS", f"{name} is {result['status']}: {result['details'].get('problems')}")
    steps.need(set(REGRESSION) | set(REGRESSION_NOT_APPLICABLE) == set(p1b.CHECKS), "a Phase 1 check is not accounted for")
    return steps.outcome("the unmodified checks of verify_phase1b.py on the current files",
                         checks={name: r["status"] for name, r in results.items()}, not_applicable=REGRESSION_NOT_APPLICABLE)


# Checks of the pins and documents

def check_research_recorded(ctx):
    steps, lock, entries = Steps(ctx), upstreams.load_lock(ctx.root, "testing"), registry_entries(ctx.root)
    for label, folder in INTEGRATED.items():
        entry, pin = entries[label], lock["upstreams"][label]
        for field in validate_inventory.ASSESSMENT_FIELDS:
            steps.need(re.match(r"\d{4}-\d\d-\d\d[,: ].{10,}", entry.get("assessment", {}).get(field, "")),
                       f"{label}: no dated finding for {field}")
        steps.need(all(n in (entry.get("version_pin") or "") for n in pinned_names(pin)),
                   f"{label}: version_pin differs from the lock")
        readme = (ctx.root / INTEGRATIONS / folder / "README.md").read_text(encoding="utf-8")
        for text in (pin["url"], *pinned_names(pin), pin["license_holder"], "| License |", "| Platform |", "| Network |"):
            steps.need(text in readme, f"{INTEGRATIONS}/{folder}/README.md does not state {text!r}")
    return steps.outcome("compare the registry findings and integration READMEs with upstreams.lock.json",
                         fields=len(validate_inventory.ASSESSMENT_FIELDS), entries=sorted(INTEGRATED))


ALTER = {"TEST-07": "tool/tools/net10.0/any/Stryker.CLI.dll", "TEST-08": "venv/lib/python*/site-packages/mutmut/stats.py",
         "TEST-09": "node_modules/@stryker-mutator/core/bin/stryker.js",
         "TEST-10": "venv/lib/python*/site-packages/hypothesis/core.py"}


def altered_copy(cache, label, target):
    """A cache entry with one pinned file changed. Everything beside that file is a link, not a copy."""
    source = next((cache / label).glob(ALTER[label]))
    here = target / label
    here.mkdir(parents=True)
    for part in source.relative_to(cache / label).parts[:-1]:
        origin = cache / label / here.relative_to(target / label)
        for entry in origin.iterdir():
            if entry.name != part:
                (here / entry.name).symlink_to(entry)
        here = here / part
        here.mkdir()
    for entry in source.parent.iterdir():
        if entry != source:
            (here / entry.name).symlink_to(entry)
    (here / source.name).write_bytes(source.read_bytes() + b"\naltered by the verifier\n")


def check_upstream_pins(ctx):
    steps, lock = Steps(ctx), upstreams.load_lock(ctx.root, "testing")
    steps.script("upstreams", "verify", "--cache", ctx.cache, *INTEGRATED)
    package_lock = validate_inventory.load(ctx.root / INTEGRATIONS / "stryker-js/runtime/package-lock.json")
    scripts = [name for name, meta in package_lock["packages"].items() if meta.get("hasInstallScript")]
    steps.need(not scripts, f"locked npm packages with install scripts: {scripts}")
    direct = package_lock["packages"][""]["dependencies"]
    steps.need(all(re.fullmatch(r"\d+\.\d+\.\d+", v) for v in direct.values()), f"npm versions are not exact: {direct}")
    wheels = {label: len(upstreams.pinned_wheels(ctx.root, lock["upstreams"][label])) for label in ("TEST-08", "TEST-10")}
    nuget = upstreams.locked_nuget(ctx.root, lock["upstreams"]["TEST-07"])
    steps.need(len(nuget) > 5 and all(nuget.values()), "packages.lock.json pins no NuGet hashes")
    negatives = {}
    for label in INTEGRATED:
        base = ctx.scratch(f"altered-{label}")
        removed = upstreams.verify(base, [label], lock, ctx.root)[label]
        steps.need(any(p.startswith("MISSING") for p in removed), f"{label}: a removed upstream was not reported")
        altered_copy(ctx.cache, label, base)
        found = upstreams.verify(base, [label], lock, ctx.root)[label]
        steps.need(len(found) == 1 and found[0].startswith("ALTERED"), f"{label}: one altered file gave {found}")
        negatives[label] = {"removed": removed[:1], "altered": found}
    return steps.outcome("upstreams.py verify on the real cache, then on removed and altered copies of each",
                         pins={k: pinned_names(v) for k, v in lock["upstreams"].items()}, wheels=wheels,
                         npm_packages=len(package_lock["packages"]) - 1, nuget_packages=len(nuget), negatives=negatives)


# Demonstrations with the real tools

def project(ctx, language, *variants):
    """A copy of a sample with deliberate faults from examples/test-integrity/variants laid over it."""
    copy = ctx.tmp / "-".join(("sample", language, *variants))
    if not copy.exists():
        shutil.copytree(ctx.root / SAMPLES / language, copy, ignore=shutil.ignore_patterns("records", "claims", "__pycache__"))
        for variant in variants:
            shutil.copytree(ctx.root / SAMPLES / "variants" / language / variant, copy, dirs_exist_ok=True)
    return copy


def tool(ctx, steps, action, copy, expected, *contains, name=None, seed=0, cache=None):
    """Run test_integrity.py; return its report's text."""
    report = f"records/{name or action}.out"
    extra = ["--seed", str(seed)] if action == "properties" else []
    steps.script("test_integrity", action, "--project", copy, "--cache", cache or ctx.cache, "--report", report, *extra,
                 expected=expected, contains=contains)
    path = copy / report
    return path.read_text(encoding="utf-8") if path.is_file() else ""


# What each demonstration must show. defect is the test the broken implementation fails; survivors are
# mutants that only the weak suite lets through.
EXPECTED = {
    "dotnet": {"defect": "LateFees.Tests.LateFeeTests.Nothing_is_due_within_three_days",
               "survivors": ("'daysLate <= GraceDays' -> 'daysLate < GraceDays'", "'daysLate - GraceDays' -> 'daysLate + GraceDays'"),
               "counts": {"survived": 1, "reviewed_equivalent": 1, "timeout": 0}},
    "python": {"defect": "tests.test_splitbill::test_shares_add_up_to_the_total",
               "survivors": ("'return [base - 1] * extra", "'return [base + 2] * extra"),
               "counts": {"survived": 0, "reviewed_equivalent": 0, "timeout": 0}},
    "javascript": {"defect": "opens another parcel for a single extra gram",
                   "survivors": ("'parcels += 1' -> 'parcels -= 1'", "'left > 0' -> 'left >= 0'"),
                   "counts": {"survived": 0, "timeout": 2, "reviewed_timeout": 2}},
}


def confirm_timeouts(ctx, steps, policy):
    """Each mutant reviewed as a timeout, run without Stryker, one required test at a time. At least one
    test must never finish, and none may fail: a mutant that an assertion can catch needs no review."""
    source = ctx.root / SAMPLES / "javascript"
    titles = validate_inventory.load(source / "requirements.json")["requirements"][CLAIMS["javascript"]]["required_tests"]
    reviews = [r for r in policy["reviewed"] if r["as"] == "timeout"]
    jobs = []
    for number, review in enumerate([None, *reviews]):
        run = test_integrity.Run(source, ctx.cache, ctx.scratch(f"timeout-{number}"))
        mocha = test_integrity.node_env(run) / "mocha/bin/mocha.js"
        if review:
            text = (run.work / review["file"]).read_text(encoding="utf-8")
            if text.count(review["original"]) != 1:
                raise RuntimeError(f"{review['original']!r} is not unique in {review['file']}")
            p1b.replace(run.work / review["file"], review["original"], review["replacement"])
        jobs += [(number, title, run, mocha) for title in titles]

    def one(job):
        number, title, run, mocha = job
        done = subprocess.run(["timeout", "-s", "KILL", "15", *run.prefix, "node", str(mocha), "--fgrep", title],
                              cwd=run.work, env=run.env, capture_output=True, timeout=60)
        return number, {0: "passes", 137: "never finishes", -9: "never finishes"}.get(done.returncode, "fails")
    seen = {number: Counter() for number in range(len(reviews) + 1)}
    with ThreadPoolExecutor(max_workers=4) as pool:
        for number, outcome in pool.map(one, jobs):
            seen[number][outcome] += 1
    steps.need(seen[0] == {"passes": len(titles)}, f"the unchanged sample did not finish in time: {dict(seen[0])}")
    for number, review in enumerate(reviews, 1):
        steps.need(seen[number]["never finishes"] and not seen[number]["fails"],
                   f"{review['original']!r} -> {review['replacement']!r} is no proven timeout: {dict(seen[number])}")
    return {"unchanged" if not n else f"{reviews[n - 1]['original']!r} -> {reviews[n - 1]['replacement']!r}": dict(c) for n, c in seen.items()}


def mutation_demo(ctx, language):
    steps, wanted = Steps(ctx), EXPECTED[language]
    policy = test_integrity.load_testing(ctx.root / SAMPLES / language)[0]["mutation"]
    good, weak = project(ctx, language), project(ctx, language, "weak")
    broken, missed = project(ctx, language, "broken"), project(ctx, language, "broken", "weak")
    jobs = {
        "good suite": lambda: tool(ctx, steps, "tests", good, 0, "PASS tests"),
        "good suite, mutated": lambda: tool(ctx, steps, "mutate", good, 0, "PASS mutate"),
        "weak suite": lambda: tool(ctx, steps, "tests", weak, 0, "PASS tests"),
        "weak suite, mutated": lambda: tool(ctx, steps, "mutate", weak, 1, "FAIL mutate", "E_MUTANT_SURVIVED", *wanted["survivors"]),
        "good suite, broken code": lambda: tool(ctx, steps, "tests", broken, 1, "FAIL tests", "E_TEST_FAILED", wanted["defect"]),
        "weak suite, broken code": lambda: tool(ctx, steps, "tests", missed, 0, "PASS tests"),
    }
    with ThreadPoolExecutor(max_workers=3) as pool:
        reports = dict(zip(jobs, pool.map(lambda job: job(), jobs.values())))
    shown = {}
    for name in ("good suite, mutated", "weak suite, mutated"):
        report = json.loads(reports[name])
        steps.need(report.get("network") == "loopback only", f"{name}: the tool ran with network access")
        steps.need(report.get("tool_exit_code") == 0, f"{name}: the tool itself exited {report.get('tool_exit_code')}")
        verdict, problems, counts = test_results.judge_mutation(report, policy)
        shown[name] = {"verdict": verdict, "counts": counts, "problems": [f"{c}: {d}" for c, d in problems]}
    counts = shown["good suite, mutated"]["counts"]
    steps.need(counts["killed"] >= policy["min_mutants"], f"only {counts['killed']} mutants were killed")
    for state, number in wanted["counts"].items():
        steps.need(counts[state] == number, f"good suite: {state} is {counts[state]}, expected {number}")
    form = test_integrity.LANGUAGES[language]["tests"]
    tests = {name: test_results.read_tests(form, reports[name])["counts"] for name in reports if "mutated" not in name}
    confirmed = {"timeouts_confirmed": confirm_timeouts(ctx, steps, policy)} if language == "javascript" else {}
    return steps.outcome(f"scripts/test_integrity.py tests and mutate on {SAMPLES}/{language} and its weak and broken variants",
                         tests=tests, mutation=shown, **confirmed)


BROKEN_PROPERTY = "tests/test_splitbill.py::test_shares_add_up_to_the_total"


def check_hypothesis(ctx):
    steps = Steps(ctx)
    good, broken, missed = project(ctx, "python"), project(ctx, "python", "broken"), project(ctx, "python", "broken", "weak")
    report = json.loads(tool(ctx, steps, "properties", good, 0, "PASS properties"))
    steps.need(report["network"] == "loopback only", "Hypothesis ran with network access")
    examples = {name: p["passed"] for name, p in report["properties"].items()}
    found = {}
    for name, seed in (("seed 0", 0), ("seed 0 again", 0), ("seed 1", 1), ("seed 2", 2)):
        text = tool(ctx, steps, "properties", broken, 1, "FAIL properties", f"E_PROPERTY_FAILED: {BROKEN_PROPERTY}", name=name.replace(" ", "-"), seed=seed)
        found[name] = json.loads(text)["properties"]
    steps.need(found["seed 0"] == found["seed 0 again"], "the same seed gave a different result")
    failing = {name: p[BROKEN_PROPERTY]["counterexample"] for name, p in found.items()}
    steps.need(all("total=1," in str(e) and "people=2," in str(e) for e in failing.values()),
               f"the failing examples were not reduced to one cent between two people: {failing}")
    # The decorator Hypothesis prints replays the one failing example, without searching again.
    decorator = found["seed 0"][BROKEN_PROPERTY]["reproduce"]
    steps.need(re.fullmatch(r"@reproduce_failure\('6\.179\.0', b'[\w+/=]+'\)", str(decorator)), f"no usable decorator: {decorator}")
    for name, base, text in (("replayed on broken code", broken, "assert 0 == 1"), ("replayed on good code", good, "DidNotReproduce")):
        copy = ctx.tmp / name.replace(" ", "-")
        shutil.copytree(base, copy, ignore=shutil.ignore_patterns("records"))
        p1b.replace(copy / "tests/test_splitbill.py", "@given(totals, groups)\ndef test_shares_add",
                    f"@{decorator[1:]}\n@given(totals, groups)\ndef test_shares_add")
        p1b.replace(copy / "tests/test_splitbill.py", "from hypothesis import given", "from hypothesis import given, reproduce_failure")
        replayed = json.loads(tool(ctx, steps, "properties", copy, 1, text))["properties"][BROKEN_PROPERTY]
        steps.need(replayed["passed"] <= 1, f"{name}: Hypothesis searched instead of replaying")
        failing[name] = text
    # Properties that compare the code with itself accept the broken code; the mutmut check exposes them.
    tool(ctx, steps, "properties", missed, 0, "PASS properties")
    return steps.outcome(f"scripts/test_integrity.py properties on {SAMPLES}/python and its variants, with several seeds",
                         examples=examples, counterexamples=failing, reproduce=decorator)


def check_completion_claims(ctx):
    steps, codes = Steps(ctx), {}
    for language, claim in CLAIMS.items():
        folder = ctx.root / SAMPLES / language
        steps.script("check_completion", "check", "--project", folder, folder / f"claims/{claim}.json", contains=["ACCEPTED"])

    def fresh(name, copy, actions, cache, expected):
        """Record real runs through the gate in a copy, then claim completion."""
        claim, form = CLAIMS["python"], {"tests": "pytest-junit", "properties": "properties", "mutate": "mutation"}
        for action in actions:
            command = [sys.executable, "-B", str(ctx.root / "scripts/check_completion.py"), "run", "--project", str(copy),
                       "--requirement", claim, "--out", action, "--results", f"{form[action]}:records/{action}.out", "--",
                       "python3", str(ctx.root / "scripts/test_integrity.py"), action, "--report", f"records/{action}.out"]
            subprocess.run(command, env={**os.environ, "UAG_CACHE": str(cache)}, capture_output=True, text=True, timeout=600)
        (copy / "claims").mkdir(exist_ok=True)
        path = copy / "claims/new.json"
        path.write_text(json.dumps({"requirement": claim, "status": "complete", "statement": name,
                                    "evidence": [f"records/{action}.json" for action in actions]}))
        answer = json.loads(steps.script("check_completion", "check", "--project", copy, path, "--json",
                                         expected=1 if expected else 0))
        codes[name] = sorted({p["code"] for p in answer["problems"]})
        steps.need(set(codes[name]) >= expected and bool(codes[name]) == bool(expected), f"{name}: {codes[name]}, expected {sorted(expected)}")
    every = ("tests", "properties", "mutate")
    cases = (("good code and suite", project(ctx, "python"), every, ctx.cache, set()),
             ("broken code", project(ctx, "python", "broken"), every, ctx.cache,
              {"E_COMMAND_FAILED", "E_PROPERTY_FAILED", "E_TESTS_NOT_RUN", "E_TOOL_FAILED"}),
             ("weak suite", project(ctx, "python", "weak"), every, ctx.cache, {"E_COMMAND_FAILED", "E_MUTANT_SURVIVED"}),
             ("no mutation evidence", ctx.tmp / "partial", every[:2], ctx.cache, {"E_CHECK_MISSING"}),
             ("tools not installed", ctx.tmp / "absent", every, ctx.tmp / "no-cache", {"E_TOOL_UNAVAILABLE"}))
    for name in ("partial", "absent"):
        shutil.copytree(project(ctx, "python"), ctx.tmp / name)
    with ThreadPoolExecutor(max_workers=3) as pool:
        list(pool.map(lambda case: fresh(*case), cases))
    return steps.outcome("scripts/check_completion.py on the recorded claims, then on claims from fresh real runs", rejected=codes)


def check_testing_profile(ctx):
    steps, rejected = Steps(ctx), {}
    for language in CLAIMS:
        steps.script("test_integrity", "profile", "--project", ctx.root / SAMPLES / language, "--cache", ctx.cache, contains=["VALID"])

    def reject(name, language, change, code, cache=None):
        copy = ctx.scratch(f"profile-{re.sub(r'\W+', '-', name)}") / language
        shutil.copytree(ctx.root / SAMPLES / language, copy)
        profile = json.loads((copy / "uag-profile.json").read_text())
        profile["testing"].update(change)
        (copy / "uag-profile.json").write_text(json.dumps(profile))
        steps.script("test_integrity", "profile", "--project", copy, *(["--cache", cache] if cache else []), expected=1, contains=[code])
        rejected[name] = code
    reject("Mutmut for .NET", "dotnet", {"tools": ["mutmut"]}, "E_INCOMPATIBLE_TOOL")
    reject("Hypothesis for JavaScript", "javascript", {"tools": ["hypothesis"]}, "E_INCOMPATIBLE_TOOL")
    reject("StrykerJS for Python", "python", {"tools": ["stryker-js"]}, "E_INCOMPATIBLE_TOOL")
    reject("a language the project lacks", "python", {"languages": ["python", "dotnet"]}, "E_LANGUAGE_ABSENT")
    reject("a tool that is not installed", "python", {}, "E_MISSING_DEPENDENCY", ctx.scratch("empty-cache"))
    copy = ctx.scratch("profile-none") / "python"
    shutil.copytree(ctx.root / SAMPLES / "python", copy)
    profile = json.loads((copy / "uag-profile.json").read_text())
    profile["testing"]["tools"] = []
    (copy / "uag-profile.json").write_text(json.dumps(profile))
    steps.script("test_integrity", "profile", "--project", copy, contains=["VALID: python; tools: none"])
    return steps.outcome("scripts/test_integrity.py profile on the samples and on unsuitable selections", rejected=rejected)


def check_unavailable_tool(ctx):
    """A tool that is absent or altered gives BLOCKED and exit code 2, never a result."""
    steps, empty = Steps(ctx), ctx.scratch("empty-cache")
    cases = (("TEST-07", "dotnet", "mutate"), ("TEST-08", "python", "mutate"), ("TEST-09", "javascript", "mutate"),
             ("TEST-10", "python", "properties"))
    for label, language, action in cases:
        copy = project(ctx, language)
        for state in ("absent", "altered"):
            cache = empty if state == "absent" else ctx.scratch(f"altered-{label}")
            if state == "altered":
                altered_copy(ctx.cache, label, cache)
            text = tool(ctx, steps, action, copy, 2, f"BLOCKED {action}", "E_TOOL_UNAVAILABLE", label, name=f"{label}-{state}", cache=cache)
            steps.need("blocked" in json.loads(text), f"{label} {state}: the report does not say it was blocked")
    return steps.outcome("scripts/test_integrity.py with each tool absent and with one of its files altered")


# License identifiers found on 2026-12-28 in the locked dependencies. A new one needs a review.
REVIEWED_LICENSES = {"MIT", "Apache-2.0", "ISC", "BSD-2-Clause", "BSD-3-Clause", "BlueOak-1.0.0", "0BSD", "PSF-2.0",
                     "MPL-2.0", "CC-BY-4.0", "Python-2.0", "Apache-2.0 OR BSD-2-Clause"}
LICENSE_FILES = {"TEST-07": ("tool/LICENSE", "Apache License"),
                 "TEST-08": ("venv/lib/python*/site-packages/mutmut-3.10.0.dist-info/licenses/LICENSE", "Redistribution and use in source"),
                 "TEST-09": ("node_modules/@stryker-mutator/core/LICENSE", "Apache License"),
                 "TEST-10": ("venv/lib/python*/site-packages/hypothesis-6.179.0.dist-info/licenses/LICENSE.txt", "Mozilla Public License")}
# The Apache license text names no holder, so the package metadata does.
HOLDER_FILES = {"TEST-07": "tool/dotnet-stryker.nuspec", "TEST-09": "node_modules/@stryker-mutator/core/package.json"}


def check_licensing(ctx):
    steps, lock = Steps(ctx), upstreams.load_lock(ctx.root, "testing")
    notices = (ctx.root / "THIRD_PARTY_NOTICES.md").read_text(encoding="utf-8")
    entries = registry_entries(ctx.root)
    for label, entry in lock["upstreams"].items():
        base, (pattern, text) = ctx.cache / label, LICENSE_FILES[label]
        license_text = next(base.glob(pattern)).read_text(encoding="utf-8-sig")
        steps.need(text in license_text, f"{label}: the license file is not the recorded {entry['license']}")
        holder = (base / HOLDER_FILES[label]).read_text(encoding="utf-8-sig") if label in HOLDER_FILES else license_text
        steps.need(entry["license_holder"] in holder, f"{label}: the package names another holder")
        steps.need((entries[label]["license_status"], entries[label]["license_spdx"]) == ("REVIEWED", entry["license"]),
                   f"{label}: the registry does not record the reviewed license")
        for needed in (entry["license_holder"], *pinned_names(entry)):
            steps.need(needed in notices, f"THIRD_PARTY_NOTICES.md does not state {needed!r}")
    sdk = (ctx.cache / "TEST-07/sdk/LICENSE.txt").read_text(encoding="utf-8")
    steps.need("The MIT License (MIT)" in sdk and lock["upstreams"]["TEST-07"]["sdk"]["license_holder"] in sdk
               and lock["upstreams"]["TEST-07"]["sdk"]["version"] in notices, "the .NET SDK license is not as recorded")
    packages = validate_inventory.load(ctx.root / INTEGRATIONS / "stryker-js/runtime/package-lock.json")["packages"]
    declared = Counter(str(meta.get("license")) for name, meta in packages.items() if name)
    steps.need(set(declared) <= REVIEWED_LICENSES, f"unreviewed npm licenses: {sorted(set(declared) - REVIEWED_LICENSES)}")
    steps.script("upstreams", "vendored", "--cache", ctx.cache, contains=["NO UPSTREAM FILE IS COPIED"])
    planted = ctx.scratch("planted-copy")
    vp.git(planted, "init", "--quiet")
    source = next((ctx.cache / "TEST-10").glob("venv/lib/python*/site-packages/hypothesis/core.py"))
    (planted / "core.py").write_bytes(source.read_bytes())
    found = upstreams.vendored(ctx.cache, lock, planted)
    steps.need(any(p.startswith("COPIED: core.py is TEST-10") for p in found), "a copied Hypothesis file was not reported")
    return steps.outcome("compare licenses and notices with the pins; upstreams.py vendored", npm_licenses=dict(declared), planted_copy=found)


def check_registry_accurate(ctx):
    steps, lock, entries = Steps(ctx), upstreams.load_lock(ctx.root, "testing"), registry_entries(ctx.root)
    steps.script("validate_inventory", contains=["VALID: 21 repositories"])
    merged = {e["id"]: e for e in json.loads(vp.git(ctx.root, "show", f"{PHASE1_MERGE}:{vp.REGISTRY}"))["repositories"]}
    for label, entry in entries.items():
        if label in INTEGRATED:
            claim = tuple(entry.get(f) for f in ("integration_status", "verification_status"))
            steps.need(claim == ("INTEGRATED", "NOT_RUN"), f"{label}: Phase 2A may claim INTEGRATED and NOT_RUN, not {claim}")
            steps.need(entry["evidence"] == [f for f in STAGE_FILES if f"/{label}-" in f], f"{label}: cites other evidence")
            steps.need(all(n in (entry["version_pin"] or "") for n in pinned_names(lock["upstreams"][label])),
                       f"{label}: version_pin differs from the lock")
        else:
            steps.need(entry == merged[label], f"{label}: not part of Phase 2A, but its entry changed since the Phase 1 merge")
    return steps.outcome("python3 scripts/validate_inventory.py; compare the entries with the Phase 2A scope",
                         statuses=dict(Counter(e["integration_status"] for e in entries.values())))


def check_fault_injection(ctx):
    return p1b.check_fault_injection(ctx.root)


def global_state():
    """Phase 1B's list, plus the places the .NET SDK, NuGet and the test tools write to by default."""
    state = p1b.global_state()
    for name in (".dotnet", ".nuget", ".nuget/packages", ".local/share/NuGet", ".templateengine", ".hypothesis",
                 ".stryker-tmp", ".config/NuGet"):
        path = Path.home() / name
        state[f"~/{name}"] = sorted(p.name for p in path.iterdir()) if path.is_dir() else "absent"
    return state


def check_global_config_unchanged(ctx):
    steps = Steps(ctx)
    if ctx.global_before is None:
        raise RuntimeError("nothing was recorded before the run")
    after = global_state()
    for name in sorted(set(after) | set(ctx.global_before)):
        steps.need(after.get(name) == ctx.global_before.get(name), f"changed during the run: {name}")
    return steps.outcome("compare configuration outside the repository before and after this run", compared=sorted(after))


CHECKS = {
    "repository_state": check_repository_state,
    "earlier_phases": check_earlier_phases,
    "phase1_regression": check_phase1_regression,
    "research_recorded": check_research_recorded,
    "upstream_pins": check_upstream_pins,
    "stryker_net": lambda ctx: mutation_demo(ctx, "dotnet"),
    "mutmut": lambda ctx: mutation_demo(ctx, "python"),
    "stryker_js": lambda ctx: mutation_demo(ctx, "javascript"),
    "hypothesis": check_hypothesis,
    "completion_claims": check_completion_claims,
    "testing_profile": check_testing_profile,
    "unavailable_tool": check_unavailable_tool,
    "licensing": check_licensing,
    "registry_accurate": check_registry_accurate,
    "unit_tests": check_unit_tests,
    "fault_injection": check_fault_injection,
    "global_config_unchanged": check_global_config_unchanged,
}


# Running and recording

def load_engine():
    """A second instance of verify_phase1b.py whose record functions work on this phase's files."""
    spec = importlib.util.spec_from_file_location("uag_phase2a_engine", ROOT / "scripts/verify_phase1b.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.EVIDENCE, module.RECORD, module.CRITERIA = EVIDENCE, RECORD, CRITERIA
    module.REQUIRED_CRITERIA, module.WORDING, module.CHECKS = REQUIRED_CRITERIA, WORDING, CHECKS
    module.MANUAL_CHECK, module.REPEATED_CHECKS = None, REPEATED_CHECKS
    module.REQUIRED_ARTIFACTS = {*STAGE_FILES, *(f"{EVIDENCE}/logs/{name}.log" for name in ("unit_tests", "fault_injection"))}
    judge_other = module.result_problems

    def result_problems(ctx, result):
        if result["check"] != "unit_tests" or result["status"] != "PASS":
            return judge_other(ctx, result)
        path = ctx.root / EVIDENCE / "logs/unit_tests.log"
        runs = read_unit_log(path.read_text(encoding="utf-8")) if path.is_file() else {}
        status, counts, _ = judge_unit_runs(ctx.root, runs)
        supported = status == "PASS" and result["exit_code"] == 0 and counts == result["details"].get("counts")
        return [] if supported else [f"{result['requirement_id']}: the log does not support the recorded result"]
    module.result_problems = result_problems
    return module


engine = load_engine()


def write_stage_evidence(ctx, results, digest):
    by_check = {r["check"]: r for r in results}
    lock, head = upstreams.load_lock(ctx.root, "testing"), vp.git(ctx.root, "rev-parse", "HEAD").strip()
    for label, stages in STAGE_CHECKS.items():
        for stage, names in stages.items():
            used = [by_check[n] for n in names if n in by_check]
            statuses = [r["status"] for r in used] if len(used) == len(names) else ["NOT_RUN"]
            status = next((s for s in ("FAIL", "BLOCKED", "NOT_RUN", "PARTIAL") if s in statuses), "PASS")
            evidence = {
                "subject": label, "supports": stage,
                "command": f"python3 scripts/verify_phase2a.py --cache DIR --only {' '.join(names)}",
                "commit": head, "tree_digest": digest, "timestamp": vp.now(),
                "exit_code": {"PASS": 0, "FAIL": 1}.get(status, 3), "status": status,
                "version": pinned_names(lock["upstreams"][label]),
                "checks": {r["requirement_id"]: r["status"] for r in used},
                "scope": f"The files with this tree digest, built on this commit. Details are in {RECORD}.",
                "limitations": "Written by the verifier in this repository, which shares an author with the code.",
            }
            path = ctx.root / EVIDENCE / "registry" / f"{label}-{stage}.json"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")


def run_all(root, cache, tmp, state, criteria, digest, before):
    """Results in the order of the criteria. Each check has a scratch directory of its own."""
    def one(criterion):
        ctx = Context(root, cache, Path(tmp) / criterion["check"], state)
        ctx.tmp.mkdir()
        ctx.global_before = before
        check = CHECKS.get(criterion["check"])
        result = vp.run_criteria([criterion], {criterion["check"]: (lambda _root: check(ctx)) if check else None}, root)[0]
        shutil.rmtree(ctx.tmp, ignore_errors=True)
        result = json.loads(ctx.redact(json.dumps({**result, "finished_at": vp.now()})))
        print(f"{result['status']:8} {result['requirement_id']}  {result['check']}", flush=True)
        return result
    first = [c for c in criteria if c["check"] not in LAST_CHECKS]
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(one, first))
    if digest:
        write_stage_evidence(Context(root), results, digest)
    results += [one(c) for name in LAST_CHECKS for c in criteria if c["check"] == name]
    return sorted(results, key=lambda r: r["requirement_id"])


def verify(root, cache, state="pre-commit"):
    root = Path(root)
    shutil.rmtree(root / EVIDENCE, ignore_errors=True)  # a run that dies must not leave an earlier pass
    criteria = validate_inventory.load(root / CRITERIA)["criteria"]
    digest, started = engine.tree_digest(root), vp.now()
    with tempfile.TemporaryDirectory(prefix="uag-phase2a-") as tmp:
        results = run_all(root, cache, tmp, state, criteria, digest, global_state())
    changed = engine.criteria_problems(criteria)
    if engine.tree_digest(root) != digest:
        changed.append("files changed while verification ran")
    if changed:
        results[0]["status"] = "FAIL"
        results[0]["details"].setdefault("problems", []).extend(changed)
    logs = root / EVIDENCE / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    for result in results:
        log = result.pop("log", None)
        if log is not None:
            cleaned = vp.clean_log(root, log)
            leaks = sorted({kind for kind, _ in vp.scan_text(cleaned)})
            if leaks:
                cleaned = f"[withheld: output matched {', '.join(leaks)}]\n"
                result["status"] = "FAIL"
                result["details"].setdefault("problems", []).append(f"log contains: {', '.join(leaks)}")
            (logs / f"{result['check']}.log").write_text(cleaned, encoding="utf-8")
            result["artifact"] = f"{EVIDENCE}/logs/{result['check']}.log"
        found = sorted({kind for kind, _ in vp.scan_text(json.dumps(result, indent=2))})
        if found:
            result.update(status="FAIL", details={"problems": [f"details withheld: matched {', '.join(found)}"]})
    record = {
        "schema_version": 1, "phase": "2A", "generator": "scripts/verify_phase2a.py",
        "started_at": started, "finished_at": vp.now(), "state": state,
        "commit": vp.git(root, "rev-parse", "HEAD").strip(), "tree_digest": digest,
        "platform": {"system": platform.system(), "machine": platform.machine()}, "tools": p1a.tool_versions(root),
        "results": results,
        "artifacts": {name: vp.sha256_file(root / name) for name in sorted(engine.evidence_files(root))},
        "summary": dict(Counter(r["status"] for r in results)), "verdict": vp.compute_verdict(results),
        "scope": "TEST-07 to TEST-10, and the Phase 0 and Phase 1 guarantees that still apply.",
        "limitations": [
            "Verifier, adapters and samples share an author; this is not independent verification.",
            "Evidence is not tamper-proof.",
            "The samples are minimal: one module per language.",
            "A reviewed equivalent mutant or timeout is a judgement by the implementing agent.",
            "Mutation testing shows which changes to the code the tests notice, not that the requirements are right.",
            "Secret scanning is not comprehensive.",
            "Only the platform named here was tested.",
        ],
        "human_approval": None,
    }
    (root / RECORD).write_text(Context(root, cache).redact(json.dumps(record, indent=2)) + "\n", encoding="utf-8")
    return record


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="validate the stored record; writes nothing")
    parser.add_argument("--cache", type=Path, help="directory outside the repository, filled by upstreams.py fetch")
    parser.add_argument("--state", choices=vp.STATES, default=vp.STATES[0],
                        help="use 'committed' only after the owner approved a commit")
    parser.add_argument("--only", nargs="+", choices=sorted(CHECKS), metavar="NAME", help="run these checks, record nothing")
    args = parser.parse_args(argv)
    if args.check:
        problems, record = engine.check_record(ROOT)
        for problem in problems:
            print(problem, file=sys.stderr)
        if problems:
            print("EVIDENCE NOT USABLE")
            return 1
        print(f"EVIDENCE CURRENT. VERDICT: {record['verdict']}  {record['summary']}")
        for result in record["results"]:
            if result["status"] != "PASS":
                print(f"  not passed: {result['requirement_id']} {result['check']} {result['status']}")
        return p1a.exit_code(record["results"])
    if args.cache is None or args.cache.resolve().is_relative_to(ROOT):
        print("BLOCKED: give --cache DIR, a directory outside the repository", file=sys.stderr)
        return 2
    cache = args.cache.resolve()
    try:
        if args.only:
            criteria = [c for c in validate_inventory.load(ROOT / CRITERIA)["criteria"] if c["check"] in args.only]
            with tempfile.TemporaryDirectory(prefix="uag-phase2a-") as tmp:
                results = run_all(ROOT, cache, tmp, args.state, criteria, None, global_state())
        else:
            record = verify(ROOT, cache, args.state)
            results = record["results"]
    except (*vp.UNUSABLE, upstreams.Unusable, agent_instructions.Unusable) as exc:
        print(f"BLOCKED: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    p1a.show(results)
    if not args.only:
        print(f"VERDICT: {record['verdict']}  {record['summary']}")
    return p1a.exit_code(results)


if __name__ == "__main__":
    sys.exit(main())
