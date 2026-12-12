"""Choosing the agent's models: what the card offers, what is sent, and one report per choice."""

import json
from datetime import date
from pathlib import Path
from typing import Any

import httpx
import pytest
from conftest import make_store
from fastapi.testclient import TestClient
from midas_web.core.config import Settings
from midas_web.main import create_app
from midas_web.reporting.a2a_client import A2AClient, ModelInfo, parse_models
from midas_web.reporting.jobs import JobService, UnknownModel
from test_auth import ENV, FakeVerifier
from test_history import NOW, saved
from test_jobs import FakeClient
from test_reports_api import HEADERS, FakeAgent, sign_in
from test_reports_api import NOW as API_NOW

URL = "http://agent.internal:9999/"
SONNET, HAIKU, OPUS = "claude-sonnet-5-5", "claude-haiku-5-5", "claude-opus-5-5"
CARD = {"x-midas-models": {"allowed": [SONNET, HAIKU, OPUS], "default": SONNET,
                           "default_analyst": ""}}
INFO = ModelInfo((SONNET, HAIKU, OPUS), SONNET, "")


def test_the_card_gives_the_choice() -> None:
    assert parse_models(CARD) == INFO


@pytest.mark.parametrize("card", [
    {}, [], None, {"x-midas-models": "x"},
    {"x-midas-models": {"allowed": [SONNET]}},  # no default
    {"x-midas-models": {"allowed": "x", "default": SONNET}},
    {"x-midas-models": {"allowed": ["a b"], "default": SONNET}},
    {"x-midas-models": {"allowed": [SONNET], "default": "x/y"}},
    {"x-midas-models": {"allowed": [SONNET], "default": SONNET, "default_analyst": "$"}},
    {"x-midas-models": {"allowed": [f"m{i}" for i in range(21)], "default": "m0"}},
])
def test_an_unusable_card_offers_no_choice(card: Any) -> None:
    assert parse_models(card) is None


async def test_the_client_asks_the_card_once_and_remembers_it() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=CARD)

    client = A2AClient(URL, "t", httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    assert await client.models() == INFO and await client.models() == INFO
    assert [str(r.url) for r in seen] == [URL + ".well-known/agent-card.json"]


async def test_a_card_that_cannot_be_read_offers_nothing_and_is_asked_again() -> None:
    calls = [0]

    def handler(request: httpx.Request) -> httpx.Response:
        calls[0] += 1
        raise httpx.ConnectError("down")

    client = A2AClient(URL, None, httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    assert await client.models() is None and await client.models() is None
    assert calls[0] == 2


async def test_models_are_sent_only_when_chosen() -> None:
    sent: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content)["params"]["message"]["parts"][0]["data"])
        return httpx.Response(200, json={"jsonrpc": "2.0", "id": "1", "result": {"id": "t"}})

    client = A2AClient(URL, None, httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    await client.submit_top_picks(date(2026, 11, 27), 10)
    await client.submit_top_picks(date(2026, 11, 27), 10, True, False, "balanced", HAIKU, OPUS)
    assert "model" not in sent[0] and "analyst_model" not in sent[0]
    assert (sent[1]["model"], sent[1]["analyst_model"]) == (HAIKU, OPUS)


class ModelClient(FakeClient):
    def __init__(self, info: ModelInfo | None = INFO) -> None:
        super().__init__()
        self.info = info
        self.named: list[tuple[str, str, bool]] = []

    async def models(self) -> ModelInfo | None:
        return self.info

    async def submit_top_picks(
        self, as_of: date, shortlist: int, team: bool = False, record_orders: bool = True,
        mode: str = "balanced", model: str = "", analyst_model: str = "",
    ) -> str:
        self.named.append((model, analyst_model, record_orders))
        return await super().submit_top_picks(as_of, shortlist, team, record_orders, mode)


def make_service(info: ModelInfo | None = INFO) -> tuple[JobService, ModelClient]:
    client = ModelClient(info)
    return JobService(client, clock=lambda: API_NOW), client


async def test_a_run_is_kept_per_choice_of_model() -> None:
    svc, client = make_service()
    plain = await svc.start_weekly("a@x.com")
    cheap = await svc.start_weekly("b@x.com", model=HAIKU)
    again = await svc.start_weekly("c@x.com", model=HAIKU)
    assert plain is not cheap and again is cheap
    assert [n[:2] for n in client.named] == [("", ""), (HAIKU, "")]
    assert (cheap.model, cheap.analyst_model) == (HAIKU, "")


async def test_choosing_what_the_agent_would_use_anyway_shares_the_report() -> None:
    svc, client = make_service()
    plain = await svc.start_weekly("a@x.com")
    assert await svc.start_weekly("b@x.com", model=SONNET) is plain  # the default model
    assert len(client.named) == 1


async def test_the_analyst_model_counts_only_for_a_team() -> None:
    svc, client = make_service()
    single = await svc.start_weekly("a@x.com", model=HAIKU, analyst_model=OPUS)
    assert single.analyst_model == ""
    team = await svc.start_weekly("b@x.com", team=True, model=HAIKU, analyst_model=OPUS)
    assert (team.model, team.analyst_model) == (HAIKU, OPUS)
    assert client.named[-1][:2] == (HAIKU, OPUS)
    same = await svc.start_weekly("c@x.com", team=True, model=HAIKU, analyst_model=HAIKU)
    assert same.analyst_model == ""  # a tier equal to the model is no tier


async def test_the_agents_default_tier_is_the_empty_choice_and_no_tier_is_explicit() -> None:
    svc, _ = make_service(ModelInfo((SONNET, HAIKU), SONNET, HAIKU))
    default = await svc.start_weekly("a@x.com", team=True)
    assert await svc.start_weekly("b@x.com", team=True, analyst_model=HAIKU) is default
    explicit = await svc.start_weekly("c@x.com", team=True, analyst_model=SONNET)
    assert explicit is not default and explicit.analyst_model == SONNET


async def test_a_run_with_a_chosen_model_leaves_the_weeks_orders_alone() -> None:
    svc, client = make_service()
    await svc.start_weekly("a@x.com", model=HAIKU)
    assert client.named == [(HAIKU, "", False)]


@pytest.mark.parametrize("info", [None, INFO])
async def test_a_model_the_agent_does_not_offer_is_refused_before_any_run(
    info: ModelInfo | None,
) -> None:
    svc, client = make_service(info)
    with pytest.raises(UnknownModel):
        await svc.start_weekly("a@x.com", model="gpt-4")
    with pytest.raises(UnknownModel):
        await svc.start_weekly("a@x.com", team=True, analyst_model="gpt-4")
    assert client.named == []


async def test_a_rule_based_strategy_takes_no_model() -> None:
    svc, client = make_service()
    with pytest.raises(ValueError, match="mode"):
        await svc.start_weekly("a@x.com", mode="momentum", model=HAIKU)
    assert client.named == []


def test_the_store_keeps_a_weekly_report_per_choice_of_model(tmp_path: Path) -> None:
    store = make_store(tmp_path / "r.db")
    week = date(2026, 11, 27)
    plain = saved("plain", as_of=week, shortlist=10, team=False)
    cheap = saved("cheap", as_of=week, shortlist=10, team=False, model=HAIKU)
    tier = saved("tier", as_of=week, shortlist=10, team=True, model=HAIKU, analyst_model=OPUS)
    for report in (plain, cheap, tier):
        store.save(report)
    found = store.find_weekly
    assert found(week, 10, False) is not None and found(week, 10, False).id == "plain"  # type: ignore[union-attr]
    got = found(week, 10, False, "balanced", HAIKU)
    assert got is not None and (got.id, got.model, got.analyst_model) == ("cheap", HAIKU, "")
    got = found(week, 10, True, "balanced", HAIKU, OPUS)
    assert got is not None and got.id == "tier" and got.analyst_model == OPUS
    assert found(week, 10, False, "balanced", OPUS) is None
    later = date(2026, 12, 4)
    assert store.previous_weekly(later, 10, False, "balanced", HAIKU).id == "cheap"  # type: ignore[union-attr]
    assert store.previous_weekly(later, 10, False, "balanced", OPUS) is None


def test_a_report_saved_before_models_could_be_chosen_belongs_to_no_choice(tmp_path: Path) -> None:
    store = make_store(tmp_path / "r.db")
    store.save(saved("old", as_of=date(2026, 11, 27), shortlist=10, team=False))
    got = store.find_weekly(date(2026, 11, 27), 10, False)
    assert got is not None and (got.model, got.analyst_model) == ("", "")
    assert NOW  # shared fixture time


class CardAgent(FakeAgent):
    def __call__(self, request: httpx.Request) -> httpx.Response:
        if request.method == "GET":
            return httpx.Response(200, json=self.card)
        return super().__call__(request)

    card: dict[str, Any] = CARD


def api(card: dict[str, Any] | None = None) -> tuple[TestClient, CardAgent]:
    agent = CardAgent()
    if card is not None:
        agent.card = card
    http = httpx.AsyncClient(transport=httpx.MockTransport(agent))
    service = JobService(A2AClient(URL, "t", http), clock=lambda: API_NOW)
    verifier = FakeVerifier()
    client = TestClient(create_app(Settings.from_env(ENV), verifier=verifier, job_service=service),
                        follow_redirects=False)
    sign_in(client, verifier)
    return client, agent


def test_the_page_can_ask_what_may_be_chosen() -> None:
    client, _ = api()
    assert client.get("/api/models").json() == {
        "allowed": [SONNET, HAIKU, OPUS], "default": SONNET, "default_analyst": ""}
    client, _ = api({})
    assert client.get("/api/models").json() == {"allowed": [], "default": "", "default_analyst": ""}
    client.cookies.clear()
    assert client.get("/api/models").status_code == 401


def test_a_chosen_model_reaches_the_agent_and_an_unknown_one_does_not() -> None:
    client, agent = api()
    ok = client.post("/api/reports/weekly", json={"model": HAIKU}, headers=HEADERS)
    assert ok.status_code == 202 and agent.sends[0]["model"] == HAIKU
    sends = len(agent.sends)
    for body in ({"model": "gpt-4"}, {"model": "x" * 101}, {"mode": "momentum", "model": HAIKU}):
        res = client.post("/api/reports/weekly", json=body, headers=HEADERS)
        assert res.status_code == 422, body
    assert len(agent.sends) == sends


def test_a_model_is_refused_when_the_agent_offers_none() -> None:
    client, agent = api({})
    res = client.post("/api/reports/weekly", json={"model": SONNET}, headers=HEADERS)
    assert res.status_code == 422 and agent.sends == []
    assert client.post("/api/reports/weekly", json={}, headers=HEADERS).status_code == 202
