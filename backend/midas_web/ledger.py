"""A person's own pretend trades: the replay, oldest shares sold first. Pure calculation."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

CASH_KINDS = ("deposit", "withdraw")
WASH = timedelta(days=30)
_DUST = 1e-6  # shares
_CENT = 0.005
_MARKET = ZoneInfo("America/New_York")
_MINUTE = timedelta(minutes=1)

Splits = Mapping[str, Sequence[tuple[date, float]]]


@dataclass(frozen=True)
class Entry:
    id: int
    kind: str  # deposit, withdraw, buy or sell
    day: date
    symbol: str | None
    quantity: float  # shares; for cash, the amount
    price: float  # per share; for cash, 1
    note: str = ""  # why the app made it: "stop loss" or "target"


class Refused(Exception):
    """The entries would spend money or sell shares that were not there."""


@dataclass(frozen=True)
class Bar:
    """One regular-session minute as traded; ``start`` is Eastern time."""

    start: datetime
    open: float
    high: float
    low: float
    close: float


def close_of(day: date) -> datetime:
    """The end of the day's regular session: 1 PM the day after Thanksgiving and on July 3 and
    December 24, else 4 PM. Days the market is shut have no bars, so they need no care here."""
    first = date(day.year, 11, 1)
    after_thanksgiving = first + timedelta(days=(3 - first.weekday()) % 7 + 22)
    early = (day.month, day.day) in ((7, 3), (12, 24)) or day == after_thanksgiving
    return datetime.combine(day, time(13 if early else 16), _MARKET)


@dataclass(frozen=True)
class Level:
    """Prices at which all of a holding is sold."""

    stop: float | None
    target: float | None
    since: date  # the day it was set: its prices are in that day's shares
    seen: datetime  # bars that start before this have been looked at, or came before it


def _crossed(bar: Bar, stop: float | None, target: float | None) -> tuple[float, str] | None:
    """The price and reason of a sale in this minute. A minute that opens past a level fills at
    the open; one that touches both counts as the stop."""
    if stop is not None and bar.low <= stop:
        return min(bar.open, stop), "stop loss"
    if target is not None and bar.high >= target:
        return max(bar.open, target), "target"
    return None


def reached(
    level: Level, bars: Sequence[Bar], splits: Sequence[tuple[date, float]]
) -> tuple[Bar, float, str] | None:
    """The first minute not yet looked at that reaches a level: (bar, price, which)."""
    for bar in bars:
        if bar.start < level.seen:
            continue
        factor = 1.0
        for ex_date, ratio in splits:
            if level.since < ex_date <= bar.start.date():
                factor *= ratio
        stop = None if level.stop is None else level.stop / factor
        target = None if level.target is None else level.target / factor
        if found := _crossed(bar, stop, target):
            return bar, round(found[0], 4), found[1]
    return None


@dataclass(frozen=True)
class AutoTrade:
    """A day plan the app buys and sells by itself, in pretend money."""

    id: int
    symbol: str
    day: date
    rule: str
    entry_low: float
    entry_high: float
    stop: float
    target: float
    shares: int
    valid_from: datetime
    valid_until: datetime
    time_exit: datetime
    armed: datetime  # no price from before this is traded on
    status: str = "waiting"  # waiting, bought, closed, missed, refused or cancelled
    note: str = ""
    buy_id: int | None = None
    bought_at: datetime | None = None


def entry_fill(trade: AutoTrade, bars: Sequence[Bar]) -> tuple[Bar, float] | None:
    """The first minute inside the plan's window that trades in the entry zone, and the price."""
    start = max(trade.valid_from, trade.armed)
    for bar in bars:
        if bar.start < start or bar.start >= trade.valid_until:
            continue
        if bar.low <= trade.entry_high and bar.high >= trade.entry_low:
            return bar, round(min(max(bar.open, trade.entry_low), trade.entry_high), 4)
    return None


def exit_fill(trade: AutoTrade, bars: Sequence[Bar]) -> tuple[Bar, float, str] | None:
    """The stop, target or time exit after the buy, whichever comes first."""
    assert trade.bought_at is not None
    for bar in bars:
        if bar.start < trade.bought_at:
            continue
        if bar.start == trade.bought_at:
            # The order of prices within the buying minute is unknown: only the bad case counts.
            if bar.low <= trade.stop:
                return bar, trade.stop, "stop loss"
            continue
        if bar.start >= trade.time_exit:
            return bar, bar.open, "time exit"
        if found := _crossed(bar, trade.stop, trade.target):
            return bar, round(found[0], 4), found[1]
    return None


@dataclass
class Lot:
    entry: int
    bought: date
    quantity: float
    unit_cost: float


@dataclass
class Account:
    cash: float = 0.0
    lots: dict[str, list[Lot]] = field(default_factory=dict)
    sales: list[dict[str, Any]] = field(default_factory=list)


def _year_after(day: date) -> date:
    try:
        return day.replace(year=day.year + 1)
    except ValueError:  # 29 February
        return day.replace(year=day.year + 1, day=28)


def replay(entries: Sequence[Entry], splits: Splits, today: date) -> Account:
    account = Account()
    applied: dict[str, date] = {}

    def split(symbol: str, until: date) -> None:
        since = applied.get(symbol, date.min)
        for ex_date, ratio in sorted(splits.get(symbol, ())):
            if since < ex_date <= until:
                for lot in account.lots.get(symbol, []):
                    if lot.bought < ex_date:
                        lot.quantity *= ratio
                        lot.unit_cost /= ratio
        applied[symbol] = max(since, until)

    for e in sorted(entries, key=lambda e: (e.day, e.id)):
        amount = e.quantity * e.price
        if e.kind == "deposit":
            account.cash += amount
            continue
        if e.kind == "withdraw" or e.kind == "buy":
            if amount > account.cash + _CENT:
                raise Refused(
                    f"Not enough cash on {e.day}: ${account.cash:,.2f} there, ${amount:,.2f} needed."
                )
            account.cash -= amount
            if e.kind == "withdraw":
                continue
        assert e.symbol is not None
        split(e.symbol, e.day)
        lots = account.lots.setdefault(e.symbol, [])
        if e.kind == "buy":
            lots.append(Lot(e.id, e.day, e.quantity, e.price))
            continue
        owned = sum(lot.quantity for lot in lots)
        if e.quantity > owned + _DUST:
            raise Refused(f"Only {owned:g} shares of {e.symbol} were held on {e.day}.")
        account.cash += amount
        left, used = e.quantity, set()
        made: list[dict[str, Any]] = []
        while left > _DUST:
            lot = lots[0]
            taken = min(left, lot.quantity)
            used.add(lot.entry)
            made.append({
                "symbol": e.symbol, "quantity": taken, "bought": lot.bought, "sold": e.day,
                "proceeds": taken * e.price, "cost": taken * lot.unit_cost,
                "gain": taken * (e.price - lot.unit_cost),
                "long_term": e.day > _year_after(lot.bought), "wash": False,
            })
            lot.quantity -= taken
            left -= taken
            if lot.quantity <= _DUST:
                lots.pop(0)
        # Bought again within 30 days either side, other than the shares being sold.
        again = any(
            o.kind == "buy" and o.symbol == e.symbol and o.id not in used
            and abs(o.day - e.day) <= WASH
            for o in entries
        )
        for sale in made:
            sale["wash"] = again and sale["gain"] < 0
        account.sales += made
    for symbol in account.lots:
        split(symbol, today)
    return account
