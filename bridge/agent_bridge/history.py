"""History before the orders log (the owner, 2026-12-09, review 9d9e4e5d: "Rebuild from records, marked").

Orders started on 2026-12-08. For the records older than that, each decision the records show is written as an order
marked rebuilt true, at the record's own time, with a why that starts "rebuilt from records:". The why is the rule the
records point to, not a reason anyone wrote down then. A rebuilt order carries no state change (the state is already
there), and its key holds "rebuilt", so a second run writes nothing new.

What the records show, and the order each becomes:
  commands message/start with a plan step  room  "chain" (Run all steps) or "owner" (Run step)  Started step X
  commands chain                           room  "owner"         Started Run all steps
  commands fork                            field "owner"         Opened a new plan as a fork
  commands with pausedUntil                field "usage limit"   Paused a run
  commands with stuckCall                  field "stuck watch"   Flagged a stuck call
  inbox question or approval               field "question routing" (route owner or none) or room (coordinator)
  inbox result, approved                   room  "owner"         Approved a result

python -m agent_bridge.history            prints what it would write (nothing is written)
python -m agent_bridge.history --write    writes it
"""
from __future__ import annotations

import argparse
import re
import sys

from . import orders

START = "2026-12-08"
WHY = "rebuilt from records: "


def _t(x: dict, *keys: str) -> str:
    for k in keys:
        if x.get(k):
            return str(x[k])
    return ""


def approved(x: dict) -> bool:
    """The page's rule (web/src/office.ts approved)."""
    a = x.get("answer") or {}
    return x.get("kind") == "result" and (x.get("verdict") == "done" or (bool(a) and x.get("verdict") != "failed" and (
        a.get("choice") == "Approve" or bool(re.match(r"^\s*approved?\b", str(a.get("text") or ""), re.I)))))


def plan_rows(commands: list[dict], inbox: list[dict], before: str = START) -> list[dict]:
    """The orders the old records show: one dict of note() arguments per decision, oldest first."""
    out = []

    def add(at, level, who, what, why, **ids):
        if at and at < before:
            out.append({"at": at, "level": level, "who": who, "what": what, "why": WHY + why, **ids})

    for c in commands:
        at, ids = _t(c, "createdAt", "startedAt"), {"plan": c.get("planId") or "", "step": c.get("stepId") or "",
                                                     "session": c.get("sessionId") or "", "run": c.get("id") or "", "machine": c.get("machine") or ""}
        act = c.get("action")
        if act in ("message", "start") and c.get("planId") and c.get("stepId"):
            if c.get("chain"):
                add(at, orders.ROOM, "chain", f"Started step {c['stepId']}", "Run all steps sent it (the rules' order)", **ids)
            else:
                add(at, orders.ROOM, "owner", f"Started step {c['stepId']}", "the owner's Run step", **ids)
        elif act == "chain" and c.get("planId"):
            add(at, orders.ROOM, "owner", "Started Run all steps", "the owner's Run all steps", **ids)
        elif act == "fork":
            add(at, orders.FIELD, "owner", "Opened a new plan as a fork" + (f" of {c['planId']}" if c.get("planId") else ""), "the owner's Fork", **ids)
        if c.get("pausedUntil"):
            add(_t(c, "endedAt", "createdAt"), orders.FIELD, "usage limit", "Paused a run" + (f" of step {c['stepId']}" if c.get("stepId") else ""),
                f"the usage limit cut it; it was to go on at {c['pausedUntil']}", **ids)
        s = c.get("stuckCall") or {}
        if s:
            add(_t(s, "at", "since") or at, orders.FIELD, "stuck watch", f"Flagged a stuck call: {s.get('tool') or 'a tool'}",
                f"it ran over its time limit ({s.get('minutes', '?')} minutes)", **ids)
    for x in inbox:
        at, ids = _t(x, "createdAt"), {"plan": x.get("planId") or "", "step": x.get("stepId") or "",
                                       "session": x.get("sessionId") or "", "machine": x.get("machine") or ""}
        title = " ".join(str(x.get("title") or "").split())[:100]
        if x.get("kind") in ("question", "approval"):
            if x.get("route") == "coordinator":
                add(at, orders.ROOM, "question routing", f"Took a worker's question for the room lead: {title}", "its route is coordinator", run=x.get("id", ""), **ids)
            else:
                add(at, orders.FIELD, "question routing", f"Sent a question to the owner's inbox: {title}",
                    "only the owner decides it" + ("" if x.get("route") else " (no route was set then)"), run=x.get("id", ""), **ids)
        elif approved(x):
            add(_t(x.get("answer") or {}, "at") or at, orders.ROOM, "owner", f"Approved a result: {title}", "the owner's answer on the review",
                run=x.get("id", ""), **ids)
    return sorted(out, key=lambda r: r["at"])


def write(store, rows: list[dict]) -> int:
    n = 0
    for r in rows:
        before = store.get(f"orders/{orders.key_of(r['who'], ' '.join(r['what'].split()), r.get('plan', ''), r.get('step', ''), r.get('run', ''), True)}")
        orders.note(store, r["level"], r["who"], r["what"], r["why"], plan=r.get("plan", ""), step=r.get("step", ""),
                    session=r.get("session", ""), run=r.get("run", ""), machine=r.get("machine", ""), rebuilt=True, at=r["at"])
        n += before is None
    return n


def main(argv: list[str] | None = None) -> int:
    a = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    a.add_argument("--write", action="store_true", help="write the rebuilt orders (default: only count them)")
    args = a.parse_args(argv)
    from .config import data_dir
    from .localdb import LocalStore
    store = LocalStore(data_dir() / "data.sqlite")
    rows = plan_rows(store.find("commands"), store.find("inbox"))
    kinds: dict[str, int] = {}
    for r in rows:
        k = f"{r['level']:5} {r['who']:16} {re.sub(r'( of)? step [^ ]+', '', r['what'].split(':')[0])[:40]}"
        kinds[k] = kinds.get(k, 0) + 1
    for k, v in sorted(kinds.items(), key=lambda kv: -kv[1]):
        print(f"{v:6}  {k}")
    print(f"{len(rows):6}  in all, before {START}")
    if args.write:
        print(f"{write(store, rows):6}  written (the rest were there already)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
