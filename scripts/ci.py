#!/usr/bin/env python3
"""Run the required checks of a project on a candidate revision, and decide whether it may pass.

    ci.py plan    --base DIR                                          the checks, for a workflow matrix
    ci.py prepare --check NAME --cache DIR [--candidate DIR]          network: fetch the pinned tools it needs
    ci.py check   --check NAME --base DIR --candidate DIR --cache DIR --results DIR
    ci.py gate    --base DIR --candidate DIR --results DIR --jobs JSON [--reviews FILE] [--commit SHA]
    ci.py run     --base DIR --candidate DIR --cache DIR --results DIR [--reviews FILE]   all checks and the gate
    ci.py runtime --base DIR --candidate DIR --cache DIR --results DIR   before a release, never at GitHub: the LOCAL_ONLY checks
    ci.py verdict --base DIR --repository OWNER/NAME --run ID         in governance-verdict.yml only

BASE is a checkout of the trusted revision: its governance/ci-policy.json says what is required, and this
program and every tool it starts must come from it or from another trusted place. CANDIDATE is a checkout
of the revision under test. It is data, with one exception: its test suite and its sample applications
have to run to be tested, and they do so in a sandbox (see sandbox below).

  changes       protected files that differ from BASE, policies made weaker, tests removed or skipped
  workflows     .github/workflows against 03-independent-enforcement/workflow-policies
  profiles      which checks each project's profile selects; the registry, that of added integrations; the generated agent files
  tests         the candidate's test suite, sandboxed
  integration   live and mutation tests of the samples that need neither Docker nor a browser, sandboxed
  dependencies  supply_chain.py on the candidate
  enforcement   enforce.py on the candidate: Semgrep, Gitleaks over all history, Conftest
  evaluation    ai_evaluation.py: the fixtures, and, sandboxed, the candidate's statements where its profile asks for it
  evidence      check_completion.py on every completion claim of the listed projects: the records first, then
                everything they cite is run again, sandboxed. A claim that rests on a check which the policy
                lists under not_in_ci cannot be validated here, so it is BLOCKED. Only for the projects under
                local_only its records are judged, and the check is reported as LOCAL_ONLY, NOT_RUN

runtime runs those LOCAL_ONLY checks for real, on a computer with Docker and a browser. It starts the candidate's
code without the sandbox, as these tools need, so use it only on code that you would run yourself.

Results are written to RESULTS/NAME.json and judged by ci_results.py. Exit codes: 0 PASS, 1 FAIL, 2 BLOCKED.

Independence: on a developer's machine this is a convenience, because whoever runs it controls it. It is
independent only where the workflow, this program and the policy come from a revision the candidate's
author cannot change, and where GitHub refuses to merge without its result.
"""
if __name__ == "__main__":  # before any other import, so that no file of a project is loaded: see secure_start.py
    import os
    import sys
    sys.dont_write_bytecode = True  # a cache file would make a checkout unclean
    sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
    import secure_start
    secure_start.isolate()

import argparse
import ast
import fnmatch
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import check_completion
import ci_results
import enforce
import safe_documents
import safe_files
import secure_start
import supply_chain_results
import test_integrity
import test_results as results
from test_integrity import Blocked

FRAMEWORK = Path(__file__).resolve().parent.parent
POLICY = "governance/ci-policy.json"
WORKFLOWS, WORKFLOW_RULES = ".github/workflows", "03-independent-enforcement/workflow-policies"
TOOLS = {"workflows": ("ENF-17",), "integration": ("TEST-08", "TEST-10", "TEST-13"), "dependencies": ("ENF-20",),
         "enforcement": ("ENF-17", "ENF-18", "ENF-19"), "evaluation": ("ENF-21",),
         "evidence": ("TEST-07", "TEST-08", "TEST-09", "TEST-10", "TEST-13", "ENF-17", "ENF-18", "ENF-19", "ENF-20", "ENF-21")}
OURS = re.compile(r"uag-ci-(result|verdict)/1")
MAX_LOG, MAX_RESULT = 4 * enforce.MB, 32 * enforce.MB
SANDBOX = r"""
set -e
work=$1; keep=$2; shift 2
mount -t tmpfs -o size=2g tmpfs /mnt
mkdir /mnt/work; mount --rbind "$work" /mnt/work
n=0; IFS=:; for path in $keep; do n=$((n+1)); mkdir "/mnt/$n"; mount --rbind "$path" "/mnt/$n"; done
for path in /home /root /run /var/tmp /tmp; do mount -t tmpfs -o size=2g,mode=1777 tmpfs "$path"; done
mkdir -p /tmp/home /tmp/work; mount --move /mnt/work /tmp/work
n=0; for path in $keep; do n=$((n+1)); mkdir -p "$path"; mount --move "/mnt/$n" "$path"; mount -o remount,bind,ro "$path"; done
unset IFS; umount /mnt
ip link set lo up
cd /tmp/work
exec unshare --user --map-user=1000 --map-group=1000 setpriv --no-new-privs --inh-caps=-all --ambient-caps=-all "$@"
"""


def git(project, *args):
    """Without optional locks: "git status" would refresh the index while another check copies the candidate."""
    env = {**enforce.plain_env(), "GIT_CONFIG_NOSYSTEM": "1", "GIT_OPTIONAL_LOCKS": "0"}
    done = subprocess.run(["git", "-C", str(project), *args], capture_output=True, timeout=120, env=env)
    if done.returncode != 0:
        raise Blocked(f"git {args[0]} failed: {done.stderr.decode(errors='replace').strip()[-200:]}")
    return done.stdout.decode(errors="surrogateescape")


def revision(project):
    return {"commit": git(project, "rev-parse", "HEAD").strip(), "tree": git(project, "rev-parse", "HEAD^{tree}").strip(),
            "clean": not git(project, "status", "--porcelain", "--ignored").strip()}


def load_policy(base):
    """The policy of the trusted revision. Without one nothing can be decided."""
    try:
        policy = safe_documents.parse(safe_documents.read_bounded(Path(base) / POLICY))
    except ValueError as exc:
        raise Blocked(f"E_NO_TRUSTED_REVISION: the trusted revision has no usable {POLICY}: {exc}") from None
    problems = ci_results.policy_problems(policy)
    if problems:
        raise Blocked(f"E_NO_TRUSTED_REVISION: {POLICY}: {'; '.join(problems)}")
    return policy


def sandbox(command, project, keep, timeout, tmp):
    """(exit code, output) of a command of the candidate, on a copy of its files.

    It has its own user, mount, process and network namespaces: loopback only, no capabilities, no way to
    gain privileges, a clean environment. Home directories, /run with the Docker socket, and temporary
    directories, which on a runner hold the results, the workspace and the files that steer later steps,
    are replaced by empty ones. KEEP is visible and read-only, and a Node.js among it comes first on the path."""
    copy = Path(tempfile.mkdtemp(prefix="candidate-", dir=tmp))
    shutil.copytree(project, copy, symlinks=True, dirs_exist_ok=True)
    path = ":".join([*(str(k / "bin") for k in map(Path, keep) if (k / "bin/node").is_file()), "/usr/local/bin:/usr/bin:/bin"])
    env = {"PATH": path, "HOME": "/tmp/home", "LANG": "C.UTF-8", "PYTHONDONTWRITEBYTECODE": "1", "NO_COLOR": "1"}
    prefix = ["prlimit", "--core=0", f"--fsize={1024 * enforce.MB}", "--", "unshare", "--user", "--map-root-user", "--net", "--mount", "--pid", "--fork",
              "--kill-child", "--mount-proc", "sh", "-c", SANDBOX, "sh", str(copy), ":".join(map(str, keep))]
    probe = subprocess.run([*prefix, "true"], env=env, capture_output=True, text=True, timeout=60)
    if probe.returncode != 0:
        raise Blocked(f"the sandbox cannot be set up here: {probe.stderr.strip()[-300:]}")
    logs = [Path(tmp) / f"{copy.name}.{kind}" for kind in ("stdout", "stderr")]  # apart, so that prints do not garble unittest's lines
    with logs[0].open("wb") as out, logs[1].open("wb") as err:
        process = subprocess.Popen([*prefix, *map(str, command)], env=env, stdin=subprocess.DEVNULL, stdout=out, stderr=err, start_new_session=True)
        try:
            code = process.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            raise Blocked(f"the candidate's {command[0]} ran longer than {timeout} seconds") from None
        finally:
            process.kill()  # --kill-child ends everything in the process namespace with it
            process.wait()
    if sum(log.stat().st_size for log in logs) > MAX_LOG:
        raise Blocked(f"the candidate's {command[0]} wrote more than {MAX_LOG} bytes")
    return code, "".join(log.read_text(errors="replace") for log in logs), copy


class Check:
    """One check: collects steps and problems."""

    def __init__(self, base, candidate, cache, policy, name, tmp):
        self.base, self.candidate, self.cache = Path(base).resolve(), Path(candidate).resolve(), Path(cache).resolve() if cache else None
        self.policy, self.name, self.tmp = policy, name, Path(tmp)
        self.options, self.steps, self.problems, self.needs_approval, self.local_only = policy["checks"].get(name, {}), [], [], [], []

    def clean(self, text):
        for path, label in ((self.tmp, "[tmp]"), (self.candidate, "[candidate]"), (self.base, "[base]"), (FRAMEWORK, "[framework]"),
                            *([(self.cache, "[cache]")] if self.cache else []), (Path.home(), "~")):
            text = text.replace(str(path), label)
        return text

    def step(self, name, code, output, **more):
        self.steps.append({"name": name, "exit_code": code, "output": self.clean(output.strip())[-2000:], **more})
        return code

    def script(self, name, script, *args, **more):
        """A program of the framework, which reads the candidate as data."""
        done = subprocess.run([*secure_start.python(), str(FRAMEWORK / "scripts" / script), *map(str, args)], capture_output=True, text=True, errors="replace",
                              cwd=self.tmp, env={**enforce.plain_env(), "PYTHONDONTWRITEBYTECODE": "1"}, timeout=60 * self.options["timeout_minutes"])
        return self.step(name, done.returncode, done.stdout + done.stderr, **more)

    def reported(self, name, script, *args, form, project=None):
        """As script, for one that writes a report: it is kept with the policy it was judged by."""
        copy = Path(tempfile.mkdtemp(prefix="report-", dir=self.tmp)) / "candidate"
        shutil.copytree(self.candidate, copy, symlinks=True)  # so that the report does not land in the candidate
        code = self.script(name, script, *args, "--project", copy / (project or "."), "--cache", self.cache, "--report", "uag-ci-report.json")
        self.keep(copy / (project or "."), form)
        return code

    def keep(self, project, form):
        path = project / "uag-ci-report.json"
        if self.steps[-1]["exit_code"] in (0, 1, 2) and path.is_file() and not path.is_symlink():
            data = json.loads(path.read_text(encoding="utf-8"))
            if "blocked" not in data:
                self.steps[-1]["report"] = {"format": form, "policy": section_for(project, form), "data": data}

    def result(self):
        status = ci_results.worst([*(ci_results.step_status(s) for s in self.steps), *([results.FAIL] if self.problems else [])])
        return {"status": status, "steps": self.steps, "problems": self.problems, "needs_approval": self.needs_approval,
                **({"local_only": self.local_only} if self.local_only else {})}


def section_for(project, form):
    profile = safe_documents.parse(safe_documents.read_bounded(project / "uag-profile.json"))
    return profile.get(form, {}) if form in results.PROFILE_CHECKS else profile.get("testing", {}).get(form, {})


# changes

def tree(project):
    """{path: mode and object id} of the commit."""
    return {line.partition("\t")[2]: line.partition("\t")[0] for line in git(project, "ls-tree", "-r", "-z", "HEAD").split("\0") if line}


KINDS = {"040000": "tree", "100644": "blob", "100755": "blob", "120000": "blob", "160000": "commit"}  # folder, file, program, link, submodule


def github_tree(answer, root):
    """The same as tree(), from GitHub's recursive answer for the tree ROOT. Raises Blocked if that answer cannot be relied on.

    GitHub lists folders as well, `git ls-tree -r` does not. They are left out here, but only after the id of
    every folder was computed again from what is listed in it: so no entry can be missing, added or altered."""
    refused = Blocked("E_TREE: GitHub's list of files is malformed, incomplete or not the one asked for")
    entries = answer.get("tree") if isinstance(answer, dict) else None
    if not isinstance(entries, list) or answer.get("truncated") is not False or answer.get("sha") != root:
        raise refused
    listed, inside = {}, {"": []}
    for entry in entries:
        if not isinstance(entry, dict) or not all(isinstance(entry.get(k), str) for k in ("path", "mode", "type", "sha")):
            raise refused
        if KINDS.get(entry["mode"]) != entry["type"] or not re.fullmatch(r"[0-9a-f]{40}", entry["sha"]) or entry["path"] in listed:
            raise refused
        listed[entry["path"]] = entry
        folder, _, name = entry["path"].rpartition("/")
        inside.setdefault(folder, []).append((name.encode() + b"/" * (entry["type"] == "tree"), name.encode(), entry))
    folders = {"": root, **{path: e["sha"] for path, e in listed.items() if e["type"] == "tree"}}
    if set(inside) - set(folders):
        raise refused
    for path, expected in folders.items():
        content = b"".join(e["mode"].lstrip("0").encode() + b" " + name + b"\0" + bytes.fromhex(e["sha"]) for _, name, e in sorted(inside.get(path, []), key=lambda i: i[0]))
        if hashlib.sha1(b"tree %d\0" % len(content) + content, usedforsecurity=False).hexdigest() != expected:
            raise refused
    return {path: f"{e['mode']} {e['type']} {e['sha']}" for path, e in listed.items() if e["type"] != "tree"}


def steering(files):
    """The part of a tree that steers GitHub: everything in .github, and .github itself if it is no folder."""
    return {path: value for path, value in files.items() if path.partition("/")[0] == ".github"}


def matches(path, patterns):
    return any(path.startswith(p) if p.endswith("/") else fnmatch.fnmatchcase(path, p) for p in patterns)


def tests_in(folder):
    """{module.Class.test: whether it is marked to be skipped} from the source, without running anything."""
    found = {}
    for path in sorted(Path(folder).glob("test*.py")):
        try:
            module = ast.parse(safe_documents.read_bounded(path, 4 * enforce.MB))
        except (SyntaxError, ValueError, RecursionError, MemoryError):
            continue  # its tests then count as removed
        for cls in (n for n in module.body if isinstance(n, ast.ClassDef)):
            for test in (n for n in cls.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name.startswith("test")):
                marks = " ".join(ast.unparse(d) for d in (*cls.decorator_list, *test.decorator_list))
                found[f"{path.stem}.{cls.name}.{test.name}"] = "skip" in marks.lower() or "expectedFailure" in marks
    return found


def document(project, name):
    try:
        value = safe_documents.parse(safe_documents.read_bounded(Path(project) / name))
        return value if isinstance(value, dict) else {}
    except ValueError:
        return {}


def lost(before, after):
    """What a list or object had and no longer has."""
    return [json.dumps(e)[:100] if not isinstance(e, str) else e for e in before or [] if e not in (after or [])]


def weaker_policy(old, new):
    found = [("E_CHECK_REMOVED", f"{POLICY}: the check {name}") for name in lost(old["checks"], new.get("checks"))]
    found += [("E_POLICY_WEAKENED", f"{POLICY}: {key}: {name} removed") for key in ("protected", "projects") for name in lost(old[key], new.get(key))]
    for key, text in (("local_only", "is only checked locally from now on"), ("not_in_ci", "is not run in CI from now on")):
        before, after = ({f"{k}: {v}" if key == "local_only" else k for k, v in (p.get(key) or {}).items()} for p in (old, new))
        found += [("E_POLICY_WEAKENED", f"{POLICY}: {name} {text}") for name in sorted(after - before)]
    return found + [("E_POLICY_WEAKENED", f"{POLICY}: a new owner: {name}") for name in lost(new.get("owners"), old["owners"])]


def weaker_profile(name, old, new):
    found = [f"the section {s} was removed" for s in ("enforcement", "supply_chain", "ai_evaluation", "testing") if s in old and s not in new]
    before, after = ({k: (c.get("mandatory", True) is not False, c.get("history") is True) for k, c in p.get("enforcement", {}).get("checks", {}).items()} for p in (old, new))
    found += [f"the check {k} is weaker" for k, had in before.items() if "enforcement" in new and any(h and not a for h, a in zip(had, after.get(k, (True, False))))]
    for section, lists in (("enforcement", ("exceptions", "approvers")), ("supply_chain", ("exceptions", "unassessed", "approvers"))):
        found += [f"{section}: an entry was added to {key}" for key in lists if lost(new.get(section, {}).get(key), old.get(section, {}).get(key))]
    if section := old.get("supply_chain"):
        later = new.get("supply_chain", {})
        found += [f"supply_chain: {s} no longer fails" for s in lost(section.get("fail_on"), later.get("fail_on", section.get("fail_on")))]
        found += [f"supply_chain: the image {i} is no longer scanned" for i in lost(section.get("images"), later.get("images"))]
        if later.get("database_max_age_hours", 72) > section.get("database_max_age_hours", 72):
            found.append("supply_chain: an older database is allowed")
    if json.dumps(old.get("testing"), sort_keys=True) != json.dumps(new.get("testing"), sort_keys=True) and "testing" in new and "testing" in old:
        found.append("the testing section changed")
    return [("E_POLICY_WEAKENED", f"{name}: {text}") for text in found]


def weaker_requirements(name, old, new):
    found, later = [], new.get("requirements", {})
    for requirement, spec in old.get("requirements", {}).items():
        now = later.get(requirement)
        if not isinstance(now, dict):
            found.append(f"{requirement} was removed")
            continue
        found += [f"{requirement}: {key}: {e} removed" for key in ("required_tests", "required_checks") for e in lost(spec.get(key), now.get(key))]
        found += [f"{requirement}: red_green was dropped"] if spec.get("red_green") and not now.get("red_green") else []
        found += [f"{requirement}: {e} may now be skipped" for e in lost(now.get("allowed_skips"), spec.get("allowed_skips"))]
    return [("E_POLICY_WEAKENED", f"{name}: {text}") for text in found]


def changes(check):
    old, new = tree(check.base), tree(check.candidate)
    changed = sorted(p for p in set(old) | set(new) if old.get(p) != new.get(p))
    protected = [p for p in changed if matches(p, check.policy["protected"])]
    found = [("E_PROTECTED_CHANGE", p) for p in protected]
    for path in protected:
        before, after = document(check.base, path), document(check.candidate, path)
        if path == POLICY:
            found += weaker_policy(before, after)
        elif path.endswith("uag-profile.json") and path in old:
            found += weaker_profile(path, before, after)
        elif path.endswith("requirements.json") and path in old:
            found += weaker_requirements(path, before, after)
    folder = check.policy["checks"].get("tests", {}).get("directory", "tests")
    before, after = tests_in(check.base / folder), tests_in(check.candidate / folder)
    found += [("E_TEST_REMOVED", name) for name in sorted(set(before) - set(after))]
    found += [("E_TEST_SKIPPED", name) for name, skipped in after.items() if skipped and not before.get(name)]
    check.needs_approval = [list(f) for f in found]
    check.step("compare with the trusted revision", 0, f"{len(changed)} files differ, {len(protected)} of them protected; {len(found)} changes need an owner's approval")


# workflows

def workflow_problems(tools, contents):
    """[[code, detail]] of {name: bytes} by the rules for workflows. Each rule must also report the planted workflow."""
    tools.need("ENF-17")

    def judge(label, files):
        folder = tools.tmp / "workflows" / label
        for name, data in files.items():
            (folder / name).parent.mkdir(parents=True, exist_ok=True)
            (folder / name).write_bytes(data)
        code, out, log = tools("conftest", tools.cache / "ENF-17/bin/conftest", "test", "--combine", "--output", "json", "--strict", "--show-builtin-errors",
                               "--no-color", "--parser", "yaml", "--policy", FRAMEWORK / WORKFLOW_RULES, *files, cwd=folder)
        try:
            failures = json.loads(out)[0].get("failures") or []
        except (ValueError, IndexError):
            return None
        return failures if (code != 0) == bool(failures) else None
    rules = set(re.findall(r"^(deny_\w+) contains", (FRAMEWORK / WORKFLOW_RULES / "workflows.rego").read_text(), re.M)) - {"deny_malformed"}
    planted = judge("control", {"control.yml": (FRAMEWORK / WORKFLOW_RULES / "control.yml").read_bytes()})
    silent = rules - {f["metadata"]["query"].rpartition(".")[2] for f in planted or []}
    if silent:
        raise Blocked(f"these workflow rules did not report the planted workflow: {', '.join(sorted(silent))}")
    failures = judge("candidate", contents)
    if failures is None:
        return [["E_WORKFLOW", "Conftest could not read a workflow"]]
    return [[f.get("metadata", {}).get("code", "E_WORKFLOW"), f["msg"]] for f in failures]


def workflows(check):
    documents_ = {}
    names = sorted(p for p in tree(check.candidate) if p.startswith(f"{WORKFLOWS}/"))
    for name in names:
        if not name.endswith((".yml", ".yaml")):
            check.problems.append(["E_WORKFLOW", f"{name} is no workflow file"])
            continue
        try:
            documents_[name] = safe_documents.read_bounded(check.candidate / name)
        except safe_documents.Refused as exc:
            check.problems.append(["E_WORKFLOW", f"{name}: {exc}"])
    if not documents_:
        check.problems.append(["E_ZERO_RESULT", f"the candidate has no workflow in {WORKFLOWS}"])
        return
    found = workflow_problems(enforce.Tools(check.cache, check.tmp), documents_)
    check.problems += found
    check.step("rules for workflows", 1 if check.problems else 0, f"{len(documents_)} workflows, {len(found)} violations")


# the others

def profiles(check):
    if check.options.get("framework") is True:  # only for the repository of the framework itself
        check.script("upstream registry", "validate_inventory.py", check.candidate / "governance/upstream-registry.json", "--root", check.candidate)
        check.script("added integrations", "integration_registry.py", "check", "--root", check.candidate)
        check.script("agent instructions", "agent_instructions.py", "check", "--root", check.candidate)
    selected = {}
    for project in (".", *check.policy["projects"]):
        before, after = document(check.base / project, "uag-profile.json"), document(check.candidate / project, "uag-profile.json")
        if before or (check.candidate / project / "uag-profile.json").exists():
            check.script(f"profile of {project}", "workflow_profile.py", "check", "--project", check.candidate / project)
            selected[project] = sorted(s for s in ("testing", "enforcement", "supply_chain", "ai_evaluation") if s in after or s in before)
    check.step("selected checks", 0, json.dumps(selected))


def tests(check):
    command, keep = check.options["command"], []
    if command[:3] == ["python3", "-m", "unittest"]:  # "-m" would take a unittest.py of the candidate for the runner
        command, keep = test_integrity.isolated_python("python3", "unittest", *command[3:]), [FRAMEWORK / "scripts"]
    code, log, _ = sandbox(command, check.candidate, keep, 60 * check.options["timeout_minutes"] - 60, check.tmp)
    expected = sorted(tests_in(check.candidate / check.options["directory"]))
    step = {"exit_code": code, "log": check.clean(log), "expected": expected}
    problems = ci_results.judge_tests(step)
    check.step("unit tests", code or (1 if problems else 0), "; ".join(problems) or log.strip()[-300:], log=step["log"], expected=expected)


def tools_for(check):
    """What a program of the framework needs to see inside the sandbox. It is read-only there."""
    found = shutil.which("node")  # without it, only what needs it is BLOCKED
    node = Path(found).resolve().parent.parent if found else Path("/")
    return [FRAMEWORK, *([check.cache] if check.cache else []), *([node] if node not in (Path("/usr"), Path("/usr/local"), Path("/")) else [])]


def integration(check):
    for run in check.options["runs"]:
        command = [*secure_start.python(), FRAMEWORK / "scripts" / run["script"], run["action"], "--project", f"/tmp/work/{run['project']}", "--cache", check.cache, "--report", "uag-ci-report.json"]
        code, log, copy = sandbox(command, check.candidate, tools_for(check), 60 * check.options["timeout_minutes"] - 60, check.tmp)
        check.step(f"{run['action']} of {run['project']}", code, log)
        check.keep(copy / run["project"], run["format"])


def dependencies(check):
    check.reported("known vulnerabilities and misconfigurations", "supply_chain.py", "run", form="supply_chain")


def enforcement(check):
    check.reported("static analysis, secrets, policies", "enforce.py", "run", form="enforcement")


def evaluation(check):
    check.reported("fixtures", "ai_evaluation.py", "selftest", form="ai_evaluation")
    if "ai_evaluation" in document(check.base, "uag-profile.json") or "ai_evaluation" in document(check.candidate, "uag-profile.json"):
        command = [*secure_start.python(), FRAMEWORK / "scripts/ai_evaluation.py", "run", "--project", "/tmp/work", "--cache", check.cache, "--report", "uag-ci-report.json"]
        code, log, copy = sandbox(command, check.candidate, tools_for(check), 60 * check.options["timeout_minutes"] - 60, check.tmp)  # it runs the claimed tests
        check.step("statements", code, log)
        check.keep(copy, "ai_evaluation")


def framework_of(check):
    """Whose files a container or browser check depends on: in the repository of the framework itself those of the candidate."""
    return check.candidate if check.policy["checks"].get("profiles", {}).get("framework") is True else FRAMEWORK


def evidence(check):
    local = check.policy.get("local_only", {})
    for project in check.policy["projects"]:
        claims = sorted((check.candidate / project / "claims").glob("*.json"))
        if not claims:
            check.problems.append(["E_NO_EVIDENCE", f"{project} has no completion claim"])
        for claim in claims:
            name, folder = f"{project}: {claim.stem}", check.candidate / project
            verdict, problems, _ = check_completion.recorded(folder, claim, framework_of(check))
            check.step(f"{name}, records", 1 if problems else 0, "; ".join(f"{c}: {d}" for c, d in problems) or f"{verdict}: history only, nothing was run")
            if problems:
                continue
            cited = cited_checks(folder, claim)
            if project in local and cited == {local[project]}:
                check.local_only.append({"project": project, "claim": claim.stem, "check": local[project], "status": ci_results.NOT_RUN})
                continue
            if absent := sorted(cited & set(check.policy.get("not_in_ci", {}))):
                check.step(f"{name}, run again", 2, "BLOCKED: not validated. " + " ".join(f"{a}: {check.policy['not_in_ci'][a]}" for a in absent))
                continue
            inside = Path("/tmp/work") / project
            command = [*secure_start.python(), FRAMEWORK / "scripts/check_completion.py", "check", "--project", inside, inside / "claims" / claim.name,
                       *(["--cache", check.cache] if check.cache else [])]
            code, log, _ = sandbox(command, check.candidate, tools_for(check), 60 * check.options["timeout_minutes"] - 60, check.tmp)
            check.step(f"{name}, run again", code, log)
        if project in local and not any(e["project"] == project for e in check.local_only):
            check.problems.append(["E_NO_EVIDENCE", f"{project} has no claim with consistent records of its {local[project]} check, which only runs locally"])


def runtime(check):
    """The checks that CI reports as LOCAL_ONLY, run for real on this computer. A release needs PASS for its exact commit."""
    if os.environ.get("GITHUB_ACTIONS"):
        raise Blocked("LOCAL_ONLY: these checks are NOT_RUN at GitHub")
    before = revision(check.candidate)
    if not before["clean"]:
        raise Blocked("the candidate is no clean checkout, so the result would belong to no commit")
    for project, form in check.policy.get("local_only", {}).items():
        folder = check.candidate / project
        claims = [c for c in sorted((folder / "claims").glob("*.json")) if form in cited_checks(folder, c)]
        if not claims:
            check.problems.append(["E_NO_EVIDENCE", f"{project} has no completion claim with a {form} check"])
        for claim in claims:
            done = subprocess.run([secure_start.trusted(), *secure_start.OPTIONS, "-B", str(framework_of(check) / "scripts/check_completion.py"), "check", "--project", str(folder), str(claim),
                                   "--cache", str(check.cache)], capture_output=True, text=True, errors="replace", timeout=1800)
            check.step(f"{project}: {claim.stem}, {form}", done.returncode, done.stdout + done.stderr)
    if revision(check.candidate) != before:
        check.problems.append(["E_STALE", "the candidate changed while its checks ran"])


def cited_checks(project, claim):
    """The formats of the reports that a claim, whose records are consistent, cites."""
    records = [check_completion.load_json(project / ref) for ref in check_completion.load_json(claim)["evidence"]]
    return {(record.get("results") or {}).get("format") for record in records}


CHECKS = {f.__name__: f for f in (changes, workflows, profiles, tests, integration, dependencies, enforcement, evaluation, evidence)}
LOCAL = {"runtime": runtime}  # no check of a policy, so its result opens no gate


def bindings(base, candidate, run):
    """What ties a result to one candidate, one trusted revision, one policy and one run."""
    trusted = revision(base)
    return {"candidate": revision(candidate), "trusted": {"commit": trusted["commit"], "clean": trusted["clean"],
                                                        "policy": hashlib.sha256((Path(base) / POLICY).read_bytes()).hexdigest()}, "run": run}


def run_check(name, base, candidate, cache, folder, run):
    """Carry out one check and write its result. Whatever goes wrong leaves BLOCKED, never nothing or PASS."""
    policy, folder = load_policy(base), Path(folder).resolve()
    if name not in LOCAL and (name not in policy["checks"] or name not in CHECKS):
        raise Blocked(f"{name} is not a check of the policy")
    with safe_files.Report(folder, folder / f"{name}.json", OURS) as report:
        result = result_of(name, base, candidate, cache, run, policy)
        report.publish(json.dumps(result, indent=1, ensure_ascii=False) + "\n")
    print(f"{result['status']} {name}")
    for step in result["steps"]:
        print(f"  exit {step['exit_code']}  {step['name']}" + (f"\n{step['output']}" if step["exit_code"] else ""))
    for code, detail in [*result["problems"], *result["needs_approval"]]:
        print(f"  {code}: {detail}")
    print_local(result.get("local_only", []))
    return results.EXIT_CODES[result["status"]]


def print_local(entries):
    for e in entries:
        print(printable(f"  LOCAL_ONLY {e['project']}: {e['claim']}: runtime verification {e['status']}; only its records and settings were checked. "
                        f"A release needs a local run of the {e['check']} check: ci.py runtime"))


def result_of(name, base, candidate, cache, run, policy):
    bound = bindings(base, candidate, run)
    with tempfile.TemporaryDirectory(prefix=f"uag-ci-{name}-") as tmp:
        check = Check(base, candidate, cache, policy, name, tmp)
        try:
            {**CHECKS, **LOCAL}[name](check)
        except (Blocked, OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError, AttributeError) as exc:
            check.step("run the check", 2, f"{type(exc).__name__}: {exc}")
        return {"schema": ci_results.SCHEMA, "check": name, **bound, **check.result()}


def read_results(folder):
    found = []
    for path in sorted(Path(folder).glob("**/*.json")):
        if path.name != "verdict.json":
            try:
                found.append(json.loads(safe_documents.read_bounded(path, MAX_RESULT)))
            except (ValueError, RecursionError):
                found.append(None)
    return found


def read_reviews(path):
    """The reviews as the workflow wrote them. Anything else than a list of complete reviews decides nothing."""
    try:
        reviews = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        reviews = None
    if not isinstance(reviews, list) or not all(isinstance(r, dict) and isinstance(r.get("state"), str) and all(
            k in r and isinstance(r[k], (str, type(None))) for k in ("user", "commit", "submitted_at")) for r in reviews):
        raise Blocked("E_REVIEWS: the list of reviews cannot be read")
    return reviews


def conclude(policy, expected, found, jobs, reviews, folder):
    """Judge, print, and keep the verdict."""
    verdict = ci_results.gate(policy, expected, found, jobs, reviews)
    folder = folder.resolve()  # the caller chose the directory; in it nothing but results is replaced
    with safe_files.Report(folder, folder / "verdict.json", OURS) as report:
        report.publish(json.dumps(verdict, indent=1, ensure_ascii=False) + "\n")
    print(f"{verdict['verdict']} for {expected['candidate']['commit']} against {expected['trusted']['commit']}")
    for name, status in verdict["checks"].items():
        print(f"  {name}: {', '.join(status)}")
    for code, detail in verdict["problems"]:
        print(f"  {code}: {printable(detail)}")
    print_local(verdict["local_only"])
    return results.EXIT_CODES[verdict["verdict"]]


def printable(text):
    """Candidate text in a log line. GitHub acts on lines that start with "::", so none may."""
    return re.sub(r"[^\x20-\x7e]", "?", text).replace("::", ": :")[:600]


# verdict: only GitHub's API, no code of the candidate

class GitHub:
    """Reads the API of one repository, and writes one commit status."""

    def __init__(self, repository, token):
        self.url, self.token = f"https://api.github.com/repos/{repository}", token

    def request(self, path, data=None, raw=False):
        headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "uag-ci"}
        request = urllib.request.Request(self.url + path, headers=headers, data=json.dumps(data).encode() if data else None)
        request.add_unredirected_header("Authorization", f"Bearer {self.token}")  # an artifact is served by another host
        with urllib.request.urlopen(request, timeout=60) as answer:
            content = answer.read(MAX_RESULT + 1)
        if len(content) > MAX_RESULT:
            raise Blocked(f"{path}: more than {MAX_RESULT} bytes")
        return content if raw else json.loads(content)

    def pages(self, path, key=None):
        found = []
        for page in range(1, 11):
            answer = self.request(f"{path}{'&' if '?' in path else '?'}per_page=100&page={page}")
            entries = answer[key] if key else answer
            if not isinstance(entries, list) or not all(isinstance(e, dict) for e in entries):
                raise Blocked(f"{path}: not a list of entries")
            found += entries
            if len(entries) < 100:
                if key and answer["total_count"] != len(found):
                    raise Blocked(f"{path}: {len(found)} of {answer['total_count']} entries")
                return found
        raise Blocked(f"{path}: more than 1000 entries")


def read_artifact(data, digest):
    """The JSON files of one artifact, read in memory. Its digest is the one GitHub recorded."""
    if f"sha256:{hashlib.sha256(data).hexdigest()}" != digest:
        raise Blocked("an artifact is not the one GitHub recorded")
    found = []
    with zipfile.ZipFile(io.BytesIO(data)) as bundle:
        for entry in bundle.infolist()[:20]:
            if entry.filename.endswith(".json") and entry.filename != "verdict.json":
                with bundle.open(entry) as file:
                    text = file.read(MAX_RESULT + 1)
                try:
                    found.append(json.loads(text) if len(text) <= MAX_RESULT else None)
                except (ValueError, RecursionError):
                    found.append(None)
    return found


def reviews_of(github, number):
    return [{"user": (r["user"] or {}).get("login"), "state": r["state"], "commit": r["commit_id"], "submitted_at": r["submitted_at"]}
            for r in github.pages(f"/pulls/{number}/reviews")]


def verdict(github, base, run_id, folder):
    """Judge a finished run of governance.yml again, from the default branch, and set the commit status.

    The run used the workflow files of the candidate. Its results count only if those files are the trusted
    ones, or if an owner approved this commit."""
    policy, trusted = load_policy(base), revision(base)
    run = github.request(f"/actions/runs/{int(run_id)}")
    commit = run["head_sha"]
    pulls = [p for p in github.pages(f"/commits/{commit}/pulls") if p["state"] == "open" and p["head"]["sha"] == commit]
    if run["path"].partition("@")[0] != f"{WORKFLOWS}/governance.yml" or run["event"] != "pull_request" or not pulls:
        print("NOT_APPLICABLE: not a run of governance.yml for an open pull request with this commit")
        return 0
    jobs = {}
    for job in github.pages(f"/actions/runs/{run['id']}/jobs?filter=latest", "jobs"):
        name = re.fullmatch(r"(?:.* / )?check \((\w+)\)", job["name"])
        if name:
            done = job.get("status", "completed") == "completed"
            jobs.setdefault(name[1], []).append(job["conclusion"] if done else job["status"])  # two jobs for a check decide nothing
    found = []
    for artifact in github.pages(f"/actions/runs/{run['id']}/artifacts", "artifacts"):
        if artifact["name"].startswith("uag-result-") and not artifact["expired"]:
            found += read_artifact(github.request(f"/actions/artifacts/{artifact['id']}/zip", raw=True), artifact["digest"])
    expected = {"candidate": {"commit": commit, "tree": github.request(f"/git/commits/{commit}")["tree"]["sha"]},
                "trusted": {"commit": trusted["commit"], "policy": hashlib.sha256((Path(base) / POLICY).read_bytes()).hexdigest()}, "run": str(run["id"])}
    root = expected["candidate"]["tree"]
    if steering(github_tree(github.request(f"/git/trees/{root}?recursive=1"), root)) != steering(tree(base)):
        found = [{**r, "needs_approval": [*r.get("needs_approval", []), ["E_WORKFLOW_CHANGED", "the results come from changed workflow files"]]}
                 if isinstance(r, dict) and r.get("check") == "changes" else r for r in found]
    code = conclude(policy, expected, found, jobs, reviews_of(github, pulls[0]["number"]), folder)
    state = {0: "success", 1: "failure"}.get(code, "error")
    left = len(policy.get("local_only", {}))
    description = f"Universal AI Governance: {state}" + (f"; {left} runtime checks LOCAL_ONLY, NOT_RUN here" if left else "")
    github.request(f"/statuses/{commit}", {"state": state, "context": "uag/verdict", "description": description,
                                          "target_url": run["html_url"]})
    return code


def conclusions(text):
    """The --jobs argument. A name given twice is refused, as in every other document."""
    jobs = safe_documents.parse(text.encode("utf-8"))
    if not isinstance(jobs, dict):
        raise ValueError("not an object")
    return jobs


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("action", choices=("plan", "prepare", "check", "gate", "run", "runtime", "verdict"))
    parser.add_argument("--check", choices=tuple(CHECKS))
    for name in ("--base", "--candidate", "--results", "--reviews"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--cache", type=Path, default=os.environ.get("UAG_CACHE"))
    parser.add_argument("--jobs", type=conclusions, default={}, help='conclusions of the jobs, {"NAME": "success"} or {"*": "failure"}')
    parser.add_argument("--repository")
    parser.add_argument("--commit", help="the full commit that the candidate must be")
    parser.add_argument("--run", default="local", help="number of the workflow run")
    args = parser.parse_args(argv)
    needed = {"plan": ("base",), "prepare": ("check", "cache"), "check": ("check", "base", "candidate", "results"), "gate": ("base", "candidate", "results"),
              "run": ("base", "candidate", "cache", "results"), "runtime": ("base", "candidate", "cache", "results"), "verdict": ("base", "repository", "results")}[args.action]
    if missing := [n for n in needed if not getattr(args, n)]:
        parser.error(f"{args.action} needs {', '.join('--' + n for n in missing)}")
    try:
        return act(args)
    except (Blocked, OSError, subprocess.SubprocessError, ValueError, KeyError, zipfile.BadZipFile) as exc:
        print(f"BLOCKED: {printable(str(exc)) if isinstance(exc, Blocked) else type(exc).__name__}")
        return 2


def act(args):
    if args.action == "prepare":
        commands = [[*secure_start.python(), str(FRAMEWORK / "scripts/upstreams.py"), "fetch", "--cache", str(args.cache), *TOOLS[args.check]]] if args.check in TOOLS else []
        if args.check == "dependencies" and args.candidate:  # to be scanned, never started; the digest was checked by load()
            section, problems = supply_chain_results.load(args.candidate)
            commands += [["docker", "pull", "--quiet", i] for i in (section or {}).get("images", []) if not problems and not i.startswith("file:")]
        return 2 * any(subprocess.run(command).returncode for command in commands)
    if args.action == "verdict":
        return verdict(GitHub(args.repository, os.environ["GITHUB_TOKEN"]), args.base, args.run, args.results)
    policy = load_policy(args.base)
    if args.action == "plan":
        print("matrix=" + json.dumps({"include": [{"check": n, "timeout": c["timeout_minutes"]} for n, c in policy["checks"].items()]}, separators=(",", ":")))
        return 0
    if args.action in ("check", "runtime"):
        return run_check(args.check if args.action == "check" else "runtime", args.base, args.candidate, args.cache, args.results, args.run)
    reviews = read_reviews(args.reviews) if args.reviews else []
    if args.commit is not None and revision(args.candidate)["commit"] != args.commit:
        raise Blocked("E_OTHER_COMMIT: the candidate is not the commit this gate was asked about")
    jobs = args.jobs
    if args.action == "run":
        folder = args.results.resolve()
        old = [path for path in folder.glob("*.json")]
        for path in old:
            if why := safe_files.report_problem(folder, path, OURS):
                raise Blocked(f"E_REPORT: {why}")
        for path in old:
            path.unlink()
        with ThreadPoolExecutor(max_workers=4) as pool:
            codes = dict(zip(policy["checks"], pool.map(lambda n: run_check(n, args.base, args.candidate, args.cache, args.results, args.run), policy["checks"])))
        jobs = {name: "success" if code == 0 else "failure" for name, code in codes.items()}
    bound = bindings(args.base, args.candidate, args.run)
    expected = {"candidate": {k: bound["candidate"][k] for k in ("commit", "tree")}, "trusted": {k: bound["trusted"][k] for k in ("commit", "policy")}, "run": args.run}
    return conclude(policy, expected, read_results(args.results), jobs, reviews, args.results)


if __name__ == "__main__":
    sys.exit(main())
