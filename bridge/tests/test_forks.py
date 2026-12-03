"""Fork a plan to a new goal (forks.py; plan 765e20f1 s5; the owner, 2026-11-30: "fork the plan and do the new fork branch with
another goal just use the old data"; "Fork takes its own copy."; 2026-12-01: "A session, at once."; "All carried."; "Its
reported files.")."""
import json
import os
from pathlib import Path

import pytest

from agent_bridge import copies, forks
from agent_bridge.inbox import Inbox
from test_copies import go, put, rec, send, sh, tree, world  # noqa: F401 (world: the fixture)
from test_moves import files, look, press, ran, reported, w, write  # noqa: F401
from test_stepcheck import REP

GOAL = "Make it a \"mobile\" app\nand keep the tests"
RULES = [{"rule": "no bypass", "source": "#1"}, {"rule": "tests first", "source": ""}, {"rule": "long", "source": "s" * 395}]
LESSONS = [{"lesson": "sort the queue", "taughtBy": "#3", "appliedIn": "runs.py"}]


@pytest.fixture
def f(w):  # noqa: F811
    v = w.store.get("planVersions/p1_v1")
    w.store.put_many({"planVersions/p1_v1": {**v, "id": "p1_v1", "planId": "p1", "n": 1, "parts": {
        **v["parts"], "goal": "old goal", "summary": "s", "rules": RULES, "lessons": LESSONS, "leftover": ["x"]}}})
    return w


def of_plan(w, pid):  # noqa: F811
    """Every record of a plan, as it is."""
    return json.dumps({k: d for k, d in sorted(w.store.docs.items()) if k == f"plans/{pid}" or (d or {}).get("planId") == pid}, sort_keys=True)


def fork(w, rid, goal=GOAL, **kw):  # noqa: F811
    n = f"fork{len(w.store.docs)}"
    w.store.put_many({f"commands/{n}": {"id": n, "machine": "PC", "status": "new", "action": "fork", "createdAt": "2026-12-01T01", "forkFrom": "p1",
                                        "resultId": rid, "goal": goal, **kw}})
    for _ in range(200):
        w.runs.step()
        for t in list(w.runs.copies.ends):
            t.join()
        c = w.store.get(f"commands/{n}")
        if c["status"] not in ("new", "running"):
            return c
    raise AssertionError(c)


def opened(w, rid, **kw):  # noqa: F811
    c = fork(w, rid, **kw)
    assert c["status"] == "done", c
    return w.store.get(f"plans/{c['newPlanId']}")


def start(w, plan):  # noqa: F811
    return w.store.get(f"planCopies/{plan['forkOf']['copyId']}")


def session(w, plan):  # noqa: F811
    c, = [c for c in w.store.where("commands", "planId", plan["id"]) if c.get("forkPlan")]
    return c


def steps_in(w, plan, *ids):  # noqa: F811
    v = w.store.get(f"planVersions/{plan['id']}_v1")
    v["parts"]["steps"] = [{"id": s, "title": s, "does": "d", "check": "c"} for s in ids]
    w.store.put_many({f"planVersions/{plan['id']}_v1": v})
    w.store.update(f"plans/{plan['id']}", {"phase": "build"})


def run_in(w, plan, cid, step, data=None):  # noqa: F811
    send(w, cid, "nothing", step, planId=plan["id"])
    c, = go(w, cid)
    r = w.store.get(f"planCopies/{plan['id']}_{step}_{cid}")
    assert c["status"] == "done", c
    if r:
        put(Path(r["cwd"]), data or {})
    w.store.update(f"commands/{cid}", {"status": "running"})
    ib = Inbox(w.store, "PC", w.runs.roots, c["sessionId"], str(w.work))
    for s in list(w.store.get(f"plans/{plan['id']}").get("reviseDue") or {}):
        ib.plan_revise(plan["id"], s, "stays")
    ib.step_update(plan["id"], step, "failed", f"report of {cid}")
    w.store.update(f"commands/{cid}", {"status": "done"})
    return f"{plan['id']}_{step}_{cid}", r


# --- it opens
def test_a_fork_opens_in_explore_with_the_goal_the_link_and_every_rule_and_lesson(f):
    r1 = ran(f, "a1", "S1", {"x.txt": "one"})
    old = of_plan(f, "p1")
    p = opened(f, r1)
    assert p["phase"] == "explore" and p["status"] == "open" and p["current"] == 1 and p["title"] == "Fork 1 of P"
    k = p["forkOf"]
    assert (k["planId"], k["resultId"], k["stepId"], k["run"], k["goal"]) == ("p1", r1, "S1", 1, GOAL)
    v = f.store.get(f"planVersions/{p['id']}_v1")
    assert GOAL in v["parts"]["goal"] and "p1" in v["parts"]["summary"] and "S1 run 1" in v["parts"]["summary"] and v["parts"]["steps"] == []
    assert [x["rule"] for x in v["parts"]["rules"]] == [x["rule"] for x in RULES] and all("plan p1" in x["source"] for x in v["parts"]["rules"])
    assert v["parts"]["rules"][0]["source"] == "#1 (plan p1)" and [x["lesson"] for x in v["parts"]["lessons"]] == ["sort the queue"]
    assert v["parts"]["lessons"][0]["appliedIn"] == "runs.py" and GOAL in v["text"]
    assert of_plan(f, "p1") == old
    assert f.store.get(f"planFolders/{p['id']}")["folders"] == f.store.get("planFolders/p1")["folders"]
    assert opened(f, r1)["title"] == "Fork 2 of P"


def test_the_session_starts_at_once_and_the_plan_is_its(f):
    r1 = ran(f, "a1", "S1", {"x.txt": "one"})
    p = opened(f, r1, model="claude-opus-5-5")
    c = session(f, p)
    assert c["action"] == "start" and c["model"] == "claude-opus-5-5" and GOAL in c["prompt"] and "report of a1" in c["prompt"] and p["id"] in c["prompt"]
    go(f, c["id"])
    c = session(f, p)
    assert c["status"] == "done", c
    assert f.store.get(f"plans/{p['id']}")["sessionId"] == c["sessionId"] and f.store.get("plans/p1")["sessionId"] != c["sessionId"]
    assert Inbox(f.store, "PC", f.runs.roots, c["sessionId"], str(f.work)).open_plan()["id"] == p["id"]


def test_the_session_changes_no_file_by_tool(f, monkeypatch):
    seen = []
    real = f.runs.popen
    monkeypatch.setattr(f.runs, "popen", lambda cmd, **kw: (seen.append(cmd), real(cmd, **kw))[1])
    p = opened(f, ran(f, "a1", "S1"))
    go(f, session(f, p)["id"])
    cmd = next(c for c in seen if "--disallowedTools" in c)
    assert cmd[cmd.index("--disallowedTools") + 1] == "Edit,Write,NotebookEdit"


def test_the_session_writes_only_the_fork_and_drops_no_rule(f):
    r1 = ran(f, "a1", "S1")
    p = opened(f, r1)
    c = session(f, p)
    f.store.update(f"commands/{c['id']}", {"status": "running", "sessionId": "fs"})
    f.store.update(f"plans/{p['id']}", {"sessionId": "fs"})
    ib = Inbox(f.store, "PC", f.runs.roots, "fs", str(f.work))
    old = of_plan(f, "p1")
    for bad in (lambda: ib.plan_version("p1", "", "n", patch={"summary": "mine"}), lambda: ib.step_update("p1", "S1", "failed", "x", report=REP),
                lambda: ib.plan_revise("p1", "S1", "x")):
        with pytest.raises(ValueError, match="never changed"):
            bad()
    with pytest.raises(ValueError, match="open already"):
        ib.plan_start("t", parts={})
    assert of_plan(f, "p1") == old
    parts = f.store.get(f"planVersions/{p['id']}_v1")["parts"]
    for part in ("rules", "lessons"):
        with pytest.raises(ValueError, match="All carried"):
            ib.plan_version(p["id"], "", "n", parts={**parts, part: parts[part][1:]})
    assert ib.plan_version(p["id"], "", "n", patch={"steps": {"s1": {"title": "t", "does": "d", "check": "c"}}}) == 2
    got = ib.plan_get(p["id"])["parts"]
    assert len(got["rules"]) == 3 and len(got["lessons"]) == 1 and [s["id"] for s in got["steps"]] == ["s1"] and GOAL in got["goal"]
    f.store.update(f"commands/{c['id']}", {"status": "done"})
    assert ib.plan_version(p["id"], "", "n", patch={"rules": []}, order="drop the rules") == 3  # later, on the owner's order
    # (plan-loss gate, the owner 2026-12-03: a drop needs the owner's words as order)


# --- its own copy
def test_a_fork_takes_its_own_copy_and_keeps_it_when_the_old_copies_are_removed(f):
    r1 = ran(f, "a1", "S1", {"x.txt": "one", "a.py": "changed"})
    one = rec(f, "a1")
    sh(one["cwd"], "add", "-A")
    sh(one["cwd"], "commit", "-qm", "run one's work")
    put(Path(one["cwd"]), {"new.txt": "not committed"})
    real, before = tree(f.code), tree(Path(one["path"]))
    p = opened(f, r1)
    s = start(f, p)
    assert s["state"] == "ready" and s["path"] != one["path"] and copies.under(s["path"], str(f.base))
    assert tree(f.code) == real and tree(Path(one["path"])) == before
    want = copies.hashes(one["folders"][0]["copy"], "", one["live"])
    f.store.update("plans/p1", {"status": "closed"})
    f.runs.copies.next_ask = 0
    f.runs.copies.scan()
    item, = [i for i in f.store.where("inbox", "planId", "p1") if i.get("copiesGate")]
    assert s["id"] not in item["copiesGate"]
    assert f.runs.copies.remove(one["id"]) == "" and not os.path.exists(one["path"])
    at = s["folders"][0]["copy"]
    assert copies.hashes(at, "", s["live"]) == want and Path(at, "x.txt").read_text() == "one" and Path(at, "new.txt").read_text() == "not committed"
    assert sh(at, "log", "-1", "--format=%s") == "run one's work" and sh(at, "fsck", "--full", ok=False).returncode == 0
    # and a run of the fork still starts from them
    steps_in(f, p, "S1", "S2")
    rid, r = run_in(f, p, "n1", "S1", {"x.txt": "fork's"})
    assert Path(r["cwd"], "a.py").read_text() == "changed" and r["start"] == [s["id"]] and Path(r["cwd"], "new.txt").exists()
    assert "plan p1 S1 run 1" in f.runs.copies.note(f.store.get(f"planCopies/{rid}"))
    _, r2 = run_in(f, p, "n2", "S2")
    assert Path(r2["cwd"], "x.txt").read_text() == "fork's" and r2["start"] == [rid]
    assert Path(at, "x.txt").read_text() == "one" and tree(f.code) == real


def test_old_records_are_equal_through_the_forks_runs(f):
    r1 = ran(f, "a1", "S1", {"x.txt": "one"})
    old, files_ = of_plan(f, "p1"), tree(Path(rec(f, "a1")["path"]))
    p = opened(f, r1)
    steps_in(f, p, "S1")
    run_in(f, p, "n1", "S1", {"x.txt": "fork's"})
    assert of_plan(f, "p1") == old and tree(Path(rec(f, "a1")["path"])) == files_


def test_put_of_a_forks_result_brings_the_old_results_work_too(f):
    r1 = ran(f, "a1", "S1", {"x.txt": "one", "a.py": "by the old plan"})
    r2 = ran(f, "a2", "S2", {"x.txt": "two"})
    p = opened(f, r2)
    f.store.update(f"planCopies/{r1}", {"state": "removed"})
    steps_in(f, p, "S1")
    rid, _ = run_in(f, p, "n1", "S1", {"y.txt": "by the fork"})
    put(f.code, {"new.py": "real only"})
    row = look_at(f, p, rid)
    assert files(row) == {"a.py": ("write", False), "x.txt": ("write", False), "y.txt": ("write", False)}
    c = press(f, planId=p["id"], action="put", stage="write", resultId=rid, digest=row["digest"], picks={})
    assert c["status"] == "done", c
    assert (f.code / "a.py").read_text() == "by the old plan" and (f.code / "x.txt").read_text() == "two" and (f.code / "new.py").read_text() == "real only"


def test_a_real_file_changed_since_the_old_plans_start_is_the_owners_pick(f):
    r1 = ran(f, "a1", "S1", {"a.py": "by the old plan"})
    p = opened(f, r1)
    steps_in(f, p, "S1")
    rid, _ = run_in(f, p, "n1", "S1", {"y.txt": "by the fork"})
    put(f.code, {"a.py": "changed in the real folder"})
    assert files(look_at(f, p, rid)) == {"a.py": ("write", True), "y.txt": ("write", False)}


def look_at(w, p, rid):  # noqa: F811
    press(w, planId=p["id"], action="put", stage="look", resultId=rid)
    return w.store.get(f"planPuts/{rid}_look")


def test_a_fork_of_a_fork(f):
    p = opened(f, ran(f, "a1", "S1", {"x.txt": "one", "a.py": "old"}))
    steps_in(f, p, "S1")
    rid, _ = run_in(f, p, "n1", "S1", {"x.txt": "two"})
    q = opened(f, rid, forkFrom=p["id"])
    assert q["forkOf"]["planId"] == p["id"] and Path(start(f, q)["folders"][0]["copy"], "x.txt").read_text() == "two"
    steps_in(f, q, "S1")
    rid2, _ = run_in(f, q, "m1", "S1", {"z.txt": "three"})
    assert files(look_at(f, q, rid2)) == {"a.py": ("write", False), "x.txt": ("write", False), "z.txt": ("write", False)}


def test_two_results_of_a_fork_join_from_its_start(f):
    base = "".join(f"line {i}\n" for i in range(1, 11))
    p = opened(f, ran(f, "a1", "S1", {"t.txt": base}))
    v = f.store.get(f"planVersions/{p['id']}_v1")
    v["parts"]["steps"] = [{"id": "S1", "title": "1", "does": "d", "check": "c", "needs": []}, {"id": "S2", "title": "2", "does": "d", "check": "c", "needs": []},
                           {"id": "S3", "title": "3", "does": "d", "check": "c", "needs": ["S1", "S2"]}]
    f.store.put_many({f"planVersions/{p['id']}_v1": v})
    f.store.update(f"plans/{p['id']}", {"phase": "build"})
    run_in(f, p, "n1", "S1", {"t.txt": base.replace("line 1\n", "one\n")})
    run_in(f, p, "n2", "S2", {"t.txt": base.replace("line 10\n", "two\n")})
    _, r = run_in(f, p, "n3", "S3")
    assert Path(r["cwd"], "t.txt").read_bytes().decode().split() == base.replace("line 1\n", "one\n").replace("line 10\n", "two\n").split()


def test_closing_the_fork_asks_about_its_own_start_by_name(f):
    p = opened(f, ran(f, "a1", "S1"))
    f.store.update(f"plans/{p['id']}", {"status": "closed"})
    f.runs.copies.next_ask = 0
    f.runs.copies.scan()
    item, = [i for i in f.store.where("inbox", "planId", p["id"]) if i.get("copiesGate")]
    assert "the fork's starting files" in item["text"] and item["copiesGate"] == [start(f, p)["id"]]
    assert f.runs.copies.remove(start(f, p)["id"]) == "" and not os.path.exists(start(f, p)["path"])
    f.store.update(f"plans/{p['id']}", {"status": "open"})
    steps_in(f, p, "S1")
    send(f, "n1", "nothing", "S1", planId=p["id"])
    c, = go(f, "n1")
    assert "fork's starting files was removed" in c["error"]


# --- a result with no copy
def test_a_result_with_no_copy_gives_its_reported_files(f):
    f.store.delete("planFolders/p1")
    out = put(f.work / "out", {"report.md": "r", "pic.png": b"p", "deep/b.csv": "b"})
    (f.tmp / "elsewhere").mkdir()
    (f.tmp / "elsewhere" / "secret.txt").write_text("not in a work folder")
    send(f, "a1", "nothing", "S1")
    go(f, "a1")
    f.store.update("commands/a1", {"status": "running"})
    ib = Inbox(f.store, "PC", f.runs.roots, f.store.get("commands/a1")["sessionId"], str(f.work))
    ib.step_update("p1", "S1", "failed", f"wrote `out/report.md` and `out/gone.md` and `{f.tmp / 'elsewhere' / 'secret.txt'}`", evidence=[str(out / "pic.png")])
    f.store.update("commands/a1", {"status": "done"})
    f.store.put_many({"inbox/i1": {"id": "i1", "kind": "result", "planId": "p1", "resultId": "p1_S1_a1", "status": "open", "files": [str(out / "deep" / "b.csv")], "text": ""}})
    f.store.update("planResults/p1_S1_a1", {"files": [str(out / "pic.png")]})  # the rest is only in its words
    for i in [k for k in f.store.docs if k.startswith("inbox/") and k != "inbox/i1"]:
        f.store.delete(i)
    before, old = tree(f.work), of_plan(f, "p1")
    p = opened(f, "p1_S1_a1")
    s = start(f, p)
    got = {os.path.relpath(x["copy"], s["cwd"]).replace(os.sep, "/"): Path(x["copy"]).read_bytes() for x in s["reported"]}
    assert got == {"out/report.md": b"r", "out/pic.png": b"p", "out/deep/b.csv": b"b"}
    assert sorted(os.path.basename(x) for x in s["left"]) == ["gone.md", "secret.txt"]
    assert tree(f.work) == before and of_plan(f, "p1") == old
    steps_in(f, p, "S1")
    rid, r = run_in(f, p, "n1", "S1")
    assert r is None and f.store.get("commands/n1")["cwd"] == str(f.work)  # no folders named: the real folder
    f.store.put_many({f"planFolders/{p['id']}": {"planId": p["id"], "folders": [str(f.code)], "skip": "", "live": []}})
    _, r = run_in(f, p, "n2", "S1")
    assert r["start"] == []


# --- why not
@pytest.mark.parametrize("make,why", [
    (lambda w, r: fork(w, "p1_S1_none"), "no such result"), (lambda w, r: fork(w, r, goal="  "), "type the fork's goal"),
    (lambda w, r: fork(w, r, goal="x" * 4001), "over 4000"),
    (lambda w, r: (w.store.put_many({"plans/p2": {**w.store.get("plans/p1"), "id": "p2"}}), fork(w, r, forkFrom="p2"))[1], "no such result"), (lambda w, r: fork(w, r, forkFrom="p9"), "no such result"),
    (lambda w, r: (w.store.update(f"planCopies/{r}", {"machine": "BOX-B"}), fork(w, r))[1], "on box BOX-B"),
    (lambda w, r: (w.store.update(f"planCopies/{r}", {"state": "removed"}), fork(w, r))[1], "was removed"),
    (lambda w, r: (w.store.update("commands/a1", {"status": "paused"}), fork(w, r))[1], "wait for its end"),
    (lambda w, r: (w.store.update(f"planResults/{r}", {"versions": []}), fork(w, r))[1], "no report yet"),
    (lambda w, r: (w.store.update("plans/p1", {"cwd": str(w.tmp)}), fork(w, r))[1], "not a registered folder")])
def test_a_fork_that_cannot_be_made_leaves_nothing(f, make, why):
    r = ran(f, "a1", "S1")
    plans, dirs = len([k for k in f.store.docs if k.startswith("plans/")]), tree(f.base)
    n = len([k for k in f.store.docs if k.startswith("planCopies/")])
    c = make(f, r)
    assert c["status"] == "failed" and why in c["error"], c
    assert len([k for k in f.store.docs if k.startswith("plans/") and k != "plans/p2"]) == plans and tree(f.base) == dirs
    assert len([k for k in f.store.docs if k.startswith("planCopies/")]) == n


def test_a_fork_that_fails_half_way_leaves_nothing(f, monkeypatch):
    r = ran(f, "a1", "S1")
    docs, dirs = set(f.store.docs), sorted(os.listdir(f.base / "labs"))
    monkeypatch.setattr(forks.Forks, "_parts", lambda *a: (_ for _ in ()).throw(ValueError("boom")))
    c = fork(f, r)
    assert c["status"] == "failed" and "boom" in c["error"] and set(f.store.docs) - docs == {f"commands/{c['id']}"}
    assert sorted(os.listdir(f.base / "labs")) == dirs


def test_a_fork_the_bridges_end_cut_is_cleared_at_its_start(f, monkeypatch):
    r = ran(f, "a1", "S1", {"x.txt": "one"})
    docs, dirs = set(f.store.docs), sorted(os.listdir(f.base / "labs"))
    monkeypatch.setattr(forks.Forks, "_parts", lambda *a: (_ for _ in ()).throw(SystemExit("killed")))
    with pytest.raises(SystemExit):
        f.runs.forks.open("p1", r, GOAL)
    assert set(f.store.docs) != docs
    assert len(f.runs.forks.recover()) == 1
    assert set(f.store.docs) == docs and sorted(os.listdir(f.base / "labs")) == dirs and rec(f, "a1")["state"] == "ready"


def test_a_start_run_again_still_drafts_the_fork(f):
    p = opened(f, ran(f, "a1", "S1"))
    c = session(f, p)
    f.store.update(f"commands/{c['id']}", {"status": "paused", "sessionId": ""})
    nid, _ = f.runs.continue_run(c["id"])
    n = f.store.get(f"commands/{nid}")
    assert n["forkPlan"] is True and n["planId"] == p["id"] and n["action"] == "start"
