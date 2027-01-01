"""The stall watchdog: a run that stopped with nothing at work is ended, never left "running" (run 255f590e,
2026-12-31: a row a job notice opened stayed running 12 hours with no line after it, and every message to its session
waited behind it).

Every EVERY seconds, for each running start or message run this bridge follows (Runs.procs):
- silent: seconds since its output last grew (its <cid>.out, and for a live process row the process's .stream too);
- stalled when silent >= N minutes (meta/runs stallMinutes, default 15) AND no tool call is open in its output (a
  tool_use with no tool_result is a long command, never a stall: the same reading as stuck.py) AND no background job
  (a live process's jobs count; else the last background_tasks_changed line of its output lists none) AND no sub agent
  of it at work (a background Agent or Task call whose notice has not come).
Every GONE_EVERY seconds, also: a running start or message row of this machine that no entry of Runs.procs follows,
whose process is gone (today only forget_lost finds these, at a bridge restart).

Action: the process tree is killed if it lives; the row finishes from its output when its result is there (as
forget_lost does, fix E too), else it is "lost" with the reason and Runs.rerun_lost(cid) is called when the bridge has
it (it sends the work again; without it the row only ends).
"""
from __future__ import annotations

import json
import time
from pathlib import Path

DEFAULT_MINUTES = 15
EVERY = 20.0  # seconds between two looks at the running rows
GONE_EVERY = 60.0  # seconds between two reads of the store for running rows no process follows
GONE_GRACE_S = 120.0  # a row must be this old and this quiet before "its process is gone" counts
ACTIONS = ("start", "message")
AGENT_TOOLS = ("Agent", "Task")
STALL_ERROR = "No output for {n} min with no tool call and no background job: ended by the watchdog."
GONE_ERROR = "Its process ended with no result and nothing followed it: ended by the watchdog."


def limit_minutes(prefs: dict) -> float:
    try:
        n = float(prefs.get("stallMinutes") or DEFAULT_MINUTES)
    except (TypeError, ValueError):
        return DEFAULT_MINUTES
    return n if n > 0 else DEFAULT_MINUTES


class Quiet:
    """What is at work in one run's output, read on from where the last read stopped: open tool calls, the background
    jobs of the last background_tasks_changed line (None before the first), background agents with no notice yet."""

    def __init__(self, path: Path):
        self.path, self.pos, self.rest = path, 0, b""
        self.open: set[str] = set()
        self.tasks: int | None = None
        self.agents: set[str] = set()

    def read(self) -> None:
        try:
            with open(self.path, "rb") as f:
                f.seek(self.pos)
                data = f.read()
        except OSError:
            return
        self.pos += len(data)
        lines = (self.rest + data).split(b"\n")
        self.rest = lines.pop()
        for raw in lines:
            if raw.startswith(b'{"type":"stream_event"'):
                continue  # a piece of a message; the whole message line follows
            if not (b"tool_use" in raw or b"tool_result" in raw or b"background_tasks_changed" in raw
                    or b"task_notification" in raw):
                continue
            try:
                d = json.loads(raw)
            except ValueError:
                continue
            if not isinstance(d, dict):
                continue
            sub = d.get("subtype")
            if sub == "background_tasks_changed":
                self.tasks = len(d.get("tasks") or [])
                continue
            if sub == "task_notification":
                self.agents.discard(str(d.get("tool_use_id") or ""))
                continue
            msg = d.get("message") or {}
            content = msg.get("content") if isinstance(msg, dict) else None
            for b in content if isinstance(content, list) else []:
                if not isinstance(b, dict):
                    continue
                if b.get("type") == "tool_use" and b.get("id"):
                    self.open.add(b["id"])
                    if (b.get("name") in AGENT_TOOLS and not d.get("parent_tool_use_id")
                            and (b.get("input") or {}).get("run_in_background", True) is not False):
                        self.agents.add(b["id"])
                elif b.get("type") == "tool_result" and b.get("tool_use_id"):
                    self.open.discard(b["tool_use_id"])


class StallWatch:
    def __init__(self, runs, clock=time.time):
        self.runs, self.clock = runs, clock
        self.quiet: dict[str, Quiet] = {}
        self.last = 0.0
        self.last_gone = 0.0
        self.born = clock()  # forget_lost handles what an earlier bridge left; the gone look waits GONE_GRACE_S

    def _mtime(self, p: Path) -> float:
        try:
            return p.stat().st_mtime
        except OSError:
            return 0.0

    def scan(self, force: bool = False) -> list[str]:
        now = self.clock()
        if not force and now - self.last < EVERY:
            return []
        self.last = now
        from .runs import LocalRun, SearchRun

        r = self.runs
        n = limit_minutes(r.prefs() if hasattr(r, "prefs") else {})
        log: list[str] = []
        for cid, p in list(r.procs.items()):
            out = r.out_dir / f"{cid}.out"
            if isinstance(p, (SearchRun, LocalRun)) or not out.is_file() or p.poll() is not None:
                continue  # a search or a local model run is a thread that writes its output at the end
            q = self.quiet.setdefault(cid, Quiet(out))
            q.read()
            live = getattr(p, "live", None)  # a LiveRow: the row of a live process (liveturn.py)
            if live is not None and (getattr(live, "cur", None) not in (None, cid) or getattr(live, "held", None) == cid):
                continue  # another row's turn is at work in its process (a long command there is no stall of this row)
            grew = max(self._mtime(out), self._mtime(live.stream) if live is not None else 0.0)
            silent = now - grew
            if silent < n * 60 or q.open or q.agents:
                continue
            tasks = live.tasks if live is not None else (q.tasks or 0)
            if tasks:
                continue
            c = r.store.get(f"commands/{cid}") or {}
            if c.get("status") != "running" or c.get("action") not in ACTIONS:
                continue
            log.append(self._end(cid, c, p, STALL_ERROR.format(n=round(silent / 60)), "stalled", silent))
        for cid in [k for k in self.quiet if k not in r.procs]:
            self.quiet.pop(cid, None)
        if force or now - self.last_gone >= GONE_EVERY:
            self.last_gone = now
            log += self._gone(now)
        return log

    def _gone(self, now: float) -> list[str]:
        """Running rows of this machine no process of Runs.procs follows, whose process is gone."""
        from .runs import live_claude

        r = self.runs
        if now - self.born < GONE_GRACE_S:
            return []
        log = []
        for c in r.store.where("commands", "status", "running"):
            cid = c.get("id")
            if (not cid or c.get("machine") != r.machine or cid in r.procs or c.get("action") not in ACTIONS
                    or c.get("runner") not in (None, "", "claude")):
                continue
            out = r.out_dir / f"{cid}.out"
            stream = r.out_dir / f"{c.get('liveIn') or cid}.stream"
            grew = max(self._mtime(out), self._mtime(stream))
            try:
                from datetime import datetime
                started = datetime.fromisoformat(str(c.get("startedAt") or "").replace("Z", "+00:00")).timestamp()
            except ValueError:
                started = 0.0
            if now - max(grew, started) < GONE_GRACE_S:
                continue
            first = (r.store.get(f"commands/{c['liveIn']}") or {}) if c.get("liveIn") else c
            if live_claude(c.get("pid"), str(first.get("startedAt") or c.get("startedAt") or "")) is not None:
                continue  # its process lives: forget_lost follows it again at the next bridge start
            log.append(self._end(cid, c, None, GONE_ERROR, "gone", now - grew if grew else 0.0))
        return log

    def _end(self, cid: str, c: dict, p, error: str, why: str, silent: float) -> str:
        from .inbox import now_iso
        from .liveturn import rest_of_turn
        from .runs import _Ended, _kill_tree, parse_result

        r = self.runs
        if p is not None and p.poll() is None:
            try:
                _kill_tree(p)
            except Exception:  # noqa: BLE001: a process that will not die is ended on the row anyway
                pass
        out = r.out_dir / f"{cid}.out"
        res = parse_result(out.read_text(encoding="utf-8", errors="replace")) if out.is_file() else {}
        stream = r.out_dir / f"{c.get('liveIn') or cid}.stream"
        mine = not c.get("liveIn") or (out.is_file() and out.stat().st_size > 0)
        if (res.get("result") is None and not res.get("is_error") and p is None and stream.is_file() and mine
                and rest_of_turn(stream, out, int(c.get("streamFrom") or 0))):  # fix E: its result sat in the stream
            res = parse_result(out.read_text(encoding="utf-8", errors="replace"))
        if res.get("result") is not None or res.get("is_error"):
            r.procs[cid] = _Ended(1 if res.get("is_error") else 0)
            return r._finish(cid, r.procs[cid]) + f" (finished from its output by the watchdog: {why})"
        mins = round(silent / 60, 1)
        r.store.update(f"commands/{cid}", {"status": "lost", "endedAt": now_iso(), "error": error,
                                           "stall": {"why": why, "minutes": mins, "at": now_iso()}})
        r.procs.pop(cid, None)
        r.sid_of.pop(cid, None)
        self.quiet.pop(cid, None)
        r._answer_back(c, {"status": "answered", "error": error})
        if getattr(r, "claims", None) is not None:
            try:  # its own claim goes, so the session's next run can take it
                r.claims.release_run(cid)
            except (Exception, SystemExit):
                pass
        line = f"{cid}: {why}, {mins} min quiet: lost, ended by the watchdog"
        fn = getattr(r, "rerun_lost", None)
        if callable(fn):
            try:
                new, said = fn(cid)
                line += f"; {said}" if said else (f"; sent again as {new}" if new else "")
            except Exception as e:  # noqa: BLE001: the row is ended either way
                line += f"; rerun failed: {type(e).__name__}: {str(e)[:160]}"
        return line
