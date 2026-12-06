"""Closes behind the one-year chart. No network."""

from datetime import date, timedelta
from pathlib import Path
from typing import Any

from test_track_record import D2, KEY, App, order, week


def prices(app: App, symbol: str) -> dict[str, Any]:
    resp = app.client.get(f"/api/stocks/{symbol}/prices")
    assert resp.status_code == 200 and KEY not in resp.text
    body: dict[str, Any] = resp.json()
    return body


def test_a_year_of_closes_oldest_first(tmp_path: Path) -> None:
    app = App(tmp_path)
    app.polygon.closes["AAA"] = {D2: 12.0, date(2026, 6, 1): 9.0, date(2024, 1, 2): 1.0}
    body = prices(app, "aaa")
    assert (body["configured"], body["symbol"], body["problem"], body["stale"]) == (True, "AAA", None, False)
    assert body["closes"] == [{"date": "2026-06-01", "close": 9.0}, {"date": "2026-12-02", "close": 12.0}]
    start = (D2 - timedelta(days=365)).isoformat()
    assert app.polygon.requests[0].url.path == f"/v2/aggs/ticker/AAA/range/1/day/{start}/2026-12-02"
    prices(app, "AAA")
    assert len(app.polygon.requests) == 1  # cached


def test_a_chart_never_shortens_a_longer_cached_series(tmp_path: Path) -> None:
    app = App(tmp_path)
    old = date(2025, 1, 6)
    app.polygon.closes["SPY"] = {old: 1.0, D2: 2.0}
    app.polygon.closes["AAA"] = {old: 1.0, D2: 2.0}
    app.store.save(week("w", [order("AAA", 0.5, old)], as_of=old))
    app.get()
    app.now += timedelta(days=1)  # both series are now due a refresh
    prices(app, "AAA")
    assert f"/AAA/range/1/day/{old.isoformat()}/" in app.polygon.requests[-1].url.path
    stored = app.store.price_series("AAA")
    assert stored is not None and stored.start == old


def test_refused_unknown_and_unconfigured(tmp_path: Path) -> None:
    app = App(tmp_path)
    app.polygon.limit = 0
    body = prices(app, "AAA")
    assert (body["closes"], body["problem"]) == ([], "rate_limited")
    assert app.client.get("/api/stocks/not%20one/prices").status_code == 422
    app.client.cookies.clear()
    assert app.client.get("/api/stocks/AAA/prices").status_code == 401


def test_without_a_key(tmp_path: Path) -> None:
    app = App(tmp_path, key=False)
    assert prices(app, "AAA") == {
        "configured": False, "symbol": "AAA", "closes": [], "stale": False, "problem": None,
    }


def test_a_longer_history_can_be_asked_for(tmp_path: Path) -> None:
    app = App(tmp_path)
    old = date(2023, 3, 1)
    app.polygon.closes["AAA"] = {old: 5.0, D2: 12.0}
    assert len(prices(app, "AAA")["closes"]) == 1
    longer = app.client.get("/api/stocks/AAA/prices?years=5").json()
    assert [c["date"] for c in longer["closes"]] == ["2023-03-01", "2026-12-02"]
    start = (D2 - timedelta(days=5 * 365)).isoformat()
    assert f"/AAA/range/1/day/{start}/" in app.polygon.requests[-1].url.path
    assert len(prices(app, "AAA")["closes"]) == 1 and len(app.polygon.requests) == 2  # cached
    for bad in ("3", "50", "0", "x"):
        assert app.client.get(f"/api/stocks/AAA/prices?years={bad}").status_code == 422
