"""The lookup table of the local database (agent_bridge/lookup.py). The owner, 2026-12-24: "can we create a lookup table
to pre-filter and faster the search? with index for the projects and enough data to display. Follow up with stored
procedure and noted down data so later anything touch or change can look it up?"; picks (question 21a906da): "A. Every
record of a project", "A. Triggers and views inside the database", "A. In the database, a page made from it, and a
test", "A. Plan versions now, others when measured slow"."""
import json
import re
import sqlite3
from pathlib import Path

import pytest

from agent_bridge import lookup
from agent_bridge.dataapi import DataApi, picked
from agent_bridge.localdb import LocalStore, matches

REPO = Path(__file__).resolve().parents[2]
ZERO = {"look_missing": 0, "look_extra": 0, "show_missing": 0, "show_extra": 0}


def right(s) -> bool:
    c = s.look_check()
    return {k: c[k] for k in ZERO} == ZERO


def whole(path, coll, filters):
    """The search the old way: every record of the collection is read and checked."""
    db = sqlite3.connect(path)
    try:
        return sorted(i for i, x in db.execute("SELECT id, data FROM docs WHERE coll = ?", (coll,)) if matches(json.loads(x), filters))
    finally:
        db.close()


def version(plan, n, steps=2, **more):
    return {"id": f"{plan}_v{n}", "planId": plan, "n": n, "parent": n - 1, "note": "note " * 3, "createdAt": f"2026-12-{n:02d}", "text": "x" * 4000,
            "parts": {"goal": "g" * 900, "steps": [{"id": f"s{k}", "title": f"Step {k}", "body": "b" * 500} for k in range(steps)]}, **more}


def filled(tmp_path):
    s = LocalStore(tmp_path / "data.sqlite")
    s.put_many({
        "plans/p1": {"id": "p1", "project": "alpha", "sessionId": "sA", "current": 2}, "plans/p2": {"id": "p2", "project": "", "current": 1},
        "planVersions/p1_v1": version("p1", 1), "planVersions/p1_v2": version("p1", 2, 3, phase="build"), "planVersions/p2_v1": version("p2", 1, 0),
        "planVersions/odd_v1": {"id": "odd_v1", "planId": "ghost", "n": 1, "parts": {"steps": ["text", {"id": "s0"}, None]}},
        "planVersions/bare_v1": {"id": "bare_v1", "planId": "ghost", "n": "1", "parts": "none"},
        "commands/c1": {"id": "c1", "planId": "p1", "sessionId": "sA", "status": "new"}, "commands/c2": {"id": "c2", "sessionId": "sB", "status": "done"},
        "commands/c3": {"id": "c3", "sessionId": "sB", "status": "waiting", "planId": None, "tags": ["a"]},
        "commands/c4": {"id": "c4", "sessionId": "sC", "status": 1, "project": "gamma"}, "commands/c5": {"id": "c5", "status": True, "forkOf": {"planId": "p1"}},
        "sessionLinks/sB": {"id": "sB", "project": "beta"}, "sessionLinks/sA": {"id": "sA", "project": "beta"}, "sessionLinks/sC": {"id": "sC", "project": ""},
        "sessions/sB": {"id": "sB", "title": "t"}, "inbox/i1": {"id": "i1", "planId": "p2", "status": "open", "kind": "ask"},
        "records/r1": {"id": "r1", "project": "alpha", "type": "dec", "area": "x" * 300},
    })
    return s


def test_every_search_gives_what_a_read_of_the_whole_collection_gives(tmp_path):
    s = filled(tmp_path)
    assert right(s) and s.look_check()["version"] == lookup.VERSION
    for coll, filters in [("commands", [("status", "EQUAL", "new")]), ("commands", [("status", "IN", ["new", "waiting", "nope"])]), ("commands", [("status", "==", 1)]),
                          ("commands", [("status", "==", True)]), ("commands", [("status", "IN", [])]), ("commands", [("sessionId", "==", "sB"), ("status", "==", "done")]),
                          ("commands", [("planId", "==", None)]), ("commands", [("planId", "==", "p1")]), ("commands", [("status", "!=", "new")]),
                          ("commands", [("forkOf.planId", "==", "p1")]), ("commands", [("tags", "ARRAY_CONTAINS", "a")]), ("commands", [("sessionId", "==", "x" * 300)]),
                          ("planVersions", [("planId", "==", "p1"), ("n", "==", 2)]), ("planVersions", [("n", "==", 1)]), ("planVersions", [("n", "==", "1")]),
                          ("records", [("area", "==", "x" * 300)]), ("records", [("type", "==", "dec")]), ("nothing", [("planId", "==", "p1")]), ("commands", None)]:
        assert sorted(d["__id"] for d in s.find(coll, filters, with_id=True)) == whole(s.path, coll, filters), (coll, filters)
    assert [d["n"] for d in s.find("planVersions", [("planId", "==", "p1")], "n", True, 1)] == [2]  # order and limit as before


def test_the_lookup_follows_every_write_whoever_writes(tmp_path):
    s = filled(tmp_path)
    s.update("commands/c1", {"status": "running"})
    s.merge("commands/c2", {"planId": "p2"})
    s.swap("inbox/i1", s.get("inbox/i1"), {"id": "i1", "planId": "p1", "status": "answered"})
    s.delete("commands/c3")
    s.put_many({"commands/c1": {"id": "c1", "status": "done"}, "planVersions/p1_v2": version("p1", 2, 5)})  # an upsert over a record that is there
    assert right(s)
    assert [d["id"] for d in s.where("commands", "status", "running")] == [] and {d["id"] for d in s.where("commands", "status", "done")} == {"c1", "c2"}
    db = sqlite3.connect(s.path)  # a writer that knows nothing of the lookup (older code, a script): the triggers still keep it
    db.execute("INSERT INTO docs (path, coll, id, data, at) VALUES ('commands/raw', 'commands', 'raw', ?, 1)", (json.dumps({"id": "raw", "status": "new", "planId": "p1"}),))
    db.execute("UPDATE docs SET data = ? WHERE path = 'commands/c2'", (json.dumps({"id": "c2", "status": "new"}),))
    db.execute("DELETE FROM docs WHERE path = 'planVersions/p2_v1'")
    db.commit()
    db.close()
    assert right(s) and {d["id"] for d in s.where("commands", "status", "new")} == {"raw", "c2"}
    assert s.shown("planVersions/p2_v1") == (True, None)


def test_every_record_of_a_project_and_a_move_takes_them_along(tmp_path):
    s = filled(tmp_path)
    of = lambda pj, coll: sorted(d["__id"] for d in s.find(coll, [("@project", "==", pj)], with_id=True))
    assert of("alpha", "plans") == ["p1"] and of("alpha", "planVersions") == ["p1_v1", "p1_v2"] and of("alpha", "commands") == ["c1"]  # by its plan
    assert of("kai", "plans") == ["p2"] and of("kai", "inbox") == ["i1"]  # a plan with no project counts in the default project
    assert of("beta", "commands") == ["c2", "c3"] and of("beta", "sessions") == ["sB"]  # no plan: by its session
    assert of("gamma", "commands") == ["c4"] and of("alpha", "records") == ["r1"]  # its own project wins
    assert sorted(d["__id"] for d in s.find("commands", [("@project", "IN", ["alpha", "gamma"]), ("status", "==", "new")], with_id=True)) == ["c1"]
    s.update("plans/p1", {"project": "delta"})  # the plan moves: its versions and runs follow
    assert of("alpha", "planVersions") == [] and of("delta", "planVersions") == ["p1_v1", "p1_v2"] and of("delta", "commands") == ["c1"]
    s.put_many({"sessionLinks/sB": {"id": "sB", "project": "alpha"}})  # the session moves
    assert of("beta", "commands") == [] and of("alpha", "commands") == ["c2", "c3"] and of("alpha", "sessions") == ["sB"]
    s.delete("plans/p1")  # the plan is gone: its run falls back to its session's project
    assert of("delta", "commands") == [] and of("beta", "commands") == ["c1"]
    s.put_many({"plans/p1": {"id": "p1", "project": "alpha"}})  # and back (a restore from the trash)
    assert of("alpha", "planVersions") == ["p1_v1", "p1_v2"] and right(s)
    db = sqlite3.connect(s.path)
    assert db.execute("SELECT COUNT(*) FROM project_records WHERE project = 'alpha' AND coll = 'planVersions'").fetchone()[0] == 2  # the view
    db.close()
    with pytest.raises(ValueError):
        s.find("commands", [("@project", ">=", "a")])
    api = DataApi(s, sleep=lambda x: None)  # the Projects page asks the counts of everything in a project
    assert api.answer({"op": "count", "project": "alpha"}) == {"count": 9, "by": {"commands": 3, "plans": 1, "planVersions": 2, "records": 1, "sessions": 1, "sessionLinks": 1}}  # c1 by its plan, c2 c3 by their session
    assert api.answer({"op": "count", "project": "nobody"}) == {"count": 0, "by": {}}
    assert api.answer({"op": "many", "calls": [{"op": "count", "project": "kai"}]}) == {"results": [{"count": 3, "by": {"inbox": 1, "planVersions": 1, "plans": 1}}]}


def test_a_display_row_answers_a_pick_as_the_whole_record_would(tmp_path):
    s = filled(tmp_path)
    api = DataApi(s, sleep=lambda x: None)
    names = list(lookup.SHOWN["planVersions"][0])
    opened = []
    get = s.get
    s.get = lambda path: (opened.append(path), get(path))[1]
    for vid in ("p1_v1", "p1_v2", "p2_v1", "odd_v1", "bare_v1", "none_v9"):
        full = get("planVersions/" + vid)
        for pick in (names, ["parts.steps.id", "parts.steps.title"], ["n", "phase", "note"]):
            assert api.answer({"op": "get", "path": "planVersions/" + vid, "pick": pick}) == {"doc": picked(full, [p.split(".") for p in pick])}, (vid, pick)
    assert opened == []  # no whole version was opened
    assert api.answer({"op": "get", "path": "planVersions/p1_v1", "pick": ["text"]})["doc"] == {"text": "x" * 4000} and opened == ["planVersions/p1_v1"]
    found = api.answer({"op": "find", "coll": "planVersions", "filters": [["planId", "==", "p1"]], "order": "n", "pick": ["n", "parts.steps.id"]})
    assert found == {"docs": [{"id": "p1_v2", "data": {"n": 2, "parts": {"steps": [{"id": "s0"}, {"id": "s1"}, {"id": "s2"}]}}},
                              {"id": "p1_v1", "data": {"n": 1, "parts": {"steps": [{"id": "s0"}, {"id": "s1"}]}}}]}
    assert len(json.dumps(s.shown("planVersions/p1_v2")[1])) < 400 < len(json.dumps(get("planVersions/p1_v2")))
    db = sqlite3.connect(s.path)
    assert db.execute("SELECT planId, n, phase FROM plan_version_rows WHERE path = 'planVersions/p1_v2'").fetchone() == ("p1", 2, "build")  # the view
    db.close()


def test_older_code_meets_a_newer_lookup_and_an_older_lookup_is_built_again(tmp_path):
    s = filled(tmp_path)
    db = sqlite3.connect(s.path, isolation_level=None)
    db.execute("UPDATE kv SET v = ? WHERE k = 'look'", (str(lookup.VERSION + 1),))  # a newer code built it: this code leaves it alone
    db.execute("DELETE FROM look WHERE field = 'status'")  # and may not trust it: the newer one may hold other rows
    assert [d["id"] for d in s.where("commands", "status", "new")] == ["c1"]  # searched the old way: right
    assert db.execute("SELECT COUNT(*) FROM look WHERE field = 'status'").fetchone()[0] == 0  # not rebuilt by older code
    with pytest.raises(ValueError):
        s.find("commands", [("@project", "==", "alpha")])  # says so, never an empty answer
    assert DataApi(s, sleep=lambda x: None).answer({"op": "get", "path": "planVersions/p1_v1", "pick": ["n"]}) == {"doc": {"n": 1}}  # from the whole record
    db.execute("UPDATE kv SET v = '0' WHERE k = 'look'")  # an older one: built again in one step
    assert [d["id"] for d in s.where("commands", "status", "new")] == ["c1"] and right(s) and s.look_check()["version"] == lookup.VERSION
    db.execute("DELETE FROM look WHERE field = 'status'")
    assert s.look_check()["look_missing"] > 0  # the check sees a lookup that misses rows
    lookup.rebuild(db)
    db.close()
    assert right(s)
    LocalStore(s.path)  # opened again: nothing is built twice
    assert right(s)


SEARCH = [re.compile(r"\.(?:where|query)\(\s*\"\w+\",\s*\"([\w.@]+)\""), re.compile(r"\(\"([\w.@]+)\",\s*\"(?:EQUAL|==|IN|in|NOT_EQUAL|!=|ARRAY_CONTAINS|GREATER_THAN\w*|LESS_THAN\w*|>=|<=|>|<)\""),
          re.compile(r"\[\"([\w.@]+)\",\s*\"(?:EQUAL|==|IN|in)\"")]
WEB = re.compile(r"\b(?:where|orderBy)\(\"([\w.@]+)\"")


def test_every_searched_field_is_noted():
    """A search by a field that is noted nowhere fails here: add it to lookup.KEYS (purpose, readers, VERSION + 1) or to
    lookup.NOT_KEYED with why (the owner: "noted down data so later anything touch or change can look it up")."""
    seen: dict[str, str] = {}
    for f in sorted((REPO / "bridge" / "agent_bridge").glob("*.py")):
        if f.name in ("lookup.py", "localdb.py"):  # localdb.py names the operators, it searches nothing itself
            continue
        text = f.read_text(encoding="utf-8")
        for rx in SEARCH:
            for m in rx.finditer(text):
                seen.setdefault(m.group(1), f.name)
    for f in sorted((REPO / "web" / "src").glob("*.ts*")):
        for m in WEB.finditer(f.read_text(encoding="utf-8")):
            seen.setdefault(m.group(1), f.name)
    assert len(seen) >= 15, seen  # the scan reads the searches (it found the known ones)
    assert {"planId", "sessionId", "status"} <= set(seen)
    missing = {k: v for k, v in seen.items() if k not in lookup.KEYS and k not in lookup.NOT_KEYED}
    assert not missing, f"searched but noted nowhere (lookup.py KEYS or NOT_KEYED): {missing}"
    assert not set(lookup.KEYS) & set(lookup.NOT_KEYED)


def test_the_note_in_the_database_and_the_page_made_from_it(tmp_path):
    s = LocalStore(tmp_path / "data.sqlite")
    db = sqlite3.connect(s.path)
    try:
        assert {f: (a, b) for f, a, b in db.execute("SELECT field, purpose, readers FROM look_keys")} == lookup.KEYS
        assert all(a.strip() and b.strip() for a, b in lookup.KEYS.values())
        assert {c for (c,) in db.execute("SELECT coll FROM look_shown")} == set(lookup.SHOWN)
        page = (REPO / "docs" / "DATA.md").read_text(encoding="utf-8")
        assert page == lookup.render(db), "docs/DATA.md is old: run  python -m agent_bridge.lookup  in bridge/"
    finally:
        db.close()
    for key in lookup.KEYS:
        assert f"`{key}`" in page
