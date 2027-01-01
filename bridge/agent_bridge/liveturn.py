"""A: the next message goes into the session's live process (the owner, 2026-12-02: "if the capacity is free too much
then I want the run can do async without waiting for previous session turn"; picks "A, then fork + join back",
"Fork only when cache is warm", "Build A + B, with Beside guards").

A run's claude process used to take one prompt on stdin and close it. A turn that started a background job sent its
result and still held the process until the job ended (run 5bc21d47, 2026-12-02: result at 14:55, process alive for the
ta_kho job), so every message to that session waited ("turn") though nothing was working.

Now a start or message run reads stream-json on stdin, and stdin stays open. Measured (K:\\tmp\\atest, 2026-12-02): a
second message written into the same process while a 90 s background job ran was answered 1.5 s later; the job's end
then ran its own notice turn in the same process, which exited 0 when stdin was closed.

One process, many run rows:
- the process writes to <first run>.stream; a copier thread appends each line to the .out of the row whose turn is
  going, so every reader of <run>.out (texts.py, parse_result, the page) is unchanged;
- a "result" line ends that row's turn: the row finishes (done or failed) while the process stays (live idle);
- a waiting message for the session with the same model, effort, mode and kind is written into the live process: a
  new row, no second process, so the conversation never splits;
- a turn the process starts by itself (a background job's notice) gets its own row (auto "background"); the row opens
  on the job notice, the turn's init line or a line of the turn itself, never on a command_lifecycle line nor on the
  notice of a job a sub agent owns; a row a notice opened ends as done (noTurn) when no turn line came in NOTICE_WAIT;
- stdin closes once the process is idle with no background job for IDLE_CLOSE seconds, so the process ends.
A bridge restart loses stdin: the adopted process can't take messages; they wait for it as before.
"""
from __future__ import annotations

import json
import os
import threading
import time
import uuid
from pathlib import Path

IDLE_CLOSE = 10.0  # seconds a live process idles with no background job before its stdin closes
LIVE_FLAGS = ["--input-format", "stream-json"]
# A row a job notice opened ends when no turn line came this long after it (run 255f590e, 2026-12-31: the notice of a
# dead sub agent's job opened a row no turn ever followed; it held the session 12 hours). Measured on the 1,660 recorded
# streams: 558 of 559 notices a turn followed began it within 54.6 s (enqueue to the turn's first reply; p99 22.4 s)
NOTICE_WAIT = 90.0
TURN_KINDS = ("assistant", "user", "stream_event", "result")  # with system/init: the lines of a turn at work
NO_TURN_NOTE = "a job notice; no turn followed"


def user_line(text: str) -> bytes:
    """One stream-json user message."""
    return (json.dumps({"type": "user", "message": {"role": "user", "content": text}}) + "\n").encode("utf-8")


def _copied_to(data: bytes, have: bytes, start: int) -> int:
    """The stream position just past the last line a row's .out holds; -1 when that line is not in the stream."""
    pos = start + len(have)
    if pos > len(data) or (pos and data[pos - 1:pos] != b"\n"):  # the sizes do not line up: find the last copied line
        last = have.rstrip(b"\r\n").rsplit(b"\n", 1)[-1].strip()
        at = data.find(last, start) if last else -1
        if at < 0:
            return -1
        end = data.find(b"\n", at)
        pos = len(data) if end < 0 else end + 1
    return pos


def copied_to(stream: Path, out: Path, start: int = 0) -> int:
    """Where a copier that follows a row again starts reading its stream: just past the last line the row's .out
    holds. When that place cannot be found, the old sum (start + the .out's size)."""
    try:
        have = out.read_bytes() if out.is_file() else b""
        pos = _copied_to(stream.read_bytes(), have, start)
    except OSError:
        return start
    return pos if pos >= 0 else start + len(have)


def rest_of_turn(stream: Path, out: Path, start: int = 0) -> bool:
    """Fix E (the owner, 2026-12-22: "do fix E and push it"): after a bridge restart, appends to a row's .out the
    lines of its turn the copier thread had not copied yet, up to its result line. True when the result line is
    there, so the row finishes from its .out; False changes nothing. Cause, measured on the 8 runs lost in 30 days:
    the turn ended in the seconds between the old bridge's stop and the new one's start (stdin closed, so claude
    finished and left), its result sat in <first run>.stream and only the half-copied .out was read.
    start: the stream position where this row's turn began (streamFrom of a fed row; 0 for the first row)."""
    try:
        data = stream.read_bytes()
        have = out.read_bytes() if out.is_file() else b""
    except OSError:
        return False
    pos = _copied_to(data, have, start)
    if pos < 0:
        return False
    lines = []
    for line in data[pos:].split(b"\n"):
        if not line.strip():
            continue
        lines.append(line + b"\n")
        try:
            d = json.loads(line)
        except (ValueError, UnicodeDecodeError):
            continue
        if isinstance(d, dict) and d.get("type") == "result":
            with open(out, "ab") as f:
                f.write(b"".join(lines))
            try:  # the .out's time is when claude wrote the result (run_cost ends its window there), not the restart
                at = stream.stat().st_mtime
                os.utime(out, (at, at))
            except OSError:
                pass
            return True
    return False


class Live:
    """One claude process that takes messages on stdin; its stream is copied line by line to the rows' .out files."""

    def __init__(self, proc, sid: str, stream: Path, out_dir: Path, first: str, setting: tuple, pos: int = 0,
                 can_feed: bool = True, begun: bool = False, clock=time.time):
        self.proc, self.sid, self.stream, self.out_dir = proc, sid, stream, out_dir
        self.clock = clock
        # when a job notice opened cur and no turn line has come since (tick closes the row after NOTICE_WAIT)
        self.notice_at: float | None = None
        self.no_turn: list[str] = []  # rows tick closed with no turn, for the bridge to mark (take_no_turn)
        self.setting = setting  # (model, effort, mode, kind, step): a message with another setting is never fed
        self.cur: str | None = first  # the row whose turn is going
        # cur's turn wrote its first line (init): a notice after it is queued behind the turn. True from the start for a
        # row followed again in the middle of its turn (its .out holds lines already)
        self.begun = begun
        self.held: str | None = None  # a row whose message waits behind a notice turn the process ran first
        self.last = first  # the row that got the last line
        self.ended: dict[str, int] = {}  # row -> 0 or 1, once its result line passed
        self.autos: list[tuple[str, str]] = []  # (row id, why) turns the process started by itself, for the bridge to add
        self.tasks = 0  # background jobs going (background_tasks_changed)
        self.pos = pos
        self.can_feed = can_feed and getattr(proc, "stdin", None) is not None
        self.idle_since: float | None = None
        self.lock = threading.Lock()
        self.stop = False
        self.thread = threading.Thread(target=self._copy, daemon=True)
        self.thread.start()

    @property
    def pid(self):
        return self.proc.pid

    def alive(self) -> bool:
        return self.proc.poll() is None

    def idle(self) -> bool:
        with self.lock:
            return self.cur is None and self.alive()

    def feed(self, cid: str, text: str) -> bool:
        """Writes the message into the process for row cid. False when it can't (stdin gone, busy, ended)."""
        with self.lock:
            if not self.can_feed or self.cur is not None or not self.alive():
                return False
            try:
                self.proc.stdin.write(user_line(text))
                self.proc.stdin.flush()
            except (OSError, ValueError, AttributeError):
                self.can_feed = False
                return False
            self.cur, self.idle_since, self.begun, self.notice_at = cid, None, False, None
            return True

    def first(self, text: str) -> None:
        """The first prompt of the process (its row is cur already)."""
        try:
            self.proc.stdin.write(user_line(text))
            self.proc.stdin.flush()
        except (OSError, ValueError, AttributeError):
            self.can_feed = False

    def close_input(self) -> None:
        with self.lock:
            self.can_feed = False
            try:
                self.proc.stdin.close()
            except (OSError, ValueError, AttributeError):
                pass

    def should_close(self, now: float) -> bool:
        """Idle, no background job, for IDLE_CLOSE seconds: stdin closes so the process ends."""
        with self.lock:
            return (self.can_feed and self.cur is None and self.tasks == 0 and self.idle_since is not None
                    and now - self.idle_since >= IDLE_CLOSE)

    def take_autos(self) -> list[tuple[str, str]]:
        with self.lock:
            out, self.autos = self.autos, []
            return out

    def tick(self, now: float | None = None) -> list[str]:
        """Ends the row a job notice opened when no turn line came within NOTICE_WAIT seconds: done (exit 0), cur back
        to None, idle from now (should_close can then end an idle process). A row whose message waited behind the
        notice (held) takes the next turn. A later init opens a new row as before. Returns the rows ended."""
        with self.lock:
            now = self.clock() if now is None else now
            if self.cur is None or self.notice_at is None or now - self.notice_at < NOTICE_WAIT:
                return []
            rid = self.cur
            self.ended[rid] = 0
            self.no_turn.append(rid)
            self.last, self.cur, self.notice_at, self.idle_since = rid, None, None, now
            if self.held is not None:
                self.cur, self.held, self.begun, self.idle_since = self.held, None, False, None
            return [rid]

    def take_no_turn(self) -> list[str]:
        with self.lock:
            out, self.no_turn = self.no_turn, []
            return out

    def _route(self, raw: bytes) -> None:
        try:
            d = json.loads(raw)
        except (ValueError, UnicodeDecodeError):
            d = {}
        kind, sub = d.get("type"), d.get("subtype")
        # a notice for a job a sub agent owns goes to that sub agent, never starts a turn of the session: of 75 such
        # notices on the recorded streams none began a turn (the turns after them came from another notice, a message
        # from another session or the owner); the one of run 255f590e held its session 12 hours
        notice = sub == "task_notification" and d.get("owned_by_subagent") is not True
        with self.lock:
            if (self.cur is not None and not self.begun and notice and self.held is None
                    and self.cur not in self.ended):
                # a notice that comes before the row's own turn began (a --resume --fork-session process replays the
                # parent's pending job notice first, run 15d8f509 2026-12-03): that turn is the process's own, the
                # row's message waits behind it and takes the next turn
                self.held, self.cur = self.cur, None
            if self.cur is None and ((notice or sub == "init") if kind == "system" else kind != "command_lifecycle"):
                # a turn the process starts by itself: its own row. A command_lifecycle line is no turn start: one
                # that comes late, after the turn's result, opened a row no result ever ended, and the session's next
                # message waited behind it for ever (run d7382cec, 2026-12-25: the owner, "Check why the run is
                # stuck?", "fix both"). The turn's own init line opens the row instead.
                self.cur = uuid.uuid4().hex[:20]
                self.begun = False
                self.autos.append((self.cur, str(d.get("summary") or "a background job ended")[:300]))
                if notice:  # a notice is no turn yet: tick ends the row if none follows
                    self.notice_at = self.clock()
            if self.notice_at is not None and (kind in TURN_KINDS or (kind == "system" and sub == "init")):
                self.notice_at = None  # its turn began (a sub agent's line counts too: the process works)
            if sub != "task_notification" and kind != "result":
                self.begun = True  # its turn's first line (init) came: a later notice is queued behind the turn
            target = self.cur or self.last
            if sub == "background_tasks_changed":
                self.tasks = len(d.get("tasks") or [])
        with open(self.out_dir / f"{target}.out", "ab") as f:
            f.write(raw if raw.endswith(b"\n") else raw + b"\n")
        if kind == "result":
            with self.lock:
                self.ended[target] = 1 if d.get("is_error") else 0
                self.last, self.cur, self.idle_since, self.notice_at = target, None, self.clock(), None
                if self.held is not None and target != self.held:  # the held row's message is the next turn
                    self.cur, self.held, self.begun, self.idle_since = self.held, None, False, None
        else:
            self.last = target

    def _copy(self) -> None:
        buf = b""
        while not self.stop:
            try:
                with open(self.stream, "rb") as f:
                    f.seek(self.pos)
                    data = f.read()
            except OSError:
                data = b""
            if data:
                self.pos += len(data)
                buf += data
                *lines, buf = buf.split(b"\n")
                for line in lines:
                    if line.strip():
                        self._route(line + b"\n")
            elif not self.alive():
                if buf.strip():
                    self._route(buf)
                break
            else:
                time.sleep(0.2)

    def drained(self) -> bool:
        """The process ended and every line it wrote is copied."""
        return not self.alive() and not self.thread.is_alive()


class LiveRow:
    """Stands in for a row's process in Runs.procs: running until its result line passed, then its code; a row whose
    process ended before its result takes the exit code."""

    def __init__(self, live: Live, cid: str):
        self.live, self.cid = live, cid
        self.returncode = None

    @property
    def pid(self):
        return self.live.pid

    def poll(self):
        if self.returncode is None:
            if self.cid in self.live.ended:
                self.returncode = self.live.ended[self.cid]
            elif self.live.drained():  # the process ended with no result for this row: failed, its .err says why
                self.returncode = self.live.ended.get(self.cid, self.live.proc.poll() or 1)
        return self.returncode
