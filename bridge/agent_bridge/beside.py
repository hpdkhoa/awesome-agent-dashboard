"""Action and Q&A beside running steps (the owner, 2026-12-02: "tôi đang thấy type action khi send ở plan nên tạo session
riêng với steps và có thể cho các type khác nữa, trừ khi đụng tới tính năng của các step đang chạy nếu không thì không thấy
lý do nên dừng lại đợi"; picks "Action + Q&A"; "Files + session check", note "implement option c along with my choice";
"Write guard, real folder"; "On by default, untick waits").

A plan message of kind action or qa with beside on (the send box tick "Run beside the steps", on by default) does not wait
for the plan's session while a step run of the plan is going. It starts its own fresh session with a handoff (the plan
keeps its session), in the real folder, and:
  - session check: its prompt names the running steps; it reads them first, and when its work touches what one of them
    builds it replies with the line "BESIDE-WAIT: <step ids>" and stops. The bridge then sends the message again, held
    (waitReason "steps") until those step runs end;
  - write guard: sideguard.py, on every Edit/Write/MultiEdit/NotebookEdit, refuses a file a running step wrote during its
    run (read from the step sessions' logs). A file written by a shell command is not seen (the owner's pick knew this);
  - at its end, the files it wrote that a running step also wrote are listed on its run row (besideOverlap).
A heavy step runs alone (planPicks heavy, chain.py): beside it the message waits (waitReason "heavy"). With no step run
going, or with the tick off, the message goes to the plan's session as before.
"""
from __future__ import annotations

import json
import os
import re
import sys
import uuid
from datetime import datetime
from pathlib import Path

from .endguard import is_step_run
from .inbox import now_iso

KINDS = ("action", "qa")
FILE_TOOLS = ("Edit", "Write", "MultiEdit", "NotebookEdit")
WAIT_LINE = re.compile(r"^[\s>*_`-]*BESIDE-WAIT:\s*(.+)$", re.M)
GOING = ("running", "stopping")
COPY_KEYS = ("action", "machine", "prompt", "ownerText", "kind", "planId", "stepId", "part", "model", "effort", "fresh",
             "mode", "beside")


def wants(c: dict) -> bool:
    """The message asks to go beside: a plan message of kind action or qa with its tick on."""
    return c.get("action") == "message" and bool(c.get("beside")) and c.get("kind") in KINDS and bool(c.get("planId"))


def running_steps(store, plan_id: str, but: str = "") -> list[dict]:
    """The plan's step runs going now: Run step messages (is_step_run) with status running or stopping."""
    return sorted((x for x in store.where("commands", "planId", plan_id)
                   if x.get("id") != but and is_step_run(x) and x.get("status") in GOING),
                  key=lambda x: x.get("startedAt") or "")


def heavy_of(store, plan_id: str, runs: list[dict]) -> list[str]:
    """The running steps ticked heavy on Per-step picks: a heavy step runs alone (chain.py)."""
    rows = (store.get(f"planPicks/{plan_id}") or {}).get("steps") or {}
    return [str(r.get("stepId")) for r in runs if (rows.get(str(r.get("stepId"))) or {}).get("heavy")]


def held_by(store, c: dict) -> list[str]:
    """The step runs a sent-again message still waits for (besideAfter), those still going."""
    out = []
    for cid in c.get("besideAfter") or []:
        x = store.get(f"commands/{cid}") or {}
        if x.get("status") in (*GOING, "new", "waiting"):
            out.append(str(x.get("stepId") or cid))
    return out


def _stamp(s: str) -> float:
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return 0.0


def norm(p: str, cwd: str = "") -> str:
    """One spelling of a path: full, links followed, case and slashes as the system compares them."""
    p = os.path.expandvars(os.path.expanduser(str(p).strip().strip("'\"")))
    return os.path.normcase(os.path.realpath(os.path.join(cwd or ".", p)))


def written(log: str, since: str = "") -> set[str]:
    """The files a session wrote with a file tool in its log, from `since` (ISO) on: one spelling each (norm)."""
    out: set[str] = set()
    t0 = _stamp(since) if since else 0.0
    try:
        f = open(log, encoding="utf-8", errors="replace")
    except OSError:
        return out
    with f:
        for line in f:
            if '"tool_use"' not in line:
                continue
            try:
                e = json.loads(line)
            except ValueError:
                continue
            if t0 and _stamp(e.get("timestamp") or "") < t0:
                continue
            for b in ((e.get("message") or {}).get("content") or []):
                if isinstance(b, dict) and b.get("type") == "tool_use" and b.get("name") in FILE_TOOLS:
                    inp = b.get("input") or {}
                    p = inp.get("file_path") or inp.get("notebook_path")
                    if p:
                        out.add(norm(p, e.get("cwd") or ""))
    return out


def note(runs: list[dict], parts: dict | None) -> str:
    """What the beside session is told before the owner's message: the running steps and its session check."""
    steps = {s.get("id"): s for s in ((parts or {}).get("steps") or [])}
    lines = []
    for r in runs:
        s = steps.get(r.get("stepId")) or {}
        lines.append(f"- {r.get('stepId')}: {s.get('title') or ''}" + (f" (does: {s.get('does')})" if s.get("does") else ""))
    return ("<beside-steps>\nThis message runs in its own session beside step runs going now on this plan (the owner, "
            "2026-12-02: run Action and Q&A beside the steps unless they touch a running step's feature). Running now:\n"
            + "\n".join(lines) + "\nFirst read these steps (plan_get). If this message's work touches what a running step "
            "builds (its feature, or files it changes), do not do the work: reply with one line `BESIDE-WAIT: <step ids>` "
            "and why, and stop; the bridge sends the message again when those steps end. Otherwise do it. An Edit or Write on "
            "a file a running step wrote is refused: then stop the same way.\n</beside-steps>\n\n")


def fork_note(turn: dict, runs: list[dict], parts: dict | None) -> str:
    """What a fork (runs.py B, the owner's pick 2026-12-02 "Build A + B, with Beside guards") is told before the message:
    the turn its session is working on, the plan's running steps, and the same session check as a beside run."""
    steps = {s.get("id"): s for s in ((parts or {}).get("steps") or [])}
    lines = [f"- turn {turn.get('id')}: " + " ".join(str(turn.get("ownerText") or turn.get("prompt") or "").split())[:400]]
    for r in runs:
        s = steps.get(r.get("stepId")) or {}
        lines.append(f"- {r.get('stepId')}: {s.get('title') or ''}" + (f" (does: {s.get('does')})" if s.get("does") else ""))
    return ("<beside-turn>\nThis message runs in a fork of its session while the session's own turn still works (the "
            "owner, 2026-12-02: \"Fork only when cache is warm\", \"Build A + B, with Beside guards\"). Working now:\n"
            + "\n".join(lines) + "\nIf this message's work touches what that turn or a running step does (its feature, or "
            "files it changes), do not do the work: reply with one line `BESIDE-WAIT: turn` (or the step ids) and why, and "
            "stop; the bridge sends the message to the session again after its turn. Otherwise do it; your result goes back "
            "to the session when you end. An Edit or Write on a file that turn or a running step wrote is refused: then stop "
            "the same way.\n</beside-turn>\n\n")


def send_now_note(turn: dict) -> str:
    """What a message the owner sent now (Send now on a wait for a turn; the owner, 2027-01-01: "A. Show it + Send
    now") is told: it runs in a fresh session beside its session's working turn."""
    said = " ".join(str(turn.get("ownerText") or turn.get("prompt") or "").split())[:400] if turn else ""
    working = f"- turn {turn.get('id')}: {said}" if turn and turn.get("id") else "- a turn outside this bridge"
    return ("<send-now>\nThe owner pressed Send now: this message runs at once in a fresh session (a handoff from its "
            "session) while that session's own turn still works:\n" + working + "\nDo the message's work. An Edit or "
            "Write on a file that turn wrote is refused: then stop and say which file, so the owner can send it again "
            "after the turn.\n</send-now>\n\n")


class Beside:
    """The guard files of the beside runs, refreshed each round; the end check; the send again."""

    def __init__(self, store, folder: Path, log_of):
        self.store, self.folder, self.log_of = store, Path(folder), log_of
        self.live: dict[str, str] = {}  # beside runs going: {command id: plan id}; kept here so a round makes no query

    def _file(self, cid: str, kind: str) -> Path:
        return self.folder / f"{re.sub(r'[^A-Za-z0-9_-]', '-', cid)}.{kind}.json"

    def _steps(self, runs: list[dict]) -> list[dict]:
        out = []
        for r in runs:
            log = self.log_of(r.get("sessionId") or "") if r.get("sessionId") else None
            if log:
                out.append({"commandId": r["id"], "stepId": r.get("stepId"), "log": str(log),
                            "since": r.get("startedAt") or r.get("createdAt") or ""})
        return out

    def write_guard(self, cid: str, runs: list[dict]) -> str:
        """The guard file and the settings file of a beside run; returns the settings file's path. The steps seen stay
        listed for the run's whole life (a step that ended still wrote its files)."""
        self.folder.mkdir(parents=True, exist_ok=True)
        g = self._file(cid, "guard")
        old = json.loads(g.read_text(encoding="utf-8")) if g.is_file() else {"steps": []}
        seen = {x["commandId"]: x for x in old.get("steps") or []}
        for x in self._steps(runs):
            seen[x["commandId"]] = x
        g.write_text(json.dumps({"steps": list(seen.values()), "at": now_iso()}), encoding="utf-8")
        py = sys.executable.replace("pythonw.exe", "python.exe").replace("\\", "/")
        script = str(Path(__file__).with_name("sideguard.py")).replace("\\", "/")
        hook = {"type": "command", "command": f'"{py}" -I "{script}" "{str(g).replace(chr(92), "/")}"', "timeout": 60}
        s = self._file(cid, "settings")
        s.write_text(json.dumps({"hooks": {"PreToolUse": [{"matcher": "|".join(FILE_TOOLS), "hooks": [hook]}]}}),
                     encoding="utf-8")
        return str(s)

    def refresh(self) -> None:
        """Each round: every beside run going gets the plan's step runs going now added to its guard. No beside run
        going: no read at all (p16: a round asks the store nothing it does not need)."""
        for cid, pid in list(self.live.items()):
            try:
                self.write_guard(cid, running_steps(self.store, pid, cid))
            except (OSError, ValueError):
                pass  # the guard keeps its last list; the next round writes it again

    def ended(self, c: dict, result: str) -> dict:
        """A beside run ended: its overlap with the steps' files, and its send again when it said BESIDE-WAIT.
        Returns the fields for its row."""
        fields: dict = {}
        g = self._file(c["id"], "guard")
        steps = json.loads(g.read_text(encoding="utf-8")).get("steps", []) if g.is_file() else []
        mine_log = self.log_of(c.get("sessionId") or "") if c.get("sessionId") else None
        mine = written(str(mine_log), c.get("startedAt") or "") if mine_log else set()
        both = []
        for x in steps:
            for p in sorted(mine & written(x["log"], x.get("since") or "")):
                both.append({"file": p, "stepId": x.get("stepId"), "commandId": x.get("commandId")})
        fields["besideOverlap"] = both[:200]
        fields["besideWrote"] = len(mine)
        m = WAIT_LINE.search(result or "")
        if m:
            fields["besideWait"] = m.group(1).strip()[:300]
            fields["besideAgain"] = self.again(c, m.group(1))
        for kind in ("guard", "settings"):
            self._file(c["id"], kind).unlink(missing_ok=True)
        self.live.pop(c["id"], None)
        return fields

    def again(self, c: dict, said: str) -> str:
        """The message sent again, held until the step runs it named end (all running ones when it named none known)."""
        runs = running_steps(self.store, str(c["planId"]), c["id"]) if c.get("planId") else []
        named = {s.strip(" .,;:`") for s in re.split(r"[\s,;]+", said) if s.strip(" .,;:`")}
        wait = [r["id"] for r in runs if str(r.get("stepId")) in named] or [r["id"] for r in runs]
        if c.get("forkTurn"):  # a fork (runs.py B): back to its own session, after the turn it ran beside
            wait = [c["forkTurn"], *wait]
        plan = (self.store.get(f"plans/{c['planId']}") or {}) if c.get("planId") else {}
        nid = uuid.uuid4().hex[:20]
        self.store.put_many({f"commands/{nid}": {
            **{k: c[k] for k in COPY_KEYS if k in c}, "id": nid,
            "sessionId": c.get("forkOf") or plan.get("sessionId") or c.get("freshFrom") or "",
            "cwd": (c.get("cwd") if c.get("forkOf") else plan.get("cwd")) or c.get("cwd") or "", "besideOf": c["id"], "besideAfter": wait,
            "status": "new", "createdAt": now_iso()}})
        return nid
