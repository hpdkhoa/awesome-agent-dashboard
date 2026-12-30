"""The data API: the page and other machines read and write the local database through the bridge (the owner's words,
2026-11-13: "use the bridge to read and write to that DB"). POST /data on the file viewer (files.py), the owner's
sign-in checked there. One JSON body per call:

  {"op": "get", "path"}                                   -> {"doc": {...} | null}
  "pick": ["field", "a.b", ...] on a get or a find         -> each record holds only the named fields (a slim answer)
        a name that crosses a list takes the field from every item: "parts.steps.title" gives parts.steps[i].title.
        The owner, 2026-12-24: "Fix all" on "The answer still carries whole plan versions (142 KB sent, about 10 KB
        needed) ... a slim answer from the bridge". At most PICK_MAX names; a call without pick is answered whole.
  {"op": "find", "coll", "filters": [[field, op, value]], "order", "desc", "limit", "after"} -> {"docs": [{"id", "data"}]}
  {"op": "set", "path", "data", "merge"}                  -> {"ok": true}
  {"op": "update", "path", "fields"}                      -> {"ok": bool}   (false: no such document)
  {"op": "delete", "path"}                                -> {"ok": true}
  {"op": "batch", "writes": [set | update | delete]}      -> {"ok": true}
  {"op": "count", "coll"}                                 -> {"count": n}
  {"op": "count", "project"}                              -> {"count": n, "by": {collection: n} | null}
        every record of a project by its project key (lookup.py, the view project_records); by null: no lookup here
  {"op": "seq", "coll"}                                   -> {"seq": n}
  {"op": "swap", "path", "old", "data"}                   -> {"ok": bool}   writes only when the document is still `old`
  {"op": "bump", "key": "run:...", "least"}               -> {"n": n}       the next run number of a step (results.py)
  {"op": "changes", "since", "wait"}                      -> {"seq": n, "changes": [{"path", "coll", "op"}]}
        waits up to `wait` seconds (25 at most) for a change after `since`: the page's live updates, one open call.
  {"op": "many", "calls": [...]}                          -> {"results": [...]}   several reads in one round trip (projectStatus too: the Total report)
  {"op": "projectStatus", "project": id}                  -> {"status": {...}}    a project's report panel (projects.status)
  {"op": "env_keys"}                                      -> {"keys": [{"name", "group", "kind", "secret", "risky", "when",
                                                               "hint", "set", "last4" (secret) | "value" (plain)}]}
  {"op": "env_set", "name", "value", "confirm"}           -> {"ok": true, "name", "last4" | "value", "backup"}

env_keys and env_set (plan c5cb9485 s10, the owner's words, 2026-11-14: "another step to create config node that do
configuration inside the avatar so I can add the keys to bridge to add to its .env"): the Config node reads the
allow-listed key names with their values masked (the last 4 only) and writes one key into this bridge's .env. The old
.env is copied to the bridge's own folder first (data_dir()/env-backups). A key never touches the database, so it never
reaches Firestore, the mirror or a run record; no log line holds it. The search reads the .env on each call, so a new
key works with no restart.

s11 (the owner's words, 2026-11-16: "the config need to send more keys (example as the gemini model and everything can
config in .env) so that user can put up the configuration via avatar"; pick "All keys, risky ones confirm"): ENV_SPEC
lists every .env key the bridge reads, each with its group, its value check and when it takes effect. A secret is shown
as its last 4 only; a plain value in full. WORK_ROOTS, SITE_ORIGINS and OWNER_EMAIL are written only with "confirm":
true (the avatar's second CONFIRM, which shows the old value; the old value also stays in the .env backup).
Since 2026-12-15 (the owner's "có" to "Đăng nhập lại mới được đổi các khoá ACCESS") a risky key also needs a fresh
sign-in: the token's auth_time within FRESH_SECONDS. The CONFIRM flag alone is only a flag the page sends; a stolen
token is older than that, so it can no longer widen WORK_ROOTS or change OWNER_EMAIL.

The trash (the owner, 2026-12-15: "Xoá mềm có thùng rác 7 ngày cho các bảng moneyEntries, plans, records, inbox":
"có option xóa vĩnh viễn"):
  {"op": "delete", "path"} on a TRASH_COLLS document  -> moved to trash/<id> for TRASH_DAYS, never deleted at once
  {"op": "delete", "path", "forever": true}           -> deleted for good, as before
  {"op": "trash", "paths", "id", "label"}             -> the documents go to one trash entry together (a record with
                                                         its linked records), then leave their collections
  {"op": "restore", "id"}                             -> every document of the entry back where it was
  {"op": "purge", "id"}                               -> the entry deleted for good; a plan's .plan_data folder too
An entry older than TRASH_DAYS is purged the same way (sweep, at most once per SWEEP_SECONDS, on any data call).
"""

from __future__ import annotations

import time
import uuid

import re
import shutil
from datetime import datetime
from pathlib import Path

from .localdb import MISSING

MAX_WAIT = 25.0
MAX_LIMIT = 500
PICK_MAX = 24  # field names in one pick
_FIELD = re.compile(r"[A-Za-z0-9_]{1,60}(?:\.[A-Za-z0-9_]{1,60}){0,5}")
# the money collections stay on Firestore (the owner's pick 2b); the page never asks the bridge for them
READS = {"get", "find", "count", "seq", "changes"}
# s11: one value check per kind, each a full match; no kind lets a line break, a quote or a # through
_HOST = r"[A-Za-z0-9.\-]{1,200}(?::\d{1,5})?"
_ROOT = r"[^;=\r\n\"'#]{1,300}=[^;=\r\n\"'#]{1,300}"
_HOSTS = r"[A-Za-z0-9 _\-]{1,40}=" + _HOST
ENV_KINDS = {
    "secret": (re.compile(r"[A-Za-z0-9_\-.]{8,200}"), "one token of 8 to 200 letters, digits, - _ or ."),
    "model": (re.compile(r"[A-Za-z0-9][A-Za-z0-9_\-.:/]{1,99}"), "a model name: letters, digits, - _ . : /"),
    "url": (re.compile(r"https?://" + _HOST + r"(?:/[A-Za-z0-9._~\-/]*)?"), "a URL: http(s)://host[:port][/path]"),
    "int": (re.compile(r"[1-9]\d{0,6}"), "a whole number, 1 to 9999999"),
    "port": (re.compile(r"[1-9]\d{0,4}"), "a port, 1 to 65535"),
    "duration": (re.compile(r"-1|0|\d{1,6}(?:ms|s|m|h)"), "a time like 10m, 30s, 2h, 0 or -1"),
    "hosts": (re.compile(_HOSTS + r"(?:;" + _HOSTS + r")*"), "name=host[:port], ; between them"),
    "name": (re.compile(r"[A-Za-z0-9][A-Za-z0-9 _.\-]{0,59}"), "a name: letters, digits, space, _ . -"),
    "roots": (re.compile(_ROOT + r"(?:;" + _ROOT + r")*"), "name=folder, ; between them"),
    "origins": (re.compile(r"https?://" + _HOST + r"(?:;https?://" + _HOST + r")*"), "https://site[:port], ; between them"),
    "email": (re.compile(r"[A-Za-z0-9._%+\-]{1,64}@[A-Za-z0-9.\-]{1,190}\.[A-Za-z]{2,24}"), "an email address"),
    "id": (re.compile(r"[A-Za-z0-9_\-.:]{1,200}"), "letters, digits, - _ . :"),
}
# name -> (group, kind, risky, when); when: "now" (read on each use), "restart" (read when the bridge starts),
# "rebuild" (the page reads it when it is built)
ENV_SPEC = {
    "GEMINI_API_KEY": ("SEARCH", "secret", False, "now"),
    "GEMINI_MODEL": ("SEARCH", "model", False, "now"),
    "OLLAMA_URL": ("LOCAL MODEL", "url", False, "now"),
    "LOCAL_NUM_CTX": ("LOCAL MODEL", "int", False, "now"),
    "LOCAL_KEEP_ALIVE": ("LOCAL MODEL", "duration", False, "now"),
    "FILES_URL": ("FILES + STATUS", "url", False, "restart"),
    "FILES_PORT": ("FILES + STATUS", "port", False, "restart"),
    "STATUS_HOSTS": ("FILES + STATUS", "hosts", False, "restart"),
    "STATUS_PORT": ("FILES + STATUS", "port", False, "restart"),
    "PLAY_PORT": ("FILES + STATUS", "port", False, "restart"),
    "MACHINE_NAME": ("ACCESS", "name", False, "restart"),
    "WORK_ROOTS": ("ACCESS", "roots", True, "restart"),
    "SITE_ORIGINS": ("ACCESS", "origins", True, "restart"),
    "OWNER_EMAIL": ("ACCESS", "email", True, "restart"),
    "FIREBASE_PROJECT_ID": ("FIREBASE", "id", False, "rebuild"),
    "VITE_FIREBASE_API_KEY": ("FIREBASE", "secret", False, "rebuild"),
    "VITE_FIREBASE_AUTH_DOMAIN": ("FIREBASE", "id", False, "rebuild"),
    "VITE_FIREBASE_PROJECT_ID": ("FIREBASE", "id", False, "rebuild"),
    "VITE_FIREBASE_APP_ID": ("FIREBASE", "id", False, "rebuild"),
}
ENV_KEYS = tuple(ENV_SPEC)  # the keys the Config node may set (s10, s11); anything else is refused
BACKUPS = 20  # the newest .env copies kept
FRESH_SECONDS = 300  # a risky key is written only within 5 minutes of a real Google sign-in (auth_time)
TRASH_COLLS = ("moneyEntries", "plans", "records", "inbox")  # the owner's list, 2026-12-15
TRASH_DAYS = 7
SWEEP_SECONDS = 3600
TRASH_MAX = 400  # documents in one trash call, like a batch
_GID = re.compile(r"[A-Za-z0-9]{1,40}")


def _iso(t: float) -> str:
    return datetime.fromtimestamp(t).astimezone().isoformat(timespec="seconds")


class DataApi:
    def __init__(self, store, sleep=time.sleep, clock=time.time, env_path: Path | None = None, backup_dir: Path | None = None):
        self.store, self.sleep, self.clock = store, sleep, clock
        self.env_path, self.backup_dir = env_path, backup_dir
        self._swept = float("-inf")

    def _env(self) -> Path:
        from .config import REPO
        return self.env_path or REPO / ".env"

    def env_keys(self) -> dict:
        from .config import read_env
        env = read_env(self._env()) if self._env().exists() else {}
        out = []
        for k, (group, kind, risky, when) in ENV_SPEC.items():
            v = env.get(k) or ""
            row = {"name": k, "group": group, "kind": kind, "secret": kind == "secret", "risky": risky, "when": when,
                   "hint": ENV_KINDS[kind][1], "set": bool(v)}
            row.update({"last4": v[-4:]} if kind == "secret" else {"value": v})
            out.append(row)
        return {"keys": out}

    def env_set(self, body: dict, fresh: bool = False) -> dict:
        from .config import data_dir, save_env_line
        name, value = str(body.get("name") or ""), str(body.get("value") or "").strip()
        if name not in ENV_SPEC:
            raise ValueError(f"{name or 'that name'} is not a key the Config node can set")
        _, kind, risky, _ = ENV_SPEC[name]
        rx, hint = ENV_KINDS[kind]
        if not rx.fullmatch(value) or (kind == "port" and int(value) > 65535):
            raise ValueError(f"{name}: {hint}")
        if risky and body.get("confirm") is not True:
            raise ValueError(f"{name} is written only after the second CONFIRM")
        if risky and not fresh:
            raise ValueError(f"{name} needs a fresh sign-in: SIGN OUT, SIGN IN WITH GOOGLE, then CONFIRM again within "
                             f"{FRESH_SECONDS // 60} minutes")
        path = self._env()
        backup = ""
        if path.exists():
            folder = self.backup_dir or data_dir() / "env-backups"
            folder.mkdir(parents=True, exist_ok=True)
            dst = folder / f".env.{datetime.now().strftime('%Y%m%d-%H%M%S-%f')}"
            shutil.copy2(path, dst)
            backup = dst.name
            for old in sorted(folder.glob(".env.*"))[:-BACKUPS]:
                old.unlink(missing_ok=True)
        save_env_line(name, value, path)
        shown = {"last4": value[-4:]} if kind == "secret" else {"value": value}
        return {"ok": True, "name": name, **shown, "backup": backup}

    # the trash --------------------------------------------------------------------------------------------------
    def trash(self, paths: list[str], gid: str = "", label: str = "") -> dict:
        """The documents of paths go to one entry trash/<gid> (one already there takes them too: a delete sent in
        several calls), then leave their collections."""
        gid = gid or uuid.uuid4().hex[:20]
        if not _GID.fullmatch(gid):
            raise ValueError("a trash id is letters and digits")
        s, now = self.store, self.clock()
        docs = {}
        for p in paths[:TRASH_MAX]:
            p = _path({"path": p})
            if p.startswith("trash/"):
                raise ValueError("a trash entry is deleted with purge")
            d = s.get(p)
            if d is not None:
                docs[p] = d
        if not docs:
            return {"ok": True, "id": "", "count": 0}
        old = s.get(f"trash/{gid}") or {}
        allp = {**(old.get("docs") or {}), **docs}
        s.put_many({f"trash/{gid}": {
            "id": gid, "label": str(label or old.get("label") or next(iter(docs)))[:160], "paths": sorted(allp),
            "count": len(allp), "docs": allp, "deletedAt": old.get("deletedAt") or _iso(now),
            "untilTs": old.get("untilTs") or now + TRASH_DAYS * 86400,
            "until": old.get("until") or _iso(now + TRASH_DAYS * 86400)}})
        for p in docs:
            s.delete(p)
        return {"ok": True, "id": gid, "count": len(docs)}

    def restore(self, gid: str) -> dict:
        e = self.store.get(f"trash/{gid}") if _GID.fullmatch(gid or "") else None
        if not e:
            return {"ok": False, "paths": []}
        docs = e.get("docs") or {}
        if docs:
            self.store.put_many(docs)
            # a bridge-written record (a session) went on meta/deleted with its delete: back, it is synced again
            gone = self.store.get("meta/deleted") or {}
            paths = gone.get("paths") or {}
            if any(p in paths for p in docs):
                self.store.put_many({"meta/deleted": {**gone, "paths": {k: v for k, v in paths.items() if k not in docs}}})
        self.store.delete(f"trash/{gid}")
        return {"ok": True, "paths": sorted(docs)}

    def purge(self, gid: str) -> dict:
        """Deleted for good. A plan in the entry takes its own .plan_data/<plan id>/ folder with it, through the same
        delete_plan_files command a delete used to send (runs.py refuses it while the plan's record exists)."""
        e = self.store.get(f"trash/{gid}") if _GID.fullmatch(gid or "") else None
        if not e:
            return {"ok": False}
        cmds = {}
        for p, d in (e.get("docs") or {}).items():
            if p.startswith("plans/") and d.get("machine") and d.get("cwd"):
                cid = uuid.uuid4().hex[:20]
                cmds[f"commands/{cid}"] = {"id": cid, "action": "delete_plan_files", "machine": d["machine"], "cwd": d["cwd"],
                                           "plan": p.split("/", 1)[1], "status": "new", "createdAt": _iso(self.clock())}
        self.store.delete(f"trash/{gid}")
        if cmds:
            self.store.put_many(cmds)
        return {"ok": True, "folders": len(cmds)}

    def sweep(self) -> int:
        """Entries past TRASH_DAYS are purged; at most once per SWEEP_SECONDS."""
        now = self.clock()
        if now - self._swept < SWEEP_SECONDS:
            return 0
        self._swept = now
        n = 0
        for e in self.store.find("trash", [], "", True, 0, MISSING, with_id=True):
            if float(e.get("untilTs") or 0) <= now:
                n += bool(self.purge(e["__id"]).get("ok"))
        return n

    def answer(self, body: dict, fresh: bool = False) -> dict:
        op = body.get("op")
        s = self.store
        try:
            self.sweep()
        except Exception:  # the sweep never blocks a call; it runs again on the next one
            self._swept = self.clock() - SWEEP_SECONDS + 60
        if op == "get":
            picks = _picks(body)
            # a pick that the record's display row holds is answered from it: the whole record is not opened (lookup.py)
            if picks and getattr(s, "can_show", None) and s.can_show(_path(body).split("/")[0], body["pick"]):
                ok, row = s.shown(_path(body))
                if ok:
                    return {"doc": picked(row, picks)}
            return {"doc": picked(s.get(_path(body)), picks)}
        if op == "find":
            filters = [(str(f[0]), str(f[1]), f[2]) for f in body.get("filters") or [] if isinstance(f, (list, tuple)) and len(f) == 3]
            limit = min(int(body.get("limit") or MAX_LIMIT), MAX_LIMIT)
            after = body["after"] if "after" in body else MISSING
            picks = _picks(body)
            order = str(body.get("order") or "")
            show = bool(picks) and bool(getattr(s, "can_show", None)) and s.can_show(
                _coll(body), [*body["pick"], *[f[0] for f in filters if f[0] != "@project"], *([order] if order else [])])
            rows = s.find(_coll(body), filters, order, bool(body.get("desc", True)), limit, after, with_id=True, **({"show": True} if show else {}))
            return {"docs": [{"id": r["__id"], "data": picked({k: v for k, v in r.items() if k != "__id"}, picks)} for r in rows]}
        if op == "count":
            if "project" in body:  # everything of one project, by collection (the Projects page)
                by = s.project_counts(str(body.get("project") or "")) if getattr(s, "project_counts", None) else None
                return {"count": sum((by or {}).values()), "by": by}
            return {"count": s.count(_coll(body))}
        if op == "swap":
            if not isinstance(body.get("data"), dict):
                raise ValueError("swap needs data")
            return {"ok": bool(self.store.swap(_path(body), body.get("old"), body["data"]))}
        if op == "bump":
            key = str(body.get("key") or "")
            if not key.startswith("run:"):
                raise ValueError("bump counts a step's runs only")
            return {"n": self.store.bump(key, int(body.get("least") or 0))}
        if op == "projectStatus":   # the project report panel's live part (projects.status), a read
            from . import projects
            return {"status": projects.status(s, str(body.get("project") or ""))}
        if op == "seq":
            return {"seq": s.seq(str(body.get("coll") or ""))}
        if op == "changes":
            since = int(body.get("since") or 0)
            end = self.clock() + max(0.0, min(float(body.get("wait") or 0), MAX_WAIT))
            while True:
                last, changed = s.changes(since)
                if changed or last < since or self.clock() >= end:
                    # last < since: the database was replaced (an import): the page starts over from the new number
                    return {"seq": last if last >= since else s.seq(), "changes": changed, "reset": last < since}
                self.sleep(0.5)
        if op == "env_keys":
            return self.env_keys()
        if op == "env_set":
            return self.env_set(body, fresh)
        if op == "trash":
            paths = body.get("paths")
            if not isinstance(paths, list):
                raise ValueError("trash needs paths")
            return self.trash([str(p) for p in paths], str(body.get("id") or ""), str(body.get("label") or ""))
        if op == "restore":
            return self.restore(str(body.get("id") or ""))
        if op == "purge":
            return self.purge(str(body.get("id") or ""))
        if op == "many":
            # projectStatus rides along too: the Total report reads every project's status in one round trip (the owner,
            # 2026-12-31: "this page can select plan/project report details as change channel in the machine screen");
            # a project that fails answers {"error": ...} in its own place, the others still come back
            calls = [c for c in body.get("calls") or [] if isinstance(c, dict)
                     and (c.get("op") in READS or c.get("op") == "projectStatus") and c.get("op") != "changes"][:40]
            out = []
            for c in calls:
                if c.get("op") != "projectStatus":
                    out.append(self.answer(c))
                    continue
                try:
                    out.append(self.answer(c))
                except ValueError as e:
                    out.append({"error": str(e)})
            return {"results": out}
        if op == "batch":
            writes = [w for w in (body.get("writes") or [])[:400] if isinstance(w, dict) and w.get("op") in ("set", "update", "delete")]
            # the batch's deletes of trash documents go to one entry together; a delete with a trash id (a record's
            # linked records, links.ts) goes there whatever its collection, so a restore brings the whole record back
            kept = [w for w in writes if w["op"] == "delete" and w.get("forever") is not True
                    and (_in_trash(_path(w)) or w.get("trash"))]
            if kept:
                self.trash([_path(w) for w in kept], str(body.get("trash") or next((w["trash"] for w in kept if w.get("trash")), "")),
                           str(next((w["label"] for w in kept if w.get("label")), "")))
            for w in writes:
                if not any(w is k for k in kept):
                    self.answer(w)
            return {"ok": True}
        if op == "set":
            data = body.get("data")
            if not isinstance(data, dict):
                raise ValueError("set needs data")
            if body.get("merge"):
                s.merge(_path(body), data)
            else:
                s.put_many({_path(body): data})
            return {"ok": True}
        if op == "update":
            fields = body.get("fields")
            if not isinstance(fields, dict):
                raise ValueError("update needs fields")
            return {"ok": bool(s.update(_path(body), fields))}
        if op == "delete":
            p = _path(body)
            if body.get("forever") is not True and (_in_trash(p) or body.get("trash")):
                return {**self.trash([p], str(body.get("trash") or ""), str(body.get("label") or "")), "ok": True}
            s.delete(p)
            return {"ok": True}
        raise ValueError("unknown op")


def _picks(body: dict) -> list[list[str]] | None:
    """The field names of a call's pick, each split at its dots; None: no pick, the whole record is answered."""
    names = body.get("pick")
    if names is None:
        return None
    if not isinstance(names, list) or not names or len(names) > PICK_MAX or not all(isinstance(n, str) and _FIELD.fullmatch(n) for n in names):
        raise ValueError(f"pick is 1 to {PICK_MAX} field names of letters, digits and _, joined by dots")
    return [n.split(".") for n in names]


def _take(src, parts: list[str], dst: dict) -> None:
    key = parts[0]
    if not isinstance(src, dict) or key not in src:
        return
    v = src[key]
    if len(parts) == 1:
        dst[key] = v
    elif isinstance(v, dict):
        got = dst.setdefault(key, {})
        if isinstance(got, dict):
            _take(v, parts[1:], got)
    elif isinstance(v, list):
        got = dst.setdefault(key, [{} for _ in v])  # one slot per item, so the items keep their order and count
        if isinstance(got, list) and len(got) == len(v):
            for item, slot in zip(v, got):
                if isinstance(slot, dict):
                    _take(item, parts[1:], slot)


def picked(doc: dict | None, picks: list[list[str]] | None):
    """The record with only the picked fields; whole when there is no pick. A field the record lacks is left out."""
    if doc is None or picks is None:
        return doc
    out: dict = {}
    for parts in picks:
        _take(doc, parts, out)
    return out


def _in_trash(path: str) -> bool:
    return path.split("/", 1)[0] in TRASH_COLLS


def _path(body: dict) -> str:
    p = str(body.get("path") or "")
    if p.count("/") != 1 or not all(p.split("/")):
        raise ValueError("a path is collection/id")
    return p


def _coll(body: dict) -> str:
    c = str(body.get("coll") or "")
    if not c or "/" in c:
        raise ValueError("a collection name is needed")
    return c
