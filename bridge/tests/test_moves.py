"""Choose, continue, go back, put in real folder, undo, join (moves.py, puts.py, joins.py; plan 765e20f1 s3; the owner,
2026-11-30: "so I can choose which branch with the report I think good and continue the run, also work with backward move
too"; "A button, only yours."; "You pick per file."; "Keep the old files."; "do like git merge and do test after merged, the
merge should do by context read or need to tell me before any action")."""
import json
import os
import random
import subprocess
from pathlib import Path

import pytest

from agent_bridge import copies, moves, puts, results
from agent_bridge.inbox import Inbox
from test_copies import go, put, rec, send, sh, tree, world  # noqa: F401 (world: the fixture)
from test_stepcheck import REP

LIVE = "OWNER_FEEDBACK.md"


@pytest.fixture
def w(world):  # noqa: F811
    steps = [{"id": s, "title": s, "does": "d", "check": "c"} for s in ("S1", "S2", "S3")]
    world.store.put_many({"planVersions/p1_v1": {"parts": {"steps": steps}}})
    return world


def ran(w, cid, step, files=None, **f):
    """One run of a step that writes files in its copy and reports."""
    send(w, cid, "nothing", step, **f)
    c, = go(w, cid)
    assert c["status"] == "done", c
    return reported(w, cid, step, files)


def reported(w, cid, step, files=None):
    r = rec(w, cid, step)
    if r:
        put(Path(r["cwd"]), files or {})
    w.store.update(f"commands/{cid}", {"status": "running"})
    ib = Inbox(w.store, "PC", w.runs.roots, w.store.get(f"commands/{cid}")["sessionId"], str(w.work))
    due = w.store.get("plans/p1").get("reviseDue") or {}
    for s in list(due):
        ib.plan_revise("p1", s, "stays")
    ib.step_update("p1", step, "failed", f"report of {cid}")
    w.store.update(f"commands/{cid}", {"status": "done"})
    return f"p1_{step}_{cid}"


def press(w, **f):
    n = f"btn{len(w.store.docs)}"
    w.store.put_many({f"commands/{n}": {"id": n, "machine": "PC", "status": "new", "planId": "p1", "createdAt": "2026-11-30T15", **f}})
    for _ in range(200):
        w.runs.step()
        for t in list(w.runs.copies.ends):
            t.join()
        c = w.store.get(f"commands/{n}")
        if c["status"] not in ("new", "running"):
            return c
    raise AssertionError(c)


def move(w, kind, rid, **f):
    return press(w, action="move", move=kind, resultId=rid, **f)


def new_run(w, step, seen):
    c = next(c for c in w.store.where("commands", "planId", "p1") if c.get("stepId") == step and c["id"] not in seen and c["action"] == "message")
    go(w, c["id"])
    return c["id"]


def ids(w):
    return {c["id"] for c in w.store.where("commands", "planId", "p1")}


def shown(w, step):
    d = w.store.get(f"planSteps/p1_{step}") or {}
    return d.get("resultId"), d.get("state")


def frozen(w, *rids):
    return json.dumps([[w.store.get(f"planResults/{r}"), tree(Path(w.store.get(f"planCopies/{r}")["path"]))] for r in rids], sort_keys=True)


# --- choose and continue
def test_continue_from_run_2_starts_from_run_2s_files_and_run_1_stays(w):
    r1 = ran(w, "a1", "S1", {"x.txt": "run 1", "a.py": "one"})
    r2 = ran(w, "a2", "S1", {"x.txt": "run 2", "only2.txt": "2"}, fromResults=[])
    r3 = ran(w, "a3", "S1", {"x.txt": "run 3"}, fromResults=[])
    before, real = frozen(w, r1, r2, r3), tree(w.code)
    seen = ids(w)
    c = move(w, "continue", r2, next="S2")
    assert c["status"] == "done", c
    n = new_run(w, "S2", seen)
    got = rec(w, n, "S2")
    assert Path(got["cwd"], "x.txt").read_text() == "run 2" and Path(got["cwd"], "only2.txt").read_text() == "2"
    assert Path(got["cwd"], "a.py").read_text() == "print('edited')\n"  # not run 1's
    assert w.store.get(f"planResults/p1_S2_{n}")["from"] == [r2] and got["start"] == [r2] and shown(w, "S1")[0] == r2
    assert frozen(w, r1, r2, r3) == before and tree(w.code) == real
    k = w.store.get(f"commands/{n}")
    assert k["freshFrom"] == "sess-a2" and "starts from S1 run 2, chosen by the owner" in k["prompt"]
    assert [m["kind"] for m in w.store.where("planMoves", "planId", "p1")] == ["continue"]


def test_the_next_run_starts_from_the_chosen_results_copy_without_a_button_too(w):
    ran(w, "a1", "S1", {"x.txt": "one"})
    ran(w, "b1", "S2", {"y.txt": "two"})
    ran(w, "c1", "S3")
    assert Path(rec(w, "c1", "S3")["cwd"], "x.txt").read_text() == "one" and Path(rec(w, "c1", "S3")["cwd"], "y.txt").read_text() == "two"
    assert rec(w, "a1")["start"] == [] and rec(w, "c1", "S3")["start"] == ["p1_S2_b1"]


def test_the_copy_of_a_copy_keeps_the_runs_commits_on_a_branch_of_its_own(w):
    origin = w.tmp / "origin.git"
    sh(w.tmp, "init", "-q", "--bare", "-b", "main", str(origin))
    sh(w.code, "remote", "add", "origin", str(origin))
    put(w.code / ".git" / "hooks", {"pre-push": "#!/bin/sh\necho OWN >&2\n"})
    ran(w, "a1", "S1", {"x.txt": "one"})
    one = rec(w, "a1")["cwd"]
    sh(one, "add", "-A")
    sh(one, "commit", "-qm", "run one's work")
    ran(w, "b1", "S2", {"y.txt": "two"})
    two = rec(w, "b1", "S2")
    assert sh(two["cwd"], "log", "-1", "--format=%s") == "run one's work" and two["folders"][0]["branch"] == "plan-p1-S2-run-1"
    sh(two["cwd"], "add", "-A")
    sh(two["cwd"], "commit", "-qm", "two")
    p = sh(two["cwd"], "push", ok=False)
    assert p.returncode == 0 and "OWN" in p.stderr, p.stderr
    assert sh(two["cwd"], "push", "origin", "HEAD:main", ok=False).returncode != 0
    assert sh(origin, "branch", "--format=%(refname:short)").split() == ["plan-p1-S2-run-1"] and sh(one, "log", "-1", "--format=%s") == "run one's work"


def test_the_copy_of_a_copy_is_not_held_by_the_first_copys_push_block(w):
    origin = w.tmp / "origin.git"
    sh(w.tmp, "init", "-q", "--bare", "-b", "main", str(origin))
    sh(w.code, "remote", "add", "origin", str(origin))
    ran(w, "a1", "S1", {"x.txt": "one"})
    ran(w, "b1", "S2", {"y.txt": "two"})
    two = rec(w, "b1", "S2")["cwd"]
    sh(two, "add", "-A")
    sh(two, "commit", "-qm", "two")
    p = sh(two, "push", ok=False)
    assert p.returncode == 0, p.stderr
    assert sh(origin, "branch", "--format=%(refname:short)").split() == ["plan-p1-S2-run-1"]


def test_run_again_starts_from_what_the_result_started_from_and_chooses_nothing(w):
    ran(w, "a1", "S1", {"x.txt": "one"})
    r2 = ran(w, "b1", "S2", {"y.txt": "first"})
    ran(w, "a2", "S1", {"x.txt": "newer"}, fromResults=[])  # the step S1 shows the newer run now
    before = shown(w, "S1")
    seen = ids(w)
    move(w, "again", r2)
    n = new_run(w, "S2", seen)
    got = rec(w, n, "S2")
    assert Path(got["cwd"], "x.txt").read_text() == "one" and not Path(got["cwd"], "y.txt").exists()
    assert shown(w, "S1") == before and w.store.get(f"commands/{n}")["side"] is True
    assert w.store.get(f"planResults/p1_S2_{n}")["run"] == 2 and w.store.get(f"planResults/p1_S2_{n}")["from"] == ["p1_S1_a1"]


# --- back
def test_go_back_and_continue_makes_a_new_branch_and_the_old_one_is_unchanged(w):
    s1 = ran(w, "a1", "S1", {"x.txt": "one"})
    s2 = ran(w, "b1", "S2", {"y.txt": "old branch"})
    s3 = ran(w, "c1", "S3", {"z.txt": "old branch"})
    before, real = frozen(w, s1, s2, s3), tree(w.code)
    c = move(w, "back", s1)
    assert c["status"] == "done" and shown(w, "S1") == (s1, "failed") and shown(w, "S2") == (None, "next") and shown(w, "S3")[0] is None
    m, = w.store.where("planMoves", "planId", "p1")
    assert m["kind"] == "back" and m["backward"] and m["shown"] == {"S2": s2, "S3": s3} and m["cleared"] == ["S2", "S3"] and m["by"] == "owner"
    assert not any(x["status"] == "new" for x in w.store.where("commands", "planId", "p1"))  # nothing runs by itself
    seen = ids(w)
    move(w, "continue", s1, next="S2")
    n = new_run(w, "S2", seen)
    new = reported(w, n, "S2", {"y.txt": "new branch"})
    assert Path(rec(w, n, "S2")["cwd"], "x.txt").read_text() == "one" and not Path(rec(w, n, "S2")["cwd"], "z.txt").exists()
    assert shown(w, "S2") == (new, "failed") and frozen(w, s1, s2, s3) == before and tree(w.code) == real
    assert results.ancestors(w.store, new)[0]["id"] == s1 and results.ancestors(w.store, s3)[0]["id"] == s2


def test_choosing_the_old_branch_brings_it_back(w):
    s1 = ran(w, "a1", "S1")
    s2 = ran(w, "b1", "S2")
    s3 = ran(w, "c1", "S3")
    move(w, "back", s1)
    seen = ids(w)
    move(w, "continue", s1, next="S2")
    reported(w, new_run(w, "S2", seen), "S2")
    move(w, "back", s3)
    assert (shown(w, "S1")[0], shown(w, "S2")[0], shown(w, "S3")[0]) == (s1, s2, s3)
    assert (w.store.get("planSteps/p1_S3")["versions"][-1]["reply"]) == "report of c1"


def test_a_run_of_the_branch_that_was_left_reports_to_its_own_result_only(w):
    s1 = ran(w, "a1", "S1")
    ran(w, "b1", "S2")
    send(w, "c1", "nothing", "S3")
    go(w, "c1")
    move(w, "back", s1)
    old = reported(w, "c1", "S3")
    assert w.store.get(f"planResults/{old}")["state"] == "failed" and shown(w, "S3")[0] is None


def test_a_new_run_of_a_chosen_step_waits_for_the_owner(w):
    s1 = ran(w, "a1", "S1")
    move(w, "back", s1)
    s1b = ran(w, "a2", "S1", fromResults=[])
    assert shown(w, "S1")[0] == s1 and w.store.get(f"planResults/{s1b}")["reply"] == "report of a2"


def test_continue_keeps_a_step_that_does_not_come_after(w):
    steps = [{"id": "S1", "title": "1", "does": "d", "check": "c", "needs": []}, {"id": "S2", "title": "2", "does": "d", "check": "c", "needs": ["S1"]},
             {"id": "S3", "title": "3", "does": "d", "check": "c", "needs": ["S1"]}]
    w.store.put_many({"planVersions/p1_v1": {"parts": {"steps": steps}}})
    s1 = ran(w, "a1", "S1")
    s2 = ran(w, "b1", "S2")
    seen = ids(w)
    move(w, "continue", s1, next="S3")
    new_run(w, "S3", seen)
    assert shown(w, "S2")[0] == s2
    s1b = ran(w, "a2", "S1", fromResults=[])
    seen = ids(w)
    move(w, "continue", s1b, next="S3")  # another S1: S2 grew from the other branch
    new_run(w, "S3", seen)
    assert shown(w, "S2") == (None, "next") and shown(w, "S1")[0] == s1b


@pytest.mark.parametrize("kind,rid,extra,why", [
    ("continue", "p1_S1_a1", {"next": "S3"}, "does not start from"), ("continue", "p1_S1_a1", {}, "does not start from"),
    ("back", "nothing", {}, "no such result"), ("other", "p1_S1_a1", {}, "not a move"), ("again", "p9_S1_x", {}, "no such result"),
    ("back", "p1_S1_started", {}, "no report yet")])
def test_a_move_that_cannot_be_made_changes_nothing(w, kind, rid, extra, why):
    ran(w, "a1", "S1")
    w.store.put_many({"planResults/p1_S1_started": {"id": "p1_S1_started", "planId": "p1", "stepId": "S1", "run": 9, "versions": []}})
    before = json.dumps([w.store.where(c, "planId", "p1") for c in ("planSteps", "planResults", "planMoves")])
    c = move(w, kind, rid, **extra)
    assert c["status"] == "failed" and why in c["error"], c
    assert json.dumps([w.store.where(c, "planId", "p1") for c in ("planSteps", "planResults", "planMoves")]) == before


def test_no_move_while_run_all_goes_and_no_run_in_explore(w):
    s1 = ran(w, "a1", "S1")
    w.store.put_many({"planChains/p1": {"planId": "p1", "state": "on", "machine": "PC"}})
    assert "stop it first" in move(w, "back", s1)["error"]
    w.store.put_many({"planChains/p1": {"planId": "p1", "state": "stopped"}})
    w.store.update("plans/p1", {"phase": "explore"})
    assert "Explore" in move(w, "continue", s1, next="S2")["error"]


def test_a_removed_copy_or_one_on_another_box_is_not_started_from(w):
    s1 = ran(w, "a1", "S1")
    w.store.update(f"planCopies/{s1}", {"machine": "BOX-B"})
    send(w, "b1", "go", "S2")
    assert "on box BOX-B" in go(w, "b1")[0]["error"]
    w.store.update(f"planCopies/{s1}", {"machine": "PC", "state": "removed"})
    send(w, "b2", "go", "S2")
    assert "was removed" in go(w, "b2")[0]["error"]


def test_moves_work_with_no_folders_named(w):
    w.store.delete("planFolders/p1")
    s1 = ran(w, "a1", "S1")
    ran(w, "b1", "S2")
    seen = ids(w)
    assert move(w, "continue", s1, next="S2")["status"] == "done"
    assert w.store.get(f"commands/{new_run(w, 'S2', seen)}")["cwd"] == str(w.work)


# --- put in real folder
def look(w, rid="", **f):
    press(w, action="put", stage="look", resultId=rid, **f)
    return w.store.get(f"planPuts/{f['undo']}_undo" if f.get("undo") else f"planPuts/{rid}_look")


def write(w, rid, row, picks=None, **f):
    return press(w, action="put", stage="write", resultId=rid, digest=row["digest"], picks=picks or {}, **f)


def files(row):
    return {f["rel"]: (f["do"], f["clash"]) for f in row["files"]}


def last(w):
    return w.runs.puts.done_puts("p1")[-1]


def test_the_real_folder_changes_only_after_the_button(w):
    real = tree(w.code)
    s1 = ran(w, "a1", "S1", {"x.txt": "one", "a.py": "new"})
    os.unlink(Path(rec(w, "a1")["cwd"], "sub", "b.py"))
    ran(w, "b1", "S2")
    move(w, "back", s1)
    assert tree(w.code) == real
    row = look(w, s1)
    assert files(row) == {"a.py": ("write", False), "x.txt": ("write", False), "sub/b.py": ("remove", False)} and tree(w.code) == real
    assert write(w, s1, {"digest": "wrong"})["status"] == "failed" and tree(w.code) == real
    c = press(w, action="put", stage="look", resultId=s1, digest=row["digest"])  # a look writes nothing, with the list's digest too
    assert c["status"] == "done" and "nothing written" in c["said"] and tree(w.code) == real
    assert write(w, s1, row)["status"] == "done"
    now = tree(w.code)
    assert (w.code / "a.py").read_text() == "new" and (w.code / "x.txt").read_text() == "one" and not (w.code / "sub").exists()
    assert {k for k in {*now, *real} if now.get(k) != real.get(k)} == {"a.py", "x.txt", "sub/b.py"}  # nothing else, .git too


def test_a_file_changed_in_both_is_the_owners_pick_and_one_changed_only_in_the_real_folder_stays(w):
    s1 = ran(w, "a1", "S1", {"a.py": "run's", "x.txt": "x"})
    put(w.code, {"a.py": "real's", "new.py": "real changed", "x.txt": "real made it too", "mine.txt": "m"})
    row = look(w, s1)
    assert files(row) == {"a.py": ("write", True), "x.txt": ("write", True)} and row["clashes"] == 2
    before = tree(w.code)
    assert "pick" in write(w, s1, row)["error"] and tree(w.code) == before
    k = lambda f: f"{w.code}|{f}"
    assert write(w, s1, row, {k("a.py"): "run", k("x.txt"): "real"})["status"] == "done"
    assert (w.code / "a.py").read_text() == "run's" and (w.code / "x.txt").read_text() == "real made it too"
    assert (w.code / "new.py").read_text() == "real changed" and (w.code / "mine.txt").read_text() == "m"


def test_undo_puts_the_old_files_back(w):
    real = tree(w.code)
    s1 = ran(w, "a1", "S1", {"a.py": "new", "deep/er/x.txt": "x"})
    os.unlink(Path(rec(w, "a1")["cwd"], "sub", "b.py"))
    write(w, s1, look(w, s1))
    p = last(w)
    row = look(w, s1, undo=p["id"])
    assert write(w, "", row, undo=p["id"])["status"] == "done"
    assert tree(w.code) == real and not (w.code / "deep").exists()
    assert w.store.get(f"planPuts/{p['id']}")["undoneBy"] == last(w)["id"]
    assert "undone already" in look(w, s1, undo=p["id"])["error"]
    assert files(look(w, s1)) == {"a.py": ("write", False), "deep/er/x.txt": ("write", False), "sub/b.py": ("remove", False)}  # it can be put again


def test_undo_asks_about_a_file_changed_since_the_put(w):
    s1 = ran(w, "a1", "S1", {"a.py": "new", "x.txt": "x"})
    write(w, s1, look(w, s1))
    put(w.code, {"a.py": "edited after the put"})
    p = last(w)
    row = look(w, s1, undo=p["id"])
    assert files(row) == {"a.py": ("write", True), "x.txt": ("remove", False)}
    write(w, "", row, {f"{w.code}|a.py": "real"}, undo=p["id"])
    assert (w.code / "a.py").read_text() == "edited after the put" and not (w.code / "x.txt").exists()


def test_putting_the_other_branch_replaces_what_the_first_put_wrote(w):
    r1 = ran(w, "a1", "S1", {"a.py": "one", "only1.txt": "1"})
    r2 = ran(w, "a2", "S1", {"b2.txt": "2"}, fromResults=[])
    write(w, r1, look(w, r1))
    row = look(w, r2)
    assert files(row) == {"a.py": ("write", False), "only1.txt": ("remove", False), "b2.txt": ("write", False)}
    write(w, r2, row)
    assert (w.code / "a.py").read_text() == "print('edited')\n" and not (w.code / "only1.txt").exists() and (w.code / "b2.txt").exists()


def test_a_later_result_of_the_same_branch_is_put_with_no_question(w):
    r1 = ran(w, "a1", "S1", {"a.py": "one"})
    write(w, r1, look(w, r1))
    r2 = ran(w, "b1", "S2", {"a.py": "two"})
    assert files(look(w, r2)) == {"a.py": ("write", False)}
    assert "nothing to write" in write(w, r1, look(w, r1))["error"]


def test_live_ignored_and_git_files_are_never_put(w):
    s1 = ran(w, "a1", "S1", {LIVE: "a run's own log", ".env": "run's", "node_modules/y.js": "y", ".plan_data/p.png": "p", "ok.txt": "k", ".git/config.x": "g"})
    before = tree(w.code)
    row = look(w, s1)
    assert set(files(row)) == {"ok.txt"}
    write(w, s1, row)
    assert {k for k, v in tree(w.code).items() if before.get(k) != v} == {"ok.txt"}


def test_a_file_named_live_after_the_first_run_is_never_removed(w):
    w.store.update("planFolders/p1", {"live": []})
    ran(w, "a1", "S1")
    w.store.update("planFolders/p1", {"live": [LIVE]})
    s2 = ran(w, "b1", "S2", {"ok.txt": "k"})
    assert not Path(rec(w, "b1", "S2")["cwd"], LIVE).exists()
    row = look(w, s2)
    assert set(files(row)) == {"ok.txt"}
    write(w, s2, row)
    assert (w.code / LIVE).read_text() == "log\n"


def test_a_skip_rule_added_later_removes_nothing_real(w):
    notes = put(w.work / "notes", {"a.md": "a", "big.bin": "b"})
    w.store.update("planFolders/p1", {"folders": [str(notes)]})
    s1 = ran(w, "a1", "S1", {"a.md": "changed"})
    w.store.update("planFolders/p1", {"skip": "*.bin\n"})
    assert files(look(w, s1)) == {"a.md": ("write", False)}


def test_a_put_that_fails_half_way_puts_everything_back(w, monkeypatch):
    s1 = ran(w, "a1", "S1", {"a.py": "new", "b.txt": "b", "c.txt": "c"})
    before, n = tree(w.code), []
    row = look(w, s1)
    one = puts.Puts._one

    def fails(f):
        n.append(f)
        if len(n) == 3:
            raise OSError("disk full")
        one(f)
    monkeypatch.setattr(puts.Puts, "_one", staticmethod(fails))
    c = write(w, s1, row)
    assert c["status"] == "failed" and "all put back" in c["error"] and tree(w.code) == before


def test_a_put_the_bridges_end_cut_is_put_back_at_its_start(w, monkeypatch):
    s1 = ran(w, "a1", "S1", {"a.py": "new", "b.txt": "b", "c.txt": "c"})
    before, n = tree(w.code), []
    row = look(w, s1)
    one = puts.Puts._one

    def dies(f):
        n.append(f)
        if len(n) == 3:
            raise SystemExit("killed")
        one(f)
    monkeypatch.setattr(puts.Puts, "_one", staticmethod(dies))
    with pytest.raises(SystemExit):
        w.runs.puts.write(s1, row["digest"], {})
    assert tree(w.code) != before
    monkeypatch.setattr(puts.Puts, "_one", staticmethod(one))
    w.runs.puts.recover()
    assert tree(w.code) == before and not w.runs.puts.done_puts("p1")


def test_a_put_says_why_it_cannot(w):
    s1 = ran(w, "a1", "S1", {"a.py": "new"})
    w.store.update("commands/a1", {"status": "paused"})
    assert "a run works in its copy" in look(w, s1)["error"]
    w.store.update("commands/a1", {"status": "done"})
    w.store.update(f"planCopies/{s1}", {"state": "removed"})
    assert "was removed" in look(w, s1)["error"]
    assert "no copy" in look(w, "p1_S1_none")["error"]


def test_a_run_going_while_the_owner_puts_is_not_blamed(w):
    s1 = ran(w, "a1", "S1", {"a.py": "new"})
    send(w, "b1", "go", "S2")
    go(w, "b1")
    r = rec(w, "b1", "S2")
    w.store.update("commands/b1", {"copyId": r["id"]})
    w.runs.copies._baseline(r, "b1")
    write(w, s1, look(w, s1))
    put(w.code, {"new.py": "not by the button"})
    w.runs.copies.ended(w.store.get("commands/b1"))
    for t in w.runs.copies.ends:
        t.join()
    k = w.store.get(f"planCopies/{r['id']}")["checks"][-1]
    assert k["changed"] == [f"{w.code}{os.sep}new.py changed"] and k["put"] == [f"{w.code}{os.sep}a.py"]


@pytest.mark.parametrize("seed", range(20))
def test_after_any_put_the_real_folder_is_the_results_where_the_line_touched_and_its_own_elsewhere(seed, w):
    rng = random.Random(seed)
    names = [f"f{i}.txt" for i in range(8)]
    put(w.code, {n: "base" for n in names[:5]})
    s1 = ran(w, "a1", "S1")
    c = Path(rec(w, "a1")["cwd"])
    run = {n: rng.choice(["base", "run", None]) for n in names}
    mine = {n: rng.choice(["base", "real", None]) for n in names}
    for root, state in ((c, run), (w.code, mine)):
        for n, v in state.items():
            (root / n).write_text(v) if v else (root / n).unlink(missing_ok=True)
    before = tree(w.code)
    row = look(w, s1)
    picks = {f"{w.code}|{f['rel']}": rng.choice(["run", "real"]) for f in row["files"] if f["clash"]}
    if row["files"]:
        assert write(w, s1, row, picks)["status"] == "done"
    for i, n in enumerate(names):
        base = "base" if i < 5 else None
        got = (w.code / n).read_text() if (w.code / n).exists() else None
        if run[n] == base or run[n] == mine[n]:
            want = mine[n]  # the run did not change it
        elif mine[n] == base:
            want = run[n]
        else:
            want = run[n] if picks[f"{w.code}|{n}"] == "run" else mine[n]
        assert got == want, (n, base, run[n], mine[n], picks)
    if row["files"] and any(f.get("wrote") for f in last(w)["files"]):
        u = look(w, s1, undo=last(w)["id"])
        assert write(w, "", u, undo=last(w)["id"])["status"] == "done" and tree(w.code) == before


# --- a step that needs two results
@pytest.fixture
def two(w):
    steps = [{"id": "S1", "title": "1", "does": "d", "check": "c", "needs": []}, {"id": "S2", "title": "2", "does": "d", "check": "c", "needs": ["S1"]},
             {"id": "S3", "title": "3", "does": "d", "check": "c", "needs": ["S1"]}, {"id": "S4", "title": "4", "does": "d", "check": "c", "needs": ["S2", "S3"]}]
    w.store.put_many({"planVersions/p1_v1": {"parts": {"steps": steps}}})
    return w


BASE = "".join(f"line {i}\n" for i in range(1, 11))


def test_two_results_are_joined_line_by_line_as_git_does(two):
    w = two
    ran(w, "a1", "S1", {"t.txt": BASE, "gone.txt": "g", "same.txt": "s"})
    ran(w, "b1", "S2", {"t.txt": BASE.replace("line 1\n", "S2's line 1\n"), "only2.txt": "2", "same.txt": "both"})
    c = ran(w, "c1", "S3", {"t.txt": BASE.replace("line 10\n", "S3's line 10\n"), "only3.txt": "3", "same.txt": "both"})
    os.unlink(Path(w.store.get(f"planCopies/{c}")["cwd"], "gone.txt"))
    send(w, "d1", "go", "S4")
    k, = go(w, "d1")
    d = Path(rec(w, "d1", "S4")["cwd"])
    assert (d / "t.txt").read_bytes().decode() == BASE.replace("line 1\n", "S2's line 1\n").replace("line 10\n", "S3's line 10\n")
    assert (d / "only2.txt").exists() and (d / "only3.txt").exists() and not (d / "gone.txt").exists() and (d / "same.txt").read_text() == "both"
    m, = rec(w, "d1", "S4")["merge"]
    assert m["clashes"] == [] and m["beside"] == [] and len(m["merged"]) == 1
    n = w.runs.copies.note(rec(w, "d1", "S4"))
    assert "do like git merge and do test after merged" in n and "report of b1" in n and "report of c1" in n and "inbox_ask" in n


def test_a_clash_is_marked_by_git_and_the_run_is_told_to_settle_it_or_ask(two):
    w = two
    ran(w, "a1", "S1", {"t.txt": BASE, "del.txt": "base", "bin.dat": b"\0base"})
    b = ran(w, "b1", "S2", {"t.txt": BASE.replace("line 5\n", "S2 says\n"), "del.txt": "changed by S2", "bin.dat": b"\0two"})
    c = ran(w, "c1", "S3", {"t.txt": BASE.replace("line 5\n", "S3 says\n"), "bin.dat": b"\0three"})
    os.unlink(Path(w.store.get(f"planCopies/{c}")["cwd"], "del.txt"))
    before = frozen(w, b, c)
    send(w, "d1", "go", "S4")
    go(w, "d1")
    r = rec(w, "d1", "S4")
    d = Path(r["cwd"])
    t = (d / "t.txt").read_text()
    assert "<<<<<<< S2 run 1" in t and ">>>>>>> S3 run 1" in t and "||||||| before both\nline 5" in t and t.count("line ") == 10
    assert (d / "bin.dat").read_bytes() == b"\0two" and (d / "bin.dat.S3-run-1").read_bytes() == b"\0three" and (d / "del.txt").read_text() == "changed by S2"
    m, = r["merge"]
    assert [x["clashes"] for x in m["clashes"]] == [1] and {os.path.basename(x["file"]): x["why"] for x in m["beside"]} == {"bin.dat": "not text", "del.txt": "S3 run 1 removed it"}
    n = w.runs.copies.note(r)
    assert "1 clashes, marked" in n and "bin.dat.S3-run-1" in n and "no other action before the answer" in n and frozen(w, b, c) == before


def test_a_join_lands_as_a_merge_commit_with_both_histories(two):
    w = two
    ran(w, "a1", "S1", {"t.txt": BASE})
    for cid, s in (("b1", "S2"), ("c1", "S3")):
        ran(w, cid, s, {f"{s}.txt": s})
        sh(rec(w, cid, s)["cwd"], "add", "-A")
        sh(rec(w, cid, s)["cwd"], "commit", "-qm", f"work of {s}")
    send(w, "d1", "go", "S4")
    go(w, "d1")
    d = rec(w, "d1", "S4")["cwd"]
    sh(d, "add", "-A")
    sh(d, "commit", "-qm", "joined")
    log = sh(d, "log", "--format=%s")
    assert "work of S2" in log and "work of S3" in log and len(sh(d, "log", "-1", "--format=%P").split()) == 2


def test_a_result_that_grew_from_the_other_is_not_joined(w):
    steps = [{"id": "S1", "title": "1", "does": "d", "check": "c", "needs": []}, {"id": "S2", "title": "2", "does": "d", "check": "c", "needs": ["S1"]},
             {"id": "S3", "title": "3", "does": "d", "check": "c", "needs": ["S1", "S2"]}]
    w.store.put_many({"planVersions/p1_v1": {"parts": {"steps": steps}}})
    ran(w, "a1", "S1", {"x.txt": "one"})
    b = ran(w, "b1", "S2", {"x.txt": "two"})
    send(w, "c1", "go", "S3")
    go(w, "c1")
    assert rec(w, "c1", "S3")["start"] == [b] and "merge" not in rec(w, "c1", "S3") and Path(rec(w, "c1", "S3")["cwd"], "x.txt").read_text() == "two"


@pytest.mark.parametrize("seed", range(20))
def test_a_join_gives_what_git_merge_gives(seed, two, tmp_path):
    """The same two sides in one git repo, merged by git itself: the same files, the same lines, the same clashes."""
    w, rng = two, random.Random(seed)
    names = [f"f{i}.txt" for i in range(6)]
    base = {n: BASE.replace("line", n) for n in names[:4]}

    def edit(n, who):
        x = rng.random()
        t = base.get(n)
        if t is None:
            return f"{who} made {n}\n" if x < 0.4 else None
        if x < 0.3:
            return t
        if x < 0.45:
            return None
        ls = t.splitlines(True)
        for _ in range(rng.randint(1, 2)):
            ls[rng.randrange(10)] = f"{who} {rng.random()}\n"
        return "".join(ls)
    sides = {who: {n: edit(n, who) for n in names} for who in ("b", "c")}

    def lay(root, state):
        for n, v in state.items():
            (Path(root) / n).write_bytes(v.encode()) if v is not None else (Path(root) / n).unlink(missing_ok=True)
    ran(w, "a1", "S1", {n: v.encode() for n, v in base.items()})
    for cid, s, who in (("b1", "S2", "b"), ("c1", "S3", "c")):
        ran(w, cid, s)
        lay(rec(w, cid, s)["cwd"], sides[who])
    send(w, "d1", "go", "S4")
    go(w, "d1")
    d = Path(rec(w, "d1", "S4")["cwd"])
    g = tmp_path / "g"
    g.mkdir()
    for a in (("init", "-q", "-b", "m"), ("config", "user.email", "t@example.com"), ("config", "user.name", "t"), ("config", "core.autocrlf", "false"),
              ("config", "merge.renames", "false"), ("config", "merge.conflictStyle", "diff3")):
        sh(g, *a)
    lay(g, {n: base.get(n) for n in names})
    sh(g, "add", "-A")
    sh(g, "commit", "-qm", "base", "--allow-empty")
    for br, who in (("b", "b"), ("c", "c")):
        sh(g, "checkout", "-q", "-b", br, "m")
        lay(g, sides[who])
        sh(g, "add", "-A")
        sh(g, "commit", "-qm", who, "--allow-empty")
    sh(g, "checkout", "-q", "b")
    subprocess.run(["git", "merge", "-q", "c"], cwd=g, capture_output=True)
    clash = {x[3:] for x in sh(g, "status", "--porcelain").splitlines() if x[:2] in ("UU", "AA", "DU", "UD")} | \
            {x.split()[-1] for x in sh(g, "diff", "--name-only", "--diff-filter=U").splitlines()}
    m, = rec(w, "d1", "S4")["merge"]
    assert {os.path.basename(x["file"]) for x in [*m["clashes"], *m["beside"]]} == clash
    for n in names:
        if n in clash:
            continue
        ours, theirs = (d / n).exists(), (g / n).exists()
        assert ours == theirs and (not ours or (d / n).read_bytes() == (g / n).read_bytes()), n
    for x in m["clashes"]:
        n = os.path.basename(x["file"])
        strip = lambda t: [ln for ln in t.splitlines() if not ln.startswith(("<<<<<<<", "|||||||", "=======", ">>>>>>>"))]
        assert strip((d / n).read_text()) == strip((g / n).read_text())


def test_a_step_picked_local_runs_on_its_local_model():
    """Runner local (the owner, 2026-12-02: "yes and implement it directly"): Run again and Continue send the step to the
    picked local model, starting from the same results; a pick with no model refuses before any move is saved."""
    from test_inbox import FakeStore

    store = FakeStore()
    store.put_many({"plans/p1": {"id": "p1", "current": 1, "phase": "build", "machine": "PC", "sessionId": "s1", "cwd": "K:/w"},
                    "planVersions/p1_v1": {"parts": {"steps": [{"id": "S1", "title": "one", "does": "d", "check": "c"}]}},
                    "planPicks/p1": {"steps": {"S1": {"runner": "local", "local": {"machine": "LINUX", "model": "qwen3:14b"}}}}})
    c = moves.run_command(store, "p1", "S1", ["p1_S0_x"], {"stepId": "S1", "run": 1, "sessionId": "s9"}, "PC", None, "again")
    assert (c["action"], c["machine"], c["model"], c["tools"], c["stepId"], c["fromResults"], c["side"]) == (
        "local", "LINUX", "qwen3:14b", True, "S1", ["p1_S0_x"], True)
    assert "sessionId" not in c and c["prompt"].startswith("Work on step S1: one.")
    store.put_many({"planPicks/p1": {"steps": {"S1": {"runner": "local", "local": {"machine": "LINUX"}}}}})
    with pytest.raises(ValueError, match="no model picked"):
        moves.run_command(store, "p1", "S1", [], {"stepId": "S1"}, "PC", None, "again")
