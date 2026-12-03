"""FastAPI application factory."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from starlette.middleware.sessions import SessionMiddleware

from midas_web.api import register_error_handlers
from midas_web.auth import GoogleOidcVerifier, OidcVerifier, build_router
from midas_web.config import Settings


def create_app(settings: Settings, verifier: OidcVerifier | None = None) -> FastAPI:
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
            if owned is not None:
                await owned.aclose()

    app = FastAPI(title="midas-web", lifespan=lifespan)
    app.state.settings = settings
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

    @app.get("/api/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    return app
