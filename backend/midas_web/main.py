"""FastAPI application factory."""

from fastapi import FastAPI

from midas_web.config import Settings


def create_app(settings: Settings) -> FastAPI:
    app = FastAPI(title="midas-web")
    app.state.settings = settings

    @app.get("/api/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    return app
