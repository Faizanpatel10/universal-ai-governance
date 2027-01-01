#!/usr/bin/env python3
"""Record what GitHub reports about each registered upstream repository.

Read-only GET requests through the gh CLI. Only public upstream names are sent.
Upstream text is treated as data: nothing downloaded here is executed.

Writes verification/evidence/phase-0/upstream-snapshot.json.
Exit codes: 0 every repository was read, 1 otherwise.

Limits: a point-in-time observation. It confirms that a repository exists and
what GitHub reports about it, not that the software works or is safe.
"""
if __name__ == "__main__":  # before any other import, so that no file of a project is loaded: see secure_start.py
    import os
    import sys
    sys.dont_write_bytecode = True  # a cache file would make a checkout unclean
    sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
    import secure_start
    secure_start.isolate()

import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REGISTRY = ROOT / "governance" / "upstream-registry.json"
OUTPUT = ROOT / "verification" / "evidence" / "phase-0" / "upstream-snapshot.json"
RAW = "application/vnd.github.raw+json"
GSD_PREDECESSOR = "gsd-build/get-shit-done"
GSD_SUCCESSOR_URL = "https://github.com/open-gsd/gsd-core"


class NotFound(Exception):
    pass


def gh(path, accept=None):
    command = ["gh", "api", path] + (["-H", f"Accept: {accept}"] if accept else [])
    result = subprocess.run(command, capture_output=True, text=True, timeout=60)
    if result.returncode != 0:
        message = result.stderr.strip()[:200]
        raise (NotFound if "HTTP 404" in message else RuntimeError)(message)
    return result.stdout


def gh_json(path):
    return json.loads(gh(path))


def optional(path):
    try:
        return gh_json(path)
    except NotFound:
        return None


def observe(entry):
    slug = entry["url"].removeprefix("https://github.com/")
    observed = {"id": entry["id"], "url": entry["url"]}
    try:
        info = gh_json(f"repos/{slug}")
        full = info["full_name"]
        head = gh_json(f"repos/{full}/commits/{info['default_branch']}")
        release = optional(f"repos/{full}/releases/latest")
        licence = optional(f"repos/{full}/license")
        advisories = gh_json(f"repos/{full}/security-advisories?per_page=100&state=published")
        advisories.sort(key=lambda a: a.get("published_at") or "", reverse=True)
        observed.update(
            full_name=full,
            archived=info["archived"],
            fork=info["fork"],
            default_branch=info["default_branch"],
            pushed_at=info["pushed_at"],
            head_commit=head["sha"],
            latest_release=release and {"tag": release["tag_name"], "published_at": release["published_at"]},
            license=licence and {
                "path": licence["path"],
                "blob_sha": licence["sha"],
                "spdx_reported_by_github": (licence.get("license") or {}).get("spdx_id"),
            },
            advisories_returned=len(advisories),
            latest_advisories=[
                {
                    **{k: a.get(k) for k in ("ghsa_id", "severity", "published_at")},
                    "vulnerable_ranges": [v.get("vulnerable_version_range") for v in a.get("vulnerabilities") or []],
                } for a in advisories[:10]
            ],
        )
    except Exception as exc:  # recorded and reported, never swallowed
        observed["error"] = f"{type(exc).__name__}: {exc}"
    return observed


def gsd_lineage():
    """Does the original GSD repository itself name gsd-core as its successor?"""
    try:
        info = gh_json(f"repos/{GSD_PREDECESSOR}")
        readme = gh(f"repos/{GSD_PREDECESSOR}/readme", accept=RAW)
    except Exception as exc:
        return {"predecessor": GSD_PREDECESSOR, "error": f"{type(exc).__name__}: {exc}"}
    return {
        "predecessor": GSD_PREDECESSOR,
        "predecessor_archived": info["archived"],
        "readme_links_to_successor": GSD_SUCCESSOR_URL in readme,
        "successor": GSD_SUCCESSOR_URL,
    }


def main():
    entries = json.loads(REGISTRY.read_text(encoding="utf-8"))["repositories"]
    with ThreadPoolExecutor(max_workers=6) as pool:
        repositories = list(pool.map(observe, entries))
    version = subprocess.run(["gh", "--version"], capture_output=True, text=True).stdout.splitlines()[0]
    snapshot = {
        "schema_version": 1,
        "generator": "scripts/snapshot_upstreams.py",
        "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "tool": version,
        "repositories": repositories,
        "gsd_lineage": gsd_lineage(),
    }
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(snapshot, indent=2) + "\n", encoding="utf-8")
    failed = [r["id"] for r in repositories if "error" in r]
    failed += ["gsd-lineage"] if "error" in snapshot["gsd_lineage"] else []
    print(f"read {len(repositories) - len([r for r in repositories if 'error' in r])}/{len(repositories)} repositories")
    if failed:
        print("failed:", ", ".join(failed), file=sys.stderr)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
