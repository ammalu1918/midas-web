"""Track record: Polygon client, return calculation and endpoint. No network."""

from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import httpx
import pytest
from conftest import make_store
from fastapi.testclient import TestClient
from midas_web.core.config import Settings
from midas_web.main import create_app
from midas_web.market.prices import RATE_LIMIT_PAUSE, REFUSED_PAUSE, PriceService
from midas_web.reporting.jobs import JobService
from test_auth import ENV, FakeVerifier
from test_history import saved
from test_jobs import FakeClient
from test_reports_api import sign_in

KEY = "pk-secret-123"
NOW = datetime(2026, 12, 3, 17, 0, tzinfo=UTC)  # Thursday; latest final close is the 2nd
D0, D1, D2 = date(2026, 11, 27), date(2026, 12, 1), date(2026, 12, 2)


class Polygon:
    def __init__(self) -> None:
        self.closes: dict[str, dict[date, float]] = {
            "SPY": {D0: 100.0, D1: 101.0, D2: 102.0},
            "AAA": {D0: 10.0, D1: 11.0, D2: 12.0},
            "BBB": {D0: 50.0, D1: 45.0, D2: 40.0},
        }
        self.requests: list[httpx.Request] = []
        self.status: dict[str, int] = {}
        self.limit: int | None = None  # requests allowed before 429

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        symbol = request.url.path.split("/")[4]
        if self.limit is not None and len(self.requests) > self.limit:
            return httpx.Response(429)
        if symbol in self.status:
            return httpx.Response(self.status[symbol], text="nope")
        bars = [
            {"t": int(datetime(d.year, d.month, d.day, tzinfo=ZoneInfo("America/New_York")).timestamp() * 1000), "c": c}
            for d, c in self.closes.get(symbol, {}).items()
        ]
        return httpx.Response(200, json={"results": bars})


def order(ticker: str, weight: float, price_date: date = D0, side: str = "buy") -> dict[str, Any]:
    return {"ticker": ticker, "side": side, "weight": weight, "price_date": price_date.isoformat()}


def week(report_id: str, orders: Any, as_of: date = date(2026, 11, 30), **extra: Any) -> Any:
    return saved(report_id, as_of=as_of, orders=orders, **{"shortlist": 10, "team": False, **extra})


class App:
    def __init__(self, tmp_path: Path, key: bool = True) -> None:
        self.now = NOW
        self.polygon = Polygon()
        self.store = make_store(tmp_path / "r.db")
        http = httpx.AsyncClient(transport=httpx.MockTransport(self.polygon))
        prices = PriceService(KEY, self.store, http, clock=lambda: self.now) if key else None
        verifier = FakeVerifier()
        app = create_app(
            Settings.from_env(ENV),
            verifier=verifier,
            job_service=JobService(FakeClient(), store=self.store),
            prices=prices,
        )
        self.client = TestClient(app, follow_redirects=False)
        assert self.client.get("/api/track-record").status_code == 401
        sign_in(self.client, verifier, "a@x.com")

    def get(self) -> dict[str, Any]:
        resp = self.client.get("/api/track-record")
        assert resp.status_code == 200 and KEY not in resp.text
        body: dict[str, Any] = resp.json()
        return body


def test_key_setting_is_optional_and_hidden() -> None:
    assert Settings.from_env(ENV).polygon_api_key is None
    settings = Settings.from_env({**ENV, "POLYGON_API_KEY": KEY})
    assert settings.polygon_api_key == KEY and KEY not in repr(settings)


def test_no_key(tmp_path: Path) -> None:
    app = App(tmp_path, key=False)
    app.store.save(week("w", [order("AAA", 0.5)]))
    assert app.get() == {"configured": False, "weeks": [], "problem": None}
    assert app.polygon.requests == []


def test_computing_a_week(tmp_path: Path) -> None:
    app = App(tmp_path)
    app.store.save(week("w", [order("AAA", 0.5), order("BBB", 0.25), order("CCC", 0.0, side="sell")]))
    body = app.get()
    assert body["problem"] is None
    (result,) = body["weeks"]
    assert (result["status"], result["start"], result["end"]) == ("complete", "2026-11-27", "2026-12-02")
    assert result["pick_return"] == pytest.approx(0.5 * 0.2 + 0.25 * -0.2)  # the rest is cash
    assert result["spy_return"] == pytest.approx(0.02)
    assert result["difference"] == pytest.approx(0.05 - 0.02)
    request = app.polygon.requests[0]
    assert request.url.path == "/v2/aggs/ticker/SPY/range/1/day/2026-11-27/2026-12-02"
    assert request.url.params["adjusted"] == "true"
    assert request.headers["authorization"] == f"Bearer {KEY}" and KEY not in str(request.url)
    assert len(app.polygon.requests) == 3


def test_closes_are_cached(tmp_path: Path) -> None:
    app = App(tmp_path)
    app.store.save(week("w", [order("AAA", 0.5)]))
    first = app.get()
    assert app.get() == first
    assert len(app.polygon.requests) == 2


def test_only_each_weeks_first_default_report_counts(tmp_path: Path) -> None:
    app = App(tmp_path)
    app.store.save(week("team", [order("BBB", 1.0)], team=True, completed_at=NOW - timedelta(days=3)))
    app.store.save(week("small", [order("BBB", 1.0)], shortlist=5, completed_at=NOW - timedelta(days=3)))
    app.store.save(week("later", [order("BBB", 1.0)], completed_at=NOW))
    app.store.save(week("first", [order("AAA", 1.0)], completed_at=NOW - timedelta(days=1)))
    app.store.save(week("older", [], as_of=date(2026, 11, 23)))
    weeks = app.get()["weeks"]
    assert [(w["report_id"], w["status"]) for w in weeks] == [("first", "complete"), ("older", "no_picks")]


@pytest.mark.parametrize("missing", [D0, D2])
def test_missing_price_gives_no_total(tmp_path: Path, missing: date) -> None:
    app = App(tmp_path)
    del app.polygon.closes["BBB"][missing]
    app.store.save(week("w", [order("AAA", 0.5), order("BBB", 0.5)]))
    (result,) = app.get()["weeks"]
    assert result["status"] == "incomplete"
    assert result["pick_return"] is None and result["difference"] is None


@pytest.mark.parametrize(
    "orders",
    [None, [{"ticker": "AAA", "side": "buy"}], [order("AAA", -1.0)], [order("../x", 0.5)]],
)
def test_unusable_order_data_gives_no_total(tmp_path: Path, orders: Any) -> None:
    app = App(tmp_path)
    app.store.save(week("w", orders))
    (result,) = app.get()["weeks"]
    assert result["status"] in ("incomplete", "pending") and result["pick_return"] is None
    assert all("x" not in r.url.path.split("/")[4].lower() for r in app.polygon.requests)


def test_rate_limited_shows_cached_and_marks_the_rest_pending(tmp_path: Path) -> None:
    app = App(tmp_path)
    app.store.save(week("old", [order("AAA", 1.0)], as_of=date(2026, 11, 23)))
    assert app.get()["weeks"][0]["status"] == "complete"
    app.store.save(week("new", [order("BBB", 1.0)]))
    app.now = NOW + timedelta(days=1)
    app.polygon.limit = len(app.polygon.requests)
    body = app.get()
    assert body["problem"] == "rate_limited"
    new, old = body["weeks"]
    assert new["status"] == "pending" and new["pick_return"] is None
    assert old["status"] == "complete" and old["end"] == "2026-12-02"
    asked = len(app.polygon.requests)
    assert asked == app.polygon.limit + 1  # stops at the first refusal
    app.get()
    assert len(app.polygon.requests) == asked  # and waits before asking again
    app.polygon.limit = None
    app.now += RATE_LIMIT_PAUSE
    assert [w["status"] for w in app.get()["weeks"]] == ["complete", "complete"]


def test_an_out_of_date_series_shortens_the_week_instead_of_mixing_dates(tmp_path: Path) -> None:
    app = App(tmp_path)
    app.store.save(week("w", [order("AAA", 1.0)]))
    app.get()
    app.now = NOW + timedelta(days=1)
    app.polygon.closes["SPY"][date(2026, 12, 3)] = 200.0
    app.polygon.status["AAA"] = 503
    body = app.get()
    (result,) = body["weeks"]
    assert body["problem"] == "unavailable"
    assert (result["status"], result["end"]) == ("complete", "2026-12-02")
    assert result["spy_return"] == pytest.approx(0.02)


def test_a_refused_symbol_does_not_stop_the_others(tmp_path: Path) -> None:
    app = App(tmp_path)
    app.polygon.status["AAA"] = 403
    app.store.save(week("new", [order("AAA", 1.0)]))
    app.store.save(week("old", [order("BBB", 1.0)], as_of=date(2026, 11, 23)))
    body = app.get()
    assert body["problem"] == "unavailable"
    assert [w["status"] for w in body["weeks"]] == ["pending", "complete"]


def test_a_pick_priced_today_waits_without_asking(tmp_path: Path) -> None:
    app = App(tmp_path)
    app.store.save(week("w", [order("AAA", 1.0, date(2026, 12, 3))]))
    body = app.get()
    assert body["problem"] is None and body["weeks"][0]["status"] == "pending"
    assert app.polygon.requests == []


def test_picks_bought_on_different_dates_are_compared_over_those_dates(tmp_path: Path) -> None:
    app = App(tmp_path)
    app.polygon.closes["SPY"] = {D0: 100.0, D1: 110.0, D2: 110.0}
    app.store.save(week("w", [order("AAA", 0.1, D0), order("BBB", 0.5, D1)]))
    (result,) = app.get()["weeks"]
    assert result["spy_return"] == pytest.approx((0.1 * 0.10 + 0.5 * 0.0) / 0.6)


def test_a_pick_priced_today_is_pending_even_when_prices_are_cached(tmp_path: Path) -> None:
    app = App(tmp_path)
    app.store.save(week("old", [order("AAA", 1.0)], as_of=date(2026, 11, 23)))
    app.store.save(week("new", [order("AAA", 1.0, date(2026, 12, 3))]))
    assert [w["status"] for w in app.get()["weeks"]] == ["pending", "complete"]


def test_rate_limit_reaches_every_symbol_over_repeated_visits(tmp_path: Path) -> None:
    app = App(tmp_path)
    names = ["AAA", "BBB", "CCC", "DDD", "EEE", "FFF"]
    for name in names:
        app.polygon.closes[name] = {D0: 1.0, D2: 1.0, date(2026, 12, 3): 1.0}
    app.store.save(week("w", [order(n, 0.1) for n in names]))
    for day in range(4):
        app.now = NOW + timedelta(days=day)
        app.polygon.limit = len(app.polygon.requests) + 3  # SPY and two others
        app.get()
    assert all(app.store.price_series(n) is not None for n in names)


@pytest.mark.parametrize(("status", "pause"), [(403, REFUSED_PAUSE), (503, RATE_LIMIT_PAUSE)])
def test_failures_are_not_repeated_on_every_visit(tmp_path: Path, status: int, pause: timedelta) -> None:
    app = App(tmp_path)
    app.polygon.status["AAA"] = status
    app.store.save(week("w", [order("AAA", 1.0)]))
    for _ in range(5):
        assert app.get()["problem"] == "unavailable"
    assert len(app.polygon.requests) == 2
    app.now += pause
    app.get()
    assert len(app.polygon.requests) == 3
