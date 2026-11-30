"""Each branch's own materials (branches.py; plan 765e20f1 s4; the owner, 2026-11-30: "Latest per branch.")."""
import json
import random
from pathlib import Path

import pytest

from agent_bridge import branches, results
from agent_bridge.inbox import Inbox, clean_board
from test_copies import world  # noqa: F401 (the fixture)
from test_moves import ids, look, move, new_run, ran, rec, reported, send, go, w, write  # noqa: F401
from test_planfrom import PARTS

CASES = json.loads((Path(__file__).parents[2] / "tests" / "fixtures" / "branches.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("c", CASES, ids=[c["name"] for c in CASES])
def test_the_branches_of_a_plan(c):
    s, r = c["steps"], c["rows"]
    assert branches.chosen(s, r) == set(c["chosen"]) and branches.others(s, r, c.get("listed", [])) == c["others"]
    for x, want in c["branch"].items():
        assert branches.branch(x, s, r) == set(want), x


V = lambda n, name="story", **f: {"name": name, "kind": "story", "path": rf"K:\w\{name}-v{n}.md", **f}  # noqa: E731
paths = lambda ms: sorted(m["path"].split("\\")[-1] for m in ms)  # noqa: E731


def parts(mats):
    return {"board": {"materials": mats}}


def seen(mats, *x):
    return paths((branches.view(parts(mats), set(x))["board"]).get("materials", []))


def test_two_branches_keep_each_its_own_newest():
    m = branches.own([], [V(1)], "a", {"a"})
    m = branches.own(m, [V(2)], "b1", {"a", "b1"})
    m = branches.own(m, [V(3)], "b2", {"a", "b2"})
    assert seen(m, "a", "b1") == ["story-v2.md"] and seen(m, "a", "b2") == ["story-v3.md"] and seen(m, "a") == ["story-v1.md"]
    assert all(set(x) <= {"name", "path", "kind"} for x in branches.view(parts(m), {"a", "b1"})["board"]["materials"])


def test_a_run_leaves_out_an_entry_on_its_own_branch_only():
    m = branches.own([], [V(1), V(1, "map")], "", set())
    m = branches.own(m, [V(1)], "b1", {"a", "b1"})
    assert seen(m, "a", "b1") == ["story-v1.md"] and seen(m, "a", "b2") == ["map-v1.md", "story-v1.md"]
    m = branches.own(m, [V(1), V(9, "x")], "b1", {"a", "b1"})
    m = branches.own(m, [V(1)], "b1", {"a", "b1"})
    assert "x-v9.md" not in paths(m)  # its own entry: gone


def test_an_entry_left_out_does_not_bring_its_older_version_back():
    m = branches.own([], [V(1)], "a", {"a"})
    m = branches.own(m, [V(2)], "b1", {"a", "b1"})
    assert seen(branches.own(m, [], "c1", {"a", "b1", "c1"}), "a", "b1", "c1") == []
    plain = branches.own(m, [], "", {"a", "b1"})  # the plan's own session, on the chosen branch
    assert seen(plain, "a", "b1") == [] and seen(plain, "a", "b2") == ["story-v1.md"]


def test_an_older_version_of_a_joined_run_stays_gone_and_stays_the_other_runs_own():
    m = branches.own([], [V(2)], "b1", {"a", "b1"})
    m = branches.own(m, [V(1)], "b3", {"a", "b3"})
    joined = {"a", "b1", "b3", "d"}
    assert seen(m, *joined) == ["story-v2.md"]
    run = branches.own(m, [], "d", joined)
    assert seen(run, *joined) == [] and seen(run, "a", "b1") == ["story-v2.md"] and seen(run, "a", "b3") == ["story-v1.md"]
    plain = branches.own(m, [], "", joined)
    assert seen(plain, *joined) == [] and seen(plain, "a", "b3") == ["story-v1.md"]


def test_a_changed_note_is_the_runs_own():
    m = branches.own([], [V(1, note="old")], "", set())
    m = branches.own(m, [V(1, note="new")], "b1", {"a", "b1"})
    note = lambda *x: [k["note"] for k in branches.view(parts(m), set(x))["board"]["materials"]]  # noqa: E731
    assert note("a", "b1") == ["new"] and note("a", "b2") == ["old"]


def test_a_plan_with_no_branch_keeps_what_it_was_sent():
    for seed in range(50):
        rng, m, at = random.Random(seed), [], set()
        for i in range(8):
            sent = clean_board({"what_for": "x", "product": [{"feature": "f", "steps": ["s1"]}], "materials": [
                V(rng.randint(1, 4), rng.choice("abcd"), note=rng.choice(["", "n"])) for _ in range(rng.randint(0, 5))]}, ["s1"]).get("materials", [])
            rid = rng.choice(["", f"r{i}"])
            at |= {rid} - {""}
            m = branches.own(m, sent, rid, at)
            key = lambda x: json.dumps(x, sort_keys=True)  # noqa: E731
            assert sorted(map(key, branches.view(parts(m), at)["board"].get("materials", []))) == sorted(map(key, sent)), seed


def test_a_run_never_changes_another_branchs_list():
    for seed in range(50):
        rng = random.Random(seed)
        m = branches.own([], [V(1, n) for n in "abc"], "", set())
        m = branches.own(m, [V(2, "a"), V(1, "b"), V(1, "c")], "root", {"root"})
        sets = {"b1": {"root", "b1"}, "b2": {"root", "b2"}}
        for _ in range(10):
            rid = rng.choice(list(sets))
            other = next(x for x in sets if x != rid)
            before = seen(m, *sets[other])
            m = branches.own(m, [V(rng.randint(1, 6), n) for n in "abcd" if rng.random() < 0.7], rid, sets[rid])
            assert seen(m, *sets[other]) == before, seed


def test_a_session_reads_and_writes_its_own_branch_through_the_plan_tools(w):  # noqa: F811
    p = json.loads(json.dumps({**PARTS, "board": {"what_for": "x"}}))
    p["steps"] = [{"id": s, "title": s, "does": "d", "check": "c"} for s in ("S1", "S2", "S3")]
    p["board"]["product"] = [{"feature": "f", "steps": ["S1", "S2", "S3"]}]
    p["board"]["materials"] = [V(1)]
    Inbox(w.store, "PC", w.runs.roots, "owner-sess", str(w.work)).plan_version("p1", "", "start", parts=p)
    r1 = ran(w, "a1", "S1")

    def post(cid, step, n):
        sid = w.store.get(f"commands/{cid}")["sessionId"]
        w.store.update(f"commands/{cid}", {"status": "running"})
        ib = Inbox(w.store, "PC", w.runs.roots, sid, str(w.work))
        got = ib.plan_get("p1")["parts"]
        was = paths(got["board"]["materials"])
        ib.plan_version("p1", "", f"v{n}", patch={"board": {"materials": [V(n)]}})
        w.store.update(f"commands/{cid}", {"status": "done"})
        return was

    r2 = ran(w, "b1", "S2")
    assert post("b1", "S2", 2) == ["story-v1.md"]
    seen_ids = ids(w)
    move(w, "continue", r1, next="S2")
    n = new_run(w, "S2", seen_ids)
    r3 = reported(w, n, "S2")
    assert post(n, "S2", 5) == ["story-v1.md"]  # not the other branch's v2
    cur = lambda: w.store.get(f"planVersions/p1_v{w.store.get('plans/p1')['current']}")["parts"]["board"]["materials"]  # noqa: E731
    assert seen(cur(), r1, r2) == ["story-v2.md"] and seen(cur(), r1, r3) == ["story-v5.md"]
    ib = Inbox(w.store, "PC", w.runs.roots, "owner-sess", str(w.work))
    assert paths(ib.plan_get("p1")["parts"]["board"]["materials"]) == ["story-v5.md"]
    ib.plan_version("p1", "", "", phase="verify", order="the owner's words")  # a plain version loses nothing
    assert seen(cur(), r1, r2) == ["story-v2.md"] and seen(cur(), r1, r3) == ["story-v5.md"]
    move(w, "back", r2)
    assert paths(ib.plan_get("p1")["parts"]["board"]["materials"]) == ["story-v2.md"]
    for f in ({"patch": {"summary": {"append": "more"}}}, {"phase": "build", "order": "the owner's words"}):
        ib.plan_version("p1", "", "", **f)  # neither carries the other branch's newer one into this branch
        assert seen(cur(), r1, r2) == ["story-v2.md"] and seen(cur(), r1, r3) == ["story-v5.md"]
