import unittest
from unittest.mock import Mock

from tools.test_roblox_click_exit import send_click_exit

POINTS = {"menu": (10, 20), "leave": (30, 40), "confirm": (50, 60)}


class ClickExitScriptTests(unittest.TestCase):
    def test_saved_points_are_clicked_in_order(self):
        mouse, waits = Mock(), []
        self.assertTrue(send_click_exit(mouse, POINTS, foreground=lambda: 42,
                                       window_at=lambda _: 42, sleep=waits.append))
        self.assertEqual([call.args for call in mouse.click.call_args_list], list(POINTS.values()))
        self.assertEqual(waits, [1, 1])

    def test_wrong_window_receives_no_click(self):
        mouse = Mock()
        self.assertFalse(send_click_exit(mouse, POINTS, foreground=lambda: 42,
                                        window_at=lambda _: 99))
        mouse.click.assert_not_called()

    def test_single_menu_step(self):
        mouse = Mock()
        self.assertTrue(send_click_exit(mouse, POINTS, foreground=lambda: 42,
                                       window_at=lambda _: 42, steps=("menu",)))
        mouse.click.assert_called_once_with(10, 20, _pause=False)

    def test_held_click_releases_button_on_interrupt(self):
        mouse = Mock()
        with self.assertRaises(KeyboardInterrupt):
            send_click_exit(mouse, POINTS, foreground=lambda: 42, window_at=lambda _: 42,
                            hold=.15, sleep=Mock(side_effect=KeyboardInterrupt))
        mouse.mouseUp.assert_called_once_with(_pause=False)
