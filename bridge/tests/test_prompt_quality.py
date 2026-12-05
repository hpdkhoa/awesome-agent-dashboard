"""Plan 6ac2e964 s4 to s7: intent box, edge-case round, restate check, per-model text."""
from agent_bridge.inbox import clean_parts
from agent_bridge.planfrom import KIND_PROMPTS, intent_text, plan_prompt, scoped, with_intent
from agent_bridge.restate import clean_restate, gaps
from agent_bridge.runs import message_command, start_command


# s4: the intent box goes into the prompt in the idea-shaper form; empty fields stay out
def test_intent_box_lines_and_empty_fields_left_out():
    t = intent_text({"goal": "steps visible on phone", "why": "", "limits": "  390 px  wide ", "done": "titles show"})
    assert "- Goal: steps visible on phone" in t and "- Limits: 390 px wide" in t and "- Done means: titles show" in t
    assert "Why" not in t and "good result" not in t
    assert intent_text({}) == "" and intent_text(None) == "" and with_intent("hi", {"why": " "}) == "hi"


def test_intent_reaches_the_plan_prompt_and_a_blank_box_changes_nothing():
    base = plan_prompt("S", "F", 2, "C")
    assert plan_prompt("S", "F", 2, "C", intent={}) == base
    assert "- Why: owner reads on the phone" in plan_prompt("S", "F", 2, "C", intent={"why": "owner reads on the phone"})


# s5: the edge-case round is written but held off (the s3 rerun scored lower with it); the switch keeps it out
def test_edge_case_round_is_held_off():
    from agent_bridge import planfrom
    assert planfrom.EDGE_ROUND_ON is False
    assert "edge-case round" not in plan_prompt("S", "F", 2, "C")
    assert "390 px" in planfrom.EDGE_ROUND and "Keep" in planfrom.EDGE_ROUND
    assert "Keep and Drop" not in KIND_PROMPTS["step"]


# s6: the restate check marks the owner's quoted words the restate never covers
def test_restate_gaps_mark_uncovered_owner_words():
    g = gaps("the steps on mobile missed the name, newest first", "Show each step name on a phone, oldest last.")
    assert "mobile" in g and "newest" in g and "missed" in g
    assert "steps" not in g and "name" not in g  # covered, light stem
    assert clean_restate("", "goal") is None
    r = clean_restate({"text": "Show step names on a phone."}, 'Goal: "step names on mobile"')
    assert r["quote"] == "step names on mobile" and r["gaps"] == ["mobile"]


def _parts(restate):
    return {"goal": 'The owner: "keep titles visible on mobile"', "summary": "", "rules": [], "lessons": [],
            "leftover": [], "steps": [{"id": "s1", "title": "t", "does": "d", "check": "c"}],
            "board": {"what_for": "w", "idea": ["i"], "product": [{"feature": "f", "steps": ["s1"]}], "restate": restate}}


def test_board_keeps_restate_with_gaps():
    b = clean_parts(_parts("Titles stay visible on a phone."))["board"]
    assert b["restate"]["gaps"] == ["keep", "mobile"]
    assert "restate" not in clean_parts(_parts(""))["board"]


# s7: the note is on for Opus only (the owner, 2026-12-05: "try Opus only"); Fable and other models get none
def test_model_note_opus_only(monkeypatch):
    from agent_bridge import planfrom
    o = scoped("hi", "qa", "", "claude-opus-5-5")
    assert "how the owner will see" in o
    assert scoped("hi", "", "s2", "claude-fable-5-2") == scoped("hi", "", "s2")
    assert scoped("hi", "qa", "", "claude-sonnet-5-5") == scoped("hi", "qa", "")
    assert scoped("hi", "", "", "claude-opus-5-5") == "hi"  # a plain message has no scope and no note
    assert "how the owner will see" in message_command("c", "hi", "sid", kind="step", model="claude-opus-5-5")[2]
    assert "how the owner will see" in plan_prompt("S", "F", 2, "C", model="claude-opus-5-5")
    assert "Reply in short lines" not in plan_prompt("S", "F", 2, "C", model="claude-fable-5-2")
    monkeypatch.setattr(planfrom, "MODEL_NOTES_ON", frozenset({"claude-fable-5-2"}))
    assert "goal and limits" in start_command("c", "hi", "sid", model="claude-fable-5-2", step="s1")[2]


# s5 live trial: the round for one run only, with the owner's recent misses (s8) in it
def test_edge_round_for_one_run_with_misses():
    p = plan_prompt("S", "F", 2, "C", edge=True, misses=[{"text": "Missed (edge case) on {x}: titles hidden on phone"}])
    assert p.index("edge-case round") < p.index("Then open the plan with plan_start")
    assert "titles hidden on phone" in p and "{x}" in p
    assert "edge-case round" not in plan_prompt("S", "F", 2, "C", edge=False)


# s8: a missed note on a result card becomes a KB find with area "missed", and the card keeps it
def test_missed_note_saved_as_find(tmp_path):
    from agent_bridge.localdb import LocalStore
    from agent_bridge.runs import Runs
    store = LocalStore(tmp_path / "db.sqlite")
    store.put_many({"inbox/i1": {"id": "i1", "kind": "result", "title": "Board", "planId": "p1", "stepId": "s2"},
                    "commands/c1": {"id": "c1", "action": "missed", "inboxId": "i1", "kind": "limit", "text": " no  phone check "},
                    "commands/c2": {"id": "c2", "action": "missed", "inboxId": "nope", "text": "x"}})
    r = Runs.__new__(Runs)
    r.store = store
    assert "saved as find:" in r._missed(store.get("commands/c1"))
    item = store.get("inbox/i1")
    assert item["missed"]["kind"] == "limit" and item["missed"]["text"] == "no phone check"
    rec = store.get(f"records/{item['missed']['record']}")
    assert rec["area"] == "missed" and rec["plan"] == "p1" and "no phone check" in rec["text"]
    assert [m["id"] for m in r._recent_misses()] == [rec["id"]]
    assert "refused" in r._missed(store.get("commands/c2"))
