"""Token counts: kept from the agent's record and listed to those who may see the report."""

from pathlib import Path

from midas_web.reporting.record import parse_record
from test_decisions import app, name, parsed, record
from test_history import saved
from test_reports_api import sign_in

ME, OTHER = "a@x.com", "b@x.com"  # the first is allowed to sign in

USAGE = {"model": "claude-sonnet-5-5", "calls": 3, "input_tokens": 54000, "cache_write_tokens": 0,
         "cache_read_tokens": 0, "output_tokens": 4000, "cost_usd": 0.148}


def test_the_record_keeps_the_usage() -> None:
    assert parsed(name("AAA"), usage=USAGE)["usage"] == USAGE
    assert parsed(name("AAA"))["usage"] is None
    assert parse_record(record(name("AAA"), usage={**USAGE, "calls": -1})) is None


def test_usage_is_listed_without_other_users_ticker_reports(tmp_path: Path) -> None:
    client, verifier, store = app(tmp_path / "r.db")
    store.save(saved("w", owner=OTHER, shortlist=10, team=False,
                     record=parsed(name("AAA"), usage=USAGE)))
    store.save(saved("mine", kind="ticker", owner=ME))
    store.save(saved("theirs", kind="ticker", owner=OTHER, record=parsed(name("AAA"), usage=USAGE)))
    assert client.get("/api/token-usage").status_code == 401
    sign_in(client, verifier, ME)
    resp = client.get("/api/token-usage")
    found = {r["id"]: r for r in resp.json()["reports"]}
    assert set(found) == {"w", "mine"} and OTHER not in resp.text
    assert (found["w"]["usage"], found["w"]["mine"]) == (USAGE, False)
    assert (found["mine"]["usage"], found["mine"]["mine"]) == (None, True)
