from typing import Any
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi.testclient import TestClient
from midas_web.core.auth import OidcError
from midas_web.core.config import Settings
from midas_web.main import create_app

ENV = {
    "GOOGLE_CLIENT_ID": "cid",
    "GOOGLE_CLIENT_SECRET": "csecret",
    "MIDAS_WEB_SESSION_SECRET": "s" * 32,
    "MIDAS_WEB_DATABASE_URL": "set per test by conftest",
    "MIDAS_WEB_BASE_URL": "http://localhost:8000",
}


class FakeVerifier:
    def __init__(self) -> None:
        self.claims: dict[str, Any] = {"email": "a@x.com", "email_verified": True}
        self.fail = False
        self.redirect_uri = ""
        self.nonce = ""
        self.nonce_override: str | None = None
        self.exchanges: list[tuple[str, str, str]] = []

    def authorization_url(
        self, state: str, nonce: str, code_challenge: str, redirect_uri: str
    ) -> str:
        self.redirect_uri = redirect_uri
        self.nonce = nonce
        return (
            "https://accounts.example/auth"
            f"?state={state}&nonce={nonce}&code_challenge={code_challenge}"
        )

    async def exchange(
        self, code: str, code_verifier: str, redirect_uri: str
    ) -> dict[str, Any]:
        self.exchanges.append((code, code_verifier, redirect_uri))
        if self.fail:
            raise OidcError("boom secret-detail")
        nonce = self.nonce if self.nonce_override is None else self.nonce_override
        return {**self.claims, "nonce": nonce}


def make(env: dict[str, str] | None = None) -> tuple[TestClient, FakeVerifier]:
    verifier = FakeVerifier()
    app = create_app(Settings.from_env(env or ENV), verifier=verifier)
    return TestClient(app, follow_redirects=False), verifier


def start(client: TestClient) -> str:
    resp = client.get("/auth/login")
    assert resp.status_code in (302, 307)
    return parse_qs(urlparse(resp.headers["location"]).query)["state"][0]


def test_login_redirects_with_pkce_state_nonce() -> None:
    client, verifier = make()
    resp = client.get("/auth/login")
    assert resp.headers["location"].startswith("https://accounts.example/auth")
    q = parse_qs(urlparse(resp.headers["location"]).query)
    assert q["state"][0] and q["nonce"][0] and q["code_challenge"][0]
    assert verifier.redirect_uri == "http://localhost:8000/auth/callback"


def test_successful_sign_in() -> None:
    client, verifier = make()
    state = start(client)
    resp = client.get("/auth/callback", params={"code": "c1", "state": state})
    assert resp.status_code in (302, 307)
    assert resp.headers["location"] == "http://localhost:8000/"
    cookie = resp.headers["set-cookie"].lower()
    assert "httponly" in cookie
    assert "samesite=lax" in cookie
    assert "secure" not in cookie
    me = client.get("/api/me")
    assert me.status_code == 200
    assert me.json() == {"email": "a@x.com", "is_admin": False}
    assert verifier.exchanges[0][0] == "c1"
    assert verifier.exchanges[0][2] == "http://localhost:8000/auth/callback"


def test_cookie_secure_when_https() -> None:
    env = {**ENV, "MIDAS_WEB_BASE_URL": "https://midas.example.com"}
    client, _ = make(env)
    resp = client.get("/auth/login")
    assert "secure" in resp.headers["set-cookie"].lower()


def test_email_is_case_insensitive() -> None:
    client, verifier = make()
    verifier.claims = {"email": "B@X.com", "email_verified": True}
    state = start(client)
    client.get("/auth/callback", params={"code": "c", "state": state})
    assert client.get("/api/me").json() == {"email": "b@x.com", "is_admin": False}


def test_email_not_on_allowlist() -> None:
    client, verifier = make()
    verifier.claims = {"email": "evil@x.com", "email_verified": True}
    state = start(client)
    resp = client.get("/auth/callback", params={"code": "c", "state": state})
    assert resp.headers["location"] == "http://localhost:8000/?error=not_allowed"
    assert client.get("/api/me").status_code == 401


@pytest.mark.parametrize("verified", [False, None, "true"])
def test_unverified_email(verified: Any) -> None:
    client, verifier = make()
    verifier.claims = {"email": "a@x.com", "email_verified": verified}
    state = start(client)
    resp = client.get("/auth/callback", params={"code": "c", "state": state})
    assert resp.headers["location"] == "http://localhost:8000/?error=login_failed"
    assert client.get("/api/me").status_code == 401


def test_nonce_mismatch_is_rejected() -> None:
    client, verifier = make()
    state = start(client)
    verifier.nonce_override = "other"
    resp = client.get("/auth/callback", params={"code": "c", "state": state})
    assert resp.headers["location"] == "http://localhost:8000/?error=login_failed"
    assert client.get("/api/me").status_code == 401


def test_bad_state_is_rejected_without_exchange() -> None:
    client, verifier = make()
    start(client)
    resp = client.get("/auth/callback", params={"code": "c", "state": "wrong"})
    assert resp.headers["location"] == "http://localhost:8000/?error=login_failed"
    assert verifier.exchanges == []
    assert client.get("/api/me").status_code == 401


def test_callback_without_login_is_rejected() -> None:
    client, _ = make()
    resp = client.get("/auth/callback", params={"code": "c", "state": "x"})
    assert resp.headers["location"] == "http://localhost:8000/?error=login_failed"


def test_exchange_failure_leaks_nothing() -> None:
    client, verifier = make()
    verifier.fail = True
    state = start(client)
    resp = client.get("/auth/callback", params={"code": "c", "state": state})
    assert resp.headers["location"] == "http://localhost:8000/?error=login_failed"
    assert "secret-detail" not in resp.text
    assert client.get("/api/me").status_code == 401


def test_replayed_state_is_rejected() -> None:
    client, verifier = make()
    state = start(client)
    client.get("/auth/callback", params={"code": "c", "state": state})
    client.post("/auth/logout", headers={"X-Requested-With": "midas-web"})
    resp = client.get("/auth/callback", params={"code": "c", "state": state})
    assert resp.headers["location"] == "http://localhost:8000/?error=login_failed"
    assert len(verifier.exchanges) == 1
    assert client.get("/api/me").status_code == 401


def test_me_unauthenticated_shape() -> None:
    client, _ = make()
    resp = client.get("/api/me")
    assert resp.status_code == 401
    body = resp.json()
    assert body["error"]["code"] == "UNAUTHENTICATED"
    assert body["error"]["message"]


def test_logout_clears_session() -> None:
    client, _ = make()
    state = start(client)
    client.get("/auth/callback", params={"code": "c", "state": state})
    assert client.get("/api/me").status_code == 200
    resp = client.post("/auth/logout", headers={"X-Requested-With": "midas-web"})
    assert resp.status_code in (200, 204)
    assert client.get("/api/me").status_code == 401


def test_logout_requires_csrf_header() -> None:
    client, _ = make()
    state = start(client)
    client.get("/auth/callback", params={"code": "c", "state": state})
    resp = client.post("/auth/logout")
    assert resp.status_code == 403
    assert resp.json()["error"]["code"] == "CSRF"
    assert client.get("/api/me").status_code == 200


def test_non_ascii_state_is_login_failed_not_500() -> None:
    client, _ = make()
    start(client)
    resp = client.get("/auth/callback", params={"code": "c", "state": "é"})
    assert resp.status_code == 302, resp.status_code
    assert "error=login_failed" in resp.headers["location"]


def test_unknown_api_path_requires_session() -> None:
    client, _ = make()
    resp = client.get("/api/does-not-exist")
    assert resp.status_code == 401, resp.status_code
