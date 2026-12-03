"""F13 stuck call watchdog (stuck.py): a tool_use with no tool_result over the limit is flagged on the run row and
pushed once; when it returns the flag keeps returnedAt and the minutes."""

import json
from pathlib import Path

from agent_bridge.stuck import Watchdog, limit_minutes


class Store:
    def __init__(self):
        self.docs = {"commands/r1": {"id": "r1", "prompt": "Work on step F13"}}

    def get(self, p):
        return self.docs.get(p)

    def update(self, p, f):
        self.docs.setdefault(p, {}).update(f)


class Push:
    def __init__(self):
        self.sent = []

    def notify(self, title, body, url="/", tag=""):
        self.sent.append((title, body, tag))
        return 1


class Runs:
    def __init__(self, out_dir, minutes=None):
        self.store, self.push, self.out_dir = Store(), Push(), out_dir
        self.procs = {"r1": object()}
        self._prefs = {} if minutes is None else {"stuckMinutes": minutes}

    def prefs(self):
        return self._prefs


def line(kind, block):
    return json.dumps({"type": kind, "message": {"content": [block]}}) + "\n"


def test_limit_default_and_setting():
    assert limit_minutes({}) == 5 and limit_minutes({"stuckMinutes": 10}) == 10 and limit_minutes({"stuckMinutes": "x"}) == 5


def test_flag_push_once_then_returned(tmp_path: Path):
    t = [1000.0]
    r = Runs(tmp_path)
    out = tmp_path / "r1.out"
    out.write_text(line("assistant", {"type": "tool_use", "id": "a", "name": "Bash", "input": {"command": "sleep 400"}}))
    w = Watchdog(r, clock=lambda: t[0])
    assert w.scan(force=True) == [] and "stuckCall" not in r.store.docs["commands/r1"]
    t[0] += 4 * 60
    w.scan(force=True)
    assert "stuckCall" not in r.store.docs["commands/r1"]  # 4 min: under the 5 min limit
    t[0] += 61
    log = w.scan(force=True)
    s = r.store.docs["commands/r1"]["stuckCall"]
    assert s["tool"] == "Bash" and s["input"] == "sleep 400" and s["minutes"] == 5.0 and s["limit"] == 5 and s["pushed"] == 1
    assert len(r.push.sent) == 1 and "Bash over 5 min" in r.push.sent[0][0] and log
    t[0] += 60
    w.scan(force=True)
    assert len(r.push.sent) == 1 and r.store.docs["commands/r1"]["stuckCall"]["minutes"] == 6.0  # pushed once
    with open(out, "a") as f:
        f.write(line("user", {"type": "tool_result", "tool_use_id": "a", "content": "ok"}))
    t[0] += 40
    w.scan(force=True)
    s = r.store.docs["commands/r1"]["stuckCall"]
    assert s["returnedAt"] and s["minutes"] == 6.7  # 401 s


def test_setting_changes_the_limit_and_quick_calls_never_flag(tmp_path: Path):
    t = [0.0]
    r = Runs(tmp_path, minutes=2)
    out = tmp_path / "r1.out"
    out.write_text(line("assistant", {"type": "tool_use", "id": "q", "name": "Read", "input": {"file_path": "x"}})
                   + line("user", {"type": "tool_result", "tool_use_id": "q", "content": "x"})
                   + line("assistant", {"type": "tool_use", "id": "b", "name": "Bash", "input": {"command": "build"}}))
    w = Watchdog(r, clock=lambda: t[0])
    w.scan(force=True)
    t[0] += 121
    w.scan(force=True)
    s = r.store.docs["commands/r1"]["stuckCall"]
    assert s["tool"] == "Bash" and s["limit"] == 2


def test_returned_after_the_run_left_the_procs(tmp_path: Path):
    """The call returns and the run ends between two scans: the bridge's finish takes it off procs first."""
    t = [0.0]
    r = Runs(tmp_path)
    out = tmp_path / "r1.out"
    out.write_text(line("assistant", {"type": "tool_use", "id": "a", "name": "Bash", "input": {"command": "sleep 400"}}))
    w = Watchdog(r, clock=lambda: t[0])
    w.scan(force=True)
    t[0] += 301
    w.scan(force=True)
    assert r.store.docs["commands/r1"]["stuckCall"]["pushed"] == 1
    with open(out, "a") as f:
        f.write(line("user", {"type": "tool_result", "tool_use_id": "a", "content": "ok"}))
    r.procs.pop("r1")  # the run finished before the next scan
    t[0] += 99
    w.scan(force=True)
    s = r.store.docs["commands/r1"]["stuckCall"]
    assert s["returnedAt"] and s["minutes"] == 6.7 and not w.flagged and not w.calls
