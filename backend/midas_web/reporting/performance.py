"""Track record: what each week's buy picks did against SPY over the same dates.

Returns are from split-adjusted closes. They leave out dividends, costs and stop-loss exits,
and cash earns nothing.
"""

from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import date
from typing import Any

from fastapi import APIRouter, Depends, Request
from starlette.concurrency import run_in_threadpool

from midas_web.core.api import require_user
from midas_web.core.store import SavedReport
from midas_web.market.prices import Prices, PriceService
from midas_web.reporting.a2a_client import is_weight
from midas_web.reporting.jobs import DEFAULT_SHORTLIST
from midas_web.reporting.reports import report_store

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


# The momentum backtest's top 10, held for one week.
SESSIONS_IN_A_WEEK = 5


def momentum_reports(reports: Sequence[SavedReport]) -> list[SavedReport]:
    """Each week's earliest saved momentum top 10, newest week first."""
    weeks: dict[date, SavedReport] = {}
    for report in sorted(reports, key=lambda r: (r.completed_at, r.id)):
        wanted = report.mode == "momentum" and report.shortlist == DEFAULT_SHORTLIST
        if report.kind == "weekly" and wanted and report.as_of is not None:
            weeks.setdefault(report.as_of, report)
    return [weeks[week] for week in sorted(weeks, reverse=True)]


def record_picks(report: SavedReport) -> list[Pick] | None:
    """The Buys in the report's record, in equal parts; None without a usable record."""
    if report.record is None:
        return None
    buys = [n for n in report.record["names"] if n.get("action") == "Buy"]
    if any(not n.get("price_date") for n in buys):
        return None
    return [
        Pick(str(n["ticker"]).upper(), 1 / len(buys), date.fromisoformat(n["price_date"]))
        for n in buys
    ]


def one_week_result(
    report: SavedReport, picks: list[Pick] | None, prices: dict[str, Prices], last_day: date
) -> dict[str, Any]:
    """The picks five trading days on; pending until those days have closed."""
    if picks and BENCHMARK in prices:
        entry = max(p.entry for p in picks)
        later = sorted(d for d in prices[BENCHMARK].series.closes if d > entry)
        if len(later) < SESSIONS_IN_A_WEEK:
            return {**week_result(report, picks, {}, last_day), "status": "pending"}
        end = later[SESSIONS_IN_A_WEEK - 1]
        prices = {
            symbol: replace(
                found,
                series=replace(
                    found.series,
                    closes={d: c for d, c in found.series.closes.items() if d <= end},
                ),
            )
            for symbol, found in prices.items()
        }
    return week_result(report, picks, prices, last_day)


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

    @router.get("/momentum-week")
    async def momentum_week(request: Request, user: str = Depends(require_user)) -> dict[str, Any]:
        service: PriceService | None = request.app.state.prices
        if service is None:
            return {"configured": False, "weeks": [], "problem": None}
        saved = await run_in_threadpool(report_store(request).list_visible, user)
        reports = momentum_reports(saved)
        picks = [record_picks(r) for r in reports]
        prices, problem = await service.load(wanted_series(picks), BENCHMARK)
        last_day = service.last_session_day()
        weeks = [
            one_week_result(r, p, prices, last_day) for r, p in zip(reports, picks, strict=True)
        ]
        return {"configured": True, "weeks": weeks, "problem": problem}

    return router
