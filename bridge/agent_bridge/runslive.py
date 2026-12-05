"""Live sessions and forks: the part of Runs that keeps a session open, feeds it turns, forks it and joins back.

Split out of runs.py (2026-12-05) as a mixin: Runs inherits it, so every call stays `self.<name>`.
"""
from __future__ import annotations

import os
import re
import subprocess
import time
import uuid

from . import beside as bs
from .endguard import is_step_run
from .handoff import last_context
from .inbox import KINDS, now_iso
from .liveturn import LIVE_FLAGS, Live, LiveRow
from .runcmd import (
    FORK_RECHECK_S, FORK_WARM_S, FORK_WINDOW_PCT, SpawnFailed, ensure_plan_data_ignored, message_command,
    parse_result, stdin_prompt
)


class RunsLive:
    """Live sessions and forks: the part of Runs that keeps a session open, feeds it turns, forks it and joins back."""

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
        if (model, effort, mode, kind, step) != live.setting or getattr(live, "cwd", None) != cwd:
            return None
        if c.get("generate"):
            try:
                ensure_plan_data_ignored(cwd)
            except OSError:
                pass  # a read-only .gitignore never stops the order
        text, kb = self.kb_first(c, text)
        text, bu = self.board_first(c, text)
        self._run_opened(c["id"])
        start = live.pos
        if not live.feed(c["id"], text):
            return None
        self.procs[c["id"]] = LiveRow(live, c["id"])
        self.sid_of[c["id"]] = sid
        (self.out_dir / f"{c['id']}.out").touch()
        self.store.update(f"commands/{c['id']}", {"status": "running", "workType": wt, "pid": live.pid, "startedAt": now_iso(),
                                                  "permissionMode": mode, "model": model, "effort": effort,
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
        refuses its file tools on a file they wrote."""
        if (not self.fork_turns or c.get("joinOf") or c.get("auto") or c.get("force") or c.get("besideOf")
                or is_step_run(c)):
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
        cmd = message_command(self.claude, text, sid, mode, kind, step, model, effort) + ["--fork-session", "--session-id", new_sid]
        p = self._spawn_for(c["id"], cmd, cwd, new_sid, (model, effort, mode, kind, step))
        self.store.update(f"commands/{c['id']}", {"status": "running", "workType": wt, "pid": p.pid, "startedAt": now_iso(),
                                                  "permissionMode": mode, "model": model, "effort": effort, "sessionId": new_sid,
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
            "createdAt": now_iso(), **{k: c[k] for k in ("model", "effort", "planId") if c.get(k)},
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
            if live.should_close(now):
                live.close_input()
                log.append(f"session {sid}: live process idle with no background job, input closed")
            if live.drained() and not any(isinstance(p, LiveRow) and p.live is live for p in self.procs.values()):
                self.live.pop(sid, None)
        return log
