"""Orders log: one line per decision, with who decided and why (the owner, 2026-12-08, review 9474945f: "Pick the orders
log (A) and build it with the two levels. then B is an option to trigger on or off for which room."; before it: "yes I
want to see what happening and what happened with why it is like that"; "each plan is a small room inside the big
field ... the orchestrator will have sub level inside each room").

Version 2 (the owner, 2026-12-09, review 9d9e4e5d, questions 4691098f):
  "Event sourced": a rule writes its order first, with the state change it decides (changes: put, set, drop); the
      order is then applied to the store (apply). replay() rebuilds that state from the orders alone, and drift()
      lists where the live store differs from it.
  "Hybrid logical clock": every order carries hlc "<ms>.<counter>.<machine>" (13 digits, 4 digits): it sorts by text,
      never goes back on one box, and a box that reads another box's stamp (receive) orders its next line after it.
  "Key from the decision": the id is a hash of who, what, plan, step and run; the same decision is written once.
  "Move to a monthly file after 90 days": archive() moves older orders to <folder>/YYYY-MM.jsonl; replay reads them.
  "Rebuild from records, marked": orders made from older records carry rebuilt true (history.py).

orders/<id>: {id, at, hlc, level, who, what, why, planId, stepId, sessionId, runId, machine, changes?, rebuilt?}
  level "room":  decided inside one plan (the room lead's level): which step starts, what is held, a worker's question
                 the plan's session answers, the owner's move carried out, a step held for its check, two results joined
                 for a run that starts from both.
  level "field": decided over the plans (the field lead's level): which box holds a run, a pause before the usage
                 limit, a stuck call, a question sent to the owner's inbox, a plan opened by a fork.
  who: the part that decided ("chain", "room lead", "coordinator", "step gate", "owner", "claims", "usage limit",
       "stuck watch", "question routing", "join").

An order that cannot be written is dropped and its change is still applied: the log never stops a decision (drift()
then shows that state as not in the log).
"""
from __future__ import annotations

import hashlib
import json
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOM, FIELD = "room", "field"
KEEP_DAYS = 90
HLC_KV = "ordersHlc"


# ---- the hybrid logical clock

class Clock:
    """Hybrid logical clock (Kulkarni et al. 2014): l = the highest wall time seen in ms, c = a counter for ties."""

    def __init__(self, wall=lambda: int(time.time() * 1000)):
        self.wall, self.l, self.c, self.seeded = wall, 0, 0, False
        self.lock = threading.Lock()

    def seed(self, store) -> None:
        """The last stamp this box gave, kept in the store's kv, so a restart never goes back."""
        if self.seeded:
            return
        self.seeded = True
        try:
            l, c = parse(store.kv_get(HLC_KV, ""))[:2]
        except Exception:  # noqa: BLE001: a store with no kv, or no stamp yet: the wall
            return
        with self.lock:
            if l > self.l:
                self.l, self.c = l, c
            elif l == self.l:
                self.c = max(self.c, c)

    def tick(self) -> tuple[int, int]:
        with self.lock:
            pt = self.wall()
            if pt > self.l:
                self.l, self.c = pt, 0
            else:
                self.c += 1
            return self.l, self.c

    def receive(self, stamp: str) -> None:
        """Another box's stamp read: the next local stamp comes after it."""
        try:
            lm, cm = parse(stamp)[:2]
        except ValueError:
            return
        with self.lock:
            top = max(self.l, lm, self.wall())
            if top == self.l == lm:
                self.c = max(self.c, cm) + 1
            elif top == self.l:
                self.c += 1
            elif top == lm:
                self.c = cm + 1
            else:
                self.c = 0
            self.l = top


def fmt(l: int, c: int, machine: str) -> str:
    return f"{l:013d}.{c:04d}.{machine}"


def parse(stamp: str) -> tuple[int, int, str]:
    l, c, m = (str(stamp or "").split(".", 2) + ["", "", ""])[:3]
    if not (l.isdigit() and c.isdigit()):
        raise ValueError(f"not a stamp: {stamp!r}")
    return int(l), int(c), m


def stamp_of(o: dict) -> str:
    """The sort key of an order: its hlc, or for an older line with none, its wall time as a stamp."""
    if o.get("hlc"):
        return str(o["hlc"])
    try:
        ms = int(datetime.fromisoformat(str(o.get("at") or "").replace("Z", "+00:00")).timestamp() * 1000)
    except ValueError:
        ms = 0
    return fmt(ms, 0, str(o.get("machine") or ""))


clock = Clock()


def receive(stamp: str) -> None:
    clock.receive(stamp)


def now_stamp(store, machine: str = "") -> str:
    """A fresh stamp for a record another box reads (claims.py puts one on its claim)."""
    clock.seed(store)
    l, c = clock.tick()
    return fmt(l, c, machine)


# ---- the key from the decision

def key_of(who: str, what: str, plan: str = "", step: str = "", run: str = "", rebuilt: bool = False) -> str:
    raw = "\x1f".join(str(x or "") for x in ("rebuilt" if rebuilt else "", who, what, plan, step, run))
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:20]


# ---- writing an order and applying its change

def _clean(changes: dict | None) -> dict:
    ch = changes or {}
    out = {"put": dict(ch.get("put") or {}), "set": dict(ch.get("set") or {}), "drop": list(ch.get("drop") or [])}
    return {k: v for k, v in out.items() if v}


def apply(store, changes: dict | None) -> None:
    """The state an order decides: put = whole documents, set = top-level fields (the document is made when missing),
    drop = documents removed. Same input, same state: applying twice changes nothing."""
    ch = _clean(changes)
    if ch.get("put"):
        store.put_many(ch["put"])
    for path, fields in (ch.get("set") or {}).items():
        if store.update(path, fields) is False:  # False: no such document (a store whose update returns nothing made it)
            store.put_many({path: dict(fields)})
    for path in ch.get("drop") or []:
        store.delete(path)


def note(store, level: str, who: str, what: str, why: str = "", plan: str = "", step: str = "", session: str = "",
         run: str = "", machine: str = "", changes: dict | None = None, rebuilt: bool = False, at: str = "") -> str:
    """Writes one order, then applies its change; returns its id, or "" when the line could not be written (the change
    is applied all the same). The same decision (who, what, plan, step, run) is written once; a repeat writes no line
    and still applies its change, so the rule's state follows the rule."""
    ch = _clean(changes)
    oid = ""
    try:
        from .redact import redact
        oid = key_of(who, " ".join(str(what).split()), plan, step, run, rebuilt)
        if store.get(f"orders/{oid}") is None:
            clock.seed(store)
            if rebuilt and at:
                hlc = stamp_of({"at": at, "machine": machine})
            else:
                l, c = clock.tick()
                hlc = fmt(l, c, str(machine or ""))
            row = {"id": oid, "at": at or datetime.now(timezone.utc).isoformat(timespec="milliseconds"), "hlc": hlc,
                   "level": level if level in (ROOM, FIELD) else FIELD,
                   "who": str(who)[:40], "what": redact(" ".join(str(what).split()), 200), "why": redact(" ".join(str(why).split()), 300),
                   "planId": str(plan or ""), "stepId": str(step or ""), "sessionId": str(session or ""), "runId": str(run or ""),
                   "machine": str(machine or "")}
            if ch:
                row["changes"] = ch
            if rebuilt:
                row["rebuilt"] = True
            store.put_many({f"orders/{oid}": row})
            if not rebuilt:
                try:
                    store.kv_set(HLC_KV, hlc)
                except Exception:  # noqa: BLE001: a store with no kv keeps the stamp in memory only
                    pass
    except Exception:  # noqa: BLE001
        oid = ""
    if ch:
        apply(store, ch)
    return oid


# ---- reading the whole log: the store and the monthly files

def _live(store) -> list[dict]:
    if hasattr(store, "find"):
        return list(store.find("orders"))
    return [d for p, d in getattr(store, "docs", {}).items() if p.startswith("orders/")]


def _file_rows(f: Path) -> list[dict]:
    if not f.is_file():
        return []
    out = []
    for line in f.read_text(encoding="utf-8").splitlines():
        if line.strip():
            try:
                out.append(json.loads(line))
            except ValueError:
                pass
    return out


def _archived(folder: Path | None) -> list[dict]:
    if folder is None or not Path(folder).is_dir():
        return []
    return [o for f in sorted(Path(folder).glob("*.jsonl")) for o in _file_rows(f)]


def every(store, folder: Path | None = None) -> list[dict]:
    """Every order, archived and live, once each, in clock order."""
    seen, out = set(), []
    for o in _archived(folder) + _live(store):
        if o.get("id") not in seen:
            seen.add(o.get("id"))
            out.append(o)
    return sorted(out, key=stamp_of)


def replay(rows: list[dict]) -> dict[str, dict | None]:
    """The state the orders decide, rebuilt from them alone: path -> document (None: dropped)."""
    state: dict[str, dict | None] = {}
    for o in sorted(rows, key=stamp_of):
        ch = o.get("changes") or {}
        for path, doc in (ch.get("put") or {}).items():
            state[path] = json.loads(json.dumps(doc))
        for path, fields in (ch.get("set") or {}).items():
            state[path] = {**(state.get(path) or {}), **json.loads(json.dumps(fields))}
        for path in ch.get("drop") or []:
            state[path] = None
    return state


def drift(store, folder: Path | None = None) -> list[dict]:
    """Where the live store differs from the state the orders rebuild: one row per path and field."""
    out = []
    for path, want in replay(every(store, folder)).items():
        have = store.get(path)
        if want is None:
            if have is not None:
                out.append({"path": path, "field": "", "log": None, "live": "present"})
            continue
        if have is None:
            out.append({"path": path, "field": "", "log": "present", "live": None})
            continue
        for k, v in want.items():
            if have.get(k) != v:
                out.append({"path": path, "field": k, "log": v, "live": have.get(k)})
    return out


def rebuild(store, folder: Path | None = None) -> int:
    """Writes the state the orders decide back to the store (after a lost or broken store); returns the paths written."""
    n = 0
    for path, doc in replay(every(store, folder)).items():
        if doc is None:
            store.delete(path)
        else:
            store.put_many({path: doc})
        n += 1
    return n


# ---- moving old orders to a monthly file

def archive(store, folder: Path, now: datetime | None = None, days: int = KEEP_DAYS) -> int:
    """Orders older than `days` go to <folder>/YYYY-MM.jsonl (by their own month) and leave the store; returns how many.
    A line already in its file is not written twice; the store copy is removed only after its file is written."""
    now = now or datetime.now(timezone.utc)
    cut = now - timedelta(days=days)
    old: dict[str, list[dict]] = {}
    for o in _live(store):
        try:
            at = datetime.fromisoformat(str(o.get("at") or "").replace("Z", "+00:00"))
        except ValueError:
            continue
        if at < cut:
            old.setdefault(at.strftime("%Y-%m"), []).append(o)
    if not old:
        return 0
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    n = 0
    for month, rows in old.items():
        f = folder / f"{month}.jsonl"
        have = {o.get("id") for o in _file_rows(f)}
        with open(f, "a", encoding="utf-8") as out:
            for o in sorted(rows, key=stamp_of):
                if o.get("id") not in have:
                    out.write(json.dumps(o, ensure_ascii=False) + "\n")
        for o in rows:
            store.delete(f"orders/{o['id']}")
            n += 1
    return n
