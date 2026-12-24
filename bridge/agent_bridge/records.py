"""Records with ids: the knowledge base for the computer and for the owner (plan bf73af63 step F1; the owner, 2026-11-18,
on the KB mockup: "good add this to plan"; on Better vs Best: "I pick best"; "yes this plan will used to build the best
version directly, not build better then transver to best"; F3 inside it: "Best takes F3").

What the approved mockup (mockup-kb-better-best.svg, plan v4) asks, and where it is built:
- one records table with ids (dec, att, les, rule, find): `records/<type>:<n>`; sessions write and read with the inbox
  tools record_add, record_query (and record_edit for a new version);
- KB first as a gate: the matching records (Ollama search) go into every run (gate_for_run, called by runs.py before a
  run starts), the run must cite them (check_cites, called by step_update), a rejected attempt is refused without a new
  reason (add: type att), --duplicate-of for the same fact, --new otherwise (add: duplicate_of / new);
- versions per record with the owner's words per version (edit); links: supersedes, duplicate-of, applies to
  plan/step/file (links); F3: the owner's CLAUDE.md sections are rule records, a changed section makes v(n+1) with the
  owner's words in it (sync_rules), and each run keeps the rule versions it ran under;
- human: the Records tab and graph on the page (web/src/Records.tsx); a generated human copy per area (human_copy);
- the one-time import of the md feedback logs, the plans' lessons and CLAUDE.md (import_*).

The same-fact line (DUP) and the matching line (MATCH) are measured, not set by hand: see calibrate() and
docs/records-calibration.json (what they were measured from).
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import threading
import time
from array import array
from datetime import datetime, timezone
from pathlib import Path

TYPES = {"dec": "decision", "att": "attempt", "les": "lesson", "rule": "rule", "find": "finding"}
ID = re.compile(r"\b(dec|att|les|rule|find):(\d+)\b")
OUTCOMES = ("open", "accepted", "rejected")
WORD = re.compile(r"\w{3,}")
RRF = 60
# Measured 2026-11-18 on the 546 imported records, nomic-embed-text cosine (docs/records-calibration.json):
DUP = 0.90    # same fact: 95% of 60 paraphrases (same fact, conditions, outcome) are at 0.9025 or more; no random pair of
#               records reached it (max 0.8568 of 4,000)
MATCH = 0.73  # matches a run: the 99th percentile (0.7262) of 43,680 cosines between 80 plan-step messages and every
#               record; under it a record is no closer to the run than 99% of all records are
GIVE = 6      # at most this many go into one run: 1% of 546 records pass MATCH on average, 5.5 per run
FAMILY = 2    # at most this many parts of one family (a record and the parts linked to it with parent) go into one run;
#               the parent is named beside them, not given (the owner, 2026-12-10: "A. Family link", the proposal: "the
#               run gets only the 1 or 2 best-matching children, plus 'see rule:34'")
RULES_MD = Path.home() / ".claude" / "RULES-FULL.md"  # the full text of every owner rule (the owner, 2026-12-10: "read
#               from RULES-FULL.md"); CLAUDE.md holds one-line copies, so its last sections swallowed the one-liners
PLAN_GIVE = 3  # at most this many of a plan's records with no step go into one run, the ones closest to its message; the
#               rest of GIVE is for the message's own matches (the owner, 2026-12-22: "build and push"). Measured that day:
#               12 plans held more than 6 such records, so their runs got the same six each time (plan b903c5db: 116 of
#               184 runs got one of two fixed sixes)
IMPORTANT_GIVE = 20  # at most this many important records open a run's block (the owner approved 12 on 2026-12-24)
IMPORTANT_HEAD = ("IMPORTANT knowledge of this project (the owner marked it; it always applies; read the whole record with "
                  "record_query(id=...) before you touch what it names; no cite needed):")
WORDS_ONLY = "words only (Ollama did not answer)"
PAGE = 500  # the data API's most per read (dataapi.py MAX_LIMIT)


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def words(text: str) -> set[str]:
    return set(WORD.findall((text or "").lower()))


def unit(v: list[float]) -> list[float]:
    n = math.sqrt(sum(x * x for x in v)) or 1.0
    return [round(x / n, 5) for x in v]


def dot(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b))


def key_of(*parts: str) -> str:
    return hashlib.sha1("\x1f".join(parts).encode("utf-8")).hexdigest()[:16]


def cited_ids(text: str) -> list[str]:
    return list(dict.fromkeys(f"{t}:{n}" for t, n in ID.findall(text or "")))


def ollama_embed(texts: list[str], kind: str = "document", timeout: float = 120) -> list[list[float]]:
    from .localsearch import _post, EMBED_MODEL

    prefix = "search_query: " if kind == "query" else "search_document: "
    out = _post("/api/embed", {"model": EMBED_MODEL, "input": [prefix + t[:1500] for t in texts]}, timeout=timeout)
    return [unit(v) for v in out["embeddings"]]


# The bridge's own wrapper around an owner's answer (inbox.py _answer_text, parent_note; deliver.py): fixed text the
# session needs, the search does not. Measured 2026-12-22 on 115 wrapped prompts: with it 63 got a generic record
# (dec:557, dec:552, rule:22), without it 7. The card's title, the choice and the note stay: they are the question.
_WRAP = [re.compile(p, re.S) for p in (
    r"The owner answered \d+ items; all their answers come together in this message\.",
    r"The owner answered (?:your (?:question|result|suggestion))?",
    r"on the dashboard\.",
    r"Parent review: \w+\. When you post the outcome, update this review with inbox_result\(edit_of=\"\w+\", \.\.\.\); "
    r"never post a second one for it\. new=true only for separate work\.",
    r"Parent reviews: [\w, ]+\. When you post an outcome, update its own review with inbox_result\(edit_of=<that id>, "
    r"\.\.\.\); never post a second one for it\. new=true only for separate work\.")]


def query_of(text: str) -> str:
    """The text a run is searched by: its message without the bridge's wrapper sentences. The session still gets the
    whole message; a message that is only wrapper is searched as it is."""
    out = text or ""
    for rx in _WRAP:
        out = rx.sub(" ", out)
    return " ".join(out.split()) or (text or "")


def vec_text(text: str, words_: str = "") -> str:
    """What the search vector is made from: the owner's words, then the record's text. Measured 2026-12-22 on 400
    records: the owner's own sentence found its record first in 80% with the text alone, 96% with the words in."""
    return (words_.strip() + "\n" + text) if (words_ or "").strip() else text


# The record vectors, kept in memory (the owner, 2026-12-22, review a35f6191 v6, on the 4 s start wait: "A. Build it,
# measure, report before a push"). Measured on 1,810 records: every run decoded every vector document from the
# database again, 2.2 s of the 2.97 s KB step. A long-lived process (the bridge) now decodes a vector document once and
# again only when it was written since: each read compares the documents' write time and size (LocalStore.stamps, no
# decoding), so a vector another process wrote (a session's record_add) is seen at the next read. Vectors are kept as
# arrays of doubles (the same numbers as the stored lists). A store with no stamps (another box's data API, a test
# fake) is read as before.
_VECS: dict[str, dict[str, tuple[tuple[float, int], "array", "array | None"]]] = {}
_VECS_LOCK = threading.Lock()


def cached_vecs(store) -> dict[str, tuple] | None:
    """{record id: (v, w or None)} from memory, brought up to date first; None for a store that cannot be stamped."""
    if not hasattr(store, "stamps") or not hasattr(store, "some"):
        return None
    with _VECS_LOCK:
        kept = _VECS.setdefault(str(getattr(store, "path", id(store))), {})
        now = store.stamps("recordVecs")
        for gone in [i for i in kept if i not in now]:
            del kept[gone]
        moved = [i for i, s in now.items() if i not in kept or kept[i][0] != s]
        if moved:
            docs = store.some("recordVecs", moved)
            for i in moved:
                d = docs.get(i) or {}
                if d.get("v"):
                    kept[i] = (now[i], array("d", d["v"]), array("d", d["w"]) if d.get("w") else None)
                else:
                    kept.pop(i, None)
        return {i: (v, w) for i, (_, v, w) in kept.items()}


class Refused(ValueError):
    """A write the KB refuses: the message says why and names the record ids."""


class Records:
    """The records on any store with get, put_many, update, find (the local database, or a fake in tests).
    embed(texts, kind) -> unit vectors; it may raise OSError (Ollama down): then search is by words only.
    project (plan 54825b10, the owner's wall 2: "no project's KB records show in another project"): set, every read
    sees that project's records only and a record added with no plan goes into it; "" (the owner's page, the import),
    every project's records are read and a new record with no plan goes into the default project."""

    def __init__(self, store, embed=ollama_embed, by: str = "", project: str = ""):
        self.store, self.embed, self.by, self.project = store, embed, by, project

    # -- reading ----------------------------------------------------------------------------------------------------
    def get(self, rid: str) -> dict | None:
        return self.store.get(f"records/{rid}")

    def _every(self, coll: str, filters=None, order: str = "n") -> list[dict]:
        """Every document, in pages of PAGE: a read through another box's data API returns at most 500
        (dataapi.py MAX_LIMIT), so one find would cut the records short there."""
        if hasattr(self.store, "stamps"):  # the local database has no cap: one read (each page decoded every document again)
            return self.store.find(coll, filters, order, False, 0, with_id=True)
        out, after = [], None
        while True:
            got = self.store.find(coll, filters, order, False, PAGE, *([after] if after else []), with_id=True)
            out += got
            if len(got) < PAGE:
                return out
            after = [got[-1][order], got[-1]["__id"]]

    def all(self, type_: str = "") -> list[dict]:
        rows = self._every("records", [("type", "EQUAL", type_)] if type_ else None)
        if self.project:
            from .projects import of_record
            rows = [r for r in rows if of_record(r) == self.project]
        return sorted(({k: v for k, v in r.items() if k != "__id"} for r in rows), key=lambda r: (r["type"], r["n"]))

    def _vecs(self, search: bool = False) -> dict[str, list[float]]:
        """v: the vector of the record's text (the same-fact line DUP was measured on it). search: the vector of the
        owner's words + text (w) where the record has one, else v."""
        kept = cached_vecs(self.store)
        if kept is not None:
            return {i: (w if search and w is not None else v) for i, (v, w) in kept.items()}
        return {d["__id"]:(d.get("w") if search and d.get("w") else d["v"]) for d in self._every("recordVecs", order="hash") if d.get("v")}

    def search(self, about: str, type_: str = "", k: int = 10, status: str = "", only: list[dict] | None = None) -> dict:
        """Records ranked by meaning (cosine of the embedded text) and by words (the share of the query's words the
        record holds), fused by reciprocal rank, as localsearch.py ranks sessions. {"how", "results": [...]}."""
        rows = only if only is not None else self.all(type_)
        if status:
            rows = [r for r in rows if r.get("status") == status]
        rows = [r for r in rows if r.get("status") != "duplicate"]
        if not rows or not (about or "").strip():
            return {"how": "none", "results": [{**r, "meaning": None} for r in rows[:k]] if not about else []}
        qw = words(about) or {about.lower()}
        how, sims = "meaning+words", {}
        try:
            q = self.embed([about[:2000]], "query")[0]
            vecs = self._vecs(search=True)
            sims = {r["id"]: dot(q, vecs[r["id"]]) for r in rows if r["id"] in vecs}
        except OSError:
            how = WORDS_ONLY
        lex = {r["id"]: len(qw & words(r.get("text", "") + " " + r.get("words", ""))) / len(qw) for r in rows}
        by_sem = {rid: i for i, rid in enumerate(sorted(sims, key=lambda x: -sims[x]))}
        by_lex = {rid: i for i, rid in enumerate(sorted(lex, key=lambda x: -lex[x]))}
        def fuse(rid):
            return (1 / (RRF + by_sem[rid] + 1) if rid in by_sem else 0) + 1 / (RRF + by_lex[rid] + 1)
        ranked = sorted(rows, key=lambda r: -fuse(r["id"]))[:k]
        return {"how": how, "results": [{**r, "meaning": round(sims[r["id"]], 4) if r["id"] in sims else None,
                                         "wordShare": round(lex[r["id"]], 3)} for r in ranked]}

    def nearest(self, text: str, type_: str) -> list[tuple[float, dict]]:
        """Same-type records by cosine to text, strongest first; [] when Ollama is down (then only an exact text
        counts as the same)."""
        rows = [r for r in self.all(type_) if r.get("status") != "duplicate"]
        exact = [(1.0, r) for r in rows if " ".join(r.get("text", "").split()).lower() == " ".join(text.split()).lower()]
        try:
            v = self.embed([text], "document")[0]
        except OSError:
            return exact
        vecs = self._vecs()
        got = sorted(((dot(v, vecs[r["id"]]), r) for r in rows if r["id"] in vecs), key=lambda x: -x[0])
        return exact + [g for g in got if g[1] not in [e[1] for e in exact]]

    # -- writing ----------------------------------------------------------------------------------------------------
    def _next_id(self, type_: str) -> str:
        n = max([r.get("n", 0) for r in self.store.find("records", [("type", "EQUAL", type_)])] or [0]) + 1
        while self.store.get(f"records/{type_}:{n}"):
            n += 1
        return f"{type_}:{n}"

    def _vec(self, rid: str, text: str, words_: str = "") -> None:
        try:
            self.store.put_many({f"recordVecs/{rid}": self._vec_docs([{"text": text, "words": words_}])[0]}, log=False)
        except OSError:
            pass  # embedded later by reindex(); search falls back to words for it

    def _vec_docs(self, part: list[dict]) -> list[dict]:
        """The stored vectors of records: v and hash of the text; w and whash of the owner's words + text, only for a
        record that has words."""
        vs = self.embed([r["text"] for r in part], "document")
        has = [i for i, r in enumerate(part) if (r.get("words") or "").strip()]
        ws = dict(zip(has, self.embed([vec_text(part[i]["text"], part[i]["words"]) for i in has], "document"))) if has else {}
        return [{"v": v, "hash": key_of(r["text"]),
                 **({"w": ws[i], "whash": key_of(vec_text(r["text"], r["words"]))} if i in ws else {})}
                for i, (r, v) in enumerate(zip(part, vs))]

    def add(self, type_: str, text: str, *, words_: str = "", why: str = "", outcome: str = "", source: str = "",
            area: str = "", plan: str = "", step: str = "", files: list[str] | None = None, supersedes: list[str] | None = None,
            duplicate_of: str = "", new: bool = False, new_reason: str = "", check: bool = True, extra: dict | None = None) -> str:
        """A new record. Refused (Refused, with the ids) when:
        - type att and a rejected attempt says the same (cosine >= DUP) and no new_reason is given;
        - a record of the same type says the same and neither duplicate_of (the same fact) nor new (a distinct one)."""
        if type_ not in TYPES:
            raise ValueError(f"type is one of {', '.join(TYPES)}")
        text = " ".join(str(text or "").split()) if "\n" not in (text or "") else str(text).strip()
        if not text:
            raise ValueError("a record needs its text")
        if type_ == "att" and outcome and outcome not in OUTCOMES:
            raise ValueError(f"outcome is one of {', '.join(OUTCOMES)}")
        if duplicate_of and not self.get(duplicate_of):
            raise ValueError(f"no record {duplicate_of}")
        for s in supersedes or []:
            if not self.get(s):
                raise ValueError(f"no record {s} to supersede")
        retry = ""
        if check and not duplicate_of:
            near = [(s, r) for s, r in self.nearest(text, type_) if s >= DUP]
            if type_ == "att":
                rejected = [(s, r) for s, r in near if r.get("status") == "rejected"]
                if rejected and not new_reason.strip():
                    s, r = rejected[0]
                    raise Refused(f"Refused: repeat of rejected attempt {r['id']} ({r.get('text', '')[:120]}; why rejected: "
                                  f"{r.get('why') or 'not said'}; same at {s:.2f}). Give new_reason to try it again.")
                if rejected:
                    retry = rejected[0][1]["id"]
                    near = [x for x in near if x[1]["id"] != retry]
            if near and not new:
                ids = ", ".join(f"{r['id']} ({s:.2f})" for s, r in near[:3])
                raise Refused(f"Refused: near-duplicate of {ids}. Read them first; pass duplicate_of=<id> when it is the "
                              f"same fact, conditions and outcome, or new=true when it is distinct.")
        rid = self._next_id(type_)
        at = now_iso()
        doc = {"id": rid, "type": type_, "n": int(rid.split(":")[1]), "text": text, "title": text.split("\n")[0][:200],
               "words": words_, "why": why, "source": source, "area": area or "general", "plan": plan, "step": step,
               "files": files or [], "status": (outcome or "open") if type_ == "att" else "active",
               "versions": [{"v": 1, "text": text, "words": words_, "at": at, "by": self.by, "note": "made"}],
               "links": {"supersedes": supersedes or [], "supersededBy": [], "duplicateOf": duplicate_of,
                         "duplicates": [], "retryOf": retry, "newReason": new_reason.strip() if retry else ""},
               "cited": 0, "createdAt": at, "updatedAt": at, "by": self.by, "project": self._project_for(plan), **(extra or {})}
        if duplicate_of:
            doc["status"] = "duplicate"
        self.store.put_many({f"records/{rid}": doc})
        self._vec(rid, text, words_)
        if duplicate_of:
            old = self.get(duplicate_of)
            self.store.update(f"records/{duplicate_of}", {"links": {**old["links"], "duplicates": old["links"].get("duplicates", []) + [rid]},
                                                          "updatedAt": at})
        for s in supersedes or []:
            old = self.get(s)
            self.store.update(f"records/{s}", {"status": "superseded", "updatedAt": at,
                                               "links": {**old["links"], "supersededBy": old["links"].get("supersededBy", []) + [rid]}})
        return rid

    def _project_for(self, plan: str) -> str:
        """A new record's project: its plan's project; with no plan, this reader's project or the default one."""
        from .projects import default_project, of_plan
        return of_plan(self.store, plan) if plan else (self.project or default_project(self.store))

    def visible(self, r: dict | None) -> dict | None:
        """The record when this reader may see it (its project, or every project for a reader with none)."""
        from .projects import of_record
        return r if r and (not self.project or of_record(r) == self.project) else None

    def edit(self, rid: str, text: str = "", words_: str = "", note: str = "", outcome: str = "", why: str = "") -> int:
        """A new version v(n+1). A rule or a decision needs the owner's words for it (the owner's words are the
        record); an attempt may only change its outcome (accepted, rejected) with why."""
        r = self.get(rid)
        if not r:
            raise ValueError(f"no record {rid}")
        if r.get("heading"):
            raise ValueError(f"{rid} is the owner's CLAUDE.md section \"{r['heading']}\": it changes only there; the next run "
                             f"makes its next version from the file")
        if r["type"] in ("rule", "dec") and not words_.strip():
            raise ValueError(f"{rid} is a {TYPES[r['type']]}: a new version needs the owner's words for it (words=...)")
        if outcome and (r["type"] != "att" or outcome not in OUTCOMES):
            raise ValueError("only an attempt has an outcome: open, accepted or rejected")
        text = (text or "").strip() or r["text"]
        n = len(r.get("versions") or []) + 1
        at = now_iso()
        ver = {"v": n, "text": text, "words": words_, "at": at, "by": self.by, "note": note or ("outcome " + outcome if outcome else "edited")}
        fields = {"versions": (r.get("versions") or []) + [ver], "text": text, "title": text.split("\n")[0][:200],
                  "words": words_ or r.get("words", ""), "updatedAt": at}
        if outcome:
            fields.update(status=outcome, why=why or r.get("why", ""))
        self.store.update(f"records/{rid}", fields)
        if text != r["text"] or fields["words"] != r.get("words", ""):
            self._vec(rid, text, fields["words"])
        return n

    def mark(self, rid: str, important: bool, words_: str = "") -> None:
        """The important mark (the owner, 2026-12-24: "I want important for this knowledge"; "A. A real mark: shown
        first in every run and on the Knowledge page"): every run of the record's project gets its important records
        first (gate_for_run). An agent sets the mark only with the owner's words that approve it; the owner's own press
        on the Knowledge page needs none. Taking the mark off needs the owner's words too."""
        r = self.get(rid)
        if not r:
            raise ValueError(f"no record {rid}")
        if not words_.strip():
            raise ValueError(f"the important mark of {rid} changes only with the owner's words for it (words=...)")
        at = now_iso()
        self.store.update(f"records/{rid}", {"important": bool(important), "importantAt": at, "importantWords": words_.strip(),
                                             "importantBy": self.by, "updatedAt": at})

    def link(self, rid: str, plan: str = "", step: str = "", files: list[str] | None = None, parent: str = "") -> None:
        """parent: the record this one is a part of (rule:24 to rule:33, the board lines B1 to B10, are parts of
        rule:34); a run then gets at most FAMILY parts of one family and never the parent beside its parts."""
        r = self.get(rid)
        if not r:
            raise ValueError(f"no record {rid}")
        if parent:
            p = self.get(parent)
            if not p or parent == rid:
                raise ValueError(f"no record {parent} to be the parent of {rid}")
            if p.get("parent"):
                raise ValueError(f"{parent} is itself a part of {p['parent']}: a family has one level")
        self.store.update(f"records/{rid}", {"plan": plan or r.get("plan", ""), "step": step or r.get("step", ""),
                                             "files": list(dict.fromkeys((r.get("files") or []) + (files or []))),
                                             "parent": parent or r.get("parent", ""), "updatedAt": now_iso()})

    def reindex(self) -> int:
        """Embeds every record whose vector is missing or older than its text. Returns how many."""
        have = {d["__id"]: (d.get("hash"), d.get("whash")) for d in self._every("recordVecs", order="hash")}
        want = lambda r: (key_of(r["text"]), key_of(vec_text(r["text"], r["words"])) if (r.get("words") or "").strip() else None)
        todo = [r for r in self.all() if have.get(r["id"]) != want(r)]
        for i in range(0, len(todo), 32):
            part = todo[i:i + 32]
            self.store.put_many({f"recordVecs/{r['id']}": d for r, d in zip(part, self._vec_docs(part))}, log=False)
        return len(todo)

    # -- KB first: the gate on every run ----------------------------------------------------------------------------
    def gate_for_run(self, text: str, plan: str = "", step: str = "", cite: str = "In your step_update reply, cite each id") -> dict:
        """The records a run gets before it starts: every record that applies to its plan step, then the strongest
        matches of its message (cosine >= MATCH, at most GIVE in all). {"ids", "how", "block"}; no ids, no block."""
        from .projects import default_project, of_plan, of_record
        scope = of_plan(self.store, plan) if plan else (self.project or default_project(self.store))
        rows = [r for r in self.all() if r.get("status") not in ("duplicate", "superseded") and of_record(r) == scope]
        mine = [r for r in rows if plan and r.get("plan") == plan]
        own = [r for r in mine if step and r.get("step") == step]  # the step's own records: all of them, first
        loose = {r["id"] for r in mine if not r.get("step")}       # the plan's records with no step
        got = self.search(query_of(text), k=len(rows), only=rows)
        if len(loose) > PLAN_GIVE:                                  # the ones closest to this message
            loose = set([r["id"] for r in got["results"] if r["id"] in loose][:PLAN_GIVE])
        pinned = own + [r for r in mine if r["id"] in loose]
        taken = {r["id"] for r in pinned}
        rest = [r for r in got["results"] if r["id"] not in taken and not (plan and r.get("plan") == plan and not r.get("step"))][:GIVE * 3]
        strong = [r for r in rest if r.get("meaning") is not None and r["meaning"] >= MATCH]
        if got["how"] == WORDS_ONLY:
            strong = [r for r in rest if r.get("wordShare", 0) >= 0.5]
        # the important records of the project come first, whatever the message is about, and take none of the GIVE
        # places (the owner, 2026-12-24: "A. A real mark: shown first in every run and on the Knowledge page")
        marked = sorted((r for r in rows if r.get("important") is True), key=lambda r: (r["type"], r["n"]))[:IMPORTANT_GIVE]
        top = [f"- {r['id']} [{TYPES[r['type']]}] {r['title'][:200]}" for r in marked]
        head = IMPORTANT_HEAD + "\n" + "\n".join(top) + "\n" if top else ""
        give = families([r for r in pinned + strong if r.get("important") is not True], rows)[:GIVE]
        if not give:
            return {"ids": [], "how": got["how"], "block": f"<kb-records>\n{head}</kb-records>" if head else ""}
        lines = []
        for r in give:
            extra = f"; outcome {r['status']}" + (f", why: {r['why']}" if r.get("why") else "") if r["type"] == "att" else ""
            ver = f" v{len(r.get('versions') or [1])}" if len(r.get("versions") or []) > 1 else ""
            part = f" (part of {r['parent']})" if r.get("parent") else ""
            lines.append(f"- {r['id']}{ver} [{TYPES[r['type']]}{extra}] {r['title'][:300]}{part}" + (f" (source: {r['source']})" if r.get("source") else ""))
        block = ("<kb-records>\n" + head + "KB first: these records match this run (the dashboard's knowledge base). Read them before "
                 "you design or build. Never repeat a rejected attempt without a new reason. " + cite +
                 ": how you used it, or why it does not apply. Add what you decide, try or find with "
                 "record_add; look up more with record_query.\n" + "\n".join(lines) + "\n</kb-records>")
        return {"ids": [r["id"] for r in give], "how": got["how"], "block": block}

    def check_cites(self, given: list[str], text: str) -> list[str]:
        """The given ids the text does not cite (empty: all cited)."""
        have = set(cited_ids(text))
        return [g for g in given if g not in have]

    def count_cites(self, ids: list[str]) -> None:
        for rid in ids:
            r = self.get(rid)
            if r:
                self.store.update(f"records/{rid}", {"cited": int(r.get("cited") or 0) + 1})

    # -- F3: the owner's CLAUDE.md sections as versioned rule records ------------------------------------------------
    def sync_rules(self, claude_md: Path, area: str = "global rules") -> dict:
        """Each "## " section of the owner's CLAUDE.md is one rule record (keyed by its heading). A section whose text
        changed makes v(n+1); its owner's words are the section's quoted "The owner's words" lines. Returns
        {"versions": {rule id: n}, "changed": [ids], "new": [ids]}."""
        try:
            md = Path(claude_md).read_text(encoding="utf-8")
        except OSError:
            return {"versions": {}, "changed": [], "new": []}
        have = {r.get("heading"): r for r in self.all("rule") if r.get("heading")}
        out = {"versions": {}, "changed": [], "new": []}
        for head, body in sections(md):
            text = f"{head}\n\n{body}".strip()
            ow = owner_words(body)
            r = have.get(head)
            if r is None:
                rid = self.add("rule", text, words_=ow, source=f"{claude_md} ## {head}", area=area, check=False,
                               extra={"heading": head})
                out["new"].append(rid)
                out["versions"][rid] = 1
                continue
            if r["text"] != text:
                n = len(r.get("versions") or []) + 1
                at = now_iso()
                self.store.update(f"records/{r['id']}", {
                    "versions": (r.get("versions") or []) + [{"v": n, "text": text, "words": ow, "at": at, "by": "CLAUDE.md",
                                                             "note": "section edited in CLAUDE.md"}],
                    "text": text, "title": head, "words": ow, "updatedAt": at})
                self._vec(r["id"], text, ow)
                out["changed"].append(r["id"])
            out["versions"][r["id"]] = len(r.get("versions") or []) + (1 if r["text"] != text else 0)
        return out

    # -- the human copy --------------------------------------------------------------------------------------------
    def human_copy(self, area: str = "") -> str:
        """One markdown page per area, like the BW/VR rules-review.md: every live record by type, its id, version,
        source and the owner's words; superseded and duplicate ones left out."""
        rows = [r for r in self.all() if (not area or r.get("area") == area) and r.get("status") not in ("duplicate", "superseded")]
        out = [f"# Records: {area or 'all areas'} (human copy, {now_iso()[:10]})", "",
               "> Made from the records table; the records are the source. Ids: dec decision, att attempt, les lesson, "
               "rule rule, find finding.", ""]
        for t, name in TYPES.items():
            part = [r for r in rows if r["type"] == t]
            if not part:
                continue
            out += [f"## {name.capitalize()}s ({len(part)})", ""]
            for r in part:
                v = len(r.get("versions") or [1])
                state = f", {r['status']}" if t == "att" else ""
                first = r["text"].split("\n")[0]
                out.append(f"- **{r['id']}** v{v}{state}: {first}" + (f" ({r['source']})" if r.get("source") else ""))
                if r.get("words"):
                    out.append(f"  - the owner: {r['words'][:400]}")
                if r.get("why"):
                    out.append(f"  - why: {r['why']}")
            out.append("")
        return "\n".join(out)

    def topic_page(self, about: str, area: str = "") -> str:
        """One page per việc (the owner, 2026-12-15: "Trang theo việc sinh từ records": "làm"): every record about it,
        found by its words or by meaning, with what it supersedes or was superseded by, what it
        retries and its family. Grouped so an old option is not brought back: decided, rejected, replaced, open,
        accepted, lessons, findings; each with its date, the owner's words, why and source."""
        about = (about or "").strip()
        if not about:
            raise ValueError("say the việc: a few words about it")
        rows = [r for r in self.all() if r.get("status") != "duplicate" and (not area or r.get("area") == area)]
        # a record holding every word of the việc, or as close in meaning as a run's match (MATCH). Measured 2026-12-15 on
        # 1,048 records with 6 short việc ("vé mời", "wrist limit", "office tab"...): their best cosine was 0.59 to 0.77,
        # so MATCH alone found 0 for 4 of 6; every word found 2 to 49, the ones a person would list
        got = self.search(about, k=len(rows), only=rows)
        hit = [r for r in got["results"] if (r.get("meaning") is not None and r["meaning"] >= MATCH) or r.get("wordShare", 0) >= 1.0]
        by_id = {r["id"]: r for r in self.all()}
        pick = {r["id"]: r for r in hit}
        for r in hit:  # the chain: what it replaced, what replaced it, what it retries, its parent and the parent's parts
            ln = r.get("links") or {}
            for rid in [*(ln.get("supersedes") or []), *(ln.get("supersededBy") or []), ln.get("retryOf") or "", r.get("parent") or ""]:
                if rid in by_id:
                    pick.setdefault(rid, by_id[rid])
        groups = [("Decided", lambda r: r["type"] in ("dec", "rule") and r.get("status") == "active"),
                  ("Rejected: do not bring back without a new reason", lambda r: r.get("status") == "rejected"),
                  ("Replaced by a newer record", lambda r: r.get("status") == "superseded"),
                  ("Open attempts", lambda r: r["type"] == "att" and r.get("status") == "open"),
                  ("Accepted attempts", lambda r: r["type"] == "att" and r.get("status") == "accepted"),
                  ("Lessons", lambda r: r["type"] == "les" and r.get("status") == "active"),
                  ("Findings", lambda r: r["type"] == "find" and r.get("status") == "active")]
        out = [f"# {about} ({len(pick)} records, {now_iso()[:10]})", "",
               f"> Made from the records table, the source; found by {got['how']} ({len(hit)} matched, "
               f"{len(pick) - len(hit)} linked to them){f', area {area}' if area else ''}. Newest first.", ""]
        seen = set()
        for name, test in groups:
            part = sorted((r for r in pick.values() if r["id"] not in seen and test(r)), key=lambda r: r.get("updatedAt", ""), reverse=True)
            if not part:
                continue
            seen |= {r["id"] for r in part}
            out += [f"## {name} ({len(part)})", ""]
            for r in part:
                ln = r.get("links") or {}
                v = len(r.get("versions") or [1])
                by = f" → {', '.join(ln['supersededBy'])}" if ln.get("supersededBy") else ""
                out.append(f"- **{r['id']}** v{v} · {(r.get('date') or r.get('createdAt', ''))[:10]} · {r.get('area', 'general')}{by}: "
                           f"{r['text'].split(chr(10))[0]}")
                if r.get("words"):
                    out.append(f"  - the owner: {r['words'][:400]}")
                if r.get("why"):
                    out.append(f"  - why: {r['why']}")
                if ln.get("supersedes"):
                    out.append(f"  - replaces: {', '.join(ln['supersedes'])}")
                if ln.get("retryOf"):
                    out.append(f"  - retries {ln['retryOf']}: {ln.get('newReason') or 'no new reason'}")
                if r.get("source"):
                    out.append(f"  - source: {r['source']}")
            out.append("")
        if not pick:
            out.append("No record matches this việc.")
        return "\n".join(out)

    def areas(self) -> list[str]:
        return sorted({r.get("area", "general") for r in self.all()})

    def answer(self, body: dict) -> dict:
        """The page's asks through the file viewer (POST /text): {"records": query, "type"}, {"recordsCopy": area} or
        {"recordsTopic": việc, "area"}."""
        if "recordsTopic" in body:
            return {"text": self.topic_page(str(body.get("recordsTopic") or ""), str(body.get("area") or ""))}
        if "recordsCopy" in body:
            area = str(body.get("recordsCopy") or "")
            return {"area": area, "text": self.human_copy(area), "areas": self.areas()}
        got = self.search(str(body.get("records") or ""), str(body.get("type") or ""), 30)
        return {"how": got["how"], "results": [{k: r.get(k) for k in ("id", "meaning", "wordShare")} for r in got["results"]]}


KB_HOOK_CITE = "In your reply, cite each id you used, or say why it does not apply"


def kb_hook(stdin=None, stdout=None, embed_timeout: float = 8) -> None:
    """The KB hook for terminal sessions (UserPromptSubmit; the owner, 2026-12-15: "Hook KB cho phiên terminal": "làm
    ngay"). The records that match the prompt go to the session as added context, as a dashboard run gets them
    (gate_for_run). A dashboard run's prompt already holds its <kb-records> block: then nothing is added. The hook never
    stops a prompt: any failure (no database, Ollama off) adds nothing."""
    import json
    import sys

    stdin, stdout = stdin or sys.stdin.buffer, stdout or sys.stdout.buffer
    try:
        d = json.loads(stdin.read().decode("utf-8") or "{}")
        prompt, sid = str(d.get("prompt") or ""), str(d.get("session_id") or "")
        _given_write(sid, [])  # a new prompt: the last prompt's ids are no longer asked for
        if not prompt.strip() or "<kb-records>" in prompt:
            return
        from .config import Config
        from .store import open_store

        rec = Records(open_store(Config.load()), lambda t, k="document": ollama_embed(t, k, timeout=embed_timeout), by="kb-hook")
        got = rec.gate_for_run(prompt, cite=KB_HOOK_CITE)
        block = got["block"]
        _given_write(sid, got["ids"])  # the Stop hook checks the reply cites them (kb_stop)
    except (Exception, SystemExit):  # noqa: BLE001: the prompt always goes on
        return
    if block:
        stdout.write(json.dumps({"hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext": block}}).encode("utf-8"))
        stdout.flush()


def _given_file(sid: str) -> Path | None:
    import re as _re

    if not sid or not _re.fullmatch(r"[\w-]{1,80}", sid):
        return None
    from .config import data_dir

    return data_dir() / "kb-hook" / f"{sid}.json"


def _given_write(sid: str, ids: list[str]) -> None:
    import json

    f = _given_file(sid)
    if f is None:
        return
    if not ids:
        f.unlink(missing_ok=True)
        return
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({"ids": ids, "at": now_iso()}), encoding="utf-8")


def kb_stop(stdin=None, stdout=None) -> None:
    """The Stop hook for terminal sessions (the owner, 2026-12-15, review 003d1f20: "add the stop hook"): the reply to a
    prompt that got KB records must cite each id, as check_cites does for a dashboard step_update. A reply that misses
    some is sent back once with the missing ids; the second stop (stop_hook_active) always goes, so it never loops.
    Any failure lets the stop go."""
    import json
    import sys

    stdin, stdout = stdin or sys.stdin.buffer, stdout or sys.stdout.buffer
    try:
        d = json.loads(stdin.read().decode("utf-8") or "{}")
        f = _given_file(str(d.get("session_id") or ""))
        if f is None or not f.is_file():
            return
        given = json.loads(f.read_text(encoding="utf-8")).get("ids") or []
        f.unlink(missing_ok=True)  # asked once per prompt
        if d.get("stop_hook_active") or not given:
            return
        reply = str(d.get("last_assistant_message") or "")
        if not reply and d.get("transcript_path"):
            from .texts import NO_CAP, turns_of

            turns = turns_of(Path(d["transcript_path"]), NO_CAP)
            reply = turns[-1]["text"] if turns else ""
        missing = [g for g in given if g not in set(cited_ids(reply))]
    except Exception:  # noqa: BLE001: the stop always goes on a failure
        return
    if missing:
        stdout.write(json.dumps({"decision": "block", "reason": (
            f"KB check: your reply does not cite {', '.join(missing)} (the records this prompt got). Add one short line per "
            "id: how you used it, or why it does not apply. Change nothing else.")}).encode("utf-8"))
        stdout.flush()


def families(ranked: list[dict], rows: list[dict]) -> list[dict]:
    """ranked, strongest first, with at most FAMILY parts per family, and a parent left out when any of its live parts
    is in ranked (the parts are the precise lines; the run sees "part of <parent>" beside them)."""
    has = {r.get("parent") for r in ranked if r.get("parent")}
    live = {r["id"] for r in rows}
    out, count = [], {}
    for r in ranked:
        fam = r.get("parent")
        if not fam:
            if r["id"] not in has:
                out.append(r)
            continue
        if fam not in live:
            out.append(r)
            continue
        count[fam] = count.get(fam, 0) + 1
        if count[fam] <= FAMILY:
            out.append(r)
    return out


# -- the one-time import ------------------------------------------------------------------------------------------
_SEC = re.compile(r"^## (.+)$", re.M)
_OWNER = re.compile(r"The owner's words \(([^)]*)\):\s*(.+?)(?=\n\n|\n\d+\. |\Z)", re.S)


def sections(md: str) -> list[tuple[str, str]]:
    marks = list(_SEC.finditer(md))
    return [(m.group(1).strip(), md[m.end():(marks[i + 1].start() if i + 1 < len(marks) else len(md))].strip())
            for i, m in enumerate(marks)]


def owner_words(body: str) -> str:
    return " / ".join(f"({d}) {' '.join(w.split())}" for d, w in _OWNER.findall(body))


def _cells(line: str) -> list[str]:
    return [c.strip() for c in line.strip().strip("|").split("|")]


_BULLET = re.compile(r"^- (\d{4}-\d{2}-\d{2}), the owner((?: \(.*?\))?): (.+)$")
_MEANS = re.compile(r"\s(?:Meaning|Means|What it means): ")
_QUOTED = re.compile(r'"([^"]{12,})"')


def feedback_rows(path: Path) -> list[dict]:
    """The rows of an owner feedback log, any of the forms on this PC (the fourth, a bullet '- YYYY-MM-DD, the owner
    (where): "..." Meaning: ...', is the form of the logs since 2026-11; measured 2026-12-22: the dashboard log held 565
    such rows and 89 of the older paragraph form, and only the 89 were read):
    a table | Date | Owner's words | Good/bad | What it means |; dated "## YYYY-MM-DD" headings over a table
    | Owner's words | Good/bad | What it means |; or paragraphs "YYYY-MM-DD, the owner: "..." / What it means: ...".
    Each: {date, words, kind, means, line}."""
    lines = Path(path).read_text(encoding="utf-8").splitlines()
    out, day = [], ""
    for i, line in enumerate(lines, 1):
        h = re.match(r"^## (\d{4}-\d{2}-\d{2})", line)
        if h:
            day = h.group(1)
            continue
        if line.startswith("|") and not re.match(r"^\|\s*-", line):
            c = _cells(line)
            if re.match(r"\d{4}-\d{2}-\d{2}", c[0]) and len(c) >= 4:
                out.append({"date": c[0][:10], "words": c[1], "kind": c[2], "means": " | ".join(c[3:]), "line": i})
            elif day and len(c) >= 3 and c[0] not in ("Owner's words", "Date"):
                out.append({"date": day, "words": c[0], "kind": c[1], "means": " | ".join(c[2:]), "line": i})
            continue
        b = _BULLET.match(line)
        if b:
            rest, means = b.group(3).strip(), ""
            cut = _MEANS.search(rest)
            if cut:
                rest, means = rest[:cut.start()].strip(), rest[cut.end():].strip()
            else:
                for nxt in lines[i:i + 3]:
                    m = re.match(r"^\s+(?:Meaning|Means|What it means): (.+)$", nxt)
                    if m:
                        means = m.group(1).strip()
                        break
            out.append({"date": b.group(1), "words": ((b.group(2) or "").strip() + " " + rest).strip(), "kind": "feedback",
                        "means": means, "line": i, "bullet": True})
            continue
        p = re.match(r"^(\d{4}-\d{2}-\d{2}), the owner: (.+)$", line)
        if p:
            means = ""
            for nxt in lines[i:i + 4]:
                if nxt.startswith("What it means:") or nxt.startswith("Done:"):
                    means = (means + " " + nxt).strip()
            out.append({"date": p.group(1), "words": p.group(2).strip(), "kind": "feedback", "means": means, "line": i})
    return out


def import_feedback(rec: Records, path: Path, area: str, project: str = "", same: list | None = None, dry: bool = False) -> tuple[int, int]:
    """Each row is a decision record (dec): the owner's words word for word, the kind and meaning as written. Rows
    already imported (same file and words) are skipped; so is a bullet row whose first quoted sentence stands, with its
    date, in a record stored before this import began (a session wrote that row into the KB by hand): same collects
    [line, the record it matched]. dry: counts only, nothing is written. (made, skipped)."""
    made = skipped = 0
    before = [r for r in rec.all() if r.get("status") != "duplicate"]
    have = {r.get("importKey") for r in before if r["type"] == "dec"}
    by_date: dict[str, list[tuple[str, str]]] = {}
    for r in before:
        blob = r.get("text", "") + " " + r.get("words", "")
        for d in set(re.findall(r"\d{4}-\d{2}-\d{2}", blob[:400])) | ({r["date"]} if r.get("date") else set()):
            by_date.setdefault(d, []).append((r["id"], blob))
    for row in feedback_rows(path):
        k = key_of(str(path), row["words"], row["date"])
        if k in have:
            skipped += 1
            continue
        q = _QUOTED.search(row["words"]) if row.get("bullet") else None
        hit = next((rid for rid, blob in by_date.get(row["date"], []) if q.group(1) in blob), None) if q else None
        if hit:
            skipped += 1
            if same is not None:
                same.append([row["line"], hit])
            continue
        if dry:
            made += 1
            continue
        rec.add("dec", row["means"] or row["words"], words_=f"({row['date']}) {row['words']}", source=f"{path}:{row['line']}",
                area=area, check=False, extra={"importKey": k, "kind": row["kind"], "date": row["date"],
                                              **({"project": project} if project else {})})
        have.add(k)
        made += 1
    return made, skipped


_IMPORT_LOCK = __import__("threading").Lock()


def import_new_rows(rec: Records, state_file: Path | None = None, dry: bool = False) -> dict:
    """The new rows of every feedback log the KB already holds rows of (the owner, 2026-12-22, on "Importer reads the
    bullet log format, and runs after each new log row": "build and push"). Called before each run (runs.py kb_first):
    a log whose size and time did not change since its last import is not read. A row goes to the area and project
    most of that log's records have. {log: [made, skipped]} for the logs read."""
    import collections
    import json

    from .config import data_dir

    f = state_file or data_dir() / "kb-import.json"
    with _IMPORT_LOCK:
        try:
            seen = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            seen = {}
        logs: dict[str, list[dict]] = {}
        for r in rec.all("dec"):
            src = re.sub(r":\d+$", "", r.get("source") or "")
            if r.get("importKey") and src.lower().endswith(".md"):
                logs.setdefault(src, []).append(r)
        out = {}
        for src, rs in logs.items():
            try:
                st = Path(src).stat()
            except OSError:
                continue
            mark = [st.st_size, int(st.st_mtime)]
            if seen.get(src) == mark:
                continue
            top = lambda key: collections.Counter(r.get(key) or "" for r in rs).most_common(1)[0][0]
            out[src] = list(import_feedback(rec, Path(src), top("area") or "general", top("project"), dry=dry))
            if not dry:
                seen[src] = mark
        if out and not dry:
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(json.dumps(seen, indent=1), encoding="utf-8")
        return out


def import_lessons(rec: Records, store) -> tuple[int, int]:
    """Each plan's current lessons (part 4) as lesson records, applying to that plan."""
    made = skipped = 0
    have = {r.get("importKey") for r in rec.all("les")}
    for plan in store.find("plans"):
        pid = plan.get("id")
        v = store.get(f"planVersions/{pid}_v{plan.get('current', 0)}") or {}
        for x in (v.get("parts") or {}).get("lessons") or []:
            if not isinstance(x, dict) or not x.get("lesson"):
                continue
            k = key_of(pid, x["lesson"])
            if k in have:
                skipped += 1
                continue
            why = "taught by: " + str(x.get("taughtBy") or "") + (f"; applied in: {x['appliedIn']}" if x.get("appliedIn") else "")
            rec.add("les", x["lesson"], why=why, source=f"plan {pid} v{plan.get('current', 0)} lessons",
                    area=plan.get("workType") or "general", plan=pid, check=False, extra={"importKey": k})
            have.add(k)
            made += 1
    return made, skipped


# -- the measured lines ---------------------------------------------------------------------------------------------
def calibrate(rec: Records, same_pairs: list[tuple[str, str]], sample: int = 4000, seed: int = 7) -> dict:
    """The cosine of labelled same-fact pairs, and of random pairs of different records (the unrelated base). DUP
    must sit above the unrelated pairs and at or below the same-fact pairs; MATCH is the unrelated 95th percentile."""
    import random

    vecs = rec._vecs()
    same = [round(dot(vecs[a], vecs[b]), 4) for a, b in same_pairs if a in vecs and b in vecs]
    ids = sorted(vecs)
    rnd = random.Random(seed)
    base = []
    for _ in range(sample):
        a, b = rnd.sample(ids, 2)
        base.append(dot(vecs[a], vecs[b]))
    base.sort()
    pct = lambda p: round(base[min(len(base) - 1, int(p * len(base)))], 4)
    return {"records": len(ids), "samePairs": len(same), "same": same, "sameMin": min(same) if same else None,
            "unrelatedPairs": len(base), "unrelatedP50": pct(0.5), "unrelatedP95": pct(0.95), "unrelatedP99": pct(0.99),
            "unrelatedP999": pct(0.999), "unrelatedMax": round(base[-1], 4)}
