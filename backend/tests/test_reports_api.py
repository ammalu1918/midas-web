import json
from datetime import UTC, datetime
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from midas_web.core.config import Settings
from midas_web.main import create_app
from midas_web.reporting.a2a_client import A2AClient
from midas_web.reporting.jobs import JobService
from test_auth import ENV, FakeVerifier, start

HEADERS = {"X-Requested-With": "midas-web"}
TOKEN = "s3cr3t-token-value"
URL = "http://agent.internal:9999/"
NOW = datetime(2026, 12, 2, 15, 0, tzinfo=UTC)  # Wednesday; the last Friday is 2026-11-27


class FakeAgent:
    """Fake A2A server speaking JSON-RPC over an httpx MockTransport."""

    def __init__(self) -> None:
        self.sends: list[dict[str, Any]] = []
        self.requests = 0
        self.state = "submitted"
        self.artifact = "weekly-report"
        self.text = "# Report\n\nBody"
        self.down = False
        self.status = 200

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests += 1
        if self.down:
            raise httpx.ConnectError("refused http://agent.internal:9999/")
        if self.status != 200:
            return httpx.Response(self.status, text="bad token s3cr3t-token-value")
        body = json.loads(request.content)
        if body["method"] == "message/send":
            self.sends.append(body["params"]["message"]["parts"][0]["data"])
            result: dict[str, Any] = {
                "id": f"task-{len(self.sends)}",
                "status": {"state": "submitted"},
            }
        else:
            result = {"id": body["params"]["id"], "status": {"state": self.state}}
            if self.state == "completed":
                result["artifacts"] = [
                    {"name": self.artifact, "parts": [{"kind": "text", "text": self.text}]}
                ]
        return httpx.Response(200, json={"jsonrpc": "2.0", "id": "1", "result": result})


def make() -> tuple[TestClient, FakeVerifier, FakeAgent]:
    agent = FakeAgent()
    http = httpx.AsyncClient(transport=httpx.MockTransport(agent))
    a2a = A2AClient(URL, TOKEN, http)
    service = JobService(a2a, clock=lambda: NOW)
    verifier = FakeVerifier()
    app = create_app(Settings.from_env(ENV), verifier=verifier, job_service=service)
    return TestClient(app, follow_redirects=False), verifier, agent


def sign_in(client: TestClient, verifier: FakeVerifier, email: str = "a@x.com") -> None:
    verifier.claims = {"email": email, "email_verified": True}
    state = start(client)
    assert client.get(f"/auth/callback?code=c&state={state}").status_code in (302, 307)


def signed_in() -> tuple[TestClient, FakeVerifier, FakeAgent]:
    client, verifier, agent = make()
    sign_in(client, verifier)
    return client, verifier, agent


def test_weekly_request_starts_job_with_last_friday_and_shortlist_10() -> None:
    client, _, agent = signed_in()
    resp = client.post("/api/reports/weekly", headers=HEADERS)
    assert resp.status_code == 202
    body = resp.json()
    assert body["kind"] == "weekly" and body["status"] == "queued" and body["id"]
    assert "report" not in body
    assert agent.sends == [{"as_of": "2026-11-27", "shortlist": 10, "team": False}]


def test_job_completes_with_weekly_artifact_markdown() -> None:
    client, _, agent = signed_in()
    job = client.post("/api/reports/weekly", headers=HEADERS).json()
    agent.state = "working"
    assert client.get(f"/api/jobs/{job['id']}").json()["status"] == "running"
    agent.state = "completed"
    resp = client.get(f"/api/jobs/{job['id']}")
    assert resp.status_code == 200
    assert resp.json() == {
        "id": job["id"],
        "kind": "weekly",
        "status": "completed",
        "report": {"markdown": agent.text},
    }


def test_weekly_cached_per_week() -> None:
    client, _, agent = signed_in()
    first = client.post("/api/reports/weekly", headers=HEADERS).json()
    second = client.post("/api/reports/weekly", headers=HEADERS)
    assert second.status_code == 202
    assert second.json()["id"] == first["id"]
    assert len(agent.sends) == 1


def test_agent_down_fails_job_without_leaking() -> None:
    client, _, agent = signed_in()
    agent.down = True
    resp = client.post("/api/reports/weekly", headers=HEADERS)
    assert resp.status_code == 202
    assert resp.json()["status"] == "failed"
    assert resp.json()["message"]
    for leak in (TOKEN, "agent.internal", "refused"):
        assert leak not in resp.text


def test_agent_401_and_failed_task_fail_job_without_leaking() -> None:
    client, _, agent = signed_in()
    agent.status = 401
    resp = client.post("/api/reports/weekly", headers=HEADERS)
    assert resp.json()["status"] == "failed"
    assert TOKEN not in resp.text and "bad token" not in resp.text
    agent.status = 200
    job = client.post("/api/reports/ticker", json={"ticker": "msft"}, headers=HEADERS).json()
    agent.state = "failed"
    got = client.get(f"/api/jobs/{job['id']}")
    assert got.json()["status"] == "failed" and "report" not in got.json()
    assert TOKEN not in got.text and "agent.internal" not in got.text


def test_valid_ticker_is_uppercased_and_sent_alone() -> None:
    client, _, agent = signed_in()
    resp = client.post("/api/reports/ticker", json={"ticker": "aapl"}, headers=HEADERS)
    assert resp.status_code == 202
    assert resp.json()["kind"] == "ticker"
    assert agent.sends == [{"tickers": ["AAPL"]}]


@pytest.mark.parametrize("ticker", ["", "   ", "TOOLONGXYZ", "ABCDEFGHI", "AA PL", "AAPL1", "A..B", "A.B.C", ".A", "A.", "<b>", "ß", "ſ"])
def test_invalid_ticker_is_422_and_agent_untouched(ticker: str) -> None:
    client, _, agent = signed_in()
    resp = client.post("/api/reports/ticker", json={"ticker": ticker}, headers=HEADERS)
    assert resp.status_code == 422
    assert resp.json()["error"]["code"] == "VALIDATION_ERROR"
    assert agent.requests == 0


@pytest.mark.parametrize("payload", [{}, {"ticker": 5}, {"ticker": None}])
def test_malformed_ticker_body_is_422(payload: dict[str, Any]) -> None:
    client, _, agent = signed_in()
    resp = client.post("/api/reports/ticker", json=payload, headers=HEADERS)
    assert resp.status_code == 422
    assert resp.json()["error"]["code"] == "VALIDATION_ERROR"
    assert agent.requests == 0


def test_ticker_not_in_universe_is_rejected() -> None:
    client, _, agent = signed_in()
    job = client.post("/api/reports/ticker", json={"ticker": "ZZZZ"}, headers=HEADERS).json()
    agent.state = "rejected"
    got = client.get(f"/api/jobs/{job['id']}").json()
    assert got["status"] == "rejected" and "not covered" in got["message"]
    assert "report" not in got


def test_ticker_completed_returns_ticker_report() -> None:
    client, _, agent = signed_in()
    job = client.post("/api/reports/ticker", json={"ticker": "AAPL"}, headers=HEADERS).json()
    agent.state, agent.artifact, agent.text = "completed", "ticker-report", "# AAPL"
    got = client.get(f"/api/jobs/{job['id']}").json()
    assert got["status"] == "completed" and got["report"] == {"markdown": "# AAPL"}


def test_concurrency_limit_is_429() -> None:
    client, _, agent = signed_in()
    client.post("/api/reports/ticker", json={"ticker": "AAPL"}, headers=HEADERS)
    resp = client.post("/api/reports/ticker", json={"ticker": "MSFT"}, headers=HEADERS)
    assert resp.status_code == 429
    assert resp.json()["error"]["code"] == "TOO_MANY_JOBS"
    assert agent.sends == [{"tickers": ["AAPL"]}]


def test_job_never_exposes_owner_or_task_id() -> None:
    client, _, _ = signed_in()
    job = client.post("/api/reports/ticker", json={"ticker": "AAPL"}, headers=HEADERS).json()
    assert set(job) <= {"id", "kind", "status", "message", "report"}
    assert "a@x.com" not in json.dumps(job) and "task-1" not in json.dumps(job)


def test_other_users_ticker_job_is_404_and_unknown_is_404() -> None:
    client, verifier, _ = signed_in()
    job = client.post("/api/reports/ticker", json={"ticker": "AAPL"}, headers=HEADERS).json()
    client.cookies.clear()
    sign_in(client, verifier, "b@x.com")
    resp = client.get(f"/api/jobs/{job['id']}")
    assert resp.status_code == 404 and resp.json()["error"]["code"] == "NOT_FOUND"
    assert client.get("/api/jobs/nope").status_code == 404


def test_weekly_job_visible_to_other_users() -> None:
    client, verifier, _ = signed_in()
    job = client.post("/api/reports/weekly", headers=HEADERS).json()
    client.cookies.clear()
    sign_in(client, verifier, "b@x.com")
    assert client.get(f"/api/jobs/{job['id']}").status_code == 200


def test_unauthenticated_is_401_and_nothing_reaches_agent() -> None:
    client, _, agent = make()
    for resp in (
        client.post("/api/reports/weekly"),
        client.post("/api/reports/ticker", json={"ticker": "AAPL"}),
        client.get("/api/jobs/x"),
    ):
        assert resp.status_code == 401
        assert resp.json()["error"]["code"] == "UNAUTHENTICATED"
    assert agent.requests == 0


def test_missing_csrf_header_is_403() -> None:
    client, _, agent = signed_in()
    for resp in (
        client.post("/api/reports/weekly"),
        client.post("/api/reports/ticker", json={"ticker": "AAPL"}),
    ):
        assert resp.status_code == 403
        assert resp.json()["error"]["code"] == "CSRF"
    assert agent.requests == 0
