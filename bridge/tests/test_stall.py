"""The stall watchdog (stall.py): a running run with no output for N minutes, no tool call open, no background job and
no sub agent at work is ended; so is a running row whose process is gone. Run 255f590e (2026-12-31) stayed running 12
hours with no line after its job notices."""
import json
import os
from pathlib import Path

from agent_bridge import runs as runs_mod
from agent_bridge import stall as stall_mod
from agent_bridge.runs import Runs
from agent_bridge.stall import StallWatch, limit_minutes
from test_inbox import FakeStore


class Proc:
    pid = 777

    def __init__(self):
        self.code = None

    def poll(self):
        return self.code


def line(kind, *blocks, **extra):
    return json.dumps({"type": kind, "message": {"content": list(blocks)}, **extra}) + "\n"


def sysline(sub, **f):
    return json.dumps({"type": "system", "subtype": sub, **f}) + "\n"


def make(tmp_path, monkeypatch, lines, status="running", minutes=None):
    store = FakeStore()
    logs = tmp_path / "logs"
    (logs / "proj").mkdir(parents=True)
    r = Runs(store, "PC", [], "claude", tmp_path / "out", logs=logs, procs=lambda: [])
    killed = []
    monkeypatch.setattr(runs_mod, "_kill_tree", lambda p: (killed.append(p.pid), setattr(p, "code", -9)))
    if minutes:
        store.put_many({"meta/runs": {"stallMinutes": minutes}})
    store.put_many({"commands/r1": {"id": "r1", "machine": "PC", "action": "message", "status": status,
                                    "sessionId": "s1", "startedAt": "2027-01-01T00:00:00+00:00"}})
    out = r.out_dir / "r1.out"
    out.write_text("".join(lines), encoding="utf-8")
    p = Proc()
    r.procs["r1"] = p
    t = [out.stat().st_mtime]
    w = StallWatch(r, clock=lambda: t[0])
    return store, r, w, t, p, killed


def test_limit_default_and_setting():
    assert limit_minutes({}) == 15 and limit_minutes({"stallMinutes": 30}) == 30 and limit_minutes({"stallMinutes": "x"}) == 15


def test_a_quiet_run_with_nothing_at_work_is_ended_lost_and_sent_again(tmp_path, monkeypatch):
    store, r, w, t, p, killed = make(tmp_path, monkeypatch, [sysline("init"), line("assistant", {"type": "text", "text": "hm"})])
    reran = []
    r.rerun_lost = lambda cid: (reran.append(cid), ("r2", "sent again as r2"))[1]
    t[0] += 14 * 60
    assert w.scan(force=True) == [] and store.get("commands/r1")["status"] == "running"
    t[0] += 2 * 60
    log = w.scan(force=True)
    c = store.get("commands/r1")
    assert c["status"] == "lost" and c["error"] == stall_mod.STALL_ERROR.format(n=16) and c["stall"]["why"] == "stalled"
    assert killed == [777] and "r1" not in r.procs and reran == ["r1"] and "sent again as r2" in log[0]


def test_it_works_without_the_rerun(tmp_path, monkeypatch):
    store, r, w, t, p, killed = make(tmp_path, monkeypatch, [sysline("init")])
    monkeypatch.delattr(Runs, "rerun_lost", raising=False)
    t[0] += 20 * 60
    log = w.scan(force=True)
    assert store.get("commands/r1")["status"] == "lost" and "ended by the watchdog" in log[0]


def test_an_open_tool_call_is_a_long_command_never_a_stall(tmp_path, monkeypatch):
    store, r, w, t, p, killed = make(tmp_path, monkeypatch, [
        line("assistant", {"type": "tool_use", "id": "a", "name": "Bash", "input": {"command": "blender -b"}})])
    t[0] += 120 * 60
    assert w.scan(force=True) == [] and store.get("commands/r1")["status"] == "running" and killed == []


def test_a_background_job_or_a_sub_agent_at_work_is_never_a_stall(tmp_path, monkeypatch):
    store, r, w, t, p, killed = make(tmp_path, monkeypatch, [
        line("assistant", {"type": "tool_use", "id": "ag", "name": "Agent", "input": {"prompt": "x", "run_in_background": True}}),
        line("user", {"type": "tool_result", "tool_use_id": "ag", "content": "launched"}),
        sysline("background_tasks_changed", tasks=[{"task_id": "a1"}])])
    t[0] += 60 * 60
    assert w.scan(force=True) == [] and store.get("commands/r1")["status"] == "running"
    with open(r.out_dir / "r1.out", "a", encoding="utf-8") as f:  # the job list is empty, the agent still works
        f.write(sysline("background_tasks_changed", tasks=[]))
    t[0] = (r.out_dir / "r1.out").stat().st_mtime + 60 * 60
    assert w.scan(force=True) == [] and store.get("commands/r1")["status"] == "running"
    with open(r.out_dir / "r1.out", "a", encoding="utf-8") as f:  # its notice: nothing at work any more
        f.write(sysline("task_notification", tool_use_id="ag", status="completed"))
    t[0] = (r.out_dir / "r1.out").stat().st_mtime + 16 * 60
    assert w.scan(force=True) and store.get("commands/r1")["status"] == "lost"


def test_a_live_process_with_a_job_is_never_a_stall(tmp_path, monkeypatch):
    store, r, w, t, p, killed = make(tmp_path, monkeypatch, [sysline("init")])

    class Live:
        tasks = 1
        stream = tmp_path / "none.stream"

    p.live = Live()
    t[0] += 60 * 60
    assert w.scan(force=True) == [] and store.get("commands/r1")["status"] == "running"
    Live.tasks = 0
    assert w.scan(force=True) and store.get("commands/r1")["status"] == "lost"


def test_a_live_row_waiting_behind_another_rows_turn_is_never_a_stall(tmp_path, monkeypatch):
    store, r, w, t, p, killed = make(tmp_path, monkeypatch, [sysline("init")])

    class Live:
        tasks, cur, held = 0, "other", "r1"  # r1's message waits while the process runs another row's long command
        stream = tmp_path / "none.stream"

    p.live = Live()
    t[0] += 60 * 60
    assert w.scan(force=True) == [] and store.get("commands/r1")["status"] == "running" and killed == []
    Live.held = None  # still another row's turn
    assert w.scan(force=True) == [] and killed == []
    Live.cur = "r1"  # its own turn, quiet, nothing at work
    assert w.scan(force=True) and store.get("commands/r1")["status"] == "lost"


def test_a_quiet_run_whose_result_is_in_its_output_finishes_done(tmp_path, monkeypatch):
    store, r, w, t, p, killed = make(tmp_path, monkeypatch, [
        sysline("init"), json.dumps({"type": "result", "subtype": "success", "is_error": False, "result": "all done"}) + "\n"])
    t[0] += 16 * 60
    log = w.scan(force=True)
    assert store.get("commands/r1")["status"] == "done" and "finished from its output by the watchdog" in log[0]


def test_the_owners_minutes_setting_counts(tmp_path, monkeypatch):
    store, r, w, t, p, killed = make(tmp_path, monkeypatch, [sysline("init")], minutes=30)
    t[0] += 20 * 60
    assert w.scan(force=True) == [] and store.get("commands/r1")["status"] == "running"
    t[0] += 11 * 60
    assert w.scan(force=True) and store.get("commands/r1")["status"] == "lost"


def test_a_running_row_whose_process_is_gone_is_ended(tmp_path, monkeypatch):
    store, r, w, t, p, killed = make(tmp_path, monkeypatch, [sysline("init")])
    del r.procs["r1"]  # no entry of the bridge follows it, no pid lives
    t[0] += 60
    assert w.scan(force=True) == [] and store.get("commands/r1")["status"] == "running"  # the grace
    t[0] += 3 * 60
    w.born -= 10 * 60
    log = w.scan(force=True)
    c = store.get("commands/r1")
    assert c["status"] == "lost" and c["error"] == stall_mod.GONE_ERROR and c["stall"]["why"] == "gone" and killed == []
    assert "gone" in log[0]


def test_a_row_of_another_box_or_a_live_process_is_left_alone(tmp_path, monkeypatch):
    store, r, w, t, p, killed = make(tmp_path, monkeypatch, [sysline("init")])
    del r.procs["r1"]
    store.update("commands/r1", {"machine": "OTHER"})
    store.put_many({"commands/r3": {"id": "r3", "machine": "PC", "action": "start", "status": "running", "pid": os.getpid(),
                                    "startedAt": "2027-01-01T00:00:00+00:00"}})
    (r.out_dir / "r3.out").write_text(sysline("init"), encoding="utf-8")
    monkeypatch.setattr(runs_mod, "live_claude", lambda pid, started, slack=120.0: object() if pid else None)
    t[0] += 60 * 60
    w.born -= 60 * 60
    assert w.scan(force=True) == []
    assert store.get("commands/r1")["status"] == "running" and store.get("commands/r3")["status"] == "running"
