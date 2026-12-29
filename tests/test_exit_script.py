import unittest
from unittest.mock import Mock

from tools.test_roblox_exit import send_exit


class ExitScriptTests(unittest.TestCase):
    def test_order_hold_and_gaps(self):
        mouse, sleeps = Mock(), []
        self.assertTrue(send_exit(mouse, foreground=lambda: 42, sleep=sleeps.append))
        self.assertEqual([call.args[0] for call in mouse.keyDown.call_args_list], ["esc", "l", "enter"])
        self.assertEqual([call.args[0] for call in mouse.keyUp.call_args_list], ["esc", "l", "enter"])
        self.assertEqual(sleeps, [.15, 1, .15, 1, .15])

    def test_no_keys_to_another_app(self):
        mouse = Mock()
        self.assertFalse(send_exit(mouse, foreground=lambda: None))
        mouse.keyDown.assert_not_called()

    def test_key_is_released_on_interruption(self):
        mouse = Mock()
        with self.assertRaises(KeyboardInterrupt):
            send_exit(mouse, foreground=lambda: 42, sleep=Mock(side_effect=KeyboardInterrupt))
        mouse.keyUp.assert_called_once_with("esc", _pause=False)

    def test_focus_change_cancels_remaining_keys(self):
        mouse = Mock()
        foreground = Mock(side_effect=[42, 42, None])
        self.assertFalse(send_exit(mouse, foreground=foreground, sleep=lambda _: None))
        self.assertEqual(mouse.keyDown.call_count, 1)
