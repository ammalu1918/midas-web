"""A person's own pretend trades. No network."""

from datetime import date
from pathlib import Path
from typing import Any

import pytest
from midas_web.ledger import Entry, Refused, replay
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


