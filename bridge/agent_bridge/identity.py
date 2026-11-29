"""A box may change its name and lose nothing (the owner's words, 2026-11-30: "I want to get rid of this bug and a true
flexible run", after MACHINE_NAME changed and every run stayed "new": the plans and waiting runs still named the old
box, so the bridge skipped them).

The bridge keeps the names it has had in identity.json, the current one last. At start, with a local database:
- every record that names a former name (runs, plans, inbox items, sessions, anything with a `machine` field) is
  moved to the current name;
- the former names' own machine records are removed (an avatar would show them as a box that is offline for ever),
  and their registry entries on Firestore too;
- the bridge goes on taking a run addressed to a former name (runs.py), for a page that still holds the old name.
Each box has its own database, so a former name here can only be this box.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

FILE = "identity.json"


def load_names(folder: Path) -> list[str]:
    try:
        names = json.loads((folder / FILE).read_text(encoding="utf-8")).get("names") or []
    except (OSError, ValueError):
        names = []
    return [n for n in names if isinstance(n, str) and n]


def save_names(folder: Path, names: list[str]) -> None:
    tmp = folder / (FILE + ".tmp")
    tmp.write_text(json.dumps({"names": names}), encoding="utf-8")
    os.replace(tmp, folder / FILE)


def rename_records(store, former: list[str], machine: str) -> dict[str, int]:
    """Moves every record of a former name to `machine`. Returns how many per collection."""
    done: dict[str, int] = {}
    if not former:
        return done
    for coll in store.collections():
        if coll == "machines":
            continue
        for d in store.find(coll, [("machine", "IN", list(former))], with_id=True):
            if store.update(f"{coll}/{d['__id']}", {"machine": machine}):
                done[coll] = done.get(coll, 0) + 1
    return done


def settle(store, machine: str, folder: Path, registry=None) -> tuple[list[str], list[str]]:
    """Run at the bridge's start. Returns (lines to log, the former names)."""
    names = load_names(folder)
    lines: list[str] = []
    if not names or names[-1] != machine:
        if names:
            lines.append(f"this box was {names[-1]}, now {machine}")
        names = [n for n in names if n != machine] + [machine]
        save_names(folder, names)
    former = names[:-1]
    if not former or not hasattr(store, "collections"):
        return lines, former
    moved = rename_records(store, former, machine)
    if moved:
        lines.append("moved to " + machine + ": " + ", ".join(f"{n} {c}" for c, n in sorted(moved.items())))
    for old in former:
        if store.get(f"machines/{old}") is not None:
            store.delete(f"machines/{old}")
            lines.append(f"removed the old box record {old}")
        if registry is not None:
            try:
                registry.delete(f"bridges/{old}")
            except (Exception, SystemExit) as e:
                lines.append(f"the old registry entry {old} stays for now: {str(e).splitlines()[0][:80]}")
    return lines, former
