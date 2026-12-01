"""Every line the bridge prints, to its own stream (the journal) and to bridge.log (the owner, 2026-12-01: "Write
bridge.log on linux too"): the health panel reads bridge.log (health.py log_errors), and a systemd service wrote the
journal only, so the panel said 0 errors while every sync failed. A log that cannot be written never stops the bridge.
"""

from __future__ import annotations

from pathlib import Path


class Both:
    def __init__(self, stream, log):
        self.stream, self.log = stream, log

    def write(self, text: str) -> int:
        n = self.stream.write(text)
        try:
            self.log.write(text)
        except (OSError, ValueError):
            pass
        return n

    def flush(self) -> None:
        self.stream.flush()
        try:
            self.log.flush()
        except (OSError, ValueError):
            pass

    def __getattr__(self, name):  # isatty, fileno, encoding: the stream's own
        return getattr(self.stream, name)


def to_both(path: Path, out, err):
    try:
        log = open(path, "a", encoding="utf-8", errors="replace", buffering=1)
    except OSError as e:
        print(f"bridge.log is not written: {e}", file=err, flush=True)
        return out, err
    return Both(out, log), Both(err, log)
