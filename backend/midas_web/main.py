"""FastAPI application factory."""

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from starlette.middleware.sessions import SessionMiddleware

from midas_web.core.admin import build_admin_router
from midas_web.core.api import register_error_handlers
from midas_web.core.auth import GoogleOidcVerifier, OidcVerifier, build_router
from midas_web.core.config import Settings
from midas_web.core.store import ReportStore
from midas_web.core.usage import build_router as build_usage_router
from midas_web.market.market import MarketService
from midas_web.market.market import build_router as build_market_router
from midas_web.market.outlook import build_router as build_outlook_router
from midas_web.market.prices import PriceService
from midas_web.market.watchlist import build_router as build_watchlist_router
from midas_web.reporting import saturday
from midas_web.reporting.a2a_client import A2AClient
from midas_web.reporting.decisions import build_router as build_decisions_router
from midas_web.reporting.jobs import JobService
from midas_web.reporting.monthly import build_router as build_monthly_router
from midas_web.reporting.performance import build_router as build_performance_router
from midas_web.reporting.prediction import build_router as build_prediction_router
from midas_web.reporting.reports import build_router as build_reports_router
from midas_web.reporting.review import build_router as build_review_router
from midas_web.reporting.scenarios import build_router as build_scenarios_router
from midas_web.trading import auto
from midas_web.trading.day_plan import DayPlans
from midas_web.trading.day_plan import build_router as build_day_plan_router
from midas_web.trading.paper import build_router as build_paper_router
from midas_web.trading.plan import build_router as build_plan_router

log = logging.getLogger(__name__)

DEFAULT_STATIC_DIR = Path(__file__).resolve().parents[2] / "frontend" / "dist"
_API_PREFIXES = ("api", "auth")


def _app_version() -> str:
    try:
        return version("midas-web") or "unknown"
    except PackageNotFoundError:
        return "unknown"


def create_app(
    settings: Settings,
    verifier: OidcVerifier | None = None,
    job_service: JobService | None = None,
    static_dir: Path | None = None,
    prices: PriceService | None = None,
    market: MarketService | None = None,
) -> FastAPI:
    agent: A2AClient | None = None
    if job_service is None:
        agent = A2AClient(settings.a2a_url, settings.a2a_token, environment=settings.environment())
        job_service = JobService(agent, store=ReportStore(settings.database_url))
    owned: GoogleOidcVerifier | None = None
    if verifier is None:
        owned = GoogleOidcVerifier(settings)
        verifier = owned
    active: OidcVerifier = verifier
    jobs: JobService = job_service
    # The allow list lives in the same database as the saved reports.
    users = jobs.store or ReportStore(settings.database_url)
    owned_prices: PriceService | None = None
    if prices is None and settings.polygon_api_key and jobs.store is not None:
        prices = owned_prices = PriceService(settings.polygon_api_key, jobs.store)

    owned_market: MarketService | None = None
    if market is None and settings.polygon_api_key:
        market = owned_market = MarketService(settings.polygon_api_key)

    day_plans = DayPlans()

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        poller = asyncio.create_task(jobs.run_poller())
        trader = None
        if market is not None and jobs.store is not None:
            trader = asyncio.create_task(auto.run(jobs.store, market))
        planner = None if agent is None else asyncio.create_task(day_plans.run(agent, jobs.store))
        weekly = None
        if agent is not None and jobs.store is not None and settings.midas_dir:
            weekly = asyncio.create_task(
                saturday.run(jobs.store, jobs, Path(settings.midas_dir)))
        try:
            yield
        finally:
            poller.cancel()
            with suppress(asyncio.CancelledError):
                await poller
            if trader is not None:
                trader.cancel()
                with suppress(asyncio.CancelledError):
                    await trader
            if planner is not None:
                planner.cancel()
                with suppress(asyncio.CancelledError):
                    await planner
            if weekly is not None:
                weekly.cancel()
                with suppress(asyncio.CancelledError):
                    await weekly
            if agent is not None:
                await agent.aclose()
            if owned is not None:
                await owned.aclose()
            if owned_prices is not None:
                await owned_prices.aclose()
            if owned_market is not None:
                await owned_market.aclose()
            users.close()

    app = FastAPI(title="midas-web", lifespan=lifespan)
    app.state.settings = settings
    app.state.users = users
    app.state.job_service = job_service
    app.state.prices = prices
    app.state.market = market
    app.state.agent = agent
    app.state.day_plans = day_plans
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
    app.include_router(build_watchlist_router())
    app.include_router(build_performance_router())
    app.include_router(build_usage_router())
    app.include_router(build_decisions_router())
    app.include_router(build_admin_router())
    app.include_router(build_market_router())
    app.include_router(build_paper_router())
    app.include_router(build_plan_router())
    app.include_router(build_outlook_router())
    app.include_router(build_review_router())
    app.include_router(build_monthly_router())
    app.include_router(build_scenarios_router())
    app.include_router(build_prediction_router())
    app.include_router(build_day_plan_router())

    app_version = _app_version()

    @app.get("/api/health")
    async def health() -> dict[str, str]:
        return {"status": "ok", "version": app_version}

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
        if path and "\x00" not in path:
            candidate = (root / path).resolve()
            if candidate.is_relative_to(root) and candidate.is_file():
                return FileResponse(candidate)
        return FileResponse(index)


def create_app_from_env() -> FastAPI:
    """Factory for `uvicorn --factory midas_web.main:create_app_from_env`."""
    app = create_app(Settings.from_env())
    users: ReportStore = app.state.users
    listed = users.users()  # also stops startup if the database cannot be used
    if not listed:
        log.warning("The allow list is empty: nobody can sign in (python -m midas_web.core.users add)")
    elif not any(user.is_admin for user in listed):
        log.warning(
            "The allow list has no administrator: nobody can open the Admin page "
            "(python -m midas_web.core.users grant-admin <email>)"
        )
    return app
