"""Administrator-only endpoints under /api/admin: the Allow list and the Access audit."""

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, StrictBool

from midas_web.api import api_error, require_admin, require_admin_csrf
from midas_web.store import AccessError, ReportStore

# Store refusal code -> (HTTP status, API error code). INVALID_EMAIL is the one that changes name.
_ACCESS_ERRORS = {
    "INVALID_EMAIL": (422, "VALIDATION_ERROR"),
    "ALREADY_ON_LIST": (409, "ALREADY_ON_LIST"),
    "NOT_FOUND": (404, "NOT_FOUND"),
    "SELF_CHANGE": (409, "SELF_CHANGE"),
    "LAST_ADMIN": (409, "LAST_ADMIN"),
}


def access_http_error(exc: AccessError) -> HTTPException:
    """The HTTP error for a refused Allow list change, shared by every admin write."""
    status, code = _ACCESS_ERRORS[exc.code]
    return api_error(status, code, exc.message)


class AddUserRequest(BaseModel):
    email: str
    is_admin: bool = False


class SetAdminRequest(BaseModel):
    is_admin: StrictBool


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

    @router.post("/users", status_code=201)
    def add_user(
        body: AddUserRequest, request: Request, actor: str = Depends(require_admin_csrf)
    ) -> dict[str, Any]:
        try:
            added = _store(request).add_user(body.email, is_admin=body.is_admin, actor=actor)
        except AccessError as exc:
            raise access_http_error(exc) from None
        return {"email": added.email, "is_admin": added.is_admin}

    @router.delete("/users/{email:path}")
    def remove_user(
        email: str, request: Request, actor: str = Depends(require_admin_csrf)
    ) -> dict[str, Any]:
        try:
            removed = _store(request).remove_user(email, actor=actor)
        except AccessError as exc:
            raise access_http_error(exc) from None
        return {"email": removed.email}

    @router.put("/users/{email:path}/admin")
    def set_admin(
        email: str,
        body: SetAdminRequest,
        request: Request,
        actor: str = Depends(require_admin_csrf),
    ) -> dict[str, Any]:
        try:
            entry, _ = _store(request).set_admin(email, body.is_admin, actor=actor)
        except AccessError as exc:
            raise access_http_error(exc) from None
        return {"email": entry.email, "is_admin": entry.is_admin}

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
