"""Saved reports: storage, background saving and the history endpoints."""

import asyncio
import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import psycopg
import pytest
from conftest import database_url, make_store
from fastapi.testclient import TestClient
from midas_web.core.config import Settings
from midas_web.core.store import (
    SCHEMA_VERSION,
    ReportStore,
    SavedReport,
    StoreError,
    StoreUnavailable,
)
from midas_web.main import create_app
from midas_web.reporting.a2a_client import A2AClient, AgentTask, AgentUnavailable
from midas_web.reporting.jobs import OUTAGE_LIMIT, JobService, TooManyJobs
from test_auth import ENV, FakeVerifier
from test_jobs import ALICE, BOB, FakeClient
from test_reports_api import HEADERS, sign_in

NOW = datetime(2026, 12, 2, 15, 0, tzinfo=UTC)
BUY = {"ticker": "AAA", "side": "buy", "weight": 0.1, "price": 10.0, "price_date": "2026-11-30"}
SELL = {"ticker": "BBB", "side": "sell", "weight": 0.0, "price": 5.0, "price_date": "2026-11-30"}


def saved(report_id: str, kind: str = "weekly", owner: str = ALICE, **extra: Any) -> SavedReport:
    values: dict[str, Any] = {
        "id": report_id,
        "kind": kind,
        "owner": owner,
        "symbol": "AAPL" if kind == "ticker" else None,
        "as_of": date(2026, 11, 30) if kind == "weekly" else None,
        "created_at": NOW,
        "completed_at": NOW,
        "markdown": f"# {report_id}",
        "orders": None,
    }
    return SavedReport(**{**values, **extra})


def service(path: Path) -> tuple[JobService, FakeClient]:
    client = FakeClient()
    return JobService(client, clock=lambda: NOW, store=make_store(path)), client


def test_db_path_setting() -> None:
    url = "postgresql://midas:secret@127.0.0.1:5432/midas_web"
    settings = Settings.from_env({**ENV, "MIDAS_WEB_DATABASE_URL": url})
    assert settings.database_url == url and "secret" not in repr(settings)


def test_store_survives_reopening_and_is_private(tmp_path: Path) -> None:
    make_store(tmp_path / "r.db").save(saved("w1", orders=[BUY]))
    assert make_store(tmp_path / "r.db").get_visible("w1", BOB) == saved("w1", orders=[BUY])
    with psycopg.connect(database_url(tmp_path / "r.db")) as db:
        row = db.execute("SELECT max(version) FROM schema_version").fetchone()
    assert row == (SCHEMA_VERSION,)


def test_store_refuses_a_newer_schema(tmp_path: Path) -> None:
    make_store(tmp_path / "r.db").open()
    with psycopg.connect(database_url(tmp_path / "r.db")) as db:
        db.execute("INSERT INTO schema_version VALUES (99)")
    with pytest.raises(StoreError, match="newer"):
        make_store(tmp_path / "r.db").open()
    with psycopg.connect(database_url(tmp_path / "r.db")) as db:
        count = db.execute("SELECT count(*) FROM schema_version").fetchone()
        assert count == (SCHEMA_VERSION + 1,)


async def test_completed_job_is_saved_without_a_browser(tmp_path: Path) -> None:
    svc, client = service(tmp_path / "r.db")
    weekly = await svc.start_weekly(ALICE)
    ticker = await svc.start_ticker(BOB, "msft")
    client.tasks["w-1"] = AgentTask("completed", "# W", None, [BUY, SELL])
    client.tasks["t-1"] = AgentTask("completed", "# T", None)
    await svc.poll_unfinished()
    after_restart = make_store(tmp_path / "r.db")
    stored = after_restart.get_visible(weekly.id, BOB)
    assert stored is not None
    assert (stored.markdown, stored.orders, stored.as_of) == ("# W", [BUY, SELL], date(2026, 11, 27))
    mine = after_restart.get_visible(ticker.id, BOB)
    assert mine is not None and mine.symbol == "MSFT"
    assert after_restart.get_visible(ticker.id, ALICE) is None


async def test_unsuccessful_job_is_not_saved(tmp_path: Path) -> None:
    svc, client = service(tmp_path / "r.db")
    await svc.start_weekly(ALICE)
    client.tasks["w-1"] = AgentTask("failed", None, None)
    await svc.poll_unfinished()
    assert make_store(tmp_path / "r.db").list_visible(ALICE) == []


async def test_background_poll_rides_out_a_short_outage(tmp_path: Path) -> None:
    svc, client = service(tmp_path / "r.db")
    job = await svc.start_weekly(ALICE)
    client.down = True
    await svc.poll_unfinished()
    assert job.status == "queued"
    client.down = False
    client.tasks["w-1"] = AgentTask("completed", "# W", None)
    await svc.poll_unfinished()
    assert job.status == "completed" and job.saved


async def test_a_lasting_outage_fails_the_job(tmp_path: Path) -> None:
    clock = [NOW]
    client = FakeClient()
    svc = JobService(client, clock=lambda: clock[0], store=make_store(tmp_path / "r.db"))
    job = await svc.start_weekly(ALICE)
    client.down = True
    for _ in range(50):
        await svc.get(job.id, ALICE)
        await svc.poll_unfinished()
    assert job.status == "queued"  # many quick failures are still one short outage
    clock[0] = NOW + OUTAGE_LIMIT
    await svc.poll_unfinished()
    assert job.status == "failed"


async def test_one_failed_status_check_keeps_the_job_and_the_limit(tmp_path: Path) -> None:
    svc, client = service(tmp_path / "r.db")
    job = await svc.start_weekly(ALICE)
    client.down = True
    assert (await svc.get(job.id, ALICE)).status == "queued"
    with pytest.raises(TooManyJobs):
        await svc.start_weekly(ALICE, 5)
    assert (await svc.start_weekly(BOB)) is job
    client.down = False
    client.tasks["w-1"] = AgentTask("completed", "# W", None)
    await svc.poll_unfinished()
    assert job.saved and len(client.weekly) == 1


async def test_saved_weekly_report_is_reused_after_a_restart(tmp_path: Path) -> None:
    svc, client = service(tmp_path / "r.db")
    first = await svc.start_weekly(ALICE)
    client.tasks["w-1"] = AgentTask("completed", "# W", None, [BUY])
    await svc.poll_unfinished()
    restarted, agent = service(tmp_path / "r.db")
    again = await restarted.start_weekly(BOB)
    assert (again.id, again.status, again.markdown) == (first.id, "completed", "# W")
    assert (await restarted.get(first.id, BOB)).markdown == "# W"
    assert agent.weekly == []
    await restarted.start_weekly(BOB, 5)  # other settings still run
    assert len(agent.weekly) == 1


async def test_an_unsaveable_report_does_not_hold_up_the_others(tmp_path: Path) -> None:
    class Picky(ReportStore):
        def save(self, report: SavedReport) -> None:
            if report.kind == "weekly":
                raise UnicodeEncodeError("utf-8", "x", 0, 1, "bad")
            super().save(report)

    client = FakeClient()
    svc = JobService(client, clock=lambda: NOW, store=Picky(database_url(tmp_path / "r.db")))
    weekly = await svc.start_weekly(ALICE)
    ticker = await svc.start_ticker(ALICE, "msft")
    client.tasks["w-1"] = AgentTask("completed", "# W", None)
    client.tasks["t-1"] = AgentTask("completed", "# T", None)
    await svc.poll_unfinished()
    assert ticker.saved and not weekly.saved


async def test_failed_save_is_retried_and_the_job_kept(tmp_path: Path) -> None:
    down = [True]

    class Away(ReportStore):
        def save(self, report: SavedReport) -> None:
            if down[0]:
                raise StoreUnavailable("away")
            super().save(report)

    clock = [NOW]
    client = FakeClient()
    store = Away(database_url(tmp_path / "r.db"))
    svc = JobService(client, clock=lambda: clock[0], store=store)
    job = await svc.start_ticker(ALICE, "msft")
    client.tasks["t-1"] = AgentTask("completed", "# T", None)
    assert (await svc.get(job.id, ALICE)).markdown == "# T"
    assert not job.saved
    clock[0] = NOW + timedelta(days=3)
    await svc.start_ticker(BOB, "aapl")  # eviction runs here
    down[0] = False
    await svc.poll_unfinished()
    assert job.saved and store.get_visible(job.id, ALICE) is not None


async def test_poller_runs_until_cancelled_and_survives_errors(tmp_path: Path) -> None:
    class Flaky(FakeClient):
        async def get_task(self, task_id: str) -> AgentTask:
            self.get_calls += 1
            if self.get_calls == 1:
                raise RuntimeError("boom")
            return AgentTask("completed", "# W", None)

    svc = JobService(Flaky(), clock=lambda: NOW, store=make_store(tmp_path / "r.db"))
    job = await svc.start_weekly(ALICE)
    poller = asyncio.create_task(svc.run_poller(0.001))
    for _ in range(500):
        if job.saved:
            break
        await asyncio.sleep(0.002)
    poller.cancel()
    assert job.saved


def test_app_starts_and_stops_the_poller(tmp_path: Path) -> None:
    events: list[str] = []

    class Spy(JobService):
        async def run_poller(self, interval: float = 0) -> None:
            events.append("start")
            try:
                await asyncio.sleep(60)
            except asyncio.CancelledError:
                events.append("stop")
                raise

    app = create_app(Settings.from_env(ENV), job_service=Spy(FakeClient()), static_dir=tmp_path)
    with TestClient(app) as client:
        client.get("/api/health")
        assert events == ["start"]
    assert events == ["start", "stop"]


@pytest.mark.parametrize(
    ("data", "expected"),
    [
        ({"orders": [BUY]}, [BUY]),
        ({"orders": []}, []),
        ({"orders": [BUY, {"side": "buy"}]}, None),
        ({"orders": "no"}, None),
        ({"orders": [{**BUY, "weight": 10**400}]}, None),
        ({"orders": [{**BUY, "weight": 1.5}]}, None),
        ({"orders": [{**BUY, "ticker": "\ud800"}]}, None),
    ],
)
async def test_client_reads_the_orders_artifact(data: Any, expected: Any) -> None:
    result = {
        "id": "t1",
        "status": {"state": "completed"},
        "artifacts": [
            {"name": "weekly-report", "parts": [{"kind": "text", "text": "# R"}]},
            {"name": "paper-orders", "parts": [{"kind": "data", "data": data}]},
        ],
    }
    transport = httpx.MockTransport(
        lambda r: httpx.Response(200, content=json.dumps({"result": result}))
    )
    client = A2AClient("http://agent/", None, httpx.AsyncClient(transport=transport))
    try:
        task = await client.get_task("t1")
    except AgentUnavailable:
        pytest.fail("bad order data must not lose the report")
    assert task.orders == expected


def api(tmp_path: Path) -> tuple[TestClient, FakeVerifier, ReportStore]:
    store = make_store(tmp_path / "r.db")
    verifier = FakeVerifier()
    app = create_app(
        Settings.from_env(ENV), verifier=verifier, job_service=JobService(FakeClient(), store=store)
    )
    store.save(saved("w1", owner="a@x.com", orders=[BUY, SELL]))
    store.save(saved("t-a", "ticker", "a@x.com", completed_at=NOW + timedelta(hours=1)))
    store.save(saved("t-b", "ticker", "b@x.com", completed_at=NOW + timedelta(hours=2)))
    return TestClient(app, follow_redirects=False), verifier, store


def test_history_requires_sign_in(tmp_path: Path) -> None:
    client, _, _ = api(tmp_path)
    assert client.get("/api/reports").status_code == 401
    assert client.get("/api/reports/w1").status_code == 401
    assert client.delete("/api/reports/t-a", headers=HEADERS).status_code == 401


def test_list_is_newest_first_and_limited_to_what_the_user_may_see(tmp_path: Path) -> None:
    client, verifier, _ = api(tmp_path)
    sign_in(client, verifier, "b@x.com")
    resp = client.get("/api/reports")
    reports = resp.json()["reports"]
    assert [r["id"] for r in reports] == ["t-b", "w1"]
    assert reports[1] == {
        "id": "w1",
        "kind": "weekly",
        "symbol": None,
        "as_of": "2026-11-30",
        "completed_at": NOW.isoformat(),
        "picks": ["AAA"],
        "shortlist": None,
        "team": None,
        "mode": "balanced",
        "model": "",
        "analyst_model": "",
        "deletable": False,
    }
    assert reports[0]["deletable"] and reports[0]["picks"] is None
    assert "a@x.com" not in resp.text
    assert client.get("/api/reports/w1").json()["markdown"] == "# w1"


def test_another_users_ticker_report_is_404(tmp_path: Path) -> None:
    client, verifier, store = api(tmp_path)
    sign_in(client, verifier, "b@x.com")
    assert client.get("/api/reports/t-a").status_code == 404
    assert client.delete("/api/reports/t-a", headers=HEADERS).status_code == 404
    assert store.get_visible("t-a", "a@x.com") is not None


def test_delete_rules(tmp_path: Path) -> None:
    client, verifier, store = api(tmp_path)
    sign_in(client, verifier, "a@x.com")
    weekly = client.delete("/api/reports/w1", headers=HEADERS)
    assert weekly.status_code == 403 and store.get_visible("w1", "a@x.com") is not None
    assert client.delete("/api/reports/t-a").status_code == 403  # no CSRF header
    assert client.delete("/api/reports/t-a", headers=HEADERS).status_code == 204
    assert client.get("/api/reports/t-a").status_code == 404


async def test_unstorable_characters_in_a_report_are_replaced(tmp_path: Path) -> None:
    body = (
        '{"result": {"id": "t1", "status": {"state": "completed"}, "artifacts": '
        '[{"name": "weekly-report", "parts": [{"kind": "text", "text": "a\\ud800b"}]}]}}'
    )
    transport = httpx.MockTransport(lambda r: httpx.Response(200, content=body))
    task = await A2AClient("http://agent/", None, httpx.AsyncClient(transport=transport)).get_task("t1")
    assert task.markdown == "a?b"
    make_store(tmp_path / "r.db").save(saved("w", markdown=task.markdown))
