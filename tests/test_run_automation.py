import unittest
from encounter_detector.run_automation import validate_interval, validate_backup_delay


class IntervalTests(unittest.TestCase):
    def test_backup_delay_bounds(self):
        for value in (1, 8, "12.5", 60):
            self.assertEqual(validate_backup_delay(value), float(value))
        for value in (0, -1, 60.1, "bad", float("inf"), float("nan")):
            with self.assertRaises(ValueError):
                validate_backup_delay(value)
    def test_delay_bounds_and_strings(self):
        for value in (4, 5, 20, "20"):
            self.assertEqual(validate_interval(value), float(value))

    def test_invalid_delay_is_rejected(self):
        for value in (0, -1, 3.99, 20.01, float("nan"), float("inf"), "not a number"):
            with self.assertRaises(ValueError):
                validate_interval(value)
