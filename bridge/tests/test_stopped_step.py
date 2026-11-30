"""A stopped step run never stays "running" over a bridge restart (the owner's pick, 2026-11-30: "A: All four")."""
from agent_bridge.claims import LOCAL, Claims, run_key
from agent_bridge.identity import save_names, settle
from agent_bridge.localdb import LocalStore
from agent_bridge.runs import Runs
from test_claims import Control
from test_runs import cmd, setup, wait_done


def step(store, state="now", active="s3b"):
    store.put_many({"plans/p": {"id": "p", "current": 14, "activeStep": active},
                    "planSteps/p_s3b": {"id": "p_s3b", "planId": "p", "stepId": "s3b", "state": state,
                                        "versions": [{"n": 1, "state": state, "reply": "- Started", "stepV": 1}]}})


def run(store, cid, status, machine="PC", **f):
    store.put_many({f"commands/{cid}": {"id": cid, "machine": machine, "action": "message", "planId": "p", "stepId": "s3b",
                                        "sessionId": "s", "status": status, **f}})


def test_a_run_left_stopping_is_stopped_at_start_and_its_claim_and_step_freed(tmp_path, monkeypatch):
    store, runs, _ = setup(tmp_path, monkeypatch)
    control = Control()
    runs.claims = Claims(control, store, "PC")
    step(store)
    run(store, "c1", "stopping")
    run(store, "c2", "stopping", machine="LINUX", planId="other")
    runs.claims.take("step", "s", "c1", plan_id="p", step_id="s3b")
    runs.out_dir.mkdir(parents=True, exist_ok=True)
    (runs.out_dir / "c1.out").write_text("", encoding="utf-8")
    log = runs.forget_lost()
    assert store.get("commands/c1")["status"] == "stopped" and any("left stopping" in x for x in log)
    assert store.get("commands/c2")["status"] == "stopping"  # another box's run
    assert control.get(f"claims/{run_key('p', 's3b', 'c1')}") is None and store.where(LOCAL, "machine", "PC") == []
    st = store.get("planSteps/p_s3b")
    assert st["state"] == "next" and st["versions"][-1]["by"] == "stop" and len(st["versions"]) == 2
    assert store.get("plans/p")["activeStep"] is None


def test_without_an_output_file_it_still_ends(tmp_path, monkeypatch):
    store, runs, _ = setup(tmp_path, monkeypatch)
    step(store)
    run(store, "c1", "stopping")
    runs.forget_lost()
    assert store.get("commands/c1")["status"] == "stopped" and store.get("planSteps/p_s3b")["state"] == "next"


def test_a_renamed_box_settles_the_run_it_left_stopping(tmp_path):
    s = LocalStore(tmp_path / "data.sqlite")
    step(s)
    run(s, "c1", "stopping", machine="Old")
    save_names(tmp_path, ["Old"])
    settle(s, "New box", tmp_path)
    Runs(s, "New box", [], "claude", tmp_path / "out").forget_lost()
    assert s.get("commands/c1")["status"] == "stopped" and s.get("planSteps/p_s3b")["state"] == "next"


def test_stop_sets_the_step_back_unless_another_run_works_on_it(tmp_path, monkeypatch):
    store, runs, work = setup(tmp_path, monkeypatch)
    step(store)
    cmd(store, "c1", action="message", sessionId="sa", cwd=str(work), prompt="sleep", planId="p", stepId="s3b")
    runs.step()
    run(store, "c9", "paused")
    cmd(store, "x1", action="stop", target="c1")
    assert wait_done(runs, "c1", store)["status"] == "stopped"
    assert store.get("planSteps/p_s3b")["state"] == "now"  # c9 is paused on it
    cmd(store, "x2", action="stop", target="c9")
    runs.step()
    assert store.get("planSteps/p_s3b")["state"] == "next"


def test_a_reported_step_stays_as_reported(tmp_path, monkeypatch):
    for state in ("checking", "done", "failed"):
        (tmp_path / state).mkdir()
        store, runs, _ = setup(tmp_path / state, monkeypatch)
        step(store, state)
        run(store, "c1", "stopping")
        runs.forget_lost()
        assert store.get("planSteps/p_s3b")["state"] == state


def test_stop_pressed_many_times_is_one_stop(tmp_path, monkeypatch):
    store, runs, work = setup(tmp_path, monkeypatch)
    run(store, "c1", "stopping")  # no process here
    for i in range(10):
        cmd(store, f"x{i}", action="stop", target="c1")
    runs.step()
    rows = [store.get(f"commands/x{i}") for i in range(10)]
    assert [r["status"] for r in rows] == ["done"] * 10 and sum(bool(r.get("folded")) for r in rows) == 9
    cmd(store, "c2", action="start", folder=str(work), prompt="sleep")
    runs.step()
    for i in range(3):
        cmd(store, f"y{i}", action="stop", target="c2")
    runs.step()
    assert all(store.get(f"commands/y{i}")["status"] == "done" for i in range(3))
    assert wait_done(runs, "c2", store)["status"] == "stopped"
    cmd(store, "z", action="stop", target="gone")
    runs.step()
    assert store.get("commands/z")["status"] == "failed"  # nothing there: still said
