"""Full texts from this PC, sent to the page on request and never stored (the owner's words, 2026-11-08: "do option 3,
the dashboard only load the file stored on the PC and check if can clean up the storage on firstore or not if not then
ignore it. make sure the result is captured fully inside my PC so the file render completed result from each message
turn").

Two sources, both already written in full on the PC:
- a session's log, <logs>/<project>/<session>.jsonl, written by Claude Code itself: every turn's final reply, whole;
- a run's .out file, written by the bridge from `claude -p` (runs.STREAM): the run's whole result.

{"live": run id} is the running turn (step i3, the owner's choice, 2026-11-12: "Token stream"): the text claude has
streamed so far into the .out, with one line per tool it called, read from the PC on each ask and never stored. The
page asks every 2 s while the run is running; no Firestore write.

The page asks POST /text on the file viewer (files.py) with {"session": id, "turn": n} (no turn: the last one),
{"run": id}, or {"pictures": run id, "since": the run's start} for the pictures the run made (pictures_of), or
{"reply": {"session": id, "item": inbox item id, "k": n}} for the n-th (from 0) inbox_reply the session
made on that item, read from its inbox_reply tool call in the log (the owner's choice, 2026-11-08: "From the PC too").
Secrets are replaced as everywhere else (redact), with no length cap.
"""

from __future__ import annotations

import json
import os
import re
import time
from datetime import datetime
from pathlib import Path

from .redact import redact
from .runs import parse_result

NO_CAP = 1 << 30
PROMPT_PREVIEW = 160
NL, BR = chr(10), chr(10) * 2  # a line end; a blank line between a turn's steps
LIVE_TAIL = 8000  # the live view shows the last 8,000 chars; the whole result comes from {"run"} once it ends


def live_of(out: str) -> dict:
    """The running turn from a stream .out: the streamed text, a "- tool: <name>" line per tool call, whether claude
    has started and whether its result is in. A subagent's events (parent_tool_use_id) are left out. A line still
    being written (no newline yet, not JSON) is skipped and read on the next ask."""
    parts: list[str] = []
    started = done = False
    tools = 0
    for line in out.splitlines():
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if not isinstance(e, dict) or e.get("parent_tool_use_id"):
            continue
        t = e.get("type")
        if t == "system" and e.get("subtype") == "init":
            started = True
        elif t == "result":
            done = True
        elif t == "stream_event":
            ev = e.get("event") or {}
            if ev.get("type") == "content_block_start" and (ev.get("content_block") or {}).get("type") == "tool_use":
                tools += 1
                parts.append(f"{BR}- tool: {ev['content_block'].get('name', '?')}{BR}")
            elif ev.get("type") == "content_block_delta" and (ev.get("delta") or {}).get("type") == "text_delta":
                parts.append(ev["delta"].get("text", ""))
            elif ev.get("type") == "message_start" and parts and not parts[-1].endswith(NL):
                parts.append(BR)
    text = "".join(parts).strip()
    return {"text": text[-LIVE_TAIL:], "chars": len(text), "cut": len(text) > LIVE_TAIL, "tools": tools,
            "started": started, "done": done}


# The pictures a run made (the owner's words, 2026-12-08: "the picture taken is not show on the run item which is a
# missing work for my dashboard, improve it"). Read from the run's own record on the PC, never stored: a picture file
# the run named, or one in a folder the run named (a script often gets the folder and adds the names itself), that was
# written while the run went. A picture the run only read is older than the run and is left out.
PIC_EXTS = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg")
PIC_MAX = 40  # pictures one run item lists, the newest first
PIC_DIRS = 30  # folders the run named that are looked into, each one level deep
PIC_DIR_ENTRIES = 2000
_PATH = re.compile(r"""(?:[A-Za-z]:[\\/]|/[A-Za-z]/|\.{0,2}/|[\w.\-]+[\\/])[^\s"'<>|*?`,;()\[\]{}=]*""")


def _strings(v, out: list[str]) -> None:
    if isinstance(v, str):
        out.append(v)
    elif isinstance(v, dict):
        for x in v.values():
            _strings(x, out)
    elif isinstance(v, list):
        for x in v:
            _strings(x, out)


def _named(out: str) -> tuple[list[str], str]:
    """Every string of the run's own tool calls, their results and its final text (a subagent's too), and the folder
    the run worked in."""
    texts: list[str] = []
    cwd = ""
    for line in out.splitlines():
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if not isinstance(e, dict):
            continue
        t = e.get("type")
        if t == "system" and e.get("subtype") == "init":
            cwd = cwd or str(e.get("cwd") or "")
        elif t in ("assistant", "user"):
            for b in (e.get("message") or {}).get("content") or []:
                if isinstance(b, dict) and b.get("type") == "tool_use":
                    _strings(b.get("input"), texts)
                elif isinstance(b, dict) and b.get("type") in ("tool_result", "text"):
                    _strings(b.get("content") if b.get("type") == "tool_result" else b.get("text"), texts)
        elif t == "result":
            _strings(e.get("result"), texts)
    return texts, cwd


def _full(token: str, cwd: str) -> str:
    """A path as the run wrote it, as a full path of this PC: /k/tmp is K:/tmp (Git Bash), a relative one sits in cwd."""
    p = token.rstrip(".:\\/")
    m = re.match(r"^/([A-Za-z])/(.*)$", p)
    if m and os.name == "nt":
        p = f"{m.group(1).upper()}:/{m.group(2)}"
    if not os.path.isabs(p):
        if not cwd:
            return ""
        p = os.path.join(cwd, p)
    return os.path.normpath(p)


def pictures_of(out: str, since: float, until: float) -> list[dict]:
    """The picture files a run made, the newest first: named by the run, or in a folder it named, and written between
    since and until (seconds). Secret names never; at most PIC_MAX, with the count of the rest in the caller."""
    from .files import secret

    texts, cwd = _named(out)
    seen: set[str] = set()
    files: list[str] = []
    dirs: list[str] = []
    for text in texts:
        for tok in _PATH.findall(text):
            full = _full(tok, cwd)
            key = os.path.normcase(full)
            if not full or key in seen:
                continue
            seen.add(key)
            if full.lower().endswith(PIC_EXTS):
                files.append(full)
            elif len(dirs) < PIC_DIRS and os.path.isdir(full):
                dirs.append(full)
    for d in dirs:
        try:
            with os.scandir(d) as it:
                for i, e in enumerate(it):
                    if i >= PIC_DIR_ENTRIES:
                        break
                    if e.name.lower().endswith(PIC_EXTS) and os.path.normcase(e.path) not in seen:
                        seen.add(os.path.normcase(e.path))
                        files.append(os.path.normpath(e.path))
        except OSError:
            continue
    found = []
    for f in files:
        try:
            st = os.stat(f)
        except OSError:
            continue
        if not os.path.isfile(f) or secret(f) or not since <= st.st_mtime <= until:
            continue
        found.append({"path": f.replace(os.sep, "/"), "name": os.path.basename(f), "size": st.st_size,
                      "at": datetime.fromtimestamp(st.st_mtime).astimezone().isoformat(timespec="seconds")})
    return sorted(found, key=lambda x: x["at"], reverse=True)


def _text_of(content) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text")
    return ""


def turns_of(path: Path, prompt_chars: int = PROMPT_PREVIEW) -> list[dict]:
    """The turns of one log: each starts at a line the owner (or a dashboard message) typed and ends with the last
    assistant text before the next one. A response streams as several lines with one message id: the last line of an
    id holds its whole text, so the turn's reply is the last id's last line."""
    turns: list[dict] = []
    with open(path, "rb") as f:
        for raw in f:
            try:
                d = json.loads(raw)
            except (ValueError, UnicodeDecodeError):
                continue
            kind = d.get("type")
            m = d.get("message") or {}
            if kind == "user" and not d.get("isMeta"):
                text = _text_of(m.get("content"))
                if text.strip():
                    turns.append({"n": len(turns) + 1, "at": d.get("timestamp") or "", "prompt": text.strip(), "_ids": {}})
            elif kind == "assistant" and turns and m.get("model") != "<synthetic>":
                text = _text_of(m.get("content"))
                if text.strip():
                    ids = turns[-1]["_ids"]
                    mid = m.get("id") or f"line{len(ids)}"
                    ids.pop(mid, None)
                    ids[mid] = text  # the newest line of this id, in arrival order
                    turns[-1]["at"] = d.get("timestamp") or turns[-1]["at"]
    out = []
    for t in turns:
        text = next(reversed(t["_ids"].values()), "") if t["_ids"] else ""
        out.append({"n": t["n"], "at": t["at"], "prompt": redact(t["prompt"], prompt_chars), "text": redact(text, NO_CAP)})
    return out


def replies_of(path: Path, item_id: str) -> list[str]:
    """The texts of the session's inbox_reply calls on one inbox item, in order, from its log."""
    out = []
    with open(path, "rb") as f:
        for raw in f:
            try:
                d = json.loads(raw)
            except (ValueError, UnicodeDecodeError):
                continue
            if d.get("type") != "assistant":
                continue
            for b in (d.get("message") or {}).get("content") or []:
                if isinstance(b, dict) and b.get("type") == "tool_use" and str(b.get("name", "")).endswith("inbox_reply"):
                    inp = b.get("input") or {}
                    if inp.get("item_id") == item_id and b.get("id") not in [x[0] for x in out]:
                        out.append((b.get("id"), str(inp.get("text", ""))))
    return [t for _, t in out]


def _out_cwd(out: str) -> str:
    """The folder a run worked in, from its record's first lines."""
    for line in out.splitlines()[:50]:
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if isinstance(e, dict) and e.get("type") == "system" and e.get("subtype") == "init":
            return str(e.get("cwd") or "")
    return ""


def _log_cwd(path: Path) -> str:
    """The folder a session works in, from its log's first lines."""
    try:
        with open(path, "rb") as f:
            for i, raw in enumerate(f):
                if i >= 50:
                    break
                try:
                    d = json.loads(raw)
                except (ValueError, UnicodeDecodeError):
                    continue
                if isinstance(d, dict) and d.get("cwd"):
                    return str(d["cwd"])
    except OSError:
        pass
    return ""


def named_in(text: str, cwd: str = "") -> list[str]:
    """The files a text names as the page shows them (a link, a `path`, a plain drive path), as full paths. A relative
    one is read from cwd; without cwd it is left out."""
    from .filelinks import _DRIVE, file_refs
    from .files import clean

    out: list[str] = []
    for r in file_refs(text) + _DRIVE.findall(text):
        p = clean(str(r).rstrip(".,;:"))
        full = p if os.path.isabs(p) else (os.path.join(cwd, p) if cwd and p else "")
        if full and full not in out:
            out.append(os.path.normpath(full))
    return out


class Texts:
    def __init__(self, logs: Path | None, out_dir: Path | None, local=None, store=None, on_pictures=None, on_named=None):
        self.logs, self.out_dir = logs, out_dir
        self.on_pictures = on_pictures  # the file viewer's allow_made: a listed picture outside WORK_ROOTS is served
        # the file viewer's allow_named (the owner, 2026-12-09: "Json a run named", "all text files included"): a text
        # file named in a text this class sends to the page is served, also outside WORK_ROOTS
        self.on_named = on_named
        self.local = local  # localsearch.LocalSearch (step i6), or None
        self.store = store  # the records' search and human copy (plan bf73af63 F1)

    def _name(self, text: str, cwd: str) -> None:
        if self.on_named and text:
            self.on_named(named_in(text, cwd))

    def log_of(self, session_id: str) -> Path | None:
        if not self.logs or not self.logs.is_dir() or not session_id or "/" in session_id or "\\" in session_id:
            return None
        files = list(self.logs.glob(f"*/{session_id}.jsonl"))
        return max(files, key=lambda p: p.stat().st_size) if files else None

    def session(self, session_id: str, turn: int | None) -> dict:
        path = self.log_of(session_id)
        if path is None:
            raise ValueError("no log for this session on this PC")
        turns = turns_of(path)
        if not turns:
            raise ValueError("no turn in this session's log yet")
        n = turn if turn and 1 <= turn <= len(turns) else len(turns)
        t = dict(turns[n - 1])
        # P6 (the owner, 2026-12-12: "Yes, propose P6"): the shown turn's prompt whole; the page clamps it with Show more
        t["prompt"] = turns_of(path, NO_CAP)[n - 1]["prompt"]
        self._name(t["text"], _log_cwd(path))
        return {"n": n, "at": t["at"], "prompt": t["prompt"], "text": t["text"], "chars": len(t["text"]),
                "turns": [{"n": x["n"], "at": x["at"], "prompt": x["prompt"], "chars": len(x["text"])} for x in turns]}

    def run(self, run_id: str) -> dict:
        if not self.out_dir or not run_id or not run_id.isalnum():
            raise ValueError("no record of this run on this PC")
        path = self.out_dir / f"{run_id}.out"
        if not path.is_file():
            raise ValueError("no record of this run on this PC")
        out = path.read_text(encoding="utf-8", errors="replace")
        r = parse_result(out)
        text = redact(str(r.get("result") or ""), NO_CAP)
        self._name(text, _out_cwd(out))
        return {"text": text, "chars": len(text), "isError": bool(r.get("is_error"))}

    def pictures(self, run_id: str, since: str = "") -> dict:
        """The pictures the run made (pictures_of). since: the run's start as the page has it (ISO); without it, when
        the run's record was made. The window ends 5 s after the record's last write: a run still going writes on."""
        if not self.out_dir or not run_id or not run_id.isalnum():
            raise ValueError("no record of this run on this PC")
        path = self.out_dir / f"{run_id}.out"
        if not path.is_file():
            raise ValueError("no record of this run on this PC")
        st = path.stat()
        try:
            start = datetime.fromisoformat(since.replace("Z", "+00:00")).timestamp()
        except ValueError:
            start = getattr(st, "st_birthtime", st.st_ctime)
        every = pictures_of(path.read_text(encoding="utf-8", errors="replace"), start - 2, max(st.st_mtime, start) + 5)
        if self.on_pictures:
            self.on_pictures([p["path"] for p in every[:PIC_MAX]])
        return {"pictures": every[:PIC_MAX], "of": len(every)}

    def live(self, run_id: str) -> dict:
        if not self.out_dir or not run_id or not run_id.isalnum():
            raise ValueError("no record of this run on this PC")
        path = self.out_dir / f"{run_id}.out"
        if not path.is_file():
            return {"text": "", "chars": 0, "cut": False, "tools": 0, "started": False, "done": False}
        out = path.read_text(encoding="utf-8", errors="replace")
        r = live_of(out)
        r["text"] = redact(r["text"], NO_CAP)
        self._name(r["text"], _out_cwd(out))
        return r

    def reply(self, session_id: str, item_id: str, k: int) -> dict:
        path = self.log_of(session_id)
        if path is None:
            raise ValueError("no log for this session on this PC")
        texts = replies_of(path, str(item_id))
        if not 0 <= k < len(texts):
            raise ValueError("no such reply in this session's log")
        text = redact(texts[k], NO_CAP)
        self._name(text, _log_cwd(path))
        return {"text": text, "chars": len(text), "k": k, "of": len(texts)}

    def answer(self, body: dict) -> dict:
        if isinstance(body.get("reply"), dict):
            r = body["reply"]
            k = r.get("k", 0)
            return self.reply(str(r.get("session", "")), str(r.get("item", "")), int(k) if isinstance(k, (int, float)) else 0)
        if body.get("session"):
            turn = body.get("turn")
            return self.session(str(body["session"]), int(turn) if isinstance(turn, (int, float)) else None)
        if body.get("pictures"):
            return self.pictures(str(body["pictures"]), str(body.get("since") or ""))
        if body.get("live"):
            return self.live(str(body["live"]))
        if "search" in body or "digest" in body:  # step i6: local search and the daily digest (localsearch.py)
            if self.local is None:
                raise ValueError("local search is off on this PC")
            try:
                if "search" in body:
                    return self.local.search(str(body["search"]))
                return self.local.digest(str(body["digest"]))
            except OSError:
                raise ValueError("Ollama does not answer on this PC: is it running?") from None
        if "records" in body or "recordsCopy" in body:  # F1: the Records tab's search and human copy (records.py)
            if self.store is None:
                raise ValueError("records are off on this PC")
            from .records import Records

            return Records(self.store).answer(body)
        if body.get("run"):
            return self.run(str(body["run"]))
        raise ValueError("ask for a session or a run")
