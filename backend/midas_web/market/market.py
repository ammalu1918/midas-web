"""Index proxies and the day's biggest movers, from Polygon snapshots.

The plan in use has no index data, so each index is shown through an ETF that tracks it. Nothing
here feeds a report or a pick. Results are kept in memory and asked for only when a page needs them.
"""

import asyncio
import logging
import math
from collections.abc import Callable
from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from urllib.parse import parse_qs, urlsplit
from zoneinfo import ZoneInfo

import httpx
from fastapi import APIRouter, Depends, Request

from midas_web.core.api import require_user
from midas_web.trading.ledger import Bar, close_of

log = logging.getLogger(__name__)

POLYGON_URL = "https://api.polygon.io"
TIMEOUT_SECONDS = 30.0
# Just under the page's 15 minutes, so each of its refreshes gets new data.
MAX_AGE = timedelta(minutes=14)
RETRY_AFTER = timedelta(seconds=60)
BARS_MAX_AGE = timedelta(seconds=50)
QUOTES_MAX_AGE = timedelta(seconds=55)
STOCKS_MAX_AGE = timedelta(hours=24)
INDICES = (("S&P 500", "SPY"), ("Dow", "DIA"), ("Nasdaq Composite", "ONEQ"))
MIN_PRICE = 5.0
MIN_DOLLAR_VOLUME = 20_000_000.0
MOVERS = 10
MAX_PAGES = 20
_MARKET = ZoneInfo("America/New_York")
_CLOSE = time(16)
_OPEN = time(9, 30)
_SNAPSHOT = "/v2/snapshot/locale/us/markets/stocks/tickers"


class _Failed(Exception):
    pass


class MarketService:
    def __init__(
        self,
        api_key: str,
        http: httpx.AsyncClient | None = None,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._key = api_key
        self._owns_http = http is None
        self._http = http or httpx.AsyncClient(timeout=TIMEOUT_SECONDS)
        self._clock = clock
        self._lock = asyncio.Lock()
        self._last: dict[str, Any] | None = None
        self._fetched: datetime | None = None
        self._failed: datetime | None = None
        self._stocks: tuple[datetime, frozenset[str]] | None = None
        self._quotes: dict[str, tuple[datetime, dict[str, Any] | None]] = {}
        self._splits: dict[str, tuple[datetime, list[tuple[date, float]]]] = {}
        self._bars: dict[tuple[str, date, date], tuple[datetime, list[Bar]]] = {}
        self._watched: dict[str, tuple[datetime, dict[str, dict[str, float]]]] = {}

    async def aclose(self) -> None:
        if self._owns_http:
            await self._http.aclose()

    async def overview(self) -> dict[str, Any]:
        async with self._lock:
            now = self._clock()
            due = self._fetched is None or now - self._fetched >= MAX_AGE
            if due and (self._failed is None or now - self._failed >= RETRY_AFTER):
                try:
                    self._last = await self._build()
                except _Failed:
                    self._failed = self._clock()
                else:
                    self._fetched, self._failed = self._clock(), None
            body = self._last or {"as_of": None, "closed": False, "indices": [], "gainers": [], "losers": []}
            return {"configured": True, **body, "stale": self._failed is not None}

    async def latest(self, symbol: str) -> dict[str, Any] | None:
        """The latest session's price (delayed as the plan is) and the close before it."""
        now = self._clock()
        kept = self._quotes.get(symbol)
        if kept and now - kept[0] < MAX_AGE:
            return kept[1]
        try:
            rows = _rows(await self._get(_SNAPSHOT, {"tickers": symbol}))
        except _Failed:
            return None
        quote = next(
            (
                {
                    "date": r["updated"].astimezone(_MARKET).date().isoformat(),
                    "price": r["price"],
                    "previous_close": r["previous"],
                    "closed": r["closed"],
                }
                for r in rows
                if r["symbol"] == symbol
            ),
            None,
        )
        self._quotes = {s: q for s, q in self._quotes.items() if now - q[0] < MAX_AGE}
        self._quotes[symbol] = (now, quote)
        return quote

    async def quotes(self, symbols: list[str]) -> dict[str, dict[str, float]]:
        """Each symbol's latest price and change on the day, delayed as the plan is. A symbol
        with neither, or all of them when the source fails, is left out."""
        wanted = ",".join(sorted(symbols))
        if not wanted:
            return {}
        now = self._clock()
        kept = self._watched.get(wanted)
        if kept and now - kept[0] < QUOTES_MAX_AGE:
            return kept[1]
        try:
            rows = _rows(await self._get(_SNAPSHOT, {"tickers": wanted}))
        except _Failed:
            return {}
        found = {r["symbol"]: {"price": r["price"], "change_pct": r["change_pct"]} for r in rows}
        self._watched = {k: v for k, v in self._watched.items() if now - v[0] < QUOTES_MAX_AGE}
        self._watched[wanted] = (now, found)
        return found

    async def results(self, path: str, params: dict[str, str]) -> list[dict[str, Any]] | None:
        """The rows of one answer from the price source; None if it cannot be had."""
        try:
            return _results(await self._get(path, params), "results")
        except _Failed:
            return None

    async def stocks(self) -> frozenset[str] | None:
        """US-listed common stocks; None if the list cannot be had."""
        try:
            return await self._common_stocks()
        except _Failed:
            return None

    async def minute_bars(self, symbol: str, start: date, end: date) -> list[Bar] | None:
        """Regular-session minutes as traded, oldest first, as late as the plan delivers them;
        None if they cannot be had. A long range is cut short at the far end."""
        now = self._clock()
        kept = self._bars.get((symbol, start, end))
        if kept and now - kept[0] < BARS_MAX_AGE:
            return kept[1]
        path = f"/v2/aggs/ticker/{symbol}/range/1/minute/{start.isoformat()}/{end.isoformat()}"
        try:
            page = await self._get(path, {"adjusted": "false", "sort": "asc", "limit": "50000"})
        except _Failed:
            return None
        found = []
        for r in _results(page, "results"):
            try:
                at = datetime.fromtimestamp(r["t"] / 1000, _MARKET)
                bar = Bar(at, float(r["o"]), float(r["h"]), float(r["l"]), float(r["c"]))
            except (KeyError, TypeError, ValueError, OverflowError, OSError):
                continue
            if at.time() >= _OPEN and at < close_of(at.date()) and bar.low > 0:
                found.append(bar)
        self._bars = {k: v for k, v in self._bars.items() if now - v[0] < BARS_MAX_AGE}
        self._bars[(symbol, start, end)] = (now, found)
        return found

    async def splits(self, symbol: str) -> list[tuple[date, float]] | None:
        """The stock's past splits as (ex-date, new shares per old); None if they cannot be had."""
        now = self._clock()
        kept = self._splits.get(symbol)
        if kept and now - kept[0] < STOCKS_MAX_AGE:
            return kept[1]
        today = now.astimezone(_MARKET).date()
        try:
            page = await self._get("/v3/reference/splits", {"ticker": symbol, "limit": "1000"})
            found = [
                (date.fromisoformat(r["execution_date"]), r["split_to"] / r["split_from"])
                for r in _results(page, "results")
                if r.get("ticker") == symbol
            ]
        except (_Failed, KeyError, TypeError, ValueError, ZeroDivisionError):
            return None
        found = [(day, ratio) for day, ratio in found if day <= today and ratio > 0]
        self._splits[symbol] = (now, found)
        return found

    async def _build(self) -> dict[str, Any]:
        wanted = ",".join(symbol for _, symbol in INDICES)
        proxies = {r["symbol"]: r for r in _rows(await self._get(_SNAPSHOT, {"tickers": wanted}))}
        if not proxies:
            # Polygon clears the snapshot before each session.
            raise _Failed
        as_of = max(r["updated"] for r in proxies.values())
        stocks = await self._common_stocks()
        split = await self._split_on(as_of.astimezone(_MARKET).date())
        movers = [
            r
            for r in _rows(await self._get(_SNAPSHOT, {}))
            if r["symbol"] in stocks
            and r["symbol"] not in split
            and r["price"] >= MIN_PRICE
            and r["dollar_volume"] >= MIN_DOLLAR_VOLUME
        ]
        movers.sort(key=lambda r: (-r["change_pct"], r["symbol"]))
        return {
            "as_of": as_of.isoformat(),
            "closed": all(r["closed"] for r in proxies.values()),
            "indices": [
                {
                    "name": name,
                    **_public(proxies[symbol]),
                    "change": round(proxies[symbol]["price"] - proxies[symbol]["previous"], 4),
                }
                for name, symbol in INDICES
                if symbol in proxies
            ],
            "gainers": [_public(r) for r in movers if r["change_pct"] > 0][:MOVERS],
            "losers": [_public(r) for r in reversed(movers) if r["change_pct"] < 0][:MOVERS],
        }

    async def _common_stocks(self) -> frozenset[str]:
        """US-listed common stocks, which leaves out funds, warrants and the like."""
        now = self._clock()
        if self._stocks and now - self._stocks[0] < STOCKS_MAX_AGE:
            return self._stocks[1]
        found: set[str] = set()
        params = {"market": "stocks", "type": "CS", "active": "true", "limit": "1000"}
        for _ in range(MAX_PAGES):
            page = await self._get("/v3/reference/tickers", params)
            found.update(str(r.get("ticker")) for r in _results(page, "results"))
            # Only the cursor is taken: the key is never sent to an address from a response.
            cursor = parse_qs(urlsplit(str(page.get("next_url") or "")).query).get("cursor")
            if not cursor:
                break
            params = {"cursor": cursor[0]}
        if not found:
            raise _Failed
        self._stocks = (now, frozenset(found))
        return self._stocks[1]

    async def _split_on(self, day: date) -> set[str]:
        """Stocks splitting that day: their change against the old price is not a market move."""
        page = await self._get(
            "/v3/reference/splits", {"execution_date": day.isoformat(), "limit": "1000"}
        )
        return {str(r.get("ticker")) for r in _results(page, "results")}

    async def _get(self, path: str, params: dict[str, str]) -> dict[str, Any]:
        try:
            resp = await self._http.get(
                POLYGON_URL + path, params=params, headers={"Authorization": f"Bearer {self._key}"}
            )
            if resp.status_code != 200:
                log.warning("Market request %s returned HTTP %s", path, resp.status_code)
                raise _Failed
            payload = resp.json()
        except (httpx.HTTPError, ValueError) as exc:
            log.warning("Market request %s failed: %s", path, type(exc).__name__)
            raise _Failed from None
        if not isinstance(payload, dict):
            raise _Failed
        return payload


def _results(payload: dict[str, Any], key: str) -> list[dict[str, Any]]:
    found = payload.get(key) or []
    return [r for r in found if isinstance(r, dict)] if isinstance(found, list) else []


def _rows(payload: dict[str, Any]) -> list[dict[str, Any]]:
    """Snapshot entries that have traded today and have a previous close to compare with."""
    rows = []
    for item in _results(payload, "tickers"):
        try:
            previous = float(item["prevDay"]["c"])
            change = float(item["todaysChange"])
            # The regular session's price, which after 4 PM is the official close.
            session = float(item["day"]["c"])
            volume = float(item["day"]["v"]) * float(item["day"]["vw"])
            updated = datetime.fromtimestamp(float(item["updated"]) / 1e9, UTC)
            symbol = str(item["ticker"])
        except (KeyError, TypeError, ValueError, OverflowError, OSError):
            continue
        # Before the open there is no session price yet, only the pre-market one.
        price = session if session > 0 else previous + change
        if previous <= 0:
            continue
        percent = (price / previous - 1) * 100
        numbers = (price, percent, volume)
        if price <= 0 or updated.year < 2000 or not all(map(math.isfinite, numbers)):
            continue
        rows.append(
            {
                "symbol": symbol,
                "price": round(price, 4),
                "previous": previous,
                "change_pct": percent,
                "dollar_volume": volume,
                "updated": updated,
                "closed": session > 0 and _after_close(updated),
            }
        )
    return rows


def _after_close(moment: datetime) -> bool:
    return moment.astimezone(_MARKET).time() >= _CLOSE


def _public(row: dict[str, Any]) -> dict[str, Any]:
    return {key: row[key] for key in ("symbol", "price", "change_pct")}


def build_router() -> APIRouter:
    router = APIRouter(prefix="/api")

    @router.get("/market")
    async def market(request: Request, user: str = Depends(require_user)) -> dict[str, Any]:
        service: MarketService | None = request.app.state.market
        if service is None:
            return {
                "configured": False,
                "as_of": None,
                "closed": False,
                "indices": [],
                "gainers": [],
                "losers": [],
                "stale": False,
            }
        return await service.overview()

    return router
