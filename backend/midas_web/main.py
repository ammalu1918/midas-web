"""FastAPI application factory."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI
from starlette.middleware.sessions import SessionMiddleware

from midas_web.a2a_client import TIMEOUT_SECONDS, A2AClient
from midas_web.api import register_error_handlers
from midas_web.auth import GoogleOidcVerifier, OidcVerifier, build_router
from midas_web.config import Settings
from midas_web.jobs import JobService
from midas_web.reports import build_router as build_reports_router


def create_app(
    settings: Settings,
    verifier: OidcVerifier | None = None,
    job_service: JobService | None = None,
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

    return app
