import json
import unittest
import numpy as np
from run_automation import FixedClickPolicy, validate_interval


class FixedClickPolicyTests(unittest.TestCase):
    def test_waits_and_repeats_at_interval(self):
        policy = FixedClickPolicy((10, 20))
        self.assertFalse(policy.ready(0, True))
        self.assertFalse(policy.ready(2, True))
        self.assertTrue(policy.ready(2.5, True))
        policy.mark_clicked(2.5)
        self.assertFalse(policy.ready(3, True))
        self.assertTrue(policy.ready(5, True))

    def test_positive_or_capture_problem_restarts_listening_delay(self):
        policy = FixedClickPolicy((10, 20))
        policy.ready(0, True)
        self.assertFalse(policy.ready(3, False))
        self.assertFalse(policy.ready(4, True))
        self.assertFalse(policy.ready(6, True))
        self.assertTrue(policy.ready(6.5, True))

    def test_numpy_coordinates_can_be_logged(self):
        policy = FixedClickPolicy((np.int64(100), np.int64(200)))
        self.assertEqual(json.loads(json.dumps({"position": policy.position})),
                         {"position": [100, 200]})
        self.assertTrue(all(type(value) is int for value in policy.position))

    def test_invalid_interval_is_rejected(self):
        for value in (0, -1, 0.1, 5.01, float("nan"), float("inf")):
            with self.assertRaises(ValueError):
                FixedClickPolicy((10, 20), value)

    def test_maximum_interval_includes_polling_margin(self):
        policy = FixedClickPolicy((10, 20), 5)
        self.assertEqual(validate_interval("5"), 5)
        self.assertFalse(policy.ready(0, True))
        self.assertTrue(policy.ready(4.8, True))

    def test_late_click_is_discarded_and_never_caught_up(self):
        policy = FixedClickPolicy((10, 20), 2.5)
        policy.ready(0, True)
        self.assertFalse(policy.ready(4, True))
        self.assertFalse(policy.ready(4.1, True))
        self.assertTrue(policy.ready(6.5, True))
        capped = FixedClickPolicy((10, 20), 5)
        capped.ready(0, True)
        self.assertFalse(capped.ready(5.01, True))
