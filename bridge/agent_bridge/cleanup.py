"""Temp clean-up (the owner, 2026-12-04: "current storage is a problem, add a tool to do the clean up storage in temp
files with manual trigger on dashboar so I can start it"; "I want dashboard tool will work on where the dashboard or
bridge config temp folder located, not single provide temp or os temp folder"; age "a and d": older than 24 h, with an
age box on the page; "Delete for good").

POST /cleanup on the file viewer's port, signed in as the owner, from the Bridge health panel:
  {"action": "state"}                               what it is doing now and the last scan and clean
  {"action": "scan", "hours": 24}                   list each top-level item of TEMP_DIR: size, newest change, kept or not
  {"action": "clean", "hours": 24, "confirm": true, "names": [...]}   delete the picked items for good

The folder is the bridge's TEMP_DIR (.env or environment), never the machine's own temp: not set, nothing is scanned.
An item is kept, and never deleted, when anything inside it changed within the age, or a running process works inside
it. Clean measures each picked item again just before it deletes it. Scan and clean run in a thread; the page asks
"state" until it is done. Every clean is written to cleanup.log in the data folder. Nothing is stored in Firestore.
"""

from __future__ import annotations

import os
import shutil
import stat
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

MIN_HOURS = 1  # an age box under 1 h would delete the scratch of work going on now
MAX_LIST = 500


def _iso(t: float) -> str:
    return datetime.fromtimestamp(t, timezone.utc).isoformat(timespec="seconds") if t else ""


def temp_root(repo: Path | None = None) -> str:
    """TEMP_DIR the way the bridge reads it at start (config.use_temp_dir): the environment over the repo's .env over
    the main checkout's .env. Empty when not set."""
    from .config import REPO, main_checkout, read_env

    repo = repo or REPO
    env = {**read_env(main_checkout(repo) / ".env"), **read_env(repo / ".env"), **os.environ}
    return (env.get("TEMP_DIR") or "").strip()


def refuse_root(root: str) -> str:
    """Why this folder can't be cleaned, or "" when it can: a full path to an existing folder, not a drive root, not the
    user folder or one above it."""
    if not root:
        return "TEMP_DIR is not set in the bridge .env: nothing is cleaned"
    if not os.path.isabs(root):
        return f"TEMP_DIR {root} is not a full path"
    p = Path(root).resolve()
    if not p.is_dir():
        return f"TEMP_DIR {root} is not a folder"
    if p.parent == p:
        return f"TEMP_DIR {root} is a drive root: refused"
    home = Path.home().resolve()
    if p == home or p in home.parents:
        return f"TEMP_DIR {root} is the user folder or above it: refused"
    return ""


def _is_link(path: str) -> bool:
    return os.path.islink(path) or bool(getattr(os.path, "isjunction", lambda _: False)(path))


def measure(path: str) -> dict:
    """Size, file count and newest change of one item; links and junctions count as themselves, never followed."""
    try:
        st = os.lstat(path)
    except OSError as e:
        return {"bytes": 0, "files": 0, "newest": 0.0, "error": str(e)[:200]}
    if _is_link(path) or not stat.S_ISDIR(st.st_mode):
        return {"bytes": 0 if _is_link(path) else st.st_size, "files": 1, "newest": st.st_mtime}
    size, files, newest = 0, 0, st.st_mtime
    stack = [path]
    while stack:
        d = stack.pop()
        try:
            with os.scandir(d) as it:
                for e in it:
                    try:
                        s = e.stat(follow_symlinks=False)
                    except OSError:
                        continue
                    newest = max(newest, s.st_mtime)
                    if e.is_dir(follow_symlinks=False) and not _is_link(e.path):
                        stack.append(e.path)
                    else:
                        size += s.st_size
                        files += 1
        except OSError:
            continue
    return {"bytes": size, "files": files, "newest": newest}


def process_dirs() -> list[str]:
    """The working folders of every process this user can read (psutil); [] when the list can't be read."""
    try:
        import psutil
    except ImportError:
        return []
    out = []
    for p in psutil.process_iter():
        try:
            out.append(os.path.normcase(os.path.realpath(p.cwd())))
        except Exception:
            continue
    return out


def _inside(item: str, cwds: list[str]) -> bool:
    i = os.path.normcase(os.path.realpath(item))
    return any(c == i or c.startswith(i + os.sep) for c in cwds)


def _onexc(fn, path, exc):
    """A read-only file (git objects on Windows): clear the flag and try once more."""
    try:
        os.chmod(path, stat.S_IWRITE)
        fn(path)
    except OSError:
        raise exc


def delete(path: str) -> None:
    if _is_link(path) or not os.path.isdir(path):
        try:
            os.unlink(path)
        except PermissionError:
            os.chmod(path, stat.S_IWRITE)
            os.unlink(path)
        return
    shutil.rmtree(path, onexc=_onexc)


class TempClean:
    def __init__(self, data: Path, root_fn=temp_root, clock=time.time, cwds_fn=process_dirs):
        self.data, self.root_fn, self.clock, self.cwds_fn = data, root_fn, clock, cwds_fn
        self.lock = threading.Lock()
        self.doing = ""  # "", "scanning", "cleaning"
        self.progress = ""
        self.scan_out: dict | None = None
        self.clean_out: dict | None = None

    def answer(self, body: dict, who: str = "the owner") -> dict:
        action = body.get("action", "state")
        if action == "state":
            return self.state()
        hours = float(body.get("hours", 24))
        if not hours >= MIN_HOURS:
            raise ValueError(f"the age must be at least {MIN_HOURS} h")
        if action == "scan":
            self._start("scanning", self._scan, hours)
        elif action == "clean":
            if body.get("confirm") is not True:
                raise ValueError("confirm the clean on the page")
            names = [str(n) for n in body.get("names") or []]
            if not names:
                raise ValueError("pick at least one item to clean")
            self._start("cleaning", self._clean, hours, names, who)
        else:
            raise ValueError(f"no action {action}")
        return self.state()

    def state(self) -> dict:
        root = self.root_fn()
        free = total = 0
        if root and os.path.isdir(root):
            u = shutil.disk_usage(root)
            free, total = u.free, u.total
        return {"root": root, "refused": refuse_root(root), "doing": self.doing, "progress": self.progress,
                "freeBytes": free, "totalBytes": total, "scan": self.scan_out, "clean": self.clean_out}

    def _start(self, doing: str, fn, *args) -> None:
        with self.lock:
            if self.doing:
                raise ValueError(f"still {self.doing}: wait for it to finish")
            why = refuse_root(self.root_fn())
            if why:
                raise ValueError(why)
            self.doing, self.progress = doing, ""

        def run():
            try:
                fn(*args)
            except Exception as e:  # never kills the bridge; shown on the page
                out = {"at": _iso(self.clock()), "error": f"{type(e).__name__}: {str(e)[:300]}"}
                if doing == "scanning":
                    self.scan_out = out
                else:
                    self.clean_out = out
            finally:
                self.doing, self.progress = "", ""

        threading.Thread(target=run, daemon=True, name=f"temp-{doing}").start()

    def _look(self, path: str, hours: float, now: float, cwds: list[str]) -> dict:
        m = measure(path)
        keep = ""
        if m.get("error"):
            keep = f"can't be read: {m['error']}"
        elif m["newest"] > now - hours * 3600:
            keep = f"changed within {hours:g} h"
        elif _inside(path, cwds):
            keep = "a running process works inside it"
        return {"name": os.path.basename(path), "bytes": m["bytes"], "files": m["files"],
                "newest": _iso(m["newest"]), "keep": keep}

    def _scan(self, hours: float) -> None:
        root, now = self.root_fn(), self.clock()
        cwds = self.cwds_fn()
        names = sorted(os.listdir(root))
        items = []
        for i, n in enumerate(names, 1):
            self.progress = f"{i} of {len(names)}: {n}"
            items.append(self._look(os.path.join(root, n), hours, now, cwds))
        items.sort(key=lambda x: -x["bytes"])
        old = [x for x in items if not x["keep"]]
        self.scan_out = {"at": _iso(now), "root": root, "hours": hours, "count": len(items),
                         "bytes": sum(x["bytes"] for x in items), "oldCount": len(old),
                         "oldBytes": sum(x["bytes"] for x in old), "items": items[:MAX_LIST],
                         "listed": min(len(items), MAX_LIST)}

    def _clean(self, hours: float, names: list[str], who: str) -> None:
        root, now = self.root_fn(), self.clock()
        cwds = self.cwds_fn()
        before = shutil.disk_usage(root).free
        done, kept = [], []
        for i, n in enumerate(names, 1):
            self.progress = f"{i} of {len(names)}: {n}"
            path = os.path.join(root, n)
            if os.path.basename(n) != n or n in ("", ".", "..") or not os.path.lexists(path):
                kept.append({"name": n, "why": "not in the temp folder"})
                continue
            look = self._look(path, hours, self.clock(), cwds)  # measured again: the item may be in use since the scan
            if look["keep"]:
                kept.append({"name": n, "why": look["keep"]})
                continue
            try:
                delete(path)
                done.append({"name": n, "bytes": look["bytes"]})
            except OSError as e:
                left = measure(path)["bytes"] if os.path.lexists(path) else 0
                done_bytes = look["bytes"] - left
                kept.append({"name": n, "why": f"partly deleted ({done_bytes} bytes freed), the rest is locked or "
                                               f"refused: {str(e)[:200]}"})
        after = shutil.disk_usage(root).free
        self.clean_out = {"at": _iso(now), "root": root, "hours": hours, "deleted": done, "kept": kept,
                          "deletedBytes": sum(x["bytes"] for x in done), "freedBytes": after - before}
        line = (f"{_iso(now)} clean asked by {who} on the page: {root}, older than {hours:g} h; deleted {len(done)} "
                f"item(s), {sum(x['bytes'] for x in done)} bytes; kept {len(kept)}; free space +{after - before} bytes")
        try:
            with open(self.data / "cleanup.log", "a", encoding="utf-8") as f:
                f.write(line + "\n")
                for x in done:
                    f.write(f"  deleted {x['name']} {x['bytes']}\n")
                for x in kept:
                    f.write(f"  kept {x['name']}: {x['why']}\n")
        except OSError:
            pass
        print(f"{time.strftime('%Y-%m-%d %H:%M:%S')} cleanup {line}", flush=True)
        if self.scan_out:  # the old list no longer holds the deleted items
            gone = {x["name"] for x in done}
            self.scan_out = {**self.scan_out, "items": [x for x in self.scan_out["items"] if x["name"] not in gone],
                             "stale": True}
