#!/usr/bin/env python3
"""The registry of integrations that are added to the 21 built-in ones.

    integration_registry.py check    [--root DIR]           is governance/integration-extensions.json valid?
    integration_registry.py list     [--root DIR] [--json]  every integration, built in or added, with its pin
    integration_registry.py fetch    --cache DIR ID ...     network: get the named ones at their pins
    integration_registry.py verify   --cache DIR [ID ...]   are they in the cache and unaltered?
    integration_registry.py record   --cache DIR ID         verify one, then write the evidence for its status
    integration_registry.py vendored --cache DIR            is any repository file a verbatim copy of one of their files?

An integration is added by adding data: an entry in the registry, a folder CATEGORY/integrations/ID with its
README.md and, for npm and pip, its locked runtime, and its evidence. No program changes. An added integration has
an id of its own kind, EXT-NAME, and cannot take the id, the name, the repository, the package or a release archive
of a built-in one. Their inventory (validate_inventory.py), lock files and pins stay as they are, and nothing here can change them.

Registering runs nothing. No field can name a command, a module or a hook, and a field that is not known is refused.
"check" and "list" start no process and use no network. "fetch" gets only what the caller names, in the way
upstreams.py gets the built-in ones: a Git commit, npm packages without install scripts, hash-locked wheels, or a
release archive with a known SHA-256. No profile selects an added integration, and no check runs one. For that it
needs an adapter, a reviewed change of the programs in this folder.

"record" writes one evidence file for each step up to the status of the entry, CONFIGURED at most. It names the
definition it was made for, so another pin, license or locked runtime ends the evidence (E_STALE). INTEGRATED and
VERIFIED need evidence of a real run, which this program cannot give.

Exit codes: 0 valid or verified, 1 a problem, 2 the registry, the lock files, the cache or a tool cannot be used.

Limits: this checks structure, pins and consistency. It cannot tell whether a finding in an assessment is right,
whether an upstream is harmless, whether it is a copy of a built-in one under another name and address, or a genuine
evidence file from one written by hand.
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
import re
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import safe_documents
import safe_files
import upstreams
import validate_inventory as core

ROOT = Path(__file__).resolve().parent.parent
REGISTRY, SCHEMA = "governance/integration-extensions.json", "uag-integration-extensions/1"
EVIDENCE = "verification/evidence/integrations"
MAX_LOCK = 16 * safe_documents.MAX_BYTES

ID = re.compile(r"(?=.{5,44}\Z)EXT-[a-z0-9]+(-[a-z0-9]+)*")  # also the name of a folder in the cache
SEGMENT = r"/(?!\.{1,2}(?:/|\Z))[A-Za-z0-9._~%s-]+"  # "." and ".." would lead to another repository than the one compared
URL = re.compile(r"https://[a-z0-9][a-z0-9-]*(\.[a-z0-9][a-z0-9-]*)+(" + SEGMENT % "" + r")+(?<!\.git)")
ARCHIVE = re.compile(r"https://[a-z0-9][a-z0-9-]*(\.[a-z0-9][a-z0-9-]*)+(" + SEGMENT % "%+" + r")+\.(tar\.gz|tgz|tar\.xz)")
SPDX = re.compile(r"[A-Za-z0-9(][A-Za-z0-9.+() -]*")

# The fields of an entry and of each kind of pin, with their types. Any other field is refused.
ENTRY = {**{field: str for field in core.TEXT_FIELDS}, "license_spdx": (None, str), "license_holder": str, "license_note": str,
         "pin": (None, dict), "not_yet_assessed": [str], "assessment": {field: str for field in core.ASSESSMENT_FIELDS},
         "evidence": [str], "risk_notes": [str], "status_reason": str, "status_note": str}
REQUIRED = (*core.TEXT_FIELDS, "license_spdx", "pin", "not_yet_assessed", "evidence")
FILES = {"*": str}
PINS = {"git": {"kind": str, "ref": str, "commit": str, "files": FILES},
        "npm": {"kind": str, "package": str, "version": str, "integrity": str, "source_commit": str, "omit_optional": bool, "files": FILES},
        "pip": {"kind": str, "package": str, "version": str, "source_commit": str, "files": FILES},
        "binary": {"kind": str, "version": str, "archive": {"url": str, "sha256": str}, "source_commit": str, "files": FILES}}
OPTIONAL = {"source_commit", "omit_optional"}
VALUES = {"ref": r"[A-Za-z0-9][A-Za-z0-9._/+-]*", "commit": r"[0-9a-f]{40}", "source_commit": r"[0-9a-f]{40}", "version": r"[0-9][A-Za-z0-9.+!-]*",
          "integrity": r"sha512-[A-Za-z0-9+/]{86}=="}
PACKAGE = {"npm": r"(@[a-z0-9][a-z0-9._-]*/)?[a-z0-9][a-z0-9._-]*", "pip": r"[a-z0-9]+(-[a-z0-9]+)*"}
HASH = {"git": 40, "pip": 40, "npm": 64, "binary": 64}  # of a pinned file, as upstreams.py compares it: a Git blob id or a SHA-256
RUNTIME = {"npm": ("package.json", "package-lock.json"), "pip": (upstreams.PIP_LOCK,)}
NPM_REGISTRY = "https://registry.npmjs.org/"


def load(root=ROOT):
    try:
        return safe_documents.parse(safe_documents.read_bounded(Path(root) / REGISTRY))
    except ValueError as exc:
        raise core.RegistryUnreadable(f"{REGISTRY}: {exc}") from None


def folder(entry):
    return f"{entry['category']}/integrations/{entry['id']}"


def locked(entry):
    """The pin as an entry of a lock file, which is what upstreams.py works with. The paths come from the id, never from the entry."""
    runtime = {"runtime": f"{folder(entry)}/runtime"} if entry["pin"]["kind"] in RUNTIME else {}
    return {**entry["pin"], "name": entry["name"], "url": entry["url"], "license": entry["license_spdx"], **runtime}


def inside(name):
    """Whether this is the plain relative path of a file, which leads nowhere else."""
    return name.isprintable() and "\\" not in name and not {"", ".", ".."} & set(name.split("/"))


def read_runtime(entry, root):
    """{name: content} of the committed files that lock an npm or pip runtime. Raises Refused for a missing file or a link."""
    return {name: safe_documents.read_bounded(Path(root) / folder(entry) / "runtime" / name, MAX_LOCK) for name in RUNTIME.get(entry["pin"]["kind"], ())}


def definition(entry, root=ROOT):
    """One digest for what the integration is and where it comes from. Evidence names it, so that it counts for nothing else."""
    runtime = {name: hashlib.sha256(data).hexdigest() for name, data in read_runtime(entry, root).items()} if entry["pin"] else {}
    what = {field: entry[field] for field in ("id", "url", "category", "license_spdx", "pin")}
    return hashlib.sha256(json.dumps([what, runtime], sort_keys=True).encode()).hexdigest()


# Checking. Everything here only reads.

def pin_problems(pin):
    """Why this does not name exactly one version, or cannot be verified afterwards."""
    shape = PINS.get(pin.get("kind")) if isinstance(pin.get("kind"), str) else None
    if shape is None:
        return [f"'kind' must be one of {', '.join(PINS)}"]
    found = [f"unknown field {name!r}" for name in safe_documents.unknown_fields(pin, shape)]
    if (place := safe_documents.fits(pin, shape)) is not None:
        return [*found, f"a value of the wrong type at pin{place}"]
    if missing := [name for name in shape if name not in pin and name not in OPTIONAL]:
        return [*found, f"missing {', '.join(missing)}"]
    values = {**VALUES, "package": PACKAGE.get(pin["kind"])}
    found += [f"{name} {pin[name]!r} is not exact" for name in shape if name in values and name in pin and not re.fullmatch(values[name], pin[name])]
    if "archive" in shape:
        if set(pin["archive"]) != {"url", "sha256"}:
            found.append("'archive' needs 'url' and 'sha256'")
        elif not ARCHIVE.fullmatch(pin["archive"]["url"]) or not re.fullmatch(r"[0-9a-f]{64}", pin["archive"]["sha256"]):
            found.append("'archive' must be an https address of a .tar.gz, .tgz or .tar.xz file, with its SHA-256")
    if not pin["files"]:
        found.append("'files' is empty, so an altered copy would not be noticed")
    return found + [f"'files': {name!r} needs a path inside the upstream and {HASH[pin['kind']]} hexadecimal digits" for name, digest in pin["files"].items()
                    if not inside(name) or not re.fullmatch(rf"[0-9a-f]{{{HASH[pin['kind']]}}}", digest)]


def runtime_problems(entry, root):
    """Why the committed lock files would not install exactly the pinned package, with every dependency fixed by its hash."""
    pin = entry["pin"]
    try:
        files = read_runtime(entry, root)
        if pin["kind"] == "pip":
            wheels = upstreams.pinned_wheels(root, locked(entry))
            return [] if wheels.get(pin["package"]) == pin["version"] else [f"{upstreams.PIP_LOCK} does not name {pin['package']} {pin['version']}"]
        documents = {name: json.loads(data) for name, data in files.items()}
        packages = documents["package-lock.json"]["packages"]
        main = packages.get(f"node_modules/{pin['package']}", {})
        found = [] if (main.get("version"), main.get("integrity")) == (pin["version"], pin["integrity"]) else ["package-lock.json does not name the pinned version and integrity"]
        if not str(main.get("resolved")).startswith(f"{NPM_REGISTRY}{pin['package']}/-/"):  # npm can install another package under this name
            found.append("package-lock.json takes the pinned package from another place")
        return found + [f"package-lock.json: {name!r} is not fixed by a SHA-512 from the npm registry" for name, meta in packages.items() if name and not (
            name.startswith("node_modules/") and inside(name) and not meta.get("link")
            and re.fullmatch(VALUES["integrity"], str(meta.get("integrity"))) and str(meta.get("resolved")).startswith(NPM_REGISTRY))]
    except upstreams.Unusable as exc:
        return [str(exc)]
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError) as exc:
        return [f"{folder(entry)}/runtime needs {' and '.join(RUNTIME[pin['kind']])} ({type(exc).__name__})"]


def built_in(root):
    """What belongs to the 21: {url}, {name} and {(kind, package)}. The addresses come from the approved inventory."""
    entries = upstreams.load_all(root)["upstreams"].values()
    return ({core.normalize_url(url) for url in core.REQUIRED}, {str(e.get("name")).casefold() for e in entries},
            {(e.get("kind"), str(e["package"]).lower()) for e in entries if "package" in e})


def entry_problems(entry, label, root, taken):
    """[(code, message)] for one entry of the right shape: everything that must hold before it may be fetched."""
    found = []

    def add(code, message):
        found.append((code, message))

    urls, names, packages = taken
    if not ID.fullmatch(entry["id"]):
        add("E_ID", f"{label}: the id must be EXT- and a name of lower-case letters, digits and single hyphens, 44 characters at most")
    if not URL.fullmatch(entry["url"]):
        add("E_URL", f"{label}: the address must be plain https, without a user, port, query or final '.git'")
    if core.normalize_url(entry["url"]) in urls or entry["name"].strip().casefold() in names:
        add("E_BUILT_IN", f"{label}: this is one of the 21 built-in integrations, which an addition cannot replace or pin again")
    if entry["category"] not in core.EXPECTED_COUNTS:
        add("E_CATEGORY", f"{label}: the category must be one of {', '.join(core.EXPECTED_COUNTS)}")
    for field, allowed in (("integration_status", core.INTEGRATION_STATUSES), ("verification_status", core.VERIFICATION_STATUSES), ("license_status", core.LICENSE_STATUSES)):
        if entry[field] not in allowed:
            add("E_STATUS", f"{label}: invalid {field} {entry[field]!r}")
    if (entry["license_status"] == "UNKNOWN") != (entry["license_spdx"] is None) or entry["license_spdx"] is not None and not SPDX.fullmatch(entry["license_spdx"]):
        add("E_LICENSE", f"{label}: license_spdx must be an SPDX expression, or null while the license is UNKNOWN")
    core._check_assessments(entry, label, add)  # the same rules as for the 21, and so are those for the claims below
    pin = entry["pin"]
    if pin is None:
        if entry["integration_status"] in core.STAGES[core.STAGES.index("CONFIGURED"):]:
            add("E_PIN", f"{label}: {entry['integration_status']} needs a pin")
        return found
    if entry["not_yet_assessed"]:
        add("E_PIN", f"{label}: assess it before pinning it; what has a pin can be fetched")
    if entry["license_status"] != "REVIEWED" or not entry.get("license_holder", "").strip():
        add("E_LICENSE", f"{label}: a pin needs a REVIEWED license and its holder")
    wrong = pin_problems(pin)
    found += [("E_PIN", f"{label}: {text}") for text in wrong]
    if not wrong and (pin["kind"], pin.get("package")) in packages:
        add("E_BUILT_IN", f"{label}: the package {pin['package']} belongs to a built-in integration")
    if not wrong and "archive" in pin and any(core.normalize_url(pin["archive"]["url"]).startswith(f"{url}/") for url in urls):
        add("E_BUILT_IN", f"{label}: the archive is a release of a built-in integration")
    if {code for code, _ in found} & {"E_ID", "E_CATEGORY", "E_PIN"}:
        return found  # its folder is not known, or there is nothing to compare the files with
    if pin["kind"] in RUNTIME:
        found += [("E_RUNTIME", f"{label}: {text}") for text in runtime_problems(entry, root)]
    try:
        readme = safe_documents.read_bounded(Path(root) / folder(entry) / "README.md")
    except ValueError:
        readme = b""
    if not readme.strip():
        add("E_DOCUMENTATION", f"{label}: {folder(entry)}/README.md is missing or empty")
    return found


def definitions(data, root=ROOT):
    """[(code, message)] about what the entries define, without their claims. While there is one, nothing is fetched."""
    if not isinstance(data, dict) or data.get("schema") != SCHEMA or not isinstance(data.get("integrations"), list):
        return [("E_SCHEMA", f"{REGISTRY} must be an object with the schema {SCHEMA!r} and a list 'integrations'")]
    found = [("E_FIELD", f"unknown field {name!r}") for name in data if name not in ("schema", "description", "integrations")]
    taken, usable = built_in(root), []
    for number, entry in enumerate(data["integrations"], 1):
        given = entry.get("id") if isinstance(entry, dict) else None
        label = given if isinstance(given, str) and ID.fullmatch(given) else f"entry {number}"
        if not isinstance(entry, dict) or (place := safe_documents.fits(entry, ENTRY)) is not None:
            found.append(("E_SCHEMA", f"{label}: " + (f"a value of the wrong type at {place}" if isinstance(entry, dict) else "not an object")))
            continue
        found += [("E_FIELD", f"{label}: unknown field {name!r}; an entry is data and cannot name anything to run") for name in safe_documents.unknown_fields(entry, ENTRY)]
        if missing := [f for f in REQUIRED if f not in entry or isinstance(entry[f], str) and not entry[f].strip()]:
            found.append(("E_SCHEMA", f"{label}: missing or empty field(s): {', '.join(missing)}"))
            continue
        if odd := [f for f in core.TEXT_FIELDS if not entry[f].isprintable()] + ["evidence"] * (not all(map(inside, entry["evidence"]))):
            found.append(("E_SCHEMA", f"{label}: not one line of printable text, or no plain relative path: {', '.join(odd)}"))
            continue
        usable.append(entry)
        found += entry_problems(entry, label, root, taken)
    for code, what, values in (("E_DUP_ID", "id", [e["id"] for e in usable]), ("E_DUP_URL", "repository", [core.normalize_url(e["url"]) for e in usable]),
                               ("E_DUP_NAME", "name", [e["name"].strip().casefold() for e in usable])):
        found += [(code, f"{what} {value!r} used {n} times") for value, n in sorted(Counter(values).items()) if n > 1]
    return found


def claims(entry, root=ROOT):
    """[(code, message)] about the status of an entry whose definition has no problem. Each step needs its own evidence, for this definition."""
    found, label = [], entry["id"]
    core._check_claims(entry, label, root, lambda code, message: found.append((code, message)))
    records = {ref: core.read_evidence(ref, label, root)[0] for ref in entry["evidence"]}
    now = definition(entry, root) if records else None
    return found + [("E_STALE", f"{label}: {ref}: made for another pin, license or locked runtime than today's") for ref, record in records.items()
                    if record is not None and record.get("definition") != now]


def problems(data, root=ROOT):
    """Return a list of (code, message). An empty list means valid."""
    return definitions(data, root) or [problem for entry in data["integrations"] for problem in claims(entry, root)]


# Fetching, verifying and recording, each only for entries whose definition has no problem

def lock_of(entries):
    return {"upstreams": {e["id"]: locked(e) for e in entries if e["pin"]}, "copied_into_repository": {}}


def record(entry, commit, root=ROOT):
    """Write one evidence file for each step up to the entry's status, CONFIGURED at most. The caller verified the pin. Returns the paths."""
    last = min(core.STAGES.index(entry["integration_status"]), core.STAGES.index("CONFIGURED"))
    pinned, paths = {"pin in the cache present and unaltered": "PASS"} if entry["pin"] else {}, []
    with safe_files.Folder(root, EVIDENCE, create=True) as target:
        for stage in core.STAGES[1:last + 1]:
            content = {"subject": entry["id"], "supports": stage, "command": f"python3 -I -S scripts/integration_registry.py record --cache DIR {entry['id']}",
                       "commit": commit, "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"), "exit_code": 0, "status": "PASS",
                       "definition": definition(entry, root), "checks": {"every assessment field has a finding": "PASS", **pinned},
                       "scope": "The definition of this entry, built on this commit. The tool itself was not run.",
                       "limitations": "Written by a program of this repository. Nothing here shows that a finding is right or that the upstream is harmless."}
            target.put(f"{entry['id']}-{stage}.json", (json.dumps(content, indent=2) + "\n").encode())
            paths.append(f"{EVIDENCE}/{entry['id']}-{stage}.json")
    return paths


def overview(data, root=ROOT):
    """Every integration, built in or added, in one form."""
    pins = upstreams.load_all(root)["upstreams"]
    found = [("built-in", e, pins.get(e["id"], {})) for e in core.load(Path(root) / "governance/upstream-registry.json")["repositories"]]
    found += [("added", e, e["pin"] or {}) for e in data["integrations"]]
    return [{"id": e["id"], "name": e["name"], "origin": origin, "category": e["category"], "url": e["url"], "license": e["license_spdx"],
             "integration_status": e["integration_status"], "verification_status": e["verification_status"],
             "pin": {key: pin[key] for key in ("kind", "version", "ref", "commit") if key in pin}} for origin, e, pin in found]


def show(found):
    for code, message in found:
        print(f"{code}: {message}", file=sys.stderr)
    print(f"INVALID: {len(found)} error(s)")
    return 1


def read(args):
    """check and list."""
    root = args.root.resolve()
    data = load(root)
    if found := problems(data, root):
        return show(found)
    if args.action == "check":
        print(f"VALID: {len(data['integrations'])} added integration(s) beside the {core.EXPECTED_TOTAL} built-in ones")
    elif args.json:
        print(json.dumps({"schema": "uag-integrations/1", "integrations": overview(data, root)}, indent=2))
    else:
        found = overview(data, root)
        width = max(len(e["id"]) for e in found)
        for e in found:
            pin = e["pin"].get("version") or e["pin"].get("ref") or "no pin"
            print(f"{e['id']:<{width}} {e['origin']:<8} {e['name']} ({pin}): {e['integration_status']}, verification {e['verification_status']}")
        print("Nothing was run or looked up. Added integrations are selected by no profile and run by no check.")
    return 0


def use(args, root=ROOT):
    """fetch, verify, record and vendored. Always for this checkout, never for the registry of another folder."""
    data = load(root)
    if found := definitions(data, root):
        return show(found)
    entries, cache = {e["id"]: e for e in data["integrations"]}, args.cache.resolve()
    if cache.is_relative_to(root):
        raise upstreams.Unusable("the cache must be outside the repository")
    lock, wanted = lock_of(entries.values()), list(dict.fromkeys(getattr(args, "ids", ()))) or [e for e in entries if entries[e]["pin"]]
    if unknown := [name for name in wanted if name not in entries]:
        raise upstreams.Unusable(f"not an added integration: {', '.join(map(repr, unknown))}")
    if args.action == "vendored":
        copied = upstreams.vendored(cache, lock, root)
        print("\n".join([*copied, "COPIED MATERIAL FOUND" if copied else "NO FILE OF AN ADDED INTEGRATION IS COPIED INTO THIS REPOSITORY"]))
        return 1 if copied else 0
    if args.action == "record" and entries[wanted[0]]["integration_status"] not in core.STAGES[1:]:
        raise upstreams.Unusable(f"{wanted[0]} is {entries[wanted[0]]['integration_status']}, which needs no evidence")
    if args.action != "record" and (bare := [name for name in wanted if not entries[name]["pin"]]):
        raise upstreams.Unusable(f"no pin yet: {', '.join(bare)}")
    chosen = [name for name in wanted if entries[name]["pin"]]
    failed = upstreams.fetch(cache, chosen, lock, root) if args.action == "fetch" else {}
    for name, found in failed.items():
        print("".join(f"FETCH FAILED {name}: {line}\n" for line in found), end="")
    results = upstreams.verify(cache, chosen, lock, root)
    for name, found in results.items():
        pin = entries[name]["pin"]
        print("\n".join(f"FAILED   {name}: {line}" for line in found) or f"VERIFIED {name} {entries[name]['name']} {pin.get('version') or pin['ref']} ({len(pin['files'])} pinned files)")
    if any(results.values()) or any(failed.values()):
        return 1
    if args.action == "record":
        commit = upstreams.run("git", "-C", str(root), "rev-parse", "HEAD")
        if commit.returncode != 0:
            raise upstreams.Unusable("evidence names a commit, and git does not say which one this is")
        for path in record(entries[wanted[0]], commit.stdout.strip(), root):
            print(f"RECORDED {path}")
        print("List these files under 'evidence' of the entry, then run check.")
    elif not chosen:
        print("NOTHING TO VERIFY: no added integration has a pin")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 2)[0], epilog="What each command does is described at the top of this file.")
    sub = parser.add_subparsers(dest="action", required=True)
    commands = {name: sub.add_parser(name) for name in ("check", "list", "fetch", "verify", "record", "vendored")}
    for name in ("check", "list"):
        commands[name].add_argument("--root", type=Path, default=ROOT, help="the checkout whose registry is read")
    commands["list"].add_argument("--json", action="store_true")
    for name in ("fetch", "verify", "record", "vendored"):
        commands[name].add_argument("--cache", type=Path, required=True, help="directory outside the repository")
    for name, number in (("fetch", "+"), ("verify", "*"), ("record", 1)):
        commands[name].add_argument("ids", nargs=number, metavar="ID")
    args = parser.parse_args(argv)
    try:
        return read(args) if args.action in ("check", "list") else use(args)
    except (core.RegistryUnreadable, upstreams.Unusable, OSError) as exc:
        print(f"UNUSABLE: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
