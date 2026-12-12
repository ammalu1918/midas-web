"""An index core and a capped momentum part, in the paper portfolio. Pretend trades, no orders.

The core is SPY. The momentum part follows the latest saved momentum report: an equal slot for
each place on its shortlist, and a slot with no Buy stays in cash. Nothing happens by itself: the
page shows the trades, and they are recorded when the person asks.
"""

import math
from dataclasses import dataclass
from datetime import date, time, timedelta
from typing import Any

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from midas_web.core.api import api_error, require_user, require_user_csrf
from midas_web.core.store import SavedReport
from midas_web.reporting.performance import BENCHMARK
from midas_web.reporting.reports import report_store
from midas_web.trading import auto
from midas_web.trading.ledger import Entry, Refused, replay
from midas_web.trading.paper import MAX_ENTRIES, _act, _price, _splits, today

DEFAULT_ACTIVE = 20.0  # percent
MAX_ACTIVE = 50.0
STALE = timedelta(days=10)  # an older momentum report is not traded on
SMALL = 0.01  # of the total: a difference under this, or under $50, is left alone
SMALL_DOLLARS = 50.0
_NEW = 2**62  # sorts last on its day until the database numbers it
# Eastern. Outside these hours the latest price can be an earlier day's: no trading on it.
FIRST_PRICE, CLOSE = time(9, 45), time(16)


@dataclass(frozen=True)
class Picks:
    as_of: date
    slots: int
    symbols: list[str]


class ApplyRequest(BaseModel):
    active: float = Field(ge=0, le=MAX_ACTIVE, allow_inf_nan=False)


def picks(reports: list[SavedReport]) -> Picks | None:
    """The Buys of the newest momentum report; the widest shortlist when a day has several."""
    found = [
        r for r in reports
        if r.kind == "weekly" and r.mode == "momentum" and r.record and r.as_of and r.shortlist
    ]
    if not found:
        return None
    report = max(found, key=lambda r: (r.as_of, r.shortlist, r.completed_at))
    assert report.record is not None and report.as_of is not None and report.shortlist
    buys = [n["ticker"].upper() for n in report.record["names"] if n["action"] == "Buy"]
    return Picks(report.as_of, report.shortlist, buys[: report.shortlist])


def _floor(quantity: float) -> float:
    return math.floor(quantity * 1000) / 1000


def trades(
    cash: float,
    held: dict[str, float],
    prices: dict[str, float],
    chosen: Picks,
    active: float,
) -> tuple[float, list[dict[str, Any]]]:
    """The total, and each symbol's value now, target value and trade; sales first."""
    total = cash + sum(quantity * prices[s] for s, quantity in held.items())
    slot = total * active / 100 / chosen.slots
    wanted = {BENCHMARK: ("core", total * (100 - active) / 100)}
    wanted |= {s: ("momentum", slot) for s in chosen.symbols if s != BENCHMARK}
    wanted |= {s: ("off the list", 0.0) for s in held if s not in wanted}
    rows: list[dict[str, Any]] = []
    for symbol, (part, target) in wanted.items():
        quantity, price = held.get(symbol, 0.0), prices[symbol]
        value = quantity * price
        gap = target - value
        action, amount = None, 0.0
        if quantity and not target:
            action, amount = "sell", quantity  # all of it, however small
        elif abs(gap) >= max(SMALL_DOLLARS, SMALL * total):
            action = "buy" if gap > 0 else "sell"
            amount = _floor(abs(gap) / price)
        rows.append({
            "symbol": symbol, "part": part, "price": price, "value": value, "target": target,
            "action": action if amount else None, "quantity": amount,
        })
    # Rounding down never spends more than the sales bring in, but a left-alone holding that is
    # over its target does not free its cash: trim the buys to what there is.
    spendable = cash + sum(r["quantity"] * r["price"] for r in rows if r["action"] == "sell")
    buying = sum(r["quantity"] * r["price"] for r in rows if r["action"] == "buy")
    if buying > spendable:
        for row in rows:
            if row["action"] == "buy":
                row["quantity"] = _floor(row["quantity"] * spendable / buying)
                row["action"] = "buy" if row["quantity"] else None
    rows.sort(key=lambda r: (r["action"] != "sell", r["part"] != "core", r["symbol"]))
    return total, rows


async def _plan(request: Request, user: str, active: float) -> dict[str, Any]:
    await _act(request, user)
    store = report_store(request)
    chosen = picks(await run_in_threadpool(store.list_visible, user))
    body: dict[str, Any] = {
        "active": active, "as_of": None, "stale": False, "total": None, "rows": [], "left_alone": [],
    }
    if chosen is None:
        return body
    body["as_of"] = chosen.as_of.isoformat()
    body["stale"] = today() - chosen.as_of > STALE
    entries = await run_in_threadpool(store.paper_entries, user)
    splits = await _splits(request, {e.symbol for e in entries if e.symbol})
    account = replay(entries, splits, today())
    # A holding an auto trade is working on is not this plan's to sell.
    busy = {
        t.symbol for t in await run_in_threadpool(store.auto_trades, user)
        if t.status in ("waiting", "bought")
    }
    held = {
        s: sum(lot.quantity for lot in lots)
        for s, lots in account.lots.items() if lots and s not in busy
    }
    chosen = Picks(chosen.as_of, chosen.slots, [s for s in chosen.symbols if s not in busy])
    prices: dict[str, float] = {}
    for symbol in sorted({BENCHMARK, *held, *chosen.symbols}):
        price = await _price(request, symbol)
        if price is None:
            raise api_error(503, "UNAVAILABLE", f"No price could be had for {symbol}. Try again.")
        prices[symbol] = price
    body["total"], body["rows"] = trades(account.cash, held, prices, chosen, active)
    body["left_alone"] = sorted(busy)
    return body


def build_router() -> APIRouter:
    router = APIRouter(prefix="/api/plan")

    @router.get("")
    async def read(
        request: Request,
        active: float = Query(DEFAULT_ACTIVE, ge=0, le=MAX_ACTIVE),
        user: str = Depends(require_user),
    ) -> dict[str, Any]:
        return await _plan(request, user, active)

    @router.post("/apply", status_code=204)
    async def apply(
        body: ApplyRequest, request: Request, user: str = Depends(require_user_csrf)
    ) -> None:
        """Record the plan's trades at the latest prices, all of them or none."""
        now = auto.eastern(auto.now())
        if now.weekday() >= 5 or not FIRST_PRICE <= now.time() < CLOSE:
            raise api_error(
                409, "REFUSED", "Record these while the market is open, 9:45 AM to 4 PM Eastern."
            )
        plan = await _plan(request, user, body.active)
        if plan["as_of"] is None or plan["stale"]:
            raise api_error(409, "REFUSED", "Run a new momentum report first.")
        new = [
            Entry(_NEW + i, row["action"], today(), row["symbol"], row["quantity"], row["price"],
                  f"plan: {row['part']}")
            for i, row in enumerate(r for r in plan["rows"] if r["action"])
        ]
        if not new:
            return
        store = report_store(request)
        held = await run_in_threadpool(store.paper_entries, user)
        symbols = {e.symbol for e in (*held, *new) if e.symbol}
        splits = await _splits(request, symbols)

        def check(entries: Any) -> None:
            if len(entries) > MAX_ENTRIES:
                raise Refused(f"A portfolio holds at most {MAX_ENTRIES} entries.")
            replay(entries, splits, today())

        try:
            await run_in_threadpool(store.add_paper, user, new, check)
        except Refused as why:
            raise api_error(409, "REFUSED", str(why)) from None

    return router
