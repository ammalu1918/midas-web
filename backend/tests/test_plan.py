"""The index core and momentum part of the paper portfolio. No network."""

from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from midas_web.trading import auto, plan
from midas_web.trading.plan import Picks, trades
from test_protection import HEADERS
from test_track_record import App

DAY = date(2026, 12, 4)


def test_the_core_is_spy_and_each_slot_gets_an_equal_part() -> None:
    total, rows = trades(
        10_000, {}, {"SPY": 500, "AAA": 100, "BBB": 40}, Picks(DAY, 5, ["AAA", "BBB"]), 20
    )
    assert total == 10_000
    assert [(r["symbol"], r["action"], r["quantity"]) for r in rows] == [
        ("SPY", "buy", 16), ("AAA", "buy", 4), ("BBB", "buy", 10),  # three slots stay in cash
    ]


def test_off_the_list_is_sold_first_and_small_gaps_are_left() -> None:
    held = {"SPY": 16.0, "OLD": 0.1, "AAA": 3.9}
    prices = {"SPY": 500, "OLD": 100, "AAA": 100}
    _, rows = trades(1600, held, prices, Picks(DAY, 5, ["AAA"]), 20)
    assert [(r["symbol"], r["action"], r["quantity"]) for r in rows] == [
        ("OLD", "sell", 0.1), ("SPY", None, 0.0), ("AAA", None, 0.0),
    ]


def test_buys_never_exceed_the_cash_there_will_be() -> None:
    # AAA is over its slot by too little to sell, so SPY cannot have its whole target.
    _, rows = trades(960, {"AAA": 0.4}, {"SPY": 10, "AAA": 100}, Picks(DAY, 1, ["AAA"]), 1)
    spent = sum(r["quantity"] * r["price"] for r in rows if r["action"] == "buy")
    assert spent <= 960


def test_the_newest_momentum_report_is_traded_once_asked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = App(tmp_path, key=False)
    client = app.client
    today = date.today()
    chosen: list[Picks | None] = [None]
    monkeypatch.setattr(plan, "picks", lambda reports: chosen[0])

    async def price(request: Any, symbol: str) -> float:
        return {"SPY": 500.0, "AAA": 100.0}[symbol]

    monkeypatch.setattr(plan, "_price", price)
    cash = {"kind": "deposit", "day": today.isoformat(), "quantity": 1000}
    assert client.post("/api/paper/entries", json=cash, headers=HEADERS).status_code == 204
    assert client.get("/api/plan").json()["as_of"] is None
    apply = {"active": 20}
    assert client.post("/api/plan/apply", json=apply, headers=HEADERS).status_code == 409
    chosen[0] = Picks(today - timedelta(days=20), 1, ["AAA"])
    assert client.get("/api/plan").json()["stale"]
    assert client.post("/api/plan/apply", json=apply, headers=HEADERS).status_code == 409
    chosen[0] = Picks(today, 1, ["AAA"])
    evening = datetime(2026, 12, 10, 3, 0, tzinfo=UTC)
    monkeypatch.setattr(auto, "now", lambda: evening)
    refused = client.post("/api/plan/apply", json=apply, headers=HEADERS)
    assert refused.status_code == 409 and "market is open" in refused.json()["error"]["message"]
    monkeypatch.setattr(auto, "now", lambda: datetime(2026, 12, 10, 16, 0, tzinfo=UTC))
    assert client.get("/api/plan?active=60").status_code == 422
    assert client.post("/api/plan/apply", json=apply).status_code == 403  # no CSRF header
    assert client.post("/api/plan/apply", json=apply, headers=HEADERS).status_code == 204
    body = client.get("/api/paper").json()
    assert {h["symbol"]: h["quantity"] for h in body["holdings"]} == {"SPY": 1.6, "AAA": 2}
    assert body["cash"] == 0
    assert {e["note"] for e in body["entries"] if e["kind"] == "buy"} == {
        "plan: core", "plan: momentum",
    }
    assert all(r["action"] is None for r in client.get("/api/plan").json()["rows"])
