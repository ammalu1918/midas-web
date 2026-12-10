"""The agent's day-trade plans, from rules that failed their test. Nothing is saved here."""

import asyncio
import time
from collections.abc import Awaitable, Callable
from datetime import date, datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, ValidationError

from midas_web.a2a_client import A2AClient, AgentUnavailable
from midas_web.api import api_error, require_user

KEEP_SECONDS = 60.0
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
) -> Any:
    """The data of an agent task, once it has finished."""
    deadline = time.monotonic() + WAIT_SECONDS
    while True:
        state, message, data = await get(task_id)
        if state == "completed":
            return data
        if state in ("rejected", "failed", "canceled"):
            raise api_error(409, "REFUSED", message or "The agent could not do it.")
        if time.monotonic() >= deadline:
            raise api_error(503, "BUSY", _BUSY)
        await asyncio.sleep(POLL_SECONDS)


def build_router() -> APIRouter:
    router = APIRouter(prefix="/api")
    lock = asyncio.Lock()
    kept: dict[str, tuple[float, dict[str, Any]]] = {}

    @router.get("/day-plan")
    async def day_plan(
        request: Request,
        day: str = Query("latest", pattern=r"^(latest|\d{4}-\d{2}-\d{2})$"),
        user: str = Depends(require_user),
    ) -> dict[str, Any]:
        agent: A2AClient | None = request.app.state.agent
        async with lock:
            found = kept.get(day)
            if found and time.monotonic() - found[0] < KEEP_SECONDS:
                return found[1]
            try:
                if agent is None:
                    raise AgentUnavailable
                task_id = await agent.submit_day_plan(day)
                body = _parse(await answered(agent.get_day_plan, task_id))
            except AgentUnavailable as e:
                raise api_error(503, "AGENT_UNAVAILABLE", str(e)) from None
            if len(kept) >= 20:
                kept.clear()
            kept[day] = (time.monotonic(), body)
            return body

    return router
