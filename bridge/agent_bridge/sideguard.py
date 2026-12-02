"""The write guard of a run beside running steps (beside.py; the owner, 2026-12-02: "Write guard, real folder"). Claude
Code runs it before every Edit, Write, MultiEdit and NotebookEdit (PreToolUse); exit 2 refuses the call and its stderr is
what the session reads. Standalone, no imports of the bridge: it starts for every call.
Usage: sideguard.py <guard file>, the call as JSON on stdin. The guard file lists the step runs going beside it: each one's
session log and start; a file one of them wrote with a file tool since its start is refused.
"""
import json
import os
import sys
from datetime import datetime

FILE_TOOLS = ("Edit", "Write", "MultiEdit", "NotebookEdit")


def norm(p, cwd=""):
    p = os.path.expandvars(os.path.expanduser(str(p).strip().strip("'\"")))
    return os.path.normcase(os.path.realpath(os.path.join(cwd or ".", p)))


def stamp(s):
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return 0.0


def written(log, since):
    out = set()
    t0 = stamp(since) if since else 0.0
    try:
        f = open(log, encoding="utf-8", errors="replace")
    except OSError:
        return out
    with f:
        for line in f:
            if '"tool_use"' not in line:
                continue
            try:
                e = json.loads(line)
            except ValueError:
                continue
            if t0 and stamp(e.get("timestamp") or "") < t0:
                continue
            for b in ((e.get("message") or {}).get("content") or []):
                if isinstance(b, dict) and b.get("type") == "tool_use" and b.get("name") in FILE_TOOLS:
                    inp = b.get("input") or {}
                    p = inp.get("file_path") or inp.get("notebook_path")
                    if p:
                        out.add(norm(p, e.get("cwd") or ""))
    return out


def refused(call, guard):
    if call.get("tool_name") not in FILE_TOOLS:
        return ""
    inp = call.get("tool_input") or {}
    p = str(inp.get("file_path") or inp.get("notebook_path") or "")
    if not p:
        return ""
    me = norm(p, call.get("cwd") or "")
    for x in guard.get("steps") or []:
        if me in written(x.get("log") or "", x.get("since") or ""):
            return f"{p} was written by step {x.get('stepId')}, running beside this message"
    return ""


def main():
    try:
        with open(sys.argv[1], encoding="utf-8") as f:
            guard = json.load(f)
        call = json.loads(sys.stdin.buffer.read().decode("utf-8"))
        why = refused(call, guard)
    except Exception as e:  # a guard that cannot tell refuses: a running step's file is never written on a guess
        print(f"The beside-steps write guard could not read this call ({type(e).__name__}: {e}); refused.", file=sys.stderr)
        return 2
    if not why:
        return 0
    print(f"Refused: {why}. This touches a running step's work: reply with the line `BESIDE-WAIT: <step id>` and why, "
          "and stop; the message is sent again when that step ends.", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
