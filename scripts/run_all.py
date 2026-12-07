"""Run the DocketBridge API and synthetic court portal together.

Usage (from the repository root):

    python scripts/run_all.py

Both services run in one Python process using separate Uvicorn servers on
127.0.0.1:8000 (application) and 127.0.0.1:9000 (synthetic portals).
"""

from __future__ import annotations

import argparse
import os
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _wait_for(url: str, timeout: float = 20.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=1.0) as response:
                if response.status == 200:
                    return True
        except (urllib.error.URLError, OSError):
            time.sleep(0.25)
    return False


def main() -> None:
    parser = argparse.ArgumentParser(description="Run DocketBridge and the synthetic portals")
    parser.add_argument("--host", default="127.0.0.1", help="Bind host for both servers")
    parser.add_argument("--public-host", default="127.0.0.1", help="Hostname used in generated URLs")
    parser.add_argument("--app-port", type=int, default=8000)
    parser.add_argument("--portal-port", type=int, default=9000)
    args = parser.parse_args()

    portal_url = f"http://{args.public_host}:{args.portal_port}"
    os.environ.setdefault("DOCKETBRIDGE_MOCK_PORTAL_URL", portal_url)
    os.environ.setdefault("DOCKETBRIDGE_GST_PORTAL_URL", f"{portal_url}/gst")
    allowed = os.environ.get("DOCKETBRIDGE_ALLOWED_REPLAY_HOSTS", "")
    hosts = [item for item in allowed.split(",") if item.strip()]
    for host in (args.public_host, "127.0.0.1", "localhost"):
        key = f"{host}:{args.portal_port}"
        if key not in hosts:
            hosts.append(key)
    os.environ["DOCKETBRIDGE_ALLOWED_REPLAY_HOSTS"] = ",".join(hosts)

    import uvicorn  # noqa: E402

    from app.main import app as api_app  # noqa: E402
    from mock_portal.main import app as portal_app  # noqa: E402

    portal_server = uvicorn.Server(
        uvicorn.Config(portal_app, host=args.host, port=args.portal_port, log_level="warning")
    )
    api_server = uvicorn.Server(
        uvicorn.Config(api_app, host=args.host, port=args.app_port, log_level="info")
    )

    threads = [
        threading.Thread(target=portal_server.run, name="mock-portal", daemon=True),
        threading.Thread(target=api_server.run, name="docketbridge-api", daemon=True),
    ]
    for thread in threads:
        thread.start()

    portal_health = f"{portal_url}/health"
    api_health = f"http://{args.public_host}:{args.app_port}/health"
    if not _wait_for(portal_health) or not _wait_for(api_health):
        print("One or more services failed to start. Check the logs above.", file=sys.stderr)
        sys.exit(1)

    print("")
    print("DocketBridge is running")
    print(f"  Dashboard:          http://{args.public_host}:{args.app_port}/")
    print(f"  API docs:           http://{args.public_host}:{args.app_port}/docs")
    print(f"  Synthetic portal:   {portal_url}/login")
    print(f"  Portal health:      {portal_health}")
    print("  Press Ctrl+C to stop both services.")
    print("")

    try:
        while True:
            time.sleep(0.5)
            if not all(thread.is_alive() for thread in threads):
                break
            if portal_server.should_exit or api_server.should_exit:
                break
    except KeyboardInterrupt:
        print("\nStopping services…")
    finally:
        portal_server.should_exit = True
        api_server.should_exit = True
        for thread in threads:
            thread.join(timeout=5)


if __name__ == "__main__":
    main()
