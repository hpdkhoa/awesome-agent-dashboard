"""Fix D of the flow rating (the owner, 2026-12-22: "why don't update the headline at the begin and in every new step
or new chain of throught?"; "A. Bridge sets it, session can still write its own")."""
import json

from agent_bridge.autohead import OWN_SECONDS, at_start, at_step, task_of, while_open
from agent_bridge.stuck import Watchdog
from test_runs import FakeStore, cmd, setup, wait_done

T = 1_800_000_000.0
ISO = "2027-01-15T08:00:00+00:00"


def test_the_start_headline_is_the_task_with_the_wrappers_off():
    assert at_start({"prompt": "rate the current flow\nand more"}, T) == {"now": "rate the current flow", "next": "", "at": ISO, "by": "bridge"}
    answered = 'The owner answered your question "Push the flow fixes?" on the dashboard. Choice: B. Push.'
    assert task_of({"prompt": answered}) == "Answered: Push the flow fixes? -> B. Push"
    assert task_of({"prompt": "<task-notification>job ended</task-notification>", "stepId": "s4"}) == "Goes on with step s4"
    assert task_of({"prompt": "<task-notification>x</task-notification>"}) == "Goes on with its work"
    assert task_of({"prompt": "long wrapped text", "ownerText": "Set default project ChoiNao"}) == "Set default project ChoiNao"


def test_each_new_step_becomes_the_headline():
    c = {"prompt": "fix the start form", "headline": at_start({"prompt": "fix the start form"}, T)}
    h = at_step(c, {"text": "Reads Runs.tsx", "kind": "read", "n": 3, "files": 1}, T + 5)
    assert h == {"now": "Reads Runs.tsx", "next": "", "at": "2027-01-15T08:00:05+00:00", "by": "bridge", "task": "fix the start form", "step": 3, "files": 1}
    assert at_step({**c, "headline": h}, {"text": "Reads Runs.tsx", "kind": "read", "n": 3, "files": 1}, T + 9) is None  # nothing new


def test_the_sessions_own_headline_wins_for_5_minutes_then_the_bridge_writes_again():
    own = {"now": "Runs the bridge tests", "next": "push", "done": 3, "total": 9, "at": ISO}
    c = {"prompt": "x", "headline": own}
    step = {"text": "Edits runs.py", "kind": "write", "n": 8, "files": 2}
    assert at_step(c, step, T + OWN_SECONDS - 1) is None
    assert at_step(c, step, T + OWN_SECONDS)["now"] == "Edits runs.py"
    assert at_step({"prompt": "x"}, {"text": "Sets its headline: tests", "kind": "head", "n": 9, "files": 2}, T) is None  # that step is the session's own


def test_a_run_has_its_headline_from_the_start(tmp_path, monkeypatch):
    store, runs, work = setup(tmp_path, monkeypatch)
    cmd(store, "c1", action="start", folder=str(work), prompt="hello there")
    runs.step()
    h = store.get("commands/c1")["headline"]
    assert (h["now"], h["by"]) == ("hello there", "bridge")
    assert wait_done(runs, "c1", store)["headline"]["now"] == "hello there"


def test_the_watch_writes_each_step_onto_the_run_row(tmp_path):
    class R:
        store = FakeStore()
        out_dir = tmp_path
        procs = {"r1": object()}

    R.store.put_many({"commands/r1": {"id": "r1", "prompt": "check the town", "sessionId": "s", "machine": "PC"}})
    use = lambda i, name, inp: json.dumps({"type": "assistant", "message": {"content": [{"type": "tool_use", "id": i, "name": name, "input": inp}]}}) + "\n"
    t = [1000.0]
    w = Watchdog(R, clock=lambda: t[0])
    (tmp_path / "r1.out").write_text(use("a", "Read", {"file_path": "K:/w/town3d.ts"}), encoding="utf-8")
    w.track(t[0])
    h = R.store.get("commands/r1")["headline"]
    assert (h["now"], h["step"], h["files"], h["task"], h["by"]) == ("Reads town3d.ts", 1, 1, "check the town", "bridge")
    R.store.update("commands/r1", {"headline": {"now": "my own words", "at": "1970-01-01T00:16:45+00:00"}})  # the session's own, 5 s old
    with open(tmp_path / "r1.out", "a", encoding="utf-8") as f:
        f.write(use("b", "Grep", {"pattern": "grow"}))
    t[0] += 10
    w.track(t[0])
    assert R.store.get("commands/r1")["headline"]["now"] == "my own words"


def test_a_long_step_says_how_long_it_runs():
    """The owner, 2026-12-31: "yes do the bridge fix." (a 7 minute check sat on "Runs a command" with no sign it was
    still going)."""
    c = {"prompt": "check the trousers", "headline": {"now": "Runs a ray check", "by": "bridge", "step": 4, "at": ISO}}
    step = {"text": "Runs a ray check", "kind": "run", "n": 4, "files": 2}
    assert while_open(c, step, T, T + 59) is None  # under a minute: the step line is enough
    h = while_open(c, step, T, T + 7 * 60 + 5)
    assert (h["now"], h["running"], h["step"], h["since"], h["at"], h["by"]) == (
        "Runs a ray check, running 7 min", 7, 4, ISO, "2027-01-15T08:07:05+00:00", "bridge")
    assert while_open({**c, "headline": h}, step, T, T + 7 * 60 + 40) is None  # same minute: no write
    assert while_open({**c, "headline": h}, step, T, T + 8 * 60)["running"] == 8
    own = {"now": "my own words", "at": "2027-01-15T08:05:00+00:00"}
    assert while_open({**c, "headline": own}, step, T, T + 7 * 60) is None  # the session's own, 2 min old, wins


def test_the_watch_counts_the_minutes_of_an_open_step_and_stops_when_it_returns(tmp_path):
    class R:
        store = FakeStore()
        out_dir = tmp_path
        procs = {"r1": object()}

    R.store.put_many({"commands/r1": {"id": "r1", "prompt": "check the trousers", "sessionId": "s", "machine": "PC"}})
    out = tmp_path / "r1.out"
    use = json.dumps({"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "a", "name": "Bash", "input": {"command": "python x.py"}}]}}) + "\n"
    out.write_text(use, encoding="utf-8")
    t = [1000.0]
    w = Watchdog(R, clock=lambda: t[0])
    w.track(t[0])
    assert R.store.get("commands/r1")["headline"]["now"] == "Runs a command"
    writes = []
    real = R.store.update
    R.store.update = lambda p, d: (writes.append(d), real(p, d))
    for s in range(5, 3 * 60 + 1, 5):  # 3 minutes of the call, read every 5 s
        w.track(t[0] + s)
    assert R.store.get("commands/r1")["headline"]["now"] == "Runs a command, running 3 min"
    assert len(writes) == 3  # one write a minute
    with open(out, "a", encoding="utf-8") as f:
        f.write(json.dumps({"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "a"}]}}) + "\n")
    w.track(t[0] + 4 * 60 + 5)
    assert len(writes) == 3  # returned: the minutes stop
