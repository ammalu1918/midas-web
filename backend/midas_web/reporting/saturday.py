"""The week's momentum report, made without being asked, once Friday's prices are complete.

It runs the same steps as ``weekly_job``. If the app was off over the weekend it catches up when
it next starts.
"""

import asyncio
import logging
from datetime import UTC, datetime, time, timedelta
from pathlib import Path

from midas_web.core.store import ReportStore
from midas_web.reporting.jobs import DEFAULT_SHORTLIST, JobService, _report_date
from midas_web.reporting.weekly_job import refresh, save_momentum

log = logging.getLogger(__name__)

LOOK_SECONDS = 3600.0
PER_MINUTE = 600  # price requests, as the weekly job's default


async def run_if_due(store: ReportStore, jobs: JobService, midas: Path, now: datetime) -> str:
    """"early", "saved" already, "made", or what went wrong."""
    week = _report_date(now)
    # Friday's prices are complete after 8:15 PM Eastern: 2 AM UTC is after that all year.
    if now < datetime.combine(week + timedelta(days=1), time(2), UTC):
        return "early"
    found = await asyncio.to_thread(store.find_weekly, week, DEFAULT_SHORTLIST, False, "momentum")
    if found:
        return "saved"
    if not await asyncio.to_thread(refresh, midas, PER_MINUTE):
        return "the data refresh failed"
    return await save_momentum(jobs) or "made"


async def run(store: ReportStore, jobs: JobService, midas: Path) -> None:
    while True:
        try:
            result = await run_if_due(store, jobs, midas, datetime.now(UTC))
            if result not in ("early", "saved"):
                log.warning("Weekly momentum report: %s", result)
        except Exception as exc:  # noqa: BLE001 - tried again next hour
            log.warning("Weekly momentum report failed: %s", type(exc).__name__)
        await asyncio.sleep(LOOK_SECONDS)
