"""The weekly review: changes, cards, alerts and the holdings check. No network."""

from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from midas_web.core.store import SavedReport
from midas_web.reporting import review
from midas_web.reporting.review import Week, alerts, card, changes, check
from midas_web.trading.ledger import Level
from test_track_record import App

DAY = date(2026, 12, 11)


def name(symbol: str, action: str = "Buy", score: float = 2.0, **more: Any) -> dict[str, Any]:
    return {"ticker": symbol, "action": action, "score": score, "sector": "Tech",
            "reason": f"{symbol} reason", "data": {"prices_latest": "2026-12-10"}, **more}


def week(day: date, *names: dict[str, Any], validated: bool | None = False) -> Week:
    report = SavedReport(
        id=str(day), kind="weekly", owner="a@b.c", symbol=None, as_of=day,
        created_at=datetime(2026, 12, 1, tzinfo=UTC),
        completed_at=datetime(2026, 12, 1, tzinfo=UTC), markdown="", orders=[],
        shortlist=10, record={"names": list(names), "validated": validated}, mode="momentum",
    )
    return Week(report, {n["ticker"]: n for n in names})


def test_changes_lists_added_dropped_labels_scores_and_flags() -> None:
    before = week(date(2026, 12, 4), name("AAA"), name("BBB"), name("CCC", score=1.0))
    now = week(
        DAY, name("AAA"), name("BBB", "Hold"), name("CCC", score=2.0, unstable=True), name("DDD")
    )
    found = changes(now, before)
    assert found["previous"] == "2026-12-04"
    assert [a["symbol"] for a in found["added"]] == ["DDD"]
    assert [d["symbol"] for d in found["dropped"]] == ["BBB"]
    assert found["dropped"][0]["now"] == "Hold"
    assert [s["symbol"] for s in found["scores"]] == ["CCC"]
    assert found["flags"] == [{"symbol": "CCC", "flags": ["unstable score"]}]


def test_the_first_week_has_nothing_to_compare() -> None:
    assert changes(week(DAY, name("AAA")), None)["added"] == []


def test_weeks_takes_the_widest_report_of_each_day_newest_first() -> None:
    a, b = week(date(2026, 12, 4), name("AAA")), week(DAY, name("BBB"))
    narrow = SavedReport(**{**b.report.__dict__, "id": "x", "shortlist": 5})
    found = review.weeks([a.report, narrow, b.report])
    assert [w.report.id for w in found] == [str(DAY), "2026-12-04"]


def test_a_card_carries_the_plan_label_flags_and_unverified_claims() -> None:
    plan = {"stop": 9.0, "buy_date": "2026-12-14", "review_date": "2027-01-11", "exit_reasons": ["x"]}
    shown = card(name("AAA", plan=plan, bull_case="strong", near_threshold=True), False)
    assert shown["plan"]["note"] == "A plan from fixed rules, not a forecast."
    assert shown["plan"]["exits"] == ["x"]
    assert shown["flags"] == ["near threshold", "not validated"]
    assert shown["verified"] is False and shown["bull"] == "strong"
    cited = {"source_id": "s", "metric": "m", "value": 1, "period_date": None, "available_at": "2026-12-01"}
    assert card(name("AAA", citations=[cited]), True)["evidence"] == [cited]


def test_alerts_for_stops_review_dates_thesis_breaks_and_gaps() -> None:
    plan = {"stop": 9.0, "buy_date": "2026-12-14", "review_date": "2026-12-10", "exit_reasons": []}
    before = week(date(2026, 12, 4), name("AAA"), name("BBB"), name("CCC"))
    now = week(DAY, name("AAA", plan=plan), name("BBB", "Hold"), name("CCC"))
    since = datetime(2026, 12, 1, tzinfo=UTC)
    levels = {"AAA": Level(10.0, None, date(2026, 12, 1), since), "CCC": Level(100.0, None, DAY, since)}
    held = {"AAA": 10.2, "BBB": 5.0, "CCC": 90.0}
    kinds = [(a["kind"], a["symbol"]) for a in alerts(now, before, held, levels, DAY)]
    assert ("stop", "AAA") in kinds  # within 3%
    assert ("stop", "CCC") in kinds  # below
    assert ("review", "AAA") in kinds
    assert ("thesis", "BBB") in kinds
    assert all(k != "data gap" for k, _ in kinds)
    # The same state gives the same alerts, once each.
    assert len(kinds) == len(set(kinds))
    old = alerts(now, before, {}, {}, date(2026, 12, 25))
    assert [a["kind"] for a in old] == ["data gap"]
    assert alerts(None, None, {}, {}, DAY)[0]["kind"] == "data gap"


def test_the_check_marks_uncovered_names_and_flags_concentration() -> None:
    now = week(DAY, name("AAA", plan={"stop": 9.0, "review_date": "2027-01-11"}), name("BBB"))
    found = check(now, {"SPY": 1000.0, "AAA": 800.0, "ZZZ": 100.0, "BBB": 100.0}, {})
    rows = {r["symbol"]: r for r in found["rows"]}
    assert rows["ZZZ"]["covered"] is False and rows["ZZZ"]["label"] is None
    assert rows["SPY"]["share"] is None
    assert rows["AAA"]["stop"] == 9.0 and rows["AAA"]["label"] == "Buy"
    assert any(n.startswith("AAA is 80%") for n in found["concentration"])
    assert any(n.startswith("Tech is 90%") for n in found["concentration"])


SEEN = datetime(2026, 12, 1, tzinfo=UTC)


def test_the_stop_loss_total_counts_each_stop_and_names_holdings_without_one() -> None:
    values = {"AAA": 1000.0, "BBB": 500.0, "CCC": 500.0}
    prices = {"AAA": 10.0, "BBB": 5.0, "CCC": 5.0}
    quantity = {"AAA": 100.0, "BBB": 100.0, "CCC": 100.0}
    levels = {"AAA": Level(9.0, None, DAY, SEEN), "BBB": Level(6.0, None, DAY, SEEN)}  # BBB's stop is above its price
    found = check(None, values, prices, quantity, levels)
    risk = found["stop_risk"]
    assert risk["amount"] == pytest.approx(100.0) and risk["share"] == pytest.approx(0.05)
    assert risk["missing"] == ["CCC"]
    assert not any("every stop" in n for n in found["concentration"])  # 5.0% is not above the limit
    levels["AAA"] = Level(8.0, None, DAY, SEEN)
    found = check(None, values, prices, quantity, levels)
    assert any("every stop is hit you lose 10.0%" in n for n in found["concentration"])


def test_the_page_reads_with_no_reports(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    app = App(tmp_path, key=False)
    body = app.client.get("/api/review").json()
    assert body["as_of"] is None and body["cards"] == []
    assert body["alerts"][0]["kind"] == "data gap"
    assert "not investment advice" in body["disclosure"]


def test_last_month_is_measured_over_the_same_sessions_as_spy() -> None:
    days = [date(2026, 11, 1) + timedelta(days=i) for i in range(30)]
    spy = {d: 100.0 + i for i, d in enumerate(days)}
    stock = {d: 50.0 - i * 0.5 for i, d in enumerate(days)}
    found = review.last_month({"SPY": spy, "AAA": stock})
    assert found["AAA"]["from"] == days[-22].isoformat() and found["AAA"]["to"] == days[-1].isoformat()
    assert found["AAA"]["return"] < 0 < found["AAA"]["spy"]
    assert review.last_month({"SPY": {days[0]: 1.0}}) == {}
