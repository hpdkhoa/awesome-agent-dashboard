"""The idea ledger (plan 744e27b6 s6). The owner's idea, 2026-12-07: "I see that the deterministic when agent get my
idea and start ping pong back and forth with me is missing, suggest me a better improvement with this idea". The step:
"The bridge holds the rounds: an idea gets fixed slots (goal, done means, limits, out of scope, edge cases, walls); each
slot is open, answered (the owner's words) or assumed (waits for the owner's tick); a round may ask only about open
slots, one batch; each answer closes its slot and becomes a KB decision." The owner's pick "3 gates": "gate 1, Build
stays locked until every slot is closed or waived by the owner; gate 2, Build stays locked until the owner approved the
spec line of each feature; gate 3 is the product approval of s10."

planLedgers/<plan> holds it, as data, never as prompt text (lesson of plan 6ac2e964 s5: the round as prompt text scored
lower). The slots are the same for every idea, in the same order; nothing in them comes from a clock, a random id or a
model.
- a session asks on a slot (inbox_ask slot=...): refused on a slot that is not open, on a slot already asked and still
  waiting, on a slot named twice in one batch, and, in Explore while a slot is open, on a question that names no slot;
- the owner's answer closes the slot with the owner's words and is saved as a KB decision (close_from_item, called
  where the bridge and the session take an answer);
- a session may fill an open slot with its own assumption (assume): the slot then waits for the owner's tick;
- only the owner waives a slot, ticks an assumption, opens a slot again or approves a spec line (owner, called from the
  owner's command on the page, runs.py _ledger);
- build_blocks lists what still locks the Build move (inbox.py plan_version refuses the move while it is not empty).
A plan with no ledger (opened before this step) is never locked.
"""
from __future__ import annotations

import hashlib
from datetime import datetime, timezone

LEDGER_ON = True  # a new plan gets its ledger at plan_start

# (id, name, what a round asks about it): fixed, in the order of the step's words
SLOTS = (
    ("goal", "Goal", "What is this idea for, and what result should it give?"),
    ("done_means", "Done means", "What will you look at to say it is done?"),
    ("limits", "Limits", "What must it stay inside: cost, time, tools, places it may touch?"),
    ("out_of_scope", "Out of scope", "What is left out on purpose?"),
    ("edge_cases", "Edge cases", "Which edge cases must it handle?"),
    ("walls", "Walls", "Which rules may never be broken, scored or traded?"),
)
SLOT_IDS = tuple(s[0] for s in SLOTS)
STATES = ("open", "answered", "assumed", "waived")
OWNER_OPS = ("waive", "tick", "reopen", "approve_spec")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def path(pid: str) -> str:
    return f"planLedgers/{pid}"


def idea_key(text: str) -> str:
    """The idea's key: the same text (spaces aside) gives the same key."""
    return hashlib.sha256(" ".join(str(text or "").split()).encode("utf-8")).hexdigest()[:16]


def slots_for(idea: str) -> list[dict]:
    """The slots of an idea: the fixed list, all open. The same idea gives the same slots in the same order."""
    return [{"id": i, "name": name, "asks": asks, "state": "open"} for i, name, asks in SLOTS]


def fresh(pid: str, idea: str) -> dict:
    return {"id": pid, "planId": pid, "idea": idea_key(idea), "slots": slots_for(idea), "rounds": [], "spec": {}}


def open_for(store, pid: str, idea: str) -> dict | None:
    """Opens the plan's ledger once; a plan that has one keeps it."""
    if not LEDGER_ON:
        return None
    had = store.get(path(pid))
    if had:
        return had
    doc = {**fresh(pid, idea), "openedAt": _now()}
    store.put_many({path(pid): doc})
    return doc


def get(store, pid: str) -> dict | None:
    return store.get(path(pid)) if pid else None


def closed(slot: dict) -> bool:
    """Closed: answered by the owner, waived by the owner, or assumed and ticked by the owner."""
    return slot.get("state") in ("answered", "waived") or (slot.get("state") == "assumed" and bool(slot.get("ticked")))


def open_ids(led: dict) -> list[str]:
    return [s["id"] for s in led.get("slots") or [] if s.get("state") == "open"]


def counts(led: dict) -> dict:
    slots = led.get("slots") or []
    return {"open": len(open_ids(led)), "answered": sum(s.get("state") == "answered" for s in slots),
            "assumed": sum(s.get("state") == "assumed" and not s.get("ticked") for s in slots),
            "ticked": sum(s.get("state") == "assumed" and bool(s.get("ticked")) for s in slots),
            "waived": sum(s.get("state") == "waived" for s in slots)}


def _slot(led: dict, sid: str) -> dict | None:
    return next((s for s in led.get("slots") or [] if s.get("id") == sid), None)


def _save(store, led: dict) -> None:
    store.update(path(led["planId"]), {"slots": led["slots"], "rounds": led["rounds"], "spec": led.get("spec") or {},
                                       "updatedAt": _now()})


def _waits(store, slot: dict) -> bool:
    """True while the slot's question is on the owner's page with no answer yet."""
    item = store.get(f"inbox/{slot['itemId']}") if slot.get("itemId") else None
    return bool(item) and item.get("status") == "open"


def _said(slot: dict) -> str:
    how = {"answered": f"answered by the owner in round {slot.get('round')}", "waived": "waived by the owner",
           "assumed": "assumed" + (", ticked by the owner" if slot.get("ticked") else ", waiting for the owner's tick")}
    return how.get(slot.get("state"), str(slot.get("state")))


def check_ask(store, pid: str, slots: list[str], round_question: bool, phase: str = "explore", record=None) -> None:
    """Refuses a batch of questions the ledger does not allow (ValueError, nothing asked). slots: the slot each
    question names ("" for none). round_question: the session's own plan questions (not a review's, not the hook's)."""
    led = get(store, pid)
    if not led:
        return
    for s in led["slots"]:  # an answer the bridge has not closed yet closes first
        if s.get("state") == "open" and s.get("itemId"):
            close_from_item(store, store.get(f"inbox/{s['itemId']}") or {}, record)
    led = get(store, pid)
    named = [s for s in slots if s]
    still = open_ids(led)
    for sid in named:
        slot = _slot(led, sid)
        if slot is None:
            raise ValueError(f"The ledger has no slot {sid!r}; the slots are {', '.join(SLOT_IDS)}. Nothing was asked.")
        if slot["state"] != "open":
            raise ValueError(f"Slot {sid!r} is closed to questions ({_said(slot)}): a round asks only about open slots"
                             + (f" ({', '.join(still)})" if still else "; none is open") + ". Nothing was asked.")
        if _waits(store, slot):
            raise ValueError(f"Slot {sid!r} was asked in round {slot.get('askedRound')} and waits for the owner's "
                             "answer: one batch per round. Nothing was asked.")
    twice = sorted({s for s in named if named.count(s) > 1})
    if twice:
        raise ValueError(f"One question per slot in a batch; named twice: {', '.join(twice)}. Nothing was asked.")
    if round_question and phase == "explore" and still and len(named) < len(slots):
        raise ValueError("This plan has an idea ledger: in Explore, while a slot is open, each question names the open "
                         f"slot it is about (slot=...). Open: {', '.join(still)}. Nothing was asked.")


def asked(store, pid: str, sid: str, item_id: str, batch: str) -> int | None:
    """Notes a question on a slot; the questions of one batch are one round. Returns the round's number."""
    led = get(store, pid)
    slot = _slot(led, sid) if led else None
    if slot is None:
        return None
    rounds = led["rounds"]
    if rounds and rounds[-1].get("batch") == batch:
        rounds[-1]["asked"].append(sid)
    else:
        n_open = len(open_ids(led))
        rounds.append({"n": len(rounds) + 1, "batch": batch, "asked": [sid], "openBefore": n_open, "openAfter": n_open,
                       "at": _now()})
    slot.update(itemId=item_id, askedRound=rounds[-1]["n"])
    _save(store, led)
    return rounds[-1]["n"]


def kb_decision(store, by: str = "bridge"):
    """The default way an answer becomes a KB decision: the dashboard's records."""
    def add(text: str, words: str, plan: str, source: str) -> str:
        from .records import Records, ollama_embed
        rec = Records(store, lambda t, k="document": ollama_embed(t, k, timeout=30), by=by)
        return rec.add("dec", text, words_=words, plan=plan, source=source, area="ledger", check=False)
    return add


def close_from_item(store, item: dict, record=None) -> str:
    """The owner's answer on a slot's question closes the slot with the owner's words and becomes a KB decision.
    Safe to call again: a slot closes once. Returns the slot's id when it closed now, else ""."""
    pid, sid, ans = str(item.get("planId") or ""), str(item.get("ledgerSlot") or ""), item.get("answer") or {}
    if not pid or not sid or item.get("status") not in ("answered", "delivering", "delivered"):
        return ""
    choice, note = str(ans.get("choice") or "").strip(), str(ans.get("text") or "").strip()
    if not choice and not note:
        return ""
    led = get(store, pid)
    slot = _slot(led, sid) if led else None
    if slot is None or slot.get("state") != "open" or slot.get("itemId") != item.get("id"):
        return ""
    words = choice + (f"; note: {note}" if choice and note else note)
    slot.update(state="answered", words=words, round=slot.get("askedRound"), at=str(ans.get("at") or _now()))
    for r in led["rounds"]:
        if r["n"] == slot.get("askedRound"):
            r["openAfter"] = len(open_ids(led))
    _save(store, led)  # the slot is closed first: a record that cannot be saved never reopens it
    text = (f"Plan {pid} idea ledger, slot \"{slot['name']}\" ({slot['asks']}), round {slot.get('round')}: "
            f"the owner answered \"{words}\" on \"{item.get('title', '')}\".")
    try:
        slot["record"] = (record or kb_decision(store))(text, words, pid, f"inbox {item.get('id')}")
        slot.pop("recordError", None)
    except Exception as e:  # noqa: BLE001: the KB is down or refuses; the slot keeps the owner's words and says so
        slot["recordError"] = f"{type(e).__name__}: {str(e)[:200]}"
    _save(store, led)
    return sid


def assume(store, pid: str, sid: str, text: str) -> dict:
    """A session fills an open slot with its own assumption; it waits for the owner's tick and does not close it."""
    led = get(store, pid)
    if not led:
        raise ValueError(f"plan {pid} has no ledger")
    slot = _slot(led, sid)
    text = " ".join(str(text or "").split())
    if slot is None:
        raise ValueError(f"The ledger has no slot {sid!r}; the slots are {', '.join(SLOT_IDS)}.")
    if slot["state"] != "open":
        raise ValueError(f"Slot {sid!r} is not open ({_said(slot)}); nothing was changed.")
    if _waits(store, slot):
        raise ValueError(f"Slot {sid!r} waits for the owner's answer; nothing was changed.")
    if not text:
        raise ValueError("An assumption needs its text.")
    slot.update(state="assumed", assumed=text, at=_now())
    slot.pop("ticked", None)
    _save(store, led)
    return led


def _key(feature: str) -> str:
    return " ".join(str(feature or "").split()).lower()


def features_of(parts: dict | None) -> list[str]:
    """The features of a plan version's board (board.product), by name."""
    board = (parts or {}).get("board") or {}
    return [str(f.get("feature") or "").strip() for f in board.get("product") or [] if isinstance(f, dict)
            and str(f.get("feature") or "").strip()]


def spec_set(store, pid: str, feature: str, line: str, parts: dict | None) -> dict:
    """A session writes a feature's spec line (what it must do). A changed line loses its approval."""
    led = get(store, pid)
    if not led:
        raise ValueError(f"plan {pid} has no ledger")
    names = features_of(parts)
    name = next((n for n in names if _key(n) == _key(feature)), "")
    line = " ".join(str(line or "").split())
    if not name:
        raise ValueError(f"The plan's board has no feature {feature!r}; its features are {', '.join(names) or 'none'}.")
    if not line:
        raise ValueError("A spec line needs its text: what the feature must do.")
    spec = led.get("spec") or {}
    had = spec.get(_key(name)) or {}
    if had.get("line") != line:
        spec[_key(name)] = {"feature": name, "line": line, "approved": None, "at": _now()}
    led["spec"] = spec
    _save(store, led)
    return led


def owner(store, pid: str, op: str, slot: str = "", feature: str = "", words: str = "") -> str:
    """The owner's moves, from the owner's command on the page only: waive a slot, tick an assumption, open a slot
    again, approve a feature's spec line. Returns what was done; ValueError when refused."""
    led = get(store, pid)
    if not led:
        raise ValueError(f"plan {pid} has no ledger")
    if op not in OWNER_OPS:
        raise ValueError(f"no ledger action {op!r}; the actions are {', '.join(OWNER_OPS)}")
    stamp = {"at": _now(), "words": " ".join(str(words or "").split())}
    if op == "approve_spec":
        row = (led.get("spec") or {}).get(_key(feature))
        if not row:
            raise ValueError(f"feature {feature!r} has no spec line to approve")
        row["approved"] = {**stamp, "line": row["line"]}
        _save(store, led)
        return f"spec line of \"{row['feature']}\" approved"
    s = _slot(led, slot)
    if s is None:
        raise ValueError(f"The ledger has no slot {slot!r}; the slots are {', '.join(SLOT_IDS)}.")
    if op == "waive":
        if s["state"] in ("answered", "waived"):
            raise ValueError(f"slot {slot} is already closed ({_said(s)})")
        s.update(state="waived", waived=stamp)
    elif op == "tick":
        if s["state"] != "assumed":
            raise ValueError(f"slot {slot} holds no assumption to tick ({_said(s)})")
        s["ticked"] = stamp
    else:  # reopen: the slot is asked again; what it held stays in its history
        if s["state"] == "open":
            raise ValueError(f"slot {slot} is open already")
        s.setdefault("history", []).append({k: s[k] for k in ("state", "words", "assumed", "ticked", "waived", "round",
                                                               "record", "itemId") if k in s} | {"reopened": stamp})
        for k in ("words", "assumed", "ticked", "waived", "round", "record", "recordError", "itemId", "askedRound"):
            s.pop(k, None)
        s["state"] = "open"
    _save(store, led)
    return f"slot {slot}: {op}"


def build_blocks(store, pid: str, parts: dict | None) -> list[str]:
    """What still locks the Build move, one line each; [] when both gates pass or the plan has no ledger."""
    led = get(store, pid)
    if not led:
        return []
    out = []
    left = [s for s in led["slots"] if not closed(s)]
    if left:
        out.append("gate 1, slots not closed or waived by the owner: "
                   + ", ".join(f"{s['id']} ({'assumed, not ticked' if s['state'] == 'assumed' else 'open'})" for s in left))
    spec = led.get("spec") or {}
    rows = [(n, spec.get(_key(n)) or {}) for n in features_of(parts)]
    none = [n for n, r in rows if not r.get("line")]
    wait = [n for n, r in rows if r.get("line") and not (r.get("approved") or {}).get("line") == r.get("line")]
    if none:
        out.append("gate 2, features with no spec line: " + ", ".join(none))
    if wait:
        out.append("gate 2, spec lines the owner has not approved: " + ", ".join(wait))
    return out


def view(store, pid: str, parts: dict | None = None) -> dict:
    """The ledger as a session or the page reads it: slots in order, counts, rounds, spec lines, what locks Build."""
    led = get(store, pid)
    if not led:
        return {"plan": pid, "ledger": None}
    return {"plan": pid, "idea": led["idea"], "slots": led["slots"], "counts": counts(led), "rounds": led["rounds"],
            "spec": list((led.get("spec") or {}).values()), "buildLocked": build_blocks(store, pid, parts)}
