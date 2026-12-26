"""family.py: a thread keeps the box, runner, model, effort and folder of its first run (the owner, 2026-12-27: "the
child session/run inherit from the parent so no change model effort for a thread of work")."""
from agent_bridge.deliver import deliver
from agent_bridge.family import of_session, parent_session
from test_inbox import FakeStore
from test_runs import cmd, setup, wait_done


def test_a_message_keeps_the_first_runs_model_not_the_setting(tmp_path, monkeypatch):
    store, runs, work = setup(tmp_path, monkeypatch)
    store.put_many({"meta/runs": {"permissionMode": "manual", "model": "claude-opus-5-5", "effort": "medium"}})
    cmd(store, "s1", action="start", folder=str(work), prompt="hello", model="claude-fable-5-2", effort="high")
    first = wait_done(runs, "s1", store)
    sid = first["sessionId"]
    assert first["family"]["model"] == "claude-fable-5-2" and first["family"]["effort"] == "high"
    assert first["family"]["box"] == "PC" and first["family"]["runner"] == "claude" and first["family"]["root"] == "s1"
    # the owner changes the Runs tab setting: the thread does not follow it
    store.put_many({"meta/runs": {"permissionMode": "manual", "model": "claude-haiku-5-5", "effort": "low"}})
    cmd(store, "m1", action="message", sessionId=sid, cwd=str(work), prompt="next")
    m = wait_done(runs, "m1", store)
    assert (m["model"], m["effort"]) == ("claude-fable-5-2", "high")
    assert m["family"]["root"] == "s1"
    # a pick on the message that differs is kept as asked, never used
    cmd(store, "m2", action="message", sessionId=sid, cwd=str(work), prompt="again", model="claude-sonnet-5-5")
    m = wait_done(runs, "m2", store)
    assert m["model"] == "claude-fable-5-2" and m["familyAsked"] == {"model": "claude-sonnet-5-5"}


def test_an_inbox_answer_and_an_ask_back_run_with_the_family(tmp_path, monkeypatch):
    store, runs, work = setup(tmp_path, monkeypatch)
    cmd(store, "s1", action="start", folder=str(work), prompt="hello", model="claude-sonnet-5-5", effort="xhigh")
    sid = wait_done(runs, "s1", store)["sessionId"]
    store.put_many({"meta/runs": {"permissionMode": "manual", "model": "claude-haiku-5-5", "effort": "low"},
                    "inbox/q1": {"id": "q1", "kind": "question", "status": "answered", "machine": "PC", "sessionId": sid,
                                 "cwd": str(work), "question": "Which?", "answer": {"text": "A", "at": "2026-12-27T00:00:00Z"}}})
    deliver(store, "PC", "claude", [store.get("inbox/q1")])
    cid = store.get("inbox/q1")["commandId"]
    assert "model" not in store.get(f"commands/{cid}")  # the answer carries no pick: the family decides
    m = wait_done(runs, cid, store)
    assert (m["model"], m["effort"]) == ("claude-sonnet-5-5", "xhigh")


def test_a_step_of_a_plan_inherits_the_plan_session(tmp_path, monkeypatch):
    store, runs, work = setup(tmp_path, monkeypatch)
    cmd(store, "s1", action="start", folder=str(work), prompt="plan", model="claude-fable-5-2", effort="max")
    sid = wait_done(runs, "s1", store)["sessionId"]
    store.put_many({"plans/p1": {"id": "p1", "sessionId": sid, "machine": "PC", "cwd": str(work)}})
    assert parent_session(store, {"id": "x", "action": "evidence", "planId": "p1"}) == sid
    assert runs.run_with({"id": "x", "action": "evidence", "planId": "p1"}) == ("claude-fable-5-2", "max")
    # a fork of the plan is a child: it keeps the family of the plan it came from
    store.put_many({"plans/p2": {"id": "p2", "forkOf": {"planId": "p1"}}})
    assert parent_session(store, {"id": "f", "action": "start", "planId": "p2", "forkPlan": True}) == sid
    # a step's own pick no longer wins (the owner, 2026-12-27: "B. Family wins")
    assert runs.run_with({"id": "y", "action": "message", "sessionId": sid, "chain": True, "model": "claude-haiku-5-5"})         == ("claude-fable-5-2", "max")
    assert runs.fam_fields["y"]["familyAsked"] == {"model": "claude-haiku-5-5"}


def test_a_move_to_another_box_takes_the_family_along(tmp_path, monkeypatch):
    # the owner, 2026-12-27: "A. Move allowed, family follows": the box and folder follow, model and effort stay
    store, runs, work = setup(tmp_path, monkeypatch)
    fam = {"box": "linux", "runner": "claude", "model": "claude-sonnet-5-5", "effort": "xhigh", "cwd": "/srv/x", "root": "r0"}
    store.put_many({"meta/runs": {"permissionMode": "manual", "model": "claude-haiku-5-5", "effort": "low"}})
    # the command carries the family (moves.run_command), for a box whose own database has no row of the thread
    c = {"id": "mv", "action": "message", "sessionId": "far", "cwd": str(work), "family": fam}
    assert runs.run_with(c) == ("claude-sonnet-5-5", "xhigh")
    got = runs.fam_fields["mv"]["family"]
    assert (got["box"], got["cwd"], got["root"]) == ("PC", str(work), "r0")
    # the runs after it on this box read the moved family: first model and effort, newest box and folder
    store.put_many({"commands/a": {"id": "a", "action": "message", "sessionId": "far", "family": fam, "startedAt": "2026-12-01T00:00:00Z"},
                    "commands/b": {"id": "b", "action": "message", "sessionId": "far", "family": got, "startedAt": "2026-12-02T00:00:00Z"}})
    f = of_session(store, "far")
    assert (f["model"], f["effort"], f["box"], f["cwd"]) == ("claude-sonnet-5-5", "xhigh", "PC", str(work))


def test_a_fresh_session_with_a_handoff_passes_the_family_on(tmp_path, monkeypatch):
    store, runs, work = setup(tmp_path, monkeypatch)
    cmd(store, "s1", action="start", folder=str(work), prompt="hello", model="claude-fable-5-2", effort="high")
    sid = wait_done(runs, "s1", store)["sessionId"]
    store.put_many({"meta/runs": {"permissionMode": "manual", "model": "claude-haiku-5-5", "effort": "low"}})
    cmd(store, "m1", action="message", sessionId=sid, cwd=str(work), prompt="go on", fresh="always")
    m = wait_done(runs, "m1", store)
    assert m["sessionId"] != sid and (m["model"], m["effort"]) == ("claude-fable-5-2", "high")
    cmd(store, "m2", action="message", sessionId=m["sessionId"], cwd=str(work), prompt="and the child")
    m2 = wait_done(runs, "m2", store)
    assert (m2["model"], m2["effort"]) == ("claude-fable-5-2", "high") and m2["family"]["root"] == "s1"


def test_a_thread_from_before_this_code_takes_its_earliest_exact_run():
    store = FakeStore()
    store.put_many({"commands/a": {"id": "a", "action": "message", "sessionId": "old", "machine": "PC", "cwd": "K:/x",
                                   "model": "claude-sonnet-5-5", "effort": "high", "startedAt": "2026-12-01T00:00:00Z"},
                    "commands/b": {"id": "b", "action": "message", "sessionId": "old", "model": "claude-haiku-5-5",
                                   "effort": "low", "startedAt": "2026-12-02T00:00:00Z"},
                    # a local run reads the session as context: never its family
                    "commands/l": {"id": "l", "action": "local", "sessionId": "old", "model": "qwen3:8b", "engine": "ollama",
                                   "family": {"model": "qwen3:8b", "runner": "ollama"}, "startedAt": "2026-11-01T00:00:00Z"}})
    f = of_session(store, "old", ("claude-sonnet-5-5", "claude-haiku-5-5"), ("high", "low"))
    assert (f["model"], f["effort"], f["box"], f["root"]) == ("claude-sonnet-5-5", "high", "PC", "a")
    assert of_session(store, "none") is None and parent_session(store, {"action": "start", "folder": "K:/x"}) == ""


def test_a_local_run_writes_its_own_family(tmp_path, monkeypatch):
    store, runs, work = setup(tmp_path, monkeypatch)
    cmd(store, "l1", action="local", model="qwen3:8b", prompt="")  # refused at once (empty prompt): the row still shows it
    runs.step()
    f = store.get("commands/l1")["family"]
    assert (f["box"], f["runner"], f["model"], f["root"]) == ("PC", "ollama", "qwen3:8b", "l1")
