"""Disk watch (the owner, 2027-01-01, on runs that waited 8.9 h for free disk with no alert: "do alert when there is 20%
capacity left and start the scan then wait for me to come in and manual start the clean job").

Every EVERY seconds the bridge reads the free space of each drive it works on (the work folders, the data folder, the
user folder, TEMP_DIR). When a drive has FREE_PCT or less of its size free, the bridge:
1. pushes one alert to the owner's phone (drive, % free, GB free of GB);
2. starts the Temp clean-up scan (cleanup.py, the same scan as the Bridge health panel button), when TEMP_DIR is set;
3. deletes nothing: the clean stays the owner's own press on the Bridge health panel.
One alert per drive until it climbs back over REARM_PCT free (kept in diskwatch.json in the data folder, so a restart
does not alert again). The state is on the health answer ("diskWatch") for the panel.
"""

from __future__ import annotations

import json
import os
import shutil
import time
from datetime import datetime, timezone
from pathlib import Path

FREE_PCT = 20.0
REARM_PCT = 25.0
EVERY = 300
SCAN_HOURS = 24  # the scan's age box, the Temp clean-up default
GB = 1 << 30


def _iso(t: float) -> str:
    return datetime.fromtimestamp(t, timezone.utc).isoformat(timespec="seconds")


def drive_of(p: str) -> str:
    d = os.path.splitdrive(os.path.abspath(p))[0]
    return (d + "\\") if d else "/"


class DiskWatch:
    def __init__(self, data: Path, paths_fn, cleanup=None, push=None, temp_fn=None, usage_fn=shutil.disk_usage, clock=time.time):
        self.data, self.paths_fn, self.cleanup, self.push = data, paths_fn, cleanup, push
        self.temp_fn, self.usage_fn, self.clock = temp_fn, usage_fn, clock
        self.path = data / "diskwatch.json"

    def _load(self) -> dict:
        try:
            d = json.loads(self.path.read_text(encoding="utf-8"))
            return d if isinstance(d, dict) else {}
        except (OSError, ValueError):
            return {}

    def _save(self, d: dict) -> None:
        try:
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(d, indent=1), encoding="utf-8")
            os.replace(tmp, self.path)
        except OSError:
            pass

    def drives(self) -> dict[str, dict]:
        out: dict[str, dict] = {}
        for p in [*self.paths_fn(), *( [self.temp_fn()] if self.temp_fn else [])]:
            if not p:
                continue
            d = drive_of(str(p))
            if d in out:
                continue
            try:
                u = self.usage_fn(d)
            except OSError:
                continue
            out[d] = {"freeGB": round(u.free / GB, 1), "totalGB": round(u.total / GB, 1),
                      "freePct": round(100.0 * u.free / u.total, 1) if u.total else 100.0}
        return out

    def check(self) -> list[str]:
        """One round: the log lines of what it did (an alert, a scan, a re-arm)."""
        state, lines, now = self._load(), [], self.clock()
        alerts = state.setdefault("alerts", {})
        for d, m in self.drives().items():
            had = alerts.get(d)
            if m["freePct"] > REARM_PCT:
                if had:
                    alerts.pop(d)
                    lines.append(f"disk {d} back to {m['freePct']}% free: the alert is armed again")
                continue
            if had or m["freePct"] > FREE_PCT:
                continue
            said = f"{m['freePct']}% free ({m['freeGB']} GB of {m['totalGB']} GB)"
            scan = self._scan(d)
            body = f"{said}. {scan} The clean waits for you: Bridge health, Temp clean-up."
            sent = 0
            if self.push is not None:
                try:
                    sent = self.push.notify(f"Disk {d} low: {m['freePct']}% free", body, url="/#health", tag=f"disk-{d}")
                except Exception:
                    sent = 0
            alerts[d] = {"at": _iso(now), **m, "scan": scan, "pushed": sent}
            lines.append(f"disk {d} {said}: alert pushed to {sent} device(s); {scan}")
        state["checkedAt"] = _iso(now)
        self._save(state)
        return lines

    def _scan(self, d: str) -> str:
        root = self.temp_fn() if self.temp_fn else ""
        if self.cleanup is None or not root:
            return "No temp folder is set, so no scan started."
        if drive_of(root) != d:
            return f"The temp folder {root} is on another drive; scan not started."
        try:
            got = self.cleanup.answer({"action": "scan", "hours": SCAN_HOURS})
        except Exception as e:  # a failed scan never stops the alert
            return f"The temp scan did not start: {str(e)[:120]}."
        if got.get("error"):
            return f"The temp scan did not start: {str(got['error'])[:120]}."
        return f"The temp scan of {root} started."

    def state(self) -> dict:
        s = self._load()
        return {"freePct": FREE_PCT, "alerts": s.get("alerts") or {}, "checkedAt": s.get("checkedAt")}

    def loop(self) -> None:
        while True:
            try:
                for line in self.check():
                    print(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {line}", flush=True)
            except Exception as e:  # never stops the bridge
                print(f"{time.strftime('%Y-%m-%d %H:%M:%S')} disk watch: {e}", flush=True)
            time.sleep(EVERY)
