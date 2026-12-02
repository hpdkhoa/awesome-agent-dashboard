"""Agent tools for local runs (plan 1c08f4c2 s3b, stage 2): "Read, list, write, run inside WORK_ROOTS; write and run ask
Allow in the inbox". A local command with tools: true is an AgentRun: the model may call four tools, this bridge does
the work, and the tool's answer goes back to the model until it answers in text.

- list_folder, read_file: inside WORK_ROOTS, never a secret file (files.secret). No question.
- write_file, run_command: one approval item in the owner's inbox for each call, in every Approvals mode. Only the
  owner's "Allow" does the work. Deny, no answer in time (the approval is closed) and Stop do nothing.
- The owner allows exactly what is done: a call that the inbox could not show whole and unchanged (too long, or a part
  that redact hides) is refused before the question. The path is checked again after the Allow.
- run_command: a program and its arguments, never through a shell, working folder inside WORK_ROOTS, a small
  environment with no key or sign-in, and no argument that names a path outside WORK_ROOTS or a secret file. The program
  itself is not locked in: what it does on its own is what the owner allows.

Terms (s1): the runner never reads or uses the Claude sign-in; the claude program is refused as a command.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
import unicodedata
import urllib.error
import urllib.request
from pathlib import Path

from . import localrun as lr
from .files import inside, secret
from .redact import redact

MAX_TURNS = 12  # model calls in one run
STEP_TURNS = 30  # model calls in one plan step run (the owner's pick, 2026-12-02: "30 for step runs")
MAX_SAME = 3  # the same call this many times in a row ends the run
READ_CHARS = 4000  # what one tool answer gives the model; read_file goes on from start_line
LIST_MAX = 200
SHOW_CHARS = 3500  # the whole call as the inbox shows it (Inbox.post keeps 4000)
RUN_SECONDS = 120
WAIT_SECONDS = 25 * 60  # like inbox_approve
POLL = 2.0
RESERVE = 2048  # tokens kept free of picked files, for the tools' text and their answers
KEEP_ENV = ("PATH", "PATHEXT", "SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "COMSPEC", "TEMP", "TMP", "HOME", "USERPROFILE", "LANG",
            "NUMBER_OF_PROCESSORS", "PROCESSOR_ARCHITECTURE")
NO_PROGRAM = {"claude", "claude-code"}

AGENT = (" You have tools for the work folders on this machine: list_folder, read_file, write_file, run_command. Use them "
         "to do the task, with full paths. The owner must allow each write_file and run_command; when one is refused, say "
         "so and do not try it again. When the task is done, answer in text.")


def _tool(name: str, text: str, props: dict, need: list[str]) -> dict:
    return {"type": "function", "function": {"name": name, "description": text, "parameters": {
        "type": "object", "properties": props, "required": need}}}


S = {"type": "string"}
TOOLS = [
    _tool("list_folder", "List a folder in the work folders. No path: the work folders.", {"path": S}, []),
    _tool("read_file", "Read a text file in the work folders.", {"path": S, "start_line": {"type": "integer"}}, ["path"]),
    _tool("write_file", "Write a whole text file in the work folders. The owner must allow it.",
          {"path": S, "content": S}, ["path", "content"]),
    _tool("run_command", "Run a program in a work folder, without a shell. The owner must allow it.",
          {"program": S, "args": {"type": "array", "items": S}, "folder": S}, ["program", "folder"]),
]
ASKS = ("write_file", "run_command")

# A local plan step reports itself (the owner's pick, 2026-12-02: "5th tool: step_report"): the same report a Claude step
# gives with step_update (Inbox.step_update: done waits for its receipt; done needs numbers and tests). Only done and
# failed: the step is "now" while the run works. No call: the run ends with no report, the end guard flags it and the
# chain fails the step, as for a Claude step.
ROW = {"type": "array", "items": {"type": "object"}}
STEP_TOOL = _tool(
    "step_report", "Report this plan step once, when its work ends: state done or failed, and your reply. On done give "
    "at least one measured number {metric, before, after, how} and one test {method, result} you ran.",
    {"state": {"type": "string", "enum": ["done", "failed"]}, "reply": S, "built": {"type": "array", "items": S},
     "numbers": ROW, "tests": ROW, "not_done": ROW, "check_command": S}, ["state", "reply"])
STEP_NOTE = (" This run works on one plan step. When the step is done, or cannot be done, call step_report once, then "
             "answer in text.")
STEP_UPDATE = "Report it with step_update."  # the step text's last line (chain.step_text, data.ts stepText)
STEP_REPORT = "Report it with step_report."


class StepReporter:
    """step_report for a local step run: the run's own command stands for the session's running command, so the report
    goes to the run's own result (results.for_report), as a Claude step's does."""

    def __init__(self, inbox, command: dict):
        self.inbox, self.plan_id, self.step_id = inbox, str(command["planId"]), str(command["stepId"])
        cid = command["id"]
        inbox.running_command = lambda: inbox.store.get(f"commands/{cid}") or command
        self.reported = ""

    def report(self, args: dict) -> str:
        state = str(args.get("state") or "")
        if state not in ("done", "failed"):
            raise Refused("state is done or failed")
        if self.reported:
            raise Refused(f"the step is already reported {self.reported}")
        rows = {k: [r for r in (args.get(k) or []) if isinstance(r, dict)] for k in ("numbers", "tests", "not_done")}
        report = {"built": [str(x) for x in args.get("built") or []], **rows}
        try:
            n = self.inbox.step_update(self.plan_id, self.step_id, state, str(args.get("reply") or ""),
                                       str(args.get("check_command") or ""), None, report)
        except ValueError as e:
            raise Refused(str(e)) from e
        self.reported = state
        return f"Saved step version {n} of {self.step_id} ({state})."


class Refused(Exception):
    """A call that is not done; the text goes to the model."""


class Guard:
    """The path wall: inside WORK_ROOTS, through links too, and no secret file."""

    def __init__(self, roots: list[tuple[str, str]], copy: dict | None = None):
        """copy: the guard file of the run's folder copy (copies._guard_files: real, copy, live). A step run in a copy
        (the owner, 2026-12-02: "local work on a copy too") reads anywhere in the walls but writes and runs only in its
        copy, as copyguard.py holds a Claude step: a real folder is refused, a live file is free."""
        self.roots = [r for _, r in roots if r] + ([copy["copy"]] if copy else [])
        self.real = [os.path.realpath(x) for x in (copy or {}).get("real") or []]
        self.live = {os.path.normcase(os.path.realpath(x)) for x in (copy or {}).get("live") or []}
        self.copy = (copy or {}).get("copy") or ""

    def writable(self, full: str, what: str = "path") -> str:
        """A path a write or a run may touch: not inside a real folder of a run in a copy, unless a live file."""
        if any(inside(full, r) for r in self.real) and os.path.normcase(full) not in self.live:
            raise Refused(f"{what} {full} is in a real folder of the plan; this run works only in its copy {self.copy}")
        return full

    def path(self, p, what: str = "path") -> str:
        p = str(p or "").strip()
        if not p or not os.path.isabs(p):
            raise Refused(f"{what} must be a full path: {p or 'empty'}")
        parts = re.split(r"[\\/]", os.path.splitdrive(p)[1])
        if any(":" in x or "\0" in x or (x not in (".", "..") and x != x.rstrip(". ")) for x in parts):
            raise Refused(f"{p}: not a plain path")  # a stream (a.txt:b) or a name Windows reads as another one
        full = os.path.realpath(p)
        if not any(inside(full, r) for r in self.roots):
            raise Refused(f"{p}: outside WORK_ROOTS")
        if any(secret(x) for x in (p, full)) or any(secret(x) for x in re.split(r"[\\/]", full) if x.lower().startswith(".env")):
            raise Refused(f"{p}: a secret file")
        return full

    def arg(self, a: str, folder: str) -> None:
        """A command argument (or the value after = in one) that names a path: inside WORK_ROOTS, no secret file."""
        for x in {a, a.split("=", 1)[-1]}:
            if not x:
                continue
            full = x if os.path.isabs(x) else os.path.join(folder, x)
            looks = os.path.isabs(x) or x.startswith("~") or ".." in re.split(r"[\\/]", x) or bool(os.path.splitdrive(x)[0])
            if x.startswith("~") or any(s.endswith("..") and s != ".." for s in re.split(r"[\\/]", x)):
                raise Refused(f"{a}: outside WORK_ROOTS")
            for m in re.finditer(r"(?<![A-Za-z])[A-Za-z]:[\\/][^\"'<>|*?;,)]*", x):  # a full path inside a longer argument
                self.writable(self.path(m.group(0).rstrip(" ."), "an argument's path"), "an argument's path")
            if looks or os.path.lexists(full) or secret(x):
                self.writable(self.path(os.path.normpath(full), "an argument's path"), "an argument's path")


def list_folder(g: Guard, path: str = "") -> str:
    if not str(path or "").strip():
        return "\n".join(g.roots) or "no work folder"
    full = g.path(path)
    if not os.path.isdir(full):
        raise Refused(f"{path}: no such folder")
    names = []
    for e in sorted(os.scandir(full), key=lambda e: (not e.is_dir(), e.name.lower())):
        if not secret(e.name):
            names.append(e.name + ("/" if e.is_dir() else ""))
    more = len(names) - LIST_MAX
    return "\n".join(names[:LIST_MAX]) + (f"\n[{more} more not listed]" if more > 0 else "") if names else "empty folder"


def read_file(g: Guard, path: str, start_line: int = 1) -> str:
    full = g.path(path)
    if not os.path.isfile(full):
        raise Refused(f"{path}: no such file")
    with open(full, "rb") as f:
        raw = f.read(lr.MAX_CONTEXT_CHARS)
    if b"\0" in raw[:8000]:
        raise Refused(f"{path}: not a text file")
    lines = raw.decode("utf-8", "replace").splitlines(keepends=True)
    start = max(1, int(start_line or 1))
    out, n = "", start - 1
    for line in lines[n:]:
        if out and len(out) + len(line) > READ_CHARS:
            break
        out += line[:READ_CHARS]
        n += 1
        if len(out) >= READ_CHARS:
            break
    return (out or "[empty]") + (f"\n[lines {start} to {n} of {len(lines)}; go on with start_line {n + 1}]" if n < len(lines) else "")


def plain(v) -> str:
    """Characters that show as nothing or turn text around, written as \\uXXXX, so the owner sees them."""
    return "".join(f"\\u{ord(c):04x}" if unicodedata.category(c) in ("Cf", "Co", "Cn") else c for c in v)


def shown(call: dict) -> str:
    """The call as the inbox shows it; refused when it would not show whole and unchanged."""
    text = plain(json.dumps(call, indent=1, ensure_ascii=False))
    if len(text) > SHOW_CHARS:
        raise Refused(f"too long to show the owner whole ({len(text)} of {SHOW_CHARS} characters): make it smaller")
    if redact(text, 4000) != text:
        raise Refused("a part of it looks like a key or password, which the inbox hides: it cannot be allowed")
    return text


def check_write(g: Guard, path: str, content: str) -> dict:
    full = g.writable(g.path(path))
    if not isinstance(content, str):
        raise Refused("content must be text")
    if os.path.isdir(full):
        raise Refused(f"{path}: a folder")
    if not os.path.isdir(os.path.dirname(full)):
        raise Refused(f"{path}: its folder does not exist")
    old = f"replaces a file of {os.path.getsize(full)} bytes" if os.path.exists(full) else "a new file"
    return {"path": full, "file": old, "content": content}


def do_write(g: Guard, call: dict) -> str:
    if check_write(g, call["path"], call["content"]) != call:  # checked again: the disk may have changed since the question
        raise Refused(f"{call['path']}: changed while the owner was asked; nothing written")
    folder = os.path.dirname(call["path"])
    fd, tmp = tempfile.mkstemp(dir=folder, prefix=".local-run-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as f:
            f.write(call["content"])
        os.replace(tmp, call["path"])
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise
    return f"written: {call['path']} ({len(call['content'].encode('utf-8'))} bytes)"


def check_run(g: Guard, program: str, folder: str, args=None) -> dict:
    cwd = g.writable(g.path(folder, "folder"), "folder")
    if not os.path.isdir(cwd):
        raise Refused(f"{folder}: no such folder")
    args = args or []
    if not isinstance(args, list) or not all(isinstance(a, str) and "\0" not in a for a in args):
        raise Refused("args must be a list of texts")
    program = str(program or "").strip()
    if not program:
        raise Refused("no program")
    if re.search(r"[\\/]", program):
        exe = g.path(program if os.path.isabs(program) else os.path.join(cwd, program), "program")
        exe = exe if os.path.isfile(exe) else None
    else:
        exe = shutil.which(program, path=os.environ.get("PATH", ""))
        # Windows looks in the bridge's own folder first: only a program found on PATH counts
        if exe and os.path.dirname(os.path.realpath(exe)) == os.path.realpath(os.getcwd()) and not any(
                os.path.realpath(d) == os.path.realpath(os.getcwd()) for d in os.environ.get("PATH", "").split(os.pathsep) if d):
            exe = None
    if not exe:
        raise Refused(f"{program}: no such program")
    if os.path.splitext(os.path.basename(exe))[0].lower() in NO_PROGRAM:
        raise Refused("claude is not run by a local model (terms)")
    if exe.lower().endswith((".bat", ".cmd")):
        raise Refused(f"{program}: a batch file reads its arguments through a shell; not run")
    for a in args:
        g.arg(a, cwd)
    return {"program": os.path.abspath(exe), "args": args, "folder": cwd}


def do_run(g: Guard, call: dict, stopped: threading.Event, seconds: float = RUN_SECONDS) -> str:
    if check_run(g, call["program"] if any(inside(call["program"], r) for r in g.roots) else os.path.basename(call["program"]),
                 call["folder"], call["args"]) != call:
        raise Refused("the program or a path changed while the owner was asked; nothing run")
    env = {k: v for k, v in os.environ.items() if k.upper() in KEEP_ENV}
    env["PYTHONIOENCODING"] = "utf-8"
    extra = ({"creationflags": subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt"
             else {"start_new_session": True})
    with tempfile.TemporaryFile() as out:
        p = subprocess.Popen([call["program"], *call["args"]], cwd=call["folder"], env=env, stdin=subprocess.DEVNULL,
                             stdout=out, stderr=subprocess.STDOUT, **extra)
        end, why = time.monotonic() + seconds, ""
        while p.poll() is None:
            if stopped.is_set() or time.monotonic() > end:
                why = "stopped on the page" if stopped.is_set() else f"stopped after {seconds:g} s"
                if os.name == "nt":
                    subprocess.run(["taskkill", "/PID", str(p.pid), "/T", "/F"], capture_output=True,
                                   creationflags=subprocess.CREATE_NO_WINDOW)
                else:
                    import signal

                    os.killpg(p.pid, signal.SIGKILL)
                p.wait(10)
                break
            time.sleep(0.1)
        size = out.tell()
        out.seek(0)
        text = out.read(READ_CHARS * 4).decode("utf-8", "replace")
    cut = f"\n[cut: {size} bytes in all]" if size > READ_CHARS * 4 or len(text) > READ_CHARS else ""
    return f"exit {p.returncode}" + (f" ({why})" if why else "") + f"\n{text[:READ_CHARS]}{cut}"


class Approver:
    """Asks Allow in the owner's inbox and waits. True only on the owner's Allow."""

    def __init__(self, inbox, push=None, run_id: str = "", model: str = "", seconds: float = WAIT_SECONDS, poll: float = POLL):
        self.inbox, self.push, self.run_id, self.model = inbox, push, run_id, model
        self.seconds, self.poll, self.ids = seconds, poll, []

    def ask(self, tool: str, text: str, stopped: threading.Event) -> tuple[bool, str]:
        from .inbox import now_iso

        item_id = self.inbox.post("approval", f"Allow {tool}? (local run, {self.model})", text,
                                  [{"label": "Allow", "detail": "do this call"},
                                   {"label": "Deny", "detail": "the local model is told it was denied"}],
                                  extra={"runId": self.run_id, "engine": "ollama"})
        self.ids.append(item_id)
        if self.push is not None:
            self.push.notify(f"Approval needed: {tool}", f"local run, {self.model}", f"/?item={item_id}", item_id)
        path, end = f"inbox/{item_id}", time.monotonic() + self.seconds
        while time.monotonic() < end and not stopped.is_set():
            item = self.inbox.store.get(path)
            if item is None:
                return False, "the question was deleted; not done"
            if item.get("status") == "answered":
                self.inbox.store.update(path, {"status": "delivered", "deliveredAt": now_iso(), "deliveredVia": "live"})
                a = item.get("answer") or {}
                if a.get("choice") == "Allow" and not stopped.is_set():
                    return True, "Allow"
                return False, "the owner denied this call" + (f". Note: {a['text']}" if a.get("text") else "")
            if item.get("status") != "open":
                return False, "the question was closed; not done"
            stopped.wait(self.poll)
        why = "Stopped on the page; not done." if stopped.is_set() else "No answer in time; denied."
        self.inbox.store.update(path, {"status": "closed", "error": why})
        return False, "no answer from the owner in time; not done" if not stopped.is_set() else "stopped"


def can_use_tools(url: str, model: str, opener=None) -> bool:
    return "tools" in (lr._post(url, "/api/show", {"model": model}, opener or urllib.request.urlopen, 30).get("capabilities") or [])


class AgentRun(lr.LocalRun):
    """A local run whose model may call the four tools. Its .out has the same lines as a local run's, plus a tool_use
    block per call; the result line carries toolCalls (tool, what, outcome)."""

    def __init__(self, *a, guard: Guard, approver: Approver, step: StepReporter | None = None,
                 max_turns: int = MAX_TURNS, **k):
        self.guard, self.approver, self.calls, self.step, self.max_turns = guard, approver, [], step, max_turns
        self.tools = [*TOOLS, STEP_TOOL] if step is not None else TOOLS
        super().__init__(*a, **k)

    def _do(self, name: str, args: dict) -> tuple[str, str]:
        """(outcome, the text for the model): done, allowed, denied, refused or error."""
        try:
            if name == "list_folder":
                return "done", list_folder(self.guard, args.get("path", ""))
            if name == "read_file":
                return "done", read_file(self.guard, args.get("path", ""), args.get("start_line") or 1)
            if name == "step_report" and self.step is not None:
                return "done", self.step.report(args)
            if name not in ASKS:
                raise Refused(f"no tool {name}")
            call = (check_write(self.guard, args.get("path", ""), args.get("content")) if name == "write_file"
                    else check_run(self.guard, args.get("program", ""), args.get("folder", ""), args.get("args")))
            ok, why = self.approver.ask(name, shown(call), self.stopped)
            if not ok:
                return "denied", f"Not done: {why}."
            return "allowed", (do_write(self.guard, call) if name == "write_file" else do_run(self.guard, call, self.stopped))
        except Refused as e:
            return "refused", f"Refused: {e}"
        except Exception as e:  # a disk or inbox error ends this call, never the bridge
            return "error", f"Error: {type(e).__name__}: {e}"[:400]

    def _chat(self, f, messages: list[dict], ctx: int, t0: float, first: list) -> tuple[str, list, dict, str, bool]:
        """One streamed model call: (text, tool calls, the done event, error, repeated)."""
        body = {"model": self.model, "stream": True, "keep_alive": self.keep_alive, "messages": messages, "tools": self.tools,
                "options": {"num_ctx": ctx, "num_predict": lr.ANSWER_TOKENS}}
        req = urllib.request.Request(self.url + "/api/chat", data=json.dumps(body).encode("utf-8"), method="POST",
                                     headers={"Content-Type": "application/json"})
        text, calls, last = [], [], {}
        lr._line(f, {"type": "stream_event", "event": {"type": "message_start"}})
        with self.opener(req, timeout=lr.TIMEOUT) as resp:
            for raw in resp:
                if self.stopped.is_set():
                    return "".join(text), [], last, "Stopped on the page.", False
                try:
                    ev = json.loads(raw.decode("utf-8", "replace") if isinstance(raw, bytes) else raw)
                except ValueError:
                    continue
                if ev.get("error"):
                    return "".join(text), [], last, f"Ollama said: {ev['error']}", False
                m = ev.get("message") or {}
                calls += m.get("tool_calls") or []
                t = m.get("content") or ""
                if t:
                    if not first:
                        first.append(round((time.monotonic() - t0) * 1000))
                    text.append(t)
                    lr._line(f, {"type": "stream_event", "event": {"type": "content_block_delta",
                                                                   "delta": {"type": "text_delta", "text": t}}})
                if ev.get("done"):
                    last = ev
                    break
                if t and len(text) % 8 == 0 and lr.REPEAT.search("".join(text)[-2000:]):
                    return "".join(text), [], last, "", True
        return "".join(text), calls, last, "", False

    def _run(self) -> None:
        t0, first, err, answer, ctx, sent, counts = time.monotonic(), [], "", "", None, [], 0
        repeated, prompt_max, out_tokens, gen_ns, load_ns, turns, same, before = False, 0, 0, 0, 0, 0, 0, None
        with open(self.out, "w", encoding="utf-8") as f:
            lr._line(f, {"type": "system", "subtype": "init", "engine": "ollama", "model": self.model})
            try:
                ctx, pieces, _, counts = lr.budget_fit(self.budgets, self.url, self.model, self.prompt, self.pieces,
                                                       self.num_ctx, self.keep_alive, RESERVE)
                sent = [{"name": p["name"], "chars": p["chars"], "sent": p["sent"], "chunks": p["chunks"]} for p in pieces]
                messages = lr.messages_of(self.prompt, pieces)
                messages[0]["content"] += AGENT + (STEP_NOTE if self.step is not None else "")
                while True:
                    if self.stopped.is_set():
                        err = "Stopped on the page."
                        break
                    if turns >= self.max_turns:
                        err = f"Stopped after {self.max_turns} model calls with no answer."
                        break
                    if turns:  # the window: the model counts; the oldest tool answers go first
                        while (n := self.budgets.count(self.url, self.model, messages, ctx, self.keep_alive, self.tools)) > ctx - lr.ANSWER_TOKENS:
                            old = next((m for m in messages if m["role"] == "tool" and m["content"] != "[left out to fit]"), None)
                            if old is None:
                                raise ValueError(f"{n} tokens, over {ctx - lr.ANSWER_TOKENS}")
                            old["content"] = "[left out to fit]"
                            counts += 1
                    turns += 1
                    text, calls, last, err, repeated = self._chat(f, messages, ctx, t0, first)
                    prompt_max = max(prompt_max, last.get("prompt_eval_count") or 0)
                    out_tokens += last.get("eval_count") or 0
                    gen_ns += last.get("eval_duration") or 0
                    load_ns += last.get("load_duration") or 0
                    answer = text
                    if err or repeated or not calls:
                        break
                    messages.append({"role": "assistant", "content": text, "tool_calls": calls})
                    for c in calls:
                        fn = c.get("function") or {}
                        name, args = str(fn.get("name") or ""), fn.get("arguments")
                        if isinstance(args, str):
                            try:
                                args = json.loads(args)
                            except ValueError:
                                args = {}
                        args = args if isinstance(args, dict) else {}
                        lr._line(f, {"type": "stream_event", "event": {"type": "content_block_start", "content_block": {
                            "type": "tool_use", "name": name}}})
                        key = json.dumps([name, args], sort_keys=True)
                        same, before = (same + 1 if key == before else 1), key
                        if same >= MAX_SAME:
                            err = f"Stopped: the model asked for the same {name} call {MAX_SAME} times."
                            break
                        outcome, result = ("refused", "stopped") if self.stopped.is_set() else self._do(name, args)
                        what = str(args.get("path") or args.get("state") or " ".join([str(args.get("program") or ""), *map(str, args.get("args") or [])])).strip()
                        self.calls.append({"tool": name, "what": redact(what, 200), "outcome": outcome,
                                           "answer": redact(result, 300)})
                        messages.append({"role": "tool", "tool_name": name, "content": result})
                    if err:
                        break
            except urllib.error.HTTPError as e:
                try:
                    msg = json.loads(e.read().decode("utf-8", "replace")).get("error") or e.reason
                except Exception:
                    msg = e.reason
                err = f"Ollama said {e.code}: {msg}"
            except ValueError as e:
                err = f"Context too long for {self.model}: {e}"
            except Exception as e:
                err = f"Ollama not reached at {self.url}: {e}"
            if repeated:
                answer += "\n\n[stopped: the answer repeated itself]"
            answer = answer.strip()
            is_error = bool(err) or not answer
            err = err or ("" if not is_error else "Ollama sent no text.")
            lr._line(f, {"type": "result", "subtype": "error" if is_error else "success", "is_error": is_error,
                         "result": redact(err, 800) if is_error else answer, "engine": "ollama", "model": self.model,
                         "duration_ms": round((time.monotonic() - t0) * 1000), "firstTokenMs": first[0] if first else None,
                         "loadMs": round(load_ns / 1e6), "promptTokens": prompt_max or None, "outputTokens": out_tokens or None,
                         "tokensPerSec": round(out_tokens / (gen_ns / 1e9), 2) if gen_ns else None,
                         "stoppedOnRepeat": repeated, "numCtx": ctx, "context": sent, "budgetCounts": counts,
                         "modelCalls": turns, "toolCalls": self.calls})
        self.returncode = 1 if is_error else 0
