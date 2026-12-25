"""Temporary local app with a source ready for court selection."""

import argparse
import json
from pathlib import Path
import threading

import cv2
import numpy as np

from tests.test_web import WebTests


def synthetic_source(video):
    writer = cv2.VideoWriter(str(video), cv2.VideoWriter_fourcc(*"MJPG"), 20, (480, 270))
    if not writer.isOpened():
        raise RuntimeError("Cannot write the court motion fixture")
    for index in range(400):
        frame = np.full((270, 480, 3), 20, np.uint8)
        cv2.rectangle(frame, (20, 24), (460, 247), (85, 85, 85), 2)
        if 50 <= index < 120 or 230 <= index < 330:
            for x, y in ((70, 55), (201, 55), (330, 55), (75, 164), (199, 164), (332, 164)):
                shift = int(25 * np.sin(index / 2))
                cv2.rectangle(frame, (x + shift, y), (x + shift + 58, y + 62), (210, 210, 210), -1)
        writer.write(frame)
    writer.release()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--video", type=Path, help="Preview an existing local source instead of generating one")
    args = parser.parse_args()
    WebTests.setUpClass()
    video = args.video
    if video is None:
        video = WebTests.root / "court-motion-fixture.avi"
        synthetic_source(video)
    info = WebTests.state.register_video(video, video.name)
    bootstrap = (
        "<script>video=" + json.dumps(info) + ";"
        '$("filename").textContent=video.name;$("seek").max=video.frames-1;'
        '$("frame-index").max=video.frames-1;$("flight-fps").value=video.fps;'
        '$("meta-resolution").textContent=`${video.width} × ${video.height}`;'
        '$("meta-fps").textContent=`${video.fps} fps`;'
        '$("meta-duration").textContent=`${video.duration_s} s`;'
        '$("meta-frames").textContent=`${video.frames} frames`;'
        'controls();showFrame(0).catch(showError);</script>'
    ).encode()

    base_handler = WebTests.server.RequestHandlerClass

    class FixtureHandler(base_handler):
        def respond(self, status, body, content_type="application/json", headers=None):
            if content_type.startswith("text/html"):
                body = body.replace(b"</body>", bootstrap + b"</body>")
            super().respond(status, body, content_type, headers)

    WebTests.server.RequestHandlerClass = FixtureHandler
    print(json.dumps({"url": WebTests.url, "video": str(video)}), flush=True)
    try:
        threading.Event().wait()
    except KeyboardInterrupt:
        pass
    finally:
        WebTests.tearDownClass()


if __name__ == "__main__":
    main()
