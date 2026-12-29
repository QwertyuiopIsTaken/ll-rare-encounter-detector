import threading
import unittest
from encounter_detector.rare_alert import run_alert
from encounter_detector.alarm_audio import AlarmSettings


class RareAlertTests(unittest.TestCase):
    def simulate(self, movement=None, foreground=None, alarm_error=False,
                 exit_position=(1900, 10), point_window=42, settings=None):
        now, clicks, events = [0.0], [], []
        class Mouse:
            def position(self):
                return (101, 100) if movement and movement(now[0]) else (100, 100)
            def click(self, x, y, **kwargs): clicks.append(((x, y), now[0]))
            def press(self, *args, **kwargs): raise AssertionError("No keyboard exit allowed")
        failure = threading.Event()
        if alarm_error: failure.set()
        def emit(kind, **fields): events.append((kind, fields, now[0]))
        run_alert(Mouse(), lambda: foreground(now[0]) if foreground else 42, emit,
                  alarm=lambda: failure, clock=lambda: now[0],
                  sleep=lambda seconds: now.__setitem__(0, now[0] + seconds),
                  exit_position=exit_position, window_at=lambda _: point_window, alarm_settings=settings)
        return clicks, events, now[0]

    def test_close_click_after_five_second_alarm_and_ten_more_seconds(self):
        clicks, events, _ = self.simulate()
        self.assertEqual(len(clicks), 1)
        self.assertEqual(clicks[0][0], (1900, 10))
        self.assertAlmostEqual(clicks[0][1], 15)
        self.assertEqual(events[-1][0], "auto_exit_clicked")

    def test_custom_alarm_and_total_close_duration(self):
        clicks, events, _ = self.simulate(settings=AlarmSettings(7, 12, 50))
        self.assertAlmostEqual(clicks[0][1], 12)
        self.assertEqual(events[0][1]["beep_seconds"], 7)
        self.assertEqual(events[0][1]["exit_after_seconds"], 12)

    def test_cancelled_custom_alarm_finishes_its_duration(self):
        clicks, _, ended = self.simulate(movement=lambda t: t >= 2, settings=AlarmSettings(7, 12))
        self.assertEqual(clicks, [])
        self.assertGreaterEqual(ended, 7)
        self.assertLess(ended, 7.1)

    def test_equal_minimum_durations(self):
        clicks, _, _ = self.simulate(settings=AlarmSettings(5, 5))
        self.assertAlmostEqual(clicks[0][1], 5)

    def test_movement_during_beeps_cancels_even_if_mouse_returns(self):
        clicks, events, ended = self.simulate(movement=lambda t: 2 <= t < 3)
        self.assertEqual(clicks, [])
        self.assertTrue(any(event[0] == "auto_exit_cancelled" for event in events))
        self.assertGreaterEqual(ended, 5)

    def test_movement_during_ten_second_wait_cancels(self):
        self.assertEqual(self.simulate(movement=lambda t: t >= 12)[0], [])

    def test_other_application_never_receives_click(self):
        self.assertEqual(self.simulate(foreground=lambda t: None)[0], [])

    def test_focus_change_during_countdown_cancels(self):
        self.assertEqual(self.simulate(foreground=lambda t: 42 if t < 12 else None)[0], [])

    def test_obscured_or_moved_close_target_is_not_clicked(self):
        clicks, events, _ = self.simulate(point_window=99)
        self.assertEqual(clicks, [])
        self.assertIn("obscured", events[-1][1]["reason"])

    def test_no_selected_target_is_alarm_only(self):
        clicks, events, _ = self.simulate(exit_position=None)
        self.assertEqual(clicks, [])
        self.assertIn("alarm only", events[-1][1]["reason"])

    def test_failed_alarm_never_exits_unattended(self):
        self.assertEqual(self.simulate(alarm_error=True)[0], [])

    def test_roblox_can_be_focused_after_alarm_begins(self):
        clicks, _, _ = self.simulate(foreground=lambda t: None if t < 1 else 42)
        self.assertEqual(len(clicks), 1)

    def test_invalid_target_cancels_without_click(self):
        clicks, events, _ = self.simulate(exit_position=(1,))
        self.assertEqual(clicks, [])
        self.assertEqual(events[-1][1]["reason"], "Invalid window-close location")
