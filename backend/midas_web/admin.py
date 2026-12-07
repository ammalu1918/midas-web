"""Administrator-only endpoints under /api/admin: the Allow list and the Access audit."""

from typing import Any

from fastapi import APIRouter, Depends, Request

from midas_web.api import require_admin
from midas_web.store import ReportStore


def _store(request: Request) -> ReportStore:
    store: ReportStore = request.app.state.users
    return store


def build_admin_router() -> APIRouter:
    router = APIRouter(prefix="/api/admin", dependencies=[Depends(require_admin)])

    # Plain functions: FastAPI runs them in a worker thread, off the event loop.
    @router.get("/users")
    def users(request: Request) -> dict[str, Any]:
        entries = _store(request).users()
        return {"users": [{"email": u.email, "is_admin": u.is_admin} for u in entries]}

    @router.get("/audit")
    def audit(request: Request) -> dict[str, Any]:
        entries = _store(request).recent_audit()
        return {
            "entries": [
                {
                    "id": e.id,
                    "actor": e.actor,
                    "action": e.action,
                    "target": e.target,
                    "at": e.at.isoformat(),
                }
                for e in entries
            ]
        }

    return router
