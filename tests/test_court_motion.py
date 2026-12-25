from pathlib import Path
import tempfile
import threading
import unittest

import numpy as np

from src.clip_evaluation import evaluate_clips, validate_reference
from src.court_motion import CourtSettings, analyze_court, court_points, propose_court_clips
from src.video import AnalysisCancelled
from unittest.mock import Mock, patch


class CourtMotionTests(unittest.TestCase):
    def test_low_motion_and_separate_rallies(self):
        values = np.zeros((90, 8))
        frames = range(0, 900, 10)
        self.assertEqual(propose_court_clips(frames, values, 900, 60, CourtSettings()), [])
        values[12:30, 0] = 16
        values[54:72, 0] = 16
        values[12:30, 2:] = 16
        values[54:72, 2:] = 16
        clips = propose_court_clips(frames, values, 900, 60, CourtSettings())
        self.assertEqual([(c["start_frame"], c["end_frame"]) for c in clips], [(60, 360), (480, 780)])

    def test_zone_flag_and_camera_bump(self):
        values = np.zeros((60, 8))
        values[6:45, 0] = 16
        values[6:24, 2:] = 16  # Spread out during the point.
        values[24:45, 4] = 35  # Concentrated after the point.
        values[30:39, 1] = 35
        args = (range(0, 600, 10), values, 600, 60)
        baseline, = propose_court_clips(*args, CourtSettings(zone_trim=False))
        trimmed, = propose_court_clips(*args, CourtSettings())
        self.assertEqual(baseline["start_frame"], trimmed["start_frame"])
        self.assertLess(trimmed["end_frame"], baseline["end_frame"])
        self.assertIn("zone_ending", [f["code"] for f in trimmed["review_flags"]])
        # Camera evidence outside the shortened proposal must not point the reviewer beyond it.
        self.assertIn("camera_motion", [f["code"] for f in baseline["review_flags"]])
        self.assertNotIn("camera_motion", [f["code"] for f in trimmed["review_flags"]])

    def test_invalid_polygon_and_cancellation(self):
        with self.assertRaises(ValueError):
            court_points([[0, 0], [1, 1], [0, 1], [1, 0]])
        corners = [[0, 0], [1, 0], [1, 1], [0, 1]]
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "cancelled"
            cancelled = threading.Event()
            cancelled.set()
            with patch("src.court_motion.open_video") as read:
                capture = Mock()
                capture.get.return_value = 30
                read.return_value = (capture, 60)
                with self.assertRaises(AnalysisCancelled):
                    analyze_court("fixture", output, corners, cancel_event=cancelled)
                capture.release.assert_called_once()
            self.assertFalse(output.exists())

    def test_evaluation_distinguishes_whole_split_and_missed(self):
        clips = [{"start_frame": a, "end_frame": b, "selected": True, "reviewed": False}
                 for a,b in [(0, 20), (15, 30), (40, 50), (55, 65)]]
        points = [{"start_frame": a, "end_frame": b} for a,b in [(3, 8), (12, 24), (43, 48), (80, 90)]]
        reference = validate_reference({"points": points}, 100)
        result = evaluate_clips(clips, reference, 100, 10)
        self.assertEqual(result["kept_s"], 5)
        self.assertEqual((result["whole_points"], result["partial_points"], result["missed_points"]), (2, 1, 1))
        self.assertEqual(result["play_cut_s"], 1)
        self.assertIsNone(result["downtime_cut_s"])
        result = evaluate_clips(clips, {**reference, "complete": True}, 100, 10)
        self.assertEqual(result["downtime_cut_s"], 4)
        self.assertEqual(result["extra_clips"], 1)
        with self.assertRaisesRegex(ValueError, "overlap"):
            validate_reference({"points": points + [{"start_frame": 5, "end_frame": 7}]}, 100)
