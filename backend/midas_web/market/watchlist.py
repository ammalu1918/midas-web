"""Watchlist endpoints. Reading the list never contacts the agent."""

from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool

from midas_web.core.api import api_error, require_user, require_user_csrf
from midas_web.market.market import MarketService
from midas_web.market.prices import PriceService
from midas_web.reporting.jobs import normalise_symbol
from midas_web.reporting.reports import report_store

MAX_SYMBOLS = 20
RECENT = timedelta(days=14)


class WatchRequest(BaseModel):
    symbol: str


def _listing(request: Request, user: str) -> dict[str, Any]:
    symbols = []
    for symbol, report in report_store(request).watchlist(user):
        latest = None
        if report is not None:
            latest = {"id": report.id, "completed_at": report.completed_at.isoformat()}
        symbols.append({"symbol": symbol, "latest": latest})
    return {"symbols": symbols, "limit": MAX_SYMBOLS}


async def _last_closes(request: Request, symbol: str) -> dict[str, float] | None:
    """The last close and its change, for when there is no price of the day yet."""
    service: PriceService | None = request.app.state.prices
    if service is None:
        return None
    found, _ = await service.load({symbol: datetime.now(UTC).date() - RECENT}, symbol)
    closes = found[symbol].series.closes if symbol in found else {}
    if len(closes) < 2:
        return None
    before, last = (closes[day] for day in sorted(closes)[-2:])
    return {"price": last, "change_pct": (last / before - 1) * 100}


def build_router() -> APIRouter:
    router = APIRouter(prefix="/api")

    # Plain functions: FastAPI runs them in a worker thread, off the event loop.
    @router.get("/watchlist")
    def read(request: Request, user: str = Depends(require_user)) -> dict[str, Any]:
        return _listing(request, user)

    @router.get("/watchlist/quotes")
    async def quotes(request: Request, user: str = Depends(require_user)) -> dict[str, Any]:
        """The watched symbols' prices. A symbol without one is left out."""
        listed = await run_in_threadpool(report_store(request).watchlist, user)
        symbols = [symbol for symbol, _ in listed]
        market: MarketService | None = request.app.state.market
        found = {} if market is None else await market.quotes(symbols)
        for symbol in symbols:
            if symbol not in found and (last := await _last_closes(request, symbol)):
                found = {**found, symbol: last}
        return {"quotes": found}

    @router.post("/watchlist")
    def add(
        body: WatchRequest, request: Request, user: str = Depends(require_user_csrf)
    ) -> dict[str, Any]:
        try:
            symbol = normalise_symbol(body.symbol)
        except ValueError:
            raise api_error(422, "VALIDATION_ERROR", "Invalid ticker symbol.") from None
        if not report_store(request).watch(user, symbol, datetime.now(UTC), MAX_SYMBOLS):
            raise api_error(
                409, "WATCHLIST_FULL", f"A watchlist holds at most {MAX_SYMBOLS} symbols."
            )
        return _listing(request, user)

    @router.delete("/watchlist/{symbol}", status_code=204)
    def remove(symbol: str, request: Request, user: str = Depends(require_user_csrf)) -> None:
        report_store(request).unwatch(user, symbol.strip().upper())

    return router
