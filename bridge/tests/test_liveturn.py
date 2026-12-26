"""A (live process takes the next message) and B (warm fork, join back): the owner, 2026-12-02: "Build A + B, with
Beside guards"."""
import json
import os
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
import json, re, sys, threading, time, os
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
    if "edit " in text:
        out({"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Edit", "input": {"file_path": text.split("edit ", 1)[1]}}]}})
    r = {"type": "result", "subtype": "success", "is_error": text.endswith("fail"), "result": "did: " + text + " pid " + str(os.getpid()),
         "total_cost_usd": 0.01}
    if origin: r["origin"] = origin
    out(r)
    if os.environ.get("LIFE"):  # the real claude writes this after a turn's result (run d7382cec, 2026-12-25)
        out({"type": "command_lifecycle", "command_uuid": "u", "state": "completed", "session_id": sid})
def job():
    time.sleep(float(os.environ.get("BG", "1.5")))
    if not os.environ.get("LIFE"):
        out({"type": "system", "subtype": "task_notification", "summary": "job done"})
    with lock: jobs[0] -= 1
    out({"type": "system", "subtype": "background_tasks_changed", "tasks": [{}] * jobs[0]})
    if os.environ.get("LIFE"):  # an own turn that begins with lifecycle lines and init, no notice (run 8e61450a)
        out({"type": "command_lifecycle", "command_uuid": "v", "state": "started", "session_id": sid})
    turn("notice", "task")
threads = []
if "--fork-session" in sys.argv and os.environ.get("REPLAY"):
    # a resumed fork first runs the parent's pending job notice (run 15d8f509, 2026-12-03): an empty result
    out({"type": "system", "subtype": "task_notification", "summary": "parent job done"})
    out({"type": "system", "subtype": "init", "session_id": sid})
    out({"type": "result", "subtype": "success", "is_error": False, "result": ""})
for line in sys.stdin:
    text = json.loads(line)["message"]["content"]
    guarded = "<beside-turn>" in text and "--settings" in sys.argv
    text = re.sub(r"(?s)<beside-turn>.*?</beside-turn>\n\n", "", text)
    if text.startswith("touch"):
        out({"type": "result", "subtype": "success", "is_error": False, "result": "BESIDE-WAIT: turn (same file)"})
        continue
    if guarded:
        text = "guarded " + text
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


def test_a_lifecycle_line_after_a_result_opens_no_row_and_the_next_message_goes_in(tmp_path, monkeypatch):
    """Run d7382cec (2026-12-25): a late command_lifecycle line opened a row no result ended; the owner's answer waited
    behind it 61 minutes (the owner: "Check why the run is stuck?", "fix both")."""
    monkeypatch.setenv("LIFE", "1")
    store, runs, work = setup(tmp_path, monkeypatch, bg="3")
    cmd(store, "c1", action="start", folder=str(work), prompt="bg start")
    runs.step()
    sid = store.get("commands/c1")["sessionId"]
    until(runs, lambda: store.get("commands/c1")["status"] == "done")
    rows = lambda: [d for p, d in store.docs.items() if p.startswith("commands/")]
    for _ in range(5):  # the lifecycle line had time to pass: no row of its own
        runs.step()
        time.sleep(0.1)
    assert not [c for c in rows() if c.get("auto")] and runs.live[sid].idle()
    cmd(store, "m2", action="message", sessionId=sid, cwd=str(work), prompt="two")
    until(runs, lambda: store.get("commands/m2")["status"] == "done", 2.5)  # goes in, before the 3 s job ends
    assert store.get("commands/m2")["liveIn"] == "c1"
    # the job's own turn (lifecycle, init, reply, result) gets one row, which ends; then the process ends
    until(runs, lambda: any(c.get("auto") == "background" and c["status"] == "done" for c in rows()) and sid not in runs.live)
    autos = [c for c in rows() if c.get("auto")]
    assert len(autos) == 1 and Texts(None, tmp_path / "out").run(autos[0]["id"])["text"].startswith("did: notice")
    first = json.loads((tmp_path / "out" / f"{autos[0]['id']}.out").read_text().splitlines()[0])
    assert first["subtype"] == "init"
    assert not [c for c in rows() if c["status"] in ("running", "new", "waiting")]


def test_a_turn_with_no_background_job_closes_input_and_the_process_ends(tmp_path, monkeypatch):
    store, runs, work = setup(tmp_path, monkeypatch)
    cmd(store, "c1", action="start", folder=str(work), prompt="hello")
    runs.step()
    sid = store.get("commands/c1")["sessionId"]
    until(runs, lambda: store.get("commands/c1")["status"] == "done" and sid not in runs.live)
    assert store.get("commands/c1")["exitCode"] == 0


def test_a_message_with_another_setting_waits_for_the_live_process(tmp_path, monkeypatch):
    # family.py (the owner, 2026-12-27): another model on a message of the thread is not used, so the setting that
    # differs here is the mode
    store, runs, work = setup(tmp_path, monkeypatch, bg="2")
    cmd(store, "c1", action="start", folder=str(work), prompt="bg x")
    runs.step()
    sid = store.get("commands/c1")["sessionId"]
    until(runs, lambda: store.get("commands/c1")["status"] == "done")
    cmd(store, "m2", action="message", sessionId=sid, cwd=str(work), prompt="two", model="claude-haiku-5-5", mode="auto")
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


class Window:
    def __init__(self, pct):
        self.pct = pct

    def window(self):
        return None if self.pct is None else {"percent": self.pct, "resetsAt": None}


def busy_session(tmp_path, store, runs, work, monkeypatch, age=60):
    """A session with a turn that works (a fake log whose last call was `age` s ago)."""
    sid = "11111111-1111-1111-1111-111111111111"
    log = tmp_path / "logs" / "proj" / f"{sid}.jsonl"
    ts = time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(time.time() - age))
    log.write_text(json.dumps({"type": "assistant", "timestamp": ts, "message": {"usage": {"input_tokens": 5, "cache_read_input_tokens": 172000}}}) + "\n")
    store.put_many({"commands/busy": {"id": "busy", "machine": "PC", "status": "running", "sessionId": sid, "action": "message",
                                      "model": "claude-opus-5-5", "effort": "medium", "permissionMode": "manual"}})

    class Busy:
        pid = 1
        returncode = None

        def poll(self):
            return None
    runs.procs["busy"] = Busy()
    return sid


@pytest.mark.parametrize("pct,age,ok", [(30, 60, True), (60, 60, False), (30, 4000, False), (None, 60, False)])
def test_b_fork_only_when_the_window_has_room_and_the_cache_is_warm(tmp_path, monkeypatch, pct, age, ok):
    store, runs, work = setup(tmp_path, monkeypatch)
    runs.fork_turns, runs.budget = True, Window(pct)
    sid = busy_session(tmp_path, store, runs, work, monkeypatch, age)
    cmd(store, "m1", action="message", sessionId=sid, cwd=str(work), prompt="side work")
    runs.step()
    m = store.get("commands/m1")
    assert m["forkCheck"]["ok"] is ok and m["forkCheck"]["contextTokens"] == 172005
    if ok:
        assert m["status"] in ("running", "done") and m["forkOf"] == sid and m["sessionId"] != sid
    else:
        assert m["status"] == "waiting" and m["waitReason"] == "turn" and m["forkCheck"]["why"]


def test_b_two_forks_join_back_as_one_message_with_both_results(tmp_path, monkeypatch):
    store, runs, work = setup(tmp_path, monkeypatch)
    runs.fork_turns, runs.budget = True, Window(10)
    sid = busy_session(tmp_path, store, runs, work, monkeypatch)
    cmd(store, "f1", action="message", sessionId=sid, cwd=str(work), prompt="edit a.py")
    cmd(store, "f2", action="message", sessionId=sid, cwd=str(work), prompt="fail")
    until(runs, lambda: all(store.get(f"commands/{f}")["status"] in ("done", "failed") for f in ("f1", "f2")))
    joins = [c for c in [d for p, d in store.docs.items() if p.startswith("commands/")] if c.get("joinOf")]
    assert len(joins) == 1
    j = joins[0]
    assert sorted(j["joinOf"]) == ["f1", "f2"] and j["sessionId"] == sid
    assert "did: guarded edit a.py" in j["prompt"] and "Files it changed: a.py" in j["prompt"]
    assert "f2 did not finish" in j["prompt"] and "inbox_ask" in j["prompt"]
    assert "<beside-turn>" not in j["prompt"]  # the session check went to the fork, not the join
    f1 = store.get("commands/f1")
    assert f1["forkTurn"] == "busy" and f1["besideSettings"].endswith("f1.settings.json")
    assert store.get("commands/f1")["joinedBy"] == j["id"]
    # the join waits for the parent's turn and never forks itself
    runs.step()
    assert store.get(f"commands/{j['id']}")["status"] == "waiting"


def test_b_a_fork_that_touches_the_turn_says_beside_wait_and_goes_back_after_it(tmp_path, monkeypatch):
    store, runs, work = setup(tmp_path, monkeypatch)
    runs.fork_turns, runs.budget = True, Window(10)
    sid = busy_session(tmp_path, store, runs, work, monkeypatch)
    cmd(store, "f1", action="message", sessionId=sid, cwd=str(work), prompt="touch the same file")
    until(runs, lambda: store.get("commands/f1")["status"] == "done")
    f1 = store.get("commands/f1")
    again = store.get(f"commands/{f1['besideAgain']}")
    assert again["sessionId"] == sid and again["besideAfter"] == ["busy"] and again["prompt"] == "touch the same file"
    assert not [c for c in [d for p, d in store.docs.items() if p.startswith("commands/")] if c.get("joinOf")]
    runs.step()  # the turn still works: it waits, and never forks again
    assert store.get(f"commands/{again['id']}")["status"] == "waiting" and not store.get(f"commands/{again['id']}").get("forkOf")


def test_a_message_for_another_step_starts_a_fresh_session_while_the_live_process_only_holds_jobs(tmp_path, monkeypatch):
    """The owner, 2026-12-02: "Let a message for a different step go into a new process when the live process has no
    turn going. do this"; "Fresh session + handoff". Run s116 waited 8 min behind s114's background checks."""
    store, runs, work = setup(tmp_path, monkeypatch, bg="4")
    store.put_many({"plans/p1": {"id": "p1", "sessionId": "", "cwd": str(work), "kind": "parts", "format": runs_mod.PLAN_FORMAT}})
    cmd(store, "c1", action="start", folder=str(work), prompt="bg s114 checks")
    runs.step()
    sid = store.get("commands/c1")["sessionId"]
    store.update("plans/p1", {"sessionId": sid})
    until(runs, lambda: store.get("commands/c1")["status"] == "done")  # turn ended, the job still runs
    assert runs.live[sid].alive() and runs.live[sid].idle()
    cmd(store, "m2", action="message", sessionId=sid, cwd=str(work), prompt="step two", stepId="s116", planId="p1")
    until(runs, lambda: store.get("commands/m2")["status"] == "done", 3.5)  # before the 4 s job ends
    m2 = store.get("commands/m2")
    assert m2["sessionId"] != sid and m2["freshFrom"] == sid and m2["freshWhy"] == "other step"
    assert m2["pid"] != store.get("commands/c1")["pid"]
    assert store.get("plans/p1")["sessionId"] == m2["sessionId"]  # the plan follows the step's session
    assert runs.live[sid].alive()  # the old process still finishes its job in the old session


def test_a_message_for_another_step_waits_while_the_live_process_is_in_a_turn(tmp_path, monkeypatch):
    store, runs, work = setup(tmp_path, monkeypatch)
    cmd(store, "c1", action="start", folder=str(work), prompt="hello")
    runs.step()
    sid = store.get("commands/c1")["sessionId"]
    live = runs.live[sid]
    live.cur = "c1"  # a turn going
    assert runs._step_off_live({"id": "m2", "stepId": "s2"}, sid, str(work), "x", "labs") is None
    live.cur = None
    assert runs._step_off_live({"id": "m2"}, sid, str(work), "x", "labs") is None  # no step: as before


def test_clear_takes_a_finished_job_off_the_board_and_keeps_its_folder(tmp_path, monkeypatch):
    from agent_bridge import jobs
    store, runs, work = setup(tmp_path, monkeypatch)
    root = tmp_path / "jobs"
    for jid, done in (("j1", True), ("j2", False)):
        d = root / jid
        d.mkdir(parents=True)
        jobs._write(d / "job.json", {"id": jid, "name": jid, "command": "x", "cwd": str(work), "startedAt": jobs.now_iso()})
        jobs._write(d / "progress.json", {"beatAt": jobs.now_iso(), "runnerPid": os.getpid()})  # alive
        if done:
            jobs._write(d / "done.json", {"id": jid, "exit": 0, "endedAt": jobs.now_iso(), "seconds": 1})
    runs.jobs = jobs.Jobs(store, "PC", root=root)
    runs.jobs.scan(force=True)
    assert store.get("jobs/j1")["state"] == "done" and store.get("jobs/j2")["state"] != "done"
    cmd(store, "k1", action="job_clear", target="j1")
    cmd(store, "k2", action="job_clear", target="j2")
    runs.step()
    assert store.get("jobs/j1") is None and store.get("commands/k1") is None
    assert (root / "j1" / "job.json").exists() and (root / "j1" / "cleared.json").exists()
    assert store.get("commands/k2")["status"] == "failed" and store.get("jobs/j2") is not None  # still going: refused
    fresh = jobs.Jobs(store, "PC", root=root)  # a bridge restart never brings it back
    fresh.scan(force=True)
    assert store.get("jobs/j1") is None


def test_b_a_fork_that_replays_a_job_notice_first_keeps_its_own_reply(tmp_path, monkeypatch):
    """Run 15d8f509 (2026-12-03): the fork's replayed notice turn ended the row with an empty result after 5 s; its
    real reply went nowhere and the join said "(no reply)". The notice turn is the process's own row now."""
    store, runs, work = setup(tmp_path, monkeypatch)
    monkeypatch.setenv("REPLAY", "1")
    runs.fork_turns, runs.budget = True, Window(10)
    sid = busy_session(tmp_path, store, runs, work, monkeypatch)
    store.update("commands/busy", {"kind": "action"})
    cmd(store, "f1", action="message", sessionId=sid, cwd=str(work), prompt="side question", kind="action")
    until(runs, lambda: store.get("commands/f1")["status"] in ("done", "failed")
          and any(c.get("joinOf") for p, c in store.docs.items() if p.startswith("commands/")), 8)
    assert store.get("commands/f1")["status"] == "done"
    text = Texts(None, tmp_path / "out").run("f1")["text"]
    assert text.startswith("did: guarded") and "side question pid" in text
    j = next(c for p, c in store.docs.items() if p.startswith("commands/") and c.get("joinOf"))
    assert "side question pid" in j["prompt"] and "(no reply)" not in j["prompt"]
    autos = [c for p, c in store.docs.items() if p.startswith("commands/") and c.get("auto") == "background"]
    assert len(autos) == 1 and autos[0]["sessionId"] == store.get("commands/f1")["sessionId"]


def test_b_the_join_carries_the_fork_setting_so_the_live_process_takes_it(tmp_path, monkeypatch):
    """Join b631eb94 (2026-12-03) had no kind and waited "turn" for good beside an idle live process of kind action."""
    store, runs, work = setup(tmp_path, monkeypatch)
    runs.fork_turns, runs.budget = True, Window(10)
    sid = busy_session(tmp_path, store, runs, work, monkeypatch)
    store.update("commands/busy", {"kind": "action"})
    cmd(store, "f1", action="message", sessionId=sid, cwd=str(work), prompt="side", kind="action")
    until(runs, lambda: any(c.get("joinOf") for p, c in store.docs.items() if p.startswith("commands/")))
    f1 = store.get("commands/f1")
    j = next(c for p, c in store.docs.items() if p.startswith("commands/") and c.get("joinOf"))
    fork_setting = (f1["model"], f1["effort"], f1["permissionMode"], f1["kind"])
    assert (*runs.run_with(j), runs.mode(j), j.get("kind")) == fork_setting
