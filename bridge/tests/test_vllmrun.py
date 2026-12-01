"""s7 (plan 1c08f4c2): the same runner on vLLM. The server is faked (no network)."""
import json
import time

import pytest

from agent_bridge import gate, localrun, vllmrun
from agent_bridge.runs import Runs
from test_inbox import FakeStore
from test_localrun import Resp

MODEL = "Qwen3-14B-AWQ"


def chunk(delta):
    return f'data: {json.dumps({"choices": [{"delta": delta}]})}\n'.encode()


class Stream(Resp):
    def __init__(self, answer):
        super().__init__([chunk({"role": "assistant", "content": ""}), b"\n", chunk({"reasoning": "hm"}),
                          *[chunk({"content": w + " "}) for w in answer.split(" ")],
                          b'data: {"choices": [], "usage": {"prompt_tokens": 90, "completion_tokens": 21}}\n',
                          b"data: [DONE]\n"])

    def __iter__(self):
        for x in list.__iter__(self):
            time.sleep(0.03)
            yield x


class FakeVllm:
    def __init__(self, answer="- port 8471", length=8192, up=True, error=None):
        self.answer, self.length, self.up, self.error, self.sent, self.counts = answer, length, up, error, [], []

    def __call__(self, req, timeout):
        if not self.up:
            raise ConnectionRefusedError("refused")
        if req.full_url.endswith("/v1/models"):
            return Resp([], json.dumps({"data": [{"id": MODEL, "max_model_len": self.length}]}).encode())
        body = json.loads(req.data)
        if req.full_url.endswith("/tokenize"):
            assert body["add_generation_prompt"]
            self.counts.append(sum(len(m["content"]) for m in body["messages"]) // 3 + 10)
            return Resp([], json.dumps({"count": self.counts[-1]}).encode())
        assert req.full_url.endswith("/v1/chat/completions")
        self.sent.append(body)
        if self.error:
            return Resp([f'data: {json.dumps({"error": {"message": self.error}})}\n'.encode()])
        return Stream(self.answer)


@pytest.fixture
def setup(tmp_path, monkeypatch):
    for k in ("OLLAMA_URL", "VLLM_URL"):
        monkeypatch.delenv(k, raising=False)
    root = tmp_path / "work"
    root.mkdir()
    (tmp_path / ".env").write_text("VLLM_URL=http://v/\n")
    fake = FakeVllm()
    monkeypatch.setattr(localrun.urllib.request, "urlopen", fake)
    store = FakeStore()
    runs = Runs(store, "PC", [("work", str(root))], None, tmp_path / "out")
    runs.out_dir.mkdir(parents=True, exist_ok=True)
    runs.env_path = tmp_path / ".env"
    return fake, store, runs, root


def go(runs, store, **c):
    store.put_many({"commands/c1": {"action": "local", "machine": "PC", "status": "pending", **c}})
    runs._local({"id": "c1", **c})
    if "c1" in runs.procs:
        runs.procs["c1"].thread.join(5)
        out = (runs.out_dir / "c1.out").read_text(encoding="utf-8").splitlines()
        return json.loads(out[-1])
    return store.get("commands/c1")


def test_a_prompt_run_goes_to_vllm_with_its_file_and_is_timed_here(setup):
    fake, store, runs, root = setup
    (root / "a.md").write_text("the port is 8471")
    r = go(runs, store, server="vllm", model=MODEL, prompt="port?", files=[str(root / "a.md")])
    assert r["engine"] == "vllm" and r["result"] == "- port 8471" and not r["is_error"]
    assert (r["promptTokens"], r["outputTokens"], r["numCtx"]) == (90, 21, 8192)
    assert r["tokensPerSec"] == pytest.approx(r["clientTokensPerSec"], rel=0.5)
    assert r["firstAnyMs"] < r["firstTokenMs"]  # the thinking token came first and is not in the answer
    assert "<<<FILE" in fake.sent[0]["messages"][-1]["content"] and fake.sent[0]["max_tokens"] == localrun.ANSWER_TOKENS


def test_a_file_over_the_servers_window_is_cut_by_its_own_counts(setup):
    fake, store, runs, root = setup
    fake.length = 4096
    (root / "big.md").write_text("filler line\n" * 4000 + "the port is 8471\n")
    r = go(runs, store, server="vllm", model=MODEL, prompt="which port", files=[str(root / "big.md")])
    assert fake.counts[-1] <= 4096 - localrun.ANSWER_TOKENS and r["numCtx"] == 4096
    assert "8471" in fake.sent[0]["messages"][-1]["content"]


def test_refusals_send_nothing(setup):
    fake, store, runs, root = setup
    outside = root.parent / "no.md"
    outside.write_text("x")
    for c, why in (({"model": "other"}, "not one of"), ({"model": MODEL, "tools": True}, "Ollama only"),
                   ({"model": MODEL, "files": [str(outside)]}, "outside WORK_ROOTS")):
        assert why in go(runs, store, server="vllm", prompt="x", **c)["error"]
    fake.up = False
    assert "No vLLM answered" in go(runs, store, server="vllm", prompt="x", model=MODEL)["error"]
    assert fake.sent == [] and not runs.procs


def test_no_url_set_is_refused_by_name(setup):
    fake, store, runs, root = setup
    runs.env_path.write_text("")
    assert "VLLM_URL" in go(runs, store, server="vllm", prompt="x", model=MODEL)["error"]


def test_a_server_error_in_the_stream_is_a_failed_run(setup):
    fake, store, runs, root = setup
    fake.error = "out of memory"
    r = go(runs, store, server="vllm", model=MODEL, prompt="x")
    assert r["is_error"] and r["result"] == "vLLM said: out of memory"


def test_the_gate_scores_a_vllm_model_with_the_same_tasks(setup, tmp_path):
    fake, *_ = setup
    s = gate.gate(MODEL, "http://v", tmp_path, tmp_path / ".env", opener=fake, log=lambda *_: None, vllm=True)
    assert s["runs"] == 12 and s["tasks"]["T2"]["pass"] == 3 and s["tasks"]["T3"]["pass"] == 0
    row = json.loads(next((tmp_path / "gate").glob("*/Qwen3-14B-AWQ.json")).read_text())["rows"][0]
    assert row["firstAnyMs"] and row["clientTokensPerSec"]
    assert vllmrun.list_vllm("http://v", fake)[0]["contextLength"] == 8192
