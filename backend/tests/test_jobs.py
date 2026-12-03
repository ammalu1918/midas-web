import asyncio
from datetime import UTC, date, datetime

import pytest
from midas_web.a2a_client import AgentTask, AgentUnavailable
from midas_web.jobs import JobNotFound, JobService, TooManyJobs

ALICE = "alice@example.com"
BOB = "bob@example.com"


class FakeClient:
    def __init__(self) -> None:
        self.weekly: list[tuple[date, int]] = []
        self.tickers: list[str] = []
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

    async def submit_top_picks(self, as_of: date, shortlist: int) -> str:
        self.weekly.append((as_of, shortlist))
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


async def test_weekly_uses_monday_of_iso_week_and_shortlist_10() -> None:
    svc, client = make()
    job = await svc.start_weekly(ALICE)
    assert client.weekly == [(date(2026, 11, 30), 10)]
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


async def test_weekly_week_boundary() -> None:
    svc, client = make(datetime(2026, 12, 6, 23, 59, tzinfo=UTC))  # Sunday
    await svc.start_weekly(ALICE)
    assert client.weekly[0][0] == date(2026, 11, 30)
    svc2, client2 = make(datetime(2026, 12, 7, 0, 0, tzinfo=UTC))  # Monday
    await svc2.start_weekly(ALICE)
    assert client2.weekly[0][0] == date(2026, 12, 7)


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
    ["", "   ", "TOOLONGSYM", "ABCDEFGHI", "AB1", "A.", ".A", "A.B.C", "A..B", "A B", "A;B"],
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


async def test_agent_down_on_refresh_yields_failed_job() -> None:
    svc, client = make()
    job = await svc.start_ticker(ALICE, "AAPL")
    client.down = True
    got = await svc.get(job.id, ALICE)
    assert got.status == "failed"
    assert got.message == "The report could not be produced."
