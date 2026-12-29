import unittest
from unittest.mock import Mock, patch
from gui import AutomationGUI


class GUIControlTests(unittest.TestCase):
    def test_invalid_backup_delay_cannot_start(self):
        gui = AutomationGUI.__new__(AutomationGUI)
        gui.process = None
        gui.interval = Mock()
        gui.interval.get.return_value = "4"
        gui.backup_delay = Mock()
        gui.backup_delay.get.return_value = "0"
        gui.window = Mock()
        with patch("gui.messagebox.showerror") as error, patch("gui.subprocess.Popen") as launch:
            gui.start()
            error.assert_called_once()
            launch.assert_not_called()
    def test_stop_terminates_worker_without_waiting_on_gui_thread(self):
        gui = AutomationGUI.__new__(AutomationGUI)
        gui.process = Mock()
        gui.process.poll.return_value = None
        gui.status = Mock()
        gui.countdown = Mock()
        gui.stop_button = Mock()
        gui.stop()
        gui.process.terminate.assert_called_once()
        gui.process.wait.assert_not_called()
        self.assertTrue(gui.stopping)

    def test_invalid_interval_cannot_launch_automation(self):
        gui = AutomationGUI.__new__(AutomationGUI)
        gui.process = None
        gui.interval = Mock()
        gui.interval.get.return_value = "21"
        gui.window = Mock()
        with patch("gui.messagebox.showerror") as error, patch("gui.subprocess.Popen") as launch:
            gui.start()
            error.assert_called_once()
            launch.assert_not_called()
