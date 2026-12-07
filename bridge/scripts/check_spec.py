"""Checks docs/SPEC.md against the code (plan 744e27b6 s2, harness h8: "a script finds every state and move of SPEC.md
in the code; every wall names an existing test").

What it checks, in sections 2 and 3 of the spec:
  - the definition sentence is the owner's pick, word for word;
  - every Code cell (file, function, exact text): the file exists, the function exists in it, the text is inside it;
  - every state table holds exactly the states the code lists ("List in code"), no more and no fewer;
  - every move goes between states of its table ("any" and "start" allowed);
  - every wall names at least one guard and one test, and each test exists.

Run: python bridge/scripts/check_spec.py [--json]   (exit 0 = pass, 1 = fail)
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SPEC = ROOT / "docs" / "SPEC.md"
DEFINITION = ("One owner's control room over their own Claude Code: every idea becomes a plan, every step ends with a "
              "receipt, every decision keeps the owner's words.")
SPAN = re.compile(r"`([^`]+)`")
_files: dict[str, list[str]] = {}


def lines_of(path: str) -> list[str] | None:
    if path not in _files:
        p = ROOT / path
        _files[path] = p.read_text(encoding="utf-8").splitlines() if p.is_file() else None
    return _files[path]


def body_of(lines: list[str], func: str) -> list[str] | None:
    """The lines of every def named func (a file may hold the name twice, as a method and a tool)."""
    out, found = [], False
    for i, l in enumerate(lines):
        m = re.match(rf"(\s*)(?:async\s+)?def {re.escape(func)}\b", l)
        if not m:
            continue
        found, indent = True, len(m.group(1))
        out.append(l)
        for nxt in lines[i + 1:]:
            if nxt.strip() and len(nxt) - len(nxt.lstrip()) <= indent and not nxt.lstrip().startswith(")"):
                break
            out.append(nxt)
    return out if found else None


def anchor(path: str, func: str, needle: str) -> str:
    """'' when found, else why not."""
    lines = lines_of(path)
    if lines is None:
        return f"no file {path}"
    if func != "-":
        lines = body_of(lines, func)
        if lines is None:
            return f"no function {func} in {path}"
    return "" if any(needle in l for l in lines) else f"text not in {path} {func}: {needle}"


def test_exists(ref: str) -> str:
    path, name = ref.split("::", 1)
    lines = lines_of(path)
    if lines is None:
        return f"no test file {path}"
    pat = re.compile(rf"def {re.escape(name)}\b" if path.endswith(".py") else rf"(describe|it|test)\(\s*[\"'`]{re.escape(name)}")
    return "" if any(pat.search(l) for l in lines) else f"no test {name} in {path}"


def cells(row: str) -> list[str]:
    return [c.strip() for c in row.strip().strip("|").split("|")]


def split_spans(text: str) -> tuple[list[tuple[str, str, str]], list[str], str]:
    spans = SPAN.findall(text)
    tests = [s for s in spans if "::" in s]
    rest = [s for s in spans if "::" not in s]
    bad = "" if len(rest) % 3 == 0 else f"code cell needs file, function, text in threes, got {len(rest)}"
    return [tuple(rest[i:i + 3]) for i in range(0, len(rest) - len(rest) % 3, 3)], tests, bad


def check() -> dict:
    text = SPEC.read_text(encoding="utf-8")
    fails: list[str] = []
    count = {"states": 0, "moves": 0, "walls": 0, "anchors": 0, "tests": 0, "machines": 0}
    if DEFINITION not in text:
        fails.append("section 1: the definition sentence is not the owner's pick word for word")
    sec, sub, listed, states, mode = "", "", set(), set(), ""

    def close_machine():
        if sub and listed and listed != states:
            more, less = sorted(states - listed), sorted(listed - states)
            fails.append(f"{sub}: states differ from the code" + (f"; only in the spec: {', '.join(more)}" if more else "")
                         + (f"; only in the code: {', '.join(less)}" if less else ""))

    for n, line in enumerate(text.splitlines(), 1):
        if line.startswith("## "):
            close_machine()
            sec, sub, listed, states, mode = line[3:].strip(), "", set(), set(), ""
            continue
        if line.startswith("### "):
            close_machine()
            sub, listed, states, mode = line[4:].strip(), set(), set(), ""
            if sec.startswith("2."):
                count["machines"] += 1
            continue
        if not (sec.startswith("2.") or sec.startswith("3.")):
            continue
        where = f"{sub or sec} line {n}"
        if line.startswith("List in code:"):
            anchors, _, bad = split_spans(line)
            if bad:
                fails.append(f"{where}: {bad}")
            for path, func, needle in anchors:
                src = lines_of(path)
                hit = [l for l in (src or []) if needle in l]
                if len(hit) != 1:
                    fails.append(f"{where}: the list text must be on exactly one line of {path}, found {len(hit)}: {needle}")
                    continue
                listed |= set(re.findall(r'"([a-z]+)"', hit[0]))
            continue
        if not line.startswith("|") or set(line) <= set("|- "):
            continue
        row = cells(line)
        if row[0] in ("State", "From", "No"):
            mode = row[0]
            continue
        anchors, tests, bad = split_spans(line)
        if bad:
            fails.append(f"{where}: {bad}")
        for a in anchors:
            count["anchors"] += 1
            why = anchor(*a)
            if why:
                fails.append(f"{where}: {why}")
        if mode == "State":
            count["states"] += 1
            states.add(row[0])
            if not anchors:
                fails.append(f"{where}: state {row[0]} names no code")
        elif mode == "From":
            count["moves"] += 1
            ends = [x.strip() for x in row[0].split(",")] + [row[1]]
            wrong = [x for x in ends if x not in states and x not in ("any", "start")]
            if wrong:
                fails.append(f"{where}: move names no state of this table: {', '.join(wrong)}")
            if not anchors:
                fails.append(f"{where}: move {row[0]} -> {row[1]} names no code")
        elif mode == "No" and sec.startswith("3."):
            count["walls"] += 1
            if not anchors:
                fails.append(f"{where}: wall {row[0]} names no guard")
            if not tests:
                fails.append(f"{where}: wall {row[0]} names no test")
            for t in tests:
                count["tests"] += 1
                why = test_exists(t)
                if why:
                    fails.append(f"{where}: {why}")
    close_machine()
    for k, least in (("machines", 4), ("states", 1), ("moves", 1), ("walls", 1)):
        if count[k] < least:
            fails.append(f"the spec holds {count[k]} {k}, needs at least {least}")
    return {"ok": not fails, "count": count, "fails": fails}


if __name__ == "__main__":
    r = check()
    if "--json" in sys.argv:
        print(json.dumps(r, indent=2))
    else:
        c = r["count"]
        print(f"SPEC check: {'PASS' if r['ok'] else 'FAIL'}: {c['machines']} machines, {c['states']} states, {c['moves']} moves, "
              f"{c['walls']} walls, {c['anchors']} code texts found, {c['tests']} tests named")
        for f in r["fails"]:
            print("  FAIL " + f)
    sys.exit(0 if r["ok"] else 1)
