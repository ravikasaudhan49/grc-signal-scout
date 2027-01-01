"""Starts the app on this computer and opens it in the browser."""

import argparse
import threading
import webbrowser

import uvicorn

from signal_scout.web.runs import Runs
from signal_scout.web.server import create_app

HOST = "127.0.0.1"  # never reachable from other computers


def main() -> None:
    parser = argparse.ArgumentParser(description="Research companies and tier them as sales leads.")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--no-browser", action="store_true", help="do not open the browser")
    args = parser.parse_args()

    url = f"http://{HOST}:{args.port}"
    print(f"Signal Scout is running at {url} (press Ctrl+C to quit)")
    if not args.no_browser:
        threading.Timer(1, webbrowser.open, [url]).start()
    app = create_app(Runs())
    # Live pages keep a connection open, so quitting must not wait for them.
    uvicorn.run(app, host=HOST, port=args.port, log_level="warning", timeout_graceful_shutdown=1)


if __name__ == "__main__":
    main()
