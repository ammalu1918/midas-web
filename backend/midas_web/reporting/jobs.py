"""Owns report jobs: A2A state mapping, the weekly cache, per-user limits and saving."""

import asyncio
import logging
import re
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import Any, Protocol

from midas_web.core.store import ReportStore, SavedReport, StoreUnavailable
from midas_web.reporting.a2a_client import AgentTask, AgentUnavailable, ModelInfo

log = logging.getLogger(__name__)

DEFAULT_SHORTLIST = 10
MAX_SHORTLIST = 20
BALANCED = "balanced"
# (week, shortlist, team, mode, model, analyst model); empty models mean the agent's own.
WeeklyKey = tuple[date, int, bool, str, str, str]
RULE_MODES = ("momentum", "long_term_value")  # ranked and called by fixed rules, with no team
MAX_TICKER_LENGTH = 8
TICKER_PATTERN = re.compile(r"^(?=.{1,8}$)[A-Za-z]+(\.[A-Za-z]+)?$", re.ASCII)
FINAL = frozenset({"completed", "rejected", "failed", "canceled"})
_STATE_MAP = {"submitted": "queued", "working": "running"}
_NOT_COVERED = "That ticker is not covered."
# The agent's reason codes in our own words: its text is never shown.
_REFUSALS = {
    "unknown_ticker": "That ticker was not found. Check the symbol.",
    "not_traded": "No recent price was found for that ticker.",
    "other_share_class": "That company is covered under another of its share classes.",
    "fetch_failed": "The company's data could not be fetched. Try again shortly.",
    "stale_data": "The stored data is not current enough. Refresh the data and try again.",
    "busy": "The data is being updated. Try again when that finishes.",
}
_FAILED = "The report could not be produced."
# Memory bound: final jobs are evicted after this TTL and beyond this many jobs.
DEFAULT_TTL = timedelta(hours=24)
DEFAULT_MAX_JOBS = 1000
POLL_SECONDS = 15.0
# A job fails only when status checks keep failing this long: the agent is probably still working,
# and giving up early would lose the report and free the user's limit.
OUTAGE_LIMIT = timedelta(minutes=5)


class JobNotFound(Exception):
    """Unknown job, or a ticker job owned by someone else."""


class UnknownModel(ValueError):
    """A model the agent does not offer, or the agent offers no choice."""


class TooManyJobs(Exception):
    """The user already has an unfinished job of this kind."""


class AgentClient(Protocol):
    async def submit_top_picks(
        self, as_of: date, shortlist: int, team: bool = False, record_orders: bool = True,
        mode: str = BALANCED, model: str = "", analyst_model: str = "",
    ) -> str: ...

    async def models(self) -> ModelInfo | None: ...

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
    symbol: str | None = None
    as_of: date | None = None
    # Weekly settings; None for ticker jobs.
    shortlist: int | None = None
    team: bool | None = None
    mode: str = BALANCED
    model: str = ""  # empty: the agent's own
    analyst_model: str = ""
    orders: list[dict[str, Any]] | None = None
    record: dict[str, Any] | None = None
    saved: bool = False
    saving: bool = False  # a save is under way
    # When status checks started failing; cleared by the next one that works.
    failing_since: datetime | None = None
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    # When the job reached a final state; the eviction TTL counts from here.
    finished_at: datetime | None = None
    # Set once the submit call has finished (task_id attached or job failed).
    ready: asyncio.Event = field(default_factory=asyncio.Event, repr=False, compare=False)
    # The refresh round currently in flight, shared by concurrent pollers.
    inflight: "asyncio.Future[None] | None" = field(default=None, repr=False, compare=False)


def normalise_symbol(raw: str) -> str:
    """The upper-case ticker symbol, or ValueError."""
    stripped = raw.strip()
    if len(stripped) > MAX_TICKER_LENGTH or not TICKER_PATTERN.fullmatch(stripped):
        raise ValueError("invalid ticker")
    return stripped.upper()


def _matching(job: Job, record: dict[str, Any] | None) -> dict[str, Any] | None:
    """A weekly record must describe the run that was asked for, or it would mislead."""
    if record is None or job.kind != "weekly" or job.as_of is None:
        return record
    asked = (job.as_of.isoformat(), job.shortlist, job.team, job.mode)
    got = (record["as_of"], record["shortlist"], record["team"], record.get("mode", BALANCED))
    if got != asked:
        log.warning("Report-data record is for %s, not %s: not kept", got, asked)
        return None
    return record


def _report_date(now: datetime) -> date:
    """The last Friday before today (UTC): a weekly report covers a completed trading week."""
    day = now.astimezone(UTC).date()
    return day - timedelta(days=(day.weekday() - 4) % 7 or 7)


class JobService:
    """No lock is held across agent calls: state is reserved synchronously
    (no await between check and insert), then the agent is called."""

    def __init__(
        self,
        client: AgentClient,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        ttl: timedelta = DEFAULT_TTL,
        max_jobs: int = DEFAULT_MAX_JOBS,
        store: ReportStore | None = None,
    ) -> None:
        self.store = store
        self._client = client
        self._clock = clock
        self._ttl = ttl
        self._max_jobs = max_jobs
        self._jobs: dict[str, Job] = {}
        # Keyed by (week, shortlist, team, mode, model, analyst model).
        self._weekly: dict[WeeklyKey, Job] = {}
        # The unfinished job each user started, per (kind, user).
        self._open: dict[tuple[str, str], Job] = {}

    async def start_weekly(
        self, user: str, shortlist: int = DEFAULT_SHORTLIST, team: bool = False,
        mode: str = BALANCED, model: str = "", analyst_model: str = "",
    ) -> Job:
        if not 1 <= shortlist <= MAX_SHORTLIST:
            raise ValueError("invalid shortlist")
        if mode not in (BALANCED, *RULE_MODES) or (mode in RULE_MODES and team):
            raise ValueError("invalid mode")
        if model or analyst_model:
            if mode != BALANCED:
                raise ValueError("invalid mode")
            model, analyst_model = await self._choose(model, analyst_model, team)
        week = _report_date(self._clock())
        key: WeeklyKey = (week, shortlist, team, mode, model, analyst_model)
        while True:
            if (cached := self._weekly.get(key)) is not None:
                await cached.ready.wait()
                await self._refresh(cached)
                if cached.status in ("queued", "running", "completed"):
                    return cached
                if self._weekly.get(key) is cached:
                    del self._weekly[key]
            else:
                report = await self._look_up_weekly(key)
                if key in self._weekly:  # another request got there while we looked
                    continue
                if report is not None:
                    return self._restore_weekly(key, report)
                if ("weekly", user) not in self._open:
                    break
                await self._check_free("weekly", user)
        job = self._new("weekly", user)
        job.as_of, job.shortlist, job.team, job.mode = week, shortlist, team, mode
        job.model, job.analyst_model = model, analyst_model
        self._weekly[key] = job
        self._open[("weekly", user)] = job
        # Only a default run may record the week's paper orders; others are what-ifs.
        default = (shortlist == DEFAULT_SHORTLIST and not team and mode == BALANCED
                   and not model and not analyst_model)
        named = {"model": model, "analyst_model": analyst_model} if model or analyst_model else {}
        await self._submit(
            job, self._client.submit_top_picks(week, shortlist, team, default, mode, **named)
        )
        if job.status == "failed" and self._weekly.get(key) is job:
            del self._weekly[key]
        return job

    async def models(self) -> ModelInfo | None:
        return await self._client.models()

    async def _choose(self, model: str, analyst: str, team: bool) -> tuple[str, str]:
        """The models to key and send: each must be one the agent offers. A choice that equals
        what the agent would use anyway is left empty, so it shares a report with no choice."""
        info = await self._client.models()
        if info is None:
            raise UnknownModel("the agent offers no choice of model")
        if any(m and m not in info.allowed for m in (model, analyst)):
            raise UnknownModel("not a model the agent offers")
        model = "" if model == info.default else model
        effective = model or info.default
        if not team or analyst == info.default_analyst:
            return model, ""
        if analyst == effective and not info.default_analyst:
            analyst = ""  # no cheaper tier either way
        return model, analyst

    async def _look_up_weekly(self, key: WeeklyKey) -> SavedReport | None:
        """The report saved for this week and these settings, if any.

        An unavailable database stops the request: starting a run then could pay a second time
        for a report that is saved."""
        if self.store is None:
            return None
        try:
            return await asyncio.to_thread(self.store.find_weekly, *key)
        except StoreUnavailable:
            raise
        except Exception:  # a report that cannot be read must not stop new ones
            log.exception("Could not look for a saved weekly report")
            return None

    def _restore_weekly(self, key: WeeklyKey, report: SavedReport) -> Job:
        """A report saved before a restart or eviction, so it is not paid for twice."""
        self._evict()
        job = Job(
            kind="weekly",
            owner=report.owner,
            status="completed",
            markdown=report.markdown,
            orders=report.orders,
            record=report.record,
            as_of=report.as_of,
            shortlist=report.shortlist,
            team=report.team,
            mode=report.mode,
            model=report.model,
            analyst_model=report.analyst_model,
            saved=True,
            id=report.id,
            created_at=report.created_at,
            finished_at=self._clock(),
        )
        job.ready.set()
        self._jobs[job.id] = job
        self._weekly[key] = job
        return job

    async def start_ticker(self, user: str, ticker: str) -> Job:
        symbol = normalise_symbol(ticker)
        while ("ticker", user) in self._open:
            await self._check_free("ticker", user)
        job = self._new("ticker", user)
        job.symbol = symbol
        self._open[("ticker", user)] = job
        await self._submit(job, self._client.submit_ticker(symbol))
        return job

    async def _check_free(self, kind: str, user: str) -> None:
        """Release the user's open job if it has finished, else raise TooManyJobs."""
        existing = self._open[(kind, user)]
        await self._refresh(existing)
        if existing.status not in FINAL:
            raise TooManyJobs
        self._release(existing)

    async def get(self, job_id: str, user: str) -> Job:
        job = self._jobs.get(job_id)
        if job is None or (job.kind == "ticker" and job.owner != user):
            raise JobNotFound
        await self._refresh(job)
        return job

    async def poll_unfinished(self) -> None:
        """Advance every open job and retry failed saves, so no browser has to be polling."""
        open_jobs = [j for j in self._jobs.values() if j.status not in FINAL]
        results = await asyncio.gather(
            *(self._refresh(j) for j in open_jobs), return_exceptions=True
        )
        for result in results:
            if isinstance(result, BaseException):
                log.error("Background poll failed", exc_info=result)
        for job in list(self._jobs.values()):
            if not await self._save(job):
                break  # the database is away: try them all again next round

    async def run_poller(self, interval: float = POLL_SECONDS) -> None:
        while True:
            await asyncio.sleep(interval)
            try:
                await self.poll_unfinished()
            except Exception:  # the loop must outlive any one bad round
                log.exception("Background poll round failed")

    def _unsaved(self, job: Job) -> bool:
        return self.store is not None and job.status == "completed" and not job.saved

    async def _save(self, job: Job) -> bool:
        """Save the job if it needs it, off the event loop. False if the database is unavailable."""
        if not self._unsaved(job) or job.markdown is None or job.saving:
            return True
        assert self.store is not None
        report = SavedReport(
            id=job.id,
            kind=job.kind,
            owner=job.owner,
            symbol=job.symbol,
            as_of=job.as_of,
            created_at=job.created_at,
            completed_at=job.finished_at or self._clock(),
            markdown=job.markdown,
            orders=job.orders,
            shortlist=job.shortlist,
            team=job.team,
            record=job.record,
            mode=job.mode,
            model=job.model,
            analyst_model=job.analyst_model,
        )
        job.saving = True
        try:
            await asyncio.to_thread(self.store.save, report)
        except StoreUnavailable:
            log.error("Database unavailable: report %s is not saved yet", job.id)
            return False
        except Exception:  # one unsaveable report must not hold up the others
            # The report is still served from memory; the poller tries again.
            log.exception("Could not save report %s", job.id)
        else:
            job.saved = True
        finally:
            job.saving = False
        return True

    def _new(self, kind: str, owner: str) -> Job:
        self._evict()
        job = Job(kind=kind, owner=owner, created_at=self._clock())
        self._jobs[job.id] = job
        return job

    def _release(self, job: Job) -> None:
        if self._open.get((job.kind, job.owner)) is job:
            del self._open[(job.kind, job.owner)]

    def _evict(self) -> None:
        """Drop final jobs past the TTL, then the oldest final jobs beyond the cap."""
        now = self._clock()
        cutoff = now - self._ttl
        current_week = _report_date(now)
        pinned = {id(j) for key, j in self._weekly.items() if key[0] == current_week}
        finals = [
            j
            for j in self._jobs.values()
            if j.status in FINAL and id(j) not in pinned and not self._unsaved(j)
        ]

        def finished(job: Job) -> datetime:
            return job.finished_at or job.created_at

        doomed = [j for j in finals if finished(j) < cutoff]
        excess = len(self._jobs) - len(doomed) - self._max_jobs
        if excess > 0:
            rest = [j for j in finals if finished(j) >= cutoff]
            doomed += sorted(rest, key=finished)[:excess]
        for job in doomed:
            del self._jobs[job.id]
            for key, cached in list(self._weekly.items()):
                if cached is job:
                    del self._weekly[key]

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
            if job.status in FINAL:
                self._release(job)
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
            now = self._clock()
            job.failing_since = job.failing_since or now
            if job.status not in FINAL and now - job.failing_since >= OUTAGE_LIMIT:
                self._fail(job)
            return
        job.failing_since = None
        if job.status in FINAL:
            return
        job.status = _STATE_MAP.get(task.state, task.state)
        if job.status in FINAL:
            job.finished_at = self._clock()
        if job.status == "completed":
            job.markdown = task.markdown
            job.orders = task.orders
            job.record = _matching(job, task.record)
            await self._save(job)
        elif job.status == "rejected":
            job.message = _REFUSALS.get(task.reason or "", _NOT_COVERED)
        elif job.status == "failed":
            job.message = _FAILED
