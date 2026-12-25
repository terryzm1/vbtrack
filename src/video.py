"""Shared video input validation."""
import math
from pathlib import Path

import cv2


class AnalysisCancelled(RuntimeError):
    """Analysis or export was cancelled between source frames."""


def check_cancel(cancel_event):
    if cancel_event is not None and cancel_event.is_set():
        raise AnalysisCancelled("Operation cancelled")


def open_video(path, fps_override=None):
    if not Path(path).is_file():
        raise ValueError(f"Video does not exist: {path}")
    capture = cv2.VideoCapture(str(path))
    if not capture.isOpened():
        capture.release()
        raise ValueError(f"Cannot open video: {path}")
    fps = fps_override if fps_override is not None else capture.get(cv2.CAP_PROP_FPS)
    if not math.isfinite(fps) or fps <= 0:
        capture.release()
        raise ValueError("Video has no usable FPS. Supply --fps explicitly.")
    return capture, float(fps)
