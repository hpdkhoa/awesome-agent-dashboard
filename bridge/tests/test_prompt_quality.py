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


# s7: the per-model note is held off (the s3 rerun scored lower with it); with the switch on, it rides in the scope
def test_model_note_held_off_and_works_when_on(monkeypatch):
    from agent_bridge import planfrom
    assert scoped("hi", "qa", "", "claude-opus-5-5") == scoped("hi", "qa", "")
    monkeypatch.setattr(planfrom, "MODEL_NOTES_ON", True)
    o = scoped("hi", "qa", "", "claude-opus-5-5")
    f = scoped("hi", "", "s2", "claude-fable-5-2")
    assert "literally" in o and "goal and limits" in f
    assert scoped("hi", "", "", "claude-opus-5-5") == "hi"
    assert "literally" not in scoped("hi", "qa", "", "claude-sonnet-5-5")
    assert "literally" in message_command("c", "hi", "sid", kind="step", model="claude-opus-5-5")[2]
    assert "goal and limits" in start_command("c", "hi", "sid", model="claude-fable-5-2", step="s1")[2]
