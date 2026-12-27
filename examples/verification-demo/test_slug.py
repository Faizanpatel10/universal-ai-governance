import unittest

from slug import slugify


class SlugifyTests(unittest.TestCase):
    def test_lowercases_words(self):
        self.assertEqual(slugify("Hello World"), "hello-world")

    def test_collapses_separators(self):
        self.assertEqual(slugify("a  --  b__c"), "a-b-c")

    def test_strips_edge_hyphens(self):
        self.assertEqual(slugify("  -Release 2.0!- "), "release-2-0")

    def test_only_separators(self):
        self.assertEqual(slugify("!!! ..."), "")


if __name__ == "__main__":
    unittest.main()
