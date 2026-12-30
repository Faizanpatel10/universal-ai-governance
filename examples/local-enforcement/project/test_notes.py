import os
import tempfile
import unittest

import notes


class NoteTests(unittest.TestCase):
    def setUp(self):
        self.store = notes.open_store()
        self.addCleanup(self.store.close)

    def test_NOTE_1_an_author_is_data_and_never_part_of_the_query(self):
        notes.add_note(self.store, "ada", "first")
        notes.add_note(self.store, "bob", "second")
        self.assertEqual(notes.notes_by(self.store, "ada"), ["first"])
        self.assertEqual(notes.notes_by(self.store, "x' OR '1'='1"), [])

    def test_NOTE_1_an_empty_note_is_refused(self):
        with self.assertRaises(ValueError):
            notes.add_note(self.store, "ada", "  ")

    def test_NOTE_1_notes_are_imported_from_json(self):
        self.assertEqual(notes.import_notes(self.store, '[{"author": "ada", "body": "third"}]'), 1)
        self.assertEqual(notes.notes_by(self.store, "ada"), ["third"])

    def test_NOTE_1_a_file_name_is_never_read_as_a_command(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "a; touch b")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write("one\ntwo\n")
            self.assertEqual(notes.line_count(path), 2)
            self.assertEqual(os.listdir(folder), ["a; touch b"])


if __name__ == "__main__":
    unittest.main()
