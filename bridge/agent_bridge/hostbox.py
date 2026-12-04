"""The Linux box on Bridge health (the owner, 2026-12-03: "how to check what running in Linux box and put it to sleep
manually?"; "I mean on the dashboard not via cli or ssh"; "build it directly in this session without a plan create").

Each STATUS_HOSTS entry (linux=192.168.1.222) is a box with no bridge of its own; this bridge reaches it over SSH with
the owner's own key and ssh config (ssh -o HostName=<host> <name>: the config's Host <name> gives the user and key).
A teammate's bridge brings its own STATUS_HOSTS and keys (dec:244: each one brings their own env and credentials).

look(name): what runs there now, in one SSH call: uptime and load, RAM, the top processes by CPU, the GPU and its
processes, the Ollama models loaded, the Docker containers. Read only.
wake(name): sends a Wake-on-LAN magic packet (the owner's pick, 2026-12-03: "Build Wake + I run setup"; the box's
Wi-Fi card wakes on a magic packet, measured with iw). The address comes from the last look (the default route's
interface: its MAC and broadcast), kept in hostboxes.json in the data folder, so Wake works while the box sleeps.
sleep(name): suspends the box (systemctl suspend through sudo -n, never a password over the wire). The box needs one
sudoers line for that command only (SETUP); without it the answer says so and nothing happens.
"""

from __future__ import annotations

import json
import re
import socket
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
SSH_TIMEOUT = 20
TOP = 12
ARGS_MAX = 160
SUSPEND = "/usr/bin/systemctl suspend"
SETUP = f"echo \"$USER ALL=(root) NOPASSWD: {SUSPEND}\" | sudo tee /etc/sudoers.d/dashboard-suspend"
NAME = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
LOOK = "; ".join([
    "echo @@up", "cat /proc/uptime /proc/loadavg", "nproc",
    "echo @@mem", "free -b | sed -n 2p",
    "echo @@ps", f"ps -eo pid=,pcpu=,pmem=,etimes=,user:20=,args= --sort=-pcpu | head -{TOP}",
    "echo @@gpu", "nvidia-smi --query-gpu=name,utilization.gpu,memory.used,memory.total,temperature.gpu "
                  "--format=csv,noheader,nounits 2>/dev/null",
    "echo @@gpuproc", "nvidia-smi --query-compute-apps=pid,process_name,used_memory --format=csv,noheader,nounits "
                      "2>/dev/null",
    "echo @@ollama", "curl -s -m 3 127.0.0.1:11434/api/ps 2>/dev/null; echo",  # its answer has no newline
    "echo @@docker", "docker ps --format '{{.Names}}\t{{.Image}}\t{{.Status}}' 2>/dev/null",
    "echo @@net", "d=$(ip -4 route show default | awk '{print $5; exit}'); echo $d; cat /sys/class/net/$d/address; "
                  "ip -4 -o addr show dev $d | awk '{for(i=1;i<=NF;i++) if($i==\"brd\") print $(i+1)}'; "
                  "nmcli -g 802-11-wireless.wake-on-wlan c show \"$(nmcli -g GENERAL.CONNECTION d show $d)\" 2>/dev/null",
    "echo @@end",
])
WOL_PORT = 9
MAC = re.compile(r"^[0-9a-f]{2}(:[0-9a-f]{2}){5}$")
# the check runs first and answers at once; the suspend starts 2 s later, detached, so the SSH call ends cleanly
SLEEP = (f"sudo -n -l {SUSPEND} >/dev/null 2>&1 || {{ echo NOSUDO; exit 3; }}; echo OK; "
         f"setsid sh -c 'sleep 2; sudo -n {SUSPEND}' >/dev/null 2>&1 < /dev/null &")


def _iso(t: float) -> str:
    return datetime.fromtimestamp(t, timezone.utc).isoformat(timespec="seconds")


def ssh_run(name: str, host: str, command: str, timeout: float = SSH_TIMEOUT) -> tuple[int, str, str]:
    p = subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=5", "-o", f"HostName={host}", name, command],
                       capture_output=True, text=True, timeout=timeout, creationflags=NO_WINDOW,
                       encoding="utf-8", errors="replace")
    return p.returncode, p.stdout, p.stderr


def sections(out: str) -> dict[str, list[str]]:
    got: dict[str, list[str]] = {}
    cur = None
    for line in out.splitlines():
        if line.startswith("@@"):
            cur = line[2:].strip()
            got[cur] = []
        elif cur is not None and line.strip():
            got[cur].append(line.rstrip())
    return got


def magic(mac: str) -> bytes:
    return b"\xff" * 6 + bytes.fromhex(mac.replace(":", "")) * 16


def send_magic(mac: str, broadcasts: list[str]) -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as so:
        so.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        for b in broadcasts:
            so.sendto(magic(mac), (b, WOL_PORT))


def _num(s: str, kind=float, default=0):
    try:
        return kind(s)
    except (TypeError, ValueError):
        return default


def parse(out: str) -> dict:
    """The look's output, section by section; a missing tool gives an empty section, never an error."""
    s = sections(out)
    up = s.get("up", [])
    upsec = _num((up[0].split() or ["0"])[0]) if up else 0
    load = [_num(x) for x in (up[1].split()[:3] if len(up) > 1 else [])]
    cores = _num(up[2], int) if len(up) > 2 else 0
    mem = (s.get("mem") or [""])[0].split()
    total, used = (_num(mem[1], int), _num(mem[2], int)) if len(mem) > 2 else (0, 0)
    avail = _num(mem[6], int) if len(mem) > 6 else total - used
    procs = []
    for line in s.get("ps", []):
        f = line.split(None, 5)
        if len(f) < 6:
            continue
        procs.append({"pid": _num(f[0], int), "cpu": _num(f[1]), "mem": _num(f[2]), "upS": _num(f[3], int),
                      "user": f[4], "cmd": f[5][:ARGS_MAX]})
    gpus = []
    for line in s.get("gpu", []):
        f = [x.strip() for x in line.split(",")]
        if len(f) >= 5:
            gpus.append({"name": f[0], "usePct": _num(f[1], int), "usedMB": _num(f[2], int),
                         "totalMB": _num(f[3], int), "tempC": _num(f[4], int)})
    gpu_procs = []
    for line in s.get("gpuproc", []):
        f = [x.strip() for x in line.split(",")]
        if len(f) >= 3:
            gpu_procs.append({"pid": _num(f[0], int), "name": f[1], "usedMB": _num(f[2], int)})
    models = []
    try:
        for m in json.loads("".join(s.get("ollama", [])) or "{}").get("models") or []:
            size, vram = int(m.get("size") or 0), int(m.get("size_vram") or 0)
            models.append({"name": m.get("name") or m.get("model") or "?", "sizeGB": round(size / 1e9, 1),
                           "gpuPct": round(100 * vram / size) if size else 0, "until": m.get("expires_at") or ""})
    except (ValueError, AttributeError):
        pass
    net = s.get("net", [])
    mac = net[1].strip().lower() if len(net) > 1 and MAC.match(net[1].strip().lower()) else ""
    wake = {"iface": net[0] if net else "", "mac": mac, "broadcast": net[2] if len(net) > 2 else "",
            "wifiWake": net[3] if len(net) > 3 else ""}
    docker = [dict(zip(("name", "image", "status"), line.split("\t"))) for line in s.get("docker", [])]
    return {"uptimeS": int(upsec), "load": load, "cores": cores, "ramGB": round(avail / 1e9, 1),
            "ramTotalGB": round(total / 1e9, 1), "procs": procs, "gpus": gpus, "gpuProcs": gpu_procs,
            "ollama": models, "docker": docker, "wake": wake, "complete": "end" in s}


class HostBoxes:
    def __init__(self, hosts, log: Path | None = None, run=ssh_run, clock=time.time, send=send_magic,
                 kept: Path | None = None):
        self.hosts, self.log, self.run, self.clock, self.send = list(hosts), log, run, clock, send
        self.kept = kept if kept is not None else (log.parent / "hostboxes.json" if log is not None else None)

    def _known(self) -> dict:
        try:
            return json.loads(self.kept.read_text(encoding="utf-8")) if self.kept else {}
        except (OSError, ValueError):
            return {}

    def _keep(self, name: str, wake: dict) -> None:
        if not self.kept or not wake.get("mac"):
            return
        k = self._known()
        if k.get(name) != wake:
            k[name] = wake
            self.kept.write_text(json.dumps(k, indent=1), encoding="utf-8")

    def listed(self) -> list[dict]:
        return [{"name": n, "host": h} for n, h in self.hosts]

    def _host(self, name: str) -> str:
        for n, h in self.hosts:
            if n == name and NAME.match(n):
                return h
        raise ValueError(f"no box named {name!r} in STATUS_HOSTS")

    def answer(self, body: dict, who: str) -> dict:
        name, action = str(body.get("name", "")), body.get("action")
        if action == "look":
            return self.look(name)
        if action == "wake":
            return self.wake(name, who)
        if action == "sleep":
            if body.get("confirm") is not True:
                raise ValueError("confirm the sleep on the page")
            return self.sleep(name, who)
        raise ValueError("action must be look, wake or sleep")

    def look(self, name: str) -> dict:
        host = self._host(name)
        at = _iso(self.clock())
        try:
            code, out, err = self.run(name, host, LOOK)
        except subprocess.TimeoutExpired:
            return {"name": name, "host": host, "at": at, "ok": False, "error": f"no answer in {SSH_TIMEOUT} s"}
        except OSError as e:
            return {"name": name, "host": host, "at": at, "ok": False, "error": f"ssh did not start: {e}"[:200]}
        if code == 255 or "@@up" not in out:
            return {"name": name, "host": host, "at": at, "ok": False,
                    "error": (err.strip().splitlines() or [f"ssh ended with {code}"])[-1][:200]}
        d = parse(out)
        self._keep(name, d["wake"])
        return {"name": name, "host": host, "at": at, "ok": True, **d}

    def wake(self, name: str, who: str) -> dict:
        host = self._host(name)
        at = _iso(self.clock())
        w = self._known().get(name) or {}
        if not w.get("mac"):
            return {"name": name, "at": at, "ok": False,
                    "error": f"{name}'s address is not known yet: open its section once while it is awake"}
        to = [b for b in dict.fromkeys([w.get("broadcast"), "255.255.255.255"]) if b]
        try:
            self.send(w["mac"], to)
        except OSError as e:
            return {"name": name, "at": at, "ok": False, "error": f"the packet was not sent: {e}"[:200]}
        if self.log is not None:
            with open(self.log, "a", encoding="utf-8") as f:
                f.write(f"{at} wake {name} ({host}, {w['mac']}) asked by {who} on the page\n")
        return {"name": name, "at": at, "ok": True, "mac": w["mac"], "to": to}

    def sleep(self, name: str, who: str) -> dict:
        host = self._host(name)
        at = _iso(self.clock())
        try:
            code, out, err = self.run(name, host, SLEEP)
        except (subprocess.TimeoutExpired, OSError) as e:
            return {"name": name, "at": at, "ok": False, "error": f"ssh failed: {type(e).__name__}"}
        if "NOSUDO" in out:
            return {"name": name, "at": at, "ok": False, "setup": SETUP,
                    "error": f"{name} needs one sudoers line for {SUSPEND}; run the setup line on {name} once"}
        if "OK" not in out:
            return {"name": name, "at": at, "ok": False,
                    "error": (err.strip().splitlines() or [f"ssh ended with {code}"])[-1][:200]}
        if self.log is not None:
            with open(self.log, "a", encoding="utf-8") as f:
                f.write(f"{at} sleep {name} ({host}) asked by {who} on the page\n")
        return {"name": name, "at": at, "ok": True}
