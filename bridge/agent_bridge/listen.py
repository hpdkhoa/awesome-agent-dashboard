"""The counts behind the avatar and /status, from the local database (plan b73e97ad p10; the owner's picks, 2026-11-11:
"C: bridges publish, avatar listens"; 2026-11-29: agent data is off Firestore, so no Firestore listen is left here)."""

from __future__ import annotations

import time

STATUSES = ["new", "waiting"]  # the commands a bridge still has to act on
GOING = ["new", "running", "waiting", "stopping"]  # chain.GOING
LIVE_SECONDS = 180  # inbox.LIVE_SECONDS
INBOX = ["open", "answered", "delivering"]  # deliver.py's statuses; the avatar counts "open"


class LocalAccountFeeds:
    """Commands going, sessions beating, inbox questions open, machines, the newest plans, and the newest open plan's
    current version and step states, from the local database (localdb.LocalFeed). read() gives what
    status.Status._read gives from its queries."""

    def __init__(self, store, wall=time.time, live_count=None):
        from .localdb import LocalFeed, with_ids

        self.store, self.wall = store, wall
        self._feed, self._ids = LocalFeed, with_ids
        self.commands = LocalFeed(store, "commands", lambda s: with_ids(s, "commands", [("status", "IN", GOING)]), "commands(going)")
        # sessions open now: their heartbeats, as before the local database (app sessions and bridge runs alike);
        # the beats are local, so listening costs no Firestore read. read() counts the ones under LIVE_SECONDS old.
        self.live = LocalFeed(store, "liveSessions", lambda s: s.find("liveSessions"), "liveSessions")
        self.live_count = live_count or _open_sessions
        self.inbox = LocalFeed(store, "inbox", lambda s: with_ids(s, "inbox", [("status", "IN", INBOX)]), "inbox(open,answered,delivering)")
        self.machines = LocalFeed(store, "machines", lambda s: with_ids(s, "machines"), "machines")
        self.plans = LocalFeed(store, "plans", lambda s: with_ids(s, "plans", None, "updatedAt", 5), "plans(5)")
        self.plan_key = None
        self.version = None
        self.steps = None

    def _plan(self, plan: dict):
        key = (plan["id"], plan.get("current", 0))
        if key != self.plan_key:
            pid, cur = key
            self.version = self._feed(self.store, "planVersions", lambda s: [d for d in [s.get(f"planVersions/{pid}_v{cur}")] if d], "planVersions")
            self.steps = self._feed(self.store, "planSteps", lambda s: self._ids(s, "planSteps", [("planId", "EQUAL", pid)]), "planSteps")
            self.plan_key = key
        return self.version.current(), self.steps.current()

    def read(self, now: float) -> dict | None:
        rows = [f.current() for f in (self.commands, self.inbox, self.machines, self.plans)]
        if any(r is None for r in rows):
            return None
        going, waiting, machines, plans = rows
        live = self.live.current() if self.live is not None else None
        if live is None:
            live = [{"beatAt": _iso(now)} for _ in range(self.live_count())]
        cutoff = _iso(now - LIVE_SECONDS)
        plans = sorted(plans, key=lambda p: p.get("updatedAt") or "", reverse=True)
        plan = next((p for p in plans if p.get("status", "open") == "open"), None)
        plan_out = None
        if plan:
            v, st = self._plan(plan)
            if v is None or st is None:
                return None
            steps = [s.get("id") for s in (((v[0] if v else {}).get("parts") or {}).get("steps") or [])]
            states = {d.get("stepId"): d.get("state") for d in st}
            plan_out = {"id": plan["id"], "title": plan.get("title", ""), "phase": plan.get("phase", ""),
                        "stepsDone": sum(1 for i in steps if states.get(i) == "done"), "stepsAll": len(steps),
                        "steps": [{"id": i, "state": states.get(i) or "next"} for i in steps]}
        return {"going": len(going), "sessions": sum(1 for s in live if (s.get("beatAt") or "") >= cutoff),
                "inbox": sum(1 for i in waiting if i.get("status") == "open"), "machines": machines, "plan": plan_out}

    def close(self) -> None:
        for f in (self.commands, self.live, self.inbox, self.machines, self.plans, self.version, self.steps):
            if f is not None:
                f.close()


def _open_sessions() -> int:
    """Sessions open in the app or a terminal on this machine, from the process scan (runs.claude_processes)."""
    from .runs import claude_processes

    seen = claude_processes()
    return 0 if seen is None else sum(1 for sid, _ in seen if sid)


def _iso(t: float) -> str:
    from datetime import datetime, timezone

    return datetime.fromtimestamp(t, timezone.utc).isoformat(timespec="seconds")
