"""F10 disk and resource check (plan bf73af63; the step: "free disk, RAM, GPU before a run starts; shown in Health; under
the limit the run waits"; its check: "low disk blocks the run with the number").

measure(): free disk on each drive a run writes to (the run's folder, this bridge's data folder, the user folder where
Claude Code keeps its logs), available RAM, and free GPU memory per card (nvidia-smi; none when there is no NVIDIA card).
low(): the readings under their limits, each as a line with its number and its limit. A run whose check is low waits
("waiting", waitReason "resources") and is checked again on every round of the bridge; it starts once all are above.

Limits, in GB, from the environment: AAD_MIN_DISK_GB (default 5), AAD_MIN_RAM_GB (default 2), AAD_MIN_GPU_GB
(default 0: GPU shown, not gated, since a Claude run uses no GPU). 0 turns a check off.

usage(): what the box, this bridge and each of its runs use now, for the page's status bar; shown only, never a limit.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import threading
import time
from pathlib import Path

GB = 1 << 30
GPU_CACHE_SECONDS = 30
_gpu: tuple[float, list[dict]] = (0.0, [])
USAGE_FRESH = 2  # s: a second page asking right after the first gets the same answer
USAGE_OLD = 60  # s: CPU is measured between two readings; an older first one would give the mean of all that time
_usage_lock = threading.Lock()
_usage: dict = {"at": 0.0, "box": (0.0, 0.0), "cpu": {}, "answer": None}  # cpu: a row's first process (pid, start time) -> the CPU seconds of its tree so far


def limits() -> dict:
    def num(name: str, default: float) -> float:
        try:
            return max(0.0, float(os.environ.get(name, default)))
        except ValueError:
            return default
    return {"diskGB": num("AAD_MIN_DISK_GB", 5), "ramGB": num("AAD_MIN_RAM_GB", 2), "gpuGB": num("AAD_MIN_GPU_GB", 0)}


def drive_of(path: str | Path) -> str:
    p = Path(path).resolve()
    return p.anchor or str(p)


def gpus(clock=time.time) -> list[dict]:
    """Free and total memory of each NVIDIA card, read at most every 30 s (nvidia-smi takes ~0.3 s)."""
    global _gpu
    if clock() - _gpu[0] < GPU_CACHE_SECONDS:
        return _gpu[1]
    out: list[dict] = []
    exe = shutil.which("nvidia-smi")
    if exe:
        try:
            r = subprocess.run([exe, "--query-gpu=name,memory.free,memory.total", "--format=csv,noheader,nounits"],
                               capture_output=True, text=True, timeout=10,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            for line in r.stdout.splitlines():
                name, free, total = [x.strip() for x in line.split(",")]
                out.append({"name": name, "freeGB": round(float(free) / 1024, 2), "totalGB": round(float(total) / 1024, 2)})
        except (OSError, ValueError, subprocess.SubprocessError):
            out = []
    _gpu = (clock(), out)
    return out


def measure(paths: list[str | Path]) -> dict:
    """The readings for a run writing to these paths (each drive once)."""
    import psutil

    disks, seen = [], set()
    for p in paths:
        if not p:
            continue
        d = drive_of(p)
        if d in seen:
            continue
        seen.add(d)
        try:
            u = shutil.disk_usage(d)
        except OSError:
            continue
        disks.append({"drive": d, "freeGB": round(u.free / GB, 2), "totalGB": round(u.total / GB, 1)})
    m = psutil.virtual_memory()
    return {"disks": disks, "ramGB": round(m.available / GB, 2), "ramTotalGB": round(m.total / GB, 1), "gpus": gpus(),
            "limits": limits(), "at": time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime())}


def n(x: float) -> str:
    """A number as written: 33.22, 5, 1000000 (never 1e+06)."""
    return f"{x:.2f}".rstrip("0").rstrip(".")


def low(m: dict) -> list[str]:
    """Each reading under its limit, with its number: "disk K:\\ 3.1 GB free, limit 5 GB"."""
    lim, out = m.get("limits") or limits(), []
    if lim["diskGB"]:
        out += [f"disk {d['drive']} {n(d['freeGB'])} GB free, limit {n(lim['diskGB'])} GB" for d in m["disks"] if d["freeGB"] < lim["diskGB"]]
    if lim["ramGB"] and m["ramGB"] < lim["ramGB"]:
        out.append(f"RAM {n(m['ramGB'])} GB free, limit {n(lim['ramGB'])} GB")
    if lim["gpuGB"]:
        out += [f"GPU {g['name']} {n(g['freeGB'])} GB free, limit {n(lim['gpuGB'])} GB" for g in m["gpus"] if g["freeGB"] < lim["gpuGB"]]
    return out


def run_paths(folder: str, data: Path | None) -> list[str]:
    """Where a run writes: its folder, the bridge's data folder (its .out), the user folder (Claude Code's logs)."""
    return [folder, str(data) if data else "", str(Path.home())]


def _tree(pid: int) -> list:
    """The process and everything it started; [] when it is gone."""
    import psutil
    try:
        p = psutil.Process(pid)
        return [p, *p.children(recursive=True)]
    except (psutil.Error, OSError):
        return []


def _box_cpu() -> tuple[float, float]:
    """The box's CPU seconds so far, busy and in all. Not psutil.cpu_percent: it keeps its last reading per thread, and
    each request is a new thread, so it would say 0."""
    import psutil
    t = psutil.cpu_times()
    total = sum(t) - getattr(t, "guest", 0.0) - getattr(t, "guest_nice", 0.0)  # Linux counts guests in user already
    return total - t.idle - getattr(t, "iowait", 0.0), total


def _read(groups: list[tuple[list[str], int]]) -> list[dict]:
    """Each group's processes now: their CPU seconds so far and their memory. The first group that has a process keeps
    it, so a run's own processes are not counted again under the bridge that started them.
    A child that ended is in its parent's children_user and _system, so a run's many short processes (a build, a test
    suite) count. Not for the bridge itself: a run that ends would land on its row.
    shortcut: Linux only, psutil gives 0 there on Windows and macOS; needs the system's own job accounting to be exact."""
    import psutil
    out, taken = [], set()
    for ids, pid in groups:
        key, cpu, ram, count = None, 0.0, 0, 0
        for p in _tree(pid):
            if p.pid in taken:
                continue
            taken.add(p.pid)
            try:
                with p.oneshot():
                    t = p.cpu_times()
                    key = key or (p.pid, p.create_time())
                    cpu += t.user + t.system + (t.children_user + t.children_system if ids else 0.0)
                    ram += p.memory_info().rss
                    count += 1
            except (psutil.Error, OSError):  # ended meanwhile, or another user's
                continue
        if key:
            out.append({"runs": ids, "key": key, "cpu": cpu, "ram": ram, "count": count})
    return out


def usage(run_pids: dict[str, int]) -> dict:
    """What the box, the bridge and each run use now. CPU is a share of the whole box (all cores = 100), so the rows
    add up to at most the box's own number; memory is resident memory, pages shared by two processes count twice.
    procs: the bridge first (runs []), then one row per run process, the most memory first; one process may serve several runs."""
    import psutil

    by_pid: dict[int, list[str]] = {}
    for cid, pid in run_pids.items():
        by_pid.setdefault(pid, []).append(cid)
    groups = [*((ids, pid) for pid, ids in by_pid.items()), ([], os.getpid())]
    with _usage_lock:
        now = time.monotonic()
        if _usage["answer"] and now - _usage["at"] < USAGE_FRESH:
            return _usage["answer"]
        if not _usage["answer"] or now - _usage["at"] > USAGE_OLD:
            _usage.update(at=now, box=_box_cpu(), cpu={g["key"]: g["cpu"] for g in _read(groups)})
            time.sleep(0.25)
        box, was = _box_cpu(), _usage["box"]
        rows, now = _read(groups), time.monotonic()
        before, span = _usage["cpu"], (now - _usage["at"]) * (psutil.cpu_count() or 1)
        # a run seen for the first time started since the last reading: all its CPU time is new
        procs = [{"runs": g["runs"], "cpuPct": round(min(100.0, 100 * max(0.0, g["cpu"] - before.get(g["key"], 0.0)) / span), 1),
                  "ramGB": round(g["ram"] / GB, 3), "count": g["count"]} for g in rows]
        procs.sort(key=lambda r: (bool(r["runs"]), -r["ramGB"]))
        answer = {"cpuPct": round(min(100.0, max(0.0, 100 * (box[0] - was[0]) / ((box[1] - was[1]) or 1))), 1), "cores": psutil.cpu_count() or 1, "procs": procs}
        _usage.update(at=now, box=box, cpu={g["key"]: g["cpu"] for g in rows}, answer=answer)
        return answer
