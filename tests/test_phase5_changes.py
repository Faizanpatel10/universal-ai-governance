"""What decided about earlier phases, and every control, is as at the Phase 4 merge, apart from the documented changes.

test_verify_phase3b.py tests that rule of Phase 3B on the merge it was written for. This one holds for the files as
they are now: verification/phase-5-changes.json names each file that the remediation of the Phase 5 audit changed,
with its hash before and after and the reason. Any other difference fails, and so does a further change of a listed
file. The hash of the list stands here, so an edit of the list is noticed too. Nothing here shows who approved it.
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

BASE = "ea7bd16b16825c952a6f06e279470c0da2286ed5"  # the Phase 4 merge, which the auditor examined
LIST = "verification/phase-5-changes.json"
LIST_SHA256 = "3d9863953f4bf8803f316a2ba1e3101b54a1daef531dfa658992a5d0e1702756"
# Prose, the list and this file. Everything else that Git knows, or would add, is compared.
NOT_COMPARED = ("docs/", "verification/phase-5-remediation.md", "verification/README.md", "README.md", LIST, "tests/test_phase5_changes.py")


def git(root, *args):
    return subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True).stdout


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def problems(root):
    """How the files differ from the merge, apart from exactly the listed changes."""
    if sha256((root / LIST).read_bytes()) != LIST_SHA256:
        return [f"{LIST}: is not the list this test was made for"]
    listed = {c["path"]: c for c in json.loads((root / LIST).read_text(encoding="utf-8"))["files"]}
    names = git(root, "diff", "--no-renames", "--name-only", "-z", BASE).split(b"\0") + git(root, "ls-files", "--others", "--exclude-standard", "-z").split(b"\0")
    different = {n.decode() for n in names if n and not n.decode().startswith(NOT_COMPARED)}
    found = [f"{n}: differs from the Phase 4 merge and is not a documented change" for n in sorted(different - set(listed))]
    found += [f"{n}: the documented change is not there" for n in sorted(set(listed) - different)]
    for name in sorted(different & set(listed)):
        path, change = root / name, listed[name]
        before = subprocess.run(["git", "-C", str(root), "cat-file", "blob", f"{BASE}:{name}"], capture_output=True)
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
            verifier, criteria, listed, workflow = "scripts/verify_phase3a.py", "verification/acceptance/phase-3b.json", "scripts/ci.py", ".github/workflows/governance.yml"
            for name in (verifier, criteria, listed, workflow, "tests/test_ci.py"):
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
            (root / listed).write_bytes(git(root, "cat-file", "blob", f"{BASE}:{listed}"))
            self.assertEqual(problems(root), [f"{listed}: the documented change is not there"])
            shutil.copy(ROOT / listed, root / listed)
            (root / "scripts/new.py").write_text("")
            self.assertEqual([p.partition(":")[0] for p in problems(root)], ["scripts/new.py"])
            (root / "scripts/new.py").unlink()
            self.assertEqual(problems(root), [])
            (root / LIST).write_text((root / LIST).read_text().replace('"files"', ' "files"', 1))
            self.assertEqual(problems(root), [f"{LIST}: is not the list this test was made for"])


if __name__ == "__main__":
    unittest.main()
