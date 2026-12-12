"""The agent's day-trade plans, from rules that failed their test. Nothing is saved here."""

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable
from datetime import UTC, date, datetime, timedelta
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, ValidationError

from midas_web.core.api import api_error, require_user
from midas_web.core.store import ReportStore
from midas_web.reporting.a2a_client import A2AClient, AgentUnavailable
from midas_web.reporting.reports import report_store

log = logging.getLogger(__name__)

# The latest day is asked for at two minutes past each half hour, so that the first plans, of
# 9:45, are in at 10:02 Eastern while they can still be switched to auto trade.
PAST = timedelta(minutes=2)
RETRY_SECONDS = 300.0
LOOK_SECONDS = 20.0
KEEP_SECONDS = 1800.0  # a day asked for by date
WAIT_SECONDS = 90.0
POLL_SECONDS = 1.0
_BUSY = "The agent is busy, probably with a report. Try again in a few minutes."


class Limits(BaseModel):
    account: float
    risk_per_trade: float
    daily_loss_limit: float


class Gap(BaseModel):
    ticker: str
    price: float
    gap: float


class Plan(BaseModel):
    rule: str
    ticker: str
    valid_from: datetime
    valid_until: datetime
    entry_low: float
    entry_high: float
    stop: float
    target: float
    time_exit: datetime
    shares: int
    blocked: str | None
    status: Literal["waiting", "not filled", "open", "stop", "target", "time"]
    return_: float | None
    last: float


class DayPlan(BaseModel):
    day: date
    as_of: datetime | None
    names: int
    missing: int
    limits: Limits
    watchlist: list[Gap]
    plans: list[Plan]


def _parse(data: Any) -> dict[str, Any]:
    try:
        checked = DayPlan.model_validate(
            {**data, "plans": [{**p, "return_": p["return"]} for p in data["plans"]]})
    except (KeyError, TypeError, ValidationError):
        raise AgentUnavailable from None
    body = checked.model_dump(mode="json")
    for plan in body["plans"]:
        plan["return"] = plan.pop("return_")
    return body


async def answered(
    get: Callable[[str], Awaitable[tuple[str, str | None, Any]]], task_id: str,
    wait: float = WAIT_SECONDS,
) -> Any:
    """The data of an agent task, once it has finished."""
    deadline = time.monotonic() + wait
    while True:
        state, message, data = await get(task_id)
        if state == "completed":
            return data
        if state in ("rejected", "failed", "canceled"):
            raise api_error(409, "REFUSED", message or "The agent could not do it.")
        if time.monotonic() >= deadline:
            raise api_error(503, "BUSY", _BUSY)
        await asyncio.sleep(POLL_SECONDS)


def slot(moment: datetime) -> datetime:
    """The half hour whose refresh is the latest one due."""
    due = moment - PAST
    return due.replace(minute=due.minute // 30 * 30, second=0, microsecond=0)


async def _ask(agent: A2AClient, day: str) -> dict[str, Any]:
    task_id = await agent.submit_day_plan(day)
    return _parse(await answered(agent.get_day_plan, task_id))


class DayPlans:
    """The latest day's plans, kept in memory and refreshed behind the page."""

    def __init__(self) -> None:
        self._latest: dict[str, Any] | None = None
        self._dated: dict[str, tuple[float, dict[str, Any]]] = {}
        self._lock = asyncio.Lock()  # one question to the agent at a time

    async def refresh(self, agent: A2AClient, store: ReportStore | None = None) -> None:
        async with self._lock:
            self._latest = await _ask(agent, "latest")
            if store is not None:
                body = self._latest
                as_of = datetime.fromisoformat(body["as_of"]) if body.get("as_of") else None
                await asyncio.to_thread(
                    store.log_day_plans, date.fromisoformat(body["day"]), as_of, body["plans"])

    async def get(self, agent: A2AClient | None, day: str) -> dict[str, Any]:
        """What is kept, at once; the agent is only asked when there is nothing for the day."""
        if self._latest and day in ("latest", self._latest["day"]):
            return self._latest
        async with self._lock:
            if self._latest and day == "latest":
                return self._latest
            found = self._dated.get(day)
            if found and time.monotonic() - found[0] < KEEP_SECONDS:
                return found[1]
            if agent is None:
                raise AgentUnavailable
            body = await _ask(agent, day)
            if day == "latest":
                self._latest = body
            else:
                if len(self._dated) >= 20:
                    self._dated.clear()
                self._dated[day] = (time.monotonic(), body)
            return body

    async def run(self, agent: A2AClient, store: ReportStore | None = None) -> None:
        """At start, then each half hour. A failure keeps what there was and tries again."""
        done = None
        while True:
            due = slot(datetime.now(UTC))
            if due != done:
                try:
                    await self.refresh(agent, store)
                    done = due
                except Exception as exc:  # noqa: BLE001 - tried again shortly
                    log.warning("The day plan could not be refreshed: %s", type(exc).__name__)
                    await asyncio.sleep(RETRY_SECONDS)
            await asyncio.sleep(LOOK_SECONDS)


def build_router() -> APIRouter:
    router = APIRouter(prefix="/api")

    @router.get("/day-plan")
    async def day_plan(
        request: Request,
        day: str = Query("latest", pattern=r"^(latest|\d{4}-\d{2}-\d{2})$"),
        user: str = Depends(require_user),
    ) -> dict[str, Any]:
        plans: DayPlans = request.app.state.day_plans
        try:
            return await plans.get(request.app.state.agent, day)
        except AgentUnavailable as e:
            raise api_error(503, "AGENT_UNAVAILABLE", str(e)) from None

    @router.get("/day-plan/log")
    async def day_plan_log(
        request: Request,
        day: str = Query(pattern=r"^\d{4}-\d{2}-\d{2}$"),
        user: str = Depends(require_user),
    ) -> dict[str, Any]:
        """Every plan the app saw that day, and each change of its outcome, oldest first."""
        store = report_store(request)
        return {"day": day, "entries": await asyncio.to_thread(store.day_plan_log,
                                                              date.fromisoformat(day))}

    return router
