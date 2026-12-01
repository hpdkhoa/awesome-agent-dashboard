"""Send a run's copy to another box (plan 765e20f1 s9; the owner, 2026-11-30: "Any box, send the copy."; 2026-12-01: "One ticket
per copy and box, kept in no record."; "Boxes on the same database."; "Box A writes it.").

On Continue the owner picks the box. When a copy the run starts from is on another box, it is sent first, then the run starts:

1. the owner's press asks the box that has the copy for a ticket (POST /send, the owner's sign-in): for that one copy and
   that one box, 10 minutes to start, dead after the send. It is kept in memory only: in no record, no log.
2. the press hands it to the picked box (POST /send, the owner's sign-in), which reads the copy from the first box's own
   address (FILES_URL, its tunnel): GET /copy/<ticket>/list, then GET /copy/<ticket>/data, one stream of every file.
3. the picked box hashes every file again from its own disk. All equal: the copy is there. Anything else (a cut line, a
   hash, a missing file, no room): what came is removed and the send failed.
4. only then is the move made (moves.act) and the run started, by the picked box. A failed send chooses nothing and starts
   nothing.

What is sent is what a run starting from the copy takes: the files git lists (or the skip rules leave), and the git history.
Links and ignored files stay. A copy that holds a secret file (files.py) is not sent.

planCopies/<copy id>@<box>: {id, sentOf, sendId, planId, stepId, run, machine (the box it is on), from (the box it came from),
path, cwd, folders, live, state sending | ready | failed | removed, error, files, bytes, total, got, seconds, hashes (the
hash of the whole list)}. The copy's bytes go from box to box, never to Firestore.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import secrets as tokens
import shutil
import stat
import threading
import time
import urllib.error
import urllib.request
import uuid

from . import copies as cp
from . import results
from .files import secret
from .inbox import now_iso
from .redact import redact

START_SECONDS = 600  # a ticket not used by then is dead
IDLE_SECONDS = 60  # a line that gives nothing for this long is cut
QUIET_SECONDS = 150  # a ticket its box asked nothing with for this long is dead, so the copy is free again
LIST_SECONDS = 1800  # the list (every file's hash) of a big copy
CHUNK = 256 * 1024
AGENT = "awesome-agent-dashboard-bridge"  # Cloudflare refuses urllib's own name (1010)
SAMPLE = (".example", ".sample", ".template", ".dist")


class SendError(Exception):
    pass


def sent_id(copy_id: str, box: str) -> str:
    return f"{copy_id}@{box}"


def unsafe(rel: str) -> bool:
    """A path in a list that would leave the copy's folder."""
    parts = rel.split("/")
    return (not rel or rel.startswith("/") or "\\" in rel or "\0" in rel or os.path.isabs(rel)
            or any(p in ("", ".", "..") for p in parts) or any(":" in p for p in parts))


def contents(rec: dict, skip: str) -> list[str]:
    """What is sent of a copy, relative to its path with /: the files a run starting from it takes, and the git history."""
    out: set[str] = set()
    tops: set[str] = set()
    root = rec["path"]
    for f in rec.get("folders") or []:
        files, _ = cp.taken(f["copy"], skip, rec.get("live") or [])
        at = os.path.relpath(f["copy"], root).replace(os.sep, "/")
        out |= {x if at == "." else f"{at}/{x}" for x in files}
        top = cp.top_of(f["copy"]) if f.get("git") else ""
        if top and cp.under(top, root):
            tops.add(os.path.normpath(top))
    for top in tops:
        at = os.path.relpath(os.path.realpath(top), os.path.realpath(root)).replace(os.sep, "/")
        base = os.path.abspath(os.path.join(top, ".git"))
        base = "\\\\?\\" + base if os.name == "nt" and not base.startswith("\\\\") else base  # any length under it
        for d, ds, fs in os.walk(base):
            ds[:] = [x for x in ds if not cp.is_link(os.path.join(d, x))]
            for name in fs:
                p = os.path.join(d, name)
                if not name.endswith(".lock") and os.path.isfile(p) and not cp.is_link(p):
                    rel = f".git/{os.path.relpath(p, base)}".replace(os.sep, "/")
                    out.add(rel if at == "." else f"{at}/{rel}")
    return sorted(out)


def held_secret(files: list[str]) -> str:
    """The first file with a secret's name (its sample, like .env.example, is not one; git's own files are not looked at)."""
    for f in files:
        if "/.git/" not in f"/{f}" and secret(f) and not f.lower().endswith(SAMPLE):
            return f
    return ""


def digest(rows: list[dict]) -> str:
    return hashlib.sha256(json.dumps([[r["rel"], r["size"], r["sha"]] for r in rows]).encode()).hexdigest()


class Sends:
    def __init__(self, runs, url: str = "", db: str = "", clock=time.time):
        self.runs, self.copies, self.store, self.machine = runs, runs.copies, runs.store, runs.machine
        self.url, self.db, self.clock = url, db or url, clock
        self.tickets: dict[str, dict] = {}
        self.taking: dict[str, threading.Thread] = {}  # send id -> its thread, on the box that reads
        self.lock = threading.Lock()
        self.copies.sends = self

    # --- the page's call (files.py checked the owner's sign-in)
    def answer(self, body: dict) -> dict:
        op = body.get("op")
        if op == "hello":
            return {"machine": self.machine, "db": self.db}
        if op == "need":
            return {"copies": self.need(str(body.get("planId") or ""), str(body.get("resultId") or ""), str(body.get("next") or ""))}
        if op == "ticket":
            return self.ticket(str(body.get("copyId") or ""), str(body.get("box") or ""))
        if op == "take":
            return self.take(str(body.get("copyId") or ""), str(body.get("url") or ""), str(body.get("ticket") or ""))
        raise ValueError("not a call")

    def need(self, pid: str, rid: str, nxt: str) -> list[dict]:
        """The copies a run of the next step would start from that are another box's, sent here before or not: each Continue
        sends them as they are now."""
        from .moves import would_start

        out = []
        try:
            for rec in self.copies.start_recs(pid, would_start(self.store, pid, rid, nxt), sent=False):
                if rec.get("machine") != self.machine:
                    out.append({"id": rec["id"], "machine": rec.get("machine"), "stepId": rec.get("stepId"), "run": rec.get("run"),
                                "files": rec.get("files"), "bytes": rec.get("bytes")})
        except cp.CopyError as e:
            raise ValueError(str(e)) from None
        return out

    # --- the box that has the copy
    def ticket(self, copy_id: str, box: str) -> dict:
        rec = self.store.get(f"{cp.COLL}/{copy_id}") or {}
        if not box or box == self.machine:
            raise ValueError("a ticket is for another box")
        if rec.get("machine") != self.machine:
            raise ValueError("no such copy on this box")
        if rec.get("state") != "ready" or not os.path.isdir(rec.get("path") or ""):
            raise ValueError("that copy was removed")
        if self.copies.busy(rec):
            raise ValueError("a run works in that copy now: wait for its end")
        t = tokens.token_urlsafe(32)
        row = {"copy": copy_id, "box": box, "until": self.clock() + START_SECONDS, "state": "new", "rows": None, "error": "", "seen": self.clock()}
        with self.lock:
            now = self.clock()
            self.tickets = {k: v for k, v in self.tickets.items() if self._alive(v, now)
                            and (v["copy"], v["box"], v["state"] == "sending") != (copy_id, box, False)}  # a new press replaces an unused one
            self.tickets[t] = row
        return {"ticket": t, "files": rec.get("files"), "bytes": rec.get("bytes")}

    @staticmethod
    def _alive(row: dict, now: float) -> bool:
        return row["state"] == "sending" or row["state"] == "new" and now < row["until"]             or row["state"] in ("listing", "listed") and now - row["seen"] < QUIET_SECONDS

    def _row(self, ticket: str, box: str) -> dict | None:
        row = self.tickets.get(ticket)
        if row is None or row["box"] != box or not self._alive(row, self.clock()):
            return None
        row["seen"] = self.clock()
        return row

    def listed(self, ticket: str, box: str) -> dict | None:
        """The copy's list, {"wait": true} while its files are hashed; None: no such ticket."""
        with self.lock:
            row = self._row(ticket, box)
            if row is None:
                return None
            begin = row["state"] == "new"
            if begin:
                row["state"] = "listing"
        if begin:
            threading.Thread(target=self._list, args=(ticket, row), daemon=True).start()
        if row["state"] == "listing":
            return {"wait": True}
        if row["error"]:
            self.drop(ticket)
            return {"error": row["error"]}
        return row["rows"]

    def _list(self, ticket: str, row: dict) -> None:
        try:
            rec = self.store.get(f"{cp.COLL}/{row['copy']}") or {}
            pf = self.store.get(f"{cp.FOLDERS}/{rec.get('planId')}") or {}
            root, files = rec["path"], contents(rec, str(pf.get("skip") or ""))
            bad = held_secret(files)
            if bad:
                raise SendError(f"it holds a secret file, {bad}: leave it out with the skip file, or git")
            rows = []
            for rel in files:
                p = os.path.join(root, rel)
                st = os.stat(cp.lp(p))
                rows.append({"rel": rel, "size": st.st_size, "sha": cp.sha(p), "mtime": st.st_mtime, "x": bool(st.st_mode & stat.S_IXUSR)})
            data = {}
            for x in self.copies.line(rec):
                for kind in ("start", "line"):
                    f = self.copies._file(x["id"], kind)
                    if f.is_file():
                        data.setdefault(x["id"], {})[kind] = json.loads(f.read_text(encoding="utf-8"))
            at = lambda p: os.path.relpath(p, root).replace(os.sep, "/")  # noqa: E731
            row["root"] = root
            row["rows"] = {
                "copy": {k: rec.get(k) for k in ("id", "planId", "stepId", "run", "live", "start", "fork", "createdAt", "reported", "merge") if rec.get(k) is not None},
                "cwd": at(rec["cwd"]), "files": rows, "digest": digest(rows), "data": data,
                "folders": [{**{k: f.get(k) for k in ("real", "git", "branch", "files", "bytes")}, "at": at(f["copy"])} for f in rec["folders"]]}
        except Exception as e:  # noqa: BLE001: told to the box that reads
            row["error"] = redact(str(e), 400)
        if row["state"] == "listing":
            row["state"] = "listed"

    def end(self, ticket: str, box: str) -> bool:
        """The box that reads says it is not going on."""
        with self.lock:
            known = self._row(ticket, box) is not None
        if known:
            self.drop(ticket)
        return known

    def data(self, ticket: str, box: str) -> tuple[str, list[dict], int] | None:
        """(the copy's folder, its files in the list's order, how many bytes); a ticket gives them once."""
        with self.lock:
            row = self._row(ticket, box)
            if row is None or row["state"] != "listed" or row["error"]:
                return None
            row["state"] = "sending"
            return row["root"], row["rows"]["files"], sum(x["size"] for x in row["rows"]["files"])

    def drop(self, ticket: str) -> None:
        with self.lock:
            if ticket in self.tickets:
                self.tickets[ticket].update(state="dead", rows=None)

    def sending(self, copy_id: str) -> bool:
        """A send of the copy is going: no run starts in it and it is not removed."""
        now = self.clock()
        return any(r["copy"] == copy_id and r["state"] != "new" and self._alive(r, now) for r in list(self.tickets.values()))

    # --- the box that reads it
    def take(self, copy_id: str, url: str, ticket: str) -> dict:
        rec = self.store.get(f"{cp.COLL}/{copy_id}") or {}
        if not re.fullmatch(r"https?://[A-Za-z0-9.\-]+(:\d{1,5})?", url) or not re.fullmatch(r"[A-Za-z0-9_\-]{20,80}", ticket):
            raise ValueError("a ticket and the other box's address are needed")
        if not rec or rec.get("machine") == self.machine:
            raise ValueError("no such copy on another box")
        sid, rid = uuid.uuid4().hex[:20], sent_id(copy_id, self.machine)
        with self.lock:
            old = self.store.get(f"{cp.COLL}/{rid}") or {}
            if old.get("sendId") in self.taking and self.taking[old["sendId"]].is_alive():
                raise ValueError("that copy is being sent to this box now")
            path = self._place(rec)
            row = {"id": rid, "sentOf": copy_id, "sendId": sid, "planId": rec["planId"], "stepId": rec.get("stepId") or "start", "run": rec.get("run"),
                   "machine": self.machine, "from": rec.get("machine"), "path": path, "state": "sending", "createdAt": now_iso(),
                   "folders": [], "got": 0, "error": None, **({"fork": True} if rec.get("fork") else {})}
            self.store.put_many({f"{cp.COLL}/{rid}": row})
            t = threading.Thread(target=self._take, args=(row, rec, url, ticket, old), daemon=True)
            self.taking[sid] = t
        t.start()
        return {"sendId": sid}

    def _place(self, rec: dict) -> str:
        base = cp.copies_dir()
        if not base:
            raise ValueError("COPIES_DIR is not set in this machine's .env (a full path, where the copies are kept)")
        plan = self.store.get(f"plans/{rec['planId']}") or {}
        safe = re.sub(r"[^A-Za-z0-9_-]", "-", str(rec.get("stepId") or "start"))[:20]
        path, n = os.path.join(base, self.copies.work_type(plan), rec["planId"][:8], f"sent-{safe}-run{rec.get('run')}"), 2
        first = path
        while os.path.exists(path):
            path, n = f"{first}-{n}", n + 1
        return path

    def _get(self, url: str, timeout: float):
        return urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": AGENT, "X-Box": self.machine}), timeout=timeout)

    def _take(self, row: dict, rec: dict, url: str, ticket: str, old: dict) -> None:
        t0, path, key = time.time(), row["path"], f"{cp.COLL}/{row['id']}"
        try:
            got = self._read_list(f"{url}/copy/{ticket}/list")
            fields = self._fill(row, got, f"{url}/copy/{ticket}/data")
            self._data_files(got["data"])
            done = {**row, **fields, "state": "ready", "seconds": round(time.time() - t0, 2), "readyAt": now_iso()}
            self.store.put_many({key: done})
        except Exception as e:  # noqa: BLE001: the send failed; nothing is left and nothing starts
            try:
                with self._get(f"{url}/copy/{ticket}/end", 10):
                    pass
            except Exception:  # noqa: BLE001: the other box is off, or the ticket is dead already
                pass
            why = e.reason if isinstance(e, urllib.error.URLError) and not isinstance(e, urllib.error.HTTPError) else e
            try:
                if os.path.isdir(path):
                    cp.rmtree(path)
            except OSError as x:
                why = f"{why}; what came was not removed: {x}"
            self.store.update(key, {"state": "failed", "error": redact(str(why), 400).replace(ticket, "<ticket>")})
            return
        if old.get("path") and old["path"] != path and os.path.isdir(old["path"]) and cp.under(old["path"], cp.copies_dir()):
            try:  # the copy an earlier send of the same result left here
                if not self.copies.busy({**old, "id": row["id"]}):
                    cp.rmtree(old["path"])
            except OSError:
                pass  # in use: it is listed when the plan closes

    def _read_list(self, url: str) -> dict:
        end = time.time() + LIST_SECONDS
        while time.time() < end:
            try:
                with self._get(url, IDLE_SECONDS) as r:
                    got = json.load(r)
            except urllib.error.HTTPError as e:
                raise SendError("the box that has the copy refused: no such ticket, used or too old" if e.code in (401, 403, 404)
                                else f"the box that has the copy answered {e.code}") from None
            if got.get("error"):
                raise SendError(got["error"])
            if not got.get("wait"):
                return got
            time.sleep(0.5)
        raise SendError("the list of its files did not come in time")

    def _fill(self, row: dict, got: dict, url: str) -> dict:
        path, files = row["path"], got["files"]
        if got["copy"].get("id") != row["sentOf"]:
            raise SendError("another copy was sent")
        for x in [*(f["rel"] for f in files), *(f["at"] for f in got["folders"] if f["at"] != "."), *([got["cwd"]] if got["cwd"] != "." else [])]:
            if unsafe(x):
                raise SendError(f"a path that leaves the copy's folder: {x[:80]}")
        if digest(files) != got["digest"] or len({os.path.normcase(f["rel"]) for f in files}) != len(files):
            raise SendError("the list of its files does not add up")
        total = sum(f["size"] for f in files)
        os.makedirs(cp.lp(path))
        free = shutil.disk_usage(path).free
        if free - total < cp.FREE_LEFT:
            raise SendError(f"the copy is {cp.size(total)} and {path[:2]} has {cp.size(free)} free; {cp.size(cp.FREE_LEFT)} must stay free")
        self.store.update(f"{cp.COLL}/{row['id']}", {"total": total, "files": len(files)})
        for d in sorted({os.path.dirname(os.path.join(path, f["rel"])) for f in files} | {os.path.join(path, f["at"]) for f in got["folders"]}):
            os.makedirs(cp.lp(d), exist_ok=True)
        came, told = 0, time.time()
        with self._get(url, IDLE_SECONDS) as r:
            for f in files:
                left = f["size"]
                with open(cp.lp(os.path.join(path, f["rel"])), "xb") as out:
                    while left:
                        b = r.read(min(CHUNK, left))
                        if not b:
                            raise SendError(f"the send was cut after {cp.size(came)} of {cp.size(total)}")
                        out.write(b)
                        left -= len(b)
                        came += len(b)
                        if time.time() - told > 2:
                            told = time.time()
                            self.store.update(f"{cp.COLL}/{row['id']}", {"got": came})
        for f in files:  # every file's hash, from this box's own disk
            p = cp.lp(os.path.join(path, f["rel"]))
            if cp.sha(p) != f["sha"]:
                raise SendError(f"{f['rel']} is not equal to the one sent")
            if f.get("x"):
                os.chmod(p, os.stat(p).st_mode | stat.S_IXUSR)
            os.utime(p, (f["mtime"], f["mtime"]))
        c = got["copy"]
        return {"folders": [{**{k: f.get(k) for k in ("real", "git", "branch", "files", "bytes")}, "copy": os.path.normpath(os.path.join(path, f["at"])), "links": []}
                            for f in got["folders"]],
                "cwd": os.path.normpath(os.path.join(path, got["cwd"])), "live": c.get("live") or [], "start": c.get("start") or [],
                "files": len(files), "bytes": total, "total": total, "got": came, "hashes": got["digest"], "copiedAt": c.get("createdAt")}

    def _data_files(self, data: dict) -> None:
        """What the copy's line started from (copies.manifest), so a join and a put tell what the runs changed here too."""
        self.copies.data.mkdir(parents=True, exist_ok=True)
        for rid, kinds in data.items():
            for kind, v in kinds.items():
                f = self.copies._file(rid, kind)
                if kind in ("start", "line") and not f.is_file():
                    f.write_text(json.dumps(v), encoding="utf-8")

    # --- the move that waits for the sends
    def wait(self, pid: str, rid: str, nxt: str, sends: dict, seconds: float = 6 * 3600) -> None:
        """Every copy the run needs is on this box, by the sends of this press. Raises ValueError with why not."""
        for x in self.need(pid, rid, nxt):
            sid, key = str((sends or {}).get(x["id"]) or ""), f"{cp.COLL}/{sent_id(x['id'], self.machine)}"
            name = f"the copy of {x['stepId']} run {x['run']}"
            rec = self.store.get(key) or {}
            if not sid or rec.get("sendId") != sid:
                raise ValueError(f"{name} is on box {x['machine']} and was not sent here: press Continue again")
            t = self.taking.get(sid)
            if t is not None:
                t.join(seconds)
            rec = self.store.get(key) or {}
            if rec.get("sendId") != sid or rec.get("state") != "ready" or not os.path.isdir(rec.get("path") or ""):
                raise ValueError(f"{name} was not sent, nothing was chosen and no run started: {rec.get('error') or 'the send did not end'}")

    def recover(self) -> list[str]:
        """On start: a send the last end of the bridge cut half way."""
        out = []
        for rec in self.store.where(cp.COLL, "machine", self.machine):
            if rec.get("state") != "sending" or not rec.get("sentOf"):
                continue
            path, base = str(rec.get("path") or ""), cp.copies_dir()
            try:
                if base and path and cp.under(path, base) and cp.norm(path) != cp.norm(base) and os.path.isdir(path):
                    cp.rmtree(path)
            except OSError:
                pass
            self.store.update(f"{cp.COLL}/{rec['id']}", {"state": "failed", "error": "the bridge restarted during the send"})
            out.append(f"{rec['id']}: its send was cut by a bridge restart")
        return out
