import socket
import threading
import time
from collections.abc import Iterator

import httpx
import pytest
import uvicorn
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app

TEST_TOKEN = "test-secret-token"
TEST_EMAIL = "demo@payablesflow.test"
TEST_PASSWORD = "demo-password-test"
TEST_SESSION_SECRET = "test-session-secret-0123456789abcdef"


@pytest.fixture
def settings(tmp_path) -> Settings:
    return Settings(
        database_url=f"sqlite:///{tmp_path / 'test.db'}",
        mcp_bearer_token=TEST_TOKEN,
        mcp_allowed_hosts="127.0.0.1:*,localhost:*,testserver",
        mcp_allowed_origins="http://127.0.0.1:*,http://localhost:*,http://testserver",
        session_secret=TEST_SESSION_SECRET,
        demo_user_email=TEST_EMAIL,
        demo_user_password=TEST_PASSWORD,
        cookie_secure=False,
        cookie_samesite="lax",
        cors_origins="http://localhost:5173,http://127.0.0.1:5173,http://testserver",
    )


@pytest.fixture
def app(settings):
    return create_app(settings)


@pytest.fixture
def anon_client(app) -> Iterator[TestClient]:
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def client(anon_client) -> TestClient:
    response = anon_client.post(
        "/api/auth/login", json={"email": TEST_EMAIL, "password": TEST_PASSWORD}
    )
    assert response.status_code == 200, response.text
    return anon_client


@pytest.fixture
def db_session(app):
    database = app.state.database
    database.create_all()
    with database.session_scope() as session:
        yield session
    database.dispose()


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@pytest.fixture
def live_server(app) -> Iterator[str]:
    port = _free_port()
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()

    base_url = f"http://127.0.0.1:{port}"
    deadline = time.time() + 10
    while time.time() < deadline:
        try:
            response = httpx.get(f"{base_url}/api/health", timeout=0.5)
            if response.status_code == 200:
                break
        except httpx.HTTPError:
            pass
        time.sleep(0.1)
    else:
        raise RuntimeError("Test server did not start in time")

    try:
        yield base_url
    finally:
        server.should_exit = True
        thread.join(timeout=10)
