"""Choose a result, continue from it, run a step again, go back (plan 765e20f1 s3; the owner, 2026-11-30: "so I can choose
which branch with the report I think good and continue the run, also work with backward move too").

Only the owner moves, with a button on a result (the page's command {action: "move", move, planId, resultId, next}):
  continue: the result is chosen, and a run of a next step starts from it;
  again:    the result's step runs once more, from what that result started from; nothing is chosen;
  back:     the result is chosen; every step after it waits for a run from here; nothing runs.

Chosen means: the result and the results it grew from are what their steps show (planSteps.resultId, chosenBy "owner"), so
the chain, the checks and the next run read that branch. A step whose shown result grew from another branch shows "next"
again; on back, and for the step that continue runs and the steps after it, so does one that grew from this result. Its
results stay as they are, with their copies: nothing is deleted, and choosing one of them later brings its branch back.

planMoves/<id>: {id, planId, kind, resultId, stepId, run, from (the result the step showed before), shown (what each changed
step showed before: step -> result), cleared: [step ids], next, runId, backward, at, by "owner"}.
"""
from __future__ import annotations

import uuid

from . import results
from . import orders
from .inbox import now_iso

COLL = "planMoves"
KINDS = ("continue", "again", "back")


def _steps(store, pid: str) -> tuple[list[dict], dict]:
    from .needs import needs_of

    plan = store.get(f"plans/{pid}") or {}
    v = store.get(f"planVersions/{pid}_v{plan.get('current', 0)}") or {}
    steps = (v.get("parts") or {}).get("steps") or []
    return steps, needs_of(steps, store.get(f"planPicks/{pid}"))


def starts_from(needs: dict, sid: str) -> list[str]:
    """The steps whose results a run of sid starts from: its needs list, else the step before it (results.started_from)."""
    ids = list(needs)
    if sid not in ids:
        return []
    return list(needs[sid]) if needs[sid] is not None else ids[max(0, ids.index(sid) - 1):ids.index(sid)]


def after(needs: dict, sid: str) -> set[str]:
    """Every step that starts from sid, also through another step."""
    out: set[str] = set()
    todo = [sid]
    while todo:
        x = todo.pop()
        for s in needs:
            if x in starts_from(needs, s) and s not in out:
                out.add(s)
                todo.append(s)
    return out - {sid}


def choose(store, pid: str, rid: str, kind: str, nxt: str = "", save: bool = True) -> dict:
    """Makes the result's branch the chosen one; returns the move, saved (save False: the caller's order puts it,
    orders.py). Raises ValueError with why not."""
    r = store.get(f"{results.COLL}/{rid}")
    if not r or r.get("planId") != pid:
        raise ValueError("no such result on this plan")
    if not any(v.get("state") in results.REPORTED for v in r.get("versions") or []):
        raise ValueError(f"{r['stepId']} run {r.get('run')} has no report yet")
    if (store.get(f"planChains/{pid}") or {}).get("state") == "on":
        raise ValueError("Run all or Run selected is going: stop it first")
    steps, needs = _steps(store, pid)
    sid = r["stepId"]
    if sid not in needs:
        raise ValueError(f"the plan's version now has no step {sid}")
    if kind == "continue":
        if nxt not in needs or sid not in starts_from(needs, nxt):
            raise ValueError(f"{nxt or 'no step'} does not start from {sid}")
    line = {x["stepId"]: x for x in [*results.ancestors(store, rid), r] if x["stepId"] in needs}
    redo = after(needs, sid) if kind == "back" else {nxt, *after(needs, nxt)}
    mid, at = uuid.uuid4().hex[:20], now_iso()
    move = {"id": mid, "planId": pid, "kind": kind, "resultId": rid, "stepId": sid, "run": r.get("run"), "next": nxt or None,
            "from": results.step_doc(store, pid, sid).get("resultId"), "shown": {}, "cleared": [], "runId": None, "at": at, "by": "owner"}
    for s, x in line.items():
        was = results.step_doc(store, pid, s)
        if was.get("resultId") != x["id"]:
            move["shown"][s] = was.get("resultId")
            results.show(store, pid, s, x["id"], f"Chosen by the owner: {s} run {x.get('run')}", "owner", chosen=mid)
        else:
            store.update(f"planSteps/{pid}_{s}", {"chosenBy": "owner", "move": mid})
    for st in steps:
        s = st["id"]
        was = results.step_doc(store, pid, s)
        if s in line or not was or was.get("state") in (None, "", "next") and not was.get("resultId"):
            continue
        shown = was.get("resultId")
        other = any(a["stepId"] in line and line[a["stepId"]]["id"] != a["id"] for a in results.ancestors(store, shown)) if shown else False
        if s in redo or other:
            move["shown"][s] = shown
            move["cleared"].append(s)
            results.clear(store, pid, s, f"The owner went {'back to' if kind == 'back' else 'on from'} {sid} run {r.get('run')}; "
                          "this step waits for a run from there", mid)
    plan = store.get(f"plans/{pid}") or {}
    due = {k: v for k, v in (plan.get("reviseDue") or {}).items() if k not in move["cleared"]}
    store.update(f"plans/{pid}", {"updatedAt": at, "reviseDue": due,
                                  "activeStep": None if plan.get("activeStep") in move["cleared"] else plan.get("activeStep")})
    move["backward"] = kind == "back" or bool(move["cleared"]) or bool(move["shown"])
    if save:
        store.put_many({f"{COLL}/{mid}": move})
    return move


def would_start(store, pid: str, rid: str, nxt: str) -> list[str]:
    """The results a run of the next step would start from once rid is chosen (results.started_from after choose): what
    has to be on the box the owner picks, asked before anything is chosen (sends.py)."""
    r = store.get(f"{results.COLL}/{rid}")
    if not r or r.get("planId") != pid:
        raise ValueError("no such result on this plan")
    _, needs = _steps(store, pid)
    if nxt not in needs or r["stepId"] not in starts_from(needs, nxt):
        raise ValueError(f"{nxt or 'no step'} does not start from {r['stepId']}")
    line = {x["stepId"]: x for x in [*results.ancestors(store, rid), r] if x["stepId"] in needs}
    out = []
    for s in starts_from(needs, nxt):
        shown = line[s]["id"] if s in line else results.step_doc(store, pid, s).get("resultId")
        other = s not in line and shown and any(a["stepId"] in line and line[a["stepId"]]["id"] != a["id"] for a in results.ancestors(store, shown))
        if shown and not other:
            out.append(shown)
    return out


def run_command(store, pid: str, sid: str, start: list[str], frm: dict, machine: str, move: dict | None, kind: str,
                box: str = "", cwd: str = "") -> dict:
    """The Run step message of a move: the step's own words, its picks, the results it starts from; in a fresh session with
    a handoff from the result's session, so the other branch's session goes on untouched."""
    from .chain import harness_note, step_text

    plan = store.get(f"plans/{pid}") or {}
    v = store.get(f"planVersions/{pid}_v{plan.get('current', 0)}") or {}
    steps, needs = _steps(store, pid)
    step = next(s for s in steps if s["id"] == sid)
    own = ((store.get(f"planPicks/{pid}") or {}).get("steps") or {}).get(sid) or {}
    text = step_text(step, harness_note(v.get("harness"), store.get(f"planHarness/{pid}")), needs.get(sid))
    src = [store.get(f"{results.COLL}/{x}") or {} for x in start]
    said = ", ".join(f"{x.get('stepId')} run {x.get('run')}" for x in src) or "the plan's own files"
    text += (f" This run starts from {said}" + (", chosen by the owner." if kind == "continue" else
             f", as {frm['stepId']} run {frm.get('run')} did; that run's work is not in it.")
             + " Work of other branches is not part of it.")
    from .family import of_session
    from .runs import EFFORTS, MODELS

    fam = of_session(store, frm.get("sessionId") or plan.get("sessionId", ""), MODELS, EFFORTS)
    return {"id": uuid.uuid4().hex[:20], "action": "message", "machine": box or plan.get("machine") or machine,
            "sessionId": frm.get("sessionId") or plan.get("sessionId", ""), "cwd": cwd or plan.get("cwd", ""), "prompt": text,
            "ownerText": text, "planId": pid, "stepId": sid, "status": "new", "createdAt": now_iso(), "fromResults": start,
            "fresh": "always", **({"family": fam} if fam else {}),  # family.py: the thread's model and effort go with it
            **({"moveId": move["id"]} if move else {}), # on another box than the plan's: the plan keeps its session, whose log is on its own box
            **({"side": True} if kind == "again" or box and box != plan.get("machine") else {})}


def act(store, c: dict, machine: str, cwd: str = "") -> str:
    """The page's command. Raises ValueError with why not; nothing is changed then. box: the box the owner picked for the
    run (Continue, sends.py); cwd: where its files are there."""
    pid, rid, kind, nxt = str(c.get("planId") or ""), str(c.get("resultId") or ""), c.get("move"), str(c.get("next") or "")
    plan = store.get(f"plans/{pid}")
    if not plan or kind not in KINDS:
        raise ValueError("no such plan" if not plan else "not a move")
    if kind != "back" and (plan.get("phase") or "explore") == "explore":
        raise ValueError("the plan is in Explore: no step runs there")
    r = store.get(f"{results.COLL}/{rid}") or {}
    if kind == "again":
        if r.get("planId") != pid:
            raise ValueError("no such result on this plan")
        steps, _ = _steps(store, pid)
        if r["stepId"] not in [s["id"] for s in steps]:
            raise ValueError(f"the plan's version now has no step {r['stepId']}")
        cmd = run_command(store, pid, r["stepId"], list(r.get("from") or []), r, machine, None, kind)
        move = {"id": uuid.uuid4().hex[:20], "planId": pid, "kind": kind, "resultId": rid, "stepId": r["stepId"], "run": r.get("run"),
                "next": r["stepId"], "shown": {}, "cleared": [], "backward": False, "runId": cmd["id"], "at": now_iso(), "by": "owner"}
        orders.note(store, orders.ROOM, "owner", f"Runs step {r['stepId']} again", f"the owner's move Again on run {r.get('run')} of that step",
                    plan=pid, step=r["stepId"], run=cmd["id"],  # event sourced: the move and its run are the order's change
                    changes={"put": {f"{COLL}/{move['id']}": move, f"commands/{cmd['id']}": {**cmd, "moveId": move["id"]}}})
        return f"{r['stepId']} run {r.get('run')}: run again as {cmd['id']}"
    move = choose(store, pid, rid, kind, nxt if kind == "continue" else "", save=False)
    if kind == "back":  # event sourced: the move is the order's change
        orders.note(store, orders.ROOM, "owner", f"Went back to step {r['stepId']} run {r.get('run')}",
                    "the owner's move Back; waiting for a new run: " + (", ".join(move["cleared"]) or "none"), plan=pid, step=r["stepId"],
                    run=move["id"], changes={"put": {f"{COLL}/{move['id']}": move}})
        return f"went back to {r['stepId']} run {r.get('run')}; waiting for a run: {', '.join(move['cleared']) or 'none'}"
    start = results.started_from(store, pid, nxt)
    box = str(c.get("box") or "")
    cmd = run_command(store, pid, nxt, start, r, machine, move, kind, box, cwd)
    orders.note(store, orders.ROOM, "owner", f"Started step {nxt} from the result of {r['stepId']} run {r.get('run')}",
                "the owner's move Continue chose that result" + (f"; box {box}" if box else ""), plan=pid, step=nxt, run=cmd["id"],
                changes={"put": {f"commands/{cmd['id']}": cmd, f"{COLL}/{move['id']}": {**move, "runId": cmd["id"]}}})
    return f"continue from {r['stepId']} run {r.get('run')}: {nxt} as {cmd['id']}" + (f" on {box}" if box else "")
