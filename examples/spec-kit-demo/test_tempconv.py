"""Tests for specs/001-celsius-converter. Each test names the requirement it covers."""
import unittest

import tempconv


class ToFahrenheitTests(unittest.TestCase):
    def test_reference_points(self):
        """FR-001: F = C x 9/5 + 32 at the freezing and boiling points of water and at -40."""
        for celsius, fahrenheit in ((0, 32.0), (100, 212.0), (-40, -40.0)):
            self.assertAlmostEqual(tempconv.to_fahrenheit(celsius), fahrenheit, delta=1e-9)


class AbsoluteZeroTests(unittest.TestCase):
    def test_absolute_zero_is_accepted(self):
        """FR-002: exactly -273.15 C is valid and converts to -459.67 F."""
        self.assertAlmostEqual(tempconv.to_fahrenheit(-273.15), -459.67, delta=1e-9)

    def test_below_absolute_zero_is_rejected(self):
        """FR-002: a reading below -273.15 C raises ValueError naming the value."""
        with self.assertRaises(ValueError) as raised:
            tempconv.to_fahrenheit(-273.16)
        self.assertIn("-273.16", str(raised.exception))


class ConvertAllTests(unittest.TestCase):
    def test_order_is_kept(self):
        """FR-003: readings are converted in one call and keep their order."""
        self.assertEqual(tempconv.convert_all([100, 0, -40]), [212.0, 32.0, -40.0])

    def test_empty_sequence(self):
        """FR-003: an empty sequence converts to an empty list."""
        self.assertEqual(tempconv.convert_all([]), [])

    def test_one_invalid_reading_rejects_all(self):
        """FR-003: one reading below absolute zero rejects the whole sequence."""
        with self.assertRaises(ValueError):
            tempconv.convert_all([20, -300, 30])


if __name__ == "__main__":
    unittest.main()
