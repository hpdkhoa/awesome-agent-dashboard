# The lookup tables of the bridge database

Made by `python -m agent_bridge.lookup` from the tables `look_keys` and `look_shown` inside the database. Never edit it by
hand: change `bridge/agent_bridge/lookup.py` (KEYS, SHOWN, VERSION + 1) and make the page again. A test
(`bridge/tests/test_lookup.py`) fails when this page differs from the database, and when code searches by a
field that is noted nowhere.

The owner, 2026-12-24: "can we create a lookup table to pre-filter and faster the search? with index for the
projects and enough data to display. Follow up with stored procedure and noted down data so later anything
touch or change can look it up?"

## Read this before you touch the database

- `docs` is the truth: one row per record, its data as JSON text. Everything named `look*` is made from it.
- Triggers inside the database keep the lookup right on every write, whoever writes (SQLite has no stored
  procedures; the owner picked "A. Triggers and views inside the database"). No Python code keeps it.
- Never write to a `look*` table by hand and never drop a `look_*` trigger: a lookup that misses a row makes a
  search miss a record, with no error.
- After any change to keys, display rows or SQL: `VERSION` + 1 in `lookup.py`. The next process that opens the
  database builds everything again in one step. Older code that meets a newer version searches the old way.
- To check a database: `python -m agent_bridge.lookup check <file>` (all missing and extra counts must be 0).
  To build it again from `docs`: `python -m agent_bridge.lookup rebuild <file>`.

Version of the lookup: 1. A text value longer than 200 letters is not a key.

## Keys (table `look`: coll, field, value, path)

A search with an equal or an in filter on one of these fields reads only the records that hit.

| Key | What it is for | Who searches by it |
|---|---|---|
| `@project` | the project of a record: its own project, else its plan's project, else its session's project. Kept on every record that has one of the three; moved by a trigger when a plan or a session moves | a search with the filter ("@project", "==", <project id>); the view project_records |
| `action` | what a run does (run, evidence, step_check, check) | the page's check runs list (data.ts useCheckRuns) |
| `area` | the area of a KB record | records.py |
| `batchId` | the batch of questions an inbox item was asked in | the inbox page |
| `forkOf` | the run a fork was made from | forks.py |
| `forkOf.planId` | the plan a plan was forked from | the plan page |
| `freshFrom` | the session a fresh session continues | runs.py |
| `id` | a record's own id, for a search of several records by id | the inbox page (parents of answered questions) |
| `itemId` | the inbox item a version row belongs to | the inbox version log |
| `kind` | the kind of an inbox item or a push subscription | inbox.py, push.py |
| `lead` | true on the plan picks row of a lead plan | the page (data.ts planPicks) |
| `level` | the level of an order (field) | the Office orders (data.ts useFieldOrders) |
| `machine` | the machine a plan or an inbox item was made on | inbox.py, runs.py |
| `n` | the number of a plan version or of an inbox version | the plan page, the inbox version log |
| `personal` | true on a personal mark, run or session | the Personal tab (data.ts usePersonalMarks, usePersonalRuns, usePersonalSessions) |
| `plan` | the plan a KB record applies to | records.py, the Knowledge page |
| `planId` | the plan a record belongs to (versions, steps, questions, runs, evidence, results) | the plan page, the Office floors, runs.py, inbox.py, results.py, evidence.py, rounds.py |
| `project` | the project a plan, a KB record or a session row names itself | projects.py, records.py, the Projects page |
| `resultId` | the result a file put belongs to | puts.py |
| `reviewId` | the review card a question belongs to | inbox.py |
| `session` | the play session a play call belongs to | the play page (data.ts playCalls) |
| `sessionId` | the Claude session a record belongs to (runs, questions, plans, live beats) | the session page, runs.py, inbox.py, projects.py, forks.py |
| `sourceSessionId` | the session a run was started from | runs.py |
| `state` | the state of a round, a chain or a big job | rounds.py, chain.py, bigjob.py |
| `status` | the state of a run or an inbox item (new, waiting, running, done, open, answered) | the bridge's command loop (commands new or waiting), status.py, inbox.py |
| `type` | the type of a KB record (dec, att, les, rule, find) | records.py, the Knowledge page |

## Display rows (table `look_show`: path, coll, show)

A read that picks only these fields is answered from the display row; the whole record is not opened.

| Collection | Fields | What it is for | Who reads it |
|---|---|---|---|
| `planVersions` | id, planId, n, parent, note, createdAt, phase, parts.steps.id, parts.steps.title | a plan version without its text and its parts: its plan, number, parent, note, date, phase, and the id and title of each step. A whole version is up to 289 KB; its display row about 1 KB | the Office floors (data.ts useVersionSteps, a read with pick); any list of versions that asks only these fields |

## Searched fields that are not keys

| Field | Why |
|---|---|
| `at` | a sort field |
| `beatAt` | a range field (live sessions of the last minutes) |
| `createdAt` | a sort field |
| `date` | a sort field of the money entries, which stay on Firestore |
| `day` | a range and sort field (usage by day) |
| `deletedAt` | a sort field of the trash |
| `enteredAt` | a sort field of the money entries, which stay on Firestore |
| `lastAt` | a range and sort field (sessions newest first): the lookup answers equality only |
| `openedAt` | a sort field (play sessions) |
| `savedAt` | a sort field of the money entries, which stay on Firestore |
| `startedAt` | a range field (runs since a time) |
| `ts` | a sort field (play calls) |
| `updatedAt` | a sort field |

## What the database holds for the lookup

| Kind | Name | On |
|---|---|---|
| index | `look_field` | `look` |
| index | `look_path` | `look` |
| index | `look_show_coll` | `look_show` |
| table | `look` | `look` |
| table | `look_keys` | `look_keys` |
| table | `look_show` | `look_show` |
| table | `look_shown` | `look_shown` |
| trigger | `look_doc_delete` | `docs` |
| trigger | `look_doc_insert` | `docs` |
| trigger | `look_doc_update` | `docs` |
| trigger | `look_plan_delete` | `docs` |
| trigger | `look_plan_insert` | `docs` |
| trigger | `look_plan_move` | `docs` |
| trigger | `look_session_delete` | `docs` |
| trigger | `look_session_insert` | `docs` |
| trigger | `look_session_move` | `docs` |
| trigger | `look_show_insert` | `docs` |
| trigger | `look_show_update` | `docs` |
| view | `plan_version_rows` | `plan_version_rows` |
| view | `project_records` | `project_records` |

## Views (the named searches)

- `project_records (project, coll, path)`: every record of a project. `SELECT coll, path FROM project_records WHERE project = 'kai'`.
- `plan_version_rows (path, planId, n, createdAt, phase, show)`: the display rows of plan versions.
