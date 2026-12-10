"""Orders log, fast track, room lead and Ask (the owner, 2026-12-08, review 9474945f: "Pick the orders log (A) and build
it with the two levels. then B is an option to trigger on or off for which room."; "fast track": "yes"; the card buttons:
"Do as your preview first")."""
import json

from agent_bridge import orders
from agent_bridge.askrun import Asks, prompt_for as ask_prompt
from agent_bridge.chain import Chains
from agent_bridge.coordinator import parse_answer, prompt_for
from agent_bridge.stuck import Watchdog
from agent_bridge.track import KEEP, line_of
from test_chain import Push, end, plan, report
from test_inbox import FakeStore


def lines(store, **want):
    rows = sorted(store.where("orders", "planId", want.pop("planId", "p1")), key=lambda o: o["at"])
    return [o for o in rows if all(o.get(k) == v for k, v in want.items())]


# ---- the orders log

def test_a_question_sent_to_the_owners_inbox_is_a_field_order_and_a_result_is_not():
    from test_inbox import make
    store = FakeStore()
    ib = make(store)
    ib.post("question", "Which way?", "Pick one", [{"label": "A", "differs": "d"}, {"label": "B", "differs": "d"}], 0)
    ib.post("suggestion", "Idea", "do X")
    o, = store.where("orders", "who", "question routing")
    assert (o["level"], o["what"], o["sessionId"], o["machine"]) == ("field", "Sent a question to the owner's inbox: Which way?", "s1", "PC")
    assert "only the owner decides" in o["why"]


def test_an_order_holds_who_what_why_and_its_level_and_a_broken_store_never_raises():
    store = FakeStore()
    oid = orders.note(store, orders.ROOM, "chain", "Started step S1", "next in order", plan="p1", step="S1", run="r1")
    o = store.get(f"orders/{oid}")
    assert (o["level"], o["who"], o["what"], o["why"], o["planId"], o["stepId"], o["runId"]) == ("room", "chain", "Started step S1", "next in order", "p1", "S1", "r1")
    assert orders.note(object(), orders.FIELD, "claims", "x") == ""  # no put_many: dropped, not raised
    assert store.get(f"orders/{orders.note(store, 'other', 'x', 'y')}")["level"] == "field"


def test_the_chain_writes_one_room_order_per_start_with_the_rule_that_started_it_and_one_when_it_ends():
    store = FakeStore()
    plan(store)
    ch = Chains(store, "PC", Push())
    ch.resume()
    first = lines(store)
    assert [(o["who"], o["what"], o["why"], o["level"]) for o in first] == [("chain", "Started step S1", "next in order", "room")]
    assert first[0]["runId"] == store.get("planChains/p1")["runId"]
    ch.resume()  # nothing new decided: no new line
    assert len(lines(store)) == 1
    for s in ("S1", "S2", "S3"):
        report(store, s, "done")
        end(store, ch, "done")
        ch.resume()
    whats = [o["what"] for o in lines(store)]
    assert whats == ["Started step S1", "Started step S2", "Started step S3", "Run all steps: all steps done"]


def test_a_stop_says_why():
    store = FakeStore()
    plan(store)
    ch = Chains(store, "PC", Push())
    ch.resume()
    end(store, ch, "failed")
    ch.resume()
    last = lines(store)[-1]
    assert last["what"] == "Run all steps: stopped" and "the run failed" in last["why"]


# ---- B: the room lead decides, per plan

def lead_plan(store, on=True):
    plan(store)
    store.put_many({"planPicks/p1": {"planId": "p1", "lead": on, "steps": {"S1": {"needs": []}, "S2": {"needs": []}, "S3": {"needs": ["S1"]}}}})


def test_with_the_switch_off_the_rules_order_starts_the_first_step_and_no_question_is_asked():
    store = FakeStore()
    lead_plan(store, on=False)
    Chains(store, "PC", Push()).resume()
    assert store.get("planChains/p1")["stepId"] == "S1" and not store.where("coordinator", "planId", "p1")


def test_the_room_lead_is_asked_only_among_the_steps_the_rules_allow_and_its_pick_starts():
    store = FakeStore()
    lead_plan(store)
    ch = Chains(store, "PC", Push())
    ch.resume()
    c = store.get("planChains/p1")
    q = store.get(f"coordinator/{c['leadAsk']}")
    assert q["kind"] == "lead" and [o["label"] for o in q["options"]] == ["S1", "S2"]  # S3 needs S1: not offered
    assert not c.get("runId")  # nothing started while the lead thinks; the one order is the ask
    assert [(o["who"], o["what"]) for o in lines(store)] == [("chain", "Asked the room lead which step starts: S1, S2")]
    assert ch.resume() == []  # still thinking: no second question
    assert len(store.where("coordinator", "planId", "p1")) == 1
    run = store.get(f"commands/{q['commandId']}")
    assert run["action"] == "coordinator" and run["questionId"] == q["id"]
    text = prompt_for(store.get("plans/p1"), q)
    assert "room lead" in text and "- S1: step 1" in text and "- S2: step 2" in text and "S3" not in text
    a = parse_answer('thinking\n{"choice": "S2", "text": "S2 unblocks the test data"}', q["options"])
    store.update(f"coordinator/{q['id']}", {"status": "answered", "answer": a})
    ch.lead_answer(q["id"])
    c = store.get("planChains/p1")
    assert c["stepId"] == "S2" and c["leadAsk"] is None and c["leadPick"] is None
    o = lines(store)[-1]
    assert (o["who"], o["what"]) == ("room lead", "Started step S2") and "S2 unblocks the test data" in o["why"]


def test_a_pick_that_is_not_an_allowed_step_or_no_answer_falls_back_to_the_rules_order():
    for answer in ({"status": "answered", "answer": parse_answer('{"choice": "S3", "text": "x"}', [{"label": "S1"}, {"label": "S2"}])},
                   {"status": "failed", "error": "The coordinator run failed with no answer line."}):
        store = FakeStore()
        lead_plan(store)
        ch = Chains(store, "PC", Push())
        ch.resume()
        qid = store.get("planChains/p1")["leadAsk"]
        store.update(f"coordinator/{qid}", answer)
        ch.lead_answer(qid)
        c = store.get("planChains/p1")
        o = lines(store)[-1]
        assert c["stepId"] == "S1" and o["who"] == "chain" and "the rules' order" in o["why"], (answer, o)


def test_one_ready_step_asks_nobody():
    store = FakeStore()
    plan(store)
    store.put_many({"planPicks/p1": {"planId": "p1", "lead": True, "steps": {}}})
    Chains(store, "PC", Push()).resume()
    assert store.get("planChains/p1")["stepId"] == "S1" and not store.where("coordinator", "planId", "p1")


# ---- the fast track

def test_a_tool_call_becomes_a_plain_line_with_no_path_and_no_command():
    assert line_of("Read", {"file_path": "K:\\Projects\\x\\secret-plan\\office.ts"}) == ("read", "Reads office.ts", "office.ts")
    assert line_of("Edit", {"file_path": "/a/b/ui.css"})[:2] == ("write", "Edits ui.css")
    kind, text, _ = line_of("Bash", {"command": "curl -H 'Authorization: Bearer abc' http://x", "description": "Run the page tests"})
    assert (kind, text) == ("run", "Run the page tests") and "curl" not in text
    assert line_of("Bash", {"command": "rm -rf x"})[1] == "Runs a command"
    assert line_of("mcp__agent-inbox__inbox_ask", {"title": "Which layout?"}) == ("ask", "Asks: Which layout?", "")
    assert line_of("mcp__agent-inbox__inbox_result", {"title": "s4 built"})[0] == "result"
    assert line_of("mcp__x__whatever", None) == ("other", "Uses whatever", "")


class TStore(FakeStore):
    pass


class Runs:
    def __init__(self, out_dir):
        self.store, self.push, self.out_dir = TStore(), None, out_dir
        self.store.put_many({"commands/r1": {"id": "r1", "planId": "p1", "stepId": "S1", "sessionId": "sess1", "machine": "PC"}})
        self.procs = {"r1": object()}

    def prefs(self):
        return {}


def use(tid, name, inp):
    return json.dumps({"type": "assistant", "message": {"content": [{"type": "tool_use", "id": tid, "name": name, "input": inp}]}}) + "\n"


def test_the_track_row_follows_the_runs_calls_and_goes_when_the_run_is_gone(tmp_path):
    t = [1000.0]
    r = Runs(tmp_path)
    w = Watchdog(r, clock=lambda: t[0])
    out = tmp_path / "r1.out"
    out.write_text(use("a", "Read", {"file_path": "K:/w/office.ts"}), encoding="utf-8")
    w.scan()
    row = r.store.get("runTracks/r1")
    assert (row["text"], row["kind"], row["n"], row["files"], row["planId"], row["stepId"], row["sessionId"]) == ("Reads office.ts", "read", 1, 1, "p1", "S1", "sess1")
    t[0] += 2  # under track.EVERY: not read yet
    with open(out, "a", encoding="utf-8") as f:
        f.write(use("b", "Edit", {"file_path": "K:/w/office.ts"}))
    w.scan()
    assert r.store.get("runTracks/r1")["n"] == 1
    t[0] += 4
    w.scan()
    row = r.store.get("runTracks/r1")
    assert (row["text"], row["n"], row["files"]) == ("Edits office.ts", 2, 1) and [x["text"] for x in row["last"]] == ["Edits office.ts", "Reads office.ts"]
    t[0] += 6
    w.scan()  # no new call: the row is not written again
    assert r.store.get("runTracks/r1")["at"] == row["at"]
    with open(out, "a", encoding="utf-8") as f:
        f.write("".join(use(f"c{i}", "Grep", {"pattern": f"p{i}"}) for i in range(12)))
    t[0] += 6
    w.scan()
    row = r.store.get("runTracks/r1")
    assert row["n"] == 14 and len(row["last"]) == KEEP
    r.procs.clear()
    t[0] += 6
    w.scan()
    assert r.store.get("runTracks/r1") is None
    kept = r.store.get("commands/r1")["track"]  # the last 8 lines stay with the run for the replay
    assert (kept["n"], kept["files"], len(kept["last"])) == (14, 1, KEEP) and kept["last"][0]["text"] == row["last"][0]["text"]


# ---- Ask

def test_the_ask_prompt_forbids_any_change_and_its_answer_stays_on_the_command():
    assert "change nothing" in ask_prompt("") and "What are you doing right now" in ask_prompt("")

    class R:
        store = FakeStore()
    R.store.put_many({"commands/a1": {"id": "a1", "action": "ask_run", "sessionId": "sess1"}})
    Asks(R).finished({"id": "a1"}, "done", "I am reading the tests.\nNext I fix one.")
    assert R.store.get("commands/a1")["answer"]["text"] == "I am reading the tests. Next I fix one."
    Asks(R).finished({"id": "a1"}, "failed", "", "boom")
    a = R.store.get("commands/a1")["answer"]
    assert a["text"] == "" and a["error"] == "boom"
