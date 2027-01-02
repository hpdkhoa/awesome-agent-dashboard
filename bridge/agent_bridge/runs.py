"""Starts, messages and stops Claude Code runs the owner asks for on the dashboard (P3 and the message box).

The page writes commands/<id> with action "start" (a registered folder and a prompt), "message" (a message to an
existing session), "plan" (a plan from a session's real record, planfrom.py), "search" (a fast question to Gemini
Flash with Google Search, search.py; plan c5cb9485 s9, the owner's words, 2026-11-14: "Search box go to both send box
and dashboard and count as a run") or "stop" (a run to end). The bridge on the named machine runs the owner's own `claude` CLI:

    start:    claude -p <prompt> <STREAM> --session-id <new id> --permission-prompt-tool <inbox approve>
    message:  claude -p <message> <STREAM> --resume <session> --permission-prompt-tool <inbox approve>

STREAM is `--output-format stream-json --verbose --include-partial-messages` (step i3, the owner's choice,
2026-11-12: "Token stream"): the .out file grows while the run works, so the page shows the running turn
(texts.live); its last line is claude's result, the same object `--output-format json` writes (parse_result).

Both add `--permission-mode auto` when the owner's one setting, meta/runs permissionMode, says "auto" (the owner's
choice, 2026-11-02: "do 1 but it is one setting use for all kinds not set every run"). It covers every kind of run:
starts, plan starts, messages and delivered answers. A command may carry its own mode, "auto" or "manual", which wins
for that run (the owner's pick, 2026-11-13, plan c5cb9485 s2: "Mode per message"; "I want to update the rule because
later in each step I will need to pick the model, the effort and local or claude to use in each step"). Auto lets Claude Code's safety check decide most approvals; the
inbox stays the fallback when the check pauses or an ask rule applies. Any other value is Manual: every approval goes to
the inbox. There is no bypass mode.

A session's state comes from its messages, not from a heartbeat (the owner's model, 2026-11-01: "the session not
sent or completed just count as closed ... when I start the message send then that session become open and wait til
EOB or the done token then the state become closed again"). A message waits ("waiting") while:

- a turn is running in the session: a run of this bridge works in it, or its log has no turn end yet (waitReason
  "turn"); it goes once the turn ends;
- the session is open in the app or a terminal (waitReason "app"): a second process would split the conversation, so
  the page points to Remote Control (the owner's choice "do 1 and 3"). Open is measured, not guessed (the owner's
  choice "do 3"): the desktop app runs one claude process per open session with --resume=<id>. A terminal started
  with plain `claude` shows no id, so a session last used in a terminal counts as open while a claude process without
  an id runs in its folder. When the process list can't be read, a session last used in a window counts as open.
  The owner can send it anyway (force) or cancel it on the page ("do 2 and 3"); a running turn always waits.

An owner's answer that the session did not take live comes here too, as a message with inboxId (deliver.py): it gets
the same wait rule, approvals in the inbox, a push when it ends, and a row in Runs; its outcome is written back on the
inbox item (the owner's choice, 2026-11-02: "build the fix", so a plan stays one session).

Rules from the plan: only folders registered in WORK_ROOTS, a fixed list of actions, the prompt goes to claude as one
argument (never through a shell), permissions stay on: in Manual every approval goes to the owner's inbox, in Auto the
safety check decides first and the inbox is the fallback (never bypass mode),
ANTHROPIC_API_KEY is removed so the run uses the plan (terms T7).

A run cut by the usage limit is "paused", not failed (the owner's words, 2026-11-09: "I need the continue button inside
run tab and session tab to do the leftover work manually"; choice "Continue + auto at reset", note "auto only the last
or the message I choose to auto restart when limit lifted"). "continue" (target) makes the leftover run: a plan from a
session again (its finished pages are kept, _earlier_notes), or a message to the run's session that goes on from where
it stopped. At the reset time the bridge continues by itself every paused run whose reset time it read (the owner's
words, 2026-12-26: "I want the auto continue feature is not a queue, every message will set default to on restart, then
when it is continued the old session need to be stop instead of now I need to manually stop them"; before that day only
the run that paused last did). The owner turns one off or on again with "auto_continue" (target, on). A paused run that
is continued, by the button or by itself, ends as stopped (stoppedBy "continue"): its leftover run carries the work.
"""

from __future__ import annotations

import json
import os
import shutil
import re
import time
from datetime import datetime, timedelta, timezone

from .citejoin import KB_STOP_ASK, join as join_cite, stream_before
from .liveturn import LIVE_FLAGS, NO_TURN_NOTE, Live, LiveRow, copied_to, rest_of_turn

# B (the owner's picks, 2026-12-02: "Fork only when cache is warm", "Used < 50%", capacity "Both": "a for claude and b
# for local tasks"): the window gate for a Claude fork; local runs keep their resources gate (_resources_wait)
FORK_WINDOW_PCT = 50
FORK_WARM_S = 3600  # Claude Code writes its cache with a 1-hour life (run 5bc21d47: ephemeral_1h_input_tokens)
FORK_RECHECK_S = 60  # a waiting message reads the gate (the window is a web read) at most once a minute

import signal
import subprocess
import threading
import uuid
from pathlib import Path

from .aggregate import work_type_of
from .archiver import Archiver
from .handoff import CHOICES, DEFAULT_FRESH_OVER, handoff_hints, handoff_prompt, last_call, open_agents, last_context, should_fresh, should_fresh_idle
from .digest import find_log, write_pages
from .logs import window_cost
from .inbox import KINDS, PLAN_FORMAT, Inbox, format_of, now_iso
from .chain import Chains
from .stepcheck import StepChecks
from .coordinator import Coordinator
from .jobs import Jobs
from .rounds import Rounds
from .firstchunk import FirstChunk
from .otel import Exporter
from .stall import StallWatch
from .stuck import Watchdog
from .askrun import Asks
from . import orders
from .evidence import Evidence
from .glance import Glance
from .boardformat import board_gaps, update_block
from .planfrom import NO_EDITS, mark_quotes, note_command, plan_prompt, scoped, system_args, with_intent
from . import results
from .copies import Copies, CopyError
from . import beside as bs
from .puts import PutError, Puts
from .forks import ForkError, Forks
from .livefiles import LiveFiles
from .sends import Sends
from .endguard import is_step_run
from .cutagents import BLOCK_HEAD, cut_agents, cut_block
from .restartsafe import after_restart, write_live
from .redact import redact
from .results import root_run
from .family import Families, make as make_family
from .search import NO_KEY, SearchRun, settings as search_settings
from .localrun import NO_SERVER, Budgets, LocalModels, LocalRun, gather, server_url, settings as local_settings
from .vllmrun import NO_VLLM, VllmBudgets, VllmRun, list_vllm, vllm_url
from .localtools import AgentRun, Approver, Guard, can_use_tools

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
# a run the bridge lost (a restart, a stall) goes on by itself once (rows 255f590e and 850b41ae, 2026-12-31: they
# ended "lost" and nothing ran them again; only a paused run continued by itself)
LOST_NOTE = ("The bridge lost this run before it ended (a restart or a stall). Go on with the leftover work from where "
             "it stopped; do not redo what is already done. The message was:\n\n")
LOST_TWICE = "The bridge lost this run twice (it was already a rerun of a lost run); it waits for the owner."
MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
RESETS = re.compile(r"resets\s+(?:([A-Za-z]{3})[a-z]*\s+(\d{1,2}),?\s+(?:at\s+)?)?(\d{1,2})(?::(\d{2}))?\s*([ap]m)", re.I)
CLOSE_PUSH_SECONDS = 180  # i9: a message waiting this long for a session open in the app pushes the owner once
SCAN_SECONDS = 3 # one process scan serves every waiting message and answer of one bridge round
TAIL_BYTES = 256 * 1024  # the end of a session log: enough for its last turn's closing lines
SKIP = {"queue-operation", "frame-link", "api-request", "api-request-shape", "api-request-blob", "attachment",
        "file-history-snapshot", "summary", "custom-title", "last-prompt"}  # lines that are not conversation turns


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


BIGJOB_EVERY = 60  # seconds between two reads of the big jobs going (bigjob.py tick)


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
    still working has none yet ({}). A turn the KB Stop hook sent back for its cite lines ends with those lines alone:
    its result is the reply before the hook's ask joined with them (citejoin.py; the owner, 2026-12-30: "fix and push
    with joining the reply solution")."""
    try:
        r = json.loads(out or "{}")
    except ValueError:
        r = None
        lines = (out or "").splitlines()
        for at in range(len(lines) - 1, -1, -1):
            line = lines[at]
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
        if KB_STOP_ASK in (out or "") and isinstance(r.get("result"), str) and not r.get("is_error"):
            # the KB check sent the reply back for its cite lines: the result is that reply and the lines (citejoin.py)
            before = stream_before(lines, at)
            if before:
                r = {**r, "result": join_cite(before, r["result"])}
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
        # tel: the run's token and call counts for the OpenTelemetry export (otel.py), read in the same pass as the cost
        return {"costUsd": w["costUsd"], "costFrom": "log", "tel": run_tel(w, start)}
    if r.get("total_cost_usd") is not None and c.get("action") != "message":
        return {"costUsd": float(r["total_cost_usd"]), "costFrom": "claude"}
    return {}


def run_tel(w: dict, start: str) -> dict:
    """A run's measured telemetry from its window of the session log (logs.window_cost): tokens by kind, the model
    calls (reply messages) and tool calls, and firstReplyMs: from the run's start to its first reply message in the
    log. A log line is written when a message is complete, so this is not the time to the first streamed chunk."""
    tel = {"inputTokens": w.get("input", 0), "outputTokens": w.get("output", 0), "cacheReadTokens": w.get("cacheRead", 0),
           "cacheWriteTokens": w.get("cacheWrite", 0), "modelCalls": w.get("messages", 0), "toolCalls": w.get("toolCalls", 0)}
    try:
        t0 = datetime.fromisoformat(start.replace("Z", "+00:00"))
        ms = round((datetime.fromisoformat(w["firstAt"]) - t0).total_seconds() * 1000)
        if ms >= 0:
            tel["firstReplyMs"] = ms
    except (KeyError, ValueError, TypeError):
        pass
    return tel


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


class Runs:
    """The runs this bridge started, kept in memory while it lives."""

    def __init__(self, store, machine: str, roots: list[tuple[str, str]], claude: str | None, out_dir: Path,
                 popen=subprocess.Popen, logs: Path | None = None, push=None, procs=claude_processes):
        self.store, self.machine, self.roots, self.claude, self.popen = store, machine, roots, claude, popen
        self.logs = logs  # Claude Code's log folder, to see whether a session wrote recently
        self.push = push  # a push.Pusher: tells the owner's phone when a run ended
        self.procs_seen = procs  # which sessions are open in the app or a terminal (injectable for tests)
        self.out_dir = out_dir  # each run's output goes to files, so a long run never blocks on a full pipe
        self.former: set[str] = set()  # the names this box had before (identity.py): runs addressed to them are ours
        self.archiver = Archiver(out_dir / "archiver")  # archiver.py: frees a session open in the app; the same
        # folder as the archiver tools in inbox.py (data_dir()/runs/archiver)
        self.out_dir.mkdir(parents=True, exist_ok=True)
        self.procs: dict[str, subprocess.Popen] = {}
        # A (liveturn.py): a session's claude process that takes the next message on stdin, by session id. live_input
        # turns it on (cli.py); off, each run is one process with one prompt, as before
        self.live: dict[str, Live] = {}
        self.live_input = False
        # B: a message to a session in a working turn runs in a fork of it when the cache is warm (fork_turn)
        self.fork_turns = False
        self.fork_checked: dict[str, float] = {}  # run -> when its fork gate was last read (FORK_RECHECK_S)
        # p16 (the owner's pick, 2026-11-12: "Add step: read once, then listen"): while a message waits for its
        # session's turn, the 5 s step asked Firestore each time for the running run's session and for meta/runs
        # (406 reads in 21 min, measured). Each running run's session is now read once and kept here; meta/runs comes
        # from a listen (prefs_feed, set by cli.py), read once only until the listen's first answer.
        self.sid_of: dict[str, str] = {}
        self.prefs_feed = None  # listen.QueryFeed on meta/runs; None = read the document
        # family.py: the box, runner, model, effort and folder a thread keeps from its first run (the owner, 2026-12-27)
        self.families = Families(store, MODELS, EFFORTS)
        self.fam_fields: dict[str, dict] = {}  # run id -> its family fields, written with its "running" write
        # "new" commands already acted on: a listener snapshot can lag behind our own write, never act twice
        self.acted: set[str] = set()
        self.calm = None  # calm.Calm, set by cli.py watch: the lost-server retry waits for a calm box
        self.reading: dict[str, dict] = {}  # plan commands still reading pages: {"proc": the page run, "stop": bool}
        # paused runs to continue at the reset: {run id: {"due": epoch seconds, "by": "last" | "owner"}}; read from the
        # store once on the first step, so a bridge restart keeps them
        self.auto: dict[str, dict] | None = None
        self.auto_lock = threading.Lock()  # a plan pauses from its reading thread
        self.chains = Chains(store, machine, push)  # chain.py: Run all steps, one step after another
        # step i8: the ticked check command of a step, run by the bridge (stepcheck.py); roots is the same list as
        # self.roots, so a folder added on the page counts at once
        self.checks = StepChecks(store, machine, self.roots, self.chains, push)
        # 8. Evidence: the picture runs and the LLM check runs of a step (evidence.py)
        self.evidence = Evidence(self)
        self.glance = Glance(self)  # s5 glance test scoring (plan 44fc4979)
        # F7: a coordinator question is answered by a fork of the plan's session (coordinator.py)
        self.coordinator = Coordinator(self)
        self.asks = Asks(self)  # askrun.py: the Office card's "Ask: what are you doing?", answered by a fork
        # F9: detached long jobs (jobs.py): the bridge reads their folders and keeps jobs/<id> for the Runs tab
        self.jobs = Jobs(store, machine)
        self.jobs.push = push  # F9 extra: one phone alert when a job ends
        self.rounds = Rounds(self)  # F6: the round budget per plan (rounds.py)
        # F13: a tool call open over N minutes (meta/runs stuckMinutes, default 5) is flagged on its run row and pushed
        self.stuck = Watchdog(self)
        # a running row with no output for N minutes (meta/runs stallMinutes, default 15), no tool call open, no
        # background job and no sub agent at work, or whose process is gone, is ended (stall.py)
        self.stall = StallWatch(self)
        # OpenTelemetry out (otel.py; the owner, 2026-12-23: "build and push the OpenTelemetry work"): each ended run is
        # sent as one trace; off until OTEL_EXPORTER_OTLP_ENDPOINT is set in .env
        self.otel = Exporter(self)
        # the time to each run's first streamed chunk (firstchunk.py; the owner, 2026-12-23: "I also want the fist
        # chunk time too"), kept in the run's tel as firstChunkMs
        self.chunks = FirstChunk(out_dir)
        # F8: claims across boxes (claims.py); set by the CLI when a control plane (Firestore) is reachable
        self.claims = None
        self.agents_work = None  # agentswork.AgentsAtWork, set by cli.py watch: runs that ended with agents at work
        # step i4: a work folder added on the page joins self.roots in place (the same list the sync and the inbox
        # read); on_roots tells the others that keep their own copy (the file viewer); env_path is where WORK_ROOTS lives
        self.on_roots: list = []
        self.copies = Copies(self)  # a folder copy per run (copies.py, plan 765e20f1 s2)
        self.beside = bs.Beside(store, out_dir / "beside", self._log_of)  # Action and Q&A beside running steps (beside.py)
        self.puts = Puts(self.copies)  # Put in real folder, only by the owner's button (puts.py, s3)
        self.forks = Forks(self.copies)  # Fork to a new goal, only by the owner's button (forks.py, s5)
        self.sends = Sends(self)  # a copy sent to another box (sends.py, s9); cli.py gives it this box's address
        self.live_files = LiveFiles(self.copies)  # the real log for runs on other boxes (livefiles.py, s9)
        self.budget = None  # budget.Budget (step i5): set by cli.py; None = no guard (tests, dry runs)
        self.env_path: Path | None = None
        # s3 (plan 1c08f4c2): this machine's Ollama models, published on machines/<machine> (status.own_state)
        self.local_models = LocalModels(lambda: self.env_path, cache=out_dir.parent / "local_models.json")
        # s4: each model's measured context length and characters per token, cached next to the runs folder
        self.budgets = Budgets(out_dir.parent / "local_models.json")

    def forget_lost(self) -> list[str]:
        """On start: runs an earlier bridge on this machine left running. One whose .out already holds claude's
        complete result is finished from that file as if its process had just ended (the owner's choice, 2026-11-08:
        "Finish from the .out file"); the rest can no longer be followed and are lost. Also reads the paused runs that
        continue by themselves at the reset, and the Run all steps chains left on."""
        log = [f"{k}: continues by itself at the reset" for k in self._auto_runs()]
        self.rounds.load()  # F6: the plans with an open round
        lost: list[dict] = []
        for c in self.store.where("commands", "status", "running"):
            if c.get("machine") != self.machine or c["id"] in self.procs:
                continue
            out = self.out_dir / f"{c['id']}.out"
            r = parse_result(out.read_text(encoding="utf-8", errors="replace")) if out.is_file() else {}
            if r.get("result") is not None or r.get("is_error"):
                self.procs[c["id"]] = _Ended(1 if r.get("is_error") else 0)
                log.append(self._finish(c["id"], self.procs[c["id"]]) + " (finished from its .out after a bridge restart)")
                continue
            live = live_claude(c.get("pid"), c.get("startedAt", "")) if c.get("action") in ("start", "message") else None
            if live is None and c.get("liveIn") and c.get("pid"):  # A: a fed or own-turn row: its process began earlier
                first = self.store.get(f"commands/{c['liveIn']}") or {}
                live = live_claude(c.get("pid"), first.get("startedAt", ""))
            stream = self.out_dir / f"{c.get('liveIn') or c['id']}.stream"
            if live is not None and c.get("sessionId") and (c.get("liveIn") or stream.is_file()):
                # A: follow the stream again from where this row's .out ends; stdin is gone, so no message is fed.
                # The process's first row too (the owner, 2026-12-23, on the 36 cut outputs: "fix and push it"): it
                # has no liveIn, its stream is its own <id>.stream; it was followed without a copier, so its .out
                # stopped at the restart and the page showed its output cut (36 runs since 2026-12-02)
                pos = copied_to(stream, out, int(c.get("streamFrom") or 0))
                lv = Live(_Adopted(live), c["sessionId"], stream, self.out_dir, c["id"], (), pos, can_feed=False,
                          begun=out.is_file() and out.stat().st_size > 0)
                lv.cwd = c.get("cwd") or c.get("folder") or ""
                self.live[c["sessionId"]] = lv
                self.procs[c["id"]] = LiveRow(lv, c["id"])
                self.sid_of[c["id"]] = c["sessionId"]
                log.append(f"{c['id']}: live process still running after a bridge restart (pid {live.pid}), followed again")
                continue
            if live is not None:  # i10: keep following it; it ends through _finish like a run this bridge started
                self.procs[c["id"]] = _Adopted(live)
                if c.get("sessionId"):
                    self.sid_of[c["id"]] = c["sessionId"]
                log.append(f"{c['id']}: still running after a bridge restart (pid {live.pid}), followed again")
                continue
            # fix E: the process is gone, but its turn may have ended while no bridge was up: the result then sits in
            # the live process's stream, past what the copier wrote to this row's .out. A fed row with an empty .out
            # is left alone: the next result in the stream may be a notice turn's, not its own.
            stream = self.out_dir / f"{c.get('liveIn') or c['id']}.stream"
            mine = not c.get("liveIn") or (out.is_file() and out.stat().st_size > 0)
            if stream.is_file() and mine and rest_of_turn(stream, out, int(c.get("streamFrom") or 0)):
                r = parse_result(out.read_text(encoding="utf-8", errors="replace"))
                self.procs[c["id"]] = _Ended(1 if r.get("is_error") else 0)
                log.append(self._finish(c["id"], self.procs[c["id"]]) + " (finished from its stream after a bridge restart)")
                continue
            error = "The bridge restarted while this run was going; its result is in the session log."
            self.store.update(f"commands/{c['id']}", {"status": "lost", "endedAt": now_iso(), "error": error})
            lost.append({**c, "status": "lost", "error": error})
            log.append(f"{c['id']}: lost to a bridge restart")
        # the rows just marked lost run again by themselves, one rerun per session (after the .out and stream checks
        # above: a row with its result is finished, never rerun); answers of a row not rerun close as before
        for c, (nid, line) in self._rerun_pass(lost):
            if nid is None:
                self._answer_back(c, {"status": "answered", "error": c["error"]})
            if line:
                log.append(line)
        try:  # restartsafe.py: a session whose process the restart ended while its sub agents worked goes on
            log += after_restart(self, self.out_dir.parent)
        except Exception as e:  # noqa: BLE001: never stops the start
            log.append(f"restart cut check failed: {type(e).__name__}: {str(e)[:200]}")
        log += self.puts.recover()  # a put in a real folder the last end cut half way
        log += self.forks.recover()  # a fork the last end cut half way
        log += self.sends.recover()  # a copy that was being sent here
        return log + self._settle_stopping() + self.chains.resume()  # chain.py: a chain left on goes on with the steps not done

    def _settle_stopping(self) -> list[str]:
        """On start: runs stopped just before an earlier bridge ended, left "stopping" (run edda7d58, 2026-11-30: Stop
        came 2 s before the restart, so its end was never written; the owner's pick "A: All four"). A process still
        alive is killed (the owner pressed Stop); each then ends as stopped through _finish, which frees its claim."""
        log = []
        for c in self.store.where("commands", "status", "stopping"):
            if c.get("machine") != self.machine or c["id"] in self.procs:
                continue
            live = live_claude(c.get("pid"), c.get("startedAt", ""))
            if live is not None:
                _kill_tree(_Adopted(live))
            if not (self.out_dir / f"{c['id']}.out").is_file():  # no output file: nothing for _finish to read
                self._end_stopped(c)
                log.append(f"{c['id']}: stopped (left stopping by a bridge restart, no output)")
                continue
            self.procs[c["id"]] = _Ended(1)
            log.append(self._finish(c["id"], self.procs[c["id"]]) + " (left stopping by a bridge restart)")
        return log

    def _end_stopped(self, c: dict) -> None:
        """Ends a run with no process as stopped: its own claim goes and its step goes back to next."""
        self.store.update(f"commands/{c['id']}", {"status": "stopped", "endedAt": now_iso()})
        if self.claims is not None and c.get("action") in ("message", "start"):
            try:  # the run's own claim only: the session may go on with another run
                self.claims.release_run(c["id"])
            except (Exception, SystemExit):
                pass  # the control plane is down: the next run of the step on this box takes the claim again
        self._step_back(c)
        try:
            results.run_ended(self.store, {**c, "status": "stopped", "endedAt": now_iso()})
            self.copies.ended(c)
        except Exception as e:  # the minutes never stop a run's end from being written
            print(f"minutes not saved for run {c.get('id')}: {redact(str(e), 200)}", flush=True)

    def _step_back(self, c: dict) -> None:
        """A stopped Run step leaves its step "now" with nobody working on it: back to next, with a note, unless another
        run still works on that step. A step already reported (checking, done, failed) stays as reported."""
        try:
            from .endguard import is_step_run

            if not is_step_run(c):
                return
            pid, sid = c["planId"], c["stepId"]
            step = results.step_doc(self.store, pid, sid)
            rid = results.result_id(pid, sid, root_run(self.store, c["id"]))
            mine = self.store.get(f"{results.COLL}/{rid}") or {}
            plan = self.store.get(f"plans/{pid}") or {}
            versions = (mine if mine.get("versions") else step).get("versions") or []
            stopped = {"state": "next", "by": "stop", "at": now_iso(),
                       "reply": f"- Run {c['id'][:8]} was stopped before a report; the step is back to next",
                       "planVersion": int(plan.get("current", 0)),
                       **({"stepV": versions[-1]["stepV"]} if versions and versions[-1].get("stepV") else {})}
            others = [o for status in ("running", "stopping", "paused") for o in self.store.where("commands", "status", status)
                      if o["id"] != c["id"] and o.get("planId") == pid and o.get("stepId") == sid and is_step_run(o)]
            if mine.get("versions"):
                if mine.get("state") != "now":
                    return  # it reported: stays as reported
                shown = step.get("resultId") == rid
                results.save(self.store, pid, sid, rid, stopped)
                if not shown:
                    return
                going = {results.result_id(pid, sid, root_run(self.store, o["id"])) for o in others}
                left = [r for r in results.of_step(self.store, pid, sid) if r["id"] in going and r.get("versions")]
                if left:
                    results.show(self.store, pid, sid, left[-1]["id"],
                                 f"- Run {c['id'][:8]} was stopped; run {left[-1].get('run')} still works on the step", "stop")
                    return
            elif step.get("state") != "now" or others:
                return
            else:
                results.save(self.store, pid, sid, step.get("resultId") or "", stopped)
            if plan.get("activeStep") == sid:
                self.store.update(f"plans/{pid}", {"activeStep": None})
        except Exception as e:  # the step note never stops a run's end from being written
            print(f"step not set back for run {c.get('id')}: {redact(str(e), 200)}", flush=True)

    def _answer_back(self, c: dict, fields: dict) -> None:
        """Writes a delivered answer's outcome on its inbox item, only while the item is still delivering under this
        run's command. An item reopened while the run went (a result edited back to open, F12) or handed to another
        delivery is left alone: the end of a run once closed 3 unread results (find:24; the owner, 2026-11-21:
        "close what is still delivering")."""
        for i in c.get("inboxIds") or ([c["inboxId"]] if c.get("inboxId") else []):
            item = self.store.get(f"inbox/{i}") or {}
            other = item.get("commandId") and c.get("id") and item.get("commandId") != c.get("id")
            if item.get("status") != "delivering" or other:
                continue
            self.store.update(f"inbox/{i}", fields)

    def prefs(self) -> dict:
        """meta/runs, the owner's run settings: from the listen once it answered, else read once now (p16)."""
        rows = self.prefs_feed.current() if self.prefs_feed is not None else None
        if rows is not None:
            return dict(rows[0]) if rows else {}
        return self.store.get("meta/runs") or {}

    def mode(self, c: dict | None = None) -> str:
        """The run's mode, read when a run starts: the command's own "auto" or "manual" (s2, "Mode per message"), else
        the owner's setting in meta/runs. Anything else is Manual; bypass is never passed."""
        own = (c or {}).get("mode")
        if own in ("auto", "manual"):
            return own
        return "auto" if self.prefs().get("permissionMode") == "auto" else "manual"

    def run_with(self, c: dict) -> tuple[str, str]:
        """(model, effort) for a run, always exact. A run that continues a thread (a message, an inbox answer, an ask
        back, a step, a fork, a fresh session, a check) takes its thread's family whole (family.py; the owner,
        2026-12-27: "the child session/run inherit from the parent so no change model effort for a thread of work"); a
        pick the run carries that differs is kept on the row as familyAsked, never used. A new thread (a Start): the
        run's own choice, else this box's own setting (meta/runs boxes.<machine>.claude; the owner, 2026-12-09, "Run
        setting: one or per bridge": "A: per bridge"), else the older one setting for all (meta/runs model, effort),
        else claude-opus-5-5 and medium (the owner's picks, 2026-11-10: "Setting plus a choice on each message"; "I want
        exact option"). A name that is not one of MODELS, or an effort not in EFFORTS, falls to the next in that order.
        A step's own pick no longer wins (the owner, 2026-12-27, "Clash 1: per-step picks": "B. Family wins"). A run on
        another box than the family's moves the family there: the box and folder follow, model and effort stay (the
        owner, 2026-12-27, "Clash 2: box move": "A. Move allowed, family follows")."""
        exact = lambda m: ALIASES.get(str(m or ""), str(m or ""))
        fam = self.families.inherited(c)
        own_m, own_e = exact(c.get("model")), c.get("effort")
        if fam and fam.get("runner", "claude") == "claude" and fam.get("model") in MODELS and fam.get("effort") in EFFORTS:
            model, effort = fam["model"], fam["effort"]
            if fam.get("box") != self.machine:  # the owner moved the thread to this box: the family follows
                fam = {**fam, "box": self.machine, "cwd": c.get("cwd") or c.get("folder") or fam.get("cwd") or ""}
            self._write_family(c, fam, (own_m, own_e), (model, effort))
            return model, effort
        prefs = self.prefs()
        mine = ((prefs.get("boxes") or {}).get(self.machine) or {}).get("claude") or {}
        model = next((m for m in (own_m, exact(mine.get("model")), exact(prefs.get("model"))) if m in MODELS), DEFAULT_MODEL)
        effort = next((e for e in (own_e, mine.get("effort"), prefs.get("effort")) if e in EFFORTS), DEFAULT_EFFORT)
        cid = str(c.get("id") or "")
        root = make_family(self.machine, "claude", model, effort, c.get("folder") or c.get("cwd") or "", cid)
        self._write_family(c, root, (own_m, own_e), (model, effort))
        return model, effort

    def _write_family(self, c: dict, fam: dict, asked: tuple, used: tuple) -> None:
        """The family waits for the run's own "running" write (family_fields), so it costs no extra write; the runs after
        it find it there (family.of_session). A pick the run carried that the family overrode is kept as familyAsked."""
        cid = str(c.get("id") or "")
        if not cid:
            return
        fields: dict = {"family": fam}
        if any(a and a != u for a, u in zip(asked, used)):
            fields["familyAsked"] = {k: a for k, a, u in zip(("model", "effort"), asked, used) if a and a != u}
        if len(self.fam_fields) > 500:  # rows read for a look only (a fork check) never reach a running write
            self.fam_fields.clear()
        self.fam_fields[cid] = fields

    def family_fields(self, c: dict) -> dict:
        """The family fields run_with made for this run, for its "running" write; {} when none."""
        self.families.drop(str(c.get("id") or ""))
        return self.fam_fields.pop(str(c.get("id") or ""), {})

    def step(self, todo: list[dict] | None = None) -> list[str]:
        """Acts on the commands still to do. `todo` comes from the listener (listen.py); without it, ask Firestore."""
        log = self._archiver_reports()
        try:
            self.beside.refresh()  # beside.py: each beside run's guard lists the step runs going now
        except Exception as e:  # noqa: BLE001: a guard not refreshed keeps its last list
            log.append(f"beside guards not refreshed: {redact(str(e), 200)}")
        try:
            log += self._bigjobs()  # bigjob.py: the parts of the big jobs going on this box
        except Exception as e:  # noqa: BLE001: the next round tries again
            log.append(f"big jobs not ticked: {redact(str(e), 200)}")
        if todo is None:
            todo = self.store.where("commands", "status", "new") + self.store.where("commands", "status", "waiting")
        # oldest first: Firestore returns them by document id, so two messages to one session could flip (the owner's
        # choice, 2026-11-02: "do 1": sort by the time sent)
        for c in sorted(todo, key=lambda c: c.get("createdAt") or ""):
            if c.get("machine") != self.machine:
                if c.get("machine") not in self.former:
                    continue
                # addressed to a name this box had before (identity.py): it is ours; the record takes the name now
                self.store.update(f"commands/{c['id']}", {"machine": self.machine})
                c = {**c, "machine": self.machine}
            if c.get("status") == "new":
                if c["id"] in self.acted:
                    continue
                self.acted.add(c["id"])
            action = c.get("action")
            try:
                line = self._act(c, action)
            except SpawnFailed as e:  # the row is already marked failed; the other commands go on
                line = str(e)
            if line:
                log.append(line)
        return self._after_commands(log)

    def wants(self, c: dict) -> bool:
        """A new command for this box that step() has not acted on yet: it ends the wait between two rounds (wake.py)."""
        return (c.get("status") == "new" and (c.get("machine") == self.machine or c.get("machine") in self.former)
                and c.get("id") not in self.acted)

    def _server_wait(self, c: dict) -> str | None:
        """F: the one retry after a lost inbox server (serverRetry) goes only when this box starts Python fast again
        (calm.py); until then it waits (waitReason "server") with the measured start time on its row. Returns None
        to go on, "" while it keeps waiting, or the log line when it starts to wait."""
        if not c.get("serverRetry") or self.calm is None:
            return None
        path = f"commands/{c['id']}"
        go, n = self.calm.ready(c["id"])
        if go:
            self.store.update(path, {"serverWait": {**n, "at": now_iso()}, **({"waitReason": None} if c.get("waitReason") == "server" else {})})
            return None
        if c.get("status") == "waiting" and c.get("waitReason") == "server":
            if (c.get("serverWait") or {}).get("startMs") != n["startMs"]:
                self.store.update(path, {"serverWait": {**n, "at": now_iso()}})
            return ""
        self.store.update(path, {"status": "waiting", "waitReason": "server", "waitingSince": c.get("waitingSince") or now_iso(),
                                 "serverWait": {**n, "at": now_iso()}})
        self._answer_back(c, {"waitReason": "server"})
        return f"{c['id']}: the retry waits until this box starts the inbox server fast again"

    def _act(self, c: dict, action) -> str | None:
        """One command, by its action."""
        if action == "message" and c.get("status") == "new" and not c.get("project") and not c.get("planId"):
            # a message run (an answer on a review, an ask back) works in its parent session's project (projects.inherited)
            from . import projects
            pj = projects.inherited(self.store, c)
            if pj:
                self.store.update(f"commands/{c['id']}", {"project": pj})
                c = {**c, "project": pj}
        return (self._start(c) if action == "start" else self._message(c) if action == "message"
                    else self._stop(c) if action == "stop" else self._job_clear(c) if action == "job_clear" else self._job_stop(c) if action == "job_stop" else self._check(c) if action == "check"
                    else self._plan(c) if action == "plan" else self._approve_generated(c) if action == "approve_generated"
                    else self._delete_plan_files(c) if action == "delete_plan_files"
                    else self._phase(c) if action == "phase"
                    else self._ledger(c) if action == "ledger"
                    else self._projects(c) if action == "projects"
                    else self._bigjob_owner(c) if action == "bigjob"
                    else self._owner_receipt(c) if action == "owner_receipt"
                    else self._step_gate(c) if action == "step_gate"
                    else self._missed(c) if action == "missed"
                    else self.chains.start(c) if action in ("chain", "run_selected")
                    else self.checks.start(c) if action == "step_check"
                    else self.evidence.start(c) if action == "evidence"
                    else self.glance.start(c) if action == "glance"
                    else self.rounds.command(c) if action == "round"
                    else self.coordinator.start(c) if action == "coordinator"
                    else self.asks.start(c) if action == "ask_run"
                    else self._copies_answer(c) if action == "copies_answer"
                    else self._move(c) if action == "move"
                    else self._put(c) if action == "put"
                    else self._fork(c) if action == "fork"
                    else self._add_root(c) if action == "add_root"
                    else self._search(c) if action == "search"
                    else self._local(c) if action == "local"
                    else self._continue(c) if action == "continue" else self._auto_continue(c) if action == "auto_continue"
                    else self._unknown(c))

    def _after_commands(self, log: list[str]) -> list[str]:
        """The rest of a step after the commands: round budget, finished runs, archiver, continues, jobs."""
        try:
            log += self.stuck.scan()
        except Exception as e:  # noqa: BLE001: the watchdog never stops the runs
            log.append(f"stuck call watchdog failed: {type(e).__name__}: {str(e)[:200]}")
        try:
            log += self.otel.scan()
        except Exception as e:  # noqa: BLE001: the export never stops the runs
            log.append(f"OpenTelemetry export failed: {type(e).__name__}: {str(e)[:200]}")
        try:
            log += self.rounds.scan()
        except Exception as e:  # noqa: BLE001: the round count never stops the runs
            log.append(f"round budget failed: {type(e).__name__}: {str(e)[:200]}")
        log += self._live_scan()
        try:
            log += self.stall.scan()
        except Exception as e:  # noqa: BLE001: the stall watch never stops the runs
            log.append(f"stall watchdog failed: {type(e).__name__}: {str(e)[:200]}")
        for cid, p in list(self.procs.items()):
            if p.poll() is not None:
                log.append(self._finish(cid, p))
        log += self._archiver_freed()
        log += self._continue_due()
        try:
            log += self.live_files.scan()
        except Exception as e:  # noqa: BLE001: a live file never stops the runs
            log.append(f"live files failed: {type(e).__name__}: {str(e)[:200]}")
        try:
            log += self.copies.scan()
        except Exception as e:  # noqa: BLE001: the question about a closed plan's copies never stops the runs
            log.append(f"copies scan failed: {type(e).__name__}: {str(e)[:200]}")
        try:
            log += self.jobs.scan()
        except Exception as e:  # noqa: BLE001: a bad job folder never stops the runs
            log.append(f"jobs scan failed: {type(e).__name__}: {str(e)[:200]}")
        return log

    def _auto_runs(self) -> dict[str, dict]:
        """The auto continues; on the first call, read from this machine's paused runs in the store."""
        with self.auto_lock:
            if self.auto is None:
                self.auto = {}
                for c in self.store.where("commands", "status", "paused"):
                    at = c.get("pausedUntilAt")
                    if c.get("machine") == self.machine and c.get("autoContinue") and at and not c.get("continuedBy"):
                        try:
                            self.auto[c["id"]] = {"due": datetime.fromisoformat(at).timestamp() + LIMIT_MARGIN,
                                                  "by": c.get("autoBy") or "default"}
                        except ValueError:
                            pass
            return self.auto

    def _pause(self, cid: str, res: dict, stage: str | None = None, at: datetime | None = None) -> None:
        """A run cut by the usage limit: paused, with the reset time. Every such run continues by itself at the reset,
        with no pick among them (the owner's words, 2026-12-26: "I want the auto continue feature is not a queue, every
        message will set default to on restart"); the owner can turn one off (_auto_continue)."""
        text = str(res.get("result") or "")
        at = at or reset_time(text, datetime.now(timezone.utc))
        auto = self._auto_runs()
        sets = {}  # event sourced (orders.py, the owner 2026-12-09: "Event sourced"): the pause is the order's change
        with self.auto_lock:
            if at is not None:
                auto[cid] = {"due": at.timestamp() + LIMIT_MARGIN, "by": "default"}
        fields = {"status": "paused", "endedAt": now_iso(), "error": redact(text, 300),
                  "pausedUntil": text.partition("resets ")[2].strip() or (at.astimezone().strftime("%H:%M") if at else "the usage limit resets"),
                  "pausedUntilAt": at.isoformat() if at else None,
                  "autoContinue": at is not None, "autoBy": "default" if at else None}
        if stage:
            fields["stage"] = stage
        sets[f"commands/{cid}"] = fields
        c = self.store.get(f"commands/{cid}") or {}
        orders.note(self.store, orders.FIELD, "usage limit", "Paused a run" + (f" of step {c['stepId']}" if c.get("stepId") else ""),
                    (stage or "the usage limit cut it") + (f"; it goes on by itself at {fields['pausedUntil']}" if at else "; no reset time was read"),
                    plan=c.get("planId", ""), step=c.get("stepId") or "", session=c.get("sessionId", ""), run=cid, machine=self.machine,
                    changes={"set": sets})

    def retry_lost_server(self, cid: str, error: str) -> str | None:
        """Sends a run that failed because the inbox server was missing again, once: the new command's id, or None
        (another error, not a start or message, or already the one retry). A second such end fails as any run does."""
        c = self.store.get(f"commands/{cid}") or {}
        if NO_APPROVAL not in (error or "") or c.get("action") not in ("start", "message") or c.get("serverRetry"):
            return None
        return self.continue_run(cid, lost_server=True)[0]

    def rerun_lost(self, cid: str) -> tuple[str | None, str]:
        """A run the bridge lost (a restart, a stall) goes on by itself, once: (the rerun's id or None, a log line).
        The same continue as a paused run's (continue_run, with LOST_NOTE). Never for a row the owner stopped, a fork
        whose parent session is gone, a row whose .out holds its result, a row another rerun of its session already
        covers, or a rerun that was lost again (lostRetry: it waits for the owner)."""
        old = self.store.get(f"commands/{cid}") or {}
        sid = str(old.get("sessionId") or "")
        out = self.out_dir / f"{cid}.out"
        r = parse_result(out.read_text(encoding="utf-8", errors="replace")) if out.is_file() else {}
        # a rerun of this session, or any start or message of it still to run or running (a continue at the reset
        # that waited behind this row), already carries the session on: a second one would resume the same cut sub
        # agents twice (2027-01-02: ghost row 83ee336d, lost to the restart, was rerun as 1d2b540e behind continue
        # 40e780bc; the owner: "you stop the ghost and start the real one, I want no ghost stuck again")
        pending = [o for o in (self.store.where("commands", "sessionId", sid) if sid else [])
                   if o["id"] != cid and o.get("status") in ("new", "waiting", "running", "stopping")
                   and ((o.get("lostRetry") and o.get("continueOf")) or o.get("action") in ("start", "message"))]
        why = ("No such run." if not old else "That run is on another machine." if old.get("machine") != self.machine
               else f"It is {old.get('status')}, not lost." if old.get("status") != "lost"
               else f"Already continued as run {old['continuedBy']}." if old.get("continuedBy")
               else f"Covered by rerun {old['lostCoveredBy']} of its session." if old.get("lostCoveredBy")
               else "Only a start or a message runs again." if old.get("action") not in ("start", "message")
               else "A message with no session." if old.get("action") == "message" and not sid
               else "Its .out holds its result: it is finished, not rerun." if r.get("result") is not None
               else "The owner stopped it." if any(s.get("action") == "stop" for s in self.store.where("commands", "target", cid))
               else f"A fork whose parent session {old['forkOf']} is gone." if old.get("forkOf")
               and find_log(self.logs, str(old["forkOf"])) is None
               else LOST_TWICE if old.get("lostRetry") else "")
        if why == LOST_TWICE:
            self.store.update(f"commands/{cid}", {"error": LOST_TWICE, "lostTwice": True})
        if not why and pending:
            self.store.update(f"commands/{cid}", {"lostCoveredBy": pending[0]["id"]})
            return None, f"{cid}: lost, covered by rerun {pending[0]['id']} of session {sid}"
        if why:
            return None, f"{cid}: lost, not run again: {why}"
        return self.continue_run(cid, lost=True)

    def _rerun_pass(self, lost: list[dict]) -> list[tuple[dict, tuple[str | None, str]]]:
        """The rows one pass marked lost, each with what rerun_lost did. Several rows of one session: one rerun, from
        the newest owner message (a session's own turns, auto "background", ride on it), else the newest row; the
        others are covered by it. Rows that are no run of a session (no start or message) log nothing."""
        def rank(c: dict):
            return (not c.get("auto"), str(c.get("createdAt") or ""))

        order = sorted(lost, key=rank, reverse=True)  # per session the winner comes first, the rest are covered
        done = []
        for c in order:
            nid, line = self.rerun_lost(c["id"])
            row = self.store.get(f"commands/{c['id']}") or c
            done.append(({**c, "error": row.get("error") or c.get("error")},
                         (nid, line if c.get("action") in ("start", "message") else "")))
        return done

    def continue_run(self, target: str, lost_server: bool = False, lost: bool = False) -> tuple[str | None, str]:
        """The leftover run of a paused run (or a failed plan from a session, or a lost run: rerun_lost): (the new
        command's id, a log line or why not). A plan goes again from its session and keeps the finished pages; a start
        or a message goes on in its session; a start whose session never got a log starts again. A message names the
        session's sub agents the usage limit cut (cutagents.py) and says to resume them."""
        old = self.store.get(f"commands/{target}") or {}
        act, status = old.get("action"), old.get("status")
        why = ("No such run." if not old else "That run is on another machine." if old.get("machine") != self.machine
               else f"Already continued as run {old['continuedBy']}." if old.get("continuedBy")
               else "" if status == "paused" or (act == "plan" and status == "failed") or (lost_server and status == "failed")
               or (lost and status == "lost")
               else f"Only a paused run can continue (this one is {status}).")
        if why:
            return None, why
        nid = uuid.uuid4().hex[:20]
        prompt = str(old.get("prompt") or "")
        note = RETRY_NOTE if lost_server else LOST_NOTE if lost else CONTINUE_NOTE
        if act == "plan":
            new = {"action": "plan", **{k: old[k] for k in ("sourceSessionId", "cwd", "goal", "upgradeOf") if k in old},
                   "prompt": prompt if prompt.startswith("Plan from session") else "Plan from session (continued)"}
        elif act == "start" and (not old.get("sessionId") or find_log(self.logs, old["sessionId"]) is None):
            new = {"action": "start", "folder": old.get("folder", ""), "prompt": prompt,
                   **{k: old[k] for k in ("planId", "forkPlan", "ownerText") if old.get("forkPlan") and k in old}}
        else:
            # the message once: no note doubled (a continue of a continue), no cut agents block carried from before
            prompt = prompt.split(f"\n\n{BLOCK_HEAD}\n", 1)[0]
            for n in (CONTINUE_NOTE, RETRY_NOTE, LOST_NOTE):
                if prompt.startswith(n):
                    prompt = prompt[len(n):]
            log = self._log_of(old.get("sessionId", "")) if old.get("sessionId") else None
            block = cut_block(cut_agents(log)) if log else ""
            new = {"action": "message", "sessionId": old.get("sessionId", ""), "cwd": old.get("cwd") or old.get("folder", ""),
                   "prompt": note + prompt + (f"\n\n{block}" if block else ""),
                   **{k: old[k] for k in ("kind", "planId", "stepId", "answerStep", "parentIds", "inboxId", "inboxIds", "ownerText", "generate", "planCheck",
                                          "phaseOrder", "chain", "forkPlan") if k in old}}
        # a retry (lost server) and a rerun (lost run) run the same message again: the run's own picks go with it
        again = {k: old[k] for k in ("model", "effort", "fresh", "mode", "askBackId", "runner", "family") if old.get(k)}
        self.store.put_many({f"commands/{nid}": {"id": nid, "machine": self.machine, "status": "new",
                                                 "createdAt": now_iso(), "continueOf": target, **new,
                                                 **({"serverRetry": True, **again} if lost_server else {}),
                                                 **({"lostRetry": True, **again} if lost else {})}})
        with self.auto_lock:
            (self.auto or {}).pop(target, None)
        # a paused run that went on ends as stopped by itself (the owner's words, 2026-12-26: "when it is continued the
        # old session need to be stop instead of now I need to manually stop them"). Its step is not sent back to
        # next and its end time stays the pause: the leftover run carries the step. A failed run keeps its status.
        self.store.update(f"commands/{target}", {"continuedBy": nid, "autoContinue": False, "autoBy": None,
                                                  **({"status": "stopped", "stoppedBy": "continue"} if status == "paused" else {})})
        # the answers this run carried now ride on the leftover run: _answer_back only writes an item whose commandId
        # is the ending run, so items left on the paused run stayed "delivering" forever (s14, 2026-11-22)
        for i in new.get("inboxIds") or ([new["inboxId"]] if new.get("inboxId") else []):
            item = self.store.get(f"inbox/{i}") or {}
            if item.get("status") == "delivering" and item.get("commandId") == target:
                self.store.update(f"inbox/{i}", {"commandId": nid})
        return nid, f"{target}: continued as {nid}"

    def _continue(self, c: dict) -> str:
        """The Continue button on a run."""
        nid, line = self.continue_run(c.get("target", ""))
        self.store.update(f"commands/{c['id']}", {"status": "done" if nid else "failed", "endedAt": now_iso(),
                                                  **({"continuedAs": nid} if nid else {"error": line})})
        return line if nid else f"{c['id']}: refused, {line}"

    def _auto_continue(self, c: dict) -> str:
        """The owner's pick: continue this paused run at the reset (on), or not (off)."""
        path, target, on = f"commands/{c['id']}", c.get("target", ""), bool(c.get("on"))
        old = self.store.get(f"commands/{target}") or {}
        try:
            at = datetime.fromisoformat(old["pausedUntilAt"]) if old.get("pausedUntilAt") else None
        except ValueError:
            at = None
        why = ("Only a paused run of this machine can continue at the reset." if old.get("status") != "paused"
               or old.get("machine") != self.machine or old.get("continuedBy")
               else "The reset time is unknown: use Continue after the limit lifts." if on and at is None else "")
        if why:
            self.store.update(path, {"status": "failed", "endedAt": now_iso(), "error": why})
            return f"{c['id']}: refused, {why}"
        auto = self._auto_runs()
        with self.auto_lock:
            if on:
                auto[target] = {"due": at.timestamp() + LIMIT_MARGIN, "by": "owner"}
            else:
                auto.pop(target, None)
        self.store.update(f"commands/{target}", {"autoContinue": on, "autoBy": "owner" if on else None})
        self.store.update(path, {"status": "done", "endedAt": now_iso()})
        return f"{c['id']}: {target} {'continues' if on else 'does not continue'} at the reset"

    def _continue_due(self) -> list[str]:
        """Continues the auto runs whose reset time has passed. No store query here: the list is read on the bridge's
        start (forget_lost) or on the first pause."""
        auto, now = self.auto or {}, time.time()
        with self.auto_lock:
            due = [k for k, a in auto.items() if a["due"] <= now]
            for k in due:
                del auto[k]
        log = []
        for k in due:
            nid, line = self.continue_run(k)
            log.append(line + " (auto at the reset)" if nid else f"{k}: no auto continue, {line}")
        return log

    def _add_root(self, c: dict) -> str:
        """A work folder added on the page (step i4, the owner's choice, 2026-11-12: "Bridge checks"): checked
        (config.root_refusal), then usable at once with no restart: the folder list in memory, WORK_ROOTS in .env, the
        file viewer and the machine's folder list on the page."""
        from .config import root_refusal, save_roots

        path, name, folder = f"commands/{c['id']}", str(c.get("name") or "").strip(), str(c.get("folder") or "").strip()
        why = root_refusal(name, folder, self.roots)
        if why:
            self.store.update(path, {"status": "failed", "endedAt": now_iso(), "error": why})
            return f"{c['id']}: refused work folder {folder!r}, {why}"
        full = os.path.realpath(folder)
        save_roots([*self.roots, (name, full)], self.env_path)  # .env first: a failed write adds nothing
        self.roots.append((name, full))
        for f in self.on_roots:
            f(self.roots)
        self.store.update(f"machines/{self.machine}", {"folders": [{"workType": w, "path": r} for w, r in self.roots]})
        self.store.update(path, {"status": "done", "endedAt": now_iso(), "workType": name, "folder": full})
        return f"{c['id']}: work folder {name} = {full} added, no restart"

    def _search(self, c: dict) -> str:
        """s9: a question to Gemini Flash with Google Search, kept as a run (search.py). The key is read from the .env
        now; no key: the run fails at once with the Config line, and no call leaves the PC."""
        path, prompt = f"commands/{c['id']}", str(c.get("prompt") or "").strip()
        if not prompt:
            self.store.update(path, {"status": "failed", "endedAt": now_iso(), "error": "Empty question."})
            return f"{c['id']}: refused, empty question"
        key, model = search_settings(self.env_path)
        if not key:
            self.store.update(path, {"status": "failed", "endedAt": now_iso(), "error": NO_KEY, "engine": "gemini", "model": model})
            return f"{c['id']}: search refused, no Gemini key"
        self.store.update(path, {"status": "running", "startedAt": now_iso(), "engine": "gemini", "model": model,
                                 "workType": "search"})
        self.procs[c["id"]] = SearchRun(c["id"], prompt, self.out_dir / f"{c['id']}.out", key, model)
        return f"{c['id']}: search sent to {model}"

    def _local(self, c: dict) -> str:
        """s3 (plan 1c08f4c2, stage 1): a prompt to this machine's Ollama with picked files or a session log as
        context (localrun.py). Not Claude Code: no claude process, no Claude sign-in. Every check runs before the call;
        a refused run sends nothing."""
        path, prompt = f"commands/{c['id']}", str(c.get("prompt") or "").strip()
        model, files, sid = str(c.get("model") or "").strip(), c.get("files") or [], str(c.get("sessionId") or "").strip()
        vllm = c.get("server") == "vllm"  # s7: the same runner on this machine's vLLM (VLLM_URL), prompt runs only
        url = vllm_url(self.env_path) if vllm else server_url(self.env_path)
        effort = str(c.get("effort") or "").strip()  # s15: only one the model has; none picked stays as before
        base = {"engine": "vllm" if vllm else "ollama", "model": model, "workType": "local", **({"effort": effort} if effort else {})}
        # family.py: a local run is the root of its own thread: its box, runner, model and effort go on its row, so a
        # run that continues it later keeps them (the owner, 2026-12-27: "when I run with local model later then the
        # box, model, effort, location is kept in the inheritance family of runs")
        base["family"] = make_family(self.machine, base["engine"], model, effort, "", str(c.get("id") or ""))

        def refuse(why: str) -> str:
            self.store.update(path, {"status": "failed", "endedAt": now_iso(), "error": why, **base})
            return f"{c['id']}: local run refused, {why}"

        if not prompt:
            return refuse("Empty prompt.")
        if not isinstance(files, list):
            return refuse("files must be a list of paths.")
        if vllm:
            if c.get("tools") is True:
                return refuse("Agent runs work on Ollama only; vLLM takes prompt runs.")
            if effort:
                return refuse("vLLM runs take no effort yet.")
            try:
                names = [m["name"] for m in list_vllm(url)] if url else None
            except Exception:
                names = None
            if names is None:
                return refuse(NO_VLLM.format(url=url or "VLLM_URL (not set)"))
        else:
            known = self.local_models.current(force=True)
            if known["error"]:
                return refuse(NO_SERVER.format(url=url))
            names = [m["name"] for m in known["models"]]
        if model not in names:
            return refuse(f"{model or 'No model'} is not one of this machine's models: {', '.join(names) or 'none'}.")
        if effort:
            has = next(m.get("efforts") for m in known["models"] if m["name"] == model)
            if effort not in (has or []):
                said = ", ".join(has) if has else "it has none" if has == [] else "not known"
                return refuse(f"{model} has no effort {effort[:20]}: {said}.")
            if c.get("tools") is True:
                return refuse("A run with tools takes no effort yet.")
        pieces, why = gather([str(f) for f in files], sid, self.roots, self.logs)
        if why:
            return refuse(why)
        st = local_settings(self.env_path)
        if c.get("tools") is True:  # s3b (stage 2): read, list, write, run; write and run ask Allow in the inbox
            try:
                able = can_use_tools(url, model)
            except Exception as e:
                return refuse(f"Ollama not reached at {url}: {e}")
            if not able:
                return refuse(f"{model} cannot use tools (Ollama /api/show).")
            from .inbox import Inbox

            cwd = next((r for _, r in self.roots if r), "")
            ask = Approver(Inbox(self.store, self.machine, self.roots, "", cwd, push=None), self.push, c["id"], model)
            self.store.update(path, {"status": "running", "startedAt": now_iso(), **base, "keepAlive": st["keep_alive"]})
            self.procs[c["id"]] = AgentRun(c["id"], url, model, prompt, pieces, self.out_dir / f"{c['id']}.out", self.budgets,
                                           st["num_ctx"], st["keep_alive"], guard=Guard(list(self.roots)), approver=ask)
            return f"{c['id']}: agent run sent to {model}"
        self.store.update(path, {"status": "running", "startedAt": now_iso(), **base, "keepAlive": st["keep_alive"]})
        kind, budgets = (VllmRun, VllmBudgets(self.budgets.path)) if vllm else (LocalRun, self.budgets)
        self.procs[c["id"]] = kind(c["id"], url, model, prompt, pieces, self.out_dir / f"{c['id']}.out", budgets,
                                   st["num_ctx"], st["keep_alive"], effort=effort)
        return f"{c['id']}: local run sent to {model}"

    def _unknown(self, c: dict) -> str:
        self.store.update(f"commands/{c['id']}", {"status": "failed", "error": "Unknown action."})
        return f"{c['id']}: refused, unknown action"

    def _run_opened(self, cid: str) -> None:
        try:  # plan 765e20f1 s1: a Run step message opens its run's own result
            results.run_started(self.store, self.store.get(f"commands/{cid}") or {}, self.machine,
                                self.claims.next_run if self.claims is not None else None)
        except (Exception, SystemExit) as e:  # a result that is not opened never stops a run; its first report opens it
            print(f"result not opened for run {cid}: {redact(str(e), 200)}", flush=True)
        try:  # D: every run has a headline from its start, the task in a few words (autohead.py)
            from .autohead import at_start

            self.store.update(f"commands/{cid}", {"headline": at_start(self.store.get(f"commands/{cid}") or {}, time.time())})
        except (Exception, SystemExit) as e:  # a headline that is not written never stops a run
            print(f"headline not set for run {cid}: {redact(str(e), 200)}", flush=True)

    def _run_env(self) -> dict:
        """The env of a claude run: the bridge's own, no API key, and MACHINE_NAME set to this bridge's box, the box the
        run was sent to on SEND. The run's inbox server stamps its cards with it, so its answers come back to this box
        (the owner, 2026-12-03: "use the box chosen in setting so claude run in window box and local run in the model
        where chosen"), never to a name a changed .env gives while the bridge runs on (the 10 cards of 2026-12-01)."""
        env = {k: v for k, v in os.environ.items() if k != "ANTHROPIC_API_KEY"}
        env["MACHINE_NAME"] = self.machine
        # plan 5932c351 o5 (the owner, 2026-12-04: "Drop claude.ai connectors only"): no claude.ai connector tools in a
        # run's fixed start; the folder's own MCP servers still load
        env["ENABLE_CLAUDEAI_MCP_SERVERS"] = "false"
        return env

    def _spawn_live(self, cid: str, cmd: list[str], cwd: str, sid: str, setting: tuple) -> Live:
        """A (liveturn.py): the run's process reads stream-json on stdin, which stays open; its output goes to
        <cid>.stream and is copied to each row's .out. Same env, window flags and guard args as _spawn."""
        self._run_opened(cid)
        env = self._run_env()
        extra = ({"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW} if os.name == "nt"
                 else {"start_new_session": True})
        row = self.store.get(f"commands/{cid}") or {}
        try:
            cmd = [*cmd, *self.copies.guard_args(cwd, str(row.get("copyId") or ""))]
            if row.get("besideSettings") and not row.get("copyId"):  # beside.py: the write guard on its file tools
                cmd = [*cmd, "--settings", str(row["besideSettings"])]
        except OSError as e:
            self.store.update(f"commands/{cid}", {"status": "failed", "error": f"The run could not start: {e}"[:300], "finishedAt": now_iso()})
            raise SpawnFailed(f"{cid}: could not start: {e}") from e
        cmd, prompt = stdin_prompt(cmd)
        stream = self.out_dir / f"{cid}.stream"
        try:
            (self.out_dir / f"{cid}.out").write_bytes(b"")
            with open(stream, "wb") as out, open(self.out_dir / f"{cid}.err", "w", encoding="utf-8") as err:
                p = self.popen([*cmd, *LIVE_FLAGS], cwd=cwd, env=env, stdout=out, stderr=err, stdin=subprocess.PIPE, **extra)
        except OSError as e:
            self.store.update(f"commands/{cid}", {"status": "failed", "error": f"The run could not start: {e}"[:300],
                                                  "finishedAt": now_iso()})
            raise SpawnFailed(f"{cid}: could not start: {e}") from e
        live = Live(p, sid, stream, self.out_dir, cid, setting)
        live.cwd = cwd
        live.guarded = bool(row.get("besideSettings"))  # a guarded process (beside or fork) takes no other message
        self.chunks.watch(cid)
        live.first(prompt or "")
        self.live[sid] = live
        self.procs[cid] = LiveRow(live, cid)
        self.sid_of[cid] = sid
        return live

    def _spawn_for(self, cid: str, cmd: list[str], cwd: str, sid: str, setting: tuple):
        """_spawn_live when live input is on, else _spawn. Returns what has the pid."""
        if self.live_input:
            return self._spawn_live(cid, cmd, cwd, sid, setting)
        return self._spawn(cid, cmd, cwd)

    def _step_off_live(self, c: dict, sid: str, cwd: str, text: str, wt: str) -> str | None:
        """A step message whose step differs from the session's live process, while that process has no turn going
        (only its background jobs keep it): a new process in a fresh session with a handoff, at once (the owner,
        2026-12-02: "Let a message for a different step go into a new process when the live process has no turn
        going. do this"; "Fresh session + handoff"). The old process ends its jobs in the old session, so the two
        never write one log. None: no step, no live process, a turn going, or the same step (it waits as before)."""
        step = str(c.get("stepId") or "")[:20]
        live = self.live.get(sid)
        if not step or live is None or not live.idle():
            return None
        if step == (live.setting[4] if live.setting and len(live.setting) > 4 else ""):
            return None
        path = self._log_of(sid)
        context = last_context(path) if path else 0
        line = self._fresh_message(c, sid, cwd, text, wt, context)
        self.store.update(f"commands/{c['id']}", {"freshWhy": "other step"})
        return line + f" (session's live process held step {live.setting[4] if len(live.setting) > 4 else ''} between turns)"

    def _feed_live(self, c: dict, sid: str, cwd: str, text: str, wt: str) -> str | None:
        """A: the message goes into the session's live idle process when it runs with the same setting. None when it
        can't (no live process, busy, another setting, stdin gone): the message goes on as before."""
        live = self.live.get(sid)
        if live is None or not live.idle() or not live.can_feed or getattr(live, "guarded", False):
            return None
        mode, kind = self.mode(c), c.get("kind") if c.get("kind") in KINDS else ""
        model, effort = self.run_with(c)
        step = str(c.get("stepId") or "")[:20]
        if (model, effort, mode, kind, step) != live.setting:
            return None
        at = getattr(live, "cwd", None)
        # one folder in two spellings is the same folder (K:/Projects/Claude/cc and K:\Projects\Claude\cc): message
        # 59af7874 waited "turn" 5 hours behind an idle process on the text compare (the owner, 2026-12-30: "build it
        # and push it")
        if at != cwd and not _same_folder(at or "", cwd):
            return None
        if c.get("generate"):
            try:
                ensure_plan_data_ignored(cwd)
            except OSError:
                pass  # a read-only .gitignore never stops the order
        text, kb = self.kb_first(c, text)
        text, bu = self.board_first(c, text)
        text, uw = self.window_first(c, text)
        bu = {**bu, **uw}
        self._run_opened(c["id"])
        start = live.pos
        self.chunks.watch(c["id"])
        if not live.feed(c["id"], text):
            return None
        self.procs[c["id"]] = LiveRow(live, c["id"])
        self.sid_of[c["id"]] = sid
        (self.out_dir / f"{c['id']}.out").touch()
        self.store.update(f"commands/{c['id']}", {"status": "running", "workType": wt, "pid": live.pid, "startedAt": now_iso(),
                                                  "permissionMode": mode, "model": model, "effort": effort, **self.family_fields(c),
                                                  "liveIn": live.stream.stem, "streamFrom": start, "waitReason": None, **kb, **bu})
        self._answer_back(c, {"waitReason": None})
        return f"{c['id']}: sent into the live process of session {sid} (pid {live.pid})"

    def _fork_check(self, c: dict, sid: str) -> dict:
        """B's gate, every number on the row (forkCheck): the 5-hour window used under FORK_WINDOW_PCT, the session's
        last call under FORK_WARM_S ago (its cache still warm: the fork's first call reads the history from it), the
        same model, effort, mode and kind as the working turn (another system prompt or model is a cold cache)."""
        from .handoff import last_call

        busy = next((self.store.get(f"commands/{k}") or {} for k, p in list(self.procs.items())
                     if p.poll() is None and self._session_of(k) == sid), {})
        mode, kind = self.mode(c), c.get("kind") if c.get("kind") in KINDS else ""
        model, effort = self.run_with(c)
        same = (busy.get("model"), busy.get("effort"), busy.get("permissionMode"), busy.get("kind") if busy.get("kind") in KINDS else "") \
            == (model, effort, mode, kind)
        path = self._log_of(sid)
        context, at = last_call(path) if path else (0, 0.0)
        age = round(time.time() - at) if at else None
        w = self.budget.window() if self.budget is not None else None
        pct = w["percent"] if w else None
        out = {"at": now_iso(), "windowPct": pct, "cacheAgeS": age, "contextTokens": context, "sameSetting": same,
               "busyRun": busy.get("id")}
        why = ("the window can't be read" if pct is None else f"the window is {pct:.0f}% used, fork under {FORK_WINDOW_PCT}%"
               if pct >= FORK_WINDOW_PCT else "the session's last call has no time" if age is None
               else f"the cache is cold: last call {age // 60} min ago, fork under {FORK_WARM_S // 60} min" if age >= FORK_WARM_S
               else "the working turn runs with another model, effort, mode or kind (a cold cache)" if not same else "")
        return {**out, "ok": not why, "why": why or "warm cache, window has room"}

    def _fork_turn(self, c: dict, sid: str, cwd: str, text: str, wt: str) -> str | None:
        """B: a message to a session in a working turn runs now in a fork of it (--resume <sid> --fork-session) when
        _fork_check passes; its result joins back to the session at its end (_join_back). Never for a Run step (its
        claim and chain stay with the plan's session), a join-back, a session's own turn, a forced send, or a message
        sent again after BESIDE-WAIT. The Beside guards go with it (the owner's pick "Build A + B, with Beside guards"):
        the session check in its prompt names the working turn (and the plan's running steps), and the write guard
        refuses its file tools on a file they wrote. Never for a continue (continueOf: a paused, lost or retried run's
        leftover work): run 7057853c (2026-12-31) continued a run paused by the limit as a fork, the fork answered
        BESIDE-WAIT in 15 s and did nothing, and the leftover work started 11.5 h later. A continue waits for the turn
        or is fed to the live process as any message."""
        if (not self.fork_turns or c.get("joinOf") or c.get("auto") or c.get("force") or c.get("besideOf")
                or c.get("continueOf") or is_step_run(c)):
            return None
        last = self.fork_checked.get(c["id"], 0.0)
        if time.time() - last < FORK_RECHECK_S:
            return None
        self.fork_checked[c["id"]] = time.time()
        check = self._fork_check(c, sid)
        self.store.update(f"commands/{c['id']}", {"forkCheck": check})
        if not check["ok"]:
            return None
        new_sid = str(uuid.uuid4())
        mode, kind = self.mode(c), c.get("kind") if c.get("kind") in KINDS else ""
        model, effort = self.run_with(c)
        step = str(c.get("stepId") or "")[:20]
        busy = self.store.get(f"commands/{check['busyRun']}") or {}
        plan_id = str(c.get("planId") or "")
        steps = bs.running_steps(self.store, plan_id, c["id"]) if plan_id else []
        plan = self.store.get(f"plans/{plan_id}") if plan_id else None
        parts = (self.store.get(f"planVersions/{plan_id}_v{plan.get('current', 0)}") or {}).get("parts") if plan else None
        settings = self.beside.write_guard(c["id"], [busy, *steps])
        if plan_id:
            self.beside.live[c["id"]] = plan_id  # each round adds the plan's step runs going then
        self.store.update(f"commands/{c['id']}", {"besideSettings": settings, "forkTurn": busy.get("id"),
                                                  "besideSteps": [str(r.get("stepId")) for r in steps]})
        text = bs.fork_note(busy, steps, parts) + text  # the session check: BESIDE-WAIT when it touches their work
        text, kb = self.kb_first(c, text)
        text, bu = self.board_first(c, text)
        text, uw = self.window_first(c, text)
        bu = {**bu, **uw}
        cmd = message_command(self.claude, text, sid, mode, kind, step, model, effort) + ["--fork-session", "--session-id", new_sid]
        p = self._spawn_for(c["id"], cmd, cwd, new_sid, (model, effort, mode, kind, step))
        self.store.update(f"commands/{c['id']}", {"status": "running", "workType": wt, "pid": p.pid, "startedAt": now_iso(),
                                                  "permissionMode": mode, "model": model, "effort": effort, **self.family_fields(c), "sessionId": new_sid,
                                                  "forkOf": sid, "waitReason": None, **kb, **bu})
        self._answer_back(c, {"waitReason": None})
        self.fork_checked.pop(c["id"], None)
        return f"{c['id']}: session {sid} is in a turn; runs now in its fork {new_sid} ({check['why']})"

    def _join_back(self, c: dict) -> str | None:
        """B: a fork's end goes back to its session as one message. While other forks of the same session still run,
        it is held; the last one to end sends one message with every held result, so a next step gets all its inputs
        at once. A failed fork is named, and the session is told to ask the owner before building on it."""
        parent = c.get("forkOf")
        if not parent or c.get("status") not in ("done", "failed", "stopped"):
            return None
        self.store.update(f"commands/{c['id']}", {"joinHeld": True})
        forks = self.store.where("commands", "forkOf", parent)
        if any(o["id"] != c["id"] and o.get("status") in ("new", "running", "waiting", "stopping") for o in forks):
            return f"{c['id']}: fork result held until the other forks of {parent} end"
        rows = [o for o in forks if (o.get("joinHeld") or o["id"] == c["id"]) and not o.get("joinedBy")]
        if not rows:
            return None
        if all(o.get("besideAgain") or (o["id"] == c["id"] and c.get("besideAgain")) for o in rows):
            return f"{c['id']}: said BESIDE-WAIT, its message goes to session {parent} again; nothing to join"
        parts, failed = [], []
        for o in sorted(rows, key=lambda o: o.get("startedAt") or ""):
            out = self.out_dir / f"{o['id']}.out"
            raw = out.read_text(encoding="utf-8", errors="replace") if out.is_file() else ""
            r = parse_result(raw)
            files = sorted(set(re.findall(r'"name":\s*"(?:Edit|Write|MultiEdit|NotebookEdit)",\s*"input":\s*\{[^{}]*?"(?:file_path|notebook_path)":\s*"([^"]+)"', raw)))
            if o.get("besideAgain"):  # it said BESIDE-WAIT: no work done, sent again to this session after the turn
                parts.append(f"## Fork run {o['id']}: said BESIDE-WAIT ({o.get('besideWait')}); its message comes to this "
                             f"session again after your turn as run {o['besideAgain']}")
                continue
            if o.get("status") != "done":
                failed.append(o["id"])
            overlap = ", ".join(x["file"] for x in o.get("besideOverlap") or [])
            parts.append("\n".join([
                f"## Fork run {o['id']} ({o.get('status')}), fork session {o.get('sessionId')}",
                f"Message: {str(o.get('ownerText') or o.get('prompt') or '')}",
                "Files it changed: " + (", ".join(f.replace('\\\\', '\\') for f in files) if files else "none")
                + (f"; also written by your turn or a running step: {overlap}" if overlap else ""),
                "Its reply:", str(r.get("result") or o.get("error") or "(no reply)")]))
        head = ("While your turn worked, these messages ran in forks of this session (the owner's B rule). Their results "
                "join back here, whole. Read them, take them into your work and the plan, and report.")
        if failed:
            head += (f"\nFork(s) {', '.join(failed)} did not finish: do not build on their results; ask the owner with "
                     "inbox_ask what to do.")
        jid = uuid.uuid4().hex[:20]
        self.store.put_many({f"commands/{jid}": {
            "id": jid, "action": "message", "machine": self.machine, "sessionId": parent, "cwd": c.get("cwd") or "",
            "prompt": head + "\n\n" + "\n\n".join(parts), "joinOf": [o["id"] for o in rows], "status": "new",
            "createdAt": now_iso(), **{k: c[k] for k in ("model", "effort", "planId", "kind", "stepId") if c.get(k)},
            # the fork ran with the parent turn's setting (forkCheck sameSetting), so the join carries it whole and the
            # parent's live process takes it once idle (_feed_live); without kind it waited "turn" for good (b631eb94)
            **({"mode": c["permissionMode"]} if c.get("permissionMode") in ("auto", "manual") else {})}})
        for o in rows:
            self.store.update(f"commands/{o['id']}", {"joinedBy": jid})
        return f"{c['id']}: fork results of {len(rows)} run(s) join back to session {parent} as {jid}"

    def _live_scan(self) -> list[str]:
        """A: rows for turns a live process started by itself, stdin closed on idle processes with no background job,
        ended processes dropped once their rows finished."""
        log, now = [], time.time()
        for sid, live in list(self.live.items()):
            for rid, why in live.take_autos():
                first = self.store.get(f"commands/{live.stream.stem}") or {}
                self.store.put_many({f"commands/{rid}": {
                    "id": rid, "action": "message", "machine": self.machine, "sessionId": sid,
                    "cwd": getattr(live, "cwd", first.get("cwd") or first.get("folder") or ""),
                    "prompt": f"(the session's own turn) {why}", "auto": "background", "status": "running",
                    "createdAt": now_iso(), "startedAt": now_iso(), "pid": live.pid, "workType": first.get("workType"),
                    "model": live.setting[0] if live.setting else first.get("model"),
                    "effort": live.setting[1] if live.setting else first.get("effort"),
                    "permissionMode": first.get("permissionMode"), "liveIn": live.stream.stem}})
                self.procs[rid] = LiveRow(live, rid)
                self.sid_of[rid] = sid
                log.append(f"{rid}: session {sid} started a turn by itself ({why[:80]})")
            live.tick()  # a row a job notice opened with no turn after it in NOTICE_WAIT ends (liveturn.py)
            for rid in live.take_no_turn():
                self.store.update(f"commands/{rid}", {"noTurn": True, "note": NO_TURN_NOTE})
                log.append(f"{rid}: session {sid}: {NO_TURN_NOTE}, the row ends")
            if live.should_close(now):
                live.close_input()
                log.append(f"session {sid}: live process idle with no background job, input closed")
            if live.drained() and not any(isinstance(p, LiveRow) and p.live is live for p in self.procs.values()):
                self.live.pop(sid, None)
        # restartsafe.py: the live processes and their background jobs, for busy (every restart waits on it) and for
        # the next bridge start (a session a restart cut goes on by itself)
        write_live(self.out_dir.parent, self.live)
        return log

    def _spawn(self, cid: str, cmd: list[str], cwd: str) -> subprocess.Popen:
        """The prompt goes on stdin, never on the command line (the owner's pick, 2026-11-25: "Prompt via stdin"): a
        fresh-session handoff of ~31,000 chars passed the Windows command-line limit of 32,767 (WinError 206) and the
        run never started. A spawn that still fails marks its row failed and raises SpawnFailed, which step() catches
        for that one command, so one bad run never stalls the watch loop (it retried every 6 s, every other run waited)."""
        self._run_opened(cid)
        env = self._run_env()
        # CREATE_NO_WINDOW: the bridge runs as pythonw, so without it every claude run opened a console window on the
        # owner's screen (the owner, 2026-11-26: "the Claude CLI pop up and close directly"; pick "Fallback + no window")
        extra = ({"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW} if os.name == "nt"
                 else {"start_new_session": True})
        try:
            row = self.store.get(f"commands/{cid}") or {}
            cmd = [*cmd, *self.copies.guard_args(cwd, str(row.get("copyId") or ""))]
            if row.get("besideSettings") and not row.get("copyId"):  # beside.py: the write guard on its file tools
                cmd = [*cmd, "--settings", str(row["besideSettings"])]
        except OSError as e:  # a copy with no write block starts no session
            self.store.update(f"commands/{cid}", {"status": "failed", "error": f"The run could not start: {e}"[:300], "finishedAt": now_iso()})
            raise SpawnFailed(f"{cid}: could not start: {e}") from e
        cmd, prompt = stdin_prompt(cmd)
        try:
            with (
                open(self.out_dir / f"{cid}.out", "w", encoding="utf-8") as out,
                open(self.out_dir / f"{cid}.err", "w", encoding="utf-8") as err,
            ):
                p = self.popen(cmd, cwd=cwd, env=env, stdout=out, stderr=err,
                               stdin=subprocess.DEVNULL if prompt is None else subprocess.PIPE, **extra)
        except OSError as e:
            self.store.update(f"commands/{cid}", {"status": "failed", "error": f"The run could not start: {e}"[:300],
                                                  "finishedAt": now_iso()})
            raise SpawnFailed(f"{cid}: could not start: {e}") from e
        if prompt is not None:
            threading.Thread(target=feed_stdin, args=(p, prompt), daemon=True).start()
        self.chunks.watch(cid)
        self.procs[cid] = p
        return p

    def kb_first(self, c: dict, text: str, claude_md: Path | None = None) -> tuple[str, dict]:
        """KB first, the gate on every run (plan bf73af63 F1; the approved mockup: "records go into every run, citing is
        checked"; F3 inside it: "each run records the rule version it ran under"). The owner's CLAUDE.md sections are
        synced to rule records first (a changed one makes its next version), then the records that match this run (its
        plan step's own, then the message's strongest matches) go into the message, and the run row keeps their ids
        and the rule versions. The KB never stops a run: a KB that fails is written on the row and the run goes."""
        from .records import RULES_MD, Records, ollama_embed

        rec = Records(self.store, lambda t, k="document": ollama_embed(t, k, timeout=30), by="bridge")
        try:
            rules = rec.sync_rules(claude_md or RULES_MD)  # rule records are synced across every project
            try:  # the feedback logs' new rows become records first (records.py import_new_rows); never stops a run
                from .records import import_new_rows
                from .asks import teller
                imp = Records(self.store, rec.embed, by="import")
                imp.notify = teller(self.store)  # a changed answer is told to the owner (asks.py)
                import_new_rows(imp)
            except Exception:  # noqa: BLE001
                pass
            # a start from Present names its project (Present.tsx): with no plan, its records come from that project
            # a session the owner moved into a project reads that project (projects.session_project, 2026-12-24)
            from . import projects
            rec.project = str(c.get("project") or "") or projects.session_project(self.store, str(c.get("sessionId") or ""))
            got = rec.gate_for_run(text, str(c.get("planId") or ""), str(c.get("stepId") or ""))
        except Exception as e:  # noqa: BLE001: the run goes on, the row says why it got no records
            return text, {"kb": {"given": [], "error": f"{type(e).__name__}: {str(e)[:200]}", "at": now_iso()}}
        fields = {"kb": {"given": got["ids"], "how": got["how"], "at": now_iso()},
                  "rulesAt": rules["versions"], "rulesChanged": rules["changed"]}
        return (text + "\n\n" + got["block"] if got["block"] else text), fields

    @staticmethod
    def picked_embed(texts, kind="document"):
        from .records import ollama_embed
        return ollama_embed(texts, kind, timeout=30)

    def map_first(self, c: dict, text: str, sid: str = "") -> tuple[str, dict]:
        """Way 1 of the owner's auto discovery (2026-12-22, review a35f6191: "A. Project map at start + ask on demand"):
        a free session's first message carries one line per project (projects.project_map); it reads a project's KB
        only when it asks (record_query(project=...)). sid: the old session of a fresh handoff; a session that works
        for a plan or a project gets no map. The map never stops a run."""
        from . import projects
        try:
            if not projects.is_free(self.store, c, sid):
                return text, {}
            # way 2 (the owner, 2026-12-22: "A. Chips in the Start box + #project in /r"): the projects he picked at the
            # start come first in the map, and their best matching records go with this first message
            picked = projects.picked_of(self.store, c)
            body = ["", "", "<project-map>", projects.project_map(self.store, picked), "</project-map>"]
            fields: dict = {"projectMap": now_iso()}
            if picked:
                fields["askProjects"] = picked
                try:
                    block, ids = projects.picked_records(self.store, picked, text, self.picked_embed)
                except Exception:  # noqa: BLE001: the map still goes
                    block, ids = "", []
                if block:
                    body += ["", "<picked-records>", block, "</picked-records>"]
                    fields["askGiven"] = ids
            return text + "\n".join(body), fields
        except Exception:  # noqa: BLE001
            return text, {}

    def window_first(self, c: dict, text: str) -> tuple[str, dict]:
        """s17 F2 (the owner's pick, 2026-12-28, plan 8e077bed: "F1 + F2 + F3"): a working plan run (an action or a Run
        step) starts with the 5-hour window as read now, so the session paces its subagents by AGENTS_RULE (planfrom.py).
        Nothing when the window cannot be read (tests, no sign-in)."""
        working = c.get("kind") == "action" or (c.get("stepId") and not c.get("kind"))
        if not c.get("planId") or not working or self.budget is None:
            return text, {}
        w = self.budget.window()
        if not w:
            return text, {}
        at = ""
        try:
            at = datetime.fromisoformat(str(w.get("resetsAt") or "").replace("Z", "+00:00")).astimezone().strftime("%H:%M")
        except ValueError:
            pass
        line = (f"<usage-window>5-hour window: {w['percent']:.0f}% used" + (f", resets at {at} local time" if at else "")
                + ". Start a new subagent only while it is under 80%.</usage-window>")
        return line + "\n\n" + text, {"usageWindow": {"percent": w["percent"], "resetsAt": w.get("resetsAt"), "at": now_iso()}}

    def board_first(self, c: dict, text: str) -> tuple[str, dict]:
        """s6 (the owner, 2026-11-21: "I want the update button so I can do manual update for the roll out, the next run
        steps on a plan will auto generate to selfupdate the work to keep up with latest work"): the owner's Update board
        button (boardUpdate on the command) always gets the board-update order; a Run step (a step id, no message kind)
        gets it first only when the plan's board has gaps against the latest format. Every other run goes as it is, so
        no plan is touched without the button or a step run."""
        plan_id = str(c.get("planId") or "")
        by_button = bool(c.get("boardUpdate"))
        # a side run (a Together step or Run selected, its own fresh session) never gets it: only the plan's own
        # session updates the board, so parallel runs never each rewrite the same board (the leak of 2026-12-09)
        step_run = bool(c.get("stepId")) and not c.get("kind") and not c.get("side")
        if not plan_id or not (by_button or step_run):
            return text, {}
        plan = self.store.get(f"plans/{plan_id}") or {}
        parts = (self.store.get(f"planVersions/{plan_id}_v{plan.get('current', 0)}") or {}).get("parts")
        if not parts:
            return text, {}
        gaps = board_gaps(parts)
        if step_run and not by_button and not gaps:
            return text, {}
        return update_block(gaps, by_button, plan_id) + "\n\n" + text, {"boardUpdated": {"gaps": gaps, "by": "button" if by_button else "step", "at": now_iso()}}

    def _start(self, c: dict) -> str:
        path = f"commands/{c['id']}"
        wt = folder_ok(c.get("folder", ""), self.roots)
        prompt = (c.get("prompt") or "").strip()
        if not wt or not os.path.isdir(c["folder"]):
            self.store.update(path, {"status": "failed", "error": "Not a registered folder on this machine."})
            return f"{c['id']}: refused, folder not registered"
        if not prompt:
            self.store.update(path, {"status": "failed", "error": "Empty prompt."})
            return f"{c['id']}: refused, empty prompt"
        if not self.claude:
            self.store.update(path, {"status": "failed", "error": NO_CLI})
            return f"{c['id']}: no claude CLI"
        held = self._server_wait(c)
        if held is not None:
            return held or None
        waits = self._resources_wait(c, c["folder"])
        if waits is not None:
            return waits or None
        sid, mode = str(uuid.uuid4()), self.mode(c)
        model, effort = self.run_with(c)
        keep = not c.get("noSession")
        prompt, kb = self.kb_first(c, prompt)
        prompt, bu = self.board_first(c, prompt)
        prompt, uw = self.window_first(c, prompt)
        bu = {**bu, **uw}
        prompt, pm = self.map_first(c, prompt)
        kb = {**kb, **bu, **pm}
        cmd = start_command(self.claude, prompt, sid, mode, model, effort, keep)
        if c.get("besideSettings"):  # a big job's part (bigjob.py): the write guard on the files of the parts beside it
            cmd += ["--settings", str(c["besideSettings"])]
        if c.get("readOnly"):  # a reporter inside a project (projects.py start_report): it reads and answers, no edit tools
            cmd += ["--disallowedTools", NO_EDITS]
        if c.get("forkPlan"):  # the fork's session: it drafts the plan and changes no file (forks.py)
            cmd += ["--disallowedTools", NO_EDITS]
            self.store.update(f"plans/{c['planId']}", {"sessionId": sid, "updatedAt": now_iso()})
        p = self._spawn_for(c["id"], cmd, c["folder"], sid, (model, effort, mode, "", ""))
        self.store.update(path, {"status": "running", "sessionId": sid, "workType": wt, "pid": p.pid,
                                 "startedAt": now_iso(), "permissionMode": mode, "model": model, "effort": effort, **self.family_fields(c), **kb})
        return f"{c['id']}: started {'one-off (not kept) ' if not keep else ''}session {sid} in {c['folder']}"

    def wait_reason(self, session_id: str, force: bool = False) -> str | None:
        """"turn", "app", or None when the message can go now."""
        for k, p in list(self.procs.items()):
            if p.poll() is None and self._session_of(k) == session_id:
                return "turn"  # a run of this bridge is working in it
        live = self.live.get(session_id)
        if live is not None and live.alive():
            return "turn"  # A: its live process, busy, set up otherwise, or no longer taking input
        return log_wait_reason(self.logs, session_id, force, self.procs_seen)

    def _session_of(self, cid: str) -> str:
        """The session a running run works in: read once from its command, then kept until the run ends (p16)."""
        if cid not in self.sid_of:
            sid = (self.store.get(f"commands/{cid}") or {}).get("sessionId") or ""
            if not sid:
                return ""  # not written yet: asked again next time
            self.sid_of[cid] = sid
        return self.sid_of[cid]

    def _upgrade_first(self, c: dict) -> tuple[bool, str | None]:
        """A message on a plan in an older format (its format number below PLAN_FORMAT) waits while a plan from that plan's session brings it
        to the latest format; then the message goes on to the new plan, and the old plan is closed with a link (the
        owner's words, 2026-11-07: "all plans will have to update to latest format when I resume the plan").
        Returns (go on with c, log line)."""
        plan = self.store.get(f"plans/{c.get('planId')}") if c.get("planId") else None
        if not plan or format_of(plan) >= PLAN_FORMAT:
            return True, None
        path, up = f"commands/{c['id']}", c.get("upgradeId")
        if not up:
            up = uuid.uuid4().hex[:20]
            self.store.put_many({f"commands/{up}": {
                "id": up, "action": "plan", "machine": plan.get("machine", self.machine),
                "sourceSessionId": plan.get("sessionId", ""), "cwd": plan.get("cwd", ""), "upgradeOf": plan["id"],
                "prompt": f"Plan from session (latest format): {plan.get('title', '')}", "status": "new",
                "createdAt": now_iso()}})
            self.store.update(path, {"status": "waiting", "waitReason": "upgrade", "upgradeId": up, "waitingSince": now_iso()})
            self._answer_back(c, {"waitReason": "upgrade"})
            return False, f"{c['id']}: plan {plan['id']} is in an older format, {up} brings it to the latest first"
        u = self.store.get(f"commands/{up}") or {}
        if u.get("status") in ("new", "running"):
            return False, None
        new = self.store.get(f"plans/{u.get('planId', '')}") if u.get("status") == "done" and u.get("planId") else None
        if not new:
            error = "The plan could not be brought to the latest format: " + str(u.get("error") or u.get("status") or "no new plan")
            self.store.update(path, {"status": "failed", "endedAt": now_iso(), "error": redact(error, 800)})
            self._answer_back(c, {"status": "answered", "error": redact(error, 800)})
            return False, f"{c['id']}: refused, {error}"
        # the owner's name for the plan goes on with it (the owner, 2026-12-01: "Carry my name."); a new plan the owner
        # renamed already keeps that name
        if plan.get("firstTitle") and plan.get("title") != plan["firstTitle"] and not new.get("firstTitle"):
            name = {"title": plan["title"], "firstTitle": new.get("title", "")}
            self.store.update(f"plans/{new['id']}", name)
            new = {**new, **name}
        note = (plan.get("closeNote") or "").strip()
        link = f"Moved to the latest format: plan {new['id']} ({new.get('title', '')})."
        self.store.update(f"plans/{plan['id']}", {"status": "done", "upgradedTo": new["id"], "updatedAt": now_iso(),
                                                  "closeNote": f"{note} {link}".strip() if link not in note else note})
        prompt = str(c.get("prompt") or "")
        if c.get("generate"):  # the order names the old plan's folder; the files go to the new plan's folder
            prompt = re.sub(rf"\.plan_data/{re.escape(plan['id'])}/v\d+", f".plan_data/{new['id']}/v{new.get('current', 1)}", prompt)
        moved = {"planId": new["id"], "sessionId": new.get("sessionId", ""), "cwd": new.get("cwd", c.get("cwd", "")),
                 "prompt": prompt, "upgradedFrom": plan["id"]}
        self.store.update(path, moved)
        c.update(moved)
        return True, f"{c['id']}: plan {plan['id']} moved to the latest format as {new['id']}; the message goes on"

    def _message(self, c: dict) -> str | None:
        go, line = self._upgrade_first(c)
        if not go:
            return line
        path = f"commands/{c['id']}"
        sid, cwd, text = c.get("sessionId", ""), c.get("cwd", ""), (c.get("prompt") or "").strip()
        text = with_intent(text, c.get("intent")) if text else text  # s4 intent box (plan 6ac2e964)
        if not sid or not text:
            self.store.update(path, {"status": "failed", "error": "A message needs a session and some text."})
            self._answer_back(c, {"status": "answered", "error": "A message needs a session and some text."})
            return f"{c['id']}: refused, empty"
        to = self._handed_to(sid) if c.get("fresh") != "never" else sid
        if to != sid:  # o8 route (the owner, 2026-12-03: "Route to the new session"): no second handoff of one session
            self.store.update(path, {"sessionId": to, "routedFrom": sid})
            c, sid = {**c, "sessionId": to, "routedFrom": sid}, to
        cwd = self.copies.standing(cwd)  # a copy that is gone: its plan's folder
        wt = work_type_of(cwd, self.roots)
        if wt == "other" or not os.path.isdir(cwd):
            self.store.update(path, {"status": "failed",
                              "error": "The session's folder is not under a registered folder on this machine."})
            self._answer_back(c, {"status": "answered", "error": "The session's folder is not under a registered folder."})
            return f"{c['id']}: refused, folder not registered"
        if not self.claude:
            self.store.update(path, {"status": "failed", "error": NO_CLI})
            self._answer_back(c, {"status": "answered", "error": NO_CLI})
            return f"{c['id']}: no claude CLI"
        if self.rounds.blocked(c):  # F6: the round is over; the message goes when the owner opens the next round
            if c.get("status") != "waiting" or c.get("waitReason") != "round":
                self.store.update(path, {"status": "waiting", "waitReason": "round", "workType": wt, "waitingSince": now_iso()})
                self._answer_back(c, {"waitReason": "round"})
                return f"{c['id']}: plan {c.get('planId')} round is over, the message waits"
            return None
        held = self._server_wait(c)
        if held is not None:
            return held or None
        waits = self._resources_wait(c, cwd)
        if waits is not None:
            return waits or None
        refused = None if c["id"] in self.copies.jobs else self._claim_step(c, sid)
        if refused:
            return refused
        got, said = self.copies.prepare(c)  # its own folder copy (copies.py); no folders named: nothing changes
        if got == "wait":
            if c.get("status") != "waiting" or c.get("waitReason") != "copy":
                self.store.update(path, {"status": "waiting", "waitReason": "copy", "workType": wt, "waitingSince": now_iso()})
                self._answer_back(c, {"waitReason": "copy"})
            return said or None
        if got == "fail":
            self.store.update(path, {"status": "failed", "error": said, "endedAt": now_iso()})
            self._answer_back(c, {"status": "answered", "error": said})
            if self.claims is not None:
                try:
                    self.claims.release_run(c["id"])
                except (Exception, SystemExit):
                    pass  # the control plane is down: the next run of the step on this box takes the claim again
            after = self.chains.after({**c, "status": "failed", "error": said}) if c.get("chain") else None
            return f"{c['id']}: {said}" + (f"; {after}" if after else "")
        if got == "ready":
            kind_, rec = self.copies.of_command(c)
            if said != cwd or c.get("copyId") != rec["id"]:
                c = {**c, "cwd": said, "copyId": rec["id"]}
                self.store.update(path, {"cwd": said, "copyId": rec["id"], "copyPath": rec["path"]})
            cwd = said
            if is_step_run(c) and not text.startswith("<run-copy>"):
                text = self.copies.note(rec) + text
        if bs.wants(c) and not c.get("copyId"):
            side = self._beside(c, sid, cwd, text, wt)
            if side is not False:
                return side
        if c.get("forkSession"):  # s5 thread's Fork: a new session that goes on from a copy of this one
            return self._fork_session(c, sid, cwd, text, wt)
        fresh, context = self._fresh_choice(c, sid)
        if fresh:
            return self._fresh_message(c, sid, cwd, text, wt, context)
        fed = self._feed_live(c, sid, cwd, text, wt)  # A: the session's live idle process takes it
        if fed:
            return fed
        moved = self._step_off_live(c, sid, cwd, text, wt)  # another step: its own fresh session, no wait
        if moved:
            return moved
        why = self.wait_reason(sid, bool(c.get("force")))
        if why == "turn":
            forked = self._fork_turn(c, sid, cwd, text, wt)  # B: a warm fork when the window has room
            if forked:
                return forked
            if c.get("sendNow"):  # the owner's Send now on a message that waits for a turn
                return self._send_now(c, sid, cwd, text, wt)
        if why:
            turn = self._wait_turn(sid) if why == "turn" else None
            if c.get("status") != "waiting" or c.get("waitReason") != why:
                self.store.update(path, {"status": "waiting", "waitReason": why, "workType": wt, "waitingSince": now_iso(),
                                         "waitTurn": turn})
                self._answer_back(c, {"waitReason": why, "waitTurn": turn})
                return f"{c['id']}: session {sid} {'is in a turn' if why == 'turn' else 'is open in the app or a terminal'}, the message waits"
            if why == "turn" and (turn or {}).get("run") != (c.get("waitTurn") or {}).get("run"):
                self.store.update(path, {"waitTurn": turn})  # another turn of the session took over: the row names it
                self._answer_back(c, {"waitTurn": turn})
                return None
            if why == "app" and self._ask_archive(c, sid, cwd):
                self.store.update(path, {"archive": "asked"})
                return f"{c['id']}: waited 1 minute for session {sid}, the archiver is asked to free it"
            if why == "app" and self._push_close(c, sid):
                return f"{c['id']}: waited 3 minutes for session {sid}, the owner is pushed to close it in the app"
            return None
        # o8: only where the session would be resumed now, so a session in a turn or open in the app still waits
        idle, context = self._idle_choice(c, sid)
        if idle:
            line = self._fresh_message(c, sid, cwd, text, wt, context)
            self.store.update(path, {"freshWhy": "idle"})
            if self.archiver.of(c["id"]) == "archived":
                self.archiver.ask_unarchive(c["id"])
                self.store.update(path, {"archive": "unarchiving"})
            return line
        mode, kind = self.mode(c), c.get("kind") if c.get("kind") in KINDS else ""
        if c.get("generate"):
            try:
                ensure_plan_data_ignored(cwd)
            except OSError:
                pass  # a read-only .gitignore never stops the order; the session's files still go to .plan_data
        model, effort = self.run_with(c)
        text, kb = self.kb_first(c, text)
        text, bu = self.board_first(c, text)
        text, uw = self.window_first(c, text)
        bu = {**bu, **uw}
        kb = {**kb, **bu}
        step = str(c.get("stepId") or "")[:20]
        p = self._spawn_for(c["id"], message_command(self.claude, text, sid, mode, kind, step, model, effort), cwd, sid,
                            (model, effort, mode, kind, step))
        self.store.update(path, {"status": "running", "workType": wt, "pid": p.pid, "startedAt": now_iso(),
                                 "permissionMode": mode, "model": model, "effort": effort, **self.family_fields(c), **kb})
        self._answer_back(c, {"waitReason": None})
        if self.archiver.of(c["id"]) == "archived":
            self.archiver.ask_unarchive(c["id"])
            self.store.update(path, {"archive": "unarchiving"})
        return f"{c['id']}: sent to session {sid}"

    def _wait_turn(self, sid: str) -> dict | None:
        """The turn a message waits for (the owner, 2027-01-01, "Long turn wait": "A. Show it + Send now"): the run of
        this bridge working in the session now, {run, startedAt, text}; None when the turn is not a run of this bridge
        (a terminal, another box), then the page shows the wait with no run."""
        busy = self._busy_in(sid)
        if not busy.get("id"):
            return None
        said = " ".join(str(busy.get("ownerText") or busy.get("prompt") or "").split())[:120]
        return {"run": busy["id"], "startedAt": busy.get("startedAt") or busy.get("createdAt"), "text": said}

    def _busy_in(self, sid: str) -> dict:
        return next((self.store.get(f"commands/{k}") or {} for k, p in list(self.procs.items())
                     if p.poll() is None and self._session_of(k) == sid), {})

    def _send_now(self, c: dict, sid: str, cwd: str, text: str, wt: str) -> str:
        """The owner's Send now on a message that waits for a turn: a fresh session with a handoff from this one, the
        write guard on the files the working turn wrote (beside.py), and the plan stays with the working session."""
        busy = self._busy_in(sid)
        path = f"commands/{c['id']}"
        settings = self.beside.write_guard(c["id"], [busy] if busy.get("id") else [])
        self.store.update(path, {"side": True, "besideSettings": settings, "sendNowAt": now_iso(), "forkTurn": busy.get("id")})
        c = {**c, "side": True, "besideSettings": settings}
        _, context = self._fresh_choice(c, sid)
        line = self._fresh_message(c, sid, cwd, bs.send_now_note(busy) + text, wt, context)
        return line + f", sent now by the owner beside turn {busy.get('id') or 'outside this bridge'}"

    def _fork_session(self, c: dict, sid: str, cwd: str, text: str, wt: str) -> str:
        """s5: the Personal thread's Fork. The message runs in a new session that starts from a copy of this one's talk
        (--resume <sid> --fork-session --session-id <new>), the same flags as B's warm fork (_fork_turn); the session it
        came from is left as it was, so it never waits for that session's turn."""
        new_sid = str(uuid.uuid4())
        mode, kind = self.mode(c), c.get("kind") if c.get("kind") in KINDS else ""
        model, effort = self.run_with(c)
        cmd = message_command(self.claude, text, sid, mode, kind, "", model, effort) + ["--fork-session", "--session-id", new_sid]
        p = self._spawn_for(c["id"], cmd, cwd, new_sid, (model, effort, mode, kind, ""))
        self.store.update(f"commands/{c['id']}", {"status": "running", "workType": wt, "pid": p.pid, "startedAt": now_iso(),
                                                  "permissionMode": mode, "model": model, "effort": effort, **self.family_fields(c),
                                                  "sessionId": new_sid, "forkOf": sid, "waitReason": None})
        return f"{c['id']}: forked session {sid} to {new_sid}"

    def _beside(self, c: dict, sid: str, cwd: str, text: str, wt: str):
        """beside.py: an Action or Q&A with its tick on. Held while the step runs it waited for go (waitReason "steps");
        beside a heavy step it waits ("heavy"); with a step run going, its own fresh session with a handoff, the session
        check in its prompt and the write guard on its file tools. False: no step run going, it goes on as before."""
        path = f"commands/{c['id']}"

        def wait(why: str, line: str):
            if c.get("status") != "waiting" or c.get("waitReason") != why:
                self.store.update(path, {"status": "waiting", "waitReason": why, "workType": wt, "waitingSince": now_iso()})
                self._answer_back(c, {"waitReason": why})
                return line
            return None
        held = bs.held_by(self.store, c)
        if held:
            return wait("steps", f"{c['id']}: waits for step {', '.join(held)} to end (it said BESIDE-WAIT)")
        runs = bs.running_steps(self.store, str(c["planId"]), c["id"])
        if not runs:
            return False
        heavy = bs.heavy_of(self.store, str(c["planId"]), runs)
        if heavy:
            return wait("heavy", f"{c['id']}: heavy step {', '.join(heavy)} runs alone, the message waits")
        plan = self.store.get(f"plans/{c['planId']}") or {}
        parts = (self.store.get(f"planVersions/{c['planId']}_v{plan.get('current', 0)}") or {}).get("parts")
        settings = self.beside.write_guard(c["id"], runs)
        self.beside.live[c["id"]] = str(c["planId"])
        steps = [str(r.get("stepId")) for r in runs]
        self.store.update(path, {"side": True, "besideSettings": settings, "besideSteps": steps})
        c = {**c, "side": True, "besideSettings": settings}
        _, context = self._fresh_choice(c, sid)
        line = self._fresh_message(c, sid, cwd, bs.note(runs, parts) + text, wt, context)
        return line + f", beside step {', '.join(steps)}"

    def _resources_wait(self, c: dict, folder: str) -> str | None:
        """F10: free disk, RAM and GPU before a run starts (resources.py). Under a limit the run waits (waitReason
        "resources") with the numbers on its row, and is checked again each round. Returns None to go on, "" while it
        keeps waiting, or the log line when it starts to wait."""
        from .resources import low, measure, run_paths
        path = f"commands/{c['id']}"
        try:
            m = measure(run_paths(folder, self.out_dir))
            under = low(m)
        except Exception as e:  # a failed reading never stops a run; it is shown on the row
            self.store.update(path, {"resources": {"error": redact(str(e), 200), "at": now_iso()}})
            return None
        if not under:
            if c.get("waitReason") == "resources":
                self.store.update(path, {"resources": {"low": [], "startedAfter": now_iso(), "at": m["at"]}})
            return None
        if c.get("status") == "waiting" and c.get("waitReason") == "resources" and (c.get("resources") or {}).get("low") == under:
            return ""
        self.store.update(path, {"status": "waiting", "waitReason": "resources", "waitingSince": c.get("waitingSince") or now_iso(),
                                 "resources": {"low": under, "at": m["at"]}})
        self._answer_back(c, {"waitReason": "resources"})
        return f"{c['id']}: waits for resources: " + "; ".join(under)

    def _claim_step(self, c: dict, sid: str) -> str | None:
        """F8: a Run step claims its run for this box before it starts; another box's claim of the same run refuses it,
        and it never starts (plan 765e20f1 s1, "Claim per run."). Returns the refusal line, or None to go on."""
        if self.claims is None or not (c.get("planId") and c.get("stepId")):
            return None
        try:
            ok, held = self.claims.take("step", sid, c["id"], "run", plan_id=c["planId"], step_id=str(c["stepId"]),
                                        key_run=root_run(self.store, c["id"]))
        except (Exception, SystemExit) as e:  # the control plane is down (Firestore refusals raise SystemExit): the run goes on
            self.store.update(f"commands/{c['id']}", {"claim": {"error": str(e).splitlines()[0][:200]}})
            return None
        if ok:
            self.store.update(f"commands/{c['id']}", {"claim": {"key": held["key"], "at": held["at"]}})
            return None
        from .claims import holder_text
        why = "Refused: " + holder_text(held) + ". The same run is never taken twice."
        self.store.update(f"commands/{c['id']}", {"status": "failed", "error": why, "endedAt": now_iso(),
                                                  "claim": {"refusedBy": held.get("machine"), "key": held.get("key")}})
        self._answer_back(c, {"status": "answered", "error": why})
        return f"{c['id']}: refused, {held.get('key')} claimed by box {held.get('machine')}"

    def _log_of(self, sid: str):
        files = list(self.logs.glob(f"*/{sid}.jsonl")) if self.logs and self.logs.is_dir() else []
        return max(files, key=lambda p: p.stat().st_size) if files else None

    def _fresh_choice(self, c: dict, sid: str) -> tuple[bool, int]:
        """(start a fresh session with a handoff?, the old session's context in tokens). The message's own choice
        (auto, always, never) over the owner's size rule in meta/runs freshOver (handoff.py; the owner's pick,
        2026-11-10: "Both")."""
        choice = c.get("fresh") if c.get("fresh") in CHOICES else "auto"
        prefs = self.prefs()
        over = prefs.get("freshOver")
        over = DEFAULT_FRESH_OVER if over is None else int(over)
        path = self._log_of(sid)
        context = last_context(path) if path else 0
        if choice == "auto" and path is None:
            return False, 0  # nothing to measure: resume as before
        return should_fresh(choice, context, over), context

    def _handed_to(self, sid: str) -> str:
        """The newest session an idle handoff (o8) moved this session to, followed down the chain; sid when none. A
        message for a handed-off session goes there, so one session is handed off once (the owner, 2026-12-03, plan
        5932c351: "Route to the new session"). "Resume as is" (fresh "never") keeps the old session."""
        seen = {sid}
        while True:
            rows = [r for r in self.store.where("commands", "freshFrom", sid)
                    if r.get("freshWhy") == "idle" and r.get("sessionId") and r["sessionId"] not in seen]
            if not rows:
                return sid
            sid = max(rows, key=lambda r: str(r.get("startedAt") or ""))["sessionId"]
            seen.add(sid)

    def _idle_choice(self, c: dict, sid: str) -> tuple[bool, int]:
        """(hand off because the session is idle over 1 hour with over 200k tokens?, its context): should_fresh_idle."""
        choice = c.get("fresh") if c.get("fresh") in CHOICES else "auto"
        path = self._log_of(sid)
        context, at = last_call(path) if path else (0, 0.0)
        return should_fresh_idle(choice, context, at, time.time()), context

    def _fresh_message(self, c: dict, sid: str, cwd: str, text: str, wt: str, context: int) -> str:
        """The message goes to a new session with a handoff built from the old session's log on this PC. A plan the
        message belongs to moves to the new session; the run row links the two."""
        from .texts import NO_CAP, turns_of

        path = self._log_of(sid)
        # P13 (the owner, 2026-12-13: "A: read prompts whole"): the turns are read whole; handoff.py leaves older turns
        # out whole when over its budget, so no owner prompt ends with "…" (the 2,000 cap here cut them after P11)
        turns = turns_of(path, NO_CAP) if path else []
        new_sid = str(uuid.uuid4())
        plan_id = str(c.get("planId") or "")
        plan = self.store.get(f"plans/{plan_id}") if plan_id else None
        parts = ((self.store.get(f"planVersions/{plan_id}_v{plan.get('current', 0)}") or {}).get("parts") if plan else None)
        text, kb = self.kb_first(c, text)
        text, bu = self.board_first(c, text)
        text, uw = self.window_first(c, text)
        bu = {**bu, **uw}
        text, pm = self.map_first(c, text, sid)  # a free session keeps its project map across a handoff
        kb = {**kb, **bu, **pm}
        logs, skills = handoff_hints(path, cwd)
        prompt = handoff_prompt(sid, str(path or ""), turns, text, plan_id, context, parts, feedback=logs, skills=skills,
                                agents=open_agents(path) if path else [])
        mode, kind = self.mode(c), c.get("kind") if c.get("kind") in KINDS else ""
        model, effort = self.run_with(c)
        step = str(c.get("stepId") or "")[:20]
        cmd = start_command(self.claude, prompt, new_sid, mode, model, effort, kind=kind, step=step)
        p = self._spawn_for(c["id"], cmd, cwd, new_sid, (model, effort, mode, kind, step))
        self.store.update(f"commands/{c['id']}", {"status": "running", "workType": wt, "pid": p.pid, "startedAt": now_iso(),
                                                  "permissionMode": mode, "model": model, "effort": effort, **self.family_fields(c),
                                                  "sessionId": new_sid, "freshFrom": sid, "contextTokens": context, "waitReason": None, **kb})
        self._answer_back(c, {"waitReason": None})
        # a step run beside others (chain.py, async) works in its own session; the plan keeps its session
        if plan_id and not c.get("side") and self.store.get(f"plans/{plan_id}"):
            self.store.update(f"plans/{plan_id}", {"sessionId": new_sid, "previousSessionId": sid, "updatedAt": now_iso()})
        return f"{c['id']}: fresh session {new_sid} with a handoff from {sid} ({context:,} tokens of context)"

    def _ask_archive(self, c: dict, sid: str, cwd: str) -> bool:
        """After 1 minute of waiting for a session open in the app, ask the archiver (archiver.py) to free it."""
        try:
            since = datetime.fromisoformat(str(c.get("waitingSince"))).timestamp()
        except ValueError:
            return False
        logs = list(self.logs.glob(f"*/{sid}.jsonl")) if self.logs and self.logs.is_dir() else []
        last = datetime.fromtimestamp(logs[0].stat().st_mtime, timezone.utc).isoformat() if logs else ""
        return self.archiver.maybe_ask(c["id"], sid, cwd, since, last)

    def _push_close(self, c: dict, sid: str) -> bool:
        """Step i9, the owner's choice (2026-11-10): "Keep waiting, push me". After CLOSE_PUSH_SECONDS waiting for a
        session open in the app that the archiver has not freed (not running, refused, or still asked), one push asks
        the owner to close that session in the app. The message keeps waiting and goes once the session is closed; no
        fresh session is started for it."""
        if c.get("closePushed") or self.push is None:
            return False
        try:
            since = datetime.fromisoformat(str(c.get("waitingSince"))).timestamp()
        except ValueError:
            return False
        if time.time() - since < CLOSE_PUSH_SECONDS or self.archiver.of(c["id"]) == "archived":
            return False
        title = ((self.store.get(f"sessions/{sid}") or {}).get("title") or sid[:8])[:80]
        n = self.push.notify("A message waits for a session open in the app",
                             f"Close \"{title}\" in the app; the message goes as soon as it is closed.",
                             f"/?run={c['id']}", f"close-{c['id']}")
        self.store.update(f"commands/{c['id']}", {"closePushed": now_iso(), "closePushDevices": n})
        return True

    def _archiver_reports(self) -> list[str]:
        """The archiver's reports go on their messages, before the messages are looked at."""
        log = []
        for cid, state, note in self.archiver.collect():
            self.store.update(f"commands/{cid}", {"archive": state, "archiveNote": note or None})
            log.append(f"{cid}: archiver {state}{': ' + note if note else ''}")
        return log

    def _archiver_freed(self) -> list[str]:
        """An archived session whose message no longer waits (sent, cancelled or deleted) is unarchived."""
        log = []
        for cid, s in list(self.archiver.state.items()):
            if s.get("state") == "archived" and (self.store.get(f"commands/{cid}") or {}).get("status") not in ("waiting", "new"):
                self.archiver.ask_unarchive(cid)
                self.store.update(f"commands/{cid}", {"archive": "unarchiving"})
                log.append(f"{cid}: the message no longer waits, the archiver is asked to unarchive its session")
        return log

    def _approve_generated(self, c: dict) -> str:
        """The owner approves the final result of a Generate (the owner's words, 2026-11-04: "the generated files I'm not
        approved must stay in a tmp folder inside current folder structure of generated files; then when I approve the
        final result of the generated step then only approved items go to plan, tmp files need to be removed (tmp
        folder and dashboard)"). Moves the approved files from <version>/tmp/ to <version>/ (never overwriting); a ticked file already in <version>/ is approved where it is (2026-11-08),
        removes the tmp folder, and deletes the plan session's "Generated" results that pointed into it.
        keepTmp (the owner's pick 2026-11-16, "Fix the dashboard": an approved answer on one Generated result approves
        that result's files alone and keeps the rest of tmp/): the other files in tmp/ stay; tmp/ goes only when empty."""
        path, cwd = f"commands/{c['id']}", c.get("cwd", "")
        folder = str(c.get("folder") or "")
        plan = self.store.get(f"plans/{c.get('planId', '')}") or {}
        why = ("No such plan." if not plan else "The plan's folder is not under a registered folder on this machine."
               if work_type_of(cwd, self.roots) == "other" or not os.path.isdir(cwd)
               else "The folder is not a plan version folder." if not re.fullmatch(r"\.plan_data/[A-Za-z0-9]+/v\d+", folder)
               or folder.split("/")[1] != plan.get("id") else "")
        if why:
            self.store.update(path, {"status": "failed", "endedAt": now_iso(), "error": why})
            return f"{c['id']}: refused, {why}"
        base = (Path(cwd) / folder).resolve()
        tmp = base / "tmp"
        moved, skipped = [], []
        for rel in c.get("keep") or []:
            src = (Path(cwd) / str(rel)).resolve()
            # subfolders count too (the owner, 2026-11-10: "do as suggested": "let Approve take subfolders"), e.g.
            # <version>/pictures/1-plans-board-PASS.png
            if src.is_file() and base in src.parents and tmp not in src.parents:  # already in the version folder: approved in place
                moved.append({"from": str(rel), "to": src.relative_to(Path(cwd).resolve()).as_posix()})
                continue
            if not src.is_file() or tmp not in src.parents:
                skipped.append(str(rel))
                continue
            at = base / src.parent.relative_to(tmp)  # tmp/pictures/x.png goes to <version>/pictures/x.png
            at.mkdir(parents=True, exist_ok=True)
            dest, n = at / src.name, 2
            while dest.exists():  # never overwrite: -2, -3
                dest = at / f"{src.stem}-{n}{src.suffix}"
                n += 1
            shutil.move(str(src), str(dest))
            moved.append({"from": str(rel), "to": dest.relative_to(Path(cwd).resolve()).as_posix()})
        if tmp.is_dir() and not c.get("keepTmp"):
            shutil.rmtree(tmp)
        elif tmp.is_dir() and not any(tmp.iterdir()):
            tmp.rmdir()
        if moved:  # the plan's Generated section (the owner, 2026-11-04: "not new version because the generated just is
            # the artifact to visualize the plan, it is the supplement for the current version"): one small record per
            # plan, the approved files per version folder; never a plan version
            rec = self.store.get(f"planGenerated/{plan['id']}") or {"planId": plan["id"], "versions": {}}
            key = folder.rsplit("/", 1)[1]
            rec.setdefault("versions", {}).setdefault(key, [])
            for m in moved:
                name = m["to"].rsplit("/", 1)[-1]
                if any(x.get("file") == m["to"] for x in rec["versions"][key]):
                    continue
                given = (c.get("kinds") or {}).get(m["from"], "")
                rec["versions"][key].append({"file": m["to"], "kind": generated_kind(name, str(given)), "at": now_iso()})
            self.store.put_many({f"planGenerated/{plan['id']}": rec})
        removed = 0
        for item_id in c.get("drop") or []:
            item = self.store.get(f"inbox/{item_id}") or {}
            if (item.get("kind") == "result" and item.get("sessionId") == plan.get("sessionId")
                    and str(item.get("title", "")).lower().startswith("generated")):
                self.store.delete(f"inbox/{item_id}")
                removed += 1
        self.store.update(path, {"status": "done", "endedAt": now_iso(), "moved": moved, "skipped": skipped,
                                 "removed": removed})
        return f"{c['id']}: approved {len(moved)} generated file(s), removed tmp and {removed} result(s)"

    def _delete_plan_files(self, c: dict) -> str:
        r"""A deleted plan's own folder on this PC (the owner's words, 2026-11-05: "confirmed, deleting a plan will also
        remove that plan's own folder, <project>\.plan_data\<plan id>\, and nothing outside it"). Only
        <cwd>/.plan_data/<plan id>/, and only once the plan's record is gone; the command then deletes itself."""
        path, cwd, pid = f"commands/{c['id']}", c.get("cwd", ""), str(c.get("plan") or "")
        why = ("Not a plan id." if not re.fullmatch(r"[A-Za-z0-9]+", pid)
               else "The plan still exists; its files stay." if self.store.get(f"plans/{pid}")
               else "The plan's folder is not under a registered folder on this machine."
               if work_type_of(cwd, self.roots) == "other" or not os.path.isdir(cwd) else "")
        if why:
            self.store.update(path, {"status": "failed", "endedAt": now_iso(), "error": why})
            return f"{c['id']}: refused, {why}"
        root = (Path(cwd) / ".plan_data").resolve()
        target = (root / pid).resolve()
        gone = False
        if target.parent == root and target.is_dir():
            shutil.rmtree(target)
            gone = True
        self.store.delete(path)
        return f"{c['id']}: plan {pid} deleted, its folder {'removed' if gone else 'was not there'}"

    def _job_clear(self, c: dict) -> str:
        """The owner's Clear on a finished detached job (jobs.clear): bridge work only, no Claude run. Done, the job's
        row and the command go; refused (unknown, still going), the command stays failed with why, for the page."""
        from . import jobs as jobs_mod
        path, jid = f"commands/{c['id']}", str(c.get("target") or "")
        try:
            state = jobs_mod.clear(jid, getattr(self.jobs, "root", None))
        except ValueError as e:
            self.store.update(path, {"status": "failed", "endedAt": now_iso(), "error": str(e)})
            return f"{c['id']}: clear refused, {e}"
        self.store.delete(f"jobs/{jid}")
        self.store.delete(path)
        return f"{c['id']}: job {jid} ({state}) cleared from the board, its folder kept"

    def _job_stop(self, c: dict) -> str:
        """The owner's Stop on a running detached job (jobs.stop; the owner, 2026-12-04: "do the extra for F9"): bridge
        work only, no Claude run. Done, the command goes and the next scan shows the job stopped; refused, it stays
        failed with why, for the page."""
        from . import jobs as jobs_mod
        path, jid = f"commands/{c['id']}", str(c.get("target") or "")
        try:
            how = jobs_mod.stop(jid, getattr(self.jobs, "root", None))
        except ValueError as e:
            self.store.update(path, {"status": "failed", "endedAt": now_iso(), "error": str(e)})
            return f"{c['id']}: stop refused, {e}"
        self.store.delete(path)
        return f"{c['id']}: job {jid} {how}"

    def _phase(self, c: dict) -> str:
        """The owner's phase button (the owner, 2026-11-20: "build so the phase change only bridge work, no touch LLM"):
        the bridge records the move as a plain plan version itself, with the owner's order word for word; no Claude
        run. Done, the command goes; refused, it stays failed with why, for the page to show."""
        path, pid = f"commands/{c['id']}", str(c.get("planId") or "")
        plan = self.store.get(f"plans/{pid}") if pid else None
        try:
            if not plan:
                raise ValueError(f"no plan {pid}")
            ib = Inbox(self.store, self.machine, self.roots, "", plan.get("cwd") or "", push=self.push)
            n = ib.plan_version(pid, "", "", phase=str(c.get("phase") or ""), order=str(c.get("ownerText") or ""))
        except ValueError as e:
            self.store.update(path, {"status": "failed", "endedAt": now_iso(), "error": str(e)})
            return f"{c['id']}: phase refused, {e}"
        self.store.delete(path)
        return f"{c['id']}: plan {pid} moved to {c.get('phase')} as v{n}"

    def _ledger(self, c: dict) -> str:
        """The owner's ledger buttons on the plan page (ledger.owner; plan 744e27b6 s6): waive a slot, tick an
        assumption, open a slot again, approve a spec line. Bridge work only, no Claude run. Done, the command goes;
        refused, it stays failed with why, for the page to show."""
        from . import ledger
        path, pid = f"commands/{c['id']}", str(c.get("planId") or "")
        try:
            said = ledger.owner(self.store, pid, str(c.get("op") or ""), str(c.get("slot") or ""),
                                str(c.get("feature") or ""), str(c.get("ownerText") or c.get("note") or ""))
        except ValueError as e:
            self.store.update(path, {"status": "failed", "endedAt": now_iso(), "error": str(e)})
            return f"{c['id']}: ledger refused, {e}"
        self.store.delete(path)
        return f"{c['id']}: plan {pid} ledger, {said}"

    def bigjob_guard(self, j: dict, part: dict, going: list[dict]) -> str:
        """The write guard of a big job's part (bigjob.py, wall 4): the files the parts going beside it wrote, read from
        their sessions' logs (the manager's own log for a part it does itself). Returns the settings file's path."""
        runs = []
        for g in going:
            if g["id"] == part["id"]:
                continue
            if g.get("by") == "self":
                runs.append({"id": f"{j['id']}-manager", "sessionId": j.get("manager"), "stepId": g["id"], "startedAt": g.get("startedAt")})
            elif g.get("runs"):
                r = self.store.get(f"commands/{g['runs'][-1]}") or {}
                if r.get("sessionId"):
                    runs.append({**r, "stepId": g["id"]})
        return self.beside.write_guard(f"bigjob-{j['id']}-{part['id']}", runs)

    def _bigjobs(self) -> list[str]:
        """Each round: the big jobs going on this box are ticked (bigjob.tick: ended runs, run again once, ask), and the
        write guard of each fresh part going is refreshed with the parts going beside it now."""
        from . import bigjob
        now = time.time()
        last = getattr(self, "_bigjob_at", None)
        if last is None or now - last < BIGJOB_EVERY:  # p16: a round asks the store nothing it does not need; the
            if last is None:                          # jobs are read once a minute (job_next starts parts at once)
                self._bigjob_at = now
            return []
        self._bigjob_at = now
        out = []
        for j in self.store.where("bigJobs", "state", "on"):
            if j.get("machine") != self.machine:
                continue
            for line in bigjob.tick(self.store, j["id"], self.bigjob_guard):
                out.append(f"big job {j['id']}: {line}")
            j = self.store.get(f"bigJobs/{j['id']}") or {}
            going = [p for p in (j.get("parts") or {}).values() if p.get("state") == "running"]
            for p in going:
                if p.get("by") != "self" and len(going) > 1:
                    try:
                        self.bigjob_guard(j, p, going)
                    except (OSError, ValueError):
                        pass  # the guard keeps its last list
        return out

    def _bigjob_owner(self, c: dict) -> str:
        """The owner's Go on (with a new cost cap) or Stop on a big job that asks (bigjob.py)."""
        from . import bigjob
        path = f"commands/{c['id']}"
        try:
            words = str(c.get("ownerText") or "")
            said = (bigjob.stop(self.store, str(c.get("jobId") or ""), words) if c.get("op") == "stop"
                    else bigjob.owner_go_on(self.store, str(c.get("jobId") or ""), c.get("cap"), words))
        except (ValueError, TypeError) as e:
            self.store.update(path, {"status": "failed", "endedAt": now_iso(), "error": str(e)})
            return f"{c['id']}: big job refused, {e}"
        self.store.delete(path)
        return f"{c['id']}: {said}"

    def _projects(self, c: dict) -> str:
        """The owner's buttons on the Projects page and the Settings group "Projects and jobs" (projects.owner; plan
        54825b10): make, rename, set default, delete, move a plan, set the cost cap, move a session. Bridge work only, no Claude run.
        Done, the command goes; refused, it stays failed with why, for the page to show."""
        from . import projects
        path = f"commands/{c['id']}"
        try:
            said = projects.owner(self.store, str(c.get("op") or ""), str(c.get("project") or ""), str(c.get("name") or ""),
                                  str(c.get("planId") or ""), c.get("value"), str(c.get("session") or ""))
        except ValueError as e:
            self.store.update(path, {"status": "failed", "endedAt": now_iso(), "error": str(e)})
            return f"{c['id']}: projects refused, {e}"
        self.store.delete(path)
        return f"{c['id']}: projects, {said}"

    def _owner_receipt(self, c: dict) -> str:
        """The owner's "I checked it" button on a step (stepcheck.owner_confirm): bridge work only, no Claude run.
        Done, the command goes and the plan's chain moves on; refused, it stays failed with why, for the page."""
        from .stepcheck import owner_confirm
        path, pid, sid = f"commands/{c['id']}", str(c.get("planId") or ""), str(c.get("stepId") or "")
        plan = self.store.get(f"plans/{pid}") if pid else None
        try:
            if not plan:
                raise ValueError(f"no plan {pid}")
            owner_confirm(self.store, {**plan, "id": pid}, sid, str(c.get("note") or ""), self.push)
        except ValueError as e:
            self.store.update(path, {"status": "failed", "endedAt": now_iso(), "error": str(e)})
            return f"{c['id']}: owner receipt refused, {e}"
        self.store.delete(path)
        try:
            self.chains.after({"planId": pid})
        except Exception:  # the chain re-checks on the next run's end and at the bridge's start
            pass
        return f"{c['id']}: {pid} {sid} done on the owner's receipt"

    def _step_gate(self, c: dict) -> str:
        """C, the owner's answer on a step's gate question (stepgate.act): bridge work only, no Claude run; the plan's
        chain moves on when the step settled."""
        from .stepgate import act, cancel_step
        item = self.store.get(f"inbox/{c.get('inboxId', '')}") or {}
        cancelled = item.get("kind") == "result" and item.get("verdict") == "failed"
        if not item.get("stepGate") and not cancelled:
            self.store.update(f"commands/{c['id']}", {"status": "failed", "endedAt": now_iso(), "error": "no gate question"})
            return f"{c['id']}: no gate question {c.get('inboxId')}"
        line, settled = cancel_step(self.store, item, self.push) if cancelled else act(self.store, item, self.machine, self.push)
        self.store.delete(f"commands/{c['id']}")
        if settled:
            try:
                self.chains.after({"planId": item.get("planId", "")})
            except Exception:  # the chain re-checks on the next run's end and at the bridge's start
                pass
        return line

    def _move(self, c: dict) -> str:
        """The owner's Continue, Run again or Go back on a result (moves.py): bridge work; a run it starts is a new command."""
        from .moves import act
        if c.get("box"):
            return self._move_here(c)
        try:
            line = act(self.store, c, self.machine)
        except ValueError as e:
            self.store.update(f"commands/{c['id']}", {"status": "failed", "endedAt": now_iso(), "error": str(e)})
            return f"{c['id']}: refused, {e}"
        self.store.update(f"commands/{c['id']}", {"status": "done", "endedAt": now_iso(), "said": line})
        return f"{c['id']}: {line}"

    def _move_here(self, c: dict) -> str:
        """Continue on the box the owner picked, this one (sends.py): off the loop, since it waits for the copies sent
        here; the move is made after the last of them, or not at all."""
        self.store.update(f"commands/{c['id']}", {"status": "running", "startedAt": now_iso()})

        def go():
            from .moves import act, would_start
            pid, rid, nxt = str(c.get("planId") or ""), str(c.get("resultId") or ""), str(c.get("next") or "")
            try:
                if c.get("box") != self.machine or c.get("move") != "continue":
                    raise ValueError("a box is picked for Continue, on that box")
                self.sends.wait(pid, rid, nxt, c.get("sends") or {})
                plan = self.store.get(f"plans/{pid}") or {}
                starts = self.copies.start_recs(pid, would_start(self.store, pid, rid, nxt), quiet=True)
                away = self.copies.home(plan, self.store.get(f"planFolders/{pid}") or {})
                if away and not starts:
                    raise ValueError(f"that run has no copy to start from on box {self.machine}; its real folders are on box {away}")
                fields = {"status": "done", "said": act(self.store, c, self.machine, starts[0]["cwd"] if away else "")}
            except (ValueError, CopyError) as e:
                fields = {"status": "failed", "error": redact(str(e), 600)}
            except Exception as e:  # noqa: BLE001: shown on the page's button
                fields = {"status": "failed", "error": redact(f"{type(e).__name__}: {e}", 400)}
            self.store.update(f"commands/{c['id']}", {**fields, "endedAt": now_iso()})
        t = threading.Thread(target=go, daemon=True)
        self.copies.ends.append(t)
        t.start()
        return f"{c['id']}: continue on {c.get('box')}"

    def _put(self, c: dict) -> str:
        """The owner's Put in real folder or Undo on a result (puts.py): the list, or the write of that list. Off the loop:
        hashing a big folder takes a while."""
        self.store.update(f"commands/{c['id']}", {"status": "running", "startedAt": now_iso()})

        def go():
            try:
                fields = {"status": "done", "said": self.puts.act(c)}
            except PutError as e:
                fields = {"status": "failed", "error": str(e)}
            except Exception as e:  # noqa: BLE001: shown on the page's button
                fields = {"status": "failed", "error": redact(f"{type(e).__name__}: {e}", 400)}
            self.store.update(f"commands/{c['id']}", {**fields, "endedAt": now_iso()})
        t = threading.Thread(target=go, daemon=True)
        self.copies.ends.append(t)
        t.start()
        return f"{c['id']}: put, {c.get('stage') or 'look'}"

    def _fork(self, c: dict) -> str:
        """The owner's Fork on a result (forks.py): the new plan and its own copy, off the loop; then its session starts."""
        self.store.update(f"commands/{c['id']}", {"status": "running", "startedAt": now_iso()})

        def go():
            try:
                fields = {"status": "done", **self.forks.act(c)}
            except ForkError as e:
                fields = {"status": "failed", "error": redact(str(e), 600)}
            except Exception as e:  # noqa: BLE001: shown on the page's button
                fields = {"status": "failed", "error": redact(f"{type(e).__name__}: {e}", 400)}
            self.store.update(f"commands/{c['id']}", {**fields, "endedAt": now_iso()})
        t = threading.Thread(target=go, daemon=True)
        self.copies.ends.append(t)
        t.start()
        return f"{c['id']}: fork of {c.get('forkFrom')} {c.get('resultId')}"

    def _copies_answer(self, c: dict) -> str:
        """The owner's answer on a closed plan's copies (copies.py): bridge work only, no Claude run."""
        item = self.store.get(f"inbox/{c.get('inboxId', '')}") or {}
        if not item.get("copiesGate"):
            self.store.update(f"commands/{c['id']}", {"status": "failed", "endedAt": now_iso(), "error": "no question about copies"})
            return f"{c['id']}: no question about copies {c.get('inboxId')}"
        line = self.copies.answer(item)
        self.store.delete(f"commands/{c['id']}")
        return line

    # s8, the missed-expectation log (plan 6ac2e964; the owner's pick 2026-12-05 "Build now"): the owner's one line on
    # what a result missed becomes a KB find (area "missed"), and a plan run with the edge-case round reads the newest.
    MISSED_KINDS = ("edge case", "limit", "unstated goal")

    def _missed(self, c: dict) -> str:
        path, iid = f"commands/{c['id']}", str(c.get("inboxId") or "")
        kind = c.get("kind") if c.get("kind") in self.MISSED_KINDS else "edge case"
        text = " ".join(str(c.get("text") or "").split())[:600]
        item = self.store.get(f"inbox/{iid}") if iid else None
        if not item or not text:
            self.store.update(path, {"status": "failed", "endedAt": now_iso(), "error": "A missed note needs its card and one line."})
            return f"{c['id']}: refused, no card or no text"
        from .records import Records, ollama_embed
        rec = Records(self.store, lambda t, k="document": ollama_embed(t, k, timeout=30), by="bridge")
        title = str(item.get("title") or "")[:120]
        rid = rec.add("find", f"Missed ({kind}) on \"{title}\": {text}", area="missed", plan=str(item.get("planId") or ""),
                      step=str(item.get("stepId") or ""), source=f"inbox {iid}", words_=text, check=False)
        self.store.update(f"inbox/{iid}", {"missed": {"kind": kind, "text": text, "at": now_iso(), "record": rid}})
        self.store.update(path, {"status": "done", "endedAt": now_iso(), "record": rid})
        return f"{c['id']}: missed note on {iid} saved as {rid}"

    def _recent_misses(self, n: int = 10) -> list[dict]:
        """The newest missed notes, for the edge-case round (s5 reads them)."""
        try:
            got = self.store.find("records", [("area", "EQUAL", "missed")], "n", True, n)
        except Exception:
            return []
        return [r for r in got if r.get("status", "active") == "active"][:n]

    def _check(self, c: dict) -> str:
        """"Check now" on a session page: writes what the wait rule sees, once, on the command itself."""
        st = session_status(self.logs, c.get("sessionId", ""))
        self.store.update(f"commands/{c['id']}", {"status": "done", "endedAt": now_iso(), "check": st})
        return f"{c['id']}: checked {c.get('sessionId', '')}"

    def _plan(self, c: dict) -> str:
        """A plan from a session: pages, notes per page, then a new session writes the plan (planfrom.py)."""
        path, cid = f"commands/{c['id']}", c["id"]
        src, cwd = c.get("sourceSessionId", ""), c.get("cwd", "")
        log = find_log(self.logs, src)
        if log is None:  # Claude Code deleted it after 30 days: the backup's copy (logbackup.py)
            from .logbackup import backup_root, find

            log = find(None, src, backup_root())
        why = ("No session to read." if not src else "No claude CLI on this machine." if not self.claude
               else "The session's folder is not under a registered folder on this machine."
               if work_type_of(cwd, self.roots) == "other" or not os.path.isdir(cwd)
               else "The session's log is not on this machine." if log is None else "")
        if why:
            self.store.update(path, {"status": "failed", "error": why})
            return f"{cid}: refused, {why}"
        folder = self.out_dir / "plans" / cid
        self.store.update(path, {"status": "running", "stage": "Reading the log", "startedAt": now_iso(),
                                 "workType": work_type_of(cwd, self.roots), "pagesDir": str(folder)})
        self.reading[cid] = {"proc": None, "stop": False}
        threading.Thread(target=self._read_and_plan, args=(c, log, folder), daemon=True).start()
        return f"{cid}: reading session {src}"

    def _earlier_notes(self, c: dict, folder: Path) -> dict[tuple[int, str], str]:
        """Notes already written for this session (the owner's words, 2026-11-09: "if you don't see anything then the
        plan session need to write down to temp folder so I can restart if this issue happen again"; approved: "Yes,
        build this in the bridge"). {(page number, page text): the notes run's output} from this run's own folder and
        from every earlier plan run on the same session. Read before write_pages rewrites this folder's pages."""
        src = c.get("sourceSessionId", "")
        dirs = [folder] + [Path(x["pagesDir"]) for x in self.store.where("commands", "sourceSessionId", src)
                           if x.get("action") == "plan" and x.get("pagesDir") and x.get("id") != c["id"]]
        found: dict[tuple[int, str], str] = {}
        for d in dirs:
            for out in sorted(d.glob("notes-*.out")) if d.is_dir() else []:
                page = d / f"page-{out.stem[6:]}.txt"
                try:
                    raw, text = out.read_text(encoding="utf-8", errors="replace"), page.read_text(encoding="utf-8")
                except (OSError, ValueError):
                    continue
                res = parse_result(raw)
                if res.get("result") and not res.get("is_error") and out.stem[6:].isdigit():
                    found.setdefault((int(out.stem[6:]), text), raw)
        return found

    def _read_and_plan(self, c: dict, log: Path, folder: Path) -> None:
        path, cid, r = f"commands/{c['id']}", c["id"], self.reading[c["id"]]
        env = self._run_env()
        try:
            earlier = self._earlier_notes(c, folder)
            pages, quotes, reused = write_pages(log, folder), {"checked": 0, "marked": 0}, 0
            self.store.update(path, {"pages": pages, "stage": f"Read {len(pages)} pages", "pausedUntil": None})
            for i, pg in enumerate(pages, 1):
                if r["stop"]:
                    break
                old = earlier.get((i, (folder / pg["file"]).read_text(encoding="utf-8")))
                if old is not None:  # the same page as an earlier run: keep its notes, no new notes run
                    (folder / f"notes-{i:02d}.out").write_text(old, encoding="utf-8")
                    code, res, reused = 0, parse_result(old), reused + 1
                    self.store.update(path, {"reused": reused})
                else:
                    g = self._guard(cid, "page", f"page {i} of {len(pages)}")
                    if g is None:
                        return
                    self.store.update(path, {"stage": f"Notes on page {i} of {len(pages)}", "budget": g})
                    with open(folder / pg["file"], encoding="utf-8") as inp, \
                            open(folder / f"notes-{i:02d}.out", "w", encoding="utf-8") as out:
                        r["proc"] = self.popen(note_command(self.claude, i, len(pages)), cwd=str(folder), env=env,
                                               stdin=inp, stdout=out, stderr=subprocess.DEVNULL)
                        try:
                            code = r["proc"].wait(NOTE_SECONDS)
                        except subprocess.TimeoutExpired:
                            _kill_tree(r["proc"])
                            raise RuntimeError(f"The notes on page {i} took over {NOTE_SECONDS // 60} minutes.")
                    res = parse_result((folder / f"notes-{i:02d}.out").read_text(encoding="utf-8", errors="replace"))
                    if self.budget is not None:  # the window's rise over this page's cost tunes the next estimate
                        w = self.budget.window()
                        self.budget.learn(g.get("used"), w["percent"] if w else None, res.get("total_cost_usd"))
                if r["stop"]:
                    break
                if res.get("api_error") == "usage_limit_reached":  # paused, not failed: safe to continue after the reset
                    self._pause(cid, res, f"Paused at page {i} of {len(pages)}: usage limit")
                    return
                if code != 0 or res.get("is_error") or not res.get("result"):
                    raise RuntimeError(f"The notes on page {i} failed: " + str(res.get("result") or f"exit {code}")[:300])
                notes, seen, off = mark_quotes(res["result"], (folder / pg["file"]).read_text(encoding="utf-8"), i)
                (folder / f"notes-{i:02d}.md").write_text(notes, encoding="utf-8")
                quotes = {"checked": quotes["checked"] + seen, "marked": quotes["marked"] + off}
                self.store.update(path, {"quotes": quotes})
            if r["stop"]:
                self.store.update(path, {"status": "stopped", "endedAt": now_iso()})
                return
            g = self._guard(cid, "write", "the plan write")
            if g is None:
                return
            sid = str(uuid.uuid4())
            prompt = plan_prompt(c.get("sourceSessionId", ""), folder, len(pages), cid, str(c.get("goal") or "")[:2000],
                                 c.get("intent"), self.run_with(c)[0], bool(c.get("edgeRound")),
                                 self._recent_misses() if c.get("edgeRound") else None)
            cmd = start_command(self.claude, prompt, sid, self.mode(c), *self.run_with(c)) + ["--add-dir", str(folder), "--disallowedTools", NO_EDITS]
            p = self._spawn(cid, cmd, c.get("cwd", ""))
            self.store.update(path, {"sessionId": sid, "pid": p.pid, "stage": "Writing the plan", "prompt": prompt, "budget": g})
        except Exception as e:  # a failed page run or an unreadable log ends this plan, never the bridge
            self.store.update(path, {"status": "failed", "endedAt": now_iso(), "error": redact(str(e), 800)})
        finally:
            self.reading.pop(cid, None)

    def _guard(self, cid: str, what: str, name: str) -> dict | None:
        """Step i5 (the owner's choice, 2026-11-12: "Page by page"): the next run's cost against the 5-hour window left
        (budget.py). The guard's numbers when the run may go; None when the plan paused before it."""
        if self.budget is None:
            return {}
        g = self.budget.check(what)
        if g.get("ok"):
            return g
        try:
            at = datetime.fromisoformat(g["resetsAt"]) if g.get("resetsAt") else None
        except ValueError:
            at = None
        text = (f"Budget guard: {name} needs about {g['need']}% of the 5-hour window, {g['left']}% is left. "
                f"Paused before it; it goes on at the reset.")
        self._pause(cid, {"result": text}, f"Paused before {name}: budget guard", at)
        self.store.update(f"commands/{cid}", {"budget": g})
        return None

    def _stop(self, c: dict) -> str:
        """Stops a run. A stop sent by Delete (the owner's choice, 2026-11-03: "Delete also stops the session's work")
        aims at a run whose record is already gone; the stop then deletes itself too, so nothing of the run is left."""
        target = c.get("target", "")
        if c.get("deleting"):
            self._kill(target)
            self.store.delete(f"commands/{c['id']}")
            return f"{c['id']}: stopped deleted run {target}"
        if target in self.reading:  # a plan still reading pages: stop after killing the page run
            r = self.reading[target]
            r["stop"] = True
            if r["proc"] is not None and r["proc"].poll() is None:
                _kill_tree(r["proc"])
            self.store.update(f"commands/{c['id']}", {"status": "done", "endedAt": now_iso()})
            return f"{c['id']}: stopping {target}"
        p = self.procs.get(target)
        if p is not None and (self.store.get(f"commands/{target}") or {}).get("status") == "stopping":
            # Stop pressed again on a run being stopped: folded; _finish ends it as stopped (run 011d6dbe, 2026-11-29,
            # ended "failed" because its second Stop wrote stopped first)
            if p.poll() is None:
                _kill_tree(p)
            self.store.update(f"commands/{c['id']}", {"status": "done", "endedAt": now_iso(), "folded": True})
            return f"{c['id']}: {target} is already being stopped"
        if p is None or p.poll() is not None:
            # No process here (the owner's words, 2026-11-18: "the stop button always show when run item is not done
            # or stopped or canceled"): a run still new, waiting, paused or stuck in running/stopping ends as stopped;
            # a failed or lost run keeps its status (its record says why it ended).
            with self.auto_lock:
                (self.auto or {}).pop(target, None)
            t = self.store.get(f"commands/{target}") or {}
            old = t.get("status")
            if old in ("new", "waiting", "paused", "running", "stopping"):
                self._end_stopped({**t, "id": target})
                self.store.update(f"commands/{c['id']}", {"status": "done", "endedAt": now_iso()})
                return f"{c['id']}: stopped {target} ({old}, no process)"
            if old == "stopped":  # pressed again while an earlier Stop waited: one Stop, no failed rows (2026-11-30: 8 of them)
                self.store.update(f"commands/{c['id']}", {"status": "done", "endedAt": now_iso(), "folded": True})
                return f"{c['id']}: {target} is already stopped"
            self.store.update(f"commands/{c['id']}", {"status": "failed", "error": "That run is not running on this machine."})
            return f"{c['id']}: nothing to stop"
        _kill_tree(p)
        self.store.update(f"commands/{target}", {"status": "stopping"})
        self.store.update(f"commands/{c['id']}", {"status": "done", "endedAt": now_iso()})
        return f"{c['id']}: stopped {target}"

    def _kill(self, target: str) -> None:
        r = self.reading.get(target)
        if r is not None:
            r["stop"] = True
            if r["proc"] is not None and r["proc"].poll() is None:
                _kill_tree(r["proc"])
        p = self.procs.get(target)
        if p is not None and p.poll() is None:
            _kill_tree(p)

    def _finish(self, cid: str, p: subprocess.Popen) -> str:
        # the run leaves self.procs only after its end is written: a write Firestore refuses (429 quota, network)
        # raises, the run stays, and the next step writes it again (the owner's pick, 2026-11-11: "Close it + fix +
        # restart"; run 18442aa6 stayed "running" for hours when its write met a 429)
        out = (self.out_dir / f"{cid}.out").read_text(encoding="utf-8", errors="replace")
        err_path = self.out_dir / f"{cid}.err"
        err = err_path.read_text(encoding="utf-8", errors="replace") if err_path.is_file() else ""
        stopped = (self.store.get(f"commands/{cid}") or {}).get("status") == "stopping"
        fields = {"endedAt": now_iso(), "exitCode": p.returncode}
        r = parse_result(out)
        done_at = datetime.fromtimestamp((self.out_dir / f"{cid}.out").stat().st_mtime, timezone.utc).isoformat()
        fields.update(run_cost(self.logs, r, self.store.get(f"commands/{cid}") or {}, fields["endedAt"], done_at))
        try:  # the run's agent count on its record (subagents.py), for the run's head; 0 is not written
            from .subagents import count as agent_count
            n = agent_count(out)
            if n:
                fields["subagents"] = n
                if self.agents_work is not None:  # its background agents may work on after this end (agentswork.py)
                    self.agents_work.add(cid)
        except Exception:  # noqa: BLE001: the count never stops a run's end from being written
            pass
        first_chunk = self.chunks.take(cid)
        if first_chunk is not None:
            fields["tel"] = {**(fields.get("tel") or {}), "firstChunkMs": first_chunk}
        if r.get("engine") == "gemini":  # s9: a search's first-token time and source links, from its result line
            fields.update({"firstTokenMs": r.get("firstTokenMs"), "totalMs": r.get("duration_ms"),
                           "sources": r.get("sources") or []})
        if r.get("engine") in ("ollama", "vllm"):  # s3, s7: a local run's measured speed and token counts, from its result line
            fields.update({k: r.get(k) for k in ("firstTokenMs", "loadMs", "promptTokens", "outputTokens", "tokensPerSec",
                                                 "stoppedOnRepeat", "numCtx", "context", "budgetCounts")})
            fields.update({k: r[k] for k in ("modelCalls", "toolCalls") if k in r})  # s3b: an agent run's tool calls
            fields["totalMs"] = r.get("duration_ms")
        if not stopped and p.returncode != 0 and (self.store.get(f"commands/{cid}") or {}).get("roundPausing"):
            # F6: killed at the round budget: paused, and only the owner's Open next round continues it
            self.store.update(f"commands/{cid}", {**fields, "status": "paused", "roundPaused": True, "roundPausing": False,
                                                  "stage": "Paused: round budget", "pausedUntil": "you open the next round",
                                                  "pausedUntilAt": None, "autoContinue": False, "autoBy": None})
            self.procs.pop(cid, None)
            self.sid_of.pop(cid, None)
            return f"{cid}: paused, round budget"
        if not stopped and r.get("api_error") == "usage_limit_reached":
            # paused, not failed: Continue (or the auto continue at the reset) does the leftover work; an answer's
            # inbox item stays as it is until then
            self.store.update(f"commands/{cid}", fields)
            self.procs.pop(cid, None)
            self.sid_of.pop(cid, None)
            self._pause(cid, r, "Paused: usage limit")
            if (self.store.get(f"commands/{cid}") or {}).get("action") == "evidence":
                ev = self.store.get(f"commands/{cid}") or {}
                self.store.update(f"planEvidence/{ev.get('planId')}_{ev.get('stepId')}", {"state": "idle", "what": None,
                                  "error": "Paused by the usage limit: press the button again after the reset.", "updatedAt": now_iso()})
            c = self.store.get(f"commands/{cid}") or {}
            if c.get("action") == "coordinator":  # F7: never reaches the owner; the asker hears why
                self.coordinator.finished(c, "paused", "", "Paused by the usage limit.")
                self.chains.lead_answer(str(c.get("questionId") or ""))  # a room lead's pick: none, the rules' order
            elif c.get("action") == "ask_run":
                self.asks.finished(c, "paused", "", "Paused by the usage limit.")
            elif self.push is not None:
                self.push.notify(f"Run paused until {c.get('pausedUntil', 'the reset')}",
                                 "Continue on the page" + (", or it continues by itself at the reset." if c.get("autoContinue") else "."),
                                 f"/?run={cid}", cid)
            return f"{cid}: paused, usage limit"
        if stopped:
            fields["status"] = "stopped"
        elif r.get("is_error"):
            # claude ran but reported an error: show its message, not the raw JSON. A run that fails before its first
            # turn (subtype error_during_execution, e.g. "No conversation found with session ID") has no "result":
            # its message is in "errors" and in .err (the owner's OK, 2026-11-12: "show error approved")
            errs = "; ".join(str(e) for e in (r.get("errors") or []) if e)
            fields["status"] = "failed"
            fields["error"] = redact(str(r.get("result") or errs or r.get("terminal_reason") or err.strip()[-800:]
                                         or "claude reported an error"), 800)
        elif p.returncode == 0:
            fields["status"] = "done"
            # the result itself is not stored: the page reads the whole text from <cid>.out on this PC (texts.py; the
            # owner's choice, 2026-11-08: "the dashboard only load the file stored on the PC")
        else:
            fields["status"] = "failed"
            fields["error"] = redact(str(r.get("result") or (err or out or "")[-800:]), 800)
        if fields["status"] in ("done", "failed"):
            # F11 run end guard: a last reply with a promise, or a Run step with no step report, is flagged (endguard.py)
            try:
                from .endguard import flag
                g = flag(self.store, self.store.get(f"commands/{cid}") or {}, str(r.get("result") or ""), fields["endedAt"])
                if g:
                    fields["endGuard"] = g
            except Exception as e:  # the guard never stops a run's end from being written
                fields["endGuard"] = {"error": redact(str(e), 200), "at": fields["endedAt"]}
        if (self.store.get(f"commands/{cid}") or {}).get("besideSettings") and fields["status"] in ("done", "failed", "stopped"):
            try:  # beside.py: its files a running step also wrote, and its send again after BESIDE-WAIT
                fields.update(self.beside.ended({**(self.store.get(f"commands/{cid}") or {}), **fields},
                                                str(r.get("result") or "") if fields["status"] == "done" else ""))
            except Exception as e:  # noqa: BLE001: the check never stops a run's end from being written
                fields["besideError"] = redact(str(e), 200)
        self.store.update(f"commands/{cid}", fields)
        self.procs.pop(cid, None)
        self.sid_of.pop(cid, None)
        c = self.store.get(f"commands/{cid}") or {}
        if fields["status"] == "done" and c.get("action") == "plan" and self.budget is not None:
            self.budget.wrote(fields.get("costUsd"))  # step i5: the plan write's measured cost for the next guard
        orphans = None
        retry = self.retry_lost_server(cid, fields.get("error", "")) if fields["status"] == "failed" else None
        if retry:
            c = self.store.get(f"commands/{cid}") or {}  # continuedBy: a chain follows it; its answers ride on the retry
        elif fields["status"] == "done":
            # no followUp text: the page reads the run's whole result from the PC (texts.py, the owner's choice,
            # 2026-11-08: "From the PC too")
            self._answer_back(c, {"status": "delivered", "deliveredAt": now_iso(), "deliveredVia": "resume", "error": None})
        elif fields["status"] == "stopped":
            self._answer_back(c, {"status": "closed", "error": "Stopped on the page before it reached the session."})
        elif NO_SESSION in (fields.get("error") or "") and c.get("inboxId"):
            # an orphan: the session's transcript is gone, so every try fails the same way. Close this answer and the
            # other answers waiting for the same session, never retried (the owner's words, 2026-11-13: "close and no
            # rerty for same orphan cases")
            orphans = self._close_orphans(c)
            self._answer_back(c, {"status": "closed", "error": ORPHAN_NOTE})
        else:
            self._answer_back(c, {"status": "answered", "lastTryAt": now_iso(),
                                  "error": fields.get("error") or f"The message run {fields['status']}."})
        # F7: a coordinator run never reaches the owner (no push); its answer goes back to the asking run
        # a row a job notice opened with no turn after it (liveturn.py, noTurn) ends with no push: nothing ran
        if (self.push is not None and fields["status"] in ("done", "failed") and c.get("action") not in ("coordinator", "ask_run")
                and not c.get("noTurn")):
            first = (fields.get("error") or str(r.get("result") or "")).strip().split("\n")
            body = next((line for line in first if line.strip(" -")), "")[:160]
            what = "message" if c.get("action") == "message" else "run"
            self.push.notify(f"{what.capitalize()} {fields['status']}: {c.get('workType') or c.get('folder') or ''}".rstrip(": "),
                             ("Sent again once: the inbox server did not start." if retry else body) or "No text.",
                             f"/?run={cid}", cid)
        if c.get("action") == "evidence":
            self.evidence.finished(c, fields["status"], str(r.get("result") or ""),
                                   "Stopped on the page." if stopped else fields.get("error") or "")
        if c.get("action") == "glance":
            self.glance.finished(c, fields["status"], str(r.get("result") or ""),
                                 "Stopped on the page." if stopped else fields.get("error") or "")
        try:
            results.run_ended(self.store, c)
        except Exception as e:  # the minutes never stop a run's end from being written
            print(f"minutes not saved for run {cid}: {redact(str(e), 200)}", flush=True)
        try:   # the project's report: a reporter's text is kept; a project's last run sends one (projects.run_ended)
            from . import projects as _projects
            _projects.run_ended(self.store, c, str(r.get("result") or "") if fields["status"] == "done" else "")
        except Exception as e:
            print(f"project report not kept after run {cid}: {redact(str(e), 200)}", flush=True)
        try:
            self.copies.ended(c)
        except Exception as e:  # nor the hash of the real folders
            print(f"real folders not hashed after run {cid}: {redact(str(e), 200)}", flush=True)
        if self.claims is not None and c.get("action") in ("message", "start"):
            try:  # F8: the run ended: its claims, and its session's, go
                self.claims.release_run(cid, c.get("sessionId", ""))
            except (Exception, SystemExit):
                pass  # the control plane is down: the next run of the step on this box takes the claim again
        if fields["status"] == "stopped":
            self._step_back(c)
        if c.get("action") == "coordinator":
            self.coordinator.finished(c, fields["status"], str(r.get("result") or ""),
                                      "Stopped on the page." if stopped else fields.get("error") or "")
        if c.get("action") == "ask_run":
            self.asks.finished(c, fields["status"], str(r.get("result") or ""), "Stopped on the page." if stopped else fields.get("error") or "")
        after = self.chains.after(c) if c.get("chain") else None
        if c.get("action") == "coordinator":
            after = self.chains.lead_answer(str(c.get("questionId") or "")) or after
        if c.get("forkOf"):
            try:
                joined = self._join_back(c)
                after = f"{after}; {joined}" if after and joined else after or joined
            except Exception as e:  # noqa: BLE001: the join never stops a run's end from being written
                self.store.update(f"commands/{cid}", {"joinError": redact(str(e), 300)})
        return (f"{cid}: {fields['status']}" + (f"; inbox server missing, sent again as {retry}" if retry else "")
                + (f"; orphan session, closed {orphans + 1} answer(s), no retry"
                                                 if orphans is not None else "") + (f"; {after}" if after else ""))

    def _close_orphans(self, c: dict) -> int:
        """Closes the other answers still waiting for the same gone session on this machine. Returns how many."""
        sid, n = c.get("sessionId"), 0
        if not sid:
            return 0
        for status in ("answered", "delivering"):
            for item in self.store.where("inbox", "status", status):
                if item.get("id") not in (c.get("inboxIds") or [c.get("inboxId")]) and item.get("sessionId") == sid and item.get("machine") == self.machine:
                    self.store.update(f"inbox/{item['id']}", {"status": "closed", "error": ORPHAN_NOTE})
                    n += 1
        return n
