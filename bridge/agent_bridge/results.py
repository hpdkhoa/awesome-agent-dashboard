"""One result per run of a step (plan 765e20f1 s1; the owner, 2026-11-30: "the step can have multiple run to create
multiple result"; "Claim per run.").

planResults/<plan>_<step>_<run>: {id, planId, stepId, run (its number on the step, from 1), runId, machine, sessionId,
from (the results it started from), copy (its folder copy, copies.py), state, report, reply, startedAt, endedAt, minutes, files, versions}. Its id holds its
run, so two runs of one step, on one box or on two, never write over each other. The number comes from one
counter beside the claims on Firestore (the owner, 2026-11-30: "Share through claims."; claims.py next_run), so two boxes
never share it, also with their own databases; with no control plane it comes from the database's own counter
(LocalStore.bump), never shared by the boxes on that database. Every write is made only when nobody wrote
in between (LocalStore.swap).

planSteps/<plan>_<step> is the state of the chosen result (resultId names it): its readers (chain, receipts, evidence,
revise, the page) read it as before. Until the owner chooses (moves.py writes chosenBy "owner"), the chosen result is the
newest run that reported, so a plan with one run per step is as it was. A report of a run that is not the chosen one
goes to its own result only.

A run that is continued after a pause, or sent again after its inbox server was lost, is the same run (its first command).
A report made outside a Run step message belongs to the result the answered review names, else to the session's newest
result of the step, else to the chosen one; a "now" after that result ended is a new run.
"""
from __future__ import annotations

from datetime import datetime

from .inbox import now_iso

COLL = "planResults"
ENDED = ("done", "failed")
REPORTED = ("checking", "done", "failed")


def result_id(plan_id: str, step_id: str, run_id: str) -> str:
    return f"{plan_id}_{step_id}_{run_id}"


def root_run(store, run_id: str) -> str:
    """The run's first command: a continued run and a run sent again are the same run."""
    seen = set()
    while run_id and run_id not in seen:
        seen.add(run_id)
        before = (store.get(f"commands/{run_id}") or {}).get("continueOf")
        if not before:
            break
        run_id = before
    return run_id


def of_step(store, plan_id: str, step_id: str) -> list[dict]:
    """The step's results, by run number (by start time for equal numbers: two databases while the claims were off)."""
    rows = [r for r in store.where(COLL, "planId", plan_id) if r.get("stepId") == step_id]
    return sorted(rows, key=lambda r: (int(r.get("run") or 0), str(r.get("startedAt") or ""), r["id"]))


def step_doc(store, plan_id: str, step_id: str) -> dict:
    return store.get(f"planSteps/{plan_id}_{step_id}") or {}


def read(store, plan_id: str, step_id: str, rid: str = "") -> dict:
    """The result's record once it has a report, else the step's (the chosen result's state)."""
    r = store.get(f"{COLL}/{rid}") if rid else None
    return r if r and r.get("versions") else step_doc(store, plan_id, step_id)


def read_run(store, plan_id: str, step_id: str, run_id: str) -> dict:
    return read(store, plan_id, step_id, result_id(plan_id, step_id, root_run(store, run_id)))


def is_chosen(store, plan_id: str, step_id: str, rid: str) -> bool:
    return step_doc(store, plan_id, step_id).get("resultId") == rid


def started_from(store, plan_id: str, step_id: str) -> list[str]:
    """The results a run of the step starts from: the chosen result of each step it needs (its needs list, else the step
    before it). A step from before results, with none, is left out."""
    from .needs import direct, needs_of

    plan = store.get(f"plans/{plan_id}") or {}
    v = store.get(f"planVersions/{plan_id}_v{plan.get('current', 0)}") or {}
    steps = (v.get("parts") or {}).get("steps") or []
    ids = [s.get("id") for s in steps]
    if step_id not in ids:
        return []
    needs = needs_of(steps, store.get(f"planPicks/{plan_id}"))
    before = direct(needs, step_id) if needs.get(step_id) is not None else ids[max(0, ids.index(step_id) - 1):ids.index(step_id)]
    return [r for r in (step_doc(store, plan_id, s).get("resultId") for s in before) if r]


def ancestors(store, rid: str) -> list[dict]:
    """Every result it grew from, the nearest first (from, and their from)."""
    out: list[dict] = []
    seen, todo = {rid}, list((store.get(f"{COLL}/{rid}") or {}).get("from") or []) if rid else []
    while todo:
        x = todo.pop(0)
        if x in seen:
            continue
        seen.add(x)
        r = store.get(f"{COLL}/{x}")
        if r:
            out.append(r)
            todo += list(r.get("from") or [])
    return out


def off_path(store, r: dict) -> bool:
    """The result grew from one that the owner's moves left: its report stays on its own result, the step shows the chosen
    branch (moves.py)."""
    for x in r.get("from") or []:
        f = store.get(f"{COLL}/{x}") or {}
        step = step_doc(store, r["planId"], f.get("stepId") or "")
        if step.get("move") and step.get("resultId") != x:
            return True
    return False


def _number(store, plan_id: str, step_id: str, share=None) -> int:
    """share: the claims' next_run (plan, step, least) -> n; None, or the control plane does not answer: the database's."""
    least = max([int(r.get("run") or 0) for r in of_step(store, plan_id, step_id)] or [0])
    if share is not None:
        try:
            return share(plan_id, step_id, least)
        except (Exception, SystemExit) as e:  # Firestore refused or is not reached: the run still gets its result
            print(f"run number of {step_id} not shared: {str(e).splitlines()[0][:160] if str(e) else type(e).__name__}", flush=True)
    if hasattr(store, "bump"):
        try:
            return store.bump(f"run:{plan_id}:{step_id}", least)
        except (SystemExit, ValueError):  # the database's host runs older code
            pass
    return least + 1


def ensure(store, plan_id: str, step_id: str, run_id: str, machine: str = "", session_id: str = "", at: str = "",
           share=None) -> dict:
    """The run's result, made when it is not there yet (state "": started, nothing reported)."""
    rid = result_id(plan_id, step_id, run_id)
    old = store.get(f"{COLL}/{rid}")
    if old:
        return old
    cmd = store.get(f"commands/{run_id}") or {}
    r = {"id": rid, "planId": plan_id, "stepId": step_id, "run": _number(store, plan_id, step_id, share), "runId": run_id,
         "machine": machine, "sessionId": session_id, "from": list(cmd["fromResults"] if cmd.get("fromResults") is not None else started_from(store, plan_id, step_id)),
         "state": "", "reply": "", "report": None, "copy": None, "startedAt": at or now_iso(), "endedAt": None, "minutes": None,
         "files": [], "versions": [], "updatedAt": now_iso()}
    # the bridge (at the run's start) and the session (at its first report) may both open it: the first one stays
    return _change(store, f"{COLL}/{rid}", lambda doc: None if doc else r) or store.get(f"{COLL}/{rid}") or r


def own_run(c: dict, plan_id: str, step_id: str) -> bool:
    from .endguard import is_step_run

    return bool(c.get("id") and is_step_run(c) and c.get("planId") == plan_id and c.get("stepId") == step_id)


def current(store, plan_id: str, step_id: str, session_id: str, command: dict | None) -> dict:
    """The result this session works on (the rule is in the module's text), read only; {} when there is none."""
    c = command or {}
    if own_run(c, plan_id, step_id):
        rid = result_id(plan_id, step_id, root_run(store, c["id"]))
        return store.get(f"{COLL}/{rid}") or {"id": rid}
    return _outside(store, plan_id, step_id, session_id, c) or store.get(
        f"{COLL}/{step_doc(store, plan_id, step_id).get('resultId') or '-'}") or {}


def _outside(store, plan_id: str, step_id: str, session_id: str, c: dict) -> dict | None:
    """Outside a Run step message: the result the answered review names, else the session's newest of the step."""
    rows = of_step(store, plan_id, step_id)
    by_id = {r["id"]: r for r in rows}
    cur = by_id.get(str(c.get("checkFix") or ""))  # the run the check sent back (proof.py)
    for i in [*(c.get("parentIds") or []), *(c.get("inboxIds") or []), c.get("inboxId")]:
        cur = cur or (by_id.get(str((store.get(f"inbox/{i}") or {}).get("resultId") or "")) if i else None)
    if cur is None and session_id and session_id != "unknown":
        cur = next((r for r in reversed(rows) if r.get("sessionId") == session_id), None)
    return cur


def for_report(store, plan_id: str, step_id: str, state: str, machine: str, session_id: str, command: dict | None,
               share=None) -> dict:
    """The result a step report belongs to (the rule is in the module's text)."""
    c = command or {}
    if own_run(c, plan_id, step_id):
        r = ensure(store, plan_id, step_id, root_run(store, c["id"]), machine, session_id, c.get("startedAt") or "", share)
        if session_id and r.get("sessionId") != session_id:  # a fresh session with a handoff took the run
            store.update(f"{COLL}/{r['id']}", {"sessionId": session_id})
            r = {**r, "sessionId": session_id}
        return r
    cur = _outside(store, plan_id, step_id, session_id, c)
    rows = of_step(store, plan_id, step_id)
    if cur is None and state != "now":
        shown = step_doc(store, plan_id, step_id).get("resultId")
        cur = next((r for r in rows if r["id"] == shown), None)
    if cur is None or (state == "now" and cur.get("state") in ENDED):
        return ensure(store, plan_id, step_id, c.get("id") or f"{session_id[:8] or 'session'}-{len(rows) + 1}", machine, session_id,
                      share=share)
    return cur


def _change(store, path: str, change) -> dict | None:
    """Reads the document, changes it (change(doc) gives the new one, or None to leave it) and writes it only when nobody
    wrote it in between, else reads it again: two boxes that report at one moment both keep their report."""
    for _ in range(50):
        old = store.get(path)
        new = change(old)
        if new is None:
            return None
        if not hasattr(store, "swap"):
            store.put_many({path: new})
            return new
        try:
            if store.swap(path, old, new):
                return new
        except (SystemExit, ValueError):  # the database's host runs older code
            store.put_many({path: new})
            return new
    raise RuntimeError(f"{path} kept changing")


def _minutes(a: str, b: str) -> float | None:
    try:
        return round(max(0.0, (datetime.fromisoformat(b) - datetime.fromisoformat(a)).total_seconds()) / 60, 1)
    except (TypeError, ValueError):
        return None


def save(store, plan_id: str, step_id: str, rid: str, version: dict, files=()) -> int:
    """Adds one step version (its state, reply, report, receipt) to the result and, when the result is the chosen one, to
    the step. rid "": a step from before results, saved on the step only. Returns the version's number on the step, or
    on its result when the step shows another one."""
    at = version.get("at") or now_iso()
    version = {**version, "at": at}
    path = f"planSteps/{plan_id}_{step_id}"
    r = store.get(f"{COLL}/{rid}") if rid else None
    if r:
        version = {**version, "run": r.get("run"), "resultId": rid}

        def add(doc):
            doc = doc or r
            ended = version["state"] in REPORTED
            # stopped, or at work again after it ended: not over any more; a receipt keeps the report's time
            end = doc.get("endedAt") if version["state"] in ENDED and doc.get("state") == "checking" else at if ended else None
            return {**doc, "state": version["state"], "endedAt": end, "updatedAt": at,
                    "versions": [*(doc.get("versions") or []), {**version, "n": len(doc.get("versions") or []) + 1}],
                    "files": list(dict.fromkeys([*(doc.get("files") or []), *files])),
                    **({"report": version["report"]} if version.get("report") else {}),
                    # the run's own words; a receipt, a stop or the owner's tick (by) is in versions only
                    **({} if version.get("by") else {"reply": version.get("reply", "")}),
                    **({"minutes": _minutes(str(doc.get("startedAt") or ""), end or at)} if ended and not doc.get("spans") else {})}

        out = len(_change(store, f"{COLL}/{rid}", add)["versions"])
    else:
        out = 0

    def mirror(doc):
        step = doc or {}
        if r:
            cur = store.get(f"{COLL}/{step['resultId']}") if step.get("resultId") else None
            newer = step.get("chosenBy") != "owner" and int(r.get("run") or 0) > int((cur or {}).get("run") or 0)
            if cur and cur["id"] != rid and not newer:
                return None  # the step shows another run's result
            if (not cur or cur["id"] != rid) and off_path(store, r):
                return None  # it belongs to a branch the owner left
        vs = list(step.get("versions") or [])
        return {**step, "id": f"{plan_id}_{step_id}", "planId": plan_id, "stepId": step_id, "state": version["state"],
                "versions": [*vs, {**version, "n": len(vs) + 1}], "updatedAt": at, **({"resultId": rid} if r else {})}

    shown = _change(store, path, mirror)
    return len(shown["versions"]) if shown else out


def set_copy(store, rid: str, copy: dict) -> None:
    """The run's folder copy (copies.py): its box, its path and where its session starts."""
    if store.get(f"{COLL}/{rid}"):
        _change(store, f"{COLL}/{rid}", lambda r: {**r, "copy": copy, "updatedAt": now_iso()})


def add_files(store, rid: str, files) -> None:
    if rid and files and store.get(f"{COLL}/{rid}"):
        _change(store, f"{COLL}/{rid}", lambda r: {**r, "files": list(dict.fromkeys([*(r.get("files") or []), *files]))})


def run_started(store, c: dict, machine: str, share=None) -> None:
    """A Run step message starts: its result opens, so a run that never reports has one too."""
    from .endguard import is_step_run

    if is_step_run(c):
        ensure(store, c["planId"], str(c["stepId"]), root_run(store, c["id"]), machine, c.get("sessionId") or "", share=share)


def run_ended(store, c: dict) -> None:
    """A command of a step run ended: its minutes are added to its run's result (a continued run has several)."""
    from .endguard import is_step_run

    if not is_step_run(c):
        return
    rid = result_id(c["planId"], str(c["stepId"]), root_run(store, c["id"]))
    r = store.get(f"{COLL}/{rid}")
    mins = _minutes(str(c.get("startedAt") or ""), str(c.get("endedAt") or ""))
    if not r or mins is None:
        return

    def add(doc):
        spans = {**(doc.get("spans") or {}), c["id"]: mins}
        return {**doc, "spans": spans, "minutes": round(sum(spans.values()), 1), "runStatus": c.get("status"), "updatedAt": now_iso()}

    _change(store, f"{COLL}/{rid}", add)


def clear(store, plan_id: str, step_id: str, why: str, move: str) -> None:
    """The step shows no result and waits for a run (the owner went back, moves.py); its results stay as they are."""
    def change(step):
        vs = list((step or {}).get("versions") or [])
        return {**(step or {}), "state": "next", "resultId": None, "chosenBy": None, "move": move, "updatedAt": now_iso(),
                "versions": [*vs, {"n": len(vs) + 1, "at": now_iso(), "by": "owner", "state": "next", "reply": why,
                                   "planVersion": (vs[-1] if vs else {}).get("planVersion", 0), "move": move}]}

    _change(store, f"planSteps/{plan_id}_{step_id}", change)


def show(store, plan_id: str, step_id: str, rid: str, why: str, by: str, chosen: str = "") -> None:
    """The step shows another of its results: the one it showed was stopped and this one is still going, or the owner chose
    this one (chosen: the move's id; the result's own words stay, moves.py)."""
    r = store.get(f"{COLL}/{rid}") or {}
    last = (r.get("versions") or [{}])[-1]

    def change(step):
        vs = list((step or {}).get("versions") or [])
        return {**(step or {}), "state": r.get("state"), "resultId": rid, "updatedAt": now_iso(), "versions": [*vs, {
            **last, "n": len(vs) + 1, "at": now_iso(), "by": by, "reply": last.get("reply", "") if chosen else why,
            **({"why": why, "move": chosen} if chosen else {}), "run": r.get("run"), "resultId": rid}],
            **({"chosenBy": "owner", "move": chosen} if chosen else {})}

    _change(store, f"planSteps/{plan_id}_{step_id}", change)
