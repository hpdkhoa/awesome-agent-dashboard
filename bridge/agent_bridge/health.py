"""The health panel's answer (plan 4672cf3d step i10): POST /health and POST /restart on the file viewer's port,
signed in as the owner, reached by the page through the owner's Cloudflare Tunnel.

The owner's choices, 2026-11-12: "Ping through the tunnel" (the page asks /health every 20 s while it is open, so a
stopped bridge shows red with 0 extra Firestore writes); "Task watchdog" (the Windows task fires every 1 min and starts
the bridge when it is not running, bridge/install-task.ps1); "Load new code" (Update shows the commit the bridge runs
and the repo's commit, and restarts to load it). Since 2026-12-03 Restart and Update first fetch origin/main and
pull it when it is ahead, only on main with a clean tree and no own commits; else they restart on the old code and
say why (gitpull.py; the owner: "restart do git fetch and if update then do git pull"). Restart and Update: "Confirm tap, owner only" (round 2):
the page asks once, the bridge checks the owner's sign-in, writes who and when to restarts.log and bridge.log, and
exits; the task watchdog starts it again within 1 min (the owner's choice, 2026-11-12: "Keep the watchdog only":
a detached start never ran in 4 measured restarts).

Nothing here is stored in Firestore.
"""

from __future__ import annotations

import os
import re
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

TASK = "AgentDashboardBridge"
STAMP = re.compile(r"^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d) (.*)$")
# a bridge error line: the watch loop's "failed, retrying: ..." or a Python error name; a run or chain line that
# reports a failed step is a result, not a bridge error
ERROR = re.compile(r"^failed, retrying|\b\w*(?:Error|Exception)\b|^Traceback")
TAIL_BYTES = 512 * 1024
ERROR_HOURS = 24


def _iso(t: float) -> str:
    return datetime.fromtimestamp(t, timezone.utc).isoformat(timespec="seconds")


def commit_of(repo: Path) -> str:
    """The repo's HEAD commit (short), read from .git without running git: HEAD, its ref file, else packed-refs."""
    g = repo / ".git"
    try:
        head = (g / "HEAD").read_text(encoding="utf-8").strip()
        if not head.startswith("ref: "):
            return head[:7]
        ref = head[5:]
        f = g / ref
        if f.is_file():
            return f.read_text(encoding="utf-8").strip()[:7]
        for line in (g / "packed-refs").read_text(encoding="utf-8").splitlines():
            if line.endswith(" " + ref):
                return line.split()[0][:7]
    except OSError:
        pass
    return ""


def log_errors(log: Path, now: float, hours: float = ERROR_HOURS, keep: int = 5) -> dict:
    """Lines of bridge.log from the last `hours` that say failed or error: their count and the newest `keep`."""
    try:
        with open(log, "rb") as f:
            f.seek(max(0, f.seek(0, 2) - TAIL_BYTES))
            text = f.read().decode("utf-8", "replace")
    except OSError:
        return {"count": 0, "last": [], "hours": hours}
    since = now - hours * 3600
    hits = []
    for line in text.splitlines():
        m = STAMP.match(line)
        if not m or not ERROR.search(m.group(2)):
            continue
        try:
            t = time.mktime(time.strptime(m.group(1), "%Y-%m-%d %H:%M:%S"))
        except ValueError:
            continue
        if t >= since:
            hits.append({"at": _iso(t), "line": m.group(2)[:300]})
    return {"count": len(hits), "last": hits[-keep:], "hours": hours}


WAIT_JOBS_S = 6 * 3600  # a restart waits this long at most for live sessions with background jobs
WAIT_STEP_S = 30

class Health:
    def __init__(self, repo: Path, data: Path, machine: str, runs=None, clock=time.time, exit_fn=None, pull_fn=None,
                 hosts=()):
        self.repo, self.data, self.machine, self.runs, self.clock = repo, data, machine, runs, clock
        from .hostbox import HostBoxes
        self.hostboxes = HostBoxes(hosts, data / "restarts.log")  # STATUS_HOSTS boxes: look and sleep (hostbox.py)
        from .cleanup import TempClean
        self.cleanup = TempClean(data)  # the Temp clean-up section: scan and clean TEMP_DIR (cleanup.py)
        from .cleanup import temp_root
        from .diskwatch import DiskWatch
        # 20% free or less: one phone alert and the temp scan; the clean stays the owner's press (diskwatch.py)
        self.diskwatch = DiskWatch(data, lambda: [p for _, p in getattr(self.runs, "roots", []) or []] + [str(data), str(Path.home())],
                                   self.cleanup, getattr(runs, "push", None), temp_root)
        if pull_fn is None:
            from .gitpull import pull as pull_fn
        self.pull_fn = pull_fn
        self.started = clock()
        self.commit = commit_of(repo)  # the code this process loaded
        self.last_sync = ""
        self.restart_asked: dict | None = None
        self.sleep_fn = time.sleep
        self.exit_fn = exit_fn or (lambda: os._exit(0))

    def synced(self) -> None:
        self.last_sync = _iso(self.clock())

    def answer(self, body: dict | None = None) -> dict:
        now = self.clock()
        repo = commit_of(self.repo)
        going = len(getattr(self.runs, "procs", {}) or {}) if self.runs is not None else 0
        return {
            "alive": True, "machine": self.machine, "pid": os.getpid(), "startedAt": _iso(self.started),
            "uptimeSeconds": int(now - self.started), "runningCommit": self.commit, "repoCommit": repo,
            "newCode": bool(repo and self.commit and repo != self.commit), "lastSync": self.last_sync,
            "runsGoing": going, "errors": log_errors(self.data / "bridge.log", now),
            "lastRestart": last_restart(self.data / "restarts.log"), "at": _iso(now),
            "resources": self.resources(), "usage": self.usage(), "temps": self.temps(), "ollama": self.ollama(),
            "hostBoxes": self.hostboxes.listed(), "diskWatch": self.diskwatch.state(),
        }

    def temps(self) -> dict:
        """Every temperature the box gives (temps.py); shown only, never a limit."""
        from .temps import read
        try:
            return read()
        except Exception as e:
            return {"sensors": [], "missing": [], "error": str(e)[:200]}

    def ollama(self) -> dict:
        """What this box's Ollama is doing (ollamaload.py, the owner's pick "A + C"); shown only, never a limit."""
        from .ollamaload import read
        try:
            return read()
        except Exception as e:
            return {"models": [], "error": str(e)[:200]}

    def resources(self) -> dict:
        """F10: free disk (each work folder's drive, the data folder, the user folder), RAM and GPU, with the limits
        and what is under them now."""
        from .resources import low, measure
        try:
            roots = [p for _, p in getattr(self.runs, "roots", []) or []]
            m = measure([*roots, str(self.data), str(Path.home())])
            return {**m, "low": low(m)}
        except Exception as e:
            return {"error": str(e)[:200]}

    def usage(self) -> dict:
        """What the box, this bridge and each run use now (resources.py usage), for the page's status bar."""
        from .resources import usage
        try:
            procs = list((getattr(self.runs, "procs", None) or {}).items())
            return usage({cid: p.pid for cid, p in procs if getattr(p, "pid", None)})  # a search or local run is a thread
        except Exception as e:
            return {"error": str(e)[:200]}

    def restart(self, body: dict, who: str) -> dict:
        """One confirm tap on the page: body {"confirm": true, "why": "restart" or "update"}. Logs, answers, then exits
        on a short timer so the answer reaches the page first."""
        if body.get("confirm") is not True:
            raise ValueError("confirm the restart on the page")
        why = "update" if body.get("why") == "update" else "restart"
        at = _iso(self.clock())
        try:
            pulled = self.pull_fn(self.repo)
        except Exception as e:  # never stops the restart
            pulled = {"pulled": False, "line": f"not pulled: {str(e)[:200]}"}
        line = (f"{at} {why} asked by {who} on the page; running {self.commit}, repo {commit_of(self.repo)}; "
                f"{pulled['line']}")
        with open(self.data / "restarts.log", "a", encoding="utf-8") as f:
            f.write(line + "\n")
        print(f"{time.strftime('%Y-%m-%d %H:%M:%S')} health {line}", flush=True)
        jobs = self.live_jobs()
        self.restart_asked = {"at": at, "why": why, **({"waitsFor": jobs} if jobs else {})}
        if jobs:  # restartsafe.py: a restart would end these sessions' processes and cut their sub agents
            print(f"{time.strftime('%Y-%m-%d %H:%M:%S')} health {why} waits for {len(jobs)} live session(s) with "
                  f"background jobs: {', '.join(j['sessionId'][:8] for j in jobs)}", flush=True)
        threading.Timer(1.5, self._go).start()
        return {"ok": True, "at": at, "why": why, "pull": pulled["line"], "pulled": pulled["pulled"],
                **({"waitsFor": jobs, "note": f"waits until {len(jobs)} session(s) with sub agents or background "
                                              f"jobs finish (at most {WAIT_JOBS_S // 3600} h), then restarts"}
                   if jobs else {})}

    def live_jobs(self) -> list[dict]:
        """The live session processes with background jobs (sub agents, commands): a restart would cut them."""
        out = []
        for sid, lv in list((getattr(self.runs, "live", None) or {}).items()):
            try:
                if lv.alive() and getattr(lv, "tasks", 0):
                    out.append({"sessionId": sid, "pid": lv.pid, "tasks": lv.tasks})
            except Exception:  # noqa: BLE001
                continue
        return out

    def _go(self) -> None:
        """Exits once no live session has background jobs (the owner, 2027-01-02: "why stopped and why need restart
        all the time?": a restart at 01:53 ended a session's process with 3 sub agents at work), at most WAIT_JOBS_S."""
        start = self.clock()
        while self.live_jobs() and self.clock() - start < WAIT_JOBS_S:
            self.sleep_fn(WAIT_STEP_S)
        self.exit_fn()


def last_restart(path: Path) -> str:
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return ""
    return lines[-1] if lines else ""
