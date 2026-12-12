"""The week ahead: what moved last week and what is coming. Facts only; nothing here is a forecast.

Market figures are kept in memory for an hour. A part that cannot be had is left out and named.
"""

import asyncio
import logging
import time
from datetime import UTC, date, datetime, timedelta
from typing import Any

from fastapi import APIRouter, Depends, Request
from starlette.concurrency import run_in_threadpool

from midas_web.core.api import require_user
from midas_web.market.market import MIN_DOLLAR_VOLUME, MIN_PRICE, MarketService
from midas_web.market.prices import PriceService
from midas_web.reporting.reports import report_store
from midas_web.trading import auto
from midas_web.trading.ledger import replay
from midas_web.trading.paper import _price, _splits, today
from midas_web.trading.plan import picks

log = logging.getLogger(__name__)

# Decision days and release days, from federalreserve.gov/monetarypolicy/fomccalendars.htm and
# bls.gov/schedule/news_release/cpi.htm, read 2026-12-10. Add a year when these run short; the
# page says so by itself. The Fed had not listed a December 2027 meeting.
FED_MEETINGS = [date.fromisoformat(d) for d in (
    "2026-12-09", "2027-01-27", "2027-03-17", "2027-04-28", "2027-06-09", "2027-07-28",
    "2027-09-15", "2027-10-27", "2027-11-17",
)]
CPI_RELEASES = [date.fromisoformat(d) for d in (
    "2026-12-10", "2027-01-13", "2027-02-11", "2027-03-10", "2027-04-13", "2027-05-12",
    "2027-06-10", "2027-07-14", "2027-08-11", "2027-09-14", "2027-10-14", "2027-11-10",
    "2027-12-10",
)]
AHEAD = timedelta(days=45)
SECTORS = {
    "XLK": "Technology", "XLF": "Financials", "XLV": "Health care", "XLY": "Consumer discretionary",
    "XLP": "Consumer staples", "XLE": "Energy", "XLI": "Industrials", "XLB": "Materials",
    "XLRE": "Real estate", "XLU": "Utilities", "XLC": "Communication",
}
DOLLAR, BENCHMARK = "UUP", "SPY"
WEEK = 5  # sessions
KEEP_SECONDS = 3600.0
RETRY_SECONDS = 120.0  # when a part could not be had
HEADLINES = 2


def week_change(closes: dict[date, float]) -> float | None:
    """The last close against the one five sessions before, in percent."""
    days = sorted(closes)
    if len(days) <= WEEK:
        return None
    return (closes[days[-1]] / closes[days[-1 - WEEK]] - 1) * 100


def events(now: date) -> tuple[list[dict[str, str]], bool]:
    """What is scheduled soon, and whether either list ends within the span shown."""
    coming = [
        {"day": day.isoformat(), "name": name}
        for name, days in (("Fed rate decision", FED_MEETINGS), ("CPI release", CPI_RELEASES))
        for day in days if now <= day <= now + AHEAD
    ]
    short = min(FED_MEETINGS[-1], CPI_RELEASES[-1]) < now + AHEAD
    return sorted(coming, key=lambda e: e["day"]), short


def _yields(rows: list[dict[str, Any]]) -> dict[str, Any] | None:
    """``rows`` are newest first. Changes are in percentage points."""
    try:
        new, old = rows[0], rows[WEEK]
        return {"as_of": str(new["date"]), "rates": [
            {"name": name, "value": float(new[key]), "change": float(new[key]) - float(old[key])}
            for name, key in (("2-year Treasury", "yield_2_year"), ("10-year Treasury", "yield_10_year"))
        ]}
    except (IndexError, KeyError, TypeError, ValueError):
        return None


def _inflation(rows: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Prices against the same month a year before; ``rows`` are months."""
    try:
        by_month = {date.fromisoformat(r["date"]): r for r in rows if r.get("cpi")}
        month = max(by_month)
        before = by_month[month.replace(year=month.year - 1)]
        new = by_month[month]
        return {
            "month": month.isoformat(),
            "all": (new["cpi"] / before["cpi"] - 1) * 100,
            "core": (new["cpi_core"] / before["cpi_core"] - 1) * 100,
        }
    except (KeyError, TypeError, ValueError, ZeroDivisionError):
        return None


async def _breadth(market: MarketService, first: date, last: date) -> dict[str, int] | None:
    """How many liquid common stocks rose and fell between the two closes."""
    stocks = await market.stocks()
    days = []
    for day in (first, last):
        rows = await market.results(
            f"/v2/aggs/grouped/locale/us/market/stocks/{day.isoformat()}", {"adjusted": "true"}
        )
        if rows is None or stocks is None:
            return None
        days.append({r.get("T"): r for r in rows if r.get("T") in stocks})
    before, after = days
    up = down = 0
    for symbol, row in after.items():
        old = before.get(symbol)
        try:
            if old is None or row["c"] < MIN_PRICE or row["v"] * row["vw"] < MIN_DOLLAR_VOLUME:
                continue
            up += row["c"] > old["c"]
            down += row["c"] < old["c"]
        except (KeyError, TypeError):
            continue
    return {"up": up, "down": down} if up + down else None


async def _market(market: MarketService, prices: PriceService) -> dict[str, Any]:
    start = datetime.now(UTC).date() - timedelta(days=21)
    wanted = {s: start for s in (BENCHMARK, DOLLAR, *SECTORS)}
    found, _ = await prices.load(wanted, BENCHMARK)
    closes = {s: found[s].series.closes for s in found}
    spy = closes.get(BENCHMARK, {})
    days = sorted(spy)
    yields, inflation, breadth = await asyncio.gather(
        market.results("/fed/v1/treasury-yields", {"limit": "10", "sort": "date.desc"}),
        market.results("/fed/v1/inflation", {"limit": "18", "sort": "date.desc"}),
        _breadth(market, days[-1 - WEEK], days[-1]) if len(days) > WEEK else asyncio.sleep(0),
    )
    changes = {s: week_change(closes.get(s, {})) for s in SECTORS}
    # Best first; a fund without a figure last.
    ranked = sorted(SECTORS, key=lambda s: (changes[s] is None, -(changes[s] or 0.0)))
    sectors = [{"symbol": s, "name": SECTORS[s], "change": changes[s]} for s in ranked]
    return {
        "week_to": days[-1].isoformat() if days else None,
        "spy": week_change(spy),
        "dollar": week_change(closes.get(DOLLAR, {})),
        "yields": _yields(yields or []),
        "inflation": _inflation(inflation or []),
        "breadth": breadth,
        "sectors": sectors if any(c is not None for c in changes.values()) else [],
    }


async def _holdings(request: Request, user: str) -> list[dict[str, Any]]:
    """Each holding with its levels, what a sale at the stop would give back, and headlines."""
    store = report_store(request)
    market: MarketService = request.app.state.market
    entries = await run_in_threadpool(store.paper_entries, user)
    account = replay(entries, await _splits(request, {e.symbol for e in entries if e.symbol}), today())
    levels = await run_in_threadpool(store.paper_levels, user)
    held = []
    for symbol, lots in sorted(account.lots.items()):
        quantity = sum(lot.quantity for lot in lots)
        if not quantity:
            continue
        price = await _price(request, symbol)
        level = levels.get(symbol)
        stop = level.stop if level else None
        news = await market.results(
            "/v2/reference/news",
            {"ticker": symbol, "limit": str(HEADLINES), "order": "desc", "sort": "published_utc"},
        )
        held.append({
            "symbol": symbol,
            "price": price,
            "stop": stop,
            "target": level.target if level else None,
            "at_risk": None if stop is None or price is None else max(0.0, quantity * (price - stop)),
            "value": None if price is None else quantity * price,
            "headlines": [
                {"title": str(n["title"]), "url": str(n["article_url"]),
                 "day": str(n["published_utc"])[:10]}
                for n in news or []
                if n.get("title") and str(n.get("article_url", "")).startswith("https://")
            ],
        })
    return held


def build_router() -> APIRouter:
    router = APIRouter(prefix="/api")
    lock = asyncio.Lock()
    kept: list[tuple[float, dict[str, Any]]] = []

    @router.get("/outlook")
    async def outlook(request: Request, user: str = Depends(require_user)) -> dict[str, Any]:
        market: MarketService | None = request.app.state.market
        prices: PriceService | None = request.app.state.prices
        coming, short = events(auto.eastern(auto.now()).date())
        body: dict[str, Any] = {
            "configured": False, "events": coming, "events_short": short, "market": None,
            "holdings": [], "picks": None,
        }
        chosen = picks(await run_in_threadpool(report_store(request).list_visible, user))
        if chosen:
            body["picks"] = {"as_of": chosen.as_of.isoformat(), "symbols": chosen.symbols}
        if market is None or prices is None:
            return body
        async with lock:
            if not kept or time.monotonic() >= kept[0][0]:
                found = await _market(market, prices)
                whole = all(found[k] for k in ("yields", "inflation", "breadth", "sectors"))
                kept[:] = [(time.monotonic() + (KEEP_SECONDS if whole else RETRY_SECONDS), found)]
        return {**body, "configured": True, "market": kept[0][1],
                "holdings": await _holdings(request, user)}

    return router
