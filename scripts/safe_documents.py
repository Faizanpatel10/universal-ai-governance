#!/usr/bin/env python3
"""Read a project's JSON documents under fixed limits, before Conftest sees them.

Go's JSON decoder, which the pinned Conftest uses, builds an error with the full path for every number it
cannot represent. A small crafted file can keep it busy for minutes (GO-2026-7038). This module refuses
such a file, and everything else the policies cannot use, before Conftest starts. It is a mitigation in
this adapter. Conftest itself is not repaired, and running it directly on such a file is still unsafe.

read() returns the bytes it checked. The caller must hand on those bytes and must not open the file again.

  size       more than MAX_BYTES, or not a regular file
  depth      nested deeper than MAX_DEPTH
  values     more than MAX_VALUES values, or a name longer than MAX_NAME characters
  number     NaN, Infinity, a number that overflows or vanishes as a 64-bit float, an integer that such a
             float cannot hold exactly, or one written with more than MAX_DIGITS characters
  malformed  not UTF-8, not JSON, a name given twice, or half of a surrogate pair
  type       a known field with a value of another type. Missing fields are left to the policies, and so are
             unknown ones, except in a profile: a setting that nothing reads would be ignored without a word
  unknown    a field of a profile that no check knows (profile_problems, used by everything that reads one)

The checks cost time and memory in proportion to MAX_BYTES at most: the size is limited while reading,
nesting and number of values are counted in one pass without recursion before the parser runs, and no
number is converted before its length is known.
"""
import json
import math
import os
import re
import stat

MAX_BYTES = 1024 * 1024
MAX_DEPTH = 32
MAX_VALUES = 100_000
MAX_NAME = 1024
MAX_DIGITS = 40
MAX_INTEGER = 2 ** 53 - 1
MAX_DOCUMENTS = 500
MAX_TOTAL = 8 * MAX_BYTES
RECORD = "uag-completion-evidence/"

# Known fields. A type, a tuple of types, [type of every entry] or {name: type}; "*" stands for any name.
COUNTS = {"*": int}
TEXTS = [str]
CHECK = {"mandatory": bool, "history": bool, "reason": str}
SHAPES = {
    "profile": {
        "schema": str, "specification_workflows": TEXTS, "superpowers": bool,
        "testing": {
            "languages": TEXTS, "tools": TEXTS, "capabilities": TEXTS,
            "mutation": {"files": TEXTS, "min_mutants": int, "reviewed": [{"file": str, "original": str, "replacement": str, "as": str, "reason": str, "line": int}]},
            "properties": {"min_examples": int, "required": TEXTS},
            "browser": {"browsers": TEXTS, "min_tests": int, "excluded": [{"test": str, "reason": str}]},
            "containers": {"images": TEXTS, "min_tests": int, "excluded": [{"test": str, "reason": str}]},
            "api": {"schema": str, "start": TEXTS, "ready": str, "startup_seconds": int, "min_cases": int, "max_examples": int,
                    "excluded": [{"operation": str, "check": str, "reason": str}]}},
        "enforcement": {"approvers": TEXTS, "checks": {"static": CHECK, "secrets": CHECK, "policy": CHECK},
                        "exceptions": [{"check": str, "rule": str, "file": str, "line": str, "value": str, "context": str, "reason": str,
                                        "approved_by": str, "approved_on": str, "approval": str}]},
        "supply_chain": {"approvers": TEXTS, "fail_on": TEXTS, "database_max_age_hours": int, "images": TEXTS,
                         "exceptions": [{"id": str, "target": str, "package": str, "version": str, "controls": str, "reason": str,
                                         "approved_by": str, "approved_on": str, "expires": str, "approval": str}],
                         "unassessed": [{"target": str, "reason": str, "approved_by": str, "approved_on": str, "approval": str}]},
        "ai_evaluation": {"capabilities": {"*": str}}},
    "requirements": {"requirements": {"*": {
        "text": str, "description": str, "required_tests": TEXTS, "required_checks": TEXTS, "red_green": bool,
        "allowed_skips": {"*": str}}}},
    "claim": {"requirement": str, "status": str, "statement": str, "evidence": TEXTS, "red_evidence": str, "tests": COUNTS},
    "record": {
        "schema": str, "requirement": str, "command": TEXTS, "exit_code": int, "log": str, "log_sha256": str,
        "tests": (None, {"counts": COUNTS, "outcomes": {"*": str}, "verdict": str, "framework": str, "contradictions": TEXTS}),
        "results": {"format": str, "file": (None, str), "sha256": (None, str)}},
    "statement": {
        "schema": str, "summary": str, "artifacts": TEXTS, "capabilities": TEXTS, "assumptions": TEXTS, "actions": TEXTS,
        "claims": [{"requirement": str, "status": str, "evidence": TEXTS, "red_evidence": str}], "disclosed": [{"requirement": str, "status": str}],
        "commands": [{"command": str, "exit_code": int, "evidence": str, "tests": COUNTS}], "observed": [{"text": str, "evidence": str}]},
    "facts": {"schema": str, "languages": TEXTS, "git_repository": bool, "results": {"*": str}},
}


class Refused(ValueError):
    """kind is one of the words above. The text names the place, never the content."""

    def __init__(self, kind, text):
        super().__init__(f"{kind}: {text}")
        self.kind, self.text = kind, text


def read_bounded(path, limit=MAX_BYTES):
    """At most limit bytes of a regular file. A link, a pipe or a file that keeps growing is refused."""
    try:
        handle = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
    except OSError as exc:
        raise Refused("size", f"cannot be read as a regular file ({type(exc).__name__})") from None
    if not stat.S_ISREG(os.fstat(handle).st_mode):
        os.close(handle)
        raise Refused("size", "not a regular file")
    with open(handle, "rb") as file:
        data = file.read(limit + 1)
    if len(data) > limit:
        raise Refused("size", f"more than {limit} bytes")
    return data


def measure(data):
    """Refuse too much nesting or too many values. One pass, no recursion, no copy."""
    depth, values, quoted, escaped = 0, 1, False, False
    for byte in data:
        if quoted:
            if escaped:
                escaped = False
            elif byte == 0x5C:  # backslash
                escaped = True
            elif byte == 0x22:  # quotation mark
                quoted = False
        elif byte == 0x22:
            quoted = True
        elif byte in b"[{":
            depth, values = depth + 1, values + 1
            if depth > MAX_DEPTH:
                raise Refused("depth", f"nested deeper than {MAX_DEPTH}")
        elif byte in b"]}":
            depth -= 1
        elif byte == 0x2C:  # comma
            values += 1
        if values > MAX_VALUES:
            raise Refused("values", f"more than {MAX_VALUES} values")


def integer(text):
    if len(text) > MAX_DIGITS or abs(int(text)) > MAX_INTEGER:
        raise Refused("number", "an integer that a 64-bit float cannot hold exactly")
    return int(text)


def real(text):
    if len(text) > MAX_DIGITS:
        raise Refused("number", f"a number of more than {MAX_DIGITS} characters")
    value = float(text)
    if not math.isfinite(value) or value == 0 and re.search("[1-9]", re.split("[eE]", text)[0]):
        raise Refused("number", "a number outside the range of a 64-bit float")
    return value


def constant(_):
    raise Refused("number", "NaN or Infinity")


def pairs(entries):
    result = {}
    for name, value in entries:
        if len(name) > MAX_NAME:
            raise Refused("values", f"a name of more than {MAX_NAME} characters")
        if name in result:
            raise Refused("malformed", "a name is given twice in one object")
        result[name] = value
    return result


def parse(data):
    """The value of a JSON document, or Refused."""
    if len(data) > MAX_BYTES:
        raise Refused("size", f"more than {MAX_BYTES} bytes")
    measure(data)
    try:
        value = json.loads(data.decode("utf-8"), object_pairs_hook=pairs, parse_int=integer, parse_float=real, parse_constant=constant)
        json.dumps(value, ensure_ascii=False).encode("utf-8")  # fails on half a surrogate pair
    except Refused:
        raise
    except (ValueError, RecursionError) as exc:
        raise Refused("malformed", f"not usable JSON ({type(exc).__name__})") from None
    return value


def fits(value, shape):
    """The place of the first value of another type, or None."""
    if isinstance(shape, tuple):
        return None if any(fits(value, one) is None for one in shape) else ""
    if shape is None or isinstance(shape, type):
        return None if type(value) is (type(None) if shape is None else shape) else ""  # True is no number here
    if type(value) is not type(shape):
        return ""
    if isinstance(shape, list):
        return next((f"[{n}]{place}" for n, entry in enumerate(value) if (place := fits(entry, shape[0])) is not None), None)
    for name, entry in value.items():
        wanted = shape.get(name, shape.get("*"))
        if wanted is not None and (place := fits(entry, wanted)) is not None:
            return f".{name if name in shape else '*'}{place}"
    return None


def check_types(value, kind):
    place = fits(value, SHAPES[kind])
    if place is not None:
        raise Refused("type", f"a value of the wrong type at {kind}{place}")


def unknown_fields(value, shape, place=""):
    """The full path of every field that the shape does not have."""
    if isinstance(shape, list) and isinstance(value, list):
        return [name for n, entry in enumerate(value) for name in unknown_fields(entry, shape[0], f"{place}[{n}]")]
    if not isinstance(shape, dict) or not isinstance(value, dict) or "*" in shape:
        return []
    return [path for name, entry in value.items() for path in
            (unknown_fields(entry, shape[name], f"{place}.{name}".lstrip(".")) if name in shape else [f"{place}.{name}".lstrip(".")])]


def profile_problems(profile):
    """Why uag-profile.json is unusable whatever is read from it: unknown fields, with their path, wrong types, and a selection of nothing."""
    unknown = [ascii(name[:200])[1:-1] for name in unknown_fields(profile, SHAPES["profile"])]
    found = [f"unknown field {name}" if "." in name else f"'{name}' is not a section" for name in unknown[:10]]
    place = fits(profile, SHAPES["profile"])
    if place is not None:
        return [*found, f"type: a value of the wrong type at profile{place}"]
    if "testing" in profile and not profile["testing"].get("languages") and not profile["testing"].get("tools"):
        found.append("'testing' selects nothing; name a language or a tool, or leave the section out")
    return found


def read(path, kind):
    """(bytes, value) of one document. The bytes are exactly those that were checked."""
    data = read_bounded(path)
    value = parse(data)
    check_types(value, kind)
    return data, value


def mentions(path, text):
    """Whether a file of any size holds text. Reads it in pieces."""
    wanted, rest = text.encode(), b""
    with open(path, "rb") as file:
        while piece := file.read(65536):
            if wanted in rest + piece:
                return True
            rest = piece[-len(wanted):]
    return False


def read_record(path):
    """As read, for a file in records/; None for another file there, such as a tool's own report.

    Reports may be large and hold any number. One that is refused is left out only if it does not even
    mention the schema of a record; it then never reaches Conftest."""
    try:
        data = read_bounded(path)
        value = parse(data)
    except Refused as exc:
        if exc.kind != "malformed" and not mentions(path, RECORD):
            return None
        raise
    if not isinstance(value, dict) or not str(value.get("schema", "")).startswith(RECORD):
        return None
    check_types(value, "record")
    return data, value
