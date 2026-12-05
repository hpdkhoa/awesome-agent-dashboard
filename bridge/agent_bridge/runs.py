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
it stopped. At the reset time the bridge continues by itself only the run that paused last, plus every paused run the
owner marked with "auto_continue" (target, on).
"""

from __future__ import annotations

import json
import os
import shutil
import re
import time
from datetime import datetime, timedelta, timezone

from .liveturn import LIVE_FLAGS, Live, LiveRow

from .runcmd import (  # noqa: F401
    FORK_WINDOW_PCT, FORK_WARM_S, FORK_RECHECK_S, APPROVAL_TOOL, STREAM, NOTE_SECONDS, NO_CLI, NO_SESSION,
    ORPHAN_NOTE, SESSION_ARG, LIMIT_MARGIN, CONTINUE_NOTE, NO_APPROVAL, RETRY_NOTE, MONTHS, RESETS,
    CLOSE_PUSH_SECONDS, SCAN_SECONDS, TAIL_BYTES, SKIP, EFFORTS, MODELS, ALIASES, DEFAULT_MODEL, DEFAULT_EFFORT,
    MODEL_RE, model_args, mode_args, start_command, PLAN_DATA, ensure_plan_data_ignored, SpawnFailed, stdin_prompt,
    feed_stdin, message_command, GEN_KINDS, OWN_KIND, GEN_BY_EXT, generated_kind, _Ended, _Adopted, live_claude,
    parse_result, run_cost, reset_time, folder_ok, _kill_tree
)


import signal
import subprocess
import threading
import uuid
from pathlib import Path

from .aggregate import work_type_of
from .archiver import Archiver
from .handoff import CHOICES, DEFAULT_FRESH_OVER, handoff_prompt, last_call, last_context, should_fresh, should_fresh_idle
from .digest import find_log, write_pages
from .logs import window_cost
from .inbox import KINDS, PLAN_FORMAT, Inbox, format_of, now_iso
from .chain import Chains
from .stepcheck import StepChecks
from .coordinator import Coordinator
from .jobs import Jobs
from .rounds import Rounds
from .stuck import Watchdog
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
from .redact import redact
from .results import root_run
from .search import NO_KEY, SearchRun, settings as search_settings
from .localrun import NO_SERVER, Budgets, LocalModels, LocalRun, gather, server_url, settings as local_settings
from .vllmrun import NO_VLLM, VllmBudgets, VllmRun, list_vllm, vllm_url
from .localtools import AgentRun, Approver, Guard, can_use_tools

from .sessionstate import (  # noqa: F401
    last_turn, from_window, _scan, claude_processes, session_status, _cwd, _same_folder, log_wait_reason
)

from .runslive import RunsLive
from .runsmessages import RunsMessages
from .runsowner import RunsOwner



class Runs(RunsLive, RunsMessages, RunsOwner):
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
        # "new" commands already acted on: a listener snapshot can lag behind our own write, never act twice
        self.acted: set[str] = set()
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
        # F9: detached long jobs (jobs.py): the bridge reads their folders and keeps jobs/<id> for the Runs tab
        self.jobs = Jobs(store, machine)
        self.jobs.push = push  # F9 extra: one phone alert when a job ends
        self.rounds = Rounds(self)  # F6: the round budget per plan (rounds.py)
        # F13: a tool call open over N minutes (meta/runs stuckMinutes, default 5) is flagged on its run row and pushed
        self.stuck = Watchdog(self)
        # F8: claims across boxes (claims.py); set by the CLI when a control plane (Firestore) is reachable
        self.claims = None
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
            if live is not None and c.get("liveIn") and c.get("sessionId"):
                # A: follow the stream again from where this row's .out ends; stdin is gone, so no message is fed
                stream = self.out_dir / f"{c['liveIn']}.stream"
                pos = int(c.get("streamFrom") or 0) + (out.stat().st_size if out.is_file() else 0)
                lv = Live(_Adopted(live), c["sessionId"], stream, self.out_dir, c["id"], (), pos, can_feed=False)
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
            error = "The bridge restarted while this run was going; its result is in the session log."
            self.store.update(f"commands/{c['id']}", {"status": "lost", "endedAt": now_iso(), "error": error})
            self._answer_back(c, {"status": "answered", "error": error})
            log.append(f"{c['id']}: lost to a bridge restart")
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
        """(model, effort) for a run, always exact: the run's own choice, else the owner's setting in meta/runs, else
        claude-opus-5-5 and medium (the owner's picks, 2026-11-10: "Setting plus a choice on each message"; "I want exact
        option"). A name that is not one of MODELS, or an effort not in EFFORTS, falls to the next in that order."""
        prefs = self.prefs()
        exact = lambda m: ALIASES.get(str(m or ""), str(m or ""))
        model = next((m for m in (exact(c.get("model")), exact(prefs.get("model"))) if m in MODELS), DEFAULT_MODEL)
        effort = next((e for e in (c.get("effort"), prefs.get("effort")) if e in EFFORTS), DEFAULT_EFFORT)
        return model, effort

    def step(self, todo: list[dict] | None = None) -> list[str]:
        """Acts on the commands still to do. `todo` comes from the listener (listen.py); without it, ask Firestore."""
        log = self._archiver_reports()
        try:
            self.beside.refresh()  # beside.py: each beside run's guard lists the step runs going now
        except Exception as e:  # noqa: BLE001: a guard not refreshed keeps its last list
            log.append(f"beside guards not refreshed: {redact(str(e), 200)}")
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

    def _act(self, c: dict, action) -> str | None:
        """One command, by its action."""
        return (self._start(c) if action == "start" else self._message(c) if action == "message"
                    else self._stop(c) if action == "stop" else self._job_clear(c) if action == "job_clear" else self._job_stop(c) if action == "job_stop" else self._check(c) if action == "check"
                    else self._plan(c) if action == "plan" else self._approve_generated(c) if action == "approve_generated"
                    else self._delete_plan_files(c) if action == "delete_plan_files"
                    else self._phase(c) if action == "phase"
                    else self._owner_receipt(c) if action == "owner_receipt"
                    else self._step_gate(c) if action == "step_gate"
                    else self._missed(c) if action == "missed"
                    else self.chains.start(c) if action in ("chain", "run_selected")
                    else self.checks.start(c) if action == "step_check"
                    else self.evidence.start(c) if action == "evidence"
                    else self.glance.start(c) if action == "glance"
                    else self.rounds.command(c) if action == "round"
                    else self.coordinator.start(c) if action == "coordinator"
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
            log += self.rounds.scan()
        except Exception as e:  # noqa: BLE001: the round count never stops the runs
            log.append(f"round budget failed: {type(e).__name__}: {str(e)[:200]}")
        log += self._live_scan()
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
                                                  "by": c.get("autoBy") or "last"}
                        except ValueError:
                            pass
            return self.auto

    def _pause(self, cid: str, res: dict, stage: str | None = None, at: datetime | None = None) -> None:
        """A run cut by the usage limit: paused, with the reset time. It becomes the one "last" auto continue; an
        earlier "last" one stops being auto, the owner's own picks stay (the owner's note, 2026-11-09: "auto only the
        last or the message I choose to auto restart when limit lifted")."""
        text = str(res.get("result") or "")
        at = at or reset_time(text, datetime.now(timezone.utc))
        auto = self._auto_runs()
        with self.auto_lock:
            for k in [k for k, a in auto.items() if a["by"] == "last"]:
                del auto[k]
                self.store.update(f"commands/{k}", {"autoContinue": False, "autoBy": None})
            if at is not None:
                auto[cid] = {"due": at.timestamp() + LIMIT_MARGIN, "by": "last"}
        fields = {"status": "paused", "endedAt": now_iso(), "error": redact(text, 300),
                  "pausedUntil": text.partition("resets ")[2].strip() or (at.astimezone().strftime("%H:%M") if at else "the usage limit resets"),
                  "pausedUntilAt": at.isoformat() if at else None,
                  "autoContinue": at is not None, "autoBy": "last" if at else None}
        if stage:
            fields["stage"] = stage
        self.store.update(f"commands/{cid}", fields)

    def retry_lost_server(self, cid: str, error: str) -> str | None:
        """Sends a run that failed because the inbox server was missing again, once: the new command's id, or None
        (another error, not a start or message, or already the one retry). A second such end fails as any run does."""
        c = self.store.get(f"commands/{cid}") or {}
        if NO_APPROVAL not in (error or "") or c.get("action") not in ("start", "message") or c.get("serverRetry"):
            return None
        return self.continue_run(cid, lost_server=True)[0]

    def continue_run(self, target: str, lost_server: bool = False) -> tuple[str | None, str]:
        """The leftover run of a paused run (or a failed plan from a session): (the new command's id, a log line or
        why not). A plan goes again from its session and keeps the finished pages; a start or a message goes on in
        its session; a start whose session never got a log starts again."""
        old = self.store.get(f"commands/{target}") or {}
        act, status = old.get("action"), old.get("status")
        why = ("No such run." if not old else "That run is on another machine." if old.get("machine") != self.machine
               else f"Already continued as run {old['continuedBy']}." if old.get("continuedBy")
               else "" if status == "paused" or (act == "plan" and status == "failed") or (lost_server and status == "failed")
               else f"Only a paused run can continue (this one is {status}).")
        if why:
            return None, why
        nid = uuid.uuid4().hex[:20]
        prompt = str(old.get("prompt") or "")
        note = RETRY_NOTE if lost_server else CONTINUE_NOTE
        if act == "plan":
            new = {"action": "plan", **{k: old[k] for k in ("sourceSessionId", "cwd", "goal", "upgradeOf") if k in old},
                   "prompt": prompt if prompt.startswith("Plan from session") else "Plan from session (continued)"}
        elif act == "start" and (not old.get("sessionId") or find_log(self.logs, old["sessionId"]) is None):
            new = {"action": "start", "folder": old.get("folder", ""), "prompt": prompt,
                   **{k: old[k] for k in ("planId", "forkPlan", "ownerText") if old.get("forkPlan") and k in old}}
        else:
            new = {"action": "message", "sessionId": old.get("sessionId", ""), "cwd": old.get("cwd") or old.get("folder", ""),
                   "prompt": prompt if prompt.startswith(note) else note + prompt,
                   **{k: old[k] for k in ("kind", "planId", "stepId", "answerStep", "parentIds", "inboxId", "inboxIds", "ownerText", "generate", "planCheck",
                                          "phaseOrder", "chain", "forkPlan") if k in old}}
        self.store.put_many({f"commands/{nid}": {"id": nid, "machine": self.machine, "status": "new",
                                                 "createdAt": now_iso(), "continueOf": target, **new,
                                                 **({"serverRetry": True, **{k: old[k] for k in ("model", "effort", "fresh", "mode", "askBackId", "runner")
                                                     if old.get(k)}} if lost_server else {})}})
        with self.auto_lock:
            (self.auto or {}).pop(target, None)
        self.store.update(f"commands/{target}", {"continuedBy": nid, "autoContinue": False, "autoBy": None})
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
        self.procs[cid] = p
        return p

    def kb_first(self, c: dict, text: str, claude_md: Path | None = None) -> tuple[str, dict]:
        """KB first, the gate on every run (plan bf73af63 F1; the approved mockup: "records go into every run, citing is
        checked"; F3 inside it: "each run records the rule version it ran under"). The owner's CLAUDE.md sections are
        synced to rule records first (a changed one makes its next version), then the records that match this run (its
        plan step's own, then the message's strongest matches) go into the message, and the run row keeps their ids
        and the rule versions. The KB never stops a run: a KB that fails is written on the row and the run goes."""
        from .records import Records, ollama_embed

        rec = Records(self.store, lambda t, k="document": ollama_embed(t, k, timeout=30), by="bridge")
        try:
            rules = rec.sync_rules(claude_md or Path.home() / ".claude" / "CLAUDE.md")
            got = rec.gate_for_run(text, str(c.get("planId") or ""), str(c.get("stepId") or ""))
        except Exception as e:  # noqa: BLE001: the run goes on, the row says why it got no records
            return text, {"kb": {"given": [], "error": f"{type(e).__name__}: {str(e)[:200]}", "at": now_iso()}}
        fields = {"kb": {"given": got["ids"], "how": got["how"], "at": now_iso()},
                  "rulesAt": rules["versions"], "rulesChanged": rules["changed"]}
        return (text + "\n\n" + got["block"] if got["block"] else text), fields

    def board_first(self, c: dict, text: str) -> tuple[str, dict]:
        """s6 (the owner, 2026-11-21: "I want the update button so I can do manual update for the roll out, the next run
        steps on a plan will auto generate to selfupdate the work to keep up with latest work"): the owner's Update board
        button (boardUpdate on the command) always gets the board-update order; a Run step (a step id, no message kind)
        gets it first only when the plan's board has gaps against the latest format. Every other run goes as it is, so
        no plan is touched without the button or a step run."""
        plan_id = str(c.get("planId") or "")
        by_button = bool(c.get("boardUpdate"))
        step_run = bool(c.get("stepId")) and not c.get("kind")
        if not plan_id or not (by_button or step_run):
            return text, {}
        plan = self.store.get(f"plans/{plan_id}") or {}
        parts = (self.store.get(f"planVersions/{plan_id}_v{plan.get('current', 0)}") or {}).get("parts")
        if not parts:
            return text, {}
        gaps = board_gaps(parts)
        if step_run and not by_button and not gaps:
            return text, {}
        return update_block(gaps, by_button) + "\n\n" + text, {"boardUpdated": {"gaps": gaps, "by": "button" if by_button else "step", "at": now_iso()}}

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
        waits = self._resources_wait(c, c["folder"])
        if waits is not None:
            return waits or None
        sid, mode = str(uuid.uuid4()), self.mode(c)
        model, effort = self.run_with(c)
        keep = not c.get("noSession")
        prompt, kb = self.kb_first(c, prompt)
        prompt, bu = self.board_first(c, prompt)
        kb = {**kb, **bu}
        cmd = start_command(self.claude, prompt, sid, mode, model, effort, keep)
        if c.get("forkPlan"):  # the fork's session: it drafts the plan and changes no file (forks.py)
            cmd += ["--disallowedTools", NO_EDITS]
            self.store.update(f"plans/{c['planId']}", {"sessionId": sid, "updatedAt": now_iso()})
        p = self._spawn_for(c["id"], cmd, c["folder"], sid, (model, effort, mode, "", ""))
        self.store.update(path, {"status": "running", "sessionId": sid, "workType": wt, "pid": p.pid,
                                 "startedAt": now_iso(), "permissionMode": mode, "model": model, "effort": effort, **kb})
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

    def _plan(self, c: dict) -> str:
        """A plan from a session: pages, notes per page, then a new session writes the plan (planfrom.py)."""
        path, cid = f"commands/{c['id']}", c["id"]
        src, cwd = c.get("sourceSessionId", ""), c.get("cwd", "")
        log = find_log(self.logs, src)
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
        if self.push is not None and fields["status"] in ("done", "failed") and c.get("action") != "coordinator":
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
        after = self.chains.after(c) if c.get("chain") else None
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
