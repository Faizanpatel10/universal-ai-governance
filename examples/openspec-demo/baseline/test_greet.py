"""Tests of the existing greeting behaviour."""
import unittest

from greet import greet


class ExistingGreetingTests(unittest.TestCase):
    def test_greets_by_name(self):
        self.assertEqual(greet("Ada"), "Hello, Ada!")


if __name__ == "__main__":
    unittest.main()
