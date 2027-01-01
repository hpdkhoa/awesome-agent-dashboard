"""Usage checks for the right spend panel (the owner's words, 2026-11-09: "I want the usage check for my agent dashboard
too, make it as a manual check button and render together in the spend zone"; the pick: "Both. Note: but need two
separated button for claude and firestore"). Nothing is stored in Firestore: the page asks POST /usage on the file
viewer (files.py) and shows the answer.

- claude: the signed-in Claude account's limit windows, read the way Claude Code's /usage reads them: the OAuth token
  in ~/.claude/.credentials.json and GET https://api.anthropic.com/api/oauth/usage. The token never leaves this PC
  except to that endpoint, and is never written anywhere.
- firestore: what the bridge itself did today against Firestore (document reads, writes, deletes), counted in
  firestore.py (REST calls) and listen.py (listener snapshots) and kept per local day in firestore-usage.json, against
  the free tier. Google's own meter is not readable from here; this is the bridge's count, the page adds its own.
"""

from __future__ import annotations

import json
import os
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

USAGE_URL = "https://api.anthropic.com/api/oauth/usage"
FREE_TIER = {"reads": 50000, "writes": 20000, "deletes": 20000}  # per day, Firestore free tier
WINDOWS = [("five_hour", "5-hour window"), ("seven_day", "weekly, all models"), ("seven_day_opus", "weekly, Opus"),
           ("seven_day_sonnet", "weekly, Sonnet")]


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def local_day() -> str:
    return time.strftime("%Y-%m-%d")


class Counter:
    """Today's document reads, writes and deletes made by this bridge, in a small file that survives a restart."""

    def __init__(self, path: Path):
        self.path = path
        self.lock = threading.Lock()
        try:
            self.data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.data = {}
        if self.data.get("day") != local_day():
            self.data = self._fresh()

    @staticmethod
    def _fresh() -> dict:
        return {"day": local_day(), "reads": 0, "writes": 0, "deletes": 0, "since": now_iso()}

    def add(self, kind: str, n: int = 1, source: str = "", size: int = 0) -> None:
        """source and size (p14 F4/F5, the owner's pick 2026-11-12: "Count reads by collection"): the listen or REST
        collection the count came from, and the documents' JSON size in bytes, kept per day under "by"."""
        if n <= 0 or kind not in ("reads", "writes", "deletes"):
            return
        with self.lock:
            if self.data.get("day") != local_day():
                self.data = self._fresh()
            self.data[kind] = int(self.data.get(kind, 0)) + n
            if source:
                e = self.data.setdefault("by", {}).setdefault(source, {})
                e[kind] = int(e.get(kind, 0)) + n
                e["bytes"] = int(e.get("bytes", 0)) + max(0, size)
            self.data["at"] = now_iso()
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                tmp = self.path.with_suffix(".tmp")
                tmp.write_text(json.dumps(self.data), encoding="utf-8")
                os.replace(tmp, self.path)
            except OSError:
                pass  # the count lives on in memory; the file is only for the next start

    def today(self) -> dict:
        with self.lock:
            if self.data.get("day") != local_day():
                self.data = self._fresh()
            return dict(self.data)


def _fetch(token: str) -> dict:
    req = urllib.request.Request(USAGE_URL, headers={"Authorization": f"Bearer {token}", "anthropic-beta": "oauth-2025-04-20",
                                                     "User-Agent": "awesome-agent-dashboard-bridge"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.load(r)


class UsageError(ValueError):
    """A failed read of the usage address: code (the HTTP answer, 0 when none came) and retry_after (seconds the answer
    asked to wait, 0 when it gave none)."""

    def __init__(self, text: str, code: int = 0, retry_after: float = 0.0, body: str = "", retry_header: str = ""):
        super().__init__(text)
        self.code, self.retry_after, self.body, self.retry_header = code, retry_after, body, retry_header


def claude_usage(creds_path: Path, fetch=_fetch) -> dict:
    """The limit windows of the Claude account signed in on this PC. Raises ValueError with a plain reason."""
    try:
        creds = json.loads(creds_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise ValueError("no Claude sign-in found on this PC (~/.claude/.credentials.json)") from None
    o = creds.get("claudeAiOauth") or {}
    token = o.get("accessToken")
    if not token:
        raise ValueError("no Claude sign-in token on this PC: sign in with Claude Code once")
    try:
        body = fetch(token)
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            raise UsageError("the Claude sign-in token is expired or refused: open Claude Code once so it refreshes", e.code) from None
        header = str((e.headers or {}).get("retry-after") or "")
        try:
            wait = float(header or 0)
        except (TypeError, ValueError):
            wait = 0.0
        try:
            said = (e.read() or b"")[:300].decode("utf-8", errors="replace")
        except Exception:  # noqa: BLE001 - the body is for the log only
            said = ""
        raise UsageError(f"Anthropic answered {e.code}" + (" (too many usage reads)" if e.code == 429 else ""), e.code, wait,
                         " ".join(said.split()), header) from None
    except (urllib.error.URLError, TimeoutError, OSError):
        raise UsageError("Anthropic did not answer: is the PC online?") from None
    windows = []
    for key, label in WINDOWS:
        w = body.get(key)
        if isinstance(w, dict) and w.get("utilization") is not None:
            windows.append({"key": key, "label": label, "percent": float(w["utilization"]), "resetsAt": w.get("resets_at"),
                            "locked": w.get("locked_reason")})
    extra = body.get("extra_usage") or {}
    return {"windows": windows, "plan": o.get("subscriptionType"), "tier": o.get("rateLimitTier"),
            "extraUsage": bool(extra.get("is_enabled")), "checkedAt": now_iso()}


# -- One shared read for every caller (the owner, 2027-01-01: "the usage check is not working recently, if not 429 then
# no connect or something, I need a fix in here too"; the pick "A. Shared read + stream fallback").
# Six places asked the usage address on their own (the fork gate, the budget, the window note, rounds, the reporter
# cap, the page), in the bridge and in every session's inbox server, all on one account: the address answered 429.
# Now every caller reads one answer kept CACHE_S in usage-cache.json in the data folder (shared by every process). A 429
# waits its Retry-After, at least BACKOFF_429_S; no answer waits BACKOFF_DOWN_S. While the address can't be read, the
# answer comes from the newest rate_limit_event in the runs' own streams (Claude Code writes the same windows there),
# with its age; with none, the last good answer with its age. Every failure is one line in usage-errors.log.
CACHE_S = 120
BACKOFF_429_S = 300
BACKOFF_DOWN_S = 60
STREAM_MAX_AGE_S = 6 * 3600   # a stream reading older than this is not shown as now
STREAM_FILES = 30             # the newest run streams read for a rate_limit_event
ERRORS_KEEP = 200             # lines kept in usage-errors.log
LOCK_STALE_S = 30
STREAM_LABELS = dict(WINDOWS)


def _data() -> Path:
    from .config import data_dir

    return data_dir()


def _read_json(p: Path) -> dict:
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_json(p: Path, d: dict) -> None:
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(f"{p.name}.{os.getpid()}.tmp")
        tmp.write_text(json.dumps(d), encoding="utf-8")
        os.replace(tmp, p)
    except OSError:
        pass  # the cache is a help only: the next caller reads again


def _log_error(data: Path, e: Exception, wait: float) -> None:
    line = (f"{now_iso()} pid {os.getpid()} code {getattr(e, 'code', 0)} wait {int(wait)} s: {e}"
            f" | Retry-After: {getattr(e, 'retry_header', '') or 'none'} | body: {getattr(e, 'body', '') or 'none'}\n")
    p = data / "usage-errors.log"
    try:
        old = p.read_text(encoding="utf-8").splitlines(keepends=True) if p.is_file() else []
        p.write_text("".join((old + [line])[-ERRORS_KEEP:]), encoding="utf-8")
    except OSError:
        pass


def _iso_epoch(t) -> str | None:
    try:
        return datetime.fromtimestamp(float(t), timezone.utc).isoformat(timespec="seconds")
    except (TypeError, ValueError, OSError):
        return None


def stream_windows(runs_dir: Path, now: float | None = None) -> dict | None:
    """The newest rate_limit_event in the run streams (<id>.stream and <id>.out in the runs folder), as claude_usage's
    answer with source "runs" and the reading's time; None when no stream holds one within STREAM_MAX_AGE_S."""
    now = time.time() if now is None else now
    try:
        files = sorted((p for p in runs_dir.iterdir() if p.suffix in (".stream", ".out") and p.is_file()),
                       key=lambda p: p.stat().st_mtime, reverse=True)[:STREAM_FILES]
    except OSError:
        return None
    for p in files:
        try:
            at = p.stat().st_mtime
            if now - at > STREAM_MAX_AGE_S:
                return None  # the rest are older still
            with p.open("rb") as f:
                f.seek(max(0, p.stat().st_size - 512 * 1024))
                tail = f.read().decode("utf-8", errors="replace")
        except OSError:
            continue
        for ln in reversed(tail.splitlines()):
            if '"rate_limit_event"' not in ln:
                continue
            try:
                info = (json.loads(ln).get("rate_limit_info") or {})
            except ValueError:
                continue
            uw = info.get("unifiedWindows") or {}
            windows = [{"key": k, "label": STREAM_LABELS.get(k, k.replace("_", " ")), "percent": round(float(w["utilization"]) * 100, 1),
                        "resetsAt": _iso_epoch(w.get("resetsAt")), "locked": None}
                       for k, w in uw.items() if isinstance(w, dict) and w.get("utilization") is not None]
            if not windows:
                continue
            windows.sort(key=lambda w: [k for k, _ in WINDOWS].index(w["key"]) if w["key"] in STREAM_LABELS else 99)
            return {"windows": windows, "plan": None, "tier": None, "extraUsage": info.get("isUsingOverage") is True,
                    "checkedAt": _iso_epoch(at), "source": "runs", "from": p.stem}
    return None


def _lock(p: Path) -> bool:
    try:
        fd = os.open(p, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        os.close(fd)
        return True
    except FileExistsError:
        try:
            if time.time() - p.stat().st_mtime > LOCK_STALE_S:
                p.unlink()
        except OSError:
            pass
        return False
    except OSError:
        return True  # no lock possible: read anyway


def shared_usage(creds_path: Path | None = None, data: Path | None = None, fetch=_fetch, clock=time.time) -> dict:
    """claude_usage through the shared cache, backoff and stream fallback. The answer says where it came from:
    source "live" (read now), "cache" (read by another caller within CACHE_S), "runs" (the runs' own streams, with
    "note" on why the address was not read), "last good" (the newest good read, older). Raises ValueError only when
    there is no sign-in, or nothing at all can be shown."""
    creds_path = creds_path or default_creds_path()
    data = data or _data()
    cache_p, lock_p = data / "usage-cache.json", data / "usage-cache.lock"
    now = clock()
    cache = _read_json(cache_p)
    good, at = cache.get("answer"), float(cache.get("at") or 0)
    if good and now - at < CACHE_S:
        return {**good, "source": "cache"}
    blocked = float(cache.get("blockedUntil") or 0)
    why = cache.get("why") or ""
    if now >= blocked and _lock(lock_p):
        try:
            cache = _read_json(cache_p)   # another process may have read while this one waited for the lock
            good, at = cache.get("answer"), float(cache.get("at") or 0)
            if good and now - at < CACHE_S:
                return {**good, "source": "cache"}
            try:
                got = claude_usage(creds_path, fetch)
                _write_json(cache_p, {"answer": got, "at": now, "blockedUntil": 0, "why": ""})
                return {**got, "source": "live"}
            except UsageError as e:
                wait = max(e.retry_after, BACKOFF_429_S) if e.code == 429 else BACKOFF_DOWN_S
                why = str(e)
                _write_json(cache_p, {**cache, "blockedUntil": now + wait, "why": why})
                _log_error(data, e, wait)
        finally:
            try:
                lock_p.unlink()
            except OSError:
                pass
    elif now < blocked:
        why = f"{why}; the next try is at {_iso_epoch(blocked)}"
    runs = stream_windows(data / "runs", now)
    if runs and (not good or runs["checkedAt"] and (not good.get("checkedAt") or runs["checkedAt"] > good["checkedAt"])):
        return {**runs, "note": why or "the usage address is being read by another process"}
    if good:
        return {**good, "source": "last good", "note": why}
    raise ValueError(why or "the Claude usage can't be read now")


class UsageCheck:
    def __init__(self, counter: Counter | None, creds_path: Path):
        self.counter, self.creds_path = counter, creds_path
        self.store = None  # set by files.serve: the Report tab's rows are read from the run rows (otel.report_rows)

    def answer(self, body: dict) -> dict:
        what = body.get("what")
        if what == "claude":
            if self.creds_path is not None and not Path(self.creds_path).is_file():
                return claude_usage(self.creds_path)  # no sign-in: its plain reason
            return shared_usage(self.creds_path)
        if what == "page":
            # a dashboard tab's own reads since its last flush, by listener (web/src/pageReads.ts), the owner's
            # words, 2026-11-12: "A per-tab read capture written to the PC counter through the bridge"
            by = body.get("by") if isinstance(body.get("by"), dict) else {}
            n = 0
            for name, count in list(by.items())[:40]:
                if isinstance(count, (int, float)) and 0 < count < 1_000_000 and self.counter:
                    self.counter.add("reads", int(count), source=f"page:{str(name)[:40]}")
                    n += int(count)
            return {"ok": True, "added": n, "tab": str(body.get("tab") or "")[:16]}
        if what == "firestore":
            today = self.counter.today() if self.counter else {}
            return {"today": today, "freeTier": FREE_TIER, "checkedAt": now_iso(), "counted": self.counter is not None}
        if what == "report":  # the Report tab and the /rp code (the owner, 2026-12-23): the runs' own numbers
            if self.store is None:
                raise ValueError("this bridge has no database to report from")
            from .otel import report_rows

            return report_rows(self.store, body.get("days") or 14)
        if what == "filter":  # the list filter's rows (the owner, 2026-12-28): every row of a list, slim (filterrows.py)
            if self.store is None:
                raise ValueError("this bridge has no database to filter")
            from .filterrows import filter_rows

            return filter_rows(self.store, str(body.get("list") or ""))
        raise ValueError("ask for claude, firestore, report or filter")


def default_creds_path() -> Path:
    return Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / ".credentials.json"
