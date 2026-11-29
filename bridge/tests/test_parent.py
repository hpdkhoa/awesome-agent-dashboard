"""A review's answers update that review (the owner, 2026-11-29: "use a parent id to control and resend only parent"),
and a bare ok / approved / cancel on a review only changes its status ("must not treat as LLM call")."""
import pytest

from agent_bridge import coordinator as co
from agent_bridge.deliver import deliver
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
