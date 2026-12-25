"""The weekly review: what changed, a card for each name, alerts and a check of the holdings.

Everything is read from the saved momentum reports and the paper portfolio; nothing is stored
here. Alerts are worked out from that state each time, so one condition shows once and goes when it
clears. The wording is research only: labels and plans, never an instruction for an account.
"""

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from fastapi import APIRouter, Depends, Request
from starlette.concurrency import run_in_threadpool

from midas_web.core.api import require_user
from midas_web.core.store import SavedReport
from midas_web.reporting.performance import BENCHMARK
from midas_web.reporting.reports import report_store
from midas_web.trading.ledger import Level, replay
from midas_web.trading.paper import _price, _splits, today

SCORE_MOVE = 0.5  # a change in the momentum score worth listing
NEAR_STOP = 0.03  # within this share of the stop
STALE_REPORT = timedelta(days=9)  # a weekly report is due every 7 days
STALE_PRICES = timedelta(days=5)  # names priced this long before the report
POSITION_LIMIT = 0.25  # of what is held outside the index fund
SECTOR_LIMIT = 0.40
STOP_LOSS_LIMIT = 0.05  # of everything held: the loss if every stop is hit
NOT_FORECAST = "A plan from fixed rules, not a forecast."
RESEARCH_ONLY = "Research only, not investment advice. Nothing here is an instruction for your account."


@dataclass(frozen=True)
class Week:
    report: SavedReport
    names: dict[str, dict[str, Any]]


def weeks(reports: list[SavedReport]) -> list[Week]:
    """Each week's widest saved momentum report, newest first."""
    best: dict[date, SavedReport] = {}
    for r in reports:
        if r.kind != "weekly" or r.mode != "momentum" or not r.record or not r.as_of:
            continue
        old = best.get(r.as_of)
        if old is None or (r.shortlist or 0, r.completed_at) > (old.shortlist or 0, old.completed_at):
            best[r.as_of] = r
    return [
        Week(best[d], {str(n["ticker"]).upper(): n for n in best[d].record["names"]})  # type: ignore[index]
        for d in sorted(best, reverse=True)
    ]


def label(name: dict[str, Any] | None) -> str | None:
    return name.get("action") if name else None


def flags(name: dict[str, Any], validated: bool | None) -> list[str]:
    found = []
    if name.get("near_threshold"):
        found.append("near threshold")
    if name.get("low_evidence"):
        found.append("low evidence")
    if name.get("unstable"):
        found.append("unstable score")
    if validated is False:
        found.append("not validated")
    return found


def changes(now: Week, before: Week | None) -> dict[str, Any]:
    """Against the previous week's report for the same mode."""
    body: dict[str, Any] = {
        "previous": before.report.as_of.isoformat() if before and before.report.as_of else None,
        "added": [], "dropped": [], "labels": [], "scores": [], "flags": [],
    }
    if before is None:
        return body
    validated = now.report.record.get("validated") if now.report.record else None
    for symbol, name in now.names.items():
        old = before.names.get(symbol)
        new_label, old_label = label(name), label(old)
        if new_label == "Buy" and old_label != "Buy":
            body["added"].append({"symbol": symbol, "was": old_label})
        elif new_label != old_label and old is not None:
            body["labels"].append({"symbol": symbol, "was": old_label, "now": new_label,
                                   "reason": name.get("reason")})
        if old is not None and name.get("score") is not None and old.get("score") is not None:
            moved = name["score"] - old["score"]
            if abs(moved) >= SCORE_MOVE:
                body["scores"].append({"symbol": symbol, "was": old["score"], "now": name["score"]})
        if old is not None:
            fresh = [f for f in flags(name, validated) if f not in flags(old, validated)]
            if fresh:
                body["flags"].append({"symbol": symbol, "flags": fresh})
    for symbol, old in before.names.items():
        if label(old) == "Buy" and label(now.names.get(symbol)) != "Buy":
            gone = now.names.get(symbol)
            body["dropped"].append({
                "symbol": symbol, "now": label(gone) if gone else None,
                "reason": gone.get("reason") if gone else "no longer on the shortlist",
            })
    return body


MONTH = 21  # sessions


def last_month(closes: dict[str, dict[date, float]]) -> dict[str, dict[str, Any]]:
    """Each symbol's return over the last 21 sessions of SPY's, with SPY's own over the same days."""
    spy = closes.get(BENCHMARK, {})
    days = sorted(spy)
    if len(days) <= MONTH:
        return {}
    first, last = days[-1 - MONTH], days[-1]
    found: dict[str, dict[str, Any]] = {}
    for symbol, series in closes.items():
        if first in series and last in series:
            found[symbol] = {"from": first.isoformat(), "to": last.isoformat(),
                             "return": series[last] / series[first] - 1,
                             "spy": spy[last] / spy[first] - 1}
    return found


def card(
    name: dict[str, Any], validated: bool | None, month: dict[str, Any] | None = None
) -> dict[str, Any]:
    """One name: why it screened, the plan and the stored evidence behind it."""
    evidence = [
        {k: c.get(k) for k in ("source_id", "metric", "value", "period_date", "available_at")}
        for c in name.get("citations") or []
    ]
    plan = name.get("plan")
    return {
        "symbol": str(name["ticker"]).upper(),
        "action": name.get("action"),
        "score": name.get("score"),
        "price": name.get("price"),
        "price_date": name.get("price_date"),
        "sector": name.get("sector"),
        "reason": name.get("reason"),
        "month": month,
        # A claim with no stored evidence behind it is shown as unverified, never as fact.
        "bull": name.get("bull_case"), "bear": name.get("bear_case"),
        "verified": bool(evidence),
        "evidence": evidence,
        "plan": None if not plan and name.get("stop_loss") is None else {
            "stop": (plan or {}).get("stop", name.get("stop_loss")),
            "target": name.get("target"),
            "buy_date": (plan or {}).get("buy_date"),
            "review_date": (plan or {}).get("review_date"),
            "exits": (plan or {}).get("exit_reasons") or [],
            "note": NOT_FORECAST,
        },
        "flags": flags(name, validated),
    }


def alerts(
    now: Week | None,
    before: Week | None,
    held: dict[str, float | None],
    levels: dict[str, Level],
    day: date,
) -> list[dict[str, str]]:
    """Conditions that hold right now; each shows once and goes when it clears."""
    found: list[dict[str, str]] = []
    if now is None or now.report.as_of is None:
        return [{"kind": "data gap", "symbol": "", "text": "No momentum report is saved yet."}]
    if day - now.report.as_of > STALE_REPORT:
        found.append({
            "kind": "data gap", "symbol": "",
            "text": f"The newest weekly report is from {now.report.as_of}; one was due since.",
        })
    late = [
        s for s, n in now.names.items()
        if n.get("data", {}).get("prices_latest")
        and now.report.as_of - date.fromisoformat(n["data"]["prices_latest"]) > STALE_PRICES
    ]
    if late:
        found.append({"kind": "data gap", "symbol": "",
                      "text": f"Old prices in the newest report for: {', '.join(sorted(late))}."})
    for symbol, price in sorted(held.items()):
        level = levels.get(symbol)
        if level and level.stop and price is not None:
            if price <= level.stop:
                found.append({"kind": "stop", "symbol": symbol,
                              "text": f"{symbol} is at or below its stop of {level.stop:,.2f}."})
            elif price <= level.stop * (1 + NEAR_STOP):
                found.append({"kind": "stop", "symbol": symbol,
                              "text": f"{symbol} is within 3% of its stop of {level.stop:,.2f}."})
        name = now.names.get(symbol)
        plan = (name or {}).get("plan")
        if plan and plan.get("review_date") and date.fromisoformat(plan["review_date"]) <= day:
            found.append({"kind": "review", "symbol": symbol,
                          "text": f"{symbol}: the review date {plan['review_date']} has come."})
        if before and label(before.names.get(symbol)) == "Buy" and label(name) != "Buy":
            why = (name or {}).get("reason") or "it is no longer on the shortlist"
            found.append({"kind": "thesis", "symbol": symbol,
                          "text": f"{symbol} went from Buy to {label(name) or 'off the list'}: {why}."})
    return found


def stop_risk(
    values: dict[str, float], prices: dict[str, float], quantity: dict[str, float], levels: dict[str, Level]
) -> dict[str, Any]:
    """What is lost if every holding is sold at its own stop: the amount, its share of everything
    held, and the holdings with no stop (which are not counted, so the figure is a floor)."""
    amount = 0.0
    missing = []
    for symbol, value in sorted(values.items()):
        level = levels.get(symbol)
        stop = level.stop if level else None
        if stop is None:
            missing.append(symbol)
            continue
        amount += max(0.0, quantity.get(symbol, 0.0) * (prices[symbol] - stop))
    total = sum(values.values())
    return {"amount": amount, "share": amount / total if total else 0.0,
            "limit": STOP_LOSS_LIMIT, "missing": missing}


def check(
    now: Week | None, values: dict[str, float], prices: dict[str, float],
    quantity: dict[str, float] | None = None, levels: dict[str, Level] | None = None,
) -> dict[str, Any]:
    """Each holding against the screen, then sector and position shares of what is not the index."""
    rows: list[dict[str, Any]] = []
    outside = sum(v for s, v in values.items() if s != BENCHMARK) or 0.0
    sectors: dict[str, float] = {}
    for symbol, value in sorted(values.items()):
        name = now.names.get(symbol) if now else None
        plan = (name or {}).get("plan") or {}
        validated = now.report.record.get("validated") if now and now.report.record else None
        index = symbol == BENCHMARK
        sector = "Index fund" if index else ((name or {}).get("sector") or "Not covered")
        sectors[sector] = sectors.get(sector, 0.0) + value
        rows.append({
            "symbol": symbol, "value": value, "price": prices.get(symbol),
            "covered": name is not None, "label": label(name),
            "score": (name or {}).get("score"),
            "stop": plan.get("stop"), "review_date": plan.get("review_date"),
            "flags": flags(name, validated) if name else [],
            "share": None if index or not outside else value / outside,
        })
    total = sum(values.values())
    notes = [
        f"{r['symbol']} is {r['share']:.0%} of what is held outside the index fund."
        for r in rows if r["share"] is not None and r["share"] > POSITION_LIMIT
    ]
    notes += [
        f"{s} is {v / outside:.0%} of what is held outside the index fund."
        for s, v in sorted(sectors.items())
        if outside and s not in ("Index fund", "Not covered") and v / outside > SECTOR_LIMIT
    ]
    risk = stop_risk(values, prices, quantity or {}, levels or {}) if quantity is not None else None
    if risk and risk["share"] > STOP_LOSS_LIMIT:
        notes.append(f"If every stop is hit you lose {risk['share']:.1%} of what you hold, "
                     f"above the {STOP_LOSS_LIMIT:.0%} limit.")
    return {
        "rows": rows, "total": total, "stop_risk": risk,
        "sectors": [{"sector": s, "value": v, "share": v / total if total else 0.0}
                    for s, v in sorted(sectors.items(), key=lambda kv: -kv[1])],
        "concentration": notes,
    }


def build_router() -> APIRouter:
    router = APIRouter(prefix="/api")

    @router.get("/review")
    async def review(request: Request, user: str = Depends(require_user)) -> dict[str, Any]:
        store = report_store(request)
        found = weeks(await run_in_threadpool(store.list_visible, user))
        now = found[0] if found else None
        before = found[1] if len(found) > 1 else None
        entries = await run_in_threadpool(store.paper_entries, user)
        splits = await _splits(request, {e.symbol for e in entries if e.symbol})
        account = replay(entries, splits, today())
        levels = await run_in_threadpool(store.paper_levels, user)
        prices: dict[str, float | None] = {}
        quantity: dict[str, float] = {}
        for symbol, lots in sorted(account.lots.items()):
            if held := sum(lot.quantity for lot in lots):
                quantity[symbol] = held
                prices[symbol] = await _price(request, symbol)
        values = {s: q * p for s, q in quantity.items() if (p := prices[s]) is not None}
        validated = now.report.record.get("validated") if now and now.report.record else None
        buys = [str(n["ticker"]).upper() for n in (now.names.values() if now else ())
                if label(n) == "Buy"]
        months: dict[str, dict[str, Any]] = {}
        service = request.app.state.prices
        if service is not None and buys:
            start = today() - timedelta(days=60)
            found_prices, _ = await service.load({s: start for s in {BENCHMARK, *buys}}, BENCHMARK)
            months = last_month({s: dict(p.series.closes) for s, p in found_prices.items()})
        return {
            "disclosure": RESEARCH_ONLY,
            "as_of": now.report.as_of.isoformat() if now and now.report.as_of else None,
            "validated": validated,
            "changes": changes(now, before) if now else None,
            "cards": [
                card(n, validated, months.get(str(n["ticker"]).upper())) for n in (now.names.values() if now else ())
                if label(n) == "Buy"
            ],
            "buys": sum(1 for n in (now.names.values() if now else ()) if label(n) == "Buy"),
            "alerts": alerts(now, before, prices, levels, today()),
            "holdings": check(now, values, {s: p for s, p in prices.items() if p is not None},
                              quantity, levels),
        }

    return router
