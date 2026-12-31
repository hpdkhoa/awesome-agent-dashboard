"""The inbox: sessions post questions, suggestions and results; the owner answers on the dashboard.

Delivery (the owner's choice, 2026-11-01, "option 1"):
- `inbox_ask` waits for the answer and returns it into the live session as the tool result.
- An answer the session cannot pick up live (it has closed) is delivered by the bridge with
  `claude -p --resume <session>` (deliver.py). The bridge never resumes a session that is still open: each open
  session's inbox server writes a heartbeat to liveSessions/<session> every minute.

Kinds: question, suggestion, result, approval (a tool call in a run started from the dashboard).
Item states: open -> answered (the owner, on the page) -> delivered (live or by resume), or closed (nothing to send).

Plans (the owner's choice, 2026-11-01, "do 2"): a session opens a plan (plans/<id>) and posts its versions
(planVersions/<id>_v<n>). Each question the session asks while the plan is open joins it, in the round of the version
it was asked on (round 0: before v1), so the page shows v1, its questions and answers, v2, and so on.
Each version keeps its parent and the answers that made it (madeBy). When the owner reopens an answer on the page, the
session posts a version whose parent is the version that question was asked on: a branch. Old branches stay.

Plan from a session (the owner's words, 2026-11-03, cc/dashboard/SESSION_PLAN.md): a plan made from a session's real
record has six parts, in the owner's order: goal, summary, rules, lessons (each with how it was applied), leftover and
steps. Two kinds of version (the owner's words: "The version I mention in this request is the plan version, the
previous 2026-11-01 version will be the step version, which in each step I can see the last reply like a normal
message"):
- plan version (planVersions): only when the plan's data changes, never when a step moves;
- step version (planSteps): each report on a step (step_update), its state and its reply; no plan version.
- result (planResults, results.py): one per run of a step; planSteps shows the chosen one.
A message on the plan has a kind: qa, goal, step, rule, lesson or action. A Q&A or an Action run never changes the plan:
plan_version is refused in it until the owner confirms a switch to another kind (plan_switch). An Action run does the
work asked (step i11).
Every option of a question in a plan carries an example (the owner's words: "every choose will have an example"): a
picture pair, a code diff with a benchmark, or a draft. A plan question without one is refused.
"""


import json
import os
import re
import threading
import time
import uuid
from pathlib import Path
from datetime import datetime, timedelta, timezone

from .aggregate import work_type_of
from .boardrules import check_board
from . import ledger, orders, pendingfiles
from .redact import mask, redact
from .restate import clean_restate
from .filelinks import refuse_dead_links
from .planfrom import check_parts

BEAT_SECONDS = 60
LIVE_SECONDS = 180  # a session whose heartbeat is older than this is treated as closed
POLL_SECONDS = 5
# how long one archiver_wait call blocks before it returns "nothing": measured 2026-11-07 on CLI 2.1.316, a tool call
# held 30, 330, 660 and 1260 s with no timeout; 1200 s stays under the longest measured. An ask returns at once anyway.
ARCHIVER_WAIT = 1200
MAX_WAIT_MINUTES = 25  # under Claude Code's 30-minute idle limit for a local MCP server
PUSH_TITLE = {"question": "Question", "suggestion": "Suggestion", "result": "Result to review"}
PARTS = ("goal", "summary", "rules", "lessons", "leftover", "steps")
KINDS = {"qa": "Q&A", "goal": "Shift goal", "step": "Add step", "rule": "Change rule", "lesson": "Audit lesson",
         "action": "Action"}
NO_PLAN_CHANGE = ("qa", "action")  # kinds that never post a plan version without a confirmed switch
STEP_STATES = ("next", "now", "done", "failed")
# The plan's phases (the owner's words, 2026-11-04: "In my mind having these phases: 1. Explore 2. Build 3. Verify
# 4. Remove 5. Optimize. Then in any phase can rollback to previous phases at any step"; "Every plan starts in Explore";
# "I will be the one who trigger the move in every phase, I give order and decisions, you note it down as a plain
# version to change the phase, and I want the version is included the phase"). 6. Done (the owner, 2026-11-20: "Done just
# a phase, I just want to categorize so keep it as separated like it is now": it never touches the Open/Closed status).
PHASES = ("explore", "build", "verify", "remove", "optimize", "done")
# The plan format number (the owner's words, 2026-11-07: "all plans will have to update to latest format when I resume
# the plan"). 0: text only. 1: the six parts. Raise it when the plan format changes; plans below it are rebuilt from
# their session when the owner resumes them (runs.py _upgrade_first).
PLAN_FORMAT = 1


def format_of(plan: dict) -> int:
    """A plan's format number; plans made before the number existed: 1 with the six parts, else 0."""
    return int(plan.get("format", 1 if plan.get("kind") == "parts" else 0))


def check_example(e) -> str | None:
    """Why an option's example is not enough, or None when it is. image: before and after files; code: a diff and at
    least one benchmark row that says whether it was measured; text: the draft."""
    if not isinstance(e, dict):
        return "no example"
    t = e.get("type")
    if t == "image":
        return None if e.get("before") and e.get("after") else "an image example needs before and after files"
    if t == "code":
        bench = e.get("bench") or []
        if not e.get("diff"):
            return "a code example needs the diff"
        if not bench or any(not isinstance(r, dict) or "measured" not in r for r in bench):
            return "a code example needs benchmark rows, each with measured true or false"
        return None
    if t == "text":
        return None if (e.get("draft") or "").strip() else "a text example needs the draft"
    if t == "visual":
        return None if clean_svg(e.get("svg")) else "a visual example needs an inline <svg> drawing"
    return "an example's type is visual, image, code or text"


# A drawn option (the owner's words, 2026-11-07: "consider anything can draw out then it is better to have the idea or
# choice draw out instead of text out"). The page shows it as an image, where no script runs; scripts, event handlers,
# foreign objects and outside links are still cut here.
def clean_svg(svg) -> str:
    s = str(svg or "").strip()
    if not s.lower().startswith("<svg") or len(s) > 30000:
        return ""
    s = re.sub(r"(?is)<(script|foreignObject)\b.*?</\1\s*>", "", s)
    s = re.sub(r"(?is)<(script|foreignObject)\b[^>]*/>", "", s)
    s = re.sub(r"(?i)\son\w+\s*=\s*(\"[^\"]*\"|'[^']*'|[^\s>]+)", "", s)
    s = re.sub(r"(?i)((?:xlink:)?href\s*=\s*[\"'])(?!#)[^\"']*", r"\1#", s)
    return s


def clean_example(e: dict) -> dict:
    out = {"type": e["type"]}
    if e.get("type") == "visual":
        out["svg"] = clean_svg(e.get("svg"))
    for k, n in (("before", 300), ("after", 300), ("diff", 12000), ("draft", 6000), ("note", 400)):
        if e.get(k):
            out[k] = redact(str(e[k]), n)
    if e.get("bench"):
        out["bench"] = [{"name": redact(str(r.get("name", "")), 120), "before": redact(str(r.get("before", "")), 60),
                         "after": redact(str(r.get("after", "")), 60), "measured": bool(r.get("measured")),
                         "source": redact(str(r.get("source", "")), 200)} for r in e["bench"][:12]]
    return out


def _lines(v) -> str:
    if isinstance(v, str):
        return v
    out = []
    for x in v or []:
        if isinstance(x, dict):
            out.append("- " + " · ".join(f"{k}: {x[k]}" for k in x if x[k] not in ("", None)))
        else:
            out.append(f"- {x}")
    return "\n".join(out)


def parts_markdown(parts: dict) -> str:
    """The six parts as one markdown text, for the list and graph views and the push."""
    names = {"goal": "1. Goal", "summary": "2. Summary", "rules": "3. Rules", "lessons": "4. Lessons",
             "leftover": "5. Leftover", "steps": "6. Steps"}
    def shown(k):  # a new step (work the record does not hold) is marked in the text, so the graph's diff shows it
        if k != "steps":
            return parts.get(k)
        return [{**{x: y for x, y in st.items() if x != "new"}, "title": ("[new] " if st.get("new") else "") + str(st.get("title", ""))}
                if isinstance(st, dict) else st for st in parts.get(k) or []]
    out = "\n\n".join(f"## {names[k]}\n\n{_lines(shown(k))}" for k in PARTS)
    out = (f"## Board\n\n{board_markdown(parts['board'])}\n\n" if parts.get("board") else "") + out
    return out + (f"\n\n## Cite\n\n{parts['cite']}" if parts.get("cite") else "")


# The harness (the owner's words, 2026-11-04: "for the harness in here I need the list as a section in the plan so I can
# review and see the diff everytime the plan change what harness will be change, and at last I'll need to approve every
# single harness item"; harness = "Both": the tools and context each step needs, and each step's check). The list rides
# on every plan version, so versions diff it; the owner's ticks live in planHarness/<plan id> (the owner's choice:
# "Small approvals record"), written by the page.
HARNESS_KINDS = ("tool", "check")


def clean_harness(items) -> list[dict]:
    out, seen = [], set()
    for i, h in enumerate(items or [], 1):
        if not isinstance(h, dict) or not str(h.get("item", "")).strip():
            continue
        hid = str(h.get("id") or f"h{i}")[:20]
        if hid in seen:
            raise ValueError(f"two harness items have the id {hid}")
        seen.add(hid)
        kind = str(h.get("kind", "check")).lower()
        out.append({"id": hid, "item": redact(str(h["item"]), 400), "kind": kind if kind in HARNESS_KINDS else "check"})
    return out[:100]


def item_hash(h: dict) -> str:
    """FNV-1a, 32 bits, over the item's kind and text: the same as the page's harness.ts itemHash."""
    x = 0x811C9DC5
    for c in f"{h.get('kind', '')}:{h.get('item', '')}":
        x = ((x ^ ord(c)) * 0x01000193) & 0xFFFFFFFF
    return f"{x:08x}"


def harness_split(harness: list[dict], ticks: dict | None) -> dict:
    """Which items go into Build (the owner's words, 2026-11-04: "unticked harness items mean not approve that item to
    go through build so Move to Build button still be able to click but the unticked item won't be used or added into
    build phase"): an item is approved when its tick is on and its hash matches the item as it is now."""
    items = (ticks or {}).get("items") or {}
    ok = [h["id"] for h in harness if (items.get(h["id"]) or {}).get("ok") and items[h["id"]].get("hash") == item_hash(h)]
    return {"approved": ok, "notApproved": [h["id"] for h in harness if h["id"] not in ok]}


PART_LIMITS = {"goal": 40000, "summary": 40000, "cite": 40000, "rule": 2000, "source": 400, "lesson": 600,
               "leftover": 600, "title": 200, "does": 3000, "check": 1000}


def fit(text: str, limit: int, where: str) -> str:
    """Secrets redacted; a text over its limit is refused with its length, never cut (no silent "…")."""
    t = redact(text, 10**9)
    if len(t) > limit:
        raise ValueError(f"{where} is {len(t)} characters, over its limit of {limit}. Nothing was saved: shorten it "
                         "or move detail into a file the plan links.")
    return t


def refuse_loss(old: dict, new: dict, order: str = "") -> None:
    """Plan-loss gate (the owner, 2026-12-03: "đảm bảo những phần khác không bị mất ... làm gate để chặn việc này"):
    a version never drops a step, or fewer rules, lessons or leftover lines, or a goal or summary its parent had,
    unless the owner ordered it (order: the owner's words; a dashboard message run gives its own text)."""
    if order.strip():
        return
    gone = []
    ids = {s.get("id") for s in new.get("steps") or []}
    gone += [f"step {s.get('id')}" for s in old.get("steps") or [] if s.get("id") not in ids]
    for k in ("rules", "lessons", "leftover"):
        if len(new.get(k) or []) < len(old.get(k) or []):
            gone.append(f"{k} {len(old.get(k) or [])} -> {len(new.get(k) or [])}")
    for k in ("goal", "summary", "cite", "board"):
        if old.get(k) and not new.get(k):
            gone.append(k)
    if gone:
        raise ValueError("Plan-loss gate: this version drops " + ", ".join(gone) + " that its parent had. Read the current "
                         "version with plan_get and send it whole, or give order= the owner's words that remove them. "
                         "Nothing was saved.")


def apply_patch(base: dict, patch: dict) -> dict:
    """The current parts with only the changed ones put in (the owner, 2026-11-25, #169: "Nâng mức + thêm patch").
    A part given whole (a string, a list) replaces that part; goal, summary and cite also take {"append": text}, added
    after a blank line. A dict for a list part changes items in place:
    steps by id ({"s3k": {"does": ...}} changes the named fields; a new id is added at the end), rules, lessons and
    leftover by index ({"27": {...}}; the next free index adds one). A dict for board replaces the named board keys.
    Nothing is ever removed by a patch: to drop an item, send that part whole."""
    import copy
    out = copy.deepcopy(base or {})
    for k, v in (patch or {}).items():
        if k not in PARTS + ("cite", "board"):
            raise ValueError(f"patch names no part {k!r}; the parts are {', '.join(PARTS + ('cite', 'board'))}")
        if k == "board" and isinstance(v, dict):
            board = dict(out.get("board") or {})
            for bk, bv in v.items():
                camel = {"what_for": "whatFor", "step_cards": "stepCards", "idea_groups": "ideaGroups"}.get(bk, bk)
                board.pop(bk, None)
                board[camel] = bv
            out["board"] = board
        elif k in ("goal", "summary", "cite") and isinstance(v, dict):
            if set(v) != {"append"}:
                raise ValueError(f'patch {k} takes a whole text or {{"append": text}}')
            out[k] = (str(out.get(k) or "").rstrip("\n") + "\n\n" + str(v["append"]).strip("\n")).strip("\n")
        elif k == "steps" and isinstance(v, dict):
            steps = list(out.get("steps") or [])
            for sid, fields in v.items():
                if not isinstance(fields, dict):
                    raise ValueError(f"patch steps.{sid} must be the fields to change")
                at = next((i for i, st in enumerate(steps) if st.get("id") == sid), None)
                if at is None:
                    steps.append({"id": sid, **fields})
                else:
                    steps[at] = {**steps[at], **fields}
            out["steps"] = steps
        elif k in ("rules", "lessons", "leftover") and isinstance(v, dict):
            items = list(out.get(k) or [])
            for idx, item in sorted(v.items(), key=lambda kv: int(kv[0])):
                i = int(idx)
                if i == len(items):
                    items.append(item)
                elif 0 <= i < len(items):
                    items[i] = {**items[i], **item} if isinstance(item, dict) and isinstance(items[i], dict) else item
                else:
                    raise ValueError(f"patch {k}.{idx}: the plan has {len(items)} {k}; use 0 to {len(items)}")
            out[k] = items
        else:
            out[k] = v
    return out


def clean_parts(parts: dict) -> dict:
    """The six parts, each kept; steps get ids. Raises ValueError when one is missing."""
    missing = [k for k in PARTS if k not in (parts or {})]
    if missing:
        raise ValueError("a plan needs all six parts; missing: " + ", ".join(missing))
    # a part's text is never cut on save (the owner, 2026-11-25, plan 41e0e5f2 #169: "Nâng mức + thêm patch"): rules were
    # saved cut at 400 characters with "…" and the lost words came back on every version; over a limit is now refused
    out = {k: fit(_lines(parts[k]), PART_LIMITS[k], k) for k in ("goal", "summary")}
    # the cite (the owner's words, 2026-11-05: "move what the plan read (current inside the goal section) out into the
    # cite section like generated section"): the owner's quotes the plan reads; part 1 says what the plan is for
    if str(parts.get("cite") or "").strip():
        out["cite"] = fit(_lines(parts["cite"]), PART_LIMITS["cite"], "cite")
    out["rules"] = [{"rule": fit(str(r.get("rule", "")), PART_LIMITS["rule"], f"rules[{i}].rule"),
                     "source": fit(str(r.get("source", "")), PART_LIMITS["source"], f"rules[{i}].source")}
                    for i, r in enumerate(parts["rules"] or []) if isinstance(r, dict)]
    out["lessons"] = [{"lesson": fit(str(r.get("lesson", "")), PART_LIMITS["lesson"], f"lessons[{i}].lesson"),
                       "taughtBy": fit(str(r.get("taught_by", r.get("taughtBy", ""))), PART_LIMITS["lesson"], f"lessons[{i}].taught_by"),
                       "appliedIn": fit(str(r.get("applied_in", r.get("appliedIn", ""))), PART_LIMITS["lesson"], f"lessons[{i}].applied_in")}
                      for i, r in enumerate(parts["lessons"] or []) if isinstance(r, dict)]
    out["leftover"] = [fit(str(x), PART_LIMITS["leftover"], f"leftover[{i}]") for i, x in enumerate(parts["leftover"] or [])]
    out["steps"] = [{"id": str(st.get("id") or f"s{i}")[:20],
                     "title": fit(str(st.get("title", "")), PART_LIMITS["title"], f"step {st.get('id') or i} title"),
                     "does": fit(str(st.get("does", "")), PART_LIMITS["does"], f"step {st.get('id') or i} does"),
                     "check": fit(str(st.get("check", "")), PART_LIMITS["check"], f"step {st.get('id') or i} check"),
                     **({"needs": [str(x) for x in st["needs"]]} if isinstance(st.get("needs"), list) else {}),
                     **({"new": True} if st.get("new") else {}),
                     # proposed optional (needs.py): only the owner's tick on the page makes it optional
                     **({"optional": True} if st.get("optional") is True else {})}
                    for i, st in enumerate(parts["steps"] or [], 1) if isinstance(st, dict)]
    from .needs import clean_needs
    clean_needs(out["steps"])
    if parts.get("board"):
        out["board"] = clean_board(parts["board"], [st["id"] for st in out["steps"]], out["goal"] + " " + out.get("cite", ""))
    return out


# A, the step's own version (the owner, 2026-11-25: "I want each step has a version and when any work not change the
# step then the version is kept"): v counts the changes of the step's text (title, does, check) across plan versions.
# The bridge sets it, never the session: a step whose text is the same as in the parent keeps its v and vSince (the
# plan version where that text began); a changed text gets v + 1 from this version; a new step starts at v1.
STEP_TEXT = ("title", "does", "check")


def step_text_hash(st: dict) -> str:
    return item_hash({"kind": "step", "item": "\n".join(str(st.get(k) or "") for k in STEP_TEXT)})


def number_steps(steps: list[dict], parent_steps: list[dict] | None, n: int) -> list[dict]:
    """Each step with its v and vSince, read against the parent version's steps."""
    old = {s.get("id"): s for s in parent_steps or []}
    for st in steps:
        p = old.get(st["id"])
        if p is None:
            st.update(v=1, vSince=n)
        elif step_text_hash(p) == step_text_hash(st):
            st["v"] = int(p.get("v") or 1)
            if p.get("vSince"):
                st["vSince"] = int(p["vSince"])
        else:
            st.update(v=int(p.get("v") or 1) + 1, vSince=n)
    return steps


def step_v(store, plan: dict, sid: str) -> int:
    """The step's v in the plan's current version (1 for a version made before A)."""
    v = store.get(f"planVersions/{plan['id']}_v{plan.get('current', 0)}") or {}
    st = next((s for s in (v.get("parts") or {}).get("steps") or [] if s.get("id") == sid), {})
    return int(st.get("v") or 1)


# The plan's board (the owner's words, 2026-11-16: "Make this report become the main look where I can see what this
# plan used for (the meaning), the idea, what is the progress (means what is currently build and progress compare with
# the final product of the plan). Not redunant what I can look at the steps section"; pick "Product board, new
# fields"): what the plan is for in one line, the idea in a few lines, and the final product as features, each naming
# the steps that build it. The page colors each feature from its steps' states, so the board never goes stale.
BOARD_SHAPE = ('{"what_for": one line, "idea": [short lines], "product": [{"feature": short name, '
               '"steps": [the step ids that build it]}], "materials": [{"name", "path" (a full path; none for a material '
               'given as text), "kind": "story" | "material" | "file", "note"}] (optional), "step_cards": [{"step": step id, "for": what the '
               'step is for (its benefit), "how": how it does it, "done": what was done, in words, "missed": what was missed, in words, '
               '"src": [source ids]}] (one per step; missed falls back to the open items of the step report), '
               '"glossary": [{"group", "term", "means"}] (every term the plan uses or makes, in this plan\'s meaning)}')

# Materials on the board (the owner's words, 2026-11-17: "Add material section in report board, in this section only
# keep the latest version of each file/material and stories"; pick "sửa web + bridge chọn session ghi"): the session
# lists the plan's files, materials and stories; one entry per family, the newest version kept (vN in the name).
MATERIAL_KINDS = ("story", "material", "file")
_VER = re.compile(r"[-_. ]?v(\d+)(?=\.[^.\\/]+$|$)", re.I)
_SEP = re.compile(r"[\\/]")


def material_family(m: dict) -> tuple[str, int]:
    """(the family key, the version number) of a material: its file name or name without its -vN, and N (0 when none)."""
    path = m.get("path") or ""
    base = _SEP.split(path)[-1] or m.get("name", "")
    hit = _VER.search(base)
    n = int(hit.group(1)) if hit else 0
    key = (base[:hit.start()] + base[hit.end():]) if hit else base
    folder = _SEP.split(path.lower())[:-1]
    folder = "/".join(folder)
    return folder + "|" + key.lower().strip(), n


def clean_materials(items) -> list[dict]:
    """The board's materials, cleaned: a name, a kind, an optional path and note; for each family only the newest
    version stays (the higher vN; the same N: the later entry)."""
    keep: dict[str, tuple[int, int, dict]] = {}
    for i, m in enumerate(items or []):
        if not isinstance(m, dict):
            continue
        path = str(m.get("path") or "").strip().strip("`")
        name = redact(str(m.get("name") or "").strip() or _SEP.split(path)[-1], 160)
        if not name:
            continue
        kind = str(m.get("kind") or "file").strip().lower()
        out = {"name": name, "kind": kind if kind in MATERIAL_KINDS else "file"}
        if path:
            out["path"] = redact(path, 400)
        if str(m.get("note") or "").strip():
            out["note"] = redact(str(m["note"]).strip(), 300)
        key, n = material_family(out)
        if key not in keep or (n, i) >= keep[key][:2]:
            keep[key] = (n, i, out)
    return [x[2] for x in sorted(keep.values(), key=lambda x: x[1])][:60]


# Sources on the board's lines (plan 44fc4979 s3; the owner's picks, 2026-11-19: "Source chip per line", truth "both a
# and c" = plan, KB, feedback log and project files, "Source field per line", "Red chip now, refuse after s6"): What for
# and each Idea line may come as {"text", "src": [ids]}. An id is a plan part (goal, summary, rules, lessons, leftover,
# steps), a step id (s3 or step:s3), a KB record (dec:470, att:1, les:2, rule:24, find:6) or a full file path, with
# #"quoted words" for the row that holds them (a feedback log row: the owner's pick, 2026-11-19, "Anchor by quoted
# text", since the log grows at the top and line numbers drift) or :line for one line. Each id must exist; a line with no id is kept and shows a red "no source"
# chip on the page (no refusal until s6 rolls every plan onto sources).
SRC_PARTS = ("goal", "summary", "rules", "lessons", "leftover", "steps")
SRC_RECORD = re.compile(r"^(dec|att|les|rule|find):\d+$")
STEP_ID = r"^(step:)?(s\w{0,18}|[a-z]{1,3}\d\w{0,16})$"  # web/src/SourceChip.tsx srcKind
SRC_FILE = re.compile(r"^(?P<path>[A-Za-z]:[\\/][^#]+?)(?::(?P<line>\d+)|#(?P<quote>.+))?$")


def src_quote(m) -> str:
    """The quoted words of a path#"words" id, without their quote marks."""
    return (m.group("quote") or "").strip().strip('"').strip()


def src_kind(sid: str) -> str:
    """part, step, record or file; '' for an id of no known form."""
    if sid in SRC_PARTS:
        return "part"
    if SRC_RECORD.match(sid):
        return "record"
    if SRC_FILE.match(sid):
        return "file"
    # a step id: s-ids (s3k, s101), or any plan's own form, letters then a digit (i1, t2, o3); the owner, 2026-12-03,
    # on plan 4672cf3d's i-steps: "allow and auto done the work needed"
    if re.match(STEP_ID, sid):
        return "step"
    return ""


def board_line(x) -> tuple[str, list[str]]:
    """A board line as (text, source ids): a plain string, or {"text", "src"}."""
    if isinstance(x, dict):
        text = str(x.get("text", "") or "").strip()
        src = x.get("src") or []
        src = [src] if isinstance(src, str) else src
        return text, [str(s).strip().strip("`") for s in src if str(s).strip()][:8]
    return str(x or "").strip(), []


def check_sources(ids: list[str], step_ids: list[str]) -> list[str]:
    """The ids of no known form or naming a step the plan does not have (records and files are checked by the Inbox,
    which reads the store and the disk)."""
    bad = []
    for sid in ids:
        kind = src_kind(sid)
        if not kind or (kind == "step" and sid.removeprefix("step:") not in step_ids):
            bad.append(sid)
    return bad


def clean_board(board, step_ids: list[str], goal: str = "") -> dict:
    if not isinstance(board, dict):
        raise ValueError("board is " + BOARD_SHAPE)
    what, what_src = board_line(board.get("what_for", board.get("whatFor", "")))
    what = redact(what, 300)
    ideas = [board_line(x) for x in board.get("idea") or []]
    kept = board.get("src") if isinstance(board.get("src"), dict) else {}  # a board cleaned before (a plain version)
    if kept:
        what_src = what_src or [str(s) for s in kept.get("whatFor") or []]
        old = kept.get("idea") or []
        ideas = [(t, s or ([str(x) for x in old[i]] if i < len(old) else [])) for i, (t, s) in enumerate(ideas)]
    ideas = [(redact(t, 300), s) for t, s in ideas if t][:8]
    idea = [t for t, _ in ideas]
    src = {"whatFor": what_src, "idea": [s for _, s in ideas]}
    wrong = check_sources(what_src + [x for s in src["idea"] for x in s], step_ids)
    if wrong:
        raise ValueError("board source ids not understood or naming no step of this plan: " + ", ".join(wrong) + ". Use a "
                         "part (" + ", ".join(SRC_PARTS) + "), a step id, a record id (dec:N, rule:N, find:N ...) or a full "
                         "file path (path#\"quoted words\" for a log row, path:line for one line).")
    product, bad = [], []
    for f in board.get("product") or []:
        if not isinstance(f, dict) or not str(f.get("feature", "")).strip():
            continue
        ids = [str(x) for x in f.get("steps") or []]
        bad += [x for x in ids if x not in step_ids]
        product.append({"feature": redact(str(f["feature"]).strip(), 120), "steps": ids[:20]})
    if bad:
        raise ValueError("board.product names steps the plan does not have: " + ", ".join(sorted(set(bad))))
    # the owner's words, 2026-11-16: "Don't let the dashboard out of date in any kind": every step builds a feature
    left = [x for x in step_ids if not any(x in f["steps"] for f in product)]
    if left:
        raise ValueError("board.product leaves steps out: " + ", ".join(left) + ". Put each step under the feature it "
                         "builds (or a new feature), so the board follows the plan.")
    if not what or not product:
        raise ValueError("board needs what_for and product: " + BOARD_SHAPE)
    mats = clean_materials(board.get("materials"))
    has_src = bool(src["whatFor"]) or any(src["idea"])
    groups = clean_idea_groups(board.get("idea_groups", board.get("ideaGroups")))
    cards = clean_step_cards(board.get("step_cards", board.get("stepCards")), step_ids)
    gloss = clean_glossary(board.get("glossary"))
    # s6 restate check (plan 6ac2e964): the goal said back; the bridge marks the owner's words it never covers
    rs = clean_restate(board.get("restate"), goal)
    return {"whatFor": what, "idea": idea, "product": product[:30], **({"materials": mats} if mats else {}),
            **({"src": src} if has_src else {}), **({"ideaGroups": groups} if groups else {}),
            **({"stepCards": cards} if cards else {}), **({"glossary": gloss} if gloss else {}),
            **({"restate": rs} if rs else {})}


def clean_glossary(items) -> list[dict]:
    """The plan's glossary (plan 44fc4979 s8, the owner's words 2026-11-21: "I'll need a grossary to look up for the word
    means ... all new terms or objects mentioned in this plan or created in this plan"; pick "C: Both (section + hover)"):
    [{"group", "term", "means"}] in order; the page lists it folded and shows the meaning on hover."""
    out, seen = [], set()
    for g in items or []:
        if not isinstance(g, dict):
            continue
        term = redact(str(g.get("term", "") or "").strip(), 60)
        means = redact(str(g.get("means", "") or "").strip(), 300)
        group = redact(str(g.get("group", "") or "").strip(), 40)
        if term and means and term.lower() not in seen:
            seen.add(term.lower())
            out.append({**({"group": group} if group else {}), "term": term, "means": means})
    return out[:150]


def clean_step_cards(cards, step_ids: list[str]) -> list[dict]:
    """Step cards (plan 44fc4979 s8, the owner's pick "A: step cards For / How / Result"; the owner's words 2026-11-21:
    "what the step for, how it will do, what is the result or outcome or benefit"): [{"step", "for", "how", "src"}].
    For and How are written short by the session with their sources; Result is not stored: the page reads it from the
    step's newest report, so it is never out of date."""
    out, bad = [], []
    for c in cards or []:
        if not isinstance(c, dict):
            continue
        sid = str(c.get("step", c.get("id", "")) or "").strip()
        fr = redact(str(c.get("for", "") or "").strip(), 160)
        how = redact(str(c.get("how", "") or "").strip(), 160)
        # the owner's words 2026-11-26: "add action which show what step does"; pick "A: one short line, written per step"
        action = redact(str(c.get("action", "") or "").strip(), 160)
        # the owner's words 2026-11-21: "the result must do as i read it i know what has been done and what missed"
        done = redact(str(c.get("done", "") or "").strip(), 240)
        missed = redact(str(c.get("missed", "") or "").strip(), 240)
        if not sid or not (fr or how):
            continue
        if sid not in step_ids:
            bad.append(sid); continue
        src = c.get("src") or []
        src = [src] if isinstance(src, str) else src
        src = [str(x).strip().strip("`") for x in src if str(x).strip()][:8]
        bad += check_sources(src, step_ids)
        out.append({"step": sid, "for": fr, **({"action": action} if action else {}), "how": how, **({"done": done} if done else {}), **({"missed": missed} if missed else {}),
                    **({"src": src} if src else {})})
    if bad:
        raise ValueError("board.step_cards: steps or source ids not understood: " + ", ".join(bad))
    return out[:40]


def clean_idea_groups(groups) -> list[dict]:
    """Idea sub-groups (plan 44fc4979 s7, the owner's pick "By meaning"): [{"head", "count"}] in order. Kept as sent
    (shape only); a split that breaks B2 (a group over 4, counts not adding up) is flagged by the rule check, never
    refused (the owner's pick "Save + red flag")."""
    out = []
    for g in groups or []:
        if not isinstance(g, dict):
            continue
        head = redact(str(g.get("head", g.get("heading", "")) or "").strip(), 60)
        try:
            n = int(g.get("count", 0))
        except (TypeError, ValueError):
            n = 0
        if head and n > 0:
            out.append({"head": head, "count": n})
    return out[:8]


NO_BOARD = (" This plan has no board yet: add parts.board (what_for, idea, product with step ids) in the next "
            "version, so the page shows what the plan is for and its progress against the final product.")


def board_markdown(b: dict) -> str:
    src = b.get("src") or {}
    def tag(ids):  # the sources ride in the raw text too, so a session reading the plan sees them
        return f" [src: {', '.join(ids)}]" if ids else " [src: none]" if src else ""
    ideas = src.get("idea") or []
    lines = [f"- What for: {b['whatFor']}{tag(src.get('whatFor') or [])}"]
    heads, at = {}, 0
    for g in b.get("ideaGroups") or []:
        heads[at] = g["head"]; at += g["count"]
    for i, x in enumerate(b.get("idea", [])):
        if i in heads:
            lines.append(f"- Idea group: {heads[i]}")
        lines.append(f"- Idea: {x}{tag(ideas[i] if i < len(ideas) else [])}")
    lines += [f"- Step card {c['step']}: For {c['for']} · How {c['how']}" + (f" · Done {c['done']}" if c.get("done") else "")
              + (f" · Missed {c['missed']}" if c.get("missed") else "") + tag(c.get("src") or []) for c in b.get("stepCards") or []]
    lines += [f"- Glossary: {g['term']}: {g['means']}" for g in b.get("glossary") or []]
    lines += [f"- Feature: {f['feature']} (steps {', '.join(f['steps']) or 'none'})" for f in b.get("product", [])]
    return "\n".join(lines)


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
WRITTEN_MAX = 20000  # characters per result, all parts together (earlier versions live in their own records, resultversions.py); over it is refused, never cut


# The lists a question asks the owner to approve (the owner, 2026-12-07: "sửa luôn dashboard để câu hỏi cần duyệt như
# thế này thì show cái list cho tôi duyệt trong collapsed section đi, câu hỏi không có trích dẫn list thì tôi không
# duyệt được"): the question carries the rows themselves, the page shows them in a folded section inside the question.
LISTS_MAX, LIST_ROWS, LIST_CELL, LIST_COLUMNS = 12, 400, 600, 12


def clean_lists(lists: list[dict] | None) -> list[dict]:
    """A question's lists: [{title, columns?, rows, file?}] in. rows: one string per row (a plain list), or one list
    of cells per row (a table, as many cells as columns). Out: [{title, columns, rows: [{"c": [cell, ...]}], file}]
    (a row is an object, because the store keeps no list inside a list). Raises ValueError with the reason."""
    out = []
    if lists is not None and not isinstance(lists, list):
        raise ValueError("lists must be a list of {title, columns, rows}.")
    if len(lists or []) > LISTS_MAX:
        raise ValueError(f"lists holds {len(lists)} lists, over {LISTS_MAX}.")
    for n, x in enumerate(lists or []):
        if not isinstance(x, dict):
            raise ValueError(f"lists[{n}] must be {{title, columns, rows}}.")
        title = str(x.get("title") or "").strip()
        rows = x.get("rows")
        if not title or not isinstance(rows, list) or not rows:
            raise ValueError(f"lists[{n}] needs title (what the list is) and rows (the list itself, not a pointer to it).")
        if len(rows) > LIST_ROWS:
            raise ValueError(f"lists[{n}] has {len(rows)} rows, over {LIST_ROWS}: split it into lists by group.")
        columns = [redact(str(c), 80) for c in x.get("columns") or []]
        if len(columns) > LIST_COLUMNS:
            raise ValueError(f"lists[{n}] has {len(columns)} columns, over {LIST_COLUMNS}.")
        clean = []
        for k, r in enumerate(rows):
            cells = r if isinstance(r, list) else [r]
            if columns and len(cells) != len(columns):
                raise ValueError(f"lists[{n}] row {k + 1} has {len(cells)} cells, the list has {len(columns)} columns.")
            if not any(str(c).strip() for c in cells):
                raise ValueError(f"lists[{n}] row {k + 1} is empty.")
            clean.append({"c": [redact(str(c), LIST_CELL) for c in cells]})
        out.append({"title": redact(title, 160), "columns": columns, "rows": clean,
                    **({"file": redact(str(x["file"]), 300)} if x.get("file") else {})})
    return out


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


# The owner, 2026-12-13: "how to close the inbox message with its questions for later phases it can show back to me when
# I continue working on the plan?"; "Yes build it"; "close the inbox message and the question along with it will be on
# hold". The page's Hold button closes the message and sets its open questions to "held" with the phase they wait for
# (data.ts holdQuestions); held is not waiting, so nothing is delivered and no session re-asks it. When the owner moves
# the plan to that phase, the bridge opens them again (release_held, called from plan_version's phase move).
HELD = "held"
# The owner, 2026-12-15: "the inbox need a status change as temp, so the inbox message still there and no count for
# them, the purpose is I want to keep the inbox message for later process". The page sets "temp" (data.ts setTemp):
# not waiting, so nothing is delivered; a waiting session stops; a re-ask is refused; Bring back opens it again.
TEMP = "temp"


def release_held(store, plan_id: str, phase: str) -> list[str]:
    """Opens the plan's questions held for phase again, as waiting for the owner. Returns their ids."""
    out = []
    for q in store.where("inbox", "planId", plan_id):
        if q.get("status") == HELD and (q.get("held") or {}).get("phase") == phase:
            store.update(f"inbox/{q['id']}", {"status": "open", "unheld": {**q["held"], "back": now_iso()}, "held": None})
            out.append(q["id"])
    return out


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


class Inbox:
    """Inbox operations on any store with get, update, put_many and where (Firestore, or a fake in tests)."""

    def __init__(self, store, machine: str, roots: list[tuple[str, str]], session_id: str, cwd: str, push=None):
        self.store, self.machine, self.roots = store, machine, roots
        self.session_id, self.cwd = session_id or "unknown", cwd
        # a push.Pusher: tells the owner's phone about each question, suggestion, result and plan version (the owner's
        # choice, 2026-11-01, "do #1 and #2"); approvals push from inbox_approve with the call in the body
        self.push = push
        self.next_run = None  # the claims' next run number of a step (claims.py), set by the server
        self.check_runner = None  # the Auto-tick dry run's runner; None: stepcheck.run_command (tests put a fake)
        self.last_result: dict | None = None  # the result the last step report went to (results.py)
        self.beats = 0  # the heartbeat is made once; after that it is only updated, so a deleted one stays deleted
        # the items an inbox_ask / inbox_wait of this session polls right now, written with each beat as waitingOn: the
        # bridge holds an answer back only while the session really polls (deliver.is_polling); a session that is merely
        # running (a turn, a background job keeping the process alive) gets its answers as a message after the run
        # (2026-11-22: an answer stayed "answered" for hours while the session's process stayed up without polling)
        self.waiting: dict[str, int] = {}
        # the reviews whose answers this session took live (parent_of): its next result updates them
        self.parents: list[str] = []
        # where the markers of the waiting files live (pendingfiles.py), set by the server; None: no file is written
        self.pending_dir: Path | None = None

    def open_plan(self) -> dict | None:
        """This session's plan: the newest, open or closed. Closed is only a label the owner sets on the page; it never
        stops work on the plan (the owner's words, 2026-11-09: "make the close plan is just a status, phase can be move
        back and forth by me so no blocking my action"; choice "Join the newest plan, any status"). A plan moved to the
        latest format (upgradedTo) is left out: its work goes on in the new plan."""
        if self.session_id == "unknown":
            return None
        plans = [p for p in self.store.where("plans", "sessionId", self.session_id) if not p.get("upgradedTo")]
        return max(plans, key=lambda p: p.get("createdAt", ""), default=None)

    def asking_on(self) -> tuple[dict | None, str]:
        """(the plan, the step) a question of this session is about. A Run step asks on its own step: several steps run
        at once (2026-11-30, Run selected) and the plan keeps only one activeStep, so it may name another run's step."""
        from .endguard import is_step_run
        c = self.running_command() or {}
        if is_step_run(c):
            plan = self.store.get(f"plans/{c['planId']}")
            if plan:
                return plan, str(c["stepId"])
        plan = self.open_plan()
        return plan, str((plan or {}).get("activeStep") or "")

    def plan_get(self, plan_id: str, part: str = "") -> dict:
        """G2 (the owner, 2026-11-18: "all 5 gap, fix one by one"): the plan as it is now, read from the store, so a fresh
        session (a handoff, a Together step) reads the parts instead of guessing them: the current version's six parts,
        the harness with the owner's ticks (approved: ticked and the text unchanged) and each step's last state.
        part: one part only (goal, summary, rules, lessons, leftover, steps, board, harness), to keep the reply small."""
        plan = self.store.get(f"plans/{plan_id}")
        if not plan:
            raise ValueError(f"no plan {plan_id}")
        n = plan.get("current", 0)
        v = self.store.get(f"planVersions/{plan_id}_v{n}") or {}
        from . import branches
        parts = branches.view(v.get("parts"), branches.of(self.store, plan_id, self.running_command())[1]) or {}
        ticks = (self.store.get(f"planHarness/{plan_id}") or {}).get("items") or {}
        harness = [{**h, "approved": bool((ticks.get(h["id"]) or {}).get("ok")) and ticks[h["id"]].get("hash") == item_hash(h)}
                   for h in v.get("harness") or []]
        states = {st["id"]: (self.store.get(f"planSteps/{plan_id}_{st['id']}") or {}).get("state", "next")
                  for st in parts.get("steps") or []}
        out = {"plan": plan_id, "title": plan.get("title", ""), "phase": plan.get("phase") or "explore", "version": n}
        if part:
            if part == "harness":
                return {**out, "harness": harness}
            if part not in parts:
                raise ValueError(f"no part {part}: the parts are {', '.join(parts) or 'none'}, or harness")
            return {**out, part: parts[part], **({"stepStates": states} if part == "steps" else {})}
        if not parts:
            out["text"] = v.get("text", "")
        return {**out, "parts": parts, "harness": harness, "stepStates": states}

    def refuse_not_board_only(self, plan_id: str, plan: dict, parts: dict | None, text: str, phase: str,
                              harness: list | None) -> None:
        """An Update board run (the owner's button) posts with no switch only a version whose one change is the board:
        same phase, same harness, every other part equal to the current version's. Anything else still needs plan_switch."""
        cur = self.store.get(f"planVersions/{plan_id}_v{plan.get('current', 0)}") or {}
        why = ""
        if parts is None:
            why = "it sends no parts"
        elif (phase or "").strip().lower() not in ("", plan.get("phase") or PHASES[0]):
            why = "it moves the phase"
        elif harness is not None and clean_harness(harness) != clean_harness(cur.get("harness")):
            why = "it changes the harness"
        else:
            new, old = clean_parts(parts), clean_parts(cur.get("parts") or {})
            diff = sorted(k for k in set(new) | set(old) if k != "board" and new.get(k) != old.get(k))
            if diff:
                why = "it changes " + ", ".join(diff)
        if why:
            raise ValueError(f"This is an Update board run: it posts only a board change with no switch, and {why}. "
                             "Send the current parts with only parts.board changed, or ask the owner with plan_switch. "
                             "Nothing was saved.")

    def refuse_bad_sources(self, parts: dict) -> None:
        """Each board source id points to something real (plan 44fc4979 s3): a KB record in the store, a file on this
        PC (with :line, a line it has). Nothing is saved when one does not."""
        src = ((parts or {}).get("board") or {}).get("src") or {}
        ids = list(dict.fromkeys([*(src.get("whatFor") or []), *[x for s in src.get("idea") or [] for x in s]]))
        bad = []
        for sid in ids:
            kind = src_kind(sid)
            if kind == "record" and not self.store.get(f"records/{sid}"):
                bad.append(f"{sid} (no such record)")
            elif kind == "file":
                m = SRC_FILE.match(sid)
                path, line, quote = m.group("path"), m.group("line"), src_quote(m)
                if not os.path.isfile(path):
                    bad.append(f"{sid} (no such file)")
                elif quote:
                    with open(path, encoding="utf-8", errors="replace") as fh:
                        if quote not in fh.read():
                            bad.append(f"{sid} (the file does not hold these words)")
                elif line:
                    with open(path, encoding="utf-8", errors="replace") as fh:
                        count = sum(1 for _ in fh)
                    if not 1 <= int(line) <= count:
                        bad.append(f"{sid} (the file has {count} lines)")
        if bad:
            raise ValueError("board sources that point to nothing: " + "; ".join(bad) + ". Nothing was saved.")

    def plan_start(self, title: str, text: str = "", note: str = "", parts: dict | None = None, source: str = "",
                   harness: list | None = None, project: str = "") -> str:
        """parts: the six parts of v1. source: the id of the dashboard command that read a session for this plan.
        A new plan starts in the latest format, the six parts (the owner's words, 2026-11-07: "make sure that any new
        plan will goes witb the latest version of plan"): a plan with text only is refused."""
        if (self.running_command() or {}).get("forkPlan"):
            raise ValueError("The fork is open already: post its version with plan_version. Nothing was opened.")
        if parts is None:
            raise ValueError("A new plan starts in the latest format: give the six parts (goal, summary, rules, "
                             "lessons, leftover, steps). A plan with text only is no longer opened.")
        from . import projects
        # the page's New plan picks the project (plan 54825b10 s4): the start command carries it; the session's own
        # project argument wins, a project that is gone since falls back to the default
        if not project:
            picked = str((self.running_command() or {}).get("project") or "") or projects.session_project(self.store, self.session_id)
            project = picked if picked and projects.get(self.store, picked) else ""
        if project and not projects.get(self.store, project):
            names = ", ".join(p["id"] for p in projects.all_projects(self.store)) or "none"
            raise ValueError(f"No project {project!r}; the projects are {names}. Leave it out for the default project.")
        if project:
            projects.takes_work(self.store, project)
        plan_id = uuid.uuid4().hex[:20]
        doc = {
            "id": plan_id, "title": redact(title, 200), "project": project or projects.default_project(self.store), "sessionId": self.session_id, "machine": self.machine,
            "cwd": self.cwd, "workType": work_type_of(self.cwd, self.roots), "status": "open", "current": 0,
            "createdAt": now_iso(), "updatedAt": now_iso(), "phase": PHASES[0], "format": PLAN_FORMAT,
        }
        if parts is not None:
            parts = clean_parts(parts)
            doc["kind"] = "parts"
        # every file link opens on the dashboard (filelinks.py); checked before the plan is made
        refuse_dead_links(text if text.strip() else parts_markdown(parts or {}), self.cwd, [r for _, r in self.roots])
        if source:
            c = self.store.get(f"commands/{source}") or {}
            if c.get("action") == "plan":
                doc.update(kind="parts", source={"sessionId": c.get("sourceSessionId", ""), "commandId": source,
                                                 "pagesDir": c.get("pagesDir", ""), "pages": c.get("pages") or []})
                self.store.update(f"commands/{source}", {"planId": plan_id})
        self.store.put_many({f"plans/{plan_id}": doc})
        ledger.open_for(self.store, plan_id, str((parts or {}).get("goal") or text))  # s6: the idea's fixed slots
        if parts is not None or text.strip():
            self.plan_version(plan_id, text, note, parts=parts, harness=harness)
        return plan_id

    def running_command(self) -> dict | None:
        """The dashboard run working in this session now, if any."""
        if self.session_id == "unknown":
            return None
        rows = [c for c in self.store.where("commands", "sessionId", self.session_id)
                if c.get("status") == "running" and c.get("action") in ("message", "start", "plan")]
        return max(rows, key=lambda c: c.get("startedAt", ""), default=None)

    def headline(self, now: str, next_: str = "", done: int | None = None, total: int | None = None,
                 eta_minutes: float | None = None) -> dict:
        """F2 (plan bf73af63; the source rule, rules-review.md section 15: "Update the headline at least every 5 minutes:
        what you're doing now and next. Heavy work shows a percentage plus done/total units and an ETA"): the running
        dashboard run's headline, written by its session onto its run row. The percentage comes from done/total; the
        ETA is a clock time from the minutes the session gives."""
        now = " ".join(str(now or "").split())[:200]
        if not now:
            raise ValueError("headline needs now: what you are doing now")
        if (done is None) != (total is None):
            raise ValueError("give done and total together, or neither")
        if total is not None and (total <= 0 or done < 0 or done > total):
            raise ValueError("done and total: 0 <= done <= total, total > 0")
        run = self.running_command()
        if not run:
            raise ValueError("No dashboard run is going in this session: the headline shows on a run row only.")
        at = datetime.now(timezone.utc)
        h = {"now": redact(now, 200), "next": redact(" ".join(str(next_ or "").split())[:200], 200), "at": now_iso()}
        if total is not None:
            h.update(done=int(done), total=int(total), pct=round(100 * done / total))
        if eta_minutes is not None and eta_minutes >= 0:
            h["eta"] = (at + timedelta(minutes=float(eta_minutes))).isoformat(timespec="seconds").replace("+00:00", "Z")
        self.store.update(f"commands/{run['id']}", {"headline": h})
        return {"run": run["id"], **h}

    def plan_version(self, plan_id: str, text: str, note: str = "", parent: int | None = None,
                     answers: list[str] | None = None, parts: dict | None = None, change: str = "",
                     phase: str = "", order: str = "", harness: list | None = None, patch: dict | None = None,
                     revise: dict | None = None) -> int:
        """Saves the next version of a plan and returns its number. Questions asked from now on are its round.

        parent: the version this one grows from (default: the current one; an older one makes a branch).
        answers: the inbox ids of the answers that made it (default: the answered questions asked on the parent).
        Each answer is kept as it was then, so a branch made before a reopen still shows the old answer.
        phase: a move to another phase, only on the owner's order: order is the owner's words (a dashboard message's
        own text is used when there is one). With no text and no parts, the version copies its parent's (a plain version).
        Every version carries the plan's phase. harness: the whole harness list; left out, the parent's list is kept.
        """
        plan = self.store.get(f"plans/{plan_id}")
        if not plan:
            raise ValueError(f"no plan {plan_id}")
        run = self.running_command()
        from .forks import refuse as refuse_fork
        refuse_fork(run, plan_id)
        # the owner's Update board button is the owner's order (the owner, 2026-11-21: "this workflow should be at most
        # one time accept only, I don't even want to accept it because it is my manual button press action"): its run
        # posts a board-only version with no switch; any other change in it still needs plan_switch
        if run and run.get("kind") in NO_PLAN_CHANGE and not run.get("switchedTo") and run.get("boardUpdate"):
            self.refuse_not_board_only(plan_id, plan, parts, text, phase, harness)
            change = "board"
        elif run and run.get("kind") in NO_PLAN_CHANGE and not run.get("switchedTo"):
            raise ValueError(f"This is a {KINDS[run['kind']]} message: it never changes the plan. If the plan needs a "
                             "change, ask the owner with plan_switch first.")
        if run and run.get("kind") in KINDS and not change:
            change = run.get("switchedTo") or run["kind"]
        was = plan.get("phase") or PHASES[0]
        phase = (phase or "").strip().lower() or was
        if phase not in PHASES:
            raise ValueError(f"no phase {phase!r}; the phases are {', '.join(PHASES)}")
        order = (order or (run or {}).get("ownerText") or "").strip()
        if phase != was and not order:
            raise ValueError("Only the owner moves a phase. Move it when the owner orders it, and give the owner's "
                             "words as order.")
        current = int(plan.get("current", 0))
        if phase != was and phase == "build":
            # plan 744e27b6 s6, the owner's pick "3 gates": Build stays locked until every slot is closed or waived by
            # the owner (gate 1) and the owner approved the spec line of each feature (gate 2)
            locks = ledger.build_blocks(self.store, plan_id, (self.store.get(f"planVersions/{plan_id}_v{current}") or {}).get("parts"))
            if locks:
                raise ValueError("Build is locked by the idea ledger (the owner's pick \"3 gates\"): " + "; ".join(locks)
                                 + ". Only the owner closes these, on the plan page. Nothing was saved.")
        parent = current if parent is None else parent
        if not 0 <= parent <= current:
            raise ValueError(f"plan {plan_id} has no version {parent}")
        from . import branches  # s4 (plan 765e20f1): a session reads and sends its own branch's materials
        mine, here = branches.of(self.store, plan_id, run)
        if patch:  # only the changed parts, put into the version it grows from (#169)
            if parts is not None or text.strip():
                raise ValueError("Send parts or patch, not both. Nothing was saved.")
            base = (self.store.get(f"planVersions/{plan_id}_v{parent}") or {}).get("parts")
            if not base:
                raise ValueError(f"plan {plan_id} v{parent} has no parts to patch; send the six parts. Nothing was saved.")
            parts = apply_patch(branches.view(base, here), patch)
        given = parts is not None or bool(text.strip())  # the session's own data: its file links are checked
        if parts is None and not text.strip() and phase != was:  # a plain version: the parent's data, a new phase
            base = self.store.get(f"planVersions/{plan_id}_v{parent}") or {}
            parts, text = branches.view(base.get("parts"), here), base.get("text", "")
        # plan-loss gate (the owner, 2026-12-03, plan b903c5db, after v32 kept only its harness and lost the steps, rules
        # and summary: "những phần nào làm hơn phần cũ thì vẫn phải giữ và đảm bảo những phần khác không bị mất, đồng
        # thời làm gate để chặn việc này diễn ra đi, qua nay bị xóa lỗi 2 3 lần rồi"): a version that brings no data of
        # its own (only a harness, only a note) keeps its parent's data instead of saving a blank plan
        parent_doc = (self.store.get(f"planVersions/{plan_id}_v{parent}") or {}) if current else {}
        if parts is None and not text.strip() and (parent_doc.get("parts") or parent_doc.get("text")):
            parts, text = branches.view(parent_doc.get("parts"), here), parent_doc.get("text", "")
            if not parts:
                parts = None
        if parts is not None and parent_doc.get("parts"):
            refuse_loss(parent_doc["parts"], clean_parts(parts), order)
        if harness is None:  # kept from the version it grows from, so a plain or a data version keeps the list
            harness = (self.store.get(f"planVersions/{plan_id}_v{parent}") or {}).get("harness") if current else None
        harness = clean_harness(harness)
        checks = None
        if parts is not None:
            parts = clean_parts(parts)
            refuse_fork(run, plan_id, parts, (self.store.get(f"planVersions/{plan_id}_v{parent}") or {}).get("parts"))
            self.refuse_bad_sources(parts)
            # a version never loses the board its parent had (the owner's words, 2026-11-12: "I don't want to meet
            # this kind of mistake and lost my progress")
            had = ((self.store.get(f"planVersions/{plan_id}_v{parent}") or {}).get("parts") or {}).get("board") if current else None
            if had and not parts.get("board"):
                raise ValueError("The parent version has a board (what_for, idea, product); send it again in parts.board. "
                                 "Nothing was saved.")
            # step s8: the parts of a plan read from a session are checked against its record; bad #n and quotes marked
            parts, checks = check_parts(parts, (plan.get("source") or {}).get("pagesDir", ""))
            text = text if text.strip() else parts_markdown(parts)
        if given:  # every file link opens on the dashboard (filelinks.py)
            refuse_dead_links(text, plan.get("cwd") or self.cwd, [r for _, r in self.roots])
        asked = {i["id"]: i for i in self.store.where("inbox", "planId", plan_id)}
        if answers is None:
            answers = [k for k, i in asked.items() if int(i.get("round", 0)) == parent and i.get("answer")]
        made_by = [{"id": k, "title": asked[k].get("title", ""), "choice": (asked[k].get("answer") or {}).get("choice", ""),
                    "text": (asked[k].get("answer") or {}).get("text", "")} for k in answers if k in asked]
        # a plan's numbers only grow, so a branch from an old version still gets the next number
        n = int(plan.get("last", current)) + 1
        version = {
            "id": f"{plan_id}_v{n}", "planId": plan_id, "n": n, "parent": parent, "madeBy": made_by,
            "text": redact(text, 200000), "note": redact(note, 400), "createdAt": now_iso(), "phase": phase,
        }
        if phase != was:
            version["phaseMove"] = {"from": was, "to": phase, "order": redact(order, 2000)}
            if phase == "build" and harness:
                version["phaseMove"]["harness"] = harness_split(harness, self.store.get(f"planHarness/{plan_id}"))
        if checks and checks["refs"] + checks["quotes"]:
            version["checks"] = checks
        if parts is not None:
            parent_steps = ((self.store.get(f"planVersions/{plan_id}_v{parent}") or {}).get("parts") or {}).get("steps") if current else None
            number_steps(parts.get("steps") or [], parent_steps, n)  # A: the step's own version
            version["parts"] = parts
            if revise:  # B: this version is the revise after a step's result
                was_v = {s.get("id"): int(s.get("v") or 1) for s in parent_steps or []}
                version["revise"] = {**revise, "changed": [
                    {"id": s["id"], "from": was_v.get(s["id"]), "to": s["v"]} for s in parts["steps"]
                    if s["id"] in (revise.get("ids") or []) and was_v.get(s["id"]) != s["v"]]}
                version["revise"].pop("ids", None)
            # s5: the auto rule check B1 to B10 on every version with a board; saved with a red flag, never refused
            # (the owner's pick "Save + red flag"; refusing is open: "refuse will come when I decide later")
            bc = check_board(parts.get("board"))
            if bc:
                version["boardCheck"] = bc
            if parts.get("board"):
                mats = branches.own((had or {}).get("materials"), parts["board"].get("materials"), mine, here)
                parts["board"] = {**{k: x for k, x in parts["board"].items() if k != "materials"}, **({"materials": mats} if mats else {})}
        if harness:
            version["harness"] = harness
        if change in KINDS or change == "board":
            version["change"] = {"kind": change, "message": redact((run or {}).get("ownerText") or (run or {}).get("prompt", ""), 2000)}
        self.store.put_many({f"planVersions/{plan_id}_v{n}": version})
        self.store.update(f"plans/{plan_id}", {"current": n, "last": n, "chosen": n, "updatedAt": now_iso(), "phase": phase})
        back = release_held(self.store, plan_id, phase) if phase != was else []
        if self.push is not None:
            self.push.notify(f"Plan v{n}: {plan.get('title', '')}", note or "New version.", f"/?plan={plan_id}", f"plan-{plan_id}")
            if back:
                self.push.notify(f"{len(back)} held question(s) back: {plan.get('title', '')}", f"held for {phase}",
                                 f"/?item={back[0]}", f"held-{plan_id}")
        return n

    def step_update(self, plan_id: str, step_id: str, state: str, reply: str, check_command: str = "",
                    evidence: list[str] | None = None, report: dict | None = None) -> int:
        """A step version: the step's state and the session's reply on it. Never a plan version (the owner's words:
        "not moving step"). Questions asked while a step is "now" join that step. Returns the step version number."""
        if state not in STEP_STATES:
            raise ValueError("state is one of " + ", ".join(STEP_STATES))
        from .forks import refuse as refuse_fork
        refuse_fork(self.running_command(), plan_id)
        rep = clean_report(report)
        if state == "done" and (not rep.get("numbers") or not rep.get("tests")):
            raise ValueError("A done report needs its numbers (metric, before, after, how measured) and its tests (method, "
                             "result), the owner's pick 2026-11-15 \"A + exact report fields\". Add them and report again.")
        plan = self.store.get(f"plans/{plan_id}")
        if not plan:
            raise ValueError(f"no plan {plan_id}")
        v = self.store.get(f"planVersions/{plan_id}_v{plan.get('current', 0)}") or {}
        steps = {st["id"]: st for st in (v.get("parts") or {}).get("steps") or []}
        if step_id not in steps:
            raise ValueError(f"plan v{plan.get('current', 0)} has no step {step_id}; its steps: " + ", ".join(steps))
        # F4, done needs a receipt (plan bf73af63; the owner's picks 2026-11-13 "Check or checked pictures", 2026-11-19
        # "Done waits for its receipt"): a done report needs a ticked check or attached pictures; the step then waits as
        # "checking" until the bridge's check exits 0 (stepcheck.py) or the LLM check passes the pictures (evidence.py)
        from .evidence import add_set, on_done, pictures
        from .evidence import queue as evidence_queue
        from .copies import cwd_for, in_copies
        from .stepcheck import CHECKING, auto_tick, propose, queue, run_command, ticked
        if check_command.strip():
            propose(self.store, plan_id, step_id, check_command.strip())
        if state == "done":
            # C: Auto-tick, on unless the owner turned it off; the check runs once in the plan's folder first and a
            # fail sends the done report back to the session (DryRunFailed), the owner's pick 2026-12-28
            auto_tick(self.store, plan_id, step_id, run=self.check_runner or run_command,
                      cwd=self.cwd if in_copies(self.cwd) else plan.get("cwd", ""), roots=self.roots)
        has_check = state == "done" and ticked(self.store.get(f"planChecks/{plan_id}_{step_id}"))
        pics = pictures(evidence, self.cwd if in_copies(self.cwd) else plan.get("cwd", "")) if state == "done" else []
        # C (the owner, 2026-11-25: "build a b c"): no ticked check and no picture no longer throws mid run; the step
        # waits as checking and the bridge asks the owner (stepgate.py), whose answer ticks, confirms or fails it
        gate = state == "done" and not has_check and not pics
        # B: a step ends -> its revise is due; another step does not start until it is posted (plan_revise)
        due = dict(plan.get("reviseDue") or {})
        # the owner's pick, 2026-11-30, "Block only what needs it": a step with a needs list waits only for the revise of
        # a step it needs; a step with none set waits for all, as before
        from .needs import held_by, needs_of
        late = held_by(needs_of(list(steps.values()), self.store.get(f"planPicks/{plan_id}")), step_id, due)
        if state == "now" and late:
            raise ValueError(f"Post the revise for {', '.join(late)} first (the owner, 2026-11-25: \"any work will change "
                             "the plan and show it out, so the step in future will have the flexible the adjust due to "
                             "previous step result\"): plan_revise(step_id, why, steps=None for no change, or a patch "
                             "of the later steps). Then report this step now again.")
        cited = self.check_cites(state, reply, rep)
        saved = CHECKING if state == "done" else state
        # plan 765e20f1 s1: the report goes to its own run's result; the step shows it when that result is the chosen one
        from . import results
        from .filelinks import file_refs
        sv = int(steps[step_id].get("v") or 1)
        mine = results.for_report(self.store, plan_id, step_id, state, self.machine, self.session_id, self.running_command(),
                                  self.next_run)
        rid, cwd = mine["id"], cwd_for(self.store, plan, mine["id"]) or self.cwd
        named = [os.path.normpath(f if os.path.isabs(f) else os.path.join(cwd, f))
                 for f in [*(evidence or []), *file_refs(reply + "\n" + report_text(rep))] if str(f).strip()]
        n = results.save(self.store, plan_id, step_id, rid, {
            "state": saved, "reply": redact(reply, 8000), "at": now_iso(), "stepV": sv,
            "planVersion": int(plan.get("current", 0)), **({"report": rep} if rep else {}),
            **({"receiptBy": "owner" if gate else "check" if has_check else "pictures"} if state == "done" else {})},
            [f for f in named if os.path.isfile(f)])
        shown = results.is_chosen(self.store, plan_id, step_id, rid)
        self.last_result = {**mine, "shown": shown}
        # step i8: a done report asks the bridge to run the ticked check
        if has_check:
            queue(self.store, {**plan, "id": plan_id}, step_id, "done", self.machine, rid)
            # 8. Evidence, flow 1 (the owner's pick, 2026-11-12: "Attach, else picture run")
            on_done(self.store, {**plan, "id": plan_id}, step_id, evidence or [], n, self.machine, rid)
        elif gate:
            from .stepgate import ask as gate_ask
            cmd = str((self.store.get(f"planChecks/{plan_id}_{step_id}") or {}).get("command") or "").strip()
            gate_ask(self.store, {**plan, "id": plan_id}, step_id, "tick" if cmd else "none",
                     "Pictures named in the report were not found." if evidence else "", self.machine, self.push, rid)
        elif state == "done":  # F4: no ticked check: the LLM check on the attached pictures gives the receipt
            add_set(self.store, plan_id, step_id, pics, "report", "done", step_version=n, rid=rid)
            evidence_queue(self.store, {**plan, "id": plan_id}, step_id, "check", "receipt", self.machine, rid)
        active = step_id if state == "now" else (None if plan.get("activeStep") == step_id and shown else plan.get("activeStep"))
        if state in ("done", "failed") and shown:  # a revise follows the result the step shows
            due[step_id] = {"round": n, "stepV": sv, "at": now_iso()}
        self.store.update(f"plans/{plan_id}", {"activeStep": active, "updatedAt": now_iso(), "reviseDue": due})
        if state in ("done", "failed"):
            # the report as a result to review in the inbox (the owner's choice, 2026-11-15: "v7 data + code fix"; the
            # owner's words: "the result report is not visible"); its push replaces the step's own push
            by = "your answer in the inbox" if gate else "the ticked check" if has_check else "the LLM check of the pictures"
            said = f"done, waiting for its receipt ({by})" if state == "done" else state
            many = f" · run {mine['run']}" if int(mine.get("run") or 1) > 1 else ""
            self.result(f"Step {said}: {step_id}{many} · {steps[step_id]['title']}", report_text(rep) or reply, evidence or [],
                        plan_id=plan_id, step_id=step_id, extra={"round": int(plan.get("current", 0)), "stepVersion": n, "resultId": rid},
                        report=True)
        return n

    def plan_revise(self, plan_id: str, step_id: str, why: str, steps: dict | None = None) -> str:
        """B, the revise after a step's result (the owner, 2026-11-25: "any work will change the plan and show it out, so
        the step in future will have the flexible the adjust due to previous step result"; the pick "build a b c").
        steps None or {}: no change, recorded with no plan version, so every step keeps its v (A). steps given: a patch of
        the steps after step_id ({"s4": {"does": ...}}; a new id adds a step at the end), saved as a plan version
        whose revise names the step, its round, why, and each changed step's v before and after. A revise never
        changes step_id itself or a step before it. Returns a short line for the session."""
        plan = self.store.get(f"plans/{plan_id}")
        if not plan:
            raise ValueError(f"no plan {plan_id}")
        from .forks import refuse as refuse_fork
        refuse_fork(self.running_command(), plan_id)
        why = " ".join(str(why or "").split())
        if not why:
            raise ValueError("why: what in the step's result makes the later steps stay or change, in one line")
        rec = self.store.get(f"planSteps/{plan_id}_{step_id}") or {}
        last = (rec.get("versions") or [{}])[-1]
        if last.get("state") not in ("checking", "done", "failed"):
            raise ValueError(f"{step_id} has no done or failed report yet: a revise follows a step's result")
        cur = self.store.get(f"planVersions/{plan_id}_v{plan.get('current', 0)}") or {}
        order = [s.get("id") for s in (cur.get("parts") or {}).get("steps") or []]
        if step_id not in order:
            raise ValueError(f"plan v{plan.get('current', 0)} has no step {step_id}")
        steps = {str(k): v for k, v in (steps or {}).items()}
        later = set(order[order.index(step_id) + 1:])
        bad = [k for k in steps if k in order and k not in later]
        if bad:
            raise ValueError(f"A revise changes only the steps after {step_id}; not: {', '.join(bad)}. Nothing was saved.")
        for k, f in steps.items():
            if not isinstance(f, dict) or not f or set(f) - {"title", "does", "check", "needs", "new", "optional"}:
                raise ValueError(f"steps.{k}: give the fields to change (title, does, check, needs). Nothing was saved.")
        rnd, sv = int(last.get("n") or len(rec.get("versions") or [])), int(last.get("stepV") or step_v(self.store, plan, step_id))
        info = {"after": step_id, "round": rnd, "stepV": sv, "why": redact(why, 600), "result": last.get("state")}
        n, changed = int(plan.get("current", 0)), []
        if steps:
            n = self.plan_version(plan_id, "", f"Revise after {step_id}: {why}"[:400], patch={"steps": steps},
                                  revise={**info, "ids": list(steps)})
            changed = (self.store.get(f"planVersions/{plan_id}_v{n}") or {}).get("revise", {}).get("changed") or []
        self.store.put_many({f"planRevises/{plan_id}_{step_id}_r{rnd}": {
            "id": f"{plan_id}_{step_id}_r{rnd}", "planId": plan_id, **info, "at": now_iso(),
            "change": "steps" if steps else "none", "planVersion": n, "changed": changed}})
        due = dict((self.store.get(f"plans/{plan_id}") or {}).get("reviseDue") or {})
        due.pop(step_id, None)
        self.store.update(f"plans/{plan_id}", {"reviseDue": due, "updatedAt": now_iso()})
        if not steps:
            return f"Revise after {step_id} round {rnd}: no change; every step keeps its version (plan v{n})."
        moved = ", ".join(f"{c['id']} v{c['from'] or 'new'}→v{c['to']}" for c in changed) or "no step text changed"
        return f"Revise after {step_id} round {rnd}: plan v{n}; {moved}."

    def check_cites(self, state: str, reply: str, rep: dict) -> list[str]:
        """KB first (plan bf73af63 F1, the mockup: "run must cite them"): a done or failed report of a run that was given
        records must cite every one of them (how it was used, or why it does not apply). Refused otherwise, with the ids.
        Returns the given ids (each counted as cited once on its record)."""
        if state not in ("done", "failed"):
            return []
        run = self.running_command() or {}
        given = list((run.get("kb") or {}).get("given") or [])
        if not given:
            return []
        from .records import Records

        rec = Records(self.store)
        missing = rec.check_cites(given, reply + " " + report_text(rep))
        if missing:
            raise ValueError(f"This run was given records {', '.join(given)} (KB first). Cite each in the reply: how it was "
                             f"used, or why it does not apply. Not cited: {', '.join(missing)}.")
        rec.count_cites(given)
        self.store.update(f"commands/{run['id']}", {"kb": {**run["kb"], "cited": given, "citedAt": now_iso()}})
        return given

    def ask_switch(self, to: str, change: str, why: str) -> str:
        """A Q&A or an Action run asks the owner to switch to a kind that changes the plan. Returns the question's id."""
        if to not in KINDS or to in NO_PLAN_CHANGE:
            raise ValueError("switch to one of: " + ", ".join(k for k in KINDS if k not in NO_PLAN_CHANGE))
        run = self.running_command() or {}
        opts = [{"label": f"Switch to {KINDS[to]}", "detail": "the session makes this change as a new plan version",
                 "differs": "the plan changes: a new version", "example": {"type": "text", "draft": change}},
                {"label": "Keep Q&A", "detail": "nothing changes", "differs": "the plan stays as it is",
                 "example": {"type": "text", "draft": "No change to the plan."}}]
        return self.post("question", f"Switch to {KINDS[to]}?", why, opts, 0,
                         extra={"switch": {"to": to, "commandId": run.get("id", "")}, "topic": "scope"})  # F7: a plan change is scope

    def confirm_switch(self, item_id: str) -> bool:
        """After the owner answered a switch question: unlocks plan_version for the run when the owner chose the switch."""
        item = self.store.get(f"inbox/{item_id}") or {}
        sw = item.get("switch") or {}
        ok = ((item.get("answer") or {}).get("choice") or "").startswith("Switch to")
        if ok and sw.get("commandId"):
            self.store.update(f"commands/{sw['commandId']}", {"switchedTo": sw.get("to")})
        return ok

    def post(self, kind: str, title: str, text: str, options: list[dict] | None = None,
             recommended: int | None = None, files: list[str] | None = None, extra: dict | None = None,
             full: str = "", lists: list[dict] | None = None) -> str:
        """full: the text before any cut by the caller, for the item's waiting file (pendingfiles.py). lists: the lists
        a question asks the owner to approve (clean_lists), shown folded inside the question."""
        item_id = uuid.uuid4().hex[:20]
        extra = dict(extra or {})
        shown = clean_lists(lists) if kind == "question" else []
        if shown:
            extra["lists"] = shown
            files = [*(files or []), *[x["file"] for x in shown if x.get("file")]]
        slot, own = str(extra.pop("slot", "") or "").strip(), False
        if kind == "question" and "planId" not in extra:
            plan, step = self.asking_on()
            if plan:
                own = True  # the session's own question on its plan: a question of the round
                extra.update(planId=plan["id"], round=int(plan.get("current", 0)))
                if step:
                    extra["stepId"] = step
        led = ledger.get(self.store, extra.get("planId", "")) if kind == "question" and extra.get("via") != "hook" else None
        if led:  # s6: a round asks only about open slots
            ledger.check_ask(self.store, extra["planId"], [slot], own and not extra.get("reviewId"),
                             (self.store.get(f"plans/{extra['planId']}") or {}).get("phase") or PHASES[0])
            if slot:
                extra["ledgerSlot"] = slot
        if kind == "question" and extra.get("planId"):
            bad = [f'"{o.get("label", "")}": {why}' for o in options or [] if (why := check_example(o.get("example")))]
            if not options or bad:
                raise ValueError("Every option of a plan question needs an example (the owner's rule). "
                                 + ("; ".join(bad) if bad else "Give options, each with an example."))
        # each option drawn, or at least its difference (the owner's words, 2026-11-07: "I want the question to have the
        # visualization ... or at least give me the different between each answer"); the question box has neither
        if kind == "question" and extra.get("via") != "hook" and options:
            plain = [o.get("label", "") for o in options
                     if not str(o.get("differs") or "").strip() and (o.get("example") or {}).get("type") not in ("visual", "image")]
            if plain:
                raise ValueError("Every option needs a drawing (example type visual) or a differs line: what is "
                                 "different about it, in a few words. Missing on: " + ", ".join(plain))
        opts = [{"label": redact(o.get("label", ""), 120), "detail": redact(o.get("detail", ""), 400),
                 **({"differs": redact(str(o["differs"]), 160)} if o.get("differs") else {}),
                 **({"example": clean_example(o["example"])} if o.get("example") else {})} for o in options or []]
        if recommended is not None and not 0 <= recommended < len(opts):
            recommended = None
        # F7: every inbox item is the owner's: a question carries its owner topic (scope, policy, approval, spend), a
        # question from the hook "hook", other items their kind. A coordinator question never comes here
        # (coordinator.py).
        if extra.get("route", "owner") != "owner":
            raise ValueError("Only owner items go to the owner's inbox; a coordinator question goes to the plan's session.")
        extra.update(route="owner", topic=extra.get("topic") or ("hook" if extra.get("via") == "hook" else kind))
        created = now_iso()
        item = {f"inbox/{item_id}": {
            "id": item_id,
            "kind": kind,
            "sessionId": self.session_id,
            "machine": self.machine,
            "cwd": self.cwd,
            "workType": work_type_of(self.cwd, self.roots),
            "title": redact(title, 200),
            "text": redact(text, 4000),
            "options": opts,
            "recommended": recommended,
            "files": [redact(f, 300) for f in item_files(files, text)],
            "status": "open",
            "createdAt": created,
            "answer": None,
            **extra,
        }}
        if kind == "question":  # the field lead's level: this question is the owner's to decide; event sourced (orders.py)
            orders.note(self.store, orders.FIELD, "question routing", f"Sent a question to the owner's inbox: {redact(title, 100)}",
                        f"its route is owner (topic {extra['topic']}): only the owner decides it",
                        plan=extra.get("planId", ""), step=extra.get("stepId") or "", session=self.session_id, run=item_id, machine=self.machine,
                        changes={"put": item})
        else:  # a result or an idea is not a routing decision
            self.store.put_many(item)
        if self.pending_dir is not None and kind != "result":  # a result's file: result() below, with its report
            # the whole item as a file in the project folder (the owner, 2026-12-07: "mỗi đề xuất hay điều cần được
            # duyệt thì phải có 1 thư mục với file riêng biệt"); a file that cannot be written never stops the ask
            try:
                pendingfiles.write(self.pending_dir, self.cwd, {
                    "id": item_id, "kind": kind, "title": title, "text": full or text, "options": options or [],
                    "recommended": recommended, "files": item_files(files, text), "createdAt": created,
                    "sessionId": self.session_id, "lists": shown})
            except OSError:
                pass
        if extra.get("ledgerSlot"):
            n = ledger.asked(self.store, extra["planId"], slot, item_id, extra.get("batchId") or item_id)
            self.store.update(f"inbox/{item_id}", {"ledgerRound": n})
        if extra.get("planId"):
            self.store.update(f"plans/{extra['planId']}", {"updatedAt": now_iso()})
        if self.push is not None and kind in PUSH_TITLE:
            first = next((line for line in text.splitlines() if line.strip()), "")
            body = ("Answer within 10 minutes, or the session asks there. " if extra.get("via") == "hook" else "") + first
            self.push.notify(f"{PUSH_TITLE[kind]}: {title}", body[:200] or title, f"/?item={item_id}", item_id)
        return item_id

    def current_parents(self) -> list[str]:
        """The reviews whose answers this session works on: the run's parentIds, then those taken live (parent_of)."""
        ids = dict.fromkeys([*((self.running_command() or {}).get("parentIds") or []), *self.parents])
        return [p for p in ids if (self.store.get(f"inbox/{p}") or {}).get("kind") == "result"]

    def result(self, title: str, text: str, files: list[str] | None = None, plan_id: str = "", step_id: str = "",
               edit_of: str = "", extra: dict | None = None, changes: list[dict] | None = None,
               report: bool = False, result_report: dict | None = None,
               written: list[dict] | None = None, new: bool = False) -> tuple[str, int]:
        """F12, one result per item, later ones edit it (plan bf73af63; the owner's picks 2026-11-19 "Start F12, build
        now", "Same plan step"). The item is the run of a plan step (the owner, 2026-11-30, plan 765e20f1: "One card per
        run."): a result on a step edits its own run's card (any session, so a handoff keeps one card; a run sent again
        or continued is the same run), and the step's newest card when the step has no run's result; a result with no step edits edit_of when given, else the parent review of
        the answers this session works on, else it is a new card.
        The edit keeps the earlier title, text, files, status and answer as a version, opens the card again for review
        and pushes it as edited. plan_id / step_id default to the dashboard run's step. Returns (item id, version).

        A result with no step and no edit_of, posted after the owner answered a review, updates that review (its
        parent; the owner, 2026-11-29: "use a parent id to control and resend only parent"). new: separate work, its
        own card. Several parents and none named: refused, so no wrong card is overwritten."""
        if new and (edit_of or step_id):
            raise ValueError("new=true is a separate card: leave edit_of and step out.")
        c = self.running_command() or {}
        by_parent = False
        # a named step, or a step run's own step, keeps F12's rule
        if not (new or edit_of or step_id or (c.get("stepId") and plan_id in ("", c.get("planId")))):
            parents = [p for p in self.current_parents()
                       if not plan_id or (self.store.get(f"inbox/{p}") or {}).get("planId") == plan_id]
            if len(parents) > 1:
                raise ValueError("The owner answered several reviews: name the one this updates with edit_of ("
                                 + ", ".join(parents) + "), or new=true for separate work.")
            if parents:
                edit_of, by_parent = parents[0], True
            elif c.get("answerStep") and plan_id in ("", c.get("planId")):
                # an answer on a step's plain question: that step's card is the one to update
                steps = {(self.store.get(f"inbox/{i}") or {}).get("stepId") or "" for i in c.get("inboxIds") or []}
                if steps <= {c["answerStep"]}:
                    plan_id, step_id = str(c.get("planId") or ""), str(c["answerStep"])
        if new:
            plan_id = plan_id or str(c.get("planId") or "")
        elif not by_parent and not (plan_id and step_id):  # a parent keeps its own plan and step
            plan_id = plan_id or str(c.get("planId") or "")
            step_id = step_id or (str(c.get("stepId") or "") if c.get("planId") == plan_id else "")
        if step_id and not plan_id:
            raise ValueError("step needs its plan: this session has no dashboard run on a plan step; give plan_id.")
        old, rid, run_no = None, "", 0
        if plan_id and step_id and not edit_of and not new:
            from . import results
            mine = (self.store.get(f"{results.COLL}/{extra['resultId']}") if (extra or {}).get("resultId") else None) or \
                results.current(self.store, plan_id, step_id, self.session_id, self.running_command())
            rid, run_no = str(mine.get("id") or ""), int(mine.get("run") or 0)
        if edit_of:
            old = self.store.get(f"inbox/{edit_of}")
            if not old or old.get("kind") != "result":
                raise ValueError(f"No result {edit_of} to edit.")
        elif plan_id and step_id and not new:
            same = [i for i in self.store.where("inbox", "planId", plan_id)
                    if i.get("kind") == "result" and i.get("stepId") == step_id]
            if rid:
                # outside a Run step, the card this session posted before its first report opened the result is the same work
                early = [i for i in same if not i.get("resultId") and i.get("sessionId") == self.session_id
                         and i.get("status") == "open" and not results.own_run(c, plan_id, step_id)]
                same = [i for i in same if i.get("resultId") == rid] or early
            old = max(same, key=lambda i: i.get("editedAt") or i.get("createdAt", ""), default=None)
        ex = {**(extra or {}), **({"planId": plan_id} if plan_id else {}), **({"stepId": step_id} if step_id else {}),
              **({"resultId": rid} if rid else {}), **({"run": run_no} if run_no else {})}
        # per file lines on the result card (the owner, 2026-11-27: "at least show me a short summarize what is changed
        # in the files and what need to review so I can check via the file link"; pick "A: per file lines")
        ch = clean_changes(changes)
        files = list(dict.fromkeys([*(files or []), *(c["file"] for c in ch)]))
        ex["changes"] = ch
        ex["written"] = clean_written(written, changes)
        if result_report is not None:
            # the header is the bridge's, measured from the dashboard run (Run, Time, Timestamp), never typed
            rr, run = clean_result_report(result_report), self.running_command() or {}
            at = now_iso()
            started = str(run.get("startedAt") or "")
            secs = None
            if started:
                try:
                    secs = max(0, int((datetime.fromisoformat(at) - datetime.fromisoformat(started)).total_seconds()))
                except ValueError:
                    secs = None
            ex["report"] = {**rr, "runId": str(run.get("id") or ""), "startedAt": started, "seconds": secs, "at": at}
        if files and (rid or (old or {}).get("resultId")):
            from . import results
            results.add_files(self.store, rid or old["resultId"], [f for f in files if os.path.isfile(f)])
        def to_file(item_id: str, n: int, at: str = "") -> None:
            """The result as a waiting file, whole (pendingfiles.py; the owner, 2026-12-07: "Thêm thẻ kết quả
            (inbox_result) không có file"). An edit writes it again; a file that cannot be written stops nothing."""
            if self.pending_dir is None:
                return
            item = self.store.get(f"inbox/{item_id}") or {}
            try:
                pendingfiles.write(self.pending_dir, self.cwd, {
                    "id": item_id, "kind": "result", "title": title, "text": text, "files": files or [],
                    "changes": changes if changes and ex["changes"] == ch else ex["changes"],
                    "written": ex["written"], "report": ex.get("report"), "createdAt": item.get("createdAt", ""),
                    "editedAt": at, "version": n, "sessionId": self.session_id})
            except OSError:
                pass

        if not old:
            item_id = self.post("result", title, text, files=files, extra=ex)
            to_file(item_id, 1)
            return item_id, 1
        if report and old.get("changes"):
            # a step report never wipes the work the session posted on the card (the owner, 2026-11-27: "không thấy gì
            # thay đổi với s3p cả": the done report after inbox_result replaced the samples with the report lines)
            text = f"{old.get('text') or ''}\n\nStep report:\n{text}"
            ex["changes"] = list(old.get("changes") or [])
            ex["written"] = list(old.get("written") or [])
            if old.get("report"):
                ex["report"] = old["report"]
            files = list(dict.fromkeys([*(old.get("files") or []), *files]))
        at = now_iso()
        keep = ("title", "text", "files", "changes", "written", "report", "status", "verdict", "answer", "sessionId", "deliveredAt",
                "deliveredVia")
        # each earlier version in its own records, the card keeps only the newest (resultversions.py, 2026-12-19)
        from . import resultversions
        was = resultversions.move_out(self.store, old)
        resultversions.save(self.store, old["id"], {**{k: old.get(k) for k in keep}, "at": old.get("editedAt") or old.get("createdAt"), "n": was})
        n = was + 1
        ex.pop("route", None)
        self.store.update(f"inbox/{old['id']}", {
            **ex, "title": redact(title, 200), "text": redact(text, 4000), "files": [redact(f, 300) for f in files or []],
            "status": "open", "verdict": None, "answer": None, "deliveredAt": None, "deliveredVia": None, "commandId": None, "waitReason": None,
            "sendNow": False, "error": None, "sessionId": self.session_id, "machine": self.machine, "cwd": self.cwd, "editedAt": at,
            "version": n, "versions": None})
        if plan_id:
            self.store.update(f"plans/{plan_id}", {"updatedAt": at})
        if self.push is not None:
            first = next((line for line in text.splitlines() if line.strip()), "")
            self.push.notify(f"Result edited (v{n}): {title}", first[:200] or title, f"/?item={old['id']}", old["id"])
        to_file(old["id"], n, at)
        return old["id"], n

    def withdraw(self, item_id: str, reason: str) -> str:
        """F12: a session withdraws its own moot question (the owner's words in the plan: "session withdraws a moot
        question"). Only an open question; only the session that asked it, or the session that holds its plan now
        (after a handoff). The item closes with the reason, so it leaves "waiting for you"; the old form stays.
        Returns "" when done, else why not."""
        if not reason.strip():
            return "Not withdrawn: give the reason it is moot."
        item = self.store.get(f"inbox/{item_id}")
        if not item or item.get("kind") != "question":
            return f"No question {item_id}."
        if item.get("status") not in ("open", TEMP):
            return "Not withdrawn: the owner already answered it (status " + str(item.get("status")) + ")."
        plan = self.store.get(f"plans/{item['planId']}") if item.get("planId") else None
        if self.session_id not in (item.get("sessionId"), (plan or {}).get("sessionId")):
            return "Only the session that asked, or the session holding its plan, can withdraw it."
        at = now_iso()
        self.store.update(f"inbox/{item_id}", {"status": "closed", "waitReason": None,
                                               "withdrawn": {"at": at, "reason": redact(reason, 600), "by": self.session_id}})
        return ""

    def post_batch(self, questions: list[dict], via: str = "") -> list[str]:
        """Questions asked together are one batch (the owner's words, 2026-11-07: "group the questions in the same batch,
        instead of current flow is 3 questions from the same batch/session/message became 3 items in inbox"): one inbox
        entry on the page, answered together. Each question keeps its own record, so rounds and answers stay per
        question. questions: [{"title", "text", "options", "recommended", "extra"}]."""
        plan, _ = self.asking_on()
        if plan and via != "hook" and all("planId" not in (q.get("extra") or {}) for q in questions):
            ledger.check_ask(self.store, plan["id"], [str((q.get("extra") or {}).get("slot") or "").strip() for q in questions],
                             not any((q.get("extra") or {}).get("reviewId") for q in questions), plan.get("phase") or PHASES[0])
        batch = uuid.uuid4().hex[:12]
        for q in questions:  # every list is checked before the first question is stored: a batch is whole or absent
            clean_lists(q.get("lists"))
        return [self.post("question", q.get("title") or q.get("text", "")[:80], q.get("text", ""), q.get("options"),
                          q.get("recommended"), q.get("files"), extra={**(q.get("extra") or {}), **({"via": via} if via else {}),
                                                       "batchId": batch, "batchIndex": k, "batchSize": len(questions)},
                          lists=q.get("lists"))
                for k, q in enumerate(questions)]

    def ask_back(self, item_id: str) -> dict | None:
        """The owner's newest question back on an item that the session has not replied to yet (the ping-pong)."""
        return open_ask((self.store.get(f"inbox/{item_id}") or {}).get("thread") or [])

    def reply(self, item_id: str, text: str) -> bool:
        """The session's short reply to the owner's question back; it never answers the question for the owner. Only
        its length is stored: the page reads the words from this session's log on the PC (texts.py, the owner's
        choice, 2026-11-08: "From the PC too")."""
        item = self.store.get(f"inbox/{item_id}")
        if not item:
            return False
        thread = list(item.get("thread") or []) + [{"who": "session", "kind": "reply", "chars": len(text), "at": now_iso()}]
        return self.store.update(f"inbox/{item_id}", {"thread": thread})

    def redraw(self, item_id: str, note: str, question: str | None = None, options: list[dict] | None = None,
               option: int | None = None, svg: str | None = None, recommended: int | None = None) -> str:
        """Changes one open question in place, during the ask back rounds (the owner's words, 2026-11-13: "I only as for
        1 question redraw not all questions"; "I want the ask can work on its question and images so I can alter the
        question and answer the most correct with the deepen question ask back rounds"). Only this item changes: the
        other questions of its batch and their saved answers stay. option + svg swaps one drawing; options replaces the
        whole list (same checks as inbox_ask); question replaces the text. The old form goes to revisions, the thread
        gets a session "redraw" entry (it answers the open ask back) and the item is marked redrawn. A saved answer on
        this question stays unless its picked option no longer exists. Returns "" when done, else why not."""
        item = self.store.get(f"inbox/{item_id}")
        if not item or item.get("kind") != "question":
            return f"No question {item_id}."
        if item.get("sessionId") != self.session_id:
            return "Only the session that asked can redraw its question."
        if item.get("status") not in ("open", TEMP):
            return "The question is already answered; ask a new one instead."
        opts = [dict(o) for o in item.get("options") or []]
        changed = []
        if options is not None:
            bad = [f'"{o.get("label", "")}": {why}' for o in options if item.get("planId") and (why := check_example(o.get("example")))]
            plain = [o.get("label", "") for o in options if not str(o.get("differs") or "").strip()
                     and (o.get("example") or {}).get("type") not in ("visual", "image")]
            if not options or bad or plain:
                return ("Not redrawn: " + "; ".join(bad) if bad else "Not redrawn: every option needs a drawing (example type "
                        "visual) or a differs line. Missing on: " + ", ".join(plain or ["(no options)"]))
            opts = [{"label": redact(o.get("label", ""), 120), "detail": redact(o.get("detail", ""), 400),
                     **({"differs": redact(str(o["differs"]), 160)} if o.get("differs") else {}),
                     **({"example": clean_example(o["example"])} if o.get("example") else {})} for o in options]
            changed.append("options")
        if svg is not None:
            if option is None or not 0 <= option < len(opts):
                return f"Not redrawn: option is the index (0 to {len(opts) - 1}) of the drawing to swap."
            s = clean_svg(svg)
            if not s:
                return "Not redrawn: svg must be an inline <svg> drawing (under 30000 characters)."
            ex = dict(opts[option].get("example") or {})
            opts[option]["example"] = {"type": "visual", "svg": s, **({"note": ex["note"]} if ex.get("note") else {})}
            changed.append(f"drawing ({chr(97 + option)})")
        update: dict = {}
        if question is not None and question.strip():
            update["text"] = redact(question, 4000)
            changed.append("question")
        if not changed:
            return "Not redrawn: give question, options, or option + svg."
        if recommended is not None:
            update["recommended"] = recommended if 0 <= recommended < len(opts) else None
        elif options is not None and item.get("recommended") is not None and item["recommended"] >= len(opts):
            update["recommended"] = None
        at = now_iso()
        old = {k: item.get(k) for k in ("text", "options", "recommended")}
        update.update(options=opts, redrawn=at, revisions=list(item.get("revisions") or []) + [{**old, "at": at}])
        labels = {o["label"] for o in opts}
        draft = item.get("draft") or {}
        if draft.get("choice") and not set(draft["choice"].split(", ")) <= labels:
            update["draft"] = None  # the picked option is gone: this one question is answered again
            changed.append("saved pick cleared")
        text = redact(f"Redrew {', '.join(changed)}." + (f" {note.strip()}" if note.strip() else ""), 600)
        update["thread"] = list(item.get("thread") or []) + [{"who": "session", "kind": "redraw", "text": text, "at": at}]
        self.store.update(f"inbox/{item_id}", update)
        if self.pending_dir is not None:
            try:
                pendingfiles.rewrite(self.pending_dir, item_id, {
                    **({"text": question} if "text" in update else {}), **({"options": options} if options is not None else {}),
                    **({"recommended": update["recommended"]} if "recommended" in update else {})})
            except OSError:
                pass
        return ""

    def beat(self) -> None:
        if self.session_id == "unknown" or self.beats < 0:
            return
        path = f"liveSessions/{self.session_id}"
        waiting = sorted(self.waiting)
        if self.beats == 0:
            self.store.put_many({path: {"sessionId": self.session_id, "machine": self.machine, "cwd": self.cwd,
                                        "beatAt": now_iso(), "waitingOn": waiting}})
        elif not self.store.update(path, {"beatAt": now_iso(), "waitingOn": waiting}):
            self.beats = -1  # the owner deleted it: no more beats from this session
            return
        self.beats += 1

    def set_waiting(self, item_id: str, on: bool) -> None:
        """Marks item_id as polled (on) or not, and beats at once so the bridge sees it before its next round."""
        if on:
            self.waiting[item_id] = self.waiting.get(item_id, 0) + 1
        elif self.waiting.get(item_id, 0) > 1:
            self.waiting[item_id] -= 1
        else:
            self.waiting.pop(item_id, None)
        try:
            self.beat()
        except Exception:
            pass

    def take_answer(self, item_id: str) -> str | None:
        """The owner's answer as text for the session, marking the item delivered; None while it is still open."""
        item = self.store.get(f"inbox/{item_id}")
        if not item or item.get("status") != "answered":
            return None
        if review_verdict(item):
            # the bridge settles it (deliver.py: a step's open gate question first), never a message to the session
            return None
        p = parent_of(item)
        if item.get("reviewId") and review_verdict(self.store.get(f"inbox/{p}") or {}) == "failed":
            return None  # its review is cancelled: the bridge closes the question
        if p and p not in self.parents:
            self.parents.append(p)
        try:  # the decision's pictures as they are at the answer (snapshot.py); never blocks the answer
            from .snapshot import take

            take(self.store, item)
        except OSError:
            pass
        ledger.close_from_item(self.store, item)  # s6: the answer closes its slot and becomes a KB decision
        self.store.update(f"inbox/{item_id}", {"status": "delivered", "deliveredAt": now_iso(), "deliveredVia": "live"})
        return answer_text(item, self.store)

    def other_replies(self, skip: str = "") -> list[str]:
        """Answers to this session's other items, so a live session picks them up on any inbox call."""
        out, taken = [], []
        for item in self.store.where("inbox", "sessionId", self.session_id):
            if item.get("id") != skip and item.get("status") == "answered":
                text = self.take_answer(item["id"])
                if text:
                    out.append(text)
                    taken.append(item)
        note = parent_note(parents_of(taken))
        return out + ([note] if note else [])


def approval_reply(item: dict | None, tool_input: dict) -> str:
    """The JSON a --permission-prompt-tool returns: allow with the input unchanged, or deny with the owner's note."""
    import json

    a = (item or {}).get("answer") or {}
    if a.get("choice") == "Allow":
        return json.dumps({"behavior": "allow", "updatedInput": tool_input})
    if item is None:
        return json.dumps({"behavior": "deny", "message": "No answer from the owner in time; the call was not run."})
    return json.dumps({"behavior": "deny", "message": "The owner denied this call." + (f" Note: {a['text']}" if a.get("text") else "")})


def same_title(title: str) -> str:
    """A question's title for the repeat check: lower case, words only (so "s8 check" and "S8 check?" match)."""
    return " ".join(re.findall(r"[0-9a-z]+", str(title or "").lower()))


WAITING = ("open", "answered", "delivering")  # a question the session has not got the answer of yet


def repeat_of(store, plan_id: str, titles: list[str]) -> str:
    """The refusal for a re-ask (the owner's pick, 2026-11-21, plan 44fc4979: "Refuse the re-ask"): a question with
    the same title on the same plan that is still open, or answered but not yet delivered, refuses the new ask, so
    the owner only ever sees one copy. Returns "" when none, else why."""
    if not plan_id:
        return ""
    want = [same_title(t).split() for t in titles if same_title(t)]

    def starts(a: list[str], b: list[str]) -> bool:  # "Same start too" (the owner's pick, 2026-11-21): one title's
        n = min(len(a), len(b))                        # words begin with all of the other's words
        return n > 0 and a[:n] == b[:n]

    for item in store.where("inbox", "planId", plan_id):
        if item.get("kind") != "question" or item.get("withdrawn"):
            continue
        if item.get("status") == TEMP and any(starts(same_title(item.get("title", "")).split(), w) for w in want):
            return (f'Not asked: the owner kept "{item.get("title", "")}" (id {item["id"]}) as temp, for later; the '
                    'answer comes to this plan when the owner gives it. Never ask it again.')
        if item.get("status") == HELD and any(starts(same_title(item.get("title", "")).split(), w) for w in want):
            return (f'Not asked: the owner put "{item.get("title", "")}" (id {item["id"]}) on hold until the '
                    f'{(item.get("held") or {}).get("phase", "")} phase; it comes back to the owner then. Never ask it again.')
        if item.get("status") not in WAITING:
            continue
        if any(starts(same_title(item.get("title", "")).split(), w) for w in want):
            i = item["id"]
            if item.get("status") == "open":
                return (f'Not asked: "{item.get("title", "")}" is already open on this plan (id {i}). Change it in place '
                        f'with inbox_redraw(item_id="{i}", ...) or wait with inbox_wait(item_id="{i}"); never ask it again.')
            return (f'Not asked: the owner already answered "{item.get("title", "")}" (id {i}); the answer is on its way '
                    f'to this session. Wait for it (inbox_wait(item_id="{i}")) and read it before asking again.')
    return ""


def differ_note(store, item: dict) -> str:
    """The owner's pick, 2026-11-21 ("Ask me if they differ"): when the same question (same plan, same title) was
    asked twice while the first was still waiting, and the 2 answers differ, the session asks the owner which counts."""
    if not item.get("planId") or item.get("kind") != "question":
        return ""
    now = now_iso()

    def says(x: dict) -> tuple:
        a = x.get("answer") or {}
        return (str(a.get("choice") or "").strip(), str(a.get("text") or "").strip())

    def shown(x: dict) -> str:
        c, t = says(x)
        return " / ".join(v for v in (c, t[:160]) if v) or "no choice"

    me, out = same_title(item.get("title", "")), []
    for s in store.where("inbox", "planId", item["planId"]):
        if (s.get("id") == item.get("id") or s.get("kind") != "question" or not s.get("answer")
                or same_title(s.get("title", "")) != me or s.get("status") not in (*WAITING, "delivered")):
            continue
        overlap = (s.get("createdAt", "") <= (item.get("deliveredAt") or now)
                   and item.get("createdAt", "") <= (s.get("deliveredAt") or now))
        if overlap and says(s) != says(item):
            out.append(f'"{shown(s)}" (id {s["id"]})')
    if not out:
        return ""
    return (f'This question was asked more than once and the answers differ: "{shown(item)}" (id {item.get("id")}) and '
            + ", ".join(out) + ". Ask the owner which one counts before acting on either (the owner's pick, "
            '2026-11-21: "Ask me if they differ").')


def answer_text(item: dict, store=None) -> str:
    """The answer as text for the session; with store, plus the differ note when the same question got 2 answers."""
    text = _answer_text(item)
    note = differ_note(store, item) if store is not None else ""
    return text + (" " + note if note else "")


def _answer_text(item: dict) -> str:
    a = item.get("answer") or {}
    kind = {"question": "your question", "suggestion": "your suggestion", "result": "your result"}.get(item.get("kind"), "")
    parts = [f'The owner answered {kind} "{item.get("title", "")}" on the dashboard.']
    if item.get("reopened") and item.get("planId"):
        was = (item.get("history") or [{}])[-1]
        parts = [f'The owner reopened "{item.get("title", "")}" in plan {item["planId"]} and changed the answer'
                 f' (it was: {was.get("choice") or was.get("text") or "no choice"}). Branch the plan: post a new version'
                 f' with plan_version(parent={int(item.get("round", 0))}) built on this answer.']
    if a.get("choice"):
        parts.append(f"Choice: {a['choice']}.")
    if a.get("text"):
        parts.append(f"Note: {a['text']}")
    if not a.get("choice") and not a.get("text"):
        parts.append("No note.")
    return " ".join(parts)


def open_ask(thread: list[dict]) -> dict | None:
    """The owner's newest question back in a thread with no session reply after it."""
    for e in reversed(thread):
        if e.get("who") == "session":
            return None
        if e.get("who") == "owner" and e.get("kind") == "ask":
            return e
    return None


def ask_back_text(item: dict, ask: dict) -> str:
    """The message a session gets when the owner asked back after its inbox_ask stopped waiting (the owner's choice,
    2026-11-08: "A, bridge delivers"). It is not an answer: the session replies in the thread, then waits again."""
    return (f'The owner asks back on your question "{item.get("title", "")}" (id {item.get("id", "")}) on the dashboard: '
            f'"{ask.get("text", "")}". This is not an answer. Reply in a few words with inbox_reply(item_id="{item.get("id", "")}", '
            f'text=...) (draw it with an svg when it can be drawn), or, when the owner wants the question, its options or '
            f'a drawing changed, change only this question in place with inbox_redraw(item_id="{item.get("id", "")}", ...) '
            f'(never a new batch); then call inbox_wait(item_id="{item.get("id", "")}") for the answers.')


def box_name(configured: str, environ=None, folder=None) -> str:
    """The box this inbox server stamps on its cards (the owner, 2026-12-03: "use the box chosen in setting so claude
    run in window box and local run in the model where chosen"):
    - a run the bridge started carries MACHINE_NAME in its env: the box the run was sent to (runs.Runs._run_env);
    - else the name the running bridge has now (identity.json, the current one last), not the .env as read at this
      server's start: on 2026-12-01 the .env said "linux" for some hours on the Windows box, its sessions stamped
      "linux" and no bridge delivered their 10 answers;
    - else the configured name (.env MACHINE_NAME, or the host name)."""
    env = os.environ if environ is None else environ
    if env.get("MACHINE_NAME"):
        return str(env["MACHINE_NAME"])
    try:
        from .config import data_dir
        from .identity import load_names
        names = load_names(folder if folder is not None else data_dir())
    except Exception:  # noqa: BLE001: a name that cannot be read falls back to the configured one
        names = []
    return names[-1] if names else configured


def is_polling(store, session_id: str) -> bool:
    """The session's inbox_ask or inbox_wait polls right now, so it takes its answers itself (Inbox.set_waiting). A
    beat without waitingOn comes from an inbox server older than this field: it counts as polling while live, as
    before. A live session that does not poll (a running turn, a process kept up by a background job) is not polling:
    the bridge hands its answers over as a message, which the runs path starts when the running turn ends."""
    beat = store.get(f"liveSessions/{session_id}")
    if not is_live(store, session_id):
        return False
    return "waitingOn" not in beat or bool(beat.get("waitingOn"))


def is_live(store, session_id: str) -> bool:
    beat = store.get(f"liveSessions/{session_id}")
    if not beat or not beat.get("beatAt"):
        return False
    age = datetime.now(timezone.utc) - datetime.fromisoformat(beat["beatAt"])
    return age.total_seconds() < LIVE_SECONDS


def server(slog=None):
    """The MCP server each Claude Code session starts (stdio). Registered with `claude mcp add --scope user`.
    slog: the start log (startlog.py); each step writes its line when it is reached."""
    step = slog.step if slog is not None else lambda name: None
    import asyncio

    from mcp.server.mcpserver import Context, MCPServer

    step("mcp-code")
    from .auth import Session
    from .config import Config
    from .firestore import Firestore

    cfg = Config.load()
    from .push import pusher

    from .store import open_store

    step("config")
    store = open_store(cfg)
    step("database")
    push = pusher(store, cfg.owner_email)
    inbox = Inbox(store, box_name(cfg.machine), cfg.roots, os.environ.get("CLAUDE_CODE_SESSION_ID", ""), os.getcwd(), push)
    from .config import data_dir as _data_dir

    inbox.pending_dir = _data_dir() / "pending"

    def beat_forever():
        while True:
            try:
                inbox.beat()
            except BaseException:
                pass
            time.sleep(BEAT_SECONDS)

    threading.Thread(target=beat_forever, daemon=True).start()

    mcp = MCPServer(
        "agent-inbox",
        instructions=(
            "The owner's dashboard inbox. Post a decision the owner must make with inbox_ask (give options and mark "
            "the one you recommend), a result to review with inbox_result, and an idea with inbox_suggest. For planning "
            "with rounds of questions, open a plan with plan_start, post each new version with plan_version. Only the "
            "owner closes or reopens a plan, on the page; closed is a label and never stops work on it. Every question "
            "you ask joins the round of your plan's current version. While a plan is yours, every option of every question carries an example (before and after pictures, a "
            "code diff with a benchmark, or a draft). A plan with parts makes a new version only when its data "
            "changes; report work on a step with step_update, which never makes a plan version. A plan has a phase: "
            "explore, build, verify, remove, optimize, done. Every plan starts in explore, where no step runs. Only the "
            "owner moves the phase, forward or back, with the phase buttons on the page: the bridge records that move "
            "itself as a plain version, never you. Only when the owner orders a move in a message, record it with "
            "plan_version(phase=..., order=the owner's words), a plain version. In explore, list the harness with plan_version(harness=[...]): the tools and "
            "context each step needs and each step's check; the owner approves every item on the page. While a "
            "dashboard run works, keep its headline current with headline (now, next; done/total and ETA for heavy "
            "work): at the start and at least every 5 minutes."
        ),
    )

    async def wait_for(item_id: str, minutes: float, ctx: Context) -> str:
        """Polls for item_id's answer with the session marked as polling (waitingOn) for the whole wait."""
        await asyncio.to_thread(inbox.set_waiting, item_id, True)
        try:
            return await poll_for(item_id, minutes, ctx)
        finally:
            await asyncio.to_thread(inbox.set_waiting, item_id, False)

    async def poll_for(item_id: str, minutes: float, ctx: Context) -> str:
        """Waits for the answer to item_id, or to every question of its batch. Returns early when the owner asks back."""
        minutes = max(1.0, min(minutes, MAX_WAIT_MINUTES))
        end = time.time() + minutes * 60
        step = 0
        first = await asyncio.to_thread(inbox.store.get, f"inbox/{item_id}") or {}
        ids = [item_id]
        if first.get("batchId"):
            ids = [i["id"] for i in sorted(await asyncio.to_thread(inbox.store.where, "inbox", "batchId", first["batchId"]),
                                           key=lambda i: i.get("batchIndex", 0))] or ids
        if first.get("reviewId"):
            # the questions of one review are answered and taken together, once (the owner, 2026-11-28)
            more = await asyncio.to_thread(inbox.store.where, "inbox", "reviewId", first["reviewId"])
            ids += [i["id"] for i in sorted(more, key=lambda i: (i.get("createdAt", ""), i.get("batchIndex", 0)))
                    if i["id"] not in ids and i.get("kind") == "question"]
        while time.time() < end:
            for i in ids:
                ask = await asyncio.to_thread(inbox.ask_back, i)
                if ask:
                    title = next((x.get("title", "") for x in [await asyncio.to_thread(inbox.store.get, f"inbox/{i}") or {}]), "")
                    return (f'The owner asks back on "{title}" (id {i}): "{ask.get("text", "")}". This is not an answer. '
                            f"Reply in a few words with inbox_reply(item_id=\"{i}\", text=...) (draw it with an svg when "
                            f"it can be drawn), or, when the owner wants this question, its options or a drawing "
                            f"changed, change only it in place with inbox_redraw(item_id=\"{i}\", ...) (never a new "
                            f"batch); then call inbox_wait(item_id=\"{item_id}\").")
            items = [await asyncio.to_thread(inbox.store.get, f"inbox/{i}") or {} for i in ids]
            if all(x.get("status") == "answered" or x.get("withdrawn") for x in items) and any(x.get("status") == "answered" for x in items):
                texts = [t for i in ids if (t := await asyncio.to_thread(inbox.take_answer, i))]
                if texts:
                    note = parent_note(parents_of(items))
                    extra = await asyncio.to_thread(inbox.other_replies, item_id)
                    return "\n".join([*texts, *([note] if note else []), *extra])
            if any(x.get("closedWhy") == CANCELLED for x in items):
                return "The owner cancelled the review: its questions are closed, nothing to do."
            temp = next((x for x in items if x.get("status") == TEMP), None)
            if temp:
                return (f'The owner kept "{temp.get("title", "")}" (id {temp["id"]}) as temp, for later: stop waiting, '
                        "nothing to do now; the answer comes by resume when the owner gives it.")
            held = next((x for x in items if x.get("status") == HELD), None)
            if held:
                return (f'The owner put "{held.get("title", "")}" (id {held["id"]}) and its review on hold until the '
                        f'{(held.get("held") or {}).get("phase", "")} phase: stop waiting, nothing to do now; the '
                        "question opens for the owner again when the plan moves to that phase.")
            if items[0].get("kind") == "result" and items[0].get("verdict"):
                return f"The owner closed review {item_id} as {items[0]['verdict']}: nothing to do."
            step += 1
            try:
                await ctx.report_progress(step, None, "waiting for the owner's answer")
            except Exception:
                pass
            await asyncio.sleep(POLL_SECONDS)
        return (
            f"No answer yet after {minutes:.0f} minutes. The question stays open in the inbox (id {item_id}). "
            "Call inbox_wait with this id to keep waiting, or go on with other work. If this session closes, the "
            "answer will be delivered by resuming it."
        )

    async def wait_coordinator(ids: list[str], minutes: float, ctx: Context) -> str:
        """F7: waits for the plan session's answers to coordinator questions (coordinator.py)."""
        from . import coordinator as co
        minutes = max(1.0, min(minutes, MAX_WAIT_MINUTES))
        end, step, got = time.time() + minutes * 60, 0, {}
        while time.time() < end:
            for i in ids:
                if i not in got and (t := await asyncio.to_thread(co.take, inbox.store, i)):
                    got[i] = t
            if len(got) == len(ids):
                return "\n".join(got[i] for i in ids)
            step += 1
            try:
                await ctx.report_progress(step, None, "waiting for the coordinator (the plan's session)")
            except Exception:
                pass
            await asyncio.sleep(POLL_SECONDS)
        return "\n".join([*got.values(), f"No coordinator answer yet after {minutes:.0f} minutes for "
                          + ", ".join(i for i in ids if i not in got) + ". Call inbox_wait with the id to keep waiting."])

    @mcp.tool()
    async def inbox_ask(question: str, ctx: Context, title: str = "", options: list[dict] | None = None,
                        recommended: int | None = None, context: str = "", wait_minutes: float = MAX_WAIT_MINUTES,
                        more_questions: list[dict] | None = None, route: str = "",
                        files: list[str] | None = None, review: str = "", lists: list[dict] | None = None,
                        slot: str = "") -> str:
        """Ask the owner on the dashboard and wait for the answer. Draw before you write: the owner reads pictures
        faster than words.

        lists (required when the question asks the owner to approve, keep or change a list or a table: names, numbers,
        rows of a data file, a draft table): the list itself, quoted in the question, [{"title": what the list is,
        "columns": [column names] (leave out for a plain list), "rows": [one string per row, or one list of cells per
        row], "file": full path of the file it comes from}]. The page shows each list folded inside its question, with
        its row count. A pointer to a file is not enough (the owner, 2026-12-07: "câu hỏi không có trích dẫn list thì
        tôi không duyệt được"). Up to 12 lists, 400 rows each. Each of more_questions may give its own "lists".

        options: a list of {"label": short choice, "detail": one line, "differs": what is different about this
        option, a few words on the same point for every option, "example": {...}}. Each option needs a drawing
        (example type visual) or a differs line. recommended: the index of the option you recommend. context: the
        facts the owner needs to decide. wait_minutes: up to 25; then call inbox_wait.
        more_questions: other questions asked together, each {"question", "title", "options", "recommended"}: the
        owner sees and answers them as one batch, and you get all the answers at once.
        The owner may ask back before answering: you then get their question; reply with inbox_reply, or change that
        one question in place with inbox_redraw (never a new batch), and wait again.

        example (required on every option while a plan is open), one of:
        {"type": "visual", "svg": an inline <svg> drawing of the option, small, labelled, no script};
        {"type": "image", "before": file path, "after": file path, "note": what to look at} (same view, with markers);
        {"type": "code", "diff": unified diff, "bench": [{"name", "before", "after", "measured": true|false,
         "source": the run that measured it}]} (say measured false for an estimate);
        {"type": "text", "draft": the draft text}.

        route (required, F7: ask the right party): who decides. scope, policy, approval or spend: only the owner
        decides; it goes to the owner's inbox. coordinator: GPU, host, job, CI, review, disk and agent conflicts; the
        plan's own session answers it and it never reaches the owner's inbox. Each of more_questions names its own
        route; one batch goes to one party (owner topics together, or coordinator questions together).
        files: full paths of every file the question is about or changed; each shows as a preview link (its name only)
        on the page, and every file the text names is added too. Each of more_questions may give its own "files".
        review: the id of your result (inbox_result) that these questions belong to: they are listed inside that
        review card under Needs Approval, not as their own inbox message, and all their answers (and the review's own
        note) reach you once, when the last one is answered (the owner, 2026-11-28: "the question will listed inside
        the review/report if it is belong to this review, not like current 2 messages and send two times when I
        answered each"). Ask on a review only for what that result needs; never repeat the question in its report.
        Left out after the owner answered a review: the question joins that review (its parent) by itself; after answers
        on several reviews, name the one. Left out with no parent: it joins the open card this run posted (this turn,
        or the step run's own card; the owner, 2026-12-02), several such cards: name the one. review="none": a
        separate question, its own inbox message.
        slot: on a plan with an idea ledger (the ledger tool shows it), the slot this question is about: goal,
        done_means, limits, out_of_scope, edge_cases or walls; each of more_questions gives its own "slot". A round
        asks only about open slots, one question per slot, one batch; in Explore, while a slot is open, a question
        with no slot is refused. The owner's answer closes the slot and is saved as a KB decision by the bridge.
        """
        from . import coordinator as co
        try:
            party, ids = await asyncio.to_thread(co.ask, inbox, question, title, options, recommended, context,
                                                 more_questions, route, files, review, lists, slot)
        except ValueError as e:
            return f"Not asked: {e}"
        if party == co.COORDINATOR:
            return await wait_coordinator(ids, wait_minutes, ctx)
        item_id = ids[0]
        return await wait_for(item_id, wait_minutes, ctx)

    claims_box: list = []

    def claims():
        """F8: the claims client, made on first use (the control plane: Firestore; this box's copy: the store)."""
        if not claims_box:
            from .claims import Claims
            control = Firestore(Session(cfg))
            from .config import data_dir
            from .identity import load_names

            claims_box.append(Claims(control, store, cfg.machine, former=load_names(data_dir())))
        return claims_box[0]

    inbox.next_run = lambda plan_id, step_id, least: claims().next_run(plan_id, step_id, least)

    @mcp.tool()
    async def claim(step: str = "", folder: str = "", release: bool = False) -> str:
        """Claim your run of a step of your plan, or a folder, for this box before you work on it (F8, rules-review:
        "Claim every gap you work on"). A step's claim is per run: another run of the step may go at the same time, the
        same run never on two boxes. A claim held by another box refuses you with its box, session and time: then do
        not work on it. step: a step id of this session's plan; folder: a full path. release: drop your claim. Your
        claims also go when your run ends."""
        from .claims import folder_key, holder_text, run_key
        from .results import root_run

        def my_run() -> tuple[str, str]:
            c = inbox.running_command() or {}
            ours = c.get("id") and step and c.get("stepId") == step and c.get("planId") == plan["id"]
            return (c["id"], root_run(inbox.store, c["id"])) if ours else ("", "")
        plan = await asyncio.to_thread(inbox.open_plan) if step else None
        if step and not plan:
            return "No plan in this session: claim a folder instead."
        try:
            if release:
                _, root = await asyncio.to_thread(my_run)
                key = run_key(plan["id"], step, root or inbox.session_id) if step else folder_key(folder)
                ok = await asyncio.to_thread(claims().release, key)
                return f"Released {key}." if ok else f"No claim of this box on {key}."
            run_id, root = await asyncio.to_thread(my_run)
            ok, held = await asyncio.to_thread(claims().take, "step" if step else "folder", inbox.session_id, run_id,
                                               "session", plan["id"] if plan else "", step, folder, root)
        except ValueError as e:
            return f"Not claimed: {e}"
        except SystemExit as e:  # Firestore refused: the control plane is down
            return f"Not claimed: the control plane did not answer ({str(e)[:160]})."
        return (f"Claimed {held['key']} for box {held['machine']}." if ok
                else f"Refused: {holder_text(held)}. Do not work on it.")

    @mcp.tool()
    async def live_file(file: str, add: str = "") -> str:
        """Only for a run on another box than the one that has the plan's real folders: adds lines to the end of a live
        file there (the feedback log), or, with add empty, reads it. file: its name or its full path on that box. That
        box's bridge writes it; a run on that box itself uses the file at its real path."""
        from . import livefiles

        try:
            i = await asyncio.to_thread(livefiles.ask, inbox.store, inbox.machine, inbox.cwd, file, add)
        except ValueError as e:
            return str(e)
        for _ in range(45):
            await asyncio.sleep(2)
            if (said := await asyncio.to_thread(livefiles.take, inbox.store, i)) is not None:
                return said
        return await asyncio.to_thread(livefiles.drop, inbox.store, i)

    @mcp.tool()
    async def inbox_reply(item_id: str, text: str) -> str:
        """Reply to the owner's question back on an inbox question: a few words (an svg drawing in the text is fine
        when it explains better). It never answers the question for the owner. Then call inbox_wait."""
        ok = await asyncio.to_thread(inbox.reply, item_id, text)
        return "Replied. Call inbox_wait to wait for the answer." if ok else f"No question {item_id}."

    @mcp.tool()
    async def inbox_redraw(item_id: str, note: str = "", question: str | None = None, options: list[dict] | None = None,
                           option: int | None = None, svg: str | None = None, recommended: int | None = None) -> str:
        """Change one open question in place when the owner asks back for it (a new drawing, a sharper question,
        better options). Only this question changes: the rest of its batch and the owner's saved answers stay; never
        post a new inbox_ask for this. option + svg: swap the drawing of option number option (0 = a). options: the
        whole new option list (same form and checks as inbox_ask). question: the new question text. note: a few words
        on what changed, shown in the thread. The question is marked redrawn, its old form kept. Then call inbox_wait."""
        why = await asyncio.to_thread(inbox.redraw, item_id, note, question, options, option, svg, recommended)
        return why or "Redrawn in place. Call inbox_wait to wait for the answer."

    @mcp.tool()
    async def inbox_wait(item_id: str, ctx: Context, wait_minutes: float = MAX_WAIT_MINUTES) -> str:
        """Keep waiting for the answer to an earlier inbox_ask (the owner's, or the coordinator's)."""
        if await asyncio.to_thread(inbox.store.get, f"coordinator/{item_id}"):
            return await wait_coordinator([item_id], wait_minutes, ctx)
        return await wait_for(item_id, wait_minutes, ctx)

    # Text only: Claude Code refuses a permission answer that also carries structured content ("Expected a single text
    # block param"), which the SDK adds to any tool returning str unless told not to.
    @mcp.tool(structured_output=False)
    async def inbox_approve(tool_name: str, input: dict, tool_use_id: str = "") -> str:
        """Permission prompt for runs started from the dashboard: the owner allows or denies the call in the inbox."""
        import json

        from .approvaltitle import purpose

        title = purpose(tool_name, input)  # the call's purpose, never "Allow Bash?" (the owner, 2026-12-16)
        item_id = await asyncio.to_thread(
            inbox.post, "approval", title, json.dumps(input, indent=1, ensure_ascii=False)[:3500],
            [{"label": "Allow", "detail": "run this call"}, {"label": "Deny", "detail": "the session is told it was denied"}],
            None, None, {"tool": tool_name}, json.dumps(input, indent=1, ensure_ascii=False),
        )
        what = input.get("command") or input.get("file_path") or json.dumps(input, ensure_ascii=False)
        await asyncio.to_thread(push.notify, f"Approval needed: {title}", f"{tool_name}: {str(what)[:150]}", f"/?item={item_id}", item_id)
        end = time.time() + MAX_WAIT_MINUTES * 60
        while time.time() < end:
            item = await asyncio.to_thread(inbox.store.get, f"inbox/{item_id}")
            if item and item.get("status") == "answered":
                await asyncio.to_thread(inbox.store.update, f"inbox/{item_id}",
                                        {"status": "delivered", "deliveredAt": now_iso(), "deliveredVia": "live"})
                return approval_reply(item, input)
            await asyncio.sleep(POLL_SECONDS)
        await asyncio.to_thread(inbox.store.update, f"inbox/{item_id}", {"status": "closed", "error": "No answer in time; denied."})
        return approval_reply(None, input)

    @mcp.tool()
    async def plan_start(title: str, text: str = "", note: str = "", parts: dict | None = None, source: str = "",
                         harness: list | None = None, project: str = "") -> str:
        """Open a plan on the dashboard, always in the latest format: parts is required (a plan with text only is
        refused). text: an extra markdown note for version 1, if you have one. Questions you ask with inbox_ask
        (or your question box) while the plan is open join it, in the round of its current version.

        parts: the six parts of a plan from a session, in this order: {"goal": markdown (quote the owner), "summary":
        markdown (cite log entries as #n), "rules": [{"rule", "source"}], "lessons": [{"lesson", "taught_by",
        "applied_in"}], "leftover": [text], "steps": [{"id", "title", "does", "check", "needs": the step
        ids that must be done first ([] when it can start any time; left out: every step before it), "new": true for
        work the record does not hold, "optional": true to propose the step optional (the owner ticks it on the page;
        an optional step the owner ticked holds no later step)}],
        "board": {"what_for": one line, what the plan is for, "idea": [short lines, how], "product": [{"feature": the
        final product's feature, short, "steps": [the step ids that build it]}], "materials": [{"name", "path": the
        full path (none for a material the owner gave as text), "kind": "story" (story text), "material" (the
        owner's material, references, logs) or "file" (maps, pictures, tools), "note"}]}}. The board is the plan's
        main look: the page colors each feature from its steps' states. materials: the latest version of each file,
        material and story of the plan, one entry each (the owner's words, 2026-11-17: "only keep the latest version
        of each file/material and stories"); the bridge keeps the newest vN of a family. Send it again with every
        version, updated. Sources (the owner's picks, 2026-11-19: "Source chip per line", "Source field per line"):
        what_for and each idea line may be {"text", "src": [ids]}; an id is a part (goal, summary, rules, lessons,
        leftover, steps), a step id, a KB record (dec:N, rule:N, find:N, att:N, les:N) or a full file path
        (path#"quoted words" for a feedback log row, which never drifts; path:line for one line). Each id must exist; a line with no src shows a red "no source" chip.
        idea_groups (plan 44fc4979 s7, the owner's pick "By meaning", rule B2 chunks of 4): when idea has over 4
        lines, name its sub-groups in order, [{"head": a short heading that starts with an information word,
        "count": lines in it, 1 to 4}], counts adding up to the idea lines; the page heads each group with it.
        source: the command id the dashboard gave you when it asked for a plan from a session.
        project: the project the plan belongs to (its id); left out, the default project from the dashboard's
        Settings (the owner, 2026-12-15: "plan khi tạo sẽ phải chọn project nếu không thì vào project mặc định ở
        setting")."""
        try:
            plan_id = await asyncio.to_thread(inbox.plan_start, title, text, note, parts, source, harness, project)
        except ValueError as e:
            return f"Not opened: {e}"
        plan = await asyncio.to_thread(inbox.store.get, f"plans/{plan_id}")
        return f"Opened plan {plan_id} at version {plan.get('current', 0)}." + (NO_BOARD if parts and not parts.get("board") else "")

    @mcp.tool()
    async def plan_version(note: str, text: str = "", plan_id: str = "", parent: int = -1, parts: dict | None = None,
                           phase: str = "", order: str = "", harness: list | None = None, patch: dict | None = None) -> str:
        """Post the next version of the plan (the whole text, markdown, or for a plan with parts the whole six parts).
        Only when the plan's data changes; a step moving is step_update. note: one line on what changed and which
        answers or message caused it. plan_id: this session's plan when empty. parent: the version it grows
        from; leave it out for the current one, or give an older one when the owner reopened an answer (a branch).
        phase: explore, build, verify, remove, optimize or done. Only the owner moves a phase, forward or back. A move
        from the page's phase buttons is recorded by the bridge, not here; when the owner orders a move in a message,
        call this with phase and order (the owner's words), and leave text and parts out for a plain
        version that keeps the data. harness: the whole harness list, each {"id": "h1", "item", "kind": "tool" or
        "check"}: the tools and context each step needs, and each step's check; the owner approves every item on the
        page. Left out, the list stays as it was. parts.board (see plan_start): send it with every parts version;
        a version that drops the board its parent had is refused. Before each version, read the board again against
        the goal, the steps and the step results, and adjust What for, Idea and the features (the owner's words,
        2026-11-16: "in new version you should look back and adjust the What for, Idea and 8 features ... Don't let
        the dashboard out of date in any kind").
        patch (instead of parts): only what changes, put into the current version: a whole part ("goal": "..."),
        text added to goal, summary or cite ({"goal": {"append": "..."}}),
        steps by id ({"steps": {"s3k": {"does": "..."}}}; needs: the step ids that must be done first, [] for any
        time, null for every step before it), rules, lessons or leftover by index ({"rules": {"27":
        {"rule": "..."}}}; the next index adds one), board keys ({"board": {"glossary": [...]}}). A patch never removes
        an item. No text is cut on save: a text over its limit (rule 2,000, step does 3,000, goal 40,000) is refused."""
        plan_id = plan_id or ((await asyncio.to_thread(inbox.open_plan)) or {}).get("id", "")
        if not plan_id:
            return "No plan in this session. Open one with plan_start."
        try:
            n = await asyncio.to_thread(inbox.plan_version, plan_id, text, note, None if parent < 0 else parent, None, parts,
                                      "", phase, order, harness, patch)
        except ValueError as e:
            return str(e)
        out = f"Saved version {n} of plan {plan_id}. Questions asked from now on are round {n}."
        saved = (await asyncio.to_thread(inbox.store.get, f"planVersions/{plan_id}_v{n}")) or {}
        if saved.get("parts") and not saved["parts"].get("board"):
            out += NO_BOARD
        elif saved.get("parts"):
            was = ((await asyncio.to_thread(inbox.store.get, f"planVersions/{plan_id}_v{saved.get('parent')}")) or {}).get("parts") or {}
            if was.get("board") == saved["parts"]["board"] and (was.get("goal") != saved["parts"]["goal"] or was.get("steps") != saved["parts"]["steps"]):
                out += (" The goal or the steps changed but the board did not: read What for, Idea and the features "
                        "again and post a version that adjusts them, if they no longer match.")
        split = saved.get("phaseMove", {}).get("harness")
        if split:
            out += (" Build uses only the approved harness items: " + (", ".join(split["approved"]) or "none")
                    + ". Not approved, left out of Build: " + (", ".join(split["notApproved"]) or "none") + ".")
        return out

    @mcp.tool()
    async def step_update(step_id: str, state: str, reply: str, plan_id: str = "", check_command: str = "",
                          evidence: list[str] | None = None, built: list[str] | None = None,
                          numbers: list[dict] | None = None, tests: list[dict] | None = None,
                          not_done: list[dict] | None = None) -> str:
        """Report on one step of the plan: state next, now, done or failed, and your reply (what was done, the
        numbers, what is open). A step version; never a plan version. Questions asked while a step is now join it.
        check_command: propose one PowerShell command that checks this step (run in the plan's folder, 10 min max,
        exit 0 = pass). The bridge runs it only after the owner ticks it on the page, on each done report and on the
        page's Run check; a non-zero exit after done turns the step failed.
        Done needs a receipt (F4): the step shows "checking" until the bridge settles it: the ticked check exits 0, or
        (no ticked check) the LLM check passes the pictures -> done with its receipt; a failing check or a picture
        check that says fail -> failed. With neither a ticked check nor a picture, or when the picture check is unclear
        or a check cannot run, the bridge asks the owner in the inbox and the owner's answer settles it (C). With the
        plan's Auto-tick on, a proposed check is ticked by itself.
        After every done or failed report, post plan_revise for the step before another step reports now (B).
        evidence: on a done report, the paths of the pictures that show the step's feature working (screenshots,
        renders), taken before reporting; the owner wants pictures, not text. None attached: the bridge starts a
        picture run.
        The run report card (required on done, the owner's pick "A + exact report fields"):
        built: short lines, what was built (files, commit).
        numbers: [{"metric", "before", "after", "how"}]: each measured number, before and after ("" when none), and how
        it was measured; at least one on done.
        tests: [{"method", "result"}]: each test or check run and its result ("pytest tests/x.py", "16 pass"); at least
        one on done.
        not_done: [{"item", "fix"}]: what is not done and the suggestion or question to solve it."""
        plan_id = plan_id or ((await asyncio.to_thread(inbox.open_plan)) or {}).get("id", "")
        if not plan_id:
            return "No plan in this session."
        try:
            report = {"built": built, "numbers": numbers, "tests": tests, "not_done": not_done}
            n = await asyncio.to_thread(inbox.step_update, plan_id, step_id, state, reply, check_command, evidence, report)
        except ValueError as e:
            return str(e)
        out = f"Saved step version {n} of {step_id} ({state})."
        if state in ("done", "failed"):
            mine = inbox.last_result or {}
            from .results import read
            last = ((await asyncio.to_thread(read, inbox.store, plan_id, step_id, mine.get("id", ""))).get("versions") or [{}])[-1]
            if last.get("receiptBy") == "owner":
                out += (" No ticked check and no picture: the step waits as checking and the bridge asked the owner in "
                        "the inbox (tick, I checked it, or not done). Do not ask again.")
            if not mine.get("shown", True):
                out += f" It is run {mine.get('run')}'s own result; the step shows another run's, so no revise is due."
            else:
                out += (f" Now post the revise for {step_id} (plan_revise): read this result against the later steps; "
                        "steps=None when they stay as they are (every step keeps its version), else a patch of the later "
                        "steps, with why. The next step does not start before it.")
        return out

    @mcp.tool()
    async def plan_revise(step_id: str, why: str, steps: dict | None = None, plan_id: str = "") -> str:
        """The revise after a step's done or failed report (the owner, 2026-11-25: "any work will change the plan and
        show it out, so the step in future will have the flexible the adjust due to previous step result"). Required
        after every done or failed step_update, before another step reports now. Read the step's result against the
        steps after it. why: one line, what in the result keeps or changes them. steps: None when nothing changes (no
        plan version; every step keeps its version), else a patch of the later steps by id ({"s4": {"does": "..."}};
        a new id adds a step at the end). Only steps after step_id; never the step itself or an earlier one. The page
        shows each revise under the step and each changed step's version before and after."""
        plan_id = plan_id or ((await asyncio.to_thread(inbox.open_plan)) or {}).get("id", "")
        if not plan_id:
            return "No plan in this session."
        try:
            return await asyncio.to_thread(inbox.plan_revise, plan_id, step_id, why, steps)
        except ValueError as e:
            return str(e)

    @mcp.tool()
    async def headline(now: str, next: str = "", done: int | None = None, total: int | None = None,
                       eta_minutes: float | None = None) -> str:
        """While a dashboard run works in this session: set its headline on the owner's Runs tab. Call it when the run
        starts and again at least every 5 minutes, and when the work moves on. now: what you are doing now; next: what
        comes next. Heavy work also gives done and total (units: files, tests, steps; the page shows done/total and %)
        and eta_minutes (minutes left; the page shows the clock time). A headline older than 5 minutes shows as stale."""
        try:
            h = await asyncio.to_thread(inbox.headline, now, next, done, total, eta_minutes)
        except ValueError as e:
            return str(e)
        return f"Headline set on run {h['run']}."

    @mcp.tool()
    async def job_start(command: str, name: str = "", cwd: str = "", expect_minutes: float = 0,
                        target_box: str = "", target_what: str = "") -> str:
        """Start a long job detached (F9): any job you expect to run over about 20 minutes (a render, a build, a
        benchmark, a training run). It runs outside this session, so a stopped, killed or handed-off session leaves
        it going, and the owner's Runs tab shows it under Detached jobs. command: one PowerShell command line (sh on
        Linux); cwd: its folder (this session's folder when empty); expect_minutes: your estimate.
        The job writes out.log (all output), progress.json (a beat every 15 s, the last line) and, when it ends, the
        done marker done.json (exit code). To show done / total, print lines like "PROGRESS 12/40 rendering" or
        "PROGRESS 30% note". Returns the job id and the three file paths: read them to follow the job.
        target_box: the box the job's work really runs on when that is another box (a script here that calls the
        Ollama of "linux" through a tunnel: target_box="linux"); target_what: what it does there, one line ("qwen3:14b,
        1100 s116 items"). The page then shows the job as work in progress on that box (its Runs chip and Bridge
        health); untagged calls show there only as "not tagged" load (the owner, 2026-12-03, "A + C")."""
        from . import jobs

        def go():
            run = inbox.running_command() or {}
            meta = {"sessionId": inbox.session_id, "machine": inbox.machine, "runId": run.get("id"),
                    "planId": run.get("planId") or (inbox.open_plan() or {}).get("id"), "stepId": run.get("stepId")}
            if str(target_box or "").strip():
                meta.update(targetBox=str(target_box).strip()[:60], targetWhat=" ".join(str(target_what or "").split())[:200])
            job = jobs.start(command, cwd or inbox.cwd, name, expect_minutes, meta)
            row = {k: job.get(k) for k in ("id", "name", "command", "cwd", "startedAt", "expectMinutes", "dir", "out",
                                           "progress", "doneMarker")}
            store.put_many({f"jobs/{job['id']}": {**row, **meta, "state": "starting"}})
            return job

        try:
            job = await asyncio.to_thread(go)
        except (ValueError, OSError) as e:
            return f"Job not started: {e}"
        return json.dumps({"id": job["id"], "out": job["out"], "progress": job["progress"],
                           "doneMarker": job["doneMarker"]}, ensure_ascii=False)

    # Records with ids (plan bf73af63 F1, the owner's pick "Best"): the knowledge base sessions write and read.
    from .records import Records, Refused, TYPES as RECORD_TYPES

    records = Records(store, by=inbox.session_id)
    from . import asks as _asks
    records.notify = _asks.teller(store)  # a changed answer is told to the owner (asks.py)

    def scoped() -> Records:
        """This session's KB: the project of its open plan, or the default project (plan 54825b10, wall 2)."""
        from .projects import of_plan
        pid = str((inbox.running_command() or {}).get("planId") or "") or (inbox.open_plan() or {}).get("id", "")
        records.project = of_plan(store, pid)
        return records

    def asked(project: str) -> Records | str:
        """Way 1 of the owner's auto discovery (2026-12-22, review a35f6191: "A. Project map at start + ask on demand";
        "for the real work on the project must stay inside the project"): a reader of the asked project's KB for a
        free session, read-only (record_add and record_edit never take it); a refusal as text for a session that works
        for a plan or a project (wall 2), and the project map for "?" or an id that is no project."""
        from . import projects
        return projects.reader_for(store, project, inbox.running_command(), inbox.session_id)

    @mcp.tool()
    async def record_add(type: str, text: str, words: str = "", why: str = "", outcome: str = "", source: str = "",
                         area: str = "", plan: str = "", step: str = "", files: list[str] | None = None,
                         supersedes: list[str] | None = None, duplicate_of: str = "", new: bool = False,
                         new_reason: str = "") -> str:
        """Add a record to the knowledge base; returns its id (dec:N, att:N, les:N, rule:N, find:N).
        type: dec (a decision given to you: put the owner's exact words in words), att (an attempt: record it when you
        build a design and again with outcome accepted or rejected and why), les (a lesson), rule, find (a finding).
        Read near records first (record_query). The KB refuses: a repeat of a rejected attempt without new_reason (the
        refusal names its id); a near-duplicate unless duplicate_of=<id> (the same fact, conditions and outcome) or
        new=true (a distinct one). supersedes: ids this record replaces. plan, step, files: what it applies to."""
        try:
            rid = await asyncio.to_thread(lambda: scoped().add(type, text, words_=words, why=why, outcome=outcome, source=source,
                                          area=area, plan=plan, step=step, files=files, supersedes=supersedes,
                                          duplicate_of=duplicate_of, new=new, new_reason=new_reason))
        except (Refused, ValueError) as e:
            return str(e)
        return f"Saved {rid}." if not records.last else f"Not a new record: {records.last}. Read it with record_query(id=\"{rid}\")."

    @mcp.tool()
    async def ux_app_result(app: str, walls: int, taps: int = -1, note: str = "", by: str = "") -> str:
        """UI/UX Hall: write a check's measure on an app's row of this run's project (the Projects page, fold "Apps
        with UI"). app: the app's name as listed there. walls: the count of wall fails from uxlab over every page and
        both sizes (0 = clear). taps: tap targets under 24 px (leave out when not measured). note: one short line, the
        worst fail first. by: the count of fails per wall, as "W1=1 W2=2 W3=3" (W1 contrast, W2 cut text, W3 font size,
        W4 fits 390 px): the gate hall stands the app at the gate of its worst wall. Only a run that works inside a
        project writes, and only on that project's apps."""
        from . import projects
        c = inbox.running_command() or {}
        pid = str(c.get("project") or "") or (projects.of_plan(store, str(c.get("planId"))) if c.get("planId") else "") \
            or projects.session_project(store, inbox.session_id)
        if not pid or not projects.get(store, pid):
            return "Not written: this run works inside no project. A check is started from the app's row on the Projects page."
        try:
            per = dict(x.split("=", 1) for x in by.replace(",", " ").split()) if by.strip() else None
            row = await asyncio.to_thread(lambda: projects.app_result(store, pid, app, walls, taps, note, per))
        except ValueError as e:
            return f"Not written: {e}"
        return f"Written on {pid} / {row['name']}: {row['walls']} wall fails" + (f", {row['taps']} small tap targets" if "taps" in row else "") + "."

    @mcp.tool()
    async def record_query(about: str = "", type: str = "", id: str = "", status: str = "", k: int = 10, project: str = "") -> str:
        """Find records: about (words or a question; ranked by meaning and words, Ollama on the PC), type (dec, att,
        les, rule, find), status (att: open, accepted, rejected). id: one record whole, with its versions and links.
        Cite the ids you reuse (dec:41) in your reports.
        project: only for a free session (no plan, no project): read another project's knowledge base, read-only, by
        its id from the project map; project="?" returns the map. A session that works for a plan or a project is
        refused: real work on a project stays inside that project.
        ask (on a record made from the owner's answer to a question): the question, its options, what it was asked
        about, the owner's answer now, each answer before it, and how many times it was asked."""
        if project:
            reader = await asyncio.to_thread(asked, project)
            if isinstance(reader, str):
                return reader
        else:
            reader = None
        if id:
            r = await asyncio.to_thread(lambda: (reader or scoped()).visible(records.get(id)))
            return json.dumps(r, ensure_ascii=False) if r else f"No record {id} in this project."
        got = await asyncio.to_thread(lambda: (reader or scoped()).search(about, type, max(1, min(k, 50)), status))
        rows = [{"id": r["id"], "type": RECORD_TYPES[r["type"]], "status": r.get("status"), "v": len(r.get("versions") or [1]),
                 "text": r["text"][:500], "words": r.get("words", "")[:300], "why": r.get("why", ""), "source": r.get("source", ""),
                 "meaning": r.get("meaning"), **({"ask": _asks.short(r)} if r.get("ask") else {})} for r in got["results"]]
        return json.dumps({"how": got["how"], "results": rows}, ensure_ascii=False)

    @mcp.tool()
    async def project_report(project: str = "", question: str = "", id: str = "", wait_minutes: float = 10, plan: str = "") -> str:
        """Only for a free session (no plan, no project), such as the Report leader: a project's report.
        project="all": every project's report at once, written from the dashboard's data and run log with no run:
        work going now first, then the latest work, idle projects last; it names each plan that runs now.
        project=<id from the project map>: a reporter is sent only into a plan that has a run going now (plan: its
        id; empty: the running plan with the newest work); question: what the owner wants to know. The reporter is a
        fresh read-only session inside that project, on that one plan; its report comes back with the rest of the
        project from the data. A project with no run going gets no reporter: its report from the data comes back at
        once. An archived plan is in no report. One reporter at a time: the call waits up to wait_minutes; when it
        is still going, call again with id=<the reporter's id> to keep waiting."""
        from . import projects
        from .config import data_dir

        cid = id.strip()
        if not cid:
            try:
                from .usage import claude_usage, default_creds_path
                cid = await asyncio.to_thread(projects.start_report, store, inbox.session_id, inbox.running_command(),
                                              inbox.machine, inbox.cwd, project.strip(), question, plan.strip(),
                                              lambda: claude_usage(default_creds_path()))   # the 90% usage cap
            except ValueError as e:
                return str(e)
        end = time.time() + max(0.2, min(wait_minutes, MAX_WAIT_MINUTES)) * 60
        while True:
            state, text = await asyncio.to_thread(projects.report_state, store, cid, data_dir() / "runs")
            if state != "going":
                if state != "done":
                    return text
                return f"Report of reporter {cid}:\n{text}" + await asyncio.to_thread(projects.report_rest, store, cid)
            if time.time() >= end:
                return text + f"\nStill going: call project_report(id=\"{cid}\") to keep waiting."
            await asyncio.sleep(3)

    @mcp.tool()
    async def record_edit(id: str, text: str = "", words: str = "", note: str = "", outcome: str = "", why: str = "",
                          important: str = "") -> str:
        """A new version of a record, v(n+1); the old versions stay. A rule or a decision needs the owner's exact words
        for this version (words). An attempt's outcome: open, accepted or rejected, with why.
        note "answer back" with the owner's words: a record whose answer changed gets the answer before it back.
        important: "yes" or "no" sets or takes off the important mark (every run of the project gets its important
        records first); only with the owner's exact words that approve it for this record (words); with it alone no
        new version is made."""
        try:
            if not await asyncio.to_thread(lambda: scoped().visible(records.get(id))):
                return f"No record {id} in this project."
            if important:
                if important not in ("yes", "no"):
                    return 'important is "yes" or "no"'
                await asyncio.to_thread(records.mark, id, important == "yes", words)
                if not (text or note or outcome):
                    return f"Saved {id}: important {important}."
            n = await asyncio.to_thread(records.edit, id, text, words, note, outcome, why)
        except ValueError as e:
            return str(e)
        return f"Saved {id} v{n}."

    # Big jobs (bigjob.py; plan 54825b10 s5): the manager session splits a big job into parts, each to a fresh session.
    from . import bigjob

    def my_context() -> int:
        """This session's context now, in tokens, from its own log (handoff.last_context); 0 when it is not found."""
        from .handoff import last_context
        if inbox.session_id == "unknown":
            return 0
        logs = sorted((Path.home() / ".claude" / "projects").glob(f"*/{inbox.session_id}.jsonl"), key=lambda q: q.stat().st_size)
        return last_context(logs[-1]) if logs else 0

    @mcp.tool()
    async def job_plan(title: str, parts: list[dict], cap: float | None = None) -> str:
        """Start a big job as its manager (the owner, 2026-12-15: "1 sesion làm quản lý chia việc ra thành nhiều phần
        nhỏ rồi giao mỗi phần cho 1 sesion mới"). parts: [{"id", "title", "does", "check", "files": every path or work
        name it touches, "role": the role you give its session (PO, Leader, Dev, DBA or QA; the Office shows it),
        "estimatePct": the share of the context limit it needs, "mode": "self" (you do it; only when
        estimatePct <= 50) or "fresh" (a new session does it), "heavy": true for Unreal, Blender or GPU work (runs
        alone), "needs": [part ids that must be done first]}]. Parts that share no file or work run in parallel.
        cap: the job's cost cap in dollars; left out, the cap in Settings (first $5). Then call job_next."""
        try:
            jid = await asyncio.to_thread(lambda: bigjob.create(
                inbox.store, manager=inbox.session_id, plan_id=(inbox.open_plan() or {}).get("id", ""), folder=inbox.cwd,
                machine=inbox.machine, title=title, parts=parts, cap=cap))
        except (ValueError, TypeError) as e:
            return f"Not made: {e}"
        return f"Big job {jid} made. Call job_next(job=\"{jid}\") to start its parts."

    @mcp.tool()
    async def job_next(job: str) -> str:
        """Start every part that may start now (fresh sessions), and name the self parts you do now. At the cost cap
        the job stops: ask the owner (inbox_ask, route spend: go on with a new cap, or stop), then job_go_on. Call it
        again after each part's handoff, and when the bridge's round has ended a part's run."""
        try:
            got = await asyncio.to_thread(bigjob.step, inbox.store, job, await asyncio.to_thread(my_context))
        except ValueError as e:
            return str(e)
        return bigjob.dumps(got)

    @mcp.tool()
    async def job_get(job: str) -> str:
        """The big job now: each part's state, files, handoff, cost; the job's cost and cap; your context now (a self
        part at 50% stops: write its handoff with rest=, and the rest goes to a fresh part)."""
        try:
            j = await asyncio.to_thread(bigjob.get, inbox.store, job)
        except ValueError as e:
            return str(e)
        ctx = await asyncio.to_thread(my_context)
        lim = bigjob.context_limit(inbox.store)
        return bigjob.dumps({**bigjob.summary(j), "yourContextPct": round(100 * ctx / lim, 1) if ctx else None})

    @mcp.tool()
    async def part_handoff(job: str, part: str, owner_words: str = "", decisions: str = "", files: str = "",
                           open_asks: str = "", next_step: str = "", rest: str = "") -> str:
        """A part's handoff in the one format (handoffs.py): the owner's words in full, decisions, files touched, open
        asks, next step (one per line). Empty (no decisions, files or next step): the part fails. rest: for a part you
        do yourself that reached 50% of the context limit, what is left; it goes to a new fresh part."""
        try:
            got = await asyncio.to_thread(lambda: bigjob.handoff(
                inbox.store, job, part, owner_words=owner_words, decisions=decisions, files=files, open_asks=open_asks,
                next_step=next_step, rest=rest, manager_context=my_context()))
        except ValueError as e:
            return str(e)
        return bigjob.dumps(got)

    @mcp.tool()
    async def job_go_on(job: str, owner_words: str, cap: float | None = None, stop: bool = False) -> str:
        """After the owner answered a job that asks (the cost cap, or a part failed twice): go on with the new cap the
        owner gave (or the same), or stop. owner_words: the owner's answer, as said."""
        try:
            return await asyncio.to_thread(lambda: bigjob.stop(inbox.store, job, owner_words) if stop
                                           else bigjob.owner_go_on(inbox.store, job, cap, owner_words))
        except ValueError as e:
            return str(e)

    @mcp.tool(name="ledger")
    async def ledger_tool(op: str = "get", slot: str = "", text: str = "", feature: str = "", plan_id: str = "") -> str:
        """The plan's idea ledger: the fixed slots of the idea (goal, done_means, limits, out_of_scope, edge_cases,
        walls), each open, answered (the owner's words), assumed or waived; the rounds asked; each feature's spec
        line; what still locks the Build move. op: get (read it); assume (fill the open slot with your own assumption
        in text: it waits for the owner's tick and does not close the slot); spec (write feature's spec line in text:
        what the feature must do; the owner approves it on the page; a changed line loses its approval; write it as
        short markdown on separate lines: the owner's words as a > quote, one - bullet per thing it does, then
        "Seen working:" with one - bullet per check, never one long paragraph). Only the
        owner waives a slot, ticks an assumption or approves a spec line. plan_id: this session's plan when empty."""
        def work() -> dict:
            pid = plan_id or (inbox.open_plan() or {}).get("id", "")
            if not pid:
                raise ValueError("No plan in this session.")
            plan = inbox.store.get(f"plans/{pid}") or {}
            parts = (inbox.store.get(f"planVersions/{pid}_v{plan.get('current', 0)}") or {}).get("parts")
            if op == "assume":
                ledger.assume(inbox.store, pid, slot, text)
            elif op == "spec":
                ledger.spec_set(inbox.store, pid, feature, text, parts)
            elif op != "get":
                raise ValueError("op is get, assume or spec")
            return ledger.view(inbox.store, pid, parts)
        try:
            return json.dumps(await asyncio.to_thread(work), ensure_ascii=False)
        except ValueError as e:
            return f"Not done: {e}"

    @mcp.tool()
    async def plan_get(plan_id: str = "", part: str = "") -> str:
        """Read the plan as it is now: the current version's six parts, the harness (approved: the owner ticked it and
        its text is unchanged) and each step's last state. Read it before changing the plan or working on a step when
        the conversation does not hold it. plan_id: this session's plan when empty. part: one part only (goal,
        summary, rules, lessons, leftover, steps, board, harness) to keep the reply small."""
        plan_id = plan_id or ((await asyncio.to_thread(inbox.open_plan)) or {}).get("id", "")
        if not plan_id:
            return "No plan in this session."
        try:
            got = await asyncio.to_thread(inbox.plan_get, plan_id, part)
        except ValueError as e:
            return str(e)
        return json.dumps(got, ensure_ascii=False, separators=(",", ":"))

    @mcp.tool()
    async def plan_switch(to: str, change: str, why: str, ctx: Context) -> str:
        """In a Q&A or an Action message, when the plan needs a change: ask the owner to switch the message to another
        kind (goal, step, rule or lesson). change: the exact change you would make (the owner sees it as the draft).
        Waits for the answer; only after the owner confirms may you post plan_version."""
        try:
            item_id = await asyncio.to_thread(inbox.ask_switch, to, change, why)
        except ValueError as e:
            return str(e)
        text = await wait_for(item_id, MAX_WAIT_MINUTES, ctx)
        ok = await asyncio.to_thread(inbox.confirm_switch, item_id)
        return text + ("\nThe owner confirmed the switch: make the change now with plan_version." if ok else
                       "\nNo switch: answer only, change nothing.")

    @mcp.tool()
    async def inbox_suggest(title: str, suggestion: str) -> str:
        """Post a suggestion for the owner to accept or decline. Does not wait."""
        item_id = await asyncio.to_thread(inbox.post, "suggestion", title, suggestion)
        replies = await asyncio.to_thread(inbox.other_replies, item_id)
        return "\n".join([f"Posted suggestion {item_id}.", *replies])

    @mcp.tool()
    async def inbox_result(title: str, summary: str, files: list[str] | None = None, step: str = "", plan_id: str = "",
                           edit_of: str = "", changes: list[dict] | None = None, report: dict | None = None,
                           written: list[dict] | None = None, new: bool = False) -> str:
        """Post a result for the owner to review. Does not wait. summary: the work itself, shown in full as Done on the
        card: what was done, what was not, the numbers (never a reword of the question or a summary of the chat; the
        owner, 2026-11-27: "the inbox must always show what has been done and need to review").
        changes: one row per file, {"file": full path, "changed": one short line of what changed in it, "check": one
        short line of what the owner reviews there, "quote": the exact changed text of the file as it is now, copied
        from the file (several excerpts split by a line holding only ...; up to 6000 characters)}; the card shows the
        two lines under the file's link and the quote in its folded Quote section, one folded part per file, sorted
        by file (the owner, 2026-11-28). The bridge refuses a quote not found in the file, and a text file with no
        quote; an image, a binary or a deleted file takes no quote.
        written: the Written section, the first on the card (the owner, 2026-11-29): one row per part you wrote (a
        story, a chapter, a document section), {"title": its name, "file": full path, "from": first line, "to": last
        line}; the bridge reads the text from the file and shows it whole. Name every part the step was to write, also
        one an earlier version of the file already held: the owner reviews the writing itself, not the diff. Required
        for each .md or .txt file in changes; a part's file needs its changes row; 20000 characters per result.
        report (required): the Result section, the owner's report layout (2026-11-28): {"status": "Completed" |
        "Needs Your Input" | "Failed", "bottom_line": 1 to 2 plain sentences (what was done, the end result, whether
        anything needs the owner), "created": [file, draft, record or PR], "updated": [what was modified + count],
        "sent": [messages sent, runs or tasks started], "decisions": [each choice you made yourself and why, or an edge
        case handled], "skipped": [{"item": what was skipped or flagged, "fix": the suggestion or question that solves
        it}], "next": what happens next automatically, or "Task closed, no further runs scheduled"}. Empty lists show
        "None". Run, Time and Timestamp are filled by the bridge. Needs Approval lists the questions you ask on this
        result with inbox_ask(review=<this result id>); a question is never repeated in the report. Every path in
        files needs its row (the owner, 2026-11-27: "show me a short summarize what is changed in the files and what
        need to review so I can check via the file link").
        One result per item (F12): a result on a plan step (step, default: this dashboard run's step) edits its own run's
        card (one card per run of a step), which keeps the earlier text as a version and opens again for review. No step: edit_of=<result id>
        edits that result. Neither, after the owner answered a review: that review (its parent) is updated, never a
        second one; new=true only for separate work that needs its own card."""
        if not report:
            return ("Not posted: send report={status, bottom_line, created, updated, sent, decisions, skipped, next} "
                    "(the Result section; reload the tool list if your copy of inbox_result has no report field).")
        try:
            clean_result_report(report)
        except ValueError as e:
            return f"Not posted: {e}"
        missing = missing_changes(files, changes)
        unquoted = missing_quotes(changes)
        if not missing and unquoted:
            return ("Not posted: every text file needs its quote, the exact changed text as it is in the file now (one "
                    "string in its changes row, excerpts split by a line holding only ...); missing: " + ", ".join(unquoted))
        if missing:
            return ("Not posted: every file needs its changes row; send the argument changes=[{\"file\": full path, "
                    "\"changed\": one short line, \"check\": one short line, \"quote\": the exact changed text}] "
                    "(a list beside files; reload the tool list "
                    "if your copy of inbox_result has no changes field); missing: " + ", ".join(missing))
        unwritten = missing_written(changes, written)
        if unwritten:
            return ("Not posted: every .md or .txt file in changes needs its written parts, so the owner reads the "
                    "writing on the card; send written=[{\"title\": name of the part, \"file\": full path, \"from\": first "
                    "line, \"to\": last line}] (reload the tool list if your copy of inbox_result has no written field); "
                    "missing: " + ", ".join(unwritten))
        try:
            item_id, n = await asyncio.to_thread(inbox.result, title, summary, files, plan_id, step, edit_of, None, changes,
                                                 False, report, written, new)
        except ValueError as e:
            return f"Not posted: {e}"
        replies = await asyncio.to_thread(inbox.other_replies, item_id)
        head = f"Edited result {item_id} (v{n}) for review." if n > 1 else f"Posted result {item_id} for review."
        return "\n".join([head, *replies])

    @mcp.tool()
    async def inbox_withdraw(item_id: str, reason: str) -> str:
        """Withdraw your own open question when it is moot (answered elsewhere, the work changed): it leaves the owner's
        "waiting for you" with your reason. Only the session that asked, or the one holding its plan now."""
        why = await asyncio.to_thread(inbox.withdraw, item_id, reason)
        return why or f"Withdrew {item_id}."

    # The archiver (archiver.py; the owner's choice, 2026-11-06: "the bridge checks for free and wakes the archiver only
    # when needed, with the archiver in Auto"). Only the archiver session calls these two.
    from .archiver import Hand
    from .config import data_dir

    hand = Hand(data_dir() / "runs" / "archiver", inbox.session_id)

    @mcp.tool()
    async def archiver_wait() -> str:
        """For the archiver session only. Waits (no tokens) until the bridge asks you to archive or unarchive a
        session, or ARCHIVER_WAIT seconds pass; then returns the ask as JSON, or "nothing". Call it again after each
        answer, forever."""
        ask = await asyncio.to_thread(hand.take, ARCHIVER_WAIT)
        return json.dumps(ask) if ask else "nothing"

    @mcp.tool()
    async def archiver_report(cid: str, action: str, ok: bool, note: str = "", app_session: str = "") -> str:
        """For the archiver session only. Report one ask: cid and action from the ask, ok true when the session was
        archived (or unarchived), else ok false and note why (busy, pinned, open on screen, no match, refused).
        app_session: the app's session id you acted on (local_...)."""
        await asyncio.to_thread(hand.report, cid, action, ok, note, app_session)
        return "Reported. Call archiver_wait again."

    step("ready")
    if slog is not None:
        threading.Thread(target=slog.trim, daemon=True).start()
    mcp.run("stdio")


if __name__ == "__main__":
    server()
