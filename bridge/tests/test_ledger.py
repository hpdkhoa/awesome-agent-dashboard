"""The idea ledger (plan 744e27b6 s6). The step's check: "The same idea text gives the same slots in the same order on
repeat runs; an ask about a closed slot is refused; the Build move is refused with an open slot, and refused with a
spec line not approved; tests hold each." The owner's pick "3 gates"."""

import pytest

from agent_bridge import ledger
from agent_bridge.inbox import Inbox
from test_inbox import FakeStore, owner_answers

IDEA = "A page that lists my late invoices, newest first"
PARTS = {"goal": IDEA, "summary": "- s", "rules": [{"rule": "r", "source": "x"}],
         "lessons": [{"lesson": "l", "taught_by": "x", "applied_in": "x"}], "leftover": ["o"],
         "steps": [{"id": "s1", "title": "t", "does": "d", "check": "c"}],
         "board": {"what_for": "Late invoices page; in Explore", "idea": ["List first"],
                   "product": [{"feature": "Late list", "steps": ["s1"]}]}}
OPTS = [{"label": "A", "differs": "one", "example": {"type": "text", "draft": "a"}},
        {"label": "B", "differs": "two", "example": {"type": "text", "draft": "b"}}]


@pytest.fixture(autouse=True)
def kb(monkeypatch):
    """The KB of these tests: a list, so no test calls Ollama. Each saved decision is (id, text, words, plan, source)."""
    saved = []

    def fake(store, by="bridge"):
        def add(text, words, plan, source):
            saved.append((f"dec:{len(saved) + 1}", text, words, plan, source))
            return saved[-1][0]
        return add
    monkeypatch.setattr(ledger, "kb_decision", fake)
    monkeypatch.setattr(ledger, "LEDGER_ON", True)
    return saved


def start(store=None, parts=PARTS):
    store = store or FakeStore()
    ib = Inbox(store, "PC", [], "s1", "/x")
    return store, ib, ib.plan_start("p", parts=parts)


def q(slot, title=None):
    return {"title": title or f"About {slot}", "text": "pick", "options": OPTS, "recommended": 0, "extra": {"slot": slot}}


def slot(store, pid, sid):
    return next(s for s in store.get(f"planLedgers/{pid}")["slots"] if s["id"] == sid)


def close_all(store, pid, but=()):
    for sid in ledger.SLOT_IDS:
        if sid not in but:
            ledger.owner(store, pid, "waive", slot=sid, words="Waive")


# -- the same idea gives the same slots ------------------------------------------------------------------------------

def test_the_same_idea_gives_the_same_slots_in_the_same_order_on_repeat_runs():
    first = ledger.slots_for(IDEA)
    assert [s["id"] for s in first] == ["goal", "done_means", "limits", "out_of_scope", "edge_cases", "walls"]
    assert all(s["state"] == "open" for s in first)
    for _ in range(50):
        assert ledger.slots_for(IDEA) == first and ledger.fresh("p", IDEA) == ledger.fresh("p", IDEA)
    # through the bridge: two plans opened from the same idea text hold the same slots, in the same order
    docs = []
    for _ in range(3):
        store, _, pid = start()
        d = store.get(f"planLedgers/{pid}")
        docs.append((d["idea"], d["slots"], d["rounds"], d["spec"]))
    assert docs[0] == docs[1] == docs[2]
    assert ledger.idea_key(IDEA) == ledger.idea_key("  A page that lists my late   invoices, newest first\n")
    assert ledger.idea_key(IDEA) != ledger.idea_key("Another idea")
    assert ledger.slots_for("Another idea") == first  # the slots are fixed: every idea gets the same six


# -- a round asks only about open slots ------------------------------------------------------------------------------

def test_an_ask_about_a_closed_slot_is_refused_and_nothing_is_asked(kb):
    store, ib, pid = start()
    qid = ib.post("question", "Goal?", "pick", OPTS, 0, extra={"slot": "goal"})
    assert store.get(f"inbox/{qid}")["ledgerSlot"] == "goal" and store.get(f"inbox/{qid}")["ledgerRound"] == 1
    owner_answers(store, qid, "A", "late means 30 days")
    assert "Choice: A." in ib.take_answer(qid)
    assert slot(store, pid, "goal")["state"] == "answered"
    n = len(store.where("inbox", "planId", pid))
    with pytest.raises(ValueError, match="'goal' is closed to questions .answered by the owner in round 1."):
        ib.post("question", "Goal again?", "pick", OPTS, 0, extra={"slot": "goal"})
    ledger.owner(store, pid, "waive", slot="limits", words="Waive")
    with pytest.raises(ValueError, match="'limits' is closed to questions .waived by the owner."):
        ib.post("question", "Limits?", "pick", OPTS, 0, extra={"slot": "limits"})
    ledger.assume(store, pid, "walls", "No wall beyond the global rules")
    with pytest.raises(ValueError, match="'walls' is closed to questions .assumed, waiting for the owner's tick."):
        ib.post("question", "Walls?", "pick", OPTS, 0, extra={"slot": "walls"})
    with pytest.raises(ValueError, match="no slot 'budget'"):
        ib.post("question", "Budget?", "pick", OPTS, 0, extra={"slot": "budget"})
    assert len(store.where("inbox", "planId", pid)) == n  # nothing was asked


def test_a_batch_with_one_closed_slot_asks_none_of_its_questions():
    store, ib, pid = start()
    ledger.owner(store, pid, "waive", slot="limits", words="Waive")
    with pytest.raises(ValueError, match="'limits' is closed"):
        ib.post_batch([q("goal"), q("limits"), q("walls")])
    with pytest.raises(ValueError, match="named twice: goal"):
        ib.post_batch([q("goal"), q("goal", "Goal, again")])
    assert store.where("inbox", "planId", pid) == [] and store.get(f"planLedgers/{pid}")["rounds"] == []


def test_a_slot_already_asked_waits_for_its_answer_one_batch_per_round():
    store, ib, pid = start()
    ib.post_batch([q("goal"), q("limits")])
    with pytest.raises(ValueError, match="'goal' was asked in round 1 and waits"):
        ib.post("question", "Goal, second try", "pick", OPTS, 0, extra={"slot": "goal"})
    with pytest.raises(ValueError, match="waits for the owner's answer"):
        ledger.assume(store, pid, "goal", "my guess")  # an asked slot is not filled behind the owner's back


def test_in_explore_a_question_with_no_slot_is_refused_while_a_slot_is_open():
    store, ib, pid = start()
    with pytest.raises(ValueError, match="each question names the open slot .* Open: goal, done_means, limits"):
        ib.post("question", "Which colour?", "pick", OPTS, 0)
    with pytest.raises(ValueError, match="each question names the open slot"):
        ib.post_batch([q("goal"), {"title": "Colour?", "text": "pick", "options": OPTS}])
    assert store.where("inbox", "planId", pid) == []
    close_all(store, pid)
    assert ib.post("question", "Which colour?", "pick", OPTS, 0)  # every slot closed: other questions pass
    # a plan opened before the ledger has none: its questions go on as before
    old, ib2, _ = start()
    opid = ib2.open_plan()["id"]
    old.delete(f"planLedgers/{opid}")
    assert ib2.post("question", "Which colour?", "pick", OPTS, 0)


# -- an answer closes its slot and becomes a KB decision -------------------------------------------------------------

def test_each_answer_closes_its_slot_with_the_owners_words_and_becomes_a_kb_decision(kb):
    store, ib, pid = start()
    ids = ib.post_batch([q("goal"), q("done_means"), q("limits"), q("edge_cases")])
    led = store.get(f"planLedgers/{pid}")
    assert led["rounds"] == [{"n": 1, "batch": led["rounds"][0]["batch"], "asked": ["goal", "done_means", "limits", "edge_cases"],
                              "openBefore": 6, "openAfter": 6, "at": led["rounds"][0]["at"]}]
    owner_answers(store, ids[0], "B", "only invoices over 30 days")
    ib.take_answer(ids[0])
    s = slot(store, pid, "goal")
    assert (s["state"], s["words"], s["round"], s["record"]) == ("answered", "B; note: only invoices over 30 days", 1, "dec:1")
    assert kb[0][2] == "B; note: only invoices over 30 days" and kb[0][3] == pid and kb[0][4] == f"inbox {ids[0]}"
    assert "slot \"Goal\"" in kb[0][1] and "round 1" in kb[0][1]
    ib.take_answer(ids[0])  # again: nothing more
    assert ledger.close_from_item(store, store.get(f"inbox/{ids[0]}")) == "" and len(kb) == 1
    for i in ids[1:]:
        owner_answers(store, i, "A")
        ib.take_answer(i)
    led = store.get(f"planLedgers/{pid}")
    assert (led["rounds"][0]["openBefore"], led["rounds"][0]["openAfter"]) == (6, 2)  # the page's "open 6 -> 2"
    assert ledger.counts(led) == {"open": 2, "answered": 4, "assumed": 0, "ticked": 0, "waived": 0}
    assert len(kb) == 4 and ledger.open_ids(led) == ["out_of_scope", "walls"]
    r2 = ib.post_batch([q("out_of_scope"), q("walls")])  # round 2 asks the two that are left
    assert store.get(f"inbox/{r2[0]}")["ledgerRound"] == 2 and store.get(f"planLedgers/{pid}")["rounds"][1]["openBefore"] == 2


def test_an_answer_the_session_did_not_take_live_closes_its_slot_in_the_bridges_delivery(kb):
    from agent_bridge.deliver import deliver
    store, ib, pid = start()
    qid = ib.post("question", "Goal?", "pick", OPTS, 0, extra={"slot": "goal"})
    owner_answers(store, qid, "A")
    log = deliver(store, "PC", None)
    assert any("ledger slot goal closed" in line for line in log)
    assert slot(store, pid, "goal")["state"] == "answered" and len(kb) == 1
    deliver(store, "PC", None)
    assert len(kb) == 1  # delivered once


def test_a_kb_that_refuses_never_reopens_the_slot(monkeypatch):
    def down(store, by="bridge"):
        def add(*a):
            raise OSError("KB down")
        return add
    monkeypatch.setattr(ledger, "kb_decision", down)
    store, ib, pid = start()
    qid = ib.post("question", "Goal?", "pick", OPTS, 0, extra={"slot": "goal"})
    owner_answers(store, qid, "A")
    ib.take_answer(qid)
    s = slot(store, pid, "goal")
    assert s["state"] == "answered" and s["words"] == "A" and "KB down" in s["recordError"]


def test_the_answer_is_saved_as_a_decision_in_the_real_records(tmp_path, monkeypatch):
    from agent_bridge.localdb import LocalStore
    from agent_bridge.records import Records

    def real(store, by="bridge"):
        rec = Records(store, lambda texts, kind="document": [[1.0, 0.0] for _ in texts], by=by)
        return lambda text, words, plan, source: rec.add("dec", text, words_=words, plan=plan, source=source, area="ledger", check=False)
    monkeypatch.setattr(ledger, "kb_decision", real)
    store = LocalStore(tmp_path / "db.sqlite")
    ib = Inbox(store, "PC", [], "s1", "/x")
    pid = ib.plan_start("p", parts=PARTS)
    qid = ib.post("question", "Goal?", "pick", OPTS, 0, extra={"slot": "goal"})
    store.update(f"inbox/{qid}", {"status": "answered", "answer": {"choice": "A", "text": "over 30 days", "at": "x"}})
    ib.take_answer(qid)
    rid = slot(store, pid, "goal")["record"]
    r = store.get(f"records/{rid}")
    assert r["type"] == "dec" and r["words"] == "A; note: over 30 days" and r["plan"] == pid and r["area"] == "ledger"


# -- assumed, waived, ticked: only the owner closes ------------------------------------------------------------------

def test_an_assumed_slot_waits_for_the_owners_tick():
    store, ib, pid = start()
    ledger.assume(store, pid, "walls", "No wall beyond the global rules")
    s = slot(store, pid, "walls")
    assert s["state"] == "assumed" and s["assumed"] == "No wall beyond the global rules" and not ledger.closed(s)
    with pytest.raises(ValueError, match="not open"):
        ledger.assume(store, pid, "walls", "changed my mind")
    with pytest.raises(ValueError, match="no assumption to tick"):
        ledger.owner(store, pid, "tick", slot="goal")
    ledger.owner(store, pid, "tick", slot="walls", words="ok as assumed")
    s = slot(store, pid, "walls")
    assert ledger.closed(s) and s["ticked"]["words"] == "ok as assumed"
    ledger.owner(store, pid, "reopen", slot="walls", words="no, ask me")
    s = slot(store, pid, "walls")
    assert s["state"] == "open" and "assumed" not in s and s["history"][0]["assumed"] == "No wall beyond the global rules"
    assert ib.post("question", "Walls?", "pick", OPTS, 0, extra={"slot": "walls"})  # open again: it may be asked


def test_the_owners_ledger_buttons_run_in_the_bridge_and_a_session_has_no_such_call(tmp_path, monkeypatch):
    from test_runs import cmd, setup
    store, runs, work = setup(tmp_path, monkeypatch)
    pid = Inbox(store, "PC", [], "s1", str(work)).plan_start("p", parts=PARTS)
    cmd(store, "l1", action="ledger", planId=pid, op="waive", slot="limits", ownerText="Waive: no limits here")
    cmd(store, "l2", action="ledger", planId=pid, op="waive", slot="budget")
    cmd(store, "l3", action="ledger", planId=pid, op="close_everything")
    runs.step()
    assert "commands/l1" not in store.docs and slot(store, pid, "limits")["waived"]["words"] == "Waive: no limits here"
    assert store.get("commands/l2")["status"] == "failed" and "no slot 'budget'" in store.get("commands/l2")["error"]
    assert store.get("commands/l3")["status"] == "failed" and "no ledger action" in store.get("commands/l3")["error"]
    # the session's tool offers get, assume and spec only: no waive, tick or approve
    import inspect

    from agent_bridge import inbox
    src = inspect.getsource(inbox)
    assert "ledger.owner(" not in src and 'raise ValueError("op is get, assume or spec")' in src


# -- the Build move: gates 1 and 2 -----------------------------------------------------------------------------------

def build(ib, pid):
    return ib.plan_version(pid, "", "to Build", phase="build", order="Move the plan to Build.")


def test_the_build_move_is_refused_with_an_open_slot(kb):
    store, ib, pid = start()
    ledger.spec_set(store, pid, "Late list", "Lists every invoice later than 30 days, newest first.", PARTS)
    ledger.owner(store, pid, "approve_spec", feature="Late list", words="Approve")
    with pytest.raises(ValueError, match="Build is locked .* gate 1, slots not closed or waived by the owner: goal .open., "
                                         "done_means .open., limits .open., out_of_scope .open., edge_cases .open., walls .open."):
        build(ib, pid)
    close_all(store, pid, but=("walls",))
    with pytest.raises(ValueError, match="gate 1, slots not closed or waived by the owner: walls .open."):
        build(ib, pid)
    ledger.assume(store, pid, "walls", "none")  # an assumption does not open the gate
    with pytest.raises(ValueError, match="walls .assumed, not ticked."):
        build(ib, pid)
    assert store.get(f"plans/{pid}")["phase"] == "explore" and store.get(f"plans/{pid}")["current"] == 1
    ledger.owner(store, pid, "tick", slot="walls", words="ok")
    assert build(ib, pid) == 2 and store.get(f"plans/{pid}")["phase"] == "build"


def test_the_build_move_is_refused_with_a_spec_line_not_approved():
    store, ib, pid = start()
    close_all(store, pid)
    with pytest.raises(ValueError, match="gate 2, features with no spec line: Late list"):
        build(ib, pid)
    ledger.spec_set(store, pid, "late list", "Lists every invoice later than 30 days, newest first.", PARTS)
    with pytest.raises(ValueError, match="gate 2, spec lines the owner has not approved: Late list"):
        build(ib, pid)
    ledger.owner(store, pid, "approve_spec", feature="Late list", words="Approve")
    ledger.spec_set(store, pid, "Late list", "Lists every invoice later than 60 days.", PARTS)  # a changed line: asked again
    with pytest.raises(ValueError, match="spec lines the owner has not approved: Late list"):
        build(ib, pid)
    with pytest.raises(ValueError, match="no feature 'Ghost'"):
        ledger.spec_set(store, pid, "Ghost", "x", PARTS)
    assert store.get(f"plans/{pid}")["phase"] == "explore"
    ledger.owner(store, pid, "approve_spec", feature="Late list", words="Approve")
    assert build(ib, pid) == 2


def test_the_owners_phase_button_is_refused_too_and_other_phases_are_not_locked(tmp_path, monkeypatch):
    from test_runs import cmd, setup
    store, runs, work = setup(tmp_path, monkeypatch)
    ib = Inbox(store, "PC", [], "s1", str(work))
    pid = ib.plan_start("p", parts=PARTS)
    cmd(store, "ph1", action="phase", planId=pid, phase="build", ownerText="Move the plan to phase Build.", phaseOrder=True)
    runs.step()
    assert store.get("commands/ph1")["status"] == "failed" and "Build is locked by the idea ledger" in store.get("commands/ph1")["error"]
    assert store.get(f"plans/{pid}")["phase"] == "explore"
    assert ib.plan_version(pid, "", "x", phase="verify", order="go to Verify") == 2  # only Build is locked
    with pytest.raises(ValueError, match="Build is locked"):
        ib.plan_version(pid, "", "x", phase="build", order="back to Build")


def test_a_plan_with_no_ledger_is_never_locked(monkeypatch):
    monkeypatch.setattr(ledger, "LEDGER_ON", False)
    store, ib, pid = start()
    assert store.get(f"planLedgers/{pid}") is None and build(ib, pid) == 2
    assert ledger.view(store, pid) == {"plan": pid, "ledger": None}


# -- s7: the page's presses ------------------------------------------------------------------------------------------

def test_the_pages_waive_tick_and_approve_each_change_the_store_and_build_passes_after_the_last(tmp_path, monkeypatch):
    """Plan 744e27b6 s7's check: "a press of Waive, Tick and Approve each changes the store through the ledger command,
    and the Build move passes after the last one." The commands are the ones the page writes (web/src/data.ts sendLedger
    and sendPhaseOrder), field for field."""
    from test_runs import cmd, setup
    store, runs, work = setup(tmp_path, monkeypatch)
    ib = Inbox(store, "PC", [], "s1", str(work))
    pid = ib.plan_start("p", parts=PARTS)
    ids = ib.post_batch([q(s) for s in ("goal", "done_means", "limits", "edge_cases")])
    for i in ids:
        owner_answers(store, i, "A")
        ib.take_answer(i)
    ledger.assume(store, pid, "walls", "No wall beyond the global rules")
    ledger.spec_set(store, pid, "Late list", "Lists every invoice later than 30 days, newest first.", PARTS)

    def press(cid, op, slot_="", feature=""):
        cmd(store, cid, action="ledger", planId=pid, op=op, slot=slot_, feature=feature,
            ownerText={"waive": "Waive", "tick": "Tick", "reopen": "Ask again", "approve_spec": "Approve"}[op])
        runs.step()
        assert f"commands/{cid}" not in store.docs, store.get(f"commands/{cid}")

    def move(cid):
        cmd(store, cid, action="phase", planId=pid, phase="build", ownerText="Move the plan to phase Build.", phaseOrder=True)
        runs.step()
        return store.get(f"commands/{cid}")

    refused = move("m1")
    assert refused["status"] == "failed" and "gate 1" in refused["error"] and store.get(f"plans/{pid}")["phase"] == "explore"
    press("w1", "waive", "out_of_scope")
    assert slot(store, pid, "out_of_scope")["state"] == "waived" and slot(store, pid, "out_of_scope")["waived"]["words"] == "Waive"
    press("t1", "tick", "walls")
    assert slot(store, pid, "walls")["ticked"]["words"] == "Tick" and ledger.counts(store.get(f"planLedgers/{pid}"))["open"] == 0
    refused = move("m2")
    assert refused["status"] == "failed" and "gate 1" not in refused["error"] and "gate 2" in refused["error"]
    press("a1", "approve_spec", feature="Late list")
    assert store.get(f"planLedgers/{pid}")["spec"]["late list"]["approved"]["words"] == "Approve"
    assert move("m3") is None and store.get(f"plans/{pid}")["phase"] == "build"  # the command went: the move passed
    # Ask again on a closed slot opens it, and the ledger says Build would be locked again
    press("r1", "reopen", "goal")
    assert slot(store, pid, "goal")["state"] == "open" and slot(store, pid, "goal")["history"][0]["words"] == "A"
    assert ledger.view(store, pid, PARTS)["buildLocked"] == ["gate 1, slots not closed or waived by the owner: goal (open)"]


def test_ask_again_on_an_assumption_that_waits_opens_the_slot_and_keeps_the_assumption_in_its_history():
    """The owner, 2026-12-07 (review adc1607a, s7): "add ask again": the page offers it on an assumed slot not ticked."""
    store, ib, pid = start()
    ledger.assume(store, pid, "walls", "No wall beyond the global rules")
    assert ledger.owner(store, pid, "reopen", slot="walls", words="Ask again") == "slot walls: reopen"
    s = slot(store, pid, "walls")
    assert s["state"] == "open" and "assumed" not in s and s["history"][0]["assumed"] == "No wall beyond the global rules"
    assert ib.post("question", "Walls?", "pick", OPTS, 0, extra={"slot": "walls"})  # open again: it may be asked
