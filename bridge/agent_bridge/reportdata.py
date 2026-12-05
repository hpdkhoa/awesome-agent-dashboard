"""Report data: the time stamp, a done report, the files and exact quotes of a result, and review verdicts.

Split out of inbox.py (2026-12-05); inbox.py imports every name back, so `from .inbox import now_iso` still
works.
"""
import re
from datetime import datetime, timezone
from pathlib import Path

from .redact import mask, redact


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")



# The run report's fields (the owner's pick, 2026-11-15: "A + exact report fields"; the owner's words: "I want better
# report but not losing data"): what was built, the numbers with how each was measured, the tests with their result,
# and what is not done with its fix. The reply stays whole beside them.
REPORT_FIELDS = {"numbers": ("metric", "before", "after", "how"), "tests": ("method", "result"), "not_done": ("item", "fix")}


def clean_report(report: dict | None) -> dict:
    report = report or {}
    out: dict = {}
    built = [redact(str(x), 400) for x in report.get("built") or [] if str(x).strip()]
    if built:
        out["built"] = built[:30]
    for k, keys in REPORT_FIELDS.items():
        rows = []
        for r in report.get(k) or []:
            if not isinstance(r, dict):
                raise ValueError(f"{k}: each row is an object with " + ", ".join(keys))
            row = {key: redact(str(r.get(key) or ""), 400) for key in keys}
            if row[keys[0]].strip():
                rows.append(row)
        if rows:
            out[k] = rows[:40]
    return out


def report_text(rep: dict) -> str:
    """The report as short lines: the inbox result's text."""
    if not rep:
        return ""
    lines = [f"- Built: {b}" for b in rep.get("built", [])]
    lines += [f"- {r['metric']}: {r['before'] or '-'} -> {r['after']} ({r['how']})" for r in rep.get("numbers", [])]
    lines += [f"- Test: {r['method']}: {r['result']}" for r in rep.get("tests", [])]
    lines += [f"- Not done: {r['item']}" + (f" -> {r['fix']}" if r["fix"] else "") for r in rep.get("not_done", [])]
    return chr(10).join(lines)

def item_files(files: list[str] | None, text: str) -> list[str]:
    """Every file an inbox item names gets a preview link (the owner, 2026-11-26: "mọi file liên quan hoặc có chỉnh sửa
    thì phải được preview link ở inbox"): the files given, then each file the text names (filelinks.file_refs), once."""
    from .filelinks import file_refs
    out: list[str] = []
    for f in [*(files or []), *file_refs(text or "")]:
        if f and f not in out:
            out.append(f)
    return out


def missing_changes(files: list[str] | None, changes: list[dict] | None) -> list[str]:
    """The paths in files with no changes row: inbox_result refuses them, so every file link has its two lines."""
    have = {str(c.get("file") or "") for c in changes or [] if isinstance(c, dict)}
    return [f for f in files or [] if f not in have]


QUOTE_MAX = 6000  # characters per file's quote; a longer one is refused, never cut (a cut quote is not exact)
QUOTE_GAP = ("...", "…")  # a line holding only this splits a quote into excerpts


def norm_text(text: str) -> str:
    """Text as the quote check compares it: LF line ends, no trailing spaces on a line."""
    return re.sub(r"[ \t]+$", "", text.replace("\r\n", "\n").replace("\r", "\n"), flags=re.M)


def file_text(path: str) -> str | None:
    """A file's text for the quote check, or None when it is missing, not a file, or not text (an image, a binary)."""
    try:
        data = Path(path).read_bytes()
    except OSError:
        return None
    if b"\0" in data[:8192]:
        return None
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return None


def quote_misses(path: str, quote: str) -> str:
    """Why a quote is not exactly in its file, or "" when every excerpt of it is (the owner's pick, 2026-11-28:
    "Session quote, bridge checks"). Excerpts are split by a line holding only ... ; each must appear in the file as
    it is now, compared with LF line ends and no trailing spaces."""
    text = file_text(path)
    if text is None:
        return f"{path} is missing or not a text file, so it cannot be quoted; leave quote out for it"
    body = norm_text(text)
    parts, cur = [], []
    for line in norm_text(quote).split("\n"):
        if line.strip() in QUOTE_GAP:
            parts.append(cur)
            cur = []
        else:
            cur.append(line)
    parts.append(cur)
    for n, p in enumerate(parts):
        ex = "\n".join(p).strip("\n")
        if ex.strip() and ex not in body:
            first = next((x for x in p if x.strip()), "")[:80]
            return f"excerpt {n + 1} of the quote for {path} is not in the file as it is now (starts: {first!r})"
    return ""


def missing_quotes(changes: list[dict] | None) -> list[str]:
    """The text files in changes with no quote: inbox_result refuses them, so the card's Quote shows every text file
    it names (the owner, 2026-11-28: "quote what changed inside what file, sort by file"). Images, binaries and files
    that no longer exist need none."""
    out = []
    for c in changes or []:
        if isinstance(c, dict) and not str(c.get("quote") or "").strip():
            f = str(c.get("file") or "")
            if f and file_text(f) is not None:
                out.append(f)
    return out


def clean_changes(changes: list[dict] | None) -> list[dict]:
    """A result's per file lines: {file, changed, check}, each a short line (what changed in the file, what the owner
    checks there), and quote: the exact changed text of the file (the owner, 2026-11-28: the "quote" section "show me
    exactly the part of the work"). A row with no file, or with neither line, is refused, so the card never shows an
    empty pair; a quote not found in its file, or longer than QUOTE_MAX, is refused (never cut)."""
    out = []
    for n, c in enumerate(changes or []):
        if not isinstance(c, dict):
            raise ValueError(f"changes[{n}] must be {{file, changed, check, quote}}.")
        f, a, b = (str(c.get(k) or "").strip() for k in ("file", "changed", "check"))
        if not f or not a or not b:
            raise ValueError(f"changes[{n}] needs file, changed and check, each one short line.")
        row = {"file": redact(f, 300), "changed": redact(a, 300), "check": redact(b, 300)}
        q = str(c.get("quote") or "").strip("\n")
        if q.strip():
            if len(q) > QUOTE_MAX:
                raise ValueError(f"changes[{n}] quote has {len(q)} characters, over {QUOTE_MAX}: quote the changed "
                                 "parts only, split by a line holding only ...")
            why = quote_misses(f, q)
            if why:
                raise ValueError(f"changes[{n}]: {why}.")
            row["quote"] = redact(q, QUOTE_MAX)
        out.append(row)
    return out


# The Written section on a review card (the owner, 2026-11-29: pick "A: mục Written mở sẵn, trên cùng", note "default is
# closed"; "the result of the step still hidden and no point out to me what has written so I can look at it"): the session
# names each part it wrote (title, file, first and last line) and the bridge reads the text from the file, so the card
# always holds the writing itself. A result that changes a file of WRITTEN_KINDS and names no part of it is refused.
WRITTEN_KINDS = (".md", ".txt")
WRITTEN_MAX = 20000  # characters per result, all parts together (a card keeps 20 versions); over it is refused, never cut


def missing_written(changes: list[dict] | None, written: list[dict] | None) -> list[str]:
    """The writing files in changes with no written part. A file that no longer exists needs none."""
    have = {str(w.get("file") or "") for w in written or [] if isinstance(w, dict)}
    out = []
    for c in changes or []:
        f = str(c.get("file") or "") if isinstance(c, dict) else ""
        if f.lower().endswith(WRITTEN_KINDS) and f not in have and file_text(f) is not None:
            out.append(f)
    return out


def clean_written(written: list[dict] | None, changes: list[dict] | None = None) -> list[dict]:
    """A result's written parts: {title, file, from, to} in, {title, file, from, to, text} out; text is the file's own
    lines from..to (1 based, both included) as they are now, read here, never typed by the session. Raises ValueError."""
    files = {str(c.get("file") or "") for c in changes or [] if isinstance(c, dict)}
    out, total = [], 0
    for n, w in enumerate(written or []):
        if not isinstance(w, dict):
            raise ValueError(f"written[{n}] must be {{title, file, from, to}}.")
        title, f = (" ".join(str(w.get(k) or "").split()) for k in ("title", "file"))
        if not title or not f:
            raise ValueError(f"written[{n}] needs title (the name of the part) and file (full path).")
        if len(title) > 120:
            raise ValueError(f"written[{n}] title has {len(title)} characters, over 120.")
        if f not in files:
            raise ValueError(f"written[{n}]: {f} has no changes row.")
        a, b = w.get("from"), w.get("to")
        if type(a) is not int or type(b) is not int or not 1 <= a <= b:
            raise ValueError(f"written[{n}] needs from and to, the first and last line numbers of the part (from 1).")
        body = file_text(f)
        if body is None:
            raise ValueError(f"written[{n}]: {f} is missing or not a text file.")
        lines = norm_text(body).removesuffix("\n").split("\n")
        if b > len(lines):
            raise ValueError(f"written[{n}]: {f} has {len(lines)} lines, to is {b}.")
        text = "\n".join(lines[a - 1:b])
        if not text.strip():
            raise ValueError(f"written[{n}]: lines {a} to {b} of {f} are empty.")
        total += len(text)
        out.append({"title": redact(title, 120), "file": redact(f, 300), "from": a, "to": b, "text": mask(text)})
    if total > WRITTEN_MAX:
        raise ValueError(f"written holds {total} characters, over {WRITTEN_MAX}: post the parts over it in another "
                         "result (no step, its own title).")
    return out


# The Result report on a review card (the owner, 2026-11-28: pick "New Result field" with the "Dashboard Card / Report
# Layout": Status, Run, Time; 1 Bottom Line; 2 Deliverables & Changes Made; 3 Decisions & Assumptions Made by Agent;
# 4 Exceptions & Items for Your Review; 5 Next Scheduled Action; then "Add Failed", "Item + fix", "Layout order,
# orange", and the questions of a review listed inside it).
REPORT_STATUS = ("Completed", "Needs Your Input", "Failed")
REPORT_LISTS = ("created", "updated", "sent", "decisions")


def clean_result_report(report: dict | None) -> dict:
    """The session's part of the report, checked: status one of REPORT_STATUS; bottom_line 1 to 2 sentences; created,
    updated, sent, decisions lists of one line each (empty shows "None"); skipped [{item, fix}] (each skipped item
    carries its fix, the owner's pick "Item + fix"); next one line. Needs Approval is not written by the session: the
    card lists the questions asked on this review (inbox_ask review=<result id>). Raises ValueError."""
    if not isinstance(report, dict):
        raise ValueError("report must be {status, bottom_line, created, updated, sent, decisions, skipped, next}.")
    status = str(report.get("status") or "").strip()
    if status not in REPORT_STATUS:
        raise ValueError(f"report.status must be one of {', '.join(REPORT_STATUS)}; got {status!r}.")
    bottom = " ".join(str(report.get("bottom_line") or "").split())
    if not bottom:
        raise ValueError("report.bottom_line needs 1 to 2 plain sentences: what was done, the end result, and whether "
                         "anything needs the owner.")
    if len(re.findall(r"[.!?](\s|$)", bottom)) > 2 or len(bottom) > 400:
        raise ValueError("report.bottom_line is over 2 sentences (or 400 characters): keep it to 1 to 2.")
    out: dict = {"status": status, "bottom_line": redact(bottom, 400)}
    for k in REPORT_LISTS:
        v = report.get(k) or []
        if isinstance(v, str):
            v = [v]
        if not isinstance(v, list):
            raise ValueError(f"report.{k} must be a list of one line items.")
        out[k] = [redact(" ".join(str(x).split()), 300) for x in v if str(x).strip()]
    skipped = []
    for n, s in enumerate(report.get("skipped") or []):
        if not isinstance(s, dict):
            raise ValueError(f"report.skipped[{n}] must be {{item, fix}}.")
        item, fix = (" ".join(str(s.get(k) or "").split()) for k in ("item", "fix"))
        if not item or not fix:
            raise ValueError(f"report.skipped[{n}] needs item and fix: each skipped or flagged item carries a "
                             "suggestion or a question to solve it.")
        skipped.append({"item": redact(item, 300), "fix": redact(fix, 300)})
    out["skipped"] = skipped
    nxt = " ".join(str(report.get("next") or "").split())
    if not nxt:
        raise ValueError("report.next needs one line: what happens next automatically, or \"Task closed, no further "
                         "runs scheduled\".")
    out["next"] = redact(nxt, 300)
    return out


def review_questions(rows: list[dict], review_id: str) -> list[dict]:
    """The questions asked on a review (inbox_ask review=<result id>), from rows."""
    return [r for r in rows if r.get("kind") == "question" and r.get("reviewId") == review_id]


def review_waits(rows: list[dict], item: dict) -> bool:
    """True while a question of the item's review is still open: the answers of a review go to the session once, all
    together (the owner, 2026-11-28: "not like current 2 messages and send two times when I answered each")."""
    rid = item.get("reviewId") or (item.get("id") if item.get("kind") == "result" else "")
    if not rid or item.get("sendNow"):  # the owner's Send now on a held note (2026-11-29: "Vẫn giữ, hiện rõ là đang giữ")
        return False
    return any(q.get("status") == "open" and not q.get("withdrawn") for q in review_questions(rows, rid)
               if q.get("id") != item.get("id"))


# The owner, 2026-11-29: "I expected to only update the current review message"; "build the fix and use a parent id to
# control and resend only parent". The parent of an answer is its review (the result it was asked on, or the result
# itself); an answer's run carries parentIds, and a result posted by that run updates the parent, never a new card.
def parent_of(item: dict) -> str:
    return str(item.get("reviewId") or (item.get("id") if item.get("kind") == "result" else "") or "")


def parents_of(items: list[dict]) -> list[str]:
    return list(dict.fromkeys(p for p in map(parent_of, items) if p))


def parent_note(ids: list[str]) -> str:
    """What the session is told with the answers: which review to update."""
    if not ids:
        return ""
    if len(ids) == 1:
        return (f'Parent review: {ids[0]}. When you post the outcome, update this review with '
                f'inbox_result(edit_of="{ids[0]}", ...); never post a second one for it. new=true only for separate work.')
    return ("Parent reviews: " + ", ".join(ids) + ". When you post an outcome, update its own review with "
            "inbox_result(edit_of=<that id>, ...); never post a second one for it. new=true only for separate work.")


# The owner, 2026-11-29: "when I say ok or approved or cancel then the review is failed or done, which must not treat as
# LLM call, only need to change the status". Only the bare word counts: "ok, commit and push" is work and goes to the
# session.
SAYS_DONE = re.compile(r"^\s*(ok(ay)?|approved?)[\s.!]*$", re.I)
SAYS_FAILED = re.compile(r"^\s*cancel(l?ed)?[\s.!]*$", re.I)


def review_verdict(item: dict) -> str:
    """"done" or "failed" when the owner's answer on a review is only ok / approved / cancel, else ""."""
    if item.get("kind") != "result":
        return ""
    a = item.get("answer") or {}
    choice, text = str(a.get("choice") or ""), str(a.get("text") or "").strip()
    if choice not in ("", "Approve", "Reviewed, see note"):  # the review card's own buttons (web/src/Inbox.tsx)
        return ""
    if SAYS_FAILED.match(text):
        return "failed"
    return "done" if SAYS_DONE.match(text) or (choice == "Approve" and not text) else ""


# The owner, 2026-11-29, on what a cancelled review's questions do: "Use B" (close with the review; nothing more to
# answer, no run). An answer already written on one stays on it; one already on its way to the session is left alone.
CANCELLED = "you cancelled its review"


def settle_review(store, item: dict) -> str:
    """Closes a review on the owner's bare word, status only: no message, no run; a cancel closes its questions too.
    Returns the verdict, "" when none."""
    v = review_verdict(item)
    if v:
        store.update(f"inbox/{item['id']}", {"status": "closed", "verdict": v, "deliveredAt": now_iso(),
                                             "waitReason": None, "error": None})
    if v == "failed":
        for q in review_questions(store.where("inbox", "reviewId", item["id"]), item["id"]):
            if q.get("status") in ("open", "answered"):
                store.update(f"inbox/{q['id']}", {"status": "closed", "closedWhy": CANCELLED, "waitReason": None, "error": None})
    return v
