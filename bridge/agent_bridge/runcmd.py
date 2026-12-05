"""Run commands: the constants, the claude command lines, models and efforts, a run's result and cost.

Split out of runs.py (2026-12-05); runs.py imports every name back, so `from .runs import start_command`
still works.
"""
from __future__ import annotations

import json
import os
import re
import signal
import subprocess
from datetime import datetime, timedelta
from pathlib import Path

from .localrun import LocalRun
from .logs import window_cost
from .planfrom import scoped, system_args
from .search import SearchRun


# B (the owner's picks, 2026-12-02: "Fork only when cache is warm", "Used < 50%", capacity "Both": "a for claude and b
# for local tasks"): the window gate for a Claude fork; local runs keep their resources gate (_resources_wait)
FORK_WINDOW_PCT = 50
FORK_WARM_S = 3600  # Claude Code writes its cache with a 1-hour life (run 5bc21d47: ephemeral_1h_input_tokens)
FORK_RECHECK_S = 60  # a waiting message reads the gate (the window is a web read) at most once a minute


APPROVAL_TOOL = "mcp__agent-inbox__inbox_approve"
STREAM = ["--output-format", "stream-json", "--verbose", "--include-partial-messages"]
NOTE_SECONDS = 20 * 60  # one page's notes
NO_CLI = "No signed-in claude CLI on this machine. Install Claude Code and sign in, or set CLAUDE_BIN."
NO_SESSION = "No conversation found with session ID"  # claude's error when the session's transcript is gone
ORPHAN_NOTE = "Closed: the session is gone (no conversation found), so this answer is not retried."
SESSION_ARG = re.compile(r"^--(?:resume|session-id)(?:=(.+))?$")
LIMIT_MARGIN = 120  # seconds after the reset time before an auto continue, so the limit is surely lifted
CONTINUE_NOTE = ("The last run of this message stopped at the usage limit. Go on with the leftover work from where it "
                 "stopped; do not redo what is already done. The message was:\n\n")
# claude's error when the inbox server did not start in its 30 s, so the run had no approval tool (2026-11-30, run
# 481e6988; the owner's pick: "Start log and one retry")
NO_APPROVAL = f"MCP tool {APPROVAL_TOOL} (passed via --permission-prompt-tool) not found"
RETRY_NOTE = ("The last run of this message ended because the inbox server did not start, at its first permission "
              "check. Go on from where it stopped; check what did land first and do not redo it. The message was:\n\n")
MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
RESETS = re.compile(r"resets\s+(?:([A-Za-z]{3})[a-z]*\s+(\d{1,2}),?\s+(?:at\s+)?)?(\d{1,2})(?::(\d{2}))?\s*([ap]m)", re.I)
CLOSE_PUSH_SECONDS = 180  # i9: a message waiting this long for a session open in the app pushes the owner once
SCAN_SECONDS = 3 # one process scan serves every waiting message and answer of one bridge round
TAIL_BYTES = 256 * 1024  # the end of a session log: enough for its last turn's closing lines
SKIP = {"queue-operation", "frame-link", "api-request", "api-request-shape", "api-request-blob", "attachment",
        "file-history-snapshot", "summary", "custom-title", "last-prompt"}  # lines that are not conversation turns


EFFORTS = ("low", "medium", "high", "xhigh", "max")
# Exact models and efforts, never the CLI's own default (the owner's words, 2026-11-10: "I don't want default option I
# want exact option"; picks: claude-opus-5-5 and medium when nothing else is set). An older alias maps to its exact id.
MODELS = ("claude-fable-5-2", "claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5")
ALIASES = {"fable": "claude-fable-5-2", "opus": "claude-opus-5-5", "sonnet": "claude-sonnet-5-5", "haiku": "claude-haiku-5-5"}
DEFAULT_MODEL, DEFAULT_EFFORT = "claude-opus-5-5", "medium"
MODEL_RE = re.compile(r"^[a-z][a-z0-9.\-]{1,60}$")  # an alias (fable, opus, sonnet, haiku) or a full model name


def model_args(model: str = "", effort: str = "") -> list[str]:
    """--model and --effort for a run (the owner's words, 2026-11-10: "I don't have any choice to select model and
    effort add it"). Empty means the CLI's own default; anything not a model name or effort level is dropped."""
    out: list[str] = []
    if model and MODEL_RE.match(model):
        out += ["--model", model]
    if effort in EFFORTS:
        out += ["--effort", effort]
    return out


def mode_args(mode: str) -> list[str]:
    """Only "auto" changes the mode; anything else stays Manual. Bypass is never passed."""
    return ["--permission-mode", "auto"] if mode == "auto" else []


def start_command(claude: str, prompt: str, session_id: str, mode: str = "manual", model: str = "", effort: str = "",
                  keep: bool = True, kind: str = "", step: str = "") -> list[str]:
    """keep=False: a one-off job whose session is never saved (--no-session-persistence), so it leaves no log and no
    session on the dashboard (the owner's words, 2026-11-10: "A "don't keep the session" tick on Start")."""
    return [claude, "-p", scoped(prompt, kind, step, model), *STREAM, "--session-id", session_id,
            "--permission-prompt-tool", APPROVAL_TOOL, *mode_args(mode), *model_args(model, effort),
            *([] if keep else ["--no-session-persistence"]), *system_args(kind, step)]


# Generated files (the owner's choice, 2026-11-04: "use The project folder and add .gitignore"; approved: named by
# plan id, never overwritten inside a version, kept when a plan is deleted): <project>/.plan_data/<plan id>/v<n>/.
PLAN_DATA = ".plan_data/"


def ensure_plan_data_ignored(cwd: str) -> bool:
    """Adds .plan_data/ to the project's .gitignore when the folder is in a git work tree and the line is missing.
    Only appends a line; returns whether it wrote."""
    folder = Path(cwd)
    if not any((d / ".git").exists() for d in (folder, *folder.parents)):
        return False
    gi = folder / ".gitignore"
    old = gi.read_text(encoding="utf-8", errors="replace") if gi.exists() else ""
    if any(line.strip() in (PLAN_DATA, PLAN_DATA.rstrip("/"), "/" + PLAN_DATA) for line in old.splitlines()):
        return False
    sep = "" if not old or old.endswith("\n") else "\n"
    note = "# Files a plan's Generate makes (agent dashboard), one folder per plan version"
    with gi.open("a", encoding="utf-8") as f:  # appends only: the lines already there are never rewritten
        f.write(f"{sep}\n{note}\n{PLAN_DATA}\n")
    return True


class SpawnFailed(RuntimeError):
    """A run whose process could not start; its row is already marked failed."""


def stdin_prompt(cmd: list[str]) -> tuple[list[str], str | None]:
    """(the command without its prompt, the prompt) for a `claude -p <prompt> ...` command; claude -p reads the prompt
    from stdin when none is given. Any other command comes back as it is, with no prompt."""
    if len(cmd) >= 3 and cmd[1] == "-p" and not cmd[2].startswith("--"):
        return [cmd[0], "-p", *cmd[3:]], cmd[2]
    return cmd, None


def feed_stdin(p, prompt: str) -> None:
    """Writes the prompt to the run's stdin as UTF-8 and closes it (a thread: a full pipe never blocks the loop)."""
    try:
        p.stdin.write(prompt.encode("utf-8"))
        p.stdin.close()
    except (OSError, ValueError, AttributeError):
        pass  # the run already ended; its .err file says why


def message_command(claude: str, message: str, session_id: str, mode: str = "manual", kind: str = "",
                    step: str = "", model: str = "", effort: str = "") -> list[str]:
    """kind: a plan message's kind (qa, goal, step, rule, lesson, action); step: a Run step's step id. Either goes as an
    appended system prompt; a Run step has no kind."""
    return [claude, "-p", scoped(message, kind, step, model), *STREAM, "--resume", session_id,
            "--permission-prompt-tool", APPROVAL_TOOL, *mode_args(mode), *system_args(kind, step),
            *model_args(model, effort)]


GEN_KINDS = ("compare", "featuremap", "productmap", "flow", "stories", "mockup", "numbers", "screenshot",  # web/src/planCheck.ts KINDS
             "diagram", "image", "chart", "data", "docs")  # older orders' kinds, and docs
OWN_KIND = re.compile(r"[a-z0-9][a-z0-9 _-]{0,39}")  # the owner's own kind (planCheck.ts ownKind), e.g. "risk map"
GEN_BY_EXT = {".png": "image", ".jpg": "image", ".jpeg": "image", ".svg": "image", ".webp": "image", ".gif": "image",
              ".csv": "data", ".json": "data", ".html": "mockup", ".htm": "mockup", ".md": "docs"}


def generated_kind(name: str, given: str = "") -> str:
    """A generated file's kind: the kind of the result it came with (the approve order's kinds, the owner's own kinds
    too, 2026-11-16 "Build S4"), else its name's first word when that is a kind (mockup-x.png), else by its type (a
    numbered picture in a subfolder, 1-plans-board-PASS.png, is an image)."""
    if given and OWN_KIND.fullmatch(given):
        return given
    first = name.split("-", 1)[0].lower()
    return first if first in GEN_KINDS else GEN_BY_EXT.get(os.path.splitext(name)[1].lower(), "file")


class _Ended:
    """Stands in for the process of a run whose output file is complete but whose process an earlier bridge owned."""

    def __init__(self, returncode: int):
        self.returncode = returncode

    def poll(self):
        return self.returncode


class _Adopted:
    """Stands in for the process of a run an earlier bridge started that still lives (step i10, the owner's choice,
    2026-11-12: "Adopt live runs"). A restart used to mark it lost, and the plan chain then sent the same step again
    into the same session: 3 claude processes on one session at once, measured 11:49 to 11:51."""

    def __init__(self, proc):
        self.proc, self.pid, self.returncode = proc, proc.pid, None

    def poll(self):
        if self.returncode is None:
            try:
                code = self.proc.wait(timeout=0)
                self.returncode = 0 if code is None else code
            except Exception as e:  # psutil.TimeoutExpired: still running
                if type(e).__name__ != "TimeoutExpired":
                    self.returncode = 1
        return self.returncode


def live_claude(pid, started: str, slack: float = 120.0):
    """The claude process a run's pid names, if it still lives and is that run's own (a claude program created within
    `slack` seconds of the run's startedAt, so a reused pid is never taken). None otherwise."""
    if not pid or not started:
        return None
    try:
        import psutil

        p = psutil.Process(int(pid))
        t = datetime.fromisoformat(started.replace("Z", "+00:00")).timestamp()
        if "claude" in p.name().lower() and abs(p.create_time() - t) <= slack and p.is_running():
            return p
    except Exception:
        return None
    return None


def parse_result(out: str | None) -> dict:
    """claude's JSON result. An "is_error" result carries its message in "result", such as "Not logged in".
    A stream .out (STREAM, step i3) holds one event per line: its result is the last line of type "result"; a run
    still working has none yet ({})."""
    try:
        r = json.loads(out or "{}")
    except ValueError:
        r = None
        for line in reversed((out or "").splitlines()):
            if '"type":"result"' in line.replace(" ", ""):
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                if isinstance(r, dict) and r.get("type") == "result":
                    break
                r = None
        if r is None:
            return {}
    if isinstance(r, dict) and r.get("type") not in (None, "result"):  # a stream .out with one event line so far
        return {}
    return r if isinstance(r, dict) else {}


def run_cost(logs: Path | None, r: dict, c: dict, ended: str, finished: str = "") -> dict:
    """The run's own cost: its messages in the session log between startedAt and its end (logs.window_cost).
    claude's total_cost_usd is the session's running total on a resume (step i1, 2026-11-12: run f2069f82 said
    $1,182.04 for a 2.5-min message; its own messages cost $2.94, the same as the rise of that total since the run
    before it). claude's figure is kept only for a fresh run with no log (a one-off Start keeps no session); a
    message with no log gets no cost rather than a wrong one.
    finished: when claude wrote its result (the .out file's time). The window ends at the earlier of `ended` and
    finished + 5 s: an end written late (run 18442aa6 kept "running" 9 h behind a 429 write) would take in the
    session's later runs. claude's duration_ms is no end: a 22-min run (b0774266) reported 3 s."""
    start = c.get("startedAt") or ""
    if finished:
        try:
            cap = datetime.fromisoformat(finished.replace("Z", "+00:00")) + timedelta(seconds=5)
            ended = min(cap, datetime.fromisoformat(ended.replace("Z", "+00:00"))).isoformat()
        except (ValueError, TypeError):
            pass
    w = window_cost(logs, r.get("session_id") or c.get("sessionId") or "", start, ended)
    if w is not None:
        return {"costUsd": w["costUsd"], "costFrom": "log"}
    if r.get("total_cost_usd") is not None and c.get("action") != "message":
        return {"costUsd": float(r["total_cost_usd"]), "costFrom": "claude"}
    return {}


def reset_time(text: str, after: datetime) -> datetime | None:
    """When the usage limit lifts, from claude's message ("resets 5:30pm (Asia/Ho_Chi_Minh)", or with a date "resets
    Nov 10, 5:30pm"): the first such time after `after`. Claude Code writes it in this PC's own time zone, the zone the
    bridge runs in, so it is read as local time (no time zone data needed). None when the message has no time."""
    m = RESETS.search(text or "")
    if not m:
        return None
    mon, day, h, mi, ap = m.groups()
    hour, minute = int(h) % 12 + (12 if ap.lower() == "pm" else 0), int(mi or 0)
    local = after.astimezone()
    try:
        if mon:
            t = local.replace(month=MONTHS.index(mon.lower()) + 1, day=int(day), hour=hour, minute=minute, second=0,
                              microsecond=0)
            return t if t >= local - timedelta(days=1) else t.replace(year=t.year + 1)
        t = local.replace(hour=hour, minute=minute, second=0, microsecond=0)
    except ValueError:  # a month name or a day that is not real
        return None
    return t if t > local else t + timedelta(days=1)


def folder_ok(folder: str, roots: list[tuple[str, str]]) -> str | None:
    """The work type of folder when it is exactly a registered root, else None."""
    norm = folder.replace("\\", "/").rstrip("/").lower()
    for wt, root in roots:
        if root.replace("\\", "/").rstrip("/").lower() == norm:
            return wt
    return None


def _kill_tree(p: subprocess.Popen) -> None:
    if isinstance(p, (SearchRun, LocalRun)):  # a search or a local run is a thread, not a process
        p.kill()
        return
    if os.name == "nt":
        subprocess.run(["taskkill", "/PID", str(p.pid), "/T", "/F"], capture_output=True,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    else:
        os.killpg(p.pid, signal.SIGTERM)
