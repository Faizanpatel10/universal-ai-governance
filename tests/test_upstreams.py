"""Pinned upstreams: a missing, moved or altered upstream must fail verification. No network."""
import hashlib
import io
import json
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
import zipfile
from contextlib import redirect_stderr
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import upstreams  # noqa: E402

GIT = ["git", "-c", "user.name=fixture", "-c", "user.email=fixture@localhost", "-c", "commit.gpgsign=false"]


def git(cwd, *args):
    return subprocess.run([*GIT, *args], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


class Case(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.cache = self.tmp / "cache"

    def make_upstream(self):
        """A local stand-in for an upstream repository: two commits, the first one pinned."""
        source = self.tmp / "upstream"
        source.mkdir()
        git(source, "init", "-q")
        (source / "LICENSE").write_text("MIT License\n\nCopyright (c) fixture\n" + "x" * 80 + "\n")
        (source / "skill.md").write_text("# A skill\n\nEvidence before claims.\n" + "y" * 80 + "\n")
        git(source, "add", ".")
        git(source, "commit", "-q", "-m", "one")
        pinned = git(source, "rev-parse", "HEAD")
        (source / "skill.md").write_text("# A skill, changed later\n")
        git(source, "commit", "-q", "-am", "two")
        files = {name: upstreams.git_blob(subprocess.run(["git", "show", f"{pinned}:{name}"], cwd=source,
                                                          check=True, capture_output=True).stdout)
                 for name in ("LICENSE", "skill.md")}
        entry = {"kind": "git", "name": "Fixture", "url": str(source), "commit": pinned, "files": files}
        return {"upstreams": {"GOV-01": entry}}

    def verify(self, lock, root=ROOT):
        return upstreams.verify(self.cache, ["GOV-01"], lock, root)["GOV-01"]


class GitUpstreamTests(Case):
    def test_a_fetched_pin_verifies(self):
        lock = self.make_upstream()
        self.assertEqual(upstreams.fetch(self.cache, ["GOV-01"], lock), {"GOV-01": []})
        self.assertEqual(self.verify(lock), [])

    def test_an_upstream_that_was_never_fetched_fails(self):
        self.assertTrue(self.verify(self.make_upstream())[0].startswith("MISSING"))

    def test_an_altered_file_fails(self):
        lock = self.make_upstream()
        upstreams.fetch(self.cache, ["GOV-01"], lock)
        (self.cache / "GOV-01" / "skill.md").write_text("# Tampered\n")
        self.assertIn("ALTERED: skill.md", self.verify(lock))

    def test_a_checkout_of_another_commit_fails(self):
        lock = self.make_upstream()
        upstreams.fetch(self.cache, ["GOV-01"], lock)
        git(self.cache / "GOV-01", "checkout", "-q", "--detach", git(self.tmp / "upstream", "rev-parse", "HEAD"))
        found = self.verify(lock)
        self.assertTrue(any(p.startswith("WRONG_COMMIT") for p in found), found)

    def test_a_removed_upstream_file_fails(self):
        lock = self.make_upstream()
        upstreams.fetch(self.cache, ["GOV-01"], lock)
        (self.cache / "GOV-01" / "LICENSE").unlink()
        self.assertIn("MISSING_FILE: LICENSE", self.verify(lock))

    def test_a_clone_from_another_source_fails(self):
        lock = self.make_upstream()
        upstreams.fetch(self.cache, ["GOV-01"], lock)
        git(self.cache / "GOV-01", "remote", "set-url", "origin", "https://example.invalid/other")
        self.assertTrue(any(p.startswith("WRONG_SOURCE") for p in self.verify(lock)))


class VendoringTests(Case):
    def test_a_verbatim_upstream_file_in_the_repository_is_reported(self):
        lock = self.make_upstream()
        upstreams.fetch(self.cache, ["GOV-01"], lock)
        repo = self.tmp / "repo"
        repo.mkdir()
        git(repo, "init", "-q")
        (repo / "notes.md").write_text("our own text, long enough to be considered at all " * 3)
        self.assertEqual(upstreams.vendored(self.cache, lock, repo), [])
        shutil.copy(self.cache / "GOV-01" / "LICENSE", repo / "THEIR_LICENSE")
        self.assertEqual(upstreams.vendored(self.cache, lock, repo),
                         ["COPIED: THEIR_LICENSE is GOV-01 LICENSE, with no entry under copied_into_repository"])
        lock["copied_into_repository"] = {"THEIR_LICENSE": "GOV-01"}
        self.assertEqual(upstreams.vendored(self.cache, lock, repo), [])


class NpmRuntimeTests(Case):
    def make_runtime(self):
        """A fake repository and cache shaped like the pinned Context7 runtime."""
        root = self.tmp / "repo"
        runtime = root / "runtime"
        runtime.mkdir(parents=True)
        lock_json = {"lockfileVersion": 3, "packages": {
            "": {"name": "fixture"},
            "node_modules/@example/server": {"version": "1.2.3", "integrity": "sha512-fixture"},
            "node_modules/dep": {"version": "0.1.0"}}}
        (runtime / "package.json").write_text("{}\n")
        (runtime / "package-lock.json").write_text(json.dumps(lock_json))
        dest = self.cache / "GOV-03"
        for name, version in (("@example/server", "1.2.3"), ("dep", "0.1.0")):
            (dest / "node_modules" / name).mkdir(parents=True)
            (dest / "node_modules" / name / "package.json").write_text(json.dumps({"version": version}))
        (dest / "node_modules/@example/server/index.js").write_text("console.log('fixture')\n")
        shutil.copy(runtime / "package.json", dest / "package.json")
        shutil.copy(runtime / "package-lock.json", dest / "package-lock.json")
        digest = hashlib.sha256(b"console.log('fixture')\n").hexdigest()
        entry = {"kind": "npm", "name": "Fixture", "package": "@example/server", "version": "1.2.3",
                 "integrity": "sha512-fixture", "runtime": "runtime", "files": {"index.js": digest}}
        return root, {"upstreams": {"GOV-03": entry}}

    def check(self, root, lock):
        return upstreams.verify(self.cache, ["GOV-03"], lock, root)["GOV-03"]

    def test_the_pinned_runtime_verifies(self):
        self.assertEqual(self.check(*self.make_runtime()), [])

    def test_an_altered_server_file_fails(self):
        root, lock = self.make_runtime()
        (self.cache / "GOV-03/node_modules/@example/server/index.js").write_text("tampered\n")
        self.assertIn("ALTERED: @example/server/index.js", self.check(root, lock))

    def test_a_dependency_at_another_version_fails(self):
        root, lock = self.make_runtime()
        (self.cache / "GOV-03/node_modules/dep/package.json").write_text(json.dumps({"version": "9.9.9"}))
        self.assertIn("WRONG_VERSION: node_modules/dep is 9.9.9, the lock says 0.1.0", self.check(root, lock))

    def test_a_lock_that_no_longer_names_the_pin_fails(self):
        root, lock = self.make_runtime()
        lock["upstreams"]["GOV-03"]["version"] = "1.2.4"
        self.assertTrue(any(p.startswith("WRONG_PIN") for p in self.check(root, lock)))

    def test_a_runtime_that_was_never_installed_fails(self):
        root, lock = self.make_runtime()
        shutil.rmtree(self.cache / "GOV-03" / "node_modules")
        self.assertTrue(self.check(root, lock)[0].startswith("MISSING"))


class PipRuntimeTests(Case):
    """A fake repository and virtual environment shaped like the pinned Spec Kit runtime."""

    HASH = "a" * 64

    def make_runtime(self):
        root = self.tmp / "repo"
        (root / "runtime").mkdir(parents=True)
        lock_text = f"# fixture\nspecify-cli==1.5.1 --hash=sha256:{self.HASH}\nclick==8.2.1 --hash=sha256:{self.HASH}\n"
        (root / "runtime/requirements.lock").write_text(lock_text)
        dest = self.cache / "GOV-02"
        site = dest / "venv/lib/python3.99/site-packages"
        for name in ("specify_cli-1.5.1", "click-8.2.1", "pip-25.0"):
            (site / f"{name}.dist-info").mkdir(parents=True)
        (site / "specify_cli").mkdir()
        (site / "specify_cli/__init__.py").write_text("VERSION = '1.5.1'\n")
        (dest / "requirements.lock").write_text(lock_text)
        entry = {"kind": "pip", "name": "Fixture", "package": "specify-cli", "version": "1.5.1", "runtime": "runtime",
                 "files": {"specify_cli/__init__.py": upstreams.git_blob(b"VERSION = '1.5.1'\n")}}
        return root, {"upstreams": {"GOV-02": entry}}, site

    def check(self, root, lock):
        return upstreams.verify(self.cache, ["GOV-02"], lock, root)["GOV-02"]

    def test_the_pinned_runtime_verifies_and_pip_itself_is_ignored(self):
        root, lock, _site = self.make_runtime()
        self.assertEqual(self.check(root, lock), [])

    def test_an_altered_installed_file_fails(self):
        root, lock, site = self.make_runtime()
        (site / "specify_cli/__init__.py").write_text("VERSION = 'patched'\n")
        self.assertIn("ALTERED: specify_cli/__init__.py", self.check(root, lock))

    def test_a_dependency_at_another_version_fails(self):
        root, lock, site = self.make_runtime()
        (site / "click-8.2.1.dist-info").rename(site / "click-9.0.0.dist-info")
        self.assertIn("WRONG_VERSION: click is 9.0.0, the lock says 8.2.1", self.check(root, lock))

    def test_an_extra_installed_package_fails(self):
        root, lock, site = self.make_runtime()
        (site / "requests-2.0.dist-info").mkdir()
        self.assertIn("WRONG_VERSION: requests is 2.0, the lock says None", self.check(root, lock))

    def test_a_lock_line_without_a_hash_is_unusable(self):
        root, lock, _site = self.make_runtime()
        (root / "runtime/requirements.lock").write_text("specify-cli==1.5.1\n")
        self.assertTrue(any(p.startswith("UNUSABLE") for p in self.check(root, lock)))

    def test_a_cache_lock_that_differs_from_the_committed_one_fails(self):
        root, lock, _site = self.make_runtime()
        (self.cache / "GOV-02/requirements.lock").write_text("# changed\n")
        self.assertTrue(any(p.startswith("ALTERED: requirements.lock") for p in self.check(root, lock)))

    def test_a_runtime_that_was_never_installed_fails(self):
        root, lock, _site = self.make_runtime()
        shutil.rmtree(self.cache / "GOV-02/venv")
        self.assertEqual(self.check(root, lock), ["MISSING: not fetched (run upstreams.py fetch)"])

    def test_a_lock_that_no_longer_names_the_pin_fails(self):
        root, lock, _site = self.make_runtime()
        lock["upstreams"]["GOV-02"]["version"] = "1.5.2"
        self.assertIn("WRONG_PIN: the committed lock does not name the pinned version", self.check(root, lock))


class DotnetRuntimeTests(Case):
    """A fake repository and cache shaped like the pinned Stryker.NET entry. Nothing here is .NET."""

    def make_runtime(self):
        root, dest = self.tmp / "repo", self.cache / "TEST-07"
        (root / "sample/Tests").mkdir(parents=True)
        packages = {"net10.0": {"xunit": {"type": "Direct", "resolved": "2.9.3", "contentHash": "hash-x"},
                                "sample": {"type": "Project"}}}
        (root / "sample/Tests/packages.lock.json").write_text(json.dumps({"version": 1, "dependencies": packages}))
        (dest / "packages/xunit/2.9.3").mkdir(parents=True)
        (dest / "packages/xunit/2.9.3/.nupkg.metadata").write_text(json.dumps({"contentHash": "hash-x"}))
        for part in ("sdk", "tool"):
            (dest / part).mkdir()
        (dest / "tool/Stryker.dll").write_bytes(b"fixture")
        entry = {"kind": "dotnet", "restore": "sample", "restore_project": "Tests",
                 "files": {"tool/Stryker.dll": hashlib.sha256(b"fixture").hexdigest()}}
        return root, {"upstreams": {"TEST-07": entry}}, dest

    def check(self, root, lock):
        return upstreams.verify(self.cache, ["TEST-07"], lock, root)["TEST-07"]

    def test_the_pinned_runtime_verifies(self):
        root, lock, _dest = self.make_runtime()
        self.assertEqual(self.check(root, lock), [])

    def test_altered_missing_and_drifted_parts_fail(self):
        root, lock, dest = self.make_runtime()
        (dest / "tool/Stryker.dll").write_bytes(b"tampered")
        self.assertEqual(self.check(root, lock), ["ALTERED: tool/Stryker.dll"])
        (dest / "tool/Stryker.dll").unlink()
        self.assertEqual(self.check(root, lock), ["MISSING_FILE: tool/Stryker.dll"])
        (dest / "tool/Stryker.dll").write_bytes(b"fixture")
        metadata = dest / "packages/xunit/2.9.3/.nupkg.metadata"
        metadata.write_text(json.dumps({"contentHash": "other"}))
        self.assertEqual(self.check(root, lock), ["WRONG_VERSION: NuGet package xunit 2.9.3 is another file"])
        metadata.unlink()
        self.assertEqual(self.check(root, lock), ["WRONG_VERSION: NuGet package xunit 2.9.3 is absent"])
        shutil.rmtree(dest / "sdk")
        self.assertEqual(self.check(root, lock), ["MISSING: not fetched (run upstreams.py fetch)"])

    def test_only_the_pinned_download_is_kept(self):
        source, target = self.tmp / "archive", self.tmp / "kept"
        source.write_bytes(b"official")
        self.assertIn("SHA-512 differs", str(upstreams.download(source.as_uri(), "0" * 128, target)))
        self.assertEqual((target.exists(), list(self.tmp.glob("*.partial"))), (False, []))
        self.assertIsNone(upstreams.download(source.as_uri(), hashlib.sha512(b"official").hexdigest(), target))
        self.assertEqual(target.read_bytes(), b"official")
        self.assertIn("could not be downloaded", upstreams.download((self.tmp / "none").as_uri(), "0" * 128, target))

    def test_a_refused_archive_is_not_unpacked(self):
        entry = {"sdk": {"url": "stand-in", "sha512": "0" * 128}}
        with mock.patch.object(upstreams, "download", return_value="refused"):
            self.assertEqual(upstreams.fetch_dotnet(entry, self.cache / "TEST-07", ROOT), ["refused"])
        self.assertEqual(list((self.cache / "TEST-07").iterdir()), [])


class BrowserTests(Case):
    """A stand-in archive in the layout of the pinned browser build."""

    def setUp(self):
        super().setUp()
        archive = self.tmp / "browser.zip"
        with zipfile.ZipFile(archive, "w") as bundle:
            item = zipfile.ZipInfo("shell/browser")
            item.external_attr = 0o755 << 16
            bundle.writestr(item, "fixture")
        self.dest = self.cache / "TEST-11"
        self.entry = {"name": "b", "version": "1", "url": archive.as_uri(), "directory": "browsers/b-1",
                      "sha512": hashlib.sha512(archive.read_bytes()).hexdigest(),
                      "files": {"shell/browser": hashlib.sha256(b"fixture").hexdigest()}}

    def test_the_pinned_archive_is_unpacked_with_its_executable_bit(self):
        self.assertEqual(upstreams.verify_browser(self.entry, self.dest), ["MISSING: the browser b 1 (run upstreams.py fetch)"])
        self.assertEqual(upstreams.fetch_browser(self.entry, self.dest), [])
        self.assertEqual(upstreams.verify_browser(self.entry, self.dest), [])
        self.assertTrue((self.dest / "browsers/b-1/shell/browser").stat().st_mode & 0o100)
        self.assertEqual([p.name for p in self.dest.iterdir()], ["browsers"])

    def test_another_archive_is_refused_and_an_altered_browser_reported(self):
        self.assertIn("SHA-512 differs", str(upstreams.fetch_browser({**self.entry, "sha512": "0" * 128}, self.dest)))
        self.assertFalse((self.dest / "browsers").exists())
        upstreams.fetch_browser(self.entry, self.dest)
        (self.dest / "browsers/b-1/shell/browser").write_text("tampered")
        self.assertEqual(upstreams.verify_browser(self.entry, self.dest), ["ALTERED: shell/browser"])


class BinaryTests(Case):
    """A stand-in release archive in the layout of Conftest's and Gitleaks' releases."""

    def setUp(self):
        super().setUp()
        self.dest, self.archive = self.cache / "ENF-19", self.tmp / "release.tar.gz"
        self.entry = {"kind": "binary", "archive": {"url": self.archive.as_uri()}, "files": {"tool": hashlib.sha256(b"fixture").hexdigest()}}
        self.pack("tool")

    def pack(self, *names):
        with tarfile.open(self.archive, "w:gz") as bundle:
            for name in names:
                item = tarfile.TarInfo(name)
                item.size, item.mode = 7, 0o755
                bundle.addfile(item, io.BytesIO(b"fixture"))
        self.entry["archive"]["sha256"] = hashlib.sha256(self.archive.read_bytes()).hexdigest()

    def test_the_pinned_archive_is_unpacked_and_replaces_the_earlier_one(self):
        self.assertEqual(upstreams.verify_binary(self.entry, self.dest), ["MISSING: not fetched (run upstreams.py fetch)"])
        (self.dest / "bin").mkdir(parents=True)
        (self.dest / "bin/old").write_text("")
        self.assertEqual(upstreams.fetch_binary(self.entry, self.dest), [])
        self.assertEqual(upstreams.verify_binary(self.entry, self.dest), [])
        self.assertEqual([p.name for p in self.dest.rglob("*")], ["bin", "tool"])
        self.assertTrue((self.dest / "bin/tool").stat().st_mode & 0o100)

    def test_another_archive_is_refused_before_it_is_unpacked(self):
        self.entry["archive"]["sha256"] = "0" * 64
        self.assertIn("SHA-256 differs", str(upstreams.fetch_binary(self.entry, self.dest)))
        self.assertFalse((self.dest / "bin").exists())

    def test_an_altered_binary_is_reported(self):
        upstreams.fetch_binary(self.entry, self.dest)
        (self.dest / "bin/tool").write_text("tampered")
        self.assertEqual(upstreams.verify_binary(self.entry, self.dest), ["ALTERED: tool"])

    def test_an_archive_cannot_write_outside_its_directory(self):
        self.pack("../outside")
        with self.assertRaises(tarfile.TarError):
            upstreams.fetch_binary(self.entry, self.dest)
        self.assertFalse((self.dest / "outside").exists())


class NugetPackageTests(Case):
    """A fake repository and cache shaped like the pinned Testcontainers entry. Nothing here is .NET or Docker."""

    def setUp(self):
        super().setUp()
        self.root, self.dest = self.tmp / "repo", self.cache / "TEST-12"
        (self.root / "sample/Tests").mkdir(parents=True)
        self.lock_file = self.root / "sample/Tests/packages.lock.json"
        self.lock_file.write_text(json.dumps({"dependencies": {"net10.0": {"Lib": {"type": "Direct", "resolved": "1.0.0", "contentHash": "hash"}}}}))
        package = self.dest / "packages/lib/1.0.0"
        package.mkdir(parents=True)
        (package / ".nupkg.metadata").write_text(json.dumps({"contentHash": "hash"}))
        (package / "Lib.dll").write_bytes(b"fixture")
        self.sdk = self.cache / "TEST-07/sdk/dotnet"
        self.sdk.parent.mkdir(parents=True)
        self.sdk.write_text("")
        self.entry = {"kind": "nuget", "package": "Lib", "version": "1.0.0", "content_hash": "hash", "sdk": "TEST-07",
                      "restore": "sample", "restore_project": "Tests", "images": ["db@sha256:0"],
                      "files": {"packages/lib/1.0.0/Lib.dll": hashlib.sha256(b"fixture").hexdigest()}}

    def check(self, present=True):
        with mock.patch.object(upstreams, "has_image", return_value=present):
            return upstreams.verify(self.cache, ["TEST-12"], {"upstreams": {"TEST-12": self.entry}}, self.root)["TEST-12"]

    def test_the_pinned_package_sdk_and_image_verify(self):
        self.assertEqual(self.check(), [])
        self.assertEqual(self.check(present=False), ["MISSING_IMAGE: db@sha256:0"])

    def test_altered_drifted_and_absent_parts_fail(self):
        library = self.dest / "packages/lib/1.0.0/Lib.dll"
        library.write_bytes(b"tampered")
        self.assertEqual(self.check(), ["ALTERED: packages/lib/1.0.0/Lib.dll"])
        library.write_bytes(b"fixture")
        self.entry["content_hash"] = "another"
        self.assertIn("WRONG_PIN", str(self.check()))
        self.lock_file.write_text("{}")
        self.assertNotEqual(self.check(), [])
        self.sdk.unlink()
        self.assertEqual(self.check(), ["MISSING: the .NET SDK of TEST-07 (run upstreams.py fetch)"])

    def test_nothing_is_restored_without_the_pinned_sdk(self):
        self.sdk.unlink()
        self.assertEqual(upstreams.fetch_nuget(self.entry, self.dest, self.root), ["needs the .NET SDK of TEST-07; fetch that first"])


class RealLockTests(unittest.TestCase):
    def test_the_testing_lock_pins_the_four_phase_2a_tools(self):
        lock = upstreams.load_lock(group="testing")
        self.assertEqual({k: v["license"] for k, v in lock["upstreams"].items()},
                         {"TEST-07": "Apache-2.0", "TEST-08": "BSD-3-Clause", "TEST-09": "Apache-2.0", "TEST-10": "MPL-2.0"})
        for upstream, entry in lock["upstreams"].items():
            with self.subTest(upstream=upstream):
                self.assertRegex(entry["source_commit"], r"^[0-9a-f]{40}$")
                self.assertRegex(entry["version"], r"^\d+\.\d+\.\d+$")
                self.assertTrue(entry["files"])
        self.assertEqual(sorted(upstreams.load_all()["upstreams"]),
                         [f"ENF-{n}" for n in range(14, 22)] + [f"GOV-{n:02d}" for n in range(1, 7)]
                         + [f"TEST-{n:02d}" for n in range(7, 14)])

    def test_the_live_lock_pins_the_three_phase_2b_tools_and_what_they_run(self):
        lock = upstreams.load_lock(group="live")["upstreams"]
        self.assertEqual({k: v["license"] for k, v in lock.items()}, {"TEST-11": "Apache-2.0", "TEST-12": "MIT", "TEST-13": "MIT"})
        for upstream, entry in lock.items():
            with self.subTest(upstream=upstream):
                self.assertRegex(entry["source_commit"], r"^[0-9a-f]{40}$")
                self.assertRegex(entry["version"], r"^\d+\.\d+\.\d+$")
                self.assertTrue(entry["files"])
        self.assertRegex(lock["TEST-11"]["browser"]["sha512"], r"^[0-9a-f]{128}$")
        self.assertTrue(lock["TEST-12"]["images"])
        for image in lock["TEST-12"]["images"]:
            self.assertRegex(image, r"^[a-z][a-z./]*@sha256:[0-9a-f]{64}$")

    def test_the_supply_lock_pins_the_four_phase_3b_tools_and_what_they_run(self):
        lock = upstreams.load_lock(group="supply")["upstreams"]
        self.assertEqual({k: (v["kind"], v["license"]) for k, v in lock.items()},
                         {"ENF-15": ("binary", "MIT"), "ENF-16": ("binary", "MIT"), "ENF-20": ("binary", "Apache-2.0"), "ENF-21": ("npm", "MIT")})
        for upstream, entry in lock.items():
            with self.subTest(upstream=upstream):
                self.assertRegex(entry["source_commit"], r"^[0-9a-f]{40}$")
                self.assertRegex(entry["version"], r"^\d+\.\d+\.\d+$")
                self.assertTrue(entry["files"])
                if entry["kind"] == "binary":
                    self.assertIn(entry["version"], entry["archive"]["url"])
                    self.assertRegex(entry["archive"]["sha256"], r"^[0-9a-f]{64}$")
        for image in lock["ENF-16"]["images"] + lock["ENF-20"]["images"]:
            self.assertRegex(image, r"^[a-z][a-z./]*@sha256:[0-9a-f]{64}$")

    def test_the_enforcement_lock_pins_the_four_phase_3a_tools(self):
        lock = upstreams.load_lock(group="enforcement")
        self.assertEqual({k: (v["kind"], v["license"]) for k, v in lock["upstreams"].items()},
                         {"ENF-14": ("pip", "MIT"), "ENF-17": ("binary", "Apache-2.0"), "ENF-18": ("pip", "LGPL-2.1"), "ENF-19": ("binary", "MIT")})
        for upstream, entry in lock["upstreams"].items():
            with self.subTest(upstream=upstream):
                self.assertRegex(entry["version"], r"^\d+\.\d+\.\d+$")
                self.assertTrue(entry["files"])
                if entry["kind"] == "binary":
                    self.assertIn(entry["version"], entry["archive"]["url"])
                    self.assertRegex(entry["archive"]["sha256"], r"^[0-9a-f]{64}$")

    def test_the_lock_pins_exact_commits_and_versions(self):
        lock = upstreams.load_lock()
        # Phase 1A pinned GOV-01, GOV-03 and GOV-05; Phase 1B, authorized 2026-12-27, adds the other three.
        self.assertEqual(sorted(lock["upstreams"]), ["GOV-01", "GOV-02", "GOV-03", "GOV-04", "GOV-05", "GOV-06"])
        for upstream, entry in lock["upstreams"].items():
            with self.subTest(upstream=upstream):
                commit = entry.get("commit") or entry.get("source_commit")
                self.assertRegex(commit, r"^[0-9a-f]{40}$")
                self.assertTrue(entry["files"])
                self.assertEqual(entry["license"], "MIT")
        self.assertEqual(lock["copied_into_repository"], {})

    def test_the_cache_may_not_be_inside_the_repository(self):
        with redirect_stderr(io.StringIO()):
            self.assertEqual(upstreams.main(["verify", "--cache", str(ROOT / "cache")]), 2)


if __name__ == "__main__":
    unittest.main()
