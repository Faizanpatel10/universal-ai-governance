"""What decided about earlier phases, and every control, is as at the Phase 5 close-out merge, apart from the documented changes.

The name of this file is historical: it held the remediation of the Phase 5 audit to its list, against the Phase 4
merge. That remediation, its list and the record of its merge are in 240b780, where Phase 6 starts, so the rule now
holds against that commit: verification/phase-6-changes.json names each file that differs, including the daily-use
readiness follow-up, with its hash before and
after and the reason. Any other difference fails, and so does a further change of a listed file. The hash of the list
stands here, so an edit of the list is noticed too. Nothing here shows who approved it.
test_verify_phase3b.py tests that rule of Phase 3B on the merge it was written for.
"""
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

BASE = "ea7bd16b16825c952a6f06e279470c0da2286ed5"  # the Phase 4 merge, which the auditor examined; test_secure_start.py uses it
BASELINE = "240b780d9b1f26f6af973208274b2269911c2b8a"  # the merge that closed out Phase 5; documented changes are counted from it
LIST = "verification/phase-6-changes.json"
LIST_SHA256 = "2b40ab7bd89b10ffb00de087c4fd451950522b225567fec93fe753fd515be835"
# The Markdown in docs/, and these files by their exact name: the README, the report of this phase, the list and this file.
# Everything else that Git knows, or would add, is compared.
NOT_COMPARED = ("README.md", "verification/phase-6-release.md", LIST, "tests/test_phase5_changes.py")


def git(root, *args):
    return subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True).stdout


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def problems(root):
    """How the files differ from the merge, apart from exactly the listed changes."""
    if sha256((root / LIST).read_bytes()) != LIST_SHA256:
        return [f"{LIST}: is not the list this test was made for"]
    listed = {c["path"]: c for c in json.loads((root / LIST).read_text(encoding="utf-8"))["files"]}
    names = git(root, "diff", "--no-renames", "--name-only", "-z", BASELINE).split(b"\0") + git(root, "ls-files", "--others", "--exclude-standard", "-z").split(b"\0")
    different = {n for n in (name.decode() for name in names if name)
                 if n not in NOT_COMPARED and not (n.startswith("docs/") and n.endswith(".md"))}
    found = [f"{n}: differs from the Phase 5 close-out merge and is not a documented change" for n in sorted(different - set(listed))]
    found += [f"{n}: the documented change is not there" for n in sorted(set(listed) - different)]
    for name in sorted(different & set(listed)):
        path, change = root / name, listed[name]
        before = subprocess.run(["git", "-C", str(root), "cat-file", "blob", f"{BASELINE}:{name}"], capture_output=True)
        was = sha256(before.stdout) if before.returncode == 0 else None
        plain = path.is_file() and not path.is_symlink() and not path.stat().st_mode & 0o111
        if was != change["before"] or not plain or sha256(path.read_bytes()) != change["after"] or not change["reason"].strip():
            found.append(f"{name}: is not the documented version")
    return found


class DocumentedChangesTests(unittest.TestCase):
    def test_the_files_differ_from_the_merge_only_as_documented(self):
        self.assertEqual(problems(ROOT), [])

    def test_every_other_change_is_noticed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "copy"
            shutil.copytree(ROOT, root, symlinks=True, ignore=shutil.ignore_patterns("__pycache__"))
            verifier, criteria, program, workflow = "scripts/verify_phase3a.py", "verification/acceptance/phase-3b.json", "scripts/ci.py", ".github/workflows/governance.yml"
            listed, earlier = "THIRD_PARTY_NOTICES.md", "verification/phase-5-changes.json"
            readiness = ("scripts/installer.py", "scripts/uag.py", "scripts/workflow_profile.py",
                         "tests/test_uag.py", "tests/test_workflow_profile.py")
            for name in (verifier, criteria, program, workflow, earlier, listed, *readiness, "tests/test_ci.py"):
                path = root / name
                kept = path.read_bytes()
                path.write_bytes(kept + b"\n")
                self.assertEqual([p.partition(":")[0] for p in problems(root)], [name])
                path.unlink()
                self.assertEqual([p.partition(":")[0] for p in problems(root)], [name], "removed")
                path.write_bytes(kept)
            path.chmod(0o755)
            self.assertEqual([p.partition(":")[0] for p in problems(root)], ["tests/test_ci.py"], "made executable")
            path.chmod(0o644)
            (root / listed).write_bytes(git(root, "cat-file", "blob", f"{BASELINE}:{listed}"))
            self.assertEqual(problems(root), [f"{listed}: the documented change is not there"])
            shutil.copy(ROOT / listed, root / listed)
            for name in ("scripts/new.py", "docs/new.py", "README.md.orig", "verification/phase-6-release.md.py"):
                (root / name).write_text("")
                self.assertEqual([p.partition(":")[0] for p in problems(root)], [name], "added")
                (root / name).unlink()
            self.assertEqual(problems(root), [])
            (root / LIST).write_text((root / LIST).read_text().replace('"files"', ' "files"', 1))
            self.assertEqual(problems(root), [f"{LIST}: is not the list this test was made for"])


if __name__ == "__main__":
    unittest.main()
