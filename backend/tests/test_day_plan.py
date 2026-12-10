"""The day-plan endpoint, against a stand-in agent. No network."""

from pathlib import Path
from typing import Any

from test_track_record import App

PLAN = {
    "rule": "gap fade", "ticker": "AAA", "valid_from": "2026-12-10T09:45:00",
    "valid_until": "2026-12-10T10:00:00", "entry_low": 99.9, "entry_high": 100.1, "stop": 98.0,
    "target": 103.0, "time_exit": "2026-12-10T15:55:00", "shares": 19, "blocked": None,
    "status": "open", "return": -0.001, "last": 100.0,
}
ANSWER = {
    "day": "2026-12-10", "as_of": "2026-12-10T09:49:00", "names": 100, "missing": 0,
    "limits": {"account": 10000.0, "risk_per_trade": 50.0, "max_trades": 5,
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


def test_the_plans_are_passed_on_and_kept_for_a_minute(tmp_path: Path) -> None:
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
