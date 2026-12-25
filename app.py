"""Launch the local web app: .venv/bin/python app.py."""
import argparse
import webbrowser

from ui.server import AppState, create_server


def main():
    parser = argparse.ArgumentParser(description="VBTrack local web app")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    if not 0 <= args.port <= 65535:
        parser.error("port must be between 0 and 65535")
    state = AppState()
    try:
        server = create_server(state, args.port)
    except OSError as exc:
        parser.exit(2, f"Cannot start local server: {exc}. Try --port 8766.\n")
    url = f"http://127.0.0.1:{server.server_port}"
    print(f"VBTrack is running at {url}\nPress Ctrl+C to stop.", flush=True)
    if not args.no_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        state.cancel_active()
        server.server_close()


if __name__ == "__main__":
    main()
