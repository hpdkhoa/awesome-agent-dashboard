"""7, "Measure it: show how often you overrule it, per plan" (the owner, 2026-12-01, "implement all as suggested order").

planScores/<plan id>: {rows [{at, stepId, llm "pass" | "not passed", owner "done" | "failed" | "", overruled}], answered,
overruled, passes, passesFailed, updatedAt}, read from what is already kept, so old plans have it too:
  pass: a step the LLM check made done; overruled when the owner failed it after, before the step reported again.
  not passed: a question the check put to the owner, or a step it failed (before 2026-12-01); overruled when the owner's
  word made the step done. A question with only owner or command lines is not the LLM's verdict and is not counted.
"""
from __future__ import annotations

from .inbox import now_iso
from .stepgate import CHECKED, NOT_DONE

COLL = "planScores"


def _next_word(versions: list[dict], k: int) -> str:
    """The owner's word on version k, before the step reported again: done, failed or ""."""
    for v in versions[k + 1:]:
        if v.get("by") == "owner" and v.get("state") in ("done", "failed"):
            return v["state"]
        if not v.get("by"):
            return ""
    return ""


def score(store, pid: str) -> dict:
    rows = []
    for s in store.where("planSteps", "planId", pid):
        vs = s.get("versions") or []
        for k, v in enumerate(vs):
            if v.get("by") == "llm" and v.get("state") in ("done", "failed"):
                word, passed = _next_word(vs, k), v["state"] == "done"
                rows.append({"at": v.get("at", ""), "stepId": s.get("stepId"), "llm": "pass" if passed else "not passed",
                             "owner": word, "overruled": word == ("failed" if passed else "done")})
    for i in store.where("inbox", "planId", pid):
        choice = (i.get("gateDone") or {}).get("choice")
        outcome = str((i.get("gateDone") or {}).get("outcome") or "")
        if (i.get("stepGate") or {}).get("kind") == "unclear" and choice in (CHECKED, NOT_DONE) and not outcome.startswith("nothing"):
            word = "done" if choice == CHECKED else "failed"
            rows.append({"at": i.get("createdAt", ""), "stepId": i.get("stepId"), "llm": "not passed", "owner": word, "overruled": word == "done"})
    rows.sort(key=lambda r: r["at"])
    answered = [r for r in rows if r["owner"]]
    passes = [r for r in rows if r["llm"] == "pass"]
    return {"id": pid, "planId": pid, "rows": rows, "answered": len(answered), "overruled": sum(r["overruled"] for r in rows),
            "passes": len(passes), "passesFailed": sum(r["overruled"] for r in passes)}


def save(store, pid: str) -> None:
    """Never stops what called it: the score is a count, not a step."""
    try:
        new, old = score(store, pid), store.get(f"{COLL}/{pid}") or {}
        if new["rows"] and {k: old.get(k) for k in new} != new:
            store.put_many({f"{COLL}/{pid}": {**new, "updatedAt": now_iso()}})
    except Exception as e:  # noqa: BLE001
        print(f"check score of plan {pid} not saved: {type(e).__name__}", flush=True)
