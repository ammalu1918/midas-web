"""Report endpoints: start weekly/ticker jobs, read job status, browse saved reports."""

from typing import Any

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field, StrictBool, StrictInt, model_validator

from midas_web.core.api import api_error, require_user, require_user_csrf
from midas_web.core.store import ReportStore, SavedReport
from midas_web.reporting.jobs import (
    DEFAULT_SHORTLIST,
    MAX_SHORTLIST,
    Job,
    JobNotFound,
    JobService,
    TooManyJobs,
    UnknownModel,
)
from midas_web.reporting.record import Mode


class WeeklyRequest(BaseModel):
    shortlist: StrictInt = Field(default=DEFAULT_SHORTLIST, ge=1, le=MAX_SHORTLIST)
    team: StrictBool = False
    mode: Mode = "balanced"
    # Empty: the agent's own. Checked against what the agent offers when the job starts.
    model: str = Field(default="", max_length=100)
    analyst_model: str = Field(default="", max_length=100)

    @model_validator(mode="after")
    def _rules_have_no_team(self) -> "WeeklyRequest":
        if self.mode != "balanced" and self.team:
            raise ValueError("a rule-based strategy has no agent team")
        if self.mode != "balanced" and (self.model or self.analyst_model):
            raise ValueError("a rule-based strategy uses no model")
        return self


class TickerRequest(BaseModel):
    ticker: str


def job_json(job: Job) -> dict[str, Any]:
    body: dict[str, Any] = {"id": job.id, "kind": job.kind, "status": job.status}
    if job.message:
        body["message"] = job.message
    if job.status == "completed" and job.markdown is not None:
        body["report"] = {"markdown": job.markdown}
    return body


def _service(request: Request) -> JobService:
    service: JobService = request.app.state.job_service
    return service


def saved_json(report: SavedReport, user: str) -> dict[str, Any]:
    """Never includes the owner: weekly reports are shared between users."""
    picks = None
    # The rule-based strategies record no orders, so an empty list would wrongly read as "nothing to buy".
    if report.orders is not None and report.mode == "balanced":
        picks = sorted({str(o["ticker"]) for o in report.orders if o["side"] == "buy"})
    return {
        "id": report.id,
        "kind": report.kind,
        "symbol": report.symbol,
        "as_of": report.as_of.isoformat() if report.as_of else None,
        "completed_at": report.completed_at.isoformat(),
        "picks": picks,
        "shortlist": report.shortlist,
        "team": report.team,
        "mode": report.mode,
        "model": report.model,
        "analyst_model": report.analyst_model,
        "deletable": report.kind == "ticker" and report.owner == user,
    }


def report_store(request: Request) -> ReportStore:
    store = _service(request).store
    if store is None:
        raise api_error(404, "NOT_FOUND", "Saved data is not available.")
    return store


def _saved(request: Request, report_id: str, user: str) -> SavedReport:
    report = report_store(request).get_visible(report_id, user)
    if report is None:
        raise api_error(404, "NOT_FOUND", "Report not found.")
    return report


def build_router() -> APIRouter:
    router = APIRouter(prefix="/api")

    @router.post("/reports/weekly", status_code=202)
    async def weekly(
        request: Request,
        body: WeeklyRequest | None = None,
        user: str = Depends(require_user_csrf),
    ) -> dict[str, Any]:
        settings = body or WeeklyRequest()
        try:
            job = await _service(request).start_weekly(
                user, settings.shortlist, settings.team, settings.mode,
                settings.model, settings.analyst_model,
            )
        except UnknownModel:
            raise api_error(
                422, "VALIDATION_ERROR", "That model is not available."
            ) from None
        except TooManyJobs:
            raise api_error(
                429, "TOO_MANY_JOBS", "You already have a weekly report running."
            ) from None
        return job_json(job)

    @router.get("/models")
    async def models(request: Request, user: str = Depends(require_user)) -> dict[str, Any]:
        """What the agent lets a user choose; empty when it offers no choice."""
        info = await _service(request).models()
        if info is None:
            return {"allowed": [], "default": "", "default_analyst": ""}
        return {"allowed": list(info.allowed), "default": info.default,
                "default_analyst": info.default_analyst}

    @router.post("/reports/ticker", status_code=202)
    async def ticker(
        body: TickerRequest, request: Request, user: str = Depends(require_user_csrf)
    ) -> dict[str, Any]:
        try:
            job = await _service(request).start_ticker(user, body.ticker)
        except ValueError:
            raise api_error(422, "VALIDATION_ERROR", "Invalid ticker symbol.") from None
        except TooManyJobs:
            raise api_error(
                429, "TOO_MANY_JOBS", "You already have a ticker report running."
            ) from None
        return job_json(job)

    @router.get("/jobs/{job_id}")
    async def get_job(
        job_id: str, request: Request, user: str = Depends(require_user)
    ) -> dict[str, Any]:
        try:
            return job_json(await _service(request).get(job_id, user))
        except JobNotFound:
            raise api_error(404, "NOT_FOUND", "Job not found.") from None

    # Plain functions: FastAPI runs them in a worker thread, off the event loop.
    @router.get("/reports")
    def list_reports(request: Request, user: str = Depends(require_user)) -> dict[str, Any]:
        reports = report_store(request).list_visible(user)
        return {"reports": [saved_json(r, user) for r in reports]}

    @router.get("/reports/{report_id}")
    def get_report(
        report_id: str, request: Request, user: str = Depends(require_user)
    ) -> dict[str, Any]:
        report = _saved(request, report_id, user)
        return {**saved_json(report, user), "markdown": report.markdown}

    @router.delete("/reports/{report_id}", status_code=204)
    def delete_report(
        report_id: str, request: Request, user: str = Depends(require_user_csrf)
    ) -> None:
        if _saved(request, report_id, user).kind != "ticker":
            raise api_error(403, "FORBIDDEN", "Weekly reports cannot be deleted.")
        report_store(request).delete_own_ticker(report_id, user)

    return router
