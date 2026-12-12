"""Administrator-only endpoints under /api/admin: the Allow list and the Access audit."""

from collections.abc import Awaitable, Callable
from typing import Annotated, Any, TypeVar

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel, StrictBool, ValidationError

from midas_web.core.api import api_error, require_admin, require_admin_csrf
from midas_web.core.store import AccessError, ReportStore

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
    is_admin: StrictBool = False


class SetAdminRequest(BaseModel):
    is_admin: StrictBool


_Body = TypeVar("_Body", bound=BaseModel)


def json_body(model: type[_Body]) -> Callable[[Request], Awaitable[_Body]]:
    """Dependency that reads and validates the JSON body itself. FastAPI parses a declared body
    before it resolves dependencies, so a malformed body would be a 422 ahead of the 401/403;
    taking the body here keeps the order: authentication, Administrator, CSRF, then the body."""

    async def read(request: Request) -> _Body:
        try:
            raw = await request.json()
        except ValueError:
            raise RequestValidationError(
                [{"type": "json_invalid", "loc": ("body",), "msg": "JSON decode error"}]
            ) from None
        try:
            return model.model_validate(raw)
        except ValidationError as exc:
            errors = exc.errors(include_url=False, include_context=False, include_input=False)
            raise RequestValidationError(
                [{**e, "loc": ("body", *e["loc"])} for e in errors]
            ) from None

    return read


_Actor = Annotated[str, Depends(require_admin_csrf)]
_AddBody = Annotated[AddUserRequest, Depends(json_body(AddUserRequest))]
_SetAdminBody = Annotated[SetAdminRequest, Depends(json_body(SetAdminRequest))]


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
        request: Request,
        actor: _Actor,
        body: _AddBody,
    ) -> dict[str, Any]:
        try:
            added = _store(request).add_user(body.email, is_admin=body.is_admin, actor=actor)
        except AccessError as exc:
            raise access_http_error(exc) from None
        return {"email": added.email, "is_admin": added.is_admin}

    @router.delete("/users/{email:path}")
    def remove_user(
        email: str, request: Request, actor: _Actor
    ) -> dict[str, Any]:
        try:
            removed = _store(request).remove_user(email, actor=actor)
        except AccessError as exc:
            raise access_http_error(exc) from None
        return {"email": removed.email}

    @router.put("/users/{email:path}/admin")
    def set_admin(
        email: str,
        request: Request,
        actor: _Actor,
        body: _SetAdminBody,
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
