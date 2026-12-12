"""Ranked results, changes since last week and the per-stock view, all from saved records."""

from datetime import timedelta
from typing import Any

from fastapi import APIRouter, Depends, Request

from midas_web.core.api import api_error, require_user
from midas_web.core.store import ReportStore, SavedReport
from midas_web.market.market import MarketService
from midas_web.market.prices import PriceService
from midas_web.reporting.record import TICKER
from midas_web.reporting.reports import report_store

Name = dict[str, Any]


def ranked(names: list[Name]) -> list[Name]:
    """Highest score first, then screen rank; researched names without a score next; skipped
    names last."""

    def order(name: Name) -> tuple[bool, bool, float, float, str]:
        score = name["score"]
        # Records saved before screen ranks were kept have no such field.
        rank = name.get("screen_rank") or float("inf")
        return (name["status"] == "skipped", score is None, -(score or 0.0), rank, name["ticker"])

    return sorted(names, key=order)


def _by_ticker(names: list[Name]) -> dict[str, Name]:
    return {str(n["ticker"]): n for n in names}


def _call(name: Name) -> str:
    """What the report said about a name, including that it said nothing."""
    if name["status"] == "skipped":
        return "Skipped"
    return str(name["action"] or "No call")


def changes(older: list[Name], newer: list[Name]) -> dict[str, Any]:
    before, after = _by_ticker(older), _by_ticker(newer)
    actions: list[dict[str, Any]] = []
    moves: list[dict[str, Any]] = []
    for ticker in sorted(before.keys() & after.keys()):
        was, now = before[ticker], after[ticker]
        entry = {
            "ticker": ticker,
            "from": _call(was),
            "to": _call(now),
            "score_from": was["score"],
            "score_to": now["score"],
        }
        if _call(was) != _call(now):
            actions.append(entry)
        elif (
            was["score"] is not None
            and now["score"] is not None
            # Scores are shown to two places: a move that cannot be seen is not listed.
            and f"{was['score']:.2f}" != f"{now['score']:.2f}"
        ):
            moves.append(entry)
    moves.sort(key=lambda m: -abs(m["score_to"] - m["score_from"]))
    return {
        "new": sorted(after.keys() - before.keys()),
        "dropped": sorted(before.keys() - after.keys()),
        "actions": actions,
        "moves": moves,
    }


def comparison(store: ReportStore, report: SavedReport) -> dict[str, Any] | None:
    """None for ticker reports, which are not part of a weekly series."""
    if report.kind != "weekly" or report.record is None:
        return None
    if report.as_of is None or report.shortlist is None or report.team is None:
        return None
    previous = store.previous_weekly(
        report.as_of, report.shortlist, report.team, report.mode, report.model, report.analyst_model
    )
    if previous is None:
        return {"status": "no_earlier_week"}
    if previous.record is None:
        return {"status": "earlier_week_not_ranked", **_reference(previous)}
    return {
        "status": "compared",
        **_reference(previous),
        **changes(previous.record["names"], report.record["names"]),
    }


def _reference(report: SavedReport) -> dict[str, Any]:
    return {"report_id": report.id, "as_of": report.as_of.isoformat() if report.as_of else None}


def history(reports: list[SavedReport], symbol: str) -> dict[str, Any]:
    """One symbol across the given reports, newest first. Callers pass only visible reports."""
    found: list[tuple[SavedReport, dict[str, Any], Name]] = []
    for report in reports:
        record = report.record
        if record is None:
            continue
        name = next((n for n in record["names"] if n["ticker"].upper() == symbol), None)
        if name is not None:
            found.append((report, record, name))
    found.sort(key=lambda f: (f[1]["as_of"], f[0].completed_at), reverse=True)
    entries = [
        {
            "report_id": report.id,
            "kind": report.kind,
            "as_of": record["as_of"],
            "completed_at": report.completed_at.isoformat(),
            "shortlist": report.shortlist,
            "team": record["team"],
            "mode": report.mode,
            "status": name["status"],
            "skip_reason": name["skip_reason"],
            "action": name["action"],
            "score": name["score"],
            "news": name["data"]["news"]["status"],
            # Records saved before headlines were listed have no such field.
            "unconfirmed": len(name["data"]["news"].get("unconfirmed", [])),
        }
        for report, record, name in found
    ]
    latest = next(
        (
            {"as_of": record["as_of"], "report_id": report.id, "mode": report.mode, "name": name}
            for report, record, name in found
            if name["status"] == "researched"
        ),
        None,
    )
    return {"symbol": symbol, "entries": entries, "latest": latest}


CHART_SPAN = timedelta(days=365)
CHART_YEARS = (1, 2, 5)  # as far as the price plan reaches


def _follows(latest: dict[str, Any], last: dict[str, Any]) -> bool:
    """True when the quote is for a later day and compares with the series' last close: otherwise
    there is a gap between them, or a split has changed the basis."""
    return bool(
        latest["date"] > last["date"]
        and abs(latest["previous_close"] / last["close"] - 1) < 0.005
    )


def build_router() -> APIRouter:
    router = APIRouter(prefix="/api")

    # Plain functions: FastAPI runs them in a worker thread, off the event loop.
    @router.get("/reports/{report_id}/decisions")
    def decisions(
        report_id: str, request: Request, user: str = Depends(require_user)
    ) -> dict[str, Any]:
        store = report_store(request)
        report = store.get_visible(report_id, user)
        if report is None:
            raise api_error(404, "NOT_FOUND", "Report not found.")
        if report.record is None:
            return {"available": False}
        return {
            "available": True,
            "as_of": report.record["as_of"],
            # A screened run has a shortlist size; a report on named tickers has none.
            "weekly": report.record["shortlist"] is not None,
            "mode": report.mode,
            "names": ranked(report.record["names"]),
            "excluded": report.record.get("excluded", []),
            "unsupported": report.record.get("unsupported", []),
            "changes": comparison(store, report),
        }

    @router.get("/stocks/{symbol}")
    def stock(symbol: str, request: Request, user: str = Depends(require_user)) -> dict[str, Any]:
        # Anything a record may name, which is wider than what can be asked to be analysed.
        if not TICKER.fullmatch(symbol):
            raise api_error(422, "VALIDATION_ERROR", "Invalid ticker symbol.")
        return history(report_store(request).list_visible(user), symbol.upper())

    @router.get("/stocks/{symbol}/prices")
    async def stock_prices(
        symbol: str, request: Request, years: int = 1, user: str = Depends(require_user)
    ) -> dict[str, Any]:
        if not TICKER.fullmatch(symbol):
            raise api_error(422, "VALIDATION_ERROR", "Invalid ticker symbol.")
        if years not in CHART_YEARS:
            raise api_error(422, "VALIDATION_ERROR", "Unsupported price history length.")
        symbol = symbol.upper()
        service: PriceService | None = request.app.state.prices
        if service is None:
            return {"configured": False, "symbol": symbol, "closes": [], "stale": False, "problem": None}
        start = service.last_session_day() - CHART_SPAN * years
        found, problem = await service.load({symbol: start}, symbol)
        prices = found.get(symbol)
        closes = {} if prices is None else prices.series.closes
        shown = [{"date": d.isoformat(), "close": closes[d]} for d in sorted(closes) if d >= start]
        market: MarketService | None = request.app.state.market
        latest = await market.latest(symbol) if market is not None and shown else None
        return {
            "configured": True,
            "symbol": symbol,
            "closes": shown,
            "latest": latest if latest and _follows(latest, shown[-1]) else None,
            "stale": prices is not None and not prices.fresh,
            "problem": problem,
        }

    return router
