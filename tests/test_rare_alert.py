import threading
import unittest
from rare_alert import run_alert


class RareAlertTests(unittest.TestCase):
    def simulate(self, movement=None, foreground=None, alarm_error=False,
                 exit_positions={"menu": (20, 20), "leave": (400, 500), "confirm": (700, 600)}, point_window=42):
        now, clicks, events = [0.0], [], []
        class Mouse:
            point = (100, 100)
            def position(self):
                return (self.point[0] + 1, self.point[1]) if movement and movement(now[0]) else self.point
            def click(self, x, y, **kwargs):
                clicks.append(((x, y), now[0]))
                self.point = (x, y)
            def press(self, *args, **kwargs): raise AssertionError("No keyboard exit allowed")
        failure = threading.Event()
        if alarm_error: failure.set()
        def emit(kind, **fields): events.append((kind, fields, now[0]))
        run_alert(Mouse(), lambda: foreground(now[0]) if foreground else 42, emit,
                  alarm=lambda: failure, clock=lambda: now[0],
                  sleep=lambda seconds: now.__setitem__(0, now[0] + seconds),
                  exit_positions=exit_positions, window_at=lambda point: point_window(point) if callable(point_window) else point_window)
        return clicks, events, now[0]

    def test_close_click_after_five_second_alarm_and_ten_more_seconds(self):
        clicks, events, _ = self.simulate()
        self.assertEqual([point for point, _ in clicks], [(20, 20), (400, 500), (700, 600)])
        self.assertAlmostEqual(clicks[0][1], 15)
        self.assertEqual(events[-1][0], "auto_exit_complete")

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
        clicks, events, _ = self.simulate(exit_positions=None)
        self.assertEqual(clicks, [])
        self.assertIn("alarm only", events[-1][1]["reason"])

    def test_failed_alarm_never_exits_unattended(self):
        self.assertEqual(self.simulate(alarm_error=True)[0], [])

    def test_roblox_can_be_focused_after_alarm_begins(self):
        clicks, _, _ = self.simulate(foreground=lambda t: None if t < 1 else 42)
        self.assertEqual(len(clicks), 3)

    def test_invalid_target_cancels_without_click(self):
        clicks, events, _ = self.simulate(exit_positions={"menu": (1,), "leave": (2, 3), "confirm": (4, 5)})
        self.assertEqual(clicks, [])
        self.assertEqual(events[-1][1]["reason"], "Invalid exit locations")

    def test_partial_setup_cannot_execute_even_first_step(self):
        clicks, _, _ = self.simulate(exit_positions={"menu": (20, 20)})
        self.assertEqual(clicks, [])

    def test_mouse_movement_between_steps_cancels_remaining_clicks(self):
        clicks, _, _ = self.simulate(movement=lambda t: t >= 15.5)
        self.assertEqual(len(clicks), 1)

    def test_focus_change_between_steps_cancels_remaining_clicks(self):
        clicks, _, _ = self.simulate(foreground=lambda t: 42 if t < 15.5 else None)
        self.assertEqual(len(clicks), 1)

    def test_covered_second_button_is_not_clicked(self):
        clicks, _, _ = self.simulate(point_window=lambda point: 99 if point == (400, 500) else 42)
        self.assertEqual(len(clicks), 1)

    def test_menu_render_waits_are_one_second(self):
        clicks, _, _ = self.simulate()
        self.assertAlmostEqual(clicks[1][1] - clicks[0][1], 1)
        self.assertAlmostEqual(clicks[2][1] - clicks[1][1], 1)
