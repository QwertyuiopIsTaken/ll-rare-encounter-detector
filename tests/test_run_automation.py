import unittest
from run_automation import validate_interval


class IntervalTests(unittest.TestCase):
    def test_delay_bounds_and_strings(self):
        for value in (3, 5, 20, "20"):
            self.assertEqual(validate_interval(value), float(value))

    def test_invalid_delay_is_rejected(self):
        for value in (0, -1, 2.99, 20.01, float("nan"), float("inf"), "not a number"):
            with self.assertRaises(ValueError):
                validate_interval(value)
