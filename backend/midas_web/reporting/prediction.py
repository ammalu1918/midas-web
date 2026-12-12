"""The next-month prediction list, from the agent's weekend job. Not validated: it failed its test.

The list is a statistical model's top 10 with timing rules for when to buy and sell. The page says
plainly that the study did not pass; there is no probability figure and no price target. The agent
serves the saved list, so asking costs nothing. It is kept in memory for a few minutes.
"""

import time
from typing import Any

from fastapi import APIRouter, Depends, Request

from midas_web.core.api import api_error, require_user
from midas_web.reporting.a2a_client import A2AClient, AgentUnavailable
from midas_web.trading.day_plan import answered
from midas_web.trading.paper import _price

KEEP_SECONDS = 300.0
LABEL = "Not validated: this model failed its test. Research only, not a forecast."


def shaped(data: Any) -> dict[str, Any] | None:
    """The agent's list, checked, with the not-validated label always present."""
    if not isinstance(data, dict) or not isinstance(data.get("picks"), list):
        return None
    picks: list[dict[str, Any]] = []
    for p in data["picks"]:
        if not (isinstance(p, dict) and isinstance(p.get("ticker"), str)
                and isinstance(p.get("stop_pct"), int | float)):
            return None
        picks.append({"rank": int(p.get("rank", len(picks) + 1)), "ticker": p["ticker"].upper(),
                      "score": float(p.get("score", 0.0)), "stop_pct": float(p["stop_pct"])})
    rules = data.get("rules") if isinstance(data.get("rules"), dict) else {}
    study = data.get("study") if isinstance(data.get("study"), dict) else {}
    return {"as_of": str(data.get("as_of", "")), "made": str(data.get("made", "")),
            "validated": False, "label": LABEL, "picks": picks, "rules": rules, "study": study}


def build_router() -> APIRouter:
    router = APIRouter(prefix="/api")
    kept: list[tuple[float, dict[str, Any]]] = []

    @router.get("/prediction")
    async def prediction(request: Request, _: str = Depends(require_user)) -> dict[str, Any]:
        agent: A2AClient | None = request.app.state.agent
        if agent is None:
            raise api_error(503, "AGENT_UNAVAILABLE", "The agent is not set up.")
        if not kept or time.monotonic() >= kept[0][0]:
            try:
                data = await answered(agent.get_predict, await agent.submit_predict())
            except AgentUnavailable:
                raise api_error(503, "AGENT_UNAVAILABLE", "The agent could not be reached.") from None
            found = shaped(data)
            if found is None:
                raise api_error(503, "AGENT_UNAVAILABLE", "The agent sent no usable list.")
            kept[:] = [(time.monotonic() + KEEP_SECONDS, found)]
        body = dict(kept[0][1])
        rows = []
        for p in body["picks"]:
            price = await _price(request, p["ticker"])
            rows.append({**p, "price": price,
                         "stop_at": None if price is None else price * (1 - p["stop_pct"])})
        return {**body, "picks": rows}

    return router
