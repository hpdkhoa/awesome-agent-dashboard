"""Messages to a session: the part of Runs that decides when a message can go, hands off, and asks the archiver.

Split out of runs.py (2026-12-05) as a mixin: Runs inherits it, so every call stays `self.<name>`.
"""
from __future__ import annotations

import os
import time
import uuid
from datetime import datetime, timezone

from . import beside as bs
from .aggregate import work_type_of
from .endguard import is_step_run
from .handoff import (
    CHOICES, DEFAULT_FRESH_OVER, handoff_prompt, last_call, last_context, should_fresh, should_fresh_idle
)
from .inbox import KINDS, now_iso
from .planfrom import with_intent
from .redact import redact
from .results import root_run
from .runcmd import CLOSE_PUSH_SECONDS, NO_CLI, ensure_plan_data_ignored, message_command, start_command


class RunsMessages:
    """Messages to a session: the part of Runs that decides when a message can go, hands off, and asks the archiver."""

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
        if why:
            if c.get("status") != "waiting" or c.get("waitReason") != why:
                self.store.update(path, {"status": "waiting", "waitReason": why, "workType": wt, "waitingSince": now_iso()})
                self._answer_back(c, {"waitReason": why})
                return f"{c['id']}: session {sid} {'is in a turn' if why == 'turn' else 'is open in the app or a terminal'}, the message waits"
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
        kb = {**kb, **bu}
        step = str(c.get("stepId") or "")[:20]
        p = self._spawn_for(c["id"], message_command(self.claude, text, sid, mode, kind, step, model, effort), cwd, sid,
                            (model, effort, mode, kind, step))
        self.store.update(path, {"status": "running", "workType": wt, "pid": p.pid, "startedAt": now_iso(),
                                 "permissionMode": mode, "model": model, "effort": effort, **kb})
        self._answer_back(c, {"waitReason": None})
        if self.archiver.of(c["id"]) == "archived":
            self.archiver.ask_unarchive(c["id"])
            self.store.update(path, {"archive": "unarchiving"})
        return f"{c['id']}: sent to session {sid}"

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
        from .texts import turns_of

        path = self._log_of(sid)
        turns = turns_of(path, 2000) if path else []
        new_sid = str(uuid.uuid4())
        plan_id = str(c.get("planId") or "")
        plan = self.store.get(f"plans/{plan_id}") if plan_id else None
        parts = ((self.store.get(f"planVersions/{plan_id}_v{plan.get('current', 0)}") or {}).get("parts") if plan else None)
        text, kb = self.kb_first(c, text)
        text, bu = self.board_first(c, text)
        kb = {**kb, **bu}
        prompt = handoff_prompt(sid, str(path or ""), turns, text, plan_id, context, parts)
        mode, kind = self.mode(c), c.get("kind") if c.get("kind") in KINDS else ""
        model, effort = self.run_with(c)
        step = str(c.get("stepId") or "")[:20]
        cmd = start_command(self.claude, prompt, new_sid, mode, model, effort, kind=kind, step=step)
        p = self._spawn_for(c["id"], cmd, cwd, new_sid, (model, effort, mode, kind, step))
        self.store.update(f"commands/{c['id']}", {"status": "running", "workType": wt, "pid": p.pid, "startedAt": now_iso(),
                                                  "permissionMode": mode, "model": model, "effort": effort,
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
