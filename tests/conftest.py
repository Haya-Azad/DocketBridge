"""Pytest fixtures.

A real Uvicorn server for the synthetic portal is started on an ephemeral local
port so adapter, replay and verification tests exercise real sockets and real
cookies.  No external network access is required.
"""

from __future__ import annotations

import os
import socket
import tempfile
import threading
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]

_TMP_DIR = Path(tempfile.mkdtemp(prefix="docketbridge-tests-"))


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


PORTAL_PORT = _free_port()
PORTAL_URL = f"http://127.0.0.1:{PORTAL_PORT}"

os.environ.setdefault(
    "DOCKETBRIDGE_DATABASE_URL", f"sqlite:///{(_TMP_DIR / 'test.db').as_posix()}"
)
os.environ.setdefault("DOCKETBRIDGE_ENVIRONMENT", "test")
os.environ.setdefault("DOCKETBRIDGE_LOG_LEVEL", "WARNING")
os.environ.setdefault("DOCKETBRIDGE_MOCK_PORTAL_URL", PORTAL_URL)
os.environ.setdefault("DOCKETBRIDGE_GST_PORTAL_URL", f"{PORTAL_URL}/gst")
os.environ.setdefault(
    "DOCKETBRIDGE_ALLOWED_REPLAY_HOSTS",
    f"127.0.0.1:{PORTAL_PORT},localhost:{PORTAL_PORT}",
)
os.environ.setdefault("PORTAL_RATE_LIMIT_MAX", "10000")
os.environ.setdefault("PORTAL_RATE_LIMIT_WINDOW_SECONDS", "60")


@pytest.fixture(scope="session", autouse=True)
def live_portal_server():
    import uvicorn

    from mock_portal.main import app as portal_app
    from mock_portal.security import reset_state

    reset_state(rate_limit_max=10000)
    config = uvicorn.Config(
        portal_app, host="127.0.0.1", port=PORTAL_PORT, log_level="warning"
    )
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, name="test-mock-portal", daemon=True)
    thread.start()

    deadline = time.time() + 20
    while time.time() < deadline and not server.started:
        time.sleep(0.05)
    if not server.started:
        raise RuntimeError("Synthetic test portal failed to start")

    yield server

    server.should_exit = True
    thread.join(timeout=10)


@pytest.fixture(autouse=True)
def clean_state():
    from app.database import init_db
    from mock_portal.security import reset_state

    init_db(reset=True)
    reset_state(rate_limit_max=10000)
    yield
    reset_state(rate_limit_max=10000)


@pytest.fixture()
def client(clean_state):
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture()
def portal_client(clean_state):
    from fastapi.testclient import TestClient

    from mock_portal.main import app as portal_app

    with TestClient(portal_app) as test_client:
        yield test_client


@pytest.fixture()
def settings():
    from app.config import settings as app_settings

    return app_settings
