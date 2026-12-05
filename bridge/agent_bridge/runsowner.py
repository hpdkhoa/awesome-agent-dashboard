"""Owner commands from the page: the part of Runs that approves generated files, moves phases and steps, and logs.

Split out of runs.py (2026-12-05) as a mixin: Runs inherits it, so every call stays `self.<name>`.
"""
from __future__ import annotations

import os
import re
import shutil
import threading
from pathlib import Path

from .aggregate import work_type_of
from .copies import CopyError
from .forks import ForkError
from .inbox import Inbox, now_iso
from .puts import PutError
from .redact import redact
from .runcmd import generated_kind
from .sessionstate import session_status


class RunsOwner:
    """Owner commands from the page: the part of Runs that approves generated files, moves phases and steps, and logs."""

    def _approve_generated(self, c: dict) -> str:
        """The owner approves the final result of a Generate (the owner's words, 2026-11-04: "the generated files I'm not
        approved must stay in a tmp folder inside current folder structure of generated files; then when I approve the
        final result of the generated step then only approved items go to plan, tmp files need to be removed (tmp
        folder and dashboard)"). Moves the approved files from <version>/tmp/ to <version>/ (never overwriting); a ticked file already in <version>/ is approved where it is (2026-11-08),
        removes the tmp folder, and deletes the plan session's "Generated" results that pointed into it.
        keepTmp (the owner's pick 2026-11-16, "Fix the dashboard": an approved answer on one Generated result approves
        that result's files alone and keeps the rest of tmp/): the other files in tmp/ stay; tmp/ goes only when empty."""
        path, cwd = f"commands/{c['id']}", c.get("cwd", "")
        folder = str(c.get("folder") or "")
        plan = self.store.get(f"plans/{c.get('planId', '')}") or {}
        why = ("No such plan." if not plan else "The plan's folder is not under a registered folder on this machine."
               if work_type_of(cwd, self.roots) == "other" or not os.path.isdir(cwd)
               else "The folder is not a plan version folder." if not re.fullmatch(r"\.plan_data/[A-Za-z0-9]+/v\d+", folder)
               or folder.split("/")[1] != plan.get("id") else "")
        if why:
            self.store.update(path, {"status": "failed", "endedAt": now_iso(), "error": why})
            return f"{c['id']}: refused, {why}"
        base = (Path(cwd) / folder).resolve()
        tmp = base / "tmp"
        moved, skipped = [], []
        for rel in c.get("keep") or []:
            src = (Path(cwd) / str(rel)).resolve()
            # subfolders count too (the owner, 2026-11-10: "do as suggested": "let Approve take subfolders"), e.g.
            # <version>/pictures/1-plans-board-PASS.png
            if src.is_file() and base in src.parents and tmp not in src.parents:  # already in the version folder: approved in place
                moved.append({"from": str(rel), "to": src.relative_to(Path(cwd).resolve()).as_posix()})
                continue
            if not src.is_file() or tmp not in src.parents:
                skipped.append(str(rel))
                continue
            at = base / src.parent.relative_to(tmp)  # tmp/pictures/x.png goes to <version>/pictures/x.png
            at.mkdir(parents=True, exist_ok=True)
            dest, n = at / src.name, 2
            while dest.exists():  # never overwrite: -2, -3
                dest = at / f"{src.stem}-{n}{src.suffix}"
                n += 1
            shutil.move(str(src), str(dest))
            moved.append({"from": str(rel), "to": dest.relative_to(Path(cwd).resolve()).as_posix()})
        if tmp.is_dir() and not c.get("keepTmp"):
            shutil.rmtree(tmp)
        elif tmp.is_dir() and not any(tmp.iterdir()):
            tmp.rmdir()
        if moved:  # the plan's Generated section (the owner, 2026-11-04: "not new version because the generated just is
            # the artifact to visualize the plan, it is the supplement for the current version"): one small record per
            # plan, the approved files per version folder; never a plan version
            rec = self.store.get(f"planGenerated/{plan['id']}") or {"planId": plan["id"], "versions": {}}
            key = folder.rsplit("/", 1)[1]
            rec.setdefault("versions", {}).setdefault(key, [])
            for m in moved:
                name = m["to"].rsplit("/", 1)[-1]
                if any(x.get("file") == m["to"] for x in rec["versions"][key]):
                    continue
                given = (c.get("kinds") or {}).get(m["from"], "")
                rec["versions"][key].append({"file": m["to"], "kind": generated_kind(name, str(given)), "at": now_iso()})
            self.store.put_many({f"planGenerated/{plan['id']}": rec})
        removed = 0
        for item_id in c.get("drop") or []:
            item = self.store.get(f"inbox/{item_id}") or {}
            if (item.get("kind") == "result" and item.get("sessionId") == plan.get("sessionId")
                    and str(item.get("title", "")).lower().startswith("generated")):
                self.store.delete(f"inbox/{item_id}")
                removed += 1
        self.store.update(path, {"status": "done", "endedAt": now_iso(), "moved": moved, "skipped": skipped,
                                 "removed": removed})
        return f"{c['id']}: approved {len(moved)} generated file(s), removed tmp and {removed} result(s)"

    def _delete_plan_files(self, c: dict) -> str:
        r"""A deleted plan's own folder on this PC (the owner's words, 2026-11-05: "confirmed, deleting a plan will also
        remove that plan's own folder, <project>\.plan_data\<plan id>\, and nothing outside it"). Only
        <cwd>/.plan_data/<plan id>/, and only once the plan's record is gone; the command then deletes itself."""
        path, cwd, pid = f"commands/{c['id']}", c.get("cwd", ""), str(c.get("plan") or "")
        why = ("Not a plan id." if not re.fullmatch(r"[A-Za-z0-9]+", pid)
               else "The plan still exists; its files stay." if self.store.get(f"plans/{pid}")
               else "The plan's folder is not under a registered folder on this machine."
               if work_type_of(cwd, self.roots) == "other" or not os.path.isdir(cwd) else "")
        if why:
            self.store.update(path, {"status": "failed", "endedAt": now_iso(), "error": why})
            return f"{c['id']}: refused, {why}"
        root = (Path(cwd) / ".plan_data").resolve()
        target = (root / pid).resolve()
        gone = False
        if target.parent == root and target.is_dir():
            shutil.rmtree(target)
            gone = True
        self.store.delete(path)
        return f"{c['id']}: plan {pid} deleted, its folder {'removed' if gone else 'was not there'}"

    def _job_clear(self, c: dict) -> str:
        """The owner's Clear on a finished detached job (jobs.clear): bridge work only, no Claude run. Done, the job's
        row and the command go; refused (unknown, still going), the command stays failed with why, for the page."""
        from . import jobs as jobs_mod
        path, jid = f"commands/{c['id']}", str(c.get("target") or "")
        try:
            state = jobs_mod.clear(jid, getattr(self.jobs, "root", None))
        except ValueError as e:
            self.store.update(path, {"status": "failed", "endedAt": now_iso(), "error": str(e)})
            return f"{c['id']}: clear refused, {e}"
        self.store.delete(f"jobs/{jid}")
        self.store.delete(path)
        return f"{c['id']}: job {jid} ({state}) cleared from the board, its folder kept"

    def _job_stop(self, c: dict) -> str:
        """The owner's Stop on a running detached job (jobs.stop; the owner, 2026-12-04: "do the extra for F9"): bridge
        work only, no Claude run. Done, the command goes and the next scan shows the job stopped; refused, it stays
        failed with why, for the page."""
        from . import jobs as jobs_mod
        path, jid = f"commands/{c['id']}", str(c.get("target") or "")
        try:
            how = jobs_mod.stop(jid, getattr(self.jobs, "root", None))
        except ValueError as e:
            self.store.update(path, {"status": "failed", "endedAt": now_iso(), "error": str(e)})
            return f"{c['id']}: stop refused, {e}"
        self.store.delete(path)
        return f"{c['id']}: job {jid} {how}"

    def _phase(self, c: dict) -> str:
        """The owner's phase button (the owner, 2026-11-20: "build so the phase change only bridge work, no touch LLM"):
        the bridge records the move as a plain plan version itself, with the owner's order word for word; no Claude
        run. Done, the command goes; refused, it stays failed with why, for the page to show."""
        path, pid = f"commands/{c['id']}", str(c.get("planId") or "")
        plan = self.store.get(f"plans/{pid}") if pid else None
        try:
            if not plan:
                raise ValueError(f"no plan {pid}")
            ib = Inbox(self.store, self.machine, self.roots, "", plan.get("cwd") or "", push=self.push)
            n = ib.plan_version(pid, "", "", phase=str(c.get("phase") or ""), order=str(c.get("ownerText") or ""))
        except ValueError as e:
            self.store.update(path, {"status": "failed", "endedAt": now_iso(), "error": str(e)})
            return f"{c['id']}: phase refused, {e}"
        self.store.delete(path)
        return f"{c['id']}: plan {pid} moved to {c.get('phase')} as v{n}"

    def _owner_receipt(self, c: dict) -> str:
        """The owner's "I checked it" button on a step (stepcheck.owner_confirm): bridge work only, no Claude run.
        Done, the command goes and the plan's chain moves on; refused, it stays failed with why, for the page."""
        from .stepcheck import owner_confirm
        path, pid, sid = f"commands/{c['id']}", str(c.get("planId") or ""), str(c.get("stepId") or "")
        plan = self.store.get(f"plans/{pid}") if pid else None
        try:
            if not plan:
                raise ValueError(f"no plan {pid}")
            owner_confirm(self.store, {**plan, "id": pid}, sid, str(c.get("note") or ""), self.push)
        except ValueError as e:
            self.store.update(path, {"status": "failed", "endedAt": now_iso(), "error": str(e)})
            return f"{c['id']}: owner receipt refused, {e}"
        self.store.delete(path)
        try:
            self.chains.after({"planId": pid})
        except Exception:  # the chain re-checks on the next run's end and at the bridge's start
            pass
        return f"{c['id']}: {pid} {sid} done on the owner's receipt"

    def _step_gate(self, c: dict) -> str:
        """C, the owner's answer on a step's gate question (stepgate.act): bridge work only, no Claude run; the plan's
        chain moves on when the step settled."""
        from .stepgate import act, cancel_step
        item = self.store.get(f"inbox/{c.get('inboxId', '')}") or {}
        cancelled = item.get("kind") == "result" and item.get("verdict") == "failed"
        if not item.get("stepGate") and not cancelled:
            self.store.update(f"commands/{c['id']}", {"status": "failed", "endedAt": now_iso(), "error": "no gate question"})
            return f"{c['id']}: no gate question {c.get('inboxId')}"
        line, settled = cancel_step(self.store, item, self.push) if cancelled else act(self.store, item, self.machine, self.push)
        self.store.delete(f"commands/{c['id']}")
        if settled:
            try:
                self.chains.after({"planId": item.get("planId", "")})
            except Exception:  # the chain re-checks on the next run's end and at the bridge's start
                pass
        return line

    def _move(self, c: dict) -> str:
        """The owner's Continue, Run again or Go back on a result (moves.py): bridge work; a run it starts is a new command."""
        from .moves import act
        if c.get("box"):
            return self._move_here(c)
        try:
            line = act(self.store, c, self.machine)
        except ValueError as e:
            self.store.update(f"commands/{c['id']}", {"status": "failed", "endedAt": now_iso(), "error": str(e)})
            return f"{c['id']}: refused, {e}"
        self.store.update(f"commands/{c['id']}", {"status": "done", "endedAt": now_iso(), "said": line})
        return f"{c['id']}: {line}"

    def _move_here(self, c: dict) -> str:
        """Continue on the box the owner picked, this one (sends.py): off the loop, since it waits for the copies sent
        here; the move is made after the last of them, or not at all."""
        self.store.update(f"commands/{c['id']}", {"status": "running", "startedAt": now_iso()})

        def go():
            from .moves import act, would_start
            pid, rid, nxt = str(c.get("planId") or ""), str(c.get("resultId") or ""), str(c.get("next") or "")
            try:
                if c.get("box") != self.machine or c.get("move") != "continue":
                    raise ValueError("a box is picked for Continue, on that box")
                self.sends.wait(pid, rid, nxt, c.get("sends") or {})
                plan = self.store.get(f"plans/{pid}") or {}
                starts = self.copies.start_recs(pid, would_start(self.store, pid, rid, nxt), quiet=True)
                away = self.copies.home(plan, self.store.get(f"planFolders/{pid}") or {})
                if away and not starts:
                    raise ValueError(f"that run has no copy to start from on box {self.machine}; its real folders are on box {away}")
                fields = {"status": "done", "said": act(self.store, c, self.machine, starts[0]["cwd"] if away else "")}
            except (ValueError, CopyError) as e:
                fields = {"status": "failed", "error": redact(str(e), 600)}
            except Exception as e:  # noqa: BLE001: shown on the page's button
                fields = {"status": "failed", "error": redact(f"{type(e).__name__}: {e}", 400)}
            self.store.update(f"commands/{c['id']}", {**fields, "endedAt": now_iso()})
        t = threading.Thread(target=go, daemon=True)
        self.copies.ends.append(t)
        t.start()
        return f"{c['id']}: continue on {c.get('box')}"

    def _put(self, c: dict) -> str:
        """The owner's Put in real folder or Undo on a result (puts.py): the list, or the write of that list. Off the loop:
        hashing a big folder takes a while."""
        self.store.update(f"commands/{c['id']}", {"status": "running", "startedAt": now_iso()})

        def go():
            try:
                fields = {"status": "done", "said": self.puts.act(c)}
            except PutError as e:
                fields = {"status": "failed", "error": str(e)}
            except Exception as e:  # noqa: BLE001: shown on the page's button
                fields = {"status": "failed", "error": redact(f"{type(e).__name__}: {e}", 400)}
            self.store.update(f"commands/{c['id']}", {**fields, "endedAt": now_iso()})
        t = threading.Thread(target=go, daemon=True)
        self.copies.ends.append(t)
        t.start()
        return f"{c['id']}: put, {c.get('stage') or 'look'}"

    def _fork(self, c: dict) -> str:
        """The owner's Fork on a result (forks.py): the new plan and its own copy, off the loop; then its session starts."""
        self.store.update(f"commands/{c['id']}", {"status": "running", "startedAt": now_iso()})

        def go():
            try:
                fields = {"status": "done", **self.forks.act(c)}
            except ForkError as e:
                fields = {"status": "failed", "error": redact(str(e), 600)}
            except Exception as e:  # noqa: BLE001: shown on the page's button
                fields = {"status": "failed", "error": redact(f"{type(e).__name__}: {e}", 400)}
            self.store.update(f"commands/{c['id']}", {**fields, "endedAt": now_iso()})
        t = threading.Thread(target=go, daemon=True)
        self.copies.ends.append(t)
        t.start()
        return f"{c['id']}: fork of {c.get('forkFrom')} {c.get('resultId')}"

    def _copies_answer(self, c: dict) -> str:
        """The owner's answer on a closed plan's copies (copies.py): bridge work only, no Claude run."""
        item = self.store.get(f"inbox/{c.get('inboxId', '')}") or {}
        if not item.get("copiesGate"):
            self.store.update(f"commands/{c['id']}", {"status": "failed", "endedAt": now_iso(), "error": "no question about copies"})
            return f"{c['id']}: no question about copies {c.get('inboxId')}"
        line = self.copies.answer(item)
        self.store.delete(f"commands/{c['id']}")
        return line

    # s8, the missed-expectation log (plan 6ac2e964; the owner's pick 2026-12-05 "Build now"): the owner's one line on
    # what a result missed becomes a KB find (area "missed"), and a plan run with the edge-case round reads the newest.
    MISSED_KINDS = ("edge case", "limit", "unstated goal")

    def _missed(self, c: dict) -> str:
        path, iid = f"commands/{c['id']}", str(c.get("inboxId") or "")
        kind = c.get("kind") if c.get("kind") in self.MISSED_KINDS else "edge case"
        text = " ".join(str(c.get("text") or "").split())[:600]
        item = self.store.get(f"inbox/{iid}") if iid else None
        if not item or not text:
            self.store.update(path, {"status": "failed", "endedAt": now_iso(), "error": "A missed note needs its card and one line."})
            return f"{c['id']}: refused, no card or no text"
        from .records import Records, ollama_embed
        rec = Records(self.store, lambda t, k="document": ollama_embed(t, k, timeout=30), by="bridge")
        title = str(item.get("title") or "")[:120]
        rid = rec.add("find", f"Missed ({kind}) on \"{title}\": {text}", area="missed", plan=str(item.get("planId") or ""),
                      step=str(item.get("stepId") or ""), source=f"inbox {iid}", words_=text, check=False)
        self.store.update(f"inbox/{iid}", {"missed": {"kind": kind, "text": text, "at": now_iso(), "record": rid}})
        self.store.update(path, {"status": "done", "endedAt": now_iso(), "record": rid})
        return f"{c['id']}: missed note on {iid} saved as {rid}"

    def _recent_misses(self, n: int = 10) -> list[dict]:
        """The newest missed notes, for the edge-case round (s5 reads them)."""
        try:
            got = self.store.find("records", [("area", "EQUAL", "missed")], "n", True, n)
        except Exception:
            return []
        return [r for r in got if r.get("status", "active") == "active"][:n]

    def _check(self, c: dict) -> str:
        """"Check now" on a session page: writes what the wait rule sees, once, on the command itself."""
        st = session_status(self.logs, c.get("sessionId", ""))
        self.store.update(f"commands/{c['id']}", {"status": "done", "endedAt": now_iso(), "check": st})
        return f"{c['id']}: checked {c.get('sessionId', '')}"
