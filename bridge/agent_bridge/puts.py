"""Put in real folder, and its Undo (plan 765e20f1 s3; the owner, 2026-11-30: "A button, only yours."; "You pick per file.";
"Keep the old files."). The only code that writes a run's files into a real folder, only by the owner's press on a result.

Two presses: the first (stage "look") lists what would be written and writes nothing; the second (stage "write") carries the
list's digest and the owner's picks, and writes only when the list is still the same. A press never goes to a session.

A file is written when it differs from the result's and the real one holds nothing but what this plan's own line knows: what
the result or one it grew from started with, or what an earlier put wrote. A real file that holds something else and that the
result's line changed too is a clash: the owner picks the run's or the real one. One the line did not change stays as it is.
Live files, links, .plan_data and git's own files are never written. Every file replaced or removed is kept in the copy's
folder (.replaced-<id>) until the copy is removed; Undo puts them back the same way, two presses and the same picks.

planPuts/<id>: {id, planId, resultId, kind put | undo, of (the put it undoes), state look | done | failed, files: [{real, rel, do
write | remove, clash, before, after, pick}], clashes, digest, kept, at, writtenAt, undoneBy, error, machine}. A look is
planPuts/<result>_look or <put>_undo: the newest look only.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import stat
import uuid

from . import copies as cp
from . import results
from .inbox import now_iso
from .redact import redact

COLL = "planPuts"
RUN, REAL = "run", "real"


class PutError(Exception):
    pass


def _at(folder: str, rel: str) -> str | None:
    """The hash of a file on disk; None when it is not there; "link" for a link or anything that is not a file."""
    p = os.path.join(folder, rel)
    if not os.path.lexists(cp.lp(p)):
        return None
    if cp.linked(folder, rel) or not os.path.isfile(cp.lp(p)):
        return "link"
    return cp.sha(p)


def digest(files: list[dict]) -> str:
    return hashlib.sha256(json.dumps([[f["real"], f["rel"], f["do"], f["clash"], f["before"], f["after"]] for f in files]).encode()).hexdigest()


class Puts:
    def __init__(self, copies):
        self.copies, self.store, self.machine = copies, copies.store, copies.machine

    def done_puts(self, pid: str) -> list[dict]:
        return sorted([p for p in self.store.where(COLL, "planId", pid) if p.get("state") == "done"], key=lambda p: p.get("writtenAt") or "")

    def _rec(self, rid: str) -> dict:
        rec = self.store.get(f"{cp.COLL}/{rid}")
        if not rec:
            raise PutError("this result has no copy")
        if rec.get("machine") != self.machine:
            raise PutError(f"its copy is on box {rec.get('machine')}")
        if rec.get("state") != "ready" or not os.path.isdir(rec.get("path") or ""):
            raise PutError("its copy was removed" if rec.get("state") == "removed" else "its copy is not there")
        if self.copies.manifest(rid) is None:
            raise PutError("its copy was made before the button: what the run changed is not known")
        if self.copies.busy(rec):
            raise PutError("a run works in its copy: wait for its end")
        return rec

    def plan_put(self, rid: str) -> list[dict]:
        """What a put of the result would do now; nothing is written."""
        rec = self._rec(rid)
        skip = str((self.store.get(f"{cp.FOLDERS}/{rec['planId']}") or {}).get("skip") or "")
        line = self.copies.line(rec)
        starts = [m for x in line if (m := self.copies.manifest(x["id"]))]
        roots = [m for x in line if not x.get("start") and (m := self.copies.manifest(x["id"]))]
        puts = [p for p in self.done_puts(rec["planId"])]
        out = []
        for f in rec["folders"]:
            real = f["real"]
            if not os.path.isdir(real):
                raise PutError(f"{real} is not there")
            now = cp.hashes(f["copy"], skip, rec["live"])
            known: dict[str, set] = {}
            for m in starts:
                for rel in {*m.get(real, {}), *now}:
                    known.setdefault(rel, set()).add(m.get(real, {}).get(rel))
            for p in puts:
                for x in p["files"]:
                    if x["real"] == real and x.get("wrote"):
                        known.setdefault(x["rel"], {m.get(real, {}).get(x["rel"]) for m in starts}).add(x["after"])
            for rel in sorted({*now, *known}):
                if rel.split("/")[0] in (cp.PLAN_DATA, ".git") or "/.git/" in f"/{rel}" or cp.is_live(real, rel, rec["live"]):
                    continue
                want = now.get(rel) or _at(f["copy"], rel)
                if want == "link":
                    continue
                have = _at(real, rel)
                if want == have:
                    continue
                untouched = all(m.get(real, {}).get(rel) == want for m in roots)
                clash = have == "link" or have not in known.get(rel, set())
                if clash and untouched:
                    continue  # changed only in the real folder: it stays
                out.append({"real": real, "rel": rel, "do": "write" if want else "remove", "clash": clash, "before": have,
                            "after": want, "src": os.path.join(f["copy"], rel) if want else ""})
        return out

    def plan_undo(self, put: dict) -> list[dict]:
        if put.get("state") != "done" or put.get("machine") != self.machine:
            raise PutError("that put was not written on this machine")
        if put.get("undoneBy"):
            raise PutError("that put was undone already")
        out = []
        for x in put["files"]:
            if not x.get("wrote"):
                continue
            src = os.path.join(put["kept"], str(x["n"])) if x["before"] else ""
            if src and (not os.path.isfile(src) or cp.sha(src) != x["before"]):
                raise PutError(f"the old {x['rel']} is not kept any more: the copy was removed")
            have = _at(x["real"], x["rel"])
            if have == x["before"]:
                continue
            out.append({"real": x["real"], "rel": x["rel"], "do": "write" if x["before"] else "remove", "clash": have != x["after"],
                        "before": have, "after": x["before"], "src": src})
        return out

    def look(self, rid: str, undo: str = "") -> dict:
        put = self.store.get(f"{COLL}/{undo}") if undo else None
        if undo and not put:
            raise PutError("no such put")
        rid = put["resultId"] if put else rid
        res = self.store.get(f"{results.COLL}/{rid}") or {}
        key = f"{undo}_undo" if undo else f"{rid}_look"
        row = {"id": key, "planId": res.get("planId") or (put or {}).get("planId"), "resultId": rid, "kind": "undo" if undo else "put",
               "of": undo or None, "machine": self.machine, "at": now_iso()}
        try:
            files = self.plan_undo(put) if put else self.plan_put(rid)
            row |= {"state": "look", "files": files, "clashes": sum(f["clash"] for f in files), "digest": digest(files), "error": None}
        except PutError as e:
            row |= {"state": "failed", "files": [], "clashes": 0, "digest": "", "error": str(e)}
        self.store.put_many({f"{COLL}/{key}": row})
        return row

    def write(self, rid: str, want: str, picks: dict, undo: str = "") -> dict:
        """The owner's second press. Raises PutError with why; nothing is written then."""
        row = self.look(rid, undo)
        key = row["id"]
        if row["state"] == "failed":
            raise PutError(row["error"])
        if row["digest"] != want:
            raise PutError("the files changed since the list: look at the new list and press again")
        if not row["files"]:
            raise PutError("nothing to write: the real folder holds this already")
        todo = []
        for n, f in enumerate(row["files"]):
            pick = picks.get(f"{f['real']}|{f['rel']}") if f["clash"] else RUN
            if pick not in (RUN, REAL):
                raise PutError(f"{f['rel']}: pick the run's or the real one")
            if f["clash"] and f["before"] == "link" and pick == RUN:
                raise PutError(f"{f['rel']} is a link or a folder in the real folder: only the real one can stay")
            todo.append({**f, "n": n, "pick": pick if f["clash"] else None, "wrote": pick == RUN})
        rec = self.store.get(f"{cp.COLL}/{row['resultId']}") or {}
        base = cp.copies_dir()
        if not base or not cp.under(rec.get("path") or "", base):
            raise PutError("its copy is not in the copies folder")
        pid = uuid.uuid4().hex[:12]
        kept = os.path.join(rec["path"], f".replaced-{pid}")
        os.makedirs(kept)
        doc = {**{k: v for k, v in row.items() if k not in ("error",)}, "id": pid, "state": "writing", "kept": kept, "writtenAt": now_iso(), "error": None}
        # kept first, all of them: a put that stops half way can be put back
        for f in todo:
            if f["wrote"] and f["before"]:
                shutil.copy2(cp.lp(os.path.join(f["real"], f["rel"])), os.path.join(kept, str(f["n"])))
                if cp.sha(os.path.join(kept, str(f["n"]))) != f["before"]:
                    cp.rmtree(kept)
                    raise PutError(f"{f['rel']} changed while it was kept: nothing was written")
        doc["files"] = [{k: v for k, v in f.items() if k != "src"} for f in todo]
        self.store.put_many({f"{COLL}/{pid}": doc})
        done = []
        try:
            for f in todo:
                if f["wrote"]:
                    self._one(f)
                    done.append(f)
        except Exception as e:  # noqa: BLE001: what was written goes back, then the reason is shown
            left = []
            for f in reversed(done):
                try:
                    self._back(f, kept)
                except OSError as e2:
                    left.append(f"{f['rel']}: {e2}")
            why = redact(f"not written: {e}" + (f"; not put back: {'; '.join(left)} (old files in {kept})" if left else "; all put back"), 600)
            self.store.update(f"{COLL}/{pid}", {"state": "failed", "error": why})
            raise PutError(why) from e
        self.store.update(f"{COLL}/{pid}", {"state": "done", "writtenAt": now_iso()})
        if undo:
            self.store.update(f"{COLL}/{undo}", {"undoneBy": pid})
        self.store.delete(f"{COLL}/{key}")
        return self.store.get(f"{COLL}/{pid}")

    @staticmethod
    def _one(f: dict) -> None:
        dest = os.path.join(f["real"], f["rel"])
        if cp.linked(f["real"], f["rel"].rsplit("/", 1)[0]) if "/" in f["rel"] else False:
            raise PutError(f"{f['rel']}: a folder on its way is a link")
        if f["do"] == "remove":
            os.chmod(cp.lp(dest), stat.S_IWRITE | stat.S_IREAD)
            os.unlink(cp.lp(dest))
            d = os.path.dirname(dest)  # a folder this left empty goes, never the real folder itself
            while cp.norm(d) != cp.norm(f["real"]) and cp.under(d, f["real"]) and not os.listdir(cp.lp(d)):
                os.rmdir(cp.lp(d))
                d = os.path.dirname(d)
            return
        os.makedirs(cp.lp(os.path.dirname(dest)), exist_ok=True)
        side = f"{dest}.put-{uuid.uuid4().hex[:8]}"
        try:
            shutil.copy2(cp.lp(f["src"]), cp.lp(side))
            if cp.sha(side) != f["after"]:
                raise PutError(f"{f['rel']} changed in the copy while it was written")
            if os.path.exists(cp.lp(dest)):
                os.chmod(cp.lp(dest), os.stat(cp.lp(dest)).st_mode | stat.S_IWRITE)
            os.replace(cp.lp(side), cp.lp(dest))
        finally:
            if os.path.exists(cp.lp(side)):
                os.unlink(cp.lp(side))

    @staticmethod
    def _back(f: dict, kept: str) -> None:
        dest = os.path.join(f["real"], f["rel"])
        if f["before"]:
            os.makedirs(cp.lp(os.path.dirname(dest)), exist_ok=True)
            shutil.copy2(os.path.join(kept, str(f["n"])), cp.lp(dest))
        elif os.path.exists(cp.lp(dest)):
            os.unlink(cp.lp(dest))

    def recover(self) -> list[str]:
        """At the bridge's start: a put its end cut half way is put back (the old files were kept first)."""
        log = []
        for p in self.store.where(COLL, "state", "writing"):
            if p.get("machine") != self.machine:
                continue
            left = []
            for f in p["files"]:
                have = _at(f["real"], f["rel"])
                if not f.get("wrote") or have == f["before"]:
                    continue
                if have != f["after"]:
                    left.append(f["rel"])
                    continue
                try:
                    self._back(f, p["kept"])
                except OSError as e:
                    left.append(f"{f['rel']}: {e}")
            why = "the bridge ended while it was written; " + (f"not put back: {'; '.join(left)} (old files in {p['kept']})" if left else "all put back")
            self.store.update(f"{COLL}/{p['id']}", {"state": "failed", "error": redact(why, 600)})
            log.append(f"put {p['id']}: {why}")
        return log

    def act(self, c: dict) -> str:
        """The page's command {action: "put", stage, resultId or undo, digest, picks}."""
        rid, undo = str(c.get("resultId") or ""), str(c.get("undo") or "")
        with self.copies.lock:  # one put at a time
            if c.get("stage") != "write":
                row = self.look(rid, undo)
                return f"look at {rid or undo}: " + (row["error"] or f"{len(row['files'])} files, {row['clashes']} clashes; nothing written")
            p = self.write(rid, str(c.get("digest") or ""), c.get("picks") or {}, undo)
        n = sum(1 for f in p["files"] if f["wrote"])
        return f"{p['kind']} {p['id']}: {n} files written by the owner's press, {len(p['files']) - n} left as they are"

    def by_button(self, pid: str, real: str, rel: str, now: str | None, since: str) -> bool:
        """A change of a real file that a put made while a run went (copies.py names the others)."""
        return any(x["real"] == real and x["rel"] == rel and x.get("wrote") and x["after"] == now
                   for p in self.store.where(COLL, "machine", self.machine) if p.get("state") == "done" and str(p.get("writtenAt")) >= since
                   for x in p["files"])
