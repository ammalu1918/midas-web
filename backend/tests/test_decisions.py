"""The report-data record, ranked results, weekly changes and the stock page API."""

import sqlite3
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from conftest import database_url, make_store
from fastapi.testclient import TestClient
from legacy_sqlite import SCRIPTS
from midas_web.core.config import Settings
from midas_web.core.import_sqlite import copy
from midas_web.core.store import ReportStore
from midas_web.main import create_app
from midas_web.reporting.a2a_client import A2AClient, AgentTask
from midas_web.reporting.decisions import changes, ranked
from midas_web.reporting.jobs import JobService
from midas_web.reporting.record import MAX_NAMES, parse_record
from test_auth import ENV, FakeVerifier
from test_history import NOW, saved
from test_jobs import ALICE, BOB, FakeClient
from test_reports_api import URL, sign_in


def name(ticker: str, action: str | None = "Hold", score: float | None = 0.0, **extra: Any) -> Any:
    values: dict[str, Any] = {
        "ticker": ticker,
        "cik": "0000000001",
        "status": "researched",
        "skip_reason": None,
        "action": action,
        "score": score,
        "weight": 0.0,
        "price": 10.0,
        "price_date": "2026-11-30",
        "stop_loss": None,
        "target": None,
        "reason": f"why {ticker}",
        "bull_case": f"bull {ticker}",
        "bear_case": f"bear {ticker}",
        "citations": [
            {
                "source_id": "s1",
                "metric": "revenue",
                "value": 5.5,
                "period_date": "2026-09-30",
                "available_at": "2026-10-30",
            }
        ],
        "data": {
            "news": {"status": "used", "count": 3, "latest": "2026-11-29"},
            "prices_latest": "2026-11-30",
            "financials_latest": "2026-09-30",
        },
    }
    return {**values, **extra}


def skip(ticker: str) -> Any:
    return name(ticker, None, None, status="skipped", skip_reason="no data", price=None)


def record(*names: Any, as_of: str = "2026-11-30", **extra: Any) -> Any:
    values = {"version": 1, "as_of": as_of, "team": False, "shortlist": 10, "names": list(names)}
    return {**values, **extra}


def parsed(*names: Any, **extra: Any) -> dict[str, Any]:
    result = parse_record(record(*names, **extra))
    assert result is not None
    return result


def test_a_good_record_is_kept_and_unknown_fields_are_dropped() -> None:
    result = parsed(name("AAA", "Buy", 1, surprise="x"), skip("BBB"), surprise=1)
    assert "surprise" not in result
    assert "surprise" not in result["names"][0]
    assert result["names"][0]["score"] == 1.0
    assert result["names"][0]["citations"][0]["period_date"] == "2026-09-30"


def test_screen_facts_and_names_passed_over_are_kept() -> None:
    passed = {"ticker": "VLO", "sector": "Energy", "screen_rank": 3, "reason": "sector cap"}
    facts = {"screen_rank": 1, "sector": "Energy", "stop_distance": 0.1, "low_evidence": "thin"}
    result = parsed(name("AAA", **facts), excluded=[passed])
    assert result["excluded"] == [passed]
    assert {k: result["names"][0][k] for k in facts} == facts
    older = parsed(name("AAA"))
    assert older["excluded"] == [] and older["names"][0]["screen_rank"] is None


def test_equal_scores_are_ordered_by_screen_rank() -> None:
    names = [name("AAA", screen_rank=4), name("BBB", screen_rank=2), name("CCC")]
    assert [n["ticker"] for n in ranked(names)] == ["BBB", "AAA", "CCC"]


@pytest.mark.parametrize(
    "bad",
    [
        None,
        [],
        record(name("AAA"), version=2),
        record(name("AAA"), as_of="last week"),
        record(name("<script>")),
        record(name("AAA", "Strong buy")),
        record(name("AAA", score=float("nan"))),
        record(name("AAA", score=True)),
        record(name("AAA", score="0.5")),
        record(name("AAA", score=10**400)),
        record(name("AAA", weight=2.0)),
        record(name("AAA", screen_rank=0)),
        record(name("AAA", low_evidence="x" * 501)),
        record(name("AAA"), excluded=[{"ticker": "<b>", "sector": "E", "screen_rank": 1,
                                        "reason": "sector cap"}]),
        record(name("AAA", price=-1.0)),
        record(name("AAA", reason="x" * 20_001)),
        record(name("AAA", data={"news": {"status": "plenty"}})),
        record(*[name("AAA")] * (MAX_NAMES + 1)),
        # every field within its own limit, but too large together
        record(
            *[
                name(f"T{i}", **dict.fromkeys(
                    ("reason", "bull_case", "bear_case", "skip_reason"), "x" * 20_000))
                for i in range(MAX_NAMES)
            ]
        ),
    ],
)
def test_a_bad_record_is_unusable(bad: Any) -> None:
    assert parse_record(bad) is None


def test_a_lone_surrogate_does_not_survive() -> None:
    parsed(name("AAA", reason="bad \ud800 text"))["names"][0]["reason"].encode("utf-8")


def _agent(data: Any) -> A2AClient:
    def handle(_: httpx.Request) -> httpx.Response:
        artifacts = [
            {"name": "weekly-report", "parts": [{"kind": "text", "text": "# R"}]},
            {"name": "report-data", "parts": [{"kind": "data", "data": data}]},
        ]
        result = {"id": "t", "status": {"state": "completed"}, "artifacts": artifacts}
        return httpx.Response(200, json={"jsonrpc": "2.0", "id": "1", "result": result})

    return A2AClient(URL, None, httpx.AsyncClient(transport=httpx.MockTransport(handle)))


async def test_client_reads_the_record() -> None:
    task = await _agent(record(name("AAA"))).get_task("t")
    assert task.record == parsed(name("AAA"))


async def test_a_malformed_record_leaves_the_report_usable() -> None:
    task = await _agent({"version": 1, "names": "many"}).get_task("t")
    assert (task.state, task.markdown, task.record) == ("completed", "# R", None)


async def test_record_is_saved_and_survives_a_restart(tmp_path: Path) -> None:
    client = FakeClient()
    svc = JobService(client, clock=lambda: NOW, store=make_store(tmp_path / "r.db"))
    job = await svc.start_weekly(ALICE)
    run = parsed(name("AAA"), as_of="2026-11-27")  # the date the run asked for
    client.tasks["w-1"] = AgentTask("completed", "# W", None, record=run)
    await svc.poll_unfinished()
    stored = make_store(tmp_path / "r.db").get_visible(job.id, BOB)
    assert stored is not None and stored.record == run
    again = JobService(client, clock=lambda: NOW, store=make_store(tmp_path / "r.db"))
    assert (await again.start_weekly(BOB)).record == stored.record


def test_an_older_database_gains_the_column(tmp_path: Path) -> None:
    path = tmp_path / "r.db"
    with sqlite3.connect(path) as db:
        for script in SCRIPTS[:4]:
            db.executescript(script)
        db.execute(
            "INSERT INTO reports (id, kind, owner, as_of, created_at, completed_at, markdown,"
            " shortlist, team) VALUES ('old', 'weekly', ?, '2026-11-23', ?, ?, '# old', 10, 0)",
            (ALICE, NOW.isoformat(), NOW.isoformat()),
        )
        db.execute("PRAGMA user_version = 4")
    copy(path, database_url(), [])
    found = make_store("default").get_visible("old", ALICE)
    assert found is not None and found.record is None and found.markdown == "# old"


def test_ranked_by_score_with_skipped_last() -> None:
    names = [skip("ZZZ"), name("LOW", score=-0.5), name("NONE", None, None), name("TOP", score=0.9)]
    assert [n["ticker"] for n in ranked(names)] == ["TOP", "LOW", "NONE", "ZZZ"]


def test_changes_between_two_weeks() -> None:
    older = [name("AAA", "Hold", 0.1), name("BBB", score=0.2), name("GONE"), name("SAME", score=0.3)]
    newer = [name("AAA", "Buy", 0.6), name("BBB", score=0.4), name("NEW"), name("SAME", score=0.3)]
    found = changes(older, newer)
    assert (found["new"], found["dropped"]) == (["NEW"], ["GONE"])
    assert found["actions"] == [
        {"ticker": "AAA", "from": "Hold", "to": "Buy", "score_from": 0.1, "score_to": 0.6}
    ]
    assert [m["ticker"] for m in found["moves"]] == ["BBB"]


@pytest.mark.parametrize(
    ("before", "after", "calls"),
    [
        (name("AAA", "Buy", 0.8), skip("AAA"), ("Buy", "Skipped")),
        (skip("AAA"), name("AAA", "Buy", 0.8), ("Skipped", "Buy")),
        (name("AAA", "Buy", 0.8), name("AAA", None, 0.8), ("Buy", "No call")),
    ],
)
def test_gaining_or_losing_a_call_is_a_change(before: Any, after: Any, calls: Any) -> None:
    [change] = changes([before], [after])["actions"]
    assert (change["from"], change["to"]) == calls


def test_a_move_too_small_to_show_is_not_listed() -> None:
    assert changes([name("AAA", score=0.0951)], [name("AAA", score=0.1049)])["moves"] == []


def test_a_ticker_listed_twice_makes_the_record_unusable(
    caplog: pytest.LogCaptureFixture,
) -> None:
    assert parse_record(record(name("AAA"), name("aaa"))) is None
    assert "Unusable report-data record" in caplog.text


@pytest.mark.parametrize(
    "other", [{"team": True}, {"shortlist": 5}, {"as_of": "2026-11-23"}]
)
async def test_a_weekly_record_for_another_run_is_not_kept(tmp_path: Path, other: Any) -> None:
    client = FakeClient()
    svc = JobService(client, clock=lambda: NOW, store=make_store(tmp_path / "r.db"))
    job = await svc.start_weekly(ALICE)
    client.tasks["w-1"] = AgentTask("completed", "# W", None, parsed(name("AAA"), **other))
    await svc.poll_unfinished()
    assert job.saved and job.record is None


def test_team_runs_are_not_compared_with_single_analyst_runs(tmp_path: Path) -> None:
    client, verifier, store = app(tmp_path / "r.db")
    store.save(saved("team", as_of=LAST, shortlist=10, team=True, record=parsed(name("AAA"))))
    store.save(week("now", THIS, parsed(name("AAA"))))
    sign_in(client, verifier)
    changed = client.get("/api/reports/now/decisions").json()["changes"]
    assert changed == {"status": "no_earlier_week"}


@pytest.mark.parametrize("symbol", ["BRK-B", "BRK.B", "0001067983"])
def test_every_ranked_ticker_has_a_stock_page(tmp_path: Path, symbol: str) -> None:
    client, verifier, store = app(tmp_path / "r.db")
    store.save(saved("mine", "ticker", USER, record=parsed(name(symbol), shortlist=None)))
    sign_in(client, verifier, USER)
    assert client.get("/api/reports/mine/decisions").json()["changes"] is None
    assert len(client.get(f"/api/stocks/{symbol}").json()["entries"]) == 1


def app(path: Path) -> tuple[TestClient, FakeVerifier, ReportStore]:
    store = make_store(path)
    service = JobService(FakeClient(), clock=lambda: NOW, store=store)
    verifier = FakeVerifier()
    built = create_app(Settings.from_env(ENV), verifier=verifier, job_service=service)
    client = TestClient(built, follow_redirects=False)
    return client, verifier, store


def week(report_id: str, as_of: date, data: Any, **extra: Any) -> Any:
    return saved(report_id, as_of=as_of, shortlist=10, team=False, record=data, **extra)


THIS, LAST = date(2026, 11, 30), date(2026, 11, 23)
USER = "a@x.com"  # on the allow list


def test_decisions_need_sign_in(tmp_path: Path) -> None:
    client, _, _ = app(tmp_path / "r.db")
    assert client.get("/api/reports/x/decisions").status_code == 401
    assert client.get("/api/stocks/AAA").status_code == 401


def test_decisions_rank_and_compare(tmp_path: Path) -> None:
    client, verifier, store = app(tmp_path / "r.db")
    store.save(week("first", LAST, parsed(name("AAA", "Hold", 0.1), as_of="2026-11-23")))
    # A later run of the same earlier week, and a week with other settings, are not used.
    store.save(
        week("rerun", LAST, parsed(name("ZZZ")), completed_at=NOW + timedelta(hours=1))
    )
    store.save(saved("top5", as_of=LAST, shortlist=5, team=False, record=parsed(name("YYY"))))
    store.save(week("now", THIS, parsed(skip("CCC"), name("AAA", "Buy", 0.6))))
    sign_in(client, verifier)
    body = client.get("/api/reports/now/decisions").json()
    assert [n["ticker"] for n in body["names"]] == ["AAA", "CCC"]
    assert body["weekly"] is True and body["excluded"] == []
    compared = body["changes"]
    assert (compared["status"], compared["report_id"]) == ("compared", "first")
    assert compared["actions"][0]["to"] == "Buy"
    assert compared["new"] == ["CCC"]


def test_nothing_to_compare_with(tmp_path: Path) -> None:
    client, verifier, store = app(tmp_path / "r.db")
    store.save(week("now", THIS, parsed(name("AAA"))))
    sign_in(client, verifier)
    assert client.get("/api/reports/now/decisions").json()["changes"] == {
        "status": "no_earlier_week"
    }
    store.save(week("old", LAST, None))
    assert client.get("/api/reports/now/decisions").json()["changes"] == {
        "status": "earlier_week_not_ranked",
        "report_id": "old",
        "as_of": "2026-11-23",
    }
    assert client.get("/api/reports/old/decisions").json() == {"available": False}


def test_another_users_ticker_report_stays_hidden(tmp_path: Path) -> None:
    client, verifier, store = app(tmp_path / "r.db")
    store.save(saved("theirs", "ticker", "b@x.com", record=parsed(name("AAPL"), shortlist=None)))
    sign_in(client, verifier, USER)
    assert client.get("/api/reports/theirs/decisions").status_code == 404
    assert client.get("/api/stocks/AAPL").json() == {
        "symbol": "AAPL",
        "entries": [],
        "latest": None,
    }


def test_stock_history_newest_first_with_latest_researched_cases(tmp_path: Path) -> None:
    client, verifier, store = app(tmp_path / "r.db")
    store.save(week("old", LAST, parsed(name("AAPL", "Hold", 0.1), as_of="2026-11-23")))
    store.save(week("new", THIS, parsed(skip("AAPL"))))
    store.save(
        saved(
            "mine",
            "ticker",
            USER,
            record=parsed(name("AAPL", "Buy", 0.7), as_of="2026-11-27", shortlist=None),
        )
    )
    sign_in(client, verifier, USER)
    body = client.get("/api/stocks/aapl").json()
    assert [e["report_id"] for e in body["entries"]] == ["new", "mine", "old"]
    assert body["latest"]["report_id"] == "mine"
    assert body["latest"]["name"]["citations"][0]["metric"] == "revenue"
    assert "owner" not in str(body) and USER not in str(body)
    assert client.get("/api/stocks/not a ticker").status_code == 422


def headline(title: str = "Acme CEO resigns", **extra: Any) -> Any:
    values = {
        "title": title,
        "publisher": "Benzinga",
        "url": "https://example.com/a",
        "available_at": "2026-11-29",
        "claims": ["ceo_departure"],
    }
    return {**values, **extra}


def with_headlines(ticker: str, *headlines: Any, **extra: Any) -> Any:
    news = {"status": "none", "count": 0, "latest": None, "unconfirmed": list(headlines), **extra}
    return name(ticker, data={"news": news})


def test_unconfirmed_headlines_are_kept() -> None:
    news = parsed(with_headlines("AAA", headline(), unconfirmed_omitted=3))["names"][0]["data"]
    assert news["news"]["unconfirmed"] == [headline()]
    assert news["news"]["unconfirmed_omitted"] == 3


def test_repeated_run_fields_and_the_news_reason_are_kept() -> None:
    news = {"status": "not_used", "count": 0, "latest": None, "reason": "disabled"}
    kept = parsed(
        name("AAA", scores=[0.15, 0.25, 0.2], spread=0.1, near_threshold=True, unstable=True,
             data={"news": news})
    )["names"][0]
    assert (kept["scores"], kept["spread"]) == ([0.15, 0.25, 0.2], 0.1)
    assert kept["near_threshold"] is True and kept["unstable"] is True
    assert kept["data"]["news"]["reason"] == "disabled"


def test_a_record_from_an_older_agent_has_no_runs_and_no_reason() -> None:
    kept = parsed(name("AAA"))["names"][0]
    assert (kept["scores"], kept["spread"], kept["unstable"], kept["near_threshold"]) == (
        [], None, False, False)
    assert kept["data"]["news"]["reason"] is None


def test_an_unknown_news_reason_makes_the_record_unusable() -> None:
    news = {"status": "none", "count": 0, "latest": None, "reason": "because"}
    assert parse_record(record(name("AAA", data={"news": news}))) is None


@pytest.mark.parametrize(
    "url",
    ["javascript:alert(1)", "data:text/html,x", "//evil.test", "https://", "https://a b", "x"],
)
def test_only_web_links_are_kept(url: str) -> None:
    kept = parsed(with_headlines("AAA", headline(url=url)))["names"][0]["data"]["news"]
    assert kept["unconfirmed"][0]["url"] == ""
    assert kept["unconfirmed"][0]["title"] == "Acme CEO resigns"


def test_a_large_run_listing_many_headlines_is_still_accepted() -> None:
    many = [headline("t" * 500, url="https://example.com/" + "u" * 800) for _ in range(100)]
    assert parse_record(record(*[with_headlines(f"T{i}", *many) for i in range(20)])) is not None


def test_stock_history_counts_headlines_and_reads_older_records(tmp_path: Path) -> None:
    client, verifier, store = app(tmp_path / "r.db")
    older = parsed(name("AAA"), as_of="2026-11-23")
    del older["names"][0]["data"]["news"]["unconfirmed"]
    store.save(week("old", LAST, older))
    store.save(week("new", THIS, parsed(with_headlines("AAA", headline()))))
    sign_in(client, verifier)
    assert [e["unconfirmed"] for e in client.get("/api/stocks/AAA").json()["entries"]] == [1, 0]
    assert client.get("/api/reports/old/decisions").json()["available"] is True
