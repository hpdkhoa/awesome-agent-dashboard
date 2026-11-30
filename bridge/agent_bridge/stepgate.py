"""C, the owner's gate on a step's check (the owner, 2026-11-25: "the check/validate for the steps now seems to be hard to
use and very unpredictable, it need inbox review but I said ok or agree but the plan step still failed, and I don't
have the auto check run config so the steps will stop mid run if reach check run phase inside a step"; the pick:
"build a b c, for c default is off").

When a done report cannot get its receipt by itself, the step no longer fails or throws: it stays "checking" and the
bridge asks the owner one inbox question with buttons that act on the step:
  tick:    a check command is proposed but not ticked: "Tick and run the check" / "I checked it" / "Not done"
  none:    no check command and no picture: "I checked it" / "Not done"
  unclear: the LLM check of the pictures could not tell: "I checked it" / "Check the pictures again" / "Not done"
  refused: the check or the LLM check could not run: "Tick and run the check" (when a command exists) / "I checked it"
           / "Not done"
The question carries the plan's session (the owner's pick, 2026-11-25: "Gắn phiên của plan khi tạo"): with sessionId ""
an ask back on it ("what is #149 which need me?") reached no session and stayed unanswered; now deliver.py hands an ask
back to the plan's session like any other question. The answer still goes to the bridge, never to a session (deliver.py
checks stepGate before the session): deliver.py turns it into a command {action:
"step_gate"}, runs.py calls act() and moves the plan's chain on. A written "ok", "agree", "yes" (and the Vietnamese
"đồng ý", "được") with no button picks the recommended option; any other text without a button opens the question
again with a note. A written "ok" on the step's result card, while its gate question is open, answers that question.

Auto-tick (planPicks/<plan id>.autoTick, default off; the owner turns it on per plan): the session's proposed check is
ticked by the bridge when proposed (stepcheck.propose), tick.by "auto", so a done report runs it with no question.
"""
from __future__ import annotations

import re
import uuid

from .inbox import now_iso
from .redact import redact

TICK, CHECKED, AGAIN, NOT_DONE = "Tick and run the check", "I checked it", "Check the pictures again", "Not done"
REVIEWED = "Reviewed, see note"  # the result card's button when the owner writes a note (web/src/Inbox.tsx)
KINDS = ("tick", "none", "unclear", "refused", "owner")
AGREE = re.compile(r"^\s*(ok(ay)?|yes|y|agree[ds]?|approve[ds]?|lgtm|go( ahead)?|đồng ý|dong y|được|duoc|ừ|uh)\b[\s.!,]*$", re.I)

WHY = {
    "tick": "The session proposed a check but it is not ticked, and the report has no picture.",
    "none": "The step has no check command and the report has no picture.",
    "unclear": "The LLM check of the pictures could not tell if the step is done.",
    "refused": "The check could not run.",
    "owner": "Only your word is left on this step.",
}
DOES = {
    TICK: ("ticks the command and the bridge runs it now", "exit 0 = done, else failed"),
    CHECKED: ("your word is the receipt (kind owner)", "done now, no run"),
    AGAIN: ("runs the LLM check of the pictures again", "pass = done, unclear = asks again"),
    NOT_DONE: ("the step turns failed", "the chain stops there"),
}


def options_for(kind: str, command: str) -> list[str]:
    if kind == "tick" or (kind == "refused" and command):
        return [TICK, CHECKED, NOT_DONE]
    if kind == "unclear":
        return [CHECKED, AGAIN, NOT_DONE]
    return [CHECKED, NOT_DONE]


def open_gate(store, plan_id: str, step_id: str, rid: str = "") -> dict | None:
    """The step's open gate question; of one result when rid is given (a question from before results fits any)."""
    return next((i for i in store.where("inbox", "planId", plan_id)
                 if i.get("stepGate") and i.get("stepId") == step_id and i.get("status") == "open"
                 and (not rid or i.get("resultId") in (None, "", rid))), None)


def ask(store, plan: dict, sid: str, kind: str, detail: str, machine: str, push=None, rid: str = "", lines: list[dict] | None = None,
        pictures: list[str] | None = None) -> str:
    """Posts the gate question for a step waiting for its receipt (one open per result: an older one closes). Returns
    its id."""
    pid = plan["id"]
    old = open_gate(store, pid, sid, rid)
    run = (store.get(f"planResults/{rid}") or {}).get("run") if rid else None
    if old:
        store.update(f"inbox/{old['id']}", {"status": "closed", "closedWhy": "a newer gate question on the step"})
    command = str((store.get(f"planChecks/{pid}_{sid}") or {}).get("command") or "").strip()
    labels = options_for(kind, command)
    opts = [{"label": lab, "detail": DOES[lab][0], "differs": DOES[lab][1],
             "example": {"type": "text", "draft": (f"Runs: {command}" if lab == TICK else DOES[lab][0])}} for lab in labels]
    iid = uuid.uuid4().hex[:20]
    # 5 (the owner, 2026-12-01): only the lines still open are asked, the proof of the others beside them
    said = {"owner": "yours", "command": "command", "picture": "picture"}
    rows = list(enumerate(lines or [], 1))
    left, ok = [r for r in rows if r[1].get("state") != "pass"], [r for r in rows if r[1].get("state") == "pass"]
    shown = "".join(f"- Line {k} of {len(rows)} open ({said[x['by']]}): {x['line']}" + (f" · {x['why']}" if x.get("why") else "") + "\n"
                    for k, x in left)
    if ok:
        shown += "- Proven:\n" + "".join(f"  - Line {k}: {x['line']} · {x.get('why') or 'shown'}\n" for k, x in ok)
    what = (f"line{'s' if len(left) > 1 else ''} {', '.join(str(k) for k, _ in left)} of {len(rows)} open" if left
            else "how is it checked?")
    text = (f"- {WHY[kind]}\n" + shown + (f"- Check command: `{command}`\n" if command else "")
            + (f"- {detail.strip()}\n" if detail.strip() else "")
            + "- The step waits as checking; nothing runs until you answer. Writing ok picks the recommended option.")
    store.put_many({f"inbox/{iid}": {
        "id": iid, "kind": "question", "sessionId": plan.get("sessionId") or "", "machine": plan.get("machine") or machine, "cwd": plan.get("cwd", ""),
        "title": redact(f"Step {sid}{f', run {run}' if run and run > 1 else ''}: {what}", 200), "text": redact(text, 4000), "options": opts,
        "recommended": 0, "files": list(pictures or []), "status": "open", "createdAt": now_iso(), "answer": None,
        "planId": pid, "stepId": sid, "round": int(plan.get("current", 0)), "route": "owner", "topic": "approval",
        "stepGate": {"kind": kind, "at": now_iso(), **({"open": [x["id"] for _, x in left], "lines": len(rows)} if rows else {})}, **({"resultId": rid} if rid else {}),
    }})
    if push is not None:
        push.notify(f"Step {sid} waits for you", WHY[kind][:160], f"/?item={iid}", iid)
    return iid


def choice_of(item: dict) -> str:
    """The button, or the recommended one for a written agree word; "" when the answer names neither."""
    a = item.get("answer") or {}
    labels = [o.get("label", "") for o in item.get("options") or []]
    if a.get("choice") in labels:
        return a["choice"]
    rec = item.get("recommended")
    if AGREE.match(str(a.get("text") or "")) and isinstance(rec, int) and 0 <= rec < len(labels):
        return labels[rec]
    return ""


def gate_for_result(store, item: dict) -> dict | None:
    """A written agree word on a step's result card while the step's gate question is open: that question."""
    if item.get("kind") != "result" or not item.get("planId") or not item.get("stepId"):
        return None
    a = item.get("answer") or {}
    # the result card's own button sends "Reviewed, see note" whenever text is written (web/src/Inbox.tsx); with an
    # agree word it is the same ok (the owner, 2026-11-27: "Reviewed, see note: ok" on s3p left the gate asking)
    if not AGREE.match(str(a.get("text") or "")) or (a.get("choice") or "") not in ("", REVIEWED):
        return None
    return open_gate(store, item["planId"], item["stepId"], str(item.get("resultId") or ""))


def full_step_review(store, item: dict) -> bool:
    """The card is the review of the whole step: its done report is on it (stepVersion, inbox.py step_update) and the
    step still stands as reported done (checking or done). A result posted while the step works is not."""
    from .results import read
    from .stepcheck import CHECKING

    if item.get("kind") != "result" or not item.get("stepVersion") or not item.get("planId") or not item.get("stepId"):
        return False
    step = read(store, item["planId"], item["stepId"], str(item.get("resultId") or ""))
    return step.get("state") in (CHECKING, "done")


def cancel_step(store, item: dict, push=None) -> tuple[str, bool]:
    """The owner's cancel on a full step review fails the step too (the owner, 2026-11-29: "fail the review, but if the
    review is the full step review then fail the step too"). Its open gate question closes: nothing is left to check.
    Returns (what happened, the step settled)."""
    from . import results
    from .stepcheck import CHECKING, settle

    iid, pid, sid = item["id"], item.get("planId", ""), item.get("stepId", "")
    plan = store.get(f"plans/{pid}") or {}
    if not plan or not full_step_review(store, item):
        return f"{iid}: step {sid} is not waiting or done, only the review failed", False
    path, rid = f"planSteps/{pid}_{sid}", str(item.get("resultId") or "")
    if results.read(store, pid, sid, rid).get("state") != CHECKING:  # done: settle only moves a checking step
        own = store.get(f"{results.COLL}/{rid}") if rid else None
        if own and own.get("versions"):
            store.update(f"{results.COLL}/{rid}", {"state": CHECKING})
        if not own or not own.get("versions") or results.is_chosen(store, pid, sid, rid):
            store.update(path, {"state": CHECKING})
            shown = str(results.step_doc(store, pid, sid).get("resultId") or "")
            if shown and shown != rid:
                store.update(f"{results.COLL}/{shown}", {"state": CHECKING})
    settled = settle(store, {**plan, "id": pid}, sid, None, "- The owner cancelled the step's review", "owner", push, rid)
    gate = open_gate(store, pid, sid, rid)
    if gate:
        store.update(f"inbox/{gate['id']}", {"status": "closed", "closedWhy": "the owner cancelled the step's review"})
    return f"{iid}: step {sid} failed, the owner cancelled its review", settled


def tell_session(store, item: dict, text: str, machine: str) -> str:
    """The owner's own words on a gate question, as a message run to the plan's session, so they are never only kept
    on the card (the owner, 2026-11-27: "inbox message đang có lỗi, không gửi answer và không thấy chạy": "resend the
    inbox, I don't see the work ..." and "mẫu đã chỉnh sửa đâu không thấy?" reached no session). Returns the command
    id, or "" when the plan has no session."""
    sid = item.get("sessionId") or (store.get(f"plans/{item.get('planId', '')}") or {}).get("sessionId") or ""
    if not sid:
        return ""
    cid = uuid.uuid4().hex[:20]
    store.put_many({f"commands/{cid}": {
        "id": cid, "action": "message", "machine": item.get("machine") or machine, "sessionId": sid,
        "cwd": item.get("cwd", ""), "prompt": redact(text, 4000), "inboxId": item["id"], "status": "new",
        "createdAt": now_iso(), "planId": item.get("planId", ""), "answerStep": item.get("stepId", ""),
    }})
    return cid


def act(store, item: dict, machine: str, push=None) -> tuple[str, bool]:
    """The owner's answer on a gate question, done on the step. Returns (what happened, the step settled)."""
    from . import results
    from .evidence import queue as evidence_queue
    from .stepcheck import CHECKING, check_hash, owner_confirm, queue, settle

    iid, pid, sid = item["id"], item.get("planId", ""), item.get("stepId", "")
    a = item.get("answer") or {}
    pick = choice_of(item)
    note = str(a.get("text") or "").strip()
    if not pick:
        # the words go to the plan's session as an ask back (deliver.py sends an open question's ask to its session);
        # the step still waits for a button
        store.update(f"inbox/{iid}", {"status": "open", "answer": None, "error": "Your words went to the plan's session; "
                                      "the step still waits for one of the buttons (or ok for the recommended one).",
                                      "thread": list(item.get("thread") or []) + [{"who": "owner", "kind": "ask", "text": note, "at": now_iso()}]})
        return f"{iid}: gate answer names no option, words sent to the session, asked again", False
    plan = store.get(f"plans/{pid}") or {}
    rid = str(item.get("resultId") or "") or str(results.step_doc(store, pid, sid).get("resultId") or "")
    step = results.read(store, pid, sid, rid)
    done = {"status": "closed", "gateDone": {"choice": pick, "at": now_iso()}, "deliveredAt": now_iso(), "error": None}
    if not plan or step.get("state") not in (CHECKING, "failed"):
        store.update(f"inbox/{iid}", {**done, "gateDone": {**done["gateDone"], "outcome": f"nothing: the step is {step.get('state') or 'gone'}"}})
        return f"{iid}: step {sid} is {step.get('state')}, nothing to do", False
    plan = {**plan, "id": pid}
    outcome, settled = "", False
    if pick == TICK:
        path = f"planChecks/{pid}_{sid}"
        rec = store.get(path) or {}
        cmd = str(rec.get("command") or "").strip()
        if not cmd:
            outcome = "no check command to tick"
        else:
            store.update(path, {"tick": {"ok": True, "hash": check_hash(cmd), "at": now_iso(), "by": "owner-inbox"}})
            if step.get("state") != CHECKING:  # failed after a done report: wait for the run again
                results.save(store, pid, sid, rid, {"state": CHECKING, "at": now_iso(), "planVersion": int(plan.get("current", 0)),
                                                    "by": "owner", "reply": "- The owner ticked the check: running it", "receiptBy": "check"})
            queue(store, plan, sid, "done", machine, rid)
            outcome = f"ticked and queued: {cmd}"
    elif pick == CHECKED:
        try:
            owner_confirm(store, plan, sid, note or "inbox: " + pick, push, rid)
            outcome, settled = "done on the owner's receipt", True
        except ValueError as e:
            outcome = str(e)
    elif pick == AGAIN:
        evidence_queue(store, plan, sid, "check", "receipt", machine, rid)
        outcome = "LLM check queued again"
    elif pick == NOT_DONE:
        settled = settle(store, plan, sid, None, "- The owner: not done" + (f": {note}" if note else ""), "owner", push, rid)
        outcome = "failed on the owner's word" if settled else "the step was not waiting"
    if pick == NOT_DONE and note and not AGREE.match(note):
        # not done with the owner's reason: a run on the plan's session, so the fix starts (not only a failed mark)
        cid = tell_session(store, item, f'The owner marked step {sid} not done on its gate question, with these words: '
                           f'"{note}". Do what the words ask on step {sid}, post its result with inbox_result (the work '
                           f'and a changes row per file), then report the step with step_update.', machine)
        outcome += f"; the owner's words sent to the session ({cid})" if cid else "; no session for the owner's words"
    store.update(f"inbox/{iid}", {**done, "gateDone": {**done["gateDone"], "outcome": redact(outcome, 400)}})
    return f"{iid}: gate {sid} {pick}: {outcome}", settled
