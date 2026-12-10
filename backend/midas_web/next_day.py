"""The agent's next-day list: names matching a rule that failed its test, with their record.

Nothing is saved here: the agent works the list out from its own stored data each time.
"""

import asyncio
import time
from collections.abc import Awaitable, Callable
from datetime import date
from typing import Any

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ValidationError

from midas_web.a2a_client import A2AClient, AgentUnavailable
from midas_web.api import api_error, require_user, require_user_csrf

WAIT_SECONDS = 90.0
POLL_SECONDS = 1.0
KEEP_SECONDS = 600.0
_BUSY = "The agent is busy, probably with a report. Try again in a few minutes."


class Pick(BaseModel):
    ticker: str
    close: float
    volume_multiple: float


class Row(BaseModel):
    day: date
    tickers: list[str]
    return_: float
    market: float


class Record(BaseModel):
    from_: date
    days: int
    trades: int
    mean: float
    market: float
    hit: float
    rows: list[Row]


class NextDay(BaseModel):
    as_of: date | None
    picks: list[Pick]
    record: Record
    problems: list[str]


def _parse(data: Any) -> dict[str, Any]:
    """The agent's answer, checked; the keys that are Python words are renamed for the check."""
    try:
        record = data["record"]
        checked = NextDay.model_validate({**data, "record": {
            **record, "from_": record["from"],
            "rows": [{**row, "return_": row["return"]} for row in record["rows"]],
        }})
    except (KeyError, TypeError, ValidationError):
        raise AgentUnavailable from None
    body = checked.model_dump(mode="json")
    body["record"]["from"] = body["record"].pop("from_")
    for row in body["record"]["rows"]:
        row["return"] = row.pop("return_")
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


async def _ask(agent: A2AClient, update: bool) -> dict[str, Any]:
    task_id = await agent.submit_next_day(update)
    return _parse(await answered(agent.get_next_day, task_id))


def build_router() -> APIRouter:
    router = APIRouter(prefix="/api")
    lock = asyncio.Lock()
    kept: list[tuple[float, dict[str, Any]]] = []

    async def answer(request: Request, update: bool) -> dict[str, Any]:
        agent: A2AClient | None = request.app.state.agent
        async with lock:
            if not update and kept and time.monotonic() - kept[0][0] < KEEP_SECONDS:
                return kept[0][1]
            try:
                if agent is None:
                    raise AgentUnavailable
                body = await _ask(agent, update)
            except AgentUnavailable as e:
                raise api_error(503, "AGENT_UNAVAILABLE", str(e)) from None
            kept[:] = [(time.monotonic(), body)]
            return body

    @router.get("/next-day")
    async def view(request: Request, user: str = Depends(require_user)) -> dict[str, Any]:
        return await answer(request, False)

    @router.post("/next-day/update")
    async def update(request: Request, user: str = Depends(require_user_csrf)) -> dict[str, Any]:
        return await answer(request, True)

    return router
