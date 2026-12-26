"""The family of a run: the box, runner, model, effort and folder a thread of work keeps from its first run.

The owner's words (2026-12-27): "I want the first session or run will keep the config for model and not follow the
default, the child session/run inherit from the parent so no change model effort for a thread of work." / "also the
reply, answer, review, approve and all note in the inbox section need to apply this rule too." / "keep it as code so
when I run with local model later then the box, model, effort, location is kept in the inheritance family of runs".

How it works:
- Every run the bridge starts writes `family` on its command record: {box, runner, model, effort, cwd, root}. The first
  run of a thread is the root: its own pick (else the box setting, else the default) becomes the family.
- A later run of the same thread (a message, an inbox answer, an ask back, a step of the plan, a fork, a fresh session
  with a handoff, a join, a check) finds its parent session (its sessionId, else its plan's session, else the session
  it was started from) and takes that session's family whole. The Runs tab setting, the box setting and a step's own
  pick never change a running thread (the owner, 2026-12-27: "B. Family wins").
- A run the owner sends to another box moves the family there: box and folder follow, model and effort stay (the
  owner, 2026-12-27: "A. Move allowed, family follows"). Its command carries the family, for a box with its own database.
- A thread run before this code has no `family` yet: its earliest run that names an exact model and effort stands in as
  the root, read from the stored rows, no old record is written.
- The family names its runner ("claude", "ollama", "vllm"), so a thread started on a local model keeps its box, model
  and effort too. A local run's sessionId is the Claude session it reads as context, not its own thread, so local rows
  never give their family to a Claude session.
"""
from __future__ import annotations

KEYS = ("box", "runner", "model", "effort", "cwd")
LOCAL = ("ollama", "vllm")


def runner_of(c: dict) -> str:
    """The runner a command row ran on: claude, ollama or vllm."""
    if c.get("action") == "local" or c.get("engine") in LOCAL:
        return c.get("engine") if c.get("engine") in LOCAL else ("vllm" if c.get("server") == "vllm" else "ollama")
    return "claude"


def make(box: str, runner: str, model: str, effort: str, cwd: str, root: str) -> dict:
    return {"box": box or "", "runner": runner or "claude", "model": model or "", "effort": effort or "",
            "cwd": cwd or "", "root": root or ""}


def _when(r: dict) -> str:
    return str(r.get("startedAt") or r.get("createdAt") or "")


def of_session(store, sid: str, models=(), efforts=()) -> dict | None:
    """The family of a Claude session: the `family` of its earliest run that has one; else its earliest run with an
    exact model and effort (a thread from before this code). None: the session has no run of the bridge yet."""
    if not sid or sid == "unknown":
        return None
    rows = [r for r in store.where("commands", "sessionId", sid) if r.get("action") != "local" and runner_of(r) == "claude"]
    rows.sort(key=_when)
    fams = [r["family"] for r in rows if isinstance(r.get("family"), dict) and r["family"].get("model")]
    if fams:
        # model, effort and runner from the first run; the box and folder from the newest, so a thread the owner moved
        # to another box stays there (the owner, 2026-12-27: "A. Move allowed, family follows")
        return {**fams[0], "box": fams[-1].get("box") or fams[0].get("box") or "", "cwd": fams[-1].get("cwd") or fams[0].get("cwd") or ""}
    for r in rows:
        if r.get("model") in models and r.get("effort") in efforts:
            return make(r.get("machine") or "", "claude", r["model"], r["effort"], r.get("cwd") or r.get("folder") or "",
                        r.get("id") or "")
    return None


def parent_session(store, c: dict) -> str:
    """The session a run continues: its own sessionId (a message, an answer, an ask back, a fork, a join), else its
    plan's session (a step run, a check, a glance), else the session it was started from (a plan from a session).
    "" for a new thread (a Start)."""
    if c.get("action") in ("start", "local") and not c.get("planId"):
        return ""  # a Start opens a new thread; a local run's sessionId is only its context
    sid = str(c.get("sessionId") or "")
    if sid and sid != "unknown":
        return sid
    pid = str(c.get("planId") or "")
    if pid:
        plan = store.get(f"plans/{pid}") or {}
        if plan.get("sessionId") and not c.get("forkPlan"):
            return str(plan["sessionId"])
        src = str((plan.get("forkOf") or {}).get("planId") or "")  # a fork of a plan: the plan it came from
        if src:
            got = str((store.get(f"plans/{src}") or {}).get("sessionId") or "")
            if got:
                return got
    return str(c.get("sourceSessionId") or "")


class Families:
    """The bridge's family lookups, cached per command id for the life of the run (run_with is read several times)."""

    def __init__(self, store, models=(), efforts=()):
        self.store, self.models, self.efforts = store, tuple(models), tuple(efforts)
        self.cache: dict[str, dict | None] = {}

    def inherited(self, c: dict) -> dict | None:
        """The family this command takes from its parent session, or None for a new thread."""
        cid = str(c.get("id") or "")
        if cid in self.cache:
            return self.cache[cid]
        own = c.get("family")
        if isinstance(own, dict) and own.get("model") and own.get("root") != cid:
            got = dict(own)  # set before (a retry, a send to another box): kept as it was
        else:
            got = of_session(self.store, parent_session(self.store, c), self.models, self.efforts)
        if cid:
            if len(self.cache) > 500:
                self.cache.clear()
            self.cache[cid] = got
        return got

    def drop(self, cid: str) -> None:
        self.cache.pop(cid, None)
