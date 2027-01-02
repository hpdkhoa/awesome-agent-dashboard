"""A restart never cuts a session's sub agents; a session a restart did cut goes on by itself (session d0e77756,
2027-01-02: a restart waiter restarted the bridge at 01:53 "when no run is going", counting only run rows; the
Office session's process died with 3 sub agents at work and nothing ran until the owner wrote at 08:13: "why stopped
and why need restart all the time? why not run straight when it is inside my box only?"). The logs here are made up
in the shape of the real one (no owner text in the repo)."""
import json
import os

from agent_bridge.cutagents import BLOCK_HEAD, open_agents
from agent_bridge.health import Health
from agent_bridge.restartsafe import LIVE_FILE, RESTART_NOTE, after_restart, busy, busy_line, write_live
from test_runs import cmd, setup

SID = "d0e77756-0000-4000-8000-000000000001"
DEAD = 4_000_000  # no such process id on Windows or Linux


def _a(tid, name, desc):
    return {"type": "assistant", "timestamp": "2027-01-01T12:00:00Z", "message": {"content": [
        {"type": "tool_use", "id": tid, "name": name, "input": {"description": desc, "to": desc}}]}}


def _r(tid, text, ok=True):
    return {"type": "user", "timestamp": "2027-01-01T12:00:01Z", "message": {"content": [
        {"type": "tool_result", "tool_use_id": tid, "content": [{"type": "text", "text": text}]}]},
            "toolUseResult": {"success": ok}}


def _note(aid, status, summary):
    body = (f"<task-notification><task-id>{aid}</task-id><output-file>x/{SID}/tasks/{aid}.output</output-file>"
            f"<status>{status}</status><summary>{summary}</summary></task-notification>")
    return {"type": "user", "timestamp": "2027-01-01T13:00:00Z", "message": {"content": body}}


def launched(aid):
    return (f"Async agent launched successfully. (internal) agentId: {aid} (internal ID)\n"
            "The agent is working in the background.")


def session_log(tmp_path):
    lines = [
        _a("t1", "Agent", "Houses 1-4"), _r("t1", launched("a111")),  # never notified: open
        _a("t2", "Agent", "Houses 5-8"), _r("t2", launched("a222")),  # finished: not open
        _note("a222", "completed", 'Agent "Houses 5-8" finished'),
        _a("t3", "Agent", "Typing hand"), _r("t3", launched("a333")),  # waits on its own job: open
        _note("a333", "completed", 'Agent "Typing hand" is waiting on its own background work'),
        _a("t4", "Agent", "Cut then resumed"), _r("t4", launched("a444")),  # the limit cut it, a resume went on: open
        _note("a444", "failed", "Agent \"Cut then resumed\" failed: You've hit your 5-hour limit (error type rate_limit)"),
        _a("s4", "SendMessage", "a444"), _r("s4", "sent"),
        _a("t5", "Agent", "Stopped"), _r("t5", launched("a555")),  # stopped: not open
        _note("a555", "killed", 'Agent "Stopped" was stopped by Claude'),
    ]
    p = tmp_path / "logs" / "proj" / f"{SID}.jsonl"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("\n".join(json.dumps(x) for x in lines) + "\n", encoding="utf-8")
    return p


class FakeLive:
    def __init__(self, pid, tasks, alive=True):
        self.pid, self.tasks, self._alive, self.cur, self.last, self.cwd = pid, tasks, alive, None, "r1", "K:/w"

    def alive(self):
        return self._alive


def test_open_agents_lists_launched_waiting_and_resumed_agents(tmp_path):
    got = [a["id"] for a in open_agents(session_log(tmp_path))]
    assert got == ["a111", "a333", "a444"]


def test_the_live_file_lists_live_processes_and_their_jobs(tmp_path):
    write_live(tmp_path, {SID: FakeLive(123, 3), "gone": FakeLive(9, 1, alive=False)}, bridge_pid=7)
    d = json.loads((tmp_path / LIVE_FILE).read_text(encoding="utf-8"))
    assert d["bridgePid"] == 7 and [s["sessionId"] for s in d["sessions"]] == [SID]
    assert d["sessions"][0] == {"sessionId": SID, "pid": 123, "tasks": 3, "row": "r1", "cwd": "K:/w"}


def test_busy_counts_open_rows_and_live_sessions_with_jobs(tmp_path, monkeypatch):
    store, runs, work = setup(tmp_path, monkeypatch)
    data = tmp_path / "data"
    data.mkdir()
    assert busy(store, data, procs_fn=list)["busy"] is False
    # the 01:53 case: no open row, a live process with 3 sub agents at work -> busy
    write_live(data, {SID: FakeLive(os.getpid(), 3)})
    b = busy(store, data, procs_fn=list)
    assert b["busy"] and b["rows"] == [] and b["liveWithJobs"][0]["tasks"] == 3
    assert "live sessions with background jobs" in busy_line(b)
    write_live(data, {SID: FakeLive(os.getpid(), 0)})  # live but idle: not busy
    assert busy(store, data, procs_fn=list)["busy"] is False
    # a bridge on older code writes no live.json: its live claude processes still count
    b = busy(store, data, procs_fn=lambda: [{"pid": 77, "sessionId": SID}])
    assert b["busy"] and "live claude processes of the bridge" in busy_line(b)
    cmd(store, "r9", status="running", action="message")
    assert busy(store, data, procs_fn=list)["rows"][0]["id"] == "r9"


def test_a_session_the_restart_cut_goes_on_by_itself(tmp_path, monkeypatch):
    store, runs, work = setup(tmp_path, monkeypatch)
    session_log(tmp_path)
    data = tmp_path / "data"
    data.mkdir()
    cmd(store, "r1", status="done", action="message", sessionId=SID, cwd=str(work), model="claude-opus-5-5",
        effort="high")
    (data / LIVE_FILE).write_text(json.dumps({"sessions": [
        {"sessionId": SID, "pid": DEAD, "tasks": 3, "row": "r1", "cwd": str(work)}]}), encoding="utf-8")
    log = after_restart(runs, data)
    rows = [c for c in store.where("commands", "status", "new") if c.get("sessionId") == SID]
    assert len(rows) == 1 and "continued as" in log[0]
    n = rows[0]
    assert n["action"] == "message" and n["auto"] == "restart" and n["model"] == "claude-opus-5-5"
    assert n["prompt"].startswith(RESTART_NOTE + BLOCK_HEAD + "\nA bridge restart cut these sub agents")
    assert all(f"- {i}: " in n["prompt"] for i in ("a111", "a333", "a444")) and "a222" not in n["prompt"]
    assert not (data / LIVE_FILE).exists()  # read once
    assert after_restart(runs, data) == []  # a second start continues nothing


def test_no_continue_when_the_process_lives_or_a_run_already_goes_on(tmp_path, monkeypatch):
    store, runs, work = setup(tmp_path, monkeypatch)
    session_log(tmp_path)
    data = tmp_path / "data"
    data.mkdir()
    cmd(store, "w1", status="new", action="message", sessionId=SID)
    (data / LIVE_FILE).write_text(json.dumps({"sessions": [
        {"sessionId": SID, "pid": DEAD, "tasks": 2, "row": "r1"},
        {"sessionId": "alive-1", "pid": os.getpid(), "tasks": 2, "row": "r2"},
        {"sessionId": "idle-1", "pid": DEAD, "tasks": 0, "row": "r3"}]}), encoding="utf-8")
    log = after_restart(runs, data)
    assert len(log) == 1 and "already goes on" in log[0]
    assert [c["id"] for c in store.where("commands", "status", "new")] == ["w1"]


def test_the_page_restart_waits_for_live_sessions_with_jobs(tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    gone, slept = [], []

    class R:
        live = {SID: FakeLive(os.getpid(), 3)}

    h = Health(tmp_path, data, "PC", runs=R, exit_fn=lambda: gone.append(1),
               pull_fn=lambda r: {"pulled": False, "line": "up to date"})
    assert h.live_jobs()[0]["tasks"] == 3

    def sleep(s):
        slept.append(s)
        if len(slept) == 2:
            R.live[SID].tasks = 0  # the sub agents finished

    h.sleep_fn = sleep
    h._go()
    assert gone == [1] and len(slept) == 2  # it exited only after the jobs ended
