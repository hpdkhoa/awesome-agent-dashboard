import json

import pytest

from agent_bridge.dataapi import DataApi
from agent_bridge.files import Files, serve
from agent_bridge.localdb import LocalDeletedFeed, LocalStore, RemoteStore, command_feed
from test_files import call, verify
from test_inbox import FakeStore


def store_at(tmp_path):
    return LocalStore(tmp_path / "data.sqlite")


def test_the_firestore_calls_work_on_the_local_file(tmp_path):
    s = store_at(tmp_path)
    assert s.get("commands/a") is None and s.update("commands/a", {"x": 1}) is False  # a missing document is not made
    s.put_many({"commands/a": {"id": "a", "status": "new", "createdAt": "2"}, "commands/b": {"id": "b", "status": "done", "createdAt": "1"},
                "commands/c": {"id": "c", "status": "waiting"}})
    assert s.update("commands/a", {"status": "running", "pid": 5}) and s.get("commands/a") == {"id": "a", "status": "running", "createdAt": "2", "pid": 5}
    assert [d["id"] for d in s.where("commands", "status", "done")] == ["b"]
    assert {d["id"] for d in s.query("commands", "status", "IN", ["running", "waiting"])} == {"a", "c"}
    assert [d["id"] for d in s.query("commands", order="createdAt")] == ["a", "b"]  # newest first; c has no createdAt: left out
    assert [d["id"] for d in s.query("commands", "createdAt", "GREATER_THAN_OR_EQUAL", "2")] == ["a"]
    assert [d["id"] for d in s.find("commands", None, "createdAt", True, 1)] == ["a"]
    assert [d["id"] for d in s.find("commands", None, "createdAt", True, 10, after=["2", "a"])] == ["b"]  # the page after a cursor
    s.merge("planHarness/p", {"items": {"h1": {"ok": True}}})
    s.merge("planHarness/p", {"items": {"h2": {"ok": False}}})
    assert s.get("planHarness/p") == {"items": {"h1": {"ok": True}, "h2": {"ok": False}}}  # maps merge deep
    s.delete("commands/b")
    assert s.get("commands/b") is None and s.count("commands") == 2
    again = store_at(tmp_path)  # another process opens the same file
    assert again.get("commands/a")["pid"] == 5


def test_changes_feed_and_local_feeds(tmp_path):
    s = store_at(tmp_path)
    feed, gone = command_feed(s, ["new", "waiting"]), LocalDeletedFeed(s)
    assert feed.current() == [] and gone.paths() == set()
    s.put_many({"commands/a": {"status": "new"}, "meta/deleted": {"paths": {"sessions/x": "d"}}})
    assert feed.current() == [{"status": "new", "id": "a"}] and gone.paths() == {"sessions/x"}
    seq = s.seq()
    s.update("commands/a", {"status": "running"})
    s.delete("meta/deleted")
    last, changed = s.changes(seq)
    assert last == seq + 2 and {(c["path"], c["op"]) for c in changed} == {("commands/a", "set"), ("meta/deleted", "delete")}
    assert feed.current() == []


def test_data_api_and_remote_store(tmp_path):
    s = store_at(tmp_path)
    api = DataApi(s, sleep=lambda x: None)
    assert api.answer({"op": "set", "path": "inbox/q1", "data": {"id": "q1", "status": "open", "createdAt": "1"}}) == {"ok": True}
    assert api.answer({"op": "update", "path": "inbox/q1", "fields": {"status": "answered"}}) == {"ok": True}
    assert api.answer({"op": "update", "path": "inbox/nope", "fields": {"x": 1}}) == {"ok": False}
    found = api.answer({"op": "find", "coll": "inbox", "filters": [["status", "in", ["answered"]]], "order": "createdAt", "limit": 10})
    assert found == {"docs": [{"id": "q1", "data": {"id": "q1", "status": "answered", "createdAt": "1"}}]}
    seq = api.answer({"op": "seq"})["seq"]
    api.answer({"op": "batch", "writes": [{"op": "set", "path": "inbox/q2", "data": {"id": "q2"}}, {"op": "delete", "path": "inbox/q1"}]})
    ch = api.answer({"op": "changes", "since": seq, "wait": 0})
    # inbox/q1 goes to the trash (2026-12-15): its trash entry is a third change
    assert ch["seq"] == seq + 3 and {(c["path"].split("/")[0], c["op"]) for c in ch["changes"]} == {
        ("inbox", "set"), ("inbox", "delete"), ("trash", "set")}
    assert api.answer({"op": "changes", "since": ch["seq"], "wait": 0})["changes"] == []
    assert api.answer({"op": "many", "calls": [{"op": "count", "coll": "inbox"}, {"op": "get", "path": "inbox/q2"}]}) == {
        "results": [{"count": 1}, {"doc": {"id": "q2"}}]}
    for bad in ({"op": "get", "path": "a/b/c"}, {"op": "find", "coll": ""}, {"op": "x"}):
        with pytest.raises(ValueError):
            api.answer(bad)
    # over HTTP, owner only; another machine's bridge uses the same calls through RemoteStore
    srv = serve(Files([("work", str(tmp_path))], verify), ["https://agent.example.com"], 0, data=api)
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    try:
        assert call(base, "/data", {"op": "count", "coll": "inbox"}, token="guest")[0] == 401
        status, _, body = call(base, "/data", {"op": "count", "coll": "inbox"})
        assert status == 200 and json.loads(body) == {"count": 1}
        assert call(base, "/data", {"op": "x"})[0] == 400

        class Sess:
            def token(self):
                return "owner"

        r = RemoteStore(base, Sess())
        r.check_owner()
        r.put_many({"commands/r1": {"id": "r1", "status": "new"}})
        assert r.update("commands/r1", {"status": "running"}) and not r.update("commands/none", {"a": 1})
        assert r.get("commands/r1") == {"id": "r1", "status": "running"} and r.where("commands", "status", "running") == [{"id": "r1", "status": "running"}]
        assert command_feed(r, ["running"]).current() == [{"id": "r1", "status": "running"}]
        r.delete("commands/r1")
        assert r.get("commands/r1") is None and s.get("commands/r1") is None
    finally:
        srv.shutdown()


def test_a_box_registers_itself_and_never_touches_plugged(tmp_path):
    from agent_bridge.registry import KEEPALIVE_SECONDS, Registry

    fs, now = FakeStore(), [1000.0]
    r = Registry(fs, "linux", "https://linux.example.com", "local", clock=lambda: now[0])
    assert r.step() == "registered as box linux at https://linux.example.com"
    d = fs.docs["bridges/linux"]
    assert d["plugged"] is True and d["db"] == "local" and d["url"] == "https://linux.example.com" and d["seenAt"]
    fs.docs["bridges/linux"]["plugged"] = False  # the owner unplugs it on the page
    assert r.step() is None  # inside the keepalive: no write
    now[0] += KEEPALIVE_SECONDS
    seen = d["seenAt"]
    r.step()
    assert fs.docs["bridges/linux"]["plugged"] is False and fs.docs["bridges/linux"]["seenAt"] != seen  # still unplugged, seen again
    assert Registry(fs, "pc", "", "local").step() is None  # no address: nothing to register


def test_the_file_can_be_moved_after_use(tmp_path):
    import os

    s = LocalStore(tmp_path / "a.importing")
    s.put_many({"plans/p": {"id": "p"}})
    assert s.get("plans/p") and s.count("plans") == 1 and s.seq() == 1
    s.settle()
    os.replace(tmp_path / "a.importing", tmp_path / "data.sqlite")  # no connection left open (Windows refuses otherwise)
    assert LocalStore(tmp_path / "data.sqlite").get("plans/p") == {"id": "p"}


def test_a_pick_answers_only_the_named_fields(tmp_path):
    """The owner, 2026-12-24: "Fix all" on "The answer still carries whole plan versions (142 KB sent, about 10 KB needed)"."""
    s = store_at(tmp_path)
    v = {"id": "p_v2", "planId": "p", "n": 2, "text": "x" * 5000, "madeBy": {"sessionId": "s1", "runId": "r1"},
         "parts": {"steps": [{"id": "s1", "title": "One", "body": "long"}, {"id": "s2", "title": "Two", "body": "long"}, "odd"], "rules": ["r"]}}
    s.put_many({"planVersions/p_v2": v, "planVersions/p_v1": {**v, "id": "p_v1", "n": 1}, "planVersions/q_v1": {"id": "q_v1", "planId": "q", "n": 1}})
    api = DataApi(s, sleep=lambda x: None)
    pick = ["parts.steps.id", "parts.steps.title", "n", "madeBy.runId", "nope.deep"]
    slim = {"parts": {"steps": [{"id": "s1", "title": "One"}, {"id": "s2", "title": "Two"}, {}]}, "n": 2, "madeBy": {"runId": "r1"}}
    assert api.answer({"op": "get", "path": "planVersions/p_v2", "pick": pick}) == {"doc": slim}  # items keep their order and count
    assert api.answer({"op": "get", "path": "planVersions/p_v2"}) == {"doc": v}  # no pick: the whole record, as before
    assert api.answer({"op": "get", "path": "planVersions/none", "pick": pick}) == {"doc": None}
    assert api.answer({"op": "get", "path": "planVersions/q_v1", "pick": pick}) == {"doc": {"n": 1}}  # a field it lacks is left out
    found = api.answer({"op": "find", "coll": "planVersions", "filters": [["planId", "==", "p"]], "order": "n", "pick": ["n"]})
    assert found == {"docs": [{"id": "p_v2", "data": {"n": 2}}, {"id": "p_v1", "data": {"n": 1}}]}
    many = api.answer({"op": "many", "calls": [{"op": "get", "path": "planVersions/p_v2", "pick": ["n"]}, {"op": "get", "path": "planVersions/q_v1"}]})
    assert many == {"results": [{"doc": {"n": 2}}, {"doc": {"id": "q_v1", "planId": "q", "n": 1}}]}
    for bad in ([], "n", ["a b"], ["a..b"], ["$.x"], ["n"] * 25, [1]):
        with pytest.raises(ValueError):
            api.answer({"op": "get", "path": "planVersions/p_v2", "pick": bad})
    assert s.get("planVersions/p_v2") == v  # a pick never changes what is stored
