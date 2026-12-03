"""Restart and Update get new code first (the owner, 2026-12-03: "restart do git fetch and if update then do git
pull"; d34448d5: "Both buttons", "Skip pull, restart, show why", "main only").

pull(repo) fetches origin/main and fast-forwards the repo to it, only when the repo is on main, has no uncommitted
changes and no commits of its own. Otherwise it pulls nothing and says why; the bridge restarts on the code it has.
It never raises: the answer is one line for restarts.log and the page.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

BRANCH = "main"
FETCH_SECONDS = 60
# pythonw (the Windows task) has no console: without this flag every git call opens a console window
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0


def _git(repo: Path, *args: str, timeout: float = 20) -> tuple[int, str]:
    try:
        p = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, timeout=timeout,
                           stdin=subprocess.DEVNULL, creationflags=NO_WINDOW)
    except (OSError, subprocess.TimeoutExpired) as e:
        return 1, str(e)
    return p.returncode, (p.stdout.strip() or p.stderr.strip())


def _short(text: str) -> str:
    return " ".join(text.split())[:200]


def pull(repo: Path, git=_git) -> dict:
    """{"pulled": bool, "line": why, "from": sha, "to": sha}; pulled is False for up to date and for every skip."""
    code, branch = git(repo, "rev-parse", "--abbrev-ref", "HEAD")
    if code:
        return {"pulled": False, "line": f"not pulled: not a git repo ({_short(branch)})"}
    if branch != BRANCH:
        return {"pulled": False, "line": f"not pulled: on branch {branch}, not {BRANCH}"}
    code, out = git(repo, "fetch", "origin", BRANCH, timeout=FETCH_SECONDS)
    if code:
        return {"pulled": False, "line": f"not pulled: fetch failed ({_short(out)})"}
    code, counts = git(repo, "rev-list", "--left-right", "--count", f"HEAD...origin/{BRANCH}")
    try:
        own, behind = (int(n) for n in counts.split())
    except ValueError:
        return {"pulled": False, "line": f"not pulled: cannot compare with origin/{BRANCH} ({_short(counts)})"}
    if behind == 0:
        return {"pulled": False, "line": f"up to date with origin/{BRANCH}"}
    if own:
        return {"pulled": False, "line": f"not pulled: {own} own commit(s) not on origin/{BRANCH}, {behind} behind"}
    code, dirty = git(repo, "status", "--porcelain", "--untracked-files=no")
    if code or dirty:
        n = len(dirty.splitlines()) if not code else 0
        return {"pulled": False, "line": f"not pulled: {n} uncommitted change(s)" if not code
                else f"not pulled: status failed ({_short(dirty)})"}
    _, before = git(repo, "rev-parse", "--short", "HEAD")
    code, out = git(repo, "merge", "--ff-only", f"origin/{BRANCH}", timeout=FETCH_SECONDS)
    if code:
        return {"pulled": False, "line": f"not pulled: fast-forward failed ({_short(out)})"}
    _, after = git(repo, "rev-parse", "--short", "HEAD")
    return {"pulled": True, "line": f"pulled {behind} commit(s): {before} -> {after}", "from": before, "to": after}
