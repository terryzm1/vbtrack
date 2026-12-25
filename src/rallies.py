"""Validate reviewed clip boundaries and export source frames as silent MP4s."""
from pathlib import Path

import cv2

from .video import check_cancel, open_video


def validate_clips(clips, frame_count):
    if not isinstance(clips, list) or len(clips) > 500:
        raise ValueError("Supply a list of at most 500 clips")
    result, ids = [], set()
    for clip in clips:
        if not isinstance(clip, dict):
            raise ValueError("Each clip must contain id, start_frame, end_frame, and selected")
        values = [clip.get(key) for key in ("id", "start_frame", "end_frame")]
        if any(type(v) is not int for v in values):
            raise ValueError("Clip IDs and frame boundaries must be integers")
        ident, start, end = values
        if ident <= 0 or ident in ids or not 0 <= start < end <= frame_count:
            raise ValueError("Use unique positive IDs and boundaries 0 <= start < end <= video frames")
        if type(clip.get("selected")) is not bool:
            raise ValueError("Each clip needs a selected checkbox value")
        reviewed = clip.get("reviewed", False)
        if type(reviewed) is not bool:
            raise ValueError("Reviewed must be true or false")
        ids.add(ident)
        result.append({"id": ident, "start_frame": start, "end_frame": end,
                       "selected": clip["selected"], "reviewed": reviewed})
        if clip.get("restored") is True:
            result[-1]["restored"] = True
    return result


def export_clips(video, output, clips, fps, frame_count, progress_callback=None, cancel_event=None):
    """Export original-resolution, silent MP4s."""
    selected = [clip for clip in validate_clips(clips, frame_count) if clip["selected"]]
    if not selected:
        raise ValueError("Select at least one clip to export")
    output = Path(output)
    if output.exists() and any(output.iterdir()):
        raise ValueError("Clip export folder must be empty")
    output.mkdir(parents=True, exist_ok=True)
    capture, fps = open_video(video, fps)
    total = sum(c["end_frame"] - c["start_frame"] for c in selected)
    completed, files = 0, []
    try:
        for ordinal, clip in enumerate(selected, 1):
            check_cancel(cancel_event)
            capture.set(cv2.CAP_PROP_POS_FRAMES, clip["start_frame"])
            target = output / f"clip_{ordinal:03d}.mp4"
            writer = None
            try:
                for index in range(clip["start_frame"], clip["end_frame"]):
                    check_cancel(cancel_event)
                    ok, frame = capture.read()
                    if not ok:
                        raise ValueError(f"Source ended before requested frame {index}")
                    if writer is None:
                        h, w = frame.shape[:2]
                        writer = cv2.VideoWriter(str(target), cv2.VideoWriter_fourcc(*"mp4v"), fps, (w, h))
                        if not writer.isOpened():
                            raise ValueError("Cannot create clip MP4")
                    writer.write(frame)
                    completed += 1
                    if progress_callback and (completed % 10 == 0 or completed == total):
                        progress_callback({"phase": "exporting clips", "completed": completed, "total": total})
            finally:
                if writer is not None:
                    writer.release()
            files.append({**clip, "filename": target.name, "duration_s": (clip["end_frame"] - clip["start_frame"]) / fps,
                          "audio": False})
        check_cancel(cancel_event)
    finally:
        capture.release()
    return files
