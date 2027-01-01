"""Action and Q&A beside running steps (beside.py, sideguard.py; the owner, 2026-12-02: "Action + Q&A"; "Files + session
check" with "implement option c along with my choice"; "Write guard, real folder"; "On by default, untick waits")."""
import json
import subprocess
import sys
from pathlib import Path

from agent_bridge import beside as bs
from agent_bridge import sideguard
from test_runs import cmd, setup, wait_done

GUARD = Path(bs.__file__).with_name("sideguard.py")


def plan(store, cwd=""):
    store.put_many({"plans/pl": {"id": "pl", "sessionId": "main-session", "status": "open", "kind": "parts", "format": 1,
                                 "current": 1, "cwd": cwd},
                    "planVersions/pl_v1": {"parts": {"steps": [{"id": "S1", "title": "Build the login", "does": "login form"}]}}})


def step_running(store, runs, work):
    cmd(store, "s1", action="message", sessionId="main-session", cwd=str(work), prompt="sleep", planId="pl", stepId="S1")
    runs.step()
    assert store.get("commands/s1")["status"] == "running"


def stop_all(runs):
    for p in list(runs.procs.values()):
        try:
            p.kill()
        except Exception:
            pass


def spy(runs):
    seen = []
    real = runs.popen

    def popen(c, **kw):
        seen.append(c)
        return real(c, **kw)
    runs.popen = popen
    return seen


def test_an_action_with_the_tick_goes_beside_a_running_step(tmp_path, monkeypatch):
    store, runs, work = setup(tmp_path, monkeypatch)
    plan(store, str(work))
    step_running(store, runs, work)
    seen = spy(runs)
    cmd(store, "a1", action="message", sessionId="main-session", cwd=str(work), prompt="fix the readme", planId="pl",
        kind="action", beside=True)
    line = runs.step()[0]
    c = store.get("commands/a1")
    assert "beside step S1" in line and c["status"] == "running" and c["side"] and c["besideSteps"] == ["S1"]
    assert c["sessionId"] != "main-session" and store.get("plans/pl")["sessionId"] == "main-session"  # the plan keeps its session
    args = seen[-1]
    assert args[args.index("--settings") + 1] == c["besideSettings"]
    hook = json.loads(Path(c["besideSettings"]).read_text(encoding="utf-8"))["hooks"]["PreToolUse"][0]
    assert hook["matcher"] == "Edit|Write|MultiEdit|NotebookEdit" and "sideguard.py" in hook["hooks"][0]["command"]
    done = wait_done(runs, "a1", store)
    assert done["status"] == "done" and done["besideOverlap"] == [] and not Path(c["besideSettings"]).exists()
    out = (tmp_path / "out" / "a1.out").read_text(encoding="utf-8")
    assert "<beside-steps>" in out and "S1: Build the login" in out and "BESIDE-WAIT" in out  # the session check reached it
    stop_all(runs)


def test_unticked_or_other_kinds_wait_for_the_turn_as_before(tmp_path, monkeypatch):
    store, runs, work = setup(tmp_path, monkeypatch)
    plan(store, str(work))
    step_running(store, runs, work)
    cmd(store, "q1", action="message", sessionId="main-session", cwd=str(work), prompt="why", planId="pl", kind="qa")
    cmd(store, "g1", action="message", sessionId="main-session", cwd=str(work), prompt="new goal", planId="pl", kind="goal", beside=True)
    runs.step()
    for cid in ("q1", "g1"):
        c = store.get(f"commands/{cid}")
        assert c["status"] == "waiting" and c["waitReason"] == "turn" and "besideSteps" not in c, cid
    stop_all(runs)


def test_beside_a_heavy_step_the_message_waits(tmp_path, monkeypatch):
    store, runs, work = setup(tmp_path, monkeypatch)
    plan(store, str(work))
    store.put_many({"planPicks/pl": {"steps": {"S1": {"heavy": True}}}})
    step_running(store, runs, work)
    cmd(store, "q1", action="message", sessionId="main-session", cwd=str(work), prompt="why", planId="pl", kind="qa", beside=True)
    assert "heavy step S1 runs alone" in runs.step()[0]
    assert store.get("commands/q1")["waitReason"] == "heavy"
    stop_all(runs)


def test_with_no_step_running_it_goes_to_the_plan_session(tmp_path, monkeypatch):
    store, runs, work = setup(tmp_path, monkeypatch)
    plan(store, str(work))
    cmd(store, "q1", action="message", sessionId="main-session", cwd=str(work), prompt="why", planId="pl", kind="qa", beside=True)
    assert "sent to session main-session" in runs.step()[0]
    assert "besideSteps" not in store.get("commands/q1")
    wait_done(runs, "q1", store)


def log_with(path: Path, files, cwd, at="2026-12-02T10:00:05Z"):
    rows = [{"type": "assistant", "timestamp": "2026-12-02T09:00:00Z", "cwd": cwd,
             "message": {"content": [{"type": "tool_use", "name": "Write", "input": {"file_path": "old.txt"}}]}}]
    rows += [{"type": "assistant", "timestamp": at, "cwd": cwd,
              "message": {"content": [{"type": "tool_use", "name": n, "input": {"file_path": f}}]}} for n, f in files]
    path.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")


def test_the_write_guard_refuses_a_file_a_running_step_wrote(tmp_path):
    log = tmp_path / "step.jsonl"
    log_with(log, [("Edit", "src/login.ts"), ("Bash", "x")], str(tmp_path))
    guard = {"steps": [{"stepId": "S1", "log": str(log), "since": "2026-12-02T10:00:00Z"}]}
    g = tmp_path / "g.json"
    g.write_text(json.dumps(guard), encoding="utf-8")

    def run(tool, path):
        call = {"tool_name": tool, "tool_input": {"file_path": path}, "cwd": str(tmp_path)}
        return subprocess.run([sys.executable, "-I", str(GUARD), str(g)], input=json.dumps(call).encode(), capture_output=True)
    hit = run("Write", str(tmp_path / "src" / "login.ts"))
    assert hit.returncode == 2 and b"step S1" in hit.stderr and b"BESIDE-WAIT" in hit.stderr
    assert run("Edit", "README.md").returncode == 0  # a file no step wrote
    assert run("Write", "old.txt").returncode == 0  # written before the step's run began
    assert sideguard.refused({"tool_name": "Read", "tool_input": {"file_path": "src/login.ts"}, "cwd": str(tmp_path)}, guard) == ""
    g.write_text("not json", encoding="utf-8")
    assert run("Write", "README.md").returncode == 2  # a guard that cannot tell refuses


def test_the_end_lists_overlaps_and_beside_wait_sends_it_again(tmp_path, monkeypatch):
    store, runs, work = setup(tmp_path, monkeypatch)
    plan(store, str(work))
    logs = tmp_path / "logs" / "proj"
    log_with(logs / "step-session.jsonl", [("Edit", "a.py")], str(work))
    log_with(logs / "side-session.jsonl", [("Write", "a.py"), ("Write", "b.md")], str(work))
    store.put_many({"commands/s1": {"id": "s1", "action": "message", "planId": "pl", "stepId": "S1", "status": "running",
                                    "sessionId": "step-session", "startedAt": "2026-12-02T10:00:00Z"}})
    b = runs.beside
    b.write_guard("a1", bs.running_steps(store, "pl"))
    c = {"id": "a1", "action": "message", "planId": "pl", "kind": "action", "beside": True, "prompt": "fix a.py",
         "ownerText": "fix a.py", "sessionId": "side-session", "startedAt": "2026-12-02T10:00:00Z", "machine": "PC"}
    store.put_many({"commands/a1": c})
    f = b.ended(c, "a.py is S1's work.\nBESIDE-WAIT: S1 (login form)")
    assert [x["file"].endswith("a.py") and x["stepId"] == "S1" for x in f["besideOverlap"]] == [True]
    assert f["besideWrote"] == 2 and f["besideWait"].startswith("S1")
    again = store.get(f"commands/{f['besideAgain']}")
    assert again["besideAfter"] == ["s1"] and again["besideOf"] == "a1" and again["beside"] and again["sessionId"] == "main-session"
    assert again["prompt"] == "fix a.py" and "side" not in again
    runs.step()  # held while S1 runs
    assert store.get(f"commands/{f['besideAgain']}")["waitReason"] == "steps"
    store.update("commands/s1", {"status": "done"})
    line = " ".join(runs.step())
    assert f["besideAgain"] in line and store.get(f"commands/{f['besideAgain']}")["status"] == "running"
    wait_done(runs, f["besideAgain"], store)


def test_a_message_waiting_for_a_turn_names_it_and_send_now_runs_it_fresh(tmp_path, monkeypatch):
    # the owner, 2027-01-01, "Long turn wait": "A. Show it + Send now"
    store, runs, work = setup(tmp_path, monkeypatch)
    plan(store, str(work))
    step_running(store, runs, work)
    cmd(store, "q1", action="message", sessionId="main-session", cwd=str(work), prompt="why", planId="pl", kind="qa")
    runs.step()
    c = store.get("commands/q1")
    assert c["waitReason"] == "turn" and c["waitTurn"]["run"] == "s1" and c["waitTurn"]["startedAt"] and c["waitTurn"]["text"] == "sleep"
    seen = spy(runs)
    store.update("commands/q1", {"sendNow": True})
    line = runs.step()[0]
    c = store.get("commands/q1")
    assert "sent now by the owner beside turn s1" in line and c["status"] == "running" and c["sendNowAt"]
    assert c["sessionId"] != "main-session" and store.get("plans/pl")["sessionId"] == "main-session"  # the plan stays
    args = seen[-1]
    assert args[args.index("--settings") + 1] == c["besideSettings"]  # the write guard is on
    wait_done(runs, "q1", store)
    assert "<send-now>" in (tmp_path / "out" / "q1.out").read_text(encoding="utf-8")
    stop_all(runs)
