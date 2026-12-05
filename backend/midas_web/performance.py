"""Track record: what each week's buy picks did against SPY over the same dates.

Returns are from split-adjusted closes. They leave out dividends, costs and stop-loss exits,
and cash earns nothing.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any

from fastapi import APIRouter, Depends, Request
from starlette.concurrency import run_in_threadpool

from midas_web.a2a_client import is_weight
from midas_web.api import require_user
from midas_web.jobs import DEFAULT_SHORTLIST
from midas_web.prices import Prices, PriceService
from midas_web.reports import report_store
from midas_web.store import SavedReport

BENCHMARK = "SPY"


@dataclass(frozen=True)
class Pick:
    symbol: str
    weight: float
    entry: date


def first_default_reports(reports: Sequence[SavedReport]) -> list[SavedReport]:
    """Each week's earliest saved default-settings report, newest week first."""
    weeks: dict[date, SavedReport] = {}
    for report in sorted(reports, key=lambda r: (r.completed_at, r.id)):
        default = (
            report.shortlist == DEFAULT_SHORTLIST
            and report.team is False
            and report.mode == "balanced"
        )
        if report.kind == "weekly" and default and report.as_of is not None:
            weeks.setdefault(report.as_of, report)
    return [weeks[week] for week in sorted(weeks, reverse=True)]


def buy_picks(report: SavedReport) -> list[Pick] | None:
    """None when the order data is missing or cannot be used."""
    if report.orders is None:
        return None
    picks = []
    for order in report.orders:
        if order["side"] != "buy":
            continue
        weight = order.get("weight")
        if not is_weight(weight):
            return None
        try:
            entry = date.fromisoformat(str(order.get("price_date")))
        except ValueError:
            return None
        picks.append(Pick(str(order["ticker"]).upper(), float(str(weight)), entry))
    return picks


def wanted_series(weeks: Sequence[list[Pick] | None]) -> dict[str, date]:
    """The earliest date needed for each symbol, the benchmark included."""
    wanted: dict[str, date] = {}
    for picks in weeks:
        for pick in picks or []:
            for symbol in (pick.symbol, BENCHMARK):
                wanted[symbol] = min(wanted.get(symbol, pick.entry), pick.entry)
    return wanted


def week_result(
    report: SavedReport, picks: list[Pick] | None, prices: dict[str, Prices], last_day: date
) -> dict[str, Any]:
    """status: complete, no_picks, pending (prices not fetched yet) or incomplete (missing)."""
    assert report.as_of is not None
    result: dict[str, Any] = {
        "as_of": report.as_of.isoformat(),
        "report_id": report.id,
        "status": "incomplete",
        "start": None,
        "end": None,
        "pick_return": None,
        "spy_return": None,
        "difference": None,
        "picks": [
            {
                "symbol": p.symbol,
                "weight": p.weight,
                "entry_date": p.entry.isoformat(),
                "return": None,
            }
            for p in picks or []
        ],
    }
    if picks is None:
        return result
    if not picks:
        return {**result, "status": "no_picks"}
    start = min(p.entry for p in picks)
    result["start"] = start.isoformat()
    symbols = {BENCHMARK, *(p.symbol for p in picks)}
    # Priced after the last final close: there is nothing to compare with yet.
    if max(p.entry for p in picks) > last_day or not symbols <= prices.keys():
        return {**result, "status": "pending"}
    # The benchmark sets the end date; an out-of-date series pulls it back to what it covers.
    ends = [max(prices[s].series.closes, default=None) for s in symbols
            if s == BENCHMARK or not prices[s].fresh]
    known = [e for e in ends if e is not None]
    stale = any(not prices[s].fresh for s in symbols)
    if len(known) < len(ends) or not known or min(known) < max(p.entry for p in picks):
        return {**result, "status": "pending" if stale else "incomplete"}
    end = min(known)
    result["end"] = end.isoformat()
    total = 0.0
    complete = True
    for pick, row in zip(picks, result["picks"], strict=True):
        gain = _gain(prices[pick.symbol], pick.entry, end)
        if gain is None:
            complete = False
        else:
            row["return"] = gain
            total += pick.weight * gain
    benchmark = _benchmark_gain(prices[BENCHMARK], picks, end)
    if not complete or benchmark is None:
        return {**result, "status": "pending" if stale else "incomplete"}
    return {
        **result,
        "status": "complete",
        "pick_return": total,
        "spy_return": benchmark,
        "difference": total - benchmark,
    }


def _benchmark_gain(prices: Prices, picks: list[Pick], end: date) -> float | None:
    """The benchmark over each pick's own dates, averaged by pick weight and fully invested."""
    invested = sum(p.weight for p in picks)
    shares = [(p, p.weight / invested if invested else 1 / len(picks)) for p in picks]
    total = 0.0
    for pick, share in shares:
        gain = _gain(prices, pick.entry, end)
        if gain is None:
            return None
        total += share * gain
    return total


def _gain(prices: Prices, start: date, end: date) -> float | None:
    first, last = prices.series.closes.get(start), prices.series.closes.get(end)
    if first is None or last is None:
        return None
    return last / first - 1


def build_router() -> APIRouter:
    router = APIRouter(prefix="/api")

    @router.get("/track-record")
    async def track_record(request: Request, user: str = Depends(require_user)) -> dict[str, Any]:
        service: PriceService | None = request.app.state.prices
        if service is None:
            return {"configured": False, "weeks": [], "problem": None}
        saved = await run_in_threadpool(report_store(request).list_visible, user)
        reports = first_default_reports(saved)
        picks = [buy_picks(r) for r in reports]
        prices, problem = await service.load(wanted_series(picks), BENCHMARK)
        last_day = service.last_session_day()
        weeks = [week_result(r, p, prices, last_day) for r, p in zip(reports, picks, strict=True)]
        return {"configured": True, "weeks": weeks, "problem": problem}

    return router
