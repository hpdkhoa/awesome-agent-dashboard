"""Ollama load in Bridge health (ollamaload.py, the owner's pick "A + C", 2026-12-03) and the job's target box (A)."""

import json
import time

from agent_bridge import jobs, ollamaload


def _t(s: str) -> float:
    return time.mktime(time.strptime(s, "%Y/%m/%d %H:%M:%S"))


def test_count_takes_model_calls_of_the_window_only():
    lines = [
        '[GIN] 2026/12/03 - 00:40:00 | 200 |  4.3s |       127.0.0.1 | POST     "/api/chat"',  # before the window
        '[GIN] 2026/12/03 - 01:00:00 | 200 |  4.3s |       127.0.0.1 | POST     "/api/chat"',
        'Dec 03 01:00:01 box ollama[2430]: [GIN] 2026/12/03 - 01:00:01 | 500 |  4.3s |  127.0.0.1 | POST     "/api/generate"',
        '[GIN] 2026/12/03 - 01:00:02 | 200 |  1ms |       127.0.0.1 | GET      "/api/tags"',  # a look, not a call
        "time=2026-12-03 level=INFO msg=other",
    ]
    c = ollamaload.count(lines, _t("2026/12/03 01:05:00"), minutes=10)
    assert c["count"] == 2 and c["failed"] == 1
    assert c["byPath"] == {"/api/chat": 1, "/api/generate": 1}
    assert c["lastAt"].startswith("2026-12-03T01:00:01")


def test_read_without_ollama_says_so(monkeypatch):
    monkeypatch.setattr(ollamaload, "_cache", (0.0, {}))
    monkeypatch.setattr(ollamaload, "loaded", lambda *a, **k: (_ for _ in ()).throw(OSError("refused")))
    monkeypatch.setattr(ollamaload, "log_lines", lambda *a, **k: [])
    r = ollamaload.read(now=1000.0)
    assert r["models"] == [] and "not answering" in r["error"] and r["requests"]["count"] == 0


def test_job_row_carries_its_target_box(tmp_path):
    d = tmp_path / "j1"
    d.mkdir()
    (d / "job.json").write_text(json.dumps({"id": "j1", "name": "s116", "command": "x", "cwd": str(tmp_path),
                                            "startedAt": "2026-12-03T00:00:00+00:00", "machine": "pc",
                                            "targetBox": "linux", "targetWhat": "qwen3:14b, 1100 items"}))
    (d / "done.json").write_text(json.dumps({"id": "j1", "exit": 0, "endedAt": "2026-12-03T00:10:00+00:00"}))
    row = jobs.read_job(d, alive=lambda p: False)
    assert row["targetBox"] == "linux" and row["targetWhat"] == "qwen3:14b, 1100 items" and row["state"] == "done"
