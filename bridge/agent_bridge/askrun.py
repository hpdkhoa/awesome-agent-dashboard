"""Ask a running session what it is doing (the owner, 2026-12-08, review 9474945f, on the card buttons of preview v5:
"Do as your preview first"; the preview's button: "Ask: what are you doing?", "ask the session one question; its short
answer shows in this card, the run goes on").

The page writes {action: "ask_run", sessionId, cwd, machine, question, planId, stepId, runId}. The bridge answers with a
fork of that session (--resume <session> --fork-session, never saved, no edits, no inbox: the same kind of run as the
coordinator's answer, coordinator.py): it reads the question with the session's whole context, changes nothing, and its
answer is kept on the command row (answer {text, at}), which the card reads. The asked run is not touched.
"""
from __future__ import annotations

import os

from .coordinator import NO_TOOLS
from .inbox import now_iso
from .redact import redact

DEFAULT = "What are you doing right now, and what comes next?"


def prompt_for(question: str) -> str:
    return ("The owner looks at your work from the dashboard and asks one question. You are a copy of the session, made "
            "only to answer: change nothing, start nothing, ask nothing. Answer in at most three short plain sentences, "
            "from what you know now: what you are doing, why, and what comes next.\n"
            f"The owner's question: {question or DEFAULT}")


class Asks:
    def __init__(self, runs):
        self.runs = runs  # runs.Runs: _spawn, store, roots, claude, mode, run_with

    def start(self, c: dict) -> str:
        from .runs import NO_CLI, STREAM, folder_ok, mode_args, model_args
        r, store = self.runs, self.runs.store
        cid, sid, cwd = c["id"], str(c.get("sessionId") or ""), str(c.get("cwd") or "")
        why = ("No session to ask." if not sid
               else "The session's folder is not inside a work folder on this machine." if not (cwd and os.path.isdir(cwd) and folder_ok(cwd, r.roots))
               else NO_CLI if not r.claude else "")
        if why:
            store.update(f"commands/{cid}", {"status": "failed", "endedAt": now_iso(), "error": why})
            return f"{cid}: ask refused, {why}"
        model, effort = r.run_with(c)
        cmd = [r.claude, "-p", prompt_for(redact(str(c.get("question") or ""), 500)), *STREAM, "--resume", sid, "--fork-session",
               "--no-session-persistence", *mode_args(r.mode()), *model_args(model, effort), "--disallowedTools", NO_TOOLS]
        p = r._spawn(cid, cmd, cwd)
        store.update(f"commands/{cid}", {"status": "running", "pid": p.pid, "startedAt": now_iso(), "model": model, "effort": effort,
                                         "noSession": True, "forkOf": sid, "workType": f"ask · {c.get('stepId') or 'session'} · {sid[:6]}"})
        return f"{cid}: ask run on session {sid[:8]}"

    def finished(self, c: dict, status: str, result: str, error: str = "") -> None:
        text = redact(" ".join(str(result or "").split()), 1200) if status == "done" else ""
        self.runs.store.update(f"commands/{c['id']}", {"answer": {"text": text, "at": now_iso(), "error": "" if text else redact(error or f"The ask run {status} with no answer.", 300)}})
