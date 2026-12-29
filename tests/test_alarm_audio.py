import tempfile
import threading
import builtins
from pathlib import Path
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np
import soundfile as sf

from encounter_detector.alarm_audio import AlarmSettings, apply_volume, audio_chunks, start_alarm


class AlarmAudioTests(unittest.TestCase):
    def test_soundcard_first_import_precedes_worker_com_initialization(self):
        order = []
        original_import = builtins.__import__
        com = Mock()
        com.CoInitializeEx.side_effect = lambda *args: order.append('worker COM') or 0
        device = SimpleNamespace(default_speaker=lambda: None)
        def importing(name, *args, **kwargs):
            if name == 'soundcard':
                # Model SoundCard's first-import failure if COM was initialized
                # already on this thread (the S_FALSE path in its backend).
                self.assertNotIn('worker COM', order)
                order.append('SoundCard import')
                return device
            return original_import(name, *args, **kwargs)
        done = threading.Event()
        with patch('builtins.__import__', side_effect=importing), \
                patch('ctypes.WinDLL', return_value=com), patch('encounter_detector.alarm_audio.threading.Thread') as thread:
            failed = start_alarm(AlarmSettings(), done=done)
            self.assertEqual(order, ['SoundCard import'])
            thread.call_args.kwargs['target']()
        self.assertEqual(order, ['SoundCard import', 'worker COM'])
        self.assertTrue(done.is_set())
        self.assertTrue(failed.is_set())  # No output device in this test.
        com.CoUninitialize.assert_called_once()

    def test_import_failure_completes_preview_without_launching_worker(self):
        original_import = builtins.__import__
        def importing(name, *args, **kwargs):
            if name == 'soundcard':
                raise RuntimeError('audio initialization failed')
            return original_import(name, *args, **kwargs)
        done = threading.Event()
        with patch('builtins.__import__', side_effect=importing), patch('encounter_detector.alarm_audio.threading.Thread') as thread:
            failed = start_alarm(AlarmSettings(), done=done)
        thread.assert_not_called()
        self.assertTrue(failed.is_set())
        self.assertTrue(done.is_set())

    def test_validation_and_legacy_defaults(self):
        self.assertEqual(AlarmSettings.from_settings({}), AlarmSettings())
        AlarmSettings(5, 5, 0).validate()
        for settings in (AlarmSettings(4, 15), AlarmSettings(5, 4), AlarmSettings(10, 9),
                         AlarmSettings(float('nan')), AlarmSettings(5, float('inf')),
                         AlarmSettings(volume_percent=-1), AlarmSettings(volume_percent=101),
                         AlarmSettings(volume_percent=float('nan'))):
            with self.subTest(settings=settings), self.assertRaises(ValueError):
                settings.validate()

    def test_missing_and_unsupported_audio_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'alarm.wav'
            with self.assertRaises(ValueError): AlarmSettings(audio_path=str(path)).validate()
            path.write_text('not audio')
            with self.assertRaises(ValueError): AlarmSettings(audio_path=str(path)).validate()

    def test_gain_is_applied_to_samples(self):
        wave = np.array([-.8, 0, .8], dtype=np.float32)
        np.testing.assert_allclose(apply_volume(wave, 50), wave / 2)
        np.testing.assert_array_equal(apply_volume(wave, 0), np.zeros(3))
        np.testing.assert_array_equal(apply_volume(wave, 100), wave)

    def test_default_beep_exact_duration_and_volume(self):
        full = np.concatenate(list(audio_chunks(AlarmSettings(5.25, 6), sample_rate=8000)))
        half = np.concatenate(list(audio_chunks(AlarmSettings(5.25, 6, 50), sample_rate=8000)))
        self.assertEqual(len(full), 42000)
        self.assertGreater(np.max(np.abs(full)), .3)
        self.assertLessEqual(np.max(np.abs(full)), .35 + 1e-6)
        np.testing.assert_allclose(half, full / 2)

    def test_short_custom_stereo_file_loops_and_long_file_is_truncated(self):
        with tempfile.TemporaryDirectory() as directory:
            for frames in (113, 50000):
                path = Path(directory) / 'custom.wav'
                samples = np.column_stack((np.full(frames, .6), np.full(frames, .2)))
                sf.write(path, samples, 8000, subtype='FLOAT')
                settings = AlarmSettings(5, 5, 50, str(path))
                settings.validate()
                with sf.SoundFile(path) as source:
                    result = np.concatenate(list(audio_chunks(settings, source, source.samplerate)))
                self.assertEqual(len(result), 40000)
                np.testing.assert_allclose(result, .2, atol=1e-6)

    def test_playback_streams_scaled_blocks_without_system_volume_changes(self):
        speaker, player, com = Mock(), Mock(), Mock()
        speaker.player.return_value.__enter__ = Mock(return_value=player)
        speaker.player.return_value.__exit__ = Mock(return_value=False)
        com.CoInitializeEx.return_value = 0
        device = SimpleNamespace(default_speaker=lambda: speaker)
        with patch.dict('sys.modules', {'soundcard': device}), patch('ctypes.WinDLL', return_value=com), \
                patch('encounter_detector.alarm_audio.threading.Thread') as thread, patch('encounter_detector.alarm_audio.time.sleep'):
            failed = start_alarm(AlarmSettings(5, 5, 0))
            thread.call_args.kwargs['target']()
        self.assertFalse(failed.is_set())
        self.assertEqual(sum(len(call.args[0]) for call in player.play.call_args_list), 220500)
        for call in player.play.call_args_list:
            self.assertFalse(np.any(call.args[0]))
        com.CoUninitialize.assert_called_once()

    def test_deleted_custom_audio_is_reported_as_playback_failure(self):
        com = Mock()
        com.CoInitializeEx.return_value = 0
        with tempfile.TemporaryDirectory() as directory, \
                patch('ctypes.WinDLL', return_value=com), patch('encounter_detector.alarm_audio.threading.Thread') as thread, \
                patch.dict('sys.modules', {'soundcard': SimpleNamespace()}):
            done = threading.Event()
            failed = start_alarm(AlarmSettings(audio_path=str(Path(directory) / 'deleted.wav')), done=done)
            thread.call_args.kwargs['target']()
        self.assertTrue(failed.is_set())
        self.assertTrue(done.is_set())
        com.CoUninitialize.assert_called_once()

    def test_preview_can_stop_without_playing_or_reporting_failure(self):
        speaker, player, com = Mock(), Mock(), Mock()
        speaker.player.return_value.__enter__ = Mock(return_value=player)
        speaker.player.return_value.__exit__ = Mock(return_value=False)
        com.CoInitializeEx.return_value = 0
        stop, done = threading.Event(), threading.Event()
        stop.set()
        with patch.dict('sys.modules', {'soundcard': SimpleNamespace(default_speaker=lambda: speaker)}), \
                patch('ctypes.WinDLL', return_value=com), patch('encounter_detector.alarm_audio.threading.Thread') as thread:
            failed = start_alarm(AlarmSettings(), stop=stop, done=done)
            thread.call_args.kwargs['target']()
        player.play.assert_not_called()
        self.assertTrue(done.is_set())
        self.assertFalse(failed.is_set())
