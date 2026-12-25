from pathlib import Path
import tempfile
import threading
import unittest

import cv2
import numpy as np

from src.rallies import export_clips, validate_clips
from src.video import AnalysisCancelled


class ClipValidationTests(unittest.TestCase):
    def test_explicit_unreviewed_state_survives_validation_and_export_input(self):
        clip = {"id":1, "start_frame":0, "end_frame":10, "selected":True, "reviewed":False}
        self.assertFalse(validate_clips([clip], 10)[0]["reviewed"])
        self.assertFalse(validate_clips([{k:v for k,v in clip.items() if k != "reviewed"}], 10)[0]["reviewed"])
        with self.assertRaises(ValueError):
            validate_clips([{**clip, "reviewed":"yes"}], 10)


class ClipExportTests(unittest.TestCase):
    def test_export_frame_boundaries_skip_and_cancellation(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); source = root / "source.avi"
            writer = cv2.VideoWriter(str(source), cv2.VideoWriter_fourcc(*"MJPG"), 20, (80, 60))
            self.assertTrue(writer.isOpened())
            for i in range(40):
                writer.write(np.full((60, 80, 3), i * 5, np.uint8))
            writer.release()
            clips = [{"id": 1, "start_frame": 5, "end_frame": 12, "selected": True},
                     {"id": 2, "start_frame": 20, "end_frame": 30, "selected": False}]
            events = []
            result = export_clips(source, root / "export", clips, 20, 40, events.append)
            self.assertEqual(len(result), 1)
            self.assertEqual(result[0]["duration_s"], .35)
            capture = cv2.VideoCapture(str(root / "export" / result[0]["filename"]))
            means = []
            try:
                self.assertEqual(capture.get(cv2.CAP_PROP_FPS), 20)
                while True:
                    ok, image = capture.read()
                    if not ok: break
                    means.append(image.mean())
            finally:
                capture.release()
            self.assertEqual(len(means), 7)
            self.assertAlmostEqual(means[0], 25, delta=5)
            self.assertAlmostEqual(means[-1], 55, delta=5)
            self.assertEqual(events[-1]["completed"], 7)
            cancel = threading.Event()
            def cancel_at_progress(progress): cancel.set()
            with self.assertRaises(AnalysisCancelled):
                export_clips(source, root / "cancelled", [{"id": 1, "start_frame": 0, "end_frame": 40, "selected": True}],
                             20, 40, cancel_at_progress, cancel)
            with self.assertRaises(ValueError):
                export_clips(source, root / "export", clips, 20, 40)


if __name__ == "__main__":
    unittest.main()
