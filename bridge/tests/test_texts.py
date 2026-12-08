import json

from agent_bridge.files import Files, serve
from agent_bridge.texts import Texts, turns_of
from test_files import call, verify


def line(kind, content, ts, mid=None, model="m", **extra):
    m = {"content": content, "model": model}
    if mid:
        m["id"] = mid
    return json.dumps({"type": kind, "timestamp": ts, "message": m, **extra})


def write_log(tmp_path, lines):
    logs = tmp_path / "logs"
    (logs / "proj").mkdir(parents=True)
    (logs / "proj" / "sess1.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return logs


def test_turns_keep_the_whole_last_reply_of_each_turn(tmp_path):
    long = "x" * 9000
    logs = write_log(tmp_path, [
        line("user", "first ask", "2026-11-08T01:00:00Z", origin={"kind": "human"}),
        line("assistant", [{"type": "text", "text": "thinking out"}], "2026-11-08T01:00:05Z", mid="a1"),
        line("assistant", [{"type": "tool_use", "name": "Read"}], "2026-11-08T01:00:06Z", mid="a2"),
        line("user", [{"type": "tool_result", "content": "data"}], "2026-11-08T01:00:07Z"),
        line("assistant", [{"type": "text", "text": "final part"}], "2026-11-08T01:00:08Z", mid="a3"),
        line("assistant", [{"type": "text", "text": "final part one, " + long}], "2026-11-08T01:00:09Z", mid="a3"),
        line("user", "[Request interrupted]", "2026-11-08T01:01:00Z", isMeta=True),
        line("user", "second ask", "2026-11-08T02:00:00Z", origin={"kind": "human"}),
        line("assistant", [{"type": "text", "text": "No response requested."}], "2026-11-08T02:00:01Z", model="<synthetic>"),
        line("assistant", [{"type": "text", "text": "second reply with KEY=sk-ant-api03-" + "a" * 90}], "2026-11-08T02:00:02Z", mid="b1"),
    ])
    turns = turns_of(logs / "proj" / "sess1.jsonl")
    assert [t["n"] for t in turns] == [1, 2]
    assert turns[0]["text"] == "final part one, " + long  # the streamed id's last line, whole, over any old cap
    assert turns[0]["prompt"] == "first ask" and turns[0]["at"] == "2026-11-08T01:00:09Z"
    assert turns[1]["text"].startswith("second reply with KEY=[redacted]")
    t = Texts(logs, None)
    last = t.session("sess1", None)
    assert last["n"] == 2 and last["chars"] == len(turns[1]["text"]) and [x["n"] for x in last["turns"]] == [1, 2]
    assert t.session("sess1", 1)["chars"] == 9016 and t.session("sess1", 99)["n"] == 2


def test_run_result_comes_whole_from_the_out_file(tmp_path):
    out = tmp_path / "runs"
    out.mkdir()
    (out / "abc123.out").write_text(json.dumps({"result": "r" * 20000, "total_cost_usd": 0.1}), encoding="utf-8")
    t = Texts(None, out)
    assert t.run("abc123")["chars"] == 20000 and t.run("abc123")["isError"] is False
    for bad in ("..", "abc123/x", "zzz", ""):
        try:
            t.run(bad)
            assert False, bad
        except ValueError as e:
            assert "no record" in str(e)


def test_text_call_needs_the_owner_and_answers_json(tmp_path):
    logs = write_log(tmp_path, [line("user", "q", "2026-11-08T01:00:00Z", origin={"kind": "human"}),
                                line("assistant", [{"type": "text", "text": "a" * 5000}], "2026-11-08T01:00:01Z", mid="a1")])
    files = Files([("work", str(tmp_path))], verify)
    srv = serve(files, ["https://agent.example.com"], 0, Texts(logs, tmp_path / "runs"))
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    try:
        status, _, body = call(base, "/text", {"session": "sess1"})
        assert status == 200 and json.loads(body)["chars"] == 5000
        assert call(base, "/text", {"session": "sess1"}, token="guest")[0] == 401
        assert call(base, "/text", {"session": "nope"})[0] == 404
        assert call(base, "/text", {"run": "nope"})[0] == 404
        assert call(base, "/text", {})[0] == 400
    finally:
        srv.shutdown()


def test_text_call_is_off_without_texts(tmp_path):
    srv = serve(Files([("work", str(tmp_path))], verify), ["https://agent.example.com"], 0)
    try:
        assert call(f"http://127.0.0.1:{srv.server_address[1]}", "/text", {"session": "s"})[0] == 404
    finally:
        srv.shutdown()


def test_thread_replies_come_whole_from_the_session_log(tmp_path):
    big = "y" * 6000
    call_a = {"type": "tool_use", "id": "t1", "name": "mcp__agent-inbox__inbox_reply", "input": {"item_id": "q1", "text": "first " + big}}
    call_b = {"type": "tool_use", "id": "t2", "name": "mcp__agent-inbox__inbox_reply", "input": {"item_id": "q1", "text": "second"}}
    other = {"type": "tool_use", "id": "t3", "name": "mcp__agent-inbox__inbox_reply", "input": {"item_id": "q9", "text": "elsewhere"}}
    logs = write_log(tmp_path, [
        line("user", "q", "2026-11-08T01:00:00Z", origin={"kind": "human"}),
        line("assistant", [call_a], "2026-11-08T01:00:01Z", mid="a1"),
        line("assistant", [call_a], "2026-11-08T01:00:02Z", mid="a1"),  # the same call streamed twice counts once
        line("assistant", [other], "2026-11-08T01:00:03Z", mid="a2"),
        line("assistant", [call_b], "2026-11-08T01:00:04Z", mid="a3"),
    ])
    t = Texts(logs, None)
    first = t.answer({"reply": {"session": "sess1", "item": "q1", "k": 0}})
    assert first["chars"] == 6006 and first["text"].startswith("first ") and first["of"] == 2
    assert t.answer({"reply": {"session": "sess1", "item": "q1", "k": 1}})["text"] == "second"
    try:
        t.answer({"reply": {"session": "sess1", "item": "q1", "k": 2}})
        assert False
    except ValueError as e:
        assert "no such reply" in str(e)


def test_a_run_lists_the_pictures_it_made_and_not_the_ones_it_only_read(tmp_path):
    import os
    import time

    shots = tmp_path / "shots"
    shots.mkdir()
    work = tmp_path / "work"
    work.mkdir()
    old, named, in_dir, rel, key = shots / "old.png", tmp_path / "named.png", shots / "closed.png", work / "rel.svg", shots / "id_rsa.png"
    for f in (old, named, in_dir, rel, key):
        f.write_bytes(b"x")
    now = time.time()
    os.utime(old, (now - 3600, now - 3600))  # read by the run, written an hour before it
    out = tmp_path / "runs"
    out.mkdir()
    ev = [
        {"type": "system", "subtype": "init", "cwd": str(work)},
        {"type": "assistant", "message": {"content": [
            {"type": "tool_use", "name": "Bash", "input": {"command": f"python shot.py {shots.as_posix()} && echo ok"}},
            {"type": "tool_use", "name": "Read", "input": {"file_path": str(old)}},
            {"type": "tool_use", "name": "Write", "input": {"file_path": "./rel.svg", "content": "<svg/>"}}]}},
        {"type": "user", "message": {"content": [{"type": "tool_result", "content": [{"type": "text", "text": f"saved {named}."}]}]}},
        {"type": "result", "result": "done, see missing.png"},
    ]
    (out / "run1.out").write_text("\n".join(json.dumps(e) for e in ev), encoding="utf-8")
    t = Texts(None, out)
    since = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now - 60))
    got = t.answer({"pictures": "run1", "since": since})
    assert sorted(p["name"] for p in got["pictures"]) == ["closed.png", "named.png", "rel.svg"] and got["of"] == 3
    assert all(os.path.isabs(p["path"]) and p["size"] == 1 for p in got["pictures"])
    try:
        t.pictures("zzz")
        assert False
    except ValueError as e:
        assert "no record" in str(e)


def test_a_listed_run_picture_outside_the_work_folders_is_served_alone(tmp_path):
    # the owner, 2026-12-08, "serve for pictures too": the exact pictures the bridge listed for a run, nothing beside
    import time

    root, shots, out = tmp_path / "work", tmp_path / "shots", tmp_path / "runs"
    for d in (root, shots, out):
        d.mkdir()
    (shots / "made.png").write_bytes(b"\x89PNG made")
    (shots / "notes.txt").write_text("no")
    ev = [{"type": "system", "subtype": "init", "cwd": str(root)},
          {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Bash", "input": {"command": f"shot {shots / 'made.png'}"}}]}}]
    (out / "run1.out").write_text("\n".join(json.dumps(e) for e in ev), encoding="utf-8")
    files = Files([("work", str(root))], verify)
    srv = serve(files, ["https://agent.example.com"], 0, texts=Texts(None, out, on_pictures=files.allow_made))
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    since = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 60))
    try:
        assert call(base, "/ticket", {"path": str(shots / "made.png")})[0] == 400  # not listed yet: outside WORK_ROOTS
        st, _, body = call(base, "/text", {"pictures": "run1", "since": since})
        got = json.loads(body)
        assert st == 200 and [p["name"] for p in got["pictures"]] == ["made.png"]
        st, _, body = call(base, "/ticket", {"path": got["pictures"][0]["path"], "cwd": ""})
        assert st == 200 and call(base, json.loads(body)["url"])[2] == b"\x89PNG made"
        assert call(base, "/ticket", {"path": str(shots / "notes.txt")})[0] == 400  # beside it, not a listed picture
        files.allow_made([str(shots / "notes.txt"), str(shots / "id_rsa.png"), "rel.png"])  # never: not a picture, a secret name, not a full path
        assert files.made == {p for p in files.made if p.endswith("made.png")}
    finally:
        srv.shutdown()
