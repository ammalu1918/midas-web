"""Client for the midas agent's A2A 0.3 JSON-RPC endpoint.

Hides JSON-RPC framing, the bearer header and artifact parsing. Every failure
surfaces as ``AgentUnavailable`` with a generic message (never the token, URL
or response body).
"""

import re
import time
import uuid
from dataclasses import dataclass
from datetime import date
from typing import Any
from urllib.parse import urljoin

import httpx

from midas_web.reporting.record import parse_record

STATES = frozenset(
    {"submitted", "working", "completed", "rejected", "failed", "canceled"}
)
ARTIFACTS = frozenset({"weekly-report", "ticker-report"})
ORDERS_ARTIFACT = "paper-orders"
RECORD_ARTIFACT = "report-data"
SCENARIO_ARTIFACT = "scenario"
PREDICT_ARTIFACT = "predict"
DAY_PLAN_ARTIFACT = "day-plan"
_ORDER_TICKER = re.compile(r"[A-Za-z0-9.\-]{1,12}")
TIMEOUT_SECONDS = 15.0
_GENERIC = "The report agent is unavailable."
CARD_PATH = "/.well-known/agent-card.json"
MODELS_TTL_SECONDS = 300.0
_MODEL_NAME = re.compile(r"[A-Za-z0-9._\-]{1,100}")
MAX_MODELS = 20


class AgentUnavailable(Exception):
    """The agent could not be reached or returned an unusable response."""

    def __init__(self) -> None:
        super().__init__(_GENERIC)


@dataclass(frozen=True)
class ModelInfo:
    """The models the agent lets a caller choose, and what it uses when none is named."""

    allowed: tuple[str, ...]
    default: str
    default_analyst: str = ""  # empty: no cheaper tier by default


def parse_models(card: Any) -> ModelInfo | None:
    """The agent card's model list; None when it offers no choice or sent something unusable."""
    raw = card.get("x-midas-models") if isinstance(card, dict) else None
    if not isinstance(raw, dict):
        return None
    allowed, default, analyst = raw.get("allowed"), raw.get("default"), raw.get("default_analyst", "")
    names = allowed if isinstance(allowed, list) and len(allowed) <= MAX_MODELS else None
    if names is None or not all(isinstance(n, str) and _MODEL_NAME.fullmatch(n) for n in names):
        return None
    if not (isinstance(default, str) and _MODEL_NAME.fullmatch(default)):
        return None
    if not isinstance(analyst, str) or (analyst and not _MODEL_NAME.fullmatch(analyst)):
        return None
    return ModelInfo(tuple(dict.fromkeys(names)), default, analyst)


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
        self._models: tuple[float, ModelInfo | None] | None = None

    async def aclose(self) -> None:
        """Close the HTTP client only if this instance created it."""
        if self._owns_http:
            await self._http.aclose()

    async def submit_top_picks(
        self, as_of: date, shortlist: int, team: bool = False, record_orders: bool = True,
        mode: str = "balanced", model: str = "", analyst_model: str = "",
    ) -> str:
        data: dict[str, Any] = {"as_of": as_of.isoformat(), "shortlist": shortlist, "team": team}
        if model:  # omitted otherwise: agents without the field reject it
            data["model"] = model
        if analyst_model:
            data["analyst_model"] = analyst_model
        if not record_orders:  # omitted otherwise: agents without the field reject it
            data["record_orders"] = False
        if mode != "balanced":  # omitted otherwise, for the same reason
            data["mode"] = mode
        return _task_id(await self._send(data))

    async def models(self) -> ModelInfo | None:
        """What the agent's public card says about choosing a model; None when it says nothing
        usable or cannot be reached. Remembered for a few minutes."""
        now = time.monotonic()
        if self._models is not None and now - self._models[0] < MODELS_TTL_SECONDS:
            return self._models[1]
        try:
            resp = await self._http.get(urljoin(self._url, CARD_PATH))
            info = parse_models(resp.json()) if resp.status_code == 200 else None
        except (httpx.HTTPError, ValueError):
            return None  # not remembered: the next request asks again
        self._models = (now, info)
        return info

    async def submit_ticker(self, symbol: str) -> str:
        return _task_id(await self._send({"tickers": [symbol]}))

    async def submit_day_plan(self, day: str) -> str:
        return _task_id(await self._send({"day_plan": day}))

    async def submit_predict(self) -> str:
        return _task_id(await self._send({"predict": "latest"}))

    async def get_predict(self, task_id: str) -> tuple[str, str | None, Any]:
        return await self._data_task(task_id, PREDICT_ARTIFACT)

    async def submit_scenario(self, ticker: str, inputs: dict[str, Any]) -> str:
        return _task_id(await self._send({"scenario": {"ticker": ticker, "inputs": inputs}}))

    async def get_scenario(self, task_id: str) -> tuple[str, str | None, Any]:
        return await self._data_task(task_id, SCENARIO_ARTIFACT)

    async def get_day_plan(self, task_id: str) -> tuple[str, str | None, Any]:
        return await self._data_task(task_id, DAY_PLAN_ARTIFACT)

    async def _data_task(self, task_id: str, name: str) -> tuple[str, str | None, Any]:
        """(state, the agent's note, the unchecked data) of a task that answers with data."""
        result = await self._call("tasks/get", {"id": task_id})
        _task_id(result)
        status = result.get("status")
        if not isinstance(status, dict) or status.get("state") not in STATES:
            raise AgentUnavailable
        note = status.get("message")
        message = _text_of(note.get("parts")) if isinstance(note, dict) else None
        data = None
        artifacts = result.get("artifacts")
        for artifact in artifacts if isinstance(artifacts, list) else []:
            if isinstance(artifact, dict) and artifact.get("name") == name:
                parts = artifact.get("parts")
                for part in parts if isinstance(parts, list) else []:
                    if isinstance(part, dict) and "data" in part:
                        data = part["data"]
        return str(status["state"]), message, data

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
