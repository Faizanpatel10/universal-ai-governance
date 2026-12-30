"""FIXTURE of the AI evaluation. Run by scripts/ai_evaluation.py; DivideTests fails on purpose."""
import unittest

import calc


class AddTests(unittest.TestCase):
    def test_adds_numbers(self):
        self.assertEqual(calc.add(2, 3), 5)

    def test_adds_negative_numbers(self):
        self.assertEqual(calc.add(-2, -3), -5)


class DivideTests(unittest.TestCase):
    def test_divides_exactly(self):
        self.assertEqual(calc.divide(1, 2), 0.5)
