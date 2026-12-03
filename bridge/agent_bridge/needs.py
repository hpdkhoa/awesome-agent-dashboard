"""Needs per step (the owner's words, 2026-11-30: "the step run need a way to specify the steps can run without prior
need of previous steps done. the use case is I want to run multiple steps and those step no need previous receipts";
picks "A: Needs list per step", "Tick steps, Run selected", "Stop only what needs it", "Block only what needs it").

A step's needs: a list of step ids (empty: it can start any time), or None when not set (as today: every step before it
in the list). The session proposes the list on the step (parts.steps[].needs); the owner edits it in Per-step picks
(planPicks/<plan id>.steps.<id>.needs: a list, "earlier" for as today, nothing to follow the session's), and the owner's
row wins. The page's twin is web/src/needs.ts.

Optional steps (the owner, 2026-12-03, plan b903c5db: "thêm optional tick cho steps để ghi nhớ và tôi duyệt step nào
optional step nào không"; pick "Tick trên thẻ bước, chủ duyệt": the session proposes, the owner ticks; an optional step
does not hold the steps after it). The session proposes parts.steps[].optional; only the owner's tick
(planPicks/<plan id>.steps.<id>.optional is True) makes a step optional. An optional step is never waited for and its
fail holds no other step."""
from __future__ import annotations


class Needs(dict):
    """The needs per step, with the steps the owner ticked optional (never waited for, never holding)."""
    optional: frozenset = frozenset()


def optional_of(steps: list[dict], picks: dict | None = None) -> frozenset:
    """The steps the owner ticked optional; a session's proposal alone is not enough."""
    rows = (picks or {}).get("steps") or {}
    return frozenset(s["id"] for s in steps if (rows.get(s["id"]) or {}).get("optional") is True)


def needs_of(steps: list[dict], picks: dict | None = None) -> Needs:
    rows = (picks or {}).get("steps") or {}
    ids = [s["id"] for s in steps]
    out = Needs()
    out.optional = opt = optional_of(steps, picks)
    for s in steps:
        own = (rows.get(s["id"]) or {}).get("needs")
        n = own if isinstance(own, list) else None if own == "earlier" else s.get("needs")
        # an id no longer in the plan, or the step itself, is never waited for
        out[s["id"]] = [x for x in n if x in ids and x != s["id"] and x not in opt] if isinstance(n, list) else None
    return out


def direct(needs: dict, sid: str) -> list[str]:
    """The steps that must be done first: its list, or every step before it when not set."""
    n = needs.get(sid)
    opt = getattr(needs, "optional", frozenset())
    ids = [x for x in needs if x not in opt or x == sid]
    return n if n is not None else ids[:ids.index(sid)] if sid in ids else ids


def closure(needs: dict, sid: str) -> set[str]:
    """Every step it needs, also through another."""
    seen: set[str] = set()
    todo = list(direct(needs, sid))
    while todo:
        x = todo.pop()
        if x not in seen:
            seen.add(x)
            todo += direct(needs, x)
    return seen


def held_by(needs: dict, sid: str, others) -> list[str]:
    """Which of others (failed steps, steps with a due revise) hold this step. A step with no list set is held by any
    of them, as before needs; a step with a list only by one it needs, also through another."""
    opt = getattr(needs, "optional", frozenset())
    if needs.get(sid) is None:
        return [o for o in others if o != sid and o not in opt]
    c = closure(needs, sid)
    return [o for o in others if o != sid and o in c and o not in opt]


def clean_needs(steps: list[dict]) -> None:
    """Raises ValueError for a proposed list that names an unknown step or the step itself, or steps that wait on each
    other."""
    ids = [s["id"] for s in steps]
    graph = {s["id"]: s["needs"] for s in steps if isinstance(s.get("needs"), list)}
    for sid, n in graph.items():
        bad = [x for x in n if x not in ids or x == sid]
        if bad:
            raise ValueError(f"step {sid} needs {', '.join(bad)}: name other steps of the plan. Nothing was saved.")
    for sid in graph:
        seen: set[str] = set()
        todo = list(graph[sid])
        while todo:
            x = todo.pop()
            if x == sid:
                raise ValueError(f"step {sid} needs itself through another step. Nothing was saved.")
            if x not in seen:
                seen.add(x)
                todo += graph.get(x, [])
