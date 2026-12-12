import json
from datetime import date
from typing import Any

import httpx
import pytest
from midas_web.reporting.a2a_client import A2AClient, AgentTask, AgentUnavailable

TOKEN = "s3cr3t-token-value"
URL = "http://agent.internal:9999/"


def make(
    handler: Any, token: str | None = TOKEN
) -> tuple[A2AClient, list[httpx.Request]]:
    seen: list[httpx.Request] = []

    def wrapped(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        result = handler(request)
        assert isinstance(result, httpx.Response)
        return result

    http = httpx.AsyncClient(transport=httpx.MockTransport(wrapped))
    return A2AClient(URL, token, http), seen


def rpc(result: Any) -> httpx.Response:
    return httpx.Response(200, json={"jsonrpc": "2.0", "id": "1", "result": result})


def task(state: str, **extra: Any) -> dict[str, Any]:
    return {"id": "t1", "kind": "task", "status": {"state": state, **extra}}


async def test_submit_top_picks_request_shape() -> None:
    client, seen = make(lambda r: rpc(task("submitted")))
    assert await client.submit_top_picks(date(2026, 11, 30), 10) == "t1"
    req = seen[0]
    body = json.loads(req.content)
    assert body["jsonrpc"] == "2.0"
    assert body["method"] == "message/send"
    msg = body["params"]["message"]
    assert msg["kind"] == "message" and msg["role"] == "user" and msg["messageId"]
    assert msg["parts"] == [
        {"kind": "data", "data": {"as_of": "2026-11-30", "shortlist": 10, "team": False}}
    ]
    assert "skill" not in json.dumps(body)
    assert req.headers["authorization"] == f"Bearer {TOKEN}"
    assert str(req.url) == URL


async def test_submit_ticker_request_shape() -> None:
    client, seen = make(lambda r: rpc(task("submitted")))
    assert await client.submit_ticker("AAPL") == "t1"
    parts = json.loads(seen[0].content)["params"]["message"]["parts"]
    assert parts == [{"kind": "data", "data": {"tickers": ["AAPL"]}}]


async def test_no_authorization_header_without_token() -> None:
    client, seen = make(lambda r: rpc(task("submitted")), token=None)
    await client.submit_ticker("AAPL")
    assert "authorization" not in seen[0].headers


async def test_get_task_request_shape() -> None:
    client, seen = make(lambda r: rpc(task("working")))
    await client.get_task("t9")
    body = json.loads(seen[0].content)
    assert body["method"] == "tasks/get"
    assert body["params"] == {"id": "t9"}


@pytest.mark.parametrize("name", ["weekly-report", "ticker-report"])
async def test_completed_returns_markdown_from_artifact(name: str) -> None:
    result = task("completed")
    result["artifacts"] = [
        {"name": "other", "parts": [{"kind": "text", "text": "nope"}]},
        {"name": name, "parts": [{"kind": "text", "text": "# Report"}]},
    ]
    client, _ = make(lambda r: rpc(result))
    assert await client.get_task("t1") == AgentTask("completed", "# Report", None)


async def test_a_refusal_reason_code_is_read() -> None:
    parts = [{"kind": "text", "text": "no"}, {"kind": "data", "data": {"reason": "busy"}}]
    msg = {"role": "agent", "parts": parts}
    client, _ = make(lambda r: rpc(task("rejected", message=msg)))
    assert await client.get_task("t1") == AgentTask("rejected", None, "no", reason="busy")


@pytest.mark.parametrize("state", ["rejected", "failed"])
async def test_failure_states_carry_message(state: str) -> None:
    msg = {"role": "agent", "parts": [{"kind": "text", "text": "no data"}]}
    client, _ = make(lambda r: rpc(task(state, message=msg)))
    assert await client.get_task("t1") == AgentTask(state, None, "no data")


@pytest.mark.parametrize("state", ["submitted", "working", "canceled"])
async def test_other_states_map_through(state: str) -> None:
    client, _ = make(lambda r: rpc(task(state)))
    assert await client.get_task("t1") == AgentTask(state, None, None)


def _timeout(request: httpx.Request) -> httpx.Response:
    raise httpx.ReadTimeout("slow", request=request)


def _refused(request: httpx.Request) -> httpx.Response:
    raise httpx.ConnectError("refused", request=request)


BAD_RESPONSES = {
    "timeout": _timeout,
    "network": _refused,
    "401": lambda r: httpx.Response(401, text=f"bad {TOKEN}"),
    "500": lambda r: httpx.Response(500, text="boom"),
    "rpc-error": lambda r: httpx.Response(
        200, json={"jsonrpc": "2.0", "id": "1", "error": {"code": -1, "message": TOKEN}}
    ),
    "garbage": lambda r: httpx.Response(200, text="<html>garbage</html>"),
    "no-result": lambda r: httpx.Response(200, json={"jsonrpc": "2.0"}),
    "no-id": lambda r: rpc({"status": {"state": "working"}}),
    "list-body": lambda r: httpx.Response(200, json=[1, 2]),
}


@pytest.mark.parametrize("case", sorted(BAD_RESPONSES))
async def test_agent_unavailable_is_generic(case: str) -> None:
    client, _ = make(BAD_RESPONSES[case])
    calls = (
        lambda: client.get_task("t1"),
        lambda: client.submit_ticker("AAPL"),
        lambda: client.submit_top_picks(date(2026, 11, 30), 10),
    )
    for call in calls:
        with pytest.raises(AgentUnavailable) as exc:
            await call()
        text = str(exc.value) + repr(exc.value)
        for secret in (TOKEN, "agent.internal", "garbage", "boom"):
            assert secret not in text


@pytest.mark.parametrize(
    "result",
    [task("exploded"), task("completed"), {"id": "t1", "status": "working"}],
    ids=["unknown-state", "completed-without-artifact", "status-not-object"],
)
async def test_get_task_rejects_malformed_task(result: dict[str, Any]) -> None:
    client, _ = make(lambda r: rpc(result))
    with pytest.raises(AgentUnavailable):
        await client.get_task("t1")


async def test_injected_http_client_is_not_closed() -> None:
    http = httpx.AsyncClient(transport=httpx.MockTransport(lambda r: rpc({})))
    await A2AClient(URL, TOKEN, http).aclose()
    assert not http.is_closed
    await http.aclose()


async def test_internally_created_http_client_is_closed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    created: list[httpx.AsyncClient] = []

    class Tracking(httpx.AsyncClient):
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            super().__init__(*args, **kwargs)
            created.append(self)

    monkeypatch.setattr(httpx, "AsyncClient", Tracking)
    client = A2AClient(URL, TOKEN)
    assert len(created) == 1
    assert not created[0].is_closed
    await client.aclose()
    assert created[0].is_closed
