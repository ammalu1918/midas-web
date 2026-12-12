"""The day-plan endpoint, against a stand-in agent. No network."""

import asyncio
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from midas_web.trading.day_plan import DayPlans, slot
from test_track_record import App

PLAN = {
    "rule": "gap fade", "ticker": "AAA", "valid_from": "2026-12-10T09:45:00",
    "valid_until": "2026-12-10T10:00:00", "entry_low": 99.9, "entry_high": 100.1, "stop": 98.0,
    "target": 103.0, "time_exit": "2026-12-10T15:55:00", "shares": 19, "blocked": None,
    "status": "open", "return": -0.001, "last": 100.0,
}
ANSWER = {
    "day": "2026-12-10", "as_of": "2026-12-10T09:49:00", "names": 100, "missing": 0,
    "limits": {"account": 10000.0, "risk_per_trade": 50.0,
               "daily_loss_limit": 200.0},
    "watchlist": [{"ticker": "AAA", "price": 97.0, "gap": -0.03}], "plans": [PLAN],
}


class Agent:
    def __init__(self) -> None:
        self.asked: list[str] = []
        self.data: Any = ANSWER

    async def submit_day_plan(self, day: str) -> str:
        self.asked.append(day)
        return "d-1"

    async def get_day_plan(self, task_id: str) -> tuple[str, str | None, Any]:
        return "completed", None, self.data


def test_the_plans_are_passed_on_and_kept(tmp_path: Path) -> None:
    app, agent = App(tmp_path), Agent()
    app.client.app.state.agent = agent  # type: ignore[attr-defined]
    assert app.client.get("/api/day-plan").json() == ANSWER
    assert app.client.get("/api/day-plan").json() == ANSWER
    assert agent.asked == ["latest"]
    assert app.client.get("/api/day-plan?day=yesterday").status_code == 422
    agent.data = {"day": "2026-12-09"}
    assert app.client.get("/api/day-plan?day=2026-12-09").status_code == 503
    app.client.cookies.clear()
    assert app.client.get("/api/day-plan").status_code == 401


def test_a_refresh_replaces_what_requests_are_answered_with(tmp_path: Path) -> None:
    app, agent = App(tmp_path), Agent()
    app.client.app.state.agent = agent  # type: ignore[attr-defined]
    plans: DayPlans = app.client.app.state.day_plans  # type: ignore[attr-defined]
    asyncio.run(plans.refresh(agent))  # type: ignore[arg-type]
    agent.data = {**ANSWER, "names": 99}
    assert app.client.get("/api/day-plan").json() == ANSWER  # at once, without asking
    assert app.client.get("/api/day-plan?day=2026-12-10").json() == ANSWER  # the same day
    assert agent.asked == ["latest"]
    asyncio.run(plans.refresh(agent))  # type: ignore[arg-type]
    assert app.client.get("/api/day-plan").json()["names"] == 99


def test_refreshes_fall_two_minutes_past_each_half_hour() -> None:
    def due(hour: int, minute: int) -> tuple[int, int]:
        found = slot(datetime(2026, 12, 10, hour, minute, 30, tzinfo=UTC))
        return found.hour, found.minute

    assert [due(10, 1), due(10, 2), due(10, 31), due(10, 32)] == [
        (9, 30), (10, 0), (10, 0), (10, 30),
    ]
