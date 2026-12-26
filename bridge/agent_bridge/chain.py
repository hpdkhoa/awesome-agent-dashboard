"""Run all steps: the bridge runs a plan's steps one after another (the owner's words, 2026-11-10: "when plan steps
start I need an automatic job or way to start all the steps without need me to press every single one"; picks "Chain,
stop on fail" and "Button only"; note: "when resume or restart just work on the remaining not done items, if the item
is out dated then I'll be the one press rerun manually").

One record per plan, planChains/<plan id>, written by the page's Run all steps button:
  state "on": the chain goes; "stopped": the owner's Stop or a fail; "done": no step left.
  runId, stepId: the Run step command going now and its step.
The steps run in the plan's one session, so one at a time; steps ticked Together on Per-step picks run side by side,
up to the plan's max, each in its own fresh session (_one). The next step starts only when the last run ended done and
the session reported the step done (step_update). A run that failed or was stopped, or a step reported failed or left
without a done report, stops the chain and pushes the owner. A run lost to a bridge restart is not a fail: the chain
goes on with the steps not done, that step first. A paused run (usage limit) waits for its continue and follows it.
Needs (needs.py; the owner, 2026-11-30: "a way to specify the steps can run without prior need of previous steps done";
picks "Tick steps, Run selected", "Stop only what needs it"): a fail holds only the steps that need the failed one; a
step with no needs list is held by any fail, as before. Run selected (action run_selected, only: the ticked step ids)
uses the same record: each ticked step runs in its own fresh session as soon as the steps it needs are done, up to the
plan's max at once; a step waiting for its receipt holds no place; a heavy step runs alone; no other step starts.
Run all keeps its order.
A step counts as done when its last report is done, on any plan version: an outdated step is the owner's to rerun.
"""
from __future__ import annotations

import time
import uuid

from .endguard import is_step_run
from . import orders
from .inbox import now_iso
from .needs import closure, direct, held_by, needs_of

GOING = ("new", "running", "waiting", "stopping")


def item_hash(h: dict) -> str:
    """FNV-1a, 32 bits, the same as the page's itemHash (web/src/harness.ts): a tick holds it, so an item whose text
    changed shows unticked until the owner approves it again."""
    x = 0x811C9DC5
    for ch in f"{h.get('kind', '')}:{h.get('item', '')}":
        x = ((x ^ ord(ch)) * 0x01000193) & 0xFFFFFFFF
    return f"{x:08x}"


def harness_note(items: list[dict] | None, ticks: dict | None) -> str:
    """The same note as the page's buildNote (web/src/harness.ts), made when each step starts, from the harness of the
    plan's current version and the owner's ticks then (the owner's words, 2026-11-04: "the unticked item won't be used
    or added into build phase"). G4 (the owner, 2026-11-18: "all 5 gap, fix one by one"): each approved item goes with
    its kind and text (the page's harnessLine), so a fresh session knows what it is; a left-out item stays an id only."""
    if not items:
        return ""
    t = (ticks or {}).get("items") or {}
    ok = [h for h in items if (t.get(h["id"]) or {}).get("ok") and t[h["id"]].get("hash") == item_hash(h)]
    left = [h["id"] for h in items if h not in ok]
    lines = "; ".join(f"{h['id']} [{h.get('kind', '')}] {h.get('item', '')}" for h in ok)
    return f" Use only the approved harness items: {lines or 'none'}." + (f" Not approved, left out: {', '.join(left)}." if left else "")


def _sentence(label: str, text) -> str:
    t = " ".join(str(text or "").split())
    return f" {label}: {t}{'' if t[-1:] in '.!?' else '.'}" if t else ""


def needs_note(needs: list | None) -> str:
    """Said only when the step's list is set (the page's needsNote, web/src/needs.ts)."""
    return "" if needs is None else f" It needs: {', '.join(needs)}." if needs else " It needs no earlier step done."


def step_text(step: dict, harness: str = "", needs: list | None = None) -> str:
    """The same words as the page's Run step (web/src/data.ts stepText). G1 (the owner, 2026-11-18: "all 5 gap, fix one
    by one"): the step's own text (does) and its check go in the message, so a fresh session has the step, not only its
    title; an empty one is left out."""
    return (f"Work on step {step['id']}: {step['title']}.{_sentence('The step', step.get('does'))}"
            f"{_sentence('Its check', step.get('check'))}{needs_note(needs)} Report it with step_update.{harness}")


LEAD_WAIT = 900  # seconds a room lead's pick is waited for


def _age(iso) -> float:
    from datetime import datetime, timezone
    try:
        return (datetime.now(timezone.utc) - datetime.fromisoformat(str(iso))).total_seconds()
    except ValueError:
        return 1e9


class Chains:
    """Moves only on events, so it adds no store query to the bridge's loop: the page's Run all steps command, the end
    of a chain run, and the bridge's start (a chain left on goes on)."""

    def __init__(self, store, machine: str, push=None):
        self.store, self.machine, self.push = store, machine, push

    def start(self, c: dict) -> str:
        """The page's Run all steps: {action: "chain", planId, model, effort, fresh}; its Run selected: {action:
        "run_selected", planId, only: [step ids]}."""
        pid = str(c.get("planId") or "")
        only = [str(x) for x in c.get("only") or []] if c.get("action") == "run_selected" else None
        old = self.store.get(f"planChains/{pid}") or {}
        runs = [*(old.get("running") or {}).values(), old.get("runId")]
        why = ""
        if old.get("state") == "on" and any(self._status(r) in GOING for r in runs if r):
            why = f"{self._name(old)} is already going."
        elif only == []:
            why = "Run selected: no step was ticked."
        if why:
            self.store.update(f"commands/{c['id']}", {"status": "failed", "endedAt": now_iso(), "error": why})
            return f"{c['id']}: refused, chain {pid}: {why}"
        ch = {"planId": pid, "machine": self.machine, "state": "on", "startedAt": now_iso(), "updatedAt": now_iso(),
              "runId": None, "stepId": None, "reason": None, "endedAt": None, "running": {}, "failing": None,
              "fails": {}, "held": [], "only": only, **{k: c.get(k) or None for k in ("model", "effort", "fresh")}}
        self.store.put_many({f"planChains/{pid}": ch})
        self.store.update(f"commands/{c['id']}", {"status": "done", "endedAt": now_iso()})
        return self._one(ch) or f"chain {pid}: started"

    def _status(self, run_id: str) -> str:
        return str((self.store.get(f"commands/{run_id}") or {}).get("status") or "")

    def _going_run(self, pid: str, sid: str) -> str:
        """The run already going on this step, if any."""
        return next((str(c["id"]) for c in self.store.where("commands", "planId", pid)
                     if c.get("stepId") == sid and is_step_run(c) and c.get("status") in (*GOING, "paused")), "")

    @staticmethod
    def _name(ch: dict) -> str:
        return "Run selected" if ch.get("only") is not None else "Run all steps"

    def after(self, c: dict) -> str | None:
        """A run with the chain mark ended: go on if the chain still waits on it."""
        ch = self.store.get(f"planChains/{c.get('planId', '')}") or {}
        return self._one(ch) if ch.get("state") == "on" and ch.get("machine") == self.machine else None

    def resume(self) -> list[str]:
        """The bridge's start: chains left on go on with the steps not done (the owner's note: "when resume or restart
        just work on the remaining not done items")."""
        return [x for x in (self._one(ch) for ch in self.store.where("planChains", "state", "on")
                            if ch.get("machine") == self.machine) if x]

    def _stop(self, ch: dict, why: str, state: str = "stopped") -> str:
        pid = ch["planId"]
        # event sourced (orders.py): the chain's end is its order's change
        orders.note(self.store, orders.ROOM, "chain", f"{self._name(ch)}: {'all steps done' if state == 'done' else 'stopped'}", why, plan=pid,
                    step=str(ch.get("stepId") or ""), run=str(ch.get("runId") or ""), machine=self.machine,
                    changes={"set": {f"planChains/{pid}": {"state": state, "reason": why, "endedAt": now_iso(), "updatedAt": now_iso()}}})
        plan = self.store.get(f"plans/{pid}") or {}
        if self.push is not None:
            title = (f"{self._name(ch)} stopped" if state != "done" else
                     "All steps done" if ch.get("only") is None else "Selected steps done")
            self.push.notify(f"{title}: {plan.get('title', '')}", why, f"/?plan={pid}", f"chain-{pid}")
        return f"chain {pid}: {state}, {why}"

    def _ended(self, pid: str, step_id: str, run_id: str) -> tuple[str, str, str]:
        """One chain run: ("going" | "ok" | "fail", why, the run id after any continue). ok: done with a done report, or
        lost to a bridge restart (the step then runs again)."""
        c = self.store.get(f"commands/{run_id}") or {}
        while c.get("continuedBy"):  # a paused run went on as a new run: follow it
            run_id = c["continuedBy"]
            c = self.store.get(f"commands/{run_id}") or {}
        status = c.get("status")
        if status in GOING or status == "paused":
            return "going", "", run_id
        # step i8: a done report asked for the step's check; wait for it (stepcheck.py calls back at its end)
        if status == "done" and (self.store.get(f"planChecks/{pid}_{step_id}") or {}).get("state") in ("queued", "running"):
            return "going", "", run_id
        from .results import read_run
        sv = read_run(self.store, pid, step_id, run_id)  # its own run's result, whichever result the step shows
        rep = sv.get("state")
        by_check = ((sv.get("versions") or [{}])[-1] or {}).get("by") == "check"
        if status in ("failed", "stopped"):
            return "fail", f"step {step_id}: the run {status}" + (f": {c['error'][:120]}" if c.get("error") else ""), run_id
        if status == "done" and rep == "checking":  # F4: the done report waits for its receipt (stepcheck/evidence call back)
            return "going", "", run_id
        if status == "done" and rep == "failed":
            return "fail", f"step {step_id}: " + ("its check failed" if by_check else "the session reported it failed"), run_id
        if status == "done" and rep != "done":
            return "fail", f"step {step_id}: the run ended with no done report (state {rep or 'none'})", run_id
        return "ok", "", run_id

    def _ask_lead(self, plan: dict, ready: list[dict]) -> str:
        """The room lead's question: a coordinator record of kind "lead" and its run on the plan's machine."""
        qid, cid, at = uuid.uuid4().hex[:20], uuid.uuid4().hex[:20], now_iso()
        ids = ", ".join(st["id"] for st in ready)
        docs = {
            f"coordinator/{qid}": {
                "id": qid, "kind": "lead", "route": "coordinator", "topic": "lead", "sessionId": plan.get("sessionId", ""),
                "machine": plan.get("machine") or self.machine, "cwd": plan.get("cwd", ""), "planId": plan["id"], "stepId": "",
                "title": f"Room lead: which step starts next ({ids})?", "text": "",
                "options": [{"label": st["id"], "detail": " ".join(str(st.get("title") or "").split())[:200]} for st in ready],
                "recommended": 0, "status": "open", "createdAt": at, "commandId": cid, "answer": None, "error": None},
            f"commands/{cid}": {"id": cid, "action": "coordinator", "questionId": qid, "planId": plan["id"],
                                "machine": plan.get("machine") or self.machine, "folder": plan.get("cwd", ""), "status": "new", "createdAt": at},
        }
        orders.note(self.store, orders.ROOM, "chain", f"Asked the room lead which step starts: {ids}",
                    "two or more steps may start by the rules and the plan's room lead is on", plan=plan["id"],
                    session=plan.get("sessionId", ""), run=cid, machine=self.machine,
                    changes={"put": docs})  # event sourced: the lead's question and its run are the order's change
        return qid

    def lead_answer(self, qid: str) -> str | None:
        """The room lead's run ended: its pick (or that it gave none) goes on the chain, and the chain goes on."""
        q = self.store.get(f"coordinator/{qid}") or {}
        if q.get("kind") != "lead":
            return None
        pid = str(q.get("planId") or "")
        ch = self.store.get(f"planChains/{pid}") or {}
        if ch.get("leadAsk") != qid or ch.get("state") != "on" or ch.get("machine") != self.machine:
            return None
        a = q.get("answer") or {}
        if q.get("status") == "answered" and a.get("choice"):
            self.store.update(f"planChains/{pid}", {"leadPick": a["choice"], "leadWhy": str(a.get("text") or "")[:300], "leadFail": None})
        else:
            self.store.update(f"planChains/{pid}", {"leadPick": None, "leadFail": str(q.get("error") or a.get("text") or "no pick")[:200]})
        return self._one(self.store.get(f"planChains/{pid}") or ch)

    def _one(self, ch: dict) -> str | None:
        """Async steps (the owner's pick, 2026-11-16: "Marked steps run together, max N": "You tick which steps may run
        at the same time and set N (default 2). Each runs in its own fresh session with a handoff. Others wait in order.
        A fail stops new starts; running ones finish."; and "Heavy tick: runs alone": "A heavy step never runs beside
        another step, even if it's ticked Together."). running: step id -> run id of every chain run going now."""
        pid = ch["planId"]
        only = ch.get("only")
        running = dict(ch.get("running") or ({ch["stepId"]: ch["runId"]} if ch.get("runId") and ch.get("stepId") else {}))
        fails = dict(ch.get("fails") or {})
        for step_id, run_id in list(running.items()):
            state, why, run_id = self._ended(pid, step_id, run_id)
            if state == "going":
                running[step_id] = run_id
                continue
            del running[step_id]
            if state == "fail":
                fails.setdefault(step_id, why)
        plan = self.store.get(f"plans/{pid}") or {}
        if not plan:
            return self._stop(ch, "the plan is gone")
        if (plan.get("phase") or "explore") == "explore":
            return self._stop(ch, "the plan is in Explore: no step runs there")
        v = self.store.get(f"planVersions/{pid}_v{plan.get('current', 0)}") or {}
        steps = (v.get("parts") or {}).get("steps") or []
        states = {st["id"]: (self.store.get(f"planSteps/{pid}_{st['id']}") or {}).get("state") for st in steps}
        mine = [st for st in steps if only is None or st["id"] in only]
        left = [st for st in mine if states[st["id"]] not in ("done", "checking")]
        # the step's own row of Per-step picks (planPicks/<plan id>, the owner's pick 2026-11-16: "Bar + per-step picks
        # table"), else the chain's pick, else the Runs tab setting (runs.py run_with)
        picks = self.store.get(f"planPicks/{pid}") or {}
        rows = picks.get("steps") or {}
        try:
            n = max(1, min(int(picks.get("maxTogether") or 2), 8))
        except (TypeError, ValueError):
            n = 2
        needs = needs_of(steps, picks)
        heavy = lambda sid: bool((rows.get(sid) or {}).get("heavy"))
        together = lambda sid: bool((rows.get(sid) or {}).get("together")) and not heavy(sid) and n > 1
        note = harness_note(v.get("harness"), self.store.get(f"planHarness/{pid}"))
        # the runs that hold a place: in Run selected a step whose run ended and only waits for its receipt holds none
        live = [s for s, r in running.items() if only is None or self._status(r) in (*GOING, "paused")]
        # B, the room lead decides (the owner, 2026-12-08: "then B is an option to trigger on or off for which room";
        # planPicks/<plan id>.lead). Only in Run all steps, only when nothing runs, only when two or more steps may
        # start by the rules above: the plan's own session picks which of them starts (a coordinator run, coordinator.py
        # kind "lead"). It picks among the steps the rules allow, never another; no answer or a wrong one: the rules'
        # order, as with the switch off.
        lead_pick, lead_why = "", ""
        # A step with no needs set goes in order; the next ones with none set count as ready beside it while they and
        # it are ticked Together (the owner, 2026-12-10, on review 9d9e4e5d: "Together counts as ready").
        if only is None and picks.get("lead") and not live:
            ready, in_order, beside_ok = [], False, False
            for st in left:
                sid = st["id"]
                if sid in running or sid in fails or held_by(needs, sid, fails):
                    continue
                if needs[sid] is None:
                    if not in_order:
                        ready.append(st)
                        in_order, beside_ok = True, together(sid)
                    elif beside_ok and together(sid):
                        ready.append(st)
                    else:
                        beside_ok = False  # in order it waits, and so do the steps after it
                elif all(states.get(x) == "done" for x in direct(needs, sid)):
                    ready.append(st)
            ids = [st["id"] for st in ready]
            if len(ready) >= 2:
                if ch.get("leadPick") in ids:
                    lead_pick, lead_why = ch["leadPick"], str(ch.get("leadWhy") or "")
                    left = [st for st in left if st["id"] == lead_pick] + [st for st in left if st["id"] != lead_pick]
                elif ch.get("leadFail") or ch.get("leadPick"):
                    lead_why = f"the room lead gave no usable pick ({ch.get('leadFail') or ch.get('leadPick')}): the rules' order"
                else:
                    q = self.store.get(f"coordinator/{ch.get('leadAsk')}") if ch.get("leadAsk") else None
                    if q and q.get("status") in ("open", "running") and _age(q.get("createdAt")) < LEAD_WAIT:
                        return None  # the room lead is thinking
                    if q and q.get("status") in ("open", "running"):  # its run was lost (a restart): the rules' order
                        self.store.update(f"planChains/{pid}", {"leadFail": "no answer in time", "leadPick": None})
                        return self._one(self.store.get(f"planChains/{pid}") or ch)
                    if plan.get("sessionId"):
                        qid = self._ask_lead(plan, ready)
                        self.store.update(f"planChains/{pid}", {"running": running, "fails": fails, "leadAsk": qid, "leadPick": None,
                                                                "leadWhy": None, "leadFail": None, "updatedAt": now_iso()})
                        return f"chain {pid}: asked the room lead which of {', '.join(ids)} starts ({qid})"
                    lead_why = "the plan has no session to lead its room: the rules' order"
        sent = []
        for st in left:
            sid = st["id"]
            if sid in running or sid in fails or held_by(needs, sid, fails):  # "Stop only what needs it" (2026-11-30)
                continue
            unmet = [x for x in direct(needs, sid) if states.get(x) != "done"]
            if only is None:
                if live and not (together(sid) and all(together(s) for s in live) and len(live) < n):
                    break  # in order: a step that may not run beside the ones going waits, and so do the steps after it
                if needs[sid] is not None and unmet:  # its own list is waited for; not set goes in order, as before
                    if live:
                        break
                    continue
            else:
                if unmet:
                    continue
                if len(live) >= n or (live and (heavy(sid) or any(heavy(s) for s in live))):
                    break
            own = rows.get(sid) or {}
            if own.get("runner") not in (None, "", "claude"):
                fails[sid] = f"step {sid}: runner {own['runner']} can't build a step yet (Claude only)"
                continue
            by_hand = self._going_run(pid, sid) if only is not None else ""
            if by_hand:  # its Run step, or a run an earlier Run selected left going: followed, never started twice
                self.store.update(f"commands/{by_hand}", {"chain": True})
                running[sid] = by_hand
                live.append(sid)
                continue
            side = only is not None or together(sid)
            # model and effort come from the thread's family (family.py; the owner, 2026-12-27: "B. Family wins")
            w = {k: own.get(k) or ch.get(k) for k in ("fresh",) if own.get(k) or ch.get(k)}
            if side:  # its own fresh session with a handoff; the plan keeps its session
                w["fresh"] = "always"
            if w.get("fresh") == "auto":
                w.pop("fresh")
            nid = uuid.uuid4().hex[:20]
            text = step_text(st, note, needs[sid])
            run_doc = {
                "id": nid, "action": "message", "machine": plan.get("machine") or self.machine, "sessionId": plan.get("sessionId", ""),
                "cwd": plan.get("cwd", ""), "prompt": text, "ownerText": text, "planId": pid, "stepId": sid,
                "chain": True, "status": "new", "createdAt": now_iso(), **w, **({"side": True} if side else {})}
            beside = [s for s in live if s != sid]
            why = (f"the room lead picked it: {lead_why}" if sid == lead_pick else
                   f"it runs beside {', '.join(beside)}: ticked Together, at most {n} at once" if beside and only is None else
                   f"ticked in Run selected, beside {', '.join(beside)}" if beside else
                   "ticked in Run selected" if only is not None else
                   f"the steps it needs are done: {', '.join(needs[sid])}" if needs[sid] else
                   "it needs no earlier step" if needs[sid] is not None else "next in order")
            if lead_why and sid != lead_pick and not beside:
                why += f"; {lead_why}"
            orders.note(self.store, orders.ROOM, "room lead" if sid == lead_pick else "chain", f"Started step {sid}", why, plan=pid, step=sid,
                        session="" if side else plan.get("sessionId", ""), run=nid, machine=self.machine,
                        changes={"put": {f"commands/{nid}": run_doc}})  # event sourced: the new run is the order's change
            running[sid] = nid
            live.append(sid)
            sent.append(f"{sid} as {nid}")
            if not side:
                break  # an unticked or heavy step runs alone
        held = {st["id"]: held_by(needs, st["id"], fails) for st in left if st["id"] not in fails and st["id"] not in running}
        held_now = [s for s, by in held.items() if by]
        for s, by in held.items():
            if by and s not in (ch.get("held") or []):
                orders.note(self.store, orders.ROOM, "chain", f"Holds step {s}", f"it needs {', '.join(by)}, which failed", plan=pid, step=s,
                            run=str(ch.get("runId") or ""), machine=self.machine,
                            changes={"set": {f"planChains/{pid}": {"held": held_now}}})  # event sourced: the hold is the order's change
        first = next(iter(fails), None)
        last = list(running.items())[-1] if running else (first or ch.get("stepId"), ch.get("runId"))
        self.store.update(f"planChains/{pid}", {
            "running": running, "fails": fails, "failing": fails.get(first), "held": [s for s, by in held.items() if by],
            "stepId": last[0], "runId": last[1], "left": len(left), "updatedAt": now_iso(),
            **({"leadAsk": None, "leadPick": None, "leadWhy": None, "leadFail": None} if sent else {})})
        if running:
            return f"chain {pid}: step {', '.join(sent)} sent ({len(left)} left)" if sent else None
        # F4: the last receipts are waited for, and a receipt a waiting step needs (its settle calls back)
        waits = ([st["id"] for st in mine if states[st["id"]] == "checking"] if not left else
                 [x for s, by in held.items() if not by for x in closure(needs, s) if states.get(x) == "checking"])
        if waits:
            return None
        if not left and not fails:
            return self._stop(ch, f"{len(mine)} of {len(mine)} {'' if only is None else 'selected '}steps done", "done")
        why = list(fails.values())
        rest = [f"{s} (needs {', '.join(by or [x for x in direct(needs, s) if states.get(x) != 'done'])})" for s, by in held.items()]
        if rest:
            why.append("not started: " + ", ".join(rest))
        return self._stop({**ch, "stepId": first}, "; ".join(why))
