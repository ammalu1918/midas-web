"""The week-ahead figures and the weekend report. No network."""

import asyncio
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from midas_web.market.outlook import _inflation, _yields, events, week_change
from midas_web.reporting import saturday
from test_track_record import App


def test_the_week_is_five_sessions() -> None:
    closes = {date(2026, 12, 1) + timedelta(days=i): 100.0 + i for i in range(6)}
    assert week_change(closes) == pytest.approx(5.0)
    assert week_change(dict(list(closes.items())[1:])) is None


def test_rates_and_prices_are_compared_with_a_week_and_a_year_before() -> None:
    rows = [{"date": f"2026-12-0{9 - i}", "yield_2_year": 4.8 - i / 100, "yield_10_year": 5.0}
            for i in range(6)]
    found = _yields(rows)
    assert found and found["rates"][0]["change"] == pytest.approx(0.05)
    assert _yields(rows[:3]) is None
    months = [{"date": "2026-11-01", "cpi": 103.0, "cpi_core": 102.0},
              {"date": "2025-11-01", "cpi": 100.0, "cpi_core": 100.0}]
    assert _inflation(months) == {"month": "2026-11-01", "all": pytest.approx(3.0),
                                  "core": pytest.approx(2.0)}
    assert _inflation(months[:1]) is None


def test_events_ahead_and_a_warning_when_the_lists_run_out() -> None:
    coming, short = events(date(2027, 1, 1))
    assert [e["day"] for e in coming] == ["2027-01-13", "2027-01-27", "2027-02-11"]
    assert not short
    assert events(date(2027, 11, 1))[1]


def test_without_a_price_key_only_the_calendar_is_given(tmp_path: Path) -> None:
    app = App(tmp_path, key=False)
    body = app.client.get("/api/outlook").json()
    assert body["configured"] is False and body["market"] is None and body["picks"] is None
    app.client.cookies.clear()
    assert app.client.get("/api/outlook").status_code == 401


def test_the_report_is_made_once_after_fridays_prices_are_in(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    asked: list[Any] = []

    class Store:
        found: Any = None

        def find_weekly(self, *key: Any) -> Any:
            asked.append(key)
            return self.found

    async def save(jobs: Any) -> None:
        asked.append("report")

    monkeypatch.setattr(saturday, "refresh", lambda midas, per_minute: True)
    monkeypatch.setattr(saturday, "save_momentum", save)
    monkeypatch.setattr(saturday, "prediction_due", lambda midas, week: None)
    store = Store()

    def due(day: int, hour: int) -> str:
        now = datetime(2026, 12, day, hour, tzinfo=UTC)
        return asyncio.run(saturday.run_if_due(store, None, Path(), now))  # type: ignore[arg-type]

    assert due(12, 1) == "early" and asked == []  # Friday evening in New York
    assert due(12, 3) == "made"
    assert asked == [(date(2026, 12, 11), 10, False, "momentum"), "report"]
    store.found = object()
    assert due(14, 12) == "saved"
