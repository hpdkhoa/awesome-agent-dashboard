"""A live file (the feedback log) for a run on another box (plan 765e20f1 s9; the owner, 2026-11-30: "Always the real log.";
2026-12-01: "Box A writes it."). The real file is on the box that has the plan's real folders. A run on another box asks that
box's bridge, through the plan's database: it adds the run's lines to the end of the real file, or gives the file to read.

liveWrites/<id>: {id, planId, copyId, file, add, machine (the box that has the real folders), by (the run's box), state new |
writing | done | failed | gone, error, path, text (the file after, when it was asked to read), at}. The session's tool deletes it once read.
"""
from __future__ import annotations

import os
import time
import uuid

from . import copies as cp
from . import results
from .inbox import now_iso
from .redact import redact

COLL = "liveWrites"
LOOK_EVERY = 3.0  # seconds between two looks for requests
READ_MAX = 400_000  # bytes of a file given to read: its end


class LiveFiles:
    def __init__(self, copies):
        self.copies, self.store, self.machine = copies, copies.store, copies.machine
        self.next_look = time.time() + LOOK_EVERY

    def scan(self) -> list[str]:
        if time.time() < self.next_look:
            return []
        self.next_look = time.time() + LOOK_EVERY
        return self.step()

    def paths(self, pid: str) -> list[str]:
        """The plan's live files on this box, full paths."""
        pf = self.store.get(f"{cp.FOLDERS}/{pid}") or {}
        out = []
        for f in cp.named(pf):
            if os.path.isdir(f):
                out += [os.path.normpath(os.path.join(f, x)) for x in self.copies._live_paths(f, cp.text_lines(pf.get("live")))]
        return [p for p in dict.fromkeys(out) if os.path.isfile(cp.lp(p)) and not cp.is_link(p)]

    def find(self, pid: str, want: str) -> str:
        w = want.strip().strip("`\"'")
        all_ = self.paths(pid)
        same = lambda p: os.path.normcase(os.path.normpath(p))  # noqa: E731
        got = [p for p in all_ if same(p) == same(w)] or [p for p in all_ if same(p).endswith(os.sep + same(w))]
        if len(got) != 1:
            raise ValueError(("no live file of this plan is " if not got else "more than one live file is ") + f"{w or 'that'}: "
                             + (", ".join(got or all_) or "the plan has none on this box"))
        return got[0]

    def step(self) -> list[str]:
        out = []
        for d in self.store.where(COLL, "machine", self.machine):
            # taken once, and not after the run gave up waiting (drop)
            if d.get("state") != "new" or not results._change(self.store, f"{COLL}/{d['id']}", lambda x: {**x, "state": "writing"} if x and x.get("state") == "new" else None):
                continue
            try:
                fields = {"state": "done", **self._do(d)}
            except (ValueError, OSError) as e:
                fields = {"state": "failed", "error": redact(str(e), 400)}
            self.store.update(f"{COLL}/{d['id']}", fields)
            out.append(f"{d['id']}: live file for a run on {d.get('by')}, {fields['state']}")
        return out

    def _do(self, d: dict) -> dict:
        rec = self.store.get(f"{cp.COLL}/{d.get('copyId')}") or {}
        if rec.get("planId") != d.get("planId") or rec.get("machine") != d.get("by") or rec.get("home") != self.machine:
            raise ValueError("no run of another box works in that copy")
        p, add = self.find(str(d["planId"]), str(d.get("file") or "")), str(d.get("add") or "")
        if add.strip():
            with open(cp.lp(p), "rb+") as f:
                f.seek(0, os.SEEK_END)
                nl = b"\n"
                if f.tell():
                    f.seek(-1, os.SEEK_END)
                    nl = b"" if f.read(1) == b"\n" else b"\n"
                else:
                    nl = b""
                f.seek(0, os.SEEK_END)
                f.write(nl + add.replace("\r\n", "\n").rstrip("\n").encode("utf-8") + b"\n")
            return {"path": p, "added": True}
        with open(cp.lp(p), "rb") as f:
            size = f.seek(0, os.SEEK_END)
            f.seek(max(0, size - READ_MAX))
            return {"path": p, "size": size, "text": f.read().decode("utf-8", "replace")}


def ask(store, machine: str, cwd: str, file: str, add: str) -> str:
    """The run's request; returns its id. Raises ValueError when this session is not in a copy of another box's folders."""
    rec = next((r for r in store.where(cp.COLL, "machine", machine) if r.get("home") and r.get("path") and cp.under(cwd, r["path"])), None)
    if rec is None:
        raise ValueError("This run is on the box that has the real folders: use the live file at its real path.")
    i = uuid.uuid4().hex[:20]
    store.put_many({f"{COLL}/{i}": {"id": i, "planId": rec["planId"], "copyId": rec["id"], "file": file, "add": add, "machine": rec["home"],
                                    "by": machine, "state": "new", "at": now_iso()}})
    return i


def take(store, i: str) -> str | None:
    """What became of it; None while the other box has not answered."""
    d = store.get(f"{COLL}/{i}") or {}
    if d.get("state") not in ("done", "failed"):
        return None
    store.delete(f"{COLL}/{i}")
    if d["state"] == "failed":
        return f"Not written: {d.get('error')}"
    return f"Added to {d['path']} on box {d['machine']}." if d.get("added") else f"{d['path']} on box {d['machine']}, {d['size']} bytes:\n{d['text']}"


def drop(store, i: str) -> str:
    """No answer in time: the request goes, so it is not written later."""
    d = store.get(f"{COLL}/{i}") or {}
    gone = results._change(store, f"{COLL}/{i}", lambda x: {**x, "state": "gone"} if x and x.get("state") == "new" else None)
    if not gone:
        return take(store, i) or f"Box {d.get('machine')} took it but has not said it is done: read the file before adding the lines again."
    store.delete(f"{COLL}/{i}")
    return f"Not written: box {d.get('machine')} did not answer; its bridge may be off. Nothing was added. Put the lines in your report."
