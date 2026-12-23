"""OpenTelemetry out (otel.py): an ended run becomes one trace with the GenAI names; the export is off without an
address, sends each run once, keeps a run a dead collector did not take, and never sends a prompt."""

import json
from datetime import datetime, timezone

from agent_bridge.logs import window_cost
from agent_bridge.otel import Exporter, settings, tool_calls, trace
from agent_bridge.runs import run_tel

T = lambda s: datetime.fromisoformat(s)  # noqa: E731


def log_line(kind, ts, mid, content, usage=None):
    m = {"id": mid, "model": "claude-fable-5-2", "content": content}
    if usage:
        m["usage"] = usage
    return json.dumps({"type": kind, "timestamp": ts, "sessionId": "s1", "message": m})


def write_log(tmp_path):
    d = tmp_path / "proj"
    d.mkdir()
    u = {"input_tokens": 10, "output_tokens": 20, "cache_read_input_tokens": 300,
         "cache_creation": {"ephemeral_5m_input_tokens": 40, "ephemeral_1h_input_tokens": 5}}
    (d / "s1.jsonl").write_text("\n".join([
        log_line("assistant", "2026-12-23T01:00:00Z", "old", [{"type": "tool_use", "id": "t0", "name": "Bash"}], u),
        log_line("assistant", "2026-12-23T02:00:03Z", "m1", [{"type": "tool_use", "id": "t1", "name": "Bash", "input": {"command": "secret"}}], u),
        log_line("user", "2026-12-23T02:00:05Z", "", [{"type": "tool_result", "tool_use_id": "t1", "content": "out"}]),
        log_line("assistant", "2026-12-23T02:00:06Z", "m2", [{"type": "tool_use", "id": "t2", "name": "Read"}], u),
        log_line("user", "2026-12-23T02:00:07Z", "", [{"type": "tool_result", "tool_use_id": "t2", "is_error": True, "content": "no"}]),
        log_line("assistant", "2026-12-23T02:00:08Z", "m3", [{"type": "text", "text": "done"}], u),
    ]) + "\n", encoding="utf-8")
    return tmp_path


RUN = {"id": "r1", "action": "message", "status": "done", "sessionId": "s1", "model": "claude-fable-5-2", "workType": "cc",
       "createdAt": "2026-12-23T02:00:00+00:00", "startedAt": "2026-12-23T02:00:02+00:00", "endedAt": "2026-12-23T02:00:10+00:00",
       "costUsd": 0.5, "prompt": "the owner's private prompt", "machine": "box"}


def attrs(span):
    return {a["key"]: next(iter(a["value"].values())) for a in span["attributes"]}


def test_window_cost_counts_tokens_calls_and_first_reply(tmp_path):
    w = window_cost(write_log(tmp_path), "s1", RUN["startedAt"], RUN["endedAt"])
    assert (w["input"], w["output"], w["cacheRead"], w["cacheWrite"]) == (30, 60, 900, 135)
    assert (w["messages"], w["toolCalls"]) == (3, 2)  # the old message and its tool call lie before the run
    tel = run_tel(w, RUN["startedAt"])
    assert tel == {"inputTokens": 30, "outputTokens": 60, "cacheReadTokens": 900, "cacheWriteTokens": 135,
                   "modelCalls": 3, "toolCalls": 2, "firstReplyMs": 1000}


def test_trace_has_the_genai_names_and_no_prompt(tmp_path):
    logs = write_log(tmp_path)
    tel = run_tel(window_cost(logs, "s1", RUN["startedAt"], RUN["endedAt"]), RUN["startedAt"])
    tools = tool_calls(logs, "s1", T(RUN["startedAt"]), T(RUN["endedAt"]))
    assert [(t["name"], t["error"]) for t in tools] == [("Bash", False), ("Read", True)]
    body = trace({**RUN, "tel": tel}, tools, "box")
    spans = body["resourceSpans"][0]["scopeSpans"][0]["spans"]
    root, bash, read = spans
    a = attrs(root)
    assert root["name"] == "invoke_agent claude-code" and root["kind"] == 1 and "parentSpanId" not in root
    assert a["gen_ai.operation.name"] == "invoke_agent" and a["gen_ai.provider.name"] == "anthropic"
    assert a["gen_ai.conversation.id"] == "s1" and a["gen_ai.request.model"] == "claude-fable-5-2"
    assert a["gen_ai.usage.input_tokens"] == "1065"  # 30 + 900 read + 135 written: cached tokens are included
    assert a["gen_ai.usage.output_tokens"] == "60" and a["gen_ai.usage.cache_read.input_tokens"] == "900"
    assert a["aad.queue_ms"] == "2000" and a["aad.cost_usd"] == 0.5 and "error.type" not in a
    assert int(root["endTimeUnixNano"]) - int(root["startTimeUnixNano"]) == 8_000_000_000
    assert bash["name"] == "execute_tool Bash" and bash["parentSpanId"] == root["spanId"] and bash["traceId"] == root["traceId"]
    assert int(bash["endTimeUnixNano"]) - int(bash["startTimeUnixNano"]) == 2_000_000_000
    assert attrs(read)["error.type"] == "_OTHER" and read["status"]["code"] == 2
    assert len(root["traceId"]) == 32 and len(root["spanId"]) == 16
    text = json.dumps(body)
    assert "private prompt" not in text and "secret" not in text


def test_failed_run_carries_error_type():
    body = trace({**RUN, "status": "lost", "error": "The bridge restarted"}, [])
    root = body["resourceSpans"][0]["scopeSpans"][0]["spans"][0]
    assert attrs(root)["error.type"] == "lost" and root["status"] == {"code": 2, "message": "The bridge restarted"}
    assert trace({**RUN, "endedAt": None}, []) is None


def test_settings():
    assert settings({}) == ("", {})
    assert settings({"OTEL_EXPORTER_OTLP_ENDPOINT": "http://c:4318/", "OTEL_EXPORTER_OTLP_HEADERS": "a=b, c=d=e"}) == \
        ("http://c:4318/v1/traces", {"a": "b", "c": "d=e"})
    assert settings({"OTEL_EXPORTER_OTLP_ENDPOINT": "http://c/v1/traces"})[0] == "http://c/v1/traces"


class Store:
    def __init__(self, rows):
        self.rows, self.docs, self.logged = rows, {}, []

    def find(self, coll, filters=None, order="", desc=True, limit=0, **kw):
        src = self.rows if coll == "commands" else [d for p, d in self.docs.items() if p.startswith(coll + "/")]
        return sorted((r for r in src if r.get(order)), key=lambda r: r[order], reverse=desc)[:limit or None]

    def get(self, path):
        return self.docs.get(path)

    def put_many(self, docs, log=True):
        self.docs.update(docs)
        self.logged.append(log)

    def stamps(self, coll):
        return {p.split("/", 1)[1]: (0, 0) for p in self.docs if p.startswith(coll + "/")}


class Runs:
    def __init__(self, rows, logs=None):
        self.store, self.logs, self.machine = Store(rows), logs, "box"


def at(sec):
    return datetime(2026, 12, 23, 2, 0, sec, tzinfo=timezone.utc).isoformat()


def row(i, sec, **more):
    return {"id": i, "action": "message", "status": "done", "startedAt": at(0), "endedAt": at(sec), "sessionId": "", **more}


NOW = datetime(2026, 12, 23, 2, 0, 2, tzinfo=timezone.utc).timestamp()


def test_without_an_address_nothing_is_sent_and_every_trace_is_kept_once(tmp_path):
    from agent_bridge.otel import KEEP, kept

    sent, now = [], [NOW]
    runs = Runs([row("a", 5), row("old", 1, endedAt="2026-11-01T00:00:00+00:00"), row("going", 0, endedAt=None, status="running"),
                 row("other-box", 6, machine="linux"), row("stop-cmd", 8, action="stop")])
    e = Exporter(runs, env={}, send=lambda *a: sent.append(a), clock=lambda: now[0], state=tmp_path / "o.json", thread=False)
    assert "kept on this bridge" in e.scan()[0] and sent == []
    assert list(runs.store.docs) == [f"{KEEP}/a"] and runs.store.logged == [False]  # 30 days back, this box, ended runs
    doc = runs.store.docs[f"{KEEP}/a"]
    body = kept(runs.store, "a")
    root = body["resourceSpans"][0]["scopeSpans"][0]["spans"][0]
    assert doc["traceId"] == root["traceId"] and doc["spans"] == 1 and doc["endedAt"] == at(5) and doc["bytes"] > len(doc["z"]) * 0 and "z" in doc
    assert root["name"] == "invoke_agent claude-code"
    now[0] += 31
    runs.store.rows.append(row("b", 9))
    assert e.scan() == [] and sorted(runs.store.docs) == [f"{KEEP}/a", f"{KEEP}/b"] and runs.store.logged == [False, False]  # a is not written twice
    assert kept(runs.store, "none") is None


def test_keep_catches_up_a_batch_a_scan_and_skips_what_is_kept(tmp_path):
    from agent_bridge.otel import KEEP, keep_all, send_kept

    runs = Runs([row(f"r{i:02d}", i) for i in range(1, 8)])
    got = keep_all(runs.store, None, "box", 30, now=datetime.fromtimestamp(NOW, timezone.utc))
    assert got["kept_now"] == 7 and got["kept_before"] == 0 and got["raw_bytes"] > 0
    assert keep_all(runs.store, None, "box", 30, now=datetime.fromtimestamp(NOW, timezone.utc))["kept_before"] == 7
    runs2 = Runs([row(f"r{i:02d}", i) for i in range(1, 8)])
    now = [NOW]
    e = Exporter(runs2, env={}, clock=lambda: now[0], state=tmp_path / "o.json", thread=False)
    e.keep(now[0], batch=3)
    assert sorted(runs2.store.docs) == [f"{KEEP}/r01", f"{KEEP}/r02", f"{KEEP}/r03"]
    assert not (tmp_path / "o.json").exists() and (tmp_path / "o-keep.json").exists()  # the keep walk has its own cursor file
    e.keep(now[0], batch=3)
    e.keep(now[0], batch=3)
    assert len(runs2.store.docs) == 7
    writes = len(runs2.store.logged)
    e.keep(now[0], batch=3)
    assert len(runs2.store.logged) == writes  # nothing left: no write
    taken = []
    assert send_kept(runs2.store, "http://c/v1/traces", {}, 30, send=lambda u, h, b: taken.append(b), now=datetime.fromtimestamp(NOW, timezone.utc)) == {"sent": 7, "not_taken": 0}
    assert len(taken) == 7 and taken[0]["resourceSpans"][0]["scopeSpans"][0]["spans"][0]["traceId"] == runs2.store.docs[f"{KEEP}/r01"]["traceId"]


def test_exporter_sends_each_new_run_once_and_keeps_one_a_dead_collector_refused(tmp_path):
    rows = [row("old", 1)]
    sent, now, dead = [], [NOW], [False]

    def send(url, headers, body):
        if dead[0]:
            raise OSError("refused")
        sent.append(body["resourceSpans"][0]["scopeSpans"][0]["spans"][0]["attributes"])

    ids = lambda: [next(a["value"]["stringValue"] for a in s if a["key"] == "aad.run.id") for s in sent]  # noqa: E731
    e = Exporter(Runs(rows), env={"OTEL_EXPORTER_OTLP_ENDPOINT": "http://c:4318"}, send=send, clock=lambda: now[0],
                 state=tmp_path / "o.json", thread=False)
    assert any("export on" in x for x in e.scan()) and sent == []  # the first scan starts at now: the old run is not sent
    rows += [row("b", 7), row("a", 7), row("new-not-ended", 0, endedAt=None, status="running"),
             row("stop-cmd", 8, action="stop")]
    now[0] += 31
    assert e.scan() == [] and ids() == ["a", "b"]
    now[0] += 31
    assert e.scan() == [] and ids() == ["a", "b"]  # nothing twice
    rows.append(row("c", 9))
    dead[0] = True
    now[0] += 31
    assert "waits" in e.scan()[0] and ids() == ["a", "b"]
    assert "otelTraces/c" in e.runs.store.docs  # a dead collector never stops the keeping
    now[0] += 31
    assert e.scan() == []  # inside the wait: no try, no line
    dead[0] = False
    now[0] += 31
    assert "works again" in e.scan()[0] and ids() == ["a", "b", "c"]


def test_backfill_fills_only_ended_runs_without_tel_and_only_the_tel_field(tmp_path):
    from agent_bridge.otel import backfill

    logs = write_log(tmp_path)
    rows = {"r1": dict(RUN), "has": {**RUN, "id": "has", "tel": {"outputTokens": 1}}, "nolog": {**RUN, "id": "nolog", "sessionId": "zz"},
            "going": {**RUN, "id": "going", "status": "running", "endedAt": None}, "old": {**RUN, "id": "old", "startedAt": "2026-10-01T00:00:00+00:00", "endedAt": "2026-10-01T00:01:00+00:00"},
            "stop": {**RUN, "id": "stop", "action": "stop"}}

    class S:
        def __init__(self):
            self.wrote = {}

        def find(self, coll, order="", desc=True, **kw):
            return [r for r in rows.values() if r.get(order)]

        def update(self, path, fields):
            self.wrote[path] = fields

    s = S()
    got = backfill(s, logs, 30, now=datetime(2026, 12, 23, 3, tzinfo=timezone.utc))
    assert got == {"without_tel": 2, "filled": 1, "no_session_log": 1}
    assert list(s.wrote) == ["commands/r1"] and list(s.wrote["commands/r1"]) == ["tel"]
    assert s.wrote["commands/r1"]["tel"]["outputTokens"] == 60 and s.wrote["commands/r1"]["tel"]["firstReplyMs"] == 1000


def test_report_rows_are_slim_whole_and_asked_through_usage(tmp_path):
    from agent_bridge.otel import report_rows
    from agent_bridge.usage import UsageCheck

    long = "word " * 200
    rows = [{**RUN, "tel": {"outputTokens": 5}, "prompt": "line one\n  line two", "planId": "p1"}, {**RUN, "id": "long", "ownerText": long},
            {**RUN, "id": "old", "endedAt": "2026-11-01T00:00:00+00:00"}, {**RUN, "id": "going", "status": "running", "endedAt": None},
            {**RUN, "id": "stop", "action": "stop"}] + [{**RUN, "id": f"n{i}"} for i in range(600)]

    class S:
        def find(self, coll, order="", desc=True, **kw):
            return [r for r in rows if r.get(order)]

    now = datetime(2026, 12, 23, 3, tzinfo=timezone.utc)
    got = report_rows(S(), 14, now)
    by = {r["id"]: r for r in got["runs"]}
    assert len(got["runs"]) == 602 and "old" not in by and "going" not in by and "stop" not in by  # more than the 500 cap, whole
    assert by["r1"] == {"id": "r1", "action": "message", "status": "done", "startedAt": RUN["startedAt"], "endedAt": RUN["endedAt"],
                        "model": "claude-fable-5-2", "costUsd": 0.5, "planId": "p1", "machine": "box", "title": "line one line two",
                        "titleMore": False, "tel": {"outputTokens": 5}}
    assert len(by["long"]["title"]) == 400 and by["long"]["titleMore"] is True
    u = UsageCheck(None, tmp_path / "none.json")
    try:
        u.answer({"what": "report"})
        raise AssertionError("no store: refused")
    except ValueError:
        pass
    u.store = S()
    assert len(u.answer({"what": "report", "days": 14})["runs"]) >= 602


def test_keeping_runs_in_its_own_thread_and_a_fault_is_said_once(tmp_path):
    import time as _t

    from agent_bridge.otel import KEEP

    runs = Runs([row("a", 5)])
    now = [NOW]
    e = Exporter(runs, env={}, clock=lambda: now[0], state=tmp_path / "o.json")
    assert "kept on this bridge" in e.scan()[0]
    for _ in range(100):
        if f"{KEEP}/a" in runs.store.docs:
            break
        _t.sleep(0.02)
    assert f"{KEEP}/a" in runs.store.docs
    e.worker.join(2)
    runs.store.put_many = None  # the store breaks
    runs.store.rows.append(row("b", 9))
    now[0] += 31
    assert e.scan() == []
    e.worker.join(2)
    now[0] += 31
    assert "not kept: TypeError" in e.scan()[0]
    e.worker.join(2)
    now[0] += 31
    assert e.scan() == []  # the same fault is not said again
