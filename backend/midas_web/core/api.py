"""Reusable protections for /api/*: auth + CSRF dependencies and one error shape."""

import logging
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException as StarletteHTTPException

from midas_web.core.store import ReportStore, StoreUnavailable

log = logging.getLogger(__name__)

CSRF_HEADER = "X-Requested-With"
CSRF_VALUE = "midas-web"
EMAIL_KEY = "email"
STATE_CHANGING = frozenset({"POST", "PUT", "PATCH", "DELETE"})

_DEFAULT_CODES = {
    400: "BAD_REQUEST",
    401: "UNAUTHENTICATED",
    403: "FORBIDDEN",
    404: "NOT_FOUND",
    405: "METHOD_NOT_ALLOWED",
}


def error_body(code: str, message: str, details: Any = None) -> dict[str, Any]:
    error: dict[str, Any] = {"code": code, "message": message}
    if details is not None:
        error["details"] = details
    return {"error": error}


def api_error(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, "message": message})


def _session(request: Request) -> tuple[str, bool]:
    """Return the signed-in (allow-listed) email and whether they are an Administrator, or raise 401.

    The list and the role are read on every request (never kept in the session cookie), so removing
    a person or changing their role takes effect at once. If the list cannot be read, nobody is
    authorised: the request fails with 503."""
    users: ReportStore = request.app.state.users
    email = request.session.get(EMAIL_KEY)
    role = users.role(email) if isinstance(email, str) else None
    if not isinstance(email, str) or role is None:
        raise api_error(401, "UNAUTHENTICATED", "Sign in required.")
    return email, role


def require_user(request: Request) -> str:
    """Return the signed-in (allow-listed) email or raise 401."""
    return _session(request)[0]


def require_admin(request: Request) -> str:
    """Return the signed-in Administrator's email: 401 if not signed in, else 403 if not an
    Administrator (never 401, so the person is not signed out)."""
    email, is_admin = _session(request)
    if not is_admin:
        raise api_error(403, "FORBIDDEN", "Administrators only.")
    return email


def require_csrf(request: Request) -> None:
    """State-changing requests must carry the X-Requested-With marker header."""
    if request.method in STATE_CHANGING and request.headers.get(CSRF_HEADER) != CSRF_VALUE:
        raise api_error(403, "CSRF", "Missing or invalid X-Requested-With header.")


def require_user_csrf(request: Request) -> str:
    """Auth first (401), then CSRF (403), so unauthenticated callers learn nothing else."""
    email = require_user(request)
    require_csrf(request)
    return email


def require_admin_csrf(request: Request) -> str:
    """Auth (401), then Administrator (403 FORBIDDEN), then CSRF (403 CSRF)."""
    email = require_admin(request)
    require_csrf(request)
    return email


async def _http_exception(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, StarletteHTTPException)
    if exc.status_code == 404 and request.url.path.startswith("/api/"):
        # Unknown /api/* paths must not reveal routing to unauthenticated callers.
        try:
            await run_in_threadpool(require_user, request)
        except HTTPException as denied:
            exc = denied
        except StoreUnavailable as down:
            return await _unavailable(request, down)
    detail = exc.detail
    if isinstance(detail, dict) and "code" in detail and "message" in detail:
        body = error_body(str(detail["code"]), str(detail["message"]), detail.get("details"))
    else:
        code = _DEFAULT_CODES.get(exc.status_code, "ERROR")
        body = error_body(code, str(detail))
    return JSONResponse(body, status_code=exc.status_code, headers=exc.headers)


async def _unavailable(request: Request, exc: Exception) -> JSONResponse:
    # The path only: no email, and nothing from the database error.
    log.error("Database unavailable on %s %s", request.method, request.url.path)
    return JSONResponse(
        error_body("UNAVAILABLE", "The database is unavailable. Try again shortly."),
        status_code=503,
    )


async def _validation_error(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, RequestValidationError)
    details = [
        {"loc": [str(p) for p in e.get("loc", ())], "msg": str(e.get("msg", ""))}
        for e in exc.errors()
    ]
    return JSONResponse(
        error_body("VALIDATION_ERROR", "Request validation failed.", details),
        status_code=422,
    )


async def _unexpected(request: Request, exc: Exception) -> JSONResponse:
    log.error("Unhandled error on %s %s", request.method, request.url.path, exc_info=exc)
    return JSONResponse(error_body("INTERNAL", "Internal server error."), status_code=500)


def register_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(StarletteHTTPException, _http_exception)
    app.add_exception_handler(StoreUnavailable, _unavailable)
    app.add_exception_handler(RequestValidationError, _validation_error)
    app.add_exception_handler(Exception, _unexpected)
