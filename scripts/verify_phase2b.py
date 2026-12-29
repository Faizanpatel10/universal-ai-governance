#!/usr/bin/env python3
"""Run the Phase 2B acceptance criteria against the real pinned tools and record evidence.

    verify_phase2b.py --cache DIR                    every criterion, before anything is committed
    verify_phase2b.py --cache DIR --state committed  the same, after the owner approved a commit
    verify_phase2b.py --cache DIR --only NAME ...    run some checks and write nothing
    verify_phase2b.py --check                        is the stored record still usable? writes nothing

DIR is the cache filled by "upstreams.py fetch". The samples in examples/integration-validation are run
with a real browser, a real PostgreSQL container and real generated requests, first as they are and
then with one deliberate defect at a time from variants.json. Needs a local Docker daemon the caller
may use; it is given no configuration, only disposable containers that are removed again.

Earlier phases keep their verifiers and evidence, which this script reads and never changes. It checks
them in clean clones of their merges and repeats on the current files the Phase 2A checks that still
apply. The record logic is Phase 2A's, loaded a second time with this phase's names, so that file stays
as it was merged.

Exit codes: 0 every criterion is PASS; 1 a criterion is FAIL, or with --check the record is not
usable; 2 the run could not start; 3 nothing failed, but something is NOT_RUN, BLOCKED or PARTIAL.

Limits: this verifier lives in the repository it judges and was written by the same agent as the
adapters and samples. It is neither independent nor tamper-proof. The samples are small; they show
that the mechanisms work, not how the tools behave on a large application.
"""
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import live_validation
import upstreams
import validate_inventory
import verify_phase0 as vp
import verify_phase1a as p1a
import verify_phase1b as p1b
import verify_phase2a as p2a
from verify_phase1a import Context, Steps, pinned_names, registry_entries

ROOT = Path(__file__).resolve().parent.parent
EVIDENCE = "verification/evidence/phase-2b"
RECORD = f"{EVIDENCE}/record.json"
CRITERIA = "verification/acceptance/phase-2b.json"
INTEGRATIONS = p2a.INTEGRATIONS
SAMPLES = "examples/integration-validation"
PHASE2A_MERGE = "1f4c11416b773b83fbad04f1f7dd12e7751c5519"
WORK_BRANCH = "phase-2b/integration-validation"
HISTORICAL_FILES = (*p2a.HISTORICAL_FILES, "scripts/verify_phase2a.py", p2a.CRITERIA, p2a.EVIDENCE,
                    upstreams.LOCKS["testing"], "scripts/hypothesis_capture.py", p2a.SAMPLES,
                    *(f"{INTEGRATIONS}/{folder}/runtime" for folder in ("mutmut", "stryker-js", "hypothesis")))
INTEGRATED = {"TEST-11": "playwright", "TEST-12": "testcontainers", "TEST-13": "schemathesis"}
CLAIMS = {"web": ("browser", "SEATS-1"), "service": ("containers", "STOCK-1"), "api": ("api", "QUOTE-1")}

REQUIRED_CRITERIA = {f"P2B-AC{number:02d}": check for number, check in enumerate((
    "repository_state", "earlier_phases", "phase2a_regression", "research_recorded", "upstream_pins",
    "playwright", "testcontainers", "schemathesis", "infrastructure_failures", "result_semantics",
    "completion_claims", "testing_profile", "licensing", "registry_accurate", "unit_tests",
    "fault_injection", "global_config_unchanged"), 1)}
WORDING = (17, "c26ee14f20a7d8c1")
STAGE_CHECKS = {label: {"RESEARCHED": ["research_recorded"], "PLANNED": ["research_recorded", "testing_profile"],
                        "CONFIGURED": ["upstream_pins"],
                        "INTEGRATED": [folder, "completion_claims", "infrastructure_failures"]}
                for label, folder in INTEGRATED.items()}
STAGE_FILES = [f"{EVIDENCE}/registry/{u}-{s}.json" for u, stages in STAGE_CHECKS.items() for s in stages]
# Checks that read the stage evidence, or need the machine to themselves, run one after another at the end.
LAST_CHECKS = ("registry_accurate", "phase2a_regression", "unit_tests", "fault_injection", "global_config_unchanged")
SCOPE = "TEST-11 to TEST-13, and the guarantees of Phases 0, 1 and 2A that still apply."
LIMITATIONS = [
    "Verifier, adapters and samples share an author; this is not independent verification.",
    "Evidence is not tamper-proof.",
    "The samples are minimal: one page, one table, two API operations.",
    "One browser build was tested, Chromium's headless shell. Firefox, WebKit and branded browsers were not.",
    "Container runs are not isolated from the network, because Docker publishes ports on the host.",
    "Schemathesis finds contract violations its generated requests reach; a pass does not prove there are none.",
    "Secret scanning is not comprehensive.",
    "Only the platform named here was tested.",
]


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
    beyond = vp.git(root, "rev-list", "--all", "HEAD", "--not", PHASE2A_MERGE).split()
    approved = {"HEAD": PHASE2A_MERGE, "refs/heads/main": PHASE2A_MERGE}
    for name, merge in ((vp.WORK_BRANCH, p1a.PHASE0_MERGE), (p1a.WORK_BRANCH, p1b.PHASE1A_MERGE),
                        (p1b.WORK_BRANCH, p2a.PHASE1_MERGE), (p2a.WORK_BRANCH, PHASE2A_MERGE)):
        approved[f"refs/heads/{name}"] = vp.git(root, "rev-parse", f"{merge}^2").strip()
    if ctx.state == "pre-commit":
        steps.need(branch == WORK_BRANCH, f"branch is {branch}")
        steps.need(head == PHASE2A_MERGE, "HEAD is not the approved Phase 2A merge")
        steps.need(not beyond, f"{len(beyond)} commit(s) beyond the Phase 2A merge; if approved, use --state committed")
        steps.need(vp.git(root, "rev-parse", "main").strip() == PHASE2A_MERGE, "local main moved")
        steps.need(refs == approved, "remote refs differ from those at the Phase 2A merge")
    else:
        steps.need(branch in (WORK_BRANCH, "main"), f"branch is {branch}")
        steps.need(vp.is_ancestor(root, PHASE2A_MERGE, head), "HEAD does not build on the Phase 2A merge")
        steps.need(bool(beyond) and base.engine.commit_digest(root, "HEAD") == base.engine.tree_digest(root),
                   "HEAD does not hold the files being verified")
    return steps.outcome("git ls-remote origin; git rev-list --all HEAD --not <Phase 2A merge>", state=ctx.state,
                         branch=branch, head=head, remote_refs=refs, commits_beyond_phase2a=len(beyond))


def check_earlier_phases(ctx):
    root, steps = ctx.root, Steps(ctx)
    cases = (("0", p1a.PHASE0_MERGE, 0, "EVIDENCE CURRENT AND PASSING"),
             ("1a", p1b.PHASE1A_MERGE, 3, "not passed: P1A-AC19 fresh_session NOT_RUN"),
             ("1b", p2a.PHASE1_MERGE, 3, "not passed: P1B-AC28 fresh_session NOT_RUN"),
             ("2a", PHASE2A_MERGE, 0, "EVIDENCE CURRENT. VERDICT: VERIFIED_PASS"))
    clones = {}
    for phase, merge, _, _ in cases:
        clones[phase] = ctx.tmp / f"phase{phase}-clone"
        vp.git(root, "clone", "--quiet", "--no-checkout", str(root), str(clones[phase]))
        vp.git(clones[phase], "checkout", "--quiet", "--detach", merge)

    def one(case):
        phase, merge, code, text = case
        steps.command(f"python3 scripts/verify_phase{phase}.py --check (clean clone of the merge {merge[:7]})",
                      vp.run(clones[phase], sys.executable, "-B", f"scripts/verify_phase{phase}.py", "--check"), code, text)
    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(one, cases))
    status, counts, problems = p2a.judge_unit_runs(clones["2a"], p2a.run_unit_tests(clones["2a"]))
    steps.need(status == "PASS", f"unit tests of the Phase 2A merge: {status} {problems}")
    steps.command("git diff --quiet <Phase 2A merge> -- verifiers, criteria, evidence, samples and locks of earlier phases",
                  vp.run(root, "git", "diff", "--quiet", PHASE2A_MERGE, "--", *HISTORICAL_FILES), 0)
    added = vp.git(root, "ls-files", "--others", "--", vp.EVIDENCE, p1a.EVIDENCE, p1b.EVIDENCE, p2a.EVIDENCE).split()
    steps.need(not added, f"files added to the evidence of an earlier phase: {added}")
    return steps.outcome("verify each earlier merge in a clean clone; compare its verifiers and evidence", phase2a_tests=counts)


# Phase 2A checks that still apply, unmodified, on the current files.
REGRESSION = {name: p2a.CHECKS[name] for name in (
    "phase1_regression", "research_recorded", "upstream_pins", "stryker_net", "mutmut", "stryker_js", "hypothesis",
    "completion_claims", "testing_profile", "unavailable_tool", "licensing")}
REGRESSION_NOT_APPLICABLE = {
    "repository_state": "names the Phase 2A branch; replaced by this phase's own",
    "earlier_phases": "part of this phase's own", "registry_accurate": "allows no Phase 2B integration; replaced by this phase's own",
    "unit_tests": "a criterion of its own", "fault_injection": "a criterion of its own",
    "global_config_unchanged": "a criterion of its own",
}


def check_phase2a_regression(ctx):
    steps = Steps(ctx)

    def one(name):
        own = Context(ctx.root, ctx.cache, ctx.scratch(name), ctx.state)
        return name, vp.run_criteria([{"id": "", "task": "", "check": name, "description": ""}],
                                     {name: lambda _root: REGRESSION[name](own)}, ctx.root)[0]
    with ThreadPoolExecutor(max_workers=3) as pool:
        results = dict(pool.map(one, REGRESSION))
    for name, result in results.items():
        steps.need(result["status"] == "PASS", f"{name} is {result['status']}: {result['details'].get('problems')}")
    steps.need(set(REGRESSION) | set(REGRESSION_NOT_APPLICABLE) == set(p2a.CHECKS), "a Phase 2A check is not accounted for")
    return steps.outcome("the unmodified checks of verify_phase2a.py on the current files",
                         checks={name: r["status"] for name, r in results.items()}, not_applicable=REGRESSION_NOT_APPLICABLE)


# Checks of the pins and documents

def live_lock(root):
    return upstreams.load_lock(root, "live")


def check_research_recorded(ctx):
    steps, lock, entries = Steps(ctx), live_lock(ctx.root), registry_entries(ctx.root)
    for label, folder in INTEGRATED.items():
        entry, pin = entries[label], lock["upstreams"][label]
        for field in validate_inventory.ASSESSMENT_FIELDS:
            steps.need(re.match(r"\d{4}-\d\d-\d\d[,: ].{10,}", entry.get("assessment", {}).get(field, "")),
                       f"{label}: no dated finding for {field}")
        steps.need(all(n in (entry.get("version_pin") or "") for n in pinned_names(pin)),
                   f"{label}: version_pin differs from the lock")
        readme = (ctx.root / INTEGRATIONS / folder / "README.md").read_text(encoding="utf-8")
        wanted = [pin["url"], *pinned_names(pin), pin["license_holder"], *pin.get("images", []), "| License |", "| Platform |", "| Network |"]
        wanted += [pin["browser"]["version"]] if "browser" in pin else []
        for text in wanted:
            steps.need(text in readme, f"{INTEGRATIONS}/{folder}/README.md does not state {text!r}")
    return steps.outcome("compare the registry findings and integration READMEs with upstreams-2b.lock.json",
                         fields=len(validate_inventory.ASSESSMENT_FIELDS), entries=sorted(INTEGRATED))


ALTER = {"TEST-11": "node_modules/@playwright/test/cli.js", "TEST-12": "packages/testcontainers/4.17.0/lib/net10.0/Testcontainers.dll",
         "TEST-13": "venv/lib/python*/site-packages/schemathesis/checks.py"}


def altered_cache(ctx, name, label):
    """A cache in which one file of one tool is changed; the .NET SDK of TEST-07 stays reachable."""
    target = ctx.scratch(name)
    base.altered_copy(ctx.cache, label, target)
    if label == "TEST-12":
        (target / "TEST-07").symlink_to(ctx.cache / "TEST-07")
    return target


def check_upstream_pins(ctx):
    steps, lock = Steps(ctx), live_lock(ctx.root)
    steps.script("upstreams", "verify", "--cache", ctx.cache, *INTEGRATED)
    package_lock = validate_inventory.load(ctx.root / INTEGRATIONS / "playwright/runtime/package-lock.json")
    scripts = [name for name, meta in package_lock["packages"].items() if meta.get("hasInstallScript") and not meta.get("optional")]
    steps.need(not scripts, f"locked npm packages with install scripts: {scripts}")
    direct = package_lock["packages"][""]["dependencies"]
    steps.need(all(re.fullmatch(r"\d+\.\d+\.\d+", v) for v in direct.values()), f"npm versions are not exact: {direct}")
    wheels = len(upstreams.pinned_wheels(ctx.root, lock["upstreams"]["TEST-13"]))
    nuget = upstreams.locked_nuget(ctx.root, lock["upstreams"]["TEST-12"])
    steps.need(len(nuget) > 5 and all(nuget.values()), "packages.lock.json pins no NuGet hashes")
    for path in (ctx.root / SAMPLES / "service").glob("*/*.csproj"):
        loose = re.findall(r'<PackageReference Include="([^"]+)" Version="(?!\[\d)', path.read_text(encoding="utf-8"))
        steps.need(not loose, f"{path.name}: versions are not exact: {loose}")
    images = lock["upstreams"]["TEST-12"]["images"]
    profile = validate_inventory.load(ctx.root / SAMPLES / "service/uag-profile.json")["testing"]["containers"]["images"]
    code = (ctx.root / SAMPLES / "service/StockLedger.Tests/Database.cs").read_text(encoding="utf-8")
    steps.need(images == profile and all(f'"{image}"' in code for image in images), "lock, profile and tests name different images")
    negatives = {}
    for label in INTEGRATED:
        removed = upstreams.verify(ctx.scratch(f"removed-{label}"), [label], lock, ctx.root)[label]
        steps.need(any(p.startswith("MISSING") for p in removed), f"{label}: a removed upstream was not reported")
        found = upstreams.verify(altered_cache(ctx, f"altered-{label}", label), [label], lock, ctx.root)[label]
        steps.need(len(found) == 1 and found[0].startswith("ALTERED"), f"{label}: one altered file gave {found}")
        negatives[label] = {"removed": removed[:1], "altered": found}
    return steps.outcome("upstreams.py verify on the real cache, then on removed and altered copies of each",
                         pins={k: pinned_names(v) for k, v in lock["upstreams"].items()}, images=images,
                         browser=lock["upstreams"]["TEST-11"]["browser"]["version"], wheels=wheels,
                         npm_packages=len(package_lock["packages"]) - 1, nuget_packages=len(nuget), negatives=negatives)


# Demonstrations with the real tools

def variants(root, folder):
    return validate_inventory.load(root / SAMPLES / "variants.json")[folder]


def sample(ctx, folder, name, variant=None, **policy):
    """A copy of a sample, with one deliberate defect or another policy for its tool."""
    copy = ctx.tmp / f"{folder}-{re.sub(r'\W+', '-', name)}"
    shutil.copytree(ctx.root / SAMPLES / folder, copy, ignore=shutil.ignore_patterns("records", "claims", "bin", "obj"))
    if variant:
        defect = variants(ctx.root, folder)[variant]
        if "content" in defect:
            (copy / defect["file"]).write_text(defect["content"], encoding="utf-8")
        else:
            p1b.replace(copy / defect["file"], defect["old"], defect["new"])
    if policy:
        edit_profile(copy, **{CLAIMS[folder][0]: policy})
    return copy


def edit_profile(project, **changes):
    path = project / "uag-profile.json"
    profile = json.loads(path.read_text(encoding="utf-8"))
    for name, value in changes.items():
        old = profile["testing"].get(name)
        profile["testing"][name] = {**old, **value} if isinstance(old, dict) else value
    path.write_text(json.dumps(profile), encoding="utf-8")


def live(ctx, steps, action, project, expected, *contains, cache=None, seed=None, name="report", **env):
    """Run live_validation.py; return its report."""
    args = ["scripts/live_validation.py", action, "--project", str(project), "--cache", str(cache or ctx.cache),
            "--report", f"records/{name}.json", *(["--seed", str(seed)] if seed is not None else [])]
    done = subprocess.run([sys.executable, "-B", *args], cwd=ctx.root, env={**os.environ, **env}, capture_output=True, text=True, timeout=900)
    steps.command(ctx.redact(" ".join([*(f"{k}={v}" for k, v in env.items()), "python3", *args])), done, expected, *contains)
    path = project / f"records/{name}.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}


def demonstrate(ctx, steps, folder, workers):
    """{"good" or defect: report}: the sample must pass, and each defect must fail for its own reason."""
    action = CLAIMS[folder][0]

    def one(item):
        name, defect = item
        project = sample(ctx, folder, name, name if defect else None)
        expected = (1, f"FAIL {action}", f"  {defect['code']}: ") if defect else (0, f"PASS {action}")
        return name, live(ctx, steps, action, project, *expected)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        return dict(pool.map(one, [("good", None), *variants(ctx.root, folder).items()]))


def judged(ctx, folder, report):
    """(verdict, problems, counts) under the sample's own policy."""
    policy = validate_inventory.load(ctx.root / SAMPLES / folder / "uag-profile.json")["testing"][CLAIMS[folder][0]]
    return live_validation.live_results.judge(CLAIMS[folder][0], report, policy)


def summary(ctx, folder, reports):
    found = {}
    for name, report in reports.items():
        verdict, problems, counts = judged(ctx, folder, report)
        found[name] = {"verdict": verdict, "codes": sorted({code for code, _ in problems}), "counts": counts,
                       "tool_exit_code": report["tool_exit_code"]}
    return found


def check_playwright(ctx):
    steps, pin = Steps(ctx), live_lock(ctx.root)["upstreams"]["TEST-11"]
    reports = demonstrate(ctx, steps, "web", 2)
    good = reports["good"]
    steps.need(good.get("network") == "loopback only", "Playwright ran with network access")
    steps.need(good.get("tool_report", {}).get("config", {}).get("version") == pin["version"], "another Playwright version ran")
    steps.need(pin["browser"]["version"] in good.get("browser", ""), "another browser ran")
    steps.need(len(good["pages_opened"]) == 5 and all(good["pages_opened"].values()), "a test opened no page")
    stale = reports["number on the page not updated"]
    steps.need(any("6 seats left" in text for text in stale["diagnostics"].values()), "the diagnostics do not show what the page said")
    return steps.outcome(f"scripts/live_validation.py browser on {SAMPLES}/web and with each defect of variants.json",
                         browser=good["browser"], results=summary(ctx, "web", reports))


def check_testcontainers(ctx):
    steps, pin = Steps(ctx), live_lock(ctx.root)["upstreams"]["TEST-12"]
    reports = demonstrate(ctx, steps, "service", 2)
    good = reports["good"]["containers"]
    steps.need(len(good) == 2 and all(c["started"] and c["removed"] and c["readiness_checks"] for c in good),
               f"the sample's two containers were not started, checked for readiness and removed: {good}")
    for name, report in reports.items():
        for c in report["containers"]:
            steps.need(c["library"] == f"{pin['version']}+{pin['source_commit']}", f"{name}: a container is not from the pinned library")
            steps.need(c["published_on"] == ["127.0.0.1"] and not c["unsafe"], f"{name}: {c['published_on']} {c['unsafe']}")
    left = sum(c["left_over"] for c in reports["container left behind"]["containers"])
    steps.need(left == 1, f"{left} containers were reported as left behind, not 1")
    return steps.outcome(f"scripts/live_validation.py containers on {SAMPLES}/service and with each defect of variants.json",
                         docker=reports["good"]["docker"], containers=good, results=summary(ctx, "service", reports))


def replay(ctx, project, command):
    """HTTP status that a recorded curl command gets from the application in project."""
    port = live_validation.free_port()
    app = subprocess.Popen([sys.executable, "-B", "server.py", str(port)], cwd=project, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(100):
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=2)
            except urllib.error.HTTPError:
                break
            except OSError:
                time.sleep(0.1)
        done = subprocess.run(["bash", "-c", f"{command} --silent --output /dev/null --write-out '%{{http_code}}'"],
                              env={"PATH": os.environ["PATH"], "URL": f"http://127.0.0.1:{port}"}, capture_output=True, text=True, timeout=30)
        return done.stdout
    finally:
        app.terminate()
        app.wait()


def check_schemathesis(ctx):
    steps = Steps(ctx)
    reports = demonstrate(ctx, steps, "api", 3)
    good = reports["good"]
    steps.need(good["network"] == "loopback only", "Schemathesis ran with network access")
    scenarios = set(good["scenarios"])
    for name in ("value_above_maximum", "value_below_minimum", "incorrect_type", "object_missing_required_property"):
        steps.need(name in scenarios, f"no request of the kind {name} was generated")
    name = "server error at the heaviest weight"
    broken, repaired = ctx.tmp / f"api-{re.sub(r'\W+', '-', name)}", ctx.tmp / "api-good"

    def failures(report):
        return [(f["type"], f["operation"], f["status"], f["reproduce"]) for f in report["failures"]]
    again = live(ctx, steps, "api", broken, 1, "E_SERVER_ERROR", seed=0, name="again")
    steps.need(failures(again) == failures(reports[name]), "the same seed gave other failures")
    other = live(ctx, steps, "api", broken, 1, "E_SERVER_ERROR", seed=1, name="seed-1")
    command = next(f["reproduce"] for f in reports[name]["failures"] if f["type"] == "ServerError")
    statuses = {"broken": replay(ctx, broken, command), "good": replay(ctx, repaired, command)}
    steps.need(statuses == {"broken": "500", "good": "201"}, f"the recorded request gave {statuses}")
    return steps.outcome(f"scripts/live_validation.py api on {SAMPLES}/api and with each defect of variants.json; "
                         "a recorded curl command on the broken and the good server",
                         results=summary(ctx, "api", reports), scenarios=good["scenarios"], reproduce=command, replayed=statuses,
                         seed_1=[f"{f['operation']}: {f['title']}" for f in other["failures"]],
                         failures={k: [f"{f['operation']}: {f['title']}; {f['reproduce']}" for f in r["failures"]] for k, r in reports.items()})


def linked_browser(ctx, name, without):
    """A cache whose Playwright is the pinned one, but whose browser lacks something."""
    cache, pin = ctx.scratch(name), live_lock(ctx.root)["upstreams"]["TEST-11"]["browser"]
    (cache / "TEST-11").mkdir()
    for entry in (ctx.cache / "TEST-11").iterdir():
        if entry.name != "browsers":
            (cache / "TEST-11" / entry.name).symlink_to(entry)
    if without != "everything":
        # Hard links or copies, not symbolic links: Chromium looks for its data beside its real file.
        shutil.copytree(ctx.cache / "TEST-11" / pin["directory"], cache / "TEST-11" / pin["directory"])
        next((cache / "TEST-11").rglob(without)).unlink()
    return cache


def check_infrastructure_failures(ctx):
    steps, reasons = Steps(ctx), {}
    unknown = "postgres@sha256:" + "0" * 64
    web, service, api = (sample(ctx, folder, "good") for folder in ("web", "service", "api"))
    no_image = sample(ctx, "service", "another image", images=[unknown])
    cases = [(f"{label} {state}", action, project, (label, "MISSING" if state == "absent" else "ALTERED"),
              ctx.scratch(f"absent-{label}") if state == "absent" else altered_cache(ctx, f"altered-{label}", label), {})
             for label, action, project in (("TEST-11", "browser", web), ("TEST-12", "containers", service), ("TEST-13", "api", api))
             for state in ("absent", "altered")]
    cases += [("browser missing", "browser", web, ("MISSING: the browser",), linked_browser(ctx, "no-browser", "everything"), {}),
              ("browser cannot start", "browser", web, ("E_BROWSER_FAILED",), linked_browser(ctx, "broken-browser", "icudtl.dat"), {}),
              ("Docker unreachable", "containers", service, ("the Docker daemon cannot be used",), None, {"DOCKER_HOST": "unix:///nonexistent/docker.sock"}),
              ("Docker elsewhere", "containers", service, ("a remote daemon is not accepted",), None, {"DOCKER_HOST": "tcp://192.0.2.1:2375"}),
              ("service image missing", "containers", no_image, (f"{unknown} is not on this machine",), None, {})]

    def one(number):
        name, action, project, texts, cache, env = cases[number]
        report = live(ctx, steps, action, project, 2, f"BLOCKED {action}", *texts, cache=cache, name=f"case-{number}", **env)
        reasons[name] = str(report.get("blocked") or "every test failed at browserType.launch")[:200]
        steps.need("blocked" in report or name == "browser cannot start", f"{name}: the report holds a result")
    with ThreadPoolExecutor(max_workers=3) as pool:
        list(pool.map(one, range(len(cases))))
    return steps.outcome("scripts/live_validation.py without each part of the infrastructure", blocked=ctx.redact(json.dumps(reasons)))


def gate_run(ctx, folder, project, name="new", cache=None, **env):
    """Record a real run through the completion gate and write a claim that cites it. Returns the claim's path."""
    action, claim = CLAIMS[folder]
    subprocess.run([sys.executable, "-B", str(ctx.root / "scripts/check_completion.py"), "run", "--project", str(project),
                    "--requirement", claim, "--out", name, "--results", f"{action}:records/{name}.report.json", "--",
                    "python3", str(ctx.root / "scripts/live_validation.py"), action, "--report", f"records/{name}.report.json"],
                   env={**os.environ, "UAG_CACHE": str(cache or ctx.cache), **env}, capture_output=True, text=True, timeout=900)
    path = project / f"claims/{name}.json"
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps({"requirement": claim, "status": "complete", "statement": name, "evidence": [f"records/{name}.json"]}))
    return path


def claim_codes(steps, name, project, path, expected):
    answer = json.loads(steps.script("check_completion", "check", "--project", project, path, "--json", expected=1 if expected else 0))
    codes = {p["code"] for p in answer["problems"]}
    steps.need(codes == expected, f"{name}: {sorted(codes)}, expected {sorted(expected)}")
    return sorted(codes)


def check_result_semantics(ctx):
    steps, shown = Steps(ctx), {}
    get, closes = "GET /quotes/{quote_id}", "[chromium] › seats.spec.mjs › SEATS-1 the form closes when the last seat is taken"
    excluded = sample(ctx, "api", "excluded operation", min_cases=50, excluded=[{"operation": get, "reason": "demonstration"}])
    skipped = sample(ctx, "web", "excluded test", "a test skipped", min_tests=4, excluded=[{"test": closes, "reason": "demonstration"}])
    unmatched = sample(ctx, "api", "unmatched exclusion", excluded=[{"operation": "GET /none", "reason": "demonstration"}])
    other = sample(ctx, "web", "no web page")
    edit_profile(other, capabilities=[], tools=[])

    def excluded_operation():
        path = gate_run(ctx, "api", excluded)
        report = json.loads((excluded / "records/new.report.json").read_text(encoding="utf-8"))
        verdict, problems, counts = live_validation.live_results.judge("api", report, json.loads(
            (excluded / "uag-profile.json").read_text(encoding="utf-8"))["testing"]["api"])
        steps.need((verdict, counts["operations"], counts["excluded"]) == ("PASS", 1, 1), f"excluded operation: {verdict} {counts} {problems}")
        shown["excluded operation"] = {"counts": counts, "claim": claim_codes(steps, "excluded operation", excluded, path, {"E_TESTS_NOT_RUN"})}

    def excluded_test():
        live(ctx, steps, "browser", skipped, 0, "PASS browser", "passed=4", "skipped=1, excluded=1")
        shown["excluded test"] = "4 passed, 1 excluded"

    def unmatched_exclusion():
        live(ctx, steps, "api", unmatched, 1, "E_EXCLUSION")
        shown["unmatched exclusion"] = "E_EXCLUSION"

    def not_applicable():
        report = live(ctx, steps, "browser", other, 4, "NOT_APPLICABLE browser")
        steps.need(set(report) == {"schema", "not_applicable"}, "an inapplicable check gave a result")
        shown["not applicable"] = claim_codes(steps, "not applicable", other, gate_run(ctx, "web", other),
                                              {"E_NOT_APPLICABLE", "E_TESTS_NOT_RUN"})
    with ThreadPoolExecutor(max_workers=2) as pool:
        for future in [pool.submit(case) for case in (excluded_operation, excluded_test, unmatched_exclusion, not_applicable)]:
            future.result()
    return steps.outcome("scripts/live_validation.py and check_completion.py with exclusions and an inapplicable check", shown=shown)


def check_completion_claims(ctx):
    steps, codes = Steps(ctx), {}
    for folder, (_, claim) in CLAIMS.items():
        project = ctx.root / SAMPLES / folder
        steps.script("check_completion", "check", "--project", project, project / f"claims/{claim}.json", contains=["ACCEPTED"])
    failed = {"E_COMMAND_FAILED", "E_TESTS_NOT_RUN"}
    cases = (("good page", "web", None, {}, set()),
             ("page with a stale number", "web", "number on the page not updated", {}, {*failed, "E_TEST_FAILED"}),
             ("API with a server error", "api", "server error at the heaviest weight", {}, {*failed, "E_SERVER_ERROR", "E_CONTRACT"}),
             ("ledger that oversells", "service", "sells more than there is", {}, {*failed, "E_TEST_FAILED"}),
             ("Docker unreachable", "service", None, {"DOCKER_HOST": "unix:///nonexistent/docker.sock"},
              {"E_TESTS_NOT_RUN", "E_TOOL_UNAVAILABLE", "E_CHECK_MISSING"}))

    def fresh(case):
        name, folder, variant, env, expected = case
        project = sample(ctx, folder, name, variant)
        path = gate_run(ctx, folder, project, **env)
        codes[name] = claim_codes(steps, name, project, path, expected)
        if name == "good page":
            p1b.replace(project / "index.html", "<title>", "<title> ")
            codes["good page, changed afterwards"] = claim_codes(steps, "changed", project, path, {"E_STALE"})
    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(fresh, cases))
    return steps.outcome("scripts/check_completion.py on the recorded claims, then on claims from fresh real runs", rejected=codes)


def check_testing_profile(ctx):
    steps, rejected = Steps(ctx), {}
    for folder in CLAIMS:
        steps.script("test_integrity", "profile", "--project", ctx.root / SAMPLES / folder, "--cache", ctx.cache, contains=["VALID"])
    unpinned = {"containers": {"images": ["postgres:17-alpine"]}}
    for name, folder, change, code, cache in (
            ("Playwright for an API", "api", {"tools": ["playwright"]}, "E_INCOMPATIBLE_TOOL", None),
            ("Schemathesis for a page", "web", {"tools": ["schemathesis"]}, "E_INCOMPATIBLE_TOOL", None),
            ("Testcontainers for .NET in Python", "api", {"tools": ["testcontainers"]}, "E_INCOMPATIBLE_TOOL", None),
            ("a page the project lacks", "api", {"capabilities": ["http-api", "web-ui"]}, "E_CAPABILITY_ABSENT", None),
            ("an unknown capability", "web", {"capabilities": ["web-ui", "quantum"]}, "E_UNKNOWN_CAPABILITY", None),
            ("an image without a digest", "service", unpinned, "E_CAPABILITY_ABSENT", None),
            ("a tool that is not installed", "web", {}, "E_MISSING_DEPENDENCY", ctx.scratch("empty-cache"))):
        copy = sample(ctx, folder, name)
        edit_profile(copy, **change)
        steps.script("test_integrity", "profile", "--project", copy, *(["--cache", cache] if cache else []), expected=1, contains=[code])
        rejected[name] = code
    none = sample(ctx, "web", "no tool")
    edit_profile(none, capabilities=[], tools=[])
    steps.script("test_integrity", "profile", "--project", none, contains=["VALID: javascript; tools: none"])
    return steps.outcome("scripts/test_integrity.py profile on the samples and on unsuitable selections", rejected=rejected)


# License identifiers found on 2026-12-28 in the locked dependencies. A new one needs a review.
REVIEWED_NUGET = {"MIT", "Apache-2.0", "PostgreSQL"}
NUGET_WITHOUT_EXPRESSION = {"xunit.abstractions"}  # its license URL leads to xunit's Apache-2.0 text
REVIEWED_WHEELS = {"MIT", "BSD-3-Clause", "BSD-2-Clause", "Apache-2.0", "Apache-2.0 OR BSD-2-Clause", "MPL-2.0", "PSF-2.0"}
LICENSE_FILES = {"TEST-11": ("node_modules/@playwright/test/LICENSE", "Apache License"),
                 "TEST-12": ("packages/testcontainers/4.17.0/LICENSE", "Permission is hereby granted, free of charge"),
                 "TEST-13": ("venv/lib/python*/site-packages/schemathesis-4.36.5.dist-info/licenses/LICENSE",
                             "Permission is hereby granted, free of charge")}


def nuget_licenses(packages, locked):
    """{package: declared license expression} of the locked NuGet packages, from their .nuspec files."""
    found = {}
    for name, version in locked:
        text = (packages / name / version / f"{name}.nuspec").read_text(encoding="utf-8-sig")
        expression = re.search(r'<license type="expression">([^<]+)<', text)
        found[name] = expression[1] if expression else None
    return found


def wheel_licenses(site):
    """{distribution: declared license expression or None} of the installed Python packages."""
    found = {}
    for path in site.glob("*.dist-info/METADATA"):
        head = path.read_text(encoding="utf-8").split("\n\n", 1)[0]
        name, expression = re.search(r"^Name: (.+)$", head, re.M)[1], re.search(r"^License-Expression: (.+)$", head, re.M)
        found[name] = expression[1] if expression else None
    return found


def check_licensing(ctx):
    steps, lock = Steps(ctx), live_lock(ctx.root)
    notices, entries = (ctx.root / "THIRD_PARTY_NOTICES.md").read_text(encoding="utf-8"), registry_entries(ctx.root)
    for label, entry in lock["upstreams"].items():
        pattern, text = LICENSE_FILES[label]
        license_text = next((ctx.cache / label).glob(pattern)).read_text(encoding="utf-8-sig")
        steps.need(text in license_text and entry["license_holder"] in license_text, f"{label}: the license file is not the recorded one")
        steps.need((entries[label]["license_status"], entries[label]["license_spdx"]) == ("REVIEWED", entry["license"]),
                   f"{label}: the registry does not record the reviewed license")
        for needed in (entry["license_holder"], *pinned_names(entry)):
            steps.need(needed in notices, f"THIRD_PARTY_NOTICES.md does not state {needed!r}")
    browser = lock["upstreams"]["TEST-11"]["browser"]
    text = next((ctx.cache / "TEST-11" / browser["directory"]).rglob("LICENSE.headless_shell")).read_text(encoding="utf-8", errors="replace")
    steps.need(browser["license_holder"] in text and browser["version"] in notices, "the browser's license is not as recorded")
    steps.need(all(image in notices for image in lock["upstreams"]["TEST-12"]["images"]), "the notices do not name the service image")
    npm = {name: meta.get("license") for name, meta in validate_inventory.load(
        ctx.root / INTEGRATIONS / "playwright/runtime/package-lock.json")["packages"].items() if name}
    steps.need(set(npm.values()) <= p2a.REVIEWED_LICENSES, f"unreviewed npm licenses: {npm}")
    nuget = nuget_licenses(ctx.cache / "TEST-12/packages", upstreams.locked_nuget(ctx.root, lock["upstreams"]["TEST-12"]))
    odd = {k: v for k, v in nuget.items() if v not in REVIEWED_NUGET and k not in NUGET_WITHOUT_EXPRESSION}
    steps.need(not odd, f"unreviewed NuGet licenses: {odd}")
    wheels = wheel_licenses(next((ctx.cache / "TEST-13").glob("venv/lib/python*/site-packages")))
    odd = {k: v for k, v in wheels.items() if v is not None and v not in REVIEWED_WHEELS}
    steps.need(not odd, f"unreviewed licenses of Python packages: {odd}")
    undeclared = sorted(k for k, v in wheels.items() if v is None)
    for name in undeclared:
        steps.need(name.lower() in notices.lower(), f"{name} declares no license expression, and the notices do not name it")
    steps.script("upstreams", "vendored", "--cache", ctx.cache, contains=["NO UPSTREAM FILE IS COPIED"])
    planted = ctx.scratch("planted-copy")
    vp.git(planted, "init", "--quiet")
    source = next((ctx.cache / "TEST-13").glob("venv/lib/python*/site-packages/schemathesis/checks.py"))
    (planted / "checks.py").write_bytes(source.read_bytes())
    found = upstreams.vendored(ctx.cache, lock, planted)
    steps.need(any(p.startswith("COPIED: checks.py is TEST-13") for p in found), "a copied Schemathesis file was not reported")
    return steps.outcome("compare licenses and notices with the pins; upstreams.py vendored", npm=npm,
                         nuget=dict(Counter(map(str, nuget.values()))), wheels=dict(Counter(map(str, wheels.values()))),
                         without_expression=undeclared, planted_copy=found)


def check_registry_accurate(ctx):
    steps, lock, entries = Steps(ctx), live_lock(ctx.root), registry_entries(ctx.root)
    steps.script("validate_inventory", contains=["VALID: 21 repositories"])
    merged = {e["id"]: e for e in json.loads(vp.git(ctx.root, "show", f"{PHASE2A_MERGE}:{vp.REGISTRY}"))["repositories"]}
    for label, entry in entries.items():
        if label in INTEGRATED:
            claim = tuple(entry.get(f) for f in ("integration_status", "verification_status"))
            steps.need(claim == ("INTEGRATED", "NOT_RUN"), f"{label}: Phase 2B may claim INTEGRATED and NOT_RUN, not {claim}")
            steps.need(entry["evidence"] == [f for f in STAGE_FILES if f"/{label}-" in f], f"{label}: cites other evidence")
            steps.need(all(n in (entry["version_pin"] or "") for n in pinned_names(lock["upstreams"][label])),
                       f"{label}: version_pin differs from the lock")
        else:
            steps.need(entry == merged[label], f"{label}: not part of Phase 2B, but its entry changed since the Phase 2A merge")
    return steps.outcome("python3 scripts/validate_inventory.py; compare the entries with the Phase 2B scope",
                         statuses=dict(Counter(e["integration_status"] for e in entries.values())))


def global_state():
    """Phase 2A's list, plus Docker and the places Playwright, Testcontainers and Schemathesis write to by default.

    Names and ids only. A container or volume the owner adds or removes during the run shows up as a change."""
    home, state = Path.home(), p2a.global_state()
    for name in (".docker/config.json", ".docker/daemon.json", ".testcontainers.properties", ".schemathesis.toml"):
        state[f"~/{name}"] = vp.sha256_file(home / name) if (home / name).is_file() else "absent"
    for name in (".cache/ms-playwright", ".cache/ms-playwright-go", ".schemathesis", ".config/schemathesis", ".cache/schemathesis"):
        state[f"~/{name}"] = sorted(p.name for p in (home / name).iterdir()) if (home / name).is_dir() else "absent"
    for name, args in (("containers", ("ps", "--all", "--quiet", "--no-trunc")), ("volumes", ("volume", "ls", "--quiet")),
                       ("networks", ("network", "ls", "--quiet", "--no-trunc")), ("images", ("image", "ls", "--all", "--quiet", "--no-trunc"))):
        code, text = live_validation.docker(*args)
        state[f"Docker {name}"] = sorted(set(text.split())) if code == 0 else "unavailable"
    return state


def check_global_config_unchanged(ctx):
    steps = Steps(ctx)
    if ctx.global_before is None:
        raise RuntimeError("nothing was recorded before the run")
    after = global_state()
    for name in sorted(set(after) | set(ctx.global_before)):
        steps.need(after.get(name) == ctx.global_before.get(name), f"changed during the run: {name}")
    code, text = live_validation.docker("ps", "--all", "--quiet", "--filter", "label=uag.run")
    steps.need((code, text) == (0, ""), f"containers of these tests are left: exit {code}, {len(text.split())} found")
    return steps.outcome("compare configuration outside the repository before and after this run", compared=sorted(after))


CHECKS = {
    "repository_state": check_repository_state,
    "earlier_phases": check_earlier_phases,
    "phase2a_regression": check_phase2a_regression,
    "research_recorded": check_research_recorded,
    "upstream_pins": check_upstream_pins,
    "playwright": check_playwright,
    "testcontainers": check_testcontainers,
    "schemathesis": check_schemathesis,
    "infrastructure_failures": check_infrastructure_failures,
    "result_semantics": check_result_semantics,
    "completion_claims": check_completion_claims,
    "testing_profile": check_testing_profile,
    "licensing": check_licensing,
    "registry_accurate": check_registry_accurate,
    "unit_tests": p2a.check_unit_tests,
    "fault_injection": p2a.check_fault_injection,
    "global_config_unchanged": check_global_config_unchanged,
}


# Running and recording

def write_stage_evidence(ctx, results, digest):
    by_check = {r["check"]: r for r in results}
    lock, head = live_lock(ctx.root), vp.git(ctx.root, "rev-parse", "HEAD").strip()
    for label, stages in STAGE_CHECKS.items():
        for stage, names in stages.items():
            used = [by_check[n] for n in names if n in by_check]
            statuses = [r["status"] for r in used] if len(used) == len(names) else ["NOT_RUN"]
            status = next((s for s in ("FAIL", "BLOCKED", "NOT_RUN", "PARTIAL") if s in statuses), "PASS")
            evidence = {
                "subject": label, "supports": stage,
                "command": f"python3 scripts/verify_phase2b.py --cache DIR --only {' '.join(names)}",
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


def load_base():
    """A second instance of verify_phase2a.py whose run and record functions work on this phase's names."""
    spec = importlib.util.spec_from_file_location("uag_phase2b_base", ROOT / "scripts/verify_phase2a.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.__doc__, module.ALTER = __doc__, ALTER
    module.EVIDENCE, module.RECORD, module.CRITERIA = EVIDENCE, RECORD, CRITERIA
    module.REQUIRED_CRITERIA, module.WORDING, module.CHECKS = REQUIRED_CRITERIA, WORDING, CHECKS
    module.REPEATED_CHECKS, module.STAGE_FILES, module.LAST_CHECKS = ("research_recorded", "registry_accurate"), STAGE_FILES, LAST_CHECKS
    module.write_stage_evidence = write_stage_evidence
    module.global_state = lambda: global_state()  # looked up late, so that tests can replace it
    record_run = module.verify

    def verify_and_name(root, cache, state="pre-commit"):
        record = record_run(root, cache, state)
        record.update(phase="2B", generator="scripts/verify_phase2b.py", scope=SCOPE, limitations=LIMITATIONS)
        (Path(root) / RECORD).write_text(Context(root, cache).redact(json.dumps(record, indent=2)) + "\n", encoding="utf-8")
        return record
    module.verify = verify_and_name
    module.engine = module.load_engine()
    return module


base = load_base()
verify, main = base.verify, base.main


if __name__ == "__main__":
    sys.exit(main())
