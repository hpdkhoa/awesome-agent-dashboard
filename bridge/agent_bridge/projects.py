"""Projects: a layer above plans, each with its own KB (plan 54825b10; the owner, 2026-12-15: "tôi cần 1 lớp Project ở
trên plan, nhiều plan cùng thuộc về 1 project và project có KB riêng, còn KB của project có gì thì tôi quyết sau";
"plan hiện tại chia vào project kai, plan khi tạo sẽ phải chọn project nếu không thì vào project mặc định ở setting,
thêm trang quản lý project, tạo sẵn project kai default"; 2026-12-16 edge case 2: "plan moved to another project -> its
KB records follow to new project"; out of scope "Only KB content", so every old record moves into kai).

- projects/<id>: {id, name, createdAt, updatedAt}
- settings/projects: {defaultProject, costCap}: the default project and the cost cap of a big job (the owner,
  2026-12-16: "make 5$ as first cost cap, also show me where to config this setting"); the page's Settings group
  "Projects and jobs" writes it through an owner command.
- plans/<id>.project and records/<id>.project: the project each belongs to.
- projects/<id>.builtIn: a project the bridge makes by itself at start, beside the default one (the owner, 2026-12-24:
  "I want another "UI/UX Hall" goes default with the dashboard. So the dashboard will has 3 created project at begin:
  core (default), report, UI/UX Hall"); it is locked (his pick "A. Locked"): never renamed, never deleted, never the
  default, so a plan with no project never lands in it.
- projects/<id>.apps: the project's apps with a UI, the unit of the UI/UX Hall (the owner, 2026-12-24: "the UI/UX Hall
  working unit is the individual app/project which has UI UX, even the dashboard still count as one"; accepted: he
  marks the apps): [{name, kind url | file | build, target, walls, by, taps, checkedAt, note}]; walls is missing until the
  app's first measure ("not measured"); by is the count of fails per wall ({"W1": 1, "W3": 3}), kept when the check
  gives it: the gate hall stands the app at the gate of its worst wall (the owner accepted, 2026-12-24).

Reads run on the box that hosts the database (no page cap); another box reads through its data API.

Walls (the owner's pick "These 5", 2026-12-16): 1 every plan in exactly one project; 2 no project's KB records show
in another project. ensure() keeps wall 1 for the plans and records made before projects; of_plan() never returns ""
so every new plan and record gets one.
"""

from __future__ import annotations

import re
import time
from datetime import datetime, timedelta, timezone

KAI = "kai"
SETTINGS = "settings/projects"
COST_CAP = 5.0
OPS = ("create", "rename", "set_default", "delete", "move_plan", "set_cost_cap", "move_session", "add_app", "remove_app")
HALL = "ui-ux-hall"
BUILT_IN = {HALL: "UI/UX Hall"}  # id: name; made by ensure(), locked
APP_KINDS = ("url", "file", "build")  # how an app opens: a web address, a page file, a build (no measure of it yet)
APPS_MAX = 20


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def settings(store) -> dict:
    s = store.get(SETTINGS) or {}
    return {"defaultProject": str(s.get("defaultProject") or KAI), "costCap": float(s.get("costCap") or COST_CAP)}


def default_project(store) -> str:
    return settings(store)["defaultProject"]


def cost_cap(store) -> float:
    return settings(store)["costCap"]


def get(store, pid: str) -> dict | None:
    return store.get(f"projects/{pid}") if pid else None


def all_projects(store) -> list[dict]:
    return sorted(({k: v for k, v in d.items() if k != "__id"} for d in store.find("projects", with_id=True)),
                  key=lambda p: (p.get("createdAt") or "", p.get("id") or ""))


def of_plan(store, plan_id: str) -> str:
    """The plan's project; a plan with none (or no plan) belongs to the default project."""
    plan = store.get(f"plans/{plan_id}") if plan_id else None
    return str((plan or {}).get("project") or "") or default_project(store)


def of_record(r: dict) -> str:
    """A record's project. ensure() gives every old record one; a record still without one counts as kai, where every
    old record goes (never the current default, which may change)."""
    return str(r.get("project") or "") or KAI


def ensure(store) -> dict:
    """Project kai exists and a default is set; every plan and every record without a project goes into kai. Safe to
    run again: it only fills what is missing. Returns the counts it changed."""
    at = _now()
    made = 0
    if not get(store, KAI):
        store.put_many({f"projects/{KAI}": {"id": KAI, "name": KAI, "createdAt": at, "updatedAt": at}})
        made = 1
    built = 0
    for pid, name in BUILT_IN.items():
        p = get(store, pid)
        if not p:
            store.put_many({f"projects/{pid}": {"id": pid, "name": name, "builtIn": True, "createdAt": at, "updatedAt": at}})
            built += 1
        elif not p.get("builtIn"):
            store.update(f"projects/{pid}", {"builtIn": True})
    s = store.get(SETTINGS) or {}
    if not s.get("defaultProject") or not get(store, s.get("defaultProject")) or s.get("defaultProject") in BUILT_IN:
        store.put_many({SETTINGS: {**s, "defaultProject": KAI, "costCap": float(s.get("costCap") or COST_CAP), "updatedAt": at}})
    plans = [p for p in store.find("plans", with_id=True) if not p.get("project")]
    for p in plans:
        store.update(f"plans/{p['__id']}", {"project": KAI})
    recs = [r for r in store.find("records", with_id=True) if not r.get("project")]
    for r in recs:
        store.update(f"records/{r['__id']}", {"project": KAI})
    return {"projectMade": made, "builtInMade": built, "plans": len(plans), "records": len(recs)}


def _name(name: str) -> str:
    name = " ".join(str(name or "").split())
    if not name:
        raise ValueError("A project needs a name.")
    if len(name) > 80:
        raise ValueError("A project name is at most 80 characters.")
    return name


def _id_for(store, name: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:40] or "project"
    pid, n = base, 2
    while get(store, pid):
        pid, n = f"{base}-{n}", n + 1
    return pid


def create(store, name: str) -> str:
    name = _name(name)
    if any(p.get("name", "").lower() == name.lower() for p in all_projects(store)):
        raise ValueError(f"A project named {name!r} exists already.")
    pid, at = _id_for(store, name), _now()
    store.put_many({f"projects/{pid}": {"id": pid, "name": name, "createdAt": at, "updatedAt": at}})
    return pid


def _must(store, pid: str) -> dict:
    p = get(store, pid)
    if not p:
        raise ValueError(f"No project {pid!r}.")
    return p


def is_built_in(store, pid: str) -> bool:
    return pid in BUILT_IN or bool((get(store, pid) or {}).get("builtIn"))


def _unlocked(store, pid: str, what: str) -> None:
    if is_built_in(store, pid):
        raise ValueError(f"Project {pid!r} is built in: it is never {what}.")


def rename(store, pid: str, name: str) -> None:
    """Edge case 1: a rename keeps the project's id, so its plans and records stay with it."""
    _must(store, pid)
    _unlocked(store, pid, "renamed")
    name = _name(name)
    if any(p.get("name", "").lower() == name.lower() and p["id"] != pid for p in all_projects(store)):
        raise ValueError(f"A project named {name!r} exists already.")
    store.update(f"projects/{pid}", {"name": name, "updatedAt": _now()})


def set_default(store, pid: str) -> None:
    _must(store, pid)
    _unlocked(store, pid, "the default")
    store.put_many({SETTINGS: {**(store.get(SETTINGS) or {}), "defaultProject": pid, "updatedAt": _now()}})


def set_cost_cap(store, dollars) -> None:
    try:
        v = float(dollars)
    except (TypeError, ValueError):
        raise ValueError("The cost cap is a number of dollars.") from None
    if not (0 < v <= 1000):
        raise ValueError("The cost cap is more than $0 and at most $1000.")
    store.put_many({SETTINGS: {**(store.get(SETTINGS) or {}), "costCap": round(v, 2), "updatedAt": _now()}})


def plans_of(store, pid: str) -> list[dict]:
    return [p for p in store.where("plans", "project", pid)]


def records_of(store, pid: str) -> list[dict]:
    return [r for r in store.where("records", "project", pid)]


def delete(store, pid: str) -> None:
    """Edge cases 1 and 3: the default project is never deleted; a project with plans is not either (move them first);
    an empty one is. Records of it with no plan go to the default project."""
    _must(store, pid)
    _unlocked(store, pid, "deleted")
    if pid == default_project(store):
        raise ValueError(f"Project {pid!r} is the default: set another default first.")
    if plans_of(store, pid):
        raise ValueError(f"Project {pid!r} still has {len(plans_of(store, pid))} plans: move them first.")
    to = default_project(store)
    for r in records_of(store, pid):
        store.update(f"records/{r['id']}", {"project": to})
    store.delete(f"projects/{pid}")


def move_plan(store, plan_id: str, to: str) -> int:
    """Edge case 2 (the owner, 2026-12-16): the plan moves and its KB records follow it. Returns the records moved."""
    _must(store, to)
    plan = store.get(f"plans/{plan_id}")
    if not plan:
        raise ValueError(f"No plan {plan_id!r}.")
    store.update(f"plans/{plan_id}", {"project": to, "updatedAt": _now()})
    moved = 0
    for r in store.where("records", "plan", plan_id):
        if r.get("project") != to:
            store.update(f"records/{r['id']}", {"project": to})
            moved += 1
    return moved


# -- A session belongs to a project (the owner, 2026-12-24: "I'll need it so session belong to a project and in project
# view I can see which session is running or ran belong to it"; the pick "A. Stays "no project", you move it by hand",
# note "with the option C where no project is default"). A session that works for a plan follows its plan's project
# (wall 1: a plan sits in one project). Any other session has no project until the owner moves it by hand, or starts
# it with a project picked.
PICKS = "sessionPicks"  # sessionPicks/<session id>: {id, project, at}: where the owner moved the session by hand
LINKS = "sessionLinks"  # sessionLinks/<session id>: one small row per session for the page (written by publish)


def plan_bound(store, sid: str) -> bool:
    """True when the session holds a plan or one of its runs worked for a plan: its plan's project decides."""
    if not sid or sid == "unknown":
        return False
    if store.where("plans", "sessionId", sid):
        return True
    return any(r.get("planId") for r in store.where("commands", "sessionId", sid) if r.get("action") in RUNS)


def session_project(store, sid: str) -> str:
    """The project the owner moved this session to, "" when none (or the project is gone, or a plan decides)."""
    row = store.get(f"{PICKS}/{sid}") if sid and sid != "unknown" else None
    pj = str((row or {}).get("project") or "")
    return pj if pj and get(store, pj) and not plan_bound(store, sid) else ""


def move_session(store, sid: str, to: str) -> None:
    """The owner's move of a session: to a project, or back to no project (to = ""). All its runs with no plan count
    in that project and its next runs read that project's KB. Refused for a session that works for a plan."""
    if not sid or sid == "unknown":
        raise ValueError("No session named.")
    if to:
        _must(store, to)
    if plan_bound(store, sid):
        raise ValueError(f"Session {sid[:8]} works for a plan and follows its plan's project: move the plan instead.")
    if to:
        store.put_many({f"{PICKS}/{sid}": {"id": sid, "project": to, "at": _now()}})
    elif store.get(f"{PICKS}/{sid}"):
        store.delete(f"{PICKS}/{sid}")


# -- Apps with a UI: the unit of the UI/UX Hall (the owner, 2026-12-24; review f75a265e: "A. Build as shown, Check
# included"). The owner marks a project's apps on the Projects page; a check run of the ui-ux checker inside that
# project writes its measure on the app's row (inbox tool ux_app_result).

def apps_of(store, pid: str) -> list[dict]:
    return [dict(a) for a in (_must(store, pid).get("apps") or [])]


def _app_at(apps: list[dict], name: str) -> int:
    key = " ".join(str(name or "").split()).lower()
    return next((i for i, a in enumerate(apps) if str(a.get("name") or "").lower() == key), -1)


def add_app(store, pid: str, name: str, kind: str, target: str) -> None:
    if pid in BUILT_IN:
        raise ValueError("A built-in project holds no app of its own: add the app to the project that makes it.")
    apps = apps_of(store, pid)
    name, kind, target = _name(name), str(kind or "").lower(), str(target or "").strip()
    if kind not in APP_KINDS:
        raise ValueError(f"An app opens by one of: {', '.join(APP_KINDS)}.")
    if not target or len(target) > 500:
        raise ValueError("An app needs where it opens (at most 500 characters).")
    if kind == "url" and not re.match(r"https?://", target):
        raise ValueError("A URL starts with http:// or https://.")
    if _app_at(apps, name) >= 0:
        raise ValueError(f"This project has an app named {name!r} already.")
    if len(apps) >= APPS_MAX:
        raise ValueError(f"A project holds at most {APPS_MAX} apps.")
    store.update(f"projects/{pid}", {"apps": [*apps, {"name": name, "kind": kind, "target": target, "addedAt": _now()}], "updatedAt": _now()})


def remove_app(store, pid: str, name: str) -> None:
    apps = apps_of(store, pid)
    i = _app_at(apps, name)
    if i < 0:
        raise ValueError(f"Project {pid!r} has no app named {name!r}.")
    store.update(f"projects/{pid}", {"apps": apps[:i] + apps[i + 1:], "updatedAt": _now()})


def app_result(store, pid: str, name: str, walls, taps=None, note: str = "", by=None) -> dict:
    """A check's measure on the app's row: wall fails (0 = clear), small tap targets, a short note, and the count of
    fails per wall when the check gives it (by: {"W1": 1, "W3": 3}; only W1 to W4, whole numbers 0 or more). A Build
    app takes none: no measure of a build exists yet, so it stays "not measured"."""
    apps = apps_of(store, pid)
    i = _app_at(apps, name)
    if i < 0:
        raise ValueError(f"Project {pid!r} has no app named {name!r}; its apps: {', '.join(a['name'] for a in apps) or 'none'}.")
    if apps[i].get("kind") == "build":
        raise ValueError("A Build app has no measure yet: it stays not measured.")
    try:
        w = int(walls)
        t = None if taps is None or int(taps) < 0 else int(taps)
    except (TypeError, ValueError):
        raise ValueError("walls and taps are whole numbers.") from None
    if w < 0:
        raise ValueError("walls is 0 or more.")
    per = None
    if by:
        try:
            per = {str(k).upper(): int(v) for k, v in dict(by).items()}
        except (TypeError, ValueError):
            raise ValueError("by is a count per wall, as W1=1 W3=3.") from None
        if any(k not in ("W1", "W2", "W3", "W4") or v < 0 for k, v in per.items()):
            raise ValueError("by names only W1 to W4, each 0 or more.")
        per = {k: v for k, v in sorted(per.items()) if v > 0}
    apps[i] = {**apps[i], "walls": w, "checkedAt": _now(), "note": " ".join(str(note or "").split())[:300]}
    if t is None:
        apps[i].pop("taps", None)
    else:
        apps[i]["taps"] = t
    if per:
        apps[i]["by"] = per
    else:
        apps[i].pop("by", None)
    store.update(f"projects/{pid}", {"apps": apps, "updatedAt": _now()})
    return apps[i]


def counts(store) -> dict:
    """{project id: {"plans": n, "records": n}} for the page."""
    out = {p["id"]: {"plans": 0, "records": 0} for p in all_projects(store)}
    for p in store.find("plans"):
        k = str(p.get("project") or KAI)
        out.setdefault(k, {"plans": 0, "records": 0})["plans"] += 1
    for r in store.find("records"):
        k = of_record(r)
        out.setdefault(k, {"plans": 0, "records": 0})["records"] += 1
    return out


def owner(store, op: str, project: str = "", name: str = "", plan: str = "", value=None, session: str = "") -> str:
    """The owner's moves from the Projects page and Settings (a command the bridge runs itself, no Claude run)."""
    if op not in OPS:
        raise ValueError(f"no project action {op!r}; the actions are {', '.join(OPS)}")
    if op == "create":
        return f"project {create(store, name)} made"
    if op == "rename":
        rename(store, project, name)
        return f"project {project} renamed to {name}"
    if op == "set_default":
        set_default(store, project)
        return f"default project is {project}"
    if op == "delete":
        delete(store, project)
        return f"project {project} deleted"
    if op == "move_plan":
        n = move_plan(store, plan, project)
        return f"plan {plan} moved to {project} with {n} records"
    if op == "add_app":
        v = value if isinstance(value, dict) else {}
        add_app(store, project, name, v.get("kind"), v.get("target"))
        return f"app {name} added to project {project}"
    if op == "remove_app":
        remove_app(store, project, name)
        return f"app {name} removed from project {project}"
    if op == "move_session":
        move_session(store, session, project)
        publish_now(store)  # the page shows the move at once, not at the next count
        return f"session {session[:8]} moved to {project or 'no project'}"
    set_cost_cap(store, value)
    return f"cost cap is ${cost_cap(store):.2f}"


# -- What runs in each project (the owner, 2026-12-22, on the flow rating's fix B: "do B C F fixes") ------------------
# The Projects page showed plans and KB counts only: no sessions, no live runs, no cost. The bridge counts them once
# for the page (projectStats/now), so the page reads one small record instead of every run.

STATS = "projectStats/now"
STATS_DAYS = 30  # the runs counted: the last 30 days, and every run going or held now
STATS_TOP = 5    # sessions listed per project: the ones at work first, then the newest
RUNS = ("start", "message")  # the commands that are a run of a session


def _blank() -> dict:
    return {"sessions": 0, "runs": 0, "costUsd": 0.0, "running": 0, "held": 0, "lastAt": "", "top": []}


def stats(store, now: datetime | None = None) -> dict:
    """{"at", "days", "projects": {project id: counts}, "free": counts, "linked": {session id: project id}}. A run's project: its plan's project, else
    the project the owner moved its session to, else the project its start named (Start here, the Start box), else the
    project its session last worked for; a run with none of these is free. counts: sessions, runs and costUsd of the
    last STATS_DAYS days, running (running or stopping now) and held (new, waiting or paused now), lastAt, top: the
    STATS_TOP sessions, the ones at work first, and all: every session of the project, of any age."""
    return _count(store, now)[0]


def _count(store, now: datetime | None = None) -> tuple[dict, dict[str, dict]]:
    """(stats, {session id: its sessionLinks row}): one pass over the plans, the runs and the sessions."""
    from .titles import work_title

    now = now or datetime.now(timezone.utc)
    since = (now - timedelta(days=STATS_DAYS)).isoformat(timespec="seconds")[:19]
    ids = {p["id"] for p in all_projects(store)}
    fallback = default_project(store)
    plan_of: dict[str, str] = {}
    by_session: dict[str, str] = {}
    bound: set[str] = set()  # sessions that hold a plan or ran for one: the plan's project decides, never a hand move
    for p in store.find("plans", with_id=True):
        pj = str(p.get("project") or "")
        plan_of[str(p.get("id") or p["__id"])] = pj if pj in ids else fallback
        if p.get("sessionId"):
            by_session[str(p["sessionId"])] = plan_of[str(p.get("id") or p["__id"])]
            bound.add(str(p["sessionId"]))
    rows = sorted((c for c in store.find("commands") if c.get("action") in RUNS), key=lambda c: str(c.get("createdAt") or "")[:19])
    bound |= {str(c["sessionId"]) for c in rows if c.get("planId") and c.get("sessionId")}
    picks = {str(p.get("id") or p["__id"]): str(p.get("project") or "") for p in store.find(PICKS, with_id=True)}
    picks = {sid: pj for sid, pj in picks.items() if pj in ids and sid not in bound}

    def own(c: dict) -> str:
        if c.get("planId") and str(c["planId"]) in plan_of:
            return plan_of[str(c["planId"])]
        if str(c.get("sessionId") or "") in picks:
            return picks[str(c["sessionId"])]
        pj = str(c.get("project") or "")
        return pj if pj in ids else ""

    for c in rows:  # oldest first: the project a session worked for last wins
        if own(c) and c.get("sessionId"):
            by_session[str(c["sessionId"])] = own(c)
    by_session.update(picks)  # the owner's own move, also for a session with no run on the dashboard
    out: dict[str, dict] = {}
    sess: dict[tuple[str, str], dict] = {}
    ever: dict[str, dict] = {}  # every session with a run, of any age: its runs, cost and state now
    for c in rows:
        at, status = str(c.get("createdAt") or "")[:19], c.get("status")
        running, held = status in ("running", "stopping"), status in ("new", "waiting", "paused")
        sid = str(c.get("sessionId") or "")
        cost = float(c.get("costUsd") or 0)
        recent = at >= since or running or held
        pj = own(c) or by_session.get(sid, "")
        for g in (out.setdefault(pj, _blank()) if recent else None, (sess.setdefault((pj, sid), {"id": sid, **_blank()}) if sid else None) if recent else None,
                  ever.setdefault(sid, {"id": sid, **_blank()}) if sid and sid != "unknown" else None):
            if g is not None:
                g["runs"] += 1
                g["costUsd"] += cost
                g["running"] += int(running)
                g["held"] += int(held)
                g["lastAt"] = max(g["lastAt"], at)
    for (pj, _sid) in sess:
        out[pj]["sessions"] += 1

    def title_of(row: dict) -> str:
        title = str(row.get("title") or "").strip() or str(row.get("firstPrompt") or "").strip().split("\n")[0]
        return (work_title(title) or title)[:160]  # an older title still carries a handoff wrapper (titles.py)

    docs = {str(d.get("id") or d["__id"]): d for d in store.find("sessions", with_id=True)}
    for pj, g in out.items():
        mine = sorted((s for (k, _), s in sess.items() if k == pj), key=lambda s: (s["running"] + s["held"] > 0, s["lastAt"]), reverse=True)
        for s in mine[:STATS_TOP]:
            g["top"].append({"id": s["id"], "title": title_of(docs.get(s["id"]) or {}), "runs": s["runs"], "costUsd": round(s["costUsd"], 2),
                             "running": s["running"], "held": s["held"], "lastAt": s["lastAt"]})
        g["costUsd"] = round(g["costUsd"], 2)
    # one row per session, of any age, also a session that never ran on the dashboard (started in a terminal)
    links: dict[str, dict] = {}
    all_of: dict[str, int] = {}
    for sid in sorted(set(docs) | set(ever)):
        e, d = ever.get(sid) or _blank(), docs.get(sid) or {}
        pj = by_session.get(sid, "")
        last = max(e["lastAt"], str(d.get("lastAt") or "")[:19])
        links[sid] = {"id": sid, "project": pj, "title": title_of(d), "runs": e["runs"], "costUsd": round(e["costUsd"], 2),
                      "running": e["running"], "held": e["held"], "lastAt": last,
                      # the page's order: at work first, then held, then the newest (one field, so it pages by 10)
                      "sort": f"{2 if e['running'] else 1 if e['held'] else 0}|{last}",
                      "movable": sid not in bound, "byHand": sid in picks}
        all_of[pj] = all_of.get(pj, 0) + 1
    projects_out = {pid: {**(out.get(pid) or _blank()), "all": all_of.get(pid, 0)} for pid in sorted(ids)}
    return ({"at": now.isoformat(timespec="seconds"), "days": STATS_DAYS,
             "projects": projects_out, "free": {**(out.get("") or _blank()), "all": all_of.get("", 0)},
             # every session that belongs to a project, of any age: a session not in it is free, and the page
             # marks it "no project" (the owner, 2026-12-22: "A. Keep the group, add a link on each free session")
             "linked": dict(sorted(by_session.items()))}, links)


def _write_links(store, links: dict[str, dict], known: dict[str, dict] | None) -> dict[str, dict]:
    """Writes only the sessionLinks rows that changed and drops the rows of sessions that are gone. known: the rows
    as last written (None: read them from the store)."""
    if known is None:
        known = {str(d.get("id") or d["__id"]): {k: v for k, v in d.items() if k != "__id"} for d in store.find(LINKS, with_id=True)}
    todo = {f"{LINKS}/{sid}": row for sid, row in links.items() if known.get(sid) != row}
    if todo:
        store.put_many(todo)
    for sid in set(known) - set(links):
        store.delete(f"{LINKS}/{sid}")
    return links


def publish_now(store) -> None:
    """Counts and writes at once (after the owner's move of a session)."""
    s, links = _count(store)
    _write_links(store, links, None)  # the rows first: the page reads them again when the count moves
    store.put_many({STATS: s})


def publish_stats(store, state: dict, every: float = 10.0, clock=time.time) -> bool:
    """Writes projectStats/now when a command changed since the last count, at most once every `every` seconds, and
    only when a number changed. state: the caller's dict, kept between rounds. True when it wrote."""
    seq = (store.seq("commands"), store.seq("sessions"), store.seq(PICKS), store.seq("plans"))
    if seq == state.get("seq") or clock() - state.get("at", 0.0) < every:
        return False
    s, links = _count(store)
    state.update(seq=seq, at=clock())
    state["links"] = _write_links(store, links, state.get("links"))  # a session's row: written only when it changed
    body = {k: v for k, v in s.items() if k != "at"}
    if body == state.get("body"):
        return False
    state["body"] = body
    store.put_many({STATS: s})
    return True


# -- The project map of a free session (the owner, 2026-12-22, review a35f6191, auto discovery) ------------------------
# "this idea is for the free session I create to act as an orchestrator, this is for the future when I need to do Q&A
# or act as the reporter first, for the real work on the project must stay inside the project."; the pick "A. Project
# map at start + ask on demand, with your pick as override (ways 1 + 2)". Way 1: a free session gets one line per
# project at its start and reads a project's KB only when it asks (record_query(project=...)), read-only. A session
# that works for a project never gets the map and never reads another project's KB (wall 2 stays for project work).

MAP_HEAD = ("Projects you can ask (read-only). Real work on a project stays inside that project.\n"
            "To read a project's knowledge base: record_query(project=\"<id>\", about=\"<your question>\").")


def is_free(store, command: dict | None = None, session_id: str = "") -> bool:
    """True for a free session: its run names no plan and no project, it holds no plan, and no earlier run of it
    worked for a plan or a project (the same rule as stats() "linked", read for one session)."""
    c = command or {}
    if c.get("planId") or (c.get("project") and get(store, str(c["project"]))):
        return False
    if not session_id or session_id == "unknown":
        return True
    if store.where("plans", "sessionId", session_id):
        return False
    if session_project(store, session_id):  # the owner moved it into a project by hand
        return False
    ids = {p["id"] for p in all_projects(store)}
    return not any(r.get("planId") or str(r.get("project") or "") in ids
                   for r in store.where("commands", "sessionId", session_id) if r.get("action") in RUNS)


PICKED = "picked by the owner"  # way 2: the projects the owner pressed at the start (Ask projects, /r #project)
PICKED_K = 3                    # records of each picked project that go with the first message


def picked_of(store, command: dict | None) -> list[str]:
    """The projects the owner picked at this start (askProjects on the command), the ones that exist, in his order."""
    ids = {p["id"] for p in all_projects(store)}
    out: list[str] = []
    for x in (command or {}).get("askProjects") or []:
        if str(x) in ids and str(x) not in out:
            out.append(str(x))
    return out


def picked_records(store, picked: list[str], text: str, embed=None) -> tuple[str, list[str]]:
    """(the block, the record ids): the PICKED_K records of each picked project that match the message best, read-only
    (the owner, 2026-12-22, review a35f6191 v5: "A. Chips in the Start box + #project in /r")."""
    from .records import TYPES, Records, query_of

    lines, ids = [], []
    for pid in picked:
        rec = Records(store, by="bridge", project=pid) if embed is None else Records(store, embed, by="bridge", project=pid)
        for r in rec.search(query_of(text), "", PICKED_K)["results"]:
            ids.append(r["id"])
            lines.append(f"- [{pid}] {r['id']} [{TYPES[r['type']]}] {' '.join(str(r.get('text') or '').split())[:300]}")
    if not lines:
        return "", []
    return "Records of the projects the owner picked for this session (read-only; ask for more with record_query(project=...)):\n" + "\n".join(lines), ids


def project_map(store, picked: list[str] | None = None) -> str:
    """One line per project: id, name, open plans and the newest one, KB records, last work. The projects the owner
    picked come first, marked; the rest by name."""
    st = (store.get(STATS) or stats(store)).get("projects") or {}
    plans, n = list(store.find("plans")), counts(store)
    fallback = default_project(store)
    lines = [MAP_HEAD]
    picked = picked or []
    for p in sorted(all_projects(store), key=lambda p: (picked.index(p["id"]) if p["id"] in picked else len(picked), str(p.get("name") or "").lower())):
        pid = p["id"]
        open_ = sorted((q for q in plans if (str(q.get("project") or "") or fallback) == pid and q.get("status") == "open"),
                       key=lambda q: str(q.get("updatedAt") or ""), reverse=True)
        g = st.get(pid) or _blank()
        last = " ".join(str(g["top"][0].get("title") or "").split())[:70] if g.get("top") else ""
        lines.append(f"- {pid}: {p.get('name') or pid}" + (f" ({PICKED})" if pid in picked else "") + f" | {len(open_)} open plans"
                     + (f", newest: {' '.join(str(open_[0].get('title') or '').split())[:60]}" if open_ else "")
                     + f" | {n.get(pid, {}).get('records', 0)} KB records"
                     + (f" | last work {str(g.get('lastAt') or '')[:10]}: {last}" if last else ""))
    return "\n".join(lines)


REFUSED = ("Refused: this session works for a plan or a project, and real work on a project stays inside that project "
           "(no project's KB records show in another project). Only a free session reads other projects.")


def reader_for(store, project: str, command: dict | None, session_id: str):
    """What record_query(project=...) reads with: a Records reader of the asked project for a free session (reads
    only: record_add and record_edit never take it); the refusal as text for a session that works for a plan or a
    project (wall 2); the project map for "?" or an id that is no project."""
    from .records import Records

    if not is_free(store, command, session_id):
        return REFUSED
    if not get(store, project):
        return ("" if project == "?" else f"No project {project!r}.\n") + project_map(store)
    return Records(store, by=session_id, project=project)


# -- A reporter inside one project, sent by a free session (the Report leader) ------------------------------------------
# The owner (2026-12-24, review 3564e871, on the leader's ask): "User can ask the leader to ask for latest work report of
# each project via spawn 1 sub-agent inside the specific project. Only 1 sub-agent spawn at one time"; 2026-12-25:
# "Create the new bridge tool now". The inbox tool project_report (inbox.py) writes one start command inside the asked
# project: a fresh session of that project (it gets the project's own records first, as every run of it does), told to
# read and report only, started with no edit tools (readOnly, runs.py _start). Its last message is the report: the tool
# reads it from the run's output file on this box, where every run's text stays (the owner, 2026-11-08: "the dashboard
# only load the file stored on the PC"), so the reporter runs on the asker's box. One reporter at a time over the whole dashboard: a second ask is refused while one is going.

REPORT_LIVE = ("new", "waiting", "running", "paused", "stopping")
REPORT_Q = "What is the latest work of this project, and what is open?"
REPORT_ONLY_FREE = ("Refused: only a free session (no plan, no project) sends a reporter into a project. This session "
                    "works for a plan or a project, and real work on a project stays inside that project.")


def report_prompt(name: str, question: str) -> str:
    return (f"You are a reporter inside the project \"{name}\". The Report leader of this dashboard sent you, for the owner.\n\n"
            "Rules of this run:\n"
            "- Read-only. Change no file, start no build, no job and no other agent, write no record, post no card "
            "(no inbox_result, inbox_ask, inbox_suggest, record_add, plan_start).\n"
            "- Read this project's knowledge base with record_query(about=...), its plans with plan_get, and, when this "
            "folder is a git checkout, its newest commits with a read-only git log.\n"
            "- Report only what you read. Where nothing is recorded, write \"no record\". Never guess.\n"
            "- Your last message is the report itself and nothing else: bullet points, one line each: the latest work "
            "with its date, the open plans and their phase, what waits for the owner; the record id (dec:12) or the "
            "commit id after each line it comes from. At most 30 lines. Then end the run.\n\n"
            f"The question:\n{question.strip() or REPORT_Q}")


def reports_going(store) -> list[dict]:
    """The reporters not ended yet, over the whole dashboard (\"Only 1 sub-agent spawn at one time\")."""
    return [c for st in REPORT_LIVE for c in store.where("commands", "status", st) if c.get("reportBy")]


def report_folder(store, pid: str, fallback: str) -> str:
    """Where the reporter runs: the folder of the project's newest plan that has one, else the asking session's."""
    own = sorted((p for p in plans_of(store, pid) if p.get("cwd")), key=lambda p: str(p.get("updatedAt") or p.get("createdAt") or ""), reverse=True)
    return str(own[0]["cwd"]) if own else fallback


def start_report(store, session_id: str, command: dict | None, machine: str, cwd: str, project: str, question: str) -> str:
    """Writes the reporter's start command and returns its id. ValueError with the reason when it is refused: the
    asker is not free, the project is unknown (the reason carries the project map), or a reporter is going."""
    import uuid

    if not is_free(store, command, session_id):
        raise ValueError(REPORT_ONLY_FREE)
    p = get(store, project)
    if not p:
        raise ValueError(("" if project in ("", "?") else f"No project {project!r}.\n") + project_map(store))
    going = reports_going(store)
    if going:
        g = going[0]
        raise ValueError(f"Refused: one reporter at a time. Reporter {g['id']} is {g.get('status')} in project "
                         f"{g.get('project')}; wait for it with project_report(id=\"{g['id']}\").")
    c = command or {}
    cid = uuid.uuid4().hex[:20]
    q = " ".join(str(question or "").split())[:2000]
    store.put_many({f"commands/{cid}": {
        "id": cid, "action": "start", "machine": machine, "folder": report_folder(store, project, cwd),
        "prompt": report_prompt(str(p.get("name") or project), q), "project": project, "readOnly": True,
        "reportBy": session_id, "reportFor": str(c.get("id") or ""), "ownerText": f"Report: {q or REPORT_Q}"[:300],
        **({"mode": c["permissionMode"]} if c.get("permissionMode") in ("auto", "manual") else {}),
        **({k: c[k] for k in ("model", "effort") if c.get(k)}),
        "status": "new", "createdAt": _now()}})
    return cid


def report_state(store, cid: str, out_dir=None) -> tuple[str, str]:
    """(state, text) of a reporter: "going" with what it does now; "done" with its report; "failed" with why;
    "none" when the id is no reporter."""
    c = store.get(f"commands/{cid}") or {}
    if not c.get("reportBy"):
        return "none", f"No reporter {cid}."
    st = str(c.get("status") or "")
    if st in REPORT_LIVE:
        return "going", f"Reporter {cid} is {st} in project {c.get('project')}" + (f": {(c.get('headline') or {}).get('now')}" if (c.get("headline") or {}).get("now") else ".")
    text = ""
    if out_dir is not None:
        try:
            from .runs import parse_result
            r = parse_result((out_dir / f"{cid}.out").read_text(encoding="utf-8", errors="replace"))
            text = "" if r.get("is_error") else str(r.get("result") or "")
        except OSError:
            text = ""
    if st == "done" and text:
        return "done", text
    return "failed", f"Reporter {cid} ended ({st or 'no state'}) with no report" + (f": {c.get('error')}" if c.get("error") else ".")
