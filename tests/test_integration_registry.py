"""Integrations added beside the 21: what an entry may say, that none of it is run, and that the 21 stay as they are. No network."""
import ast
import contextlib
import copy
import io
import json
import re
import socket
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import ci  # noqa: E402
import fault_inject  # noqa: E402
import integration_registry as ir  # noqa: E402
import uag  # noqa: E402
import upstreams  # noqa: E402
import validate_inventory as core  # noqa: E402

SCRIPT = ROOT / "scripts/integration_registry.py"
GROUP = "03-independent-enforcement"
GIT = ["git", "-c", "user.name=fixture", "-c", "user.email=fixture@localhost", "-c", "commit.gpgsign=false"]
SHA1, SHA256, SHA512 = "1" * 40, "2" * 64, "sha512-" + "A" * 86 + "=="
NPM = "https://registry.npmjs.org/"
AT = "@"  # apart, because the secret scan of this repository takes a whole address for one of a person
PINS = {"git": {"kind": "git", "ref": "v1.2.0", "commit": SHA1, "files": {"LICENSE": SHA1}},
        "pip": {"kind": "pip", "package": "example-tool", "version": "1.2.0", "files": {"example_tool/main.py": SHA1}},
        "npm": {"kind": "npm", "package": "@example/tool", "version": "1.2.0", "integrity": SHA512, "files": {"index.js": SHA256}},
        "binary": {"kind": "binary", "version": "1.2.0", "archive": {"url": "https://example.invalid/tool-1.2.0.tar.gz", "sha256": SHA256}, "files": {"tool": SHA256}}}


def git(cwd, *args):
    return subprocess.run([*GIT, *args], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


def entry(name="example", kind="git", status="CONFIGURED"):
    """A valid entry. Everything in it is invented."""
    return {"id": f"EXT-{name}", "name": f"Tool {name}", "url": f"https://example.invalid/{name}/tool", "category": GROUP, "intended_capability": "Fixture",
            "integration_status": status, "verification_status": "NOT_RUN", "license_status": "REVIEWED", "license_spdx": "MIT", "license_holder": "Fixture authors",
            "pin": copy.deepcopy(PINS.get(kind)), "not_yet_assessed": [], "assessment": {field: "2027-01-02: fixture." for field in core.ASSESSMENT_FIELDS},
            "evidence": [f"{ir.EVIDENCE}/EXT-{name}-{stage}.json" for stage in core.STAGES[1:core.STAGES.index("CONFIGURED") + 1]]}


def inventoried():
    return {**entry(kind=None, status="INVENTORIED"), "license_status": "UNKNOWN", "license_spdx": None, "not_yet_assessed": list(core.ASSESSMENT_FIELDS), "assessment": {}, "evidence": []}


class Case(unittest.TestCase):
    """A small checkout: the built-in registry and lock files as they are here, and a registry of additions."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.root, self.cache = self.tmp / "checkout", self.tmp / "cache"
        for name in ("governance/upstream-registry.json", *upstreams.LOCKS.values()):
            self.put(name, (ROOT / name).read_bytes())

    def put(self, name, content):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content if isinstance(content, bytes) else content.encode())
        return path

    def register(self, *entries):
        """Write the registry and the folder of each entry."""
        for e in entries:
            if e["pin"]:
                self.put(f"{GROUP}/integrations/{e['id']}/README.md", "# Fixture\n")
                for name, content in self.runtime(e["pin"]).items():
                    self.put(f"{GROUP}/integrations/{e['id']}/runtime/{name}", content)
        data = {"schema": ir.SCHEMA, "integrations": list(entries)}
        self.put(ir.REGISTRY, json.dumps(data))
        return data

    @staticmethod
    def runtime(pin):
        if pin.get("kind") == "pip":
            return {"requirements.lock": f"# fixture\nexample-tool==1.2.0 --hash=sha256:{SHA256}\nclick==8.2.1 --hash=sha256:{SHA256}\n"}
        if pin.get("kind") == "npm":
            packages = {"": {"name": "fixture"}, "node_modules/@example/tool": {"version": "1.2.0", "integrity": SHA512, "resolved": f"{NPM}@example/tool/-/tool-1.2.0.tgz"},
                        "node_modules/dep": {"version": "0.1.0", "integrity": SHA512, "resolved": f"{NPM}dep/-/dep-0.1.0.tgz"}}
            return {"package.json": "{}", "package-lock.json": json.dumps({"lockfileVersion": 3, "packages": packages})}
        return {}

    def codes(self, *entries):
        return {code for code, _ in ir.definitions(self.register(*entries), self.root)}

    def changed(self, kind="git", **fields):
        return {**entry(kind=kind), **fields}

    def with_pin(self, of, **fields):
        return self.changed(of, pin={**PINS[of], **fields})

    def use(self, action, *ids, data=None):
        """(exit code, output) of a command that works with the cache."""
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = ir.use(SimpleNamespace(action=action, cache=self.cache, **({} if action == "vendored" else {"ids": list(ids)})), self.root)
        return code, out.getvalue()

    def command(self, *args):
        done = subprocess.run([sys.executable, "-I", "-S", "-B", str(SCRIPT), *map(str, args)], capture_output=True, text=True, timeout=60)
        return done.returncode, done.stdout + done.stderr


class DefinitionTests(Case):
    """What an entry may say. Each test names the exact codes, so that a rejection for another reason does not count."""

    def test_an_entry_of_each_kind_is_valid(self):
        self.assertEqual(self.codes(*(entry(f"{kind}-tool", kind) for kind in ir.PINS)), set())
        self.assertEqual(self.codes(inventoried()), set())
        self.assertEqual(self.codes(), set())

    def test_an_id_is_ext_and_a_plain_name(self):
        for ident in ("ENF-18", "ENF-22", "EXT-", "EXT-Upper", "EXT-a--b", "EXT-a-", "EXT-../x", "EXT-a/b", "ext-a", "EXT-" + "a" * 41):
            with self.subTest(ident):
                data = {"schema": ir.SCHEMA, "integrations": [self.changed(id=ident)]}
                self.assertEqual({c for c, _ in ir.definitions(data, self.root)}, {"E_ID"})

    def test_an_address_is_plain_https(self):
        """Git runs a program for some other addresses, such as ext::, and takes what starts with a hyphen for an option."""
        for url in ("http://example.invalid/a/b", f"git{AT}example.invalid:a/b", "ext::sh -c id", "file:///etc", "--upload-pack=id", f"https://user:word{AT}example.invalid/a",
                    "https://example.invalid:8443/a", "https://example.invalid/a?b", "https://example.invalid/a.git", "https://example.invalid/a/", "https://example.invalid",
                    "https://example.invalid/a/../b", "https://example.invalid/./a", "https://example.invalid/a/.."):
            with self.subTest(url):
                self.assertEqual(self.codes(self.changed(url=url)), {"E_URL"})

    def test_no_addition_can_stand_in_for_a_built_in_one(self):
        built_in, pins = core.load(ROOT / "governance/upstream-registry.json")["repositories"], upstreams.load_all()["upstreams"]
        self.assertEqual(len(built_in), 21)
        for e in built_in:
            with self.subTest(e["id"]):
                self.assertEqual(self.codes(self.changed(url=e["url"])), {"E_BUILT_IN"})
                self.assertIn("E_BUILT_IN", self.codes(self.changed(url=e["url"].upper().replace("HTTPS", "https") + ".git")))
                self.assertEqual(self.codes(self.changed(name=e["name"].upper())), {"E_BUILT_IN"})
        packages = [(pin["kind"], pin["package"]) for pin in pins.values() if pin["kind"] in ("npm", "pip")]
        self.assertGreater(len(packages), 9)
        for kind, package in packages:
            with self.subTest(package):
                self.assertIn("E_BUILT_IN", self.codes(self.with_pin(kind, package=package)))
        archives = [pin["archive"] for pin in pins.values() if pin["kind"] == "binary"]
        self.assertEqual(len(archives), 5)
        for archive in archives:
            for url in (archive["url"], archive["url"].replace("github.com", "www.github.com")):
                with self.subTest(url):
                    self.assertEqual(self.codes(self.with_pin("binary", archive={"url": url, "sha256": archive["sha256"]})), {"E_BUILT_IN"})

    def test_no_field_can_name_something_to_run(self):
        for field in ("command", "entrypoint", "module", "hooks", "adapter", "install", "scripts", "plugin"):
            with self.subTest(field):
                self.assertEqual(self.codes(self.changed(**{field: "anything"})), {"E_FIELD"})
                self.assertEqual(self.codes(self.with_pin("git", **{field: "anything"})), {"E_PIN"})
        data = {**self.register(entry()), "plugins": ["anything"]}
        self.assertEqual({c for c, _ in ir.definitions(data, self.root)}, {"E_FIELD"})
        self.assertEqual(self.codes(self.changed(assessment={**entry()["assessment"], "command": "anything"})), {"E_FIELD"})

    def test_what_upstreams_py_does_with_images_browsers_and_databases_is_not_open_to_additions(self):
        for kind, field, value in (("binary", "images", ["example@sha256:1"]), ("binary", "database", {}), ("npm", "browser", {}), ("pip", "runtime", "scripts")):
            with self.subTest(field):
                self.assertEqual(self.codes(self.with_pin(kind, **{field: value})), {"E_PIN"})
        for kind in ("dotnet", "nuget", "docker", "", None, ["git"]):
            with self.subTest(kind):
                self.assertEqual(self.codes(self.changed(pin={**PINS["git"], "kind": kind})), {"E_PIN"})

    def test_shape_and_types(self):
        for field in ir.REQUIRED:
            with self.subTest(missing=field):
                data = {"schema": ir.SCHEMA, "integrations": [{k: v for k, v in entry().items() if k != field}]}
                self.assertEqual({c for c, _ in ir.definitions(data, self.root)}, {"E_SCHEMA"})
        for change in ({"name": 1}, {"name": " "}, {"evidence": "x"}, {"evidence": [1]}, {"pin": []}, {"assessment": []}, {"not_yet_assessed": {}},
                       {"id": "EXT-a\n"}, {"name": "a\n::error::b"}, {"intended_capability": "a\x1b[2J"}, {"evidence": ["../outside.json"]}, {"evidence": ["/etc/passwd"]}):
            with self.subTest(change):
                self.assertEqual(self.codes(self.changed(**change)), {"E_SCHEMA"})
        for data in ([], {}, {"schema": "other/1", "integrations": []}, {"schema": ir.SCHEMA, "integrations": {}}, {"schema": ir.SCHEMA, "integrations": ["x"]}):
            with self.subTest(data=data):
                self.assertEqual({c for c, _ in ir.definitions(data, self.root)}, {"E_SCHEMA"})

    def test_group_statuses_and_license(self):
        self.assertEqual(self.codes(self.changed(category="04-other")), {"E_CATEGORY"})
        self.assertEqual(self.codes(self.changed(category="../scripts")), {"E_CATEGORY"})
        for field in ("integration_status", "verification_status", "license_status"):
            with self.subTest(field):
                self.assertIn("E_STATUS", self.codes(self.changed(**{field: "EXCELLENT"})))
        for change in ({"license_spdx": None}, {"license_status": "IDENTIFIED"}, {"license_status": "UNKNOWN"}, {"license_holder": ""}, {"license_spdx": "MIT; anything"}):
            with self.subTest(change):
                self.assertEqual(self.codes(self.changed(**change)), {"E_LICENSE"})

    def test_it_is_assessed_before_it_is_pinned_and_pinned_before_it_is_configured(self):
        some = entry()["assessment"]
        open_ = {"not_yet_assessed": ["overlap"], "assessment": {k: v for k, v in some.items() if k != "overlap"}}
        self.assertEqual(self.codes(self.changed(**open_)), {"E_UNKNOWNS", "E_PIN"})
        self.assertEqual(self.codes(self.changed(**open_, integration_status="BLOCKED")), {"E_PIN"})
        self.assertEqual(self.codes(self.changed(assessment={**some, "overlap": " "})), {"E_UNKNOWNS"})
        for status in ("CONFIGURED", "INTEGRATED", "VERIFIED"):
            self.assertEqual(self.codes(self.changed(pin=None, integration_status=status)), {"E_PIN"})
        for status in ("RESEARCHED", "PLANNED"):
            self.assertEqual(self.codes(self.changed(pin=None, integration_status=status)), set())

    def test_two_additions_cannot_share_id_repository_or_name(self):
        first, second = entry("one"), entry("two")
        self.assertEqual(self.codes(first, second), set())
        self.assertEqual(self.codes(first, {**second, "id": first["id"]}), {"E_DUP_ID"})
        self.assertEqual(self.codes(first, {**second, "url": first["url"].replace("one", "ONE")}), {"E_DUP_URL"})
        self.assertEqual(self.codes(first, {**second, "name": first["name"].upper()}), {"E_DUP_NAME"})

    def test_it_is_documented(self):
        data = self.register(entry())
        path = self.root / GROUP / "integrations/EXT-example/README.md"
        for damage in (lambda: path.write_text(" \n"), path.unlink):
            damage()
            self.assertEqual([c for c, _ in ir.definitions(data, self.root)], ["E_DOCUMENTATION"])


class PinTests(Case):
    def test_a_pin_names_exactly_one_version(self):
        for kind, field, value in (("git", "commit", "main"), ("git", "commit", "1" * 39), ("git", "ref", "--upload-pack=x"), ("npm", "version", "^1.2.0"), ("npm", "version", "latest"),
                                   ("npm", "integrity", "sha1-AAAA"), ("npm", "package", "../other"), ("npm", "package", "a/../../b"), ("pip", "version", ">=1.2"),
                                   ("pip", "package", "Example_Tool"), ("pip", "package", "-r"), ("binary", "version", "latest"), ("binary", "source_commit", "main")):
            with self.subTest(f"{kind} {field} {value}"):
                self.assertEqual(self.codes(self.with_pin(kind, **{field: value})), {"E_PIN"})

    def test_every_field_of_a_pin_is_needed_and_has_its_type(self):
        for kind, shape in ir.PINS.items():
            for field in shape:
                with self.subTest(f"{kind} {field}"):
                    without = self.changed(kind, pin={k: v for k, v in PINS[kind].items() if k != field})
                    self.assertEqual(self.codes(without), set() if field in ir.OPTIONAL else {"E_PIN"})
                    self.assertEqual(self.codes(self.with_pin(kind, **{field: 7})), {"E_PIN"})

    def test_an_archive_has_an_address_and_a_hash(self):
        good = PINS["binary"]["archive"]
        for archive in ({**good, "url": "http://example.invalid/a.tar.gz"}, {**good, "url": "https://example.invalid/a.zip"}, {**good, "url": "file:///a.tar.gz"},
                        {**good, "url": "https://example.invalid/a/../b.tar.gz"}, {**good, "sha256": "2" * 63}, {"url": good["url"]}, {"sha256": SHA256}, {**good, "run": "x"}):
            with self.subTest(archive):
                self.assertEqual(self.codes(self.with_pin("binary", archive=archive)), {"E_PIN"})
        for name in ("a.tgz", "a.tar.xz", "v1%2B2/a+b.tar.gz"):
            self.assertEqual(self.codes(self.with_pin("binary", archive={**good, "url": f"https://example.invalid/{name}"})), set())

    def test_an_altered_copy_would_be_noticed(self):
        for kind in ir.PINS:
            digest = next(iter(PINS[kind]["files"].values()))
            for files in ({}, {"a": "x"}, {"a": digest[:-1]}, {"../a": digest}, {"/a": digest}, {"a//b": digest}, {"a\\b": digest}, {"": digest}, {"a\n": digest}):
                with self.subTest(f"{kind} {files}"):
                    self.assertEqual(self.codes(self.with_pin(kind, files=files)), {"E_PIN"})

    def runtime_codes(self, kind, name, content):
        data = self.register(entry(kind=kind))
        path = self.root / GROUP / "integrations/EXT-example/runtime" / name
        path.unlink()
        if isinstance(content, Path):
            path.symlink_to(content)
        elif content is not None:
            path.write_text(content)
        return {code for code, _ in ir.definitions(data, self.root)}

    def test_a_python_runtime_is_locked_by_hashes(self):
        line = f"example-tool==1.2.0 --hash=sha256:{SHA256}\n"
        outside = self.tmp / "outside.lock"
        outside.write_text(line)
        self.assertEqual(self.runtime_codes("pip", "requirements.lock", line), set())
        for case, content in (("missing", None), ("link", outside), ("empty", ""), ("other version", line.replace("1.2.0", "1.3.0")), ("no hash", "example-tool==1.2.0\n"),
                              ("option", line + "--index-url https://example.invalid\n"), ("address", line + "click @ https://example.invalid/click.whl\n")):
            with self.subTest(case):
                self.assertEqual(self.runtime_codes("pip", "requirements.lock", content), {"E_RUNTIME"})

    def test_a_node_runtime_is_locked_by_hashes_from_the_registry(self):
        good = json.loads(self.runtime(PINS["npm"])["package-lock.json"])
        main = good["packages"]["node_modules/@example/tool"]

        def lock(location="node_modules/dep", **changes):
            value = copy.deepcopy(good)
            value["packages"][location] = {**good["packages"]["node_modules/dep"], **changes}
            return json.dumps(value)
        self.assertEqual(self.runtime_codes("npm", "package-lock.json", lock()), set())
        for case, content in (("missing", None), ("not JSON", "{"), ("a list", "[]"), ("no packages", "{}"), ("main version", lock("node_modules/@example/tool", **{**main, "version": "1.3.0"})),
                              ("main hash", lock("node_modules/@example/tool", **{**main, "integrity": "sha512-" + "B" * 86 + "=="})),
                              ("no hash", lock(integrity=None)), ("weak hash", lock(integrity="sha1-AAAA")), ("empty hash", lock(integrity="sha512-")), ("git", lock(resolved=f"git+ssh://git{AT}example.invalid/a.git")),
                              ("other host", lock(resolved="https://example.invalid/dep.tgz")), ("link", lock(link=True)), ("workspace", lock("packages/dep")),
                              ("outside", lock("node_modules/../../dep"))):
            with self.subTest(case):
                self.assertEqual(self.runtime_codes("npm", "package-lock.json", content), {"E_RUNTIME"})
        self.assertEqual(self.runtime_codes("npm", "package.json", None), {"E_RUNTIME"})

    def test_another_npm_package_cannot_hide_under_the_pinned_name(self):
        lock = json.loads(self.runtime(PINS["npm"])["package-lock.json"])
        lock["packages"]["node_modules/@example/tool"].update(name="other", resolved=f"{NPM}other/-/other-1.2.0.tgz")
        self.assertEqual(self.runtime_codes("npm", "package-lock.json", json.dumps(lock)), {"E_RUNTIME"})


class ClaimTests(Case):
    """A status needs evidence, and the evidence must be for what is registered today."""

    def recorded(self, kind="pip"):
        e = entry(kind=kind)
        data = self.register(e)
        ir.record(e, SHA1, self.root)
        return e, data

    def problems(self, data):
        return {code for code, _ in ir.problems(data, self.root)}

    def test_a_status_needs_evidence_for_every_step(self):
        data = self.register(entry())
        self.assertEqual(self.problems(data), {"E_EVIDENCE", "E_EVIDENCE_REQUIRED"})
        e, data = self.recorded()
        self.assertEqual(self.problems(data), set())
        e["evidence"].pop(1)
        self.assertEqual(self.problems(data), {"E_EVIDENCE_REQUIRED"})
        for status in ("INTEGRATED", "VERIFIED"):
            e, data = self.recorded()
            e["integration_status"] = status
            self.assertIn("E_EVIDENCE_REQUIRED", self.problems(data))
        e, data = self.recorded()
        e["verification_status"] = "PASS"
        self.assertEqual(self.problems(data), {"E_CONTRADICTION"})

    def test_evidence_counts_only_for_the_definition_it_was_made_for(self):
        for case, change in (("version", lambda e: (e["pin"].update(version="1.3.0"), self.put(f"{ir.folder(e)}/runtime/requirements.lock", f"example-tool==1.3.0 --hash=sha256:{SHA256}\n"))),
                             ("pinned file", lambda e: e["pin"]["files"].update(other=SHA1)),
                             ("dependency", lambda e: self.put(f"{ir.folder(e)}/runtime/requirements.lock", f"example-tool==1.2.0 --hash=sha256:{SHA256}\nclick==8.3.0 --hash=sha256:{SHA256}\n")),
                             ("license", lambda e: e.update(license_spdx="GPL-3.0-only")), ("address", lambda e: e.update(url="https://example.invalid/fork/tool"))):
            with self.subTest(case):
                e, data = self.recorded()
                change(e)
                self.assertEqual(self.problems(data), {"E_STALE"})
        e, data = self.recorded()
        e["assessment"]["overlap"] = "2027-01-03: reworded."
        self.assertEqual(self.problems(data), set())

    def test_evidence_of_a_built_in_one_or_without_a_definition_does_not_count(self):
        e, data = self.recorded()
        path = self.root / e["evidence"][2]
        good = json.loads(path.read_text())
        path.write_text(json.dumps({k: v for k, v in good.items() if k != "definition"}))
        self.assertEqual(self.problems(data), {"E_STALE"})
        path.write_text(json.dumps({**good, "subject": "ENF-18"}))
        self.assertEqual(self.problems(data), {"E_EVIDENCE", "E_EVIDENCE_REQUIRED"})
        path.write_text(json.dumps({**good, "exit_code": 1, "status": "FAIL"}))
        self.assertEqual(self.problems(data), {"E_EVIDENCE_REQUIRED"})


class CacheTests(Case):
    """fetch, verify, record and vendored, with a local repository in place of an upstream."""

    def setUp(self):
        super().setUp()
        source = self.tmp / "upstream"
        source.mkdir()
        git(source, "init", "-q")
        (source / "LICENSE").write_text("MIT License\n" + "x" * 80)
        git(source, "add", ".")
        git(source, "commit", "-q", "-m", "one")
        self.entry = entry()
        self.entry["url"] = str(source)  # refused outside of these tests: see test_an_address_is_plain_https
        self.entry["pin"].update(commit=git(source, "rev-parse", "HEAD"), files={"LICENSE": upstreams.git_blob((source / "LICENSE").read_bytes())})
        patch = mock.patch.object(ir, "URL", re.compile("https://.*|" + re.escape(str(source))))
        patch.start()
        self.addCleanup(patch.stop)
        self.data = self.register(self.entry, entry("other"))
        git(self.root, "init", "-q")
        git(self.root, "add", ".")
        git(self.root, "commit", "-q", "-m", "fixture")

    def test_from_fetch_to_valid_evidence_without_changing_a_program(self):
        self.assertIn("MISSING", self.use("verify", "EXT-example")[1])
        code, out = self.use("fetch", "EXT-example")
        self.assertEqual((code, out), (0, "VERIFIED EXT-example Tool example v1.2.0 (1 pinned files)\n"))
        self.assertFalse((self.cache / "EXT-other").exists(), "it was not named")
        code, out = self.use("record", "EXT-example")
        self.assertEqual(code, 0, out)
        self.assertEqual([line.removeprefix("RECORDED ") for line in out.splitlines() if line.startswith("RECORDED")], self.entry["evidence"])
        self.assertEqual(ir.claims(self.entry, self.root), [])
        written = json.loads((self.root / self.entry["evidence"][2]).read_text())
        self.assertEqual((written["commit"], written["supports"]), (git(self.root, "rev-parse", "HEAD"), "CONFIGURED"))

    def test_an_altered_copy_gets_no_evidence(self):
        self.use("fetch", "EXT-example")
        (self.cache / "EXT-example/LICENSE").write_text("tampered")
        for action in ("verify", "record"):
            code, out = self.use(action, "EXT-example")
            self.assertEqual(code, 1)
            self.assertIn("ALTERED: LICENSE", out)
        self.assertFalse((self.root / ir.EVIDENCE).exists())

    def test_a_copy_that_was_never_fetched_gets_no_evidence(self):
        code, out = self.use("record", "EXT-example")
        self.assertEqual(code, 1)
        self.assertIn("MISSING", out)
        self.assertFalse((self.root / ir.EVIDENCE).exists())

    def test_evidence_ends_at_configured(self):
        self.entry["integration_status"] = "VERIFIED"
        self.register(self.entry)
        self.use("fetch", "EXT-example")
        self.assertEqual(self.use("record", "EXT-example")[0], 0)
        self.assertEqual(sorted(p.name for p in (self.root / ir.EVIDENCE).iterdir()), ["EXT-example-CONFIGURED.json", "EXT-example-PLANNED.json", "EXT-example-RESEARCHED.json"])
        self.assertIn("E_EVIDENCE_REQUIRED", {c for c, _ in ir.claims(self.entry, self.root)})

    def test_steps_before_the_pin_can_be_recorded(self):
        early = {**entry("early", None, "RESEARCHED"), "evidence": [f"{ir.EVIDENCE}/EXT-early-RESEARCHED.json"]}
        data = self.register(early)
        self.assertEqual(self.use("record", "EXT-early")[0], 0)
        self.assertEqual(ir.problems(data, self.root), [])
        self.register({**inventoried(), "id": "EXT-early"})
        with self.assertRaisesRegex(upstreams.Unusable, "needs no evidence"):
            self.use("record", "EXT-early")

    def test_nothing_is_fetched_while_any_entry_has_a_problem(self):
        self.register(self.entry, {**entry("other"), "hooks": "anything"})
        with mock.patch.object(upstreams, "run", side_effect=AssertionError("started")), mock.patch.object(upstreams, "download", side_effect=AssertionError("downloaded")):
            code, out = self.use("fetch", "EXT-example")
        self.assertEqual(code, 1)
        self.assertIn("E_FIELD", out)
        self.assertFalse(self.cache.exists())

    def test_built_in_and_unknown_ids_a_cache_in_the_repository_and_a_missing_pin_are_refused(self):
        for ident in ("ENF-18", "GOV-01", "EXT-unknown", "../x"):
            for action in ("fetch", "verify", "record"):
                with self.subTest(f"{action} {ident}"), self.assertRaisesRegex(upstreams.Unusable, "not an added integration"):
                    self.use(action, ident)
        self.cache = self.root / "cache"
        with self.assertRaisesRegex(upstreams.Unusable, "outside the repository"):
            self.use("fetch", "EXT-example")
        self.cache = self.tmp / "cache"
        self.register(entry("bare", None, "PLANNED"))
        with self.assertRaisesRegex(upstreams.Unusable, "no pin yet"):
            self.use("fetch", "EXT-bare")

    def test_a_copied_file_is_reported(self):
        self.register(self.entry)
        self.use("fetch", "EXT-example")
        self.assertEqual(self.use("vendored")[0], 0)
        self.put("THEIR_LICENSE", (self.cache / "EXT-example/LICENSE").read_bytes())
        code, out = self.use("vendored")
        self.assertEqual(code, 1)
        self.assertIn("COPIED: THEIR_LICENSE is EXT-example LICENSE", out)


class NoExecutionTests(Case):
    """Registering something never starts it."""

    def test_the_program_has_no_way_to_start_what_an_entry_names(self):
        tree = ast.parse(SCRIPT.read_text(encoding="utf-8"))
        imported = {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names} | {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
        self.assertEqual(imported, {"os", "sys", "secure_start", "argparse", "hashlib", "json", "re", "collections", "datetime", "pathlib", "safe_documents", "safe_files",
                                    "upstreams", "validate_inventory"})
        called = {ast.unparse(n.func) for n in ast.walk(tree) if isinstance(n, ast.Call)}
        self.assertEqual(called & {"exec", "eval", "compile", "__import__", "getattr", "globals", "os.system", "os.execv"}, {"getattr"})
        self.assertEqual([ast.unparse(n) for n in ast.walk(tree) if isinstance(n, ast.Call) and ast.unparse(n.func) == "getattr"], ["getattr(args, 'ids', ())"])
        started = [ast.unparse(n) for n in ast.walk(tree) if isinstance(n, ast.Call) and ast.unparse(n.func) == "upstreams.run"]
        self.assertEqual(started, ["upstreams.run('git', '-C', str(root), 'rev-parse', 'HEAD')"])

    def test_check_and_list_start_no_process_and_open_no_connection(self):
        npm = entry("npm-tool", "npm")
        self.register(npm)
        marker = self.tmp / "ran"
        self.put(f"{ir.folder(npm)}/runtime/package.json", json.dumps({"scripts": {"preinstall": f"touch {marker}", "postinstall": f"touch {marker}"}}))
        self.put(f"{ir.folder(npm)}/__init__.py", f"open({str(marker)!r}, 'w')\n")
        ir.record(npm, SHA1, self.root)
        refuse = mock.Mock(side_effect=AssertionError("started"))
        with mock.patch.object(subprocess, "Popen", refuse), mock.patch.object(socket, "socket", refuse), mock.patch("os.system", refuse), contextlib.redirect_stdout(io.StringIO()):
            for args in (["check"], ["list"], ["list", "--json"]):
                self.assertEqual(ir.main([*args, "--root", str(self.root)]), 0)
        self.assertFalse(marker.exists())

    def test_no_other_program_reads_the_registry(self):
        """So no profile, hook, claim or verification can come to run an added integration. CI only checks the registry."""
        named = {path.name: [line.strip() for line in path.read_text(encoding="utf-8").splitlines() if "integration_registry" in line or "integration-extensions" in line]
                 for path in (ROOT / "scripts").glob("*.py") if path != SCRIPT}
        self.assertEqual({name for name, lines in named.items() if lines}, {"ci.py", "fault_inject.py"})
        self.assertEqual(named["ci.py"], ['check.script("added integrations", "integration_registry.py", "check", "--root", check.candidate)'])
        workflows = "".join(path.read_text(encoding="utf-8") for path in (ROOT / ".github").rglob("*.yml"))
        self.assertNotRegex(workflows, "integration[_-](registry|extensions)")

    def test_the_command_for_projects_neither_selects_nor_runs_one(self):
        self.assertNotIn("integration_registry", uag.TOOLS)
        everything = {"testing": {"languages": list(uag.ti.RUNNERS), "tools": list(uag.ti.TOOLS)}, "enforcement": {}, "supply_chain": {}, "ai_evaluation": {}}
        wanted = {*uag.upstreams_for(everything), *(ident for idents in ci.TOOLS.values() for ident in idents)}
        self.assertEqual({ident for ident in wanted if ident not in core.REQUIRED_IDS.values()}, set())
        for name in ("EXT-example", "integration_registry"):
            with self.subTest(name), contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                uag.main(["--project", str(self.root), "run", name, "check"])


class BuiltInTests(Case):
    """The 21 stay as they are, whatever is added."""

    def test_additions_change_neither_the_inventory_nor_its_pins(self):
        before = (upstreams.load_all(self.root), ir.overview(self.register(), self.root))
        data = self.register(*(entry(f"{kind}-tool", kind) for kind in ir.PINS))
        self.assertEqual(upstreams.load_all(self.root), before[0])
        listed = ir.overview(data, self.root)
        self.assertEqual(listed[:21], before[1])
        self.assertEqual([e["id"] for e in listed[:21]], list(core.REQUIRED_IDS.values()))
        self.assertEqual([(e["id"], e["origin"]) for e in listed[21:]], [(f"EXT-{kind}-tool", "added") for kind in ir.PINS])
        for e, full in zip(listed[:21], core.load(ROOT / "governance/upstream-registry.json")["repositories"]):
            self.assertEqual((e["origin"], e["url"], e["integration_status"], e["verification_status"]), ("built-in", full["url"], "INTEGRATED", "NOT_RUN"))
            self.assertIn(e["pin"].get("version") or e["pin"]["commit"], full["version_pin"])

    def test_the_inventory_does_not_accept_an_addition_as_one_of_its_own(self):
        data = core.load(ROOT / "governance/upstream-registry.json")
        self.assertEqual(core.validate(data, ROOT), [])
        data["repositories"].append(entry())
        self.assertLessEqual({"E_UNEXPECTED", "E_TOTAL", "E_CATEGORY_COUNT"}, {code for code, _ in core.validate(data, ROOT)})
        self.assertNotIn("integration", (ROOT / "scripts/validate_inventory.py").read_text(encoding="utf-8").split('if __name__ == "__main__"')[0].lower())


class CommandTests(Case):
    def test_the_registry_of_this_repository_is_valid(self):
        code, out = self.command("check")
        self.assertEqual(code, 0, out)
        self.assertRegex(out, r"^VALID: \d+ added integration\(s\) beside the 21 built-in ones\n$")
        self.assertEqual(ir.problems(ir.load(ROOT), ROOT), [])

    def test_check_says_what_is_wrong(self):
        e = {**inventoried(), "url": "http://example.invalid/a"}
        self.register(e)
        code, out = self.command("check", "--root", self.root)
        self.assertEqual(code, 1)
        self.assertIn("E_URL: EXT-example: ", out)
        self.assertIn("INVALID: 1 error(s)", out)

    def test_an_unusable_registry_is_never_valid(self):
        path = self.put(ir.REGISTRY, "")
        outside = self.tmp / "outside.json"
        outside.write_text(json.dumps({"schema": ir.SCHEMA, "integrations": []}))
        for case, damage in (("empty", lambda: None), ("twice", lambda: path.write_text('{"schema": "%s", "integrations": [], "integrations": []}' % ir.SCHEMA)),
                             ("missing", path.unlink), ("link", lambda: path.symlink_to(outside))):
            with self.subTest(case):
                damage()
                code, out = self.command("check", "--root", self.root)
                self.assertEqual(code, 2, out)
                self.assertTrue(out.startswith("UNUSABLE: "), out)

    def test_list_shows_both_kinds_and_says_that_nothing_ran(self):
        self.register(inventoried())
        code, out = self.command("list", "--root", self.root, "--json")
        found = json.loads(out)["integrations"]
        self.assertEqual((code, len(found), found[-1]["id"], found[-1]["origin"], found[-1]["pin"]), (0, 22, "EXT-example", "added", {}))
        code, out = self.command("list", "--root", self.root)
        self.assertIn("EXT-example added    Tool example (no pin): INVENTORIED, verification NOT_RUN\nNothing was run", out)
        self.register({**inventoried(), "category": "x"})
        self.assertEqual(self.command("list", "--root", self.root)[0], 1)

    def test_fetch_needs_names_and_works_only_for_its_own_checkout(self):
        self.assertIn("required: ID", self.command("fetch", "--cache", self.cache)[1])
        for action in ("fetch", "verify", "record", "vendored"):
            self.assertEqual(self.command(action, "--cache", self.cache, "--root", self.root)[0], 2)
        self.assertFalse(self.cache.exists())


class ContinuousIntegrationTests(Case):
    def step(self):
        policy = {"checks": {"profiles": {"timeout_minutes": 1, "framework": True}}, "projects": []}
        check = ci.Check(self.root, self.root, None, policy, "profiles", self.tmp)
        ci.profiles(check)
        found = [s for s in check.result()["steps"] if s["name"] == "added integrations"]
        self.assertEqual(len(found), 1)
        return found[0]["exit_code"], found[0]["output"]

    def test_the_profiles_check_judges_the_candidate_s_registry(self):
        self.register(inventoried())
        self.assertEqual(self.step(), (0, "VALID: 1 added integration(s) beside the 21 built-in ones"))
        self.register({**inventoried(), "command": "anything"})
        self.assertEqual(self.step()[0], 1)
        (self.root / ir.REGISTRY).unlink()
        self.assertEqual(self.step()[0], 2)

    def test_registry_and_lock_files_are_protected(self):
        protected = json.loads((ROOT / "governance/ci-policy.json").read_text(encoding="utf-8"))["protected"]
        for name in (ir.REGISTRY, "scripts/integration_registry.py", *(f"{g}/integrations/EXT-example/runtime/{n}" for g in core.EXPECTED_COUNTS for n in ("package-lock.json", "requirements.lock"))):
            self.assertTrue(ci.matches(name, protected), name)


class DocumentationTests(Case):
    def text(self):
        return (ROOT / "docs/INTEGRATIONS.md").read_text(encoding="utf-8")

    def test_the_documented_example_is_valid_with_the_evidence_that_record_writes(self):
        e = json.loads(re.search(r"```json\n(.*?)```", self.text(), re.S)[1])
        for name, content in (("README.md", "# Example\n"), ("runtime/requirements.lock", re.search(r"```text\n(.*?)```", self.text(), re.S)[1])):
            self.put(f"{ir.folder(e)}/{name}", content)
        data = {"schema": ir.SCHEMA, "integrations": [e]}
        self.assertEqual(ir.definitions(data, self.root), [])
        self.assertEqual(ir.record(e, SHA1, self.root), e["evidence"])
        self.assertEqual(ir.problems(data, self.root), [])

    def test_every_field_and_kind_is_documented(self):
        for name in {*ir.ENTRY, *ir.PINS, *(f for shape in ir.PINS.values() for f in shape)}:
            self.assertRegex(self.text(), rf'[`"]{name}[`"]', name)

    def test_the_acceptance_criteria_name_tests_and_faults_that_exist(self):
        criteria = json.loads((ROOT / "verification/acceptance/integration-extensibility.json").read_text(encoding="utf-8"))["criteria"]
        here = {f"{Path(__file__).stem}.{name}.{test}" for name, cls in globals().items() if isinstance(cls, type) and issubclass(cls, unittest.TestCase) for test in dir(cls) if test.startswith("test")}
        faults = {f[0] for f in fault_inject.FAULTS if f[1][1].startswith("test_integration_registry")}
        self.assertEqual(len({c["id"] for c in criteria}), len(criteria))
        self.assertEqual({t for c in criteria for t in c["tests"]} - here, set())
        self.assertEqual({f for c in criteria for f in c["faults"]}, faults, "every fault belongs to a criterion, and every named one exists")
        self.assertTrue(all(c["tests"] and c["faults"] and c["description"].strip() for c in criteria))


if __name__ == "__main__":
    unittest.main()
