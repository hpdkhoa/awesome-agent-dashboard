from agent_bridge import firestore
from agent_bridge.identity import load_names, settle
from agent_bridge.localdb import LocalStore
from test_inbox import FakeStore


def test_a_renamed_box_keeps_its_runs_plans_and_questions(tmp_path):
    s = LocalStore(tmp_path / "data.sqlite")
    s.put_many({"plans/p": {"id": "p", "machine": "Republic-Gamer"}, "commands/c": {"id": "c", "machine": "Republic-Gamer", "status": "new"},
                "inbox/q": {"id": "q", "machine": "Republic-Gamer"}, "sessions/x": {"id": "x", "machine": "other-box"},
                "machines/Republic-Gamer": {"name": "Republic-Gamer"}})
    lines, former = settle(s, "Republic-Gamer", tmp_path)
    assert (lines, former) == ([], []) and load_names(tmp_path) == ["Republic-Gamer"]  # the first start: nothing to move
    reg = FakeStore()
    reg.docs["bridges/Republic-Gamer"] = {"name": "Republic-Gamer"}
    lines, former = settle(s, "Window box", tmp_path, reg)
    assert former == ["Republic-Gamer"] and load_names(tmp_path) == ["Republic-Gamer", "Window box"]
    assert s.get("plans/p")["machine"] == s.get("commands/c")["machine"] == s.get("inbox/q")["machine"] == "Window box"
    assert s.get("sessions/x")["machine"] == "other-box"  # a name this box never had stays
    assert s.get("machines/Republic-Gamer") is None and "bridges/Republic-Gamer" not in reg.docs
    assert any("this box was Republic-Gamer, now Window box" in x for x in lines) and any("1 plans" in x for x in lines)
    lines, former = settle(s, "Republic-Gamer", tmp_path, reg)  # and back: the same, the other way
    assert former == ["Window box"] and s.get("plans/p")["machine"] == "Republic-Gamer"
    assert settle(s, "Republic-Gamer", tmp_path, reg)[0] == []  # a start with nothing left to move says nothing


def test_a_run_addressed_to_a_former_name_is_taken(tmp_path, monkeypatch):
    from test_runs import cmd, setup, wait_done

    store, runs, work = setup(tmp_path, monkeypatch)
    runs.former = {"Old name"}
    cmd(store, "c1", action="start", folder=str(work), prompt="hello", machine="Old name")
    cmd(store, "c2", action="start", folder=str(work), prompt="hello", machine="another box")
    runs.step()
    assert store.get("commands/c1")["machine"] == "PC" and store.get("commands/c1")["status"] == "running"
    assert store.get("commands/c2")["status"] == "new"  # not ours
    wait_done(runs, "c1", store)


def test_a_name_with_a_space_goes_into_the_url_quoted():
    assert firestore._q("bridges/Window box") == "bridges/Window%20box"
    assert firestore._q("machines/Republic-Gamer") == "machines/Republic-Gamer"
