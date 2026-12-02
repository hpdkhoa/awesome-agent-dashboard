"""A (live process takes the next message) and B (warm fork, join back): the owner, 2026-12-02: "Build A + B, with
Beside guards"."""
import json
import sys
import time

import pytest

from agent_bridge import runs as runs_mod
from agent_bridge.runs import Runs
from agent_bridge.texts import Texts
from test_inbox import FakeStore

# A stand-in for claude in stream-json input mode: one turn per stdin line. "bg" starts a background job that ends
# after BG seconds and then runs the process's own notice turn; the process ends at stdin EOF once no job is left.
FAKE = r'''
import json, sys, threading, time, os
lock = threading.Lock()
jobs = [0]
sid = sys.argv[sys.argv.index("--session-id") + 1] if "--session-id" in sys.argv else (
    sys.argv[sys.argv.index("--resume") + 1] if "--resume" in sys.argv else "s")
def out(d):
    with lock:
        sys.stdout.write(json.dumps(d) + "\n"); sys.stdout.flush()
def turn(text, origin=None):
    out({"type": "system", "subtype": "init", "session_id": sid})
    out({"type": "assistant", "message": {"content": [{"type": "text", "text": "did: " + text}]}})
    if text.startswith("edit "):
        out({"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Edit", "input": {"file_path": text[5:]}}]}})
    r = {"type": "result", "subtype": "success", "is_error": text == "fail", "result": "did: " + text + " pid " + str(os.getpid()),
         "total_cost_usd": 0.01}
    if origin: r["origin"] = origin
    out(r)
def job():
    time.sleep(float(os.environ.get("BG", "1.5")))
    out({"type": "system", "subtype": "task_notification", "summary": "job done"})
    with lock: jobs[0] -= 1
    out({"type": "system", "subtype": "background_tasks_changed", "tasks": [{}] * jobs[0]})
    turn("notice", "task")
threads = []
for line in sys.stdin:
    text = json.loads(line)["message"]["content"].replace("[beside check]\n", "")
    if text.startswith("bg"):
        with lock: jobs[0] += 1
        out({"type": "system", "subtype": "background_tasks_changed", "tasks": [{}] * jobs[0]})
        t = threading.Thread(target=job); t.start(); threads.append(t)
    turn(text)
for t in threads: t.join()
'''


def setup(tmp_path, monkeypatch, bg="1.5"):
    fake = tmp_path / "fake_live.py"
    fake.write_text(FAKE)
    work = tmp_path / "work"
    work.mkdir()
    store = FakeStore()
    monkeypatch.setenv("BG", bg)
    monkeypatch.setattr(runs_mod, "IDLE_CLOSE", 0.5, raising=False)
    import agent_bridge.liveturn as lt
    monkeypatch.setattr(lt, "IDLE_CLOSE", 0.5)

    def popen(cmd, **kw):
        import subprocess
        return subprocess.Popen([sys.executable, str(fake), *cmd[1:]], **kw)

    logs = tmp_path / "logs"
    (logs / "proj").mkdir(parents=True)
    r = Runs(store, "PC", [("labs", str(work))], "claude", tmp_path / "out", popen=popen, logs=logs, procs=lambda: [])
    r.live_input = True
    return store, r, work


def cmd(store, cid, **f):
    store.put_many({f"commands/{cid}": {"id": cid, "machine": "PC", "status": "new", "createdAt": f"2026-12-02T00:00:0{len(store.docs) % 10}", **f}})


def until(runs, check, seconds=20):
    end = time.time() + seconds
    while time.time() < end:
        runs.step()
        if check():
            return
        time.sleep(0.1)
    raise AssertionError("timed out")


def test_a_message_goes_into_the_live_process_while_its_background_job_runs(tmp_path, monkeypatch):
    store, runs, work = setup(tmp_path, monkeypatch, bg="3")
    cmd(store, "c1", action="start", folder=str(work), prompt="bg start")
    runs.step()
    sid = store.get("commands/c1")["sessionId"]
    until(runs, lambda: store.get("commands/c1")["status"] == "done")  # its turn ended; the job still runs
    pid = store.get("commands/c1")["pid"]
    assert runs.live[sid].alive()
    cmd(store, "m2", action="message", sessionId=sid, cwd=str(work), prompt="two")
    until(runs, lambda: store.get("commands/m2")["status"] == "done", 2.5)  # before the 3 s job ends
    m2 = store.get("commands/m2")
    assert m2["pid"] == pid and m2["liveIn"] == "c1"  # the same process: no second claude on the session
    texts = Texts(None, tmp_path / "out")
    assert texts.run("c1")["text"].startswith("did: bg start")
    assert texts.run("m2")["text"].startswith("did: two")
    # the job's end runs the process's own turn: a row of its own, then the process ends
    until(runs, lambda: any(c.get("auto") == "background" and c["status"] == "done" for c in [d for p, d in store.docs.items() if p.startswith("commands/")])
          and sid not in runs.live)
    auto = next(c for c in [d for p, d in store.docs.items() if p.startswith("commands/")] if c.get("auto") == "background")
    assert auto["sessionId"] == sid and texts.run(auto["id"])["text"].startswith("did: notice")


def test_a_turn_with_no_background_job_closes_input_and_the_process_ends(tmp_path, monkeypatch):
    store, runs, work = setup(tmp_path, monkeypatch)
    cmd(store, "c1", action="start", folder=str(work), prompt="hello")
    runs.step()
    sid = store.get("commands/c1")["sessionId"]
    until(runs, lambda: store.get("commands/c1")["status"] == "done" and sid not in runs.live)
    assert store.get("commands/c1")["exitCode"] == 0


def test_a_message_with_another_model_waits_for_the_live_process(tmp_path, monkeypatch):
    store, runs, work = setup(tmp_path, monkeypatch, bg="2")
    cmd(store, "c1", action="start", folder=str(work), prompt="bg x")
    runs.step()
    sid = store.get("commands/c1")["sessionId"]
    until(runs, lambda: store.get("commands/c1")["status"] == "done")
    cmd(store, "m2", action="message", sessionId=sid, cwd=str(work), prompt="two", model="claude-haiku-5-5")
    runs.step()
    assert store.get("commands/m2")["status"] == "waiting" and store.get("commands/m2")["waitReason"] == "turn"
    until(runs, lambda: store.get("commands/m2")["status"] == "done", 30)  # after the process ended: its own process
    assert store.get("commands/m2")["pid"] != store.get("commands/c1")["pid"]


def test_a_failed_turn_in_a_live_process_fails_only_its_row(tmp_path, monkeypatch):
    store, runs, work = setup(tmp_path, monkeypatch, bg="2")
    cmd(store, "c1", action="start", folder=str(work), prompt="bg x")
    runs.step()
    sid = store.get("commands/c1")["sessionId"]
    until(runs, lambda: store.get("commands/c1")["status"] == "done")
    cmd(store, "m2", action="message", sessionId=sid, cwd=str(work), prompt="fail")
    until(runs, lambda: store.get("commands/m2")["status"] == "failed")
    assert store.get("commands/c1")["status"] == "done"
