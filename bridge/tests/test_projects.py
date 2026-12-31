"""Projects above plans, each with its own KB (plan 54825b10 s2, s3; walls 1 and 2; edge cases 1, 2, 3)."""

import pytest

from agent_bridge import projects
from agent_bridge.localdb import LocalStore
from agent_bridge.records import Records


def no_embed(texts, kind="document"):
    raise OSError("Ollama off in tests")


@pytest.fixture
def store(tmp_path):
    s = LocalStore(tmp_path / "data.sqlite")
    s.put_many({f"plans/p{i}": {"id": f"p{i}", "title": f"plan {i}", "createdAt": f"2026-12-0{i}"} for i in range(1, 4)})
    rec = Records(s, no_embed)
    for i in range(1, 4):
        rec.add("dec", f"decision number {i} about plan {i} wording {i * 7}", plan=f"p{i}", check=False)
    for r in s.find("records", with_id=True):  # records made before projects carry none
        s.put_many({f"records/{r['__id']}": {k: v for k, v in r.items() if k not in ("__id", "project")}})
    for p in s.find("plans", with_id=True):
        assert "project" not in p
    return s


def test_ensure_makes_kai_the_default_and_moves_every_plan_and_record_into_it(store):
    plans_before, recs_before = len(store.find("plans")), len(store.find("records"))
    got = projects.ensure(store)
    assert got == {"projectMade": 1, "builtInMade": 1, "plans": plans_before, "records": recs_before}
    assert projects.default_project(store) == "kai" and projects.cost_cap(store) == 5.0
    assert all(p["project"] == "kai" for p in store.find("plans"))  # wall 1
    assert len(projects.plans_of(store, "kai")) == plans_before
    assert len(projects.records_of(store, "kai")) == recs_before
    assert projects.ensure(store) == {"projectMade": 0, "builtInMade": 0, "plans": 0, "records": 0}  # safe to run again


def test_a_record_in_project_a_never_shows_in_project_b(store):
    projects.ensure(store)
    b = projects.create(store, "Game B")
    projects.move_plan(store, "p3", b)
    in_kai = Records(store, no_embed, project="kai")
    in_b = Records(store, no_embed, project=b)
    assert {r["plan"] for r in in_kai.all()} == {"p1", "p2"}
    assert {r["plan"] for r in in_b.all()} == {"p3"}
    assert all(r["plan"] != "p3" for r in in_kai.search("decision about plan wording", k=50)["results"])
    rid = Records(store, no_embed).add("dec", "a new choice for game B only", plan="p3", check=False)
    assert store.get(f"records/{rid}")["project"] == b
    assert in_kai.visible(store.get(f"records/{rid}")) is None and in_b.visible(store.get(f"records/{rid}"))
    gate = Records(store, no_embed).gate_for_run("a new choice for game B only", plan="p1")
    assert rid not in gate["ids"]  # a run of a kai plan never gets project B's records


def test_a_record_with_no_plan_goes_into_the_readers_project_or_the_default(store):
    projects.ensure(store)
    b = projects.create(store, "Other")
    assert store.get(f"records/{Records(store, no_embed).add('find', 'no plan finding one', check=False)}")["project"] == "kai"
    assert store.get(f"records/{Records(store, no_embed, project=b).add('find', 'no plan finding two', check=False)}")["project"] == b


def test_a_moved_plan_takes_its_records_to_the_new_project(store):  # edge case 2, the owner's words
    projects.ensure(store)
    b = projects.create(store, "B")
    n = projects.move_plan(store, "p2", b)
    assert n == 1
    assert store.get("plans/p2")["project"] == b
    assert [r["plan"] for r in projects.records_of(store, b)] == ["p2"]
    assert all(r["plan"] != "p2" for r in projects.records_of(store, "kai"))


def test_the_default_project_is_never_deleted_and_a_rename_keeps_its_plans(store):  # edge case 1
    projects.ensure(store)
    with pytest.raises(ValueError, match="default"):
        projects.delete(store, "kai")
    projects.rename(store, "kai", "Kai main")
    assert projects.get(store, "kai")["name"] == "Kai main"
    assert len(projects.plans_of(store, "kai")) == 3


def test_a_project_with_plans_is_not_deleted_and_an_empty_one_is(store):  # edge case 3
    projects.ensure(store)
    b = projects.create(store, "B")
    projects.move_plan(store, "p1", b)
    with pytest.raises(ValueError, match="move them first"):
        projects.delete(store, b)
    projects.move_plan(store, "p1", "kai")
    projects.delete(store, b)
    assert projects.get(store, b) is None
    assert projects.counts(store)["kai"]["plans"] == 3


def test_settings_default_and_cost_cap(store):
    projects.ensure(store)
    b = projects.create(store, "B")
    projects.set_default(store, b)
    assert projects.default_project(store) == b
    projects.set_cost_cap(store, "7.5")
    assert projects.cost_cap(store) == 7.5
    for bad in ("x", 0, -1, 5000):
        with pytest.raises(ValueError):
            projects.set_cost_cap(store, bad)
    with pytest.raises(ValueError):
        projects.create(store, "b")  # the same name twice
    with pytest.raises(ValueError):
        projects.owner(store, "explode")


def test_plan_start_takes_the_project_or_the_default(store, monkeypatch):
    from test_inbox import make

    projects.ensure(store)
    b = projects.create(store, "B")
    inbox = make(store)
    parts = {"goal": "g", "summary": "s", "rules": [], "lessons": [], "leftover": [],
             "steps": [{"id": "s1", "title": "t", "does": "d", "check": "c"}],
             "board": {"what_for": "w", "idea": ["i"], "product": [{"feature": "f", "steps": ["s1"]}], "materials": []}}
    pid = inbox.plan_start("one", parts=parts)
    assert store.get(f"plans/{pid}")["project"] == "kai"
    pid2 = inbox.plan_start("two", parts=parts, project=b)
    assert store.get(f"plans/{pid2}")["project"] == b
    with pytest.raises(ValueError, match="No project"):
        inbox.plan_start("three", parts=parts, project="nope")
    # the page's New plan picker (s4): the start command carries the project; the session's own argument wins; a
    # project that is gone since falls back to the default
    monkeypatch.setattr(inbox, "running_command", lambda: {"project": b})
    assert store.get(f"plans/{inbox.plan_start('four', parts=parts)}")["project"] == b
    assert store.get(f"plans/{inbox.plan_start('five', parts=parts, project='kai')}")["project"] == "kai"
    monkeypatch.setattr(inbox, "running_command", lambda: {"project": "gone"})
    assert store.get(f"plans/{inbox.plan_start('six', parts=parts)}")["project"] == "kai"


# -- what runs in each project (the owner, 2026-12-22, the flow rating's fix B) ----------------------------------------
from datetime import datetime, timezone

NOW = datetime(2026, 12, 22, 3, 0, 0, tzinfo=timezone.utc)


def run(s, cid, **f):
    s.put_many({f"commands/{cid}": {"id": cid, "machine": "PC", "action": "message", "status": "done", "createdAt": "2026-12-20T01:00:00+00:00", **f}})


def test_stats_count_each_projects_sessions_runs_and_cost(store):
    projects.ensure(store)
    b = projects.create(store, "Beta")
    projects.move_plan(store, "p2", b)
    store.put_many({"sessions/s1": {"id": "s1", "title": "fix the kai page"}, "sessions/s2": {"id": "s2", "title": "", "firstPrompt": "beta work\nmore"}})
    run(store, "a", sessionId="s1", planId="p1", costUsd=1.25)
    run(store, "b", sessionId="s1", planId="p1", costUsd=0.75, status="running", createdAt="2026-12-22T02:59:00.123Z")
    run(store, "c", sessionId="s2", planId="p2", costUsd=2, status="waiting")
    run(store, "old", sessionId="s1", planId="p1", costUsd=99, createdAt="2026-11-01T00:00:00+00:00")  # older than 30 days
    run(store, "x", action="evidence", planId="p1", costUsd=5)  # not a run of a session
    got = projects.stats(store, NOW)
    kai, beta = got["projects"]["kai"], got["projects"][b]
    assert (kai["sessions"], kai["runs"], kai["costUsd"], kai["running"], kai["held"]) == (1, 2, 2.0, 1, 0)
    assert kai["lastAt"] == "2026-12-22T02:59:00" and kai["top"][0] == {"id": "s1", "title": "fix the kai page", "runs": 2, "costUsd": 2.0, "running": 1, "held": 0, "lastAt": "2026-12-22T02:59:00"}
    assert (beta["sessions"], beta["runs"], beta["costUsd"], beta["running"], beta["held"]) == (1, 1, 2.0, 0, 1)
    assert beta["top"][0]["title"] == "beta work"  # no title yet: the first line of its first prompt
    assert got["free"]["runs"] == 0 and got["days"] == 30


def test_a_run_with_no_plan_follows_its_start_or_its_session_else_it_is_free(store):
    projects.ensure(store)
    b = projects.create(store, "Beta")
    run(store, "st", action="start", sessionId="s5", project=b, costUsd=1)   # Start here on project Beta
    run(store, "m1", sessionId="s5", costUsd=1, createdAt="2026-12-21T01:00:00+00:00")  # a later message of that session
    run(store, "f1", action="start", sessionId="s6", costUsd=3)               # no plan, no project
    run(store, "f2", sessionId="s6", costUsd=1, project="gone")              # a project that does not exist
    run(store, "k1", sessionId="s7", planId="p1", costUsd=1)                  # a session that worked for a plan
    run(store, "k2", sessionId="s7", costUsd=1, createdAt="2026-12-21T01:00:00+00:00")  # its plain message follows
    got = projects.stats(store, NOW)
    assert (got["projects"][b]["runs"], got["projects"][b]["sessions"], got["projects"][b]["costUsd"]) == (2, 1, 2.0)
    assert (got["free"]["runs"], got["free"]["sessions"], got["free"]["costUsd"]) == (2, 1, 4.0)
    assert (got["projects"]["kai"]["runs"], got["projects"]["kai"]["sessions"]) == (2, 1)
    total = sum(g["runs"] for g in got["projects"].values()) + got["free"]["runs"]
    assert total == 6  # every run counted once


def test_a_run_going_now_counts_even_when_it_started_long_ago_and_work_comes_first(store):
    projects.ensure(store)
    for i in range(7):
        run(store, f"r{i}", sessionId=f"s{i}", planId="p1", createdAt=f"2026-12-1{i}T00:00:00+00:00")
    run(store, "long", sessionId="sold", planId="p1", status="paused", createdAt="2026-10-01T00:00:00+00:00")
    kai = projects.stats(store, NOW)["projects"]["kai"]
    assert kai["sessions"] == 8 and kai["held"] == 1 and len(kai["top"]) == 5
    assert [s["id"] for s in kai["top"]] == ["sold", "s6", "s5", "s4", "s3"]  # held first, then newest


def test_publish_writes_only_on_a_change_and_not_more_often_than_asked(store):
    projects.ensure(store)
    t = [100.0]
    state = {}
    run(store, "a", sessionId="s1", planId="p1", costUsd=1)
    assert projects.publish_stats(store, state, clock=lambda: t[0]) is True
    assert store.get(projects.STATS)["projects"]["kai"]["runs"] == 1
    assert projects.publish_stats(store, state, clock=lambda: t[0]) is False  # no command changed
    run(store, "b", sessionId="s1", planId="p1", costUsd=1)
    assert projects.publish_stats(store, state, clock=lambda: t[0] + 5) is False  # under 10 s since the last count
    assert projects.publish_stats(store, state, clock=lambda: t[0] + 11) is True
    assert store.get(projects.STATS)["projects"]["kai"]["runs"] == 2
    store.update("commands/b", {"headline": {"now": "works"}})  # a change that moves no number
    assert projects.publish_stats(store, state, clock=lambda: t[0] + 30) is False


def test_stats_name_the_project_of_every_session_that_has_one(store):
    projects.ensure(store)
    run(store, "k1", sessionId="s7", planId="p1", createdAt="2026-10-01T00:00:00+00:00")  # older than the 30 days: still linked
    run(store, "f1", action="start", sessionId="s6")                                      # free
    store.update("plans/p3", {"sessionId": "splan"})                                      # a plan's own session
    got = projects.stats(store, NOW)
    assert got["linked"] == {"s7": "kai", "splan": "kai"}
    assert "s6" not in got["linked"]


# -- the project map of a free session (the owner, 2026-12-22, review a35f6191: way 1) ---------------------------------

def test_a_session_is_free_until_a_run_or_a_plan_ties_it_to_a_project(store):
    projects.ensure(store)
    assert projects.is_free(store, {"id": "c1", "action": "start"})
    assert not projects.is_free(store, {"id": "c1", "action": "start", "planId": "p1"})
    assert not projects.is_free(store, {"id": "c1", "action": "start", "project": "kai"})
    assert projects.is_free(store, {"id": "c1", "action": "start", "project": "gone"})  # a project that is gone
    store.put_many({"commands/a": {"id": "a", "action": "message", "sessionId": "s1", "createdAt": "2026-12-20T01:00:00"}})
    assert projects.is_free(store, {}, "s1")
    store.put_many({"commands/b": {"id": "b", "action": "message", "sessionId": "s1", "planId": "p2", "createdAt": "2026-12-20T02:00:00"}})
    assert not projects.is_free(store, {}, "s1")  # an earlier run of it worked for a plan
    store.update("plans/p3", {"sessionId": "s2"})
    assert not projects.is_free(store, {}, "s2")  # it holds a plan


def test_the_project_map_has_one_line_per_project_with_its_plans_and_records(store):
    projects.ensure(store)
    game = projects.create(store, "Game")
    projects.move_plan(store, "p2", game)
    store.update("plans/p2", {"status": "open", "title": "Turn\nbased   game", "updatedAt": "2026-12-21"})
    lines = projects.project_map(store).split("\n")
    assert lines[0].startswith("Projects you can ask (read-only).") and 'record_query(project="<id>"' in lines[1]
    assert lines[2:] == ["- game: Game | 1 open plans, newest: Turn based game | 1 KB records",
                         "- kai: kai | 0 open plans | 2 KB records",
                         "- ui-ux-hall: UI/UX Hall | 0 open plans | 0 KB records"]


def test_only_a_free_session_reads_another_projects_kb_and_only_that_project(store):
    projects.ensure(store)
    game = projects.create(store, "Game")
    projects.move_plan(store, "p2", game)
    r = projects.reader_for(store, game, None, "free-1")
    r.embed = no_embed
    assert [x["plan"] for x in r.all()] == ["p2"]  # the asked project's records, no other
    assert projects.reader_for(store, "?", None, "free-1").startswith("Projects you can ask")
    assert projects.reader_for(store, "nope", None, "free-1").startswith("No project 'nope'.\nProjects you can ask")
    assert projects.reader_for(store, game, {"id": "c", "planId": "p1"}, "s9") == projects.REFUSED  # wall 2: project work
    store.update("plans/p1", {"sessionId": "s8"})
    assert projects.reader_for(store, game, None, "s8") == projects.REFUSED


# -- A session belongs to a project (the owner, 2026-12-24: "A. Stays "no project", you move it by hand") --------------
def _sessions(store):
    projects.ensure(store)
    projects.create(store, "Game")
    store.put_many({"plans/p1": {"id": "p1", "title": "plan 1", "project": "kai", "sessionId": "s-plan"},
                    "sessions/s-plan": {"id": "s-plan", "title": "plan work", "lastAt": "2026-12-20T01:00:00Z"},
                    "sessions/s-free": {"id": "s-free", "title": "free talk", "lastAt": "2026-12-21T01:00:00Z"},
                    "sessions/s-term": {"id": "s-term", "title": "terminal only", "lastAt": "2026-12-22T01:00:00Z"},
                    "commands/c1": {"id": "c1", "action": "message", "sessionId": "s-plan", "planId": "p1", "status": "done", "createdAt": "2026-12-20T01:00:00", "costUsd": 1},
                    "commands/c2": {"id": "c2", "action": "start", "sessionId": "s-free", "status": "running", "createdAt": "2026-12-21T01:00:00", "costUsd": 2}})
    return datetime(2026, 12, 22, tzinfo=timezone.utc)


def test_every_session_gets_a_link_row_and_a_free_one_has_no_project(store):
    now = _sessions(store)
    s, links = projects._count(store, now)
    assert {k: v["project"] for k, v in links.items()} == {"s-plan": "kai", "s-free": "", "s-term": ""}
    assert links["s-free"]["sort"].startswith("2|") and links["s-term"]["sort"].startswith("0|")  # at work first
    assert links["s-plan"]["movable"] is False and links["s-free"]["movable"] is True
    assert s["free"]["all"] == 2 and s["projects"]["kai"]["all"] == 1 and s["projects"]["game"]["all"] == 0


def test_the_owner_moves_a_free_session_and_its_runs_count_there(store):
    now = _sessions(store)
    assert projects.owner(store, "move_session", "game", session="s-free") == "session s-free moved to game"
    s, links = projects._count(store, now)
    assert s["linked"]["s-free"] == "game" and links["s-free"]["byHand"] is True
    assert s["projects"]["game"]["runs"] == 1 and s["projects"]["game"]["running"] == 1 and s["free"]["runs"] == 0
    assert projects.session_project(store, "s-free") == "game" and not projects.is_free(store, {}, "s-free")
    assert store.get("sessionLinks/s-free")["project"] == "game"  # written at once for the page
    projects.owner(store, "move_session", "game", session="s-term")  # a session with no run on the dashboard moves too
    assert projects._count(store, now)[0]["projects"]["game"]["all"] == 2
    projects.owner(store, "move_session", "", session="s-free")  # and back to no project
    assert projects.is_free(store, {}, "s-free") and "s-free" not in projects.stats(store, now)["linked"]


def test_a_session_that_works_for_a_plan_is_never_moved_by_hand(store):
    _sessions(store)
    with pytest.raises(ValueError, match="follows its plan's project"):
        projects.owner(store, "move_session", "game", session="s-plan")
    with pytest.raises(ValueError, match="No project"):
        projects.owner(store, "move_session", "nope", session="s-free")


def test_publish_writes_a_link_row_only_when_it_changed(store):
    _sessions(store)
    state: dict = {}
    assert projects.publish_stats(store, state, every=0)
    before = store.stamps("sessionLinks")
    store.put_many({"commands/c3": {"id": "c3", "action": "message", "sessionId": "s-free", "status": "done", "createdAt": "2026-12-21T02:00:00"}})
    projects.publish_stats(store, state, every=0)
    after = store.stamps("sessionLinks")
    assert sorted(k for k in after if after[k] != before[k]) == ["s-free"]  # only the row that changed is written
    store.delete("sessions/s-term")
    projects.publish_stats(store, state, every=0)
    assert store.get("sessionLinks/s-term") is None


# -- Built-in projects and apps with a UI (the owner, 2026-12-24: "I want another "UI/UX Hall" goes default with the
# dashboard"; picks "A. Build as shown, Check included", "A. Locked") ---------------------------------------------------

def test_ensure_makes_the_built_in_project_once_and_it_is_locked(store):
    assert projects.ensure(store)["builtInMade"] == 1
    assert projects.ensure(store)["builtInMade"] == 0
    hall = projects.get(store, projects.HALL)
    assert hall["name"] == "UI/UX Hall" and hall["builtIn"] is True
    for op, kw in (("rename", {"name": "Other"}), ("delete", {}), ("set_default", {})):
        with pytest.raises(ValueError, match="built in"):
            projects.owner(store, op, project=projects.HALL, **kw)
    assert projects.default_project(store) == "kai" and projects.of_plan(store, "") == "kai"  # a plan with no project never lands in it


def test_a_default_that_points_at_a_built_in_project_goes_back_to_kai(store):
    projects.ensure(store)
    store.put_many({projects.SETTINGS: {"defaultProject": projects.HALL}})
    projects.ensure(store)
    assert projects.default_project(store) == "kai"


def test_the_owner_marks_and_removes_an_app_and_a_check_writes_its_measure(store):
    projects.ensure(store)
    a = projects.create(store, "Dashboard")
    assert "added" in projects.owner(store, "add_app", project=a, name="Dashboard", value={"kind": "url", "target": "https://agent.500kv.co"})
    projects.owner(store, "add_app", project=a, name="Avatar", value={"kind": "build", "target": "K:/x npm run build"})
    assert [(x["name"], x["kind"], "walls" in x) for x in projects.apps_of(store, a)] == [("Dashboard", "url", False), ("Avatar", "build", False)]
    row = projects.app_result(store, a, "dashboard", 6, 80, "Sessions phone: 2 split words")
    assert (row["walls"], row["taps"], bool(row["checkedAt"])) == (6, 80, True)
    # the count per wall (the gate hall stands the app at the gate of its worst wall): kept when given, gone when not
    assert projects.app_result(store, a, "Dashboard", 6, 80, "x", {"w1": "1", "W2": 2, "W3": 3, "W4": 0})["by"] == {"W1": 1, "W2": 2, "W3": 3}
    with pytest.raises(ValueError):
        projects.app_result(store, a, "Dashboard", 1, by={"W9": 1})
    assert "by" not in projects.app_result(store, a, "Dashboard", 6, 80)
    assert projects.app_result(store, a, "Dashboard", 0, -1)["walls"] == 0 and "taps" not in projects.apps_of(store, a)[0]
    with pytest.raises(ValueError, match="not measured"):
        projects.app_result(store, a, "Avatar", 0)
    projects.owner(store, "remove_app", project=a, name="Avatar")
    assert [x["name"] for x in projects.apps_of(store, a)] == ["Dashboard"]


def test_an_app_needs_a_name_a_kind_and_a_place_and_no_name_twice(store):
    projects.ensure(store)
    a = projects.create(store, "A")
    projects.add_app(store, a, "Site", "url", "https://a.example")
    for name, kind, target in (("", "url", "https://a"), ("Site", "url", "https://b"), ("X", "ftp", "x"), ("X", "url", "a.example"), ("X", "file", "")):
        with pytest.raises(ValueError):
            projects.add_app(store, a, name, kind, target)
    with pytest.raises(ValueError, match="built-in"):
        projects.add_app(store, projects.HALL, "Y", "url", "https://y.example")
    with pytest.raises(ValueError):
        projects.remove_app(store, a, "nothing")
    with pytest.raises(ValueError):
        projects.app_result(store, a, "nothing", 1)


# -- a reporter inside one project (the owner, 2026-12-25: "Create the new bridge tool now") ----------------------------

def _running(store):
    """kai with one open plan that has a run going now (p1) and one open plan that is idle (p2)."""
    projects.ensure(store)
    store.put_many({
        "plans/p1": {**store.get("plans/p1"), "status": "open", "phase": "build", "cwd": "K:/work/a", "updatedAt": "2026-12-20"},
        "plans/p2": {**store.get("plans/p2"), "status": "open", "updatedAt": "2026-12-28"},
        "commands/live1": {"id": "live1", "action": "message", "planId": "p1", "sessionId": "w1", "status": "running",
                           "createdAt": "2026-12-29T01:00", "headline": {"now": "building step two"}},
    })


def test_a_free_session_sends_one_reporter_into_a_plan_that_runs_now(store, tmp_path):
    _running(store)
    lead = {"id": "lead1", "action": "start", "permissionMode": "auto", "model": "claude-fable-5-2", "effort": "medium"}
    cid = projects.start_report(store, "s-free", lead, "box", "K:/lead", "kai", "  what is the\nlatest work? ")
    c = store.get(f"commands/{cid}")
    assert (c["action"], c["status"], c["project"], c["machine"], c["folder"]) == ("start", "new", "kai", "box", "K:/work/a")
    assert c["readOnly"] is True and c["reportBy"] == "s-free" and c["reportFor"] == "lead1" and c["reportPlan"] == "p1"
    assert (c["mode"], c["model"], c["effort"]) == ("auto", "claude-fable-5-2", "medium")
    assert c["prompt"].startswith('You are a reporter inside the project "kai".') and c["prompt"].endswith("The question:\nwhat is the latest work?")
    assert 'Report on one plan only: "plan 1" (id p1). A run of it is going now (building step two).' in c["prompt"]
    assert "Read-only." in c["prompt"] and c["ownerText"] == "Report on plan plan 1: what is the latest work?"
    assert not projects.is_free(store, c)  # the reporter itself works inside the project: it can send no reporter
    assert projects.report_state(store, cid) == ("going", f"Reporter {cid} is new in project kai.")
    rest = projects.report_rest(store, cid)   # the reporter's own plan is left out of the rest; the idle plan is in
    assert "plan 2" in rest and "plan 1" not in rest and "Also running now" not in rest


def test_a_plan_with_no_run_going_gets_no_reporter_but_the_direct_report(store):
    # the owner, 2026-12-29: "no run sub agent for all plans, only active running plan got a sub agent to ask, the rest
    # read from log, data and then report directly"
    _running(store)
    with pytest.raises(ValueError, match="Plan 'p2' of this project has no run going now, so no reporter is sent") as e:
        projects.start_report(store, "s-free", {"id": "c1"}, "box", "K:/x", "kai", "q", plan="p2")
    assert "- Open: plan 2" in str(e.value)
    store.update("commands/live1", {"status": "done"})
    with pytest.raises(ValueError, match="No plan of this project has a run going now, so no reporter is sent") as e:
        projects.start_report(store, "s-free", {"id": "c1"}, "box", "K:/x", "kai", "q")
    assert "- Open: plan 1" in str(e.value) and "- Open: plan 2" in str(e.value)
    assert not [c for c in store.find("commands") if c.get("reportBy")]   # nothing was started


def test_one_reporter_at_a_time_and_only_from_a_free_session(store):
    _running(store)
    with pytest.raises(ValueError, match="only a free session"):
        projects.start_report(store, "s1", {"id": "c1", "planId": "p1"}, "box", "K:/x", "kai", "q")
    with pytest.raises(ValueError, match="only a free session"):
        projects.start_report(store, "s1", {"id": "c1", "planId": "p1"}, "box", "K:/x", "all", "q")
    with pytest.raises(ValueError, match="No project 'gone'.\nProjects you can ask"):
        projects.start_report(store, "s-free", {"id": "c1"}, "box", "K:/x", "gone", "q")
    assert not [c for c in store.find("commands") if c.get("reportBy")]
    cid = projects.start_report(store, "s-free", {"id": "c1"}, "box", "K:/x", "kai", "")
    assert store.get(f"commands/{cid}")["prompt"].endswith(projects.REPORT_Q)
    for st in ("running", "paused"):
        store.update(f"commands/{cid}", {"status": st})
        with pytest.raises(ValueError, match=f"one reporter at a time. Reporter {cid} is {st} in project kai"):
            projects.start_report(store, "s-other", {"id": "c2"}, "box", "K:/x", "kai", "q")
    store.update(f"commands/{cid}", {"status": "done"})
    assert projects.start_report(store, "s-other", {"id": "c2"}, "box", "K:/x", "kai", "q") != cid


def test_the_direct_report_goes_from_running_to_latest_to_idle_and_leaves_archived_plans_out(store):
    # "start from latest active down to unactive ones" / "make the status and exclude the plan with archive status"
    _running(store)
    store.put_many({
        "plans/p3": {**store.get("plans/p3"), "status": "open", "updatedAt": "2026-12-01"},
        "plans/p4": {"id": "p4", "title": "plan 4 kept away", "project": "kai", "status": projects.PLAN_ARCHIVED, "updatedAt": "2026-12-29"},
        "commands/old2": {"id": "old2", "action": "start", "planId": "p2", "status": "done", "createdAt": "2026-12-27T01:00"},
        "commands/arch": {"id": "arch", "action": "start", "planId": "p4", "status": "running", "createdAt": "2026-12-29T02:00"},
        "planVersions/p2_v1": {"id": "p2_v1", "planId": "p2", "parts": {"steps": [{"id": "s1", "title": "One"}, {"id": "s2", "title": "Two"}]}},
        "plans/p2": {**store.get("plans/p2"), "current": 1},
        "planSteps/p2_s1": {"id": "p2_s1", "planId": "p2", "stepId": "s1", "state": "done"},
        "inbox/i2": {"id": "i2", "kind": "result", "planId": "p2", "status": "open", "title": "two is ready", "createdAt": "2026-12-27T02:00"},
        "inbox/i9": {"id": "i9", "kind": "result", "planId": "p4", "status": "open", "title": "archived card", "createdAt": "2026-12-29T02:00"},
    })
    assert [r["plan"]["id"] for r in projects.report_rows(store, "kai")] == ["p1", "p2", "p3"]   # running, latest, idle
    assert [r["plan"]["id"] for r in projects.running_plans(store, "kai")] == ["p1"]             # an archived plan's run counts for nothing
    text = projects.direct_report(store, "kai")
    lines = text.split("\n")
    assert lines[0].startswith("- Note: read from the dashboard's data and run log") and "3 open plans, 1 with a run going now" in lines[0]
    assert all(x.startswith(("- Waits for you: ", "- Open: ", "- Done: ", "- Note: ")) for x in lines)   # the form the panel folds
    opens = [x for x in lines if x.startswith("- Open: ")]
    assert opens[0] == "- Open: plan 1 · build · running now: building step two · no steps yet (plan p1)"
    assert opens[1] == "- Open: plan 2 · explore · steps 1 of 2 done · last work 2026-12-27 (plan p2)"
    assert opens[2] == "- Open: plan 3 · explore · no steps yet · last work 2026-12-01 (plan p3)"
    assert "- Waits for you: two is ready · plan 2 (card i2)" in lines and "- Done: 2026-12-27 two is ready · plan 2 (card i2)" in lines
    assert "plan 4" not in text and "archived card" not in text
    with pytest.raises(ValueError, match="Plan 'p4' of this project has no run going now"):   # never a reporter into an archived plan
        projects.start_report(store, "s-free", {"id": "c1"}, "box", "K:/x", "kai", "q", plan="p4")
    with pytest.raises(ValueError, match="Direct report of 2 projects") as e:                 # project="all": one answer, no run
        projects.start_report(store, "s-free", {"id": "c1"}, "box", "K:/x", "all", "q")
    assert 'Ask it with project_report(project="kai", plan="p1").' in str(e.value)
    assert str(e.value).index("## kai") < str(e.value).index(f"## {projects.HALL}")           # the project at work comes first
    assert not [c for c in store.find("commands") if c.get("reportBy")]


def test_usage_at_90_percent_sends_no_reporter(store):
    # the owner, 2026-12-31: "if usage is 90% then every report task just read log without sub agent swamp"
    _running(store)
    full = lambda: {"windows": [{"key": "five_hour", "label": "5-hour window", "percent": 40.0},
                                {"key": "seven_day", "label": "weekly, all models", "percent": 90.0}]}
    with pytest.raises(ValueError, match=r"^Usage cap: the weekly, all models window is at 90%") as e:
        projects.start_report(store, "s-free", {"id": "c1"}, "box", "K:/x", "kai", "q", usage=full)
    assert "- Note: read from the dashboard's data and run log" in str(e.value)
    with pytest.raises(ValueError, match=r"^Usage cap:") as e:                                  # "all": no reporter call named
        projects.start_report(store, "s-free", {"id": "c1"}, "box", "K:/x", "all", "q", usage=full)
    assert "Ask it with" not in str(e.value) and "Direct report of" in str(e.value)
    assert not [c for c in store.find("commands") if c.get("reportBy")]
    under = lambda: {"windows": [{"key": "five_hour", "label": "5-hour window", "percent": 89.9}]}
    def broken():
        raise ValueError("no Claude sign-in found on this PC")
    assert projects.usage_high(under) is None and projects.usage_high(broken) is None and projects.usage_high(None) is None
    assert projects.start_report(store, "s-free", {"id": "c1"}, "box", "K:/x", "kai", "q", usage=under)   # under the cap: sent


def test_the_report_is_read_from_the_runs_output_file(store, tmp_path):
    _running(store)
    cid = projects.start_report(store, "s-free", {"id": "c1"}, "box", "K:/x", "kai", "q")
    store.update(f"commands/{cid}", {"status": "done"})
    assert projects.report_state(store, cid, tmp_path)[0] == "failed"  # ended, no output file
    (tmp_path / f"{cid}.out").write_text('{"type":"system"}\n{"type":"result","result":"- latest work 2026-12-25 (dec:1)"}\n', encoding="utf-8")
    assert projects.report_state(store, cid, tmp_path) == ("done", "- latest work 2026-12-25 (dec:1)")
    (tmp_path / f"{cid}.out").write_text('{"type":"result","is_error":true,"result":"Not logged in"}\n', encoding="utf-8")
    assert projects.report_state(store, cid, tmp_path)[0] == "failed"
    store.update(f"commands/{cid}", {"status": "failed", "error": "Not a registered folder on this machine."})
    assert projects.report_state(store, cid, tmp_path) == ("failed", f"Reporter {cid} ended (failed) with no report: Not a registered folder on this machine.")
    store.put_many({"commands/plain": {"id": "plain", "action": "start", "status": "done"}})
    assert projects.report_state(store, "plain", tmp_path) == ("none", "No reporter plain.")


# -- the project's report without an ask (the owner, 2026-12-27: "I want the project avatar has their report with latest
# status display without need to ask"; "ok good build and push it now") ------------------------------------------------

def _busy(store):
    projects.ensure(store)
    store.put_many({
        "plans/p1": {**store.get("plans/p1"), "status": "open", "phase": "build", "current": 2, "sessionId": "lead", "cwd": "K:/w", "updatedAt": "2026-12-26"},
        "planVersions/p1_v2": {"id": "p1_v2", "planId": "p1", "parts": {"steps": [{"id": "s1", "title": "One", "does": "do one"}, {"id": "s2", "title": "Two"}, {"id": "s3", "title": "Three"}]}},
        "planSteps/p1_s1": {"id": "p1_s1", "planId": "p1", "stepId": "s1", "state": "done"},
        "planSteps/p1_s2": {"id": "p1_s2", "planId": "p1", "stepId": "s2", "state": "failed"},
        "commands/r1": {"id": "r1", "action": "start", "planId": "p1", "stepId": "s1", "sessionId": "lead", "status": "done", "createdAt": projects._now()},
        "commands/r2": {"id": "r2", "action": "start", "planId": "p1", "stepId": "s2", "sessionId": "dev1", "status": "failed", "createdAt": projects._now()},
        "commands/r3": {"id": "r3", "action": "check", "planId": "p1", "stepId": "s2", "sessionId": "qa1", "status": "running", "createdAt": projects._now(),
                        "headline": {"now": "checking s2"}},
        "inbox/i1": {"id": "i1", "kind": "result", "planId": "p1", "stepId": "s1", "status": "open", "title": "s1 done", "createdAt": "2026-12-26T01:00"},
        "inbox/i0": {"id": "i0", "kind": "result", "planId": "p1", "stepId": "s1", "status": "closed", "title": "s1 older", "createdAt": "2026-12-25T01:00"},
    })


def test_status_answers_plans_steps_agents_runs_and_waits_in_one_read(store):
    _busy(store)
    st = projects.status(store, "kai")
    p1 = next(p for p in st["plans"] if p["id"] == "p1")
    assert [(s["id"], s["state"], s["runs"], s["card"]) for s in p1["steps"]] == [("s1", "done", 1, "i1"), ("s2", "failed", 2, None), ("s3", "todo", 0, None)]
    assert p1["agents"] == {"Leader": 1, "Dev": 1, "QA": 1} and p1["runs"] == 3 and p1["phase"] == "build"
    assert p1["live"] == [{"id": "r3", "step": "s2", "now": "checking s2"}]
    assert [w["id"] for w in p1["waits"]] == ["i1"] and [w["id"] for w in st["waits"]] == ["i1"]
    assert st["newest"]["id"] == "i1" and st["runs24"] == {"done": 1, "failed": 1, "running": 1} and st["report"]["direct"] is True
    assert [p["id"] for p in st["plans"]] == ["p1"]  # only open plans
    with pytest.raises(ValueError, match="No project"):
        projects.status(store, "gone")


def test_many_answers_every_projects_status_in_one_call_and_a_bad_one_in_its_place(store):
    """The Total report reads every project's status in one round trip (the owner, 2026-12-31: "this page can select
    plan/project report details as change channel in the machine screen")."""
    from agent_bridge.dataapi import DataApi

    _busy(store)
    api = DataApi(store, sleep=lambda x: None)
    got = api.answer({"op": "many", "calls": [{"op": "projectStatus", "project": "kai"}, {"op": "projectStatus", "project": "gone"},
                                              {"op": "count", "coll": "plans"}]})["results"]
    assert len(got) == 3 and got[0]["status"]["project"] == "kai" and [p["id"] for p in got[0]["status"]["plans"]] == ["p1"]
    assert "No project" in got[1]["error"] and got[2]["count"] == 3


def test_a_runs_end_sends_no_reporter_and_the_panel_gets_the_direct_report(store):
    # the owner, 2026-12-29: "no run sub agent for all plans"; before, a project's last run sent one reporter per hour
    _busy(store)
    assert projects.run_ended(store, {**store.get("commands/r2"), "model": "claude-opus-5-5"}) == ""
    store.update("commands/r3", {"status": "done"})
    assert projects.run_ended(store, {**store.get("commands/r3"), "machine": "box", "model": "claude-opus-5-5"}) == ""
    assert not [c for c in store.find("commands") if c.get("reportBy")] and store.get("projectReports/kai") is None
    rep = projects.status(store, "kai")["report"]
    assert rep["direct"] is True and rep["costUsd"] == 0.0 and rep["at"]
    assert "- Open: plan 1 · build · steps 1 of 3 done, 1 failed · last work" in rep["text"]
    assert "- Waits for you: s1 done · plan 1 (card i1)" in rep["text"] and "- Done: 2026-12-26 s1 done · plan 1 (card i1)" in rep["text"]


def test_an_answer_run_inherits_its_parent_sessions_project(store):
    """The owner, 2026-12-30: "review message not inherit the project from parent fix and push it"."""
    projects.ensure(store)
    pid = projects.create(store, "Dash")
    store.put_many({
        "commands/a1": {"id": "a1", "action": "start", "sessionId": "s1", "project": pid, "createdAt": "2026-12-29T01"},
        "commands/b1": {"id": "b1", "action": "message", "sessionId": "s2", "freshFrom": "s1", "createdAt": "2026-12-29T02"},
        "commands/f1": {"id": "f1", "action": "start", "sessionId": "s9", "createdAt": "2026-12-29T01"},
    })
    answer = {"id": "x", "action": "message", "sessionId": "s1", "inboxId": "i1", "status": "new"}
    assert projects.inherited(store, answer) == pid
    assert projects.inherited(store, {**answer, "sessionId": "s2"}) == pid  # a fresh handoff reads the session it came from
    assert projects.inherited(store, {**answer, "sessionId": "s9"}) == ""   # a free session stays free
    assert projects.inherited(store, {**answer, "planId": "p1"}) == ""      # a plan decides
    store.put_many({"plans/p2": {"id": "p2", "project": pid, "sessionId": "s9"}})
    assert projects.inherited(store, {**answer, "sessionId": "s9"}) == pid  # the session's plan's project


# -- a project put away (the owner, 2026-12-28) ------------------------------------------------------------------------
def test_an_archived_project_keeps_everything_and_takes_no_new_work_until_it_is_back(store):
    from test_inbox import make

    projects.ensure(store)
    b = projects.create(store, "B")
    projects.move_plan(store, "p2", b)
    assert projects.owner(store, "archive", project=b) == f"project {b} archived"
    assert projects.get(store, b)["archivedAt"]
    assert [p["id"] for p in projects.plans_of(store, b)] == ["p2"] and len(projects.records_of(store, b)) == 1
    assert f"- {b}: B (archived)" in projects.project_map(store)
    for refused in (lambda: projects.archive(store, b), lambda: projects.set_default(store, b), lambda: projects.move_plan(store, "p1", b),
                    lambda: projects.move_session(store, "s-1", b), lambda: make(store).plan_start("new", parts={"goal": "g"}, project=b)):
        with pytest.raises(ValueError, match="is archived"):
            refused()
    projects.move_plan(store, "p2", "kai")  # out of it is fine
    projects.rename(store, b, "B2")
    projects.owner(store, "unarchive", project=b)
    assert not projects.get(store, b)["archivedAt"]
    projects.move_plan(store, "p1", b)


def test_the_default_a_built_in_and_a_project_at_work_are_never_archived(store):
    projects.ensure(store)
    b = projects.create(store, "B")
    with pytest.raises(ValueError, match="default"):
        projects.archive(store, "kai")
    with pytest.raises(ValueError, match="built in"):
        projects.archive(store, projects.HALL)
    run(store, "r1", project=b, sessionId="s-1", action="start", status="waiting")
    with pytest.raises(ValueError, match="1 run going or waiting"):
        projects.archive(store, b)
    store.update("commands/r1", {"status": "done"})
    projects.move_plan(store, "p1", b)
    run(store, "k1", planId="p1", action="step_check", status="running")
    with pytest.raises(ValueError, match="1 run going or waiting"):
        projects.archive(store, b)
    store.update("commands/k1", {"status": "done"})
    store.put_many({"planChains/p1": {"id": "p1", "planId": "p1", "state": "on"}})  # Run all, between two steps
    with pytest.raises(ValueError, match="Run all is on"):
        projects.archive(store, b)
    store.update("planChains/p1", {"state": "stopped"})
    run(store, "rep", project=b, action="start", status="running", reportBy="auto")
    run(store, "own", project=b, action="projects", status="running")
    projects.archive(store, b)
    assert f"{b}:" not in projects.direct_all(store) and "## B" not in projects.direct_all(store)  # and it is in no report


def test_a_fork_with_no_project_goes_to_the_default_when_kai_is_archived(store):
    projects.ensure(store)
    b = projects.create(store, "B")
    projects.set_default(store, b)
    projects.archive(store, "kai")
    store.put_many({"plans/f1": {"id": "f1", "title": "Fork 1 of plan 1", "createdAt": "2026-12-20"}})
    projects.ensure(store)
    assert store.get("plans/f1")["project"] == b
