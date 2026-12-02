"""The work pulse of each running run (the owner's words, 2026-12-01: "I want the status update correct and on time when I
look at it, also I don't want the stale or idle, if it running then make a hash or something to see if the work is still
on and nothing stuck").

A thread reads each running run every TICK seconds and keeps its pulse in memory; the page asks POST /text {"pulse": true}
and the pulse itself is never written to the database. The hash is made of what really moves:
- the run's .out events (claude streams its thinking, text and tool calls there). A tool_progress line is left out: claude
  writes one about every 30 s while a command is open, moving or not, so it proves nothing;
- the processes of its commands: pid, CPU time, bytes read, written and other (sockets). claude.exe itself, conhost and the
  MCP servers are left out: they tick with no work done (measured on 4 runs, 2026-12-01).
The same hash for STILL seconds: the pulse says "still", with how long. A command that only waits (a sleep) reads still
too; a command that polls reads moving: the hash tells movement, not usefulness.

The headline: a headline call waits for the commands sent before it in one message (16 of 132 were written over 60 s
late, the worst 1,172 s). Its words are in the .out when claude sends it, so they are taken from there, at that moment;
Inbox.headline then leaves that one alone when the tool runs at last. With no headline for REMIND seconds a flag file is
written; the run's PostToolUse hook (pulsehook.py) hands the reminder to the session after its next tool call.
"""

from __future__ import annotations

import hashlib
import json
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from .redact import redact

TICK = 2.0
STILL = 120.0  # seconds with the same hash before the pulse says "still"
REMIND = 300.0  # the owner's headline rule: at least every 5 minutes
MCP_START = 30.0  # claude gives its MCP servers 30 s to start: an older child is a server, not a command
HEADLINE = "mcp__agent-inbox__headline"
WAITS = {"mcp__agent-inbox__inbox_ask", "mcp__agent-inbox__inbox_wait", "AskUserQuestion"}
ACTIONS = ("message", "start", "plan")
KEEP_PRINTS = 5


def iso(t: float) -> str:
    return datetime.fromtimestamp(t, timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def epoch(s: str) -> float:
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return 0.0


def _clean(s) -> str:
    return " ".join(str(s or "").split())[:200]


def fingerprint(now, next_="", done=None, total=None) -> str:
    """One headline call by its words and numbers (the same for the call as sent and as it runs)."""
    nums = [None if v is None else int(v) for v in (done, total)]
    return hashlib.sha1(json.dumps([_clean(now), _clean(next_), *nums]).encode()).hexdigest()[:12]


def headline_of(inp: dict, at: float) -> dict:
    """The headline record of one call. Raises ValueError with what the session must give."""
    now = _clean(inp.get("now"))
    done, total, eta = inp.get("done"), inp.get("total"), inp.get("eta_minutes")
    if not now:
        raise ValueError("headline needs now: what you are doing now")
    if (done is None) != (total is None):
        raise ValueError("give done and total together, or neither")
    if total is not None and (total <= 0 or done < 0 or done > total):
        raise ValueError("done and total: 0 <= done <= total, total > 0")
    h = {"now": redact(now, 200), "next": redact(_clean(inp.get("next")), 200), "at": iso(at)}
    if total is not None:
        h.update(done=int(done), total=int(total), pct=round(100 * done / total))
    if eta is not None and eta >= 0:
        h["eta"] = iso(at + float(eta) * 60)
    return h


def what_of(inp: dict) -> str:
    """One line on an open tool call: the description the session gave it, else its file, pattern or command."""
    for k in ("description", "file_path", "pattern", "query", "title", "command", "url"):
        if isinstance(inp.get(k), str) and inp[k].strip():
            return redact(" ".join(inp[k].split())[:140], 140)
    return ""


class OutReader:
    """One run's .out, read on from where the last read stopped."""

    def __init__(self, path: Path):
        self.path, self.at, self.events, self.rest, self.done = path, 0, 0, b"", False
        self.open: dict[str, dict] = {}  # tool calls with no result yet
        self.headlines: list[tuple[str, dict]] = []  # headline calls seen and not yet taken
        self.digest = hashlib.sha1()

    def read(self, now: float) -> None:
        try:
            with open(self.path, "rb") as f:
                f.seek(self.at)
                data = f.read()
        except OSError:
            return
        self.at += len(data)
        *lines, self.rest = (self.rest + data).split(b"\n")
        for line in lines:
            try:
                e = json.loads(line)
            except ValueError:
                continue
            if isinstance(e, dict) and e.get("type") != "tool_progress":
                self.events += 1
                self.digest.update(line)
                self._event(e, now)

    def _event(self, e: dict, now: float) -> None:
        if e.get("parent_tool_use_id"):
            return  # a subagent's event is movement; its calls are not the run's own
        if e.get("type") == "result":
            self.done = True
        if e.get("type") not in ("assistant", "user"):
            return
        content = (e.get("message") or {}).get("content")
        for b in content if isinstance(content, list) else []:
            if not isinstance(b, dict):
                continue
            if b.get("type") == "tool_use":
                inp = b.get("input") if isinstance(b.get("input"), dict) else {}
                self.open[b.get("id", "")] = {"name": b.get("name", "?"), "what": what_of(inp), "since": now}
                if b.get("name") == HEADLINE:
                    self.headlines.append((b.get("id", ""), inp))
            elif b.get("type") == "tool_result":
                self.open.pop(b.get("tool_use_id", ""), None)


def command_moves(pid, after: float) -> list | None:
    """The run's command processes (below its claude, younger than `after`): what each has used. None: claude is gone."""
    import psutil

    try:
        kids = psutil.Process(int(pid)).children(recursive=True)
    except (psutil.Error, TypeError, ValueError):
        return None
    out = []
    for p in kids:
        try:
            if p.create_time() < after or p.name().lower() == "conhost.exe":
                continue
            c = p.cpu_times()
            row = [p.pid, round(c.user + c.system, 1)]
            try:
                i = p.io_counters()
                row += [i.read_bytes, i.write_bytes, getattr(i, "other_bytes", 0)]
            except (psutil.Error, AttributeError):
                pass
            out.append(row)
        except psutil.Error:
            continue
    return sorted(out)


class Pulses:
    def __init__(self, store, machine: str, out_dir: Path, clock=time.time, moves=command_moves, mine=None):
        self.store, self.out_dir, self.clock, self.moves = store, Path(out_dir), clock, moves
        self.mine = mine or (lambda c: c.get("machine") == machine)
        self.readers: dict[str, OutReader] = {}
        self.rows: dict[str, dict] = {}
        self.changed: dict[str, float] = {}
        self.error = ""
        self.lock = threading.Lock()

    def flag(self, cid: str) -> Path:
        return self.out_dir / f"{cid}.remind"

    def step(self) -> None:
        runs = [c for c in self.store.where("commands", "status", "running")
                if c.get("action") in ACTIONS and c.get("pid") and self.mine(c)]
        rows = {}
        for c in runs:
            try:
                rows[c["id"]] = self.one(c)
            except Exception as e:  # one run's bad read never hides the others
                rows[c["id"]] = {"run": c["id"], "state": "unread", "error": redact(str(e), 200), "at": iso(self.clock())}
        with self.lock:
            self.rows = rows
            self.read_at = self.clock()
        for cid in set(self.readers) - {c["id"] for c in runs}:
            self.readers.pop(cid, None)
            self.changed.pop(cid, None)
            self.flag(cid).unlink(missing_ok=True)
            (self.out_dir / f"{cid}.settings.json").unlink(missing_ok=True)

    def one(self, c: dict) -> dict:
        cid, now = c["id"], self.clock()
        r = self.readers.get(cid)
        cold = r is None
        if cold:
            r = self.readers[cid] = OutReader(self.out_dir / f"{cid}.out")
        r.read(now)
        if cold:  # a bridge that just started: the earlier headlines are on the row already, only a waiting one counts
            r.headlines = [h for h in r.headlines if h[0] in r.open]
            try:  # an open call was sent before this look; the last write to the .out is the latest it can be
                t = min(now, r.path.stat().st_mtime)
            except OSError:
                t = now
            for o in r.open.values():
                o.update(since=t, atLeast=True)
        self._headlines(c, r, now, t if cold else now, cold)
        started = epoch(c.get("startedAt", "")) or now
        procs = self.moves(c.get("pid"), started + MCP_START)
        h = hashlib.sha1(r.digest.digest() + json.dumps(procs).encode()).hexdigest()[:8]
        if cold:
            self.changed[cid] = now
        elif h != (self.rows.get(cid) or {}).get("hash"):
            self.changed[cid] = now
        quiet = now - self.changed[cid]
        tools = [o for o in r.open.values() if o["name"] not in WAITS | {HEADLINE}]
        if r.done:
            state = "ending"
        elif procs is None:
            state = "gone"
        elif self._waits_for_owner(c, r):
            state = "you"  # no movement is right while the owner's answer is awaited
        elif quiet >= STILL:
            state = "still"
        else:
            state = "command" if tools else "thinking"
        row = {"run": cid, "state": state, "hash": h, "at": iso(now), "changedAt": iso(self.changed[cid]),
               "quiet": round(quiet), "events": r.events, "procs": len(procs or [])}
        if tools:
            o = min(tools, key=lambda o: o["since"])
            row["tool"] = {"name": o["name"], "what": o["what"], "since": iso(o["since"]), "open": len(tools),
                           **({"atLeast": True} if o.get("atLeast") else {})}
        self._remind(c, state, now)
        return row

    def _waits_for_owner(self, c: dict, r: OutReader) -> bool:
        if not r.open:
            return False
        calls = [o["name"] for o in r.open.values()]
        if all(n in WAITS | {HEADLINE} for n in calls) and any(n in WAITS for n in calls):
            return True  # a command open beside the question is work of its own: it is watched
        return bool(c.get("sessionId")) and any(
            i.get("kind") == "approval" and i.get("status") == "open"
            for i in self.store.where("inbox", "sessionId", c["sessionId"]))

    def _headlines(self, c: dict, r: OutReader, now: float, at: float, cold: bool = False) -> None:
        for _, inp in r.headlines:
            try:
                h = headline_of(inp, at)
                mark = fingerprint(inp.get("now"), inp.get("next"), inp.get("done"), inp.get("total"))
            except (ValueError, TypeError):
                continue  # the tool itself refuses it and tells the session why
            old = (self.store.get(f"commands/{c['id']}") or {}).get("headline") or {}
            if cold and old.get("prints", [])[-1:] == [mark]:
                # taken before the bridge restarted: its own time stays. Told by the restart itself, not by the .out's
                # time being older than now: a .out written this second, or a test clock behind the wall clock, made a
                # taken headline look new
                continue
            h["prints"] = [*(old.get("prints") or []), mark][-KEEP_PRINTS:]
            self.store.update(f"commands/{c['id']}", {"headline": h})
            c["headline"] = h
        r.headlines = []

    def _remind(self, c: dict, state: str, now: float) -> None:
        last = max(epoch((c.get("headline") or {}).get("at", "")), epoch(c.get("startedAt", "")))
        due = state in ("thinking", "command", "still") and now - last > REMIND
        if due:
            self.flag(c["id"]).write_text(str(round((now - last) / 60)), encoding="utf-8")
        else:
            self.flag(c["id"]).unlink(missing_ok=True)

    read_at = 0.0  # the last whole look, so the page can say when this thread itself stopped

    def answer(self) -> dict:
        with self.lock:
            return {"now": iso(self.clock()), "readAt": iso(self.read_at), "age": round(self.clock() - self.read_at, 1),
                    "still": STILL, "rows": list(self.rows.values()), "error": self.error}

    def run_forever(self) -> None:
        while True:
            try:
                self.step()
                self.error = ""
            except (Exception, SystemExit) as e:  # said on the page, never an old picture shown as now
                self.error = redact(str(e), 200) or type(e).__name__
            time.sleep(TICK)

    def start(self) -> None:
        threading.Thread(target=self.run_forever, daemon=True).start()


def with_hook(args: list[str], out_dir: Path, cid: str, python: str) -> list[str]:
    """The run's --settings with the reminder hook in it; a copy's own settings (copies.guard_args) are kept whole."""
    base = json.loads(Path(args[1]).read_text(encoding="utf-8")) if args[:1] == ["--settings"] else {}
    py = python.replace("pythonw.exe", "python.exe").replace("\\", "/")
    script = str(Path(__file__).with_name("pulsehook.py")).replace("\\", "/")
    flag = str(Path(out_dir) / f"{cid}.remind").replace("\\", "/")
    hook = {"type": "command", "command": f'"{py}" -I "{script}" "{flag}"', "timeout": 10}
    hooks = dict(base.get("hooks") or {})
    hooks["PostToolUse"] = [*hooks.get("PostToolUse", []), {"matcher": "*", "hooks": [hook]}]
    f = Path(out_dir) / f"{cid}.settings.json"
    f.write_text(json.dumps({**base, "hooks": hooks}), encoding="utf-8")
    return ["--settings", str(f), *(args[2:] if base else args)]
