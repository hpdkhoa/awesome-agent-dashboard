"""s123 (plan b903c5db): play sessions. Open, stop, caps, one line per call, other players refused (T4), local lines."""
import http.client
import json
import threading
import time

from agent_bridge.localdb import LocalStore
from agent_bridge.playcalls import CALLS, GUARD, SESSIONS, Play, iso, serve


class Clock:
    def __init__(self):
        self.t = 1_800_000_000.0

    def __call__(self):
        return self.t


def ok_runner(cmd, stop, seconds):
    return "ok", json.dumps({"structured_output": {"ke": "x"}, "total_cost_usd": 0.01, "is_error": False})


def make(tmp_path, runner=ok_runner):
    store, clock = LocalStore(tmp_path / "db.sqlite"), Clock()
    return store, clock, Play(store, "claude", clock=clock, runner=runner)


def open_session(store, clock, sid="s1", player="Khoa", calls=3, minutes=10):
    store.put_many({f"{SESSIONS}/{sid}": {"id": sid, "player": player, "state": "open", "capCalls": calls,
                                          "capMinutes": minutes, "model": "claude-opus-5-5", "openedAt": iso(clock())}})


def calls(store, sid="s1"):
    return [c for c in store.find(CALLS) if c["session"] == sid]


def test_no_session_refused_and_counted(tmp_path):
    store, clock, play = make(tmp_path)
    r = play.claude("Khoa", "su_kien", "p")
    assert r["ok"] is False and "no open session" in r["reason"]
    assert store.get(GUARD)["refused"] == 1


def test_other_player_refused_100_percent(tmp_path):
    store, clock, play = make(tmp_path)
    open_session(store, clock, calls=50)
    for i in range(20):
        assert play.claude(f"nguoi{i}", "su_kien", "p")["ok"] is False
    assert store.get(GUARD)["refused"] == 20
    assert calls(store) == []  # nothing ran, nothing counted on the owner's session
    assert store.get(f"{SESSIONS}/s1").get("used", 0) == 0


def test_calls_cap_never_passed_and_ends(tmp_path):
    store, clock, play = make(tmp_path)
    open_session(store, clock, calls=3)
    got = [play.claude("Khoa", "su_kien", "p") for _ in range(5)]
    assert [g["ok"] for g in got] == [True, True, True, False, False]
    s = store.get(f"{SESSIONS}/s1")
    assert s["used"] == 3 and s["state"] == "ended" and s["endReason"] == "calls cap reached"
    lines = calls(store)
    assert len(lines) == 3 and all(c["task"] == "su_kien" and c["model"] == "claude-opus-5-5" and c["seconds"] is not None
                                   and c["result"] == "ok" for c in lines)
    assert s["usd"] == 0.03


def test_cap_holds_with_parallel_calls(tmp_path):
    def slow(cmd, stop, seconds):
        time.sleep(0.05)
        return ok_runner(cmd, stop, seconds)
    store, clock, play = make(tmp_path, slow)
    open_session(store, clock, calls=4)
    out = []
    ts = [threading.Thread(target=lambda: out.append(play.claude("Khoa", "t", "p"))) for _ in range(12)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert sum(o["ok"] for o in out) == 4 and len(calls(store)) == 4


def test_minutes_cap_ends_session(tmp_path):
    store, clock, play = make(tmp_path)
    open_session(store, clock, minutes=1)
    assert play.claude("Khoa", "t", "p")["ok"]
    clock.t += 61
    assert play.claude("Khoa", "t", "p")["ok"] is False
    s = store.get(f"{SESSIONS}/s1")
    assert s["state"] == "ended" and s["endReason"] == "minutes cap reached"


def test_sweep_ends_expired_session_without_a_call(tmp_path):
    store, clock, play = make(tmp_path)
    open_session(store, clock, minutes=1)
    clock.t += 120
    assert play.sweep() == 1 and store.get(f"{SESSIONS}/s1")["state"] == "ended"


def test_stop_kills_running_call(tmp_path):
    seen = {}

    def waits(cmd, stop, seconds):
        for _ in range(100):
            if stop():
                seen["stopped"] = True
                return "stopped", ""
            time.sleep(0.02)
        return ok_runner(cmd, stop, seconds)
    store, clock, play = make(tmp_path, waits)
    open_session(store, clock)
    th = threading.Thread(target=lambda: seen.setdefault("r", play.claude("Khoa", "t", "p")))
    th.start()
    time.sleep(0.1)
    store.update(f"{SESSIONS}/s1", {"state": "stopped"})  # the page's Stop
    th.join()
    assert seen["stopped"] and seen["r"]["ok"] is False
    assert calls(store)[0]["result"] == "stopped"
    assert play.claude("Khoa", "t", "p")["ok"] is False


def test_local_lines_in_owner_session(tmp_path):
    store, clock, play = make(tmp_path)
    assert play.log("Khoa", "hieu_cau", "qwen3:14b", 1.2, "ok")["ok"] is False  # no session: nothing written
    open_session(store, clock)
    assert play.log("Khoa", "hieu_cau", "qwen3:14b", 1.2, "ok")["ok"]
    assert play.claude("Khoa", "su_kien", "p")["ok"]
    routes = sorted(c["route"] for c in calls(store))
    assert routes == ["claude", "local"] and store.get(f"{SESSIONS}/s1")["local"] == 1


def test_bad_model_falls_back_and_cli_error_is_a_line(tmp_path):
    store, clock, play = make(tmp_path, lambda c, s, t: ("error", json.dumps({"is_error": True, "result": "boom"})))
    store.put_many({f"{SESSIONS}/s1": {"id": "s1", "player": "Khoa", "state": "open", "capCalls": 2, "capMinutes": 5,
                                       "model": "gpt", "openedAt": iso(clock())}})
    r = play.claude("Khoa", "t", "p")
    assert r["ok"] is False and calls(store)[0]["result"] == "error" and calls(store)[0]["model"] == "claude-opus-5-5"


def test_http_local_only(tmp_path):
    store, clock, play = make(tmp_path)
    open_session(store, clock)
    srv = serve(play, 0)
    port = srv.server_address[1]
    try:
        def post(path, body, headers=None):
            c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
            c.request("POST", path, json.dumps(body), {"Content-Type": "application/json", **(headers or {})})
            r = c.getresponse()
            return r.status, json.loads(r.read())
        assert post("/play/claude", {"player": "Khoa", "task": "t", "prompt": "p"})[0] == 200
        assert post("/play/claude", {"player": "Lan", "task": "t", "prompt": "p"})[0] == 409
        assert post("/play/claude", {"player": "Khoa", "prompt": "p"}, {"Origin": "https://evil.example"})[0] == 403
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        c.request("GET", "/play/state?player=Khoa")
        st = json.loads(c.getresponse().read())
        assert st["open"] and st["left_calls"] == 2
    finally:
        srv.shutdown()
