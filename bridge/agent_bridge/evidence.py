"""8. Evidence: pictures that show each done step working (the owner's words, 2026-11-12: "I need the plan when done
will have an evidence section after result section, which capture the evidence of done for each step, this section
will have two flows: first is when done each step will add the evidence auto, second is I will have a button to manual
generate the evidence and another button to do the auto check from LLM side"; notes: "I want to have the image
evidences, not text", "I want to see the feature, the visual, the evidence"; picks: "Attach, else picture run",
"Fresh one-off run", "Mark only").

One record per step, planEvidence/<plan id>_<step id>:
  sets: the picture sets, newest first (KEEP_SETS): {at, by "report" | "run", trigger "done" | "button", runId,
        stepVersion, pictures: [absolute paths]}.
  state: "idle", "queued" or "running"; what: "pictures" or "check" while busy; error: the last refusal or failure.
  check: the last LLM check: {at, runId, set (the set's at), overall pass | fail | unclear, pictures: [{path, verdict,
         why}], note, findings}. Mark only: the step's state never changes.
  findings (F5, plan bf73af63, the step: "extend the evidence LLM check: findings list, each confirmed / rejected /
         fixed with a reason"; the method from rules-review.md: "Validate each finding first, fix every confirmed one
         ... and record each disposition"): [{id f1.., text, picture, disposition confirmed | rejected | fixed, why,
         raised (the check's at that first listed it), at}]. The check run lists what it finds wrong or missing in the
         pictures and validates each one first: confirmed (real) or rejected (not real), with the reason. The next check
         gets the last check's confirmed findings: fixed when its pictures show the fix, else confirmed again, or
         rejected; findings it does not mention stay as they were. Rejected and fixed ones are kept, never asked again.

Flow 1, auto: a done report (step_update) attaches picture paths (evidence=); the ones that exist and are pictures
make a set. None attached, or none found: the bridge starts a picture run.
Flow 2, buttons: Generate evidence (a picture run) and LLM check (a check run) on the page.
Both runs are fresh one-off claude runs (--no-session-persistence) in the plan's folder: a picture run saves its
pictures under .plan_data/<plan id>/evidence/<step id>/<run id>/ and the bridge takes every picture found there; a
check run reads the last set's pictures and ends with one JSON line, which the bridge keeps as the marks.
"""
from __future__ import annotations

import json
import os
import re
import uuid
from pathlib import Path

from . import results
from .copies import cwd_for
from .inbox import now_iso
from .redact import redact

IMAGE_EXT = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".avif", ".svg"}
KEEP_SETS = 10
MAX_PICTURES = 24
BUSY = ("queued", "running")
VERDICTS = ("pass", "fail", "unclear")
DISPOSITIONS = ("confirmed", "rejected", "fixed")
MAX_FINDINGS = 30
LOST_TRIES = 2  # a check lost to a bridge end is asked again this many times, then the owner is asked


def evidence_dir(cwd: str, plan_id: str, step_id: str, run_id: str) -> Path:
    return Path(cwd) / ".plan_data" / plan_id / "evidence" / step_id / run_id


def pictures(paths, cwd: str) -> list[str]:
    """The given paths that are pictures and exist, absolute (a relative path is read from the plan's folder)."""
    out: list[str] = []
    for p in paths or []:
        p = str(p or "").strip().strip("`'\"")
        if not p:
            continue
        full = Path(p) if os.path.isabs(p) else Path(cwd or ".") / p
        if full.suffix.lower() in IMAGE_EXT and full.is_file():
            s = str(full.resolve())
            if s not in out:
                out.append(s)
    return out[:MAX_PICTURES]


def found_in(folder: Path) -> list[str]:
    """Every picture a picture run saved in its folder, by name."""
    if not folder.is_dir():
        return []
    return sorted(str(f.resolve()) for f in folder.rglob("*") if f.is_file() and f.suffix.lower() in IMAGE_EXT)[:MAX_PICTURES]


def add_set(store, plan_id: str, step_id: str, pics: list[str], by: str, trigger: str, run_id: str = "",
            step_version: int | None = None, rid: str = "") -> None:
    path = f"planEvidence/{plan_id}_{step_id}"
    old = store.get(path) or {}
    s = {"at": now_iso(), "by": by, "trigger": trigger, "runId": run_id, "pictures": pics, **({"resultId": rid} if rid else {})}
    if step_version is not None:
        s["stepVersion"] = step_version
    sets = ([s] + list(old.get("sets") or []))[:KEEP_SETS]
    store.put_many({path: {**old, "id": f"{plan_id}_{step_id}", "planId": plan_id, "stepId": step_id, "sets": sets,
                           "state": "idle", "what": None, "error": None, "updatedAt": now_iso()}})


def queue(store, plan: dict, step_id: str, what: str, trigger: str, machine: str, rid: str = "") -> str:
    """Asks the plan's machine for a picture run or a check run. Returns the command id."""
    pid = plan["id"]
    cid = uuid.uuid4().hex[:20]
    store.put_many({f"commands/{cid}": {"id": cid, "action": "evidence", "what": what, "machine": plan.get("machine") or machine,
                                        "planId": pid, "stepId": step_id, "trigger": trigger, "status": "new",
                                        "folder": plan.get("cwd", ""), "createdAt": now_iso(),
                                        **({"resultId": rid} if rid else {})}})
    path = f"planEvidence/{pid}_{step_id}"
    old = store.get(path) or {}
    store.put_many({path: {**old, "id": f"{pid}_{step_id}", "planId": pid, "stepId": step_id, "state": "queued",
                           "what": what, "error": None, "updatedAt": now_iso()}})
    return cid


def on_done(store, plan: dict, step_id: str, attached, step_version: int, machine: str, rid: str = "") -> str:
    """Flow 1 (the owner's pick "Attach, else picture run"): the report's pictures, else a picture run."""
    pics = pictures(attached, cwd_for(store, plan, rid))
    if pics:
        add_set(store, plan["id"], step_id, pics, "report", "done", step_version=step_version, rid=rid)
        return f"{len(pics)} pictures from the report"
    queue(store, plan, step_id, "pictures", "done", machine, rid)
    return "no pictures attached: picture run queued"


def _step(plan_v: dict, step_id: str) -> dict:
    return next((s for s in (plan_v.get("parts") or {}).get("steps") or [] if s.get("id") == step_id), {})


def picture_prompt(plan: dict, step: dict, reply: str, folder: Path) -> str:
    return (
        f"Take the evidence pictures for step {step.get('id')}: {step.get('title', '')} of the plan \"{plan.get('title', '')}\".\n"
        f"The step's check: {step.get('check', '')}\n"
        f"The step's last report:\n<report>\n{reply[:4000]}\n</report>\n\n"
        "The owner wants to see the feature itself working, as pictures, not text. Open the real thing the step built "
        "and take pictures of it: a web page or app as screenshots (desktop width and 390 px phone width when it is a "
        "page), a 3D result as renders, a command line tool as a screenshot of its real run. Each picture shows one "
        "thing the check asks for, with a marker and its number on it when it reports a pass or a fail.\n"
        f"Save every picture as a PNG in this folder (make it): {folder}\n"
        "Change no project file; write only in that folder. When you cannot take a picture, say why in one line.\n"
        "End with the list of the pictures you saved, one path per line."
    )


def open_findings(check: dict | None) -> list[dict]:
    """The last check's confirmed findings: the next check gives each a disposition again."""
    return [f for f in (check or {}).get("findings") or [] if f.get("disposition") == "confirmed"]


def check_prompt(plan: dict, step: dict, pics: list[str], last: dict | None = None, block: str = "") -> str:
    goal = ((plan.get("_v") or {}).get("parts") or {}).get("goal", "")
    prior = open_findings(last)
    old = ("The last check's confirmed findings, each needs a disposition again: fixed (these pictures show it solved), "
           "confirmed (still there) or rejected (it was wrong), with the reason:\n"
           + "\n".join(f"- {f['id']}: {f.get('text', '')}" for f in prior) + "\n") if prior else ""
    return (
        f"Check the evidence pictures of step {step.get('id')}: {step.get('title', '')}.\n"
        f"The plan's goal: {str(goal)[:1500]}\n"
        f"The step's check: {step.get('check', '')}\n"
        + block +
        "Read each picture below with the Read tool: what does it show of the check? pass = it shows it, fail = it shows "
        "the step is not done, unclear = it cannot tell.\n"
        + "\n".join(f"- {p}" for p in pics)
        + "\nFindings: list each thing you find wrong or missing in the pictures against the step's check. Validate each "
        "finding first: look at the picture again; confirmed = it is real, rejected = it is not (say why). One finding per "
        "problem; none when the pictures show nothing wrong.\n"
        + old
        + "Change nothing. End your answer with one line of JSON only: "
        '{"overall": "pass|fail|unclear", "pictures": [{"path": "...", "verdict": "pass|fail|unclear", "why": "a few words"}], '
        '"note": "what is missing, a few words", "lines": [{"id": "its id", "line": "the line", "by": "picture|owner", '
        '"verdict": "pass|fail|unclear", "why": "what shows it, or what proof is missing"}], "findings": [{"id": "an id listed above, or empty for a new one", '
        '"text": "the problem, a few words", "picture": "its path or empty", "disposition": "confirmed|rejected|fixed", '
        '"why": "the reason, a few words"}]}'
    )


def merge_findings(given, last: dict | None, at: str) -> list[dict]:
    """The check's findings joined with the last check's. An old id keeps its text and raised time and takes the new
    disposition and reason; a new finding gets the next id (a new one marked fixed is kept as confirmed: there was
    nothing listed to fix); old findings the check left out stay as they were."""
    old = [dict(f) for f in (last or {}).get("findings") or [] if isinstance(f, dict) and f.get("id")]
    by_id = {f["id"]: f for f in old}
    n = max([int(m.group(1)) for f in old if (m := re.fullmatch(r"f(\d+)", str(f["id"])))] or [0])
    out = list(old)
    for g in given or []:
        if not isinstance(g, dict):
            continue
        d = str(g.get("disposition", "")).lower()
        d = d if d in DISPOSITIONS else "confirmed"
        why = redact(str(g.get("why", "")), 300)
        gid = str(g.get("id", "")).strip()
        if gid in by_id:
            by_id[gid].update({"disposition": d, "why": why, "at": at})
            continue
        text = redact(str(g.get("text", "")), 300)
        if not text:
            continue
        n += 1
        f = {"id": f"f{n}", "text": text, "picture": str(g.get("picture", "") or ""),
             "disposition": "confirmed" if d == "fixed" else d, "why": why, "raised": at, "at": at}
        by_id[f["id"]] = f
        out.append(f)
    return out[-MAX_FINDINGS:]


def parse_marks(text: str, pics: list[str], last: dict | None = None, at: str = "") -> dict | None:
    """The last JSON object in the check run's answer, cleaned, its findings joined with the last check's; None when
    there is none."""
    for m in reversed(list(re.finditer(r"\{.*\}", text or ""))):
        try:
            j = json.loads(m.group(0))
        except ValueError:
            continue
        if not isinstance(j, dict) or "overall" not in j:
            continue
        rows = []
        for r in j.get("pictures") or []:
            if isinstance(r, dict):
                v = str(r.get("verdict", "")).lower()
                rows.append({"path": str(r.get("path", "")), "verdict": v if v in VERDICTS else "unclear",
                             "why": redact(str(r.get("why", "")), 300)})
        o = str(j.get("overall", "")).lower()
        from .proof import marks_lines, overall
        lines = marks_lines(j.get("lines"))
        return {"overall": overall(lines, o if o in VERDICTS else "unclear"), "lines": lines, "pictures": rows, "note": redact(str(j.get("note", "")), 500),
                "findings": merge_findings(j.get("findings"), last, at or now_iso())}
    return None


class Evidence:
    """The bridge side: starts the picture and check runs (fresh one-off claude runs) and keeps what they give."""

    def __init__(self, runs):
        self.runs = runs  # runs.Runs: spawn, store, roots, claude, mode, run_with

    def start(self, c: dict) -> str:
        from .runs import NO_CLI, folder_ok, start_command
        from .planfrom import NO_EDITS
        r, store = self.runs, self.runs.store
        cid, pid, sid, what = c["id"], str(c.get("planId") or ""), str(c.get("stepId") or ""), c.get("what")
        plan = store.get(f"plans/{pid}") or {}
        path = f"planEvidence/{pid}_{sid}"
        rec = store.get(path) or {}
        v = store.get(f"planVersions/{pid}_v{plan.get('current', 0)}") or {}
        step = _step(v, sid)
        sets, rid = rec.get("sets") or [{}], str(c.get("resultId") or "")
        home = plan.get("cwd", "")
        cwd = cwd_for(store, plan, rid)  # the run's own copy (copies.py), else the plan's folder
        # the pictures of the result this check is for; another run of the step may have added a newer set
        last = next((x for x in sets if rid and x.get("resultId") == rid), sets[0])
        pics = [p for p in last.get("pictures") or [] if os.path.isfile(p)]
        why = ("No such plan." if not plan else f"Plan v{plan.get('current', 0)} has no step {sid}." if not step
               else "Not a picture run or a check run." if what not in ("pictures", "check")
               else "The plan's folder is not inside a work folder on this machine." if not (home and os.path.isdir(home) and folder_ok(home, r.roots))
               else NO_CLI if not r.claude
               else "No pictures to check yet: Generate evidence first." if what == "check" and not pics
               else "")
        if why:
            store.update(f"commands/{cid}", {"status": "failed", "endedAt": now_iso(), "error": why})
            store.put_many({path: {**rec, "id": f"{pid}_{sid}", "planId": pid, "stepId": sid, "state": "idle", "what": None,
                                   "error": why, "updatedAt": now_iso()}})
            if what == "check" and plan:
                self._gate({**plan, "id": pid}, sid, "refused", f"The LLM check of the pictures could not run: {why}", rid)
            return f"{cid}: evidence refused, {why}"
        if what == "pictures":
            sv = results.read(store, pid, sid, rid)
            reply = ((sv.get("versions") or [{}])[-1]).get("reply", "")
            folder = evidence_dir(cwd, pid, sid, cid)
            prompt, extra = picture_prompt(plan, step, reply, folder), []
            fields = {"evidenceDir": str(folder)}
        else:
            from .proof import changed_files, mine, prompt_block
            sv = results.read(store, pid, sid, rid)
            since = ((sv.get("versions") or [{}])[-1]).get("at", "")
            chk = store.get(f"planChecks/{pid}_{sid}") or {}
            run = chk.get("last") or {}  # only a check run on this report
            chk = chk if run.get("at", "") >= since and run.get("resultId", "") in ("", rid) else None
            files = changed_files(cwd, (store.get(f"planResults/{rid}") or {}).get("files") if rid else [])
            block = prompt_block(mine(store, pid, sid, rid), sv, chk, files)
            prompt, extra = check_prompt({**plan, "_v": v}, step, pics, rec.get("check"), block), ["--disallowedTools", NO_EDITS]
            fields = {"checkedSet": last.get("at"), "checkedPictures": pics}
        session, mode = str(uuid.uuid4()), r.mode()
        model, effort = r.run_with(c)
        cmd = start_command(r.claude, prompt, session, mode, model, effort, keep=False) + extra
        p = r._spawn(cid, cmd, cwd)
        store.update(f"commands/{cid}", {"status": "running", "sessionId": session, "pid": p.pid, "startedAt": now_iso(),
                                         "permissionMode": mode, "model": model, "effort": effort, "noSession": True,
                                         "workType": f"evidence {what} · step {sid}", **fields})
        store.update(path, {"state": "running", "what": what, "error": None, "updatedAt": now_iso()})
        return f"{cid}: evidence {what} run for {pid} {sid}"

    def recover(self) -> list[str]:
        """The bridge's start (the owner, 2026-12-01, 6: "a lost check is asked again"): a check or picture run the last
        end cut. Every step still waiting for the LLM check, with no check on its way, is checked again, LOST_TRIES
        times at most; then the owner is asked."""
        from .proof import advance, mine as mine_proof
        r, log = self.runs, []
        store = r.store

        def mine(pid, sid):
            return sorted((c for c in store.where("commands", "planId", pid) if c.get("action") == "evidence"
                           and c.get("stepId") == sid), key=lambda c: c.get("createdAt", ""))

        def going(c):  # paused: it continues at the reset or with Continue
            return c.get("status") in ("new", "running") or c.get("status") == "paused" and not c.get("continuedBy") and c.get("autoContinue")

        def here(plan):
            return plan and (plan.get("machine") or r.machine) == r.machine and plan.get("status") != "closed"

        for state in BUSY:
            for rec in store.where("planEvidence", "state", state):
                pid, sid = rec.get("planId", ""), rec.get("stepId", "")
                if (store.get(f"plans/{pid}") or {}).get("machine", r.machine) == r.machine and not any(going(c) for c in mine(pid, sid)):
                    store.update(f"planEvidence/{pid}_{sid}", {"state": "idle", "what": None, "updatedAt": now_iso(),
                                 "error": "The run was lost when the bridge stopped."})
        rows = [(d, d["id"]) for d in store.where("planResults", "state", "checking")]
        rows += [(d, "") for d in store.where("planSteps", "state", "checking") if not d.get("resultId")]
        for d, rid in rows:
            pid, sid = d.get("planId", ""), d.get("stepId", "")
            plan = store.get(f"plans/{pid}") or {}
            last = ((d.get("versions") or [{}])[-1] or {})
            shown = results.step_doc(store, pid, sid)
            d_proof = mine_proof(store, pid, sid, rid)
            if not here(plan) or (last.get("receiptBy") != "pictures" and not d_proof) or (rid and shown.get("resultId") != rid and shown.get("state") == "done"):
                continue
            from .stepgate import open_gate
            cs = mine(pid, sid)
            if any(going(c) for c in cs) or open_gate(store, pid, sid, rid) or d_proof.get("fix"):
                continue
            since = [c for c in cs if c.get("what") == "check" and c.get("trigger") == "receipt" and c.get("createdAt", "") >= last.get("at", "")[:19]]
            if len(since) > LOST_TRIES:
                self._gate({**plan, "id": pid}, sid, "refused", f"The LLM check was lost {len(since)} times.", rid)
                log.append(f"{pid} {sid}: its LLM check was lost {len(since)} times, the owner is asked")
            elif d_proof.get("lines"):
                advance(store, {**plan, "id": pid}, sid, rid, r.machine, getattr(r, "push", None))
                log.append(f"{pid} {sid}: its check round goes on")
            else:
                queue(store, {**plan, "id": pid}, sid, "check", "receipt", r.machine, rid)
                log.append(f"{pid} {sid}: its LLM check was lost, asked again")
        return log

    def finished(self, c: dict, status: str, result: str, error: str = "") -> None:
        """After an evidence run ends (runs._finish): keeps the pictures it saved, or the marks it gave."""
        store = self.runs.store
        pid, sid, what, rid = c.get("planId", ""), c.get("stepId", ""), c.get("what"), str(c.get("resultId") or "")
        path = f"planEvidence/{pid}_{sid}"
        if what == "pictures":
            pics = found_in(Path(c.get("evidenceDir") or ""))
            if pics:
                sv = results.read(store, pid, sid, rid)
                add_set(store, pid, sid, pics, "run", c.get("trigger") or "button", c["id"], len(sv.get("versions") or []), rid)
                return
            err = error or "The picture run saved no picture. " + (result.strip().splitlines() or [""])[-1][:300]
            store.update(path, {"state": "idle", "what": None, "error": redact(err, 500), "updatedAt": now_iso()})
            return
        at = now_iso()
        marks = parse_marks(result, c.get("checkedPictures") or [], (store.get(path) or {}).get("check"), at) if status == "done" else None
        check = {"at": at, "runId": c["id"], "set": c.get("checkedSet"), **marks} if marks else None
        if marks:
            store.update(path, {"state": "idle", "what": None, "error": None, "updatedAt": now_iso(), "check": check})
        else:
            store.update(path, {"state": "idle", "what": None, "updatedAt": now_iso(),
                                "error": redact(error or "The LLM check gave no marks (no JSON line).", 500)})
        # F4: a step waiting for its receipt ("checking") goes on with this check's answer (proof.py): every line passed ->
        # done; a line not proven goes back to the run, then to the owner; the LLM never fails a step by itself
        plan = store.get(f"plans/{pid}") or {}
        if not plan:
            return
        from .proof import after_llm
        receipt = None
        if check and check["overall"] == "pass":
            from .stepcheck import commit_of
            receipt = {"kind": "pictures", "commit": commit_of(cwd_for(store, plan, rid)), "at": check["at"], "overall": "pass",
                       "set": check["set"], "pictures": c.get("checkedPictures") or [], "marks": check["pictures"],
                       "note": check["note"], "findings": check["findings"], "runId": c["id"]}
        after_llm(self, {**plan, "id": pid}, sid, rid, check, receipt,
                  "" if check else error or "The LLM check gave no marks (no JSON line).")

    def _gate(self, plan: dict, sid: str, kind: str, detail: str, rid: str = "") -> None:
        """C: a step waiting for its receipt that the pictures cannot settle asks the owner (stepgate.py)."""
        r = self.runs
        if results.read(r.store, plan["id"], sid, rid).get("state") != "checking":
            return
        from .proof import ask
        ask(r.store, plan, sid, rid, getattr(r, "machine", ""), getattr(r, "push", None), detail, kind)
