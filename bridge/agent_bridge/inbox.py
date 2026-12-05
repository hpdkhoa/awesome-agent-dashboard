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
from .plandata import (  # noqa: F401
    PARTS, KINDS, NO_PLAN_CHANGE, STEP_STATES, PHASES, PLAN_FORMAT, format_of, check_example, clean_svg,
    clean_example, _lines, parts_markdown, HARNESS_KINDS, clean_harness, item_hash, harness_split, PART_LIMITS, fit,
    refuse_loss, apply_patch, clean_parts, STEP_TEXT, step_text_hash, number_steps, step_v, BOARD_SHAPE,
    MATERIAL_KINDS, _VER, _SEP, material_family, clean_materials, SRC_PARTS, SRC_RECORD, STEP_ID, SRC_FILE,
    src_quote, src_kind, board_line, check_sources, clean_board, clean_glossary, clean_step_cards, clean_idea_groups,
    NO_BOARD, board_markdown
)


from .reportdata import (  # noqa: F401
    now_iso, REPORT_FIELDS, clean_report, report_text, item_files, missing_changes, QUOTE_MAX, QUOTE_GAP, norm_text,
    file_text, quote_misses, missing_quotes, clean_changes, WRITTEN_KINDS, WRITTEN_MAX, missing_written,
    clean_written, REPORT_STATUS, REPORT_LISTS, clean_result_report, review_questions, review_waits, parent_of,
    parents_of, parent_note, SAYS_DONE, SAYS_FAILED, review_verdict, CANCELLED, settle_review
)


class Inbox:
    """Inbox operations on any store with get, update, put_many and where (Firestore, or a fake in tests)."""

    def __init__(self, store, machine: str, roots: list[tuple[str, str]], session_id: str, cwd: str, push=None):
        self.store, self.machine, self.roots = store, machine, roots
        self.session_id, self.cwd = session_id or "unknown", cwd
        # a push.Pusher: tells the owner's phone about each question, suggestion, result and plan version (the owner's
        # choice, 2026-11-01, "do #1 and #2"); approvals push from inbox_approve with the call in the body
        self.push = push
        self.next_run = None  # the claims' next run number of a step (claims.py), set by the server
        self.last_result: dict | None = None  # the result the last step report went to (results.py)
        self.beats = 0  # the heartbeat is made once; after that it is only updated, so a deleted one stays deleted
        # the items an inbox_ask / inbox_wait of this session polls right now, written with each beat as waitingOn: the
        # bridge holds an answer back only while the session really polls (deliver.is_polling); a session that is merely
        # running (a turn, a background job keeping the process alive) gets its answers as a message after the run
        # (2026-11-22: an answer stayed "answered" for hours while the session's process stayed up without polling)
        self.waiting: dict[str, int] = {}
        # the reviews whose answers this session took live (parent_of): its next result updates them
        self.parents: list[str] = []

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
                   harness: list | None = None) -> str:
        """parts: the six parts of v1. source: the id of the dashboard command that read a session for this plan.
        A new plan starts in the latest format, the six parts (the owner's words, 2026-11-07: "make sure that any new
        plan will goes witb the latest version of plan"): a plan with text only is refused."""
        if (self.running_command() or {}).get("forkPlan"):
            raise ValueError("The fork is open already: post its version with plan_version. Nothing was opened.")
        if parts is None:
            raise ValueError("A new plan starts in the latest format: give the six parts (goal, summary, rules, "
                             "lessons, leftover, steps). A plan with text only is no longer opened.")
        plan_id = uuid.uuid4().hex[:20]
        doc = {
            "id": plan_id, "title": redact(title, 200), "sessionId": self.session_id, "machine": self.machine,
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
        if self.push is not None:
            self.push.notify(f"Plan v{n}: {plan.get('title', '')}", note or "New version.", f"/?plan={plan_id}", f"plan-{plan_id}")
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
        from .stepcheck import CHECKING, auto_tick, propose, queue, ticked
        if check_command.strip():
            propose(self.store, plan_id, step_id, check_command.strip())
        if state == "done":
            auto_tick(self.store, plan_id, step_id)  # C: the plan's Auto-tick switch (default off)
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
             recommended: int | None = None, files: list[str] | None = None, extra: dict | None = None) -> str:
        item_id = uuid.uuid4().hex[:20]
        extra = dict(extra or {})
        if kind == "question" and "planId" not in extra:
            plan, step = self.asking_on()
            if plan:
                extra.update(planId=plan["id"], round=int(plan.get("current", 0)))
                if step:
                    extra["stepId"] = step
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
        self.store.put_many({f"inbox/{item_id}": {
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
            "createdAt": now_iso(),
            "answer": None,
            **extra,
        }})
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
        if not old:
            return self.post("result", title, text, files=files, extra=ex), 1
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
        versions = list(old.get("versions") or []) + [
            {**{k: old.get(k) for k in keep}, "at": old.get("editedAt") or old.get("createdAt"), "n": int(old.get("version") or 1)}]
        n = len(versions) + 1
        ex.pop("route", None)
        self.store.update(f"inbox/{old['id']}", {
            **ex, "title": redact(title, 200), "text": redact(text, 4000), "files": [redact(f, 300) for f in files or []],
            "status": "open", "verdict": None, "answer": None, "deliveredAt": None, "deliveredVia": None, "commandId": None, "waitReason": None,
            "sendNow": False, "error": None, "sessionId": self.session_id, "machine": self.machine, "cwd": self.cwd, "editedAt": at,
            "version": n, "versions": versions[-20:]})
        if plan_id:
            self.store.update(f"plans/{plan_id}", {"updatedAt": at})
        if self.push is not None:
            first = next((line for line in text.splitlines() if line.strip()), "")
            self.push.notify(f"Result edited (v{n}): {title}", first[:200] or title, f"/?item={old['id']}", old["id"])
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
        if item.get("status") != "open":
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
        batch = uuid.uuid4().hex[:12]
        return [self.post("question", q.get("title") or q.get("text", "")[:80], q.get("text", ""), q.get("options"),
                          q.get("recommended"), q.get("files"), extra={**(q.get("extra") or {}), **({"via": via} if via else {}),
                                                       "batchId": batch, "batchIndex": k, "batchSize": len(questions)})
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
        if item.get("status") != "open":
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


from .replies import (  # noqa: F401
    approval_reply, same_title, WAITING, repeat_of, differ_note, answer_text, _answer_text, open_ask, ask_back_text
)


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


if __name__ == "__main__":
    from .inboxserver import server

    server()
