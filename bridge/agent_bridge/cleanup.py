"""Temp clean-up (the owner, 2026-12-04: "current storage is a problem, add a tool to do the clean up storage in temp
files with manual trigger on dashboar so I can start it"; "I want dashboard tool will work on where the dashboard or
bridge config temp folder located, not single provide temp or os temp folder"; age "a and d": older than 24 h, with an
age box on the page; "Delete for good").

POST /cleanup on the file viewer's port, signed in as the owner, from the Bridge health panel:
  {"action": "state"}                               what it is doing now and the last scan and clean
  {"action": "scan", "hours": 24}                   list each top-level item of TEMP_DIR: size, newest change, kept or not
  {"action": "clean", "hours": 24, "confirm": true, "names": [...]}   delete the picked items for good

  {"action": "clean", ..., "force": [...]}         names the owner ticked himself although they carry a warn

The folder is the bridge's TEMP_DIR (.env or environment), never the machine's own temp: not set, nothing is scanned.
An item is kept, and never deleted, when anything inside it changed within the age, or a running process works inside
it. Clean measures each picked item again just before it deletes it. Scan and clean run in a thread; the page asks
"state" until it is done. Every clean is written to cleanup.log in the data folder. Nothing is stored in Firestore.

Fix 5 (2027-01-01): the clean of 476 items deleted `assetlab` (75 GB: seven git worktrees of another repo one level
down, and build specs, test tools and handoff notes in no git) and about 25 dashboard worktrees, because the list
showed name and size only. So:
- hard keep: the item is, or holds within 2 folder levels, a git checkout with uncommitted work (changed or untracked
  files that are not ignored), or a full clone (its own .git folder) with commits on no remote. Never deleted.
- warn: the item holds hand-written scripts and notes in no git checkout (WARN_MIN or more). Not ticked on the page;
  deleted only when its name is also in "force" (the owner's own tick); the log line says "forced".
- after a worktree folder is deleted, `git worktree prune` runs in its main repo; a failure never stops the clean.
- every git call has a 10 s time limit and no window; an error or a time-out keeps the item ("can't be read").
"""

from __future__ import annotations

import fnmatch
import itertools
import os
import shutil
import stat
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

MIN_HOURS = 1  # an age box under 1 h would delete the scratch of work going on now
MAX_LIST = 500
SCAN_THREADS = 8  # items looked at together by a scan (see _scan)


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


GIT_TIMEOUT = 10  # seconds per git call; a slower call keeps the item ("can't be read")
GIT_DEPTH = 2  # the item itself (0), its folders (1) and theirs (2) are looked at for a git checkout
# Hand-written files in no git before an item warns. Real K:\tmp scan of 2027-01-02, 5,863 items older than 24 h: at
# least 1 file 888 items, 2: 140, 3: 102, 5: 80, 10: 53. Most of the 748 one-file items are a single throwaway check
# script; 2 to 4 are short checks (popup-check, kn-truoc); 5 and up hold work rounds (autocont 21, fdp 10, so162 5).
WARN_MIN = 5
HAND_MAX = 1 << 20  # a script or note is under 1 MB; bigger files are data
HAND_EXT = {".py", ".sh", ".ps1", ".mjs", ".js", ".ts", ".rs", ".wgsl", ".md", ".json"}
HAND_NAMES = ("handoff*", "iface*", "spec*", "readme*")  # with a text extension or none
JUNK_DIRS = {"node_modules", ".git", "__pycache__", "dist", "target", ".venv", "venv", "site-packages",
             ".pytest_cache", ".mypy_cache", ".tox", ".cache", "crx_install"}
# pytest scratch, browser profiles by name, Chrome's scratch folders (scoped_dir*: an extension install, 87 .js and .json
# each, read as hand-written files; the real K:\tmp held 306 of them on 2027-01-02)
JUNK_GLOBS = ("pytest-of-*", "*profile*", "scoped_dir*")
TOP_JUNK = {"claude"}  # the Claude Code task folder at the top of TEMP_DIR
PROFILE_MARKS = ("Local State", "prefs.js")  # a Chrome or Firefox profile folder, whatever its name
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def run_git(args: list[str], cwd: str) -> str:
    """One read-only git call: no window, a time limit, no optional locks (status never rewrites the index), any owner
    (safe.directory). A non-zero exit raises RuntimeError with git's first error line."""
    r = subprocess.run(["git", "--no-optional-locks", "-c", "safe.directory=*", "-c", "core.fsmonitor=false", *args],
                       cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                       timeout=GIT_TIMEOUT, creationflags=NOWIN, stdin=subprocess.DEVNULL)
    if r.returncode:
        raise RuntimeError(((r.stderr or "").strip().splitlines() or [f"exit {r.returncode}"])[0][:160])
    return r.stdout


def _entry_link(e: os.DirEntry) -> bool:
    """A link or junction, read from the folder listing itself (no extra disk read on Python 3.12 and later)."""
    return e.is_symlink() or bool(getattr(e, "is_junction", lambda: False)())


def _junk(name: str) -> bool:
    n = name.lower()
    return n in JUNK_DIRS or any(fnmatch.fnmatch(n, g) for g in JUNK_GLOBS)


def _hand(name: str, size: int) -> bool:
    if size >= HAND_MAX:
        return False
    n = name.lower()
    ext = os.path.splitext(n)[1]
    if ext in HAND_EXT:
        return True
    return ext in ("", ".txt") and any(fnmatch.fnmatch(n, g) for g in HAND_NAMES)


def survey(path: str, since: float = 0.0) -> dict:
    """measure() plus, in the same walk, the git checkouts within GIT_DEPTH levels (a folder holding .git: a file for a
    worktree, a folder for a full clone) and the hand-written files that sit in no checkout and no junk tree. Links and
    junctions count as themselves, never followed. A junk tree (node_modules, .git, a browser profile ...) is not walked:
    only its own folder entry counts (its change time too), and "skipped" counts them, so the size is a floor. On the
    owner's disk K: (a hard disk) the full walk of 5,942 items with their node_modules ran past 15 minutes.
    With `since`, the walk stops at the first change after it: the item is kept for that change whatever it holds, so
    its size is a floor ("partial"); a cold scan of the owner's temp folder spent 141 of its 283 walk seconds on such items."""
    m = {"bytes": 0, "files": 0, "newest": 0.0, "checkouts": [], "hand": 0, "examples": [], "skipped": 0}
    try:
        st = os.lstat(path)
    except OSError as e:
        return {**m, "error": str(e)[:200]}
    m["newest"] = st.st_mtime
    name = os.path.basename(path)
    if since and st.st_mtime > since and stat.S_ISDIR(st.st_mode) and not _is_link(path):
        return {**m, "partial": True}
    link = _is_link(path)
    if link or not stat.S_ISDIR(st.st_mode):
        m["bytes"], m["files"] = (0 if link else st.st_size), 1
        if not link and _hand(name, st.st_size):
            m["hand"], m["examples"] = 1, [name]
        return m
    count_top = name.lower() not in TOP_JUNK and not _junk(name)
    stack = [(path, 0, count_top)]  # folder, depth, counting hand files
    while stack:
        d, depth, counting = stack.pop()
        try:
            with os.scandir(d) as it:
                entries = list(it)
        except OSError:
            continue
        names = {e.name for e in entries}
        if ".git" in names:
            g = os.path.join(d, ".git")
            if depth <= GIT_DEPTH and not _is_link(g):
                m["checkouts"].append((d, "clone" if os.path.isdir(g) else "worktree"))
            counting = False  # its files are in a git checkout
        if any(p in names for p in PROFILE_MARKS):  # a browser profile: junk
            if depth:
                m["skipped"] += 1
                continue
            counting = False  # the item itself is a profile: walked for its size, no hand-written files in it
        for e in entries:
            try:
                s = e.stat(follow_symlinks=False)
            except OSError:
                continue
            m["newest"] = max(m["newest"], s.st_mtime)
            if since and s.st_mtime > since:
                return {**m, "partial": True}  # kept for this change: see the doc line above
            if e.is_dir(follow_symlinks=False) and not _entry_link(e):
                if _junk(e.name):
                    m["skipped"] += 1  # not walked: see the doc line above
                else:
                    stack.append((e.path, depth + 1, counting))
            else:
                m["bytes"] += s.st_size
                m["files"] += 1
                if counting and not _entry_link(e) and _hand(e.name, s.st_size):
                    m["hand"] += 1
                    if len(m["examples"]) < 3 and e.name not in m["examples"]:
                        m["examples"].append(e.name)
    return m


def _branch(head: str) -> str:
    """The branch from `git status -b`'s first line: "## round18...origin/round18 [ahead 1]" -> round18."""
    h = head[3:].strip()
    if h.startswith("No commits yet on "):
        return h[len("No commits yet on "):]
    if h.startswith("HEAD (no branch)"):
        return "detached"
    return h.split("...")[0].split(" ")[0]


def main_gitdir(worktree: str) -> str:
    """The main repo's .git folder of a worktree, from its .git file (gitdir: .../.git/worktrees/<name>), or ""."""
    try:
        with open(os.path.join(worktree, ".git"), encoding="utf-8", errors="replace") as f:
            line = f.readline().strip()
    except OSError:
        return ""
    if not line.startswith("gitdir:"):
        return ""
    gd = line[len("gitdir:"):].strip()
    if not os.path.isabs(gd):
        gd = os.path.join(worktree, gd)
    try:
        with open(os.path.join(gd, "commondir"), encoding="utf-8") as f:
            common = f.read().strip()
        return os.path.normpath(common if os.path.isabs(common) else os.path.join(gd, common))
    except OSError:
        return os.path.normpath(os.path.join(gd, "..", ".."))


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
    def __init__(self, data: Path, root_fn=temp_root, clock=time.time, cwds_fn=process_dirs, git=run_git):
        self.data, self.root_fn, self.clock, self.cwds_fn, self.git = data, root_fn, clock, cwds_fn, git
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
            force = {str(n) for n in body.get("force") or []} & set(names)  # the owner's own ticks on warned items
            self._start("cleaning", self._clean, hours, names, who, force)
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

    def _checkout(self, d: str, kind: str, rel: str) -> str:
        """Why this checkout holds work that is saved nowhere else, or "" when it holds none."""
        try:
            lines = self.git(["status", "--porcelain=v1", "-b"], d).splitlines()
            branch = _branch(lines[0]) if lines and lines[0].startswith("## ") else "?"
            changed = [x for x in lines if x and not x.startswith("## ")]
            if changed:
                return f"git {kind} {rel} (branch {branch}): {len(changed)} uncommitted files"
            if kind == "clone":
                n = int(self.git(["rev-list", "--count", "--branches", "--not", "--remotes"], d).strip() or 0)
                if n:
                    return f"git clone {rel} (branch {branch}): {n} commits on no remote"
            # A worktree whose work is all committed is not held for its commits: they live in the main repo's .git,
            # which is outside this item (a main repo inside the item is found as a clone and judged on its own).
            return ""
        except subprocess.TimeoutExpired:
            return f"can't be read: git in {rel} took over {GIT_TIMEOUT} s"
        except Exception as e:  # git missing, not a repo any more, refused: the safe side is to keep
            return f"can't be read: git in {rel}: {str(e)[:160]}"

    def _look(self, path: str, hours: float, now: float, cwds: list[str]) -> dict:
        m = survey(path, now - hours * 3600)
        keep = warn = ""
        prune: list[str] = []
        if m.get("error"):
            keep = f"can't be read: {m['error']}"
        elif m["newest"] > now - hours * 3600:  # a junk tree's own folder entry counts; its insides are not read
            keep = f"changed within {hours:g} h"
        elif _inside(path, cwds):
            keep = "a running process works inside it"
        else:
            base = os.path.dirname(path)
            held = []
            for d, kind in m["checkouts"]:
                why = self._checkout(d, kind, os.path.relpath(d, base).replace(os.sep, "/"))
                if why:
                    held.append(why)
                elif kind == "worktree":
                    gd = main_gitdir(d)
                    if gd and gd not in prune:
                        prune.append(gd)
            if held:
                keep = "; ".join(held[:2]) + (f"; and {len(held) - 2} more checkouts with work" if len(held) > 2 else "")
            elif m["hand"] >= WARN_MIN:
                warn = f"{m['hand']} scripts and notes in no git ({', '.join(m['examples'])})"
        return {"name": os.path.basename(path), "bytes": m["bytes"], "files": m["files"], "skipped": m["skipped"],
                "partial": bool(m.get("partial")), "newest": _iso(m["newest"]), "keep": keep, "warn": warn, "prune": prune}

    def _scan(self, hours: float) -> None:
        root, now = self.root_fn(), self.clock()
        cwds = self.cwds_fn()
        names = sorted(os.listdir(root))
        done = itertools.count(1)  # next() is one step under the GIL: safe across the pool's threads

        def one(n: str) -> dict:
            look = self._look(os.path.join(root, n), hours, now, cwds)
            look.pop("prune")
            self.progress = f"{next(done)} of {len(names)}: {n}"
            return look

        # SCAN_THREADS walks at once: on a hard disk a cold walk waits on seeks, and several reads in flight let the disk
        # order them (the walk and git release the GIL while they wait). Clean stays one item at a time.
        with ThreadPoolExecutor(SCAN_THREADS, thread_name_prefix="temp-look") as pool:
            items = list(pool.map(one, names))
        items.sort(key=lambda x: -x["bytes"])
        old = [x for x in items if not x["keep"] and not x["warn"]]  # can go as they are
        warned = [x for x in items if not x["keep"] and x["warn"]]  # go only on the owner's own tick
        self.scan_out = {"at": _iso(now), "root": root, "hours": hours, "count": len(items),
                         "bytes": sum(x["bytes"] for x in items), "oldCount": len(old),
                         "oldBytes": sum(x["bytes"] for x in old), "warnCount": len(warned),
                         "warnBytes": sum(x["bytes"] for x in warned),
                         "keepCount": sum(1 for x in items if x["keep"]), "items": items[:MAX_LIST],
                         "listed": min(len(items), MAX_LIST)}

    def _prune(self, gitdirs: list[str], root: str) -> list[str]:
        """`git worktree prune` in each main repo whose worktree was just deleted; a failure is noted, never raised."""
        notes = []
        for gd in gitdirs:
            if not os.path.isdir(gd):
                continue  # the main repo went with the item
            try:
                self.git([f"--git-dir={gd}", "worktree", "prune"], root)
            except Exception as e:
                notes.append(f"worktree prune in {gd} failed: {str(e)[:120]}")
        return notes

    def _clean(self, hours: float, names: list[str], who: str, force: set[str] | None = None) -> None:
        force = force or set()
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
            if look["warn"] and n not in force:
                kept.append({"name": n, "why": look["warn"]})
                continue
            try:
                delete(path)
                done.append({"name": n, "bytes": look["bytes"], **({"forced": look["warn"]} if look["warn"] else {})})
                for note in self._prune(look["prune"], root):
                    print(f"{time.strftime('%Y-%m-%d %H:%M:%S')} cleanup {n}: {note}", flush=True)
            except OSError as e:
                left = measure(path)["bytes"] if os.path.lexists(path) else 0
                done_bytes = look["bytes"] - left
                kept.append({"name": n, "why": f"partly deleted ({done_bytes} bytes freed), the rest is locked or "
                                               f"refused: {str(e)[:200]}"})
        after = shutil.disk_usage(root).free
        self.clean_out = {"at": _iso(now), "root": root, "hours": hours, "deleted": done, "kept": kept,
                          "deletedBytes": sum(x["bytes"] for x in done), "freedBytes": after - before}
        line = (f"{_iso(now)} clean asked by {who} on the page: {root}, older than {hours:g} h; deleted {len(done)} "
                f"item(s) ({sum(1 for x in done if x.get('forced'))} forced), {sum(x['bytes'] for x in done)} bytes; kept {len(kept)}; free space +{after - before} bytes")
        try:
            with open(self.data / "cleanup.log", "a", encoding="utf-8") as f:
                f.write(line + "\n")
                for x in done:
                    f.write(f"  deleted {x['name']} {x['bytes']}" + (f" forced: {x['forced']}" if x.get("forced") else "")
                            + "\n")
                for x in kept:
                    f.write(f"  kept {x['name']}: {x['why']}\n")
        except OSError:
            pass
        print(f"{time.strftime('%Y-%m-%d %H:%M:%S')} cleanup {line}", flush=True)
        if self.scan_out:  # the old list no longer holds the deleted items
            gone = {x["name"] for x in done}
            self.scan_out = {**self.scan_out, "items": [x for x in self.scan_out["items"] if x["name"] not in gone],
                             "stale": True}
