"""The lookup table of the local database (the owner's idea, 2026-12-24: "can we create a lookup table to pre-filter and
faster the search? with index for the projects and enough data to display. Follow up with stored procedure and noted
down data so later anything touch or change can look it up?").

Before: a search read and decoded every record of its collection (402 plan versions, 27 MB, 0.19 s a search). Now a
search asks the lookup first and reads only the records that hit; the same check as before then runs on them, so the
result is the same.

What lives INSIDE the database file (the owner's picks, question 21a906daceb742a383a4):
  look          one small row per record and key: (coll, field, value, path). "A. Every record of a project": every
                record that has a project of its own, a plan or a session also gets the key "@project".
  look_show     one small display row per plan version ("A. Plan versions now, others when measured slow").
  look_keys     the note: every key, what it is for, who reads it ("A. In the database, a page made from it, and a
  look_shown    test"); look_shown notes the display rows. docs/DATA.md is made from these two tables (render()).
  triggers      SQLite has no stored procedures; the owner's pick: "A. Triggers and views inside the database". The
                triggers keep look and look_show right on every write to docs, whoever writes: the bridge, a
                session's inbox server that still runs older code, or a script. No Python code keeps them.
  views         project_records, plan_version_rows: the named searches.

IMPORTANT, for anyone who touches this:
  - docs is the truth. look and look_show are made from it and can be made again at any time (rebuild()).
  - Never write to look, look_show, look_keys or look_shown by hand, and never drop a look_* trigger: a lookup that
    misses a row makes a search miss a record without any error.
  - A change to KEYS, SHOWN or any SQL here needs VERSION + 1: the next process that opens the database then drops
    and builds everything again in one step. A process with older code sees a newer number and searches the old way
    (reading the collection), which is always right.
  - A new search by a field: add the field to KEYS with its purpose and readers (the test test_lookup.py fails
    until it is noted here or in NOT_KEYED), VERSION + 1, then run render() into docs/DATA.md.
"""

from __future__ import annotations

import sqlite3

VERSION = 1
KV = "look"          # kv row that holds the installed VERSION
PROJECT = "@project"  # the key of a record's project (its own, its plan's, or its session's)
MAX_TEXT = 200       # a text value longer than this is not a key (a search by such a value reads the old way)
DEFAULT_PROJECT = "kai"  # projects.py KAI: a plan with no project counts there

# field -> (what it is for, who searches by it). The note the owner asked for; look_keys holds the same rows.
KEYS: dict[str, tuple[str, str]] = {
    "planId": ("the plan a record belongs to (versions, steps, questions, runs, evidence, results)",
               "the plan page, the Office floors, runs.py, inbox.py, results.py, evidence.py, rounds.py"),
    "sessionId": ("the Claude session a record belongs to (runs, questions, plans, live beats)",
                  "the session page, runs.py, inbox.py, projects.py, forks.py"),
    "status": ("the state of a run or an inbox item (new, waiting, running, done, open, answered)",
               "the bridge's command loop (commands new or waiting), status.py, inbox.py"),
    "state": ("the state of a round, a chain or a big job", "rounds.py, chain.py, bigjob.py"),
    "kind": ("the kind of an inbox item or a push subscription", "inbox.py, push.py"),
    "machine": ("the machine a plan or an inbox item was made on", "inbox.py, runs.py"),
    "project": ("the project a plan, a KB record or a session row names itself", "projects.py, records.py, the Projects page"),
    "plan": ("the plan a KB record applies to", "records.py, the Knowledge page"),
    "type": ("the type of a KB record (dec, att, les, rule, find)", "records.py, the Knowledge page"),
    "area": ("the area of a KB record", "records.py"),
    "reviewId": ("the review card a question belongs to", "inbox.py"),
    "batchId": ("the batch of questions an inbox item was asked in", "the inbox page"),
    "itemId": ("the inbox item a version row belongs to", "the inbox version log"),
    "resultId": ("the result a file put belongs to", "puts.py"),
    "sourceSessionId": ("the session a run was started from", "runs.py"),
    "freshFrom": ("the session a fresh session continues", "runs.py"),
    "forkOf": ("the run a fork was made from", "forks.py"),
    "forkOf.planId": ("the plan a plan was forked from", "the plan page"),
    "n": ("the number of a plan version or of an inbox version", "the plan page, the inbox version log"),
    "action": ("what a run does (run, evidence, step_check, check)", "the page's check runs list (data.ts useCheckRuns)"),
    "id": ("a record's own id, for a search of several records by id", "the inbox page (parents of answered questions)"),
    "session": ("the play session a play call belongs to", "the play page (data.ts playCalls)"),
    "personal": ("true on a personal mark, run or session", "the Personal tab (data.ts usePersonalMarks, usePersonalRuns, usePersonalSessions)"),
    "lead": ("true on the plan picks row of a lead plan", "the page (data.ts planPicks)"),
    "level": ("the level of an order (field)", "the Office orders (data.ts useFieldOrders)"),
    PROJECT: ("the project of a record: its own project, else its plan's project, else its session's project. "
              "Kept on every record that has one of the three; moved by a trigger when a plan or a session moves",
              "a search with the filter (\"@project\", \"==\", <project id>); the view project_records"),
}
# Searched fields that are NOT keys, each with why (test_lookup.py: every searched field is in KEYS or here).
NOT_KEYED: dict[str, str] = {
    "lastAt": "a range and sort field (sessions newest first): the lookup answers equality only",
    "beatAt": "a range field (live sessions of the last minutes)",
    "startedAt": "a range field (runs since a time)",
    "createdAt": "a sort field",
    "updatedAt": "a sort field",
    "deletedAt": "a sort field of the trash",
    "at": "a sort field",
    "day": "a range and sort field (usage by day)",
    "openedAt": "a sort field (play sessions)",
    "ts": "a sort field (play calls)",
    "date": "a sort field of the money entries, which stay on Firestore",
    "savedAt": "a sort field of the money entries, which stay on Firestore",
    "enteredAt": "a sort field of the money entries, which stay on Firestore",
}

# coll -> (the fields a display row holds, as pick names; what it is for; who reads it; the SQL of the row from {d})
_PV_SHOW = (
    "json_patch('{{}}', json_object("
    "'id', json_extract({d}, '$.id'), 'planId', json_extract({d}, '$.planId'), 'n', json_extract({d}, '$.n'), "
    "'parent', json_extract({d}, '$.parent'), 'note', json_extract({d}, '$.note'), "
    "'createdAt', json_extract({d}, '$.createdAt'), 'phase', json_extract({d}, '$.phase'), "
    "'parts', CASE WHEN json_type({d}, '$.parts') = 'object' THEN json_patch('{{}}', json_object('steps', "
    "CASE WHEN json_type({d}, '$.parts.steps') = 'array' THEN json((SELECT json_group_array(json_patch('{{}}', "
    "CASE WHEN e.type = 'object' THEN json_object('id', json_extract(e.value, '$.id'), 'title', json_extract(e.value, '$.title')) "
    "ELSE '{{}}' END)) FROM json_each({d}, '$.parts.steps') e)) END)) END))"
)
SHOWN: dict[str, tuple[tuple[str, ...], str, str, str]] = {
    "planVersions": (
        ("id", "planId", "n", "parent", "note", "createdAt", "phase", "parts.steps.id", "parts.steps.title"),
        "a plan version without its text and its parts: its plan, number, parent, note, date, phase, and the id and "
        "title of each step. A whole version is up to 289 KB; its display row about 1 KB",
        "the Office floors (data.ts useVersionSteps, a read with pick); any list of versions that asks only these fields",
        _PV_SHOW,
    ),
}


def _keys_of(c: str, p: str, d: str) -> str:
    """One look row per noted key the record holds as a short plain value."""
    return (f"SELECT {c}, k.field, json_extract({d}, '$.' || k.field), {p} FROM look_keys k "
            f"WHERE k.field != '{PROJECT}' AND json_type({d}, '$.' || k.field) IN ('text', 'integer', 'real', 'true', 'false') "
            f"AND (json_type({d}, '$.' || k.field) != 'text' OR length(json_extract({d}, '$.' || k.field)) <= {MAX_TEXT})")


def _project_of(c: str, d: str) -> str:
    """A record's project: its own, else its plan's (a plan with none: the default project), else its session's."""
    own = f"CASE WHEN json_type({d}, '$.project') = 'text' AND length(json_extract({d}, '$.project')) BETWEEN 1 AND {MAX_TEXT} THEN json_extract({d}, '$.project') END"
    plan = (f"CASE WHEN json_type({d}, '$.planId') = 'text' THEN (SELECT COALESCE(NULLIF(CASE WHEN json_type(p.data, '$.project') = 'text' "
            f"THEN json_extract(p.data, '$.project') END, ''), '{DEFAULT_PROJECT}') FROM docs p WHERE p.path = 'plans/' || json_extract({d}, '$.planId')) END")
    sid = (f"COALESCE(CASE WHEN json_type({d}, '$.sessionId') = 'text' THEN json_extract({d}, '$.sessionId') END, "
           f"CASE WHEN {c} = 'sessions' AND json_type({d}, '$.id') = 'text' THEN json_extract({d}, '$.id') END)")  # a session's own record: its id
    sess = (f"(SELECT NULLIF(CASE WHEN json_type(s.data, '$.project') = 'text' THEN json_extract(s.data, '$.project') END, '') "
            f"FROM docs s WHERE s.path = 'sessionLinks/' || {sid})")
    return f"COALESCE({own}, CASE WHEN {c} = 'plans' THEN '{DEFAULT_PROJECT}' END, {plan}, {sess})"


def _project_row(c: str, p: str, d: str) -> str:
    x = _project_of(c, d)
    return f"SELECT {c}, '{PROJECT}', {x}, {p} WHERE {x} IS NOT NULL"


def _show_rows(where: str, d: str = "x.data") -> str:
    parts = [f"SELECT x.path, x.coll, {sql.format(d=d)} FROM docs x WHERE x.coll = '{coll}' AND {where}" for coll, (_f, _w, _r, sql) in SHOWN.items()]
    return " UNION ALL ".join(parts)


def _children(field: str, value: str, of: str) -> str:
    """The records that follow a plan (field planId) or a session (field sessionId) for their project."""
    own = f" UNION SELECT 'sessions/' || {value}" if field == "sessionId" else ""  # the session's own record follows too
    return f"SELECT path FROM look WHERE field = '{field}' AND value = {value} AND path != {of}{own}"


def _rekey(field: str, value: str, of: str) -> str:
    kids = _children(field, value, of)
    return (f"DELETE FROM look WHERE field = '{PROJECT}' AND path IN ({kids});"
            f"INSERT INTO look SELECT c.coll, '{PROJECT}', {_project_of('c.coll', 'c.data')}, c.path FROM docs c "
            f"WHERE c.path IN ({kids}) AND {_project_of('c.coll', 'c.data')} IS NOT NULL;")


_PJ = "CASE WHEN json_type({d}, '$.project') = 'text' THEN json_extract({d}, '$.project') END"
_MOVED = f"{_PJ.format(d='new.data')} IS NOT {_PJ.format(d='old.data')}"

TABLES = f"""
CREATE TABLE look_keys (field TEXT PRIMARY KEY, purpose TEXT NOT NULL, readers TEXT NOT NULL) WITHOUT ROWID;
CREATE TABLE look_shown (coll TEXT PRIMARY KEY, fields TEXT NOT NULL, purpose TEXT NOT NULL, readers TEXT NOT NULL) WITHOUT ROWID;
CREATE TABLE look (coll TEXT NOT NULL, field TEXT NOT NULL, value NOT NULL, path TEXT NOT NULL, PRIMARY KEY (coll, field, value, path)) WITHOUT ROWID;
CREATE INDEX look_path ON look (path);
CREATE INDEX look_field ON look (field, value);
CREATE TABLE look_show (path TEXT PRIMARY KEY, coll TEXT NOT NULL, show TEXT NOT NULL) WITHOUT ROWID;
CREATE INDEX look_show_coll ON look_show (coll);
"""
_SHOWN_COLLS = ", ".join(f"'{c}'" for c in SHOWN)
# A trigger never uses INSERT OR IGNORE / OR REPLACE: the conflict rule of the statement that fired it (the store's
# upsert) replaces the trigger's own, and the write is then refused ("UNIQUE constraint failed", met in the first
# proof run, 2026-12-24). Every trigger deletes the rows it is about to write, so no insert can meet an old row.
TRIGGERS = f"""
CREATE TRIGGER look_doc_insert AFTER INSERT ON docs BEGIN
  DELETE FROM look WHERE path = new.path;
  INSERT INTO look {_keys_of('new.coll', 'new.path', 'new.data')};
  INSERT INTO look {_project_row('new.coll', 'new.path', 'new.data')};
END;
CREATE TRIGGER look_doc_update AFTER UPDATE OF data ON docs BEGIN
  DELETE FROM look WHERE path = old.path;
  INSERT INTO look {_keys_of('new.coll', 'new.path', 'new.data')};
  INSERT INTO look {_project_row('new.coll', 'new.path', 'new.data')};
END;
CREATE TRIGGER look_doc_delete AFTER DELETE ON docs BEGIN
  DELETE FROM look WHERE path = old.path;
  DELETE FROM look_show WHERE path = old.path;
END;
CREATE TRIGGER look_show_insert AFTER INSERT ON docs WHEN new.coll IN ({_SHOWN_COLLS}) BEGIN
  DELETE FROM look_show WHERE path = new.path;
  INSERT INTO look_show {_show_rows('x.path = new.path')};
END;
CREATE TRIGGER look_show_update AFTER UPDATE OF data ON docs WHEN new.coll IN ({_SHOWN_COLLS}) BEGIN
  DELETE FROM look_show WHERE path = new.path;
  INSERT INTO look_show {_show_rows('x.path = new.path')};
END;
CREATE TRIGGER look_plan_insert AFTER INSERT ON docs WHEN new.coll = 'plans' BEGIN
  {_rekey('planId', 'new.id', 'new.path')}
END;
CREATE TRIGGER look_plan_move AFTER UPDATE OF data ON docs WHEN new.coll = 'plans' AND {_MOVED} BEGIN
  {_rekey('planId', 'new.id', 'new.path')}
END;
CREATE TRIGGER look_plan_delete AFTER DELETE ON docs WHEN old.coll = 'plans' BEGIN
  {_rekey('planId', 'old.id', 'old.path')}
END;
CREATE TRIGGER look_session_insert AFTER INSERT ON docs WHEN new.coll = 'sessionLinks' BEGIN
  {_rekey('sessionId', 'new.id', 'new.path')}
END;
CREATE TRIGGER look_session_move AFTER UPDATE OF data ON docs WHEN new.coll = 'sessionLinks' AND {_MOVED} BEGIN
  {_rekey('sessionId', 'new.id', 'new.path')}
END;
CREATE TRIGGER look_session_delete AFTER DELETE ON docs WHEN old.coll = 'sessionLinks' BEGIN
  {_rekey('sessionId', 'old.id', 'old.path')}
END;
"""
VIEWS = f"""
CREATE VIEW project_records AS SELECT value AS project, coll, path FROM look WHERE field = '{PROJECT}';
CREATE VIEW plan_version_rows AS SELECT path, json_extract(show, '$.planId') AS planId, json_extract(show, '$.n') AS n,
  json_extract(show, '$.createdAt') AS createdAt, json_extract(show, '$.phase') AS phase, show FROM look_show WHERE coll = 'planVersions';
"""
# what the tables must hold, from docs alone: the first fill, and what check() compares with
FILL_LOOK = (f"{_keys_of('d.coll', 'd.path', 'd.data')}".replace("FROM look_keys k", "FROM docs d, look_keys k")
             + f" UNION ALL SELECT d.coll, '{PROJECT}', {_project_of('d.coll', 'd.data')}, d.path FROM docs d WHERE {_project_of('d.coll', 'd.data')} IS NOT NULL")
FILL_SHOW = _show_rows("1")
NAMES = {"table": ("look_keys", "look_shown", "look", "look_show"), "view": ("project_records", "plan_version_rows")}


def _drop(db) -> None:
    for kind, name in db.execute("SELECT type, name FROM sqlite_master WHERE name LIKE 'look%' OR name IN ('project_records', 'plan_version_rows')").fetchall():
        if kind in ("trigger", "view", "table"):
            db.execute(f"DROP {kind.upper()} IF EXISTS {name}")


def installed(db) -> int:
    """The VERSION the database holds; 0: none."""
    row = db.execute("SELECT v FROM kv WHERE k = ?", (KV,)).fetchone()
    try:
        return int(row[0]) if row else 0
    except ValueError:
        return 0


def install(db) -> bool:
    """Builds the lookup in one step when the database holds none or an older one; True when it is ready for this
    code. A database with a newer one is left alone (False): this code then searches the old way."""
    have = installed(db)
    if have == VERSION:
        return True
    if have > VERSION:
        return False
    db.execute("BEGIN IMMEDIATE")
    try:
        if installed(db) != VERSION:  # another process built it while this one waited
            _drop(db)
            for s in _statements(TABLES):
                db.execute(s)
            db.executemany("INSERT INTO look_keys VALUES (?, ?, ?)", [(f, why, who) for f, (why, who) in KEYS.items()])
            db.executemany("INSERT INTO look_shown VALUES (?, ?, ?, ?)", [(c, ", ".join(f), why, who) for c, (f, why, who, _s) in SHOWN.items()])
            db.execute(f"INSERT OR IGNORE INTO look {FILL_LOOK}")
            db.execute(f"INSERT OR REPLACE INTO look_show {FILL_SHOW}")
            for s in _statements(TRIGGERS) + _statements(VIEWS):
                db.execute(s)
            db.execute("INSERT INTO kv (k, v) VALUES (?, ?) ON CONFLICT(k) DO UPDATE SET v = excluded.v", (KV, str(VERSION)))
        db.execute("COMMIT")
    except BaseException:
        db.execute("ROLLBACK")
        raise
    return True


def _statements(script: str) -> list[str]:
    """The statements of a script, a trigger with its body kept whole (sqlite3 runs one statement per execute, and
    executescript would end the open transaction)."""
    out, cur = [], ""
    for line in script.strip().splitlines():
        cur += line + "\n"
        if sqlite3.complete_statement(cur):
            out.append(cur.strip())
            cur = ""
    if cur.strip():
        out.append(cur.strip())
    return out


def rebuild(db) -> None:
    """Drops the lookup and builds it again from docs (after a repair, or when check() finds a fault)."""
    db.execute("BEGIN IMMEDIATE")
    try:
        db.execute("DELETE FROM kv WHERE k = ?", (KV,))
        _drop(db)
        db.execute("COMMIT")
    except BaseException:
        db.execute("ROLLBACK")
        raise
    install(db)


def check(db) -> dict:
    """Compares look and look_show with what docs says they must hold. All four counts 0: the lookup is right."""
    def n(sql: str) -> int:
        return db.execute(f"SELECT COUNT(*) FROM ({sql})").fetchone()[0]
    want, have = f"SELECT * FROM ({FILL_LOOK})", "SELECT coll, field, value, path FROM look"
    want_s, have_s = f"SELECT * FROM ({FILL_SHOW})", "SELECT path, coll, show FROM look_show"
    return {"look_rows": n(have), "look_missing": n(f"{want} EXCEPT {have}"), "look_extra": n(f"{have} EXCEPT {want}"),
            "show_rows": n(have_s), "show_missing": n(f"{want_s} EXCEPT {have_s}"), "show_extra": n(f"{have_s} EXCEPT {want_s}"),
            "version": installed(db)}


def usable(value) -> bool:
    """A filter value the lookup holds as a key: a short text or a number (a list, a map or none reads the old way)."""
    if isinstance(value, str):
        return len(value) <= MAX_TEXT
    return isinstance(value, (int, float)) and value == value


def render(db) -> str:
    """docs/DATA.md, made from the note tables and the schema inside the database (the owner: "A. In the database, a
    page made from it, and a test")."""
    cell = lambda s: str(s).replace("|", "\\|").replace("\n", " ")
    out = ["# The lookup tables of the bridge database", "",
           "Made by `python -m agent_bridge.lookup` from the tables `look_keys` and `look_shown` inside the database. Never edit it by",
           "hand: change `bridge/agent_bridge/lookup.py` (KEYS, SHOWN, VERSION + 1) and make the page again. A test",
           "(`bridge/tests/test_lookup.py`) fails when this page differs from the database, and when code searches by a",
           "field that is noted nowhere.", "",
           "The owner, 2026-12-24: \"can we create a lookup table to pre-filter and faster the search? with index for the",
           "projects and enough data to display. Follow up with stored procedure and noted down data so later anything",
           "touch or change can look it up?\"", "",
           "## Read this before you touch the database", "",
           "- `docs` is the truth: one row per record, its data as JSON text. Everything named `look*` is made from it.",
           "- Triggers inside the database keep the lookup right on every write, whoever writes (SQLite has no stored",
           "  procedures; the owner picked \"A. Triggers and views inside the database\"). No Python code keeps it.",
           "- Never write to a `look*` table by hand and never drop a `look_*` trigger: a lookup that misses a row makes a",
           "  search miss a record, with no error.",
           "- After any change to keys, display rows or SQL: `VERSION` + 1 in `lookup.py`. The next process that opens the",
           "  database builds everything again in one step. Older code that meets a newer version searches the old way.",
           "- To check a database: `python -m agent_bridge.lookup check <file>` (all missing and extra counts must be 0).",
           "  To build it again from `docs`: `python -m agent_bridge.lookup rebuild <file>`.", "",
           f"Version of the lookup: {installed(db)}. A text value longer than {MAX_TEXT} letters is not a key.", "",
           "## Keys (table `look`: coll, field, value, path)", "",
           "A search with an equal or an in filter on one of these fields reads only the records that hit.", "",
           "| Key | What it is for | Who searches by it |", "|---|---|---|"]
    out += [f"| `{cell(f)}` | {cell(a)} | {cell(b)} |" for f, a, b in db.execute("SELECT field, purpose, readers FROM look_keys ORDER BY field")]
    out += ["", "## Display rows (table `look_show`: path, coll, show)", "",
            "A read that picks only these fields is answered from the display row; the whole record is not opened.", "",
            "| Collection | Fields | What it is for | Who reads it |", "|---|---|---|---|"]
    out += [f"| `{cell(c)}` | {cell(f)} | {cell(a)} | {cell(b)} |" for c, f, a, b in db.execute("SELECT coll, fields, purpose, readers FROM look_shown ORDER BY coll")]
    out += ["", "## Searched fields that are not keys", "", "| Field | Why |", "|---|---|"]
    out += [f"| `{cell(f)}` | {cell(w)} |" for f, w in sorted(NOT_KEYED.items())]
    out += ["", "## What the database holds for the lookup", "", "| Kind | Name | On |", "|---|---|---|"]
    out += [f"| {k} | `{n}` | `{t}` |" for k, n, t in db.execute(
        "SELECT type, name, tbl_name FROM sqlite_master WHERE name LIKE 'look%' OR name IN ('project_records', 'plan_version_rows') ORDER BY type, name")]
    out += ["", "## Views (the named searches)", "",
            "- `project_records (project, coll, path)`: every record of a project. `SELECT coll, path FROM project_records WHERE project = 'kai'`.",
            "- `plan_version_rows (path, planId, n, createdAt, phase, show)`: the display rows of plan versions.", ""]
    return "\n".join(out)


def main(argv: list[str]) -> int:
    """python -m agent_bridge.lookup            -> writes docs/DATA.md from a fresh database
       python -m agent_bridge.lookup check F    -> prints the check of database file F (read and compare only)
       python -m agent_bridge.lookup rebuild F  -> builds the lookup of F again from docs"""
    import json
    import tempfile
    from pathlib import Path
    if argv[:1] in (["check"], ["rebuild"]) and len(argv) == 2:
        db = sqlite3.connect(argv[1], timeout=30, isolation_level=None)
        try:
            if argv[0] == "rebuild":
                rebuild(db)
            print(json.dumps(check(db)))
        finally:
            db.close()
        return 0
    from .localdb import LocalStore
    with tempfile.TemporaryDirectory() as tmp:
        store = LocalStore(Path(tmp) / "data.sqlite")
        with store._db() as db:
            text = render(db)
    page = Path(__file__).resolve().parents[2] / "docs" / "DATA.md"
    page.write_text(text, encoding="utf-8", newline="\n")
    print(f"wrote {page}")
    return 0


if __name__ == "__main__":
    import sys
    raise SystemExit(main(sys.argv[1:]))
