"""Refresh the agent's data, then save the week's momentum top 10, with nobody signed in.

    uv run --project backend --env-file backend/.env python -m midas_web.reporting.weekly_job --midas ../midas

Exit code 1, with the reason printed, when either step fails. The agent server must be running.
"""

import argparse
import asyncio
import os
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

from midas_web.core.config import Settings
from midas_web.core.store import ReportStore
from midas_web.reporting.a2a_client import A2AClient
from midas_web.reporting.jobs import DEFAULT_SHORTLIST, FINAL, JobService

OWNER = "weekly-job"
WAIT_SECONDS = 1800


def refresh(midas: Path, per_minute: int) -> bool:
    # The refresh reads its own keys from midas/.env, not this app's.
    env = {k: v for k, v in os.environ.items() if k not in ("POLYGON_API_KEY", "VIRTUAL_ENV")}
    command = ["uv", "run", "--env-file", ".env", "python", "scripts/refresh.py",
               "--db", "picks.duckdb", "--polygon-per-minute", str(per_minute)]
    return subprocess.run(command, cwd=midas, env=env, check=False).returncode == 0


def predict(midas: Path) -> bool:
    """Make the next-month prediction list (about ten minutes); the agent then serves it."""
    env = {k: v for k, v in os.environ.items() if k not in ("POLYGON_API_KEY", "VIRTUAL_ENV")}
    command = ["uv", "run", "--env-file", ".env", "python", "scripts/predict_latest.py",
               "--db", "picks.duckdb"]
    return subprocess.run(command, cwd=midas, env=env, check=False).returncode == 0


async def save_momentum(service: JobService, pause: float = 10.0) -> str | None:
    """None when the report is saved, else what went wrong."""
    job = await service.start_weekly(OWNER, DEFAULT_SHORTLIST, mode="momentum")
    for _ in range(int(WAIT_SECONDS / max(pause, 1))):
        if job.status in FINAL:
            break
        await asyncio.sleep(pause)
        job = await service.get(job.id, OWNER)
    if job.status != "completed":
        return f"the report did not complete ({job.status}): {job.message or 'no reason given'}"
    await service.poll_unfinished()  # retries a save that failed
    return None if job.saved else "the report could not be saved"


async def _report(settings: Settings) -> str | None:
    agent = A2AClient(settings.a2a_url, settings.a2a_token, environment=settings.environment())
    store = ReportStore(settings.database_url)
    try:
        return await save_momentum(JobService(agent, store=store))
    finally:
        await agent.aclose()
        store.close()


def main() -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    ap.add_argument("--midas", type=Path, required=True, help="the midas checkout")
    ap.add_argument("--polygon-per-minute", type=int, default=600)
    args = ap.parse_args()
    print(f"weekly job started {datetime.now(UTC).isoformat(timespec='seconds')}", flush=True)
    if not refresh(args.midas.resolve(), args.polygon_per_minute):
        print("FAILED: the data refresh failed; no report was requested", file=sys.stderr)
        return 1
    problem = asyncio.run(_report(Settings.from_env()))
    if problem:
        print(f"FAILED: {problem}", file=sys.stderr)
        return 1
    print("momentum top 10 saved")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
