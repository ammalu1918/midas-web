"""The next-day endpoints, against a stand-in agent. No network."""

from pathlib import Path
from typing import Any

from midas_web.a2a_client import AgentUnavailable
from test_track_record import App

ANSWER = {
    "as_of": "2026-12-09",
    "picks": [{"ticker": "AAA", "close": 10.0, "volume_multiple": 2.5}],
    "record": {"from": "2026-12-08", "days": 1, "trades": 1, "mean": -0.008, "market": 0.003,
               "hit": 0.0,
               "rows": [{"day": "2026-12-08", "tickers": ["BBB"], "return": -0.008,
                         "market": 0.003}]},
    "problems": [],
}
HEADERS = {"X-Requested-With": "midas-web"}


class Agent:
    def __init__(self) -> None:
        self.asked: list[bool] = []
        self.state: tuple[str, str | None, Any] = ("completed", None, ANSWER)
        self.down = False

    async def submit_next_day(self, update: bool) -> str:
        if self.down:
            raise AgentUnavailable
        self.asked.append(update)
        return "n-1"

    async def get_next_day(self, task_id: str) -> tuple[str, str | None, Any]:
        return self.state


def _app(tmp_path: Path) -> tuple[App, Agent]:
    app, agent = App(tmp_path), Agent()
    app.client.app.state.agent = agent  # type: ignore[attr-defined]
    return app, agent


def test_the_list_is_passed_on_and_kept_until_an_update(tmp_path: Path) -> None:
    app, agent = _app(tmp_path)
    assert app.client.get("/api/next-day").json() == ANSWER
    assert app.client.get("/api/next-day").json() == ANSWER
    assert agent.asked == [False]
    assert app.client.post("/api/next-day/update").status_code == 403  # no CSRF header
    assert app.client.post("/api/next-day/update", headers=HEADERS).json() == ANSWER
    assert agent.asked == [False, True]


def test_a_refusal_a_bad_answer_and_no_agent(tmp_path: Path) -> None:
    app, agent = _app(tmp_path)
    agent.state = ("rejected", "the database is busy", None)
    resp = app.client.get("/api/next-day")
    assert (resp.status_code, resp.json()["error"]["message"]) == (409, "the database is busy")
    agent.state = ("completed", None, {"as_of": "2026-12-09"})
    assert app.client.get("/api/next-day").status_code == 503
    agent.down = True
    assert app.client.get("/api/next-day").json()["error"]["code"] == "AGENT_UNAVAILABLE"


def test_signing_in_is_required(tmp_path: Path) -> None:
    app, _ = _app(tmp_path)
    app.client.cookies.clear()
    assert app.client.get("/api/next-day").status_code == 401
    assert app.client.post("/api/next-day/update", headers=HEADERS).status_code == 401
