"""A run's copy sent to another box (sends.py, livefiles.py; plan 765e20f1 s9; the owner, 2026-11-30: "Any box, send the
copy."; 2026-12-01: "One ticket per copy and box, kept in no record."; "Boxes on the same database."; "Box A writes it.").
Two bridges on this PC: box A has the database and the real folders; box B works on A's database through its data API."""
import json
import os
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from agent_bridge import copies as cp
from agent_bridge import livefiles, moves, results, sends
from agent_bridge.dataapi import DataApi
from agent_bridge.files import Files, serve
from agent_bridge.inbox import PLAN_FORMAT, Inbox
from agent_bridge.localdb import LocalStore, RemoteStore
from agent_bridge.registry import Registry
from agent_bridge.runs import Runs
from agent_bridge.stepcheck import owner_confirm
from test_copies import FAKE, put, repo, sh, tree
from test_stepcheck import REP

OK = "Bearer good"


class Box:
    def __init__(self, name, store, work, tmp):
        self.name, self.store = name, store
        fake = tmp / "fake.py"
        fake.write_text(FAKE)
        logs = tmp / name / "logs"
        (logs / "p").mkdir(parents=True)
        self.runs = Runs(store, name, [("labs", str(work))], "claude", tmp / name / "state" / "out", logs=logs, procs=lambda: {},
                         popen=lambda cmd, **kw: subprocess.Popen([sys.executable, str(fake), *cmd[1:]], **kw))
        self.runs.wait_reason = lambda *a: None
        self.runs.kb_first = lambda c, text: (text, {})  # no call to this PC's Ollama
        self.files = Files([("labs", str(work))], self.verify)
        self.srv = serve(self.files, [], 0, health=None, sends=self.runs.sends)
        self.url = f"http://127.0.0.1:{self.srv.server_address[1]}"

    @staticmethod
    def verify(token):
        if token != "good":
            raise PermissionError("not the owner")

    def post(self, body, auth=OK, path="/send"):
        req = urllib.request.Request(self.url + path, data=json.dumps(body).encode(), method="POST", headers={"Authorization": auth} if auth else {})
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                return r.status, json.load(r)
        except urllib.error.HTTPError as e:
            return e.code, json.load(e)

    def get(self, path, box="B"):
        try:
            with urllib.request.urlopen(urllib.request.Request(self.url + path, headers={"X-Box": box}), timeout=20) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()


@pytest.fixture
def two(tmp_path, monkeypatch):
    monkeypatch.setenv("COPIES_DIR", str(tmp_path / "copies"))
    monkeypatch.setattr("agent_bridge.resources.low", lambda m: [])
    work, other = tmp_path / "work", tmp_path / "other"
    work.mkdir()
    other.mkdir()
    local = LocalStore(tmp_path / "data.sqlite")
    api = DataApi(local)
    remote = RemoteStore("http://a", None, send=lambda b: json.loads(json.dumps(api.answer(json.loads(json.dumps(b))))))
    code = repo(work / "code", {"a.py": "print(1)\n", ".gitignore": "node_modules/\n.env\n*.log\n", "sub/b.py": "2\n", "bin.dat": bytes(range(256)) * 900,
                                "OWNER_FEEDBACK.md": "log\n", ".env.example": "KEY=\n", "a file, é.txt": "x"})
    put(code, {"node_modules/x/index.js": "big", ".env": "SECRET", "run.log": "x", "new.py": "untracked\n"})
    local.put_many({"plans/p1": {"id": "p1", "title": "P", "cwd": str(code), "sessionId": "s0", "current": 1, "status": "open", "machine": "A",
                                 "phase": "build", "workType": "labs", "format": PLAN_FORMAT, "createdAt": "2026-11-30T09:00:00+00:00"},
                    "planVersions/p1_v1": {"parts": {"steps": [{"id": s, "title": s, "does": "d", "check": "c"} for s in ("S1", "S2", "S3")]}},
                    "planFolders/p1": {"planId": "p1", "machine": "A", "folders": [str(code)], "skip": "", "live": ["OWNER_FEEDBACK.md"]}})

    class W:
        pass
    w = W()
    w.local, w.tmp, w.code, w.other, w.base = local, tmp_path, code, other, tmp_path / "copies"
    w.a, w.b = Box("A", local, work, tmp_path), Box("B", remote, other, tmp_path)
    yield w
    w.a.srv.shutdown()
    w.b.srv.shutdown()


def settle(w, *cids, seconds=60):
    end = time.time() + seconds
    while time.time() < end:
        w.a.runs.step()
        w.b.runs.step()
        for t in [*w.a.runs.copies.ends, *w.b.runs.copies.ends]:
            t.join(0.01)
        got = [w.local.get(f"commands/{c}") for c in cids]
        if all(c and c["status"] not in ("new", "waiting", "running") for c in got):
            for t in [*w.a.runs.copies.ends, *w.b.runs.copies.ends]:
                t.join(20)
            return [w.local.get(f"commands/{c}") for c in cids]
        time.sleep(0.03)
    raise AssertionError([w.local.get(f"commands/{c}") for c in cids])


def run(w, cid, step, words, box="A", report=True, **f):
    w.local.put_many({f"commands/{cid}": {"id": cid, "action": "message", "machine": box, "status": "new", "planId": "p1", "stepId": step,
                                          "sessionId": f"sess-{cid}", "cwd": str(w.code), "prompt": words, "createdAt": f"2026-11-30T10:{w.local.count('commands'):02d}", **f}})
    c = settle(w, cid)[0]
    return reported(w, c) if report else c


def reported(w, c):
    rid = f"p1_{c['stepId']}_{c['id']}"
    ib = Inbox(w.local, c["machine"], [("labs", str(w.code.parent))], c["sessionId"], c["cwd"])
    w.local.update(f"commands/{c['id']}", {"status": "running"})
    for due in list((w.local.get("plans/p1").get("reviseDue") or {})):
        ib.plan_revise("p1", due, "stays")
    ib.step_update("p1", c["stepId"], "done", f"- {c['stepId']} did it", report=REP)
    owner_confirm(w.local, w.local.get("plans/p1"), c["stepId"], "ok", rid=rid)
    w.local.update(f"commands/{c['id']}", {"status": "done"})
    return w.local.get(f"planResults/{rid}")


def press(w, rid, nxt, box=None, sends_=True):
    """The page's press: what is needed, a ticket from each box that has a copy, the picked box takes it, then the move."""
    box = box or w.b
    boxes = {b.name: b for b in (w.a, w.b)}
    st, got = box.post({"op": "need", "planId": "p1", "resultId": rid, "next": nxt})
    assert st == 200, got
    out = {}
    for x in got["copies"]:
        st, t = boxes[x["machine"]].post({"op": "ticket", "copyId": x["id"], "box": box.name})
        assert st == 200, t
        st, s = box.post({"op": "take", "copyId": x["id"], "url": boxes[x["machine"]].url, "ticket": t["ticket"]})
        assert st == 200, s
        out[x["id"]] = s["sendId"]
    return move(w, rid, nxt, box, out if sends_ else {})


def move(w, rid, nxt, box, sent):
    mid = f"m{w.local.count('commands')}"
    w.local.put_many({f"commands/{mid}": {"id": mid, "action": "move", "move": "continue", "machine": box.name, "box": box.name, "planId": "p1",
                                          "resultId": rid, "next": nxt, "sends": sent, "status": "new", "createdAt": f"2026-11-30T11:{w.local.count('commands'):02d}"}})
    return settle(w, mid)[0]


def started(w, m):
    return next(x for x in w.local.find("planMoves") if x["resultId"] == m["resultId"] and x.get("next") == m["next"] and x.get("runId"))["runId"]


def test_continue_on_another_box_sends_the_copy_then_runs_from_it(two):
    w = two
    a = run(w, "c1", "S1", "DO WRITE one")
    src = w.local.get(f"planCopies/{a['id']}")
    Path(src["cwd"], "a.py").write_text("print('from the run')\n")
    sh(src["cwd"], "add", "-A")
    sh(src["cwd"], "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qm", "the run's commit")
    Path(src["cwd"], "loose.py").write_text("not committed\n")
    Path(src["cwd"], "node_modules").mkdir()
    Path(src["cwd"], "node_modules", "z.js").write_text("built there")
    real0, src0 = tree(w.code), tree(Path(src["path"]))
    m = press(w, a["id"], "S2")
    assert m["status"] == "done", m
    sent = w.local.get(f"planCopies/{a['id']}@B")
    assert (sent["state"], sent["machine"], sent["from"], sent["sentOf"]) == ("ready", "B", "A", a["id"])
    # every file of the sent copy has the same hash on both boxes; ignored files are not sent, nothing else is there
    got = tree(Path(sent["path"]))
    want = {k: v for k, v in src0.items() if not k.startswith("code/node_modules/")}
    assert got == {k: want[k] for k in got} and set(want) - set(got) == set(), sorted(set(want) ^ set(got))
    assert len(got) == sent["files"] and sum(p.stat().st_size for p in Path(sent["path"]).rglob("*") if p.is_file()) == sent["bytes"] == sent["total"] == sent["got"]
    assert sent["seconds"] >= 0 and sent["hashes"] and sh(sent["folders"][0]["copy"], "log", "--format=%s") == "the run's commit\nfirst"
    assert tree(w.code) == real0 and tree(Path(src["path"])) == src0  # nothing changed on box A
    # the run: on B, in its own copy, from those files
    cid = started(w, m)
    c = settle(w, cid)[0]
    assert (c["status"], c["machine"]) == ("done", "B"), c
    rec = w.local.get(f"planCopies/p1_S2_{cid}")
    assert (rec["machine"], rec["home"], rec["start"]) == ("B", "A", [a["id"]]) and c["cwd"] == rec["cwd"] != sent["cwd"]
    assert Path(rec["cwd"], "a.py").read_text() == "print('from the run')\n" and Path(rec["cwd"], "loose.py").read_text() == "not committed\n"
    assert sh(rec["cwd"], "log", "--format=%s") == "the run's commit\nfirst" and not Path(rec["cwd"], "OWNER_FEEDBACK.md").exists()
    assert w.local.get(f"planResults/p1_S2_{cid}")["from"] == [a["id"]] and w.local.get("plans/p1")["sessionId"] != c["sessionId"]
    assert tree(w.code) == real0


def test_a_ticket_is_for_one_copy_and_one_box_once_and_in_no_record(two):
    w = two
    a = run(w, "c1", "S1", "DO WRITE one")
    for auth in ("", "Bearer bad"):
        for b in ({"op": "ticket", "copyId": a["id"], "box": "B"}, {"op": "take"}, {"op": "need"}, {"op": "hello"}):
            assert w.a.post(b, auth)[0] == 401
    assert w.a.post({"op": "hello"}) == (200, {"machine": "A", "db": ""})
    assert w.a.post({"op": "nothing"})[0] == 400
    # with no ticket the read is refused
    for p in ("/copy//list", "/copy/x/list", f"/copy/{a['id']}/list", "/copy/x/data", "/copy/list", "/copy/x/../list"):
        assert w.a.get(p)[0] == 404
    st, t = w.a.post({"op": "ticket", "copyId": a["id"], "box": "B"})
    t = t["ticket"]
    assert w.a.get(f"/copy/{t}/list", box="C")[0] == 404 and w.a.get(f"/copy/{t}/data", box="C")[0] == 404  # another box
    assert w.a.get(f"/copy/{t}/data")[0] == 404  # before the list
    assert w.a.get(f"/copy/{t}/else")[0] == 404
    for _ in range(100):
        st, raw = w.a.get(f"/copy/{t}/list")
        assert st == 200
        if b'"wait"' not in raw:
            break
        time.sleep(0.05)
    rows = json.loads(raw)["files"]
    st, data = w.a.get(f"/copy/{t}/data")
    assert st == 200 and len(data) == sum(r["size"] for r in rows)
    assert w.a.get(f"/copy/{t}/data")[0] == 404 and w.a.get(f"/copy/{t}/list")[0] == 404  # dead after the send
    # 10 minutes to start
    t2 = w.a.post({"op": "ticket", "copyId": a["id"], "box": "B"})[1]["ticket"]
    w.a.runs.sends.clock = lambda: time.time() + sends.START_SECONDS + 1
    assert w.a.get(f"/copy/{t2}/list")[0] == 404
    w.a.runs.sends.clock = time.time
    # what cannot have one
    assert w.a.post({"op": "ticket", "copyId": a["id"], "box": "A"})[0] == 400
    assert w.a.post({"op": "ticket", "copyId": a["id"], "box": ""})[0] == 400
    assert w.b.post({"op": "ticket", "copyId": a["id"], "box": "C"})[0] in (400, 404)
    assert w.a.post({"op": "ticket", "copyId": "none", "box": "B"})[0] in (400, 404)
    m = press(w, a["id"], "S2")
    assert m["status"] == "done", m
    dump = json.dumps([w.local.find(c) for c in ("commands", "planCopies", "planMoves", "planResults", "plans")])
    assert t not in dump and t2 not in dump and all(x not in dump for x in w.a.runs.sends.tickets) and "/copy/" not in dump


def test_a_send_that_stops_half_way_frees_the_copy(two):
    w = two
    a = run(w, "c1", "S1", "DO WRITE one")
    rec, S = w.local.get(f"planCopies/{a['id']}"), w.a.runs.sends
    t = w.a.post({"op": "ticket", "copyId": a["id"], "box": "B"})[1]["ticket"]
    assert not w.a.runs.copies.busy(rec)  # nothing is read yet
    while b'"wait"' in w.a.get(f"/copy/{t}/list")[1]:
        time.sleep(0.05)
    assert w.a.runs.copies.busy(rec)
    S.clock = lambda: time.time() + sends.QUIET_SECONDS + 1
    assert not w.a.runs.copies.busy(rec) and w.a.get(f"/copy/{t}/data")[0] == 404
    S.clock = time.time
    assert w.a.get(f"/copy/{t}/end", box="C")[0] == 404 and w.a.runs.copies.busy(rec)
    assert w.a.get(f"/copy/{t}/end")[0] == 200 and not w.a.runs.copies.busy(rec) and w.a.get(f"/copy/{t}/data")[0] == 404
    # a new press replaces a ticket nobody used
    t1 = w.a.post({"op": "ticket", "copyId": a["id"], "box": "B"})[1]["ticket"]
    w.a.post({"op": "ticket", "copyId": a["id"], "box": "B"})
    assert w.a.get(f"/copy/{t1}/list")[0] == 404


def test_a_run_working_in_the_copy_or_a_removed_copy_is_refused(two):
    w = two
    a = run(w, "c1", "S1", "DO WRITE one")
    w.local.update("commands/c1", {"status": "running"})
    st, e = w.a.post({"op": "ticket", "copyId": a["id"], "box": "B"})
    assert st == 400 and "a run works in that copy now" in e["error"]
    w.local.update("commands/c1", {"status": "done"})
    t = w.a.post({"op": "ticket", "copyId": a["id"], "box": "B"})[1]["ticket"]
    w.a.get(f"/copy/{t}/list")
    assert w.a.runs.copies.busy(w.local.get(f"planCopies/{a['id']}")) and w.a.runs.copies.remove(a["id"]) == "a run works in it"
    while b'"wait"' in w.a.get(f"/copy/{t}/list")[1]:
        time.sleep(0.05)
    w.a.runs.sends.drop(t)
    assert w.a.runs.copies.remove(a["id"]) == ""
    assert w.a.post({"op": "ticket", "copyId": a["id"], "box": "B"})[0] == 400
    st, e = w.b.post({"op": "need", "planId": "p1", "resultId": a["id"], "next": "S2"})
    assert st == 400 and "removed" in e["error"]


class Cutter:
    """Between the boxes: passes the list on; spoil(body) changes the data, or cuts it."""

    def __init__(self, to, spoil, length=None, lists=None):
        outer = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                st, raw = to.get(self.path, self.headers.get("X-Box", ""))
                full = len(raw)
                if self.path.endswith("/data"):
                    raw = spoil(raw)
                elif lists and b'"wait"' not in raw:
                    raw = json.dumps(lists(json.loads(raw))).encode()
                    full = len(raw)
                self.send_response(st)
                self.send_header("Content-Length", str(full))
                self.end_headers()
                self.wfile.write(raw)
                self.close_connection = True
        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        outer.url = f"http://127.0.0.1:{self.srv.server_address[1]}"


def via(w, rid, c, nxt="S2"):
    t = w.a.post({"op": "ticket", "copyId": rid, "box": "B"})[1]["ticket"]
    st, s = w.b.post({"op": "take", "copyId": rid, "url": c.url, "ticket": t})
    assert st == 200, s
    return move(w, rid, nxt, w.b, {rid: s["sendId"]}), t


def flip(raw):
    k = len(raw) // 2
    return raw[:k] + bytes([raw[k] ^ 1]) + raw[k + 1:]


def bad_list(f):
    def go(got):
        f(got)
        got["digest"] = sends.digest(got["files"])
        return got
    return go


CASES = [
    (lambda raw: raw[:len(raw) // 2], None, "the send was cut after"),
    (lambda raw: b"", None, "the send was cut after"),
    (lambda raw: raw[:-1], None, "the send was cut after"),
    (flip, None, "is not equal to the one sent"),
    (lambda raw: raw, lambda g: {**g, "files": g["files"][1:]}, "does not add up"),
    (lambda raw: raw, lambda g: {**g, "copy": {**g["copy"], "id": "another"}}, "another copy was sent"),
    (lambda raw: raw, bad_list(lambda g: g["files"][0].update(rel="../out.txt")), "a path that leaves"),
    (lambda raw: raw, bad_list(lambda g: g["files"][0].update(rel="C:/out.txt")), "a path that leaves"),
    (lambda raw: raw, bad_list(lambda g: g["files"][0].update(rel="a\\..\\..\\out.txt")), "a path that leaves"),
    (lambda raw: raw, bad_list(lambda g: g["folders"][0].update(at="../x")), "a path that leaves"),
    (lambda raw: raw, lambda g: {**g, "cwd": "../x"}, "a path that leaves"),
    (lambda raw: raw, bad_list(lambda g: g["files"][1].update(rel=g["files"][0]["rel"].upper())), "does not add up"),
    (lambda raw: raw, lambda g: {"error": "it holds a secret file, x"}, "it holds a secret file"),
]


def test_a_send_that_is_cut_or_changed_starts_no_run_chooses_nothing_and_leaves_nothing(two):
    w = two
    a = run(w, "c1", "S1", "DO WRITE one")
    b = run(w, "c2", "S1", "DO WRITE two")
    w.local.update("planSteps/p1_S1", {"resultId": b["id"]})
    before = {c: w.local.find(c) for c in ("planSteps", "planMoves", "planResults")}
    real0, src0 = tree(w.code), tree(Path(w.local.get(f"planCopies/{a['id']}")["path"]))
    for spoil, lists, why in CASES:
        n = w.local.count("commands")
        m, t = via(w, a["id"], Cutter(w.a, spoil, lists=lists))
        assert m["status"] == "failed" and why in m["error"] and "nothing was chosen and no run started" in m["error"], m
        assert {c: w.local.find(c) for c in before} == before and w.local.count("commands") == n + 1  # the press only
        rec = w.local.get(f"planCopies/{a['id']}@B")
        assert rec["state"] == "failed" and not os.path.exists(rec["path"]) and t not in json.dumps(rec)
        assert not list(w.tmp.rglob("out.txt")) and w.b.runs.copies.here(a["id"])["machine"] == "A"
        assert not w.a.runs.copies.busy(w.local.get(f"planCopies/{a['id']}")), why  # the first box's copy is free again
    assert tree(w.code) == real0 and tree(Path(w.local.get(f"planCopies/{a['id']}")["path"])) == src0
    # the next press sends it whole
    assert press(w, a["id"], "S2")["status"] == "done"


def test_the_source_box_off(two):
    w = two
    a = run(w, "c1", "S1", "DO WRITE one")
    t = w.a.post({"op": "ticket", "copyId": a["id"], "box": "B"})[1]["ticket"]
    s = w.b.post({"op": "take", "copyId": a["id"], "url": "http://127.0.0.1:1", "ticket": t})[1]
    m = move(w, a["id"], "S2", w.b, {a["id"]: s["sendId"]})
    assert m["status"] == "failed" and not w.local.find("planMoves") and w.local.get(f"planCopies/{a['id']}@B")["state"] == "failed"
    # a used or unknown ticket
    s = w.b.post({"op": "take", "copyId": a["id"], "url": w.a.url, "ticket": "x" * 40})[1]
    m = move(w, a["id"], "S2", w.b, {a["id"]: s["sendId"]})
    assert "no such ticket" in m["error"] and not w.local.find("planMoves")


def test_take_refuses_what_is_not_a_send(two):
    w = two
    a = run(w, "c1", "S1", "DO WRITE one")
    t = "x" * 40
    for url, ticket, cid, why in [("ftp://h", t, a["id"], "address"), (w.a.url + "/../", t, a["id"], "address"), (w.a.url, "../list", a["id"], "address"),
                                  (w.a.url, t, "none", "no such copy"), (w.a.url, t, f"{a['id']}@B", "no such copy")]:
        st, e = w.b.post({"op": "take", "copyId": cid, "url": url, "ticket": ticket})
        assert st in (400, 404) and why in e["error"], (url, e)
    assert w.a.post({"op": "take", "copyId": a["id"], "url": w.b.url, "ticket": t})[0] in (400, 404)  # it is here
    assert len(w.local.find("planCopies")) == 1


def test_a_move_without_its_send_or_on_the_wrong_box_is_refused(two):
    w = two
    a = run(w, "c1", "S1", "DO WRITE one")
    m = press(w, a["id"], "S2", sends_=False)
    assert m["status"] == "failed" and "was not sent here" in m["error"] and not w.local.find("planMoves")
    m = move(w, a["id"], "S2", w.b, {a["id"]: "another send"})
    assert m["status"] == "failed" and not w.local.find("planMoves")
    w.local.put_many({"commands/mx": {"id": "mx", "action": "move", "move": "continue", "machine": "B", "box": "A", "planId": "p1", "resultId": a["id"], "next": "S2", "status": "new", "createdAt": "z"},
                      "commands/my": {"id": "my", "action": "move", "move": "back", "machine": "B", "box": "B", "planId": "p1", "resultId": a["id"], "next": "", "status": "new", "createdAt": "z"}})
    # on the box that has the copy, but the owner picked the other one
    w.local.put_many({"commands/mz": {"id": "mz", "action": "move", "move": "continue", "machine": "A", "box": "B", "planId": "p1", "resultId": a["id"], "next": "S2", "status": "new", "createdAt": "z"}})
    assert all(c["status"] == "failed" for c in settle(w, "mx", "my", "mz")) and not w.local.find("planMoves")


def test_on_the_box_that_has_it_nothing_is_sent_and_the_run_is_as_before(two):
    w = two
    a = run(w, "c1", "S1", "DO WRITE one")
    m = press(w, a["id"], "S2", box=w.a)
    c = settle(w, started(w, m))[0]
    assert m["status"] == "done" and c["machine"] == "A" and c["status"] == "done"
    assert [r["id"] for r in w.local.find("planCopies") if r.get("sentOf")] == []
    assert "home" not in w.local.get(f"planCopies/p1_S2_{c['id']}") and w.local.get("plans/p1")["sessionId"] == c["sessionId"]


def test_back_to_the_first_box_and_put_there(two):
    """B's run continues on A: its copy comes back, and A's real folder takes it only by the button."""
    w = two
    a = run(w, "c1", "S1", "DO WRITE one")
    m = press(w, a["id"], "S2")
    c = settle(w, started(w, m))[0]
    b = reported(w, c)
    copy = w.local.get(f"planCopies/{b['id']}")
    Path(copy["cwd"], "made-on-b.py").write_text("b\n")
    real0 = tree(w.code)
    m = press(w, b["id"], "S3", box=w.a)
    assert m["status"] == "done", m
    c3 = settle(w, started(w, m))[0]
    rec = w.local.get(f"planCopies/p1_S3_{c3['id']}")
    assert (c3["status"], c3["machine"], rec["machine"]) == ("done", "A", "A") and "home" not in rec, c3
    assert Path(rec["cwd"], "made-on-b.py").read_text() == "b\n" and tree(w.code) == real0
    # put: from B's copy it says where; from A's run it writes
    w.a.runs.puts.act({"id": "x", "planId": "p1", "resultId": b["id"], "stage": "look"})
    no = w.local.get(f"planPuts/{b['id']}_look")
    assert no["state"] == "failed" and "on box B" in no["error"] and tree(w.code) == real0
    reported(w, c3)
    w.a.runs.puts.act({"id": "x", "planId": "p1", "resultId": f"p1_S3_{c3['id']}", "stage": "look"})
    look = w.local.get(f"planPuts/p1_S3_{c3['id']}_look")
    assert "made-on-b.py" in [f["rel"] for f in look["files"]] and not (w.code / "made-on-b.py").exists()
    assert not [f for f in look["files"] if f["clash"]], look["files"]


def test_a_run_of_two_results_gets_both_copies(two, monkeypatch):
    from agent_bridge import joins
    w, seen, base = two, [], joins._base
    monkeypatch.setattr(joins, "_base", lambda copies, x, y, *r: (seen.append((copies.machine, x["path"], y["path"])), base(copies, x, y, *r))[1])
    w.local.put_many({"planPicks/p1": {"planId": "p1", "steps": {"S2": {"needs": []}, "S3": {"needs": ["S1", "S2"]}}}})
    a = run(w, "c1", "S1", "DO WRITE one")
    b = run(w, "c2", "S2", "DO WRITE two")
    Path(w.local.get(f"planCopies/{a['id']}")["cwd"], "a.py").write_text("print('a')\n")
    Path(w.local.get(f"planCopies/{b['id']}")["cwd"], "sub", "b.py").write_text("b\n")
    for x, t in ((a, "from a\n"), (b, "from b\n")):
        Path(w.local.get(f"planCopies/{x['id']}")["cwd"], "new.py").write_text(t)  # both changed it
    got = w.b.post({"op": "need", "planId": "p1", "resultId": b["id"], "next": "S3"})[1]["copies"]
    assert sorted(x["id"] for x in got) == sorted([a["id"], b["id"]])
    m = press(w, b["id"], "S3")
    assert m["status"] == "done", m
    c = settle(w, started(w, m))[0]
    rec = w.local.get(f"planCopies/p1_S3_{c['id']}")
    assert c["status"] == "done" and sorted(rec["start"]) == sorted([a["id"], b["id"]]) and len(rec["merge"]) == 1, c
    assert Path(rec["cwd"], "a.py").read_text() == "print('a')\n" and Path(rec["cwd"], "sub", "b.py").read_text() == "b\n"
    sent = [w.local.get(f"planCopies/{x['id']}@B")["path"] for x in (a, b)]
    assert seen and all(m == "B" and sorted(p) == sorted(sent) for m, *p in seen), seen  # joined from what is on B
    for x in (a, b):  # what each started from came with it
        assert w.b.runs.copies.manifest(x["id"]) == w.a.runs.copies.manifest(x["id"]) is not None
    assert any(x["file"].endswith("new.py") for x in rec["merge"][0]["clashes"]) and "from a" in Path(rec["cwd"], "new.py").read_text() and "from b" in Path(rec["cwd"], "new.py").read_text()
    assert rec["merge"][0]["taken"]


def test_would_start_is_what_the_run_then_starts_from(two):
    w = two
    a1 = run(w, "c1", "S1", "DO WRITE one")
    b1 = run(w, "c2", "S2", "DO WRITE two")
    a2 = run(w, "c3", "S1", "DO WRITE three")
    for rid, nxt in ((a1["id"], "S2"), (b1["id"], "S3"), (a2["id"], "S2"), (a1["id"], "S2")):
        want = moves.would_start(w.local, "p1", rid, nxt)
        moves.choose(w.local, "p1", rid, "continue", nxt)
        assert results.started_from(w.local, "p1", nxt) == want == [rid]
    w.local.put_many({"planPicks/p1": {"planId": "p1", "steps": {"S2": {"needs": []}, "S3": {"needs": ["S1", "S2"]}}}})
    b2 = run(w, "c4", "S2", "DO WRITE four")
    for rid in (a1["id"], b2["id"], a2["id"], b1["id"]):
        want = moves.would_start(w.local, "p1", rid, "S3")
        moves.choose(w.local, "p1", rid, "continue", "S3")
        assert sorted(results.started_from(w.local, "p1", "S3")) == sorted(want), rid
    # the other step's run grew from another run of S1: it is not a start any more
    w.local.put_many({"planPicks/p1": {"planId": "p1", "steps": {"S2": {"needs": ["S1"]}, "S3": {"needs": ["S1", "S2"]}}}})
    moves.choose(w.local, "p1", a1["id"], "continue", "S2")
    b3 = run(w, "c5", "S2", "DO WRITE five")
    assert b3["from"] == [a1["id"]] and results.started_from(w.local, "p1", "S3") == [a1["id"], b3["id"]]
    assert moves.would_start(w.local, "p1", a2["id"], "S3") == [a2["id"]]
    moves.choose(w.local, "p1", a2["id"], "continue", "S3")
    assert results.started_from(w.local, "p1", "S3") == [a2["id"]]
    for bad in (("none", "S2"), (a1["id"], "S9"), (a1["id"], "S1")):
        with pytest.raises(ValueError):
            moves.would_start(w.local, "p1", *bad)


def test_a_run_step_on_the_wrong_box_says_to_press_continue(two):
    w = two
    a = run(w, "c1", "S1", "DO WRITE one")
    c = run(w, "c2", "S2", "DO WRITE x", box="B", report=False, cwd=str(w.other), fromResults=[a["id"]])
    assert c["status"] == "failed" and "is on box A: press Continue on it and pick box B" in c["error"]


def test_a_folder_the_sent_copy_does_not_hold_stops_the_run(two):
    w = two
    a = run(w, "c1", "S1", "DO WRITE one")
    put(w.code.parent / "more", {"m.txt": "m"})
    m = press(w, a["id"], "S2")
    w.local.update("planFolders/p1", {"folders": [str(w.code), str(w.code.parent / "more")]})
    m = press(w, a["id"], "S2")
    c = settle(w, next(x["runId"] for x in w.local.find("planMoves", order="at") if x.get("runId")))[0]
    assert "its real folder is on box A" in c["error"], c


def test_a_secret_in_the_copy_is_not_sent_its_sample_is(two):
    w = two
    a = run(w, "c1", "S1", "DO WRITE one")
    src = w.local.get(f"planCopies/{a['id']}")
    Path(src["cwd"], "server.pem").write_text("-----")
    m = press(w, a["id"], "S2")
    assert m["status"] == "failed" and "it holds a secret file, code/server.pem" in m["error"]
    Path(src["cwd"], "server.pem").unlink()
    assert press(w, a["id"], "S2")["status"] == "done"
    assert (Path(w.local.get(f"planCopies/{a['id']}@B")["cwd"]) / ".env.example").exists()


def test_a_second_press_replaces_the_first_sent_copy_and_a_second_send_at_once_is_refused(two):
    w = two
    a = run(w, "c1", "S1", "DO WRITE one")
    settle(w, started(w, press(w, a["id"], "S2")))
    first = w.local.get(f"planCopies/{a['id']}@B")
    Path(w.local.get(f"planCopies/{a['id']}")["cwd"], "later.py").write_text("later\n")
    assert w.b.post({"op": "need", "planId": "p1", "resultId": a["id"], "next": "S2"})[1]["copies"][0]["id"] == a["id"]  # sent again, as it is now
    t = w.a.post({"op": "ticket", "copyId": a["id"], "box": "B"})[1]["ticket"]
    gate = threading.Event()
    c = Cutter(w.a, lambda raw: (gate.wait(10), raw)[1])
    s = w.b.post({"op": "take", "copyId": a["id"], "url": c.url, "ticket": t})[1]["sendId"]
    st, e = w.b.post({"op": "take", "copyId": a["id"], "url": c.url, "ticket": "y" * 40})
    assert st == 400 and "is being sent" in e["error"]
    assert w.local.get(f"planCopies/{a['id']}@B")["state"] == "sending"
    gate.set()
    w.b.runs.sends.taking[s].join(20)
    now = w.local.get(f"planCopies/{a['id']}@B")
    assert now["state"] == "ready" and now["path"] != first["path"] and not os.path.exists(first["path"]) and Path(now["cwd"], "later.py").exists()


def test_a_bridge_restart_during_the_send(two):
    w = two
    a = run(w, "c1", "S1", "DO WRITE one")
    half = w.base / "labs" / "p1" / "sent-S1-run1"
    put(half, {"code/a.py": "half"})
    keep = put(w.base / "labs" / "p1" / "keep", {"x": "y"})
    w.local.put_many({f"planCopies/{a['id']}@B": {"id": f"{a['id']}@B", "sentOf": a["id"], "sendId": "s", "planId": "p1", "stepId": "S1", "run": 1, "machine": "B", "path": str(half), "state": "sending"},
                      "planCopies/z@B": {"id": "z@B", "sentOf": "z", "sendId": "s", "planId": "p1", "stepId": "S1", "run": 1, "machine": "B", "path": str(w.code), "state": "sending"}})
    assert any("cut by a bridge restart" in x for x in w.b.runs.forget_lost())
    assert not half.exists() and (keep / "x").exists() and w.code.exists() and w.local.get(f"planCopies/{a['id']}@B")["state"] == "failed"
    assert w.local.get(f"planCopies/{a['id']}")["state"] == "ready"


def test_no_room_is_a_failed_send(two, monkeypatch):
    w = two
    a = run(w, "c1", "S1", "DO WRITE one")
    monkeypatch.setattr(sends.cp, "FREE_LEFT", 1 << 60)
    m = press(w, a["id"], "S2")
    assert m["status"] == "failed" and "must stay free" in m["error"]


def test_closing_the_plan_asks_about_the_sent_copy_on_its_box(two):
    w = two
    a = run(w, "c1", "S1", "DO WRITE one")
    c = settle(w, started(w, press(w, a["id"], "S2")))[0]
    w.local.update("plans/p1", {"status": "closed"})
    w.b.runs.copies.next_ask = 0
    w.b.runs.copies.scan()
    q = next(i for i in w.local.find("inbox") if i.get("copiesGate") and i["machine"] == "B")
    assert sorted(q["copiesGate"]) == sorted([f"{a['id']}@B", f"p1_S2_{c['id']}"])
    path = w.local.get(f"planCopies/{a['id']}@B")["path"]
    w.local.update(f"inbox/{q['id']}", {"status": "answered", "answer": {"choice": cp.REMOVE}})
    w.b.runs.copies.answer(w.local.get(f"inbox/{q['id']}"))
    assert not os.path.exists(path) and w.local.get(f"planCopies/{a['id']}")["state"] == "ready" and os.path.isdir(w.local.get(f"planCopies/{a['id']}")["path"])


# --- the real log (the owner: "Box A writes it.")
def on_b(w):
    a = run(w, "c1", "S1", "DO WRITE one")
    c = settle(w, started(w, press(w, a["id"], "S2")))[0]
    return c, w.local.get(f"planCopies/p1_S2_{c['id']}")


def test_a_run_on_b_adds_its_lines_to_the_real_log_through_a(two):
    w = two
    c, rec = on_b(w)
    log = w.code / "OWNER_FEEDBACK.md"
    for start, want in (("log\n", "log\n- 2026-12-01, é\n- two\n"), ("log", "log\n- 2026-12-01, é\n- two\n"), ("", "- 2026-12-01, é\n- two\n")):
        log.write_bytes(start.encode())
        i = livefiles.ask(w.b.store, "B", rec["cwd"], "OWNER_FEEDBACK.md", "- 2026-12-01, é\r\n- two\n")
        assert livefiles.take(w.b.store, i) is None
        w.b.runs.live_files.step()  # not B's to write
        assert log.read_bytes() == start.encode()
        w.a.runs.live_files.step()
        w.a.runs.live_files.step()  # once
        assert log.read_bytes().decode() == want and "Added to" in livefiles.take(w.b.store, i) and w.local.count("liveWrites") == 0
    i = livefiles.ask(w.b.store, "B", rec["cwd"], str(log), "")
    w.a.runs.live_files.step()
    assert livefiles.take(w.b.store, i).endswith("- two\n")
    assert Path(rec["cwd"], "a.py").exists() and not Path(rec["cwd"], "OWNER_FEEDBACK.md").exists()


def test_only_a_live_file_and_only_for_a_run_of_another_box(two):
    w = two
    c, rec = on_b(w)
    before = tree(w.code)
    for f in ("a.py", str(w.code / "a.py"), "../work/code/OWNER_FEEDBACK.md", str(w.code / ".env"), ""):
        i = livefiles.ask(w.b.store, "B", rec["cwd"], f, "- x")
        w.a.runs.live_files.step()
        assert livefiles.take(w.b.store, i).startswith("Not written: no live file"), f
    with pytest.raises(ValueError):
        livefiles.ask(w.b.store, "B", str(w.other), "OWNER_FEEDBACK.md", "- x")
    with pytest.raises(ValueError):  # a run on A writes the real one itself
        livefiles.ask(w.a.store, "A", w.local.get("planCopies/p1_S1_c1")["cwd"], "OWNER_FEEDBACK.md", "- x")
    w.local.put_many({"liveWrites/f": {"id": "f", "planId": "p1", "copyId": "p1_S1_c1", "file": "OWNER_FEEDBACK.md", "add": "- x", "machine": "A", "by": "B", "state": "new"}})
    w.a.runs.live_files.step()
    assert w.local.get("liveWrites/f")["state"] == "failed" and tree(w.code) == before


def test_box_a_off_the_lines_are_not_written_later(two):
    w = two
    c, rec = on_b(w)
    before = tree(w.code)
    i = livefiles.ask(w.b.store, "B", rec["cwd"], "OWNER_FEEDBACK.md", "- x")
    assert "did not answer" in livefiles.drop(w.b.store, i)
    w.a.runs.live_files.step()
    assert tree(w.code) == before
    i = livefiles.ask(w.b.store, "B", rec["cwd"], "OWNER_FEEDBACK.md", "- x")
    w.a.runs.live_files.step()
    assert "Added to" in livefiles.drop(w.b.store, i)


def test_what_the_run_on_b_is_told(two):
    w = two
    c, rec = on_b(w)
    note = w.b.runs.copies.note(rec)
    assert "The real folders are on box A" in note and "live_file tool" in note and "Its files are those of S1 run 1." in note
    guard = json.loads(w.b.runs.copies._file(rec["id"], "guard").read_text())
    assert guard["live"] == [] and guard["real"] == [str(w.code)]
    assert "autoMemoryDirectory" not in json.loads(w.b.runs.copies._file(rec["id"], "settings").read_text())
    assert rec["checks"] == [] or rec["checks"][-1]["changed"] == []


def test_the_registry_says_whose_database():
    class Fs:
        docs = {}

        def update(self, p, f):
            return False

        def put_many(self, d):
            self.docs.update(d)
    Registry(Fs(), "B", "https://b", "host", host="https://a").step()
    assert Fs.docs["bridges/B"]["db"] == "host" and Fs.docs["bridges/B"]["dbHost"] == "https://a" and Fs.docs["bridges/B"]["plugged"] is True


def test_unsafe_paths():
    assert all(sends.unsafe(x) for x in ("", "/a", "a//b", "../a", "a/../b", "a/.", "C:/a", "a/b:c", "a\\b", "a\0b"))
    assert not any(sends.unsafe(x) for x in ("a", "a/b.py", ".git/HEAD", "a file, é.txt", "..a/b"))
