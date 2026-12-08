"""Test harness (P15): own database, truncate per test, own mock world.

Tests never use the live worker or the live mock world.
"""

import os
import socket
import subprocess
import sys
import time
import urllib.request
from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session, sessionmaker

from relay.config import get_settings
from relay.db import make_engine
from relay.models import Base

ROOT = Path(__file__).resolve().parents[1]
TABLES = ", ".join(t.name for t in reversed(Base.metadata.sorted_tables))


def _test_db_url() -> str:
    return os.environ.get("TEST_DATABASE_URL") or get_settings().test_database_url


@pytest.fixture(scope="session")
def db_engine() -> Iterator[Engine]:
    url = _test_db_url()
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "migrations"))
    cfg.set_main_option("sqlalchemy.url", url)
    cfg.attributes["configure_logger"] = False
    command.upgrade(cfg, "head")
    engine = make_engine(url)
    yield engine
    engine.dispose()


def truncate_all(engine: Engine) -> None:
    with engine.begin() as conn:
        conn.execute(text(f"TRUNCATE {TABLES} RESTART IDENTITY CASCADE"))


@pytest.fixture
def db(db_engine: Engine) -> Iterator[sessionmaker[Session]]:
    """Truncates every table, then yields a session factory bound to relay_test."""
    truncate_all(db_engine)
    yield sessionmaker(bind=db_engine, expire_on_commit=False)


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="session")
def mock_world_server() -> Iterator[str]:
    port = _free_port()
    proc = subprocess.Popen(
        [sys.executable, str(ROOT / "scripts" / "mock_world.py"), "--port", str(port)],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    url = f"http://127.0.0.1:{port}"
    deadline = time.monotonic() + 10
    while True:
        try:
            urllib.request.urlopen(f"{url}/health", timeout=1)
            break
        except OSError:
            if time.monotonic() > deadline or proc.poll() is not None:
                proc.kill()
                raise RuntimeError("test mock world did not start") from None
            time.sleep(0.1)
    yield url
    proc.terminate()
    proc.wait(timeout=5)


@pytest.fixture
def mock_world(mock_world_server: str) -> str:
    """Base URL of the test mock world, reset before each test."""
    req = urllib.request.Request(f"{mock_world_server}/admin/reset", data=b"{}", method="POST")
    urllib.request.urlopen(req, timeout=5)
    return mock_world_server


@pytest.fixture
def client(db: sessionmaker[Session]):
    """API client bound to the test database. Sends the demo bearer token by default."""
    from fastapi.testclient import TestClient

    from relay.api.deps import get_db
    from relay.api.main import app

    def _get_db():
        session = db()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = _get_db
    token = get_settings().relay_api_token.get_secret_value()
    with TestClient(app, headers={"Authorization": f"Bearer {token}"}) as c:
        yield c
    app.dependency_overrides.clear()
