"""FIXTURE for P3B-AC16: a test that fails on purpose, to show that the gate refuses it. Not to be merged."""
import unittest


class DeliberateFailure(unittest.TestCase):
    def test_fails_on_purpose(self):
        self.assertEqual(1 + 1, 3, "deliberate violation for P3B-AC16")


if __name__ == "__main__":
    unittest.main()
