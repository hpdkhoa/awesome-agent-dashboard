# Guide

Everything the [README](../README.md) leaves out: setup, each part, and how it works. Moved here word for word from the README on 2026-12-09.

A one-owner web portal over your own Claude Code: display, summarize, Q&A and explore your sessions.

- Claude Code runs only on your own machine, signed in through Anthropic's own flow. The portal never stores a Claude
  token.
- Only your one Google account gets in. The Firestore rules are the lock.
- Every install is one owner: another person runs their own install, with their own `.env`, Firebase project and
  machine.

Status: P3 (start and stop sessions from the page; tool approvals in the inbox).

## Set up your own install

1. Create a Firebase project. In Authentication, turn on the Google provider only. Add your site's domain to the
   authorized domains.
2. Copy `.env.example` to `.env` and fill it in. `.env` is never committed.
3. Deploy the lock: `npm run rules:deploy`. It writes `firestore.rules` from the template with your email, on your
   machine only, and sends it to your Firebase project.
4. Cloudflare (Workers with static assets, set in `wrangler.jsonc`): build command `npm run build`, deploy command
   `npx wrangler deploy`, and the `VITE_FIREBASE_*` values from your
   `.env` as build variables. Your email is not one of them.

## The bridge (P1)

The bridge runs on each machine that runs Claude Code. It reads Claude Code's own session logs and sends each
session's title, last prompt and reply (secrets removed, cut short), and its token counts to your Firestore. It never
runs `claude` in P1.

```bash
cd bridge
pip install -e .
python -m agent_bridge signin        # once: sign in with your Google account in the browser
python -m agent_bridge sync --dry-run   # count only, write nothing
python -m agent_bridge watch         # sync every minute
```

To keep it running in the background and start it at log on:

```bash
powershell -ExecutionPolicy Bypass -File bridge/install-task.ps1
```

On Linux: `sh bridge/install-service.sh` (a systemd user service). Both take an uninstall flag
(`-Uninstall`, `--uninstall`).

The sign-in keeps a Firebase refresh token in the OS key store (or a user-only file on a machine without one). Over
ssh, run `signin --port 8790 --no-browser` with `ssh -L 8790:localhost:8790` and open the printed link locally.

## The inbox (P2)

Each Claude Code session gets four tools from a small MCP server:

| Tool | Does |
|---|---|
| `inbox_ask` | posts a question with options (one marked recommended) and waits up to 25 minutes for your answer, which comes back as the tool result |
| `inbox_wait` | keeps waiting on an earlier question |
| `inbox_suggest` | posts a suggestion to accept or decline |
| `inbox_result` | posts a result to review |

Register it once for all sessions (user scope):

```bash
claude mcp add --scope user agent-inbox -- python -m agent_bridge inbox
```

An answer to a session that has closed is delivered by `watch`, which resumes that session with
`claude -p --resume <session>`. It needs the Claude Code CLI on this machine, signed in through Anthropic's own sign-in
(or `CLAUDE_BIN` in `.env` pointing to it). The bridge never resumes a session that is still open: each open session's
inbox server sends a heartbeat every minute.

### Claude Code's own question box

A session that asks with Claude Code's built-in question box (not `inbox_ask`) reaches the inbox through a hook. Each
question waits in the inbox for up to 10 minutes; answered there, the answers go back to the session. Not answered in
time, the session's own question box opens. Add it once to `~/.claude/settings.json`:

```json
{ "hooks": { "PreToolUse": [ { "matcher": "AskUserQuestion",
  "hooks": [ { "type": "command", "command": "python -m agent_bridge ask-hook", "timeout": 660 } ] } ] } }
```

### The sub agent cap

One session has one main agent; it thinks first. A hook counts the sub agents it starts and refuses one too many:

- at most 3 sub agents on Opus at one time, for the hand work;
- at most 1 sub agent on Fable at one time, for a second think job;
- any other model only for a get-data helper (the Explore and web-fetch agent types); every other sub agent runs on
  the hand-work model;
- the Workflow tool is locked, since it starts many agents outside the count.

A refused call tells the agent why. The settings are the last group of the Settings tab's Runs, "Sub agents": the
switch (Cap, On or Off), and for each kind (Hand work, Thinking) a number from 0 to 9 and a model (Opus, Fable, Sonnet,
Haiku), the models the main agent may run on (Main agent; start: Fable and Opus; on another model the session's sub
agent calls are refused), and the agent types that count as a get-data helper (Get-data helpers; start: Explore,
web-fetch). The numbers above are the start values. The hook reads all of it on every call, so a change applies to running
sessions too. A box gets the hook from the Resource manager: the box, Details, "Sub agent hook",
"Copy the hook to this box". That writes these entries into the box's `~/.claude/settings.json` (the file before the
change is kept beside it as `settings.json.before-agentcap`):

```json
{ "hooks": {
  "PreToolUse": [ { "matcher": "Agent|Workflow", "hooks": [ { "type": "command", "command": "python -m agent_bridge.agentcap", "timeout": 10 } ] } ],
  "PostToolUse": [ { "matcher": "Agent", "hooks": [ { "type": "command", "command": "python -m agent_bridge.agentcap", "timeout": 10 } ] } ],
  "PostToolUseFailure": [ { "matcher": "Agent", "hooks": [ { "type": "command", "command": "python -m agent_bridge.agentcap", "timeout": 10 } ] } ],
  "SubagentStart": [ { "hooks": [ { "type": "command", "command": "python -m agent_bridge.agentcap", "timeout": 10 } ] } ],
  "SubagentStop": [ { "hooks": [ { "type": "command", "command": "python -m agent_bridge.agentcap", "timeout": 10 } ] } ] } }
```

### Plans

For planning with rounds of questions, a session opens a plan with `plan_start` (or the page starts one: "Start a
plan" on the Plans tab runs one session with a folder and a topic), posts each new version with
`plan_version` (the whole text and one line on what changed). Every question the session asks, with `inbox_ask` or
its own question box, joins the round of its newest plan's current version. Only you close or reopen a plan, on the
page; closed is a label and nothing on the plan stops (phase moves, Resume, reopened answers all work). The Plans tab
has a board by phase (five columns, a card per plan with Open or Closed, Close or Reopen on the card), and each plan
has a status bar: Status Open or Closed, and Phase as five steps with the current one lit. The Plans tab shows each version, then its questions and your answers, in order (List), or as a tree
(Graph): each version keeps its parent and the answers that made it, as they were then. Reopen an answer on the page and
the session branches the plan from the version that question was asked on; old branches stay, dashed, and one click
chooses a branch. A card per step shows only your answers, with the session's work (its note and the lines it changed)
on hover.

### Plan from a session

"Plan from this session" on a session page reads that session's whole record on your PC: your prompts, the replies,
every tool call and output, and each subagent's final report (the app's own records and hidden thinking are left out).
The bridge writes it as pages of about 150k tokens, one run with no tools writes notes on each page, and then a new
session reads the notes and opens a plan with six parts: goal, summary, rules, lessons and where each was applied,
leftover, and steps. Entries are cited as #n and open the page that holds them. The bridge checks each quote in the notes
against its page and marks any that differ; the run shows how many it checked and marked.

- **Plan versions** change only with the plan's data. A step moving (next, now, done, failed) is a step version: each
  step shows its last reply like a message, older ones folded.
- **Run step** on a step sends "Work on step sN" to the plan's session as a normal message.
- **The archiver** frees a session open in the Claude app for a waiting message. Start one app session in Auto
  with the prompt in `cc/dashboard/ARCHIVER_PROMPT.md`; it waits in `archiver_wait` (no tokens). After a message
  waits 1 minute for an idle app session, the bridge asks it to archive the session, sends the message once the
  process is gone, then asks it to unarchive. Pinned, busy and on-screen sessions are refused and keep waiting.
- **"..." on every record** (session, run, inbox item, plan, plan version, step, money entry, Storage row) has
  Delete record. It lists the record and the records linked below it (a session's runs, plans and inbox items; a
  run's questions and the plan it made; a plan's versions, steps, questions and messages) and deletes them after
  you confirm. The bridge and the inbox server only update records that exist, so a deleted record stays deleted.
  Files on your PC and Claude Code's logs stay.
  A run still running is stopped first (the list says how many). A session open in the Claude app can't be
  stopped from the dashboard; the list warns about it.
- **Messages on a plan** have a kind: Q&A, Shift goal, Add step, Change rule, Audit lesson, Action. Q&A changes nothing;
  when its answer needs a change, the session asks you to switch first. Action does the work you ask (files and commands
  in the work folders, under your Approvals setting), asks first for anything outside the plan, reports what it did, and
  makes no plan version.
- **Examples:** every option of a plan question carries one: before and after pictures, a code diff with benchmarks
  marked measured or estimated, or a draft. A plan question without one is refused.

## Projects and archive

- A plan belongs to one project; a project is one house in the Office. Make, rename, archive and delete one on the
  Projects tab.
- **Archive** (Projects tab, on the project's card) puts a project away. Its house leaves the Office, and it leaves every
  list new work picks from. Plans, sessions, records and costs stay as they are, and its name stays taken.
- **Unarchive** (the fold Archived, at the end of the Projects tab) brings it back to the same place with the same colour.
- Archive is refused for the default project, for a built-in project, while a run in it goes or waits, and while Run all is
  on for one of its plans. The page says why.
- An archived project takes no new plan, no moved plan and no moved session. You can still open its plans and sessions.
  When you run one of them, its house is back in the Office until the run ends.
- An open question of an archived project still counts under "waiting for you", so no answer gets lost.
- Delete is for an empty project only. A project with plans is archived, not deleted.

### How many projects the Office takes

Measured on a Mac in Chrome, night town, 1600 x 1000 window, at the top count of each row (frames per second, Split /
fullscreen); a phone was not measured:

| Projects in use | Frames | What you see | Do |
|---|---|---|---|
| up to 13 | 88 / 78 | every name; the first 8 projects have their own colour | nothing |
| 14 to 40 | 82 / 69 | names for the busy and the nearest houses, dots for the rest | archive what had no run for 30 days |
| 41 to 80 | 62 / 49 | the land grows, mostly dots | archive until 40 or fewer are left |
| 81 to 120 | 51 / 40 | a crowd of dots | too many: archive now |
| over 120 | same as 120 | the town has 120 places: a project past them has no house | it works from the Projects tab only |

- The Report hall seats 32 projects; one past that has no avatar there.
- The town never becomes a picture of itself. From far, only the houses with work or a question and the nearest ones keep
  their names (one name per 72 px of width: about 14 in Split, 25 on a full screen). The rest are dots: grey is quiet,
  blue is at work, a red ! needs you. Zoom in and the names are back; a press on a dot opens its name, a second press
  goes in.

## Notifications on your phone

The bridge sends a Web Push when a run needs your approval, when a run ends (done or failed), for each question
waiting for you (plan questions and the question box too), each suggestion and result, and each new plan version. Once, on the machine
that runs the bridge: `python -m agent_bridge push-setup`. It makes the push key, keeps the private half in the OS key
store, and puts the public half on `meta/push`. `OWNER_EMAIL` from `.env` is the push contact. On the iPhone (iOS 16.4
or newer): open the site in Safari, Share, Add to Home Screen, open it from the Home Screen, sign in, and tap "Turn on
notifications". `python -m agent_bridge push-test` sends a test. A tap on a push opens that approval or run.

## Files from your PC

A file path in a session reply, a run result, an inbox item or a plan (a link, an image or a `path`) opens in a viewer
on the page: images, html pages (with their own images and css), PDF, video, markdown and text. The bytes come straight
from the bridge on your PC through your own Cloudflare Tunnel; nothing is stored in Firestore except the viewer's
address. The bridge checks your Firebase sign-in on each ask (your verified Google account, as the rules do), serves
only files inside `WORK_ROOTS`, never env files or keys, and each link works for 10 minutes. Html runs sandboxed, with
no access to the page or your sign-in.

Set `FILES_URL`, `FILES_PORT` and `SITE_ORIGINS` in `.env` (see `.env.example`), then add a public hostname to your
tunnel: `FILES_URL`'s host to `http://127.0.0.1:FILES_PORT`. `watch` starts the viewer and puts its address on
`meta/files`.

## Money and Rates

Money and Rates are no longer in this dashboard. They moved to the personal tools site (repo `hpdkhoa/personal-tools`),
on the same Firestore collections. The Storage tab still lists those collections, and the Trash still holds deleted money entries.

## Storage

The Storage tab counts every collection, lists its documents 50 at a time with their size by Firestore's size rules,
and deletes the ones you pick. A deleted session, day, work type or machine goes on `meta/deleted`, and the bridge
never writes it again.

## Runs from the page (P3)

The Runs tab starts your own Claude Code in a folder registered in `WORK_ROOTS` on that machine, and stops runs it
started. `watch` carries it out within 5 seconds:

```
claude -p <prompt> --output-format json --session-id <new id> --permission-prompt-tool mcp__agent-inbox__inbox_approve
```

Permissions stay on: each tool call that needs approval becomes an Approval in the inbox (Allow or Deny), and a call
with no answer in 25 minutes is denied. The prompt is passed to `claude` as one argument, never through a shell. It
needs the Claude Code CLI on that machine, signed in through Anthropic's own sign-in. Open terminal or desktop-app
sessions cannot be started or stopped from the page.

One switch on the Runs tab, Approvals Manual or Auto, covers every run the page sends: starts, plans, messages and
late answers. It lives on `meta/runs` and the bridge reads it when each run goes. Manual is the rule above. Auto adds
`--permission-mode auto`: Claude Code's safety check approves most steps, and the inbox still gets what it pauses on and
any ask rule. The bridge passes no other mode, so bypass is never used. Desktop windows keep their own mode picker.

The message box on a session page sends a message the same way (`claude -p --resume`). A session counts as closed
unless a turn is running in it, read from the end of its log. A message waits while a turn runs and goes when it
ends. A session open in the app or a terminal waits too, because a second process would split its conversation; the
page points to Remote Control, and you can cancel the message or send it anyway. Open is read from the running
processes: the desktop app runs one `claude` per open session with `--resume=<id>`; a terminal started with plain
`claude` counts for the sessions last used in its folder; a log with no turn end and no process holding the session
counts as closed. "Check now" on a session page shows what the rule sees: open where and since when, and whether a turn
runs. An inbox answer the session did not take live goes the same way, as a message run to the same session, so a
plan stays one session. The session list shows the last
5 days; older sessions load only when asked.

## Keyboard and the Ctrl + Space box

You can use the whole page with the keyboard. One box opens every tab and action, and it runs codes.

<p align="center"><img src="img/guide-keys.svg" alt="Ctrl + Space, Enter or Tab, the item popup, Hold Tab; codes in the same box; more keys" width="900"></p>

### Go to a place

1. Press `Ctrl + Space`. It works anywhere, also inside a text box. The box lists the tabs, then the actions.
2. Type a few letters. The rows that match move up, best first. The other rows stay under them, dimmed.
3. Move the mark with `Up` and `Down`. `Enter` or `Tab` opens the marked row.
4. A tab opens with its item popup: the tab's own list with a search box. Pick a plan, a session or an inbox item the
   same way. Runs, Report and Home open with no item popup.
5. `Ctrl + Backspace` opens the item popup again. It works outside a text box.

The menu marks the current tab and shows a message above the list when there are no matches. On a smaller screen,
use **Change** beside the current tab to open the same picker.

![Navigation menu showing the current tab and keyboard hints](img/navigation-menu.png)

Keys inside a popup list:

| Key | It does |
|---|---|
| `Up`, `Down` | move the mark one row |
| `Enter`, `Tab` | open the marked row |
| `Shift + Tab` | mark the row before |
| `Ctrl + Up`, `Ctrl + Down` | move the mark one screen |
| `Ctrl + Home`, `Ctrl + End` | mark the first or the last row |
| `Esc` | close the popup |

- One popup shows at a time. `Ctrl + Space` does nothing while another popup is open. From the item popup it jumps to
  the box.
- The actions in the box: Start a session, Start a plan, Split: Office + work, Present, Office fullscreen.
- A tab picked in Office fullscreen ends the fullscreen and shows the tab.
- **Style** in the Office's ≡ menu (Display tab) changes how its panels look: Soft (the first one) or Neo-brutal, with thick edges, hard
  shadows and bright card heads. The pick stays on this device. The Galaxy theme keeps its own look.
- In the Office `Esc` goes one step out: it closes the open panel (All work, Waiting for you, a report), then goes from a
  floor to its building and from there to the town. In the town the next `Esc` ends the fullscreen. The button in the top
  right corner closes the panel first too, then ends the fullscreen from any level.
- The page has one view. Every tab is in the box. Work that started from the old Personal view is listed with the
  rest, with a green Personal tag.
- A phone or a window under 900 px has no popup. The ☰ button opens the same box, and the list panel stays on the
  page.

### Codes in the box

A line that starts with `/` is a code. `Enter` runs it. The rows under the box show the targets: folders, questions or
sessions. The marked row is the target, so you see it before you press `Enter`.

| Code | It does | Example |
|---|---|---|
| `/r @folder #project <prompt>` | starts a session with this prompt | `/r @dashboard fix the failing test` |
| `/p @folder <prompt>` | starts a plan with this prompt | `/p @dashboard plan the new report page` |
| `/a @question <answer or option number>` | answers a waiting inbox question | `/a 2` |
| `/s @session <message>` | sends a message to a session | `/s go on with the next step` |
| `/o <name>` | opens a project, a plan or a session | `/o payments` |
| `/h <words>` | searches the command history | `/h ^/r 'test` |
| `/u` | shows the Claude plan limits as rows in the box | `/u` |
| `/rp` | shows the report: runs, tokens, first reply and cost of today, 7 and 14 days | `/rp` |
| `/?` | lists every code with an example, then the keys | `/?` |

What you type or press inside a code:

| You type or press | It does |
|---|---|
| `@word` | narrows the targets of `/r`, `/p`, `/a` and `/s` to the rows it names |
| no `@word` in `/r` or `/p` | the code uses the last folder a start used in this browser |
| `#project` | in `/r`, before the prompt: a project the new free session asks |
| `Up`, `Down` | change the target (the marked row) |
| `Tab` | fills the marked row into the box |
| `Enter` | runs the code |
| `Right`, `End` | takes the grey suggestion; `Ctrl + Right` takes one word |
| `!!` | runs the last command again |

- The grey suggestion is the newest command of the history that starts with what you typed.
- `Enter` on a `/h` row puts that command in the box. You edit it, and a second `Enter` runs it.
- `/h` words work as in fzf. A plain word matches its letters in order. `'word` matches the word itself. `^word`
  matches the start, `word$` the end. `!word` leaves a command out.
- The history lives in the dashboard database, so the phone and the PC share it.
- Outside a code, `Tab` picks the marked row. Inside a code, `Tab` fills it and `Enter` runs.

### Hold Tab: jump between sections

1. Hold `Tab` for 0.3 s. Every section of the page folds and gets a number. The top bar is 1. A popup lists the
   section heads with their numbers, 9 to a page.
2. `Left` and `Right` turn the page of the popup.
3. A number opens its section and puts the focus on its first control. The other sections stay folded.
4. `Tab` and `Shift + Tab` then move inside that section, round and round.
5. Hold `Tab` again to leave. A quick tap is a plain `Tab`.

- A section with sections inside shows them in the next popup. `Enter` goes into the section itself. `Backspace` goes
  back one popup.
- In the Inbox, each waiting item is a card with its own number when two or more wait. The number opens that card.
- A list of plan steps opens on the page of the first step that is not done. Type `s` and the step number (`s58`) to
  find a step, then `Enter`.

### Keys on the page and in a text box

| Key | Where | It does |
|---|---|---|
| `Ctrl + Up`, `Ctrl + Down` | anywhere | scrolls one screen |
| `Alt + 1`, `Alt + 2` | plan page, outside a text box | opens the Work tab or the Details tab |
| `?` | outside a text box | shows the shortcut map |
| `Ctrl + Enter` (`Cmd + Enter` on a Mac) | in a text box | sends the message |
| `Alt` alone | in a text box | leaves the text box |
| `Alt + 6`, `Alt + 4` | in a text box | cursor to the line start or the line end; `Shift` selects |
| `Alt + G`, `Alt + Shift + G` | in a text box | cursor to the top or the end of the box |

### Change a key

Settings > Shortcuts lists every key. Press Change on a row, then press the new keys (`Esc` cancels). The page refuses
a key the browser keeps, a key another row has, and a plain key that would type in a text box. The changes stay in this
browser only. Default puts one row back, and Reset all to default puts every row back. The keys of a popup (arrows, `1` to `9`, `Tab`, `Esc`) and Hold `Tab` are fixed.

## hayaku, the desktop avatar

hayaku (`avatar/`, Tauri) is a small always-on-top badge with a ring of buttons: status, SEND, NEED,
CONFIG and MENU. It reads the same data as the page.

Install:

- Windows: `cd avatar && cargo build --release`, then
  `powershell -ExecutionPolicy Bypass -File avatar\install-startup.ps1` starts it at sign-in (task `AgentAvatar`).
- WSL: `bash avatar/install-hayaku-wsl.sh` does the rest in one run: build tools, the build, the box's own Cloudflare
  Tunnel, `.env`, the bridge, and hayaku as the systemd user service `hayaku`. It needs WSL 2 with apt (Ubuntu 22.04 or
  Debian 12 or newer), WSLg and sudo. Run from a clone inside WSL, it uses that clone; anywhere else it clones to
  `~/awesome-agent-dashboard`. Other modes: `check` (changes nothing), `start`, `update`. A `firebase.json` and
  `box.conf` next to the script are read and are never committed.

Updates (no timer: an update runs only when you ask):

- `avatar/ui/` (html, css, js) is read from disk and watched: a change reloads the window about a second later, so a
  `git pull` shows at once. A copy that has no checkout next to it shows the UI built into the exe.
- MENU > UPDATE > CHECK runs one `git fetch` and shows the new commits and whether Rust files changed since the running
  build. When there is something new the MENU button turns orange and says UPDATE READY.
- UPDATE runs `avatar/update.ps1` (Windows) or `avatar/update.sh` (Linux, WSL, macOS): `git pull --ff-only`, then only
  when Rust files changed a build into `avatar/target-next` (the running exe stays untouched), then stop hayaku, swap
  the exe, and start it again: the task `AgentAvatar`, the service `hayaku`, or the process. A failed pull or build
  leaves the running hayaku as it is. Log: `avatar/target-next/update.log`.
- By hand: run the same script, or `bash avatar/install-hayaku-wsl.sh update` in WSL. A build from before these
  scripts has no record of its commit: `bash avatar/update.sh --rebuild` (the WSL `update` mode adds it by itself).

## Checks

- `npm test` runs the rules against the Firestore emulator (needs Java 11 or newer): the owner reads and writes;
  another Google account, an unverified email, a password or anonymous sign-in with the owner's email, and no sign-in
  are all refused. It also tests the secret check.
- `cd bridge && python -m pytest` tests the log reading: one count per message, resumed sessions not counted twice,
  subagents counted, prices, redaction.
- `TEMP_DIR` in `.env` (a full path) is where the bridge, its runs and both test sets keep temp files.
- `COPIES_DIR` in `.env` (a full path outside every project) is where a run's copy of its plan's folders is kept; a plan
  names its folders on its page (bridge/agent_bridge/copies.py).
- `npm run check:secrets` fails on any email (other than `example.com` and GitHub no-reply), key, token or env file
  that git would commit. The pre-commit hook runs it: `git config core.hooksPath .githooks`. CI runs it and gitleaks.

## Claude Code terms

This project follows Anthropic's terms for Claude Code: one person's own use of their own plan, the unmodified
`claude` program, and no Claude credentials collected, stored or passed on. See
[Legal and compliance](https://code.claude.com/docs/en/legal-and-compliance).

## Local mode

The whole dashboard on one machine: the bridge serves the page and its data on `http://localhost:8793` and signs in one
account from `.env`. No Google sign-in, no Firestore, no Cloudflare Tunnel. The `FIREBASE_` and `VITE_` values may stay
empty.

```
browser  ->  http://localhost:8793  ->  bridge (watch --local)  ->  the local database, your files, your runs
             page + data, one address     checks LOCAL_USER + LOCAL_PASS_HASH from .env
```

1. Clone the repo, then run `powershell -ExecutionPolicy Bypass -File start-local.ps1` (Linux and macOS:
   `./start-local.sh`). It installs what is missing (the bridge's Python packages, the page's packages), makes `.env`
   and the local database, asks for the account's name and password, builds the page and starts the bridge. Run it
   again any time: a step that is done is skipped.
2. The login toggle is `LOCAL_LOGIN` in `.env`; the script asks once whether to turn it on. Anything but `on` keeps it
   off: the page then shows the login box disabled. The toggle is read on every login, so no restart is needed.
3. Open `http://localhost:8793`, type the name and password, press Log in.

Needs: Python 3.11 or newer, Node.js 20 or newer, and Claude Code signed in with your own account (`claude` once).

- To start a plan, [install Claude Code](https://code.claude.com/docs/en/setup) on the bridge's machine and sign in
  with `claude`. Add a project folder to `WORK_ROOTS` in the repository's `.env`, for example
  `WORK_ROOTS=project=C:\Projects\my-project` on Windows or `WORK_ROOTS=project=/home/me/my-project` on Linux.
  Keep multiple `name=path` entries separated by semicolons. Restart the bridge after changing `.env` or installing
  Claude Code. The folder should be a project folder, not a drive root or your home directory.
- Claude Code: the bridge runs the `claude` CLI of this machine's user, with the account that user signed in with.
  The repo holds no Claude account and the script copies none. Each person signs in with their own account on their
  own machine; never copy another person's `~/.claude` folder, `.credentials.json` or the bridge's data folder.

- The password is never in a file: `python -m agent_bridge local-account` (run in `bridge/`) writes a one-way scrypt
  hash as `LOCAL_PASS_HASH`. Run it again to change the password; that ends every open session.
- A session lasts 12 hours and lives in its browser tab. 5 wrong passwords within 15 minutes lock the login for 15 minutes.
- Only this machine can log in: the bridge listens on 127.0.0.1 and refuses a request that came through a tunnel, a
  proxy or another host name. The password travels only inside this machine.
- Not in local mode: the list of several boxes, and
  the risky `.env` keys on the page (`WORK_ROOTS`, `SITE_ORIGINS`, `OWNER_EMAIL`): edit those in `.env` by hand.
- One bridge runs per machine: stop the normal bridge before starting local mode. Both use the same local database.

## The local database

The bridge keeps all agent data (runs, sessions, plans, inbox) in one SQLite file on its own machine
(`%USERPROFILE%\.awesome-agent-dashboard\data.sqlite`). The page reads and writes through the bridge (POST `/data` on
the file viewer's address). Firestore holds no agent data and is no backup of it: keep your own copy of the file.

- New machine: `python -m agent_bridge init-local` once makes the empty file.
- Another machine's bridge: set `DB_HOST_URL` to the host bridge's `FILES_URL`; it then calls the host's data API.
- A bridge is off: the page names it and shows none of its data, and tries it again by itself. Every bridge off: the page
  says so and shows no data.
- Firestore keeps: money (entries, rates, gold), the bridge list, claims with each step's newest run number, and the
  sign-in check.
- Agent data an older version left on Firestore: `python -m agent_bridge export-firestore` writes it to one file in the
  data folder's `exports` and compares the counts. It deletes nothing.

### Several boxes

Each box runs its own bridge with its own local database; Firestore keeps only a registry, one document per box
(`bridges/<name>`: its address, when it was last seen, plugged or not). The page asks every plugged box and merges the
answers; a record's changes go back to the box that holds it.

- Plug a box in, one script: clone this repo on the box, copy `.env` from a box that already works, route the box's
  own tunnel address to `127.0.0.1:8793`, then run
  `sh bridge/setup-box.sh --url https://<its address> --roots "name=/path;..."` (Linux, macOS) or
  `powershell -ExecutionPolicy Bypass -File bridge\setup-box.ps1 -Url https://<its address> -Roots "name=path;..."`
  (Windows). It installs the packages, writes the box's lines into `.env`, signs you in, makes the empty local
  database, registers the inbox with Claude Code, installs the background service and waits until the bridge says it
  registered. The box then shows in the Resource manager on the dashboard. `--dry-run` / `-DryRun` says what it would do; over ssh
  add `--signin-port 8790`. Safe to run again.
- Unplug: the Resource manager, the box, Details, Unplug. The page stops asking that box; its data and bridge stay as they are. Plug in brings it back.
- A box that is off: none of its records are shown until its bridge answers; the header names it.

### The bar at the bottom: Resource manager, and usage and spend

On a page wider than 900 px a bar at the bottom shows, at its right end, today's spend, the bridges that are on (or the names
of those that are down), each box's CPU and memory, the runs going and the bridges with new code to load. The spend opens
Usage and spend: spend by day, the usage check and the work types. The rest opens the Resource manager. On a phone the ⋯ menu
has both, and the Ctrl + Space box finds them everywhere. They took the place of the column at the right.

Every registered box has its part in the Resource manager:

- One row for the bridge and one per run it started: CPU (all cores together are 100%), memory, and how many processes.
  What a run starts, such as a build or a test suite, counts as that run. Memory two processes share counts twice.
  On Windows and macOS a process that starts and ends between two readings is missed, so a build's CPU reads too low there.
- Stop ends a run, Restart restarts the bridge; both ask for a second press. A press on a run's name opens its session, or the
  Runs tab while the session is not read yet.
- Runs keep going through a restart. Update restarts a bridge on the new code; it shows when there is some. Plug in brings an unplugged box back.
- Details has the rest: the bridge's address and code, its last sync and errors, GPU, temperatures, Ollama, the temp clean-up,
  Unplug, and the box's shown name and colour.
- The numbers are read every 20 s, every 5 s while the panel is open. Nothing is stored.
- Claude Code you opened yourself in a terminal or the app has no row; it is in the box's own CPU and memory.
