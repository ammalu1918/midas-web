"""Bull, base and bear scenarios for a Buy, written by the agent from numbers this code computed.

The agent gets the range, base rates, plan, last month, dated catalysts and unconfirmed headlines,
each with an id, and returns text only. It checks every number and id against what it was sent
before the text comes back. Nothing here runs by itself: the person asks for each name, because
each request spends tokens. The text is kept as written, once for each name and day.
"""

import asyncio
from datetime import date, timedelta
from typing import Any

from fastapi import APIRouter, Depends, Request
from starlette.concurrency import run_in_threadpool

from midas_web.core.api import api_error, require_user, require_user_csrf
from midas_web.market.market import MarketService
from midas_web.market.outlook import CPI_RELEASES, FED_MEETINGS
from midas_web.market.prices import PriceService
from midas_web.reporting import monthly
from midas_web.reporting.a2a_client import A2AClient, AgentUnavailable
from midas_web.reporting.performance import BENCHMARK
from midas_web.reporting.reports import report_store
from midas_web.reporting.review import label, last_month, weeks
from midas_web.trading.day_plan import answered

WAIT_SECONDS = 300.0  # three model calls, one after the other
CATALYST_DAYS = 31
HEADLINES = 3


def _pct(value: float, signed: bool = True) -> str:
    return f"{value * 100:+.1f}%" if signed else f"{value * 100:.1f}%"


def catalysts(day: date) -> list[dict[str, str]]:
    """Fed decisions and CPI releases inside the month, as known today."""
    found = [(d, "Fed decision") for d in FED_MEETINGS] + [(d, "CPI release") for d in CPI_RELEASES]
    coming = sorted(x for x in found if day < x[0] <= day + timedelta(days=CATALYST_DAYS))
    return [{"id": f"C{i}", "text": f"{d.isoformat()}: {what}"} for i, (d, what) in enumerate(coming, 1)]


def build_inputs(
    name: dict[str, Any], found: dict[str, Any], month: dict[str, Any] | None,
    headlines: list[dict[str, str]], day: date,
) -> dict[str, Any]:
    """Everything the agent may use, each fact with an id and every number already formatted."""
    band, base = found["band"], found["base"]
    plan = name.get("plan") or {}
    evidence = [{"id": "E1", "text": f"Screen: {name.get('reason') or 'no reason saved'}"}]
    if plan:
        exits = "; ".join((plan.get("exit_reasons") or [])[:2])
        stop = plan.get("stop")
        evidence.append({"id": "E2", "text": (
            f"Plan, from fixed rules and not a forecast: stop {stop}, review date "
            f"{plan.get('review_date')}. Exits: {exits}")})
    if month:
        evidence.append({"id": "E3", "text": (
            f"Last month ({month['from']} to {month['to']}): {_pct(month['return'])} against "
            f"SPY {_pct(month['spy'])}")})
    evidence.append({"id": "E4", "text": (
        f"One-month range, {found['method']}: 68% of months between {_pct(band['p16'])} and "
        f"{_pct(band['p84'])}, 90% between {_pct(band['p5'])} and {_pct(band['p95'])}")})
    evidence.append({"id": "E5", "text": (
        f"Base rates over {base['months']} months ({base['from']} to {base['to']}): up in "
        f"{_pct(base['up'], False)}, average {_pct(base['mean'])}, median {_pct(base['median'])}, "
        f"worst month {_pct(base['worst_month'])}, typical drawdown "
        f"{_pct(base['typical_drawdown'])}, worst drawdown {_pct(base['worst_drawdown'])}")})
    for i, item in enumerate(headlines, 1):
        evidence.append({"id": f"N{i}", "text": (
            f"Unconfirmed headline, {item['day']}: {item['title']}")})
    return {
        "as_of": day.isoformat(), "horizon": "21 trading days", "flags": found["flags"],
        "evidence": evidence, "catalysts": catalysts(day),
    }


def build_router() -> APIRouter:
    router = APIRouter(prefix="/api")
    lock = asyncio.Lock()  # one request to the agent at a time

    @router.post("/monthly-outlook/{symbol}/scenarios")
    async def write(
        symbol: str, request: Request, user: str = Depends(require_user_csrf)
    ) -> dict[str, Any]:
        symbol = symbol.upper()
        store = report_store(request)
        found_weeks = weeks(await run_in_threadpool(store.list_visible, user))
        now = found_weeks[0] if found_weeks else None
        name = now.names.get(symbol) if now else None
        if name is None or label(name) != "Buy":
            raise api_error(404, "NOT_FOUND", f"{symbol} is not a Buy in the newest momentum report.")
        agent: A2AClient | None = request.app.state.agent
        service: PriceService | None = request.app.state.prices
        market: MarketService | None = request.app.state.market
        if agent is None or service is None:
            raise api_error(503, "AGENT_UNAVAILABLE", "The agent or the price source is not set up.")
        last = service.last_session_day()
        have = (await run_in_threadpool(store.latest_scenarios)).get(symbol)
        if have and have["as_of"] == last.isoformat():
            return {"symbol": symbol, **have, "written": False}
        prices, _ = await service.load(
            {s: last - monthly.YEARS_BACK for s in (BENCHMARK, symbol)}, BENCHMARK
        )
        if symbol not in prices:
            raise api_error(503, "UNAVAILABLE", f"No prices could be had for {symbol}.")
        closes = {s: dict(p.series.closes) for s, p in prices.items()}
        outlook = monthly.outlook(closes[symbol], last)
        if outlook is None:
            raise api_error(409, "REFUSED", f"{symbol} has too little price history for an outlook.")
        news = await market.results(
            "/v2/reference/news", {"ticker": symbol, "limit": str(HEADLINES), "order": "desc",
                                   "sort": "published_utc"}) if market else None
        headlines = [{"title": str(n["title"])[:200], "day": str(n["published_utc"])[:10]}
                     for n in news or [] if n.get("title") and n.get("published_utc")]
        inputs = build_inputs(name, outlook, last_month(closes).get(symbol), headlines, last)
        async with lock:
            try:
                task = await agent.submit_scenario(symbol, inputs)
                result = await answered(agent.get_scenario, task, WAIT_SECONDS)
            except AgentUnavailable:
                raise api_error(503, "AGENT_UNAVAILABLE", "The agent could not be reached.") from None
        if not isinstance(result, dict) or not isinstance(result.get("scenarios"), dict):
            raise api_error(503, "AGENT_UNAVAILABLE", "The agent sent no usable scenarios.")
        unstable = bool(result.get("unstable"))
        usage = result.get("usage") if isinstance(result.get("usage"), dict) else None
        body = {"scenarios": result["scenarios"], "inputs": inputs, "passed": result.get("passed"),
                "runs": result.get("runs")}
        await run_in_threadpool(
            store.add_scenario, symbol, last, monthly.VERSION, body, unstable, usage
        )
        return {"symbol": symbol, "as_of": last.isoformat(), "unstable": unstable, "body": body,
                "written": True}

    @router.get("/monthly-outlook/scenarios")
    async def read(request: Request, user: str = Depends(require_user)) -> dict[str, Any]:
        return {"scenarios": await run_in_threadpool(report_store(request).latest_scenarios)}

    return router
