"""Command-line entry point for Phase 1. Run python main.py --help."""
import argparse
import json
import math
from pathlib import Path


def pair(text):
    try:
        result = tuple(float(v) for v in text.split(","))
        if len(result) != 2 or not all(math.isfinite(v) for v in result):
            raise ValueError
        return result
    except ValueError as exc:
        raise argparse.ArgumentTypeError("Expected two finite numbers: x,y") from exc


def parser():
    cli = argparse.ArgumentParser(description="VBTrack court clipping and manual speed estimates")
    commands = cli.add_subparsers(dest="command", required=True)
    court = commands.add_parser("court-clips", help="Propose clips from a court region without model weights")
    court.add_argument("video")
    court.add_argument("--output", required=True)
    court.add_argument("--points", nargs=4, type=pair, required=True,
                       help="Four clockwise court corners as normalized x,y coordinates")
    court.add_argument("--motion-percent", type=float, default=8)
    court.add_argument("--no-zone-trim", action="store_true")

    clips = commands.add_parser("export-clips", help="Export selected reviewed intervals from a clips.json manifest (silent MP4)")
    clips.add_argument("video")
    clips.add_argument("--manifest", required=True)
    clips.add_argument("--output", required=True)

    flight = commands.add_parser("flight-speed", help="Average horizontal speed from hit/landing floor coordinates")
    flight.add_argument("--start-m", type=pair, required=True, help="Floor coordinates beneath contact: x,y meters")
    flight.add_argument("--end-m", type=pair, required=True, help="Landing point: x,y meters")
    timing = flight.add_mutually_exclusive_group(required=True)
    timing.add_argument("--seconds", type=float)
    timing.add_argument("--frames", nargs=2, type=int, metavar=("HIT", "LANDING"))
    flight.add_argument("--fps", type=float, help="Required with --frames")
    flight.add_argument("--output", help="Optional JSON file; must not exist")
    return cli


def main(argv=None):
    cli = parser()
    args = cli.parse_args(argv)
    try:
        if args.command == "court-clips":
            from src.court_motion import CourtSettings, analyze_court
            settings = CourtSettings(motion_percent=args.motion_percent, zone_trim=not args.no_zone_trim)
            result = analyze_court(args.video, args.output, args.points, settings)
        elif args.command == "export-clips":
            from src.rallies import export_clips
            manifest = json.loads(Path(args.manifest).read_text())
            if manifest.get("version") != 1:
                raise ValueError("Unsupported clip manifest version")
            files = export_clips(args.video, args.output, manifest["clips"], manifest["fps"], manifest["frame_count"])
            result = {"clips": files, "output": args.output, "audio": False}
        else:
            from src.speed_calc import horizontal_speed
            if args.frames is not None:
                if args.fps is None or not math.isfinite(args.fps) or args.fps <= 0:
                    raise ValueError("Supply a positive --fps with --frames")
                start, end = args.frames
                if start < 0 or end <= start:
                    raise ValueError("Frame indices must satisfy 0 <= HIT < LANDING")
                seconds = (end - start) / args.fps
            else:
                if args.fps is not None:
                    raise ValueError("--fps is used only with --frames")
                seconds = args.seconds
            result = horizontal_speed(args.start_m, args.end_m, seconds)
            result["measurement"] = "average_horizontal_displacement_over_time_not_3d_or_contact_speed"
            if args.output:
                target = Path(args.output)
                target.parent.mkdir(parents=True, exist_ok=True)
                with target.open("x") as handle:
                    json.dump(result, handle, indent=2)
        print(json.dumps(result, indent=2))
        return 0
    except (ValueError, OSError, KeyError, ImportError) as exc:
        cli.exit(2, f"Error: {exc}\n")


if __name__ == "__main__":
    main()
