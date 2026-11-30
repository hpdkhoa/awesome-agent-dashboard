"""The inbox server's start log (the owner's pick, 2026-11-30: "Start log and one retry"). Claude Code gives the server
30 s to start; when it takes longer the run has no inbox_approve and ends at its first permission check. Each start
step writes its line as it happens, so a start that never ends still shows the last step it reached.

<data dir>/inbox-start.log, one line per step: time, pid, session, step, ms since the process began."""
from __future__ import annotations

import os
import time
from datetime import datetime
from pathlib import Path

MAX_BYTES = 1_000_000  # then the older half goes


def process_start() -> float:
    """When this process began (epoch seconds); now when it cannot be read."""
    try:
        import psutil

        return psutil.Process().create_time()
    except Exception:
        return time.time()


class StartLog:
    def __init__(self, path: Path, session: str = "", began: float | None = None):
        self.path, self.session = Path(path), session[:8] or "-"
        self.began = process_start() if began is None else began

    def step(self, name: str) -> None:
        """One line; a log that cannot be written never stops the server."""
        try:
            ms = int((time.time() - self.began) * 1000)
            line = f"{datetime.now().isoformat(timespec='milliseconds')} {os.getpid()} {self.session} {name} {ms} ms\n"
            with open(self.path, "a", encoding="utf-8") as f:
                f.write(line)
        except Exception:
            pass

    def trim(self) -> None:
        """Called once the server is ready, so it never slows a start."""
        try:
            if self.path.stat().st_size > MAX_BYTES:
                lines = self.path.read_text(encoding="utf-8", errors="replace").splitlines(keepends=True)
                self.path.write_text("".join(lines[len(lines) // 2:]), encoding="utf-8")
        except Exception:
            pass
