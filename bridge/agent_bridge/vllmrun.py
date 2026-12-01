"""The local command on vLLM (plan 1c08f4c2 s7, the owner's words, 2026-11-10: "First try with Ollama then come to
vLLM."; the step: "Same runner against vLLM on the Linux box; compare with Ollama"). The same runner as localrun.py (the
same prompt, files, budget, chunks, log trimming and stop on repeat); only the server's calls differ, vLLM's
OpenAI-compatible API. Prompt runs only; the page's picker does not list vLLM (the owner, 2026-12-01: "Runner and score
only."). VLLM_URL in the bridge's .env names the server; empty: no vLLM here. A model keeps its name as the server
serves it, so its measured numbers never mix with an Ollama model's.
"""

from __future__ import annotations

import json
import os
import time
import urllib.request
from pathlib import Path

from .localrun import ANSWER_TOKENS, TIMEOUT, Budgets, LocalRun, _post, messages_of

NO_VLLM = "No vLLM answered at {url} on this machine. Start vLLM, or set VLLM_URL in the bridge .env."


def vllm_url(env_path: Path | None) -> str:
    """VLLM_URL from the .env, read now (no restart); the process environment wins. "" when none is set."""
    from .config import REPO, read_env

    env = {**read_env(env_path or REPO / ".env"), **os.environ}
    return (env.get("VLLM_URL") or "").strip().rstrip("/")


def list_vllm(url: str, opener=None, timeout: float = 3) -> list[dict]:
    """The models the server serves: [{"name", "contextLength"}], from /v1/models. Raises when no server."""
    opener = opener or urllib.request.urlopen
    with opener(urllib.request.Request(url + "/v1/models"), timeout=timeout) as r:
        data = json.loads(r.read().decode("utf-8", "replace")).get("data") or []
    return [{"name": m["id"], "contextLength": int(m.get("max_model_len") or 0)} for m in data]


class VllmBudgets(Budgets):
    """The window is the server's own max_model_len, asked each run (a restart may change it); counts come from the
    server's /tokenize, with its chat template."""

    def get(self, url: str, model: str) -> dict:
        length = next((m["contextLength"] for m in list_vllm(url, self.opener) if m["name"] == model), 0)
        with self.lock:
            return self._save(model, {"contextLength": length, "lengthFrom": "vLLM /v1/models max_model_len"})

    def count(self, url: str, model: str, messages: list[dict], num_ctx: int, keep_alive: str, tools: list | None = None) -> int:
        return int(_post(url, "/tokenize", {"model": model, "messages": messages, "add_generation_prompt": True},
                         self.opener or urllib.request.urlopen).get("count") or 0)


class VllmRun(LocalRun):
    engine, server = "vllm", "vLLM"

    def _events(self, ctx: int, pieces: list[dict]):
        """vLLM's SSE chunks as Ollama-shaped events. Thinking comes in delta.reasoning (reasoning_content in older
        servers), given a server started with a reasoning parser. vLLM sends no generation time, so the rate is the
        tokens after the first over the time from the first to the last, timed here."""
        body = {"model": self.model, "stream": True, "stream_options": {"include_usage": True},
                "max_tokens": ANSWER_TOKENS, "messages": messages_of(self.prompt, pieces)}
        req = urllib.request.Request(self.url + "/v1/chat/completions", data=json.dumps(body).encode("utf-8"),
                                     method="POST", headers={"Content-Type": "application/json"})
        usage, first, end = {}, None, None
        with self.opener(req, timeout=TIMEOUT) as resp:
            for raw in resp:
                line = (raw.decode("utf-8", "replace") if isinstance(raw, bytes) else raw).strip()
                if not line.startswith("data:"):
                    continue
                line = line[5:].strip()
                if line == "[DONE]":
                    break
                try:
                    ev = json.loads(line)
                except ValueError:
                    continue
                if ev.get("error"):
                    e = ev["error"]
                    yield {"error": e.get("message") if isinstance(e, dict) else e}
                    return
                usage = ev.get("usage") or usage
                for c in ev.get("choices") or []:
                    d = c.get("delta") or {}
                    think = d.get("reasoning") or d.get("reasoning_content") or ""
                    if d.get("content") or think:
                        end = time.monotonic()
                        first = first or end
                        yield {"message": {"content": d.get("content") or "", "thinking": think}}
        n = int(usage.get("completion_tokens") or 0)
        ns = round((end - first) * 1e9 * n / (n - 1)) if n > 1 and end and end > first else 0
        yield {"message": {"content": ""}, "done": True, "prompt_eval_count": usage.get("prompt_tokens"),
               "eval_count": n, "eval_duration": ns}
