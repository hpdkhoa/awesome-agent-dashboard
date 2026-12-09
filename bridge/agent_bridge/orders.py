"""Orders log: one line per decision, with who decided and why (the owner, 2026-12-08, review 9474945f: "Pick the orders
log (A) and build it with the two levels. then B is an option to trigger on or off for which room."; before it: "yes I
want to see what happening and what happened with why it is like that"; "each plan is a small room inside the big
field ... the orchestrator will have sub level inside each room").

The rules that decide stay where they are (chain.py, coordinator.py, moves.py, forks.py, claims.py, stepgate.py,
stuck.py, the usage pause in runs.py). Each writes one line here when it decides; no rule reads this log.

orders/<id>: {id, at, level, who, what, why, planId, stepId, sessionId, runId, machine}
  level "room":  decided inside one plan (the room lead's level): which step starts, what is held, a worker's question
                 the plan's session answers, the owner's move carried out, a step held for its check, two results joined
                 for a run that starts from both.
  level "field": decided over the plans (the field lead's level): which box holds a run, a pause before the usage
                 limit, a stuck call, a question sent to the owner's inbox, a plan opened by a fork.
  who: the part that decided ("chain", "room lead", "coordinator", "step gate", "owner", "claims", "usage limit",
       "stuck watch", "question routing", "join").

A line that cannot be written is dropped: the log never stops a decision.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

ROOM, FIELD = "room", "field"


def note(store, level: str, who: str, what: str, why: str = "", plan: str = "", step: str = "", session: str = "",
         run: str = "", machine: str = "") -> str:
    """Writes one order; returns its id, or "" when it could not be written."""
    try:
        from .redact import redact
        oid = uuid.uuid4().hex[:20]
        store.put_many({f"orders/{oid}": {
            "id": oid, "at": datetime.now(timezone.utc).isoformat(timespec="milliseconds"), "level": level if level in (ROOM, FIELD) else FIELD,
            "who": str(who)[:40], "what": redact(" ".join(str(what).split()), 200), "why": redact(" ".join(str(why).split()), 300),
            "planId": str(plan or ""), "stepId": str(step or ""), "sessionId": str(session or ""), "runId": str(run or ""),
            "machine": str(machine or "")}})
        return oid
    except Exception:  # noqa: BLE001
        return ""
