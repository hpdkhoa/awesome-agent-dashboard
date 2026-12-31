"""The bridge sets a run's headline itself (the owner, 2026-12-22, on the flow rating's fix D: "why don't update the
headline at the begin and in every new step or new chain of throught?"; the pick: "A. Bridge sets it, session can
still write its own").

Before, only the session set its headline, with a tool call it often skipped: 503 of the 745 runs over 5 minutes in
30 days had none. The bridge already knows two things without asking a model: the task (the run's prompt, with the
bridge's wrappers taken off, titles.py) and every step the run takes (its tool calls, track.py). So:
- at the start the headline is the task;
- at each new step it is that step's line, with the count of steps and files and the task kept beside it;
- a headline the session wrote itself (the headline tool) stays for OWN_SECONDS; after that the bridge writes again.
The headline keeps its shape on the run row (commands/<id>.headline: now, next, at); by "bridge" marks these.
"""

from __future__ import annotations

from datetime import datetime, timezone

from .redact import redact
from .titles import work_title

OWN_SECONDS = 300  # a headline the session set itself wins this long (the page calls an older one stale)
TASK_MAX = 120


def _iso(t: float) -> str:
    return datetime.fromtimestamp(t, timezone.utc).isoformat(timespec="seconds")


def task_of(c: dict) -> str:
    """The run's task in a few words: its prompt with the bridge's wrappers off; a notice with no work names the step
    or says it goes on."""
    text = str(c.get("ownerText") or c.get("prompt") or "")
    t = work_title(text)
    if not t:
        t = f"Goes on with step {c['stepId']}" if c.get("stepId") else "Goes on with its work"
    return redact(t[:TASK_MAX], TASK_MAX)


def at_start(c: dict, now: float) -> dict:
    return {"now": task_of(c), "next": "", "at": _iso(now), "by": "bridge"}


def _age(h: dict, now: float) -> float:
    try:
        return now - datetime.fromisoformat(str(h.get("at") or "").replace("Z", "+00:00")).timestamp()
    except ValueError:
        return float("inf")


def at_step(c: dict, track_row: dict, now: float) -> dict | None:
    """The headline after a new step, or None when it stays: the session's own is under OWN_SECONDS old, the step is
    the session setting its headline, or the line is the one already shown."""
    h = c.get("headline") or {}
    if h and h.get("by") != "bridge" and _age(h, now) < OWN_SECONDS:
        return None
    text = str(track_row.get("text") or "")
    if not text or track_row.get("kind") == "head":
        return None
    new = {"now": text, "next": "", "at": _iso(now), "by": "bridge", "task": task_of(c),
           "step": int(track_row.get("n") or 0), "files": int(track_row.get("files") or 0)}
    same = all(h.get(k) == new[k] for k in ("now", "step", "files", "by"))
    return None if same else new


def while_open(c: dict, track_row: dict, since: float, now: float) -> dict | None:
    """The headline while the newest step is still going (the owner, 2026-12-31: "yes do the bridge fix." on the stale
    "Runs a command" headline of a 7 minute check): from the first full minute the step's line says how long it runs,
    and the line and its time move on each minute, so the page never reads a working run as stale. None when it stays:
    under a minute, the session's own headline is under OWN_SECONDS old, or the minute is the one already shown."""
    mins = int((now - since) // 60)
    if mins < 1:
        return None
    h = c.get("headline") or {}
    if h and h.get("by") != "bridge" and _age(h, now) < OWN_SECONDS:
        return None
    text = str(track_row.get("text") or "")
    if not text or track_row.get("kind") == "head":
        return None
    step = int(track_row.get("n") or 0)
    if h.get("by") == "bridge" and h.get("running") == mins and h.get("step") == step:
        return None
    return {"now": f"{text}, running {mins} min", "next": "", "at": _iso(now), "by": "bridge", "task": task_of(c),
            "step": step, "files": int(track_row.get("files") or 0), "running": mins, "since": _iso(since)}
