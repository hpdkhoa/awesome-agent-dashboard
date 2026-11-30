"""Branches of a plan, and each branch's own materials (plan 765e20f1 s4; the owner, 2026-11-30: "Latest per branch.").

A branch is the results you would see when you chose one run: the results it grew from, and what the other steps show when
that did not grow from another run. The chosen branch is what the steps show now. Another branch is there only when a step
has a run it does not show, so a plan with no branch has the one list it always had. The page finds the same branches
(web/src/branches.ts; tests/fixtures/branches.json holds cases both must answer alike).

The board's materials (parts.board.materials) say which run listed them: from (the result that posted the entry; none: the
plan's own, in every branch) and out (the results that replaced or left out an entry that is not theirs: it is not in
their branches any more, and stays in the others). A session reads and sends only its own branch's list, so it never
removes another branch's entry.
"""
from __future__ import annotations

from . import results

KEYS = ("name", "path", "kind", "note")


def _reported(r: dict) -> bool:
    return any(v.get("state") in results.REPORTED for v in r.get("versions") or [])


def line(by: dict, rid: str) -> list[str]:
    """The result and every one it grew from, the nearest first."""
    out, todo = [], [rid]
    while todo:
        x = todo.pop(0)
        if x in by and x not in out:
            out.append(x)
            todo += list(by[x].get("from") or [])
    return out


def chosen(steps: list[dict], rows: list[dict]) -> set[str]:
    """What the steps show, and a first run that has not reported yet."""
    by = {r["id"]: r for r in rows}
    shown = {s["stepId"]: s["resultId"] for s in steps if s.get("resultId") in by}
    out = set(shown.values())
    for r in rows:
        if r["stepId"] not in shown and not _reported(r) and all(x in out for x in r.get("from") or []):
            out.add(r["id"])
    return out


def branch(rid: str, steps: list[dict], rows: list[dict]) -> set[str]:
    """The results of the branch a result is in (the chosen one, when it is in that)."""
    by, top = {r["id"]: r for r in rows}, chosen(steps, rows)
    if rid in top:
        return top
    mine, at = line(by, rid), {}
    for x in mine:
        at.setdefault(by[x]["stepId"], x)

    def fits(x: str) -> bool:
        return all(at.get(by[a]["stepId"], a) == a for a in line(by, x))
    return set(mine) | {x for x in top if fits(x)}


def others(steps: list[dict], rows: list[dict], listed=()) -> list[str]:
    """The last run of each branch that is not the chosen one, the newest first."""
    top = chosen(steps, rows)
    left = [r for r in rows if r["id"] not in top and (_reported(r) or r["id"] in listed)]
    grown = {x for r in left for x in r.get("from") or []}
    return [r["id"] for r in sorted(left, key=lambda r: (str(r.get("startedAt") or ""), r["id"]), reverse=True) if r["id"] not in grown]


def of(store, pid: str, command: dict | None) -> tuple[str, set[str]]:
    """The result the running command works on ("" outside a step's run and the answers on its result), and its branch."""
    rows = store.where(results.COLL, "planId", pid)
    if not rows:
        return "", set()
    steps, c, rid = store.where("planSteps", "planId", pid), command or {}, ""
    if results.own_run(c, pid, str(c.get("stepId") or "-")):
        rid = results.result_id(pid, c["stepId"], results.root_run(store, c["id"]))
    else:
        for i in [*(c.get("parentIds") or []), *(c.get("inboxIds") or []), c.get("inboxId")]:
            rid = rid or (str((store.get(f"inbox/{i}") or {}).get("resultId") or "") if i else "")
    rid = rid if any(r["id"] == rid for r in rows) else ""
    return rid, (branch(rid, steps, rows) if rid else chosen(steps, rows))


def _in(m: dict, ids: set[str]) -> bool:
    return (not m.get("from") or m["from"] in ids) and not ids & set(m.get("out") or [])


def _seen(items, ids: set[str]) -> list[dict]:
    """The branch's entries as they are kept, the newest of each family."""
    from .inbox import material_family
    keep: dict[str, tuple[int, int, dict]] = {}
    for i, m in enumerate(items or []):
        if _in(m, ids):
            key, n = material_family(m)
            if key not in keep or (n, i) >= keep[key][:2]:
                keep[key] = (n, i, m)
    return [x[2] for x in sorted(keep.values(), key=lambda x: x[1])]


def view(parts: dict | None, ids: set[str]) -> dict | None:
    """The parts as a session of the branch reads them: its own materials, with no marks."""
    board = (parts or {}).get("board") or {}
    if not board.get("materials"):
        return parts
    mats = [{k: m[k] for k in KEYS if k in m} for m in _seen(board["materials"], ids)]
    board = {**{k: v for k, v in board.items() if k != "materials"}, **({"materials": mats} if mats else {})}
    return {**parts, "board": board}


def own(had, sent, rid: str, ids: set[str]) -> list[dict]:
    """What is kept when a session sends its branch's list: its entries marked with its run, the others' as they were."""
    from .inbox import material_family
    had = [dict(m) for m in had or []]
    out, used = [], set()
    for m in sent or []:
        i = next((i for i, h in enumerate(had) if i not in used and _in(h, ids) and all(h.get(k) == m.get(k) for k in KEYS)), None)
        if i is None:
            out.append({**m, "from": rid} if rid else dict(m))
        else:
            used.add(i)
            out.append(had[i])
    gone = {material_family(m)[0]: m for m in _seen(had, ids) if not any(had[i] is m for i in used)}
    for i, h in enumerate(had):
        if i in used:
            continue
        top = gone.get(material_family(h)[0]) if _in(h, ids) else None
        if top is not None:
            # an older one under the one that went stays for the other branches
            by = rid or ("" if h is top else top.get("from") or "")
            if not by or h.get("from") == by:
                continue
            h["out"] = [*(h.get("out") or []), by]
        out.append(h)
    return out
