"""The weekly job, and the dating of daily bars it relies on. No network."""

import asyncio
from datetime import date

from midas_web.market.prices import _closes
from midas_web.reporting.jobs import JobService
from midas_web.reporting.weekly_job import save_momentum
from test_jobs import FakeClient

FRIDAY = date(2026, 12, 4)
MONDAY = date(2026, 12, 7)


def test_the_weekly_job_says_when_the_agent_cannot_do_it() -> None:
    client = FakeClient()
    client.down = True
    problem = asyncio.run(save_momentum(JobService(client), pause=0))
    assert problem is not None and "did not complete" in problem


def test_a_bar_stamped_the_evening_before_belongs_to_the_next_day() -> None:
    bars = [{"t": 1796360400000, "c": 728.08}, {"t": 1796608800000, "c": 721.14}]
    assert _closes({"results": bars}) == {FRIDAY: 728.08, MONDAY: 721.14}
