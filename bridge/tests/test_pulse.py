"""The work pulse and the on-time headline (pulse.py, pulsehook.py; the owner, 2026-12-01)."""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from agent_bridge import pulse
from agent_bridge.inbox import Inbox
from agent_bridge.localdb import LocalStore

T0 = pulse.epoch("2026-12-01T01:00:00Z")
HOOK = Path(pulse.__file__).with_name("pulsehook.py")


def use(i, name, **inp):
    return {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": i, "name": name, "input": inp}]}}


def res(i):
    return {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": i, "content": "ok"}]}}


class W:
    def __init__(self, tmp):
        self.now, self.procs, self.dir = T0 + 100, [], tmp / "runs"
        self.dir.mkdir()
        self.store = LocalStore(tmp / "db.sqlite")
        self.store.put_many({"commands/r1": {"id": "r1", "action": "message", "status": "running", "sessionId": "s1",
                                             "machine": "pc", "pid": 1, "startedAt": "2026-12-01T01:00:00Z"}})
        self.new()

    def new(self):
        self.p = pulse.Pulses(self.store, "pc", self.dir, clock=lambda: self.now, moves=lambda pid, after: self.procs)

    def say(self, *events):
        with open(self.dir / "r1.out", "a", encoding="utf-8") as f:
            for e in events:
                f.write(json.dumps(e) + "\n")

    def look(self, dt=2.0):
        self.now += dt
        self.p.step()
        return self.p.rows["r1"]

    def head(self):
        return self.store.get("commands/r1").get("headline")


@pytest.fixture
def w(tmp_path):
    return W(tmp_path)


def test_hash_moves_with_work_and_not_with_ticks(w):
    w.say(use("t1", "Bash", description="Run all tests"))
    a = w.look()
    w.say({"type": "tool_progress", "elapsed_time_seconds": 30})
    b = w.look()
    assert a["hash"] == b["hash"] and b["state"] == "command"
    assert b["tool"]["name"] == "Bash" and b["tool"]["what"] == "Run all tests"
    w.procs = [[7, 0.4, 10, 0, 0]]  # the command's CPU moved
    c = w.look()
    assert c["hash"] != b["hash"] and c["quiet"] == 0
    w.say(res("t1"))
    d = w.look()
    assert d["hash"] != c["hash"] and d["state"] == "thinking" and "tool" not in d


def test_still_then_moving_again(w):
    w.say(use("t1", "Bash", command="sleep 900"))
    w.look()
    assert w.look(pulse.STILL - 1)["state"] == "command"
    r = w.look(2)
    assert r["state"] == "still" and r["quiet"] >= pulse.STILL
    w.procs = [[7, 0.1, 0, 0, 0]]
    assert w.look()["state"] == "command"


def test_owner_wait_gone_and_ending(w):
    w.say(use("q", "mcp__agent-inbox__inbox_ask", title="x"))
    w.look()
    assert w.look(600)["state"] == "you"
    w.say(use("t2", "Bash", command="x"))  # a command beside the question is watched
    w.look()
    assert w.look(600)["state"] == "still"
    w.say(res("q"))
    w.store.put_many({"inbox/a": {"id": "a", "sessionId": "s1", "kind": "approval", "status": "open"}})
    assert w.look(600)["state"] == "you"
    w.store.update("inbox/a", {"status": "answered"})
    w.procs = None
    assert w.look()["state"] == "gone"
    w.say({"type": "result", "result": "x"})
    assert w.look()["state"] == "ending"


def test_headline_is_taken_when_sent_not_when_it_runs(w):
    w.look()
    w.say(use("b", "Bash", command="long"), use("h", pulse.HEADLINE, now="running  the tests", done=1, total=4, eta_minutes=10))
    w.look()
    h = w.head()
    sent = h["at"]
    assert h["now"] == "running the tests" and h["pct"] == 25 and sent == pulse.iso(w.now) and h["eta"] > sent
    ib = Inbox(w.store, "pc", [], "s1", ".")
    assert ib.headline("running the tests", "", 1, 4, 10)["run"] == "r1"  # the tool runs at last, 20 minutes later
    assert w.head()["at"] == sent
    w.say(res("b"), res("h"), use("h2", pulse.HEADLINE, now="running the tests", done=1, total=4))  # said again: a new time
    w.look(400)
    assert w.head()["at"] > sent


def test_two_headlines_in_one_message_end_on_the_last(w):
    w.look()
    w.say(use("h1", pulse.HEADLINE, now="one"), use("h2", pulse.HEADLINE, now="two"))
    w.look()
    ib = Inbox(w.store, "pc", [], "s1", ".")
    ib.headline("one")
    assert w.head()["now"] == "two"
    ib.headline("two")
    assert w.head()["now"] == "two"


def test_a_bridge_restart_rewrites_no_old_headline(w):
    w.look()
    w.say(use("h", pulse.HEADLINE, now="old"), res("h"), use("h2", pulse.HEADLINE, now="waiting"), use("b", "Bash", command="x"))
    w.look()
    at = w.head()["at"]
    w.new()
    w.now += 900
    r = w.look()
    assert w.head()["now"] == "waiting" and w.head()["at"] == at
    assert r["tool"]["atLeast"] is True


def test_half_a_line_waits_for_its_end(w):
    line = json.dumps(use("t1", "Bash", command="x")) + "\n"
    with open(w.dir / "r1.out", "a") as f:
        f.write(line[:40])
    assert w.look()["state"] == "thinking"
    with open(w.dir / "r1.out", "a") as f:
        f.write(line[40:])
    assert w.look()["state"] == "command"


def test_subagent_calls_move_the_hash_only(w):
    a = w.look()
    w.say({**use("x", "Bash", command="y"), "parent_tool_use_id": "p"}, {**use("h", pulse.HEADLINE, now="sub"), "parent_tool_use_id": "p"})
    b = w.look()
    assert a["hash"] != b["hash"] and "tool" not in b and w.head() is None


def test_reminder_flag(w):
    w.look()
    assert not w.p.flag("r1").exists()
    w.look(pulse.REMIND)
    assert w.p.flag("r1").read_text() == str(round((100 + 4 + pulse.REMIND) / 60))
    w.say(use("h", pulse.HEADLINE, now="here"))
    w.look()
    assert not w.p.flag("r1").exists()
    w.look(pulse.REMIND + 1)
    assert w.p.flag("r1").exists()
    (w.dir / "r1.settings.json").write_text("{}")
    w.store.update("commands/r1", {"status": "done"})
    w.p.step()
    assert not (w.dir / "r1.settings.json").exists()
    assert not w.p.flag("r1").exists() and w.p.rows == {}


def test_other_boxes_runs_are_left_alone(w):
    w.store.update("commands/r1", {"machine": "other"})
    w.p.step()
    assert w.p.rows == {}


def test_answer_says_its_own_age(w):
    w.look()
    w.now += 30
    assert w.p.answer()["age"] == 30


def hook(flag):
    return subprocess.run([sys.executable, "-I", str(HOOK), str(flag)], input="{}", capture_output=True, text=True, timeout=20)


def test_hook_says_once_and_nothing_without_a_flag(tmp_path):
    f = tmp_path / "r.remind"
    r = hook(f)
    assert (r.returncode, r.stdout, r.stderr) == (0, "", "")
    f.write_text("6")
    out = json.loads(hook(f).stdout)["hookSpecificOutput"]
    assert out["hookEventName"] == "PostToolUse" and "6 minutes" in out["additionalContext"]
    assert not f.exists()


def test_with_hook_keeps_a_copys_own_settings(tmp_path):
    own = tmp_path / "own.json"
    own.write_text(json.dumps({"autoMemoryDirectory": "m", "hooks": {"PreToolUse": [{"matcher": "*", "hooks": []}]}}))
    args = pulse.with_hook(["--settings", str(own)], tmp_path, "r9", "C:\\py\\pythonw.exe")
    s = json.loads(Path(args[1]).read_text())
    assert args[0] == "--settings" and len(args) == 2
    assert s["autoMemoryDirectory"] == "m" and s["hooks"]["PreToolUse"] and "python.exe" in s["hooks"]["PostToolUse"][0]["hooks"][0]["command"]
    assert pulse.with_hook([], tmp_path, "r8", "python")[0] == "--settings"


def test_command_moves_on_real_processes():
    """A sleeping process has the same reading, a busy one a new reading; a process older than `after` is left out."""
    t = time.time()
    py = sys.executable
    quiet = subprocess.Popen([py, "-c", "import time; time.sleep(30)"])
    try:
        time.sleep(2)
        rows = lambda: [r for r in pulse.command_moves(os.getpid(), t - 1) if r[0] == quiet.pid]
        a = rows()
        time.sleep(3)
        assert a and a == rows()
        assert not [r for r in pulse.command_moves(os.getpid(), time.time() + 60)]
        busy = subprocess.Popen([py, "-c", "while True: pass"])
        try:
            time.sleep(1)
            one = [r for r in pulse.command_moves(os.getpid(), t - 1) if r[0] == busy.pid]
            time.sleep(1)
            assert one != [r for r in pulse.command_moves(os.getpid(), t - 1) if r[0] == busy.pid]
        finally:
            busy.kill()
    finally:
        quiet.kill()
