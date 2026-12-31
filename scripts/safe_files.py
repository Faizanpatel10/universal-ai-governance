#!/usr/bin/env python3
"""Write, replace and remove files without following links and without touching what is not ours.

Folder opens a directory one component at a time, refuses a link at every step, and then works through the
open directory. So a directory that is exchanged for a link in the meantime cannot lead a write elsewhere,
and put() notices the exchange before the file appears.

  put      writes a new file with an unpredictable name, created exclusively, and moves it into place whole.
           What is there must be exactly what the caller expects; links and files with several names are refused
  remove   the same condition for taking a file away

Report is the destination of a check's result. A relative FILE lies inside the project and outside .git; an
absolute one names a place elsewhere on purpose. Either is refused if a link is on the way, or if a file is
there that no check of this framework wrote. An earlier report is removed before the check runs, so it is never
taken for the new one, and a check that dies leaves none.

Limits: made for Linux. Between the last look at a file and its replacement there is a moment in which another
program can write to it. Whoever can write to the project can also change it directly.
"""
import errno
import json
import os
import re
import secrets
import stat
from pathlib import Path

DIRECTORY = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
ANY = object()
OURS = re.compile(r"uag-([a-z]+-)+report/\d+|uag-(blocked|failed|not-applicable)/1")
SCRUBBED = re.compile(rb'<(testsuite [^>]*\bhostname|TestRun [^>]*\bname)="\[removed\]"')
MOCHA = {"stats", "tests", "pending", "failures", "passes"}


class Unsafe(OSError):
    """Nothing was written: it would follow a link, or replace what is not ours."""


def relative_parts(path):
    parts = Path(path).parts
    if Path(path).is_absolute() or ".." in parts:
        raise Unsafe(f"{path} is not a path inside the directory")
    return parts


class Folder:
    """An open directory BASE/PATH. made lists the directories that had to be created, relative to BASE."""

    def __init__(self, base, path=".", create=False):
        self.base, self.parts, self.made, self.fd = str(base), relative_parts(path), [], None
        self.fd = self._open(create)

    def _open(self, create=False):
        fd = self._step(self.base, None)
        for number, part in enumerate(self.parts, 1):
            try:
                try:
                    below = self._step(part, fd)
                except FileNotFoundError:
                    if not create:
                        raise
                    try:
                        os.mkdir(part, dir_fd=fd)
                        self.made.append("/".join(self.parts[:number]))
                    except FileExistsError:  # another check made it in this moment
                        pass
                    below = self._step(part, fd)
            finally:
                os.close(fd)
            fd = below
        return fd

    @staticmethod
    def _step(name, fd):
        try:
            return os.open(name, DIRECTORY, dir_fd=fd)
        except OSError as exc:
            if exc.errno in (errno.ELOOP, errno.ENOTDIR):
                raise Unsafe(f"{name} is a link or not a directory") from None
            raise

    def __enter__(self):
        return self

    def __exit__(self, *_):
        os.close(self.fd)

    def still_there(self):
        """The path must still lead to the directory that was opened."""
        try:
            now = self._open()
        except OSError:
            raise Unsafe(f"{'/'.join(self.parts) or self.base} was replaced meanwhile") from None
        try:
            if not os.path.sameopenfile(now, self.fd):
                raise Unsafe(f"{'/'.join(self.parts) or self.base} was replaced meanwhile")
        finally:
            os.close(now)

    def look(self, name):
        """The state of an entry itself, or None."""
        try:
            return os.stat(name, dir_fd=self.fd, follow_symlinks=False)
        except FileNotFoundError:
            return None

    def _leftovers(self, owner):
        """{name: state} of the temporary files that put() made for this OWNER and that are still there."""
        ours = re.compile(rf"\.uag-{re.escape(owner)}-[0-9a-f]{{8}}")
        found = {name: self.look(name) for name in sorted(os.listdir(self.fd)) if ours.fullmatch(name)}
        return {name: state for name, state in found.items() if state is not None and stat.S_ISREG(state.st_mode)}

    def read(self, name, owner=None):
        """The content of a regular file with one name; None if there is nothing. A second name that put() left
        behind for this OWNER, because it was killed between two steps, does not count."""
        try:
            fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC, dir_fd=self.fd)
        except FileNotFoundError:
            return None
        except OSError as exc:
            if exc.errno == errno.ELOOP:
                raise Unsafe(f"{name} is a link") from None
            raise
        try:
            state = os.fstat(fd)
            if not stat.S_ISREG(state.st_mode):
                raise Unsafe(f"{name} is not a file")
            own = sum(os.path.samestat(state, s) for s in self._leftovers(owner).values()) if owner and state.st_nlink > 1 else 0
            if state.st_nlink != 1 + own:
                raise Unsafe(f"{name} is a hard link: the same file has {state.st_nlink} names")
            with open(fd, "rb", closefd=False) as file:
                return file.read()
        finally:
            os.close(fd)

    def _expect(self, name, expected):
        now = self.read(name)
        if expected is not ANY and now != expected:
            raise Unsafe(f"{name} was changed meanwhile" if now is not None and expected is not None else f"{name} {'exists' if expected is None else 'is gone'}")
        return now

    def put(self, name, data, expected=ANY, mode=None, owner=None):
        """Write DATA. EXPECTED is the present content, None for no file. The mode stays unless one is given.
        OWNER marks the temporary file, so that remove_leftovers() finds it if this process is killed."""
        before = self._expect(name, expected)
        if mode is None and before is not None:
            mode = stat.S_IMODE(self.look(name).st_mode)
        new = f".uag-{owner}-{secrets.token_hex(4)}" if owner else f".uag-{secrets.token_hex(16)}"
        fd = os.open(new, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o666, dir_fd=self.fd)
        try:
            with open(fd, "wb") as file:
                if mode is not None:
                    os.fchmod(fd, mode)  # before the content, which may be private
                file.write(data)
                file.flush()
                os.fsync(fd)
            self.still_there()
            if self._expect(name, before) is None:
                try:
                    os.link(new, name, src_dir_fd=self.fd, dst_dir_fd=self.fd, follow_symlinks=False)  # fails if something is there now
                    os.unlink(new, dir_fd=self.fd)
                    return
                except FileExistsError:
                    raise Unsafe(f"{name} exists") from None
                except OSError as exc:
                    if exc.errno not in (errno.EPERM, errno.ENOTSUP, errno.EOPNOTSUPP):  # a file system without hard links
                        raise
            os.replace(new, name, src_dir_fd=self.fd, dst_dir_fd=self.fd)
        except BaseException:
            if self.look(new) is not None:
                os.unlink(new, dir_fd=self.fd)
            raise

    def remove_leftovers(self, owner):
        """Remove the temporary files that put() made for this OWNER and could not take away, and nothing else.
        One that was already linked to its final name leaves that file as it is."""
        for name in self._leftovers(owner):
            os.unlink(name, dir_fd=self.fd)

    def remove(self, name, expected=ANY):
        self._expect(name, expected)
        self.still_there()
        os.unlink(name, dir_fd=self.fd)


def remove_empty(base, folders):
    """Remove those of the directories, deepest first, that exist and hold nothing. Returns them."""
    gone = []
    for path in sorted(folders, key=lambda p: -len(Path(p).parts)):
        try:
            with Folder(base, Path(path).parent) as parent:
                os.rmdir(Path(path).name, dir_fd=parent.fd)
            gone.append(path)
        except OSError:  # not there, a link, or it holds something
            pass
    return gone


# Reports

def is_report(data, schema=OURS):
    """Whether a check of this framework wrote the file, and not a user or another tool.

    The runners' own formats carry no name of ours, but what test_integrity.py puts in place of host names and paths."""
    if data.lstrip(b"\xef\xbb\xbf \r\n").startswith(b"<"):
        return bool(SCRUBBED.search(data))
    try:
        value = json.loads(data)
    except (ValueError, RecursionError):
        return False
    if not isinstance(value, dict):
        return False
    if set(value) == MOCHA:
        return b'"[project]/' in data or not value["tests"] and not value["failures"]
    return bool(schema.fullmatch(str(value.get("schema"))))


def destination(project, name):
    """(base, folder, file name) of a report."""
    path = Path(name)
    if ".." in path.parts or not path.name:
        raise Unsafe(f"{name}: a report is a file inside the project, or an absolute path")
    if path.is_absolute():
        return Path("/"), path.parent.relative_to("/"), path.name
    if ".git" in path.parts:
        raise Unsafe(f"{name} is inside .git")
    return Path(project).resolve(), path.parent, path.name


class Report:
    """The place of a result while a check runs: made sure of before, with an earlier result taken away; then
    publish() writes the new one, whole. A check that ends without publish() leaves nothing."""

    def __init__(self, project, name, schema=OURS):
        base, where, self.name = destination(project, name)
        self.base, self.published = base, False
        self.folder = Folder(base, where, create=True)
        try:
            before = self.folder.read(self.name)
            if before is not None:
                if not is_report(before, schema):
                    raise Unsafe(f"{self.name} exists and is no report of this framework; name another file, or move it away")
                self.folder.remove(self.name, before)
        except BaseException:
            self.__exit__()
            raise

    def __enter__(self):
        return self

    def publish(self, text):
        self.folder.put(self.name, text.encode("utf-8"), expected=None)
        self.published = True

    def __exit__(self, *_):
        os.close(self.folder.fd)
        if not self.published:
            remove_empty(self.base, self.folder.made)


def report_problem(project, name, schema=OURS):
    """Why a report cannot go there, or None. Changes nothing."""
    try:
        base, where, name = destination(project, name)
        with Folder(base, where) as folder:
            before = folder.read(name)
    except FileNotFoundError:
        return None
    except OSError as exc:
        return str(exc)
    return None if before is None or is_report(before, schema) else f"{name} exists and is no report of this framework"


def refused(exc):
    """What a check prints when its report has no place. Nothing was run."""
    print(f"REFUSED\n  E_REPORT: {exc}")
    return 2
