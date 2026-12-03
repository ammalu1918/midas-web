"""Watchlist endpoints. Reading the list never contacts the agent."""

from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from midas_web.api import api_error, require_user, require_user_csrf
from midas_web.jobs import normalise_symbol
from midas_web.reports import report_store

MAX_SYMBOLS = 20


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


def build_router() -> APIRouter:
    router = APIRouter(prefix="/api")

    # Plain functions: FastAPI runs them in a worker thread, off the event loop.
    @router.get("/watchlist")
    def read(request: Request, user: str = Depends(require_user)) -> dict[str, Any]:
        return _listing(request, user)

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
