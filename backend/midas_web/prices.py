"""Daily closes from Polygon, split-adjusted, cached in SQLite.

Each symbol is fetched as one series covering every date needed, so the two closes behind a
return always share the same split adjustment. The key is sent as a header and never logged.
"""

import asyncio
import logging
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import httpx

from midas_web.store import PriceSeries, ReportStore

log = logging.getLogger(__name__)

POLYGON_URL = "https://api.polygon.io"
TIMEOUT_SECONDS = 15.0
MAX_AGE = timedelta(hours=6)
RATE_LIMIT_PAUSE = timedelta(seconds=60)
_MARKET = ZoneInfo("America/New_York")
# Symbols come from agent output and go into a URL path.
_SYMBOL = re.compile(r"[A-Z][A-Z0-9]{0,7}([.\-][A-Z0-9]{1,4})?")

RATE_LIMITED = "rate_limited"
UNAVAILABLE = "unavailable"


@dataclass(frozen=True)
class Prices:
    series: PriceSeries
    # False when it should have been refreshed and could not be.
    fresh: bool


class _Stop(Exception):
    """No further requests are worth making in this round."""

    def __init__(self, problem: str) -> None:
        super().__init__(problem)
        self.problem = problem


class PriceService:
    def __init__(
        self,
        api_key: str,
        store: ReportStore,
        http: httpx.AsyncClient | None = None,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._key = api_key
        self._store = store
        self._owns_http = http is None
        self._http = http or httpx.AsyncClient(timeout=TIMEOUT_SECONDS)
        self._clock = clock
        self._paused_until: datetime | None = None
        # One round at a time, so concurrent page loads do not fetch the same series twice.
        self._lock = asyncio.Lock()

    async def aclose(self) -> None:
        if self._owns_http:
            await self._http.aclose()

    def last_session_day(self) -> date:
        """The latest day whose close is final: yesterday in the market's time zone."""
        return self._clock().astimezone(_MARKET).date() - timedelta(days=1)

    async def load(
        self, wanted: Mapping[str, date], benchmark: str
    ) -> tuple[dict[str, Prices], str | None]:
        """Series for each symbol from its start date on, plus what stopped a refresh, if any.

        A symbol with nothing cached and nothing fetched is absent from the result.
        """
        async with self._lock:
            found: dict[str, Prices] = {}
            problem: str | None = None
            now = self._clock()
            paused = self._paused_until is not None and now < self._paused_until
            stopped = RATE_LIMITED if paused else None
            end = self.last_session_day()
            # The benchmark first: it shows how recent every other series should be.
            for symbol in sorted(wanted, key=lambda s: (s != benchmark, s)):
                start = wanted[symbol]
                cached = self._store.price_series(symbol)
                if cached is not None and cached.start > start:
                    cached = None
                if start > end:  # no final close since the entry date yet: nothing to ask for
                    continue
                if cached is not None and self._current(cached, end, found.get(benchmark)):
                    found[symbol] = Prices(cached, fresh=True)
                    continue
                if stopped is None and _SYMBOL.fullmatch(symbol):
                    try:
                        series = await self._fetch(symbol, start, end)
                    except _Stop as stop:
                        stopped = stop.problem
                    else:
                        if series is None:
                            problem = problem or UNAVAILABLE
                        else:
                            self._store.save_price_series(series)
                            found[symbol] = Prices(series, fresh=True)
                            continue
                if cached is not None:
                    found[symbol] = Prices(cached, fresh=False)
                problem = stopped or problem or UNAVAILABLE
            return found, problem

    def _current(self, series: PriceSeries, end: date, benchmark: Prices | None) -> bool:
        if series.end < end or self._clock() - series.fetched_at >= MAX_AGE:
            return False
        if benchmark is None or series.fetched_at >= benchmark.series.fetched_at:
            return True
        # Fetched before the benchmark: only good if it already reaches as far.
        return bool(series.closes) and max(series.closes) >= max(benchmark.series.closes, default=end)

    async def _fetch(self, symbol: str, start: date, end: date) -> PriceSeries | None:
        """None when Polygon refuses this symbol; _Stop when it refuses or fails altogether."""
        url = f"{POLYGON_URL}/v2/aggs/ticker/{symbol}/range/1/day/{start.isoformat()}/{end.isoformat()}"
        try:
            resp = await self._http.get(
                url,
                params={"adjusted": "true", "sort": "asc", "limit": "50000"},
                headers={"Authorization": f"Bearer {self._key}"},
            )
        except httpx.HTTPError as exc:
            log.warning("Price request for %s failed: %s", symbol, type(exc).__name__)
            raise _Stop(UNAVAILABLE) from None
        if resp.status_code == 429:
            self._paused_until = self._clock() + RATE_LIMIT_PAUSE
            raise _Stop(RATE_LIMITED)
        if resp.status_code != 200:
            log.warning("Price request for %s returned HTTP %s", symbol, resp.status_code)
            if resp.status_code == 401 or resp.status_code >= 500:
                raise _Stop(UNAVAILABLE)
            return None
        try:
            closes = _closes(resp.json())
        except (ValueError, KeyError, TypeError, OverflowError, OSError):
            log.warning("Price response for %s could not be read", symbol)
            return None
        return PriceSeries(symbol, start, end, self._clock(), closes)


def _closes(payload: Any) -> dict[date, float]:
    if not isinstance(payload, dict):
        raise TypeError("unexpected response")
    closes = {}
    for bar in payload.get("results") or []:
        close = float(bar["c"])
        if close > 0:
            closes[datetime.fromtimestamp(bar["t"] / 1000, _MARKET).date()] = close
    return closes
