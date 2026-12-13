"""The prediction list: always labelled not validated, a stop shown from the current price. No network."""

from datetime import date
from pathlib import Path
from typing import Any

import pytest
from midas_web.reporting import prediction, saturday
from midas_web.reporting.prediction import shaped
from test_protection import HEADERS  # noqa: F401
from test_track_record import App

LIST = {"as_of": "2026-12-11", "validated": True, "picks": [
    {"rank": 1, "ticker": "aaa", "score": 0.12, "stop_pct": 0.1},
    {"rank": 2, "ticker": "BBB", "score": 0.1, "stop_pct": 0.08}],
    "rules": {"buy": "the first session after the signal Friday"},
    "study": {"result": "not passed", "t_28_days": 0.7}}


def test_the_list_is_checked_and_can_never_say_validated() -> None:
    found = shaped(LIST)
    assert found is not None and found["validated"] is False
    assert [p["ticker"] for p in found["picks"]] == ["AAA", "BBB"]
    assert "failed its test" in found["label"]
    assert shaped({"picks": [{"ticker": 5, "stop_pct": 0.1}]}) is None
    assert shaped("junk") is None


class Agent:
    async def submit_predict(self) -> str:
        return "t"

    async def get_predict(self, task_id: str) -> tuple[str, str | None, Any]:
        return "completed", None, LIST


def test_the_page_adds_the_stop_from_the_current_price(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = App(tmp_path, key=False)
    app.client.app.state.agent = Agent()

    async def price(request: Any, symbol: str) -> float | None:
        return {"AAA": 50.0}.get(symbol)

    monkeypatch.setattr(prediction, "_price", price)
    body = app.client.get("/api/prediction").json()
    first, second = body["picks"]
    assert body["validated"] is False and first["stop_at"] == pytest.approx(45.0)
    assert first["buy_at"] == 50.0 and first["sell_at"] is None  # no price service in this test
    assert second["price"] is None and second["stop_at"] is None and second["sell_at"] is None


def test_the_weekend_job_makes_the_list_only_when_this_weeks_is_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ran: list[Path] = []
    monkeypatch.setattr(saturday, "predict", lambda midas: ran.append(midas) or True)
    week = date(2026, 12, 11)
    assert saturday.prediction_due(tmp_path, week) is None and ran == [tmp_path]  # none yet
    (tmp_path / "predictions").mkdir()
    (tmp_path / "predictions" / "latest.json").write_text('{"as_of": "2026-12-11"}')
    assert saturday.prediction_due(tmp_path, week) is None and len(ran) == 1  # this week's is there
    assert saturday.prediction_due(tmp_path, date(2026, 12, 18)) is None and len(ran) == 2
    monkeypatch.setattr(saturday, "predict", lambda midas: False)
    assert saturday.prediction_due(tmp_path, date(2026, 12, 25)) == "the prediction list failed"
