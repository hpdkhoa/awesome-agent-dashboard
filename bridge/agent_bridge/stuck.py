"""F13 stuck call watchdog (plan bf73af63; the step: "a tool call running over N minutes is flagged on the Runs tab and
pushed"; its check: "a sleep 400 call shows the flag"; the owner's picks 2026-11-23: "Start F13, build now",
"Settable, default 5"; the source rule, rules-review.md: "No single tool call blocks longer than 5 minutes").

Every EVERY seconds the bridge reads what each running run added to its <cid>.out (claude's stream-json): a tool_use
opens a call, the tool_result with its id closes it. A call still open after N minutes (meta/runs stuckMinutes, default
5) is written on the run row as stuckCall {tool, input, since, minutes} and pushed to the owner's phone once. When the
call returns, the row keeps the flag with returnedAt and the minutes it took, so the page still shows it was stuck.
The start of a call is the time the bridge first read it (at most EVERY seconds late).
"""

from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from pathlib import Path

from .redact import redact
from . import orders
from .autohead import at_step, while_open
from .track import EVERY as track_every, Track

DEFAULT_MINUTES = 5
EVERY = 20
TRACK_EVERY = track_every


def _iso(t: float) -> str:
    return datetime.fromtimestamp(t, timezone.utc).isoformat(timespec="seconds")


def limit_minutes(prefs: dict) -> float:
    try:
        n = float(prefs.get("stuckMinutes") or DEFAULT_MINUTES)
    except (TypeError, ValueError):
        return DEFAULT_MINUTES
    return n if n > 0 else DEFAULT_MINUTES


def _input_text(name: str, inp) -> str:
    if isinstance(inp, dict):
        for k in ("command", "url", "file_path", "pattern", "prompt", "description"):
            if inp.get(k):
                return redact(" ".join(str(inp[k]).split()), 160)
        return redact(json.dumps(inp, ensure_ascii=False)[:160], 160)
    return ""


class Calls:
    """The open tool calls of one run's .out, read on from where the last read stopped."""

    def __init__(self, path: Path):
        self.path, self.pos, self.rest = path, 0, b""
        self.open: dict[str, dict] = {}  # tool_use id -> {tool, input, since}
        self.closed: dict[str, float] = {}  # tool_use id -> when its result was read
        self.track = Track()  # track.py: each new call is one line of the run's fast track
        self.seen: set[str] = set()
        self.newest = ""  # the tool_use id of the newest call: while it is open, the headline counts its minutes
        self.shown = -1  # the minutes of the newest call last put on the headline

    def read(self, now: float) -> None:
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
            if b'"tool_use' not in raw and b'"tool_result' not in raw:
                continue
            try:
                m = json.loads(raw)
            except ValueError:
                continue
            msg = m.get("message") or {}
            for b in msg.get("content") or [] if isinstance(msg.get("content"), list) else []:
                if not isinstance(b, dict):
                    continue
                if b.get("type") == "tool_use" and b.get("id") and b["id"] not in self.seen:
                    self.seen.add(b["id"])
                    self.track.add(str(b.get("name") or ""), b.get("input"), now)
                    self.newest, self.shown = b["id"], -1
                if b.get("type") == "tool_use" and b.get("id") and b["id"] not in self.closed:
                    self.open.setdefault(b["id"], {"tool": str(b.get("name") or "?"),
                                                   "input": _input_text(str(b.get("name")), b.get("input")), "since": now})
                elif b.get("type") == "tool_result" and b.get("tool_use_id"):
                    self.open.pop(b["tool_use_id"], None)
                    self.closed[b["tool_use_id"]] = now


class Watchdog:
    def __init__(self, runs, clock=time.time):
        self.runs, self.clock = runs, clock
        self.calls: dict[str, Calls] = {}
        self.flagged: dict[str, str] = {}  # cid -> tool_use id on the row now
        self.tracked: set[str] = set()  # cid with a runTracks row
        self.last = 0.0
        self.last_track = 0.0

    def track(self, now: float) -> None:
        """track.py: every track.EVERY seconds each going run's new tool calls are read and its runTracks row written,
        only when a call was added. A run gone from the bridge loses its row; its last lines move onto its commands doc."""
        r = self.runs
        self.last_track = now
        for cid in list(r.procs):
            out = r.out_dir / f"{cid}.out"
            if not out.is_file():
                continue
            calls = self.calls.setdefault(cid, Calls(out))
            calls.read(now)
            if calls.track.dirty:
                calls.track.dirty = False
                c = r.store.get(f"commands/{cid}") or {}
                row = calls.track.row(cid, c)
                r.store.put_many({f"runTracks/{cid}": row})
                self.tracked.add(cid)
                h = at_step(c, row, now) if c else None  # D: the headline follows each new step (autohead.py)
                if h:
                    r.store.update(f"commands/{cid}", {"headline": h})
            elif calls.newest in calls.open:  # the newest step still goes: its minutes on the headline (autohead.while_open)
                since = calls.open[calls.newest]["since"]
                mins = int((now - since) // 60)
                if mins >= 1 and mins != calls.shown:  # one read and at most one write a minute per run
                    calls.shown = mins
                    c = r.store.get(f"commands/{cid}") or {}
                    h = while_open(c, calls.track.row(cid, c), since, now) if c else None
                    if h:
                        r.store.update(f"commands/{cid}", {"headline": h})
        for cid in [c for c in self.tracked if c not in r.procs]:
            self.tracked.discard(cid)
            # the last track.KEEP lines stay with the run for the replay (the owner, 2026-12-09, review 9d9e4e5d:
            # "Keep the last 8 lines")
            t = self.calls.get(cid)
            if t is not None and t.track.last:
                try:
                    r.store.update(f"commands/{cid}", {"track": {"n": t.track.n, "files": len(t.track.files), "last": list(t.track.last)}})
                except Exception:  # noqa: BLE001: the replay only loses its lines
                    pass
            try:
                r.store.delete(f"runTracks/{cid}")
            except Exception:  # noqa: BLE001: a row left behind is only an old line
                pass

    def scan(self, force: bool = False) -> list[str]:
        now = self.clock()
        if force or now - self.last_track >= TRACK_EVERY:
            try:
                self.track(now)
            except Exception:  # noqa: BLE001: the fast track never stops the stuck watch
                pass
        if not force and now - self.last < EVERY:
            return []
        self.last = now
        r = self.runs
        n = limit_minutes(r.prefs() if hasattr(r, "prefs") else {})
        log = []
        live = set()
        # a flagged run that ended since the last scan (scans run every EVERY s, the run's end is read each step) is read
        # once more, so the result of its stuck call still writes returnedAt on the row
        for cid in list(r.procs) + [c for c in self.flagged if c not in r.procs]:
            out = r.out_dir / f"{cid}.out"
            if not out.is_file():
                continue
            if cid in r.procs:  # an ended run is read this once, then let go
                live.add(cid)
            calls = self.calls.setdefault(cid, Calls(out))
            calls.read(now)
            had = self.flagged.get(cid)
            if had and had not in calls.open:  # the stuck call returned: keep the flag, say when
                since = calls.closed.get(had, now)
                c = r.store.get(f"commands/{cid}") or {}
                s = dict(c.get("stuckCall") or {})
                if s:
                    first = datetime.fromisoformat(s["since"]).timestamp()
                    s.update(returnedAt=_iso(since), minutes=round((since - first) / 60, 1))
                    r.store.update(f"commands/{cid}", {"stuckCall": s})
                    log.append(f"{cid}: stuck call {s['tool']} returned after {s['minutes']} min")
                self.flagged.pop(cid, None)
            stuck = [(tid, x) for tid, x in calls.open.items() if now - x["since"] >= n * 60]
            if not stuck:
                continue
            tid, x = min(stuck, key=lambda t: t[1]["since"])
            mins = round((now - x["since"]) / 60, 1)
            row = {"tool": x["tool"], "input": x["input"], "since": _iso(x["since"]), "minutes": mins, "limit": n,
                   "at": _iso(now), "id": tid}
            if self.flagged.get(cid) != tid:
                pushed = 0
                if getattr(r, "push", None) is not None:
                    c = r.store.get(f"commands/{cid}") or {}
                    title = f"Stuck call: {x['tool']} over {n:g} min"
                    body = f"{x['input'][:120]} · run: {str(c.get('prompt') or '').splitlines()[0][:80] if c.get('prompt') else cid}"
                    pushed = r.push.notify(title, body, "/?tab=runs", tag=f"stuck-{cid}")
                row["pushed"] = pushed
                self.flagged[cid] = tid
                c = r.store.get(f"commands/{cid}") or {}
                orders.note(r.store, orders.FIELD, "stuck watch", f"Flagged a stuck call: {x['tool']}", f"it runs over {n:g} minutes ({mins} now)",
                            plan=c.get("planId", ""), step=c.get("stepId", ""), session=c.get("sessionId", ""), run=cid,
                            changes={"set": {f"commands/{cid}": {"stuckCall": row}}})  # event sourced: the flag is the order's change
                log.append(f"{cid}: stuck call {x['tool']} {mins} min ({x['input'][:60]}), pushed to {pushed}")
            else:  # the minutes of a flag already given: a count, not a new decision
                row["pushed"] = (r.store.get(f"commands/{cid}") or {}).get("stuckCall", {}).get("pushed", 0)
                r.store.update(f"commands/{cid}", {"stuckCall": row})
        for cid in list(self.calls):
            if cid not in live:
                self.calls.pop(cid, None)
                self.flagged.pop(cid, None)
        return log
