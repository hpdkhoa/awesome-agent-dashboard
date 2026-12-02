"""Ollama load in Bridge health (the owner, 2026-12-03: "can we log a call ref like in window call to linux box to do
what and show it as linux box work in progress?"; picked "A + C"). This is C: what this box's own Ollama is doing,
read on the box itself.

read(): the models loaded now (GET /api/ps: name, GB, the share in VRAM, when it unloads) and the requests of the last
WINDOW_MIN minutes from Ollama's request log ([GIN] lines: count per path, the newest time). The log cannot name the
caller (a call through an SSH tunnel or the Cloudflare tunnel comes from 127.0.0.1), so the page names the work from
the jobs tagged with this box (A, job_start target_box) and marks the rest "not tagged".

Where the request log is (measured 2026-12-03):
- Linux: the systemd unit "ollama" (journalctl -u ollama, readable by the owner's user);
- Windows: %LOCALAPPDATA%\\Ollama\\server.log; macOS: ~/.ollama/logs/server.log.
Read at most every CACHE_SECONDS. Shown only, never a limit on a run.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
import urllib.request
from datetime import datetime
from pathlib import Path

CACHE_SECONDS = 20
WINDOW_MIN = 10
TAIL_BYTES = 2 * 1024 * 1024
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
# [GIN] 2026/12/02 - 23:51:35 | 200 |  4.397331898s |       127.0.0.1 | POST     "/api/chat"
GIN = re.compile(r'\[GIN\] (\d{4}/\d\d/\d\d - \d\d:\d\d:\d\d) \|\s*(\d+)\s*\|[^|]*\|[^|]*\|\s*(\w+)\s+"([^"]+)"')
WORK = ("/api/chat", "/api/generate", "/api/embed", "/api/embeddings", "/v1/chat/completions", "/v1/completions",
        "/v1/embeddings")  # a model call; /api/tags, /api/ps and the like are only looks
_cache: tuple[float, dict] = (0.0, {})


def base_url() -> str:
    host = os.environ.get("OLLAMA_HOST") or "127.0.0.1:11434"
    host = host.replace("0.0.0.0", "127.0.0.1")
    return host if host.startswith("http") else "http://" + host


def loaded(url: str | None = None, timeout: float = 2.0) -> list[dict]:
    with urllib.request.urlopen((url or base_url()).rstrip("/") + "/api/ps", timeout=timeout) as r:
        data = json.loads(r.read().decode("utf-8"))
    out = []
    for m in data.get("models") or []:
        size, vram = int(m.get("size") or 0), int(m.get("size_vram") or 0)
        out.append({"name": m.get("name") or m.get("model") or "?", "sizeGB": round(size / 1e9, 1),
                    "gpuPct": round(100 * vram / size) if size else 0, "until": m.get("expires_at") or "",
                    "context": m.get("context_length")})
    return out


def log_lines(minutes: int = WINDOW_MIN) -> list[str]:
    """The request log's lines of about the last `minutes` (a little more is fine: count() filters by time)."""
    if sys.platform.startswith("linux"):
        try:
            p = subprocess.run(["journalctl", "-u", "ollama", "--since", f"{minutes + 1} min ago", "--no-pager",
                                "-o", "cat"], capture_output=True, text=True, timeout=10)
            if p.returncode == 0 and p.stdout.strip():
                return p.stdout.splitlines()
        except (OSError, subprocess.TimeoutExpired):
            pass
        f = Path.home() / ".ollama" / "logs" / "server.log"
    elif os.name == "nt":
        f = Path(os.environ.get("LOCALAPPDATA", "")) / "Ollama" / "server.log"
    else:
        f = Path.home() / ".ollama" / "logs" / "server.log"
    try:
        with open(f, "rb") as h:
            h.seek(max(0, h.seek(0, 2) - TAIL_BYTES))
            return h.read().decode("utf-8", "replace").splitlines()
    except OSError:
        return []


def count(lines: list[str], now: float, minutes: int = WINDOW_MIN) -> dict:
    """Model calls (WORK paths) of the last `minutes`: total, per path, failed ones (status 400 and up), the newest."""
    since = now - minutes * 60
    by: dict[str, int] = {}
    n = bad = 0
    last = 0.0
    for line in lines:
        m = GIN.search(line)
        if not m or m.group(4) not in WORK:
            continue
        try:  # Ollama writes local time
            t = time.mktime(time.strptime(m.group(1), "%Y/%m/%d - %H:%M:%S"))
        except ValueError:
            continue
        if t < since or t > now + 60:
            continue
        n += 1
        by[m.group(4)] = by.get(m.group(4), 0) + 1
        bad += int(m.group(2)) >= 400
        last = max(last, t)
    return {"minutes": minutes, "count": n, "byPath": by, "failed": bad,
            "lastAt": datetime.fromtimestamp(last).astimezone().isoformat(timespec="seconds") if last else ""}


def read(now: float | None = None) -> dict:
    global _cache
    now = time.time() if now is None else now
    if _cache[1] and now - _cache[0] < CACHE_SECONDS:
        return _cache[1]
    out: dict = {"url": base_url()}
    try:
        out["models"] = loaded()
    except Exception as e:  # no Ollama on this box, or it is stopped
        out.update(models=[], error=f"Ollama not answering at {out['url']}: {str(e)[:120]}")
    try:
        out["requests"] = count(log_lines(), now)
    except Exception as e:
        out["requests"] = {"minutes": WINDOW_MIN, "count": 0, "byPath": {}, "failed": 0, "lastAt": "",
                           "error": str(e)[:200]}
    _cache = (now, out)
    return out
