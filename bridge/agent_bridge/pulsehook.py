"""The headline reminder of a dashboard run (pulse.py): Claude Code runs it after every tool call (PostToolUse). Standalone,
no imports of the bridge: it starts for every call. Usage: pulsehook.py <flag file>. No flag: nothing is said. It never
blocks a call, and any error says nothing."""
import json
import os
import sys

try:
    with open(sys.argv[1], encoding="utf-8") as f:
        n = f.read().strip()
    os.remove(sys.argv[1])
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": (
        f"The owner's Runs tab has had no headline from this run for {n} minutes. Call the agent-inbox headline tool now "
        "(now, next), alone in its message, then go on.")}}))
except Exception:
    pass
