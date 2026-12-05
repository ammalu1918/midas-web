"""Client for the midas agent's A2A 0.3 JSON-RPC endpoint.

Hides JSON-RPC framing, the bearer header and artifact parsing. Every failure
surfaces as ``AgentUnavailable`` with a generic message (never the token, URL
or response body).
"""

import re
import uuid
from dataclasses import dataclass
from datetime import date
from typing import Any

import httpx

from midas_web.record import parse_record

STATES = frozenset(
    {"submitted", "working", "completed", "rejected", "failed", "canceled"}
)
ARTIFACTS = frozenset({"weekly-report", "ticker-report"})
ORDERS_ARTIFACT = "paper-orders"
RECORD_ARTIFACT = "report-data"
_ORDER_TICKER = re.compile(r"[A-Za-z0-9.\-]{1,12}")
TIMEOUT_SECONDS = 15.0
_GENERIC = "The report agent is unavailable."


class AgentUnavailable(Exception):
    """The agent could not be reached or returned an unusable response."""

    def __init__(self) -> None:
        super().__init__(_GENERIC)


@dataclass(frozen=True)
class AgentTask:
    state: str
    markdown: str | None
    message: str | None
    # Simulated orders of a completed run; None when absent or unusable.
    orders: list[dict[str, Any]] | None = None
    # Every name the run considered, as data; None when absent or unusable.
    record: dict[str, Any] | None = None
    # Why a task was refused, as the agent's code; None when it gave none.
    reason: str | None = None


def _reason_of(parts: Any) -> str | None:
    for part in parts if isinstance(parts, list) else []:
        data = part.get("data") if isinstance(part, dict) else None
        if isinstance(data, dict) and isinstance(data.get("reason"), str):
            return str(data["reason"])
    return None


def _text_of(parts: Any) -> str | None:
    if not isinstance(parts, list):
        return None
    for part in parts:
        if (
            isinstance(part, dict)
            and part.get("kind", "text") == "text"
            and isinstance(part.get("text"), str)
        ):
            # A lone surrogate is valid in JSON but cannot be stored or sent on.
            return str(part["text"]).encode("utf-8", "replace").decode("utf-8")
    return None


class A2AClient:
    def __init__(
        self,
        base_url: str,
        token: str | None,
        http: httpx.AsyncClient | None = None,
    ) -> None:
        self._url = base_url
        self._token = token
        self._owns_http = http is None
        self._http = http or httpx.AsyncClient(timeout=TIMEOUT_SECONDS)

    async def aclose(self) -> None:
        """Close the HTTP client only if this instance created it."""
        if self._owns_http:
            await self._http.aclose()

    async def submit_top_picks(
        self, as_of: date, shortlist: int, team: bool = False, record_orders: bool = True,
        mode: str = "balanced",
    ) -> str:
        data: dict[str, Any] = {"as_of": as_of.isoformat(), "shortlist": shortlist, "team": team}
        if not record_orders:  # omitted otherwise: agents without the field reject it
            data["record_orders"] = False
        if mode != "balanced":  # omitted otherwise, for the same reason
            data["mode"] = mode
        return _task_id(await self._send(data))

    async def submit_ticker(self, symbol: str) -> str:
        return _task_id(await self._send({"tickers": [symbol]}))

    async def get_task(self, task_id: str) -> AgentTask:
        result = await self._call("tasks/get", {"id": task_id})
        _task_id(result)
        status = result.get("status")
        if not isinstance(status, dict) or status.get("state") not in STATES:
            raise AgentUnavailable
        state = str(status["state"])
        message = None
        reason = None
        status_message = status.get("message")
        if isinstance(status_message, dict):
            message = _text_of(status_message.get("parts"))
            reason = _reason_of(status_message.get("parts"))
        markdown = None
        orders = None
        record = None
        if state == "completed":
            markdown = _markdown(result.get("artifacts"))
            if markdown is None:
                raise AgentUnavailable
            orders = _orders(result.get("artifacts"))
            record = _record(result.get("artifacts"))
        return AgentTask(state, markdown, message, orders, record, reason)

    async def _send(self, data: dict[str, Any]) -> dict[str, Any]:
        message = {
            "kind": "message",
            "role": "user",
            "messageId": str(uuid.uuid4()),
            "parts": [{"kind": "data", "data": data}],
        }
        return await self._call("message/send", {"message": message})

    async def _call(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        headers = {"Authorization": f"Bearer {self._token}"} if self._token else {}
        body = {
            "jsonrpc": "2.0",
            "id": str(uuid.uuid4()),
            "method": method,
            "params": params,
        }
        try:
            resp = await self._http.post(self._url, json=body, headers=headers)
            if resp.status_code != 200:
                raise AgentUnavailable
            payload = resp.json()
        except (httpx.HTTPError, ValueError):
            raise AgentUnavailable from None
        if not isinstance(payload, dict) or "error" in payload:
            raise AgentUnavailable
        result = payload.get("result")
        if not isinstance(result, dict):
            raise AgentUnavailable
        return result


def _task_id(result: dict[str, Any]) -> str:
    task_id = result.get("id")
    if not isinstance(task_id, str) or not task_id:
        raise AgentUnavailable
    return task_id


def _markdown(artifacts: Any) -> str | None:
    if not isinstance(artifacts, list):
        return None
    for artifact in artifacts:
        if isinstance(artifact, dict) and artifact.get("name") in ARTIFACTS:
            return _text_of(artifact.get("parts"))
    return None


def _orders(artifacts: Any) -> list[dict[str, Any]] | None:
    """The orders artifact, or None if any of it is malformed: a partial list would mislead."""
    for artifact in artifacts:
        if not isinstance(artifact, dict) or artifact.get("name") != ORDERS_ARTIFACT:
            continue
        parts = artifact.get("parts")
        for part in parts if isinstance(parts, list) else []:
            data = part.get("data") if isinstance(part, dict) else None
            orders = data.get("orders") if isinstance(data, dict) else None
            if isinstance(orders, list) and all(_is_order(o) for o in orders):
                return orders
        return None
    return None


def _record(artifacts: Any) -> dict[str, Any] | None:
    for artifact in artifacts:
        if isinstance(artifact, dict) and artifact.get("name") == RECORD_ARTIFACT:
            parts = artifact.get("parts")
            for part in parts if isinstance(parts, list) else []:
                if isinstance(part, dict) and "data" in part:
                    return parse_record(part["data"])
            return None
    return None


def _is_order(order: Any) -> bool:
    if not isinstance(order, dict) or order.get("side") not in ("buy", "sell"):
        return False
    ticker = order.get("ticker")
    if not isinstance(ticker, str) or not _ORDER_TICKER.fullmatch(ticker):
        return False
    return "weight" not in order or is_weight(order["weight"])


def is_weight(value: Any) -> bool:
    """A portfolio weight: a number from 0 to 1. NaN and huge integers fail the comparison."""
    return not isinstance(value, bool) and isinstance(value, int | float) and 0 <= value <= 1
