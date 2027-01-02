"""The sub agents the usage limit cut (run 7057853c, 2026-12-31): the 5-hour limit ended session c1146c48 and its 3
Opus sub agents with "Agent terminated early due to an API error: You've hit your 5-hour limit"; each could be resumed
with SendMessage to its id once the limit lifted, but nothing told the continued session, so they were started again
as new agents and lost their context. cut_agents reads a session's log for them; cut_block is the part of a continue's
prompt that names them and says how to resume them."""
from __future__ import annotations

import json
import re
from pathlib import Path

LOG_BYTES = 16 * 1024 * 1024  # an agent's notices may sit far back in a long session's log
BLOCK_HEAD = "## Sub agents the usage limit cut"
_NOTICE = re.compile(r"<task-notification>(.*?)</task-notification>", re.S)
_AGENT = re.compile(r'^(?:Background )?[Aa]gent "(.*?)"')
_LIMIT = re.compile(r"rate_limit|hit your [^<]*?limit|HTTP 429|usage limit", re.I)


def _tag(body: str, name: str) -> str:
    m = re.search(rf"<{name}>(.*?)</{name}>", body, re.S)
    return m.group(1).strip() if m else ""


def _limit_text(summary: str) -> str:
    """The limit's own words: "You've hit your 5-hour limit · resets 1:30am (Asia/Ho_Chi_Minh)"."""
    text = summary.split("API error: ", 1)[1] if "API error: " in summary else summary.split("failed: ", 1)[-1]
    return text.split(" (error type", 1)[0].strip()


def _texts(d: dict) -> list[str]:
    """Every text of one log line that may hold a notice: a user line (string or text blocks), a queued command."""
    if d.get("type") not in ("user", "assistant"):
        att = d.get("attachment")
        return [t for t in (d.get("content"), att.get("prompt") if isinstance(att, dict) else None) if isinstance(t, str)]
    content = (d.get("message") or {}).get("content")
    if d["type"] == "user" and isinstance(content, str):
        return [content]
    return [str(b.get("text") or "") for b in content or [] if isinstance(b, dict) and b.get("type") == "text"
            and d["type"] == "user"]


def cut_agents(log_path) -> list[dict]:
    """The sub agents of a session whose latest notice is a failure by the usage limit and that were not resumed
    (SendMessage to their id that did not fail) or finished after it. Each: id, description, when, limit, transcript
    (subagents/agent-<id>.jsonl beside the log, or "" when it is not there). Oldest cut first."""
    try:
        path = Path(log_path)
        size = path.stat().st_size
        with open(path, "rb") as f:
            f.seek(max(0, size - LOG_BYTES))
            data = f.read().decode("utf-8", "replace")
    except (OSError, TypeError):
        return []
    state: dict[str, dict] = {}  # agent id -> its latest notice
    seen: set[tuple] = set()  # one notice lands up to three times (queued, removed, user line): read once
    sends: dict[str, str] = {}  # SendMessage tool use id -> agent id
    calls: set[str] = set()  # the Agent tool uses of this session
    for raw in data.splitlines():
        try:
            d = json.loads(raw)
        except ValueError:
            continue
        if not isinstance(d, dict) or d.get("isSidechain"):
            continue
        for text in _texts(d):
            for body in _NOTICE.findall(text):
                tid, status, summary = _tag(body, "task-id"), _tag(body, "status"), _tag(body, "summary")
                name = _AGENT.match(summary)
                use = _tag(body, "tool-use-id")
                key = (tid, use, status, summary)
                # this session's own agent only: a handoff prompt quotes the old session's notices whole (session
                # c1146c48 began with two of session 3d8af6a8's, cut by the limit of 2026-12-30)
                own = path.stem in _tag(body, "output-file") or use in calls
                if not tid or not name or not own or key in seen:
                    continue
                seen.add(key)
                cut = status == "failed" and bool(_LIMIT.search(summary))
                state[tid] = {"id": tid, "description": name.group(1), "when": str(d.get("timestamp") or ""),
                              "limit": _limit_text(summary) if cut else "", "cut": cut}
        content = (d.get("message") or {}).get("content") if isinstance(d.get("message"), dict) else None
        for b in content if isinstance(content, list) else []:
            if not isinstance(b, dict):
                continue
            if d.get("type") == "assistant" and b.get("type") == "tool_use" and b.get("name") in ("Agent", "Task"):
                calls.add(str(b.get("id")))
            elif d.get("type") == "assistant" and b.get("type") == "tool_use" and b.get("name") == "SendMessage":
                to = str((b.get("input") or {}).get("to") or "")
                if to in state and state[to]["cut"]:
                    sends[str(b.get("id"))] = to
                    state[to] = {**state[to], "cut": False, "resumedBy": str(b.get("id"))}
            elif d.get("type") == "user" and b.get("type") == "tool_result" and b.get("tool_use_id") in sends:
                to = sends.pop(b["tool_use_id"])
                res = d.get("toolUseResult")
                failed = b.get("is_error") or (isinstance(res, dict) and res.get("success") is False)
                if failed and state.get(to, {}).get("resumedBy") == b["tool_use_id"]:
                    state[to] = {**state[to], "cut": True}  # the resume was refused: still cut
    folder = path.parent / path.stem / "subagents"
    out = []
    for a in state.values():
        if not a["cut"]:
            continue
        t = folder / f"agent-{a['id']}.jsonl"
        out.append({"id": a["id"], "description": a["description"], "when": a["when"], "limit": a["limit"],
                    "transcript": str(t) if t.is_file() else ""})
    return sorted(out, key=lambda a: a["when"])


def cut_block(agents: list[dict], why: str = "limit") -> str:
    """The part of a continue's prompt on the cut sub agents: one line each, then how to resume them. why: "limit"
    (the usage limit) or "restart" (a bridge restart ended the session's process)."""
    if not agents:
        return ""
    cause = "A bridge restart" if why == "restart" else "The usage limit"
    rows = [BLOCK_HEAD, f"{cause} cut these sub agents of this session; the work each did so far is saved:"]
    rows += [f"- {a['id']}: {a['description']}" + (f" (transcript {a['transcript']})" if a.get("transcript") else "")
             for a in agents]
    rows.append("Resume each one with SendMessage to its id, one message each: go on from where it stopped. Do not "
                "start a new agent for the same work. If SendMessage answers that the agent is not known (a fresh "
                "session took over), start one new agent per cut agent instead, with a handoff that names its "
                "transcript file and what it had finished.")
    return "\n".join(rows)


_LAUNCHED = re.compile(r"agentId:\s*([A-Za-z0-9]+)")
_WAITING = re.compile(r"waiting on its own background work", re.I)


def open_agents(log_path) -> list[dict]:
    """The sub agents of a session still at work when its process ended (a bridge restart, 2027-01-02): started
    (an Agent tool use whose result names its agentId) and with no notice after that ends it (completed, failed,
    killed; a "completed" that only waits on its own background work does not end it), plus those the usage limit
    cut and no resume took (cut_agents). Each: id, description, when, limit, transcript. Oldest first."""
    try:
        path = Path(log_path)
        size = path.stat().st_size
        with open(path, "rb") as f:
            f.seek(max(0, size - LOG_BYTES))
            data = f.read().decode("utf-8", "replace")
    except (OSError, TypeError):
        return []
    uses: dict[str, str] = {}  # Agent tool use id -> its description
    started: dict[str, dict] = {}  # agent id -> {description, when}
    ended: set[str] = set()
    sends: dict[str, str] = {}  # SendMessage tool use id -> agent id
    for raw in data.splitlines():
        try:
            d = json.loads(raw)
        except ValueError:
            continue
        if not isinstance(d, dict) or d.get("isSidechain"):
            continue
        content = (d.get("message") or {}).get("content") if isinstance(d.get("message"), dict) else None
        for b in content if isinstance(content, list) else []:
            if not isinstance(b, dict):
                continue
            if d.get("type") == "assistant" and b.get("type") == "tool_use" and b.get("name") in ("Agent", "Task"):
                uses[str(b.get("id"))] = str((b.get("input") or {}).get("description") or "")
            elif d.get("type") == "assistant" and b.get("type") == "tool_use" and b.get("name") == "SendMessage":
                to = str((b.get("input") or {}).get("to") or "")
                if to in started:
                    sends[str(b.get("id"))] = to
            elif d.get("type") == "user" and b.get("type") == "tool_result" and str(b.get("tool_use_id")) in sends:
                to = sends.pop(str(b.get("tool_use_id")))
                res = d.get("toolUseResult")
                if not (b.get("is_error") or (isinstance(res, dict) and res.get("success") is False)):
                    ended.discard(to)  # a resume that went through: the agent works again
            elif d.get("type") == "user" and b.get("type") == "tool_result" and str(b.get("tool_use_id")) in uses:
                c = b.get("content")
                text = c if isinstance(c, str) else " ".join(str(x.get("text") or "") for x in c or []
                                                              if isinstance(x, dict))
                m = _LAUNCHED.search(text)
                if m and "launched" in text.lower():
                    aid = m.group(1)
                    started[aid] = {"description": uses[str(b.get("tool_use_id"))], "when": str(d.get("timestamp") or "")}
                    ended.discard(aid)
        for text in _texts(d):
            for body in _NOTICE.findall(text):
                tid, status, summary = _tag(body, "task-id"), _tag(body, "status"), _tag(body, "summary")
                if tid in started and status in ("completed", "failed", "killed") and not _WAITING.search(summary):
                    ended.add(tid)
    folder = path.parent / path.stem / "subagents"
    out = {a["id"]: a for a in cut_agents(path)}
    for aid, a in started.items():
        if aid in ended or aid in out:
            continue
        t = folder / f"agent-{aid}.jsonl"
        out[aid] = {"id": aid, "description": a["description"], "when": a["when"], "limit": "",
                    "transcript": str(t) if t.is_file() else ""}
    return sorted(out.values(), key=lambda a: a["when"])
