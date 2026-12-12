"""Pretend trades the app records by itself: stops and targets, and day plans switched to auto.

Prices are 1-minute bars, about 15 minutes late. A trade is dated and priced as it happened, but
nothing acts on a price older than what the app could show when it was asked to. No orders.
"""

import asyncio
import logging
from collections.abc import Callable, Sequence
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from starlette.concurrency import run_in_threadpool

from midas_web.core.store import ReportStore
from midas_web.market.market import MarketService
from midas_web.trading.ledger import (
    AutoTrade,
    Bar,
    Entry,
    Refused,
    close_of,
    entry_fill,
    exit_fill,
    reached,
    replay,
)

log = logging.getLogger(__name__)

DELAY = timedelta(minutes=15)
LATE = timedelta(minutes=5)  # how much later than DELAY a minute may still arrive
EVERY_SECONDS = 60.0
CHUNK = timedelta(days=30)  # of a level's unseen prices, asked for at once
_NEW = 2**62  # sorts last on its day until the database numbers it
_MARKET = ZoneInfo("America/New_York")
_MINUTE = timedelta(minutes=1)


def now() -> datetime:
    return datetime.now(UTC)


def eastern(moment: datetime) -> datetime:
    """A time without a zone is Eastern."""
    if moment.tzinfo is None:
        return moment.replace(tzinfo=_MARKET)
    return moment.astimezone(_MARKET)


async def _bars(
    market: MarketService, symbol: str, start: date, end: date, shown: datetime
) -> list[Bar] | None:
    """Whole minutes only: one still running may yet reach lower or higher."""
    bars = await market.minute_bars(symbol, start, end)
    return None if bars is None else [b for b in bars if b.start + _MINUTE <= shown]


async def _splits(
    market: MarketService, entries: Sequence[Entry], symbol: str
) -> dict[str, list[tuple[date, float]]] | None:
    found = {}
    for name in sorted({symbol, *(e.symbol for e in entries if e.symbol)}):
        splits = await market.splits(name)
        if splits is None:
            return None
        found[name] = splits
    return found


def _holds(splits: dict[str, list[tuple[date, float]]]) -> Callable[[Sequence[Entry]], None]:
    def check(entries: Sequence[Entry]) -> None:
        replay(entries, splits, eastern(now()).date())

    return check


async def _level(store: ReportStore, market: MarketService, owner: str, symbol: str) -> None:
    level = (await run_in_threadpool(store.paper_levels, owner)).get(symbol)
    if level is None:
        return
    shown = now() - DELAY
    first, latest = eastern(level.seen).date(), eastern(shown).date()
    end = min(latest, first + CHUNK)
    bars = await _bars(market, symbol, first, end, shown)
    entries = await run_in_threadpool(store.paper_entries, owner)
    splits = await _splits(market, entries, symbol)
    if bars is None or splits is None:  # the level stays, to be looked at again
        return
    found = reached(level, bars, splits[symbol])
    if found is None:
        unseen = [b for b in bars if b.start >= level.seen]
        if unseen:
            seen = unseen[-1].start + _MINUTE
        elif end < latest:
            seen = datetime.combine(end + timedelta(days=1), time(), _MARKET)
        else:
            return
        await run_in_threadpool(store.advance_level, owner, symbol, level, seen)
        return
    bar, price, why = found
    day = bar.start.date()
    held = replay([e for e in entries if e.day <= day], splits, day).lots.get(symbol, [])
    quantity = sum(lot.quantity for lot in held)
    if quantity <= 0:
        return
    sale = Entry(_NEW, "sell", day, symbol, quantity, price, why)
    try:
        await run_in_threadpool(store.sell_at_level, owner, level, sale, _holds(splits))
    except Refused:  # later entries already dispose of these shares
        await run_in_threadpool(store.set_paper_level, owner, symbol, None)


async def _trade(store: ReportStore, market: MarketService, owner: str, trade: AutoTrade) -> None:
    shown = now() - DELAY
    bars = await _bars(market, trade.symbol, trade.day, trade.day, shown)
    entries = await run_in_threadpool(store.paper_entries, owner)
    splits = await _splits(market, entries, trade.symbol)
    if bars is None or splits is None:
        return

    async def end(status: str, note: str) -> None:
        await run_in_threadpool(store.end_auto, owner, trade.id, (trade.status,), status, note)

    if trade.status == "waiting":
        filled = entry_fill(trade, bars)
        if filled is None:
            if shown >= trade.valid_until + LATE:
                await end("missed", "The price did not reach the entry in time")
            return
        bar, price = filled
        if replay(entries, splits, trade.day).lots.get(trade.symbol):
            await end("refused", f"You already held {trade.symbol}")
            return
        clock = f"{bar.start:%H:%M}"
        buy = Entry(_NEW, "buy", trade.day, trade.symbol, trade.shares, price,
                    f"auto: {trade.rule} {clock}")
        note = f"Bought {trade.shares} at ${price:,.2f} at {clock}"
        try:
            await run_in_threadpool(
                store.trade_auto, owner, trade.id, buy, bar.start, _holds(splits), note
            )
        except Refused as refused:
            await end("refused", str(refused))
            return
        stored = await run_in_threadpool(store.auto_trades, owner)
        trade = next(t for t in stored if t.id == trade.id)
        if trade.status != "bought":
            return
        entries = await run_in_threadpool(store.paper_entries, owner)

    lots = replay(entries, splits, eastern(now()).date()).lots.get(trade.symbol, [])
    quantity = sum(lot.quantity for lot in lots if lot.entry == trade.buy_id)
    if quantity <= 0:
        await end("closed", f"{trade.note}; you sold it")
        return
    found = exit_fill(trade, bars)
    if found is None:
        # The app saw no minute at or after the time exit: sell at the day's last price.
        if not bars or shown < close_of(trade.day) + LATE:
            return
        found = bars[-1], bars[-1].close, "end of day"
    bar, price, why = found
    clock = f"{bar.start:%H:%M}"
    sale = Entry(_NEW, "sell", trade.day, trade.symbol, quantity, price, f"auto: {why} {clock}")
    note = f"{trade.note}; sold at ${price:,.2f} at {clock} ({why})"
    try:
        await run_in_threadpool(
            store.trade_auto, owner, trade.id, sale, None, _holds(splits), note
        )
    except Refused:
        await end("closed", f"{trade.note}; you sold it")


async def act(store: ReportStore, market: MarketService, owner: str) -> None:
    """Everything of this owner's that new prices settle."""
    for symbol in sorted(await run_in_threadpool(store.paper_levels, owner)):
        await _level(store, market, owner, symbol)
    for trade in reversed(await run_in_threadpool(store.auto_trades, owner)):  # oldest first
        if trade.status in ("waiting", "bought"):
            await _trade(store, market, owner, trade)


def _trading_hours(moment: datetime) -> bool:
    local = eastern(moment)
    return local.weekday() < 5 and time(9, 30) <= local.time() <= time(16, 45)


async def run(store: ReportStore, market: MarketService) -> None:
    """Once at start, to catch up, then every minute while the market's prices are arriving."""
    first = True
    while True:
        if first or _trading_hours(now()):
            try:
                for owner in await run_in_threadpool(store.paper_owners):
                    await act(store, market, owner)
            except Exception as exc:  # noqa: BLE001 - the next minute tries again
                log.warning("Automatic trades could not be run: %s", type(exc).__name__)
        first = False
        await asyncio.sleep(EVERY_SECONDS)
