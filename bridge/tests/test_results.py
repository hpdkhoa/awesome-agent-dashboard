"""One result per run of a step (results.py; plan 765e20f1 s1; the owner, 2026-11-30: "the step can have multiple run to
create multiple result"; "Claim per run.")."""
import copy
import threading

import pytest

from agent_bridge import results
from agent_bridge.chain import Chains
from agent_bridge.claims import Claims
from agent_bridge.dataapi import DataApi
from agent_bridge.evidence import Evidence
from agent_bridge.inbox import Inbox
from agent_bridge.localdb import LocalStore, RemoteStore
from agent_bridge.stepcheck import StepChecks, settle
from agent_bridge.stepgate import CHECKED, act, cancel_step, open_gate
from test_claims import Control
from test_inbox import FakeStore
from test_runs import cmd as run_cmd, setup as runs_setup, wait_done
from test_stepcheck import REP, ROOT, fake, setup

NOW = "2026-11-30T10:00:00+00:00"


def run(store, cid, sid, status="running", step="S1", **f):
    store.put_many({f"commands/{cid}": {"id": cid, "action": "message", "machine": "PC", "planId": "p1", "stepId": step,
                                        "sessionId": sid, "status": status, "createdAt": NOW, "startedAt": NOW, **f}})


def box(store, sid, machine="PC"):
    return Inbox(store, machine, [("t", ROOT)], sid, ROOT)


def rid(cid, step="S1"):
    return f"p1_{step}_{cid}"


def res(store, cid, step="S1"):
    return store.get(f"planResults/{rid(cid, step)}")


def checks(store, n=-1):
    return store.where("commands", "action", "step_check")[n]


def test_two_runs_of_one_step_keep_two_results_neither_overwrites_the_other():
    store = FakeStore()
    setup(store)
    run(store, "r1", "sa")
    a = box(store, "sa")
    a.step_update("p1", "S1", "now", "start")
    a.step_update("p1", "S1", "done", "first way", report=REP, evidence=["test_results.py"])
    StepChecks(store, "PC", [("t", ROOT)], runner=fake(0)).start(checks(store), wait=True)
    store.update("commands/r1", {"status": "done"})
    first = copy.deepcopy(res(store, "r1"))
    assert first["state"] == "done" and first["run"] == 1 and first["reply"] == "first way" and first["report"]["tests"]
    assert any(f.endswith("test_results.py") for f in first["files"]) and first["minutes"] is not None and first["endedAt"]
    a.plan_revise("p1", "S1", "stays")
    run(store, "r2", "sb")
    b = box(store, "sb")
    b.step_update("p1", "S1", "now", "again")
    b.step_update("p1", "S1", "failed", "second way")
    second = res(store, "r2")
    assert second["run"] == 2 and second["state"] == "failed" and [v["n"] for v in second["versions"]] == [1, 2]
    assert res(store, "r1") == first  # not one field of run 1's result changed
    st = store.get("planSteps/p1_S1")  # the step shows the newest run; its history keeps every round
    assert st["resultId"] == rid("r2") and st["state"] == "failed"
    assert [(v["run"], v["state"]) for v in st["versions"]] == [(1, "now"), (1, "checking"), (1, "done"), (2, "now"), (2, "failed")]
    assert [v["n"] for v in st["versions"]] == [1, 2, 3, 4, 5]


def test_two_runs_at_once_each_report_and_receipt_goes_to_its_own_result():
    store = FakeStore()
    setup(store)
    run(store, "r1", "sa")
    run(store, "r2", "sb")
    a, b = box(store, "sa"), box(store, "sb")
    a.step_update("p1", "S1", "now", "a")
    b.step_update("p1", "S1", "now", "b")
    n = a.step_update("p1", "S1", "done", "a is done", report=REP)  # the step shows run 2: run 1's report is its own
    assert n == 2 and a.last_result["shown"] is False
    assert res(store, "r1")["state"] == "checking" and store.get("planSteps/p1_S1")["state"] == "now"
    assert store.get("plans/p1")["activeStep"] == "S1" and not store.get("plans/p1").get("reviseDue")
    ca = checks(store)
    b.step_update("p1", "S1", "done", "b is done", report=REP)
    cb = next(c for c in store.where("commands", "action", "step_check") if c["id"] != ca["id"])
    assert (ca["resultId"], cb["resultId"]) == (rid("r1"), rid("r2"))
    StepChecks(store, "PC", [("t", ROOT)], runner=fake(0)).start(ca, wait=True)  # run 1 passes
    assert res(store, "r1")["state"] == "done" and res(store, "r1")["versions"][-1]["receipt"]["exit"] == 0
    assert res(store, "r2")["state"] == "checking" and store.get("planSteps/p1_S1")["state"] == "checking"
    StepChecks(store, "PC", [("t", ROOT)], runner=fake(1)).start(cb, wait=True)  # run 2 fails
    assert res(store, "r1")["state"] == "done" and res(store, "r2")["state"] == "failed"
    assert store.get("planSteps/p1_S1")["state"] == "failed" and list(store.get("plans/p1")["reviseDue"]) == ["S1"]


def test_the_chain_reads_its_own_runs_result():
    store = FakeStore()
    setup(store)
    ch = Chains(store, "PC")
    ch.resume()
    cid = store.get("planChains/p1")["runId"]
    store.update(f"commands/{cid}", {"status": "running", "startedAt": NOW, "sessionId": "sa"})
    run(store, "hand", "sb")  # a run the owner started by hand on the same step
    a, b = box(store, "sa"), box(store, "sb")
    a.step_update("p1", "S1", "now", "a")
    b.step_update("p1", "S1", "now", "b")
    a.step_update("p1", "S1", "failed", "a failed")
    store.update(f"commands/{cid}", {"status": "done"})
    assert store.get("planSteps/p1_S1")["state"] == "now"
    state, why, _ = ch._ended("p1", "S1", cid)
    assert state == "fail" and "reported it failed" in why


def test_each_result_waiting_for_the_owner_has_its_own_gate_question():
    store = FakeStore()
    setup(store, tick=False)
    run(store, "r1", "sa")
    run(store, "r2", "sb")
    box(store, "sa").step_update("p1", "S1", "done", "a", report=REP)
    box(store, "sb").step_update("p1", "S1", "done", "b", report=REP)
    g1, g2 = open_gate(store, "p1", "S1", rid("r1")), open_gate(store, "p1", "S1", rid("r2"))
    assert g1["id"] != g2["id"] and "run 2" in g2["title"]
    act(store, {**g1, "answer": {"choice": CHECKED, "text": ""}}, "PC")
    assert res(store, "r1")["state"] == "done" and res(store, "r2")["state"] == "checking"
    assert store.get("planSteps/p1_S1")["state"] == "checking"
    card = next(i for i in store.where("inbox", "kind", "result") if i["resultId"] == rid("r2"))  # each run has its own card
    line, settled = cancel_step(store, card)
    assert settled and res(store, "r2")["state"] == "failed" and res(store, "r1")["state"] == "done"
    assert store.get("planSteps/p1_S1")["state"] == "failed" and open_gate(store, "p1", "S1") is None


def test_the_picture_check_reads_the_pictures_of_its_own_result(tmp_path):
    store = FakeStore()
    setup(store, tick=False)
    for n in ("a.png", "b.png"):
        (tmp_path / n).write_bytes(b"\x89PNG")
    for cid, sid, pic in (("r1", "sa", "a.png"), ("r2", "sb", "b.png")):
        run(store, cid, sid)
        box(store, sid).step_update("p1", "S1", "done", sid, report=REP, evidence=[str(tmp_path / pic)])
    assert [s["resultId"] for s in store.get("planEvidence/p1_S1")["sets"]] == [rid("r2"), rid("r1")]
    c1 = next(c for c in store.where("commands", "action", "evidence") if c["resultId"] == rid("r1"))

    class R:
        claude, roots, machine, push = "claude", [("t", ROOT)], "PC", None

        def __init__(self):
            self.store = store

        def mode(self):
            return "manual"

        def run_with(self, c):
            return "m", "low"

        def _spawn(self, *a):
            return type("P", (), {"pid": 1})

    ev = Evidence(R())
    ev.start(c1)
    c1 = store.get(f"commands/{c1['id']}")
    assert c1["checkedPictures"] == [str((tmp_path / "a.png").resolve())]  # not the newer set of run 2
    ev.finished(c1, "done", '{"overall": "pass", "pictures": [], "note": ""}')
    assert res(store, "r1")["state"] == "done" and res(store, "r2")["state"] == "checking"


def test_one_run_per_step_makes_one_result_and_the_step_is_as_before():
    store = FakeStore()
    setup(store)
    run(store, "r1", "sa")
    a = box(store, "sa")
    for state in ("now", "failed", "now", "done"):  # one run may report many times
        if state == "now":
            store.update("plans/p1", {"reviseDue": {}})
        a.step_update("p1", "S1", state, state, report=REP)
    StepChecks(store, "PC", [("t", ROOT)], runner=fake(0)).start(checks(store), wait=True)
    assert len(results.of_step(store, "p1", "S1")) == 1
    st, r = store.get("planSteps/p1_S1"), res(store, "r1")
    assert [v["state"] for v in st["versions"]] == ["now", "failed", "now", "checking", "done"] == [v["state"] for v in r["versions"]]
    assert st["state"] == r["state"] == "done" and st["resultId"] == r["id"]


def test_a_step_from_before_results_is_settled_as_before():
    store = FakeStore()
    setup(store)
    store.put_many({"planSteps/p1_S1": {"id": "p1_S1", "planId": "p1", "stepId": "S1", "state": "checking",
                                        "versions": [{"n": 1, "state": "checking"}]}})
    assert settle(store, {"id": "p1", "current": 2}, "S1", {"kind": "check", "commit": ""}, "", "check")
    st = store.get("planSteps/p1_S1")
    assert st["state"] == "done" and len(st["versions"]) == 2 and "resultId" not in st
    assert not store.where("planResults", "planId", "p1")


def test_a_run_names_the_results_it_started_from():
    store = FakeStore()
    setup(store)
    run(store, "r1", "sa")
    box(store, "sa").step_update("p1", "S1", "failed", "x")
    assert res(store, "r1")["from"] == []  # the first step starts from none
    store.update("plans/p1", {"reviseDue": {}})
    run(store, "r2", "sb", step="S2")
    box(store, "sb").step_update("p1", "S2", "now", "x")
    assert res(store, "r2", "S2")["from"] == [rid("r1")]
    store.put_many({"planPicks/p1": {"steps": {"S3": {"needs": ["S1", "S2"]}}}})
    run(store, "r3", "sc", step="S3")
    box(store, "sc").step_update("p1", "S3", "now", "x")
    assert res(store, "r3", "S3")["from"] == [rid("r1"), rid("r2", "S2")]
    run(store, "r4", "sd", step="S2", fromResults=[rid("r9")])  # what Continue will send (s3)
    assert results.ensure(store, "p1", "S2", "r4")["from"] == [rid("r9")]


def test_a_continued_run_is_the_same_result_and_its_minutes_add_up():
    store = FakeStore()
    setup(store)
    run(store, "r1", "sa")
    box(store, "sa").step_update("p1", "S1", "now", "x")
    store.update("commands/r1", {"status": "paused", "endedAt": "2026-11-30T10:10:00+00:00"})
    results.run_ended(store, store.get("commands/r1"))
    run(store, "r2", "sz", continueOf="r1", startedAt="2026-11-30T12:00:00+00:00")
    box(store, "sz").step_update("p1", "S1", "failed", "y")
    store.update("commands/r2", {"status": "done", "endedAt": "2026-11-30T12:05:00+00:00"})
    results.run_ended(store, store.get("commands/r2"))
    assert len(results.of_step(store, "p1", "S1")) == 1
    r = res(store, "r1")
    assert r["state"] == "failed" and r["minutes"] == 15.0 and r["sessionId"] == "sz"
    assert [v["state"] for v in r["versions"]] == ["now", "failed"]


def test_a_report_outside_a_step_run_goes_to_the_right_result():
    store = FakeStore()
    setup(store)
    run(store, "r1", "sa")
    run(store, "r2", "sb")
    box(store, "sa").step_update("p1", "S1", "now", "x")
    box(store, "sb").step_update("p1", "S1", "now", "x")
    store.update("commands/r1", {"status": "done"})
    store.update("commands/r2", {"status": "done"})
    box(store, "sa").step_update("p1", "S1", "failed", "its session again")
    assert res(store, "r1")["state"] == "failed" and res(store, "r2")["state"] == "now"
    store.put_many({"inbox/i1": {"id": "i1", "resultId": rid("r1")}})
    run(store, "m1", "sx", step="", inboxIds=["i1"])  # an answer on run 1's review, in a fresh session
    box(store, "sx").step_update("p1", "S1", "failed", "fixed after the review")
    assert res(store, "r1")["reply"] == "fixed after the review"
    box(store, "other").step_update("p1", "S1", "failed", "a session with no run")  # the result the step shows
    assert res(store, "r2")["reply"] == "a session with no run"
    store.update("plans/p1", {"reviseDue": {}})
    box(store, "sa").step_update("p1", "S1", "now", "work starts again")  # after its result ended: a new run
    rows = results.of_step(store, "p1", "S1")
    assert [r["run"] for r in rows] == [1, 2, 3] and rows[-1]["sessionId"] == "sa" and rows[-1]["state"] == "now"


def test_a_result_the_owner_chose_stays_shown_when_a_newer_run_reports():
    store = FakeStore()
    setup(store)
    run(store, "r1", "sa")
    box(store, "sa").step_update("p1", "S1", "failed", "x")
    store.update("planSteps/p1_S1", {"chosenBy": "owner"})  # s3 writes this
    store.update("plans/p1", {"reviseDue": {}})
    run(store, "r2", "sb")
    box(store, "sb").step_update("p1", "S1", "now", "y")
    st = store.get("planSteps/p1_S1")
    assert st["state"] == "failed" and st["resultId"] == rid("r1") and res(store, "r2")["state"] == "now"


def test_a_started_run_that_never_reports_has_a_result_and_does_not_move_the_step(tmp_path, monkeypatch):
    store, runs, work = runs_setup(tmp_path, monkeypatch)
    store.put_many({"plans/p1": {"id": "p1", "current": 1, "format": 99}, "planVersions/p1_v1": {"parts": {"steps": [{"id": "S1", "title": "t"}]}}})
    run_cmd(store, "r1", action="message", sessionId="s1", cwd=str(work), prompt="hi", planId="p1", stepId="S1")
    assert wait_done(runs, "r1", store)["status"] == "done"
    r = res(store, "r1")
    assert r["run"] == 1 and r["state"] == "" and r["versions"] == [] and r["runStatus"] == "done" and r["minutes"] is not None
    assert store.get("planSteps/p1_S1") is None
    run_cmd(store, "q1", action="message", sessionId="s1", cwd=str(work), prompt="hi", planId="p1", stepId="S1", kind="qa")
    wait_done(runs, "q1", store)
    assert len(results.of_step(store, "p1", "S1")) == 1  # a question on a step is not a run of it


def test_stopping_one_of_two_runs_leaves_the_other_shown(tmp_path, monkeypatch):
    store, runs, work = runs_setup(tmp_path, monkeypatch)
    setup(store)
    run(store, "r1", "sa")
    run(store, "r2", "sb")
    box(store, "sa").step_update("p1", "S1", "now", "a")
    box(store, "sb").step_update("p1", "S1", "now", "b")
    store.update("commands/r2", {"status": "stopped"})
    runs._step_back(store.get("commands/r2"))
    st = store.get("planSteps/p1_S1")
    assert res(store, "r2")["state"] == "next" and res(store, "r1")["state"] == "now"
    assert st["resultId"] == rid("r1") and st["state"] == "now" and "run 1 still works" in st["versions"][-1]["reply"]
    store.update("commands/r1", {"status": "stopped"})
    runs._step_back(store.get("commands/r1"))
    assert store.get("planSteps/p1_S1")["state"] == "next" and store.get("plans/p1")["activeStep"] is None


# --- two boxes ------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("round_", range(10))
def test_two_boxes_run_one_step_at_once_on_one_database_both_kept(tmp_path, round_):
    host = LocalStore(tmp_path / "data.sqlite")
    setup(host)
    api, control = DataApi(host), Control()
    remote = RemoteStore("http://host", None, send=api.answer)  # box B works over box A's data API
    run(host, "ra", "sa")
    run(host, "rb", "sb", machine="BOX-B")
    go, mid, errs = threading.Barrier(2), threading.Barrier(2), []

    def work(store, machine, sid, cid):
        try:
            ok, _ = Claims(control, FakeStore(), machine).take("step", sid, cid, plan_id="p1", step_id="S1")
            assert ok
            ib = box(store, sid, machine)
            go.wait()
            ib.step_update("p1", "S1", "now", f"{machine} works")
            mid.wait()  # both are at work, then both report at the same moment
            ib.step_update("p1", "S1", "failed", f"{machine} report")
        except BaseException as e:  # noqa: BLE001
            errs.append(e)
            go.abort()
            mid.abort()

    ts = [threading.Thread(target=work, args=x) for x in ((host, "PC", "sa", "ra"), (remote, "BOX-B", "sb", "rb"))]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert errs == []
    rows = results.of_step(host, "p1", "S1")
    assert sorted(r["run"] for r in rows) == [1, 2] and {r["machine"] for r in rows} == {"PC", "BOX-B"}
    assert {r["reply"] for r in rows} == {"PC report", "BOX-B report"} and all(len(r["versions"]) == 2 for r in rows)
    assert all(r["state"] == "failed" and r["minutes"] is not None for r in rows)
    st = host.get("planSteps/p1_S1")
    assert st["resultId"] == rows[-1]["id"] and st["state"] == rows[-1]["state"]  # the step shows the newest run
    assert len([v for v in st["versions"]]) == len({(v["run"], v["state"]) for v in st["versions"]})  # no round twice
    assert len([k for k in control.docs if k.startswith("claims/")]) == 2


class Between(LocalStore):
    """The other box writes exactly between this box's read and its write of one document, once."""

    path_ = then = None

    def get(self, path):
        doc = super().get(path)
        if self.then and path == self.path_:
            then, self.then = self.then, None
            then()
        return doc


def test_a_report_written_between_the_read_and_the_write_of_another_is_kept(tmp_path):
    store, other = Between(tmp_path / "data.sqlite"), LocalStore(tmp_path / "data.sqlite")
    setup(other)
    run(other, "r1", "sa")
    run(other, "r2", "sb")
    r1, r2 = results.ensure(other, "p1", "S1", "r1"), results.ensure(other, "p1", "S1", "r2")
    v = lambda who: {"state": "failed", "reply": who}
    store.path_, store.then = "planSteps/p1_S1", lambda: results.save(other, "p1", "S1", r2["id"], v("run 2"))
    results.save(store, "p1", "S1", r1["id"], v("run 1"))  # the older run reads first, the newer run reports in between
    st = other.get("planSteps/p1_S1")
    assert st["resultId"] == r2["id"] and [x["reply"] for x in st["versions"]] == ["run 2"]  # the newest run is shown
    assert res(other, "r1")["reply"] == "run 1" and res(other, "r2")["reply"] == "run 2"
    # two writers of one result (the session's report and the bridge's receipt): both versions stay
    store.path_, store.then = f"planResults/{r2['id']}", lambda: results.save(other, "p1", "S1", r2["id"], v("receipt"))
    results.save(store, "p1", "S1", r2["id"], v("report"))
    assert [x["reply"] for x in res(other, "r2")["versions"]] == ["run 2", "receipt", "report"] or \
           [x["reply"] for x in res(other, "r2")["versions"]] == ["run 2", "report", "receipt"]
    # a result opened by the other box in between is not opened again
    run(other, "r3", "sc")
    store.path_, store.then = f"planResults/{rid('r3')}", lambda: results.ensure(other, "p1", "S1", "r3", "BOX-B")
    assert results.ensure(store, "p1", "S1", "r3", "PC")["machine"] == "BOX-B"


def test_two_boxes_with_their_own_databases_never_share_a_result_id():
    a, b = FakeStore(), FakeStore()
    for store, cid, sid, m in ((a, "ra", "sa", "PC"), (b, "rb", "sb", "BOX-B")):
        setup(store)
        run(store, cid, sid, machine=m)
        box(store, sid, m).step_update("p1", "S1", "failed", m)
    merged = {k: v for s in (a, b) for k, v in s.docs.items() if k.startswith("planResults/")}
    assert len(merged) == 2 and {v["reply"] for v in merged.values()} == {"PC", "BOX-B"}


def test_a_run_number_is_never_given_twice(tmp_path):
    host = LocalStore(tmp_path / "data.sqlite")
    remote = RemoteStore("http://host", None, send=DataApi(host).answer)
    got, lock = [], threading.Lock()

    def take(store):
        for _ in range(20):
            n = store.bump("run:p1:S1")
            with lock:
                got.append(n)

    ts = [threading.Thread(target=take, args=(s,)) for s in (host, remote, host, remote)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert sorted(got) == list(range(1, 81))
    with pytest.raises(ValueError):
        DataApi(host).answer({"op": "bump", "key": "other"})


def cards(store):
    return sorted((d for p, d in store.docs.items() if p.startswith("inbox/") and d.get("kind") == "result"),
                  key=lambda d: int(d.get("run") or 0))


def test_one_inbox_card_per_run_of_a_step():
    store = FakeStore()
    setup(store)
    old, _ = box(store, "s0").result("old report", "made before results", plan_id="p1", step_id="S1")
    run(store, "r1", "sa")
    a = box(store, "sa")
    a.step_update("p1", "S1", "failed", "first way")
    run(store, "r2", "sb")
    b = box(store, "sb")
    b.step_update("p1", "S1", "failed", "second way")
    one = copy.deepcopy(cards(store)[1])
    assert [(c.get("run"), c.get("resultId")) for c in cards(store)] == [(None, None), (1, rid("r1")), (2, rid("r2"))]
    assert store.get(f"inbox/{old}")["text"] == "made before results" and one["text"] == "first way"
    # the run's own result edits its own card only; a handoff's new session in the same run keeps the card
    store.update("commands/r2", {"sessionId": "sc"})
    i, n = box(store, "sc").result("the work", "run 2 work", plan_id="p1", step_id="S1")
    assert i == cards(store)[2]["id"] and n == 2 and cards(store)[1] == one and len(cards(store)) == 3
    # run 1 sent again (its inbox server was lost) is still run 1
    store.update("commands/r1", {"status": "failed"})
    run(store, "r1b", "sa", continueOf="r1")
    i, n = box(store, "sa").result("again", "run 1 again", plan_id="p1", step_id="S1")
    assert i == one["id"] and n == 2 and len(cards(store)) == 3


def test_an_answered_card_is_edited_by_the_run_of_its_answer():
    store = FakeStore()
    setup(store)
    for cid, sid in (("r1", "sa"), ("r2", "sb")):
        run(store, cid, sid)
        box(store, sid).step_update("p1", "S1", "failed", cid)
        store.update(f"commands/{cid}", {"status": "done"})
    first = cards(store)[0]["id"]
    store.put_many({"commands/ans": {"id": "ans", "action": "message", "machine": "PC", "sessionId": "sa", "planId": "p1",
                                     "status": "running", "createdAt": NOW, "startedAt": NOW, "answerStep": "S1",
                                     "inboxIds": [first], "parentIds": [first]}})
    i, n = box(store, "sa").result("answered", "after your note", plan_id="p1", step_id="S1")
    assert (i, n) == (first, 2) and len(cards(store)) == 2 and cards(store)[0]["run"] == 1


def test_two_databases_never_give_the_same_run_number():
    control, a, b = Control(), FakeStore(), FakeStore()
    for k in range(3):
        for store, m in ((a, "PC"), (b, "BOX-B")):
            setup(store) if k == 0 else None
            run(store, f"{m}{k}", m)
            ib = box(store, m, m)
            ib.next_run = Claims(control, store, m).next_run
            ib.step_update("p1", "S1", "failed", m)
            store.update(f"commands/{m}{k}", {"status": "done"})
    nums = [d["run"] for s in (a, b) for p, d in s.docs.items() if p.startswith("planResults/")]
    assert sorted(nums) == [1, 2, 3, 4, 5, 6] and control.get("runNumbers/p1~S1") == {"n": 6}


def test_a_database_with_older_runs_is_counted_on_and_no_control_plane_stops_no_run():
    control, store = Control(), FakeStore()
    setup(store)
    store.put_many({f"planResults/{rid('old')}": {"id": rid("old"), "planId": "p1", "stepId": "S1", "run": 7}})
    results.run_started(store, {"id": "r1", "action": "message", "planId": "p1", "stepId": "S1"}, "PC",
                        Claims(control, store, "PC").next_run)
    assert res(store, "r1")["run"] == 8

    def down(*a):
        raise SystemExit("Firestore refused (503)")
    results.run_started(store, {"id": "r2", "action": "message", "planId": "p1", "stepId": "S1"}, "PC", down)
    assert res(store, "r2")["run"] == 9
    results.run_started(store, {"id": "r3", "action": "message", "planId": "p1", "stepId": "S1"}, "PC",
                        Claims(control, store, "PC").next_run)
    assert res(store, "r3")["run"] == 10


def test_the_bridge_numbers_a_run_through_its_claims(tmp_path, monkeypatch):
    store, runs, work = runs_setup(tmp_path, monkeypatch)
    control = Control()
    control.put_many({"runNumbers/p1~F8": {"n": 4}})  # another box ran it 4 times
    runs.claims = Claims(control, store, "PC")
    run_cmd(store, "c1", action="message", sessionId="s", cwd=str(work), prompt="sleep", planId="p1", stepId="F8")
    runs.step()
    assert store.get("planResults/p1_F8_c1")["run"] == 5
