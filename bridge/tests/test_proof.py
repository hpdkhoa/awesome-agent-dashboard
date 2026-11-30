"""The useful check (the owner, 2026-12-01: "how to make the check be more useful?", "implement all as suggested order"):
lost checks asked again, proof lines, more evidence, findings back to the run, one question with the open line, the score."""
import json

import pytest

from agent_bridge import checkscore, proof
from agent_bridge.chain import Chains, step_text
from agent_bridge.evidence import Evidence
from agent_bridge.inbox import Inbox
from agent_bridge.runs import Runs
from agent_bridge.stepcheck import StepChecks, run_command
from agent_bridge.stepgate import CHECKED, NOT_DONE, act
from test_chain import plan as chain_plan
from test_evidence import PNG
from test_inbox import FakeStore
from test_revise_gate import PARTS, answer, gates
from test_stepcheck import REP, ROOT, fake

PROOF = [{"line": "all tests pass", "by": "command", "command": "exit 0"}, {"line": "the page shows the list", "by": "picture"},
         {"line": "the owner likes it", "by": "owner"}]


class R:
    machine, push, chains = "PC", None, None


def make(tmp_path, lines=PROOF, tick=True):
    store = FakeStore()
    R.store = store
    (tmp_path / "a.png").write_bytes(PNG)
    ib = Inbox(store, "PC", [("t", ROOT)], "s1", str(tmp_path))
    steps = [{"id": f"s{i}", "title": f"t{i}", "does": "", "check": f"c{i}", **({"proof": lines} if lines and i == 1 else {})} for i in (1, 2)]
    pid = ib.plan_start("T", parts={**PARTS, "steps": steps})
    store.update(f"plans/{pid}", {"phase": "build"})
    if tick:
        store.put_many({f"planPicks/{pid}": {"planId": pid, "autoTick": True}})
    return store, ib, pid


def done(ib, pid, pics=True):
    ib.step_update(pid, "s1", "done", "built", report=REP, evidence=["a.png"] if pics else None)


def run_check(store, pid, code=0):
    c = next(c for c in store.where("commands", "action", "step_check") if c["status"] == "new")
    StepChecks(store, "PC", [("t", ROOT), ("w", store.get(f"plans/{pid}")["cwd"])], runner=fake(code)).start(c, wait=True)


def llm(store, pid, overall="pass", lines=None, note="n", findings=None):
    c = [c for c in store.where("commands", "action", "evidence") if c["what"] == "check" and c["status"] == "new"][-1]
    store.update(f"commands/{c['id']}", {"status": "done"})
    Evidence(R()).finished(c, "done", json.dumps({"overall": overall, "pictures": [], "note": note, "lines": lines or [], "findings": findings or []}))


def state(store, pid):
    return store.get(f"planSteps/{pid}_s1")["state"]


def sent(store):
    return [c for c in store.where("commands", "action", "message") if c.get("checkFix")]


def test_each_line_goes_to_its_prover_and_only_the_owners_line_is_asked(tmp_path):
    store, ib, pid = make(tmp_path)
    assert store.get(f"planChecks/{pid}_s1")["command"] == "exit 0"  # proposed with the plan
    done(ib, pid)
    assert not store.where("commands", "what", "check")  # the command first
    run_check(store, pid)
    assert state(store, pid) == "checking"
    llm(store, pid, lines=[{"id": "p2", "by": "picture", "verdict": "pass", "why": "list seen"}])
    g = gates(store, pid)
    assert len(g) == 1 and g[0]["stepGate"]["kind"] == "owner" and g[0]["stepGate"]["open"] == ["p3"]
    assert "line 3 of 3 open" in g[0]["title"] and "Line 1: all tests pass · exit 0" in g[0]["text"] and "list seen" in g[0]["text"]
    assert g[0]["files"][0].endswith("a.png")
    answer(store, g[0]["id"], choice=CHECKED)
    act(store, store.get(f"inbox/{g[0]['id']}"), "PC")
    v = store.get(f"planSteps/{pid}_s1")["versions"][-1]
    assert v["state"] == "done" and [x["state"] for x in v["receipt"]["lines"]] == ["pass"] * 3


def test_command_and_picture_lines_make_it_done_with_no_question(tmp_path):
    store, ib, pid = make(tmp_path, PROOF[:2])
    done(ib, pid)
    run_check(store, pid)
    llm(store, pid, lines=[{"id": "p2", "verdict": "pass"}])
    assert state(store, pid) == "done" and not gates(store, pid) and not sent(store)
    r = store.get(f"planSteps/{pid}_s1")["versions"][-1]["receipt"]
    assert r["kind"] == "check" and r["exit"] == 0 and r["marks"] == [] and len(r["lines"]) == 2


def test_only_commands_need_no_llm_and_a_failing_command_still_fails_the_step(tmp_path):
    for code, want in ((0, "done"), (1, "failed")):
        store, ib, pid = make(tmp_path, PROOF[:1])
        done(ib, pid, pics=False)
        run_check(store, pid, code)
        assert state(store, pid) == want and not [c for c in store.where("commands", "what", "check")]


def test_a_line_not_proven_goes_back_to_the_run_twice_then_to_the_owner(tmp_path):
    store, ib, pid = make(tmp_path, PROOF[1:2])
    for n in (1, 2):
        done(ib, pid)
        llm(store, pid, "fail", [{"id": "p1", "verdict": "fail" if n == 1 else "unclear", "why": "no list"}],
            findings=[{"text": "the list is empty", "disposition": "confirmed", "why": "seen"}])
        assert state(store, pid) == "checking" and not gates(store, pid)
        assert len(sent(store)) == n and "no list" in sent(store)[-1]["prompt"] and "the list is empty" in sent(store)[-1]["prompt"]
        assert f"try {n} of 2" in sent(store)[-1]["prompt"] and "stepId" not in sent(store)[-1]
    done(ib, pid)
    llm(store, pid, "unclear", [{"id": "p1", "verdict": "unclear", "why": "no list"}])
    assert len(sent(store)) == 2 and gates(store, pid)[0]["stepGate"]["kind"] == "unclear"
    assert "Line 1 of 1 open (picture): the page shows the list · no list" in gates(store, pid)[0]["text"]


def test_no_picture_for_a_picture_line_goes_back_to_the_run(tmp_path):
    store, ib, pid = make(tmp_path, PROOF[1:2])
    done(ib, pid, pics=False)
    assert "no picture attached" in sent(store)[0]["prompt"] and not gates(store, pid)


def test_a_run_sent_back_that_ends_with_no_report_asks_the_owner(tmp_path):
    for took_up in (False, True):
        store, ib, pid = make(tmp_path, PROOF[1:2])
        done(ib, pid)
        llm(store, pid, "fail", [{"id": "p1", "verdict": "fail", "why": "x"}])
        if took_up:
            ib.step_update(pid, "s1", "now", "working")
            assert proof.fixing(store, pid, "s1")
        c = sent(store)[0]
        proof.fix_ended(store, {**c, "status": "done"}, "PC")
        assert state(store, pid) == "checking" and "no new report" in gates(store, pid)[0]["text"]
        assert not proof.fixing(store, pid, "s1")


def test_a_new_report_after_the_run_sent_back_is_not_asked_when_that_run_ends(tmp_path):
    store, ib, pid = make(tmp_path, PROOF[1:2])
    done(ib, pid)
    llm(store, pid, "fail", [{"id": "p1", "verdict": "fail", "why": "x"}])
    done(ib, pid)
    proof.fix_ended(store, {**sent(store)[0], "status": "done"}, "PC")
    assert not gates(store, pid)
    llm(store, pid, "pass", [{"id": "p1", "verdict": "pass"}])
    assert state(store, pid) == "done"


def test_a_step_with_no_proof_lines_never_fails_for_the_owners_approval(tmp_path):
    store, ib, pid = make(tmp_path, None)
    done(ib, pid)
    llm(store, pid, "fail", [{"line": "page shows it", "by": "picture", "verdict": "pass"}, {"line": "owner approves", "by": "owner", "verdict": "fail"}])
    assert state(store, pid) == "checking" and not sent(store)
    assert gates(store, pid)[0]["stepGate"]["kind"] == "owner" and "line 2 of 2 open" in gates(store, pid)[0]["title"]


def test_the_llm_never_passes_a_line_it_gave_no_verdict_on(tmp_path):
    store, ib, pid = make(tmp_path, [*PROOF[1:2], {"line": "second", "by": "picture"}])
    done(ib, pid)
    llm(store, pid, "pass", [{"id": "p1", "verdict": "pass"}])
    assert state(store, pid) == "checking" and "second" in sent(store)[0]["prompt"]


def test_the_check_prompt_has_the_lines_the_report_the_output_and_the_files(tmp_path):
    d = proof.begin(FakeStore(), "p", "s1", "r", "t", proof.clean_proof(PROOF, "s"), False)
    b = proof.prompt_block(d, {"versions": [{"state": "checking", "reply": "I did it", "report": {"numbers": [{"metric": "boxes"}]}}]},
                           {"last": {"command": "pytest", "exit": 0, "at": "t", "tail": "9 passed"}}, ["K:/w/a.py"])
    assert "p2: the page shows the list" in b and "p3:" not in b and "the owner answers it" in b
    assert "boxes" in b and "I did it" in b and "9 passed" in b and "K:/w/a.py" in b and "the report alone never" in b


def test_proof_lines_are_kept_by_a_version_that_does_not_send_them_and_never_move_the_step_version(tmp_path):
    store, ib, pid = make(tmp_path)
    steps = lambda: {s["id"]: s for s in store.get(f"planVersions/{pid}_v{store.get(f'plans/{pid}')['current']}")["parts"]["steps"]}
    whole = {**PARTS, "steps": [{k: s[k] for k in ("id", "title", "does", "check")} for s in steps().values()]}
    ib.plan_version(pid, "", "whole", parts=whole)
    assert len(steps()["s1"]["proof"]) == 3 and steps()["s1"]["v"] == 1
    ib.plan_version(pid, "", "split s2", patch={"steps": {"s2": {"proof": [{"line": "c2", "by": "picture"}]}}})
    assert steps()["s2"]["proof"] == [{"id": "p1", "line": "c2", "by": "picture"}] and steps()["s2"]["v"] == 1
    ib.plan_version(pid, "", "new check", patch={"steps": {"s2": {"check": "other"}}})
    assert "proof" not in steps()["s2"]  # its lines would prove the old words
    with pytest.raises(ValueError, match="by is one of"):
        ib.plan_version(pid, "", "bad", patch={"steps": {"s2": {"proof": [{"line": "x", "by": "llm"}]}}})


def test_the_step_message_says_the_proof_or_asks_for_the_lines():
    st = {"id": "s1", "title": "t", "does": "", "check": "c", "proof": proof.clean_proof(PROOF, "s")}
    assert "Proof needed: p1 all tests pass (the bridge runs its command); p2 the page shows the list (attach a picture" in step_text(st)
    assert "has no proof lines: first split its check" in step_text({**st, "proof": None})


def test_two_commands_are_one_check_and_the_failing_line_is_named():
    two = proof.clean_proof([{"line": "a", "by": "command", "command": "cmd /c exit 0"}, {"line": "b", "by": "command", "command": "cmd /c exit 3"}], "s")
    code, out, _ = run_command(proof.compose(two), ROOT)
    assert code == 1 and "failed: p2" in out
    two[1]["command"] = "cmd /c exit 0"
    assert run_command(proof.compose(two), ROOT)[0] == 0


def test_a_step_done_by_another_run_frees_the_chain_and_an_old_fail():
    # plan 765e20f1, 2026-12-01: s4 run 1 stayed at checking after run 2 was done; s3 failed "no done report", done later
    store = FakeStore()
    chain_plan(store)
    store.update("planChains/p1", {"running": {"S2": "r2"}, "fails": {"S1": "step S1: the run ended with no done report"}})
    store.put_many({"commands/r2": {"id": "r2", "status": "done"}, "planResults/p1_S2_r2": {"id": "p1_S2_r2", "state": "checking", "versions": [{"state": "checking"}]},
                    "planSteps/p1_S1": {"planId": "p1", "stepId": "S1", "state": "done"}, "planSteps/p1_S2": {"planId": "p1", "stepId": "S2", "state": "done"}})
    Chains(store, "PC").after({"planId": "p1"})
    ch = store.get("planChains/p1")
    assert ch["fails"] == {} and list(ch["running"]) == ["S3"]


def test_the_chain_waits_while_the_run_sent_back_has_the_step_up_again(tmp_path):
    store = FakeStore()
    chain_plan(store)
    store.update("planChains/p1", {"running": {"S1": "r1"}})
    store.put_many({"commands/r1": {"id": "r1", "status": "done"}, "planSteps/p1_S1": {"planId": "p1", "stepId": "S1", "state": "now"},
                    "planProofs/p1_S1": {"id": "p1_S1", "fix": {"commandId": "x"}}})
    Chains(store, "PC").after({"planId": "p1"})
    assert store.get("planChains/p1")["state"] == "on" and store.get("planChains/p1")["running"] == {"S1": "r1"}


def lost(store, pid, status):
    c = [c for c in store.where("commands", "action", "evidence") if c["status"] == "new"][-1]
    store.update(f"commands/{c['id']}", {"status": status})


def test_a_lost_check_is_asked_again_twice_then_the_owner(tmp_path):
    for lines in (None, PROOF[1:2]):
        store, ib, pid = make(tmp_path, lines)
        done(ib, pid)
        runs = Runs(store, "PC", [("w", str(tmp_path))], "claude", tmp_path / "out", logs=tmp_path / "logs", procs=lambda: [])
        for n in (2, 3):
            lost(store, pid, "done" if n == 2 else "lost")  # "done" with its answer never stored: run 3151a43d
            assert "its" in " ".join(runs.evidence.recover())
            assert len([c for c in store.where("commands", "what", "check")]) == n and not gates(store, pid)
        assert runs.evidence.recover() == []  # one is on its way
        lost(store, pid, "lost")
        runs.evidence.recover()
        assert gates(store, pid)[0]["stepGate"]["kind"] == "refused" and runs.evidence.recover() == []


def test_a_lost_command_check_is_asked_again(tmp_path):
    store, ib, pid = make(tmp_path, PROOF[:1])
    done(ib, pid, pics=False)
    c = store.where("commands", "action", "step_check")[0]
    store.update(f"commands/{c['id']}", {"status": "lost"})
    store.update(f"planChecks/{pid}_s1", {"state": "running"})
    assert len(StepChecks(store, "PC", [("t", ROOT)]).recover()) == 1
    run_check(store, pid)
    assert state(store, pid) == "done"


def test_a_run_sent_back_lost_while_the_bridge_was_down_asks_the_owner(tmp_path):
    store, ib, pid = make(tmp_path, PROOF[1:2])
    done(ib, pid)
    llm(store, pid, "fail", [{"id": "p1", "verdict": "fail", "why": "x"}])
    assert proof.recover(store, "PC") == []  # still on its way
    store.update(f"commands/{sent(store)[0]['id']}", {"status": "lost"})
    assert len(proof.recover(store, "PC")) == 1 and len(gates(store, pid)) == 1


def test_the_score_counts_what_the_owner_overruled_both_ways():
    store = FakeStore()
    v = lambda st, by=None: {"state": st, "by": by, "at": "t"}
    store.put_many({
        "planSteps/p_a": {"planId": "p", "stepId": "a", "versions": [v("checking"), v("done", "llm"), v("failed", "owner")]},
        "planSteps/p_b": {"planId": "p", "stepId": "b", "versions": [v("checking"), v("failed", "llm"), v("done", "owner")]},
        "planSteps/p_c": {"planId": "p", "stepId": "c", "versions": [v("checking"), v("done", "llm"), v("now"), v("failed", "owner")]},
        "inbox/1": {"planId": "p", "stepId": "d", "createdAt": "t", "stepGate": {"kind": "unclear"}, "gateDone": {"choice": CHECKED, "outcome": "done on"}},
        "inbox/2": {"planId": "p", "stepId": "e", "createdAt": "t", "stepGate": {"kind": "unclear"}, "gateDone": {"choice": NOT_DONE, "outcome": "failed"}},
        "inbox/3": {"planId": "p", "stepId": "f", "createdAt": "t", "stepGate": {"kind": "owner"}, "gateDone": {"choice": CHECKED, "outcome": "done on"}}})
    s = checkscore.score(store, "p")
    assert (len(s["rows"]), s["answered"], s["overruled"], s["passes"], s["passesFailed"]) == (5, 4, 3, 2, 1)
    checkscore.save(store, "p")
    assert store.get("planScores/p")["overruled"] == 3
