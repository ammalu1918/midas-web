"""Owns report jobs: A2A state mapping, the weekly cache and per-user ticker limit."""

import asyncio
import re
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import Protocol

from midas_web.a2a_client import AgentTask, AgentUnavailable

SHORTLIST = 10
MAX_TICKER_LENGTH = 8
TICKER_PATTERN = re.compile(r"^(?=.{1,8}$)[A-Za-z]+(\.[A-Za-z]+)?$", re.ASCII)
FINAL = frozenset({"completed", "rejected", "failed", "canceled"})
_STATE_MAP = {"submitted": "queued", "working": "running"}
_NOT_COVERED = "That ticker is not covered."
_FAILED = "The report could not be produced."
# Memory bound: final jobs are evicted after this TTL and beyond this many jobs.
DEFAULT_TTL = timedelta(hours=24)
DEFAULT_MAX_JOBS = 1000


class JobNotFound(Exception):
    """Unknown job, or a ticker job owned by someone else."""


class TooManyJobs(Exception):
    """The user already has an unfinished ticker job."""


class AgentClient(Protocol):
    async def submit_top_picks(self, as_of: date, shortlist: int) -> str: ...

    async def submit_ticker(self, symbol: str) -> str: ...

    async def get_task(self, task_id: str) -> AgentTask: ...


@dataclass
class Job:
    kind: str
    owner: str
    status: str = "queued"
    task_id: str | None = None
    markdown: str | None = None
    message: str | None = None
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    # When the job reached a final state; the eviction TTL counts from here.
    finished_at: datetime | None = None
    # Set once the submit call has finished (task_id attached or job failed).
    ready: asyncio.Event = field(default_factory=asyncio.Event, repr=False, compare=False)
    # The refresh round currently in flight, shared by concurrent pollers.
    inflight: "asyncio.Future[None] | None" = field(default=None, repr=False, compare=False)


def _monday(now: datetime) -> date:
    day = now.astimezone(UTC).date()
    return day - timedelta(days=day.weekday())


class JobService:
    """No lock is held across agent calls: state is reserved synchronously
    (no await between check and insert), then the agent is called."""

    def __init__(
        self,
        client: AgentClient,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        ttl: timedelta = DEFAULT_TTL,
        max_jobs: int = DEFAULT_MAX_JOBS,
    ) -> None:
        self._client = client
        self._clock = clock
        self._ttl = ttl
        self._max_jobs = max_jobs
        self._jobs: dict[str, Job] = {}
        self._weekly: dict[date, Job] = {}
        self._open_tickers: dict[str, Job] = {}

    async def start_weekly(self, user: str) -> Job:
        week = _monday(self._clock())
        while (cached := self._weekly.get(week)) is not None:
            await cached.ready.wait()
            await self._refresh(cached)
            if cached.status in ("queued", "running", "completed"):
                return cached
            if self._weekly.get(week) is cached:
                del self._weekly[week]
        job = self._new("weekly", user)
        self._weekly[week] = job
        await self._submit(job, self._client.submit_top_picks(week, SHORTLIST))
        if job.status == "failed" and self._weekly.get(week) is job:
            del self._weekly[week]
        return job

    async def start_ticker(self, user: str, ticker: str) -> Job:
        stripped = ticker.strip()
        if len(stripped) > MAX_TICKER_LENGTH or not TICKER_PATTERN.fullmatch(stripped):
            raise ValueError("invalid ticker")
        symbol = stripped.upper()
        while (existing := self._open_tickers.get(user)) is not None:
            await self._refresh(existing)
            if existing.status not in FINAL:
                raise TooManyJobs
            self._release(existing)
        job = self._new("ticker", user)
        self._open_tickers[user] = job
        await self._submit(job, self._client.submit_ticker(symbol))
        if job.status in FINAL:
            self._release(job)
        return job

    async def get(self, job_id: str, user: str) -> Job:
        job = self._jobs.get(job_id)
        if job is None or (job.kind == "ticker" and job.owner != user):
            raise JobNotFound
        await self._refresh(job)
        return job

    def _new(self, kind: str, owner: str) -> Job:
        self._evict()
        job = Job(kind=kind, owner=owner, created_at=self._clock())
        self._jobs[job.id] = job
        return job

    def _release(self, job: Job) -> None:
        if job.kind == "ticker" and self._open_tickers.get(job.owner) is job:
            del self._open_tickers[job.owner]

    def _evict(self) -> None:
        """Drop final jobs past the TTL, then the oldest final jobs beyond the cap."""
        now = self._clock()
        cutoff = now - self._ttl
        current_week = _monday(now)
        pinned = {id(j) for week, j in self._weekly.items() if week == current_week}
        finals = [j for j in self._jobs.values() if j.status in FINAL and id(j) not in pinned]

        def finished(job: Job) -> datetime:
            return job.finished_at or job.created_at

        doomed = [j for j in finals if finished(j) < cutoff]
        excess = len(self._jobs) - len(doomed) - self._max_jobs
        if excess > 0:
            rest = [j for j in finals if finished(j) >= cutoff]
            doomed += sorted(rest, key=finished)[:excess]
        for job in doomed:
            del self._jobs[job.id]
            for week, cached in list(self._weekly.items()):
                if cached is job:
                    del self._weekly[week]

    def _fail(self, job: Job) -> None:
        job.finished_at = self._clock()
        job.status = "failed"
        job.message = _FAILED

    async def _submit(self, job: Job, call: Awaitable[str]) -> None:
        try:
            job.task_id = await call
        except AgentUnavailable:
            self._fail(job)
        except BaseException:
            self._fail(job)
            raise
        finally:
            job.ready.set()

    async def _refresh(self, job: Job) -> None:
        if job.status in FINAL or job.task_id is None:
            return
        if job.inflight is None:
            job.inflight = asyncio.ensure_future(self._poll(job))
        await asyncio.shield(job.inflight)

    async def _poll(self, job: Job) -> None:
        try:
            await self._apply_task(job)
        finally:
            job.inflight = None
            if job.status in FINAL:
                self._release(job)

    async def _apply_task(self, job: Job) -> None:
        assert job.task_id is not None
        try:
            task = await self._client.get_task(job.task_id)
        except AgentUnavailable:
            if job.status not in FINAL:
                self._fail(job)
            return
        if job.status in FINAL:
            return
        job.status = _STATE_MAP.get(task.state, task.state)
        if job.status in FINAL:
            job.finished_at = self._clock()
        if job.status == "completed":
            job.markdown = task.markdown
        elif job.status == "rejected":
            job.message = _NOT_COVERED
        elif job.status == "failed":
            job.message = _FAILED
