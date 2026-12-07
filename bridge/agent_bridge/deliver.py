"""Hands the owner's answers to sessions that did not take them live to the runs path (runs.py), as a message to the
same session.

The session itself takes an answer while its inbox_ask still waits (inbox.py). After that, the answer goes as a
message with inboxId: the same `claude -p --resume <session>`, approvals in the inbox, the same wait rule (a running
turn, a session open in the app), a push when it ends, and a row in Runs, without blocking the bridge (the owner's
choice, 2026-11-02: "build the fix", so a plan stays one session). Runs writes the outcome back on the inbox item; a
failed try goes again after 10 minutes. Only sessions of this machine.

An ask back (the owner's question on an open question, in its thread) goes the same way when the session's inbox_ask
or inbox_wait no longer polls for it (the owner's choice, 2026-11-08: "A, bridge delivers"): one message run per ask,
the session replies with inbox_reply, and the reply shows in the thread. The run carries askBackId, not inboxId, so
its outcome never changes the open question's status. The `claude` program must be the unmodified CLI,
signed in through Anthropic's own flow (terms T5, T6).
"""

from __future__ import annotations

import os
import shutil
import uuid
from datetime import datetime, timezone

from .inbox import (CANCELLED, answer_text, ask_back_text, is_polling, now_iso, open_ask, parent_note, parents_of,
                    review_verdict, review_waits, settle_review)
from .snapshot import take as take_snapshot
from .stepgate import full_step_review, gate_for_result

RETRY_SECONDS = 600


def answer_place(item: dict) -> dict:
    """Where an answer's run belongs on the plan page (the owner's choice, 2026-11-15: "v7 data + code fix"): the
    question's plan, and its step as answerStep. Not stepId: a stepId makes the run a Run step with that step's scope."""
    out = {}
    if item.get("planId"):
        out["planId"] = str(item["planId"])
        if item.get("stepId"):
            out["answerStep"] = str(item["stepId"])
    return out

def find_claude(env_value: str = "") -> str | None:
    if env_value:
        return env_value if os.path.exists(env_value) else None
    return shutil.which("claude")


def settle_cancels(store, machine: str, rows: list[dict]) -> list[str]:
    """Closes the cancelled reviews among the inbox rows. The watch loop runs it every turn (5 s), not only with the
    minute's deliver: a Cancel took 54 s to show (the owner, 2026-11-29: "the status is not changed and the message is
    not became old")."""
    log = []
    for row in rows:
        if row.get("status") != "answered" or row.get("machine") != machine or review_verdict(row) != "failed":
            continue
        item = store.get(f"inbox/{row['id']}") or {}  # the row may be older than the last turn: settle once
        if item.get("status") != "answered" or review_verdict(item) != "failed":
            continue
        settle_review(store, item)
        log.append(f"{item['id']}: review failed, status only")
        if full_step_review(store, item):
            cid = uuid.uuid4().hex[:20]
            store.put_many({f"commands/{cid}": {
                "id": cid, "action": "step_gate", "machine": machine, "inboxId": item["id"],
                "planId": item["planId"], "stepId": item["stepId"], "status": "new", "createdAt": now_iso()}})
            log.append(f"{item['id']}: step {item['stepId']} fails with its review ({cid})")
    return log


def claim_own_sessions(store, machine: str, rows: list[dict]) -> list[str]:
    """A card whose session lives on this box is this box's card, whatever box name it carries (the owner, 2026-12-03:
    "use the box chosen in setting so claude run in window box"). A claude session resumes only where its transcript
    is, and sessions/<id>.machine names that box (sync.py writes it from ~/.claude/projects). On 2026-12-01 the Windows
    .env said "linux" for some hours; 10 answered cards carried "linux" and no bridge delivered them. Such a card takes
    this box's name, in the store and in the row, so every check below sees it as this box's; a card with this box's
    name whose session is on another box is left to that box."""
    log = []
    for row in rows:
        sid = row.get("sessionId")
        if row.get("kind") == "approval" or sid in (None, "", "unknown"):
            continue  # approvals are answered live inside the waiting run, on the box of its model
        box = (store.get(f"sessions/{sid}") or {}).get("machine")
        if not box or box == row.get("machine"):
            continue
        if box != machine:  # this box's name on a card whose session is on another box: that box delivers it
            if row.get("machine") == machine:
                row["machine"] = box  # in this round only; the box of the session writes the change
            continue
        was = row.get("machine")
        store.update(f"inbox/{row['id']}", {"machine": machine, "machineWas": was})
        row["machine"] = machine
        log.append(f"{row['id']}: its session is on this box, box {was!r} -> {machine!r}")
    return log


def deliver(store, machine: str, claude: str | None, rows: list[dict] | None = None) -> list[str]:
    """Turns each answer still to deliver into a message command. Returns one line per item acted on.

    rows (p14 F4, the owner's pick 2026-11-12: "bridge reads (count by collection, cut repeats)"): the inbox items in
    the statuses below, from the bridge's listen (listen.AccountFeeds.inbox). Asking Firestore for them every round
    cost 3 reads a minute that found nothing (90 of 158 reads in 30 min, measured). None = ask Firestore as before."""
    log = []

    asked: dict[str, list[dict]] = {}
    rows = None if rows is None else [dict(r) for r in rows]  # this round's copies: a box set below never leaks out

    def by(status: str) -> list[dict]:
        if rows is None:  # asked once per round, so a row's box set by claim_own_sessions holds for the whole round
            if status not in asked:
                asked[status] = [dict(r) for r in store.where("inbox", "status", status)]
            return asked[status]
        return [r for r in rows if r.get("status") == status]

    for item in by("delivering"):
        # an answer whose message the owner cancelled on the Runs tab
        c = store.get(f"commands/{item.get('commandId')}") if item.get("commandId") else None
        if item.get("machine") == machine and c and c.get("status") == "cancelled":
            store.update(f"inbox/{item['id']}", {"status": "closed", "error": "Cancelled on the page.", "waitReason": None})
            log.append(f"{item['id']}: cancelled")
    ready: dict[str, list[dict]] = {}
    # cancelled reviews first, so no answer on one of their questions goes out in this same pass
    log += claim_own_sessions(store, machine, [*by("answered"), *by("open")])
    log += settle_cancels(store, machine, by("answered"))
    for item in by("answered"):
        if item.get("ledgerSlot") and item.get("machine") == machine:  # s6: the answer closes its slot, once
            from .ledger import close_from_item
            if close_from_item(store, item):
                log.append(f"{item['id']}: ledger slot {item['ledgerSlot']} closed")
        if item.get("reviewId") or review_verdict(item) == "failed":  # rows may be older than the pass above
            fresh = store.get(f"inbox/{item['id']}") or {}
            if fresh.get("closedWhy") == CANCELLED and fresh.get("status") == "answered":  # answered as it closed
                store.update(f"inbox/{item['id']}", {"status": "closed"})
                continue
            if fresh.get("status") != "answered":
                continue
        # C (stepgate.py): an answer on a step's gate question goes to the bridge, never to a session; a written ok on
        # the step's result card, while its gate question is open, answers that question
        if item.get("copiesGate"):  # a closed plan's copies (copies.py): the answer goes to the bridge, never to a session
            if item.get("machine") == machine:
                cid = uuid.uuid4().hex[:20]
                store.put_many({f"commands/{cid}": {"id": cid, "action": "copies_answer", "machine": machine, "inboxId": item["id"],
                                                    "planId": item.get("planId", ""), "status": "new", "createdAt": now_iso()}})
                store.update(f"inbox/{item['id']}", {"status": "delivering", "commandId": cid, "lastTryAt": now_iso()})
                log.append(f"{item['id']}: answer on copies handed to the bridge ({cid})")
            continue
        gate = item if item.get("stepGate") else gate_for_result(store, item)
        if gate is not None and (gate.get("machine") or machine) == machine:
            if gate is not item:
                store.update(f"inbox/{gate['id']}", {"status": "answered", "answer": {**(item.get("answer") or {}), "via": item["id"]}})
                store.update(f"inbox/{item['id']}", {"status": "closed", "deliveredAt": now_iso(), "gateAnswered": gate["id"]})
                settle_review(store, item)
            cid = uuid.uuid4().hex[:20]
            store.put_many({f"commands/{cid}": {"id": cid, "action": "step_gate", "machine": machine, "inboxId": gate["id"],
                                                "planId": gate.get("planId", ""), "stepId": gate.get("stepId", ""),
                                                "status": "new", "createdAt": now_iso()}})
            store.update(f"inbox/{gate['id']}", {"status": "delivering", "commandId": cid, "lastTryAt": now_iso()})
            log.append(f"{gate['id']}: gate answer handed to the bridge ({cid})")
            continue
        if item.get("kind") == "approval":
            continue  # approvals are only ever answered live, inside the waiting run
        if item.get("machine") == machine:
            verdict = settle_review(store, item)  # a bare ok / approved / cancel: status only, also while questions wait
            if verdict:
                log.append(f"{item['id']}: review {verdict}, status only")
                continue
        if (item.get("reviewId") or item.get("kind") == "result") and review_waits(
                rows if rows is not None else store.where("inbox", "reviewId", item.get("reviewId") or item["id"]), item):
            continue  # a review's answers go once, all together, when its last question is answered (2026-11-28)
        if item.get("machine") != machine or item.get("sessionId") in (None, "", "unknown"):
            continue
        try:  # the decision's pictures as they are at the answer (snapshot.py); never blocks the answer
            if take_snapshot(store, item):
                log.append(f"{item['id']}: pictures kept in the plan folder")
        except OSError as e:
            log.append(f"{item['id']}: snapshot failed, {e}")
        if is_polling(store, item["sessionId"]):
            continue  # the session's inbox_ask / inbox_wait polls now and takes the answer itself
        a = item.get("answer") or {}
        if item.get("kind") == "result" and not a.get("text") and not a.get("choice"):
            store.update(f"inbox/{item['id']}", {"status": "closed", "deliveredAt": now_iso()})
            log.append(f"{item['id']}: reviewed, nothing to send")
            continue
        last = item.get("lastTryAt")
        if last and (datetime.now(timezone.utc) - datetime.fromisoformat(last)).total_seconds() < RETRY_SECONDS:
            continue
        if not claude:
            store.update(f"inbox/{item['id']}", {"lastTryAt": now_iso(),
                         "error": "No signed-in claude CLI on this machine. Install Claude Code and sign in, or set CLAUDE_BIN."})
            log.append(f"{item['id']}: no claude CLI")
            continue
        ready.setdefault(item["sessionId"], []).append(item)
    # all in one turn (the owner's pick, 2026-11-21, plan 44fc4979: "All in one turn"): every answer waiting for a
    # session goes in one message run, in the order the owner answered, so the session sees them together
    for sid, items in ready.items():
        items.sort(key=lambda i: ((i.get("answer") or {}).get("at") or "", i.get("batchIndex", 0)))
        ids = [i["id"] for i in items]
        texts = [answer_text(i, store) for i in items]
        parents = parents_of(items)
        if parents:
            texts.append(parent_note(parents))
        sep = "\n\n"
        head = (f"The owner answered {len(items)} items; all their answers come together in this message.{sep}"
                if len(items) > 1 else "")
        cid = uuid.uuid4().hex[:20]
        store.put_many({f"commands/{cid}": {
            "id": cid, "action": "message", "machine": machine, "sessionId": sid, "cwd": items[0].get("cwd", ""),
            "prompt": head + sep.join(texts), "inboxId": ids[0], "inboxIds": ids,
            "force": any(bool(i.get("force")) for i in items), "status": "new", "createdAt": now_iso(),
            **answer_place(items[0]), **({"parentIds": parents} if parents else {}),
        }})
        for i in ids:
            store.update(f"inbox/{i}", {"status": "delivering", "commandId": cid, "lastTryAt": now_iso(), "error": None})
        log.append(f"{', '.join(ids)}: handed to run {cid}")
    for item in by("open"):
        if item.get("kind") != "question" or item.get("machine") != machine:
            continue
        ask = open_ask(item.get("thread") or [])
        if not ask or item.get("askBackSentAt") == ask.get("at"):
            continue  # no open ask back, or this one already went
        if item.get("sessionId") in (None, "", "unknown"):
            # a gate question made before be53aea has sessionId "": its ask back goes to the plan's session (the
            # owner's pick, 2026-11-26: "Fallback + no window"); the ask "what is #149 which need me?" sat unsent
            plan = store.get(f"plans/{item['planId']}") if item.get("stepGate") and item.get("planId") else None
            sid = (plan or {}).get("sessionId") or ""
            if not sid:
                if item.get("askBackSkipped") != ask.get("at"):
                    store.update(f"inbox/{item['id']}", {"askBackSkipped": ask.get("at"),
                                 "error": "Your ask back has no session to go to (the question carries none)."})
                    log.append(f"{item['id']}: ask back skipped, no session")
                continue
            store.update(f"inbox/{item['id']}", {"sessionId": sid})
            item = {**item, "sessionId": sid}
        if is_polling(store, item["sessionId"]):
            continue  # the session's inbox_ask or inbox_wait still polls and sees the ask back itself
        if not claude:
            store.update(f"inbox/{item['id']}", {"error": "No signed-in claude CLI on this machine for your ask back."})
            log.append(f"{item['id']}: ask back, no claude CLI")
            continue
        cid = uuid.uuid4().hex[:20]
        store.put_many({f"commands/{cid}": {
            "id": cid, "action": "message", "machine": machine, "sessionId": item["sessionId"], "cwd": item.get("cwd", ""),
            "prompt": ask_back_text(item, ask), "askBackId": item["id"], "force": bool(item.get("force")), "status": "new",
            "createdAt": now_iso(),
        }})
        store.update(f"inbox/{item['id']}", {"askBackSentAt": ask.get("at"), "askBackCommandId": cid, "error": None})
        log.append(f"{item['id']}: ask back handed to run {cid}")
    return log
