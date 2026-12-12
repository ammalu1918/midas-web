"""Scenario inputs, the request to the agent and what is stored. No network, no model."""

from datetime import UTC, date, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from midas_web.core.store import SavedReport
from midas_web.reporting import scenarios
from midas_web.reporting.review import Week
from test_monthly import START, walk
from test_protection import HEADERS
from test_track_record import App

DAY = date(2026, 12, 11)
NAME = {"ticker": "AAA", "action": "Buy", "reason": "returned 86.3% against SPY's 9.8%",
        "plan": {"stop": 16.15, "review_date": "2027-01-11", "exit_reasons": ["close below the 200-day average"]}}


def test_the_catalysts_are_the_dated_events_inside_the_month() -> None:
    found = scenarios.catalysts(date(2026, 12, 20))
    assert [c["text"] for c in found] == ["2027-01-13: CPI release"]
    assert found[0]["id"] == "C1"


def test_every_input_fact_has_an_id_and_numbers_are_formatted_once() -> None:
    from midas_web.reporting.monthly import outlook

    closes = walk(800)
    found = outlook(closes, START + __import__("datetime").timedelta(days=799))
    assert found is not None
    month = {"from": "2026-11-10", "to": "2026-12-11", "return": -0.079, "spy": -0.06}
    inputs = scenarios.build_inputs(NAME, found, month, [{"title": "A headline", "day": "2026-12-09"}], DAY)
    ids = [e["id"] for e in inputs["evidence"]]
    assert ids == ["E1", "E2", "E3", "E4", "E5", "N1"]
    texts = {e["id"]: e["text"] for e in inputs["evidence"]}
    assert "-7.9% against SPY -6.0%" in texts["E3"] and "Unconfirmed headline" in texts["N1"]
    assert inputs["horizon"] == "21 trading days"


def fake_prices(closes: dict[date, float]) -> Any:
    one = SimpleNamespace(series=SimpleNamespace(closes=closes))
    return {"AAA": one, "SPY": one}


class Agent:
    def __init__(self) -> None:
        self.calls = 0
        self.sent: dict[str, Any] = {}

    async def submit_scenario(self, ticker: str, inputs: dict[str, Any]) -> str:
        self.calls += 1
        self.sent = inputs
        return "t1"

    async def get_scenario(self, task_id: str) -> tuple[str, str | None, Any]:
        case = {"driver": "x, E1", "evidence": ["E1"], "catalysts": [], "confirms": [], "invalidates": []}
        data = {"scenarios": {"bull": case, "base": case, "bear": case}, "unstable": True,
                "passed": 2, "runs": 3, "usage": None}
        return "completed", None, data


def test_scenarios_are_asked_once_stored_and_only_for_a_buy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = App(tmp_path)
    agent = Agent()
    app.client.app.state.agent = agent
    closes = walk(800)
    last = START + __import__("datetime").timedelta(days=799)
    report = SavedReport(
        id="r", kind="weekly", owner="a@x.com", symbol=None, as_of=DAY,
        created_at=datetime(2026, 12, 1, tzinfo=UTC), completed_at=datetime(2026, 12, 1, tzinfo=UTC),
        markdown="", orders=[], shortlist=10, record={"names": [NAME]}, mode="momentum",
    )
    monkeypatch.setattr(scenarios, "weeks", lambda reports: [Week(report, {"AAA": NAME})])
    service = app.client.app.state.prices
    monkeypatch.setattr(service, "last_session_day", lambda: last)

    async def load(wanted: Any, benchmark: str) -> Any:
        return fake_prices(closes), None

    monkeypatch.setattr(service, "load", load)
    assert app.client.post("/api/monthly-outlook/ZZZ/scenarios", headers=HEADERS).status_code == 404
    first = app.client.post("/api/monthly-outlook/AAA/scenarios", headers=HEADERS)
    assert first.status_code == 200, first.text
    body = first.json()
    assert body["written"] is True and body["unstable"] is True
    assert agent.calls == 1 and agent.sent["evidence"][0]["id"] == "E1"
    again = app.client.post("/api/monthly-outlook/AAA/scenarios", headers=HEADERS).json()
    assert again["written"] is False and agent.calls == 1  # no second request, no second spend
    kept = app.client.get("/api/monthly-outlook/scenarios").json()["scenarios"]["AAA"]
    assert kept["unstable"] is True and kept["body"]["scenarios"]["bull"]["evidence"] == ["E1"]
