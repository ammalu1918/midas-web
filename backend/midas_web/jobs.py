"""Owns report jobs: A2A state mapping, the weekly cache and per-user ticker limit."""

import asyncio
import re
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import Protocol

from midas_web.a2a_client import AgentTask, AgentUnavailable

SHORTLIST = 10
MAX_TICKER_LENGTH = 8
TICKER_PATTERN = re.compile(r"^(?=.{1,8}$)[A-Za-z]+(\.[A-Za-z]+)?$")
FINAL = frozenset({"completed", "rejected", "failed", "canceled"})
_STATE_MAP = {"submitted": "queued", "working": "running"}
_NOT_COVERED = "That ticker is not covered."
_FAILED = "The report could not be produced."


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


def _monday(now: datetime) -> date:
    day = now.astimezone(UTC).date()
    return day - timedelta(days=day.weekday())


class JobService:
    def __init__(
        self,
        client: AgentClient,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._client = client
        self._clock = clock
        self._jobs: dict[str, Job] = {}
        self._weekly: dict[date, Job] = {}
        self._lock = asyncio.Lock()

    async def start_weekly(self, user: str) -> Job:
        async with self._lock:
            week = _monday(self._clock())
            cached = self._weekly.get(week)
            if cached is not None:
                await self._refresh(cached)
                if cached.status in ("queued", "running", "completed"):
                    return cached
            job = self._new("weekly", user)
            try:
                job.task_id = await self._client.submit_top_picks(week, SHORTLIST)
            except AgentUnavailable:
                self._fail(job)
            self._weekly[week] = job
            return job

    async def start_ticker(self, user: str, ticker: str) -> Job:
        symbol = ticker.strip().upper()
        if len(symbol) > MAX_TICKER_LENGTH or not TICKER_PATTERN.fullmatch(symbol):
            raise ValueError("invalid ticker")
        async with self._lock:
            for existing in list(self._jobs.values()):
                if existing.kind == "ticker" and existing.owner == user:
                    await self._refresh(existing)
                    if existing.status not in FINAL:
                        raise TooManyJobs
            job = self._new("ticker", user)
            try:
                job.task_id = await self._client.submit_ticker(symbol)
            except AgentUnavailable:
                self._fail(job)
            return job

    async def get(self, job_id: str, user: str) -> Job:
        job = self._jobs.get(job_id)
        if job is None or (job.kind == "ticker" and job.owner != user):
            raise JobNotFound
        await self._refresh(job)
        return job

    def _new(self, kind: str, owner: str) -> Job:
        job = Job(kind=kind, owner=owner, created_at=self._clock())
        self._jobs[job.id] = job
        return job

    @staticmethod
    def _fail(job: Job) -> None:
        job.status = "failed"
        job.message = _FAILED

    async def _refresh(self, job: Job) -> None:
        if job.status in FINAL or job.task_id is None:
            return
        try:
            task = await self._client.get_task(job.task_id)
        except AgentUnavailable:
            self._fail(job)
            return
        job.status = _STATE_MAP.get(task.state, task.state)
        if job.status == "completed":
            job.markdown = task.markdown
        elif job.status == "rejected":
            job.message = _NOT_COVERED
        elif job.status == "failed":
            job.message = _FAILED
