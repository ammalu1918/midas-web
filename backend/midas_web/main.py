"""FastAPI application factory."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from starlette.middleware.sessions import SessionMiddleware

from midas_web.a2a_client import TIMEOUT_SECONDS, A2AClient
from midas_web.api import register_error_handlers
from midas_web.auth import GoogleOidcVerifier, OidcVerifier, build_router
from midas_web.config import Settings
from midas_web.jobs import JobService
from midas_web.reports import build_router as build_reports_router

DEFAULT_STATIC_DIR = Path(__file__).resolve().parents[2] / "frontend" / "dist"
_API_PREFIXES = ("api", "auth")


def create_app(
    settings: Settings,
    verifier: OidcVerifier | None = None,
    job_service: JobService | None = None,
    static_dir: Path | None = None,
) -> FastAPI:
    http: httpx.AsyncClient | None = None
    if job_service is None:
        http = httpx.AsyncClient(timeout=TIMEOUT_SECONDS)
        job_service = JobService(A2AClient(settings.a2a_url, settings.a2a_token, http))
    owned: GoogleOidcVerifier | None = None
    if verifier is None:
        owned = GoogleOidcVerifier(settings)
        verifier = owned
    active: OidcVerifier = verifier

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        try:
            yield
        finally:
            if http is not None:
                await http.aclose()
            if owned is not None:
                await owned.aclose()

    app = FastAPI(title="midas-web", lifespan=lifespan)
    app.state.settings = settings
    app.state.job_service = job_service
    register_error_handlers(app)
    app.add_middleware(
        SessionMiddleware,
        secret_key=settings.session_secret,
        session_cookie="midas_session",
        max_age=14 * 24 * 3600,
        same_site="lax",
        https_only=settings.base_url.lower().startswith("https"),
    )
    app.include_router(build_router(settings, active))
    app.include_router(build_reports_router())

    @app.get("/api/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    root = (static_dir if static_dir is not None else DEFAULT_STATIC_DIR).resolve()
    if (root / "index.html").is_file():
        _mount_spa(app, root)

    return app


def _mount_spa(app: FastAPI, root: Path) -> None:
    index = root / "index.html"

    # Registered last so every API and auth route takes precedence.
    @app.get("/{path:path}", include_in_schema=False)
    async def spa(path: str) -> FileResponse:
        if path.split("/", 1)[0] in _API_PREFIXES:
            raise HTTPException(status_code=404)
        if path:
            candidate = (root / path).resolve()
            if candidate.is_relative_to(root) and candidate.is_file():
                return FileResponse(candidate)
        return FileResponse(index)


def create_app_from_env() -> FastAPI:
    """Factory for `uvicorn --factory midas_web.main:create_app_from_env`."""
    return create_app(Settings.from_env())
