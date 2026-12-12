"""A person's own pretend trades. No network."""

from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from midas_web.trading import auto, paper
from midas_web.trading.ledger import (
    AutoTrade,
    Bar,
    Entry,
    Level,
    Refused,
    close_of,
    entry_fill,
    exit_fill,
    reached,
    replay,
)
from test_protection import HEADERS
from test_track_record import App

D = date(2024, 1, 10)


def e(i: int, kind: str, day: date, quantity: float, price: float = 1.0) -> Entry:
    symbol = None if kind in ("deposit", "withdraw") else "AAA"
    return Entry(i, kind, day, symbol, quantity, price)


def test_oldest_shares_go_first_and_the_term_follows_each_lot() -> None:
    entries = [
        e(1, "deposit", D, 10_000), e(2, "buy", D, 10, 100),
        e(3, "buy", date(2025, 1, 2), 10, 200), e(4, "sell", date(2025, 2, 3), 15, 150),
    ]
    account = replay(entries, {}, date(2025, 3, 1))
    assert [(s["quantity"], s["gain"], s["long_term"]) for s in account.sales] == [
        (10, 500, True), (5, -250, False),
    ]
    assert account.cash == 10_000 - 1000 - 2000 + 2250
    assert [(lot.quantity, lot.unit_cost) for lot in account.lots["AAA"]] == [(5, 200)]


def test_cash_and_shares_cannot_go_below_zero_at_any_date() -> None:
    with pytest.raises(Refused, match="Not enough cash"):
        replay([e(1, "buy", D, 1, 5), e(2, "deposit", date(2024, 2, 1), 100)], {}, D)
    with pytest.raises(Refused, match="Only 0 shares"):
        replay([e(1, "deposit", D, 100), e(2, "sell", D, 1, 5)], {}, D)


def test_splits_apply_to_shares_bought_before_them_and_washes_are_flagged() -> None:
    entries = [
        e(1, "deposit", D, 10_000), e(2, "buy", D, 10, 100),
        e(3, "sell", date(2024, 3, 1), 20, 40), e(4, "buy", date(2024, 3, 20), 1, 40),
    ]
    account = replay(entries, {"AAA": [(date(2024, 2, 1), 2.0)]}, date(2024, 4, 1))
    (sale,) = account.sales
    assert (sale["quantity"], sale["gain"], sale["wash"]) == (20, -200, True)
    alone = replay(entries[:3], {"AAA": [(date(2024, 2, 1), 2.0)]}, date(2024, 4, 1))
    assert not alone.sales[0]["wash"]  # the shares sold do not count as buying again


def test_endpoints_keep_each_persons_entries_apart(tmp_path: Path) -> None:
    app = App(tmp_path, key=False)
    client = app.client

    def read() -> dict[str, Any]:
        body: dict[str, Any] = client.get("/api/paper").json()
        return body

    cash = {"kind": "deposit", "day": date.today().isoformat(), "quantity": 100}
    assert client.post("/api/paper/entries", json=cash).status_code == 403  # no CSRF header
    assert client.post("/api/paper/entries", json=cash, headers=HEADERS).status_code == 204
    entry_id = read()["entries"][0]["id"]
    more = {**cash, "quantity": 250}
    url = f"/api/paper/entries/{entry_id}"
    assert client.put(url, json=more, headers=HEADERS).status_code == 204
    assert (read()["cash"], read()["value"]) == (250, 250)
    buy = {**cash, "kind": "buy", "symbol": "AAA", "quantity": 10, "price": 100}
    refused = client.post("/api/paper/entries", json=buy, headers=HEADERS)
    assert refused.status_code == 409 and "Not enough cash" in refused.json()["error"]["message"]
    for bad in ({**cash, "day": "2999-01-01"}, {**cash, "quantity": -1}):
        assert client.post("/api/paper/entries", json=bad, headers=HEADERS).status_code == 422
    owner = app.store.paper_entries("a@x.com")
    assert len(owner) == 1 and app.store.paper_entries("b@x.com") == []
    assert not app.store.change_paper("b@x.com", entry_id, None, lambda _: None)
    assert client.delete(url, headers=HEADERS).status_code == 204 and read()["entries"] == []
    client.cookies.clear()
    assert client.get("/api/paper").status_code == 401




ET = ZoneInfo("America/New_York")


def minute(day: date, clock: str, low: float, high: float, open_: float | None = None) -> Bar:
    start = datetime.combine(day, time.fromisoformat(clock), ET)
    return Bar(start, low if open_ is None else open_, high, low, high)


def test_a_level_is_reached_during_the_day_from_when_it_was_set() -> None:
    bars = [
        minute(D, "10:00", 80, 81), minute(D, "11:00", 95, 96), minute(D, "11:01", 89, 96, 95),
        minute(D, "11:02", 70, 71),
    ]
    level = Level(90, 120, D, datetime.combine(D, time(10, 30), ET))  # the 10:00 does not count
    assert reached(level, bars, []) == (bars[2], 90, "stop loss")  # touched: the level
    assert reached(level, bars[3:], []) == (bars[3], 70, "stop loss")  # opened past: the open
    jumped = [minute(D, "12:00", 125, 130)]
    assert reached(level, jumped, []) == (jumped[0], 125, "target")
    assert reached(Level(10, 999, D, level.seen), bars, []) is None


def test_levels_follow_a_split_after_they_were_set() -> None:
    # A 2-for-1 on the 15th: a stop of 90 set before it is 45 in the new shares.
    level = Level(90, None, D, datetime.combine(D, time(10), ET))
    splits = [(date(2024, 1, 15), 2.0)]
    bars = [minute(date(2024, 1, 15), "10:00", 46, 47), minute(date(2024, 1, 16), "10:00", 44, 47, 46)]
    assert reached(level, bars, splits) == (bars[1], 45, "stop loss")


def trade(**changes: Any) -> AutoTrade:
    def at(clock: str) -> datetime:
        return datetime.combine(D, time.fromisoformat(clock), ET)

    values: dict[str, Any] = {
        "id": 1, "symbol": "AAA", "day": D, "rule": "gap fade", "entry_low": 99.9,
        "entry_high": 100.1, "stop": 98.0, "target": 103.0, "shares": 5,
        "valid_from": at("09:45"), "valid_until": at("10:00"), "time_exit": at("15:55"),
        "armed": at("09:50"), **changes,
    }
    return AutoTrade(**values)


def test_an_auto_trade_buys_in_its_window_and_sells_at_stop_target_or_time() -> None:
    bars = [
        minute(D, "09:47", 99.9, 100.1),  # before it was switched on
        minute(D, "09:52", 101, 102),  # above the zone
        minute(D, "09:53", 99.5, 101, 101),
    ]
    assert entry_fill(trade(), bars) == (bars[2], 100.1)
    assert entry_fill(trade(), [minute(D, "10:00", 99, 101)]) is None  # too late
    bought = trade(status="bought", bought_at=bars[2].start)
    up = [bars[2], minute(D, "11:00", 102, 104)]
    assert exit_fill(bought, up) == (up[1], 103, "target")
    both = [bars[2], minute(D, "11:00", 97, 104, 100)]
    assert exit_fill(bought, both) == (both[1], 98, "stop loss")
    late = [bars[2], minute(D, "15:55", 100, 101)]
    assert exit_fill(bought, late) == (late[1], 100, "time exit")
    assert exit_fill(bought, bars) is None
    assert close_of(date(2026, 11, 27)).hour == 13 and close_of(date(2026, 11, 30)).hour == 16


class Market:
    """Prices given by the test, as MarketService hands them out."""

    def __init__(self) -> None:
        self.bars: list[Bar] = []

    async def minute_bars(self, symbol: str, start: date, end: date) -> list[Bar]:
        return [b for b in self.bars if start <= b.start.date() <= end]

    async def splits(self, symbol: str) -> list[tuple[date, float]]:
        return []

    async def latest(self, symbol: str) -> dict[str, Any]:
        return {"price": 100.0}


def paper_app(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[App, Market, list[datetime]]:
    app = App(tmp_path, key=False)
    market = Market()
    app.client.app.state.market = market  # type: ignore[attr-defined]
    day = date.today()
    clock = [datetime.combine(day, time(10, 5), ET)]  # shows prices up to 09:50
    monkeypatch.setattr(auto, "now", lambda: clock[0])
    monkeypatch.setattr(paper, "today", lambda: day)
    cash = {"kind": "deposit", "day": day.isoformat(), "quantity": 1000}
    assert app.client.post("/api/paper/entries", json=cash, headers=HEADERS).status_code == 204
    return app, market, clock


def test_a_reached_stop_sells_everything_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app, market, clock = paper_app(tmp_path, monkeypatch)
    day = clock[0].date()
    buy = {"kind": "buy", "day": day.isoformat(), "symbol": "AAA", "quantity": 5, "price": 100}
    assert app.client.post("/api/paper/entries", json=buy, headers=HEADERS).status_code == 204
    market.bars = [minute(day, "09:40", 80, 81)]  # shown before the level was set
    url = "/api/paper/levels/AAA"
    assert app.client.put(url, json={"stop": 90}, headers=HEADERS).status_code == 204
    assert app.client.get("/api/paper").json()["holdings"][0]["stop"] == 90
    market.bars += [minute(day, "10:00", 89, 91, 91)]
    clock[0] += timedelta(minutes=20)
    for _ in range(2):
        body = app.client.get("/api/paper").json()
    (sale,) = [e for e in body["entries"] if e["kind"] == "sell"]
    assert (sale["day"], sale["price"], sale["quantity"], sale["note"]) == (
        day.isoformat(), 90, 5, "stop loss",
    )
    assert body["holdings"] == [] and body["cash"] == 950
    assert app.client.put(url, json={"stop": 5}, headers=HEADERS).status_code == 409


def test_a_plan_switched_to_auto_is_bought_and_sold(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app, market, clock = paper_app(tmp_path, monkeypatch)
    day = clock[0].date()
    plan = {
        "ticker": "AAA", "day": day.isoformat(), "rule": "gap fade", "entry_low": 99.9,
        "entry_high": 100.1, "stop": 98, "target": 103, "shares": 5,
        "valid_from": f"{day}T09:45:00", "valid_until": f"{day}T10:00:00",
        "time_exit": f"{day}T15:55:00",
    }

    def arm(**changes: Any) -> int:
        return app.client.post("/api/paper/auto", json={**plan, **changes}, headers=HEADERS
                               ).status_code

    def trades() -> list[dict[str, Any]]:
        found: list[dict[str, Any]] = app.client.get("/api/paper/auto").json()["trades"]
        return found

    assert app.client.post("/api/paper/auto", json=plan).status_code == 403  # no CSRF header
    assert arm(stop=101) == 422
    assert arm(valid_until=f"{day}T09:48:00") == 409  # over before it was asked for
    market.bars = [minute(day, "09:47", 99.9, 100.1)]
    assert arm() == 204 and arm() == 409
    assert [t["status"] for t in trades()] == ["waiting"]  # 09:47 had already been shown
    market.bars += [minute(day, "09:55", 100, 100)]
    clock[0] += timedelta(minutes=10)
    assert [t["status"] for t in trades()] == ["bought"]
    body = app.client.get("/api/paper").json()
    assert body["cash"] == 500 and body["holdings"][0]["quantity"] == 5
    assert app.store.paper_owners() == ["a@x.com"]
    market.bars += [minute(day, "11:00", 102, 104, 102)]
    clock[0] += timedelta(hours=2)
    for _ in range(2):
        (done,) = trades()
    assert done["status"] == "closed" and "target" in done["note"]
    body = app.client.get("/api/paper").json()
    assert body["cash"] == 1015 and body["holdings"] == [] and len(body["entries"]) == 3
    assert [e["note"] for e in body["entries"]][:2] == [
        "auto: target 11:00", "auto: gap fade 09:55",
    ]
    assert app.store.paper_owners() == []


def test_an_auto_trade_can_miss_be_turned_off_or_lack_cash(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app, market, clock = paper_app(tmp_path, monkeypatch)
    day = clock[0].date()

    def arm(ticker: str, shares: int = 5, until: str = "10:00") -> None:
        plan = {
            "ticker": ticker, "day": day.isoformat(), "rule": "gap fade", "entry_low": 99.9,
            "entry_high": 100.1, "stop": 98, "target": 103, "shares": shares,
            "valid_from": f"{day}T09:45:00", "valid_until": f"{day}T{until}:00",
            "time_exit": f"{day}T15:55:00",
        }
        assert app.client.post("/api/paper/auto", json=plan, headers=HEADERS).status_code == 204

    arm("BIG", shares=500)
    arm("OFF")
    off = app.client.get("/api/paper/auto").json()["trades"][0]["id"]
    assert app.client.delete(f"/api/paper/auto/{off}", headers=HEADERS).status_code == 204
    assert app.client.delete(f"/api/paper/auto/{off}", headers=HEADERS).status_code == 409
    market.bars = [minute(day, "09:55", 100, 100)]
    clock[0] += timedelta(minutes=10)
    found = {t["symbol"]: t for t in app.client.get("/api/paper/auto").json()["trades"]}
    assert found["OFF"]["status"] == "cancelled" and found["BIG"]["status"] == "refused"
    assert "Not enough cash" in found["BIG"]["note"]
    arm("MISS", until="10:15")
    market.bars = []
    clock[0] += timedelta(minutes=30)
    assert app.client.get("/api/paper/auto").json()["trades"][0]["status"] == "missed"
