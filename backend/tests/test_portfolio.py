"""The paper portfolio's rules, and the weekly job. No network."""

import asyncio
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from midas_web.jobs import JobService
from midas_web.portfolio import COST, START_VALUE, _Missing, followed, simulate
from midas_web.prices import _closes
from midas_web.store import SavedReport
from midas_web.weekly_job import save_momentum
from test_jobs import FakeClient
from test_track_record import App, week

FRIDAY = date(2026, 12, 4)
MONDAY = date(2026, 12, 7)


def sessions(first: date, last: date) -> list[date]:
    days = [first + timedelta(days=n) for n in range((last - first).days + 1)]
    return [d for d in days if d.weekday() < 5]


def report(symbols: list[str], as_of: date = FRIDAY, saved: datetime | None = None) -> SavedReport:
    names = [
        {"ticker": s, "action": "Buy", "screen_rank": i + 1, "stop_distance": 0.2,
         "plan": {"buy_date": (as_of + timedelta(days=3)).isoformat(), "review_date": "2027-01-04"}}
        for i, s in enumerate(symbols)
    ]
    found = week(f"m-{as_of}", [], as_of=as_of)
    moment = saved or datetime(2026, 12, 5, 12, tzinfo=UTC)
    return replace(found, mode="momentum", record={"names": names}, completed_at=moment)


def flat(*symbols: str, until: date = date(2026, 12, 18)) -> dict[str, dict[date, float]]:
    return {s: dict.fromkeys(sessions(MONDAY, until), 100.0) for s in ("SPY", *symbols)}


def test_ten_slots_at_most_and_costs_are_charged() -> None:
    symbols = [f"S{i}" for i in range(12)]
    result = simulate([report(symbols)], flat(*symbols))
    assert [h["symbol"] for h in result["holdings"]] == symbols[:10]
    assert result["value"] == pytest.approx(START_VALUE * (1 - COST), rel=1e-4)
    assert result["spy_value"] == pytest.approx(START_VALUE * (1 - COST))


def test_the_stop_trails_the_highest_close_and_sells_at_the_next_close() -> None:
    closes = flat("AAA")
    closes["AAA"].update({date(2026, 12, 8): 150.0, date(2026, 12, 9): 120.0,
                          date(2026, 12, 10): 110.0})
    result = simulate([report(["AAA"])], closes)
    (trade,) = result["trades"]
    # 120 is at the stop of 80% of 150; the sale is at the following close.
    assert (trade["sold"], trade["reason"]) == ("2026-12-10", "trailing stop")
    assert trade["return"] == pytest.approx(1.1 * (1 - COST) ** 2 - 1)
    assert result["holdings"] == [] and result["worst_fall"] > 0.02


def test_a_week_end_below_the_200_day_average_sells() -> None:
    closes = flat("AAA")
    before = sessions(date(2025, 11, 3), date(2026, 12, 4))
    closes["AAA"].update(dict.fromkeys(before, 105.0))
    result = simulate([report(["AAA"])], closes)
    (trade,) = result["trades"]
    # Friday the 11th is the first weekly check; the sale is on Monday the 14th.
    assert trade["sold"] == "2026-12-14" and "12-month" in trade["reason"]


def test_a_report_saved_late_buys_late_and_a_missing_price_gives_no_total() -> None:
    late = report(["AAA"], saved=datetime(2026, 12, 9, 22, tzinfo=UTC))  # after 4 PM Eastern
    assert simulate([late], flat("AAA"))["start"] == "2026-12-10"
    waiting = simulate([report(["AAA"])], flat("AAA", until=FRIDAY))
    assert waiting == {"status": "waiting", "next_buy": {"date": "2026-12-07", "symbols": ["AAA"]}}
    closes = flat("AAA")
    del closes["AAA"][date(2026, 12, 15)]
    with pytest.raises(_Missing):
        simulate([report(["AAA"])], closes)


def test_only_reports_from_the_start_are_followed() -> None:
    old = report(["AAA"], as_of=date(2026, 11, 30))
    assert followed([old, report(["AAA"])]) == [report(["AAA"])]


def test_endpoint(tmp_path: Path) -> None:
    app = App(tmp_path)
    body: dict[str, Any] = app.client.get("/api/portfolio").json()
    assert (body["status"], body["next_buy"]) == ("waiting", None)
    app.client.cookies.clear()
    assert app.client.get("/api/portfolio").status_code == 401


def test_the_weekly_job_says_when_the_agent_cannot_do_it() -> None:
    client = FakeClient()
    client.down = True
    problem = asyncio.run(save_momentum(JobService(client), pause=0))
    assert problem is not None and "did not complete" in problem


def test_a_bar_stamped_the_evening_before_belongs_to_the_next_day() -> None:
    bars = [{"t": 1796360400000, "c": 728.08}, {"t": 1796608800000, "c": 721.14}]
    assert _closes({"results": bars}) == {FRIDAY: 728.08, MONDAY: 721.14}
