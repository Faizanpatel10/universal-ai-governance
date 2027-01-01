#!/usr/bin/env python3
"""Fetch the pinned upstreams into a cache outside the repository, and verify them.

    upstreams.py fetch    --cache DIR [ID ...]   network: clone at the pinned commit, install the pinned runtime
    upstreams.py verify   --cache DIR [ID ...]   is each pinned upstream present and unaltered?
    upstreams.py vendored --cache DIR            is any repository file a verbatim upstream file?

The pins are in the upstreams.lock.json of each group: 01-ai-governance/integrations/ (Phase 1),
02-testing-and-validation/integrations/ (Phase 2A in upstreams.lock.json, Phase 2B in
upstreams-2b.lock.json) and 03-independent-enforcement/integrations/ (Phase 3A in upstreams.lock.json,
Phase 3B in upstreams-3b.lock.json). Git upstreams are cloned
and checked out at their pinned commit; the pinned files are compared by Git blob id. npm
packages (Context7, GSD Core, OpenSpec) are installed from a committed package-lock.json with
install scripts disabled, an empty npm user configuration and a cache inside DIR; an entry with
omit_optional leaves out optional packages such as platform binaries. pip packages (Spec Kit)
are installed into a virtual environment inside DIR from a committed requirements.lock, wheels
only, every file checked against its SHA-256, with pip's own configuration ignored. The dotnet entry
(Stryker.NET) is the official SDK archive and the tool's NuGet package, both checked against a SHA-512
before they are unpacked, and the packages of a committed packages.lock.json. A browser (Playwright) is
the official archive, checked against a SHA-512. The nuget entry (Testcontainers) is restored from a
committed packages.lock.json with the SDK of the dotnet entry, and its service images are pulled by
digest, which moves no tag. A binary entry (Conftest, Gitleaks, the Actions runner, act, Trivy) is the
official release archive, checked against the SHA-256 its project publishes before it is unpacked. The
images of act are pulled by digest, and Trivy's database comes from trivy_database.py. Nothing is written inside this
repository, to global configuration, to the global npm prefix or to the user's Python site.

Exit codes: 0 all verified (vendored: nothing copied without a notice), 1 a problem,
2 unusable lock, arguments or tools.

Limits: verification shows that the files on disk are the pinned ones. It does not show that
the upstream is free of defects, or that a hosted service behaves the same tomorrow.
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
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
import zipfile
from pathlib import Path

import secure_start
import trivy_database

ROOT = Path(__file__).resolve().parent.parent
LOCK = "01-ai-governance/integrations/upstreams.lock.json"
LOCKS = {"governance": LOCK, "testing": "02-testing-and-validation/integrations/upstreams.lock.json",
         "live": "02-testing-and-validation/integrations/upstreams-2b.lock.json",
         "enforcement": "03-independent-enforcement/integrations/upstreams.lock.json",
         "supply": "03-independent-enforcement/integrations/upstreams-3b.lock.json"}
SMALL = 64  # files shorter than this are too generic to count as copied material


class Unusable(Exception):
    """The lock, the cache path or a required tool cannot be used."""


def load_lock(root=ROOT, group="governance"):
    try:
        lock = json.loads((Path(root) / LOCKS[group]).read_text(encoding="utf-8"))
        assert isinstance(lock["upstreams"], dict)
        return lock
    except (OSError, ValueError, KeyError, AssertionError) as exc:
        raise Unusable(f"{LOCKS[group]}: {type(exc).__name__}") from exc


def load_all(root=ROOT):
    """Every group's upstreams and declared copies as one lock. Ids are unique across the inventory."""
    locks = [load_lock(root, group) for group in LOCKS]
    return {key: {k: v for lock in locks for k, v in lock.get(key, {}).items()}
            for key in ("upstreams", "copied_into_repository")}


def git_blob(data):
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def run(*command, cwd=None):
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0", PIP_CONFIG_FILE=os.devnull, PIP_DISABLE_PIP_VERSION_CHECK="1",
               PIP_NO_INPUT="1", PYTHONNOUSERSITE="1")
    return subprocess.run(command, cwd=cwd, capture_output=True, text=True, timeout=900, env=env)


def fetch(cache, ids, lock, root=ROOT):
    """Return {id: problems}. Fetching an upstream that is already present re-checks out the pin."""
    cache = Path(cache).resolve()
    results = {}
    for upstream in ids:
        entry, dest = lock["upstreams"][upstream], cache / upstream
        if entry["kind"] == "dotnet":
            results[upstream] = fetch_dotnet(entry, dest, root)
            continue
        if entry["kind"] == "nuget":
            results[upstream] = fetch_nuget(entry, dest, root)
            continue
        if entry["kind"] == "binary":
            results[upstream] = fetch_binary(entry, dest)
            continue
        if entry["kind"] == "git":
            steps = [] if (dest / ".git").is_dir() else [
                ("git", "clone", "--quiet", "--filter=blob:none", "--no-checkout", entry["url"], str(dest))]
            steps += [("git", "-C", str(dest), "fetch", "--quiet", "--tags", "origin"),
                      ("git", "-C", str(dest), "checkout", "--quiet", "--force", "--detach", entry["commit"])]
        elif entry["kind"] == "pip":
            dest.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(Path(root) / entry["runtime"] / PIP_LOCK, dest / PIP_LOCK)
            steps = [] if (dest / "venv").is_dir() else [(secure_start.trusted(), "-I", "-m", "venv", str(dest / "venv"))]
            steps += [(str(dest / "venv/bin/python"), "-I", "-m", "pip", "install", "--quiet", "--require-hashes",
                       "--only-binary", ":all:", "--no-deps", "--no-cache-dir", "-r", str(dest / PIP_LOCK))]
        else:
            if shutil.which("npm") is None:
                raise Unusable("npm is not installed")
            dest.mkdir(parents=True, exist_ok=True)
            for name in ("package.json", "package-lock.json"):
                shutil.copyfile(Path(root) / entry["runtime"] / name, dest / name)
            (cache / "npmrc-empty").write_text("")
            steps = [("npm", "ci", "--ignore-scripts", "--no-audit", "--no-fund", "--cache", str(cache / "npm-cache"),
                      "--userconfig", str(cache / "npmrc-empty"), *(["--omit=optional"] if entry.get("omit_optional") else []))]
        problems = []
        for step in steps:
            done = run(*step, cwd=dest if entry["kind"] == "npm" else None)
            if done.returncode != 0:
                problems.append(f"{Path(step[0]).name} {step[3] if step[0] == 'git' else step[1:3]} exited {done.returncode}")
                break
        if entry.get("browser") and not problems:
            problems += fetch_browser(entry["browser"], dest)
        results[upstream] = problems
    return results


def download(url, pinned, target, algorithm="sha512"):
    """Save a file only if it is the pinned one. Returns a problem or None."""
    digest, partial = hashlib.new(algorithm), target.with_suffix(".partial")
    try:
        with urllib.request.urlopen(url, timeout=60) as response, partial.open("wb") as handle:
            while chunk := response.read(1 << 20):
                digest.update(chunk)
                handle.write(chunk)
    except OSError as exc:
        return f"{url} could not be downloaded ({type(exc).__name__})"
    if digest.hexdigest() != pinned:
        partial.unlink()
        return f"{url} is not the pinned file ({algorithm.upper().replace('SHA', 'SHA-')} differs)"
    partial.replace(target)
    return None


def dotnet_env(dest, home):
    """The cached SDK only, with telemetry off and packages kept in the cache."""
    return {"PATH": f"{dest / 'sdk'}:/usr/bin:/bin", "DOTNET_ROOT": str(dest / "sdk"), "HOME": str(home),
            "DOTNET_CLI_HOME": str(home), "NUGET_PACKAGES": str(dest / "packages"), "DOTNET_NOLOGO": "1",
            "DOTNET_CLI_TELEMETRY_OPTOUT": "1", "DOTNET_GENERATE_ASPNET_CERTIFICATE": "false",
            "MSBUILDDISABLENODEREUSE": "1"}


def fetch_dotnet(entry, dest, root):
    dest.mkdir(parents=True, exist_ok=True)
    for part in ("sdk", "tool"):
        if not (dest / part).is_dir():
            archive = dest / f"{part}.archive"
            problem = download(entry[part]["url"], entry[part]["sha512"], archive)
            if problem:
                return [problem]
            unpacked = dest / f"{part}.unpacking"
            shutil.rmtree(unpacked, ignore_errors=True)
            if part == "sdk":
                with tarfile.open(archive) as bundle:
                    bundle.extractall(unpacked, filter="tar")
            else:
                with zipfile.ZipFile(archive) as bundle:
                    bundle.extractall(unpacked)
            unpacked.rename(dest / part)
            archive.unlink()
    return restore(entry, dest, root, dest / "sdk")


def restore(entry, dest, root, sdk):
    """The packages of the committed packages.lock.json, into the cache, with the pinned SDK."""
    with tempfile.TemporaryDirectory(prefix="uag-restore-") as tmp:
        shutil.copytree(Path(root) / entry["restore"], Path(tmp) / "restore",
                        ignore=shutil.ignore_patterns("bin", "obj", "records"))
        done = subprocess.run([str(sdk / "dotnet"), "restore", "--locked-mode", entry["restore_project"]],
                              cwd=Path(tmp) / "restore", env={**dotnet_env(dest, tmp), "DOTNET_ROOT": str(sdk)}, capture_output=True, text=True, timeout=600)
    return [] if done.returncode == 0 else [f"dotnet restore --locked-mode exited {done.returncode}"]


def fetch_nuget(entry, dest, root):
    sdk = dest.parent / entry["sdk"] / "sdk"
    if not (sdk / "dotnet").is_file():
        return [f"needs the .NET SDK of {entry['sdk']}; fetch that first"]
    dest.mkdir(parents=True, exist_ok=True)
    return restore(entry, dest, root, sdk) + pull_images(entry)


def pull_images(entry):
    """Pull by digest what is not there yet."""
    return [f"docker pull {image} failed" for image in entry.get("images", ())
            if not has_image(image) and run("docker", "pull", "--quiet", image).returncode != 0]


def has_image(image):
    try:
        return run("docker", "image", "inspect", image).returncode == 0
    except OSError:
        return False


def fetch_browser(browser, dest):
    """Unpack the pinned archive where Playwright looks for this build."""
    target = dest / browser["directory"]
    if target.is_dir():
        return []
    dest.mkdir(parents=True, exist_ok=True)
    archive, unpacked = dest / "browser.archive", dest / "browser.unpacking"
    problem = download(browser["url"], browser["sha512"], archive)
    if problem:
        return [problem]
    shutil.rmtree(unpacked, ignore_errors=True)
    with zipfile.ZipFile(archive) as bundle:
        for item in bundle.infolist():
            path = Path(bundle.extract(item, unpacked))
            if item.external_attr >> 16 and path.is_file():
                path.chmod(item.external_attr >> 16 & 0o777)  # zipfile drops the executable bit
    (unpacked / "INSTALLATION_COMPLETE").touch()
    target.parent.mkdir(parents=True, exist_ok=True)
    unpacked.rename(target)
    archive.unlink()
    return []


def fetch_binary(entry, dest):
    """Unpack the pinned release archive. It is replaced as a whole, so nothing of an earlier version stays."""
    dest.mkdir(parents=True, exist_ok=True)
    archive, unpacked = dest / "release.archive", dest / "release.unpacking"
    problem = download(entry["archive"]["url"], entry["archive"]["sha256"], archive, "sha256")
    if problem:
        return [problem]
    shutil.rmtree(unpacked, ignore_errors=True)
    with tarfile.open(archive) as bundle:
        bundle.extractall(unpacked, filter="data")
    shutil.rmtree(dest / "bin", ignore_errors=True)
    unpacked.rename(dest / "bin")
    archive.unlink()
    if entry.get("database"):
        try:
            trivy_database.fetch(dest, entry["database"])
        except trivy_database.Failed as exc:
            return [f"the vulnerability database: {exc}"]
    return pull_images(entry)


def verify_binary(entry, dest):
    """The program and its images. Trivy's database ages, so supply_chain.py judges that before each scan."""
    if not (dest / "bin").is_dir():
        return ["MISSING: not fetched (run upstreams.py fetch)"]
    return altered_files(dest / "bin", entry["files"]) + [f"MISSING_IMAGE: {i}" for i in entry.get("images", ()) if not has_image(i)]


def verify_browser(browser, dest):
    if not (dest / browser["directory"]).is_dir():
        return [f"MISSING: the browser {browser['name']} {browser['version']} (run upstreams.py fetch)"]
    return altered_files(dest / browser["directory"], browser["files"])


def altered_files(base, files):
    problems = []
    for name, digest in files.items():
        path = base / name
        if not path.is_file():
            problems.append(f"MISSING_FILE: {name}")
        elif hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            problems.append(f"ALTERED: {name}")
    return problems


def verify_nuget(entry, dest, root):
    if not (dest / "packages").is_dir():
        return ["MISSING: not fetched (run upstreams.py fetch)"]
    if not (dest.parent / entry["sdk"] / "sdk/dotnet").is_file():
        return [f"MISSING: the .NET SDK of {entry['sdk']} (run upstreams.py fetch)"]
    problems = altered_files(dest, entry["files"]) + verify_packages(entry, dest, root)
    if problems:
        return problems
    if locked_nuget(root, entry).get((entry["package"].lower(), entry["version"])) != entry["content_hash"]:
        problems.append("WRONG_PIN: the committed packages.lock.json does not name the pinned version and hash")
    return problems + [f"MISSING_IMAGE: {image}" for image in entry["images"] if not has_image(image)]


def locked_nuget(root, entry):
    """{(package id, version): content hash} from the committed packages.lock.json."""
    lock = json.loads((Path(root) / entry["restore"] / entry["restore_project"] / "packages.lock.json").read_text())
    return {(name.lower(), meta["resolved"]): meta["contentHash"] for framework in lock["dependencies"].values()
            for name, meta in framework.items() if meta["type"] != "Project"}


def verify_dotnet(entry, dest, root):
    if not all((dest / part).is_dir() for part in ("sdk", "tool", "packages")):
        return ["MISSING: not fetched (run upstreams.py fetch)"]
    return altered_files(dest, entry["files"]) + verify_packages(entry, dest, root)


def verify_packages(entry, dest, root):
    """Each locked NuGet package must be in the cache with the locked content hash."""
    problems = []
    try:
        locked = locked_nuget(root, entry)
    except (OSError, ValueError, KeyError) as exc:
        return [f"UNUSABLE: committed packages.lock.json ({type(exc).__name__})"]
    for (name, version), digest in locked.items():
        try:
            installed = json.loads((dest / "packages" / name / version / ".nupkg.metadata").read_text())["contentHash"]
        except (OSError, ValueError, KeyError):
            installed = None
        if installed != digest:
            problems.append(f"WRONG_VERSION: NuGet package {name} {version} is {'another file' if installed else 'absent'}")
    return problems


def verify_git(entry, dest):
    if not (dest / ".git").is_dir():
        return ["MISSING: not fetched (run upstreams.py fetch)"]
    problems = []
    head = run("git", "-C", str(dest), "rev-parse", "HEAD").stdout.strip()
    if head != entry["commit"]:
        problems.append(f"WRONG_COMMIT: checkout is at {head[:12] or 'nothing'}, the pin is {entry['commit'][:12]}")
    origin = run("git", "-C", str(dest), "remote", "get-url", "origin").stdout.strip()
    if origin.removesuffix(".git") != entry["url"]:
        problems.append(f"WRONG_SOURCE: cloned from {origin or 'nowhere'}")
    if run("git", "-C", str(dest), "status", "--porcelain", "--untracked-files=all").stdout.strip():
        problems.append("ALTERED: the checkout has modified or extra files")
    for name, blob in entry["files"].items():
        path = dest / name
        if not path.is_file():
            problems.append(f"MISSING_FILE: {name}")
        elif git_blob(path.read_bytes()) != blob:
            problems.append(f"ALTERED: {name}")
    return problems


def verify_npm(entry, dest, root):
    if not (dest / "node_modules").is_dir():
        return ["MISSING: not fetched (run upstreams.py fetch)"]
    problems = []
    for name in ("package.json", "package-lock.json"):
        pinned = Path(root) / entry["runtime"] / name
        if not (dest / name).is_file() or (dest / name).read_bytes() != pinned.read_bytes():
            problems.append(f"ALTERED: {name} differs from {entry['runtime']}/{name}")
    try:
        packages = json.loads((Path(root) / entry["runtime"] / "package-lock.json").read_text())["packages"]
    except (OSError, ValueError, KeyError) as exc:
        return problems + [f"UNUSABLE: committed package-lock.json ({type(exc).__name__})"]
    main = packages.get(f"node_modules/{entry['package']}", {})
    if (main.get("version"), main.get("integrity")) != (entry["version"], entry["integrity"]):
        problems.append("WRONG_PIN: the committed lock does not name the pinned version and integrity")
    for location, meta in packages.items():
        if not location:
            continue
        try:
            installed = json.loads((dest / location / "package.json").read_text()).get("version")
        except (OSError, ValueError):
            installed = None
        if installed is None and meta.get("optional") and entry.get("omit_optional"):
            continue  # left out on purpose: optional packages are not installed for this entry
        if installed != meta.get("version"):
            problems.append(f"WRONG_VERSION: {location} is {installed}, the lock says {meta.get('version')}")
    package = dest / "node_modules" / entry["package"]
    for name, digest in entry["files"].items():
        path = package / name
        if not path.is_file():
            problems.append(f"MISSING_FILE: {entry['package']}/{name}")
        elif hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            problems.append(f"ALTERED: {entry['package']}/{name}")
    return problems + (verify_browser(entry["browser"], dest) if entry.get("browser") else [])


PIP_LOCK = "requirements.lock"
PIP_LINE = re.compile(r"^([A-Za-z0-9][A-Za-z0-9._-]*)==([^\s]+) --hash=sha256:([0-9a-f]{64})$")


def site_packages(dest):
    found = sorted((dest / "venv" / "lib").glob("python3*/site-packages"))
    return found[0] if len(found) == 1 else None


def pinned_wheels(root, entry):
    """{normalized name: version} from the committed requirements.lock, or raise Unusable."""
    wheels = {}
    for line in (Path(root) / entry["runtime"] / PIP_LOCK).read_text(encoding="utf-8").splitlines():
        if line and not line.startswith("#"):
            match = PIP_LINE.match(line)
            if not match:
                raise Unusable(f"{entry['runtime']}/{PIP_LOCK}: a line is not 'name==version --hash=sha256:...'")
            wheels[re.sub(r"[-_.]+", "-", match[1]).lower()] = match[2]
    return wheels


def verify_pip(entry, dest, root):
    site = site_packages(dest)
    if site is None:
        return ["MISSING: not fetched (run upstreams.py fetch)"]
    problems = []
    pinned = Path(root) / entry["runtime"] / PIP_LOCK
    if not (dest / PIP_LOCK).is_file() or (dest / PIP_LOCK).read_bytes() != pinned.read_bytes():
        problems.append(f"ALTERED: {PIP_LOCK} differs from {entry['runtime']}/{PIP_LOCK}")
    try:
        wheels = pinned_wheels(root, entry)
    except (OSError, Unusable) as exc:
        return problems + [f"UNUSABLE: committed {PIP_LOCK} ({exc})"]
    if wheels.get(entry["package"]) != entry["version"]:
        problems.append("WRONG_PIN: the committed lock does not name the pinned version")
    installed = {}
    for info in site.glob("*.dist-info"):
        name, version = info.name.removesuffix(".dist-info").rsplit("-", 1)
        installed[re.sub(r"[-_.]+", "-", name).lower()] = version
    installed.pop("pip", None)  # the virtual environment's own installer
    for name in sorted(set(wheels) | set(installed)):
        if wheels.get(name) != installed.get(name):
            problems.append(f"WRONG_VERSION: {name} is {installed.get(name)}, the lock says {wheels.get(name)}")
    for name, blob in entry["files"].items():
        path = site / name
        if not path.is_file():
            problems.append(f"MISSING_FILE: {name}")
        elif blob != git_blob(path.read_bytes()):
            problems.append(f"ALTERED: {name}")
    return problems


def verify(cache, ids, lock, root=ROOT):
    """Return {id: problems}. An empty list means present at the pin and unaltered."""
    cache = Path(cache).resolve()
    checks = {"git": verify_git, "npm": lambda e, d: verify_npm(e, d, root), "pip": lambda e, d: verify_pip(e, d, root),
              "dotnet": lambda e, d: verify_dotnet(e, d, root), "nuget": lambda e, d: verify_nuget(e, d, root),
              "binary": verify_binary}
    return {upstream: checks[lock["upstreams"][upstream]["kind"]](lock["upstreams"][upstream], cache / upstream)
            for upstream in ids}


def upstream_blobs(cache, lock):
    """{blob id: 'ID path'} for every file of every pinned upstream that is long enough to matter."""
    blobs = {}
    for upstream, entry in lock["upstreams"].items():
        dest = Path(cache).resolve() / upstream
        if entry["kind"] == "git":
            listing = run("git", "-C", str(dest), "ls-tree", "-r", "-l", entry["commit"])
            if listing.returncode != 0:
                raise Unusable(f"{upstream}: not fetched")
            for line in listing.stdout.splitlines():
                meta, name = line.split("\t", 1)
                _mode, kind, blob, size = meta.split()
                if kind == "blob" and size != "-" and int(size) >= SMALL:
                    blobs[blob] = f"{upstream} {name}"
        else:
            modules = {"pip": site_packages(dest), "npm": dest / "node_modules", "dotnet": dest / "tool", "nuget": dest / "packages",
                       "binary": dest / "bin"}[entry["kind"]]
            if modules is None or not modules.is_dir():
                raise Unusable(f"{upstream}: not fetched")
            for path in modules.rglob("*"):
                if path.is_file() and not path.is_symlink() and path.stat().st_size >= SMALL and "__pycache__" not in path.parts:
                    blobs[git_blob(path.read_bytes())] = f"{upstream} {path.relative_to(dest).as_posix()}"
    return blobs


def vendored(cache, lock, root=ROOT):
    """Problems: repository files identical to an upstream file and not declared with a notice."""
    listed = run("git", "-C", str(root), "ls-files", "-z", "--cached", "--others", "--exclude-standard")
    if listed.returncode != 0:
        raise Unusable("not a Git repository")
    blobs = upstream_blobs(cache, lock)
    declared = lock.get("copied_into_repository", {})
    problems = []
    for name in sorted(filter(None, listed.stdout.split("\0"))):
        path = Path(root) / name
        if path.is_file() and not path.is_symlink() and path.stat().st_size >= SMALL:
            source = blobs.get(git_blob(path.read_bytes()))
            if source and name not in declared:
                problems.append(f"COPIED: {name} is {source}, with no entry under copied_into_repository")
    return problems


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("action", choices=("fetch", "verify", "vendored"))
    parser.add_argument("ids", nargs="*")
    parser.add_argument("--cache", required=True, type=Path, help="directory outside the repository")
    args = parser.parse_args(argv)
    try:
        lock = load_all()
        ids = args.ids or sorted(lock["upstreams"])
        unknown = sorted(set(ids) - set(lock["upstreams"]))
        if unknown:
            raise Unusable(f"not in the lock: {', '.join(unknown)}")
        if args.cache.resolve().is_relative_to(ROOT):
            raise Unusable("the cache must be outside the repository")
        if args.action == "vendored":
            problems = vendored(args.cache, lock)
            for line in problems:
                print(line)
            print("COPIED MATERIAL FOUND" if problems else "NO UPSTREAM FILE IS COPIED INTO THIS REPOSITORY")
            return 1 if problems else 0
        if args.action == "fetch":
            fetched = fetch(args.cache, ids, lock)
            for upstream, problems in fetched.items():
                for line in problems:
                    print(f"FETCH FAILED {upstream}: {line}")
        results = verify(args.cache, ids, lock)
    except Unusable as exc:
        print(f"UNUSABLE: {exc}", file=sys.stderr)
        return 2
    for upstream, problems in results.items():
        entry = lock["upstreams"][upstream]
        pin = entry.get("commit", entry.get("source_commit", ""))[:12]
        if problems:
            for line in problems:
                print(f"FAILED   {upstream} {entry['name']}: {line}")
        else:
            print(f"VERIFIED {upstream} {entry['name']} {entry.get('ref', entry.get('version'))} at {pin} "
                  f"({len(entry['files'])} pinned files)")
    return 1 if any(results.values()) else 0


if __name__ == "__main__":
    sys.exit(main())
