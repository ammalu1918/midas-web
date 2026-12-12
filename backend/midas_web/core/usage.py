"""What each saved report asked of the model, as the agent counted it."""

from typing import Any

from fastapi import APIRouter, Depends, Request

from midas_web.core.api import require_user
from midas_web.core.store import SavedReport
from midas_web.reporting.reports import report_store


def usage_row(report: SavedReport, user: str) -> dict[str, Any]:
    """Never includes the owner: weekly reports are shared between users."""
    return {
        "id": report.id,
        "kind": report.kind,
        "symbol": report.symbol,
        "mode": report.mode,
        "shortlist": report.shortlist,
        "team": report.team,
        "as_of": report.as_of.isoformat() if report.as_of else None,
        "completed_at": report.completed_at.isoformat(),
        "mine": report.owner == user,
        # None for reports saved before the agent counted, or without a usable record.
        "usage": (report.record or {}).get("usage"),
    }


def build_router() -> APIRouter:
    router = APIRouter(prefix="/api")

    @router.get("/token-usage")
    def token_usage(request: Request, user: str = Depends(require_user)) -> dict[str, Any]:
        visible = report_store(request).list_visible(user)
        return {"reports": [usage_row(r, user) for r in visible]}

    return router
