"""A lost run runs again by itself, and a continue resumes the sub agents the limit cut (session c1146c48, 2026-12-31:
rows 255f590e and 850b41ae ended "lost" and nothing ran them again; continue 7057853c ran as a fork that said
BESIDE-WAIT in 15 s; the 3 sub agents the 5-hour limit cut were started again as new agents and lost their context)."""
import shutil
from pathlib import Path

from agent_bridge.cutagents import BLOCK_HEAD, cut_agents, cut_block
from agent_bridge.handoff import handoff_prompt
from agent_bridge.runs import CONTINUE_NOTE, LOST_NOTE, LOST_TWICE
from test_liveturn import Window, busy_session
from test_runs import cmd, setup

FIX = Path(__file__).parent / "fixtures" / "cutagents"
SID = "c1146c48-bfba-443d-aecc-9b131aeb728f"
CUT = ["a07378ad1cf55c7b9", "ae80d37ce9dd9ea29", "a703b979e61a1dfdb"]


def lost_row(store, cid, **f):
    """A row an earlier bridge left running whose process is gone: forget_lost marks it lost."""
    cmd(store, cid, status="running", action="message", **f)


def reruns(store, cid):
    return list(store.where("commands", "continueOf", cid))


def real_log(tmp_path):
    """The fixture (lines of the real session log, as they are) in the test's logs folder, transcripts beside it."""
    dst = tmp_path / "logs" / "proj"
    shutil.copy(FIX / f"{SID}.jsonl", dst / f"{SID}.jsonl")
    shutil.copytree(FIX / SID, dst / SID)
    return dst / f"{SID}.jsonl"


# -- Fix 4: cut_agents ------------------------------------------------------------------------------------------------

def test_the_real_log_gives_exactly_the_three_agents_the_limit_cut():
    got = cut_agents(FIX / f"{SID}.jsonl")
    assert [a["id"] for a in got] == CUT
    assert [a["description"] for a in got] == ["Typing hand shape + grip hook", "Office people houses 5-8",
                                               "Office people houses 1-4"]
    assert all(a["limit"] == "You've hit your 5-hour limit · resets 1:30am (Asia/Ho_Chi_Minh)" for a in got)
    assert got[0]["when"] == "2026-12-31T17:51:48.195Z"
    assert all(a["transcript"] == str(FIX / SID / "subagents" / f"agent-{a['id']}.jsonl") for a in got)
    ids = {a["id"] for a in got}
    # a11a5a99 was cut at 06:28, resumed with SendMessage at 10:42 and finished at 11:14; add87b11 finished; the two
    # quoted in the session's first handoff prompt belong to session 3d8af6a8
    assert not ids & {"a11a5a9989bc49562", "add87b11d5c64ad10", "a301f2a0716cba73e", "a013169ee9d2eda40"}


def note(tid, status, summary, use="toolu_x", sid="s1"):
    return {"type": "user", "timestamp": f"2026-12-31T{tid[-2:]}:00:00Z", "message": {"role": "user", "content": (
        f"<task-notification>\n<task-id>{tid}</task-id>\n<tool-use-id>{use}</tool-use-id>\n<output-file>K:\\tmp\\{sid}"
        f"\\tasks\\{tid}.output</output-file>\n<status>{status}</status>\n<summary>{summary}</summary>\n</task-notification>")}}


LIMIT = ("Agent \"{}\" failed: Agent terminated early due to an API error: You've hit your 5-hour limit · resets 3:30pm "
         "(Asia/Ho_Chi_Minh) (error type rate_limit, HTTP 429, request id req_1, model sent to the API: claude-opus-5-5)")


def send(use, to):
    return {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": use, "name": "SendMessage",
                                                          "input": {"to": to, "message": "go on"}}]}}


def result(use, ok=True):
    return {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": use, "is_error": not ok,
                                                     "content": "ok" if ok else "No agent with that id"}]},
            "toolUseResult": {"success": ok}}


def write_log(path, lines):
    import json

    path.write_text("\n".join(json.dumps(x) for x in lines) + "\n", encoding="utf-8")
    return path


def test_a_cut_agent_resumed_and_finished_later_is_not_listed(tmp_path):
    log = write_log(tmp_path / "s1.jsonl", [
        note("a01", "failed", LIMIT.format("one")), send("t1", "a01"), result("t1"),
        note("a02", "completed", 'Agent "one" finished'.replace("one", "one")),  # another agent, finished
        note("a01", "completed", 'Agent "one" finished'),
        note("a03", "failed", LIMIT.format("three")), send("t3", "a03"), result("t3", ok=False),  # resume refused
        note("a04", "failed", LIMIT.format("four")), send("t4", "a04"),  # resumed, still working (no notice yet)
        note("a05", "failed", 'Agent "five" failed: a tool crashed'),  # not the limit
        note("a06", "failed", LIMIT.format("six"), sid="other"),  # quoted from another session
        note("b07", "completed", 'Background command "x" completed (exit code 0)'),
    ])
    got = cut_agents(log)
    assert [a["id"] for a in got] == ["a03"] and got[0]["description"] == "three" and got[0]["transcript"] == ""
    assert cut_agents(tmp_path / "missing.jsonl") == []


def test_the_block_names_each_agent_and_says_to_resume_it():
    got = cut_agents(FIX / f"{SID}.jsonl")
    b = cut_block(got)
    assert b.startswith(BLOCK_HEAD) and all(f"- {i}: " in b for i in CUT)
    assert "SendMessage to its id" in b and "Do not start a new agent" in b and "not known" in b and "transcript" in b
    assert cut_block([]) == ""


# -- Fix 4: the continue carries the block ----------------------------------------------------------------------------

def test_a_continue_names_the_cut_agents_once(tmp_path, monkeypatch):
    store, runs, work = setup(tmp_path, monkeypatch)
    real_log(tmp_path)
    cmd(store, "p1", action="message", status="paused", sessionId=SID, cwd=str(work), prompt="build the houses",
        auto="background")
    nid, _ = runs.continue_run("p1")
    n = store.get(f"commands/{nid}")
    assert n["prompt"].startswith(CONTINUE_NOTE + "build the houses\n\n" + BLOCK_HEAD)
    assert all(f"- {i}: " in n["prompt"] for i in CUT)
    # paused again, continued again: one note, one block
    store.update(f"commands/{nid}", {"status": "paused"})
    again = store.get(f"commands/{runs.continue_run(nid)[0]}")["prompt"]
    assert again.count(BLOCK_HEAD) == 1 and again.count(CONTINUE_NOTE) == 1 and again == n["prompt"]


def test_the_block_reaches_a_fresh_session_whole(tmp_path):
    """A continue handed to a fresh session: _fresh_message passes the row's prompt as the message of handoff_prompt,
    which puts it whole under "The owner's message now" (handoff.py: tail.append(f"## The owner's message now\\n{message}"))."""
    text = LOST_NOTE + "build the houses\n\n" + cut_block(cut_agents(FIX / f"{SID}.jsonl"))
    prompt = handoff_prompt(SID, "x.jsonl", [{"n": 1, "prompt": "p" * 50000, "text": "r" * 50000}], text)
    assert prompt.endswith("## The owner's message now\n" + text)


# -- Fix 3: rerun_lost ------------------------------------------------------------------------------------------------

def test_a_lost_message_runs_again_once_with_its_fields_and_answers(tmp_path, monkeypatch):
    store, runs, work = setup(tmp_path, monkeypatch)
    real_log(tmp_path)
    store.put_many({"inbox/i1": {"id": "i1", "status": "delivering", "commandId": "m1", "machine": "PC"}})
    lost_row(store, "m1", sessionId=SID, cwd=str(work), prompt="hi", kind="goal", planId="p1", stepId="s2",
             model="claude-opus-5-5", effort="low", inboxId="i1", createdAt="1")
    log = runs.forget_lost()
    old = store.get("commands/m1")
    assert old["status"] == "lost" and old["continuedBy"]
    n = store.get(f"commands/{old['continuedBy']}")
    assert n["continueOf"] == "m1" and n["lostRetry"] is True and n["sessionId"] == SID and n["status"] == "new"
    assert n["prompt"].startswith(LOST_NOTE + "hi\n\n" + BLOCK_HEAD)  # its session's cut agents too
    assert (n["kind"], n["planId"], n["stepId"], n["model"], n["effort"]) == ("goal", "p1", "s2", "claude-opus-5-5", "low")
    assert store.get("inbox/i1")["commandId"] == n["id"] and store.get("inbox/i1")["status"] == "delivering"
    assert any("m1: continued as" in x for x in log)
    assert runs.rerun_lost("m1")[0] is None and len(reruns(store, "m1")) == 1  # one rerun per row


def test_one_rerun_per_session_the_newest_owner_message_wins(tmp_path, monkeypatch):
    store, runs, work = setup(tmp_path, monkeypatch)
    lost_row(store, "bg1", sessionId="s9", cwd=str(work), prompt="(the session's own turn) a job ended", auto="background",
             createdAt="2026-12-31T18:05:12+00:00")
    lost_row(store, "m1", sessionId="s9", cwd=str(work), prompt="older owner message", createdAt="2026-12-31T17:00:00+00:00")
    lost_row(store, "m2", sessionId="s9", cwd=str(work), prompt="newest owner message", createdAt="2026-12-31T17:30:00+00:00")
    lost_row(store, "o1", sessionId="s8", cwd=str(work), prompt="other session", createdAt="2026-12-31T17:00:00+00:00")
    log = runs.forget_lost()
    assert len(reruns(store, "m2")) == 1 and reruns(store, "m1") == reruns(store, "bg1") == []
    nid = reruns(store, "m2")[0]["id"]
    assert store.get("commands/m1")["lostCoveredBy"] == nid and store.get("commands/bg1")["lostCoveredBy"] == nid
    assert len(reruns(store, "o1")) == 1  # another session: its own rerun
    assert sum("covered by rerun" in x for x in log) == 2


def test_own_turns_alone_rerun_the_newest(tmp_path, monkeypatch):
    # the real case: 255f590e and 850b41ae were both the session's own turns
    store, runs, work = setup(tmp_path, monkeypatch)
    lost_row(store, "850b", sessionId="s9", cwd=str(work), prompt="(own) a", auto="background", createdAt="2026-12-31T06:31:27+00:00")
    lost_row(store, "255f", sessionId="s9", cwd=str(work), prompt="(own) b", auto="background", createdAt="2026-12-31T18:05:12+00:00")
    runs.forget_lost()
    assert len(reruns(store, "255f")) == 1 and store.get("commands/850b")["lostCoveredBy"] == reruns(store, "255f")[0]["id"]


def test_a_lost_own_turn_behind_a_waiting_continue_is_covered_not_rerun(tmp_path, monkeypatch):
    # the real case 2027-01-02: ghost row 83ee336d (a job notice, no turn) held session d0e77756; continue 40e780bc
    # waited behind it; the restart lost 83ee336d and reran it as 1d2b540e, a second continue of the same session
    store, runs, work = setup(tmp_path, monkeypatch)
    lost_row(store, "83ee", sessionId="s9", cwd=str(work), prompt="(the session's own turn) a job ended", auto="background",
             createdAt="2027-01-01T15:04:18+00:00")
    cmd(store, "40e7", status="waiting", action="message", sessionId="s9", cwd=str(work), prompt="go on",
        continueOf="62b2", createdAt="2027-01-01T17:12:00+00:00")
    log = runs.forget_lost()
    assert reruns(store, "83ee") == [] and store.get("commands/83ee")["lostCoveredBy"] == "40e7"
    assert any("83ee: lost, covered by rerun 40e7" in x for x in log)


def test_a_rerun_lost_again_waits_for_the_owner(tmp_path, monkeypatch):
    store, runs, work = setup(tmp_path, monkeypatch)
    lost_row(store, "m1", sessionId="s9", cwd=str(work), prompt="hi", createdAt="1")
    runs.forget_lost()
    nid = reruns(store, "m1")[0]["id"]
    store.update(f"commands/{nid}", {"status": "running"})  # it started, then the bridge lost it too
    log = runs.forget_lost()
    r = store.get(f"commands/{nid}")
    assert r["status"] == "lost" and r["error"] == LOST_TWICE and r["lostTwice"] is True and reruns(store, nid) == []
    assert any("lost this run twice" in x for x in log)


def test_a_stopped_row_a_gone_fork_and_a_finished_row_are_not_rerun(tmp_path, monkeypatch):
    import json

    store, runs, work = setup(tmp_path, monkeypatch)
    (tmp_path / "logs" / "proj" / "parent-here.jsonl").write_text("{}\n")
    for cid, f in {"st": {}, "fg": {"forkOf": "parent-gone"}, "fh": {"forkOf": "parent-here"}, "fin": {},
                   "pl": {"action": "plan"}}.items():
        cmd(store, cid, **{"status": "lost", "action": "message", "sessionId": f"s-{cid}", "cwd": str(work), "prompt": "x", **f})
    cmd(store, "stop1", action="stop", target="st", status="done")
    (tmp_path / "out").mkdir(exist_ok=True)
    (tmp_path / "out" / "fin.out").write_text(json.dumps({"result": "all done"}), encoding="utf-8")
    assert "owner stopped" in runs.rerun_lost("st")[1]
    assert "parent session parent-gone is gone" in runs.rerun_lost("fg")[1]
    assert "finished, not rerun" in runs.rerun_lost("fin")[1]
    assert "Only a start or a message" in runs.rerun_lost("pl")[1]
    assert runs.rerun_lost("fh")[0] is not None  # its parent is there: it runs again
    assert all(reruns(store, c) == [] for c in ("st", "fg", "fin", "pl"))
    assert "not lost" in runs.rerun_lost("stop1")[1]


def test_a_continue_never_runs_as_a_fork(tmp_path, monkeypatch):
    # run 7057853c (2026-12-31): a continue ran as a fork of the busy session and said BESIDE-WAIT in 15 s
    import agent_bridge.projects as projects

    monkeypatch.setattr(projects, "all_projects", lambda store: [])  # FakeStore has no find (main's test_continue too)
    store, runs, work = setup(tmp_path, monkeypatch)
    runs.fork_turns, runs.budget = True, Window(10)
    sid = busy_session(tmp_path, store, runs, work, monkeypatch)
    cmd(store, "k1", action="message", sessionId=sid, cwd=str(work), prompt=LOST_NOTE + "go on", continueOf="old")
    runs.step()
    k = store.get("commands/k1")
    assert k["status"] == "waiting" and k["waitReason"] == "turn" and "forkCheck" not in k and not k.get("forkOf")
