"""Play sessions: a game's Claude calls go through the bridge, inside a session the owner opens on the page
(plan b903c5db s123).

The owner's words (2026-12-03, card 4bf55a24): "gọi qua dashboard/hayaku và tôi cần thấy cách control lần gọi cũng như
session các thứ"; picks "B: Anh mở một phiên chơi có trần" and "Phiên theo user, Claude chỉ cho anh"; note "phiên của tôi
có thể dùng local nữa". So:

- The owner opens a session on the page (Runs tab, "Play sessions"): the player name, a cap on Claude calls, a cap on
  minutes, the model. The page writes playSessions/<id> through the data API, which checks the owner's sign-in, so only
  the owner opens one. Rule T3 ("Every run is started by the owner") reads here as: the owner opens the session.
- The game asks this bridge on 127.0.0.1:PLAY_PORT (never tunnelled, no browser Origin allowed):
    POST /play/claude {player, task, prompt, schema, system} -> {ok, result, usd, seconds, left} | {ok: false, reason}
    POST /play/log    {player, task, model, seconds, result}  -> a local call shown in the owner's open session
    GET  /play/state?player=<name>                            -> {open, left_calls, left_minutes, model, session}
- A Claude call runs only when the player has an open session that is inside both caps; its slot is taken before
  the call starts, so a session never goes over its cap. Rule T4 (no one else's work on the owner's plan): every
  other player is refused and counted in meta/playGuard; the game then runs that work on its local model.
- Stop on the page sets the session "stopped": a running call is killed within a second, later calls are refused.
  The minutes cap ends the session by itself (a sweep every few seconds); the call cap ends it after its last call.
- Every call is one playCalls/<id> line: the session, the task, the model, the seconds, the result (ok, error, timeout,
  stopped), the USD the CLI reports.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import threading
import time
import uuid
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

SESSIONS, CALLS, GUARD = "playSessions", "playCalls", "meta/playGuard"
DEFAULT_MODEL = "claude-opus-5-5"
MODELS = ("claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5", "claude-fable-5-2")
CALL_SECONDS = 120  # one call's longest wait; the minutes cap shortens it near the end
SWEEP_SECONDS = 5


def iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, timezone.utc).isoformat(timespec="seconds")


def parse_ts(s) -> float | None:
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00")).timestamp()
    except (TypeError, ValueError):
        return None


def claude_command(exe: str, model: str, prompt: str, schema: dict | None, system: str) -> list[str]:
    """The game's own call (ChoiNao may-chu/llm.py Claude.lenh, measured at s105/s117): JSON out by its schema, no tools,
    no MCP, no settings, no saved session."""
    cmd = [exe, "-p", prompt, "--model", model, "--effort", "medium", "--output-format", "json"]
    if schema:
        cmd += ["--json-schema", json.dumps(schema, ensure_ascii=False)]
    if system:
        cmd += ["--system-prompt", system]
    return cmd + ["--tools", "", "--strict-mcp-config", "--setting-sources", "", "--no-session-persistence"]


def run_claude(cmd: list[str], should_stop, seconds: float) -> tuple[str, str]:
    """Runs the CLI; returns (result, stdout). result: ok, error, timeout or stopped (should_stop() turned true)."""
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8",
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    out: list[str] = []
    t = threading.Thread(target=lambda: out.append(p.communicate()[0] or ""), daemon=True)
    t.start()
    end = time.monotonic() + seconds
    while t.is_alive():
        t.join(0.5)
        if not t.is_alive():
            break
        if should_stop() or time.monotonic() > end:
            why = "stopped" if should_stop() else "timeout"
            p.kill()
            t.join(5)
            return why, ""
    return ("ok" if p.returncode == 0 else "error"), (out[0] if out else "")


class Play:
    def __init__(self, store, claude_bin: str = "", clock=time.time, runner=run_claude):
        self.store, self.clock, self.runner = store, clock, runner
        self.exe = claude_bin or shutil.which("claude") or "claude"
        self.lock = threading.Lock()

    # ---------- sessions ----------
    def _sessions(self, player: str | None = None) -> list[dict]:
        docs = self.store.find(SESSIONS, [["state", "==", "open"]], order="openedAt", desc=True, limit=50, with_id=True)
        return [{**d, "id": d.pop("__id")} for d in docs if player is None or d.get("player") == player]

    def _settle(self, s: dict) -> dict:
        """Fills the times the page left out and ends a session past one of its caps; returns it as now stored."""
        now = self.clock()
        fix = {}
        opened = parse_ts(s.get("openedAt")) or now
        if not s.get("endsAt"):
            fix["endsAt"] = iso(opened + 60 * float(s.get("capMinutes") or 0))
        if s.get("model") not in MODELS:
            fix["model"] = DEFAULT_MODEL
        ends = parse_ts(fix.get("endsAt") or s.get("endsAt")) or now
        if s.get("state") == "open" and now >= ends:
            fix.update(state="ended", endReason="minutes cap reached", endedAt=iso(now))
        elif s.get("state") == "open" and int(s.get("used") or 0) >= int(s.get("capCalls") or 0) and not s.get("running"):
            fix.update(state="ended", endReason="calls cap reached", endedAt=iso(now))
        if fix:
            self.store.update(f"{SESSIONS}/{s['id']}", fix)
            s = {**s, **fix}
        return s

    def sweep(self) -> int:
        with self.lock:
            return sum(self._settle(s)["state"] != "open" for s in self._sessions())

    def open_session(self, player: str) -> dict | None:
        """The newest open session of this player inside both caps (older open ones of the same player end)."""
        for i, s in enumerate(self._sessions(player)):
            if i:
                self.store.update(f"{SESSIONS}/{s['id']}", {"state": "ended", "endReason": "a newer session opened",
                                                            "endedAt": iso(self.clock())})
                continue
            s = self._settle(s)
            if s["state"] == "open":
                return s
        return None

    def state(self, player: str) -> dict:
        with self.lock:
            s = self.open_session(player)
        if not s:
            return {"open": False}
        return {"open": True, "session": s["id"], "model": s["model"],
                "left_calls": int(s.get("capCalls") or 0) - int(s.get("used") or 0),
                "left_minutes": round(max(0.0, (parse_ts(s["endsAt"]) - self.clock()) / 60), 2)}

    def _refuse(self, player: str, task: str, why: str) -> dict:
        g = self.store.get(GUARD) or {}
        self.store.put_many({GUARD: {"refused": int(g.get("refused") or 0) + 1, "lastPlayer": player, "lastTask": task,
                                     "lastWhy": why, "lastAt": iso(self.clock())}})
        return {"ok": False, "reason": why}

    def _line(self, s: dict, **f) -> str:
        cid = uuid.uuid4().hex[:20]
        self.store.put_many({f"{CALLS}/{cid}": {"id": cid, "session": s["id"], "player": s.get("player"), "at": iso(self.clock()),
                                                "ts": self.clock(), **f}})
        return cid

    # ---------- the game's calls ----------
    def claude(self, player: str, task: str, prompt: str, schema: dict | None = None, system: str = "") -> dict:
        with self.lock:  # take a slot first: never over the cap, even with calls side by side
            s = self.open_session(player)
            if not s:
                return self._refuse(player, task, "no open session for this player (only the owner's session may use Claude)")
            if int(s.get("used") or 0) >= int(s.get("capCalls") or 0):
                return self._refuse(player, task, "calls cap reached")
            used = int(s.get("used") or 0) + 1
            self.store.update(f"{SESSIONS}/{s['id']}", {"used": used, "running": int(s.get("running") or 0) + 1})
            cid = self._line(s, task=task, model=s["model"], route="claude", result="running", seconds=None)
        left = max(1.0, min(CALL_SECONDS, parse_ts(s["endsAt"]) - self.clock()))
        stop = lambda: (self.store.get(f"{SESSIONS}/{s['id']}") or {}).get("state") != "open"
        t0 = time.perf_counter()
        try:
            result, out = self.runner(claude_command(self.exe, s["model"], prompt, schema, system), stop, left)
        except Exception as e:  # noqa: BLE001  no CLI, a bad argument
            result, out = "error", json.dumps({"result": f"{type(e).__name__}: {e}"})
        secs = round(time.perf_counter() - t0, 2)
        usd, text, note = None, "", ""
        if out:
            try:
                d = json.loads(out)
                usd = d.get("total_cost_usd")
                so = d.get("structured_output")
                text = json.dumps(so, ensure_ascii=False) if so is not None else str(d.get("result") or "")
                if d.get("is_error"):
                    result, note = "error", str(d.get("result") or "")[:200]
            except ValueError:
                result, note = "error", out[:200]
        with self.lock:
            self.store.update(f"{CALLS}/{cid}", {"result": result, "seconds": secs, "usd": usd, "note": note})
            cur = self.store.get(f"{SESSIONS}/{s['id']}") or s
            fields = {"running": max(0, int(cur.get("running") or 1) - 1), "usd": round(float(cur.get("usd") or 0) + (usd or 0), 6)}
            self.store.update(f"{SESSIONS}/{s['id']}", fields)
            self._settle({**cur, **fields})
        if result != "ok":
            return {"ok": False, "reason": f"claude {result}", "seconds": secs, "usd": usd}
        return {"ok": True, "result": text, "usd": usd, "seconds": secs, "model": s["model"],
                "left": int(s.get("capCalls") or 0) - used}

    def log(self, player: str, task: str, model: str, seconds, result: str) -> dict:
        """A call the game ran on its local model: one line in the player's open session (the owner's note: "phiên của
        tôi có thể dùng local nữa"); no cap counts it. No open session: nothing is written."""
        with self.lock:
            s = self.open_session(player)
            if not s:
                return {"ok": False, "reason": "no open session"}
            self._line(s, task=str(task)[:40], model=str(model)[:60], route="local", result=str(result)[:20],
                       seconds=seconds if isinstance(seconds, (int, float)) else None)
            self.store.update(f"{SESSIONS}/{s['id']}", {"local": int(s.get("local") or 0) + 1})
        return {"ok": True}


def handler(play: Play, port: int):
    hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, code: int, body: dict):
            b = json.dumps(body, ensure_ascii=False).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)

        def _guard(self) -> bool:
            """Only a program on this PC: the Host is 127.0.0.1 (no DNS rebinding) and no browser Origin."""
            if self.headers.get("Host") not in hosts or self.headers.get("Origin"):
                self._send(403, {"ok": False, "reason": "local programs only"})
                return False
            return True

        def do_GET(self):
            if not self._guard():
                return
            u = urlsplit(self.path)
            if u.path != "/play/state":
                return self._send(404, {"ok": False})
            self._send(200, play.state((parse_qs(u.query).get("player") or [""])[0]))

        def do_POST(self):
            if not self._guard():
                return
            try:
                n = int(self.headers.get("Content-Length") or 0)
                d = json.loads(self.rfile.read(min(n, 2_000_000)) or b"{}")
            except ValueError:
                return self._send(400, {"ok": False, "reason": "bad JSON"})
            player = str(d.get("player") or "")[:60]
            if self.path == "/play/claude":
                r = play.claude(player, str(d.get("task") or "")[:40], str(d.get("prompt") or ""), d.get("schema"),
                                str(d.get("system") or ""))
                return self._send(200 if r["ok"] else 409, r)
            if self.path == "/play/log":
                return self._send(200, play.log(player, d.get("task", ""), d.get("model", ""), d.get("seconds"),
                                                d.get("result", "ok")))
            self._send(404, {"ok": False})

    return H


def serve(play: Play, port: int) -> ThreadingHTTPServer:
    srv = ThreadingHTTPServer(("127.0.0.1", port), handler(play, port))
    srv.daemon_threads = True
    if not port:
        srv.RequestHandlerClass = handler(play, srv.server_address[1])

    def sweep():
        while True:
            try:
                play.sweep()
            except Exception:  # noqa: BLE001  the store busy: next round
                pass
            time.sleep(SWEEP_SECONDS)

    threading.Thread(target=srv.serve_forever, daemon=True).start()
    threading.Thread(target=sweep, daemon=True).start()
    return srv


def main(argv=None) -> None:
    """python -m agent_bridge.playcalls [port]: the play server alone, on this box's local database."""
    import sys

    from .config import Config
    from .localdb import LocalStore
    from .store import db_path

    cfg = Config.load()
    port = int((argv or sys.argv[1:] or [0])[0] or cfg.play_port)
    serve(Play(LocalStore(db_path()), cfg.claude_bin), port)
    print(f"play sessions on 127.0.0.1:{port}", flush=True)
    while True:
        time.sleep(3600)


if __name__ == "__main__":
    main()
