"""A paper portfolio that follows the saved momentum top 10. No real money and no orders.

Recalculated from saved reports and daily closes each time; nothing is stored. The rules were fixed
before the first result (openspec change paper-portfolio). The exit rules repeat
``midas/momentum.py``: a change there must be copied here.
"""

import statistics
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Request
from starlette.concurrency import run_in_threadpool

from midas_web.api import require_user
from midas_web.performance import BENCHMARK, momentum_reports
from midas_web.prices import PriceService
from midas_web.reports import report_store
from midas_web.store import SavedReport

FIRST_REPORT = date(2026, 12, 4)
START_VALUE = 10_000.0
SLOTS = 10
COST = 0.0006  # 1 bp commission and 5 bp slippage, each way
TRIAL_WEEKS = 26
LOOKBACK, SKIP, TREND = 252, 21, 200  # trading days
REVIEW = timedelta(weeks=4)
HISTORY = timedelta(days=420)  # enough calendar days for LOOKBACK closes
_MARKET = ZoneInfo("America/New_York")

Closes = Mapping[str, Mapping[date, float]]


class _Missing(Exception):
    """A price or a plan the calculation needs is not there."""


@dataclass(frozen=True)
class Buy:
    symbol: str
    stop_distance: float
    review: date


@dataclass
class Holding:
    symbol: str
    bought: date
    shares: float
    cost: float
    distance: float
    first_stop: float
    highest: float
    review: date
    selling: str | None = None  # why it is sold at the next close

    @property
    def stop(self) -> float:
        return max(self.first_stop, (1 - self.distance) * self.highest)


def buys(report: SavedReport) -> tuple[date, list[Buy]]:
    """The report's buy date and its Buys, best rank first."""
    if report.record is None:
        raise _Missing
    names = [n for n in report.record["names"] if n.get("action") == "Buy"]
    names.sort(key=lambda n: n.get("screen_rank") or 10**9)
    try:
        found = [
            Buy(str(n["ticker"]).upper(), float(n["stop_distance"]),
                date.fromisoformat(n["plan"]["review_date"]))
            for n in names
        ]
        days = [date.fromisoformat(n["plan"]["buy_date"]) for n in names]
    except (KeyError, TypeError, ValueError):
        raise _Missing from None
    assert report.as_of is not None
    return max(days, default=report.as_of + timedelta(days=1)), found


def earliest_entry(report: SavedReport, buy_date: date) -> date:
    """Never before the report existed: a report saved late buys late."""
    saved: datetime = report.completed_at.astimezone(_MARKET)
    available = saved.date() + timedelta(days=1 if saved.time() >= time(16) else 0)
    return max(buy_date, available)


def _until(series: Mapping[date, float], day: date) -> list[float]:
    return [series[d] for d in sorted(series) if d <= day]


def _trend(series: Mapping[date, float], day: date) -> tuple[float | None, bool]:
    """(12-month return less the last month, close below the 200-day average) on ``day``."""
    closes = _until(series, day)
    gain = closes[-1 - SKIP] / closes[-1 - LOOKBACK] - 1 if len(closes) > LOOKBACK else None
    below = len(closes) >= TREND and not closes[-1] > statistics.fmean(closes[-TREND:])
    return gain, below


def _exit_reason(holding: Holding, closes: Closes, day: date, week_ends: bool) -> str | None:
    series = closes[holding.symbol]
    if series[day] <= holding.stop:
        return "trailing stop"
    review = day >= holding.review
    if review:
        while holding.review <= day:
            holding.review += REVIEW
    if not (week_ends or review):
        return None
    gain, below = _trend(series, day)
    if gain is not None and not gain > 0:
        return "12-month return no longer positive"
    if below:
        return "below the 200-day average"
    if review:
        hurdle, _ = _trend(closes[BENCHMARK], day)
        if gain is not None and hurdle is not None and not gain > hurdle:
            return f"review: no longer ahead of {BENCHMARK}"
    return None


def _worst_fall(values: Sequence[float]) -> float:
    peak, worst = START_VALUE, 0.0
    for value in values:
        peak = max(peak, value)
        worst = max(worst, 1 - value / peak)
    return worst


def _close(closes: Closes, symbol: str, day: date) -> float:
    found = closes.get(symbol, {}).get(day)
    if found is None:
        raise _Missing
    return found


def simulate(reports: Sequence[SavedReport], closes: Closes) -> dict[str, Any]:
    """The portfolio at the last close of the benchmark. Raises _Missing when it cannot be told."""
    orders: list[tuple[date, list[Buy]]] = []
    for report in sorted(reports, key=lambda r: (r.as_of or date.min)):
        buy_date, found = buys(report)
        orders.append((earliest_entry(report, buy_date), found))
    sessions = sorted(closes.get(BENCHMARK, {}))
    first = orders[0][0] if orders else None
    days = [d for d in sessions if first is not None and d >= first]
    if not days:
        waiting = {"date": first.isoformat(), "symbols": [b.symbol for b in orders[0][1]]} if first else None
        return {"status": "waiting", "next_buy": waiting}

    cash = START_VALUE
    held: dict[str, Holding] = {}
    trades: list[dict[str, Any]] = []
    values: list[float] = []
    spy_shares = START_VALUE * (1 - COST) / closes[BENCHMARK][days[0]]
    pending = list(orders)

    for i, day in enumerate(days):
        for symbol, holding in list(held.items()):
            if holding.selling:
                price = _close(closes, symbol, day)
                proceeds = holding.shares * price * (1 - COST)
                cash += proceeds
                trades.append({
                    "symbol": symbol, "bought": holding.bought.isoformat(),
                    "sold": day.isoformat(), "return": proceeds / holding.cost - 1,
                    "reason": holding.selling,
                })
                del held[symbol]
        while pending and pending[0][0] <= day:
            _, wanted = pending.pop(0)
            for buy in wanted:
                if len(held) >= SLOTS or buy.symbol in held:
                    continue
                value = cash + sum(h.shares * _close(closes, s, day) for s, h in held.items())
                amount = min(value / SLOTS, cash)
                if amount < 1:
                    break
                price = _close(closes, buy.symbol, day)
                held[buy.symbol] = Holding(
                    buy.symbol, day, amount * (1 - COST) / price, amount, buy.stop_distance,
                    price * (1 - buy.stop_distance), price, buy.review,
                )
                cash -= amount
        values.append(cash + sum(h.shares * _close(closes, s, day) for s, h in held.items()))
        following = days[i + 1] if i + 1 < len(days) else None
        week_ends = (day.weekday() == 4 if following is None
                     else following.isocalendar()[:2] != day.isocalendar()[:2])
        for holding in held.values():
            holding.highest = max(holding.highest, closes[holding.symbol][day])
            if holding.bought < day and not holding.selling:
                holding.selling = _exit_reason(holding, closes, day, week_ends)

    end = days[-1]
    spy_values = [spy_shares * closes[BENCHMARK][d] for d in days]
    return {
        "status": "ok",
        "start": days[0].isoformat(),
        "end": end.isoformat(),
        "weeks": (end - days[0]).days // 7,
        "value": values[-1],
        "spy_value": spy_values[-1],
        "worst_fall": _worst_fall(values),
        "spy_worst_fall": _worst_fall(spy_values),
        "cash": cash,
        "holdings": [
            {
                "symbol": h.symbol, "bought": h.bought.isoformat(),
                "value": h.shares * closes[h.symbol][end],
                "return": h.shares * closes[h.symbol][end] / h.cost - 1,
                "price": closes[h.symbol][end], "stop": h.stop, "selling": h.selling,
            }
            for h in held.values()
        ],
        "trades": trades[::-1],
    }


def followed(reports: Sequence[SavedReport]) -> list[SavedReport]:
    return [r for r in momentum_reports(reports) if r.as_of is not None and r.as_of >= FIRST_REPORT]


def build_router() -> APIRouter:
    router = APIRouter(prefix="/api")

    @router.get("/portfolio")
    async def portfolio(request: Request, user: str = Depends(require_user)) -> dict[str, Any]:
        base = {"configured": True, "problem": None, "start_value": START_VALUE,
                "trial_weeks": TRIAL_WEEKS}
        service: PriceService | None = request.app.state.prices
        if service is None:
            return {**base, "configured": False, "status": "waiting", "next_buy": None}
        reports = followed(await run_in_threadpool(report_store(request).list_visible, user))
        if not reports:
            return {**base, "status": "waiting", "next_buy": None}
        try:
            wanted: dict[str, date] = {}
            for report in reports:
                buy_date, found = buys(report)
                for symbol in (BENCHMARK, *(b.symbol for b in found)):
                    wanted[symbol] = min(wanted.get(symbol, buy_date - HISTORY), buy_date - HISTORY)
            prices, problem = await service.load(wanted, BENCHMARK)
            closes = {symbol: p.series.closes for symbol, p in prices.items()}
            if BENCHMARK not in closes:
                raise _Missing
            return {**base, "problem": problem, **simulate(reports, closes)}
        except _Missing:
            return {**base, "status": "incomplete"}

    return router
