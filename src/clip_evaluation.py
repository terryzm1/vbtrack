"""Compare selected clip coverage with manually marked points."""
from bisect import bisect_right


def validate_reference(value, frames):
    if not isinstance(value, dict) or type(value.get("complete", False)) is not bool:
        raise ValueError("Provide a point list and a full-source review checkbox")
    points = value.get("points", [])
    if not isinstance(points, list) or len(points) > 1000:
        raise ValueError("Mark at most 1000 points")
    result = []
    for point in points:
        if not isinstance(point, dict):
            raise ValueError("Each point needs start and end frames")
        start, end = point.get("start_frame"), point.get("end_frame")
        if type(start) is not int or type(end) is not int or not 0 <= start < end <= frames:
            raise ValueError("Point boundaries must be whole frames inside the source, with start before end")
        result.append({"start_frame": start, "end_frame": end})
    result.sort(key=lambda point: point["start_frame"])
    if any(a["end_frame"] > b["start_frame"] for a, b in zip(result, result[1:])):
        raise ValueError("Marked points cannot overlap")
    return {"complete": value.get("complete", False), "points": result}


def evaluate_clips(clips, reference, frames, fps):
    selected = [clip for clip in clips if clip["selected"]]
    ranges = sorted((c["start_frame"], c["end_frame"]) for c in selected)
    union = []
    for start, end in ranges:
        if union and start <= union[-1][1]:
            union[-1] = (union[-1][0], max(union[-1][1], end))
        else:
            union.append((start, end))
    kept = sum(b - a for a, b in union)
    durations = {"source_s": frames / fps, "kept_s": kept / fps, "cut_s": (frames - kept) / fps,
                 "cut_percent": (frames - kept) * 100 / frames}
    points = reference["points"]
    metrics = {"selected_clips": len(selected), "pending_clips": sum(not c["reviewed"] for c in selected),
               "reviewed_clips": sum(c["reviewed"] for c in selected), **durations,
               "marked_points": len(points), "whole_points": None, "partial_points": None,
               "missed_points": None, "point_results": [], "play_cut_s": None,
               "downtime_cut_s": None, "extra_clips": None}
    if not points and not reference["complete"]:
        return metrics
    starts = [a for a, _ in ranges]
    # Largest end among all clips starting at/before each frame, excluding gaps
    # between separate exports when deciding if an entire point fits in one file.
    max_ends = []
    for _, end in ranges:
        max_ends.append(max(end, max_ends[-1] if max_ends else 0))
    live = visible = whole = partial = missed = 0
    for point in points:
        start, end = point["start_frame"], point["end_frame"]
        live += end - start
        coverage = sum(max(0, min(end, b) - max(start, a)) for a, b in union)
        visible += coverage
        clip_index = bisect_right(starts, start) - 1
        if clip_index >= 0 and max_ends[clip_index] >= end:
            whole += 1
            status = "whole"
        elif coverage:
            partial += 1
            status = "partial_or_split"
        else:
            missed += 1
            status = "missed"
        metrics["point_results"].append({"status": status, "covered_s": coverage / fps})
    metrics.update(whole_points=whole, partial_points=partial, missed_points=missed,
                   play_cut_s=(live - visible) / fps)
    if reference["complete"]:
        metrics.update(downtime_cut_s=(frames - kept - (live - visible)) / fps,
                       extra_clips=sum(not any(c["start_frame"] < p["end_frame"] and
                                               c["end_frame"] > p["start_frame"] for p in points)
                                       for c in selected))
    return metrics
