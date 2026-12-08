"""Saved momentum picks measured five trading days on. No network."""

from dataclasses import replace
from datetime import date
from pathlib import Path
from typing import Any

from test_track_record import App, week

DAYS = [date(2026, 11, d) for d in (20, 23, 24, 25, 27, 30)] + [date(2026, 12, 1)]


def saved(app: App, report_id: str, as_of: date) -> None:
    names: list[dict[str, Any]] = [
        {"ticker": "AAA", "action": "Buy", "price_date": as_of.isoformat()},
        {"ticker": "BBB", "action": "Hold", "price_date": as_of.isoformat()},
    ]
    report = week(report_id, [], as_of=as_of)
    app.store.save(replace(report, mode="momentum", record={"names": names}))


def test_five_sessions_on_and_pending_before_that(tmp_path: Path) -> None:
    app = App(tmp_path)
    app.polygon.closes["AAA"] = dict(zip(DAYS, [10.0, 10, 10, 10, 10, 11, 99], strict=True))
    app.polygon.closes["SPY"] = dict(zip(DAYS, [100.0, 100, 100, 100, 100, 102, 500], strict=True))
    saved(app, "old", DAYS[0])
    saved(app, "new", DAYS[3])
    new, old = app.client.get("/api/momentum-week").json()["weeks"]
    assert (new["status"], old["status"], old["end"]) == ("pending", "complete", "2026-11-30")
    assert round(old["pick_return"], 4) == 0.1 and round(old["spy_return"], 4) == 0.02
    app.client.cookies.clear()
    assert app.client.get("/api/momentum-week").status_code == 401
