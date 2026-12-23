"""OpenTelemetry out (the owner, 2026-12-23: "build and push the OpenTelemetry work"; the standards floor of the same
day found "OpenTelemetry out: No", tokens per run 0 of 2,355).

Each ended run is sent once as one trace, in the OTLP/HTTP JSON form, to the collector named in the bridge .env:
- OTEL_EXPORTER_OTLP_ENDPOINT: the collector's base address (http://localhost:4318); the bridge posts to
  <address>/v1/traces. Empty: the export is off and this module does nothing.
- OTEL_EXPORTER_OTLP_HEADERS: optional, key=value pairs split by commas (a collector's token).

The names follow the OpenTelemetry GenAI conventions (github.com/open-telemetry/semantic-conventions-genai, read
2026-12-23, all marked "Development", so they may still change):
- one root span "invoke_agent claude-code" per run, kind INTERNAL: gen_ai.operation.name, gen_ai.provider.name,
  gen_ai.agent.name, gen_ai.conversation.id (the session), gen_ai.request.model, gen_ai.usage.input_tokens (cached
  tokens included, as the convention says), gen_ai.usage.output_tokens, gen_ai.usage.cache_read.input_tokens,
  gen_ai.usage.cache_write.input_tokens, and error.type when the run failed or was lost;
- one child span "execute_tool <tool>" per tool call: gen_ai.tool.name, gen_ai.tool.call.id, error.type "_OTHER"
  when its result is an error.
What the convention has no name for goes under aad.* (run id, action, status, cost, plan, step, queue wait, model and
tool call counts, first reply). No prompt, reply, tool input or tool result is sent (opt-in in the convention; off).

Kept on the bridge (the owner's pick, 2026-12-23: "B: also keep every trace"): with or without an address, every
ended run's trace is stored once in the bridge's own database, collection otelTraces, one document per run (its id is
the run id), the OTLP JSON zipped. So an operator added later can be given the past traces
(python -m agent_bridge.otel send <days>), and nothing leaves this machine until an address is set.

How it runs: Exporter.scan is called in every bridge round. At most every EVERY seconds it reads the runs ended since
its cursor (a small file, otel.json, in the bridge's data folder) and posts them oldest first. A post that fails
keeps the cursor, so the run is sent again later; the wait grows from 1 minute to 10 and one line is logged per change
of state, never one per try. The first scan with an address starts at "now": old runs are not sent. Standard library
only; the post has a short timeout so a dead collector never holds the runs.
"""

from __future__ import annotations

import base64
import gzip
import hashlib
import json
import os
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from .config import REPO, data_dir, main_checkout, read_env
from .redact import redact

EVERY = 30  # seconds between two scans
BATCH = 20  # runs per scan
TIMEOUT = 4  # seconds for one post
BACKOFF = (60, 120, 300, 600)  # seconds to wait after the 1st, 2nd, 3rd and later failed post
MAX_TOOLS = 500  # tool spans per run
RUN_ACTIONS = {"start", "message", "continue", "auto_continue", "chain", "plan", "fork", "evidence", "coordinator",
               "ask_run", "personal", "local", "search", "glance"}
SCOPE = {"name": "agent_bridge.otel", "version": "1"}


def settings(env: dict | None = None) -> tuple[str, dict[str, str]]:
    """(the traces address, the headers); ("", {}) when the export is off."""
    if env is None:
        env = {**read_env(main_checkout(REPO) / ".env"), **read_env(REPO / ".env"), **os.environ}
    base = (env.get("OTEL_EXPORTER_OTLP_ENDPOINT") or "").strip().rstrip("/")
    if not base:
        return "", {}
    heads = {}
    for part in (env.get("OTEL_EXPORTER_OTLP_HEADERS") or "").split(","):
        k, sep, v = part.partition("=")
        if sep and k.strip():
            heads[k.strip()] = v.strip()
    return (base if base.endswith("/v1/traces") else base + "/v1/traces"), heads


def _when(ts) -> datetime | None:
    try:
        t = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
    except (ValueError, TypeError):
        return None
    return t if t.tzinfo else t.astimezone()


def _nano(t: datetime) -> str:
    return str(int(t.timestamp() * 1_000_000) * 1000)


def _hex(text: str, n: int) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:n]


def _attrs(d: dict) -> list[dict]:
    out = []
    for k, v in d.items():
        if v is None or v == "":
            continue
        if isinstance(v, bool):
            val = {"boolValue": v}
        elif isinstance(v, int):
            val = {"intValue": str(v)}
        elif isinstance(v, float):
            val = {"doubleValue": v}
        else:
            val = {"stringValue": str(v)}
        out.append({"key": k, "value": val})
    return out


def tool_calls(logs: Path | None, session_id: str, start: datetime, end: datetime) -> list[dict]:
    """The run's tool calls from the session log and its subagents: {id, name, start, end, error}, by start time.
    A call's start is its tool_use line's time, its end is its tool_result line's; a call with no result ends with
    the run."""
    if not logs or not session_id or not logs.is_dir():
        return []
    files: list[Path] = []
    for main in logs.glob(f"*/{session_id}.jsonl"):
        files += [main] + sorted((main.parent / session_id / "subagents").glob("*.jsonl"))
    calls: dict[str, dict] = {}
    ends: dict[str, tuple[datetime, bool]] = {}
    for path in files:
        try:
            f = open(path, "rb")
        except OSError:
            continue
        with f:
            for raw in f:
                if b'"tool_use' not in raw and b'"tool_result' not in raw:
                    continue
                try:
                    d = json.loads(raw)
                except (ValueError, UnicodeDecodeError):
                    continue
                t = _when(d.get("timestamp") or "")
                content = (d.get("message") or {}).get("content")
                if t is None or not (start <= t <= end) or not isinstance(content, list):
                    continue
                for b in content:
                    if not isinstance(b, dict):
                        continue
                    if b.get("type") == "tool_use" and b.get("id"):
                        calls.setdefault(str(b["id"]), {"id": str(b["id"]), "name": str(b.get("name") or "?"), "start": t})
                    elif b.get("type") == "tool_result" and b.get("tool_use_id"):
                        ends.setdefault(str(b["tool_use_id"]), (t, b.get("is_error") is True))
    out = []
    for cid, c in calls.items():
        e = ends.get(cid)
        out.append({**c, "end": max(e[0], c["start"]) if e else end, "error": bool(e and e[1])})
    return sorted(out, key=lambda c: (c["start"], c["id"]))[:MAX_TOOLS]


def trace(c: dict, tools: list[dict], machine: str = "") -> dict | None:
    """One run row (commands/<id>) as an OTLP JSON trace request; None when the row has no start or end time."""
    start, end = _when(c.get("startedAt")), _when(c.get("endedAt"))
    if start is None or end is None:
        return None
    end = max(end, start)
    rid = str(c.get("id") or "")
    trace_id, root_id = _hex("aad-run:" + rid, 32), _hex("aad-span:" + rid, 16)
    tel = c.get("tel") or {}
    status = str(c.get("status") or "")
    bad = status in ("failed", "lost")
    engine = str(c.get("engine") or "")
    model = str(c.get("model") or "")
    provider = engine if engine in ("ollama", "vllm", "gemini") else "anthropic" if model.startswith("claude") or not engine else ""
    agent = "claude-code" if provider == "anthropic" else (engine or "agent")
    created = _when(c.get("createdAt"))
    conv = {"gen_ai.conversation.id": c.get("sessionId")}
    a = {
        "gen_ai.operation.name": "invoke_agent",
        "gen_ai.provider.name": provider,
        "gen_ai.agent.name": agent,
        **conv,
        "gen_ai.request.model": model,
        "error.type": status if bad else None,
        "aad.run.id": rid,
        "aad.run.action": c.get("action"),
        "aad.run.status": status,
        "aad.work_type": c.get("workType"),
        "aad.plan.id": c.get("planId"),
        "aad.step.id": c.get("stepId"),
        "aad.effort": c.get("effort"),
        "aad.permission_mode": c.get("permissionMode"),
        "aad.cost_usd": float(c["costUsd"]) if isinstance(c.get("costUsd"), (int, float)) else None,
        "aad.queue_ms": max(0, round((start - created).total_seconds() * 1000)) if created else None,
    }
    if tel:
        cached = int(tel.get("cacheReadTokens") or 0) + int(tel.get("cacheWriteTokens") or 0)
        a.update({
            "gen_ai.usage.input_tokens": int(tel.get("inputTokens") or 0) + cached,
            "gen_ai.usage.output_tokens": int(tel.get("outputTokens") or 0),
            "gen_ai.usage.cache_read.input_tokens": int(tel.get("cacheReadTokens") or 0),
            "gen_ai.usage.cache_write.input_tokens": int(tel.get("cacheWriteTokens") or 0),
            "aad.model_calls": int(tel.get("modelCalls") or 0),
            "aad.tool_calls": int(tel.get("toolCalls") or 0),
            "aad.first_reply_ms": tel.get("firstReplyMs"),
            "aad.first_chunk_ms": tel.get("firstChunkMs"),
        })
    elif c.get("promptTokens") is not None:  # a local run keeps its counts on the row itself
        a.update({"gen_ai.usage.input_tokens": int(c.get("promptTokens") or 0),
                  "gen_ai.usage.output_tokens": int(c.get("outputTokens") or 0)})
    root = {"traceId": trace_id, "spanId": root_id, "name": f"invoke_agent {agent}", "kind": 1,
            "startTimeUnixNano": _nano(start), "endTimeUnixNano": _nano(end), "attributes": _attrs(a),
            "status": {"code": 2, "message": redact(str(c.get("error") or status), 200)} if bad else {"code": 1}}
    spans = [root]
    for t in tools:
        ts, te = max(t["start"], start), min(max(t["end"], t["start"]), end)
        spans.append({
            "traceId": trace_id, "spanId": _hex(f"aad-tool:{rid}:{t['id']}", 16), "parentSpanId": root_id,
            "name": f"execute_tool {t['name']}", "kind": 1,
            "startTimeUnixNano": _nano(ts), "endTimeUnixNano": _nano(max(te, ts)),
            "attributes": _attrs({"gen_ai.operation.name": "execute_tool", "gen_ai.tool.name": t["name"],
                                  "gen_ai.tool.call.id": t["id"], "gen_ai.agent.name": agent, **conv,
                                  "error.type": "_OTHER" if t["error"] else None}),
            "status": {"code": 2} if t["error"] else {"code": 1}})
    return {"resourceSpans": [{
        "resource": {"attributes": _attrs({"service.name": "agent-bridge", "host.name": machine or c.get("machine")})},
        "scopeSpans": [{"scope": SCOPE, "spans": spans}]}]}


def post(url: str, headers: dict, body: dict) -> None:
    """One OTLP/HTTP JSON post; raises OSError when the collector does not take it."""
    req = urllib.request.Request(url, data=json.dumps(body, ensure_ascii=False).encode("utf-8"), method="POST",
                                 headers={"Content-Type": "application/json", **headers})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            if not 200 <= r.status < 300:
                raise OSError(f"HTTP {r.status}")
    except urllib.error.HTTPError as e:
        raise OSError(f"HTTP {e.code}") from e
    except (urllib.error.URLError, TimeoutError, ValueError) as e:
        raise OSError(str(getattr(e, "reason", e))[:120]) from e


KEEP = "otelTraces"  # one document per run: its whole trace, zipped (the owner's pick, 2026-12-23: "B: also keep every trace")
KEEP_DAYS = 30  # how far back the first scan goes: as far as the tel back-fill went


def keep_doc(c: dict, body: dict) -> dict:
    """A run's trace as the bridge keeps it: the OTLP JSON request, gzip then base64 in z, with what finds it (the run
    id is the document's id; the trace id is the one an operator will see). Measured on 1,309 real runs: 10.8 KB a run
    raw, about 1.4 KB zipped."""
    raw = json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    spans = body["resourceSpans"][0]["scopeSpans"][0]["spans"]
    return {"id": str(c.get("id")), "traceId": spans[0]["traceId"], "machine": c.get("machine"), "sessionId": c.get("sessionId"),
            "endedAt": c.get("endedAt"), "spans": len(spans), "bytes": len(raw), "z": base64.b64encode(gzip.compress(raw)).decode("ascii")}


def unpack(doc: dict | None) -> dict | None:
    """The OTLP JSON request of a kept trace; None when the document is missing or broken."""
    try:
        return json.loads(gzip.decompress(base64.b64decode(doc["z"])))
    except (TypeError, KeyError, ValueError, OSError, EOFError):
        return None


def kept(store, run_id: str) -> dict | None:
    return unpack(store.get(f"{KEEP}/{run_id}"))


def build(c: dict, logs: Path | None, machine: str) -> dict | None:
    end = _when(c.get("endedAt"))
    start = _when(c.get("startedAt")) or end
    if end is None:
        return None
    return trace(c, tool_calls(logs, str(c.get("sessionId") or ""), start, end), machine)


class Exporter:
    """Two walks over the ended runs, each with its own cursor file (otel.json, otel-keep.json): keep (always on) stores every run's
    trace in otelTraces; export (only with an address) sends each trace to the collector, the kept one when there is."""

    def __init__(self, runs, env: dict | None = None, send=post, clock=time.time, state: Path | None = None, thread: bool = True):
        self.runs, self.send, self.clock = runs, send, clock
        self.url, self.headers = settings(env)
        self.state = state
        self.next_at, self.export_at, self.fails, self.said = 0.0, 0.0, 0, {}
        # keeping a trace reads the run's session log (0.22 s a run, measured on 2,474 real runs): it runs in its own
        # thread, with its own cursor file, so the bridge's round never waits for it
        self.use_thread, self.worker, self.keep_error, self.keep_said = thread, None, "", False

    def _state_path(self) -> Path:
        return self.state or data_dir() / "otel.json"

    def _load(self) -> dict:
        try:
            d = json.loads(self._state_path().read_text(encoding="utf-8"))
            return d if isinstance(d, dict) else {}
        except (OSError, ValueError):
            return {}

    def _save(self, cursor: str, ids: list[str]) -> None:
        p = self._state_path()
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps({"cursor": cursor, "ids": ids}), encoding="utf-8")
        os.replace(tmp, p)

    def _say(self, line: str, walk: str = "export") -> list[str]:
        if line == self.said.get(walk):
            return []
        self.said[walk] = line
        return [line]

    def pending(self, cursor: datetime, done: set[str], limit: int = 400) -> list[dict]:
        """The runs ended at or after the cursor and not yet done, oldest first. limit: the newest rows read (0: all)."""
        rows = self.runs.store.find("commands", order="endedAt", desc=True, limit=limit)
        mine = str(getattr(self.runs, "machine", "") or "")
        out = []
        for c in rows:
            t = _when(c.get("endedAt"))
            if t is None or t < cursor or str(c.get("id")) in done:
                continue
            if c.get("machine") and mine and c.get("machine") != mine:  # each box's bridge handles its own runs
                continue
            if c.get("action") in RUN_ACTIONS and c.get("startedAt") and c.get("status") in ("done", "failed", "stopped", "lost"):
                out.append((t, str(c.get("id")), c))
        return [c for _, _, c in sorted(out, key=lambda x: (x[0], x[1]))]

    def _body(self, c: dict) -> dict | None:
        return build(c, getattr(self.runs, "logs", None), str(getattr(self.runs, "machine", "") or ""))

    def scan(self) -> list[str]:
        now = self.clock()
        if now < self.next_at:
            return []
        self.next_at = now + EVERY
        log = []
        if not self.keep_said:
            self.keep_said = True
            log += [f"OpenTelemetry traces: kept on this bridge in {KEEP}, from {KEEP_DAYS} days back"]
        if self.keep_error:  # a trace not kept never stops the runs; said once per kind of fault
            log += self._say(f"OpenTelemetry traces not kept: {self.keep_error}", "keep")
        if not self.use_thread:
            self._keep_safe(now)
        elif self.worker is None or not self.worker.is_alive():
            self.worker = threading.Thread(target=self._keep_safe, args=(now,), daemon=True)
            self.worker.start()
        if self.url and now >= self.export_at:
            log += self.export(now)
        return log

    def _keep_safe(self, now: float) -> None:
        try:
            self.keep(now)
            self.keep_error = ""
        except Exception as e:  # noqa: BLE001
            self.keep_error = f"{type(e).__name__}: {redact(str(e), 160)}"

    def _keep_path(self) -> Path:
        p = self._state_path()
        return p.with_name(p.stem + "-keep.json")

    def keep(self, now: float, batch: int = BATCH) -> None:
        """Stores the trace of each ended run that has none yet, at most `batch` new ones a scan. The first scan starts
        KEEP_DAYS back; a run whose trace is kept already (python -m agent_bridge.otel keep) only moves the cursor."""
        store = self.runs.store
        try:
            st = json.loads(self._keep_path().read_text(encoding="utf-8"))
        except (OSError, ValueError):
            st = {}
        cursor = _when(st.get("cursor"))
        first = cursor is None
        if first:
            cursor = datetime.fromtimestamp(now - KEEP_DAYS * 86400, timezone.utc)
        done = set(st.get("ids") or [])
        have = set(store.stamps(KEEP)) if hasattr(store, "stamps") else None
        made = 0
        for c in self.pending(cursor, done, limit=0 if first or st.get("behind") else 400):
            rid = str(c.get("id"))
            if not (rid in have if have is not None else store.get(f"{KEEP}/{rid}")):
                if made >= batch:
                    break
                body = self._body(c)
                if body is not None:
                    store.put_many({f"{KEEP}/{rid}": keep_doc(c, body)}, log=False)
                    made += 1
            end = _when(c.get("endedAt"))
            if end > cursor:
                cursor, done = end, set()
            done.add(rid)
        behind = made >= batch  # more old runs wait: the next scan reads every row again, not only the newest 400
        if made or first or bool(st.get("behind")) != behind or cursor.isoformat() != st.get("cursor"):
            path = self._keep_path()
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps({"cursor": cursor.isoformat(), "ids": sorted(done), "behind": behind}), encoding="utf-8")
            os.replace(tmp, path)

    def export(self, now: float) -> list[str]:
        st = self._load()
        cursor = _when(st.get("cursor"))
        if cursor is None:  # the first scan: old runs are not sent (python -m agent_bridge.otel send <days> sends kept ones)
            self._save(datetime.fromtimestamp(now, timezone.utc).isoformat(timespec="seconds"), [])
            return self._say(f"OpenTelemetry export on: runs ended from now go to {self.url}")
        done = set(st.get("ids") or [])
        sent = 0
        for c in self.pending(cursor, done)[:BATCH]:
            end = _when(c.get("endedAt"))
            body = kept(self.runs.store, str(c.get("id"))) or self._body(c)
            if body is not None:
                try:
                    self.send(self.url, self.headers, body)
                except OSError as e:
                    self.fails += 1
                    wait = BACKOFF[min(self.fails, len(BACKOFF)) - 1]
                    self.export_at = now + wait
                    return self._say(f"OpenTelemetry export waits: {self.url} did not take a run ({redact(str(e), 120)}); "
                                     f"kept, next try in {wait} s or more")
                sent += 1
            if end > cursor:
                cursor, done = end, set()
            done.add(str(c.get("id")))
            self._save(cursor.isoformat(), sorted(done))
        if self.fails and sent:
            self.fails = 0
            return self._say(f"OpenTelemetry export works again: {sent} run(s) sent to {self.url}")
        return []


def keep_all(store, logs: Path | None, machine: str, days: int, now: datetime | None = None) -> dict:
    """Stores the trace of every ended run of the last `days` days that has none yet, in one go (the bridge's own scan
    does the same 20 at a time)."""
    now = now or datetime.now(timezone.utc)
    have = set(store.stamps(KEEP)) if hasattr(store, "stamps") else set()
    made = had = raw = zipped = 0
    for c in store.find("commands", order="endedAt", desc=True):
        end = _when(c.get("endedAt"))
        if end is None or (now - end).total_seconds() > days * 86400 or not c.get("startedAt"):
            continue
        if c.get("action") not in RUN_ACTIONS or c.get("status") not in ("done", "failed", "stopped", "lost"):
            continue
        if c.get("machine") and machine and c.get("machine") != machine:
            continue
        if str(c.get("id")) in have:
            had += 1
            continue
        body = build(c, logs, machine)
        if body is None:
            continue
        doc = keep_doc(c, body)
        store.put_many({f"{KEEP}/{c['id']}": doc}, log=False)
        made += 1
        raw += doc["bytes"]
        zipped += len(doc["z"])
    return {"kept_now": made, "kept_before": had, "raw_bytes": raw, "stored_bytes": zipped}


def send_kept(store, url: str, headers: dict, days: int, send=post, now: datetime | None = None) -> dict:
    """Sends the kept traces of the last `days` days to the collector: for an operator added after the runs ended."""
    now = now or datetime.now(timezone.utc)
    sent = bad = 0
    for d in store.find(KEEP, order="endedAt", desc=False):
        end = _when(d.get("endedAt"))
        body = unpack(d)
        if end is None or (now - end).total_seconds() > days * 86400 or body is None:
            continue
        try:
            send(url, headers, body)
            sent += 1
        except OSError:
            bad += 1
            if bad >= 3 and not sent:
                break
    return {"sent": sent, "not_taken": bad}


def backfill(store, logs: Path | None, days: int, now: datetime | None = None) -> dict:
    """Gives the ended start and message runs of the last `days` days their tel (tokens, calls, first reply) from the
    session logs, once: for the Report tab (the owner's pick, 2026-12-23: "A. Build both as shown, push", which names
    this back-fill). Only a row with no tel is written, and only its tel field. The first chunk time cannot be filled:
    a finished stream holds no times."""
    from .logs import window_cost
    from .runs import run_tel

    now = now or datetime.now(timezone.utc)
    seen = filled = no_log = 0
    for c in store.find("commands", order="endedAt", desc=True):
        end, start = _when(c.get("endedAt")), _when(c.get("startedAt"))
        if end is None or start is None or (now - end).total_seconds() > days * 86400:
            continue
        if c.get("action") not in ("start", "message") or c.get("status") not in ("done", "failed", "stopped", "lost") or c.get("tel"):
            continue
        seen += 1
        w = window_cost(logs, str(c.get("sessionId") or ""), c["startedAt"], c["endedAt"]) if c.get("sessionId") else None
        if w is None:
            no_log += 1
            continue
        store.update(f"commands/{c['id']}", {"tel": run_tel(w, c["startedAt"])})
        filled += 1
    return {"without_tel": seen, "filled": filled, "no_session_log": no_log}


TITLE = 400  # characters of a run's text in a report row


def report_rows(store, days: int = 14, now: datetime | None = None) -> dict:
    """The Report tab's rows (POST /usage {what: "report", days}; web/src/Report.tsx): the ended start and message runs
    of the last `days` days (one more day is given, since the page cuts by its own clock's day), each with only what
    the report shows: times, state, model, cost, plan, tel, and the first TITLE characters of its text with one line
    breaks and spaces (titleMore: the text is longer). One answer holds them all: a list read through the data API
    stops at 500 rows and carries every whole prompt (found 2026-12-23: 469 of about 1,300 runs reached the page)."""
    now = now or datetime.now(timezone.utc)
    days = max(1, min(int(days or 14), 31))
    out = []
    for c in store.find("commands", order="endedAt", desc=True):
        end = _when(c.get("endedAt"))
        if end is None or (now - end).total_seconds() > (days + 1) * 86400 or not c.get("startedAt"):
            continue
        if c.get("action") not in ("start", "message") or c.get("status") not in ("done", "failed", "stopped", "lost"):
            continue
        text = " ".join(str(c.get("ownerText") or c.get("prompt") or "").split())
        out.append({"id": c.get("id"), "action": c["action"], "status": c["status"], "startedAt": c["startedAt"], "endedAt": c["endedAt"],
                    "model": c.get("model"), "costUsd": c.get("costUsd"), "planId": c.get("planId"), "machine": c.get("machine"),
                    "title": redact(text, TITLE), "titleMore": len(text) > TITLE, "tel": c.get("tel")})
    return {"runs": out, "days": days, "at": now.isoformat(timespec="seconds")}


if __name__ == "__main__":  # python -m agent_bridge.otel backfill 30
    import sys

    from .config import Config
    from .store import open_store

    what, n = (sys.argv[1] if len(sys.argv) >= 2 else ""), (int(sys.argv[2]) if len(sys.argv) > 2 else 30)
    cfg = Config.load()
    if what == "backfill":
        print(json.dumps(backfill(open_store(cfg), cfg.logs, n)))
    elif what == "keep":  # every run's trace of the last n days into otelTraces, once
        print(json.dumps(keep_all(open_store(cfg), cfg.logs, cfg.machine, n)))
    elif what == "send":  # the kept traces of the last n days to OTEL_EXPORTER_OTLP_ENDPOINT
        url, heads = settings()
        print(json.dumps(send_kept(open_store(cfg), url, heads, n) if url else {"error": "OTEL_EXPORTER_OTLP_ENDPOINT is not set"}))
    else:
        print("usage: python -m agent_bridge.otel backfill|keep|send <days>")
