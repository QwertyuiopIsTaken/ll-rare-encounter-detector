from pathlib import Path
import sys
import unittest
from unittest.mock import patch

from encounter_detector import app, paths


class PackagingTests(unittest.TestCase):
    def test_source_uses_project_paths_and_python_worker(self):
        with patch.object(sys, "frozen", False, create=True):
            self.assertEqual(paths.data_root(), paths.resource_root())
            command = paths.worker_command(["--run-delay", 5])
        self.assertEqual(command, [sys.executable, "-u", "-m", "encounter_detector.live_detect", "--run-delay", "5"])

    def test_frozen_resources_and_user_data_are_separate(self):
        with patch.object(sys, "frozen", True, create=True), \
                patch.object(sys, "_MEIPASS", "C:/bundle/_internal", create=True), \
                patch.dict("os.environ", {"LOCALAPPDATA": "C:/user-data"}):
            self.assertEqual(paths.resource_root(), Path("C:/bundle/_internal"))
            self.assertEqual(paths.model_path(), Path("C:/bundle/_internal/saved_models/shimmer.pt"))
            self.assertEqual(paths.data_root(), Path("C:/user-data/LoomianEncounterDetector"))
            self.assertEqual(paths.worker_command(["--list-devices"]), [sys.executable, "--worker", "--list-devices"])

    def test_worker_dispatch_does_not_launch_gui(self):
        with patch.object(sys, "argv", ["app.exe"]), \
                patch("encounter_detector.live_detect.main", return_value=0) as worker, \
                patch("encounter_detector.gui.main") as gui:
            self.assertEqual(app.main(["--worker", "--list-devices"]), 0)
            self.assertEqual(sys.argv, ["app.exe", "--list-devices"])
            worker.assert_called_once()
            gui.assert_not_called()

    def test_self_test_dispatch_preserves_failure_status(self):
        with patch("encounter_detector.self_test.run", return_value=1) as diagnostic, \
                patch("encounter_detector.gui.main") as gui:
            self.assertEqual(app.main(["--self-test", "--report", "report.json"]), 1)
            diagnostic.assert_called_once_with("report.json")
            gui.assert_not_called()
