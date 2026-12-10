"""A folder copy per run (plan 765e20f1 s2; the owner, 2026-11-30: "A folder copy per run."; "Only the plan's folders.";
"Leave ignored files out."; "You list skips once."; "can use the file like .gitignore and use per plan or per unit", unit
"A folder."; "K:\\plan-copies."; "Inside the copy."; "Block and hash."; "Commit and push a branch."; "Always the real
log."; "When the plan is closed."; "Close at once, ask after.").

planFolders/<plan>: {planId, folders: [full paths], skip: the plan's skip rules, live: file names or paths never copied},
written on the plan's page. No folders: the plan's runs work as before, in the plan's folder.

planCopies/<result id>: {id, planId, stepId, run, runId, machine, path (the run's own copy folder), cwd (where its session
starts), folders: [{real, copy, git, branch, files, bytes, links}], live, files, bytes, seconds, state making | ready | failed |
removed, error, start (the results its files come from), merge (a join of two), checks: [{commandId, startedAt, endedAt, changed: the real files that changed, others: runs going meanwhile}]}.
The run's result (planResults) keeps copy {machine, path, cwd}.

A run starts from the chosen result's copy (results.started_from; plan 765e20f1 s3), from the real folders when there is
none. Two results that did not grow from each other are joined as git merges (joins.py; the owner: "do like git merge and
do test after merged, the merge should do by context read or need to tell me before any action").

What a copy holds:
  - a folder in git: what git lists (tracked, and untracked but not ignored), as it is on disk now;
  - a folder without git: every file its skip rules leave: the plan's rules and the .copyskip files in the folder (read by
    git itself, so they mean what .gitignore lines mean); a git repo inside it follows its own rules;
  - never a live file (the real one is used) and never a link (a link would lead out of the copy).
A git folder's copy has its own history (a clone, not a worktree: a worktree writes into the real .git) on its own branch,
and can push only that branch. The real folder is read only: git runs with optional locks off.

A run whose session starts in a copy gets a settings file: the project's memory folder, and copyguard.py on every tool
call. The real folders are hashed when the run starts and when it ends; what changed shows on the copy's record.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import orders, results
from .inbox import now_iso
from .redact import redact

COLL, FOLDERS = "planCopies", "planFolders"
SKIP_FILE = ".copyskip"
PLAN_DATA = ".plan_data"  # the bridge's own folder of a plan: never counted as a change of the real folder
FREE_LEFT = 5 * 2**30  # a copy that would leave less than this free on its drive is not made
ASK_EVERY = 10.0  # seconds between two looks for closed plans with copies
PER_QUESTION = 25  # copies listed in one question, so its text is never cut
REMOVE, KEEP = "Remove these copies", "Keep them"
NO_WINDOW = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}


class CopyError(Exception):
    pass


_seen: dict = {"until": 0.0, "value": ""}  # .env is read at most every 10 s: every session row asks


def copies_dir() -> str:
    """COPIES_DIR from the environment or .env (a worktree reads the main checkout's); "" when not set."""
    from .config import REPO, main_checkout, read_env

    want = os.environ.get("COPIES_DIR")
    if want is None:
        if time.time() > _seen["until"]:
            try:
                env = {**read_env(main_checkout(REPO) / ".env"), **read_env(REPO / ".env")}
            except OSError:
                env = {}
            _seen.update(until=time.time() + 10, value=env.get("COPIES_DIR") or "")
        want = _seen["value"]
    want = want.strip()
    return os.path.normpath(want) if want and os.path.isabs(want) else ""


def norm(p: str) -> str:
    return os.path.normcase(os.path.realpath(p)).rstrip("\\/")


def under(p: str, root: str) -> bool:
    a, b = norm(p), norm(root)
    return a == b or a.startswith(b + os.sep)


def lp(p: str) -> str:
    """A path Windows takes over 260 characters."""
    p = os.path.abspath(p)
    return "\\\\?\\" + p if os.name == "nt" and len(p) > 240 and not p.startswith("\\\\") else p


def git(folder: str, *args: str, data: bytes | None = None, ok: bool = True) -> bytes:
    env = {**{k: v for k, v in os.environ.items() if not k.startswith("GIT_")}, "GIT_OPTIONAL_LOCKS": "0"}
    r = subprocess.run(["git", "-c", "core.longpaths=true", *args], cwd=folder, input=data, capture_output=True, env=env,
                       timeout=1800, **NO_WINDOW)
    if ok and r.returncode != 0:
        raise CopyError(f"git {args[0]} in {folder}: {r.stderr.decode(errors='replace').strip()[:300]}")
    return r.stdout if r.returncode == 0 else b""


def top_of(folder: str) -> str:
    """The git work tree that holds the folder; "" for none, or when that tree ignores the folder."""
    top = git(folder, "rev-parse", "--show-toplevel", ok=False).decode(errors="replace").strip()
    if not top:
        return ""
    top = os.path.normpath(top)
    if norm(top) != norm(folder) and git(folder, "check-ignore", ".", ok=False).strip():
        return ""
    return top


def _names(raw: bytes) -> list[str]:
    return [os.fsdecode(x) if os.name != "nt" else x.decode("utf-8", "surrogateescape") for x in raw.split(b"\0") if x]


def listing(folder: str, skip: str = "", in_git: bool | None = None) -> list[str]:
    """The files of a folder a copy takes, relative with /, sorted (links are still in it; copy_folder leaves them out)."""
    in_git = bool(top_of(folder)) if in_git is None else in_git
    if in_git:
        got = _names(git(folder, "ls-files", "-z", "-c", "-o", "--exclude-standard"))
    else:
        with tempfile.TemporaryDirectory(prefix="aad-skip-") as d:
            git(d, "init", "-q", "--bare", "g")
            rules = os.path.join(d, "skip")
            Path(rules).write_text(skip.replace("\r\n", "\n") + "\n", encoding="utf-8")
            got = _names(git(folder, f"--git-dir={os.path.join(d, 'g')}", f"--work-tree={folder}", "-c", "core.excludesFile=",
                             "ls-files", "-z", "-o", f"--exclude-per-directory={SKIP_FILE}", f"--exclude-from={rules}"))
    out: set[str] = set()
    for rel in got:
        full = os.path.join(folder, rel)
        if rel.endswith("/") or (os.path.isdir(full) and not os.path.islink(full)):  # a git repo inside: its own rules
            rel = rel.rstrip("/")
            if os.path.isdir(full) and not is_link(os.path.join(folder, rel)):
                out |= {f"{rel}/{x}" for x in listing(os.path.join(folder, rel), skip, True)}
        elif os.path.lexists(lp(full)):  # listed by git but deleted on disk: not copied
            out.add(rel)
    return sorted(out)


def is_link(p: str) -> bool:
    if os.path.islink(p):
        return True
    try:
        return bool(getattr(os.lstat(lp(p)), "st_reparse_tag", 0) == getattr(stat, "IO_REPARSE_TAG_MOUNT_POINT", -1))
    except OSError:
        return False


def linked(folder: str, rel: str) -> bool:
    """The file, or a folder on its way, is a link."""
    at = folder
    for part in rel.split("/"):
        at = os.path.join(at, part)
        if is_link(at):
            return True
    return False


def is_live(folder: str, rel: str, live: list[str]) -> bool:
    """A live line is a file name, a path inside the folder, or a full path."""
    full, name = os.path.normcase(os.path.normpath(os.path.join(folder, rel))), rel.rsplit("/", 1)[-1]
    for x in live:
        x = x.strip().strip("/") if not os.path.isabs(x.strip()) else x.strip()
        if not x:
            continue
        if os.path.isabs(x):
            if os.path.normcase(os.path.normpath(x)) == full:
                return True
        elif "/" in x or "\\" in x:
            if os.path.normcase(os.path.normpath(os.path.join(folder, x))) == full:
                return True
        elif os.path.normcase(x) == os.path.normcase(name):
            return True
    return False


def taken(folder: str, skip: str, live: list[str]) -> tuple[list[str], list[str]]:
    """(the files a copy takes, the links it leaves out)."""
    files, links = [], []
    seen: dict[str, bool] = {}
    for rel in listing(folder, skip):
        parent = rel.rsplit("/", 1)[0] if "/" in rel else ""
        if parent not in seen:
            seen[parent] = bool(parent) and linked(folder, parent)
        if seen[parent] or is_link(os.path.join(folder, rel)):
            links.append(rel)
        elif not is_live(folder, rel, live) and os.path.isfile(lp(os.path.join(folder, rel))):
            files.append(rel)
    return files, links


def sha(path: str) -> str:
    h = hashlib.sha256()
    with open(lp(path), "rb") as f:
        while block := f.read(1 << 20):
            h.update(block)
    return h.hexdigest()


def hashes(folder: str, skip: str, live: list[str]) -> dict[str, str]:
    """Every file a copy would take now, with its hash."""
    files = [f for f in taken(folder, skip, live)[0] if f.split("/")[0] != PLAN_DATA]

    def one(rel):
        try:
            return rel, sha(os.path.join(folder, rel))
        except OSError as e:
            return rel, f"not read: {type(e).__name__}"
    with ThreadPoolExecutor(8) as pool:
        return dict(pool.map(one, files))


def changed(before: dict[str, str], after: dict[str, str]) -> list[str]:
    return sorted([f"{k} changed" for k in before if k in after and before[k] != after[k]]
                  + [f"{k} removed" for k in before if k not in after] + [f"{k} added" for k in after if k not in before])


def copy_files(folder: str, dest: str, files: list[str]) -> int:
    for d in sorted({os.path.dirname(os.path.join(dest, f)) for f in files} | {dest}):
        os.makedirs(lp(d), exist_ok=True)

    def one(rel):
        a, b = os.path.join(folder, rel), os.path.join(dest, rel)
        shutil.copy2(lp(a), lp(b))
        os.chmod(lp(b), os.stat(lp(b)).st_mode | stat.S_IWRITE)
        return os.path.getsize(lp(b))
    with ThreadPoolExecutor(8) as pool:
        return sum(pool.map(one, files))


PRE_PUSH = """#!/bin/sh
# one branch per run (plan 765e20f1 s2; the owner, 2026-11-30: "Commit and push a branch."): this copy pushes only its own
lines=$(cat)
bad=$(printf '%s\\n' "$lines" | awk -v b="refs/heads/@BRANCH@" 'NF && $3 != b { print $3 }')
if [ -n "$bad" ]; then
  echo "This run's copy pushes only @BRANCH@, not: $bad" >&2
  exit 1
fi
own="$(dirname "$0")/pre-push.own"
if [ -f "$own" ]; then printf '%s\\n' "$lines" | "$own" "$@"; fi
"""


def give_git(top: str, dest: str, branch: str, only: list[str]) -> None:
    """The copy's own history: a clone of the real one (read only there), on the run's branch, its index at the real HEAD,
    origin as the real one's, its hooks, and a pre-push that takes only the branch. only: the folders of the tree that are
    copied ("" for all); the rest of the tree is marked as left out, so it does not show as deleted."""
    head = git(top, "rev-parse", "-q", "--verify", "HEAD", ok=False).decode().strip()
    url = git(top, "remote", "get-url", "origin", ok=False).decode(errors="replace").strip()
    tmp = dest + ".git-tmp"
    if head:
        git(os.path.dirname(dest), "clone", "-q", "--no-checkout", "--no-hardlinks", top, tmp)
        os.replace(os.path.join(tmp, ".git"), os.path.join(dest, ".git"))
        shutil.rmtree(tmp, onexc=_writable) if sys.version_info >= (3, 12) else shutil.rmtree(tmp, onerror=_writable)
    else:
        git(dest, "init", "-q")
    for k in ("user.name", "user.email", "core.autocrlf", "core.eol", "core.filemode", "core.safecrlf"):
        v = git(top, "config", "--local", "--get", k, ok=False).decode(errors="replace").strip()
        if v:
            git(dest, "config", k, v)
    git(dest, "config", "core.longpaths", "true")
    if head:
        git(dest, "update-ref", f"refs/heads/{branch}", head)
    git(dest, "symbolic-ref", "HEAD", f"refs/heads/{branch}")
    if head:
        git(dest, "read-tree", "HEAD")
        if "" not in only:
            out = [n for n in _names(git(dest, "ls-files", "-z")) if not any(n == o or n.startswith(o + "/") for o in only)]
            if out:
                git(dest, "update-index", "--skip-worktree", "-z", "--stdin", data=b"\0".join(os.fsencode(n) for n in out) + b"\0")
    if git(dest, "remote", ok=False).strip():
        git(dest, "remote", "remove", "origin")
    if url:
        git(dest, "remote", "add", "origin", url)
        git(dest, "config", "push.default", "current")
        git(dest, "config", f"branch.{branch}.remote", "origin")
        git(dest, "config", f"branch.{branch}.merge", f"refs/heads/{branch}")
    hooks = os.path.join(dest, ".git", "hooks")
    os.makedirs(hooks, exist_ok=True)
    real = git(top, "rev-parse", "--git-path", "hooks", ok=False).decode(errors="replace").strip()
    real = os.path.join(top, real) if real and not os.path.isabs(real) else real
    if real and os.path.isdir(real):
        for e in os.scandir(real):
            if e.is_file() and not e.name.endswith(".sample"):
                if e.name == "pre-push" and "one branch per run" in Path(e.path).read_text(encoding="utf-8", errors="replace"):
                    continue  # the block of the copy it starts from: this copy gets its own
                name = "pre-push.own" if e.name == "pre-push" else e.name
                shutil.copy2(e.path, os.path.join(hooks, name))
    Path(hooks, "pre-push").write_text(PRE_PUSH.replace("@BRANCH@", branch), encoding="utf-8", newline="\n")
    os.chmod(os.path.join(hooks, "pre-push"), 0o755)


def _writable(fn, path, _err):
    os.chmod(path, stat.S_IWRITE)
    fn(path)


def rmtree(path: str) -> None:
    kw = {"onexc": _writable} if sys.version_info >= (3, 12) else {"onerror": _writable}
    shutil.rmtree(lp(path), **kw)


def project_memory(cwd: str) -> str:
    """Claude Code's memory folder of a project folder, so a run in a copy reads and writes the project's own memory."""
    return str(Path.home() / ".claude" / "projects" / re.sub(r"[^A-Za-z0-9]", "-", os.path.normpath(cwd)) / "memory")


def refused_folder(f: str, roots: list[tuple[str, str]], base: str) -> str:
    """Why a named folder cannot be copied, or ""."""
    from .stepcheck import inside

    if not f or not os.path.isabs(f):
        return f"{f or 'an empty line'}: give the whole path"
    if not os.path.isdir(f):
        return f"{f}: no such folder on this machine"
    if not inside(f, roots):
        return f"{f}: not inside a work folder of this machine"
    if under(base, f) or under(f, base):
        return f"{f}: holds, or is in, the copies folder {base}"
    return ""


def text_lines(x) -> list[str]:
    return [s.strip() for s in (x if isinstance(x, list) else str(x or "").splitlines()) if str(s).strip()]


def named(rec: dict | None) -> list[str]:
    """The plan's folders, full paths, a folder inside another named one left out."""
    fs = list(dict.fromkeys(os.path.normpath(f) for f in text_lines((rec or {}).get("folders"))))
    return [f for f in fs if not any(o != f and under(f, o) for o in fs)]


def cwd_for(store, plan: dict, rid: str = "") -> str:
    """Where a result's files are: its copy while it is there, else the plan's folder."""
    rec = store.get(f"{COLL}/{rid}") if rid else None
    if rec and rec.get("state") == "ready" and os.path.isdir(rec.get("cwd") or ""):
        return rec["cwd"]
    return plan.get("cwd", "") or ""


def in_copies(path: str) -> bool:
    base = copies_dir()
    return bool(base and path and under(path, base))


def size(n: float) -> str:
    for u in ("B", "KB", "MB"):
        if n < 1024:
            return f"{n:.0f} {u}" if u == "B" else f"{n:.1f} {u}"
        n /= 1024
    return f"{n:.2f} GB"


class Copies:
    def __init__(self, runs, data: Path | None = None):
        self.runs, self.store, self.machine, self.roots = runs, runs.store, runs.machine, runs.roots
        self.data = data or runs.out_dir.parent / "copies"  # the guard and settings files, outside every copy
        self.jobs: dict[str, dict] = {}  # command id -> {"thread", "error"}
        self.ends: list[threading.Thread] = []
        self.next_ask = time.time() + ASK_EVERY
        self.sends = None  # sends.Sends (s9): copies sent to and from other boxes
        self.lock = threading.Lock()

    # --- which copy a command works in
    def of_cwd(self, cwd: str) -> dict | None:
        base = copies_dir()
        if not base or not cwd or not under(cwd, base):
            return None
        return next((r for r in self.store.where(COLL, "machine", self.machine) if r.get("path") and under(cwd, r["path"])), None)

    def standing(self, cwd: str) -> str:
        """cwd, or the plan's folder when cwd is in a copy that is gone (an answer to its session)."""
        if not cwd or os.path.isdir(cwd):
            return cwd
        rec = self.of_cwd(cwd)
        return str((self.store.get(f"plans/{rec['planId']}") or {}).get("cwd") or cwd) if rec else cwd

    def of_command(self, c: dict) -> tuple[str, dict | None]:
        """("new", None): a Run step message on a plan with folders, its copy not made; ("have", the copy's record);
        ("", None): no copy."""
        from .endguard import is_step_run

        if is_step_run(c) and c.get("action") == "message" and named(self.store.get(f"{FOLDERS}/{c['planId']}")):
            rec = self.store.get(f"{COLL}/{results.result_id(c['planId'], str(c['stepId']), results.root_run(self.store, c['id']))}")
            return ("have", rec) if rec and rec.get("state") in ("ready", "removed") else ("new", None)
        rec = self.of_cwd(str(c.get("cwd") or ""))
        return ("have", rec) if rec else ("", None)

    def prepare(self, c: dict) -> tuple[str, str]:
        """Before a message's session starts. ("", ""): no copy, go on as before. ("wait", log line or "").
        ("fail", why). ("ready", the folder to start in)."""
        from .endguard import is_step_run

        cid = c["id"]
        job = self.jobs.get(cid)
        if job is not None:
            if job["thread"].is_alive():
                return "wait", ""
            self.jobs.pop(cid)
            if job["error"]:
                return "fail", job["error"]
        kind, rec = self.of_command(c)
        if not kind:
            return "", ""
        if kind == "have" and (rec["state"] == "removed" or not os.path.isdir(rec.get("cwd") or "")):
            if is_step_run(c):
                return "fail", f"This run's folder copy {rec.get('path')} is gone: run the step again."
            # the copy is gone (the owner's yes after closing): an answer reaches its session in the plan's folder, its
            # write block still on
            return "ready", self.standing(str(rec.get("cwd") or ""))
        if kind == "have" and job is not None:
            return "ready", self._sub(rec, c)
        if kind == "new" and any(self.busy(x) for x in self._starts(c, quiet=True)):
            return "wait", "" if c.get("waitReason") == "copy" else f"{cid}: waits for the run that works in the copy it starts from"
        job = {"error": "", "rid": rec["id"] if rec else results.result_id(c["planId"], str(c["stepId"]), results.root_run(self.store, cid))}

        def go():
            try:
                r = rec if kind == "have" else self.make(c)
                self._baseline(r, cid)
            except Exception as e:  # noqa: BLE001: the run fails with the reason, never the bridge
                job["error"] = redact(f"Its folder copy was not made: {e}", 600)
        job["thread"] = threading.Thread(target=go, daemon=True)
        self.jobs[cid] = job
        job["thread"].start()
        return "wait", f"{cid}: its folder copy is being made" if kind == "new" else f"{cid}: the real folders are being hashed"

    def _sub(self, rec: dict, c: dict) -> str:
        cwd = str(c.get("cwd") or "")
        return cwd if cwd and os.path.isdir(cwd) and under(cwd, rec["path"]) else rec["cwd"]

    # --- making a copy
    def _starts(self, c: dict, quiet: bool = False) -> list[dict]:
        """The copies the run's files come from: those of the results it starts from, without one another already holds."""
        rid = results.result_id(c["planId"], str(c["stepId"]), results.root_run(self.store, c["id"]))
        res = self.store.get(f"{results.COLL}/{rid}")
        frm = list((res.get("from") or []) if res else c["fromResults"] if c.get("fromResults") is not None
                   else results.started_from(self.store, c["planId"], str(c["stepId"])))
        return self.start_recs(str(c["planId"]), frm, quiet)

    def here(self, rid: str) -> dict | None:
        """The copy's record; when it is on another box and was sent here, the sent one, under the copy's own id."""
        rec = self.store.get(f"{COLL}/{rid}")
        if not rec or rec.get("machine") == self.machine:
            return rec
        sent = self.store.get(f"{COLL}/{rid}@{self.machine}") or {}
        if sent.get("state") == "ready" and os.path.isdir(sent.get("path") or ""):
            return {**sent, "id": rid, "createdAt": sent.get("copiedAt") or rec.get("createdAt")}
        return rec

    def home(self, plan: dict, pf: dict) -> str:
        """The other box that has the plan's real folders, or ""."""
        box = str(pf.get("machine") or plan.get("machine") or "")
        return "" if not box or box == self.machine or box in (getattr(self.runs, "former", None) or ()) else box

    def work_type(self, plan: dict) -> str:
        """The work type of a plan's copies here; a plan of another box's folders: its own, else this box's first."""
        from .aggregate import work_type_of

        wt = work_type_of(plan.get("cwd") or "", self.roots)
        if wt != "other":
            return wt
        names = [w for w, _ in self.roots]
        return plan["workType"] if plan.get("workType") in names else names[0] if names else "other"

    def start_recs(self, pid: str, frm: list[str], quiet: bool = False, sent: bool = True) -> list[dict]:
        """The copies of those results, without one another already holds; the fork's own copy when there is none. One on
        another box: its record there when it was not sent here (quiet: left out). sent False: as if nothing
        was sent here (each Continue sends the copy as it is now)."""
        held = {a["id"] for x in frm for a in results.ancestors(self.store, x)}
        out = []
        for x in frm:
            rec = self.here(x) if sent else self.store.get(f"{COLL}/{x}")
            r = self.store.get(f"{results.COLL}/{x}") or {}
            if x in held or not (rec or r.get("copy")):
                continue  # in another one's copy, or a result made with no folders named: the real folders
            box = (rec or r["copy"]).get("machine")
            if box != self.machine and rec and rec.get("state") == "ready" and not quiet:
                out.append(rec)
                continue
            why = (f"is on box {box}" + ("" if rec and rec.get("state") == "ready" else ", and was removed there") if box != self.machine
                   else "was removed" if not rec or rec.get("state") != "ready" or not os.path.isdir(rec.get("path") or "") else "")
            if why and not quiet:
                raise CopyError(f"the copy of {r.get('stepId')} run {r.get('run')} {why}; choose another result")
            if not why:
                out.append(rec)
        if not out:  # a fork's run that starts from no copy of its own plan: the fork's own copy (forks.py, s5)
            from .forks import start_of
            rec = start_of(self.store, pid)
            rec = self.here(rec["id"]) if rec and sent else rec
            if rec and rec.get("machine") != self.machine and rec.get("state") == "ready" and not quiet:
                return [rec]
            why = "" if not rec else f"is on box {rec.get('machine')}" if rec.get("machine") != self.machine \
                else "was removed" if rec.get("state") != "ready" or not os.path.isdir(rec.get("path") or "") else ""
            if why and not quiet:
                raise CopyError(f"the copy of the fork's starting files {why}")
            if rec and not why:
                out.append(rec)
        return out

    def make(self, c: dict) -> dict:
        from .aggregate import work_type_of

        base = copies_dir()
        if not base:
            raise CopyError("COPIES_DIR is not set in this machine's .env (a full path, where the copies are kept)")
        pid, sid = c["planId"], str(c["stepId"])
        plan, pf = {**(self.store.get(f"plans/{pid}") or {}), "id": pid}, self.store.get(f"{FOLDERS}/{pid}") or {}
        folders, skip, live = named(pf), str(pf.get("skip") or ""), text_lines(pf.get("live"))
        starts = self._starts(c)
        away = [x for x in starts if x.get("machine") != self.machine]
        if away:
            raise CopyError(f"the copy of {away[0].get('stepId')} run {away[0].get('run')} is on box {away[0].get('machine')}: press "
                            f"Continue on it and pick box {self.machine}, it is sent here first")
        home = self.home(plan, pf)
        sent = {norm(x["real"]) for s in starts for x in s.get("folders") or []}
        bad = [f"{f}: its real folder is on box {home}, and the copy sent here does not hold it" for f in folders if norm(f) not in sent] if home \
            else [w for f in folders if (w := refused_folder(f, self.roots, base))]
        if bad:
            raise CopyError("; ".join(bad))
        share = self.runs.claims.next_run if self.runs.claims is not None else None
        root = results.root_run(self.store, c["id"])
        res = results.ensure(self.store, pid, sid, root, self.machine, c.get("sessionId") or "", share=share)
        rid, run = res["id"], int(res.get("run") or 0)
        wt = self.work_type(plan) if home else work_type_of(plan.get("cwd") or folders[0], self.roots)
        safe = re.sub(r"[^A-Za-z0-9_-]", "-", sid)[:20]
        path = os.path.join(base, wt, pid[:8], f"{safe}-run{run}")
        old = self.store.get(f"{COLL}/{rid}") or {}
        if old.get("path") and under(old["path"], base) and norm(old["path"]) != norm(base) and os.path.isdir(old["path"]):
            rmtree(old["path"])  # a copy this bridge began and did not finish (state making or failed, checked by of_command)
            path = old["path"]
        n = 2
        while os.path.exists(path):
            path, n = os.path.join(base, wt, pid[:8], f"{safe}-run{run}-{n}"), n + 1
        branch = f"plan-{pid[:8]}-{safe}-run-{run}"
        rec = {"id": rid, "planId": pid, "stepId": sid, "run": run, "runId": root, "machine": self.machine, "path": path,
               "state": "making", "createdAt": now_iso(), "folders": [], "live": live, "checks": [], "start": [x["id"] for x in starts],
               **({"home": home} if home else {})}
        self.store.put_many({f"{COLL}/{rid}": rec})
        t0 = time.time()
        try:
            rec = self._fill(rec, plan, folders, skip, live, branch, starts[0] if starts else None)
            if len(starts) > 1:
                from . import joins
                rec["merge"] = [joins.join(self, rec, x, skip) for x in starts[1:]]
                for x, m in zip(starts[1:], rec["merge"]):  # one room order per join (orders.py)
                    orders.note(self.store, orders.ROOM, "join",
                                f"Joined {starts[0].get('stepId')} run {starts[0].get('run')} with {x.get('stepId')} run {x.get('run')} for step {sid}",
                                f"the run starts from both results: {len(m['taken'])} files taken, {len(m['merged'])} merged line by line, "
                                f"{len(m['clashes'])} with clashes left for the run to settle, {len(m['beside'])} kept beside",
                                plan=pid, step=sid, session=c.get("sessionId") or "", run=c["id"], machine=self.machine,
                                changes={"set": {f"{COLL}/{rid}": {"merge": rec["merge"]}}})  # event sourced: the joins are the order's change
            self._manifest(rec, skip)
            rec = {**rec, "state": "ready", "seconds": round(time.time() - t0, 2), "error": None}
        except Exception as e:
            self.store.update(f"{COLL}/{rid}", {"state": "failed", "error": redact(str(e), 600)})
            raise
        self._guard_files(rec, plan)
        self.store.put_many({f"{COLL}/{rid}": rec})
        results.set_copy(self.store, rid, {"machine": self.machine, "path": path, "cwd": rec["cwd"]})
        return rec

    def _fill(self, rec: dict, plan: dict, folders: list[str], skip: str, live: list[str], branch: str, start: dict | None = None) -> dict:
        todo, need = [], 0
        at = {norm(x["real"]): x["copy"] for x in (start or {}).get("folders") or []}
        for f in folders:
            src = at.get(norm(f), f)  # the chosen result's copy of it; a folder named since: the real one
            files, links = taken(src, skip, live)
            need += sum(os.path.getsize(lp(os.path.join(src, x))) for x in files)
            todo.append((f, src, top_of(src), files, links))
        os.makedirs(rec["path"], exist_ok=True)
        free = shutil.disk_usage(rec["path"]).free
        if free - need < FREE_LEFT:
            raise CopyError(f"the plan's folders are {size(need)} and {rec['path'][:2]} has {size(free)} free; "
                            f"{size(FREE_LEFT)} must stay free (a skip file leaves files out)")
        tops: dict[str, str] = {}
        rows = []
        for f, src, top, files, links in todo:
            unit = top or src
            if norm(unit) not in tops:
                name = os.path.basename(unit.rstrip("\\/")) or "folder"
                dest, n = os.path.join(rec["path"], name), 2
                while os.path.exists(dest):
                    dest, n = os.path.join(rec["path"], f"{name}-{n}"), n + 1
                os.makedirs(dest)
                tops[norm(unit)] = dest
            dest = tops[norm(unit)]
            rel = os.path.relpath(os.path.realpath(src), os.path.realpath(unit)) if top else "."
            to = dest if rel == "." else os.path.join(dest, rel)
            n = copy_files(src, to, files)
            rows.append({"real": f, "copy": to, "git": bool(top), "branch": branch if top else "", "files": len(files),
                         "bytes": n, "links": links[:50]})
        for top in dict.fromkeys(t for _, _, t, _, _ in todo if t):
            only = [os.path.relpath(os.path.realpath(f), os.path.realpath(top)).replace(os.sep, "/") for _, f, t, _, _ in todo if t == top]
            give_git(top, tops[norm(top)], branch, ["" if o == "." else o for o in only])
        cwd = plan.get("cwd") or ""
        home = next((r for r in rows if cwd and under(cwd, r["real"])), None)
        first = next((x["copy"] for x in (start or {}).get("folders") or [] if x["real"] == rows[0]["real"]), "")
        if rec.get("home") and first and under(start["cwd"], first):  # another box's paths: where the sent copy starts
            at = os.path.join(rows[0]["copy"], os.path.relpath(os.path.realpath(start["cwd"]), os.path.realpath(first)))
            start = os.path.normpath(at) if os.path.isdir(at) else rows[0]["copy"]
        elif home:
            at = os.path.join(home["copy"], os.path.relpath(os.path.realpath(cwd), os.path.realpath(home["real"])))
            start = os.path.normpath(at) if os.path.isdir(at) else home["copy"]
        else:
            start = rows[0]["copy"] if len(rows) == 1 else rec["path"]
        return {**rec, "folders": rows, "cwd": start, "files": sum(r["files"] for r in rows),
                "bytes": sum(r["bytes"] for r in rows), "total": self._size(rec["path"])}

    @staticmethod
    def _size(path: str) -> int:
        n = 0
        for d, _, fs in os.walk(lp(path)):
            for f in fs:
                try:
                    n += os.lstat(os.path.join(d, f)).st_size
                except OSError:
                    pass
        return n

    def _manifest(self, rec: dict, skip: str) -> None:
        """Each file's hash as the run found it, by real folder: what the run changed is told from it (puts.py, joins.py)."""
        self.data.mkdir(parents=True, exist_ok=True)
        m = {f["real"]: hashes(f["copy"], skip, rec["live"]) for f in rec["folders"]}
        self._file(rec["id"], "start").write_text(json.dumps(m), encoding="utf-8")

    def manifest(self, rid: str) -> dict[str, dict[str, str]] | None:
        f = self._file(rid, "start")
        return json.loads(f.read_text(encoding="utf-8")) if f.is_file() else None

    def line(self, rec: dict) -> list[dict]:
        """The copy and those it grew from, nearest first (a join has several)."""
        out, todo, seen = [], [rec], set()
        while todo:
            x = todo.pop(0)
            if x["id"] in seen:
                continue
            seen.add(x["id"])
            out.append(x)
            todo += [y for s in x.get("start") or [] if (y := self.store.get(f"{COLL}/{s}"))]
        return out

    def manifests(self, rec: dict) -> tuple[list[dict], list[dict]]:
        """What the copy's line started from: (every start, the first ones). A fork's starting copy brings what the line it
        was copied from started from (forks.py)."""
        starts, roots = [], []
        for x in self.line(rec):
            m = self.manifest(x["id"])
            f = self._file(x["id"], "line")
            old = json.loads(f.read_text(encoding="utf-8")) if x.get("fork") and f.is_file() else None
            if m is not None:
                starts.append(m)
            if old:
                starts += old["starts"]
                roots += old["roots"]
            elif m is not None and not x.get("start"):
                roots.append(m)
        return starts, roots

    def _file(self, rid: str, kind: str) -> Path:
        return self.data / f"{re.sub(r'[^A-Za-z0-9_-]', '-', rid)}.{kind}.json"

    def _guard_files(self, rec: dict, plan: dict) -> None:
        self.data.mkdir(parents=True, exist_ok=True)
        guard = self._file(rec["id"], "guard")
        live = [] if rec.get("home") else [os.path.join(f["real"], x) for f in rec["folders"] for x in self._live_paths(f["real"], rec["live"])]
        guard.write_text(json.dumps({"real": [f["real"] for f in rec["folders"]], "copy": rec["path"], "live": live,
                                     "pairs": [[f["real"], f["copy"]] for f in rec["folders"]]}), encoding="utf-8")
        py = sys.executable.replace("pythonw.exe", "python.exe").replace("\\", "/")
        script = str(Path(__file__).with_name("copyguard.py")).replace("\\", "/")
        hook = {"type": "command", "command": f'"{py}" -I "{script}" "{str(guard).replace(chr(92), "/")}"', "timeout": 60}
        settings = {"hooks": {"PreToolUse": [{"matcher": "*", "hooks": [hook]}]}}
        if plan.get("cwd") and not rec.get("home"):
            settings["autoMemoryDirectory"] = project_memory(plan["cwd"]).replace("\\", "/")
        self._file(rec["id"], "settings").write_text(json.dumps(settings), encoding="utf-8")

    @staticmethod
    def _live_paths(real: str, live: list[str]) -> list[str]:
        """Each live file that is in the folder, by its path in it (a bare name: wherever it is)."""
        names = [x for x in live if not os.path.isabs(x) and "/" not in x and "\\" not in x]
        out = [os.path.relpath(x, real) for x in live if os.path.isabs(x) and under(x, real)]
        out += [x for x in live if not os.path.isabs(x) and ("/" in x or "\\" in x)]
        if names:
            want = {os.path.normcase(n) for n in names}
            for d, ds, fs in os.walk(real):
                ds[:] = [x for x in ds if x not in (".git", "node_modules") and not is_link(os.path.join(d, x))]
                out += [os.path.relpath(os.path.join(d, f), real) for f in fs if os.path.normcase(f) in want]
        return list(dict.fromkeys(out))

    def guard_args(self, cwd: str, rid: str = "") -> list[str]:
        """claude's arguments for a session of a copy (it starts in it, or rid is its copy); [] elsewhere. A copy with no
        guard file starts nothing."""
        rec = self.store.get(f"{COLL}/{rid}") if rid else self.of_cwd(cwd)
        if not rec:
            return []
        f = self._file(rec["id"], "settings")
        if not f.is_file():
            raise OSError(f"the copy {rec['path']} has no guard file")
        return ["--settings", str(f)]

    def note(self, rec: dict) -> str:
        """What a run is told about its copy, before its message."""
        lines = [f"- {f['real']} -> {f['copy']}" + (f" (git branch {f['branch']})" if f["git"] else "") for f in rec["folders"]]
        live = [f"- {p}" for p in json.loads(self._file(rec["id"], "guard").read_text(encoding="utf-8"))["live"]]
        return ("<run-copy>\nThis run works in its own copy of the plan's folders (plan 765e20f1 s2). Work only in the copy; a "
                "write to a real folder is refused and its files are hashed before and after the run. Its files reach the real "
                "folder only by the owner's button. Files git or the skip file ignores (node_modules, .env, builds) are not in "
                "the copy. Name files by their full path in the copy.\nReal -> copy:\n" + "\n".join(lines)
                + ("\nCommit in the copy and push only its branch; main is never pushed from here." if any(f["git"] for f in rec["folders"]) else "")
                + self._start_note(rec)
                + (f"\nThe real folders are on box {rec['home']}, not on this one. Live files there ({', '.join(rec['live'])}): add lines, "
                   "or read one, with the live_file tool of agent-inbox." if rec.get("home") and rec.get("live") else "")
                + ("\nLive files, written at their real path:\n" + "\n".join(live) if live else "") + "\n</run-copy>\n\n")

    def _start_note(self, rec: dict) -> str:
        src = [self.store.get(f"{results.COLL}/{x}") or {} for x in rec.get("start") or []]
        if not src:
            return "\nIts files are the real folder's."
        if not any(src):
            f = (self.store.get(f"plans/{rec['planId']}") or {}).get("forkOf") or {}
            return f"\nIts files are the fork's starting files: those of plan {f.get('planId')} {f.get('stepId')} run {f.get('run')}, copied when the fork was made."
        out = "\nIts files are those of " + ", ".join(f"{x.get('stepId')} run {x.get('run')}" for x in src) + "."
        if not rec.get("merge"):
            return out
        from .joins import note
        return out + note(rec, src)

    # --- the real folders, before and after
    def _baseline(self, rec: dict, cid: str) -> None:
        pf = self.store.get(f"{FOLDERS}/{rec['planId']}") or {}
        skip = str(pf.get("skip") or "")
        self.data.mkdir(parents=True, exist_ok=True)
        base = {"at": now_iso(), "skip": skip, "live": rec["live"], "real": {f["real"]: hashes(f["real"], skip, rec["live"]) for f in rec["folders"]
                                                            if os.path.isdir(f["real"]) and not rec.get("home")}}
        self._file(f"{rec['id']}-{cid}", "real").write_text(json.dumps(base), encoding="utf-8")

    def ended(self, c: dict) -> None:
        """A command that worked in a copy ended: the real folders are hashed again, off the bridge's loop."""
        rid = str(c.get("copyId") or "")
        f = self._file(f"{rid}-{c.get('id')}", "real") if rid else None
        if f is None or not f.is_file():
            return
        mine = [x for x in self.store.where("commands", "status", "running") if x.get("copyId") and x.get("id") != c.get("id")]
        t = threading.Thread(target=self._after, args=(rid, dict(c), f, [x["id"] for x in mine]), daemon=True)
        self.ends = [x for x in self.ends if x.is_alive()] + [t]
        t.start()

    def _after(self, rid: str, c: dict, f: Path, others: list[str]) -> None:
        rec_plan = str((self.store.get(f"{COLL}/{rid}") or {}).get("planId") or "")
        try:
            base = json.loads(f.read_text(encoding="utf-8"))
            out, put, n = [], [], 0
            for real, before in base["real"].items():
                now = hashes(real, base["skip"], base["live"]) if os.path.isdir(real) else {}
                n += len(before)
                mine = {x for x in {*before, *now} if before.get(x) != now.get(x)
                        and self.runs.puts.by_button(rec_plan, real, x, now.get(x), str(base.get("at") or ""))}
                put += [f"{real}{os.sep}{x}" for x in sorted(mine)]
                out += [f"{real}{os.sep}{x}" for x in changed(before, now) if x.rsplit(" ", 1)[0] not in mine]
            row = {"commandId": c["id"], "startedAt": c.get("startedAt"), "endedAt": now_iso(), "files": n,
                   "changed": out[:200], "changedCount": len(out), "others": others, "put": put[:200]}
        except Exception as e:  # noqa: BLE001: shown on the copy, never lost
            row = {"commandId": c["id"], "endedAt": now_iso(), "error": redact(str(e), 300), "changed": [], "others": others}
        rec = self.store.get(f"{COLL}/{rid}")
        if rec:
            results._change(self.store, f"{COLL}/{rid}", lambda d: {**(d or rec), "checks": [*((d or rec).get("checks") or []), row][-50:]})
        f.unlink(missing_ok=True)

    # --- closing a plan
    def scan(self) -> list[str]:
        """Closing a plan is at once; then a question lists its copies (the owner: "Close at once, ask after.")."""
        now = time.time()
        if now < self.next_ask:
            return []
        self.next_ask = now + ASK_EVERY
        by_plan: dict[str, list[dict]] = {}
        for r in self.store.where(COLL, "machine", self.machine):
            if r.get("state") in ("ready", "failed", "making", "sending") and os.path.isdir(r.get("path") or ""):
                by_plan.setdefault(r["planId"], []).append(r)
        log = []
        for pid, rows in by_plan.items():
            plan = self.store.get(f"plans/{pid}")
            mine = [i for i in self.store.where("inbox", "planId", pid) if i.get("copiesGate") and i.get("machine") == self.machine]
            waiting = [i for i in mine if i.get("status") == "open"]
            if plan and plan.get("status") == "open":  # opened again: a question still waiting goes, the copies stay
                for i in waiting:
                    self.store.update(f"inbox/{i['id']}", {"status": "closed", "closedWhy": "the plan was opened again"})
                    log.append(f"{i['id']}: plan {pid} opened again, its copies stay")
                if any(r.get("askedAt") for r in rows):
                    for r in rows:
                        if r.get("askedAt"):
                            self.store.update(f"{COLL}/{r['id']}", {"askedAt": None})
                continue
            new = [r for r in rows if not r.get("askedAt") and r.get("state") not in ("making", "sending")]
            if not new or not plan and not rows:
                continue
            log.append(self.ask(plan or {"id": pid, "title": "a deleted plan", "current": 0}, pid, new))
        return log

    def busy(self, rec: dict) -> bool:
        return any(c.get("copyId") == rec["id"] for st in ("running", "stopping", "paused") for c in self.store.where("commands", "status", st)) \
            or any(t["thread"].is_alive() and t["rid"] == rec["id"] for t in self.jobs.values()) \
            or bool(self.sends and self.sends.sending(rec["id"])) or self._used(rec["id"])

    def _used(self, rid: str) -> bool:
        """A copy sent here that a run's own copy is being made from."""
        at = rid.partition("@")[0]
        return at != rid and any(t["thread"].is_alive() and at in (self.store.get(f"{COLL}/{t['rid']}") or {}).get("start", [])
                                 for t in self.jobs.values())

    def unsaved(self, rec: dict) -> str:
        """Commits not pushed and changed files not committed, of a copy's git folders."""
        out = []
        for f in {x["copy"]: x for x in rec.get("folders") or [] if x.get("git")}.values():
            if not os.path.isdir(f["copy"]):
                continue
            n = git(f["copy"], "rev-list", "--count", "HEAD", "--not", "--remotes", ok=False).decode().strip()
            base = git(f["real"], "rev-list", "--count", "HEAD", ok=False).decode().strip() if os.path.isdir(f["real"]) else ""
            mine = git(f["copy"], "rev-list", "--count", "HEAD", ok=False).decode().strip()
            pushed = git(f["copy"], "rev-parse", "-q", "--verify", f"refs/remotes/origin/{f['branch']}", ok=False).strip()
            ahead = int(n or 0) if pushed else max(0, int(mine or 0) - int(base or 0))
            dirty = len([x for x in git(f["copy"], "status", "--porcelain", "-z", ok=False).split(b"\0") if x])
            out.append(f"{ahead} commits not pushed, {dirty} files not committed")
        return "; ".join(out) or "no git"

    def _undos(self, rec: dict) -> str:
        n = sum(1 for p in self.store.where("planPuts", "resultId", rec["id"]) if p.get("state") == "done" and not p.get("undoneBy"))
        return f"; Undo of {n} puts goes with it" if n else ""

    def ask(self, plan: dict, pid: str, rows: list[dict]) -> str:
        from .forks import label
        rows = sorted(rows, key=lambda r: (r["stepId"], int(r.get("run") or 0)))
        ids = []
        for k in range(0, len(rows), PER_QUESTION):
            part = rows[k:k + PER_QUESTION]
            sizes = {r["id"]: self._size(r["path"]) for r in part}
            lines = [f"- {label(r)} on {self.machine}: {size(sizes[r['id']])}, {r.get('files') or 0} files copied; "
                     f"{self.unsaved(r)}{self._undos(r)}\n  - {r['path']}" for r in part]
            total = size(sum(sizes.values()))
            text = (f"- Plan {pid[:8]} \"{plan.get('title', '')[:120]}\" is closed; its runs' copies are still on {self.machine}\n"
                    f"- {len(part)} copies, {total}; results, reports and the files attached to them stay\n"
                    "- What is not pushed and not attached to a report is gone after a yes\n" + "\n".join(lines))
            opts = [{"label": REMOVE, "detail": f"Only the {len(part)} listed: {total}", "differs": "The listed copies are deleted",
                     "example": {"type": "text", "draft": "Removed:\n" + "\n".join(label(r) for r in part)}},
                    {"label": KEEP, "detail": "Nothing is deleted", "differs": "Every copy stays",
                     "example": {"type": "text", "draft": "Kept: every copy, at its path."}}]
            iid = uuid.uuid4().hex[:20]
            at = now_iso()
            self.store.put_many({f"inbox/{iid}": {
                "id": iid, "kind": "question", "sessionId": plan.get("sessionId") or "", "machine": self.machine,
                "cwd": plan.get("cwd", ""), "workType": plan.get("workType", ""), "planId": pid,
                "round": int(plan.get("current") or 0), "title": f"Remove {len(part)} copies of the closed plan?", "text": redact(text, 12000),
                "options": opts, "recommended": 0, "files": [], "status": "open", "createdAt": at, "answer": None,
                "route": "owner", "topic": "approval", "copiesGate": [r["id"] for r in part]}})
            for r in part:
                self.store.update(f"{COLL}/{r['id']}", {"askedAt": at})
            if self.runs.push is not None:
                self.runs.push.notify("Question: Remove the closed plan's copies?", f"{len(part)} copies, {total}", f"/?item={iid}", iid)
            ids.append(iid)
        return f"plan {pid} is closed: asked about {len(rows)} copies ({', '.join(ids)})"

    def answer(self, item: dict) -> str:
        """The owner's answer: only the button Remove removes, and only the copies the question listed."""
        iid, choice = item["id"], str((item.get("answer") or {}).get("choice") or "")
        done: dict = {"status": "closed", "deliveredAt": now_iso(), "error": None}
        if choice != REMOVE:
            if choice != KEEP:  # words without a button: nothing is deleted on a guess
                self.store.update(f"inbox/{iid}", {"status": "open", "answer": None, "deliveredAt": None,
                                                   "error": "Nothing was removed: press a button. Your words: "
                                                            + redact(str((item.get("answer") or {}).get("text") or ""), 300)})
                return f"{iid}: no button, nothing removed, open again"
            self.store.update(f"inbox/{iid}", {**done, "copiesDone": {"kept": len(item.get("copiesGate") or [])}})
            return f"{iid}: copies kept"
        plan = self.store.get(f"plans/{item.get('planId')}")
        if plan and plan.get("status") == "open":
            self.store.update(f"inbox/{iid}", {**done, "closedWhy": "the plan was opened again; nothing was removed"})
            return f"{iid}: plan opened again, nothing removed"
        removed, left = [], []
        for rid in item.get("copiesGate") or []:
            why = self.remove(rid)
            (left.append(f"{rid}: {why}") if why else removed.append(rid))
        self.store.update(f"inbox/{iid}", {**done, "copiesDone": {"removed": removed, "left": left},
                                           **({"error": "Not removed: " + "; ".join(left)[:600]} if left else {})})
        for x in left:  # asked again later
            self.store.update(f"{COLL}/{x.split(':')[0]}", {"askedAt": None})
        return f"{iid}: {len(removed)} copies removed, {len(left)} left"

    def remove(self, rid: str) -> str:
        """Removes one copy: everything in its own folder but what reports show (attached files, .plan_data). Returns why
        not, or ""."""
        rec, base = self.store.get(f"{COLL}/{rid}") or {}, copies_dir()
        path = rec.get("path") or ""
        if rec.get("machine") != self.machine or not path or not base:
            return "not on this machine"
        if norm(path) == norm(base) or not under(path, base) or len(Path(norm(path)).relative_to(norm(base)).parts) != 3:
            return "its path is not a copy's folder"
        if self.busy(rec):
            return "a run works in it"
        try:
            keep = self._reported(rec)
            if os.path.isdir(path):
                if keep:
                    self._prune(path, keep)
                else:
                    rmtree(path)
        except OSError as e:
            return f"{type(e).__name__}: {str(e)[:200]}"
        self.store.update(f"{COLL}/{rid}", {"state": "removed", "removedAt": now_iso(), "keptFiles": len(keep)})
        results.set_copy(self.store, rid, {"machine": self.machine, "path": path, "cwd": rec.get("cwd"), "removedAt": now_iso()})
        return ""

    def _reported(self, rec: dict) -> set[str]:
        """The files of the copy that reports show: they stay ("the results and reports stay")."""
        from .filelinks import attached_paths

        path, out = rec["path"], set()
        if hasattr(self.store, "query"):
            found = list(attached_paths(self.store))
        else:
            found = [f for i in self.store.where("inbox", "planId", rec["planId"]) for f in i.get("files") or []]
        found += [f for r in self.store.where("planResults", "planId", rec["planId"]) for f in
                  r.get("files") or []]
        for f in found:
            if f and os.path.isabs(f) and os.path.isfile(lp(f)) and under(f, path) and f"{os.sep}.git{os.sep}" not in os.path.normpath(f):
                out.add(norm(f))
        for d, ds, fs in os.walk(path):
            ds[:] = [x for x in ds if x != ".git"]
            if PLAN_DATA in Path(d).parts:
                out |= {norm(os.path.join(d, f)) for f in fs}
        return out

    @staticmethod
    def _prune(path: str, keep: set[str]) -> None:
        for d, ds, fs in os.walk(path, topdown=False):
            for f in fs:
                p = os.path.join(d, f)
                if norm(p) not in keep:
                    os.chmod(lp(p), stat.S_IWRITE)
                    os.unlink(lp(p))
            if not os.listdir(d):
                os.rmdir(d)
