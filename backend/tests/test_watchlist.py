"""Watchlist storage and endpoints."""

import sqlite3
from datetime import timedelta
from pathlib import Path

from conftest import database_url, make_store
from fastapi.testclient import TestClient
from legacy_sqlite import SCRIPTS
from midas_web.core.config import Settings
from midas_web.core.import_sqlite import copy
from midas_web.core.store import ReportStore
from midas_web.main import create_app
from midas_web.market.watchlist import MAX_SYMBOLS
from midas_web.reporting.jobs import JobService
from test_auth import ENV, FakeVerifier
from test_history import NOW, saved
from test_jobs import FakeClient
from test_reports_api import HEADERS, sign_in

ALICE = "a@x.com"
BOB = "b@x.com"


def api(tmp_path: Path) -> tuple[TestClient, FakeVerifier, ReportStore, FakeClient]:
    store = make_store(tmp_path / "r.db")
    agent = FakeClient()
    verifier = FakeVerifier()
    app = create_app(
        Settings.from_env(ENV), verifier=verifier, job_service=JobService(agent, store=store)
    )
    return TestClient(app, follow_redirects=False), verifier, store, agent


def symbols(client: TestClient) -> list[str]:
    return [s["symbol"] for s in client.get("/api/watchlist").json()["symbols"]]


def add(client: TestClient, symbol: str) -> int:
    return client.post("/api/watchlist", json={"symbol": symbol}, headers=HEADERS).status_code


def test_requires_sign_in_and_csrf(tmp_path: Path) -> None:
    client, verifier, _, _ = api(tmp_path)
    assert client.get("/api/watchlist").status_code == 401
    assert add(client, "AAPL") == 401
    assert client.delete("/api/watchlist/AAPL", headers=HEADERS).status_code == 401
    sign_in(client, verifier, ALICE)
    assert client.post("/api/watchlist", json={"symbol": "AAPL"}).status_code == 403
    assert client.delete("/api/watchlist/AAPL").status_code == 403
    assert symbols(client) == []


def test_adding_and_removing(tmp_path: Path) -> None:
    client, verifier, _, _ = api(tmp_path)
    sign_in(client, verifier, ALICE)
    assert add(client, " aapl ") == 200
    assert add(client, "AAPL") == 200
    assert add(client, "brk.b") == 200
    assert symbols(client) == ["AAPL", "BRK.B"]
    assert client.delete("/api/watchlist/aapl", headers=HEADERS).status_code == 204
    assert client.delete("/api/watchlist/aapl", headers=HEADERS).status_code == 204
    assert symbols(client) == ["BRK.B"]


def test_invalid_symbol_is_422(tmp_path: Path) -> None:
    client, verifier, _, _ = api(tmp_path)
    sign_in(client, verifier, ALICE)
    assert add(client, "<b>") == 422
    assert symbols(client) == []


def test_limit(tmp_path: Path) -> None:
    client, verifier, _, _ = api(tmp_path)
    sign_in(client, verifier, ALICE)
    names = [f"A{chr(ord('A') + i)}" for i in range(MAX_SYMBOLS)]
    assert all(add(client, n) == 200 for n in names)
    resp = client.post("/api/watchlist", json={"symbol": "ZZZ"}, headers=HEADERS)
    assert resp.status_code == 409 and resp.json()["error"]["code"] == "WATCHLIST_FULL"
    assert add(client, names[0]) == 200  # already held, so not over the limit
    assert len(symbols(client)) == MAX_SYMBOLS


def test_lists_are_private_and_show_only_own_latest_report(tmp_path: Path) -> None:
    client, verifier, store, agent = api(tmp_path)
    store.save(saved("old", "ticker", ALICE))
    store.save(saved("new", "ticker", ALICE, completed_at=NOW + timedelta(days=1)))
    store.save(saved("theirs", "ticker", BOB, completed_at=NOW + timedelta(days=2)))
    sign_in(client, verifier, ALICE)
    add(client, "aapl")
    add(client, "msft")
    first, second = client.get("/api/watchlist").json()["symbols"]
    assert first["latest"] == {"id": "new", "completed_at": (NOW + timedelta(days=1)).isoformat()}
    assert second == {"symbol": "MSFT", "latest": None}
    sign_in(client, verifier, BOB)
    assert symbols(client) == []
    assert agent.weekly == [] and agent.tickers == [] and agent.get_calls == 0


def test_database_from_the_first_version_is_upgraded_without_losing_reports(tmp_path: Path) -> None:
    path = tmp_path / "r.db"
    with sqlite3.connect(path) as db:  # exactly what version 1 created
        db.executescript(SCRIPTS[0] + "PRAGMA user_version = 1;")
        db.execute(
            "INSERT INTO reports VALUES ('w1', 'weekly', ?, NULL, '2026-11-30', ?, ?, '# w', NULL)",
            (ALICE, NOW.isoformat(), NOW.isoformat()),
        )
    copy(path, database_url(), [])
    upgraded = make_store("default")
    assert upgraded.watch(ALICE, "AAPL", NOW, MAX_SYMBOLS)
    old = upgraded.get_visible("w1", ALICE)
    assert old is not None and (old.shortlist, old.team) == (10, False)


class Quotes:
    async def quotes(self, symbols: list[str]) -> dict[str, dict[str, float]]:
        return {s: {"price": 10.0, "change_pct": 2.0} for s in symbols if s == "AAPL"}


def test_quotes_are_for_the_watched_symbols_only(tmp_path: Path) -> None:
    client, verifier, _, _ = api(tmp_path)
    client.app.state.market = Quotes()  # type: ignore[attr-defined]
    client.app.state.prices = None  # type: ignore[attr-defined]
    assert client.get("/api/watchlist/quotes").status_code == 401
    sign_in(client, verifier, ALICE)
    add(client, "AAPL")
    add(client, "MSFT")
    assert client.get("/api/watchlist/quotes").json() == {
        "quotes": {"AAPL": {"price": 10.0, "change_pct": 2.0}}
    }
