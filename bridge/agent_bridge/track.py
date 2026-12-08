"""Fast track: what a running run does now, read from its own tool calls (the owner, 2026-12-08, review 9474945f: "the
thing to show when running I'm thinking about same kind of headline current has in run item but I want it to be faster
track and maybe more interact."; the pick on "fast track": "yes").

The headline is set by the session itself (measured on 19 long runs: one every 10.4 minutes). The bridge already reads
every tool call of a run's .out for the stuck watch (stuck.py Calls); each new call becomes one plain line here, so the
line needs nothing from the session.

runTracks/<run id>: {id, planId, stepId, sessionId, machine, n (calls so far), files (distinct files read or edited),
  text, kind, at, last: [{text, kind, at}] newest first, up to KEEP}. Written when a new call was read, at most every
  EVERY seconds; deleted when the run is gone from the bridge. Its own collection, so the page asks again for these few
  rows only, not for every run.
A line holds a file's name (never its path), a shell call's own description (never the command), a question's or a
result's title; all redacted.
"""
from __future__ import annotations

import os
from datetime import datetime, timezone

from .redact import redact

EVERY = 5
KEEP = 8


def _cut(s, n: int) -> str:
    s = redact(" ".join(str(s or "").split()), n + 40)
    return s if len(s) <= n else s[: n - 1] + "…"


def _name(p) -> str:
    return os.path.basename(str(p or "").replace("\\", "/")) or "a file"


def line_of(name: str, inp) -> tuple[str, str, str]:
    """(kind, text, file) of one tool call. kind: read, write, run, search, ask, result, head, step, kb, helper, other."""
    i = inp if isinstance(inp, dict) else {}
    n = str(name or "")
    tail = n.split("__")[-1]
    if n == "Read":
        return "read", "Reads " + _cut(_name(i.get("file_path")), 60), _name(i.get("file_path"))
    if n in ("Edit", "Write", "NotebookEdit"):
        f = _name(i.get("file_path") or i.get("notebook_path"))
        return "write", "Edits " + _cut(f, 60), f
    if n in ("Bash", "PowerShell"):
        return "run", _cut(i.get("description") or "Runs a command", 80), ""
    if n in ("Grep", "Glob"):
        return "search", "Searches the code for " + _cut(i.get("pattern"), 40), ""
    if n in ("WebSearch", "WebFetch"):
        return "search", "Looks it up on the web", ""
    if n == "Agent":
        return "helper", "Starts a helper: " + _cut(i.get("description"), 50), ""
    if tail == "inbox_ask":
        return "ask", "Asks: " + _cut(i.get("title") or i.get("question"), 70), ""
    if tail == "inbox_result":
        return "result", "Hands in a result: " + _cut(i.get("title"), 70), ""
    if tail == "headline":
        return "head", "Sets its headline: " + _cut(i.get("now"), 70), ""
    if tail == "step_update":
        return "step", _cut(f"Reports step {i.get('step') or i.get('step_id') or ''} {i.get('state') or ''}", 60), ""
    if tail in ("record_add", "record_query", "record_edit"):
        return "kb", "Uses the knowledge base", ""
    return "other", "Uses " + _cut(tail or "a tool", 40), ""


class Track:
    """One run's track, fed by stuck.Calls with each new tool call."""

    def __init__(self):
        self.n, self.files, self.last, self.dirty = 0, set(), [], False

    def add(self, name: str, inp, now: float) -> None:
        kind, text, f = line_of(name, inp)
        self.n += 1
        if f:
            self.files.add(f)
        at = datetime.fromtimestamp(now, timezone.utc).isoformat(timespec="seconds")
        self.last = [{"text": text, "kind": kind, "at": at}, *self.last][:KEEP]
        self.dirty = True

    def row(self, cid: str, c: dict) -> dict:
        top = self.last[0] if self.last else {"text": "", "kind": "other", "at": ""}
        return {"id": cid, "planId": c.get("planId") or "", "stepId": c.get("stepId") or "", "sessionId": c.get("sessionId") or "",
                "machine": c.get("machine") or "", "n": self.n, "files": len(self.files), "text": top["text"], "kind": top["kind"],
                "at": top["at"], "last": self.last}
