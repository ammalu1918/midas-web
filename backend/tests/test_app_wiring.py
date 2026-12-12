from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from midas_web.core.config import Settings
from midas_web.main import create_app
from test_auth import FakeVerifier, start

ENV = {
    "GOOGLE_CLIENT_ID": "cid",
    "GOOGLE_CLIENT_SECRET": "csecret",
    "MIDAS_WEB_SESSION_SECRET": "s" * 32,
    "MIDAS_WEB_DATABASE_URL": "set per test by conftest",
    "MIDAS_WEB_BASE_URL": "http://localhost:8000",
}


@pytest.fixture
def static_dir(tmp_path: Path) -> Path:
    root = tmp_path / "dist"
    (root / "assets").mkdir(parents=True)
    (root / "index.html").write_text("<html>INDEX</html>")
    (root / "assets" / "x.js").write_text("console.log('x')")
    (tmp_path / "secret.txt").write_text("TOPSECRET")
    return root


@pytest.fixture
def client(static_dir: Path) -> TestClient:
    return TestClient(create_app(Settings.from_env(ENV), static_dir=static_dir))


def test_root_serves_index(client: TestClient) -> None:
    resp = client.get("/")
    assert resp.status_code == 200
    assert "INDEX" in resp.text


def test_asset_served(client: TestClient) -> None:
    resp = client.get("/assets/x.js")
    assert resp.status_code == 200
    assert resp.text == "console.log('x')"


def test_unknown_path_falls_back_to_index(client: TestClient) -> None:
    resp = client.get("/ticker")
    assert resp.status_code == 200
    assert "INDEX" in resp.text


def test_unknown_api_path_is_json_404(static_dir: Path) -> None:
    app = create_app(Settings.from_env(ENV), verifier=FakeVerifier(), static_dir=static_dir)
    client = TestClient(app, follow_redirects=False)
    state = start(client)
    client.get(f"/auth/callback?code=c&state={state}")
    resp = client.get("/api/nope")
    assert resp.status_code == 404
    assert "INDEX" not in resp.text
    assert "error" in resp.json()


def test_unknown_auth_path_is_404(client: TestClient) -> None:
    resp = client.get("/auth/nope")
    assert resp.status_code == 404
    assert "INDEX" not in resp.text


@pytest.mark.parametrize(
    "path",
    ["/../secret.txt", "/%2e%2e/secret.txt", "/assets/../../secret.txt", "/assets/%2e%2e/%2e%2e/secret.txt"],
)
def test_path_traversal_never_leaks(client: TestClient, path: str) -> None:
    resp = client.get(path)
    assert "TOPSECRET" not in resp.text


def test_existing_routes_unaffected(client: TestClient) -> None:
    assert client.get("/api/health").json() == {"status": "ok"}


def test_no_static_dir_still_starts(tmp_path: Path) -> None:
    app = create_app(Settings.from_env(ENV), static_dir=tmp_path / "missing")
    client = TestClient(app)
    assert client.get("/api/health").status_code == 200
    assert client.get("/ticker").status_code == 404


def test_lifespan_closes_the_agent_client(
    monkeypatch: pytest.MonkeyPatch, static_dir: Path
) -> None:
    from midas_web import main

    closed: list[bool] = []

    class Spy(main.A2AClient):
        async def aclose(self) -> None:
            closed.append(True)
            await super().aclose()

    monkeypatch.setattr(main, "A2AClient", Spy)
    with TestClient(create_app(Settings.from_env(ENV), static_dir=static_dir)):
        assert closed == []
    assert closed == [True]


def test_nul_byte_path_falls_back_to_index(client: TestClient) -> None:
    resp = client.get("/assets/x%00.js")
    assert resp.status_code == 200
    assert "INDEX" in resp.text
