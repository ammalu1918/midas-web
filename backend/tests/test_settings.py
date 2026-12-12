"""Weekly report settings: what the agent receives, caching and the per-user limit."""

import asyncio
from datetime import date
from pathlib import Path

import pytest
from conftest import make_store
from midas_web.reporting.a2a_client import AgentTask
from midas_web.reporting.jobs import JobService, TooManyJobs
from test_jobs import ALICE, BOB, FakeClient, make
from test_reports_api import HEADERS, signed_in

URL = "/api/reports/weekly"
WEEK = {"as_of": "2026-11-27"}


@pytest.mark.parametrize("body", [None, {}, {"shortlist": 10, "team": False}])
def test_default_settings(body: object) -> None:
    client, _, agent = signed_in()
    assert client.post(URL, json=body, headers=HEADERS).status_code == 202
    assert agent.sends == [{**WEEK, "shortlist": 10, "team": False}]


@pytest.mark.parametrize(("shortlist", "team"), [(5, False), (10, True), (20, True)])
def test_other_settings_are_sent_as_a_what_if(shortlist: int, team: bool) -> None:
    client, _, agent = signed_in()
    client.post(URL, json={"shortlist": shortlist, "team": team}, headers=HEADERS)
    assert agent.sends == [{**WEEK, "shortlist": shortlist, "team": team, "record_orders": False}]


@pytest.mark.parametrize(
    "body", [{"shortlist": 0}, {"shortlist": 21}, {"shortlist": "5"}, {"shortlist": True}, {"team": "yes"}]
)
def test_out_of_range_is_422_and_agent_untouched(body: object) -> None:
    client, _, agent = signed_in()
    resp = client.post(URL, json=body, headers=HEADERS)
    assert resp.status_code == 422
    assert resp.json()["error"]["code"] == "VALIDATION_ERROR"
    assert agent.requests == 0


def test_second_unfinished_run_is_429() -> None:
    client, _, agent = signed_in()
    client.post(URL, headers=HEADERS)
    resp = client.post(URL, json={"shortlist": 5}, headers=HEADERS)
    assert resp.status_code == 429
    assert resp.json()["error"]["code"] == "TOO_MANY_JOBS"
    assert len(agent.sends) == 1


async def test_different_settings_start_a_new_job_after_the_first_finishes() -> None:
    svc, client = make()
    first = await svc.start_weekly(ALICE)
    client.tasks["w-1"] = AgentTask("completed", "# R", None)
    second = await svc.start_weekly(ALICE, 5, True)
    assert second.id != first.id
    assert client.settings == [(10, False, True), (5, True, False)]
    assert (await svc.get(first.id, ALICE)).markdown == "# R"
    assert await svc.start_weekly(ALICE) is first  # still cached under its own settings


async def test_the_limit_is_per_user_and_never_blocks_reuse() -> None:
    svc, client = make()
    default = await svc.start_weekly(ALICE)
    theirs = await svc.start_weekly(BOB, 5)
    assert await svc.start_weekly(ALICE, 5) is theirs
    assert await svc.start_weekly(BOB) is default
    with pytest.raises(TooManyJobs):
        await svc.start_weekly(ALICE, 3)
    assert len(client.weekly) == 2
    await svc.start_ticker(ALICE, "msft")  # the ticker limit is separate


async def test_concurrent_requests_cannot_pass_the_limit() -> None:
    svc, client = make()
    results = await asyncio.gather(
        svc.start_weekly(ALICE, 3), svc.start_weekly(ALICE, 4), return_exceptions=True
    )
    assert sum(isinstance(r, TooManyJobs) for r in results) == 1
    assert len(client.weekly) == 1


async def test_a_failed_submit_does_not_hold_the_limit() -> None:
    svc, client = make()
    client.down = True
    assert (await svc.start_weekly(ALICE)).status == "failed"
    client.down = False
    assert (await svc.start_weekly(ALICE, 5)).status == "queued"


async def test_saved_report_keeps_its_settings(tmp_path: Path) -> None:
    client = FakeClient()
    store = make_store(tmp_path / "r.db")
    svc = JobService(client, store=store)
    job = await svc.start_weekly(ALICE, 7, True)
    client.tasks["w-1"] = AgentTask("completed", "# R", None)
    await svc.poll_unfinished()
    stored = store.get_visible(job.id, ALICE)
    assert stored is not None and (stored.shortlist, stored.team) == (7, True)
    assert isinstance(stored.as_of, date)
