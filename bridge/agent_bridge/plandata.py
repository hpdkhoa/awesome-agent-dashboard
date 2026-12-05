"""Plan data: the format number, the six parts, the harness, step numbering, materials and the board.

Cleaning and checking only: nothing here reads or writes a store, except step_v. Split out of inbox.py
(2026-12-05); inbox.py imports every name back, so `from .inbox import clean_parts` still works.
"""
import re

from .redact import redact
from .restate import clean_restate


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
