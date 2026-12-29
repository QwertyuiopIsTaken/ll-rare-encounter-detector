import threading
import unittest

from rare_alert import run_alert


class RareAlertTests(unittest.TestCase):
    def simulate(self, movement=None, foreground=None, move_after_escape=False, alarm_error=False):
        now, keys, events = [0.0], [], []
        moved = [False]
        class Mouse:
            def position(self):
                if moved[0] or (movement and movement(now[0])):
                    return (101, 100)
                return (100, 100)
            def press(self, key, **kwargs):
                keys.append((key, now[0]))
                if move_after_escape:
                    moved[0] = True
        failure = threading.Event()
        if alarm_error:
            failure.set()
        def emit(kind, **fields): events.append((kind, fields, now[0]))
        run_alert(Mouse(), lambda: foreground(now[0]) if foreground else 42,
                  emit, alarm=lambda: failure, clock=lambda: now[0],
                  sleep=lambda seconds: now.__setitem__(0, now[0] + seconds))
        return keys, events, now[0]

    def test_exit_starts_after_five_second_alarm_and_ten_more_seconds(self):
        keys, events, _ = self.simulate()
        self.assertEqual([key for key, _ in keys], ["esc", "l", "enter"])
        self.assertAlmostEqual(keys[0][1], 15)
        self.assertGreaterEqual(keys[1][1] - keys[0][1], .4 - 1e-8)
        self.assertEqual(events[-1][0], "auto_exit_sent")

    def test_mouse_movement_during_beeps_cancels_even_if_mouse_returns(self):
        keys, events, ended = self.simulate(movement=lambda t: 2 <= t < 3)
        self.assertEqual(keys, [])
        self.assertTrue(any(event[0] == "auto_exit_cancelled" for event in events))
        self.assertGreaterEqual(ended, 5)

    def test_mouse_movement_during_additional_ten_seconds_cancels(self):
        keys, _, _ = self.simulate(movement=lambda t: t >= 12)
        self.assertEqual(keys, [])

    def test_other_application_never_receives_keys(self):
        keys, events, _ = self.simulate(foreground=lambda t: None)
        self.assertEqual(keys, [])
        self.assertEqual(events[-1][1]["reason"], "Roblox is not focused")

    def test_switching_focus_during_countdown_cancels(self):
        keys, _, _ = self.simulate(foreground=lambda t: 42 if t < 12 else None)
        self.assertEqual(keys, [])

    def test_movement_after_escape_cancels_remaining_keys(self):
        keys, _, _ = self.simulate(move_after_escape=True)
        self.assertEqual([key for key, _ in keys], ["esc"])

    def test_failed_alarm_never_exits_unattended(self):
        keys, _, _ = self.simulate(alarm_error=True)
        self.assertEqual(keys, [])
