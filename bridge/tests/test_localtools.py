"""s3b (plan 1c08f4c2): the agent tools of a local run. Ollama is faked; write and run wait for the owner's Allow."""
import json
import os
import shutil
import sys
import threading
import time

import pytest

from agent_bridge import localrun
from agent_bridge import localtools as lt
from agent_bridge.inbox import Inbox
from agent_bridge.runs import Runs, parse_result
from agent_bridge.texts import live_of
from test_inbox import FakeStore
from test_localrun import FakeOllama, Resp


def call(name, **args):
    return [{"message": {"content": "", "tool_calls": [{"function": {"name": name, "arguments": args}}]}, "done": False},
            {"message": {"content": ""}, "done": True, "prompt_eval_count": 200, "eval_count": 20, "eval_duration": 4_000_000_000}]


SAY = [{"message": {"content": "- finished"}, "done": False},
       {"message": {"content": ""}, "done": True, "prompt_eval_count": 300, "eval_count": 10, "eval_duration": 2_000_000_000}]


class Agent(FakeOllama):
    """Answers with the next scripted turn; the model can use tools unless told not."""

    def __init__(self, turns, able=True):
        super().__init__()
        self.turns, self.able = list(turns), able

    def __call__(self, req, timeout):
        if req.full_url.endswith("/api/show"):
            return Resp([], json.dumps({"model_info": {"q.context_length": 8192},
                                        "capabilities": ["tools"] if self.able else ["completion"]}).encode())
        if req.full_url.endswith("/api/chat") and json.loads(req.data).get("stream"):
            self.chat = self.turns.pop(0)
        return super().__call__(req, timeout)


@pytest.fixture
def go(tmp_path, monkeypatch):
    monkeypatch.delenv("OLLAMA_URL", raising=False)
    monkeypatch.setenv("PATH", os.path.dirname(sys.executable) + os.pathsep + os.environ["PATH"])
    root = tmp_path / "work"
    root.mkdir()
    (tmp_path / ".env").write_text("")

    def start(turns, answer=None, able=True, seen=None, **c):
        fake = Agent(turns, able)
        monkeypatch.setattr(localrun.urllib.request, "urlopen", fake)
        store = FakeStore()
        runs = Runs(store, "PC", [("work", str(root))], None, tmp_path / "out")
        runs.env_path = tmp_path / ".env"
        runs.local_models.opener = fake
        store.docs["commands/a1"] = {"id": "a1", "action": "local", "machine": "PC", "status": "new", "createdAt": "1",
                                     "model": "qwen3:4b-instruct", "prompt": "Do it.", "tools": True, **c}
        end = time.time() + 30
        while time.time() < end:
            runs.step([store.get("commands/a1")] if store.get("commands/a1")["status"] == "new" else [])
            p = runs.procs.get("a1")
            if p is not None and hasattr(p, "approver"):
                p.approver.poll = 0.02
            for i in [d for k, d in list(store.docs.items()) if k.startswith("inbox/") and d["status"] == "open"]:
                if answer:
                    if seen is not None:
                        seen(i)
                    store.update(f"inbox/{i['id']}", {"status": "answered", "answer": {"choice": answer, "text": "", "at": "x"}})
                elif answer == "" and p is not None:
                    p.kill()
            if store.get("commands/a1")["status"] not in ("new", "running", "stopping"):
                out = tmp_path / "out" / "a1.out"
                return store.get("commands/a1"), [d for k, d in store.docs.items() if k.startswith("inbox/")], fake, (
                    out.read_text(encoding="utf-8") if out.exists() else "")
            time.sleep(0.02)
        raise AssertionError("agent run did not end")

    return start, root, tmp_path


def test_read_and_list_ask_nothing(go):
    start, root, _ = go
    (root / "a.txt").write_text("hello port 8471", encoding="utf-8")
    (root / ".env").write_text("K=1")
    c, items, fake, out = start([call("list_folder", path=str(root)), call("read_file", path=str(root / "a.txt")), SAY])
    assert c["status"] == "done" and items == [] and [t["outcome"] for t in c["toolCalls"]] == ["done", "done"]
    assert c["modelCalls"] == 3 and c["tokensPerSec"] == 5.0
    tools = [m["content"] for m in fake.sent[-1]["messages"] if m["role"] == "tool"]
    assert "a.txt" in tools[0] and ".env" not in tools[0] and "8471" in tools[1]
    assert parse_result(out)["result"] == "- finished" and live_of(out)["tools"] == 2
    assert {t["function"]["name"] for t in fake.sent[0]["tools"]} == {"list_folder", "read_file", "write_file", "run_command"}


def test_write_waits_for_allow_and_writes_what_was_shown(go):
    start, root, _ = go
    f = root / "n.md"

    def seen(item):
        assert not f.exists() and item["kind"] == "approval" and item["title"].startswith("Allow write_file?")
        shown = json.loads(item["text"])
        assert shown == {"path": str(f.resolve()), "file": "a new file", "content": "one\ntwo\n"} and item["runId"] == "a1"

    c, items, _, _ = start([call("write_file", path=str(f), content="one\ntwo\n"), SAY], "Allow", seen=seen)
    assert c["status"] == "done" and f.read_bytes() == b"one\ntwo\n" and c["toolCalls"][0]["outcome"] == "allowed"
    assert items[0]["status"] == "delivered" and not list(root.glob(".local-run-*"))


@pytest.mark.parametrize("answer", ["Deny", "allow", "Allow it"])
def test_anything_but_allow_does_nothing(go, answer):
    start, root, _ = go
    c, _, fake, _ = start([call("write_file", path=str(root / "n.md"), content="x"), SAY], answer)
    assert not (root / "n.md").exists() and c["toolCalls"][0]["outcome"] == "denied"
    assert "denied" in fake.sent[-1]["messages"][-1]["content"]


def test_run_waits_for_allow_and_has_no_key_in_its_env(go, monkeypatch):
    start, root, _ = go
    monkeypatch.setenv("GEMINI_API_KEY", "x1")
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "x2")
    (root / "p.py").write_text("import os\nprint('cwd', os.path.basename(os.getcwd()), [k for k in os.environ if 'KEY' in k or 'TOKEN' in k])", "utf-8")
    c, _, fake, _ = start([call("run_command", program="python", args=["p.py"], folder=str(root)), SAY], "Allow")
    assert c["toolCalls"][0]["outcome"] == "allowed", c["toolCalls"]
    said = fake.sent[-1]["messages"][-1]["content"]
    assert "exit 0" in said and "cwd work []" in said


def test_run_is_not_started_when_denied(go):
    start, root, _ = go
    (root / "p.py").write_text("open('made.txt','w').close()")
    c, items, _, _ = start([call("run_command", program="python", args=["p.py"], folder=str(root)), SAY], "Deny")
    assert len(items) == 1 and not (root / "made.txt").exists() and c["toolCalls"][0]["outcome"] == "denied"


def test_outside_and_secret_calls_are_refused_with_no_question(go):
    start, root, tmp = go
    (tmp / "out.txt").write_text("private words")
    (root / ".env").write_text("KEY=1")
    turns = [call("read_file", path=str(tmp / "out.txt")), call("read_file", path=str(root / ".." / "out.txt")),
             call("read_file", path=str(root / ".env")), call("read_file", path="a.txt"), call("list_folder", path=str(tmp)),
             call("write_file", path=str(tmp / "w.txt"), content="x"), call("write_file", path=str(root / ".env"), content="x"),
             call("run_command", program="python", args=["p.py"], folder=str(tmp)), call("delete_file", path=str(root)), SAY]
    c, items, fake, _ = start(turns, "Allow")
    assert [t["outcome"] for t in c["toolCalls"]] == ["refused"] * 9 and items == []
    assert "private words" not in json.dumps(fake.sent) and not (tmp / "w.txt").exists() and (root / ".env").read_text() == "KEY=1"


def test_links_streams_and_odd_names_do_not_leave_the_wall(tmp_path):
    root = tmp_path / "work"
    root.mkdir()
    (tmp_path / "x.txt").write_text("private")
    g = lt.Guard([("w", str(root))])
    bad = [str(root) + "-other", str(root / "a.txt") + ":b", str(root / ".env") + ".", os.path.join(str(root), "a.txt ", "b"),
           str(root / ".env" / "x"), str(root / "k.pem"), ""]
    try:
        os.symlink(tmp_path / "x.txt", root / "link.txt")
        bad.append(str(root / "link.txt"))
    except OSError:
        pass  # Windows without the right to make links
    if os.name == "nt":
        import _winapi

        (tmp_path / "d").mkdir()
        try:
            _winapi.CreateJunction(str(tmp_path / "d"), str(root / "j"))
            bad.append(str(root / "j" / "x.txt"))
        except OSError:
            pass  # a drive that makes no junction here (WinError 1392 on K:): there is none to walk out through
    for p in bad:
        with pytest.raises(lt.Refused):
            g.path(p)


@pytest.mark.parametrize("arg", ["{out}", "../out.txt", "--f={out}", "~/x", ".env", "-I../x", "import x; open(r'{out}')"])
def test_run_arguments_that_name_a_path_outside_are_refused(tmp_path, arg):
    root = tmp_path / "work"
    root.mkdir()
    (root / ".env").write_text("K=1")
    (tmp_path / "out.txt").write_text("x")
    g = lt.Guard([("w", str(root))])
    if os.name != "nt" and arg.startswith("import"):
        return  # a full path inside a longer argument is looked for by its drive
    with pytest.raises(lt.Refused):
        g.arg(arg.replace("{out}", str(tmp_path / "out.txt")), str(root))


def test_plain_run_arguments_pass(tmp_path):
    g = lt.Guard([("w", str(tmp_path))])
    (tmp_path / "notes.md").write_text("x")
    for a in ("-q", "notes.md", "https://example.com/a", "--n=3", str(tmp_path / "notes.md"), ""):
        g.arg(a, str(tmp_path))


def test_claude_and_batch_files_are_never_run(tmp_path):
    g = lt.Guard([("w", str(tmp_path))])
    for n in ("claude.exe", "npm.cmd"):
        (tmp_path / n).write_text("x")
        with pytest.raises(lt.Refused):
            lt.check_run(g, str(tmp_path / n), str(tmp_path))


def test_a_call_the_inbox_cannot_show_whole_is_refused(go):
    start, root, _ = go
    c, items, _, _ = start([call("write_file", path=str(root / "n.md"), content="x" * 4000),
                            call("write_file", path=str(root / "n.md"), content="password: abc"), SAY], "Allow")
    assert [t["outcome"] for t in c["toolCalls"]] == ["refused", "refused"] and items == [] and not (root / "n.md").exists()
    assert "\\u202e" in lt.shown({"content": "a‮b"})


def test_a_file_changed_while_asked_is_not_written(go):
    start, root, _ = go
    f = root / "n.md"
    c, _, _, _ = start([call("write_file", path=str(f), content="new"), SAY], "Allow", seen=lambda i: f.write_text("someone else"))
    assert f.read_text() == "someone else" and c["toolCalls"][0]["outcome"] == "refused"


def test_stop_closes_the_question_and_does_nothing(go):
    start, root, _ = go
    c, items, _, _ = start([call("write_file", path=str(root / "n.md"), content="x"), SAY], "")
    assert c["status"] != "done" and items[0]["status"] == "closed" and not (root / "n.md").exists()


def test_no_answer_in_time_is_a_deny():
    store = FakeStore()
    a = lt.Approver(Inbox(store, "PC", [], "", ""), run_id="r", model="m", seconds=0.1, poll=0.02)
    ok, why = a.ask("write_file", "{}", threading.Event())
    assert not ok and "in time" in why and store.docs[f"inbox/{a.ids[0]}"]["status"] == "closed"


def test_a_command_over_its_time_is_stopped(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", os.path.dirname(sys.executable) + os.pathsep + os.environ["PATH"])
    g = lt.Guard([("w", str(tmp_path))])
    (tmp_path / "s.py").write_text("import time\ntime.sleep(60)")
    c = lt.check_run(g, os.path.basename(shutil.which("python")), str(tmp_path), ["s.py"])
    t = time.time()
    assert "stopped after" in lt.do_run(g, c, threading.Event(), seconds=0.5) and time.time() - t < 15


def test_the_same_call_three_times_ends_the_run(go):
    start, root, _ = go
    c, _, _, _ = start([call("list_folder", path=str(root))] * 3)
    assert c["status"] == "failed" and "3 times" in c["error"]


def test_a_model_without_tools_is_refused(go):
    start, _, _ = go
    c, _, fake, _ = start([], able=False)
    assert c["status"] == "failed" and "cannot use tools" in c["error"] and fake.sent == []


def test_old_tool_answers_are_left_out_when_the_window_is_full(go):
    start, root, _ = go
    turns = []
    for i in range(7):
        (root / f"f{i}.txt").write_text(("word " * 30 + "\n") * 40)
        turns.append(call("read_file", path=str(root / f"f{i}.txt")))
    c, _, fake, _ = start(turns + [SAY])
    tools = [m["content"] for m in fake.sent[-1]["messages"] if m["role"] == "tool"]
    assert c["status"] == "done" and tools[0] == "[left out to fit]" and "word" in tools[-1]


def test_a_local_run_without_tools_is_as_before(go):
    start, _, _ = go
    c, _, fake, _ = start([SAY], tools=False)
    assert c["status"] == "done" and "tools" not in fake.sent[0] and "toolCalls" not in c


def step_plan(store, root):
    store.put_many({
        "plans/p1": {"id": "p1", "title": "T", "machine": "PC", "sessionId": "s1", "cwd": str(root), "current": 1,
                     "phase": "build", "kind": "parts"},
        "planVersions/p1_v1": {"parts": {"steps": [{"id": "S1", "title": "write the note", "does": "", "check": ""}]}}})


def test_a_local_step_reports_itself_with_step_report(go, monkeypatch):
    """The owner's picks, 2026-12-02: "5th tool: step_report", "30 for step runs". The step's report goes to the run's own
    result, as a Claude step's step_update does; done waits for its receipt (checking)."""
    start, root, _ = go
    real = Runs.step

    def with_plan(self, cmds):
        if not self.store.get("plans/p1"):
            step_plan(self.store, root)
        return real(self, cmds)

    monkeypatch.setattr(Runs, "step", with_plan)
    done = call("step_report", state="done", reply="- wrote the note", built=["n.md"],
                numbers=[{"metric": "files", "before": "0", "after": "1", "how": "listed"}],
                tests=[{"method": "read_file n.md", "result": "pass"}])
    c, items, fake, out = start([done, SAY], planId="p1", stepId="S1",
                                prompt="Work on step S1: write the note. Report it with step_update.")
    assert c["status"] == "done" and [t["outcome"] for t in c["toolCalls"]] == ["done"] and "endGuard" not in c
    assert "step_report" in {t["function"]["name"] for t in fake.sent[0]["tools"]}
    first = fake.sent[0]["messages"]
    assert "Report it with step_report." in first[-1]["content"] and str(root) in first[-1]["content"]
    assert "call step_report once" in first[0]["content"]
    tool = [m["content"] for m in fake.sent[-1]["messages"] if m["role"] == "tool"]
    assert tool == ["Saved step version 1 of S1 (done)."]


def test_a_local_step_with_no_report_is_flagged_and_gets_30_calls(go, monkeypatch):
    start, root, _ = go
    real = Runs.step

    def with_plan(self, cmds):
        if not self.store.get("plans/p1"):
            step_plan(self.store, root)
        return real(self, cmds)

    monkeypatch.setattr(Runs, "step", with_plan)
    c, _, fake, _ = start([SAY], planId="p1", stepId="S1", prompt="Work on step S1. Report it with step_update.")
    assert c["status"] == "done" and c["endGuard"]["openStep"] == "S1"
    assert lt.STEP_TURNS == 30 and lt.MAX_TURNS == 12


def test_step_report_refuses_a_second_report_and_other_states():
    store = FakeStore()
    step_plan(store, "K:/w")
    r = lt.StepReporter(Inbox(store, "PC", [], "", "K:/w"), {"id": "a1", "action": "local", "planId": "p1", "stepId": "S1"})
    with pytest.raises(lt.Refused):
        r.report({"state": "now", "reply": "x"})
    assert r.report({"state": "failed", "reply": "- could not"}) == "Saved step version 1 of S1 (failed)."
    with pytest.raises(lt.Refused, match="already reported failed"):
        r.report({"state": "failed", "reply": "- again"})


from pathlib import Path  # noqa: E402

from test_copies import tree, world  # noqa: E402,F401 (world: the fixture)


def test_a_local_step_works_in_its_own_copy_and_never_writes_the_real_folder(world, monkeypatch):
    """The owner, 2026-12-02: "local work on a copy too". Like a Claude step: its own folder copy, the copy note before
    its words, writes and runs only in the copy (a real folder is refused with no question), the real folder byte equal."""
    w = world
    monkeypatch.delenv("OLLAMA_URL", raising=False)
    (w.tmp / ".env").write_text("")
    before = tree(w.code)
    fake = Agent([])
    monkeypatch.setattr(localrun.urllib.request, "urlopen", fake)
    w.runs.env_path = w.tmp / ".env"
    w.runs.local_models.opener = fake
    w.store.put_many({"commands/L1": {"id": "L1", "action": "local", "machine": "PC", "status": "new", "planId": "p1",
                                      "stepId": "S1", "model": "qwen3:4b-instruct", "tools": True, "files": [],
                                      "prompt": "Work on step S1: one. Report it with step_update.", "createdAt": "2026-12-02T10"}})
    copy_of = lambda: w.store.get("planCopies/p1_S1_L1")  # noqa: E731
    real_file = str(w.code / "x.txt")
    turns = iter(["real", "copy", "report", "say"])

    def next_turn(req, timeout):
        if req.full_url.endswith("/api/chat") and json.loads(req.data).get("stream"):
            k = next(turns)
            fake.turns = [call("write_file", path=real_file, content="no") if k == "real" else
                          call("write_file", path=os.path.join(w.store.get("commands/L1")["cwd"], "x.txt"), content="yes") if k == "copy" else
                          call("step_report", state="failed", reply="- wrote x.txt in the copy") if k == "report" else SAY]
        return Agent.__call__(fake, req, timeout)

    monkeypatch.setattr(localrun.urllib.request, "urlopen", next_turn)
    w.runs.local_models.opener = next_turn
    end = time.time() + 60
    while time.time() < end:
        w.runs.step()
        p = w.runs.procs.get("L1")
        if p is not None and hasattr(p, "approver"):
            p.approver.poll = 0.02
        for i in [d for k, d in list(w.store.docs.items()) if k.startswith("inbox/") and d["status"] == "open" and d.get("kind") == "approval"]:
            w.store.update(f"inbox/{i['id']}", {"status": "answered", "answer": {"choice": "Allow", "text": "", "at": "x"}})
        if w.store.get("commands/L1")["status"] not in ("new", "waiting", "running"):
            break
        time.sleep(0.05)
    for t in w.runs.copies.ends:
        t.join()
    c, r = w.store.get("commands/L1"), copy_of()
    assert c["status"] == "done", c
    assert r["state"] == "ready" and c["copyId"] == r["id"] and c["cwd"] == r["cwd"]
    assert [t["outcome"] for t in c["toolCalls"]] == ["refused", "allowed", "done"]
    assert "real folder of the plan" in c["toolCalls"][0]["answer"]
    assert Path(c["cwd"], "x.txt").read_text() == "yes" and tree(w.code) == before
    first = fake.sent[0]["messages"][-1]["content"]
    assert first.startswith("<run-copy>") and "Report it with step_report." in first and f"Work in {r['cwd']}." in first
    assert w.store.get("planResults/p1_S1_L1")["state"] == "failed" and r["checks"][-1]["changed"] == []
