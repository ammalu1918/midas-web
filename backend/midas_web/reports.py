"""Report endpoints: start weekly/ticker jobs and read job status."""

from typing import Any

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from midas_web.api import api_error, require_user, require_user_csrf
from midas_web.jobs import Job, JobNotFound, JobService, TooManyJobs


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


def build_router() -> APIRouter:
    router = APIRouter(prefix="/api")

    @router.post("/reports/weekly", status_code=202)
    async def weekly(
        request: Request, user: str = Depends(require_user_csrf)
    ) -> dict[str, Any]:
        return job_json(await _service(request).start_weekly(user))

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

    return router
