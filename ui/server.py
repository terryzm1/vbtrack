"""Small loopback-only HTTP API for the local volleyball workflow."""
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import math
from pathlib import Path
import re
import secrets
import threading
from urllib.parse import parse_qs, unquote, urlsplit
import uuid

import cv2

from src.clip_evaluation import evaluate_clips, validate_reference
from src.court_motion import CourtSettings, analyze_court, court_points
from src.speed_calc import horizontal_speed
from src.rallies import export_clips, validate_clips
from src.video import AnalysisCancelled


ROOT = Path(__file__).resolve().parent.parent
STATIC = Path(__file__).resolve().parent / "static"


class Conflict(ValueError):
    pass


def number(value, name, minimum, maximum, integer=False):
    try:
        value = float(value)
        if not math.isfinite(value) or not minimum <= value <= maximum:
            raise ValueError
        if integer and not value.is_integer():
            raise ValueError
        return int(value) if integer else value
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(f"{name} must be {'an integer' if integer else 'a number'} between {minimum} and {maximum}") from exc


@dataclass
class Job:
    id: str
    video_id: str
    output: Path
    status: str = "running"
    progress: dict = field(default_factory=lambda: {"phase": "measuring court motion", "completed": 0, "total": None})
    error: str | None = None
    summary: dict | None = None
    cancel: threading.Event = field(default_factory=threading.Event)
    manifest: dict | None = None
    export_status: str = "idle"
    export_error: str | None = None
    export_progress: dict = field(default_factory=dict)
    export_files: dict = field(default_factory=dict)


class AppState:
    def __init__(self, root=ROOT):
        self.root = Path(root).resolve()
        self.token = secrets.token_urlsafe(32)
        self.videos = {}
        self.jobs = {}
        self.lock = threading.RLock()

    def register_video(self, path, name):
        capture = cv2.VideoCapture(str(path))
        try:
            ok, frame = capture.read()
            if not capture.isOpened() or not ok:
                raise ValueError("This file is not a readable video. Try an MP4, MOV, or AVI file.")
            fps = capture.get(cv2.CAP_PROP_FPS)
            count = capture.get(cv2.CAP_PROP_FRAME_COUNT)
            fps = fps if math.isfinite(fps) and fps > 0 else None
            count = int(count) if math.isfinite(count) and count > 0 else None
            h, w = frame.shape[:2]
        finally:
            capture.release()
        ident = uuid.uuid4().hex
        metadata = {"id": ident, "name": name, "width": w, "height": h,
                    "fps": fps, "frames": count, "duration_s": count / fps if fps and count else None}
        with self.lock:
            self.videos[ident] = {"path": Path(path), "info": metadata}
        return metadata

    def start(self, data):
        with self.lock:
            if self.busy():
                raise Conflict("An analysis is already running. Cancel it or wait for it to finish.")
            if data.get("method", "court_zone_motion") != "court_zone_motion":
                raise ValueError("Use court-zone motion for clipping")
            video_id = data["video_id"]
            video = self.videos[video_id]
            points = video.get("court_points")
            if points is None:
                raise ValueError("Select the court before finding clips")
            settings = data.get("court_settings", {})
            if not isinstance(settings, dict) or set(settings) - set(CourtSettings.__dataclass_fields__):
                raise ValueError("Unknown court motion settings")
            settings = CourtSettings(**settings)
            ident = uuid.uuid4().hex
            job = Job(ident, video_id, self.root / "outputs" / ident)
            self.jobs[ident] = job
            threading.Thread(target=self._run, args=(job, video["path"], points, settings), daemon=True).start()
            return self.job_info(ident)

    def set_court(self, video_id, points):
        with self.lock:
            if self.busy():
                raise Conflict("Wait for the current analysis or export to finish")
            points = court_points(points)
            self.videos[video_id]["court_points"] = points
            return {"points": points}

    def _run(self, job, path, points, settings):
        def progress(value):
            with self.lock:
                job.progress = value
        try:
            if job.cancel.is_set():
                raise AnalysisCancelled("Analysis cancelled")
            summary = analyze_court(path, job.output, points, settings,
                                    progress_callback=progress, cancel_event=job.cancel)
            with (job.output / "clips.json").open() as handle:
                manifest = json.load(handle)
            with self.lock:
                reference = self.videos[job.video_id].get("reference", {"points": [], "complete": False})
                if any(point["end_frame"] > summary["frames"] for point in reference["points"]):
                    reference = {"points": [], "complete": False}
                manifest["reference"] = reference
                manifest["evaluation"] = evaluate_clips(manifest["clips"], reference, summary["frames"], summary["fps"])
                (job.output / "clips.json").write_text(json.dumps(manifest, indent=2))
                job.summary, job.manifest = summary, manifest
                job.status = "cancelled" if job.cancel.is_set() else "complete"
        except AnalysisCancelled as exc:
            with self.lock:
                job.status, job.error = "cancelled", str(exc)
        except Exception as exc:
            with self.lock:
                job.status, job.error = "failed", str(exc) or type(exc).__name__

    def job_info(self, ident):
        with self.lock:
            job = self.jobs[ident]
            return {"id": job.id, "video_id": job.video_id, "status": job.status,
                    "progress": dict(job.progress), "error": job.error, "summary": job.summary,
                    "clips": [dict(clip) for clip in job.manifest["clips"]] if job.manifest else [],
                    "clips_revision": job.manifest["revision"] if job.manifest else 0,
                    "gap_evidence": job.manifest.get("gap_evidence", []) if job.manifest else [],
                    "reference": job.manifest["reference"] if job.manifest else None,
                    "evaluation": job.manifest["evaluation"] if job.manifest else None,
                    "review_remaining": sum(bool(c.get("review_flags")) and not c.get("reviewed", False)
                                            for c in job.manifest["clips"]) if job.manifest else 0,
                    "export": {"status": job.export_status, "error": job.export_error,
                               "progress": dict(job.export_progress),
                               "files": list(job.export_files) if job.export_status == "complete" else []},
                    "artifacts": [name for name in ("motion.csv", "summary.json", "clips.json")
                                  if job.status == "complete" and (job.output / name).is_file()]}

    def busy(self):
        return any(job.status == "running" or job.export_status == "running" for job in self.jobs.values())

    def review_clips(self, ident, data, exporting=False):
        with self.lock:
            job = self.jobs[ident]
            if job.status != "complete" or job.manifest is None:
                raise Conflict("Wait for analysis to complete")
            if self.busy():
                raise Conflict("Wait for the current analysis or export to finish")
            if type(data.get("revision")) is not int or data["revision"] != job.manifest["revision"]:
                raise Conflict("Clip list changed. Reload this run before editing again.")
            clips = validate_clips(data.get("clips"), job.summary["frames"])
            originals = {clip["id"]: clip for clip in job.manifest.get("proposals", [])}
            originals.update({clip["id"]: clip for clip in job.manifest["clips"]})
            for clip in clips:
                original = originals.get(clip["id"])
                restored = clip.pop("restored", False)
                clip["review_flags"] = original.get("review_flags", []) if original else [
                    {"code": "restored_gap" if restored else "manual_clip", "boundary": "clip",
                     "message": "Restored from removed footage" if restored else "Manual clip; check its boundaries",
                     "frame": clip["start_frame"]}]
                clip["needs_review"] = bool(clip["review_flags"]) and not clip["reviewed"]
                clip["source"] = original.get("source", "motion") if original else "restored_gap" if restored else "manual"
            if exporting and not any(clip["selected"] for clip in clips):
                raise ValueError("Select at least one clip to export")
            reference = validate_reference(data.get("reference", job.manifest["reference"]), job.summary["frames"])
            evaluation = evaluate_clips(clips, reference, job.summary["frames"], job.summary["fps"])
            manifest = {**job.manifest, "clips": clips, "reference": reference, "evaluation": evaluation,
                        "revision": job.manifest["revision"] + 1}
            temporary = job.output / "clips.json.tmp"
            temporary.write_text(json.dumps(manifest, indent=2))
            temporary.replace(job.output / "clips.json")
            job.manifest, job.export_files, job.export_status = manifest, {}, "idle"
            self.videos[job.video_id]["reference"] = reference
            job.export_error = None
            if exporting:
                job.cancel.clear()
                job.export_status = "running"
                job.export_progress = {"phase": "exporting clips", "completed": 0,
                                       "total": sum(c["end_frame"] - c["start_frame"] for c in clips if c["selected"])}
                threading.Thread(target=self._export, args=(job, clips), daemon=True).start()
            return self.job_info(ident)

    def _export(self, job, clips):
        folder = job.output / "clips" / uuid.uuid4().hex
        def progress(value):
            with self.lock:
                job.export_progress = value
        try:
            result = export_clips(self.videos[job.video_id]["path"], folder, clips,
                                  job.summary["fps"], job.summary["frames"], progress, job.cancel)
            (folder / "export.json").write_text(json.dumps({"clips_revision": job.manifest["revision"],
                                                            "source": str(self.videos[job.video_id]["path"]),
                                                            "clips": result}, indent=2))
            with self.lock:
                job.export_files = {item["filename"]: folder / item["filename"] for item in result}
                job.export_status = "cancelled" if job.cancel.is_set() else "complete"
        except AnalysisCancelled as exc:
            with self.lock:
                job.export_status, job.export_error = "cancelled", str(exc)
        except Exception as exc:
            with self.lock:
                job.export_status, job.export_error = "failed", str(exc) or type(exc).__name__

    def cancel_active(self):
        with self.lock:
            for job in self.jobs.values():
                if job.status == "running" or job.export_status == "running":
                    job.cancel.set()

    def frame(self, video_id, index):
        video = self.videos[video_id]
        info = video["info"]
        index = number(index, "Frame", 0, (info["frames"] - 1) if info["frames"] else 100000000, True)
        capture = cv2.VideoCapture(str(video["path"]))
        try:
            capture.set(cv2.CAP_PROP_POS_FRAMES, index)
            ok, frame = capture.read()
            if not ok:
                raise ValueError("This frame could not be decoded")
        finally:
            capture.release()
        h, w = frame.shape[:2]
        if w > 1100:
            frame = cv2.resize(frame, (1100, round(h * 1100 / w)))
        ok, encoded = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 85])
        if not ok:
            raise ValueError("Cannot generate frame preview")
        return encoded.tobytes()


def flight_result(data):
    if data.get("mode") == "frames":
        start = number(data["hit_frame"], "Hit frame", 0, 100000000, True)
        end = number(data["landing_frame"], "Landing frame", 0, 100000000, True)
        fps = number(data["fps"], "FPS", .01, 1000)
        seconds = (end - start) / fps
    else:
        seconds = number(data["seconds"], "Flight time", .000001, 100000)
    return horizontal_speed(data["start_m"], data["end_m"], seconds)


def create_server(state, port=8765):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            pass

        def respond(self, status, body, content_type="application/json", headers=None):
            if not isinstance(body, bytes):
                body = json.dumps(body, allow_nan=False).encode()
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", "default-src 'self'; img-src 'self' blob:; script-src 'self' 'unsafe-inline'; style-src 'self'; connect-src 'self'; object-src 'none'; frame-ancestors 'none'")
            for key, value in (headers or {}).items():
                self.send_header(key, str(value))
            self.end_headers()
            self.wfile.write(body)

        def json_body(self):
            size = int(self.headers.get("Content-Length", 0))
            if not 0 < size <= 65536:
                raise ValueError("Invalid request body size")
            body = json.loads(self.rfile.read(size))
            if not isinstance(body, dict):
                raise ValueError("Expected a JSON object")
            return body

        def do_GET(self):
            self.dispatch(False)

        def do_POST(self):
            self.dispatch(True)

        def dispatch(self, post):
            try:
                hosts = {f"127.0.0.1:{self.server.server_port}", f"localhost:{self.server.server_port}"}
                if self.headers.get("Host") not in hosts:
                    return self.respond(403, {"error": "Use the printed local app URL"})
                if post and (self.headers.get("X-VBTrack-Token") != state.token or
                             self.headers.get("Origin", f"http://{self.headers['Host']}") != f"http://{self.headers['Host']}"):
                    return self.respond(403, {"error": "Reload the local app before submitting changes"})
                parsed = urlsplit(self.path)
                path, query = parsed.path, parse_qs(parsed.query)
                if not post and path in ("/", "/app.js", "/review.js", "/style.css"):
                    filename = {"/": "index.html", "/app.js": "app.js", "/review.js": "review.js", "/style.css": "style.css"}[path]
                    body = (STATIC / filename).read_bytes()
                    if filename == "index.html":
                        body = body.replace(b"__APP_TOKEN__", state.token.encode())
                    return self.respond(200, body, {"index.html": "text/html; charset=utf-8", "app.js": "text/javascript", "review.js": "text/javascript", "style.css": "text/css"}[filename])
                if post and path == "/api/upload":
                    return self.upload(query)
                if post and path == "/api/court":
                    data = self.json_body()
                    return self.respond(200, state.set_court(data["video_id"], data.get("points")))
                if post and path == "/api/jobs":
                    return self.respond(202, state.start(self.json_body()))
                if post and path == "/api/flight-speed":
                    return self.respond(200, flight_result(self.json_body()))
                match = re.fullmatch(r"/api/jobs/([a-f0-9]+)/clips(/export|/files/(clip_[0-9]+\.mp4))?", path)
                if match:
                    ident, action, filename = match.groups()
                    if post and action in (None, "/export"):
                        return self.respond(202 if action else 200,
                                            state.review_clips(ident, self.json_body(), exporting=bool(action)))
                    if not post and filename:
                        job = state.jobs[ident]
                        if job.export_status == "complete" and filename in job.export_files:
                            return self.download(job.export_files[filename], filename)
                        raise ValueError("Clip export is unavailable")
                match = re.fullmatch(r"/api/videos/([a-f0-9]+)/frame", path)
                if not post and match:
                    body = state.frame(match[1], query.get("index", ["0"])[0])
                    return self.respond(200, body, "image/jpeg")
                match = re.fullmatch(r"/api/jobs/([a-f0-9]+)(/cancel|/files/([a-z.]+))?", path)
                if match:
                    ident, action, name = match.groups()
                    if post and action == "/cancel":
                        state.jobs[ident].cancel.set()
                        return self.respond(200, {"message": "Cancellation requested"})
                    if not post and action is None:
                        return self.respond(200, state.job_info(ident))
                    if not post and name in state.job_info(ident)["artifacts"]:
                        return self.download(state.jobs[ident].output / name, name)
                self.respond(404, {"error": "Not found"})
            except Conflict as exc:
                self.respond(409, {"error": str(exc)})
            except KeyError as exc:
                self.respond(400, {"error": f"Missing or unavailable selection: {exc}. Re-select your file if the server restarted."})
            except (ValueError, TypeError, OSError, cv2.error) as exc:
                self.respond(400, {"error": str(exc)})

        def upload(self, query):
            kind = query.get("kind", ["video"])[0]
            name = unquote(query.get("name", ["upload"])[0]).replace("\\", "/").split("/")[-1]
            suffix = Path(name).suffix.lower()
            if kind != "video" or suffix not in {".mp4", ".mov", ".m4v", ".avi", ".mkv", ".webm"}:
                raise ValueError("Select a supported video")
            size = int(self.headers.get("Content-Length", 0))
            if not 0 < size <= 8 * 1024**3:
                raise ValueError("Uploads must be nonempty and no larger than 8 GB")
            folder = state.root / "data/uploads"
            folder.mkdir(parents=True, exist_ok=True)
            target = folder / f"{uuid.uuid4().hex}{suffix}"
            try:
                with target.open("xb") as handle:
                    remaining = size
                    while remaining:
                        chunk = self.rfile.read(min(remaining, 1024 * 1024))
                        if not chunk:
                            raise ValueError("Upload was interrupted")
                        handle.write(chunk)
                        remaining -= len(chunk)
                self.respond(201, state.register_video(target, name))
            except Exception:
                target.unlink(missing_ok=True)
                raise

        def download(self, path, filename):
            size = path.stat().st_size
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
            self.send_header("Content-Length", str(size))
            self.end_headers()
            with path.open("rb") as handle:
                while chunk := handle.read(1024 * 1024):
                    self.wfile.write(chunk)

    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.daemon_threads = True
    return server
