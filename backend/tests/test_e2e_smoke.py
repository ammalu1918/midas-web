"""Full journey through the real app: sign-in, reports, sign-out. No network."""

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
from conftest import make_store
from fastapi.testclient import TestClient
from midas_web.core.config import Settings
from midas_web.main import create_app
from midas_web.reporting.a2a_client import A2AClient
from midas_web.reporting.jobs import JobService
from test_auth import ENV, FakeVerifier, start

HEADERS = {"X-Requested-With": "midas-web"}
TOKEN = "e2e-a2a-bearer-token-9f3c"
NOW = datetime(2026, 12, 2, 15, 0, tzinfo=UTC)
WEEKLY = "# Weekly picks\n\nBuy things."
TICKER = "# AAPL\n\nApple analysis."


class Agent:
    """Fake A2A server: completes each task on the first poll."""

    def __init__(self) -> None:
        self.sends: list[dict[str, Any]] = []
        self.auth: list[str | None] = []
        self.kinds: dict[str, str] = {}

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.auth.append(request.headers.get("authorization"))
        body = json.loads(request.content)
        if body["method"] == "message/send":
            data = body["params"]["message"]["parts"][0]["data"]
            self.sends.append(data)
            task_id = f"task-{len(self.sends)}"
            self.kinds[task_id] = "ticker-report" if "tickers" in data else "weekly-report"
            result: dict[str, Any] = {"id": task_id, "status": {"state": "submitted"}}
        else:
            task_id = body["params"]["id"]
            text = TICKER if self.kinds[task_id] == "ticker-report" else WEEKLY
            result = {
                "id": task_id,
                "status": {"state": "completed"},
                "artifacts": [
                    {"name": self.kinds[task_id], "parts": [{"kind": "text", "text": text}]}
                ],
            }
        return httpx.Response(200, json={"jsonrpc": "2.0", "id": "1", "result": result})


class Browser:
    """Test client that records everything the browser would see."""

    def __init__(self, db: Path | None = None) -> None:
        self.agent = Agent()
        self.verifier = FakeVerifier()
        http = httpx.AsyncClient(transport=httpx.MockTransport(self.agent))
        a2a = A2AClient("http://agent.internal:9999/", TOKEN, http)
        store = None if db is None else make_store(db)
        service = JobService(a2a, clock=lambda: NOW, store=store)
        app = create_app(Settings.from_env(ENV), verifier=self.verifier, job_service=service)
        self.client = TestClient(app, follow_redirects=False)
        self.seen: list[httpx.Response] = []

    def request(self, method: str, url: str, **kwargs: Any) -> httpx.Response:
        resp = self.client.request(method, url, **kwargs)
        self.seen.append(resp)
        return resp

    def sign_in(self, email: str) -> httpx.Response:
        self.verifier.claims = {"email": email, "email_verified": True}
        state = start(self.client)
        return self.request("GET", f"/auth/callback?code=c&state={state}")

    def poll(self, job_id: str) -> dict[str, Any]:
        job: dict[str, Any] = {}
        for _ in range(5):
            job = self.request("GET", f"/api/jobs/{job_id}").json()
            if job["status"] == "completed":
                return job
        raise AssertionError(f"job {job_id} never completed: {job}")

    def assert_token_never_seen(self) -> None:
        for resp in self.seen:
            assert TOKEN not in resp.text
            assert all(TOKEN not in k + v for k, v in resp.headers.items())
        assert TOKEN not in json.dumps(dict(self.client.cookies))


def test_full_journey() -> None:
    b = Browser()
    assert b.request("GET", "/api/me").status_code == 401

    login = b.request("GET", "/auth/login")
    assert login.status_code in (302, 307)

    assert b.sign_in("a@x.com").status_code in (302, 307)
    me = b.request("GET", "/api/me")
    assert me.status_code == 200 and me.json() == {"email": "a@x.com", "is_admin": False}

    weekly = b.request("POST", "/api/reports/weekly", headers=HEADERS)
    assert weekly.status_code == 202
    assert b.poll(weekly.json()["id"])["report"] == {"markdown": WEEKLY}

    ticker = b.request("POST", "/api/reports/ticker", json={"ticker": "aapl"}, headers=HEADERS)
    assert ticker.status_code == 202
    assert b.poll(ticker.json()["id"])["report"] == {"markdown": TICKER}
    assert b.agent.sends[-1] == {"tickers": ["AAPL"]}

    assert b.request("POST", "/auth/logout", headers=HEADERS).status_code in (200, 204)
    assert b.request("GET", "/api/me").status_code == 401

    assert b.agent.auth and set(b.agent.auth) == {f"Bearer {TOKEN}"}
    b.assert_token_never_seen()


def test_saved_reports_survive_a_restart(tmp_path: Path) -> None:
    b = Browser(tmp_path / "r.db")
    b.sign_in("a@x.com")
    b.poll(b.request("POST", "/api/reports/weekly", headers=HEADERS).json()["id"])
    ticker = b.request("POST", "/api/reports/ticker", json={"ticker": "aapl"}, headers=HEADERS)
    b.poll(ticker.json()["id"])

    restarted = Browser(tmp_path / "r.db")
    restarted.sign_in("a@x.com")
    listed = restarted.request("GET", "/api/reports").json()["reports"]
    assert sorted(r["kind"] for r in listed) == ["ticker", "weekly"]
    kept = next(r for r in listed if r["kind"] == "weekly")
    assert restarted.request("GET", f"/api/reports/{kept['id']}").json()["markdown"] == WEEKLY
    again = restarted.request("POST", "/api/reports/weekly", headers=HEADERS).json()
    assert again["id"] == kept["id"] and again["status"] == "completed"
    assert restarted.agent.sends == []
    restarted.assert_token_never_seen()


def test_non_allowlisted_account_never_gets_a_session() -> None:
    b = Browser()
    resp = b.sign_in("evil@x.com")
    assert resp.headers["location"].endswith("?error=not_allowed")
    assert b.request("GET", "/api/me").status_code == 401
    assert b.request("POST", "/api/reports/weekly", headers=HEADERS).status_code == 401
    assert b.agent.sends == []
    b.assert_token_never_seen()
