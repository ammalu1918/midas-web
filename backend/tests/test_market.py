"""Index proxies and daily movers. No network."""

import asyncio
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
from fastapi.testclient import TestClient
from midas_web.core.config import Settings
from midas_web.main import create_app
from midas_web.market.market import MarketService, _rows
from midas_web.reporting.decisions import _follows
from test_auth import ENV, FakeVerifier
from test_protection import sign_in

KEY = "test-polygon-key"
UPDATED = int(datetime(2026, 12, 7, 15, 0, tzinfo=UTC).timestamp() * 1e9)


def snap(symbol: str, previous: float, price: float, volume: float = 10_000_000) -> dict[str, Any]:
    return {
        "ticker": symbol,
        "todaysChange": price - previous,
        "todaysChangePerc": (price - previous) / previous * 100,
        "day": {"c": price, "v": volume, "vw": price},
        "prevDay": {"c": previous},
        "updated": UPDATED,
    }


class Polygon:
    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []
        self.down = False
        self.stocks = ["UP", "BIG", "DOWN", "PENNY", "THIN", "SPLIT"]
        self.market = [
            snap("UP", 100, 110),
            snap("BIG", 100, 130),
            snap("DOWN", 100, 80),
            snap("PENNY", 1, 3),
            snap("THIN", 100, 150, volume=10),
            snap("SPLIT", 1, 20),
            snap("LEVERAGED", 100, 160),  # a fund: not a common stock
            {"ticker": "BROKEN"},
        ]

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        assert request.url.host == "api.polygon.io" and KEY not in str(request.url)
        if self.down:
            return httpx.Response(500)
        path, params = request.url.path, request.url.params
        if path == "/v3/reference/tickers":
            if "cursor" not in params:
                return httpx.Response(
                    200,
                    json={
                        "results": [{"ticker": self.stocks[0]}],
                        "next_url": "https://elsewhere.example/v3/reference/tickers?cursor=two",
                    },
                )
            return httpx.Response(200, json={"results": [{"ticker": s} for s in self.stocks[1:]]})
        if path == "/v3/reference/splits":
            assert params["execution_date"] == "2026-12-07"
            return httpx.Response(200, json={"results": [{"ticker": "SPLIT"}]})
        if "tickers" in params:
            proxies = [snap("ONEQ", 100, 99), snap("SPY", 500, 505), snap("DIA", 400, 400)]
            return httpx.Response(200, json={"tickers": proxies})
        return httpx.Response(200, json={"tickers": self.market})


class App:
    def __init__(self, configured: bool = True) -> None:
        self.polygon = Polygon()
        self.now = datetime(2026, 12, 7, 15, 15, tzinfo=UTC)
        service = None
        if configured:
            http = httpx.AsyncClient(transport=httpx.MockTransport(self.polygon))
            service = MarketService(KEY, http=http, clock=lambda: self.now)
        verifier = FakeVerifier()
        app = create_app(
            Settings.from_env(ENV),
            verifier=verifier,
            static_dir=Path("/nonexistent-dist"),
            market=service,
        )
        self.client = TestClient(app, follow_redirects=False)
        sign_in(self.client, verifier)

    def get(self) -> dict[str, Any]:
        resp = self.client.get("/api/market")
        assert resp.status_code == 200 and KEY not in resp.text
        body: dict[str, Any] = resp.json()
        return body


def test_indices_and_filtered_movers() -> None:
    body = App().get()
    assert [(i["name"], i["symbol"]) for i in body["indices"]] == [
        ("S&P 500", "SPY"),
        ("Dow", "DIA"),
        ("Nasdaq Composite", "ONEQ"),
    ]
    assert [i["change"] for i in body["indices"]] == [5, 0, -1]
    assert body["indices"][0]["price"] == 505 and round(body["indices"][0]["change_pct"], 2) == 1.0
    assert [m["symbol"] for m in body["gainers"]] == ["BIG", "UP"]
    assert [m["symbol"] for m in body["losers"]] == ["DOWN"]
    assert (body["as_of"], body["stale"]) == ("2026-12-07T15:00:00+00:00", False)


def test_cached_then_refreshed_and_kept_when_a_refresh_fails() -> None:
    app = App()
    app.get()
    count = len(app.polygon.requests)
    app.now += timedelta(minutes=13)
    app.get()
    assert len(app.polygon.requests) == count
    app.now += timedelta(minutes=2)
    app.get()
    assert len(app.polygon.requests) == count + 3  # the stock list is kept for a day
    app.polygon.down = True
    app.now += timedelta(minutes=15)
    body = app.get()
    assert body["stale"] and [m["symbol"] for m in body["losers"]] == ["DOWN"]
    count = len(app.polygon.requests)
    app.get()
    assert len(app.polygon.requests) == count  # waits before trying again
    app.polygon.down = False
    app.now += timedelta(minutes=2)
    assert not app.get()["stale"]


def test_nothing_to_show() -> None:
    app = App()
    app.polygon.down = True
    body = app.get()
    assert (body["indices"], body["gainers"], body["stale"], body["as_of"]) == ([], [], True, None)
    assert App(configured=False).get()["configured"] is False
    app.client.cookies.clear()
    assert app.client.get("/api/market").status_code == 401


def test_a_charts_latest_price_must_follow_its_closes() -> None:
    http = httpx.AsyncClient(transport=httpx.MockTransport(Polygon()))
    service = MarketService(KEY, http=http, clock=lambda: datetime(2026, 12, 7, 15, tzinfo=UTC))
    quote = asyncio.run(service.latest("SPY"))
    assert quote == {"date": "2026-12-07", "price": 505, "previous_close": 500, "closed": False}
    assert _follows(quote, {"date": "2026-12-04", "close": 500.0})
    assert not _follows(quote, {"date": "2026-12-07", "close": 500.0})  # already has that day
    assert not _follows(quote, {"date": "2026-12-04", "close": 250.0})  # a gap or a split


def test_after_four_the_official_close_replaces_after_hours_trades() -> None:
    app = App()
    evening = int(datetime(2026, 12, 8, 0, 16, tzinfo=UTC).timestamp() * 1e9)  # 7:16 PM Eastern
    late = snap("BIG", 100, 130)
    late.update(updated=evening, todaysChange=25.0, todaysChangePerc=25.0)
    app.polygon.market = [late]
    assert app.get()["gainers"] == [{"symbol": "BIG", "price": 130.0, "change_pct": 30.000000000000004}]
    assert _rows({"tickers": [late]})[0]["closed"]
