"""Sample court activity and propose reviewable source-frame intervals."""
import csv
from copy import deepcopy
from dataclasses import asdict, dataclass
import json
import math
from pathlib import Path
from time import perf_counter

import cv2
import numpy as np

from .video import check_cancel, open_video

SAMPLE_RATE = 6


def court_points(points):
    """Validate four normalized corners clicked in perimeter order."""
    if (not isinstance(points, (list, tuple)) or len(points) != 4
            or any(not isinstance(p, (tuple, list)) or len(p) != 2 for p in points)
            or any(type(v) not in (int, float) or not 0 <= v <= 1 for p in points for v in p)):
        raise ValueError("Select four corners inside the preview")
    polygon = np.array(points, dtype=np.float32)
    if not cv2.isContourConvex(polygon) or cv2.contourArea(polygon) < .01:
        raise ValueError("Choose four distinct corners clockwise around the court, covering at least 1% of the image")
    return [[float(v) for v in point] for point in points]


@dataclass(frozen=True)
class CourtSettings:
    motion_percent: float = 8
    bridge_seconds: float = 1.5
    minimum_seconds: float = 1.5
    before_seconds: float = 1
    after_seconds: float = 1
    zone_trim: bool = True

    def __post_init__(self):
        limits = {"motion_percent": (.1, 100), "bridge_seconds": (0, 30),
                  "minimum_seconds": (.2, 120), "before_seconds": (0, 30),
                  "after_seconds": (0, 30)}
        for key, (low, high) in limits.items():
            value = getattr(self, key)
            if type(value) not in (int, float) or not low <= value <= high:
                raise ValueError(f"{key.replace('_', ' ')} must be between {low} and {high}")
        if type(self.zone_trim) is not bool:
            raise ValueError("Zone trimming must be true or false")


def _runs(mask):
    edges = np.diff(np.r_[False, mask, False].astype(np.int8))
    return zip(np.flatnonzero(edges == 1), np.flatnonzero(edges == -1))


def _smooth(values, rate):
    radius = max(0, math.ceil(rate / 2))
    padded = np.pad(values, ((radius, radius), (0, 0)), mode="edge")
    return np.median(np.lib.stride_tricks.sliding_window_view(padded, 2 * radius + 1, axis=0), axis=-1)


def propose_court_clips(frames, values, frame_count, fps, settings):
    """values columns are court percent, outside percent, and six zone percentages."""
    rate = min(fps, SAMPLE_RATE)
    smoothed = _smooth(np.asarray(values), rate)
    court, outside = smoothed[:, 0], smoothed[:, 1]
    spread = (smoothed[:, 2:] >= settings.motion_percent).sum(axis=1) >= 3
    active = court >= settings.motion_percent
    for low, high in _runs(~active):
        if low and high < len(active) and high - low <= round(rate * settings.bridge_seconds):
            active[low:high] = True
    edges = [*map(int, frames), frame_count]
    clips = []
    for low, high in _runs(active):
        begin, end = edges[low], edges[high]
        if (end - begin) / fps < settings.minimum_seconds:
            continue
        flags = []

        def flag(code, boundary, message, frame):
            flags.append({"code": code, "boundary": boundary, "message": message, "frame": frame})

        tail = high
        if settings.zone_trim:
            for a, b in _runs(~spread[low:high]):
                if (b - a) / rate >= 1.5 and spread[low:low + a].sum() / rate >= 2:
                    tail = low + a
                    end = edges[tail]
                    flag("zone_ending", "end", "Movement became localized. Check whether play continued.", end - 1)
                    break
        start = max(0, begin - round(settings.before_seconds * fps))
        stop = min(frame_count, end + round(settings.after_seconds * fps))
        if start == 0:
            flag("recording_start", "start", "Clip reaches source start", 0)
        if stop == frame_count:
            flag("recording_end", "end", "Clip reaches source end", frame_count - 1)
        camera_samples = np.flatnonzero((outside[low:high] >= 20) & (np.asarray(edges[low:high]) < stop))
        if len(camera_samples):
            flag("camera_motion", "clip", "Widespread movement outside the court. Check for a camera shift or cut.",
                 edges[low + camera_samples[0]])
        if min(court[low], court[tail - 1]) < settings.motion_percent * 1.25:
            flag("weak_boundary", "clip", "Activity is close to the threshold near a boundary", begin)
        if not flags:
            flag("motion_proposal", "clip", "Check the start and end of this motion proposal", begin)
        if clips and start <= clips[-1]["end_frame"]:
            previous = clips[-1]
            previous["end_frame"] = max(previous["end_frame"], stop)
            previous["merged_candidates"] += 1
            known = {item["code"] for item in previous["review_flags"]}
            previous["review_flags"].extend(item for item in flags if item["code"] not in known)
            if "merged_candidates" not in known:
                previous["review_flags"].append({"code": "merged_candidates", "boundary": "clip",
                                                 "message": "Overlapping proposals merged. Check for separate points.",
                                                 "frame": begin})
        else:
            clips.append({"id": len(clips) + 1, "start_frame": start, "end_frame": stop,
                          "selected": True, "reviewed": False, "source": "court_motion",
                          "merged_candidates": 1, "review_flags": flags, "needs_review": True})
    return clips


def _masks(points, shape):
    height, width = shape
    polygon = np.rint(np.array(points) * [width - 1, height - 1]).astype(np.int32)
    mask = cv2.fillConvexPoly(np.zeros(shape, np.uint8), polygon, 1).astype(bool)
    yy, xx = np.indices(shape)
    left, top = polygon.min(axis=0)
    right, bottom = polygon.max(axis=0) + 1
    columns = (xx - left) * 3 // (right - left)
    rows = (yy - top) * 2 // (bottom - top)
    return mask, [mask & (columns == x) & (rows == y) for y in range(2) for x in range(3)]


def gap_evidence(frames, values, clips, frame_count, fps, settings):
    """Store motion cues independently of the selected cut list."""
    rate = min(fps, SAMPLE_RATE)
    threshold = settings.motion_percent
    court, outside = _smooth(np.asarray(values)[:, :2], rate).T
    edges = [*map(int, frames), frame_count]
    evidence = []
    for low, high in _runs((court >= threshold * .75) & (outside < 20)):
        if high - low < max(1, math.ceil(.5 * rate)):
            continue
        reason = "activity" if court[low:high].max() >= threshold else "near_threshold"
        evidence.append({"start_frame": edges[low], "end_frame": edges[high], "reason": reason})
    for clip in clips:
        for flag in clip["review_flags"]:
            if flag["code"] == "zone_ending":
                start = flag["frame"] + 1
                stop = min(frame_count, start + round((settings.after_seconds + 3) * fps))
                evidence.append({"start_frame": start, "end_frame": stop, "reason": "zone_ending"})
    return sorted(evidence, key=lambda cue: cue["start_frame"])


def analyze_court(video, output, points, settings=None, fps_override=None,
                  progress_callback=None, cancel_event=None):
    points = court_points(points)
    settings = settings or CourtSettings()
    started = perf_counter()
    capture, fps = open_video(video, fps_override)
    nominal = capture.get(cv2.CAP_PROP_FRAME_COUNT)
    total = int(nominal) if math.isfinite(nominal) and nominal > 0 else None
    rate = min(fps, SAMPLE_RATE)
    output = Path(output)
    frames, values = [], []
    index, next_sample, previous = 0, 0, None
    try:
        while True:
            check_cancel(cancel_event)
            if not capture.grab():
                break
            if index >= next_sample:
                ok, frame = capture.retrieve()
                if not ok:
                    raise ValueError(f"Cannot decode source frame {index}")
                if previous is None:
                    height, width = frame.shape[:2]
                    scale = min(1, 480 / width)
                    size = (max(1, round(width * scale)), max(1, round(height * scale)))
                    mask, zones = _masks(points, size[::-1])
                    empty = ~mask
                    regions = [mask, empty, *zones]
                    if not mask.any() or any(not zone.any() for zone in zones):
                        raise ValueError("Select a larger court region")
                gray = cv2.cvtColor(cv2.resize(frame, size, interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
                gray = cv2.GaussianBlur(gray, (5, 5), 0)
                changed = cv2.absdiff(gray, previous if previous is not None else gray) > 15
                values.append([float(100 * changed[region].mean()) if region.any() else 0.0 for region in regions])
                frames.append(index)
                previous = gray
                next_sample = round(len(frames) * fps / rate)
            index += 1
            if progress_callback and index % max(1, round(fps)) == 0:
                progress_callback({"phase": "measuring court motion", "completed": index, "total": total})
        check_cancel(cancel_event)
    finally:
        capture.release()
    if not frames:
        raise ValueError("No readable video frames")
    clips = propose_court_clips(frames, values, index, fps, settings)
    check_cancel(cancel_event)
    method = "court_zone_motion"
    proposals = {"version": 1, "method": method, "fps": fps, "frame_count": index,
                 "settings": asdict(settings), "court_points": points, "revision": 0,
                 "proposals": deepcopy(clips), "clips": clips,
                 "gap_evidence": gap_evidence(frames, values, clips, index, fps, settings),
                 "limitations": "Motion proposals may include downtime or cut into play. Review before export."}
    output.mkdir(parents=True, exist_ok=False)
    with (output / "motion.csv").open("w", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["frame", "time_s", "court_percent", "outside_percent",
                         *[f"zone_{i}_percent" for i in range(1, 7)]])
        writer.writerows([frame, frame / fps, *row] for frame, row in zip(frames, values))
    summary = {"method": method, "fps": fps, "frames": index, "sampled_frames": len(frames),
               "duration_s": index / fps, "processing_seconds": perf_counter() - started}
    (output / "summary.json").write_text(json.dumps(summary, indent=2))
    (output / "clips.json").write_text(json.dumps(proposals, indent=2))
    if progress_callback:
        progress_callback({"phase": "measuring court motion", "completed": index, "total": index})
    return summary
