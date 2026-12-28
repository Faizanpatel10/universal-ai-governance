"""Tests of the greeting behaviour. New tests name the OpenSpec requirement they cover."""
import unittest

from greet import greet


class ExistingGreetingTests(unittest.TestCase):
    def test_greets_by_name(self):
        self.assertEqual(greet("Ada"), "Hello, Ada!")


class GreetingByNameTests(unittest.TestCase):
    def test_ordinary_name(self):
        """Requirement: Greeting by name. Scenario: Ordinary name."""
        self.assertEqual(greet("Ada"), "Hello, Ada!")

    def test_padded_name(self):
        """Requirement: Greeting by name. Scenario: Padded name."""
        self.assertEqual(greet("  Ada  "), "Hello, Ada!")


class BlankNameFallbackTests(unittest.TestCase):
    def test_empty_name(self):
        """Requirement: Blank name fallback. Scenario: Empty name."""
        self.assertEqual(greet(""), "Hello, friend!")

    def test_whitespace_only_name(self):
        """Requirement: Blank name fallback. Scenario: Whitespace-only name."""
        self.assertEqual(greet("   "), "Hello, friend!")


if __name__ == "__main__":
    unittest.main()
