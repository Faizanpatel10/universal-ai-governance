#!/usr/bin/env python3
"""Fetch Trivy's vulnerability database and say whether the copy in the cache may be used.

    trivy_database.py fetch --cache DIR                      network: download and check the newest database
    trivy_database.py check --cache DIR [--max-age-hours N]  is it there, unaltered and recent enough?

The database is rebuilt every few hours, so the repository cannot pin its hash. Instead the download is
checked against the digests the registry gives for it, and source.json records those digests and the
SHA-256 of each unpacked file. check() hashes the files again before every scan. States:

  OK        present, unaltered and recent enough
  MISSING   not fetched, or a file is gone
  ALTERED   a file is not the one that was downloaded, or its dates make no sense
  OUTDATED  the publisher built it more than the allowed number of hours ago

Only OK allows a scan. The other three are BLOCKED with a code of their own, never "no findings".

Exit codes: 0 OK, 2 anything else.

Limits: the publisher signs nothing, so this shows that the files are those the registry served over TLS,
not that the registry served the right ones. source.json is an ordinary file: whoever can write to the
cache can replace both. In CI the database is fetched in the job that uses it.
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
import shutil
import sys
import tarfile
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

OK, MISSING, ALTERED, OUTDATED = "OK", "MISSING", "ALTERED", "OUTDATED"
FILES = ("trivy.db", "metadata.json")
FOLDER, SOURCE = "database/db", "database/source.json"
MAX_AGE_HOURS = 72
MANIFEST = "application/vnd.oci.image.manifest.v1+json"
LAYER = "application/vnd.aquasec.trivy.db.layer.v1.tar+gzip"


class Failed(Exception):
    """The database could not be downloaded, or is not what the registry announced."""


def sha256(path):
    with open(path, "rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def get(url, token=None, accept=None):
    headers = {**({"Authorization": f"Bearer {token}"} if token else {}), **({"Accept": accept} if accept else {})}
    return urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=60)


def fetch(dest, spec):
    """Replace dest/database by the registry's newest one. Returns what source.json records."""
    base, dest = f"https://{spec['registry']}", Path(dest)
    unpacked, archive = dest / "database.unpacking", dest / "database.partial"
    try:
        with get(f"{base}/token?scope=repository:{spec['repository']}:pull") as answer:
            token = json.load(answer)["token"]
        with get(f"{base}/v2/{spec['repository']}/manifests/{spec['tag']}", token, MANIFEST) as answer:
            data, announced = answer.read(), answer.headers["docker-content-digest"]
        digest = f"sha256:{hashlib.sha256(data).hexdigest()}"
        if digest != announced:
            raise Failed(f"the manifest is {digest}, the registry announced {announced}")
        layer, = (entry for entry in json.loads(data)["layers"] if entry["mediaType"] == LAYER)
        with get(f"{base}/v2/{spec['repository']}/blobs/{layer['digest']}", token) as answer, archive.open("wb") as file:
            shutil.copyfileobj(answer, file, 1 << 20)
        if f"sha256:{sha256(archive)}" != layer["digest"]:
            raise Failed("the downloaded layer does not have the digest of the manifest")
        shutil.rmtree(unpacked, ignore_errors=True)
        (unpacked / "db").mkdir(parents=True)
        with tarfile.open(archive) as bundle:
            for name in FILES:
                bundle.extract(name, unpacked / "db", filter="data")
        source = {"repository": f"{spec['registry']}/{spec['repository']}:{spec['tag']}", "manifest": digest, "layer": layer["digest"],
                  "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                  "files": {name: sha256(unpacked / "db" / name) for name in FILES}}
        (unpacked / "source.json").write_text(json.dumps(source, indent=1) + "\n")
    except (OSError, ValueError, KeyError, tarfile.TarError) as exc:
        shutil.rmtree(unpacked, ignore_errors=True)
        raise Failed(f"{type(exc).__name__}: {exc}") from exc
    finally:
        archive.unlink(missing_ok=True)
    shutil.rmtree(dest / "database", ignore_errors=True)
    unpacked.rename(dest / "database")
    return source


def moment(text):
    return datetime.fromisoformat(text[:19] + "+00:00")  # Go writes nanoseconds, always in UTC here


def check(dest, max_age_hours=MAX_AGE_HOURS, now=None):
    """(state, explanation, facts) for the database under dest."""
    dest, now = Path(dest), now or datetime.now(timezone.utc)
    if not all((dest / name).is_file() for name in (SOURCE, *(f"{FOLDER}/{f}" for f in FILES))):
        return MISSING, "the vulnerability database is not in the cache (trivy_database.py fetch)", {}
    try:
        source = json.loads((dest / SOURCE).read_text())
        changed = [name for name in FILES if sha256(dest / FOLDER / name) != source["files"][name]]
        if changed:
            return ALTERED, f"not the downloaded file: {', '.join(changed)}", {}
        built = moment(json.loads((dest / FOLDER / "metadata.json").read_text())["UpdatedAt"])
        facts = {"manifest": source["manifest"], "layer": source["layer"], "built_at": built.isoformat(), "sha256": source["files"]["trivy.db"]}
    except (OSError, ValueError, KeyError, TypeError) as exc:
        return ALTERED, f"its description cannot be read ({type(exc).__name__})", {}
    if built > now + timedelta(hours=1):
        return ALTERED, f"it claims to be built in the future, at {built.isoformat()}", facts
    if now - built > timedelta(hours=max_age_hours):
        return OUTDATED, f"built at {built.isoformat()}, more than {max_age_hours} hours ago", facts
    return OK, f"built at {built.isoformat()}", facts


def main(argv=None):
    import upstreams  # it uses this module
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("action", choices=("fetch", "check"))
    parser.add_argument("--cache", required=True, type=Path)
    parser.add_argument("--max-age-hours", type=int, default=MAX_AGE_HOURS)
    args = parser.parse_args(argv)
    dest = args.cache / "ENF-20"
    if args.action == "fetch":
        try:
            dest.mkdir(parents=True, exist_ok=True)
            fetch(dest, upstreams.load_lock(group="supply")["upstreams"]["ENF-20"]["database"])
        except Failed as exc:
            print(f"BLOCKED: {exc}", file=sys.stderr)
            return 2
    state, text, _ = check(dest, args.max_age_hours)
    print(f"{state}: {text}")
    return 0 if state == OK else 2


if __name__ == "__main__":
    sys.exit(main())
