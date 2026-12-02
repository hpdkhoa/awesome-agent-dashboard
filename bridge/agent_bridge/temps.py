"""Temperatures in Bridge health (the owner, 2026-12-02: "for the bridge health, I want to see the temperature too, check
if can do it or not and implement it for both window, linux box and mac as placeholder").

read(): every temperature this box gives a plain user process, each with its kind (cpu, gpu, disk, ram, board), plus
the lines it could not read and why. Shown only, never a limit on a run.

What each system gives (measured 2026-12-02):
- Linux: psutil.sensors_temperatures() (/sys/class/hwmon): CPU (k10temp, coretemp), NVMe, RAM (jc42), the board;
  NVIDIA cards from nvidia-smi.
- Windows: NVIDIA cards from nvidia-smi. CPU and disk need a kernel driver or admin rights (MSAcpi_ThermalZone and
  the disk reliability counters answer "access denied" to the bridge's user); read from LibreHardwareMonitor's WMI
  namespace when it runs. The ACPI thermal zone counter is left out: it is the board's zone, not the CPU, and on the
  owner's box it stays at 28 C (301.0 K) whatever the load.
- macOS: placeholder, nothing read yet (CPU and GPU need powermetrics as root or the SMC).
Read at most every 30 s.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import time

CACHE_SECONDS = 30
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
LHM_RETRY_SECONDS = 600  # no LibreHardwareMonitor: asked again after 10 min (two PowerShell starts cost ~0.7 s)
_cache: tuple[float, dict] = (0.0, {})
_no_lhm = 0.0

# psutil chip name -> kind
CHIPS = {"k10temp": "cpu", "coretemp": "cpu", "zenpower": "cpu", "cpu_thermal": "cpu", "nvme": "disk",
         "drivetemp": "disk", "jc42": "ram", "spd5118": "ram", "amdgpu": "gpu", "nouveau": "gpu"}
LHM_KINDS = {"cpu": "cpu", "gpu": "gpu", "hdd": "disk", "ssd": "disk", "nvme": "disk", "memory": "ram"}


def _sensor(name: str, kind: str, c: float, high: float | None = None) -> dict:
    s = {"name": name, "kind": kind, "c": round(float(c), 1)}
    if high and 0 < high < 150:  # nvme's unset alarm reads 65261.8
        s["highC"] = round(float(high), 1)
    return s


def nvidia() -> list[dict]:
    exe = shutil.which("nvidia-smi")
    if not exe:
        return []
    try:
        r = subprocess.run([exe, "--query-gpu=name,temperature.gpu,temperature.gpu.tlimit", "--format=csv,noheader,nounits"],
                           capture_output=True, text=True, timeout=10, creationflags=NO_WINDOW)
    except (OSError, subprocess.SubprocessError):
        return []
    out = []
    for line in r.stdout.splitlines():
        parts = [x.strip() for x in line.split(",")]
        try:
            c = float(parts[1])
        except (IndexError, ValueError):
            continue
        # tlimit is how far below the slowdown point the card is (C); the slowdown point is c + tlimit
        try:
            high = c + float(parts[2])
        except (IndexError, ValueError):
            high = None
        out.append(_sensor(parts[0], "gpu", c, high))
    return out


def linux(sensors=None) -> tuple[list[dict], list[str]]:
    if sensors is None:
        import psutil
        try:
            sensors = psutil.sensors_temperatures()
        except (AttributeError, OSError):
            sensors = {}
    out, idx = [], {}
    for chip, rows in (sensors or {}).items():
        kind = CHIPS.get(chip, "board")
        for r in rows:
            label = (r.label or "").strip()
            if not label:  # unnamed rows of one chip (two RAM sticks): number them
                idx[chip] = idx.get(chip, 0) + 1
                label = str(idx[chip])
            out.append(_sensor(f"{chip} {label}", kind, r.current, r.high))
    missing = [] if any(s["kind"] == "cpu" for s in out) else ["CPU: no CPU sensor in /sys/class/hwmon (load k10temp or coretemp)"]
    return out, missing


def lhm() -> list[dict] | None:
    """LibreHardwareMonitor's (or OpenHardwareMonitor's) WMI sensors, when it runs; None when neither is there."""
    for ns in ("root/LibreHardwareMonitor", "root/OpenHardwareMonitor"):
        ps = (f"Get-CimInstance -Namespace {ns} -ClassName Sensor -ErrorAction Stop | Where-Object SensorType -eq Temperature"
              " | Select-Object Name,Identifier,Value,Max | ConvertTo-Json -Compress")
        try:
            r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps], capture_output=True,
                               text=True, timeout=15, creationflags=NO_WINDOW)
        except (OSError, subprocess.SubprocessError):
            return None
        if r.returncode or not r.stdout.strip():
            continue
        try:
            rows = json.loads(r.stdout)
        except ValueError:
            continue
        rows = rows if isinstance(rows, list) else [rows]
        out = []
        for x in rows:
            part = str(x.get("Identifier") or "").strip("/").split("/")[0]  # /amdcpu/0/temperature/2 -> amdcpu
            kind = next((k for key, k in LHM_KINDS.items() if key in part.lower()), "board")
            if x.get("Value") is not None:
                out.append(_sensor(str(x.get("Name") or part), kind, x["Value"]))
        return out
    return None


def windows(clock=time.time) -> tuple[list[dict], list[str]]:
    global _no_lhm
    out = lhm() if clock() - _no_lhm >= LHM_RETRY_SECONDS else None
    if out is None:
        _no_lhm = _no_lhm if clock() - _no_lhm < LHM_RETRY_SECONDS else clock()
        return [], ["CPU and disk: Windows gives them to admin or a driver only; run LibreHardwareMonitor to show them"]
    return [s for s in out if s["kind"] != "gpu"], []  # cards come from nvidia-smi once


def read(platform: str = sys.platform, clock=time.time) -> dict:
    global _cache
    if clock() - _cache[0] < CACHE_SECONDS and _cache[1].get("platform") == platform:
        return _cache[1]
    if platform.startswith("linux"):
        sensors, missing = linux()
        sensors += nvidia()  # the NVIDIA driver adds no hwmon chip
    elif platform == "win32":
        sensors, missing = windows(clock)
        sensors = sensors + nvidia()
    elif platform == "darwin":
        sensors, missing = [], ["macOS: placeholder, temperatures not read yet"]
    else:
        sensors, missing = [], [f"{platform}: temperatures not read"]
    t = {"platform": platform, "sensors": sensors, "missing": missing}
    _cache = (clock(), t)
    return t
