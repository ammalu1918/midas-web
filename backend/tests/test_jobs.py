import asyncio
from datetime import UTC, date, datetime, timedelta

import pytest
from midas_web.reporting.a2a_client import AgentTask, AgentUnavailable
from midas_web.reporting.jobs import OUTAGE_LIMIT, JobNotFound, JobService, TooManyJobs

ALICE = "alice@example.com"
BOB = "bob@example.com"


class FakeClient:
    def __init__(self) -> None:
        self.weekly: list[tuple[date, int]] = []
        self.tickers: list[str] = []
        self.settings: list[tuple[int, bool, bool]] = []
        self.modes: list[str] = []
        self.tasks: dict[str, AgentTask] = {}
        self.down = False
        self.get_calls = 0

    async def _next(self, prefix: str, count: int) -> str:
        await asyncio.sleep(0)
        if self.down:
            raise AgentUnavailable
        task_id = f"{prefix}-{count}"
        self.tasks[task_id] = AgentTask("submitted", None, None)
        return task_id

    async def submit_top_picks(
        self, as_of: date, shortlist: int, team: bool = False, record_orders: bool = True,
        mode: str = "balanced",
    ) -> str:
        self.weekly.append((as_of, shortlist))
        self.settings.append((shortlist, team, record_orders))
        self.modes.append(mode)
        return await self._next("w", len(self.weekly))

    async def submit_ticker(self, symbol: str) -> str:
        self.tickers.append(symbol)
        return await self._next("t", len(self.tickers))

    async def get_task(self, task_id: str) -> AgentTask:
        self.get_calls += 1
        if self.down:
            raise AgentUnavailable
        return self.tasks[task_id]


def make(now: datetime | None = None) -> tuple[JobService, FakeClient]:
    client = FakeClient()
    moment = now or datetime(2026, 12, 2, 15, 0, tzinfo=UTC)  # a Wednesday
    return JobService(client, clock=lambda: moment), client


async def test_weekly_uses_the_last_friday_and_shortlist_10() -> None:
    svc, client = make()
    job = await svc.start_weekly(ALICE)
    assert client.weekly == [(date(2026, 11, 27), 10)]
    assert job.kind == "weekly"
    assert job.status == "queued"
    assert job.owner == ALICE
    assert job.task_id == "w-1"
    assert job.markdown is None


async def test_weekly_is_cached_per_week_across_users() -> None:
    svc, client = make()
    first = await svc.start_weekly(ALICE)
    second = await svc.start_weekly(BOB)
    assert second.id == first.id
    assert len(client.weekly) == 1


async def test_weekly_reused_when_completed() -> None:
    svc, client = make()
    first = await svc.start_weekly(ALICE)
    client.tasks["w-1"] = AgentTask("completed", "# R", None)
    await svc.get(first.id, ALICE)
    again = await svc.start_weekly(ALICE)
    assert again.id == first.id
    assert len(client.weekly) == 1


@pytest.mark.parametrize("state", ["failed", "rejected", "canceled"])
async def test_weekly_not_reused_when_unsuccessful(state: str) -> None:
    svc, client = make()
    first = await svc.start_weekly(ALICE)
    client.tasks["w-1"] = AgentTask(state, None, None)
    await svc.get(first.id, ALICE)
    again = await svc.start_weekly(ALICE)
    assert again.id != first.id
    assert len(client.weekly) == 2


@pytest.mark.parametrize(
    ("now", "friday"),
    [
        (datetime(2026, 12, 4, 23, 59, tzinfo=UTC), date(2026, 11, 27)),  # Friday: not over yet
        (datetime(2026, 12, 5, 0, 0, tzinfo=UTC), date(2026, 12, 4)),  # Saturday
        (datetime(2026, 12, 6, 23, 59, tzinfo=UTC), date(2026, 12, 4)),  # Sunday
        (datetime(2026, 12, 7, 0, 0, tzinfo=UTC), date(2026, 12, 4)),  # Monday
        (datetime(2026, 12, 10, 12, 0, tzinfo=UTC), date(2026, 12, 4)),  # Thursday
        (datetime(2026, 12, 12, 0, 0, tzinfo=UTC), date(2026, 12, 11)),  # next Saturday
    ],
)
async def test_weekly_report_date_is_the_last_completed_friday(now: datetime, friday: date) -> None:
    svc, client = make(now)
    await svc.start_weekly(ALICE)
    assert client.weekly[0][0] == friday


async def test_concurrent_weekly_starts_submit_once() -> None:
    svc, client = make()
    jobs = await asyncio.gather(*(svc.start_weekly(ALICE) for _ in range(5)))
    assert len({j.id for j in jobs}) == 1
    assert len(client.weekly) == 1


async def test_ticker_normalised_and_submitted() -> None:
    svc, client = make()
    job = await svc.start_ticker(ALICE, "  brk.b ")
    assert client.tickers == ["BRK.B"]
    assert job.kind == "ticker"
    assert job.status == "queued"


@pytest.mark.parametrize(
    "bad",
    ["", "   ", "TOOLONGSYM", "ABCDEFGHI", "AB1", "A.", ".A", "A.B.C", "A..B", "A B", "A;B", "ß", "ſ"],
)
async def test_invalid_ticker_rejected(bad: str) -> None:
    svc, client = make()
    with pytest.raises(ValueError, match="invalid ticker"):
        await svc.start_ticker(ALICE, bad)
    assert client.tickers == []


@pytest.mark.parametrize("good,expected", [("ABCDEFGH", "ABCDEFGH"), ("brk.b", "BRK.B"), ("ABCDEFG", "ABCDEFG")])
async def test_valid_ticker_boundaries_accepted(good: str, expected: str) -> None:
    svc, client = make()
    await svc.start_ticker(ALICE, good)
    assert client.tickers == [expected]


async def test_one_unfinished_ticker_job_per_user() -> None:
    svc, client = make()
    await svc.start_ticker(ALICE, "AAPL")
    with pytest.raises(TooManyJobs):
        await svc.start_ticker(ALICE, "MSFT")
    assert client.tickers == ["AAPL"]
    await svc.start_ticker(BOB, "MSFT")  # another user is unaffected


async def test_new_ticker_job_allowed_after_previous_finishes() -> None:
    svc, client = make()
    first = await svc.start_ticker(ALICE, "AAPL")
    client.tasks["t-1"] = AgentTask("completed", "# A", None)
    await svc.get(first.id, ALICE)
    await svc.start_ticker(ALICE, "MSFT")
    assert client.tickers == ["AAPL", "MSFT"]


async def test_limit_sees_finished_job_not_yet_polled() -> None:
    svc, client = make()
    await svc.start_ticker(ALICE, "AAPL")
    client.tasks["t-1"] = AgentTask("completed", "# A", None)
    await svc.start_ticker(ALICE, "MSFT")
    assert client.tickers == ["AAPL", "MSFT"]


async def test_state_mapping_and_completion() -> None:
    svc, client = make()
    job = await svc.start_ticker(ALICE, "AAPL")
    client.tasks["t-1"] = AgentTask("working", None, None)
    assert (await svc.get(job.id, ALICE)).status == "running"
    client.tasks["t-1"] = AgentTask("completed", "# Report", None)
    done = await svc.get(job.id, ALICE)
    assert done.status == "completed"
    assert done.markdown == "# Report"


async def test_final_job_is_not_refreshed_again() -> None:
    svc, client = make()
    job = await svc.start_ticker(ALICE, "AAPL")
    client.tasks["t-1"] = AgentTask("completed", "# R", None)
    await svc.get(job.id, ALICE)
    calls = client.get_calls
    await svc.get(job.id, ALICE)
    assert client.get_calls == calls


async def test_rejected_has_fixed_message() -> None:
    svc, client = make()
    job = await svc.start_ticker(ALICE, "ZZZZ")
    client.tasks["t-1"] = AgentTask("rejected", None, "internal detail")
    got = await svc.get(job.id, ALICE)
    assert got.status == "rejected"
    assert got.message == "That ticker is not covered."


@pytest.mark.parametrize("state", ["failed", "canceled"])
async def test_failed_and_canceled_map_without_leaking_detail(state: str) -> None:
    svc, client = make()
    job = await svc.start_ticker(ALICE, "AAPL")
    client.tasks["t-1"] = AgentTask(state, None, "Traceback secret")
    got = await svc.get(job.id, ALICE)
    assert got.status == state
    assert "secret" not in (got.message or "")
    if state == "failed":
        assert got.message == "The report could not be produced."


async def test_unknown_job_not_found() -> None:
    svc, _ = make()
    with pytest.raises(JobNotFound):
        await svc.get("nope", ALICE)


async def test_ticker_job_hidden_from_other_users_weekly_visible() -> None:
    svc, _ = make()
    ticker = await svc.start_ticker(ALICE, "AAPL")
    with pytest.raises(JobNotFound):
        await svc.get(ticker.id, BOB)
    weekly = await svc.start_weekly(ALICE)
    assert (await svc.get(weekly.id, BOB)).id == weekly.id


async def test_agent_down_on_submit_yields_failed_job() -> None:
    svc, client = make()
    client.down = True
    job = await svc.start_weekly(ALICE)
    assert job.status == "failed"
    assert job.message == "The report could not be produced."
    client.down = False  # a failed job is not reused: recovery works
    again = await svc.start_weekly(ALICE)
    assert again.id != job.id
    assert again.status == "queued"


async def test_failed_ticker_submit_does_not_block_user() -> None:
    svc, client = make()
    client.down = True
    job = await svc.start_ticker(ALICE, "AAPL")
    assert job.status == "failed"
    client.down = False
    again = await svc.start_ticker(ALICE, "AAPL")
    assert again.status == "queued"


async def test_agent_staying_down_on_refresh_yields_failed_job() -> None:
    clock = [datetime(2026, 12, 2, 15, 0, tzinfo=UTC)]
    client = FakeClient()
    svc = JobService(client, clock=lambda: clock[0])
    job = await svc.start_ticker(ALICE, "AAPL")
    client.down = True
    assert (await svc.get(job.id, ALICE)).status == "queued"
    clock[0] += OUTAGE_LIMIT
    got = await svc.get(job.id, ALICE)
    assert got.status == "failed"
    assert got.message == "The report could not be produced."


class GatedClient(FakeClient):
    """Submits and get_task calls block until the test opens the gate."""

    def __init__(self) -> None:
        super().__init__()
        self.submit_gate = asyncio.Event()
        self.get_gate = asyncio.Event()
        self.submit_started = asyncio.Event()
        self.get_started = asyncio.Event()
        self.block_symbols: set[str] = set()
        self.block_weekly = False

    async def submit_top_picks(
        self, as_of: date, shortlist: int, team: bool = False, record_orders: bool = True,
        mode: str = "balanced",
    ) -> str:
        if self.block_weekly:
            self.submit_started.set()
            await self.submit_gate.wait()
        return await super().submit_top_picks(as_of, shortlist, team, record_orders, mode)

    async def submit_ticker(self, symbol: str) -> str:
        if symbol in self.block_symbols:
            self.submit_started.set()
            await self.submit_gate.wait()
        return await super().submit_ticker(symbol)

    async def get_task(self, task_id: str) -> AgentTask:
        self.get_started.set()
        await self.get_gate.wait()
        return await super().get_task(task_id)


def make_gated() -> tuple[JobService, GatedClient]:
    client = GatedClient()
    moment = datetime(2026, 12, 2, 15, 0, tzinfo=UTC)
    return JobService(client, clock=lambda: moment), client


async def test_slow_submit_by_one_user_does_not_block_another() -> None:
    svc, client = make_gated()
    client.block_symbols = {"AAPL"}
    slow = asyncio.create_task(svc.start_ticker(ALICE, "AAPL"))
    await client.submit_started.wait()
    bob = await asyncio.wait_for(svc.start_ticker(BOB, "MSFT"), timeout=5)
    assert bob.status == "queued"
    assert not slow.done()
    client.submit_gate.set()
    assert (await slow).task_id is not None


async def test_concurrent_weekly_second_caller_gets_fully_initialised_job() -> None:
    svc, client = make_gated()
    client.block_weekly = True
    client.get_gate.set()  # the follow-up refresh of the cached job must not block
    first = asyncio.create_task(svc.start_weekly(ALICE))
    await client.submit_started.wait()
    second = asyncio.create_task(svc.start_weekly(BOB))
    client.submit_gate.set()
    a, b = await asyncio.gather(first, second)
    assert a.id == b.id
    assert b.task_id == "w-1"
    assert len(client.weekly) == 1


async def test_concurrent_double_ticker_start_by_one_user() -> None:
    svc, client = make_gated()
    client.block_symbols = {"AAPL", "MSFT"}
    first = asyncio.create_task(svc.start_ticker(ALICE, "AAPL"))
    await client.submit_started.wait()
    with pytest.raises(TooManyJobs):
        await svc.start_ticker(ALICE, "MSFT")
    client.submit_gate.set()
    await first
    assert client.tickers == ["AAPL"]


async def test_concurrent_polls_share_one_get_task_and_final_is_kept() -> None:
    svc, client = make_gated()
    job = await svc.start_ticker(ALICE, "AAPL")
    client.tasks["t-1"] = AgentTask("completed", "# R", None)
    polls = [asyncio.create_task(svc.get(job.id, ALICE)) for _ in range(5)]
    await client.get_started.wait()
    client.get_gate.set()
    results = await asyncio.gather(*polls)
    assert client.get_calls == 1
    assert {r.status for r in results} == {"completed"}
    client.tasks["t-1"] = AgentTask("working", None, None)
    again = await svc.get(job.id, ALICE)
    assert again.status == "completed"
    assert again.markdown == "# R"


async def test_final_state_not_overwritten_by_stale_refresh() -> None:
    svc, client = make_gated()
    job = await svc.start_ticker(ALICE, "AAPL")
    poll = asyncio.create_task(svc.get(job.id, ALICE))
    await client.get_started.wait()
    client.tasks["t-1"] = AgentTask("completed", "# R", None)
    client.get_gate.set()
    assert (await poll).status == "completed"
    client.tasks["t-1"] = AgentTask("working", None, None)
    assert (await svc.get(job.id, ALICE)).status == "completed"


async def test_old_final_jobs_are_evicted_but_unfinished_are_kept() -> None:
    now = [datetime(2026, 12, 2, 15, 0, tzinfo=UTC)]
    client = FakeClient()
    svc = JobService(client, clock=lambda: now[0], ttl=timedelta(hours=24))
    done = await svc.start_ticker(ALICE, "AAPL")
    client.tasks["t-1"] = AgentTask("completed", "# A", None)
    await svc.get(done.id, ALICE)
    open_job = await svc.start_ticker(BOB, "MSFT")
    now[0] += timedelta(hours=25)
    await svc.start_ticker(ALICE, "NVDA")  # triggers eviction
    with pytest.raises(JobNotFound):
        await svc.get(done.id, ALICE)
    assert (await svc.get(open_job.id, BOB)).status == "queued"


async def test_weekly_cache_survives_ttl_within_same_week() -> None:
    now = [datetime(2026, 11, 30, 9, 0, tzinfo=UTC)]  # Monday
    client = FakeClient()
    svc = JobService(client, clock=lambda: now[0])
    job = await svc.start_weekly(ALICE)
    client.tasks[job.task_id or ""] = AgentTask("completed", "# r", None)
    await svc.get(job.id, ALICE)
    now[0] += timedelta(hours=25)  # still the same report date
    await svc.start_ticker(BOB, "AAPL")  # any new job triggers eviction
    again = await svc.start_weekly(ALICE)
    assert len(client.weekly) == 1, "completed weekly report re-requested from agent within same week"
    assert again.id == job.id


async def test_ttl_counts_from_finish_time_not_creation() -> None:
    now = [datetime(2026, 12, 2, 15, 0, tzinfo=UTC)]
    client = FakeClient()
    svc = JobService(client, clock=lambda: now[0], ttl=timedelta(hours=24))
    job = await svc.start_ticker(ALICE, "AAPL")
    now[0] += timedelta(hours=30)  # created long ago, finishes now
    client.tasks[job.task_id or ""] = AgentTask("completed", "# A", None)
    await svc.get(job.id, ALICE)
    await svc.start_ticker(BOB, "MSFT")  # triggers eviction
    assert (await svc.get(job.id, ALICE)).status == "completed"


async def test_weekly_entry_evicted_once_week_is_over() -> None:
    now = [datetime(2026, 11, 30, 9, 0, tzinfo=UTC)]
    client = FakeClient()
    svc = JobService(client, clock=lambda: now[0])
    job = await svc.start_weekly(ALICE)
    client.tasks[job.task_id or ""] = AgentTask("completed", "# r", None)
    await svc.get(job.id, ALICE)
    now[0] += timedelta(days=8)
    await svc.start_ticker(BOB, "AAPL")
    with pytest.raises(JobNotFound):
        await svc.get(job.id, ALICE)


async def test_size_cap_evicts_oldest_final_jobs_only() -> None:
    client = FakeClient()
    moment = datetime(2026, 12, 2, 15, 0, tzinfo=UTC)
    svc = JobService(client, clock=lambda: moment, max_jobs=2)
    kept_open = await svc.start_ticker(BOB, "MSFT")
    finals = []
    for i, name in enumerate(["AAPL", "NVDA", "TSLA"]):
        job = await svc.start_ticker(ALICE, name)
        client.tasks[job.task_id or ""] = AgentTask("completed", "# x", None)
        await svc.get(job.id, ALICE)
        finals.append(job)
    await svc.start_ticker(ALICE, "AMZN")
    with pytest.raises(JobNotFound):
        await svc.get(finals[0].id, ALICE)
    assert (await svc.get(kept_open.id, BOB)).status == "queued"


async def test_failed_weekly_submit_is_not_cached_and_retried() -> None:
    svc, client = make()
    client.down = True
    failed = await svc.start_weekly(ALICE)
    assert failed.status == "failed"
    client.down = False
    retry = await svc.start_weekly(BOB)
    assert retry.id != failed.id
    assert retry.status == "queued"
    assert len(client.weekly) == 2
