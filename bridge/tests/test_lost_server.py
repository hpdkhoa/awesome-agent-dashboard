"""The owner's pick, 2026-11-30, after run 481e6988 ended with "MCP tool mcp__agent-inbox__inbox_approve ... not found":
"Start log and one retry"."""
import test_runs
from agent_bridge.runs import NO_APPROVAL, RETRY_NOTE
from agent_bridge.startlog import StartLog
from test_runs import cmd, setup, wait_done

LOST = f'''
import sys
sys.stdin.buffer.read()
print("Error: {NO_APPROVAL}. Available MCP tools: none", file=sys.stderr); sys.exit(1)
'''


def lost_setup(tmp_path, monkeypatch, fake=LOST):
    monkeypatch.setattr(test_runs, "FAKE", fake)
    return setup(tmp_path, monkeypatch)


def again(store, cid):
    return list(store.where("commands", "continueOf", cid))


def test_the_error_text_is_the_one_claude_gave():
    assert NO_APPROVAL in ("Error: MCP tool mcp__agent-inbox__inbox_approve (passed via --permission-prompt-tool) not "
                           "found. Available MCP tools: mcp__claude_ai_Claude_Docs__batch")


def test_a_message_goes_again_once_with_its_answers(tmp_path, monkeypatch):
    store, runs, work = lost_setup(tmp_path, monkeypatch)
    for i in ("i1", "i2"):
        store.put_many({f"inbox/{i}": {"id": i, "status": "delivering", "commandId": "m1", "machine": "PC"}})
    cmd(store, "m1", action="message", sessionId="s9", cwd=str(work), prompt="hi", kind="goal", planId="p1", stepId="s2",
        model="claude-opus-5-5", effort="low", inboxId="i1", inboxIds=["i1", "i2"], createdAt="1")
    c = wait_done(runs, "m1", store)
    assert c["status"] == "failed" and c["continuedBy"]
    n = store.get(f"commands/{c['continuedBy']}")
    assert n["serverRetry"] is True and n["sessionId"] == "s9" and n["prompt"] == RETRY_NOTE + "hi"
    assert (n["kind"], n["planId"], n["stepId"], n["inboxIds"]) == ("goal", "p1", "s2", ["i1", "i2"])
    assert (n["model"], n["effort"]) == ("claude-opus-5-5", "low")  # the run's own picks go with it
    end = wait_done(runs, n["id"], store)  # the retry meets the same error: it fails, no third run
    assert end["status"] == "failed" and not end.get("continuedBy") and again(store, n["id"]) == []
    for i in ("i1", "i2"):  # then as any failed answer: waiting again, tried by deliver after its 10 minutes
        assert store.get(f"inbox/{i}")["status"] == "answered" and NO_APPROVAL in store.get(f"inbox/{i}")["error"]


def test_answers_have_one_sender_while_the_retry_goes(tmp_path, monkeypatch):
    store, runs, work = lost_setup(tmp_path, monkeypatch)
    store.put_many({"inbox/i1": {"id": "i1", "status": "delivering", "commandId": "m1", "machine": "PC"}})
    cmd(store, "m1", action="message", sessionId="s9", cwd=str(work), prompt="hi", inboxId="i1", createdAt="1")
    c = wait_done(runs, "m1", store)
    item = store.get("inbox/i1")
    assert item["commandId"] == c["continuedBy"] and item["status"] == "delivering"


def test_a_start_with_no_log_starts_again_once(tmp_path, monkeypatch):
    store, runs, work = lost_setup(tmp_path, monkeypatch)
    cmd(store, "c1", action="start", folder=str(work), prompt="hello", createdAt="1")
    c = wait_done(runs, "c1", store)
    n = store.get(f"commands/{c['continuedBy']}")
    assert n["action"] == "start" and n["prompt"] == "hello" and n["serverRetry"] is True
    assert not wait_done(runs, n["id"], store).get("continuedBy")


def test_another_failure_and_other_runs_are_not_sent_again(tmp_path, monkeypatch):
    store, runs, work = lost_setup(tmp_path, monkeypatch, test_runs.FAKE)
    cmd(store, "c1", action="start", folder=str(work), prompt="fail", createdAt="1")
    assert wait_done(runs, "c1", store)["status"] == "failed" and again(store, "c1") == []
    store.put_many({"commands/x": {"id": "x", "action": "start", "status": "failed", "machine": "PC"},
                    "commands/e": {"id": "e", "action": "evidence", "status": "failed", "machine": "PC"}})
    assert runs.retry_lost_server("x", "boom") is None
    assert runs.retry_lost_server("e", NO_APPROVAL) is None


def test_the_start_log_writes_each_step_as_it_is_reached(tmp_path):
    p = tmp_path / "inbox-start.log"
    s = StartLog(p, "abcdef123456", began=0)
    s.step("python")
    assert p.read_text(encoding="utf-8").split()[2:4] == ["abcdef12", "python"]  # there before the next step
    s.step("ready")
    assert len(p.read_text(encoding="utf-8").splitlines()) == 2
    StartLog(tmp_path / "no" / "dir" / "x.log", "s").step("python")  # cannot be written: the server goes on
    p.write_text("a line\n" * 300_000, encoding="utf-8")
    before = p.stat().st_size
    s.trim()
    assert p.stat().st_size <= before / 2 + 10
