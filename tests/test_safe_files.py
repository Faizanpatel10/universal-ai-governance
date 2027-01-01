"""Writing without following links and without replacing what is not ours, also when something changes in between."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import safe_files as sf  # noqa: E402


class Case(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.base, self.outside = self.tmp / "base", self.tmp / "outside"
        self.base.mkdir()
        self.outside.mkdir()
        (self.outside / "owner.txt").write_text("mine")

    def names(self, folder=None):
        return sorted(p.relative_to(folder or self.base).as_posix() for p in (folder or self.base).rglob("*"))

    def refused(self, call, *args, **kwargs):
        with self.assertRaises(sf.Unsafe) as caught:
            call(*args, **kwargs)
        return str(caught.exception)


class FolderTests(Case):
    def test_a_link_at_any_step_is_refused(self):
        (self.base / "a").mkdir()
        (self.base / "a/link").symlink_to(self.outside)
        (self.base / "file").write_text("")
        for path in ("a/link", "a/link/new", "file", "file/x", "../outside", "/etc"):
            self.refused(sf.Folder, self.base, path, create=True)
        self.assertEqual(self.names(self.outside), ["owner.txt"])

    def test_missing_directories_are_made_only_on_request_and_remembered(self):
        with self.assertRaises(FileNotFoundError):
            sf.Folder(self.base, "a/b")
        self.assertEqual(self.names(), [])
        with sf.Folder(self.base, "a/b", create=True) as folder:
            self.assertEqual(folder.made, ["a", "a/b"])
        with sf.Folder(self.base, "a/b", create=True) as folder:
            self.assertEqual(folder.made, [])

    def test_only_a_plain_file_with_one_name_is_read(self):
        (self.base / "link").symlink_to(self.outside / "owner.txt")
        os.link(self.outside / "owner.txt", self.base / "hard")
        os.mkfifo(self.base / "pipe")
        (self.base / "folder").mkdir()
        with sf.Folder(self.base) as folder:
            for name in ("link", "hard", "pipe", "folder"):
                with self.subTest(name):
                    self.refused(folder.read, name)
                    self.refused(folder.put, name, b"x")
                    self.refused(folder.remove, name)
            self.assertIsNone(folder.read("absent"))
        self.assertEqual((self.outside / "owner.txt").read_text(), "mine")

    def test_put_replaces_only_what_the_caller_expects(self):
        with sf.Folder(self.base) as folder:
            folder.put("a", b"one", expected=None)
            self.assertIn("exists", self.refused(folder.put, "a", b"two", expected=None))
            self.assertIn("changed", self.refused(folder.put, "a", b"two", expected=b"other"))
            self.assertIn("changed", self.refused(folder.remove, "a", expected=b"other"))
            self.assertIn("gone", self.refused(folder.put, "b", b"two", expected=b"other"))
            folder.put("a", b"two", expected=b"one")
        self.assertEqual((self.names(), (self.base / "a").read_text()), (["a"], "two"), "no temporary file is left")

    def test_the_mode_stays_and_a_new_private_file_never_was_public(self):
        (self.base / "a").write_text("")
        (self.base / "a").chmod(0o640)
        seen, real = [], os.fsync

        def look(fd):
            seen.append(oct(os.fstat(fd).st_mode & 0o777))
            real(fd)
        with sf.Folder(self.base) as folder, mock.patch.object(os, "fsync", look):
            folder.put("a", b"x")
            folder.put("b", b"x", expected=None, mode=0o600)
        self.assertEqual(seen, ["0o640", "0o600"])
        self.assertEqual([oct((self.base / n).stat().st_mode & 0o777) for n in "ab"], ["0o640", "0o600"])


class RaceTests(Case):
    """Something changes between opening the directory and the write. os.fsync is the moment before the file is put in place."""

    def between(self, change, call):
        with mock.patch.object(os, "fsync", lambda fd: change()):
            return self.refused(call)

    def swap(self):
        (self.base / "sub").rename(self.base / "moved")
        (self.base / "sub").symlink_to(self.outside)

    def test_a_directory_exchanged_for_a_link_receives_nothing(self):
        (self.base / "sub").mkdir()
        with sf.Folder(self.base, "sub") as folder:
            self.assertIn("replaced meanwhile", self.between(self.swap, lambda: folder.put("owner.txt", b"x")))
        self.assertEqual(((self.outside / "owner.txt").read_text(), self.names(self.outside), self.names()), ("mine", ["owner.txt"], ["moved", "sub"]))

    def test_a_directory_exchanged_for_another_one_receives_nothing(self):
        (self.base / "sub").mkdir()

        def swap():
            (self.base / "sub").rename(self.base / "moved")
            (self.base / "sub").mkdir()
        with sf.Folder(self.base, "sub") as folder:
            self.assertIn("replaced meanwhile", self.between(swap, lambda: folder.put("a", b"x")))
        self.assertEqual(self.names(), ["moved", "sub"])

    def test_nothing_is_removed_after_the_directory_was_exchanged(self):
        (self.base / "sub").mkdir()
        (self.base / "sub/owner.txt").write_text("x")
        with sf.Folder(self.base, "sub") as folder:
            self.swap()
            self.refused(folder.remove, "owner.txt")
        self.assertEqual(self.names(self.outside), ["owner.txt"])

    def test_a_file_that_appears_or_changes_is_kept(self):
        with sf.Folder(self.base) as folder:
            self.between(lambda: (self.base / "a").write_text("mine"), lambda: folder.put("a", b"x", expected=None))
            self.assertEqual((self.base / "a").read_text(), "mine")
            self.between(lambda: (self.base / "a").write_text("newer"), lambda: folder.put("a", b"x", expected=b"mine"))
        self.assertEqual(((self.base / "a").read_text(), self.names()), ("newer", ["a"]))

    def test_the_temporary_name_cannot_be_prepared(self):
        with mock.patch.object(sf.secrets, "token_hex", lambda n: "known"):
            (self.base / ".uag-known").symlink_to(self.outside / "owner.txt")
            with sf.Folder(self.base) as folder, self.assertRaises(FileExistsError):
                folder.put("a", b"x")
        self.assertEqual(((self.outside / "owner.txt").read_text(), (self.base / ".uag-known").is_symlink()), ("mine", True))

    def test_a_temporary_file_of_an_owner_is_recognized_and_nothing_else(self):
        with sf.Folder(self.base) as folder:
            folder.put("a", b"x", owner="0123")
            for name in (".uag-0123-0000000g", ".uag-01234-00000000", ".uag-0123", ".uag-9999-00000000", "uag-0123-00000000"):
                (self.base / name).write_text("mine")
            (self.base / ".uag-0123-ffffffff").symlink_to("a")
            kept = self.names()
            os.link(self.base / "a", self.base / ".uag-0123-00000000")
            (self.base / ".uag-0123-00000001").write_text("half")
            self.refused(folder.read, "a")
            self.refused(folder.read, "a", "9999")
            try:
                found = folder.read("a", "0123")
            except sf.Unsafe as exc:
                found = str(exc)
            self.assertEqual(found, b"x")
            folder.remove_leftovers("0123")
            self.assertEqual((self.names(), folder.read("a")), (kept, b"x"))
            os.link(self.base / "a", self.base / "somebody-elses")
            self.refused(folder.read, "a", "0123")


class ReportTests(Case):
    def test_an_earlier_report_is_gone_while_the_check_runs_and_after_a_crash(self):
        (self.base / "r.json").write_text(ours := '{"schema": "uag-blocked/1"}')
        with self.assertRaises(RuntimeError), sf.Report(self.base, "r.json"):
            self.assertEqual(self.names(), [])
            raise RuntimeError
        self.assertEqual(self.names(), [])
        (self.base / "r.json").write_text(ours)
        with sf.Report(self.base, "r.json") as report:
            report.publish("new")
        self.assertEqual((self.base / "r.json").read_text(), "new")

    def test_another_file_in_the_place_of_a_report_is_kept(self):
        (self.base / "r.json").write_text("mine")
        self.assertIn("no report", self.refused(sf.Report, self.base, "r.json"))
        self.assertIn("no report", sf.report_problem(self.base, "r.json"))
        self.assertEqual((self.base / "r.json").read_text(), "mine")

    def test_a_file_that_appears_during_the_check_is_kept(self):
        with sf.Report(self.base, "a/r.json") as report:
            (self.base / "a/r.json").write_text("mine")
            self.refused(report.publish, "new")
        self.assertEqual((self.base / "a/r.json").read_text(), "mine")

    def test_directories_made_for_a_report_that_never_came_are_removed(self):
        with sf.Report(self.base, "a/b/r.json"):
            pass
        self.assertEqual(self.names(), [])

    def test_a_report_stays_in_the_project_unless_its_path_is_absolute(self):
        for name in ("../r.json", "a/../../r.json", ".git/r.json", ".", str(self.tmp / "base/../r.json")):
            self.assertRegex(self.refused(sf.Report, self.base, name), r"a report is a file inside the project|is inside \.git")
            self.assertIsNotNone(sf.report_problem(self.base, name))
        with sf.Report(self.base, self.outside / "r.json") as report:
            report.publish("x")
        self.assertEqual(self.names(self.outside), ["owner.txt", "r.json"])

    def test_reports_are_recognised_by_what_the_framework_puts_in_them(self):
        samples = ROOT / "examples/test-integrity"
        for name in ("python/records/tests-SPLIT-1.xml", "dotnet/records/tests-FEE-1.trx", "javascript/records/tests-PARCEL-1.report.json", "python/records/mutation-SPLIT-1.report.json"):
            self.assertTrue(sf.is_report((samples / name).read_bytes()), name)
        for data in (b"", b"mine", b"{}", b"[]", b"<a/>", b'<testsuite hostname="my-pc"/>', b'{"schema": "uag-profile/1"}', b'{"schema": "uag-ci-result/1"}',
                     b'{"stats": {}, "tests": [{"file": "/elsewhere/a.js"}], "pending": [], "failures": [], "passes": []}', (samples / "python/records/tests-SPLIT-1.json").read_bytes()):
            self.assertFalse(sf.is_report(data), data[:60])


if __name__ == "__main__":
    unittest.main()
