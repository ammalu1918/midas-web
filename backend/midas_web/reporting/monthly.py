"""The monthly outlook: a range of ordinary outcomes, base rates and a running check of the ranges.

Every number comes from code, from closes up to the as_of day only (prices are split-adjusted by the
feed, and the latest session has no later split). It is an outlook, not a forecast: no predicted
price, no target and, until the ranges have proved themselves, no probability statement. Each outlook
is stored append-only so that it can be scored once its month has ended.
"""

import math
import statistics
from datetime import date, timedelta
from itertools import pairwise
from typing import Any

from fastapi import APIRouter, Depends, Request
from starlette.concurrency import run_in_threadpool

from midas_web.core.api import require_user
from midas_web.market.prices import PriceService
from midas_web.reporting.performance import BENCHMARK
from midas_web.reporting.reports import report_store
from midas_web.reporting.review import label, weeks

VERSION = 1  # of the method: a change to it is a new version, never an edit
HORIZON = 21  # trading days
MIN_HISTORY = 504  # sessions for the empirical bands; less uses the scaled estimate
MIN_SCALED = 60  # sessions; less gives no range at all
Z = {68: 1.0, 90: 1.645}  # of the scaled estimate
FAT_KURTOSIS = 5.0  # excess kurtosis of daily returns over the last year
MIN_OUTCOMES = 30  # months scored before a probability statement can be allowed
TOLERANCE = {68: 0.10, 90: 0.07}
LABEL = "Outlook, not a forecast."
YEARS_BACK = timedelta(days=3 * 366)


def percentile(sorted_values: list[float], q: float) -> float:
    spot = q * (len(sorted_values) - 1)
    low = math.floor(spot)
    high = min(low + 1, len(sorted_values) - 1)
    return sorted_values[low] + (sorted_values[high] - sorted_values[low]) * (spot - low)


def _log_returns(closes: list[float]) -> list[float]:
    return [math.log(b / a) for a, b in pairwise(closes)]


def _kurtosis(values: list[float]) -> float | None:
    if len(values) < 30:
        return None
    mean, spread = statistics.fmean(values), statistics.pstdev(values)
    if spread == 0:
        return None
    return statistics.fmean(((v - mean) / spread) ** 4 for v in values) - 3.0


def _drawdown(closes: list[float]) -> float:
    peak, worst = closes[0], 0.0
    for c in closes:
        peak = max(peak, c)
        worst = min(worst, c / peak - 1)
    return worst


def outlook(closes: dict[date, float], as_of: date) -> dict[str, Any] | None:
    """The range, base rates and flags from closes on or before as_of; None with too little history."""
    days = sorted(d for d in closes if d <= as_of)
    series = [closes[d] for d in days]
    if len(series) < MIN_SCALED or any(c <= 0 for c in series):
        return None
    logs = _log_returns(series)
    sigma = {w: statistics.stdev(logs[-w:]) for w in (60, 252) if len(logs) >= w}
    flags: list[str] = []
    if len(series) > MIN_HISTORY:
        found = sorted(series[i + HORIZON] / series[i] - 1 for i in range(len(series) - HORIZON))
        band = {"p5": percentile(found, 0.05), "p16": percentile(found, 0.16),
                "p84": percentile(found, 0.84), "p95": percentile(found, 0.95)}
        method = "empirical"
    else:
        spread = sigma.get(252) or statistics.stdev(logs) * 1.0
        reach = spread * math.sqrt(HORIZON)
        band = {"p5": math.exp(-Z[90] * reach) - 1, "p16": math.exp(-Z[68] * reach) - 1,
                "p84": math.exp(Z[68] * reach) - 1, "p95": math.exp(Z[90] * reach) - 1}
        method = "scaled volatility"
        flags.append("low evidence")
    # Months that do not overlap, counted back from as_of.
    months = [(series[end] / series[end - HORIZON] - 1, _drawdown(series[end - HORIZON:end + 1]))
              for end in range(len(series) - 1, HORIZON - 1, -HORIZON)]
    returns = [m[0] for m in months]
    kurtosis = _kurtosis(logs[-252:])
    worst = min(returns)
    if (kurtosis is not None and kurtosis > FAT_KURTOSIS) or worst < 2 * band["p5"]:
        flags.append("fat tails")
    return {
        "as_of": days[-1].isoformat(), "version": VERSION, "method": method, "horizon": HORIZON,
        "band": band,
        "volatility": {str(w): s * math.sqrt(HORIZON) for w, s in sigma.items()},
        "base": {
            "months": len(months), "from": days[len(series) - 1 - HORIZON * len(months)].isoformat(),
            "to": days[-1].isoformat(),
            "up": sum(1 for r in returns if r > 0) / len(returns),
            "mean": statistics.fmean(returns), "median": statistics.median(returns),
            "typical_drawdown": statistics.median(m[1] for m in months),
            "worst_drawdown": min(m[1] for m in months), "worst_month": worst,
        },
        "kurtosis": kurtosis, "flags": flags, "label": LABEL,
    }


def scored(record: dict[str, Any], closes: dict[date, float]) -> dict[str, Any] | None:
    """How a stored outlook turned out; None while its 21 sessions are not over."""
    start = date.fromisoformat(record["as_of"])
    if start not in closes:
        return None
    later = sorted(d for d in closes if d > start)
    if len(later) < HORIZON:
        return None
    realized = closes[later[HORIZON - 1]] / closes[start] - 1
    band = record["band"]
    return {
        "symbol": record["symbol"], "as_of": record["as_of"], "end": later[HORIZON - 1].isoformat(),
        "realized": realized,
        "in68": band["p16"] <= realized <= band["p84"], "in90": band["p5"] <= realized <= band["p95"],
    }


def calibration(results: list[dict[str, Any]]) -> dict[str, Any]:
    """Hit rates of the stated bands, overall and by name, and whether a probability may be shown."""
    n = len(results)
    share = {k: (sum(1 for r in results if r[f"in{k}"]) / n if n else None) for k in (68, 90)}
    by_name: dict[str, dict[str, Any]] = {}
    for r in results:
        row = by_name.setdefault(r["symbol"], {"months": 0, "in68": 0, "in90": 0})
        row["months"] += 1
        row["in68"] += r["in68"]
        row["in90"] += r["in90"]
    held = [(k, s) for k in (68, 90) if (s := share[k]) is not None]
    ok = n >= MIN_OUTCOMES and len(held) == 2 and all(
        abs(s - k / 100) <= TOLERANCE[k] for k, s in held
    )
    return {
        "months": n, "share68": share[68], "share90": share[90], "names": by_name,
        "needed": MIN_OUTCOMES,
        "probabilities": ok,
        "note": "Probability statements are shown only once the stated ranges have held up over "
                f"at least {MIN_OUTCOMES} scored months, within {TOLERANCE[68]:.0%} at 68% and "
                f"{TOLERANCE[90]:.0%} at 90%.",
    }


def build_router() -> APIRouter:
    router = APIRouter(prefix="/api")

    @router.get("/monthly-outlook")
    async def monthly(request: Request, user: str = Depends(require_user)) -> dict[str, Any]:
        service: PriceService | None = request.app.state.prices
        store = report_store(request)
        found = weeks(await run_in_threadpool(store.list_visible, user))
        now = found[0] if found else None
        validated = now.report.record.get("validated") if now and now.report.record else None
        buys = [str(n["ticker"]).upper() for n in (now.names.values() if now else ())
                if label(n) == "Buy"]
        if service is None:
            return {"configured": False, "label": LABEL, "outlooks": {}, "calibration": None}
        saved = await run_in_threadpool(store.outlook_records)
        start = service.last_session_day() - YEARS_BACK
        symbols = {BENCHMARK, *buys, *(r["symbol"] for r in saved)}
        prices, _ = await service.load({s: start for s in symbols}, BENCHMARK)
        outlooks: dict[str, Any] = {}
        fresh = []
        for symbol in buys:
            if symbol in prices and (found_one := outlook(dict(prices[symbol].series.closes),
                                                           service.last_session_day())):
                if validated is False:
                    found_one["flags"] = [*found_one["flags"], "not validated"]
                outlooks[symbol] = found_one
                fresh.append({"symbol": symbol, **found_one})
        if fresh:
            await run_in_threadpool(store.add_outlooks, fresh)
            saved = await run_in_threadpool(store.outlook_records)
        results = [
            r for rec in saved if rec["symbol"] in prices
            if (r := scored(rec, dict(prices[rec["symbol"]].series.closes))) is not None
        ]
        return {"configured": True, "label": LABEL, "outlooks": outlooks,
                "calibration": calibration(results)}

    return router
