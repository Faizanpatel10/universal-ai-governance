#!/usr/bin/env python3
"""Run the Phase 1A acceptance criteria against the real pinned upstreams and record evidence.

    verify_phase1a.py --cache DIR                    every criterion, before anything is committed
    verify_phase1a.py --cache DIR --state committed  the same, after the owner approved a commit
    verify_phase1a.py --cache DIR --only NAME ...    run some checks and write nothing
    verify_phase1a.py --check                        is the stored record still usable? writes nothing

DIR is the cache filled by "upstreams.py fetch". A full run needs the network (GitHub, and one
public-library question to context7.com), Node.js and Claude Code. Claude Code runs only from
throwaway configurations, against a local endpoint, and calls no model.

Exit codes: 0 every criterion is PASS; 1 a criterion is FAIL, or with --check the record is not
usable; 2 the run could not start; 3 nothing failed, but something is NOT_RUN, BLOCKED or
PARTIAL. The owner's manual session check is always NOT_RUN here, so 3 is the best result.

Phase 0 keeps its own verifier and evidence, which this script reads and never changes.

Limits: this verifier lives in the repository it judges and was written by the same agent as the
code under test. It is neither independent nor tamper-proof. It shows that instructions are
loaded, not that an agent follows them.
"""
import argparse
import hashlib
import json
import os
import platform
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import agent_instructions
import context7_lookup
import upstreams
import validate_inventory
import verify_phase0 as vp

ROOT = Path(__file__).resolve().parent.parent
EVIDENCE = "verification/evidence/phase-1a"
RECORD = f"{EVIDENCE}/record.json"
CRITERIA = "verification/acceptance/phase-1a.json"
INTEGRATIONS = "01-ai-governance/integrations"
PHASE0_MERGE = "3bffb7ea339af3cc38265ac56d28afd7c89603e1"
WORK_BRANCH = "phase-1a/core-ai-governance"
PHASE0_FILES = ("scripts/verify_phase0.py", "scripts/validate_inventory.py",
                "verification/acceptance/phase-0.json", vp.EVIDENCE)
INTEGRATED = {"GOV-01": "superpowers", "GOV-03": "context7", "GOV-05": "agents-md"}
AGENTS = ("Claude Code", "OpenAI Codex", "Cursor", "Gemini CLI", "OpenCode", "Antigravity")
SKILLS = ("verification-before-completion", "test-driven-development", "systematic-debugging",
          "writing-plans", "executing-plans")

# The Phase 1A criteria, held apart from the file that lists them, as in verify_phase0.py.
REQUIRED_CRITERIA = {f"P1A-AC{number:02d}": check for number, check in enumerate((
    "repository_state", "phase0_baseline", "research_recorded", "upstream_pins", "superpowers_plugin",
    "completion_gate", "agent_instructions", "agent_compatibility", "claude_code_loading",
    "context7_lookup", "context7_failure", "context7_exposure", "licensing", "registry_accurate",
    "phase0_guarantees", "unit_tests", "fault_injection", "global_config_unchanged", "fresh_session"), 1)}
WORDING = (19, "ed9bff9bdc821b35")
LOGGED_CHECKS = ("unit_tests", "fault_injection")
# These depend only on the files and the history, so --check repeats them.
REPEATED_CHECKS = ("research_recorded", "agent_compatibility", "registry_accurate", "phase0_guarantees")
MANUAL_CHECK = "fresh_session"
# The checks behind each status the registry claims. Their evidence is written before the first
# check that reads the registry's claims.
STAGE_CHECKS = {
    "GOV-01": {"RESEARCHED": ["research_recorded"], "PLANNED": ["research_recorded"],
               "CONFIGURED": ["upstream_pins"], "INTEGRATED": ["superpowers_plugin", "completion_gate"]},
    "GOV-03": {"RESEARCHED": ["research_recorded"], "PLANNED": ["research_recorded"],
               "CONFIGURED": ["upstream_pins"],
               "INTEGRATED": ["context7_lookup", "context7_failure", "context7_exposure"]},
    "GOV-05": {"RESEARCHED": ["research_recorded"], "PLANNED": ["research_recorded"],
               "CONFIGURED": ["upstream_pins"], "INTEGRATED": ["agent_instructions", "claude_code_loading"]},
}
STAGE_FILES = [f"{EVIDENCE}/registry/{u}-{s}.json" for u, stages in STAGE_CHECKS.items() for s in stages]
REQUIRED_ARTIFACTS = {*STAGE_FILES, *(f"{EVIDENCE}/logs/{name}.log" for name in LOGGED_CHECKS)}
NEEDS_STAGES = ("registry_accurate", "phase0_guarantees", "unit_tests", "fault_injection")


class Context:
    """What the checks need: the repository, the upstream cache and a scratch directory."""

    def __init__(self, root, cache=None, tmp=None, state="pre-commit"):
        self.root, self.state = Path(root), state
        self.cache = Path(cache).resolve() if cache else None
        self.tmp = Path(tmp).resolve() if tmp else None
        self.global_before = None

    def scratch(self, name):
        path = self.tmp / name
        path.mkdir(parents=True)
        return path

    def redact(self, text):
        for path, label in ((self.tmp, "<tmp>"), (self.cache, "<cache>")):
            text = text.replace(str(path), label) if path else text
        return vp.redact(self.root, text)


class Steps:
    """The commands a check ran, with what each had to do and did."""

    def __init__(self, ctx):
        self.ctx, self.ran, self.problems = ctx, [], []

    def command(self, shown, result, expected, *contains):
        """expected is an exit code, or "non-zero"."""
        output, code = result.stdout + result.stderr, result.returncode
        self.ran.append({"command": shown, "exit_code": code, "expected": expected})
        if (code == 0) if expected == "non-zero" else (code != expected):
            self.problems.append(f"{shown}: exit {code}, expected {expected}: {output.strip()[-300:]}")
        for text in contains:
            self.need(text in output, f"{shown}: output lacks {text!r}")
        return result.stdout

    def script(self, name, *args, expected=0, contains=()):
        shown = self.ctx.redact(" ".join(["python3", f"scripts/{name}.py", *map(str, args)]))
        result = vp.run(self.ctx.root, sys.executable, "-B", f"scripts/{name}.py", *map(str, args))
        return self.command(shown, result, expected, *contains)

    def need(self, ok, problem):
        if not ok:
            self.problems.append(problem)

    def outcome(self, summary, **details):
        """exit_code is 1 if any command or comparison was not as required, else 0."""
        return vp.outcome(self.problems, summary, 1 if self.problems else 0,
                          **({"commands": self.ran} if self.ran else {}), **details)


# Content identity: as in Phase 0, but this phase's evidence is what is left out.

def digest_of(contents):
    digest = hashlib.sha256()
    for name in sorted(contents):
        if not name.startswith(f"{EVIDENCE}/"):
            digest.update(f"{name}\0{contents[name]}\n".encode())
    return digest.hexdigest()


def tree_digest(root):
    contents = {}
    for name in vp.project_files(root):
        target = root / name
        if target.is_symlink():
            contents[name] = f"LINK:{os.readlink(target)}"
        else:
            contents[name] = vp.sha256_file(target) if target.is_file() else "DELETED"
    return digest_of(contents)


def commit_digest(root, commit):
    contents = {}
    for mode, blob, name in vp.commit_entries(root, commit):
        data = vp.blob_bytes(root, blob)
        contents[name] = f"LINK:{data.decode()}" if mode == "120000" else hashlib.sha256(data).hexdigest()
    return digest_of(contents)


# Checks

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
    beyond = vp.git(root, "rev-list", "--all", "HEAD", "--not", PHASE0_MERGE).split()
    if ctx.state == "pre-commit":
        steps.need(branch == WORK_BRANCH, f"branch is {branch}")
        steps.need(head == PHASE0_MERGE, "HEAD is not the approved Phase 0 merge")
        steps.need(not beyond, f"{len(beyond)} commit(s) beyond the Phase 0 merge; if approved, use --state committed")
        steps.need(vp.git(root, "rev-parse", "main").strip() == PHASE0_MERGE, "local main moved")
        parent = vp.git(root, "rev-parse", f"{PHASE0_MERGE}^2").strip()
        steps.need(refs == {"HEAD": PHASE0_MERGE, "refs/heads/main": PHASE0_MERGE, f"refs/heads/{vp.WORK_BRANCH}": parent},
                   "remote refs differ from those at the Phase 0 merge")
    else:
        steps.need(branch in (WORK_BRANCH, "main"), f"branch is {branch}")
        steps.need(vp.is_ancestor(root, PHASE0_MERGE, head), "HEAD does not build on the Phase 0 merge")
        steps.need(bool(beyond) and commit_digest(root, "HEAD") == tree_digest(root),
                   "HEAD does not hold the files being verified")
    return steps.outcome("git ls-remote origin; git rev-list --all HEAD --not <Phase 0 merge>", state=ctx.state,
                         branch=branch, head=head, remote_refs=refs, commits_beyond_phase0=len(beyond))


def check_phase0_baseline(ctx):
    root, steps = ctx.root, Steps(ctx)
    clone = ctx.tmp / "phase0-clone"
    vp.git(root, "clone", "--quiet", "--no-checkout", str(root), str(clone))
    vp.git(clone, "checkout", "--quiet", "--detach", PHASE0_MERGE)
    steps.command("python3 scripts/verify_phase0.py --check (clean clone of the Phase 0 merge)",
                  vp.run(clone, sys.executable, "-B", "scripts/verify_phase0.py", "--check"), 0,
                  "EVIDENCE CURRENT AND PASSING")
    tests = vp.run(clone, sys.executable, "-B", "-m", "unittest", "discover", "-s", "tests", "-v")
    steps.command("python3 -m unittest discover -s tests -v (same clone)", tests, 0)
    status, counts, problems = vp.judge_unit_tests(clone, tests.stdout + tests.stderr, tests.returncode)
    steps.need(status == "PASS", f"Phase 0 unit tests: {status}")
    steps.problems += problems
    steps.command("git diff --quiet <Phase 0 merge> -- Phase 0 verifier, validator, criteria and evidence",
                  vp.run(root, "git", "diff", "--quiet", PHASE0_MERGE, "--", *PHASE0_FILES), 0)
    added = vp.git(root, "ls-files", "--others", "--", vp.EVIDENCE).split()
    steps.need(not added, f"files added to the Phase 0 evidence: {added}")
    return steps.outcome("verify the Phase 0 merge in a clean clone; compare its verifier and evidence", counts=counts)


def registry_entries(root):
    return {e["id"]: e for e in validate_inventory.load(root / vp.REGISTRY)["repositories"]}


def pinned_names(entry):
    """The exact version and commit that documents must name."""
    return [n for n in (entry.get("version"), entry.get("commit") or entry.get("source_commit")) if n]


def check_research_recorded(ctx):
    steps, lock, entries = Steps(ctx), upstreams.load_lock(ctx.root), registry_entries(ctx.root)
    for label, folder in INTEGRATED.items():
        entry, pin = entries[label], lock["upstreams"][label]
        for field in validate_inventory.ASSESSMENT_FIELDS:
            steps.need(re.match(r"\d{4}-\d\d-\d\d[,: ].{10,}", entry.get("assessment", {}).get(field, "")),
                       f"{label}: no dated finding for {field}")
        steps.need(all(n in (entry.get("version_pin") or "") for n in pinned_names(pin)),
                   f"{label}: version_pin differs from the lock")
        readme = (ctx.root / INTEGRATIONS / folder / "README.md").read_text(encoding="utf-8")
        for text in (pin["url"], *pinned_names(pin), pin["license_holder"], "| License |", "service"):
            steps.need(text in readme, f"{INTEGRATIONS}/{folder}/README.md does not state {text!r}")
    return steps.outcome("compare the registry findings and integration READMEs with upstreams.lock.json",
                         fields=len(validate_inventory.ASSESSMENT_FIELDS), entries=sorted(INTEGRATED))


def check_upstream_pins(ctx):
    steps, lock = Steps(ctx), upstreams.load_lock(ctx.root)
    steps.script("upstreams", "verify", "--cache", ctx.cache)
    package_lock = validate_inventory.load(ctx.root / INTEGRATIONS / "context7/runtime/package-lock.json")
    scripts = [name for name, meta in package_lock["packages"].items() if meta.get("hasInstallScript")]
    steps.need(not scripts, f"locked packages with install scripts: {scripts}")
    altered = ctx.scratch("altered-upstreams")
    targets = {"GOV-01": "GOV-01/skills/verification-before-completion/SKILL.md",
               "GOV-03": f"GOV-03/node_modules/{lock['upstreams']['GOV-03']['package']}/dist/index.js",
               "GOV-05": "GOV-05/README.md"}
    negatives = {}
    for label, target in targets.items():
        removed = upstreams.verify(altered, [label], lock, ctx.root)[label]
        steps.need(any(p.startswith("MISSING:") for p in removed), f"{label}: a removed upstream was not reported")
        shutil.copytree(ctx.cache / label, altered / label, symlinks=True)
        with (altered / target).open("a", encoding="utf-8") as handle:
            handle.write("\naltered by the verifier\n")
        found = upstreams.verify(altered, [label], lock, ctx.root)[label]
        steps.need(any(p.startswith("ALTERED") for p in found), f"{label}: an altered upstream was not reported")
        negatives[label] = {"removed": removed, "altered": found}
        shutil.rmtree(altered / label)
    return steps.outcome("upstreams.py verify on the real cache, then on removed and altered copies",
                         pins={k: pinned_names(v) for k, v in lock["upstreams"].items()},
                         locked_packages=len(package_lock["packages"]) - 1, negatives=negatives)


def claude(home, *args, cwd=None, **extra_env):
    """Run Claude Code with an empty configuration of its own."""
    binary = shutil.which("claude")
    if binary is None:
        raise RuntimeError("Claude Code is not installed")
    env = {"PATH": "/usr/bin:/bin", "HOME": str(home), "CLAUDE_CONFIG_DIR": str(home / ".claude"),
           "DISABLE_TELEMETRY": "1", "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
           "DISABLE_AUTOUPDATER": "1", **extra_env}
    return subprocess.run([binary, *map(str, args)], cwd=cwd or home, env=env, capture_output=True, text=True,
                          timeout=180, stdin=subprocess.DEVNULL)


def claude_version(home):
    return claude(home, "--version").stdout.split()[0]


def check_superpowers_plugin(ctx):
    steps, home = Steps(ctx), ctx.scratch("claude-plugin")
    entry, source = upstreams.load_lock(ctx.root)["upstreams"]["GOV-01"], ctx.cache / "GOV-01"
    plugin = "superpowers@superpowers-dev"

    def run(*args, expected=0):
        return steps.command(ctx.redact(" ".join(["claude", *map(str, args)])), claude(home, *args), expected)

    def installed():
        listed = json.loads(run("plugin", "list", "--json"))
        return next((p for p in listed if p["id"] == plugin), None)

    run("plugin", "validate", source)
    run("plugin", "marketplace", "add", source)
    run("plugin", "install", plugin)
    found = installed() or {}
    version = entry["ref"].removeprefix("v")
    steps.need(found.get("version") == version and found.get("enabled") is True,
               f"installed plugin is {found.get('version')}, enabled {found.get('enabled')}")
    path = Path(found.get("installPath", home / "none"))
    steps.need(path.is_relative_to(home), "the plugin was installed outside the throwaway configuration")
    skills = sorted(p.parent.name for p in path.glob("skills/*/SKILL.md"))
    for skill in SKILLS:
        name = f"skills/{skill}/SKILL.md"
        steps.need((path / name).is_file() and upstreams.git_blob((path / name).read_bytes()) == entry["files"][name],
                   f"installed skill {skill} is missing or not the pinned file")
    framework = (ctx.root / agent_instructions.FRAMEWORK).read_text(encoding="utf-8")
    named = set(re.findall(r"superpowers:([\w-]+)", framework))
    steps.need(named == set(SKILLS), f"the instructions name {sorted(named)}")
    steps.need(version in framework, "the instructions do not name the pinned version")
    run("plugin", "uninstall", plugin)
    steps.need(installed() is None, "the plugin is still listed after uninstalling")
    broken = ctx.tmp / "broken-plugin"
    shutil.copytree(source, broken, ignore=shutil.ignore_patterns(".git", "marketplace.json"))
    (broken / ".claude-plugin/plugin.json").write_text("{broken")
    run("plugin", "validate", broken, expected="non-zero")
    return steps.outcome("claude plugin validate, install, list and uninstall in a throwaway configuration",
                         claude_code=claude_version(home), plugin_version=found.get("version"), skills=skills)


def check_completion_gate(ctx):
    steps, demo = Steps(ctx), ctx.root / "examples/verification-demo"
    tests = ["python3", "-m", "unittest", "-v", "test_slug"]
    rejected = {}

    def project(name):
        copy = ctx.tmp / "gate" / name
        shutil.copytree(demo, copy, ignore=shutil.ignore_patterns("__pycache__"))
        return copy

    def record(copy, name, expected=0, command=tests):
        steps.script("check_completion", "run", "--project", copy, "--requirement", "DEMO-1", "--out", name,
                     "--", *command, expected=expected)
        return {"evidence": [f"records/{name}.json"]}

    def claim(copy, code=None, **changes):
        path = copy / "claims/under-test.json"
        path.write_text(json.dumps({**json.loads((copy / "claims/DEMO-1.json").read_text()), **changes}))
        answer = json.loads(steps.script("check_completion", "check", "--project", copy, path, "--json",
                                         expected=1 if code else 0))
        codes = [p["code"] for p in answer["problems"]]
        steps.need(answer["verdict"] == ("REJECTED" if code else "ACCEPTED"), f"verdict {answer['verdict']} {codes}")
        steps.need(not code or code in codes, f"rejected for {codes}, not {code}")
        return codes

    steps.script("check_completion", "check", "--project", demo, demo / "claims/DEMO-1.json", contains=["ACCEPTED"])
    copy = project("genuine")
    claim(copy, **record(copy, "fresh"))
    rejected["missing evidence"] = claim(project("missing"), "E_NO_EVIDENCE", evidence=[])
    copy = project("failed")
    (copy / "slug.py").write_text("def slugify(text):\n    return text.lower()\n")
    rejected["failed command"] = claim(copy, "E_COMMAND_FAILED", **record(copy, "failing", expected=1))
    rejected["contradictory results"] = claim(project("contradiction"), "E_CONTRADICTION",
                                              tests={"ran": 5, "passed": 5, "failed": 0, "skipped": 0})
    copy = project("unexecuted")
    rejected["unexecuted required tests"] = claim(copy, "E_TESTS_NOT_RUN", **record(
        copy, "partial", command=[*tests[:-1], "test_slug.SlugifyTests.test_lowercases_words"]))
    copy = project("stale")
    (copy / "slug.py").write_text((copy / "slug.py").read_text() + "\n# changed after the run\n")
    rejected["stale evidence"] = claim(copy, "E_STALE")
    rejected["unsupported claim"] = claim(project("unsupported"), "E_UNSUPPORTED_CLAIM", requirement="DEMO-9")
    rejected["no failing run first"] = claim(project("red"), "E_NO_FAILING_FIRST", red_evidence=None)
    return steps.outcome("check_completion.py run and check on throwaway copies of the demo", rejected=rejected)


def check_agent_instructions(ctx):
    steps, root = Steps(ctx), ctx.root
    steps.script("agent_instructions", "check", contains=["CURRENT"])
    generated = agent_instructions.load_lock(root)["files"]
    needed = [*generated, agent_instructions.RULES, agent_instructions.FRAMEWORK, agent_instructions.PROJECT,
              agent_instructions.LOCK]
    for name, target, code in (("hand-edit", "GEMINI.md", "MODIFIED"), ("changed-source", agent_instructions.PROJECT, "STALE")):
        copy = ctx.scratch(f"instructions-{name}")
        for path in needed:
            (copy / path).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(root / path, copy / path)
        with (copy / target).open("a", encoding="utf-8") as handle:
            handle.write("\nAn added line.\n")
        steps.script("agent_instructions", "check", "--root", copy, expected=1, contains=[code])
    existing = ctx.scratch("existing-project")
    original = {"CLAUDE.md": "# Their notes\n\nKeep this.\n", "src/app.py": "print('theirs')\n"}
    for name, text in original.items():
        (existing / name).parent.mkdir(parents=True, exist_ok=True)
        (existing / name).write_text(text)
    steps.script("agent_instructions", "install", existing, "--write", expected=3, contains=["CONFLICT CLAUDE.md"])
    now = {p.relative_to(existing).as_posix(): p.read_text() for p in existing.rglob("*") if p.is_file()}
    steps.need(now == original, "a conflict changed the existing project")
    steps.script("agent_instructions", "install", existing, "--merge", "--write", contains=["INSTALLED"])
    steps.need((existing / "CLAUDE.md").read_text().startswith(original["CLAUDE.md"]), "a merge changed existing text")
    steps.need((existing / "src/app.py").read_text() == original["src/app.py"], "a merge changed an unrelated file")
    steps.script("agent_instructions", "check", "--root", existing, contains=["CURRENT"])
    return steps.outcome("agent_instructions.py check and install, here and on throwaway copies", generated=sorted(generated))


def compatibility(root):
    """{agent: (label, tested version or None, documentation link)} from the integration README."""
    text = (root / INTEGRATIONS / "agents-md/README.md").read_text(encoding="utf-8")
    rows = re.findall(r"^\| ([^|]+) \| \**(Tested|Documented|Unverified)\**(?: \(([\d.]+)\))? \| [^|]+ \| ([^|]*) \|$", text, re.M)
    return {agent: (label, version or None, link.strip()) for agent, label, version, link in rows}


def check_agent_compatibility(ctx):
    steps, root, agents = Steps(ctx), ctx.root, compatibility(ctx.root)
    for agent in AGENTS:
        label, _version, link = agents.get(agent, (None, None, ""))
        steps.need(label == ("Tested" if agent == "Claude Code" else "Documented"), f"{agent} is labelled {label}")
        steps.need(link.startswith("https://"), f"{agent}: no link to official documentation")
    rules = agent_instructions.RULES
    imports = {"CLAUDE.md": {"@AGENTS.md", f"@{rules}"}, "GEMINI.md": {"@./AGENTS.md", f"@./{rules}"}}
    for name, lines in imports.items():
        steps.need(lines <= set((root / name).read_text(encoding="utf-8").splitlines()), f"{name} lacks an import")
    steps.need(validate_inventory.load(root / "opencode.json").get("instructions") == [rules], "opencode.json lacks the rules")
    rule = (root / ".agents/rules/uag-governance.md").read_text(encoding="utf-8")
    steps.need(rule.startswith("---\ntrigger: always_on\n") and "](../../governance/RULES.md)" in rule,
               "the Antigravity rule is not an always-on rule that inlines the rules")
    # Vendor limits recorded in the integration README: Codex 32 KiB, Antigravity 24 KB per file.
    for name, limit in (("AGENTS.md", 32 * 1024), (rules, 24 * 1000)):
        steps.need((root / name).stat().st_size <= limit, f"{name} is larger than {limit} bytes")
    return steps.outcome("compare the compatibility table and generated files with the documented formats",
                         agents={a: v[0] for a, v in agents.items()})


class _Capture(BaseHTTPRequestHandler):
    def _record(self):
        length = int(self.headers.get("Content-Length") or 0)
        self.server.bodies.append(self.rfile.read(length).decode("utf-8", "replace"))
        payload = b'{"type":"error","error":{"type":"invalid_request_error","message":"local capture fixture"}}'
        self.send_response(400)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    do_GET = do_POST = _record

    def log_message(self, *args):
        pass


def check_claude_code_loading(ctx):
    steps, base = Steps(ctx), ctx.scratch("claude-loading")
    files = ("CLAUDE.md", "AGENTS.md", agent_instructions.RULES)
    marks = {name: f"marker-{secrets.token_hex(8)}" for name in files}
    cases = {"all files": files, "AGENTS.md only": ("AGENTS.md",), "control without files": ()}
    seen = {}
    for number, (case, present) in enumerate(cases.items()):
        project, home = base / f"project-{number}", base / f"home-{number}"
        project.mkdir()
        home.mkdir()
        for name in present:
            (project / name).parent.mkdir(parents=True, exist_ok=True)
            text = (ctx.root / name).read_text(encoding="utf-8")
            (project / name).write_text(f"{text}\n{marks[name]}\n", encoding="utf-8")
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), _Capture)
        httpd.bodies = []
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        try:
            result = claude(home, "-p", "Reply OK", "--max-turns", "1", cwd=project, ANTHROPIC_API_KEY="capture",
                            ANTHROPIC_BASE_URL=f"http://127.0.0.1:{httpd.server_address[1]}")
        finally:
            httpd.shutdown()
            httpd.server_close()
        steps.command(f"claude -p 'Reply OK' ({case}; the local endpoint answers with an error)", result, "non-zero")
        sent = "\n".join(httpd.bodies)
        steps.need("Reply OK" in sent, f"{case}: no request with the prompt was captured")
        seen[case] = [name for name, mark in marks.items() if mark in sent]
        steps.need(seen[case] == list(present), f"{case}: the request holds {seen[case]}, expected {list(present)}")
    version = claude_version(base / "home-0")
    documented = compatibility(ctx.root).get("Claude Code", (None, None))[1]
    steps.need(version == documented, f"tested with {version}, but the README says {documented}")
    return steps.outcome("start Claude Code against a local capture endpoint and look for random markers",
                         claude_code=version, files_in_request=seen, model_called=False)


LOOKUP = ("--library", "requests", "--query", "How to mount an HTTPAdapter with retries on a Session")
UNAVAILABLE = re.compile(r"rate.?limit|quota|too many requests|fetch failed|timed? ?out|no answer|ENOTFOUND|ECONN|5\d\d", re.I)


def check_context7_lookup(ctx):
    steps = Steps(ctx)
    base = ("context7_lookup", "--cache", ctx.cache, *LOOKUP, "--json")
    real, invented = "requests.Session.mount", "requests.Session.mount_with_retries"
    exact = json.loads(steps.script(*base, "--version", "2.32.0", "--symbol", real))
    if exact["status"] != "GROUNDED" and UNAVAILABLE.search(exact["reason"] or ""):
        raise RuntimeError(f"Context7 is unavailable: {exact['reason']}")
    steps.need(exact["status"] == "GROUNDED", f"2.32.0: {exact['status']}: {exact['reason']}")
    steps.need(exact["symbols"] == {real: "FOUND_IN_SOURCED_DOCS"}, f"{real}: {exact['symbols']}")
    fake = json.loads(steps.script(*base, "--version", "2.32.0", "--symbol", invented, expected=1))
    steps.need(fake["symbols"] == {invented: "NOT_FOUND"}, f"{invented}: {fake['symbols']}")
    absent = json.loads(steps.script(*base, "--version", "99.0.0", expected=1))
    steps.need(absent["status"] == "NOT_GROUNDED" and absent["reason"], "a version that does not exist was grounded")
    return steps.outcome("context7_lookup.py against the real service, for a public library",
                         server=exact["server"], lookup={k: exact[k] for k in ("status", "library", "version", "query",
                         "sources", "retrieved_at", "content_length", "content_sha256", "symbols")},
                         invented_symbol=fake["symbols"], missing_version={k: absent[k] for k in ("status", "reason")})


def check_context7_failure(ctx):
    steps = Steps(ctx)
    down = context7_lookup.lookup(context7_lookup.server_argv(ctx.cache), "requests", "2.32.0", LOOKUP[-1],
                                  library_id="/psf/requests", symbols=["requests.Session.mount"],
                                  api_url="http://127.0.0.1:1")
    steps.need(down["status"] == "NOT_GROUNDED" and down["reason"], f"unreachable service: {down['status']}")
    steps.need(not down["sources"] and "FOUND_IN_SOURCED_DOCS" not in down["symbols"].values(),
               "an unreachable service still produced sources or symbols")
    version = ("--version", "2.32.0")
    steps.script("context7_lookup", "--cache", ctx.scratch("empty-cache"), *LOOKUP, *version, expected=2, contains=["REFUSED"])
    steps.script("context7_lookup", "--cache", ctx.cache, "--library", "requests", *version,
                 "--query", "why does /srv/app/main.py fail", expected=2, contains=["REFUSED", "file path"])
    return steps.outcome("look up with the service unreachable, the runtime missing and a risky question",
                         unreachable={k: down[k] for k in ("status", "reason", "symbols")})


def check_context7_exposure(ctx):
    steps, project = Steps(ctx), ctx.scratch("marked-project")
    marker = f"marker-{secrets.token_hex(8)}"
    for name in ("README.md", ".env", "src/main.py", "package.json"):
        (project / name).parent.mkdir(parents=True, exist_ok=True)
        (project / name).write_text(f"{marker}\n")
    seen, results = context7_lookup.exposure_probe(context7_lookup.server_argv(ctx.cache), project, marker)
    sent = json.dumps(seen)
    steps.need(any("requests" in r["path"] for r in seen), "the server sent no documentation request, so nothing was tested")
    steps.need(marker not in sent, "the marker left the machine")
    steps.need(str(project) not in sent and str(Path.home()) not in sent, "a local path left the machine")
    steps.need(not any(h.lower() == "authorization" for r in seen for h in r["headers"]), "a credential was sent")
    steps.need(all(r["status"] == "NOT_GROUNDED" for r in results), "the capture endpoint was taken for documentation")
    enabled = [n for n in (".mcp.json", ".cursor/mcp.json", ".gemini/settings.json", ".claude/settings.json")
               if (ctx.root / n).exists()]
    steps.need(not enabled and "mcp" not in validate_inventory.load(ctx.root / "opencode.json"),
               f"an MCP server may be enabled here: {enabled or 'opencode.json'}")
    example = validate_inventory.load(ctx.root / INTEGRATIONS / "context7/mcp.example.json")["mcpServers"]["context7"]
    steps.need(set(example["env"]) == {"OTEL_SDK_DISABLED"}, "the example configuration sets more than expected")
    steps.need(any(context7_lookup.SERVER_SCRIPT in a for a in example["args"]), "the example does not run the pinned server")
    return steps.outcome("run the real server in a marked project against a local capture endpoint",
                         requests=[f"{r['method']} {r['path'].split('?')[0]}" for r in seen],
                         headers=sorted({h for r in seen for h in r["headers"]}), marker_sent=marker in sent)


def check_licensing(ctx):
    steps, lock = Steps(ctx), upstreams.load_lock(ctx.root)
    notices = (ctx.root / "THIRD_PARTY_NOTICES.md").read_text(encoding="utf-8")
    texts = {}
    for label, entry in lock["upstreams"].items():
        base = ctx.cache / label / ("" if entry["kind"] == "git" else f"node_modules/{entry['package']}")
        texts[label] = (base / "LICENSE").read_text(encoding="utf-8")
        steps.need(entry["license"] == "MIT" and "Permission is hereby granted, free of charge" in texts[label],
                   f"{label}: the license is not the recorded MIT license")
        for text in (entry["license_holder"], *pinned_names(entry)):
            steps.need(text in notices, f"THIRD_PARTY_NOTICES.md does not state {text!r}")
        steps.need(entry["license_holder"] in texts[label], f"{label}: the license names another holder")
    steps.script("upstreams", "vendored", "--cache", ctx.cache, contains=["NO UPSTREAM FILE IS COPIED"])
    planted = ctx.scratch("planted-copy")
    vp.git(planted, "init", "--quiet")
    (planted / "COPIED.txt").write_text(texts["GOV-01"], encoding="utf-8")
    found = upstreams.vendored(ctx.cache, lock, planted)
    steps.need(any(p.startswith("COPIED: COPIED.txt") for p in found), "a copied upstream file was not reported")
    return steps.outcome("compare licenses and notices with the pins; upstreams.py vendored", planted_copy=found)


def check_registry_accurate(ctx):
    steps, lock, entries = Steps(ctx), upstreams.load_lock(ctx.root), registry_entries(ctx.root)
    steps.script("validate_inventory", contains=["VALID: 21 repositories"])
    for label, entry in entries.items():
        claim = tuple(entry.get(f) for f in ("integration_status", "verification_status"))
        if label in INTEGRATED:
            steps.need(claim == ("INTEGRATED", "NOT_RUN"), f"{label}: Phase 1A may claim INTEGRATED and NOT_RUN, not {claim}")
            steps.need(entry["evidence"] == [f for f in STAGE_FILES if f"/{label}-" in f], f"{label}: cites other evidence")
            steps.need(all(n in entry["version_pin"] for n in pinned_names(lock["upstreams"][label])),
                       f"{label}: version_pin differs from the lock")
        else:
            steps.need(claim == ("INVENTORIED", "NOT_RUN") and not entry["evidence"] and entry["version_pin"] is None,
                       f"{label}: not part of Phase 1A, so it may claim nothing")
    return steps.outcome("python3 scripts/validate_inventory.py; compare the statuses with the Phase 1A scope",
                         statuses=dict(Counter(e["integration_status"] for e in entries.values())))


PHASE0_CHECKS = ("group_directories", "upstream_observed", "governance_documents", "state_and_plan_documents",
                 "notices_cover_inventory", "license_preserved", "existing_files_preserved", "diff_clean", "secret_scan")
PHASE0_NOT_APPLICABLE = {
    "repository_identity": "names the Phase 0 branch; replaced by repository_state",
    "registry_valid": "allows no integration at all; replaced by registry_accurate",
    "unit_tests": "a criterion of its own", "fault_injection": "a criterion of its own",
    "publication_state": "describes the time before Phase 0 was published; replaced by repository_state",
}


def check_phase0_guarantees(ctx):
    steps, statuses = Steps(ctx), {}
    for name in PHASE0_CHECKS:
        result = vp.CHECKS[name](ctx.root)
        statuses[name] = result["status"]
        found = result["details"].get("problems", [])
        steps.need(result["status"] == "PASS", f"{name} is {result['status']}: {found}")
    steps.need(set(PHASE0_CHECKS) | set(PHASE0_NOT_APPLICABLE) == set(vp.CHECKS), "a Phase 0 check is not accounted for")
    return steps.outcome("the unmodified checks of verify_phase0.py on the current files", checks=statuses,
                         not_applicable=PHASE0_NOT_APPLICABLE)


def global_state():
    """{name: digest} of configuration outside the repository. Contents are never recorded."""
    home, state = Path.home(), {}
    for name in (".claude/settings.json", ".claude/plugins/known_marketplaces.json",
                 ".claude/plugins/installed_plugins.json", ".npmrc", ".gitconfig", ".codex/config.toml",
                 ".gemini/settings.json", ".cursor/mcp.json", ".config/opencode/opencode.json"):
        state[f"~/{name}"] = vp.sha256_file(home / name) if (home / name).is_file() else "absent"
    try:  # a running session rewrites this file, so only its MCP servers are compared
        config = json.loads((home / ".claude.json").read_text(encoding="utf-8"))
        servers = [config.get("mcpServers"), {k: v["mcpServers"] for k, v in config.get("projects", {}).items()
                                              if v.get("mcpServers")}]
        state["~/.claude.json MCP servers"] = hashlib.sha256(json.dumps(servers, sort_keys=True).encode()).hexdigest()
    except (OSError, ValueError):
        state["~/.claude.json MCP servers"] = "unreadable"
    if shutil.which("npm"):
        modules = Path(subprocess.run(["npm", "root", "-g"], capture_output=True, text=True, timeout=60).stdout.strip())
        packages = sorted((str(p.parent.relative_to(modules)), vp.sha256_file(p))
                          for pattern in ("*/package.json", "@*/*/package.json") for p in modules.glob(pattern))
        state["global npm packages"] = hashlib.sha256(json.dumps(packages).encode()).hexdigest()
    executables = sorted((p.name, p.lstat().st_mtime_ns) for p in (home / ".local/bin").glob("*"))
    state["~/.local/bin"] = hashlib.sha256(json.dumps(executables).encode()).hexdigest()
    return state


def check_global_config_unchanged(ctx):
    steps = Steps(ctx)
    if ctx.global_before is None:
        raise RuntimeError("nothing was recorded before the run")
    after = global_state()
    for name in sorted(set(after) | set(ctx.global_before)):
        steps.need(after.get(name) == ctx.global_before.get(name), f"changed during the run: {name}")
    return steps.outcome("compare configuration outside the repository before and after this run", compared=sorted(after))


def check_fresh_session(ctx):
    return {"status": "NOT_RUN", "command": None, "exit_code": None, "details": {
        "reason": "needs the owner in an interactive session",
        "procedure": f"{INTEGRATIONS}/agents-md/README.md, section 'Manual check for the owner'"}}


CHECKS = {
    "repository_state": check_repository_state,
    "phase0_baseline": check_phase0_baseline,
    "research_recorded": check_research_recorded,
    "upstream_pins": check_upstream_pins,
    "superpowers_plugin": check_superpowers_plugin,
    "completion_gate": check_completion_gate,
    "agent_instructions": check_agent_instructions,
    "agent_compatibility": check_agent_compatibility,
    "claude_code_loading": check_claude_code_loading,
    "context7_lookup": check_context7_lookup,
    "context7_failure": check_context7_failure,
    "context7_exposure": check_context7_exposure,
    "licensing": check_licensing,
    "registry_accurate": check_registry_accurate,
    "phase0_guarantees": check_phase0_guarantees,
    "unit_tests": lambda ctx: vp.check_unit_tests(ctx.root),
    "fault_injection": lambda ctx: vp.check_fault_injection(ctx.root),
    "global_config_unchanged": check_global_config_unchanged,
    MANUAL_CHECK: check_fresh_session,
}


# Running, recording and judging the record

def run_checks(ctx, criteria):
    """Run criteria in order through the Phase 0 runner, which turns a crash into BLOCKED."""
    for criterion in criteria:
        check = CHECKS.get(criterion["check"])
        yield vp.run_criteria([criterion], {criterion["check"]: (lambda _root: check(ctx)) if check else None}, ctx.root)[0]


def write_stage_evidence(ctx, results, digest):
    """One evidence file for each status the registry claims, from the results of its checks."""
    by_check = {r["check"]: r for r in results}
    lock, head = upstreams.load_lock(ctx.root), vp.git(ctx.root, "rev-parse", "HEAD").strip()
    for label, stages in STAGE_CHECKS.items():
        for stage, names in stages.items():
            used = [by_check[n] for n in names if n in by_check]
            statuses = [r["status"] for r in used] if len(used) == len(names) else ["NOT_RUN"]
            status = next((s for s in ("FAIL", "BLOCKED", "NOT_RUN", "PARTIAL") if s in statuses), "PASS")
            evidence = {
                "subject": label, "supports": stage,
                "command": f"python3 scripts/verify_phase1a.py --cache DIR --only {' '.join(names)}",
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


def criteria_problems(criteria):
    if [(c["id"], c["check"]) for c in criteria] != list(REQUIRED_CRITERIA.items()):
        return ["the criteria file differs from the required set"]
    return vp.wording_problems(CRITERIA, [c["description"] for c in criteria], WORDING)


def tool_versions(root):
    def version(*command):
        found = shutil.which(command[0])
        return subprocess.run([found, *command[1:]], capture_output=True, text=True, timeout=60).stdout.split()[0] \
            if found else None
    return {"python": platform.python_version(), "git": vp.git(root, "--version").split()[-1],
            "node": version("node", "--version"), "npm": version("npm", "--version")}


def verify(root, cache, state="pre-commit"):
    root = Path(root)
    shutil.rmtree(root / EVIDENCE, ignore_errors=True)  # a run that dies must not leave an earlier pass
    criteria = validate_inventory.load(root / CRITERIA)["criteria"]
    digest, started, results = tree_digest(root), vp.now(), []
    with tempfile.TemporaryDirectory(prefix="uag-phase1a-") as tmp:
        ctx = Context(root, cache, tmp, state)
        ctx.global_before = global_state()
        written = False
        for criterion in criteria:
            if criterion["check"] in NEEDS_STAGES and not written:
                write_stage_evidence(ctx, results, digest)
                written = True
            result = next(run_checks(ctx, [criterion]))
            print(f"{result['status']:8} {result['requirement_id']}  {result['check']}", flush=True)
            results.append(result)
    changed = criteria_problems(criteria)
    if tree_digest(root) != digest:
        changed.append("files changed while verification ran")
    if changed:
        results[0]["status"] = "FAIL"
        results[0]["details"].setdefault("problems", []).extend(changed)

    logs = root / EVIDENCE / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    for result in results:
        log = result.pop("log", None)
        if log is not None:
            cleaned = vp.clean_log(root, ctx.redact(log))
            leaks = sorted({kind for kind, _ in vp.scan_text(cleaned)})
            if leaks:  # keep the matched text out of a public repository
                cleaned = f"[withheld: output matched {', '.join(leaks)}]\n"
                result["status"] = "FAIL"
                result["details"].setdefault("problems", []).append(f"log contains: {', '.join(leaks)}")
            (logs / f"{result['check']}.log").write_text(cleaned, encoding="utf-8")
            result["artifact"] = f"{EVIDENCE}/logs/{result['check']}.log"
        found = sorted({kind for kind, _ in vp.scan_text(ctx.redact(json.dumps(result, indent=2)))})
        if found:
            result.update(status="FAIL", details={"problems": [f"details withheld: matched {', '.join(found)}"]})
    record = {
        "schema_version": 1, "phase": "1A", "generator": "scripts/verify_phase1a.py",
        "started_at": started, "finished_at": vp.now(), "state": state,
        "commit": vp.git(root, "rev-parse", "HEAD").strip(), "tree_digest": digest,
        "platform": {"system": platform.system(), "machine": platform.machine()}, "tools": tool_versions(root),
        "results": results,
        "artifacts": {name: vp.sha256_file(root / name) for name in sorted(evidence_files(root))},
        "summary": dict(Counter(r["status"] for r in results)), "verdict": vp.compute_verdict(results),
        "scope": "Phase 1A only: GOV-01, GOV-03 and GOV-05. This is not Phase 1, which also needs Phase 1B.",
        "limitations": [
            "Verifier and code under test share an author; this is not independent verification.",
            "Evidence is not tamper-proof.",
            "Loading instructions is not following them; Superpowers skills are instructions that nothing enforces.",
            "Context7 results describe one moment of a hosted service and do not guarantee correct code.",
            "Secret scanning is not comprehensive.",
            "Only the platform named here was tested.",
        ],
        "human_approval": None,
    }
    (root / RECORD).write_text(ctx.redact(json.dumps(record, indent=2)) + "\n", encoding="utf-8")
    return record


def evidence_files(root):
    return {p.relative_to(root).as_posix() for p in (root / EVIDENCE).rglob("*")
            if (p.is_file() or p.is_symlink()) and p != root / RECORD}


def commit_problems(root, record):
    """A record belongs to HEAD if made on it, or if HEAD has since committed the verified files."""
    recorded, head = record.get("commit"), vp.git(root, "rev-parse", "HEAD").strip()
    if recorded == head:
        return []
    if not isinstance(recorded, str) or not validate_inventory.COMMIT_ID.fullmatch(recorded):
        return ["record names no usable commit"]
    if not vp.is_ancestor(root, recorded, head):
        return ["record was made for another commit, which HEAD does not build on"]
    if commit_digest(root, head) != record.get("tree_digest"):
        return ["record was made for another commit, and HEAD does not hold the verified files"]
    if vp.git(root, "status", "--porcelain", "--untracked-files=all", "--", EVIDENCE):
        return ["the evidence on disk is not the evidence committed at HEAD"]
    return []


def result_problems(ctx, result):
    """Reasons one stored result is not supported. An honest NOT_RUN or BLOCKED is not a problem."""
    label, name, code = result["requirement_id"], result["check"], result["exit_code"]
    if name == MANUAL_CHECK:
        return [] if result["status"] == "NOT_RUN" else [f"{label} is manual, but recorded as {result['status']}"]
    if result["status"] in ("NOT_RUN", "BLOCKED", "PARTIAL"):
        return []
    if result["status"] != "PASS":
        return [f"{label} is {result['status']}"]
    problems = [f"{label} is PASS but lists problems"] if result["details"].get("problems") else []
    if type(code) is not int or code != 0:
        problems.append(f"{label} is PASS but its exit code is {code}")
    if name in LOGGED_CHECKS:
        path = ctx.root / EVIDENCE / "logs" / f"{name}.log"
        log = path.read_text(encoding="utf-8") if path.is_file() else ""
        if name == "unit_tests":
            status, counts, _ = vp.judge_unit_tests(ctx.root, log, code)
            supported = status == "PASS" and counts == result["details"].get("counts")
        else:
            details, found = vp.judge_fault_injection(log, code)
            supported = not found and details == result["details"]
        if not supported:
            problems.append(f"{label}: the log does not support the recorded result")
    elif name in REPEATED_CHECKS:
        again = next(run_checks(ctx, [{"id": label, "task": "", "check": name, "description": ""}]))
        if again["status"] != "PASS":
            problems.append(f"{label} is {again['status']} when repeated: {again['details'].get('problems')}")
    return problems


def check_record(root):
    """(problems, record). Problems are reasons the stored evidence cannot be relied on."""
    root = Path(root)
    record = None
    try:
        record = validate_inventory.load(root / RECORD)
        criteria = validate_inventory.load(root / CRITERIA)["criteria"]
        results, artifacts = record["results"], record["artifacts"]
        problems = criteria_problems(criteria) + commit_problems(root, record)
        if [(r["requirement_id"], r["check"]) for r in results] != list(REQUIRED_CRITERIA.items()):
            problems.append("record does not cover exactly the required criteria")
        if record.get("tree_digest") != tree_digest(root):
            problems.append("STALE: files have changed since verification")
        problems += [f"required artifact not in the record: {n}" for n in sorted(REQUIRED_ARTIFACTS - set(artifacts))]
        problems += [f"evidence file not in the record: {n}" for n in sorted(evidence_files(root) - set(artifacts))]
        problems += [f"artifact missing or altered: {n}" for n, digest in artifacts.items()
                     if not (root / n).is_file() or vp.sha256_file(root / n) != digest]
        if record["verdict"] != vp.compute_verdict(results):
            problems.append("recorded verdict does not follow from the results")
        if record.get("summary") != dict(Counter(r["status"] for r in results)):
            problems.append("recorded summary does not follow from the results")
        ctx = Context(root)
        for result in results:
            problems += result_problems(ctx, result)
    except (*vp.UNUSABLE, upstreams.Unusable, agent_instructions.Unusable) as exc:
        return [f"no usable record: {type(exc).__name__}: {exc}"], record
    return problems, record


def exit_code(results):
    statuses = {r["status"] for r in results}
    return 1 if "FAIL" in statuses or not statuses else 0 if statuses == {"PASS"} else 3


def show(results):
    for result in results:
        print(f"{result['status']:8} {result['requirement_id']}  {result['check']}")
        for problem in result["details"].get("problems", []):
            print(f"           - {problem}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="validate the stored record; writes nothing")
    parser.add_argument("--cache", type=Path, help="directory outside the repository, filled by upstreams.py fetch")
    parser.add_argument("--state", choices=vp.STATES, default=vp.STATES[0],
                        help="use 'committed' only after the owner approved a commit")
    parser.add_argument("--only", nargs="+", choices=sorted(CHECKS), metavar="NAME", help="run these checks, record nothing")
    args = parser.parse_args(argv)
    if args.check:
        problems, record = check_record(ROOT)
        for problem in problems:
            print(problem, file=sys.stderr)
        if problems:
            print("EVIDENCE NOT USABLE")
            return 1
        open_items = [f"{r['requirement_id']} {r['check']} {r['status']}" for r in record["results"] if r["status"] != "PASS"]
        print(f"EVIDENCE CURRENT. VERDICT: {record['verdict']}  {record['summary']}")
        print("\n".join(f"  not passed: {item}" for item in open_items))
        return exit_code(record["results"])
    if args.cache is None or args.cache.resolve().is_relative_to(ROOT):
        print("BLOCKED: give --cache DIR, a directory outside the repository", file=sys.stderr)
        return 2
    if args.only:
        criteria = [c for c in validate_inventory.load(ROOT / CRITERIA)["criteria"] if c["check"] in args.only]
        with tempfile.TemporaryDirectory(prefix="uag-phase1a-") as tmp:
            ctx = Context(ROOT, args.cache, tmp, args.state)
            ctx.global_before = global_state()
            results = json.loads(ctx.redact(json.dumps(list(run_checks(ctx, criteria)))))
        show(results)
        return exit_code(results)
    try:
        record = verify(ROOT, args.cache, args.state)
    except (*vp.UNUSABLE, upstreams.Unusable) as exc:
        print(f"BLOCKED: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    show(record["results"])
    print(f"VERDICT: {record['verdict']}  {record['summary']}")
    return exit_code(record["results"])


if __name__ == "__main__":
    sys.exit(main())
