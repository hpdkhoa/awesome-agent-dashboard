"""Session state: whether a session is open, where, and whether a turn runs in it, read from its log and the
running processes.

Split out of runs.py (2026-12-05); runs.py imports every name back.
"""
from __future__ import annotations

import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path

from .runcmd import SCAN_SECONDS, SESSION_ARG, SKIP, TAIL_BYTES


def last_turn(path: Path) -> tuple[bool, str, str]:
    """(a turn is still running, the entrypoint of the last turn, its folder) from the end of a session log. A turn ends with the
    assistant's end_turn, the stop hooks' summary, an interrupt, or a slash command's output."""
    with open(path, "rb") as f:
        f.seek(max(0, f.seek(0, 2) - TAIL_BYTES))
        lines = f.read().decode("utf-8", errors="replace").splitlines()
    for line in reversed(lines):
        try:
            d = json.loads(line)
        except ValueError:
            continue  # the cut first line, or a line still being written
        kind = d.get("type")
        if kind in SKIP or kind not in ("user", "assistant", "system"):
            continue
        entry, cwd = d.get("entrypoint") or "", d.get("cwd") or ""
        msg = d.get("message") or {}
        if kind == "system":
            if d.get("subtype") in ("stop_hook_summary", "turn_duration"):
                return False, entry, cwd
            continue
        if kind == "assistant":
            return msg.get("stop_reason") not in ("end_turn", "stop_sequence", "max_tokens", "refusal"), entry, cwd
        content = msg.get("content")
        text = content if isinstance(content, str) else " ".join(
            c.get("text", "") for c in content or [] if isinstance(c, dict))
        # an interrupt ends the turn; a slash command (/login, /model) writes lines but runs no turn
        return not text.lstrip().startswith(("[Request interrupted", "<local-command", "<command-")), entry, cwd
    return False, "", ""


def from_window(entry: str) -> bool:
    """The app, a terminal or an IDE; the bridge's own runs and SDK runs are sdk-*."""
    return bool(entry) and not entry.startswith("sdk")


_scan: tuple[float, list[tuple[str | None, str]] | None] = (0.0, None)


def claude_processes() -> list[tuple[str | None, str]] | None:
    """(session id or None, folder) of each Claude Code session process on this machine: the app's open sessions
    (--resume=<id>) and terminals. Leaves out headless runs (-p, the bridge's own) and the app's own Electron processes.
    None when the process list can't be read."""
    global _scan
    if time.monotonic() - _scan[0] < SCAN_SECONDS:
        return _scan[1]
    try:
        import psutil

        procs, helpers_of = [], set()
        for p in psutil.process_iter(["name"]):
            if not (p.info["name"] or "").lower().startswith("claude"):
                continue
            try:
                args = p.cmdline()
                if any(a.startswith("--type") for a in args):
                    helpers_of.add(p.ppid())  # an Electron helper: its parent is the app itself, not a session
                    continue
                procs.append((p.pid, args, p.cwd()))
            except psutil.Error:
                continue
        out = []
        for pid, args, cwd in procs:
            if pid in helpers_of or "-p" in args or "--print" in args:
                continue
            sid = None
            for i, a in enumerate(args):
                m = SESSION_ARG.match(a)
                if m:
                    sid = m.group(1) or (args[i + 1] if i + 1 < len(args) else None)
                    break
            out.append((sid, cwd))
    except Exception:
        out = None
    _scan = (time.monotonic(), out)
    return out


def session_status(logs: Path | None, session_id: str) -> dict:
    """What the wait rule sees for one session, for the page's "Check now" (the owner's choice, 2026-11-02: "do both"):
    whether a turn runs, where the last turn came from, and since when the app or a terminal has it open."""
    out = {"turn": False, "lastFrom": "", "open": False, "openSince": None, "openIn": None}
    if logs and logs.is_dir():
        for f in logs.glob(f"*/{session_id}.jsonl"):
            out["turn"], out["lastFrom"], cwd = last_turn(f)
            break
        else:
            cwd = ""
    else:
        cwd = ""
    try:
        import psutil

        for p in psutil.process_iter(["name", "create_time"]):
            if not (p.info["name"] or "").lower().startswith("claude"):
                continue
            try:
                args = p.cmdline()
            except psutil.Error:
                continue
            if any(a.startswith("--type") for a in args) or "-p" in args or "--print" in args:
                continue
            sid = next((m.group(1) or (args[i + 1] if i + 1 < len(args) else None)
                        for i, a in enumerate(args) if (m := SESSION_ARG.match(a))), None)
            if sid == session_id:
                where = "app"
            elif sid is None and from_window(out["lastFrom"]) and _same_folder(_cwd(p), cwd):
                where = "terminal"
            else:
                continue
            since = datetime.fromtimestamp(p.info["create_time"], timezone.utc).isoformat()
            if not out["open"] or since < out["openSince"]:
                out.update(open=True, openSince=since, openIn=where)
    except Exception:
        out["open"] = None  # the process list could not be read
    if out["open"] is False:
        out["turn"] = False  # no process holds the session: a log with no turn end is a turn cut off
    return out


def _cwd(p) -> str:
    try:
        return p.cwd()
    except Exception:
        return ""


def _same_folder(a: str, b: str) -> bool:
    return bool(a and b) and os.path.normcase(os.path.normpath(a)) == os.path.normcase(os.path.normpath(b))


def log_wait_reason(logs: Path | None, session_id: str, force: bool = False, procs=claude_processes) -> str | None:
    """"turn" while a turn runs in the session, "app" while it is open in the app or a terminal (unless forced), else
    None. Used for messages (Runs) and for inbox answers (deliver.py)."""
    if logs and logs.is_dir():
        for f in logs.glob(f"*/{session_id}.jsonl"):
            running, entry, cwd = last_turn(f)
            seen = procs()
            held = seen is None or any(sid == session_id for sid, _ in seen) or (
                from_window(entry) and any(sid is None and _same_folder(c, cwd) for sid, c in seen))
            if running and held:
                return "turn"  # a log with no turn end and no process holding the session is a turn cut off
            if force:
                return None
            if seen is None:
                return "app" if from_window(entry) else None
            if held:
                return "app"  # the app runs it, or a terminal with no id in this session's folder may be it
    return None
