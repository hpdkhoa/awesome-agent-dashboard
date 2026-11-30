"""A lagging list of commands never starts the same command twice."""

from test_runs import cmd, setup


def test_a_lagging_snapshot_never_starts_a_command_twice(tmp_path, monkeypatch):
    store, runs, work = setup(tmp_path, monkeypatch)
    cmd(store, "c1", action="start", folder=str(work), prompt="hi")
    stale = [dict(store.get("commands/c1"))]  # the listener still shows "new" after our own write
    runs.step(stale)
    assert store.get("commands/c1")["status"] == "running"
    runs.step(stale)
    assert len(runs.procs) == 1


def test_step_with_the_listener_answer_makes_no_query(tmp_path, monkeypatch):
    store, runs, work = setup(tmp_path, monkeypatch)
    asked = []
    monkeypatch.setattr(store, "where", lambda *a: asked.append(a) or [])
    runs.step([])
    assert asked == []
    runs.step(None)
    assert len(asked) == 2
