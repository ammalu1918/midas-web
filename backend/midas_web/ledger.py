"""A person's own pretend trades: the replay, oldest shares sold first. Pure calculation."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any

CASH_KINDS = ("deposit", "withdraw")
WASH = timedelta(days=30)
_DUST = 1e-6  # shares
_CENT = 0.005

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
class Level:
    """Prices at which all of a holding is sold, on closes from ``since`` on."""

    stop: float | None
    target: float | None
    since: date


def reached(
    level: Level, closes: Mapping[date, float], splits: Sequence[tuple[date, float]]
) -> tuple[date, float, str] | None:
    """The first close that reaches a level: (day, price as traded then, which). The closes are
    split-adjusted to now; the levels are in the shares of the day they were set."""

    def factor(after: date) -> float:
        total = 1.0
        for ex_date, ratio in splits:
            if ex_date > after:
                total *= ratio
        return total

    basis = factor(level.since)
    for day in sorted(closes):
        if day < level.since:
            continue
        close = closes[day]
        price = round(close * factor(day), 4)
        if level.stop is not None and close <= level.stop / basis:
            return day, price, "stop loss"
        if level.target is not None and close >= level.target / basis:
            return day, price, "target"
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
