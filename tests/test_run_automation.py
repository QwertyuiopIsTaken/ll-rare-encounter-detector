import unittest
from run_automation import validate_interval, validate_backup_delay, CursorMotion


class IntervalTests(unittest.TestCase):
    def test_backup_delay_bounds(self):
        for value in (1, 8, "12.5", 60):
            self.assertEqual(validate_backup_delay(value), float(value))
        for value in (0, -1, 60.1, "bad", float("inf"), float("nan")):
            with self.assertRaises(ValueError):
                validate_backup_delay(value)
    def test_cursor_moves_in_steps_then_hovers_and_can_cancel_without_input(self):
        class Mouse:
            def __init__(self): self.point, self.moves = (0, 0), []
            def position(self): return self.point
            def moveTo(self, x, y, **kwargs):
                self.point = (x, y)
                self.moves.append(self.point)
        mouse, motion = Mouse(), CursorMotion()
        self.assertFalse(motion.tick(mouse, (100, 200), 10, 9))
        self.assertEqual(mouse.moves, [])
        self.assertFalse(motion.tick(mouse, (100, 200), 10, 9.2))
        self.assertFalse(motion.tick(mouse, (100, 200), 10, 9.4))
        self.assertTrue(0 < mouse.point[0] < 100)
        self.assertFalse(motion.tick(mouse, (100, 200), 10, 9.8))
        self.assertTrue(motion.tick(mouse, (100, 200), 10, 10))
        self.assertEqual(mouse.point, (100, 200))
        motion.reset()
        count = len(mouse.moves)
        self.assertFalse(motion.tick(mouse, (100, 200), None, 11))
        self.assertEqual(len(mouse.moves), count)

    def test_delay_bounds_and_strings(self):
        for value in (4, 5, 20, "20"):
            self.assertEqual(validate_interval(value), float(value))

    def test_invalid_delay_is_rejected(self):
        for value in (0, -1, 3.99, 20.01, float("nan"), float("inf"), "not a number"):
            with self.assertRaises(ValueError):
                validate_interval(value)
