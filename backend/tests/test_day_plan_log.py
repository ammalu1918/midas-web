"""The day plan log: every plan seen and each change of outcome, append-only. Needs the test database."""

from datetime import UTC, date, datetime
from pathlib import Path

import psycopg
import pytest
from midas_web.core.store import StoreError
from test_track_record import App

DAY = date(2031, 3, 3)  # far from any real day, so reruns of the suite are the only repeat
START = datetime(2031, 3, 3, 14, 35, tzinfo=UTC)


def plan(status: str = "waiting", ret: float | None = None, ticker: str = "LOGA") -> dict[str, object]:
    return {"ticker": ticker, "rule": "gap fade", "valid_from": START.isoformat(), "status": status,
            "return": ret, "stop": 9.0}


def test_a_plan_is_logged_once_and_again_only_when_its_outcome_changes(tmp_path: Path) -> None:
    store = App(tmp_path, key=False).store
    seen = datetime(2031, 3, 3, 14, 30, tzinfo=UTC)
    assert store.log_day_plans(DAY, seen, [plan(), plan(ticker="LOGB")]) == 2
    assert store.log_day_plans(DAY, seen, [plan(), plan(ticker="LOGB")]) == 0  # nothing changed
    assert store.log_day_plans(DAY, seen, [plan("open", 0.01)]) == 1
    assert store.log_day_plans(DAY, seen, [plan("target", 0.03)]) == 1
    log = [e for e in store.day_plan_log(DAY) if e["ticker"] == "LOGA"]
    assert [e["status"] for e in log] == ["waiting", "open", "target"]
    assert log[0]["first_bar_after"].startswith("2031-03-03T14:35") and log[0]["plan_time"]


def test_the_log_cannot_be_changed(tmp_path: Path) -> None:
    store = App(tmp_path, key=False).store
    store.log_day_plans(date(2031, 3, 4), None, [plan()])
    with pytest.raises((psycopg.Error, StoreError)), store._db() as db:
        db.execute("UPDATE day_plan_log SET status = 'x' WHERE ticker = 'LOGA'")
    with pytest.raises((psycopg.Error, StoreError)), store._db() as db:
        db.execute("DELETE FROM day_plan_log WHERE ticker = 'LOGA'")


def test_the_log_page_lists_a_day(tmp_path: Path) -> None:
    app = App(tmp_path, key=False)
    app.store.log_day_plans(date(2031, 3, 5), None, [plan(ticker="LOGC")])
    body = app.client.get("/api/day-plan/log?day=2031-03-05").json()
    assert [e["ticker"] for e in body["entries"]] == ["LOGC"]
    assert app.client.get("/api/day-plan/log?day=nonsense").status_code == 422
