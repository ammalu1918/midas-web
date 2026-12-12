"""Endpoints for a person's own pretend portfolio. No orders, and only its owner sees it."""

from collections.abc import Callable, Sequence
from datetime import UTC, date, datetime, timedelta
from typing import Any, Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from midas_web.core.api import api_error, require_user, require_user_csrf
from midas_web.market.market import MarketService
from midas_web.market.prices import PriceService
from midas_web.reporting.decisions import TICKER
from midas_web.reporting.performance import BENCHMARK
from midas_web.reporting.reports import report_store
from midas_web.trading import auto
from midas_web.trading.ledger import (
    CASH_KINDS,
    AutoTrade,
    Entry,
    Level,
    Refused,
    replay,
)

MAX_ENTRIES = 500
EARLIEST = timedelta(days=5 * 365)
_MARKET = ZoneInfo("America/New_York")


def today() -> date:
    return datetime.now(UTC).astimezone(_MARKET).date()


class EntryRequest(BaseModel):
    kind: Literal["deposit", "withdraw", "buy", "sell"]
    day: date
    symbol: str | None = None
    quantity: float = Field(gt=0, le=1e9, allow_inf_nan=False)
    price: float = Field(default=1.0, gt=0, le=1e7, allow_inf_nan=False)


class AutoRequest(BaseModel):
    """One plan as the Day plan page shows it; times without a zone are Eastern."""

    ticker: str
    day: date
    rule: str = Field(min_length=1, max_length=40)
    entry_low: float = Field(gt=0, le=1e7, allow_inf_nan=False)
    entry_high: float = Field(gt=0, le=1e7, allow_inf_nan=False)
    stop: float = Field(gt=0, le=1e7, allow_inf_nan=False)
    target: float = Field(gt=0, le=1e7, allow_inf_nan=False)
    shares: int = Field(gt=0, le=1_000_000)
    valid_from: datetime
    valid_until: datetime
    time_exit: datetime


class LevelRequest(BaseModel):
    stop: float | None = Field(default=None, gt=0, le=1e7, allow_inf_nan=False)
    target: float | None = Field(default=None, gt=0, le=1e7, allow_inf_nan=False)


def _entry(body: EntryRequest, entry_id: int) -> Entry:
    if body.day > today() or body.day < today() - EARLIEST:
        raise api_error(422, "VALIDATION_ERROR", "Use a date in the last five years, not later.")
    if body.kind in CASH_KINDS:
        return Entry(entry_id, body.kind, body.day, None, round(body.quantity, 2), 1.0)
    symbol = (body.symbol or "").strip().upper()
    if not TICKER.fullmatch(symbol):
        raise api_error(422, "VALIDATION_ERROR", "Invalid ticker symbol.")
    return Entry(entry_id, body.kind, body.day, symbol, round(body.quantity, 6), body.price)


async def _splits(request: Request, symbols: set[str]) -> dict[str, list[tuple[date, float]]]:
    market: MarketService | None = request.app.state.market
    found: dict[str, list[tuple[date, float]]] = {}
    for symbol in sorted(symbols):
        splits = [] if market is None else await market.splits(symbol)
        if splits is None:
            raise api_error(503, "UNAVAILABLE", "Stock splits could not be checked. Try again.")
        found[symbol] = splits
    return found


def _holds(
    splits: dict[str, list[tuple[date, float]]],
) -> Callable[[Sequence[Entry]], None]:
    def check(entries: Sequence[Entry]) -> None:
        replay(entries, splits, today())

    return check


async def _act(request: Request, user: str) -> None:
    """Record what stops, targets and auto trades have done since they were last looked at."""
    market: MarketService | None = request.app.state.market
    if market is not None:
        await auto.act(report_store(request), market, user)


async def _change(request: Request, user: str, entry_id: int | None, new: Entry | None) -> None:
    """Add (no id), replace or delete (no new entry), only if the whole history still holds."""
    await _act(request, user)  # what had already happened comes first
    store = report_store(request)
    held = await run_in_threadpool(store.paper_entries, user)
    symbols = {e.symbol for e in (*held, new) if e is not None and e.symbol}
    splits = await _splits(request, symbols)

    def check(entries: Sequence[Entry]) -> None:
        if len(entries) > MAX_ENTRIES:
            raise Refused(f"A portfolio holds at most {MAX_ENTRIES} entries.")
        replay(entries, splits, today())

    try:
        found = await run_in_threadpool(store.change_paper, user, entry_id, new, check)
    except Refused as why:
        raise api_error(409, "REFUSED", str(why)) from None
    if not found:
        raise api_error(404, "NOT_FOUND", "No such entry.")


async def _price(request: Request, symbol: str) -> float | None:
    """The latest delayed price, else the last close."""
    market: MarketService | None = request.app.state.market
    if market is not None and (quote := await market.latest(symbol)):
        return float(quote["price"])
    closes = await _closes(request, symbol, today() - timedelta(days=14))
    return closes[max(closes)] if closes else None


async def _closes(request: Request, symbol: str, start: date) -> dict[date, float]:
    service: PriceService | None = request.app.state.prices
    if service is None:
        return {}
    found, _ = await service.load({symbol: start}, symbol)
    return dict(found[symbol].series.closes) if symbol in found else {}


async def _same_in_spy(request: Request, entries: Sequence[Entry]) -> float | None:
    """What the deposits and withdrawals would be worth had each been SPY on its day."""
    moves = [e for e in entries if e.kind in CASH_KINDS]
    if not moves:
        return None
    closes = await _closes(request, BENCHMARK, min(e.day for e in moves) - timedelta(days=14))
    now = await _price(request, BENCHMARK)
    if now is None:
        return None
    units = 0.0
    for move in moves:
        on = [d for d in closes if d <= move.day]
        # Money moved today, or since the last close, is priced at the latest price.
        price = now if move.day >= today() or not on else closes[max(on)]
        units += (1 if move.kind == "deposit" else -1) * move.quantity / price
    return units * now


def build_router() -> APIRouter:
    router = APIRouter(prefix="/api/paper")

    @router.get("")
    async def read(request: Request, user: str = Depends(require_user)) -> dict[str, Any]:
        await _act(request, user)
        entries = await run_in_threadpool(report_store(request).paper_entries, user)
        levels = await run_in_threadpool(report_store(request).paper_levels, user)
        splits = await _splits(request, {e.symbol for e in entries if e.symbol})
        account = replay(entries, splits, today())
        for symbol in levels:
            if not account.lots.get(symbol):
                await run_in_threadpool(report_store(request).set_paper_level, user, symbol, None)
        holdings = []
        total: float | None = account.cash
        for symbol, lots in sorted(account.lots.items()):
            quantity = sum(lot.quantity for lot in lots)
            if not lots:
                continue
            cost = sum(lot.quantity * lot.unit_cost for lot in lots)
            price = await _price(request, symbol)
            value = None if price is None else quantity * price
            # No total while any holding has no price.
            total = None if total is None or value is None else total + value
            holdings.append({
                "symbol": symbol, "quantity": quantity, "cost": cost, "price": price,
                "value": value, "gain": None if value is None else value - cost,
                "stop": levels[symbol].stop if symbol in levels else None,
                "target": levels[symbol].target if symbol in levels else None,
            })
        return {
            "cash": account.cash,
            "deposited": sum(e.quantity * (1 if e.kind == "deposit" else -1)
                             for e in entries if e.kind in CASH_KINDS),
            "value": total,
            "spy_value": await _same_in_spy(request, entries),
            "holdings": holdings,
            "sales": [{**s, "bought": s["bought"].isoformat(), "sold": s["sold"].isoformat()}
                      for s in account.sales[::-1]],
            "entries": [
                {"id": e.id, "kind": e.kind, "day": e.day.isoformat(), "symbol": e.symbol,
                 "quantity": e.quantity, "price": e.price, "note": e.note}
                for e in sorted(entries, key=lambda e: (e.day, e.id), reverse=True)
            ],
        }

    @router.put("/levels/{symbol}", status_code=204)
    async def set_level(
        symbol: str, body: LevelRequest, request: Request,
        user: str = Depends(require_user_csrf),
    ) -> None:
        """Set, change or (with neither price) remove a holding's stop loss and target."""
        if not TICKER.fullmatch(symbol):
            raise api_error(422, "VALIDATION_ERROR", "Invalid ticker symbol.")
        symbol = symbol.upper()
        await _act(request, user)
        store = report_store(request)
        if body.stop is None and body.target is None:
            await run_in_threadpool(store.set_paper_level, user, symbol, None)
            return
        entries = await run_in_threadpool(store.paper_entries, user)
        account = replay(entries, await _splits(request, {e.symbol for e in entries if e.symbol}),
                         today())
        if not account.lots.get(symbol):
            raise api_error(409, "REFUSED", f"You hold no {symbol}.")
        price = await _price(request, symbol)
        if price is None:
            raise api_error(503, "UNAVAILABLE", "The latest price could not be had. Try again.")
        if body.stop is not None and body.stop >= price:
            raise api_error(409, "REFUSED", f"A stop loss must be below the price, ${price:,.2f}.")
        if body.target is not None and body.target <= price:
            raise api_error(409, "REFUSED", f"A target must be above the price, ${price:,.2f}.")
        seen = auto.now() - auto.DELAY
        level = Level(body.stop, body.target, auto.eastern(seen).date(), seen)
        await run_in_threadpool(store.set_paper_level, user, symbol, level)

    @router.get("/auto")
    async def autos(request: Request, user: str = Depends(require_user)) -> dict[str, Any]:
        await _act(request, user)
        trades = await run_in_threadpool(report_store(request).auto_trades, user)
        return {"trades": [
            {"id": t.id, "symbol": t.symbol, "day": t.day.isoformat(), "rule": t.rule,
             "status": t.status, "note": t.note}
            for t in trades
        ]}

    @router.post("/auto", status_code=204)
    async def arm(
        body: AutoRequest, request: Request, user: str = Depends(require_user_csrf)
    ) -> None:
        """Buy and sell this plan of today by itself, on prices not yet shown."""
        if request.app.state.market is None:
            raise api_error(503, "UNAVAILABLE", "No price source is set up.")
        symbol = body.ticker.strip().upper()
        if not TICKER.fullmatch(symbol):
            raise api_error(422, "VALIDATION_ERROR", "Invalid ticker symbol.")
        armed = auto.now() - auto.DELAY
        start, until, leave = (
            auto.eastern(t) for t in (body.valid_from, body.valid_until, body.time_exit)
        )
        if not (body.stop < body.entry_low <= body.entry_high < body.target):
            raise api_error(422, "VALIDATION_ERROR", "The stop, entry and target are out of order.")
        if not (body.day == start.date() == until.date() == leave.date() and start < leave):
            raise api_error(422, "VALIDATION_ERROR", "The plan's times are not of its day.")
        if body.day != today() or until <= armed:
            raise api_error(409, "REFUSED", "This plan can no longer be bought.")
        await _act(request, user)
        store = report_store(request)
        entries = await run_in_threadpool(store.paper_entries, user)
        splits = await _splits(request, {e.symbol for e in entries if e.symbol})
        if replay(entries, splits, today()).lots.get(symbol):
            raise api_error(409, "REFUSED", f"You already hold {symbol}.")
        trade = AutoTrade(
            0, symbol, body.day, body.rule, body.entry_low, body.entry_high, body.stop,
            body.target, body.shares, start, until, leave, armed,
        )
        if not await run_in_threadpool(store.add_auto, user, trade):
            raise api_error(409, "REFUSED", f"{symbol} already has auto trade on.")

    @router.delete("/auto/{trade_id}", status_code=204)
    async def disarm(
        trade_id: int, request: Request, user: str = Depends(require_user_csrf)
    ) -> None:
        """Stop acting on a plan. Shares already bought stay, to be sold by hand."""
        await _act(request, user)
        store = report_store(request)
        if not await run_in_threadpool(
            store.end_auto, user, trade_id, ("waiting", "bought"), "cancelled", "Turned off"
        ):
            raise api_error(409, "REFUSED", "This auto trade is no longer open.")

    @router.get("/quote/{symbol}")
    async def quote(
        symbol: str, request: Request, user: str = Depends(require_user)
    ) -> dict[str, Any]:
        if not TICKER.fullmatch(symbol):
            raise api_error(422, "VALIDATION_ERROR", "Invalid ticker symbol.")
        return {"price": await _price(request, symbol.upper())}

    @router.post("/entries", status_code=204)
    async def add(
        body: EntryRequest, request: Request, user: str = Depends(require_user_csrf)
    ) -> None:
        entry = _entry(body, 2**62)  # last on its day until the database numbers it
        priced = request.app.state.prices is not None  # without a key there is nothing to ask
        if priced and entry.symbol and await _price(request, entry.symbol) is None:
            raise api_error(422, "VALIDATION_ERROR", f"No price found for {entry.symbol}.")
        await _change(request, user, None, entry)

    @router.put("/entries/{entry_id}", status_code=204)
    async def edit(
        entry_id: int, body: EntryRequest, request: Request,
        user: str = Depends(require_user_csrf),
    ) -> None:
        await _change(request, user, entry_id, _entry(body, entry_id))

    @router.delete("/entries/{entry_id}", status_code=204)
    async def remove(
        entry_id: int, request: Request, user: str = Depends(require_user_csrf)
    ) -> None:
        await _change(request, user, entry_id, None)

    return router
