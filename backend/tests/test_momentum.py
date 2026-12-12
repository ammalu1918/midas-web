"""The momentum mode: asked for, kept apart from balanced reports, and shown as what it is."""

from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from conftest import make_store
from midas_web.reporting.jobs import JobService
from midas_web.reporting.performance import first_default_reports
from midas_web.reporting.record import parse_record
from test_decisions import LAST, THIS, app, name, parsed, record
from test_history import NOW, saved
from test_jobs import ALICE, FakeClient
from test_reports_api import sign_in, signed_in

PLAN = {"buy_date": "2026-12-07", "review_date": "2027-01-04", "stop": 9.0,
        "exit_reasons": ["close at or below the stop of 9.00"]}


def momentum(report_id: str, as_of: Any = THIS, **extra: Any) -> Any:
    data = parsed(name("AAA", "Buy", 2.5, plan=PLAN), mode="momentum", validated=False,
                  as_of=as_of.isoformat())
    return saved(report_id, as_of=as_of, shortlist=10, team=False, record=data,
                 mode="momentum", orders=[], **extra)


def test_the_record_keeps_mode_and_plan() -> None:
    result = parsed(name("AAA", plan=PLAN), mode="momentum", validated=False)
    assert (result["mode"], result["validated"]) == ("momentum", False)
    assert result["names"][0]["plan"] == PLAN
    older = parsed(name("AAA"))
    assert (older["mode"], older["validated"], older["names"][0]["plan"]) == ("balanced", None, None)
    assert parse_record(record(name("AAA"), mode="hunch")) is None


async def test_each_mode_has_its_own_weekly_report(tmp_path: Path) -> None:
    client = FakeClient()
    svc = JobService(client, clock=lambda: NOW, store=make_store(tmp_path / "r.db"))
    balanced = await svc.start_weekly(ALICE)
    other = await svc.start_weekly("b@x.com", mode="momentum")
    assert other.id != balanced.id and client.modes == ["balanced", "momentum"]
    # Only the default balanced run may record paper orders.
    assert [s[2] for s in client.settings] == [True, False]
    assert await svc.start_weekly("c@x.com", mode="momentum") is other


@pytest.mark.parametrize("kwargs", [{"mode": "momentum", "team": True}, {"mode": "long_term"},
                                    {"mode": "long_term_value", "team": True}])
async def test_settings_the_agent_would_refuse(tmp_path: Path, kwargs: dict[str, Any]) -> None:
    client = FakeClient()
    svc = JobService(client, clock=lambda: NOW, store=make_store(tmp_path / "r.db"))
    with pytest.raises(ValueError):
        await svc.start_weekly(ALICE, **kwargs)
    assert client.weekly == []


def test_the_request_names_the_mode() -> None:
    client, _, _agent = signed_in()
    headers = {"X-Requested-With": "midas-web"}
    for bad in ({"mode": "momentum", "team": True}, {"mode": "short_term_value"}):
        assert client.post("/api/reports/weekly", json=bad, headers=headers).status_code == 422
    answer = client.post("/api/reports/weekly", json={"mode": "momentum"}, headers=headers)
    assert answer.status_code == 202


def test_saved_modes_are_compared_and_tracked_apart(tmp_path: Path) -> None:
    client, verifier, store = app(tmp_path / "r.db")
    earlier = momentum("m-last", LAST)
    store.save(earlier)
    store.save(saved("b-last", as_of=LAST, shortlist=10, team=False,
                     record=parsed(name("ZZZ"), as_of=LAST.isoformat()),
                     completed_at=NOW - timedelta(hours=2)))
    store.save(momentum("m-now"))
    sign_in(client, verifier)
    body = client.get("/api/reports/m-now/decisions").json()
    assert (body["mode"], body["names"][0]["plan"]) == ("momentum", PLAN)
    assert body["changes"]["report_id"] == "m-last"
    listed = {r["id"]: r for r in client.get("/api/reports").json()["reports"]}
    assert listed["m-now"]["mode"] == "momentum" and listed["m-now"]["picks"] is None
    history = client.get("/api/stocks/AAA").json()
    assert history["entries"][0]["mode"] == "momentum" and history["latest"]["mode"] == "momentum"
    kept = first_default_reports(store.list_visible("a@x.com"))
    assert [r.id for r in kept] == ["b-last"]


def test_a_long_term_record_keeps_a_plan_without_a_stop() -> None:
    plan = {**PLAN, "stop": None}
    result = parsed(name("AAA", plan=plan), mode="long_term_value", validated=False,
                    unsupported=["SPG"])
    assert (result["mode"], result["unsupported"]) == ("long_term_value", ["SPG"])
    assert result["names"][0]["plan"] == plan


async def test_long_term_value_has_its_own_weekly_report(tmp_path: Path) -> None:
    client = FakeClient()
    svc = JobService(client, clock=lambda: NOW, store=make_store(tmp_path / "r.db"))
    await svc.start_weekly(ALICE, mode="momentum")
    await svc.start_weekly("b@x.com", mode="long_term_value")
    assert client.modes == ["momentum", "long_term_value"]
    assert [s[2] for s in client.settings] == [False, False]
