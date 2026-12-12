"""The week's momentum report, made without being asked, once Friday's prices are complete.

It runs the same steps as ``weekly_job``. If the app was off over the weekend it catches up when
it next starts.
"""

import asyncio
import json
import logging
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path

from midas_web.core.store import ReportStore
from midas_web.reporting.jobs import DEFAULT_SHORTLIST, JobService, _report_date
from midas_web.reporting.weekly_job import predict, refresh, save_momentum

log = logging.getLogger(__name__)

LOOK_SECONDS = 3600.0
PER_MINUTE = 600  # price requests, as the weekly job's default


def prediction_due(midas: Path, week: date) -> str | None:
    """Makes the week's prediction list unless it exists; what went wrong, if anything."""
    try:
        made = date.fromisoformat(json.loads((midas / "predictions" / "latest.json").read_text())["as_of"])
    except (OSError, ValueError, KeyError, TypeError):
        made = None
    if made is not None and made >= week:
        return None
    return None if predict(midas) else "the prediction list failed"


async def run_if_due(store: ReportStore, jobs: JobService, midas: Path, now: datetime) -> str:
    """"early", "saved" already, "made", or what went wrong."""
    week = _report_date(now)
    # Friday's prices are complete after 8:15 PM Eastern: 2 AM UTC is after that all year.
    if now < datetime.combine(week + timedelta(days=1), time(2), UTC):
        return "early"
    found = await asyncio.to_thread(store.find_weekly, week, DEFAULT_SHORTLIST, False, "momentum")
    result = "saved"
    if not found:
        if not await asyncio.to_thread(refresh, midas, PER_MINUTE):
            return "the data refresh failed"
        if (failed := await save_momentum(jobs)) is not None:
            return failed
        result = "made"
    return await asyncio.to_thread(prediction_due, midas, week) or result


async def run(store: ReportStore, jobs: JobService, midas: Path) -> None:
    while True:
        try:
            result = await run_if_due(store, jobs, midas, datetime.now(UTC))
            if result not in ("early", "saved"):
                log.warning("Weekly momentum report: %s", result)
        except Exception as exc:  # noqa: BLE001 - tried again next hour
            log.warning("Weekly momentum report failed: %s", type(exc).__name__)
        await asyncio.sleep(LOOK_SECONDS)
