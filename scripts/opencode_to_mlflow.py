"""Send opencode conversations to MLflow as readable traces, one trace per turn.

    uv run --project backend python scripts/opencode_to_mlflow.py            # new turns, all sessions
    uv run --project backend python scripts/opencode_to_mlflow.py --session ses_abc --dry-run

A turn is one user prompt and everything the agent did to answer it. Each trace has:
  AGENT span  the prompt (input), the final reply (output), session, directory, skills and agents used
    LLM span  one per model step: agent, model, tokens, cost, timings, finish reason, reasoning
      TOOL span  one per tool call: tool name, input, output, status, timings
        "skill: <id>"  a skill load (TOOL span), the skill text is its output
        "subagent: <agent> - <task>"  an AGENT span; the subagent's own session is nested under it,
                                      with its steps and tool calls (and so its tokens and cost)

The data comes from `opencode session export`, so nothing depends on opencode's plugin API. Turns
already sent are remembered (STATE) and skipped. Tracing the content means prompts and tool output,
including file contents the agent read, land in MLflow: keep the server local, or pass --sanitize.

By default only turns from the last 24 hours are sent (--since 7d, --since all for more).
Settings: OPENCODE_MLFLOW_URL (default http://127.0.0.1:5001), OPENCODE_MLFLOW_EXPERIMENT (default 3).
"""

import argparse
import fcntl
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import mlflow
from mlflow.entities import SpanStatusCode, SpanType
from mlflow.tracing.constant import SpanAttributeKey, TokenUsageKey

STATE = Path.home() / "mlflow-data" / "opencode-exported.json"
LOCK = STATE.with_suffix(".lock")  # one export at a time, so the same turn is never sent twice
MAX_TEXT = 20_000  # characters kept per input or output; longer text is cut with a note


def _opencode(*args: str) -> str:
    done = subprocess.run(["opencode", *args], capture_output=True, text=True, check=False)
    if done.returncode != 0:
        raise SystemExit(f"opencode {' '.join(args)} failed: {done.stderr.strip()[:300]}")
    return done.stdout


def session_ids() -> list[str]:
    """Top-level sessions of this project, newest first."""
    return re.findall(r"\bses_[A-Za-z0-9]+", _opencode("session", "list"))


def _clip(text: str) -> str:
    if len(text) <= MAX_TEXT:
        return text
    return text[:MAX_TEXT] + f"\n... [{len(text) - MAX_TEXT} more characters not shown]"


def _ns(ms: int | None, fallback: int) -> int:
    return int(ms if ms is not None else fallback) * 1_000_000


def _tool_output(state: dict[str, Any]) -> str:
    parts = [p.get("text", "") for p in state.get("content") or [] if isinstance(p, dict)]
    return _clip("\n".join(p for p in parts if p))


def turns(export: dict[str, Any]) -> list[dict[str, Any]]:
    """Split the messages into turns: a user message and the assistant steps that follow it."""
    out: list[dict[str, Any]] = []
    for m in export["messages"]:
        if m["type"] == "user":
            out.append({"user": m, "steps": [], "done": False})
        elif m["type"] == "assistant" and out:
            out[-1]["steps"].append(m)
        elif m["type"] == "idle" and out:
            out[-1]["done"] = True
    return out


def _usage(tokens: dict[str, Any]) -> dict[str, int]:
    cache = tokens.get("cache") or {}
    inp, outp = int(tokens.get("input", 0)), int(tokens.get("output", 0))
    read, write = int(cache.get("read", 0)), int(cache.get("write", 0))
    return {
        TokenUsageKey.INPUT_TOKENS: inp,
        TokenUsageKey.OUTPUT_TOKENS: outp,
        TokenUsageKey.TOTAL_TOKENS: inp + outp + read + write,
        TokenUsageKey.CACHE_READ_INPUT_TOKENS: read,
        TokenUsageKey.CACHE_CREATION_INPUT_TOKENS: write,
    }


MAX_DEPTH = 3  # subagents inside subagents, deeper than this are shown as a single span
SANITIZE = False  # set from --sanitize; also applies to subagent sessions


def _try_export(session_id: str) -> dict[str, Any] | None:
    """A session's export, or None when it cannot be read (a deleted or unfinished subagent)."""
    args = ["opencode", "session", "export", *(["--sanitize"] if SANITIZE else []), session_id]
    done = subprocess.run(args, capture_output=True, text=True, check=False)
    try:
        return json.loads(done.stdout) if done.returncode == 0 else None
    except json.JSONDecodeError:
        return None


def _child_id(part: dict[str, Any], export: dict[str, Any]) -> str | None:
    """The session a `subagent` tool call started: named in its output, else in the message that
    brought the result back (matched by agent and description)."""
    found = re.search(r"\bses_[A-Za-z0-9]+", _tool_output(part.get("state") or {}))
    if found:
        return found.group(0)
    inp = (part.get("state") or {}).get("input") or {}
    for m in export["messages"]:
        meta = m.get("metadata") or {}
        same_task = m.get("description") == inp.get("description") and meta.get("agent") in (None, inp.get("agent"))
        if m["type"] == "synthetic" and meta.get("source") == "subagent" and meta.get("childID") and same_task:
            return str(meta["childID"])
    return None


def _steps_of(export: dict[str, Any]) -> list[dict[str, Any]]:
    return [m for m in export["messages"] if m["type"] == "assistant"]


def _add_steps(parent: Any, steps: list[dict[str, Any]], export: dict[str, Any], ctx: dict[str, Any],
               t0: int, depth: int) -> int:
    """One LLM span per model step under `parent`, and a span per tool call under each step. Skill
    and subagent calls get their own names, and a subagent's session is nested under its span.
    Returns the latest end time (ms) of anything created."""
    latest = t0
    for n, step in enumerate(steps, 1):
        content = step.get("content") or []
        tool_parts = [p for p in content if p.get("type") == "tool"]
        text = "\n".join(p.get("text", "") for p in content if p.get("type") == "text")
        thinking = "\n".join(p.get("text", "") for p in content if p.get("type") == "reasoning")
        stime = {"created": t0, "completed": t0, **(step.get("time") or {})}
        model, agent = step.get("model") or {}, step.get("agent") or "?"
        ctx["agents"].add(agent)
        llm = mlflow.start_span_no_context(
            name=f"step {n} ({agent}): {model.get('id', 'unknown model')}", span_type=SpanType.LLM,
            parent_span=parent,
            inputs={"step": n, "agent": agent, "tool_results_in_context": n - 1},
            attributes={
                SpanAttributeKey.MODEL: model.get("id", ""),
                SpanAttributeKey.MODEL_PROVIDER: model.get("providerID", ""),
                SpanAttributeKey.CHAT_USAGE: _usage(step.get("tokens") or {}),
                SpanAttributeKey.LLM_COST: {"total_cost": float(step.get("cost") or 0)},
                "opencode.agent": agent,
                "opencode.finish": step.get("finish"),
                "opencode.first_token_ms": stime.get("firstToken", stime["created"]) - stime["created"],
                **({"opencode.reasoning": _clip(thinking)} if thinking else {}),
            },
            start_time_ns=_ns(stime["created"], t0),
        )
        end = int(stime.get("completed", t0))
        for p in tool_parts:
            end = max(end, _add_tool(llm, p, export, ctx, stime, depth))
        llm.end(outputs={"text": _clip(text), "tool_calls": [p["name"] for p in tool_parts]},
                end_time_ns=_ns(end, t0))
        latest = max(latest, end)
    return latest


def _add_tool(llm: Any, p: dict[str, Any], export: dict[str, Any], ctx: dict[str, Any],
              stime: dict[str, Any], depth: int) -> int:
    st, tt = p.get("state") or {}, p.get("time") or {}
    inp = st.get("input") or {}
    name, kind = p.get("name", "tool"), SpanType.TOOL
    attrs: dict[str, Any] = {"opencode.tool_call_id": p.get("id"), "opencode.status": st.get("status"),
                             "opencode.metadata": json.dumps(st.get("metadata") or {})}
    if name == "skill":
        attrs["opencode.skill"] = inp.get("id", "")
        ctx["skills"].append(inp.get("id", "?"))
        name = f"skill: {inp.get('id', '?')}"
    elif name == "subagent":
        kind = SpanType.AGENT
        attrs.update({"opencode.subagent": inp.get("agent", ""), "opencode.subagent_task": inp.get("description", "")})
        ctx["subagents"].append(f"{inp.get('agent', '?')}: {inp.get('description', '')}")
        name = f"subagent: {inp.get('agent', '?')} - {inp.get('description', '')}"
        inp = {**inp, "prompt": _clip(str(inp.get("prompt", "")))}
    start = int(tt.get("ran") or tt.get("created") or stime["created"])
    span = mlflow.start_span_no_context(name=name, span_type=kind, parent_span=llm, inputs=inp,
                                        attributes=attrs, start_time_ns=_ns(start, start))
    end = int(tt.get("completed") or stime.get("completed", start))
    out: Any = _tool_output(st)
    if kind == SpanType.AGENT:
        child = _child_id(p, export)
        child_export = _try_export(child) if child and child not in ctx["seen"] and depth < MAX_DEPTH else None
        if child_export is not None:
            ctx["seen"].add(str(child))
            steps = _steps_of(child_export)
            end = max(end, _add_steps(span, steps, child_export, ctx, start, depth + 1))
            ci = child_export["info"]
            ctx["child_cost"] += float(ci.get("cost") or 0)
            replies = [x.get("text", "") for s in steps for x in s.get("content") or [] if x.get("type") == "text"]
            out = {"reply": _clip(replies[-1] if replies else ""), "session": child, "steps": len(steps),
                   "cost_usd": ci.get("cost"), "outcome": ci.get("outcome")}
            span.set_attributes({"opencode.child_session": child, "opencode.child_cost_usd": ci.get("cost")})
        elif child:
            span.set_attributes({"opencode.child_session": child, "opencode.child_export": "unavailable"})
    failed = st.get("status") not in ("completed", None)
    span.end(outputs=out, status=SpanStatusCode.ERROR if failed else SpanStatusCode.OK, end_time_ns=_ns(end, start))
    return end


def write_turn(info: dict[str, Any], turn: dict[str, Any], number: int, export: dict[str, Any]) -> str:
    """Create the trace for one turn and return its trace id."""
    user, steps = turn["user"], turn["steps"]
    t0 = user["time"]["created"]
    t_end = max([(s.get("time") or {}).get("completed", t0) for s in steps] or [t0])
    replies = [p.get("text", "") for s in steps for p in s.get("content") or [] if p.get("type") == "text"]
    final = replies[-1] if replies else ""
    cost = sum(float(s.get("cost") or 0) for s in steps)
    total = {k: sum(_usage(s.get("tokens") or {})[k] for s in steps) for k in
             (TokenUsageKey.INPUT_TOKENS, TokenUsageKey.OUTPUT_TOKENS, TokenUsageKey.TOTAL_TOKENS)}
    ctx: dict[str, Any] = {"agents": set(), "skills": [], "subagents": [], "seen": {info["id"]}, "child_cost": 0.0}

    root = mlflow.start_span_no_context(
        name=f"turn {number}: {_clip(user['text'])[:60]}", span_type=SpanType.AGENT,
        inputs={"prompt": _clip(user["text"]), "files": user.get("files") or []},
        attributes={"opencode.session": info["id"], "opencode.title": info.get("title", ""),
                    "opencode.directory": info.get("location", {}).get("directory", ""),
                    "opencode.steps": len(steps), "opencode.cost_usd": cost},
        start_time_ns=_ns(t0, t0),
    )
    end = max(t_end, _add_steps(root, steps, export, ctx, t0, 0))
    root.end(outputs={"reply": _clip(final), "tokens": total, "cost_usd": cost,
                      "subagent_cost_usd": ctx["child_cost"], "skills": ctx["skills"],
                      "subagents": ctx["subagents"], "finished": steps[-1].get("finish") if steps else None},
             attributes={SpanAttributeKey.CHAT_USAGE: {
                 TokenUsageKey.INPUT_TOKENS: total[TokenUsageKey.INPUT_TOKENS],
                 TokenUsageKey.OUTPUT_TOKENS: total[TokenUsageKey.OUTPUT_TOKENS],
                 TokenUsageKey.TOTAL_TOKENS: total[TokenUsageKey.TOTAL_TOKENS]},
                 "opencode.agents": sorted(ctx["agents"]), "opencode.skills": ctx["skills"],
                 "opencode.subagents": ctx["subagents"],
                 "opencode.total_cost_usd": cost + ctx["child_cost"]},
             end_time_ns=_ns(end, t0))
    return str(root.trace_id)


def _since_ms(value: str) -> int:
    """The earliest turn start (epoch milliseconds) to send."""
    if value == "all":
        return 0
    match = re.fullmatch(r"(\d+)([hd])", value)
    if match:
        return int(time.time() * 1000) - int(match[1]) * (3_600_000 if match[2] == "h" else 86_400_000)
    return int(value)


def main() -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    ap.add_argument("--session", action="append", help="only this session id (repeatable)")
    ap.add_argument("--all", action="store_true", help="send turns again even if already sent")
    ap.add_argument("--since", default="24h", help="only turns started after this: 24h, 7d, an epoch "
                    "in milliseconds, or 'all' (default 24h, so old chats are not uploaded by accident)")
    ap.add_argument("--dry-run", action="store_true", help="show what would be sent")
    ap.add_argument("--sanitize", action="store_true", help="ask opencode to redact file data")
    args = ap.parse_args()
    global SANITIZE
    SANITIZE = args.sanitize

    LOCK.parent.mkdir(parents=True, exist_ok=True)
    lock = LOCK.open("w")
    fcntl.flock(lock, fcntl.LOCK_EX)  # waits for another export to finish; released when we exit
    uri = os.environ.get("OPENCODE_MLFLOW_URL", "http://127.0.0.1:5001")
    experiment = os.environ.get("OPENCODE_MLFLOW_EXPERIMENT", "3")
    sent: dict[str, str] = json.loads(STATE.read_text()) if STATE.exists() else {}
    if not args.dry_run:
        mlflow.set_tracking_uri(uri)
        mlflow.set_experiment(experiment_id=experiment)

    since = _since_ms(args.since)
    made = skipped = 0
    for sid in args.session or session_ids():
        export = json.loads(_opencode("session", "export", *(["--sanitize"] if args.sanitize else []), sid))
        info = export["info"]
        for number, turn in enumerate(turns(export), 1):
            key = turn["user"]["id"]
            if turn["user"]["time"]["created"] < since:
                continue
            if not turn["done"] or not turn["steps"]:
                skipped += 1  # still running, or nothing happened yet
                continue
            if key in sent and not args.all:
                continue
            tools = sum(1 for s in turn["steps"] for p in s.get("content") or [] if p.get("type") == "tool")
            print(f"{sid} turn {number}: {len(turn['steps'])} steps, {tools} tools  {turn['user']['text'][:50]!r}")
            if not args.dry_run:
                sent[key] = write_turn(info, turn, number, export)
                made += 1
                STATE.parent.mkdir(parents=True, exist_ok=True)
                STATE.write_text(json.dumps(sent, indent=1))  # kept after every turn, so a crash resends nothing
    if not args.dry_run:
        mlflow.flush_trace_async_logging()
        STATE.parent.mkdir(parents=True, exist_ok=True)
        STATE.write_text(json.dumps(sent, indent=1))
    print(f"sent {made} trace(s), skipped {skipped} unfinished turn(s), experiment {experiment} at {uri}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
