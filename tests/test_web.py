import json
from pathlib import Path
import tempfile
import threading
import time
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import cv2
import numpy as np

from ui.server import AppState, create_server


class WebTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.root = Path(cls.temp.name)
        cls.video = cls.root / "test.avi"
        writer = cv2.VideoWriter(str(cls.video), cv2.VideoWriter_fourcc(*"MJPG"), 60, (160, 120))
        if not writer.isOpened():
            raise RuntimeError("Cannot create synthetic video")
        for index in range(200):
            frame = np.zeros((120, 160, 3), np.uint8)
            if 20 <= index < 150:
                left = 12 + 76 * ((index // 10) % 2)
                frame[18:96, left:left + 55] = 255
            writer.write(frame)
        writer.release()
        cls.state = AppState(cls.root)
        cls.server = create_server(cls.state, 0)
        cls.url = f"http://127.0.0.1:{cls.server.server_port}"
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.state.cancel_active()
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(2)
        cls.temp.cleanup()

    def request(self, path, data=None, raw=None, token=True, headers=None):
        request_headers = {"X-VBTrack-Token": self.state.token} if token else {}
        if headers:
            request_headers.update(headers)
        body = raw if raw is not None else json.dumps(data).encode() if data is not None else None
        with urlopen(Request(self.url + path, data=body, headers=request_headers), timeout=10) as response:
            return response.status, response.read(), response.headers

    def upload_video(self):
        return json.loads(self.request("/api/upload?kind=video&name=synthetic.avi", raw=self.video.read_bytes())[1])

    def set_court(self, video):
        points = [[.05, .9], [.95, .9], [.95, .1], [.05, .1]]
        self.request("/api/court", {"video_id": video["id"], "points": points})

    def wait_job(self, ident):
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            data = json.loads(self.request(f"/api/jobs/{ident}")[1])
            if data["status"] != "running":
                return data
            time.sleep(.02)
        self.fail("Analysis did not finish")

    def test_motion_clips_review_and_export(self):
        video = self.upload_video()
        self.set_court(video)
        _, raw, headers = self.request(f"/api/videos/{video['id']}/frame?index=35")
        self.assertEqual(headers["Content-Type"], "image/jpeg")
        self.assertIsNotNone(cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR))
        job = json.loads(self.request("/api/jobs", {"video_id": video["id"]})[1])
        result = self.wait_job(job["id"])
        self.assertEqual(result["status"], "complete", result)
        self.assertEqual(len(result["clips"]), 1)
        self.assertIn("clips.json", result["artifacts"])
        original_flags = result["clips"][0]["review_flags"]
        self.assertTrue(original_flags)
        edits = [{"id": 1, "start_frame": 1, "end_frame": 8, "selected": True, "reviewed":False}]
        result = json.loads(self.request(f"/api/jobs/{job['id']}/clips", {"revision": 0, "clips": edits})[1])
        self.assertEqual(result["clips_revision"], 1)
        self.assertEqual(result["review_remaining"], 1)
        self.assertEqual(result["clips"][0]["review_flags"], original_flags)
        with self.assertRaises(HTTPError) as error:
            self.request(f"/api/jobs/{job['id']}/clips", {"revision": 0, "clips": edits})
        self.assertEqual(error.exception.code, 409)
        with self.assertRaises(HTTPError) as error:
            self.request(f"/api/jobs/{job['id']}/clips", {"revision": 1,
                "clips": [{"id": 1, "start_frame": 8, "end_frame": 1, "selected": True}]})
        self.assertEqual(error.exception.code, 400)
        result = json.loads(self.request(f"/api/jobs/{job['id']}/clips/export", {"revision": 1, "clips": edits})[1])
        deadline = time.monotonic() + 10
        while result["export"]["status"] == "running" and time.monotonic() < deadline:
            time.sleep(.02)
            result = json.loads(self.request(f"/api/jobs/{job['id']}")[1])
        self.assertEqual(result["export"]["status"], "complete", result)
        filename = result["export"]["files"][0]
        raw = self.request(f"/api/jobs/{job['id']}/clips/files/{filename}")[1]
        downloaded = self.root / "downloaded.mp4"; downloaded.write_bytes(raw)
        capture = cv2.VideoCapture(str(downloaded))
        try:
            self.assertEqual(capture.get(cv2.CAP_PROP_FRAME_COUNT), 7)
        finally:
            capture.release()
        manifest = json.loads(self.request(f"/api/jobs/{job['id']}/files/clips.json")[1])
        for key, value in edits[0].items():
            self.assertEqual(manifest["clips"][0][key], value)
        self.assertEqual(manifest["clips"][0]["review_flags"], original_flags)
        self.assertFalse(manifest["proposals"][0]["reviewed"])
        resolved = json.loads(self.request(f"/api/jobs/{job['id']}/clips", {"revision":2,
            "clips":[{**edits[0], "reviewed":True, "review_flags":[{"code":"forged"}]}]})[1])
        self.assertEqual(resolved["review_remaining"], 0)
        self.assertFalse(resolved["clips"][0]["needs_review"])
        self.assertEqual(resolved["clips"][0]["review_flags"], original_flags)

    def test_upload_and_settings_validation(self):
        for path, raw in [("/api/upload?kind=video&name=bad.mp4", b"not a video"),
                          ("/api/upload?kind=video&name=bad.txt", b"text")]:
            with self.assertRaises(HTTPError) as error:
                self.request(path, raw=raw)
            self.assertEqual(error.exception.code, 400)
        video = self.upload_video()
        self.set_court(video)
        with self.assertRaises(HTTPError) as error:
            self.request("/api/jobs", {"video_id": video["id"], "court_settings": {"motion_percent": "nan"}})
        self.assertEqual(error.exception.code, 400)
        with self.assertRaises(HTTPError) as error:
            self.request("/api/upload?kind=model&name=fixture.pt", raw=b"unused")
        self.assertEqual(error.exception.code, 400)
        with self.assertRaises(HTTPError):
            self.request(f"/api/videos/{video['id']}/frame?index=999")

    def test_origin_token_and_path_checks(self):
        for headers, token in [({}, False), ({"Origin": "https://example.com"}, True)]:
            with self.assertRaises(HTTPError) as error:
                self.request("/api/flight-speed", {"seconds": 1}, headers=headers, token=token)
            self.assertEqual(error.exception.code, 403)
        with self.assertRaises(HTTPError) as error:
            self.request("/", headers={"Host": "example.com"})
        self.assertEqual(error.exception.code, 403)
        with self.assertRaises(HTTPError) as error:
            self.request("/../AGENTS.md")
        self.assertEqual(error.exception.code, 404)

    def test_court_job_without_weights_and_saved_reference(self):
        video = self.upload_video()
        request = {"video_id": video["id"], "method": "court_zone_motion",
                   "court_settings": {"minimum_seconds": .2}}
        with self.assertRaises(HTTPError) as missing:
            self.request("/api/jobs", request)
        self.assertEqual(missing.exception.code, 400)
        self.set_court(video)
        _, body, _ = self.request("/api/jobs", request)
        result = self.wait_job(json.loads(body)["id"])
        self.assertEqual(result["status"], "complete", result)
        self.assertEqual(result["summary"]["frames"], 200)
        self.assertIn("motion.csv", result["artifacts"])
        self.assertNotIn("trajectory.csv", result["artifacts"])
        ident = result["id"]
        reference = {"complete": True, "points": [{"start_frame": 2, "end_frame": 5},
                                                   {"start_frame": 10, "end_frame": 12}]}
        clips = [{"id": 100, "start_frame": 1, "end_frame": 6, "selected": True}]
        _, body, _ = self.request(f"/api/jobs/{ident}/clips", {
            "revision": result["clips_revision"], "clips": clips, "reference": reference})
        saved = json.loads(body)
        self.assertEqual(saved["evaluation"]["whole_points"], 1)
        self.assertEqual(saved["evaluation"]["missed_points"], 1)
        self.assertTrue(result["gap_evidence"])
        restored = {"id": 101, "start_frame": 10, "end_frame": 12, "selected": True, "restored": True}
        _, body, _ = self.request(f"/api/jobs/{ident}/clips", {
            "revision": saved["clips_revision"], "clips": clips + [restored]})
        recovered = json.loads(body)
        self.assertEqual(recovered["evaluation"]["whole_points"], 2)
        self.assertEqual(recovered["evaluation"]["missed_points"], 0)
        self.assertEqual(recovered["clips"][-1]["source"], "restored_gap")
        self.assertEqual(recovered["clips"][-1]["review_flags"][0]["code"], "restored_gap")
        self.assertEqual(recovered["gap_evidence"], result["gap_evidence"])
        _, body, _ = self.request("/api/jobs", request)
        rerun = self.wait_job(json.loads(body)["id"])
        self.assertEqual(rerun["reference"], reference)

    def test_static_ui_and_flight_calculations(self):
        status, html, _ = self.request("/")
        self.assertEqual(status, 200)
        self.assertNotIn(b"__APP_TOKEN__", html)
        self.assertIn(b'id="settings"', html)
        self.assertIn(b'id="export-clips"', html)
        self.assertNotIn(b'data-panel=', html)
        self.assertNotIn(b"Import weights", html)
        for path in ("/app.js", "/review.js", "/style.css"):
            self.assertEqual(self.request(path)[0], 200)
        for timing in [{"mode": "seconds", "seconds": .75},
                       {"mode": "frames", "hit_frame": 10, "landing_frame": 55, "fps": 60}]:
            result = json.loads(self.request("/api/flight-speed", {"start_m": [0, 0], "end_m": [0, 15], **timing})[1])
            self.assertEqual(result["average_horizontal_mps"], 20)
        with self.assertRaises(HTTPError):
            self.request("/api/flight-speed", {"start_m": [0, 0], "end_m": [0, 15], "mode": "frames", "hit_frame": 55, "landing_frame": 10, "fps": 60})


if __name__ == "__main__":
    unittest.main()
