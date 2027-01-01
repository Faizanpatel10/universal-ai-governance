"""The limits on documents before Conftest reads them: what is refused, at what cost, and what still works."""
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import safe_documents as sd  # noqa: E402


class Case(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "a.json"

    def refused(self, kind, action, *args):
        with self.assertRaises(sd.Refused) as caught:
            action(*args)
        self.assertEqual(caught.exception.kind, kind)


class ParseTests(Case):
    def test_numbers_a_float_cannot_hold_are_refused(self):
        for text in ("1e999", "-1e999", "1" + "0" * 30 + "e300", "1e-999", "NaN", "Infinity", "-Infinity", "9007199254740992",
                     "9" * 400, "0." + "1" * 50, "9" * 1000000):
            with self.subTest(text=text[:20]):
                self.refused("number", sd.parse, f'{{"a": [{text}]}}'.encode())

    def test_ordinary_numbers_are_kept(self):
        self.assertEqual(sd.parse(b"[0, -1, 9007199254740991, 1.5, 0.0, 0e5, 1e300]"), [0, -1, 9007199254740991, 1.5, 0.0, 0.0, 1e300])

    def test_nesting_is_limited_and_brackets_in_text_do_not_count(self):
        for opened, closed in (("[", "]"), ('{"a":', "}")):
            sd.parse((opened * sd.MAX_DEPTH + "1" + closed * sd.MAX_DEPTH).encode())
            self.refused("depth", sd.parse, (opened * (sd.MAX_DEPTH + 1) + "1" + closed * (sd.MAX_DEPTH + 1)).encode())
        self.assertEqual(sd.parse(json.dumps(["[" * 100 + '\\"' + "{" * 100]).encode()), ["[" * 100 + '\\"' + "{" * 100])

    def test_the_number_of_values_and_the_length_of_names_are_limited(self):
        self.assertEqual(len(sd.parse(b"[" + b"1," * (sd.MAX_VALUES - 3) + b"1]")), sd.MAX_VALUES - 2)
        self.refused("values", sd.parse, b"[" + b"1," * sd.MAX_VALUES + b"1]")
        self.refused("values", sd.parse, json.dumps({"k" * (sd.MAX_NAME + 1): 1}).encode())

    def test_what_two_parsers_could_read_differently_is_refused(self):
        for data in (b'{"a": 1, "a": 2}', b'"\\ud800"', b'"\xff"', b"\xef\xbb\xbf{}", b"{} {}", b"", b"{'a': 1}", b"[1,]", b'"a\nb"'):
            with self.subTest(data=data):
                self.refused("malformed", sd.parse, data)

    def test_the_largest_hostile_documents_are_judged_quickly(self):
        size = sd.MAX_BYTES
        for name, data in {"the advisory's trigger": b'{"' + b"k" * 100000 + b'":[' + b",".join([b"1e999"] * 100000) + b"]}",
                           "brackets": b"[" * size, "quotes": b'"' * size, "escapes": b'"' + b'\\"' * (size // 2 - 1),
                           "digits": b"1" * size, "minus signs": b"-" * size}.items():
            with self.subTest(name=name):
                started = time.process_time()
                with self.assertRaises(sd.Refused):
                    sd.parse(data)
                self.assertLess(time.process_time() - started, 5)


class ReadTests(Case):
    def test_size_is_limited_while_reading_and_only_regular_files_are_read(self):
        self.path.write_bytes(b" " * sd.MAX_BYTES)
        self.assertEqual(len(sd.read_bounded(self.path)), sd.MAX_BYTES)
        self.path.write_bytes(b" " * (sd.MAX_BYTES + 1))
        self.refused("size", sd.read_bounded, self.path)
        link, pipe = self.path.with_name("link"), self.path.with_name("pipe")
        link.symlink_to(self.path.with_name("small"))
        link.resolve().write_text("{}")
        os.mkfifo(pipe)
        for path in (link, pipe, Path("/dev/zero"), self.path.parent, self.path.with_name("none")):
            with self.subTest(path=path.name):
                self.refused("size", sd.read_bounded, path)

    def test_the_returned_bytes_are_the_file_s_own(self):
        data = b'{ "status" :"complete",\n "evidence": [ ] }'
        self.path.write_bytes(data)
        self.assertEqual(sd.read(self.path, "claim"), (data, {"status": "complete", "evidence": []}))

    def test_a_record_is_told_from_a_report_beside_it(self):
        for text, expected in (('{"schema": "uag-completion-evidence/1"}', True), ('{"schema": "x"}', False), ("[1]", False),
                               ('{"n": 1e999}', False), (" " * (sd.MAX_BYTES + 1), False)):
            with self.subTest(text=text[:30]):
                self.path.write_text(text)
                self.assertEqual(sd.read_record(self.path) is not None, expected)
        for kind, text in (("number", '{"schema": "uag-completion-evidence/1", "n": 1e999}'), ("malformed", "{"),
                           ("size", " " * (sd.MAX_BYTES + 60000) + '{"schema": "uag-completion-evidence/1"}')):
            with self.subTest(kind=kind):
                self.path.write_text(text)
                self.refused(kind, sd.read_record, self.path)


class TypeTests(Case):
    def test_a_known_field_of_another_type_is_refused_with_its_place(self):
        for kind, value, place in (("profile", {"superpowers": "yes"}, "profile.superpowers"), ("profile", [], "at profile"),
                                   ("profile", {"enforcement": {"checks": {"static": {"mandatory": "no"}}}}, "checks.static.mandatory"),
                                   ("requirements", {"requirements": {"R": {"required_tests": "t"}}}, "required_tests"),
                                   ("claim", {"evidence": [1]}, "claim.evidence[0]"), ("claim", {"tests": {"failed": "0"}}, "claim.tests.*"),
                                   ("record", {"exit_code": False}, "record.exit_code"), ("record", {"tests": {"counts": {"ran": "4"}}}, "record.tests"),
                                   ("facts", {"git_repository": 1}, "facts.git_repository")):
            with self.subTest(kind=kind, value=value):
                with self.assertRaises(sd.Refused) as caught:
                    sd.check_types(value, kind)
                self.assertEqual(caught.exception.kind, "type")
                self.assertIn(place, str(caught.exception))

    def test_missing_and_unknown_fields_are_left_to_the_policies(self):
        for kind in sd.SHAPES:
            sd.check_types({}, kind)
            sd.check_types({"something else": [1, {"a": None}]}, kind)

    def test_every_document_in_this_repository_is_accepted(self):
        seen = set()
        for path in [ROOT / "uag-profile.json", *ROOT.glob("examples/**/*.json")]:
            kind = {"uag-profile.json": "profile", "requirements.json": "requirements"}.get(path.name) or {"claims": "claim", "records": "record"}.get(path.parent.name)
            if kind and "node_modules" not in path.parts:
                with self.subTest(path=path.relative_to(ROOT)):
                    if (sd.read_record(path) if kind == "record" else sd.read(path, kind)) is not None:
                        seen.add(kind)
        self.assertEqual(seen, {"profile", "requirements", "claim", "record"})


if __name__ == "__main__":
    unittest.main()
