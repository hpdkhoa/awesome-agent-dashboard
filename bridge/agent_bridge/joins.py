"""A run that starts from two results joins them as git merges (plan 765e20f1 s3; the owner, 2026-11-30: "Join, the run merges.",
"do like git merge and do test after merged, the merge should do by context read or need to tell me before any action").

Each file is settled against what both results started from (their start hashes, copies.py): changed by one of them, that
one's is taken; changed by both, git's own three way merge of the lines (git merge-file). Lines that clash get git's marks,
named by result. A file one of them removed and the other changed, or a file that is not text, keeps the first as it is and
the other beside it as <name>.<step>-run-<n>. In a git folder the other result's commits are fetched and the next commit is
a merge commit. The run is told what git could not settle: it reads both results' reports and the code around, merges, tests
after, and asks the owner before any action when that does not settle it.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from .copies import NO_WINDOW, git, hashes, lp, sha


def _text(p: str) -> bool:
    with open(lp(p), "rb") as f:
        return b"\0" not in f.read(8000)


def _sides(copies, a: dict, b: dict) -> tuple[dict, dict, list[str]]:
    """What each side started from where their lines part (real folder -> file -> hash), and the copies both grew from."""
    la, lb = copies.line(a), copies.line(b)
    both = [x["id"] for x in la if x["id"] in {y["id"] for y in lb}]

    def first(line):
        # the copy next to the shared one, else the root of its line
        for x in line:
            if x["id"] not in both and (not x.get("start") or any(s in both for s in x["start"])):
                return copies.manifest(x["id"]) or {}
        return {}
    return first(la), first(lb), both


def _base(copies, a: dict, b: dict, both: list[str], real: str, rel: str, want: str | None, tmp: str) -> str | None:
    """A file holding the base's bytes, found by its hash: in a copy both grew from, the real folder, or git's history."""
    if not want:
        return None
    rows = [copies.store.get(f"planCopies/{x}") or {} for x in both]
    folders = [(f["copy"]) for r in [*rows, a, b] for f in r.get("folders") or [] if f["real"] == real]
    for d in [*folders, real]:
        p = os.path.join(d, rel)
        if os.path.isfile(lp(p)) and sha(p) == want:
            return p
    for d in folders:
        if not os.path.isdir(d):
            continue
        top = git(d, "rev-parse", "--show-prefix", ok=False).decode(errors="replace").strip()
        for rev in git(d, "log", "--format=%H", "-n", "50", "--", rel, ok=False).decode().split():
            raw = git(d, "cat-file", "blob", f"{rev}:{top}{rel}", ok=False)
            for data in (raw, raw.replace(b"\n", b"\r\n")):
                p = os.path.join(tmp, "base")
                Path(p).write_bytes(data)
                if sha(p) == want:
                    return p
    return None


def merge_lines(ours: str, theirs: str, base: str | None, names: tuple[str, str]) -> tuple[bytes, int]:
    """git merge-file: (the merged bytes, how many clashes)."""
    with tempfile.TemporaryDirectory(prefix="aad-join-") as d:
        empty = os.path.join(d, "empty")
        Path(empty).write_bytes(b"")
        r = subprocess.run(["git", "merge-file", "-p", "--diff3", "-L", names[0], "-L", "before both", "-L", names[1], ours, base or empty, theirs],
                           capture_output=True, **NO_WINDOW)
        if r.returncode < 0 or r.returncode > 127:
            raise OSError(r.stderr.decode(errors="replace")[:200])
        return r.stdout, r.returncode


def join(copies, rec: dict, other: dict, skip: str) -> dict:
    """Joins another result's copy into rec's folders, already filled from its first result. Returns what was done."""
    first = copies.store.get(f"planCopies/{rec['start'][0]}") or {}
    names = tuple(f"{x['stepId']} run {x['run']}" for x in (first, other))
    sa, sb, both = _sides(copies, first, other)
    out = {"with": other["id"], "taken": [], "removed": [], "merged": [], "clashes": [], "beside": []}
    tag = f"{other['stepId']}-run-{other['run']}"
    for f in rec["folders"]:
        o = next((x for x in other["folders"] if x["real"] == f["real"]), None)
        if not o:
            continue
        va, vb = hashes(f["copy"], skip, rec["live"]), hashes(o["copy"], skip, rec["live"])
        ba, bb = sa.get(f["real"], {}), sb.get(f["real"], {})
        for rel in sorted({*va, *vb}):
            a, b, bases = va.get(rel), vb.get(rel), {ba.get(rel), bb.get(rel)}
            if a == b or (b in bases and a not in bases):
                continue
            here, there = os.path.join(f["copy"], rel), os.path.join(o["copy"], rel)
            if a in bases and (b not in bases or b == bb.get(rel) and a == ba.get(rel) and str(other.get("createdAt")) > str(first.get("createdAt"))):
                if b is None:
                    os.unlink(lp(here))
                    out["removed"].append(here)
                else:
                    os.makedirs(os.path.dirname(lp(here)), exist_ok=True)
                    shutil.copy2(lp(there), lp(here))
                    out["taken"].append(here)
                continue
            if a in bases and b in bases:
                continue  # neither changed it; the real file moved between their starts and the first is the newer
            if a is None or b is None or not _text(here) or not _text(there):
                if b is not None:
                    p = f"{here}.{tag}"
                    os.makedirs(os.path.dirname(lp(p)), exist_ok=True)
                    shutil.copy2(lp(there), lp(p))
                    out["beside"].append({"file": here, "other": p, "why": f"{names[0]} removed it" if a is None else "not text"})
                else:
                    out["beside"].append({"file": here, "other": "", "why": f"{names[1]} removed it"})
                continue
            with tempfile.TemporaryDirectory(prefix="aad-join-") as d:
                base = _base(copies, first, other, both, f["real"], rel, ba.get(rel) or bb.get(rel), d)
                data, n = merge_lines(here, there, base, names)
            Path(lp(here)).write_bytes(data)
            (out["clashes"] if n else out["merged"]).append({"file": here, "clashes": n} if n else here)
    for top, src in {f["copy"]: next((o["copy"] for o in other["folders"] if o["real"] == f["real"]), "") for f in rec["folders"] if f["git"]}.items():
        if src:
            _history(top, src, names)
    return out


def _history(here: str, there: str, names: tuple[str, str]) -> None:
    """The other result's commits are in the copy's git, and the next commit is a merge of both."""
    branch = git(there, "rev-parse", "--abbrev-ref", "HEAD", ok=False).decode().strip()
    if not branch:
        return
    git(here, "fetch", "-q", "--no-tags", there, f"+HEAD:refs/heads/{branch}")
    head = git(here, "rev-parse", f"refs/heads/{branch}").decode().strip()
    if subprocess.run(["git", "merge-base", "--is-ancestor", head, "HEAD"], cwd=here, capture_output=True, **NO_WINDOW).returncode == 0:
        return
    g = git(here, "rev-parse", "--absolute-git-dir").decode().strip()
    old = Path(g, "MERGE_HEAD").read_text() if Path(g, "MERGE_HEAD").is_file() else ""
    Path(g, "MERGE_HEAD").write_text(old + head + "\n", newline="\n")
    Path(g, "MERGE_MSG").write_text(f"Join {names[0]} and {names[1]}\n", newline="\n")


def note(rec: dict, src: list[dict]) -> str:
    """What the run is told: what git joined, what it must settle, and the owner's rule for it."""
    lines = ["\n<join>\nThe copy joins these results as git merges. The owner's rule: \"do like git merge and do test after merged, the "
             "merge should do by context read or need to tell me before any action\".",
             "Do this before the step's own work: 1. read each result's report below and the code around every file listed; 2. settle "
             "the marked lines from that context and remove the marks and the files beside; 3. test what was joined; 4. say in your "
             "report how each was settled and what the tests gave. Where the context does not settle a file, ask the owner with "
             "inbox_ask and wait: no other action before the answer."]
    for m in rec["merge"]:
        lines.append(f"Taken from {m['with'].split('_')[1]}: {len(m['taken'])} files, {len(m['removed'])} removed; merged by git with no clash: {len(m['merged'])}")
        lines += [f"- merged, check it: {p}" for p in m["merged"]]
        lines += [f"- {x['clashes']} clashes, marked: {x['file']}" for x in m["clashes"]]
        lines += [f"- both versions, {x['why']}: {x['file']}" + (f" and {x['other']}" if x["other"] else "") for x in m["beside"]]
        if not m["clashes"] and not m["beside"]:
            lines.append("- nothing left for you to settle; test what was joined")
    for r in src:
        lines.append(f"Report of {r.get('stepId')} run {r.get('run')}:\n{r.get('reply') or 'none'}")
    return "\n".join(lines) + "\n</join>"
