"""A review's answers update that review (the owner, 2026-11-29: "use a parent id to control and resend only parent"),
and a bare ok / approved / cancel on a review only changes its status ("must not treat as LLM call")."""
import pytest

from agent_bridge import coordinator as co
from agent_bridge.deliver import deliver, settle_cancels
from agent_bridge.inbox import review_verdict
from test_inbox import FakeStore, make, owner_answers

OPTS = [{"label": "A", "differs": "d"}, {"label": "B", "differs": "d"}]


def cards(store):
    return store.where("inbox", "kind", "result")


def runs(store):
    return store.where("commands", "action", "message")


def start(store):
    (c,) = [c for c in runs(store) if c["status"] == "new"]
    store.update(f"commands/{c['id']}", {"status": "running", "startedAt": "2026-11-29T00:00:00+00:00"})
    return c


@pytest.mark.parametrize("place", [{}, {"plan_id": "P", "step_id": "S1"}])
def test_the_run_of_a_reviews_answers_updates_only_the_parent(place):
    store = FakeStore()
    rid, _ = make(store).result("r", "done", **place)
    _, qs = co.ask(make(store), "First?", "First", OPTS, 0, route="scope", review=rid,
                   more_questions=[{"question": "Second?", "title": "Second", "options": OPTS, "route": "scope"}])
    owner_answers(store, qs[0], "A")
    assert deliver(store, "PC", "claude") == []  # held until the last answer
    owner_answers(store, qs[1], "B")
    deliver(store, "PC", "claude")
    c = start(store)
    assert c["parentIds"] == [rid] and c["prompt"].count("Parent review:") == 1 and f'edit_of="{rid}"' in c["prompt"]
    ib = make(store)  # the resumed session: a new process
    assert ib.result("r2", "done 2") == (rid, 2) and ib.result("r3", "done 3") == (rid, 3)
    (card,) = cards(store)
    assert card["planId"] == "P" and card["stepId"] == "S1" if place else not card.get("planId")


def test_new_work_gets_its_own_card_and_several_parents_need_a_name():
    store = FakeStore()
    ib = make(store)
    a, _ = ib.result("a", "x")
    b, _ = ib.result("b", "x")
    owner_answers(store, a, "Reviewed, see note", "change the title")
    owner_answers(store, b, "Reviewed, see note", "change the end")
    deliver(store, "PC", "claude")
    assert start(store)["parentIds"] in ([a, b], [b, a])
    with pytest.raises(ValueError, match="several reviews"):
        ib.result("which", "x")
    assert len(cards(store)) == 2
    assert ib.result("b2", "x", edit_of=b) == (b, 2)
    n, v = ib.result("other", "x", new=True)
    assert n not in (a, b) and v == 1
    with pytest.raises(ValueError):
        ib.result("x", "x", edit_of=b, new=True)


def test_a_live_answer_updates_the_parent_too():
    store = FakeStore()
    ib = make(store)
    rid, _ = ib.result("r", "x")
    _, (q,) = co.ask(ib, "Q?", "Q", OPTS, 0, route="scope", review=rid)
    owner_answers(store, q, "A")
    assert any(f'edit_of="{rid}"' in t for t in ib.other_replies())
    assert ib.result("r2", "x") == (rid, 2)


def test_a_named_step_keeps_its_own_card():
    store = FakeStore()
    ib = make(store)
    a, _ = ib.result("a", "x", plan_id="P", step_id="S1")
    b, _ = ib.result("b", "x", plan_id="P", step_id="S2")
    owner_answers(store, a, "Reviewed, see note", "change it")
    deliver(store, "PC", "claude")
    start(store)
    assert ib.result("b2", "x", plan_id="P", step_id="S2") == (b, 2)


def test_an_answer_on_a_steps_plain_question_updates_the_steps_card():
    store = FakeStore()
    ib = make(store)
    rid, _ = ib.result("a", "x", plan_id="P", step_id="S1")
    q = ib.post("question", "Q", "Q?", [{**o, "example": {"type": "text", "draft": "d"}} for o in OPTS], 0, extra={"planId": "P", "stepId": "S1"})
    owner_answers(store, q, "A")
    deliver(store, "PC", "claude")
    start(store)
    assert ib.result("a2", "x") == (rid, 2)


@pytest.mark.parametrize("choice,text,want", [
    ("Reviewed, see note", "ok", "done"), ("", "OK.", "done"), ("Reviewed, see note", "approved", "done"),
    ("Approve", "", "done"), ("Reviewed, see note", "Cancel", "failed"), ("", "cancelled", "failed"),
    ("Reviewed, see note", "ok commit and push", ""), ("Reviewed, see note", "cancel the second part", ""),
    ("Approve", "but fix the title", ""), ("", "", "")])
def test_the_bare_word_is_status_only(choice, text, want):
    store = FakeStore()
    ib = make(store)
    rid, _ = ib.result("r", "x")
    owner_answers(store, rid, choice, text)
    assert review_verdict(store.get(f"inbox/{rid}")) == want
    if want:
        assert ib.other_replies() == []  # nor does a live session get it
    deliver(store, "PC", "claude")
    item = store.get(f"inbox/{rid}")
    assert (item.get("verdict") or "") == want
    if want:
        assert item["status"] == "closed" and runs(store) == []
        ib.result("r2", "x", edit_of=rid)  # an edit opens it again; the verdict stays in the version
        item = store.get(f"inbox/{rid}")
        assert item["verdict"] is None and item["status"] == "open" and item["versions"][-1]["verdict"] == want


def test_the_bare_word_applies_while_questions_wait_and_never_answers_them():
    store = FakeStore()
    ib = make(store)
    rid, _ = ib.result("r", "x")
    _, (q,) = co.ask(ib, "Q?", "Q", OPTS, 0, route="scope", review=rid)
    owner_answers(store, rid, "Reviewed, see note", "ok")
    deliver(store, "PC", "claude")
    assert store.get(f"inbox/{rid}")["verdict"] == "done" and store.get(f"inbox/{q}")["status"] == "open"
    owner_answers(store, q, "ok")  # a question is never a review: its answer still goes
    deliver(store, "PC", "claude")
    assert len(runs(store)) == 1 and runs(store)[0]["parentIds"] == [rid]


def test_a_follow_up_question_joins_the_parent_by_itself():
    store = FakeStore()
    ib = make(store)
    rid, _ = ib.result("r", "x")
    owner_answers(store, rid, "Reviewed, see note", "change it")
    deliver(store, "PC", "claude")
    start(store)
    _, (q,) = co.ask(ib, "Q?", "Follow up", OPTS, 0, route="scope")
    _, batch = co.ask(ib, "Q?", "Second one", OPTS, 0, route="scope",
                      more_questions=[{"question": "Third?", "title": "Third", "options": OPTS, "route": "scope"}])
    assert all(store.get(f"inbox/{i}")["reviewId"] == rid for i in (q, *batch))
    _, (own,) = co.ask(ib, "Q?", "Apart", OPTS, 0, route="scope", review="none")
    assert "reviewId" not in store.get(f"inbox/{own}")


def test_no_parent_or_a_closed_one_leaves_the_question_alone_and_several_need_a_name():
    store = FakeStore()
    ib = make(store)
    _, (q,) = co.ask(ib, "Q?", "Alone", OPTS, 0, route="scope")
    assert "reviewId" not in store.get(f"inbox/{q}")
    a, _ = ib.result("a", "x")
    b, _ = ib.result("b", "x")
    ib.parents = [a, b]
    with pytest.raises(ValueError, match="several reviews"):
        co.ask(ib, "Q?", "Which", OPTS, 0, route="scope")
    store.update(f"inbox/{a}", {"verdict": "done", "status": "closed"})
    _, (q2,) = co.ask(ib, "Q?", "Left", OPTS, 0, route="scope")
    assert store.get(f"inbox/{q2}")["reviewId"] == b


def step_card(report=True):
    import test_revise_gate as g
    store, ib, pid = g.make()
    if report:
        ib.step_update(pid, "s1", "done", "built", report=g.REP)
    else:
        ib.step_update(pid, "s1", "now", "working")
        ib.result("part", "half of it", plan_id=pid, step_id="s1")
    (card,) = cards(store)
    return store, pid, card["id"]


def run_gate_commands(store):
    from types import SimpleNamespace

    from agent_bridge.runs import Runs
    moved = []
    fake = SimpleNamespace(store=store, machine="PC", push=None, chains=SimpleNamespace(after=moved.append))
    for c in store.where("commands", "action", "step_gate"):
        Runs._step_gate(fake, c)
    return moved


@pytest.mark.parametrize("state", ["checking", "done"])
def test_cancel_on_a_full_step_review_fails_the_step_and_starts_no_run(state):
    store, pid, rid = step_card()
    store.update(f"planSteps/{pid}_s1", {"state": state})
    owner_answers(store, rid, "Reviewed, see note", "cancel")
    deliver(store, "PC", "claude")
    moved = run_gate_commands(store)
    step = store.get(f"planSteps/{pid}_s1")
    assert step["state"] == "failed" and step["versions"][-1]["by"] == "owner"
    assert store.get(f"inbox/{rid}")["verdict"] == "failed" and moved == [{"planId": pid}]
    assert not [i for i in store.where("inbox", "planId", pid) if i.get("stepGate") and i["status"] == "open"]
    assert runs(store) == [] and store.where("commands", "action", "step_gate") == []


def test_cancel_on_a_partial_review_or_a_working_step_fails_only_the_review():
    store, pid, rid = step_card(report=False)
    owner_answers(store, rid, "Reviewed, see note", "cancel")
    deliver(store, "PC", "claude")
    assert store.where("commands", "action", "step_gate") == []
    assert store.get(f"inbox/{rid}")["verdict"] == "failed" and store.get(f"planSteps/{pid}_s1")["state"] == "now"


@pytest.mark.parametrize("stale", [False, True])
def test_cancel_closes_the_reviews_questions_answered_or_not(stale):
    # the owner, 2026-11-29: "Use B" (close with the review; nothing more to answer, no run)
    store = FakeStore()
    ib = make(store)
    rid, _ = ib.result("r", "x")
    other, _ = ib.result("other", "x")
    _, (q1,) = co.ask(ib, "Q?", "One", OPTS, 0, route="scope", review=rid)
    _, (q2,) = co.ask(ib, "Q?", "Two", OPTS, 0, route="scope", review=rid)
    _, (q3,) = co.ask(ib, "Q?", "Three", OPTS, 0, route="scope", review=other)
    owner_answers(store, q1, "A")
    owner_answers(store, rid, "Reviewed, see note", "cancel")
    assert ib.take_answer(q1) is None  # nor does a live session take it
    rows = [dict(d) for p, d in store.docs.items() if p.startswith("inbox/")] if stale else None
    deliver(store, "PC", "claude", rows)
    for q in (q1, q2):
        assert store.get(f"inbox/{q}")["status"] == "closed" and store.get(f"inbox/{q}")["closedWhy"]
    assert store.get(f"inbox/{q1}")["answer"]["choice"] == "A"  # what the owner wrote stays
    assert store.get(f"inbox/{q3}")["status"] == "open" and runs(store) == []
    deliver(store, "PC", "claude", rows)  # old rows once more: still nothing
    owner_answers(store, q2, "B")  # answered on the page just as it closed
    deliver(store, "PC", "claude")
    assert store.get(f"inbox/{q2}")["status"] == "closed" and runs(store) == []


def test_every_question_answered_and_cancelled_together_starts_no_run():
    store = FakeStore()
    ib = make(store)
    rid, _ = ib.result("r", "x")
    _, (q,) = co.ask(ib, "Q?", "One", OPTS, 0, route="scope", review=rid)
    store.docs = dict(reversed(list(store.docs.items())))  # the question's row comes before its review's
    owner_answers(store, q, "A")
    owner_answers(store, rid, "", "cancel")
    deliver(store, "PC", "claude")
    assert runs(store) == [] and store.get(f"inbox/{q}")["status"] == "closed"


def test_the_cancel_button_on_a_held_note_rejects_the_review():
    # the owner, 2026-11-29: the "Cancel" button "which does as reject the review message" (web data.ts cancelHeld)
    store = FakeStore()
    ib = make(store)
    rid, _ = ib.result("r", "x")
    _, (q,) = co.ask(ib, "Q?", "One", OPTS, 0, route="scope", review=rid)
    owner_answers(store, rid, "Reviewed, see note", "change the title")
    assert deliver(store, "PC", "claude") == [] and runs(store) == []  # held
    store.update(f"inbox/{rid}", {"status": "answered", "sendNow": False, "error": None,
                                  "answer": {"choice": "", "text": "cancel", "at": "3", "note": "change the title"}})
    deliver(store, "PC", "claude")
    item = store.get(f"inbox/{rid}")
    assert item["status"] == "closed" and item["verdict"] == "failed" and item["answer"]["note"] == "change the title"
    assert store.get(f"inbox/{q}")["status"] == "closed" and runs(store) == [] and ib.other_replies() == []


def test_the_loop_settles_a_cancel_at_once_and_only_once():
    # the owner, 2026-11-29: "the status is not changed and the message is not became old" (54 s before)
    store, pid, rid = step_card()
    other, _ = make(store).result("other", "x")
    owner_answers(store, other, "Reviewed, see note", "change it")
    owner_answers(store, rid, "", "cancel")
    rows = [dict(d) for p, d in store.docs.items() if p.startswith("inbox/")]
    assert settle_cancels(store, "other PC", rows) == []
    assert len(settle_cancels(store, "PC", rows)) == 2 and settle_cancels(store, "PC", rows) == []  # stale rows: once
    assert store.get(f"inbox/{rid}")["verdict"] == "failed" and len(store.where("commands", "action", "step_gate")) == 1
    assert store.get(f"inbox/{other}")["status"] == "answered" and runs(store) == []


def run_now(store, sid="s1", started="2026-11-29T00:00:00+00:00", **step):
    store.put_many({"commands/c1": {"id": "c1", "action": "message", "status": "running", "sessionId": sid,
                                    "startedAt": started, **step}})


def test_a_question_in_the_turn_that_posted_a_card_sits_inside_it():
    # the owner, 2026-12-02: "có làm luôn cách đã đề xuất" (s107: a step failed card, then its question apart)
    store = FakeStore()
    ib = make(store)
    run_now(store)
    rid, _ = ib.result("Step failed: s107", "1/3")
    _, (q,) = co.ask(ib, "Q?", "s107: 1/3", OPTS, 0, route="scope")
    assert store.get(f"inbox/{q}")["reviewId"] == rid
    _, (own,) = co.ask(ib, "Q?", "Apart", OPTS, 0, route="scope", review="none")
    assert "reviewId" not in store.get(f"inbox/{own}")
    store.update(f"inbox/{rid}", {"verdict": "done", "status": "closed"})
    _, (late,) = co.ask(ib, "Q?", "After the verdict", OPTS, 0, route="scope")
    assert "reviewId" not in store.get(f"inbox/{late}")


def test_a_later_turn_of_a_step_run_finds_its_own_card():
    import test_revise_gate as g
    store, ib, pid = g.make()
    run_now(store, planId=pid, stepId="s1")
    ib.step_update(pid, "s1", "now", "working")
    rid, _ = ib.result("part", "half of it", plan_id=pid, step_id="s1")
    store.update("commands/c1", {"startedAt": "2999-01-01T00:00:00+00:00"})  # a later turn of the same run
    shown = [{**o, "example": {"type": "text", "draft": "d"}} for o in OPTS]
    _, (q,) = co.ask(ib, "Q?", "Which", shown, 0, route="scope")
    assert store.get(f"inbox/{q}")["reviewId"] == rid


def test_two_cards_in_one_turn_need_a_name_and_no_run_leaves_it_alone():
    store = FakeStore()
    ib = make(store)
    a, _ = ib.result("a", "x", new=True)
    _, (q,) = co.ask(ib, "Q?", "No run", OPTS, 0, route="scope")
    assert "reviewId" not in store.get(f"inbox/{q}")
    run_now(store)
    b, _ = ib.result("b", "x", new=True)
    c, _ = ib.result("c", "x", new=True)
    with pytest.raises(ValueError, match="several open result cards"):
        co.ask(ib, "Q?", "Which", OPTS, 0, route="scope")
    _, (q2,) = co.ask(ib, "Q?", "Named", OPTS, 0, route="scope", review=c)
    assert store.get(f"inbox/{q2}")["reviewId"] == c
