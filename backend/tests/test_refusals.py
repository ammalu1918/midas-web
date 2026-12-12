"""Why the agent refused a report, in this app's own words."""

import pytest
from midas_web.reporting.a2a_client import AgentTask
from test_jobs import ALICE, make


@pytest.mark.parametrize(("reason", "shown"), [
    ("unknown_ticker", "That ticker was not found. Check the symbol."),
    ("busy", "The data is being updated. Try again when that finishes."),
    ("stale_data", "The stored data is not current enough. Refresh the data and try again."),
    ("something_new", "That ticker is not covered."),
    (None, "That ticker is not covered."),
])
async def test_refusal_message(reason: str | None, shown: str) -> None:
    svc, client = make()
    job = await svc.start_ticker(ALICE, "DOX")
    client.tasks["t-1"] = AgentTask("rejected", None, "internal detail", reason=reason)
    assert (await svc.get(job.id, ALICE)).message == shown
