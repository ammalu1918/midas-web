from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from fastapi.testclient import TestClient
from midas_web.core.api import require_csrf, require_user
from midas_web.core.config import Settings
from midas_web.main import create_app
from pydantic import BaseModel
from test_auth import ENV, FakeVerifier, start

HEADERS = {"X-Requested-With": "midas-web"}


class Payload(BaseModel):
    n: int


def make() -> tuple[TestClient, FakeVerifier, list[str]]:
    work: list[str] = []
    verifier = FakeVerifier()
    app = create_app(
        Settings.from_env(ENV), verifier=verifier, static_dir=Path("/nonexistent-dist")
    )
    router = APIRouter(
        prefix="/api/t", dependencies=[Depends(require_user), Depends(require_csrf)]
    )

    @router.get("/read")
    async def read() -> dict[str, bool]:
        work.append("read")
        return {"ok": True}

    @router.post("/write")
    async def write(body: Payload) -> dict[str, int]:
        work.append("write")
        return {"n": body.n}

    @router.get("/missing")
    async def missing() -> None:
        raise HTTPException(404, "nope")

    @router.get("/boom")
    async def boom() -> None:
        raise RuntimeError("secret internals /etc/passwd")

    app.include_router(router)
    client = TestClient(app, follow_redirects=False, raise_server_exceptions=False)
    return client, verifier, work


def sign_in(client: TestClient, verifier: FakeVerifier) -> None:
    state = start(client)
    client.get(f"/auth/callback?code=c&state={state}")


def assert_shape(body: dict[str, Any], code: str) -> None:
    assert set(body) == {"error"}
    assert body["error"]["code"] == code
    assert isinstance(body["error"]["message"], str) and body["error"]["message"]


def test_unauthenticated_gets_401_and_no_downstream_work() -> None:
    client, _, work = make()
    resp = client.get("/api/t/read")
    assert resp.status_code == 401
    assert_shape(resp.json(), "UNAUTHENTICATED")
    resp = client.post("/api/t/write", json={"n": 1})  # no CSRF header: 401 wins
    assert resp.status_code == 401
    assert resp.json()["error"]["code"] == "UNAUTHENTICATED"
    assert work == []


def test_missing_csrf_header_is_403_and_no_work() -> None:
    client, verifier, work = make()
    sign_in(client, verifier)
    resp = client.post("/api/t/write", json={"n": 1})
    assert resp.status_code == 403
    assert_shape(resp.json(), "CSRF")
    resp = client.post("/api/t/write", json={"n": 1}, headers={"X-Requested-With": "x"})
    assert resp.status_code == 403
    assert work == []


def test_valid_session_and_header_passes_and_get_needs_no_header() -> None:
    client, verifier, work = make()
    sign_in(client, verifier)
    assert client.get("/api/t/read").json() == {"ok": True}
    resp = client.post("/api/t/write", json={"n": 2}, headers=HEADERS)
    assert resp.status_code == 200 and resp.json() == {"n": 2}
    assert work == ["read", "write"]


def test_health_stays_open() -> None:
    client, _, _ = make()
    assert client.get("/api/health").status_code == 200


def test_error_shape_404_422_500() -> None:
    client, verifier, _ = make()
    sign_in(client, verifier)
    resp = client.get("/api/t/missing")
    assert resp.status_code == 404
    assert_shape(resp.json(), "NOT_FOUND")
    resp = client.post("/api/t/write", json={"n": "x"}, headers=HEADERS)
    assert resp.status_code == 422
    assert_shape(resp.json(), "VALIDATION_ERROR")
    assert resp.json()["error"]["details"]
    resp = client.get("/api/t/boom")
    assert resp.status_code == 500
    assert_shape(resp.json(), "INTERNAL")
    assert "secret" not in resp.text and "passwd" not in resp.text
    assert "Traceback" not in resp.text


def test_unknown_route_uses_error_shape() -> None:
    client, verifier, _ = make()
    sign_in(client, verifier)
    resp = client.get("/api/nope")
    assert resp.status_code == 404
    assert_shape(resp.json(), "NOT_FOUND")
