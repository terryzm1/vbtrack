"""Estimate average horizontal speed from user-supplied positions and time."""
import math


def horizontal_speed(start_m, end_m, elapsed_s):
    if not math.isfinite(elapsed_s) or elapsed_s <= 0:
        raise ValueError("Elapsed time must be positive")
    if len(start_m) != 2 or len(end_m) != 2 or not all(
            math.isfinite(v) for v in (*start_m, *end_m)):
        raise ValueError("Positions must be finite [x, y] meter coordinates")
    distance = math.dist(start_m, end_m)
    speed = distance / elapsed_s
    return {"horizontal_distance_m": distance, "elapsed_s": elapsed_s,
            "average_horizontal_mps": speed, "average_horizontal_kmh": speed * 3.6,
            "average_horizontal_mph": speed * 2.2369362921}
