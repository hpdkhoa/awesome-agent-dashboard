"""Orders log v2 (the owner, 2026-12-09, review 9d9e4e5d, questions 4691098f): "Event sourced"; "Hybrid logical clock";
"Key from the decision"; "Move to a monthly file after 90 days"; "Rebuild from records, marked"."""
import json
from datetime import datetime, timezone

from agent_bridge import orders
from test_inbox import FakeStore


class KvStore(FakeStore):
    def __init__(self):
        super().__init__()
        self.kv = {}

    def kv_get(self, k, default=""):
        return self.kv.get(k, default)

    def kv_set(self, k, v):
        self.kv[k] = v


# ---- the hybrid logical clock

def test_the_clock_never_goes_back_on_one_box_even_when_the_wall_does():
    wall = [1000]
    c = orders.Clock(wall=lambda: wall[0])
    a = c.tick()
    wall[0] = 900  # the wall clock steps back
    b = c.tick()
    assert a == (1000, 0) and b == (1000, 1) and orders.fmt(*b, "A") > orders.fmt(*a, "A")


def test_a_stamp_read_from_another_box_puts_this_boxs_next_order_after_it():
    wall = [1000]
    mine = orders.Clock(wall=lambda: wall[0])
    other = "0000000002000.0003.B"  # box B's clock runs 1 s ahead
    mine.receive(other)
    nxt = orders.fmt(*mine.tick(), "A")
    assert nxt > other  # the answer on A sorts after the ask on B, though A's wall says 1000
    assert orders.parse(nxt)[:2] == (2000, 5)


def test_a_restart_goes_on_from_the_last_stamp_in_the_kv():
    store = KvStore()
    store.kv[orders.HLC_KV] = "0000000005000.0007.A"
    c = orders.Clock(wall=lambda: 4000)
    c.seed(store)
    assert c.tick() == (5000, 8)


def test_stamps_sort_as_text_and_an_old_line_with_no_stamp_sorts_by_its_time():
    old = {"at": "2026-12-08T05:09:13.570+00:00", "machine": "A"}
    assert orders.stamp_of(old) == orders.fmt(int(datetime(2026, 12, 8, 5, 9, 13, 570000, timezone.utc).timestamp() * 1000), 0, "A")
    assert orders.fmt(999, 0, "A") < orders.fmt(1000, 0, "A")


# ---- the key from the decision

def test_the_same_decision_is_written_once_and_a_different_run_is_a_new_line():
    store = KvStore()
    a = orders.note(store, orders.FIELD, "usage limit", "Paused a run", "x", plan="p", run="r1")
    b = orders.note(store, orders.FIELD, "usage limit", "Paused a run", "a retry", plan="p", run="r1")
    c = orders.note(store, orders.FIELD, "usage limit", "Paused a run", "x", plan="p", run="r2")
    assert a == b != c
    assert len([p for p in store.docs if p.startswith("orders/")]) == 2
    assert store.get(f"orders/{a}")["why"] == "x"  # the first line stays
    assert store.kv[orders.HLC_KV] == store.get(f"orders/{c}")["hlc"]


# ---- event sourced

def test_an_order_carries_its_change_and_the_change_is_applied():
    store = KvStore()
    store.put_many({"commands/r1": {"id": "r1", "status": "running"}})
    oid = orders.note(store, orders.FIELD, "usage limit", "Paused a run", "limit", run="r1",
                      changes={"set": {"commands/r1": {"status": "paused"}}, "put": {"x/1": {"a": 1}}})
    assert store.get("commands/r1") == {"id": "r1", "status": "paused"} and store.get("x/1") == {"a": 1}
    assert store.get(f"orders/{oid}")["changes"] == {"put": {"x/1": {"a": 1}}, "set": {"commands/r1": {"status": "paused"}}}


def test_the_state_is_rebuilt_from_the_orders_alone_and_drift_shows_a_change_made_beside_the_log():
    store = KvStore()
    orders.note(store, orders.ROOM, "chain", "Started step S1", run="r1", changes={"put": {"c/r1": {"id": "r1", "step": "S1"}}})
    orders.note(store, orders.ROOM, "chain", "Holds step S2", changes={"set": {"chains/p": {"held": ["S2"]}}})
    orders.note(store, orders.FIELD, "claims", "Released", run="r1", changes={"drop": ["claim/k"]})
    assert orders.drift(store) == []
    store.update("chains/p", {"held": []})  # a write beside the log
    assert orders.drift(store) == [{"path": "chains/p", "field": "held", "log": ["S2"], "live": []}]
    store.delete("c/r1")  # the store loses a document
    assert orders.rebuild(store) == 3
    assert store.get("c/r1") == {"id": "r1", "step": "S1"} and store.get("chains/p")["held"] == ["S2"]
    assert orders.drift(store) == []


def test_a_line_that_cannot_be_written_still_applies_its_change():
    class Broken(KvStore):
        def put_many(self, docs):
            if any(p.startswith("orders/") for p in docs):
                raise OSError("disk full")
            return super().put_many(docs)

    store = Broken()
    assert orders.note(store, orders.FIELD, "x", "y", changes={"set": {"a/1": {"v": 1}}}) == ""
    assert store.get("a/1") == {"v": 1}


# ---- the monthly file

def test_orders_older_than_90_days_move_to_their_monthly_file_and_replay_still_reads_them(tmp_path):
    store = KvStore()
    old = orders.note(store, orders.FIELD, "x", "old", changes={"set": {"a/1": {"v": 1}}}, at="2026-08-01T10:00:00.000+00:00")
    new = orders.note(store, orders.FIELD, "x", "new", changes={"set": {"a/1": {"w": 2}}})
    now = datetime(2026, 12, 9, tzinfo=timezone.utc)
    assert orders.archive(store, tmp_path, now) == 1
    assert store.get(f"orders/{old}") is None and store.get(f"orders/{new}") is not None
    rows = [json.loads(x) for x in (tmp_path / "2026-08.jsonl").read_text(encoding="utf-8").splitlines()]
    assert [r["id"] for r in rows] == [old]
    assert orders.archive(store, tmp_path, now) == 0  # nothing left to move, nothing written twice
    assert [o["id"] for o in orders.every(store, tmp_path)] == [old, new]
    assert orders.replay(orders.every(store, tmp_path))["a/1"] == {"v": 1, "w": 2}
    assert orders.drift(store, tmp_path) == []


# ---- history before the log, rebuilt and marked

def test_old_records_become_orders_marked_rebuilt_at_their_own_time_and_a_second_run_writes_nothing():
    from agent_bridge import history
    commands = [
        {"id": "r1", "action": "message", "planId": "p", "stepId": "s1", "chain": True, "createdAt": "2026-11-01T10:00:00Z", "machine": "A"},
        {"id": "r2", "action": "start", "planId": "p", "stepId": "s2", "createdAt": "2026-11-02T10:00:00Z",
         "pausedUntil": "2pm", "endedAt": "2026-11-02T11:00:00Z"},
        {"id": "r3", "action": "message", "planId": "p", "stepId": "s3", "chain": True, "createdAt": "2026-12-08T10:00:00Z"},  # after: skipped
        {"id": "r4", "action": "message", "createdAt": "2026-11-03T10:00:00Z"},  # no plan step: not a decision
    ]
    inbox = [
        {"id": "q1", "kind": "question", "route": "owner", "title": "Which way?", "planId": "p", "createdAt": "2026-11-04T10:00:00Z"},
        {"id": "q2", "kind": "question", "route": "coordinator", "title": "GPU?", "planId": "p", "createdAt": "2026-11-04T11:00:00Z"},
        {"id": "x1", "kind": "result", "title": "Built", "planId": "p", "createdAt": "2026-11-05T10:00:00Z", "answer": {"choice": "Approve", "at": "2026-11-05T12:00:00Z"}},
        {"id": "x2", "kind": "result", "title": "Not yet", "planId": "p", "createdAt": "2026-11-05T10:00:00Z", "answer": {"choice": "", "text": "redo"}},
    ]
    rows = history.plan_rows(commands, inbox)
    assert [(r["who"], r["what"]) for r in rows] == [
        ("chain", "Started step s1"), ("owner", "Started step s2"), ("usage limit", "Paused a run of step s2"),
        ("question routing", "Sent a question to the owner's inbox: Which way?"),
        ("question routing", "Took a worker's question for the room lead: GPU?"), ("owner", "Approved a result: Built")]
    store = KvStore()
    assert history.write(store, rows) == 6 and history.write(store, rows) == 0
    lines = [d for p, d in store.docs.items() if p.startswith("orders/")]
    assert all(o["rebuilt"] and o["why"].startswith("rebuilt from records: ") and "changes" not in o for o in lines)
    first = min(lines, key=orders.stamp_of)
    assert (first["what"], first["at"]) == ("Started step s1", "2026-11-01T10:00:00Z")
    assert orders.HLC_KV not in store.kv  # a rebuilt line never moves the live clock
