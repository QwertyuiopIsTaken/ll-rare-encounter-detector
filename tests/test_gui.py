import unittest
import threading
from unittest.mock import Mock, patch
from encounter_detector.gui import AutomationGUI


class GUIControlTests(unittest.TestCase):
    def preview_gui(self):
        gui = AutomationGUI.__new__(AutomationGUI)
        gui.process = gui.preview_stop = None
        gui.window, gui.test_alarm_button, gui.start_button, gui.preview_status = Mock(), Mock(), Mock(), Mock()
        gui.settings = Mock(return_value={"alarm_seconds": "7", "close_delay": "12", "alarm_volume": "35"})
        return gui

    def test_preview_uses_current_settings_without_automation_or_close(self):
        gui = self.preview_gui()
        failed = threading.Event()
        with patch("encounter_detector.gui.start_alarm", return_value=failed) as play, patch("encounter_detector.gui.subprocess.Popen") as launch:
            gui.test_alarm()
            config = play.call_args.args[0]
            self.assertEqual((config.alarm_seconds, config.volume_percent), (7, 35))
            launch.assert_not_called()
            gui.start()
            launch.assert_not_called()
            stop, done = play.call_args.kwargs['stop'], play.call_args.kwargs['done']
            gui.test_alarm()
            self.assertTrue(stop.is_set())
            play.assert_called_once()
            done.set()
            gui.poll_alarm_preview(stop, done, failed)
            self.assertIsNone(gui.preview_stop)
            gui.preview_status.set.assert_called_with("Preview stopped.")

    def test_invalid_preview_settings_and_playback_failure(self):
        gui = self.preview_gui()
        gui.settings.return_value['alarm_volume'] = '101'
        with patch("encounter_detector.gui.start_alarm") as play, patch("encounter_detector.gui.messagebox.showerror") as error:
            gui.test_alarm()
            error.assert_called_once()
            play.assert_not_called()
        stop, done, failed = threading.Event(), threading.Event(), threading.Event()
        done.set()
        failed.set()
        gui.poll_alarm_preview(stop, done, failed)
        self.assertIn("Playback failed", gui.preview_status.set.call_args.args[0])

    def test_invalid_backup_delay_cannot_start(self):
        gui = AutomationGUI.__new__(AutomationGUI)
        gui.process = None
        gui.interval = Mock()
        gui.interval.get.return_value = "4"
        gui.backup_delay = Mock()
        gui.backup_delay.get.return_value = "0"
        gui.window = Mock()
        with patch("encounter_detector.gui.messagebox.showerror") as error, patch("encounter_detector.gui.subprocess.Popen") as launch:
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
        with patch("encounter_detector.gui.messagebox.showerror") as error, patch("encounter_detector.gui.subprocess.Popen") as launch:
            gui.start()
            error.assert_called_once()
            launch.assert_not_called()
