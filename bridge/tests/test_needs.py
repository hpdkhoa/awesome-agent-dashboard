"""Needs per step and Run selected (the owner, 2026-11-30: "I want to run multiple steps and those step no need previous
receipts"; picks "A: Needs list per step", "Tick steps, Run selected", "Stop only what needs it", "Block only what
needs it")."""
import pytest

from agent_bridge.chain import Chains, step_text
from agent_bridge.inbox import Inbox
from agent_bridge.needs import closure, held_by, needs_of
from test_chain import Push, report
from test_inbox import FakeStore
from test_revise_gate import make, steps_of
from test_stepcheck import REP, ROOT


def plan(store, needs, n=4, picks=None, phase="build"):
    """Steps S1..Sn; needs: {"S1": [], ...}, a step left out is not set."""
    steps = [{"id": f"S{i}", "title": f"step {i}", "does": "", "check": "",
              **({"needs": needs[f"S{i}"]} if f"S{i}" in needs else {})} for i in range(1, n + 1)]
    store.put_many({
        "plans/p1": {"id": "p1", "title": "T", "machine": "PC", "sessionId": "s1", "cwd": "K:/w", "current": 2, "phase": phase},
        "planVersions/p1_v2": {"parts": {"steps": steps}},
        "planPicks/p1": {"planId": "p1", "maxTogether": 2, "steps": {}, **(picks or {})}})


def press(store, ch, *only, cid="b1"):
    store.put_many({f"commands/{cid}": {"id": cid, "action": "run_selected", "planId": "p1", "only": list(only)}})
    ch.start(store.get(f"commands/{cid}"))
    return store.get("planChains/p1")


def finish(store, ch, sid, rep="done", status="done"):
    run = store.get("planChains/p1")["running"][sid]
    report(store, sid, rep)
    store.update(f"commands/{run}", {"status": status})
    ch.after({"planId": "p1"})
    return store.get("planChains/p1")


def runs(store):
    return sorted(d["stepId"] for p, d in store.docs.items() if p.startswith("commands/") and d.get("stepId"))


def test_the_list_the_owners_row_and_not_set():
    steps = [{"id": "a"}, {"id": "b", "needs": []}, {"id": "c", "needs": ["a"]}, {"id": "d", "needs": ["c", "gone", "d"]}]
    n = needs_of(steps)
    assert n == {"a": None, "b": [], "c": ["a"], "d": ["c"]}
    assert closure(n, "d") == {"a", "c"} and closure(n, "b") == set()
    assert held_by(n, "b", ["a"]) == [] and held_by(n, "d", ["a", "b"]) == ["a"]
    own = needs_of(steps, {"steps": {"b": {"needs": ["a"]}, "c": {"needs": "earlier"}, "d": {"needs": None}}})
    assert own == {"a": None, "b": ["a"], "c": None, "d": ["c"]}
    assert closure(own, "c") == {"a", "b"}  # not set: every step before it
    assert held_by(own, "c", ["d"]) == ["d"]  # not set: held by any, as before


def test_ticked_steps_with_no_needs_start_together_with_no_receipt_before():
    store = FakeStore()
    plan(store, {"S2": [], "S4": []})
    ch = Chains(store, "PC", Push())
    c = press(store, ch, "S2", "S4")
    assert sorted(c["running"]) == ["S2", "S4"]  # S1 and S3 are not done
    for sid in ("S2", "S4"):
        r = store.get(f"commands/{c['running'][sid]}")
        assert r["side"] is True and r["fresh"] == "always" and "It needs no earlier step done." in r["prompt"]
    finish(store, ch, "S2")
    c = finish(store, ch, "S4")
    assert c["state"] == "done" and c["reason"] == "2 of 2 selected steps done" and runs(store) == ["S2", "S4"]


def test_a_ticked_step_waits_for_the_step_it_needs_and_its_receipt():
    store = FakeStore()
    plan(store, {"S1": [], "S2": [], "S3": ["S1"]})
    ch = Chains(store, "PC", Push())
    c = press(store, ch, "S1", "S3")
    assert list(c["running"]) == ["S1"]
    c = finish(store, ch, "S1", "checking")
    assert list(c["running"]) == ["S1"] and c["state"] == "on"  # the receipt is waited for, by S3 only
    report(store, "S1", "done")
    ch.after({"planId": "p1"})
    assert list(store.get("planChains/p1")["running"]) == ["S3"]


def test_a_step_waiting_for_its_receipt_holds_no_place():
    store = FakeStore()
    plan(store, {"S1": [], "S2": [], "S3": []}, picks={"maxTogether": 1})
    ch = Chains(store, "PC", Push())
    assert list(press(store, ch, "S1", "S2", "S3")["running"]) == ["S1"]
    c = finish(store, ch, "S1", "checking")
    assert sorted(c["running"]) == ["S1", "S2"]
    c = finish(store, ch, "S2", "checking")
    assert sorted(c["running"]) == ["S1", "S2", "S3"]
    report(store, "S1", "failed")  # its check failed later
    ch.after({"planId": "p1"})
    report(store, "S2", "done")
    c = finish(store, ch, "S3")
    assert c["state"] == "stopped" and "step S1" in c["reason"]


def test_a_fail_holds_only_the_steps_that_need_it():
    store, push = FakeStore(), Push()
    plan(store, {"S1": [], "S2": ["S1"], "S3": ["S2"], "S4": []}, picks={"maxTogether": 1})
    ch = Chains(store, "PC", push)
    press(store, ch, "S1", "S2", "S3", "S4")
    c = finish(store, ch, "S1", "failed")
    assert list(c["running"]) == ["S4"] and c["held"] == ["S2", "S3"] and "reported it failed" in c["failing"]
    c = finish(store, ch, "S4")
    assert c["state"] == "stopped" and "not started: S2 (needs S1), S3 (needs S1)" in c["reason"] and c["stepId"] == "S1"
    assert push.sent[-1][0] == "Run selected stopped: T" and runs(store) == ["S1", "S4"]


def test_run_all_goes_on_past_a_fail_only_for_steps_with_a_list_that_do_not_need_it():
    store = FakeStore()
    plan(store, {"S3": ["S1"], "S4": []})
    store.put_many({"planChains/p1": {"planId": "p1", "machine": "PC", "state": "on"}})
    ch = Chains(store, "PC", Push())
    ch.resume()
    c = finish(store, ch, "S1", "failed")
    assert list(c["running"]) == ["S4"] and "side" not in store.get(f"commands/{c['running']['S4']}")
    c = finish(store, ch, "S4")
    assert c["state"] == "stopped" and runs(store) == ["S1", "S4"]  # S2 (not set) and S3 (needs S1) held


def test_run_all_keeps_its_order():
    """Not picked: "Run all picks them"; a step with no needs does not jump ahead in Run all."""
    store = FakeStore()
    plan(store, {"S2": [], "S3": [], "S4": []})
    store.put_many({"planChains/p1": {"planId": "p1", "machine": "PC", "state": "on"}})
    ch = Chains(store, "PC", Push())
    ch.resume()
    assert list(store.get("planChains/p1")["running"]) == ["S1"]


def test_a_need_not_done_and_not_ticked_is_named():
    store = FakeStore()
    plan(store, {"S3": ["S1"]})
    c = press(store, Chains(store, "PC", Push()), "S3", "S4")
    assert c["state"] == "stopped" and not runs(store)
    assert c["reason"] == "not started: S3 (needs S1), S4 (needs S1, S2, S3)"


def test_heavy_runs_alone_and_max_at_once_holds():
    store = FakeStore()
    plan(store, {f"S{i}": [] for i in (1, 2, 3, 4)}, picks={"steps": {"S2": {"heavy": True}}})
    ch = Chains(store, "PC", Push())
    assert list(press(store, ch, "S1", "S2", "S3", "S4")["running"]) == ["S1"]
    assert list(finish(store, ch, "S1")["running"]) == ["S2"]
    assert sorted(finish(store, ch, "S2")["running"]) == ["S3", "S4"]


def test_a_run_by_hand_is_followed_and_a_second_press_is_refused():
    store = FakeStore()
    plan(store, {"S1": [], "S2": []})
    store.put_many({"commands/h": {"id": "h", "action": "message", "planId": "p1", "stepId": "S1", "status": "running"}})
    ch = Chains(store, "PC", Push())
    c = press(store, ch, "S1", "S2")
    assert c["running"]["S1"] == "h" and store.get("commands/h")["chain"] is True and len(runs(store)) == 2
    press(store, ch, "S2", cid="b2")
    assert store.get("commands/b2")["error"] == "Run selected is already going."
    plan(store, {}, phase="explore")
    store.put_many({"planChains/p1": {}})
    assert "Explore" in press(store, ch, "S1", cid="b3")["reason"]
    store.put_many({"planChains/p1": {}})
    press(store, ch, cid="b4")
    assert store.get("commands/b4")["status"] == "failed"


def test_step_text_says_the_needs_only_when_set():
    st = {"id": "s3", "title": "x"}
    assert step_text(st) == "Work on step s3: x. Report it with step_update."
    assert step_text(st, "", []) == "Work on step s3: x. It needs no earlier step done. Report it with step_update."
    assert step_text(st, " H.", ["s1", "s2"]) == "Work on step s3: x. It needs: s1, s2. Report it with step_update. H."


def test_a_proposed_list_is_kept_and_a_wrong_one_refused():
    store, ib, pid = make()
    ib.plan_version(pid, "", "n", patch={"steps": {"s1": {"needs": []}, "s3": {"needs": ["s1"]}}})
    st = steps_of(store, pid)
    assert st["s1"]["needs"] == [] and "needs" not in st["s2"] and st["s3"]["needs"] == ["s1"]
    assert all(s["v"] == 1 for s in st.values())  # not the step's text
    ib.plan_version(pid, "", "n", patch={"steps": {"s3": {"needs": None}}})
    assert "needs" not in steps_of(store, pid)["s3"]
    for bad, why in (({"s2": {"needs": ["s9"]}}, "name other steps"), ({"s2": {"needs": ["s2"]}}, "name other steps"),
                     ({"s1": {"needs": ["s2"]}, "s2": {"needs": ["s1"]}}, "through another")):
        with pytest.raises(ValueError, match=why):
            ib.plan_version(pid, "", "n", patch={"steps": bad})


def test_a_due_revise_blocks_only_a_step_that_needs_it():
    store, ib, pid = make()
    ib.plan_version(pid, "", "n", patch={"steps": {"s2": {"needs": ["s1"]}, "s3": {"needs": []}}})
    ib.step_update(pid, "s1", "now", "go")
    ib.step_update(pid, "s1", "failed", "no", report=REP)
    ib.step_update(pid, "s3", "now", "go")  # needs none
    with pytest.raises(ValueError, match="Post the revise for s1"):
        ib.step_update(pid, "s2", "now", "go")
    store.put_many({f"planPicks/{pid}": {"steps": {"s2": {"needs": []}, "s3": {"needs": "earlier"}}}})  # the owner's row wins
    ib.step_update(pid, "s2", "now", "go")
    with pytest.raises(ValueError, match="Post the revise for s1"):
        ib.step_update(pid, "s3", "now", "go")


def test_a_question_joins_the_step_of_its_own_run():
    """Several steps run at once: the plan's one activeStep may be another run's step."""
    store, ib, pid = make()
    store.update(f"plans/{pid}", {"activeStep": "s1"})
    store.put_many({"commands/r3": {"id": "r3", "action": "message", "sessionId": "side", "planId": pid, "stepId": "s3",
                                    "status": "running", "startedAt": "2026"}})
    side = Inbox(store, "PC", [("t", ROOT)], "side", ROOT)
    opts = [{"label": "A", "differs": "d", "example": {"type": "text", "draft": "d"}}]
    q = store.get(f"inbox/{side.post('question', 'Q', 't', opts, 0)}")
    assert (q["planId"], q["stepId"]) == (pid, "s3")
    q = store.get(f"inbox/{ib.post('question', 'Q', 't', opts, 0)}")
    assert q["stepId"] == "s1"


def test_an_optional_step_the_owner_ticked_holds_no_step():
    """The owner, 2026-12-03 (plan b903c5db): "thêm optional tick cho steps để ghi nhớ và tôi duyệt step nào optional
    step nào không"; pick "Tick trên thẻ bước, chủ duyệt"."""
    steps = [{"id": "a"}, {"id": "b", "optional": True}, {"id": "c", "needs": ["a", "b"]}, {"id": "d"}]
    n = needs_of(steps)  # proposed only: nothing changes until the owner ticks
    assert n == {"a": None, "b": None, "c": ["a", "b"], "d": None} and n.optional == frozenset()
    t = needs_of(steps, {"steps": {"b": {"optional": True}}})
    assert t == {"a": None, "b": None, "c": ["a"], "d": None} and t.optional == {"b"}
    assert closure(t, "d") == {"a", "c"}  # not set: every step before it, the optional one left out
    assert held_by(t, "d", ["b"]) == [] and held_by(t, "c", ["b"]) == [] and held_by(t, "d", ["a"]) == ["a"]
    off = needs_of(steps, {"steps": {"b": {"optional": False}}})  # the owner unticked the proposal
    assert off["c"] == ["a", "b"] and held_by(off, "d", ["b"]) == ["b"]


def test_run_all_goes_on_past_a_failed_optional_step():
    store = FakeStore()
    plan(store, {}, picks={"steps": {"S1": {"optional": True}}})
    store.put_many({"planChains/p1": {"planId": "p1", "machine": "PC", "state": "on"}})
    ch = Chains(store, "PC", Push())
    ch.resume()
    c = finish(store, ch, "S1", "failed")
    assert list(c["running"]) == ["S2"]  # S1 is optional: its fail holds no step


def test_a_proposed_optional_is_kept():
    store, ib, pid = make()
    ib.plan_version(pid, "", "n", patch={"steps": {"s2": {"optional": True}}})
    st = steps_of(store, pid)
    assert st["s2"]["optional"] is True and "optional" not in st["s1"] and st["s2"]["v"] == 1
