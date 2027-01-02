"""A bridge restart never cuts a session's sub agents, and a session a restart did cut goes on by itself.

The case (2027-01-02, session d0e77756): a restart waiter restarted the bridge at 01:53 "when no run is going"; it
counted only open run rows. The Office session's last row had just ended, but its process was live with 3 Opus sub
agents at work. Stopping the bridge broke the process's pipe, the process and its sub agents died, and nothing ran
until the owner wrote at 08:13: "why stopped and why need restart all the time? why not run straight when it is
inside my box only?"

- write_live: each watch step writes live.json (the live session processes, their background jobs) in the data folder.
- busy: open rows + live processes with background jobs; `python -m agent_bridge busy` prints it and exits 1 when
  busy, so every restart (the page's Update and every restart script) waits on the same answer.
- after_restart: on start, a session whose process live.json listed with background jobs and that is gone now gets a
  continue message by itself, naming the sub agents that were still open (cutagents.open_agents).
"""
from __future__ import annotations

import json
import os
import uuid
from pathlib import Path

from .cutagents import cut_block, open_agents

LIVE_FILE = "live.json"
RESTART_NOTE = ("A bridge restart ended this session's process while its sub agents or background jobs were still "
                "working. Go on with the leftover work from where it stopped; do not redo what is already done. "
                "Check each job's files and the lock files first: a job started detached may still be running.\n\n")


def _alive(pid) -> bool:
    try:
        import psutil
        return bool(pid) and psutil.pid_exists(int(pid))
    except (ImportError, ValueError, TypeError):
        return False


def write_live(data: Path, lives: dict, bridge_pid: int | None = None) -> None:
    """lives: session id -> Live. Written only when it changes (the watch loop runs every few seconds)."""
    rows = []
    for sid, lv in sorted(lives.items()):
        try:
            if not lv.alive():
                continue
            rows.append({"sessionId": sid, "pid": lv.pid, "tasks": int(getattr(lv, "tasks", 0) or 0),
                         "row": getattr(lv, "cur", None) or getattr(lv, "last", None),
                         "cwd": getattr(lv, "cwd", "") or ""})
        except Exception:  # noqa: BLE001: one odd process never stops the list
            continue
    body = json.dumps({"bridgePid": bridge_pid or os.getpid(), "sessions": rows}, indent=1)
    path = Path(data) / LIVE_FILE
    try:
        if path.is_file() and path.read_text(encoding="utf-8") == body:
            return
        tmp = path.with_suffix(".tmp")
        tmp.write_text(body, encoding="utf-8")
        os.replace(tmp, path)
    except OSError:
        pass


def read_live(data: Path) -> dict:
    try:
        d = json.loads((Path(data) / LIVE_FILE).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


class ReadOnlyRows:
    """The run rows, read only (the restart check never writes the shared database, rule:53)."""

    def __init__(self, path):
        self.path = str(path).replace("\\", "/")

    def where(self, coll: str, field: str, value) -> list[dict]:
        import sqlite3
        c = sqlite3.connect(f"file:{self.path}?mode=ro", uri=True, timeout=10)
        try:
            rows = c.execute(f"select data from docs where coll=? and json_extract(data, '$.{field}')=?",
                             (coll, value)).fetchall()
        finally:
            c.close()
        return [json.loads(r[0]) for r in rows]


def busy(store, data: Path, machine: str | None = None, procs_fn=None) -> dict:
    """What a restart would cut now: open rows of this machine, and live session processes with background jobs."""
    rows = []
    for status in ("new", "running", "stopping"):
        for c in store.where("commands", "status", status):
            if machine and c.get("machine") not in (None, "", machine):
                continue
            rows.append({"id": c.get("id"), "status": status, "action": c.get("action")})
    live = [s for s in read_live(data).get("sessions") or [] if s.get("tasks") and _alive(s.get("pid"))]
    procs = claude_children() if procs_fn is None else procs_fn()
    known = {int(s.get("pid") or 0) for s in live}
    procs = [p for p in procs if p["pid"] not in known]
    return {"busy": bool(rows or live or procs), "rows": rows, "liveWithJobs": live, "liveProcesses": procs}


def claude_children() -> list[dict]:
    """The claude processes the bridge started that still live. A live process idle with no background job closes
    its input after IDLE_CLOSE (10 s) and ends, so one still alive has a turn or a job going. This also covers a
    bridge on older code that writes no live.json (the first restart onto this code)."""
    try:
        import psutil
    except ImportError:
        return []
    out = []
    for w in psutil.process_iter(["pid", "name", "cmdline"]):
        try:
            cmd = " ".join(w.info.get("cmdline") or [])
            if "python" not in (w.info.get("name") or "").lower() or "agent_bridge" not in cmd or " watch" not in cmd:
                continue
            for c in w.children(recursive=False):
                if c.name().lower().startswith("claude"):
                    line = " ".join(c.cmdline())
                    sid = ""
                    for flag in ("--resume", "--session-id"):
                        if flag in line:
                            sid = line.split(flag, 1)[1].split()[0]
                    out.append({"pid": c.pid, "sessionId": sid})
        except Exception:  # noqa: BLE001: a process that ended meanwhile
            continue
    return out


def busy_line(b: dict) -> str:
    if not b.get("busy"):
        return "idle: no open run, no live session with background jobs"
    parts = []
    if b["rows"]:
        parts.append(f"{len(b['rows'])} open run(s)")
    if b.get("liveProcesses"):
        parts.append("live claude processes of the bridge: " + ", ".join(
            f"{(p['sessionId'] or '?')[:8]} (pid {p['pid']})" for p in b["liveProcesses"]))
    if b["liveWithJobs"]:
        parts.append("live sessions with background jobs: " + ", ".join(
            f"{s['sessionId'][:8]} ({s['tasks']} job(s), pid {s['pid']})" for s in b["liveWithJobs"]))
    return "busy: " + "; ".join(parts)


def after_restart(runs, data: Path) -> list[str]:
    """On start: each session the last bridge listed live with background jobs whose process is gone now gets one
    continue message, unless it already has a run to go. The list is then cleared (read once)."""
    prev = read_live(data).get("sessions") or []
    try:
        (Path(data) / LIVE_FILE).unlink()
    except OSError:
        pass
    log = []
    for s in prev:
        sid = str(s.get("sessionId") or "")
        if not sid or not s.get("tasks") or _alive(s.get("pid")):
            continue
        waiting = [c for st in ("new", "running") for c in runs.store.where("commands", "status", st)
                   if c.get("sessionId") == sid]
        if waiting:
            log.append(f"session {sid}: cut by the restart; run {waiting[0].get('id')} already goes on with it")
            continue
        path = runs._log_of(sid)
        agents = open_agents(path) if path else []
        last = runs.store.get(f"commands/{s.get('row')}") if s.get("row") else None
        last = last or {}
        prompt = RESTART_NOTE + (cut_block(agents, "restart") or
                                 "No sub agent was open; a background job (a command) was still running.")
        nid = uuid.uuid4().hex[:20]
        runs.store.put_many({f"commands/{nid}": {
            "id": nid, "action": "message", "machine": runs.machine, "status": "new", "createdAt": _now(),
            "sessionId": sid, "cwd": s.get("cwd") or last.get("cwd") or last.get("folder") or "",
            "prompt": prompt, "auto": "restart", "restartOf": s.get("row") or "",
            **{k: last[k] for k in ("model", "effort", "mode", "permissionMode", "runner", "family", "workType")
               if last.get(k)}}})
        log.append(f"session {sid}: cut by the restart with {len(agents)} open sub agent(s) and {s.get('tasks')} "
                   f"background job(s); continued as {nid}")
    return log


def _now() -> str:
    from .inbox import now_iso
    return now_iso()
