# How it works, install and setup

Pictures first. Every detail and setting: [GUIDE.md](GUIDE.md).

## 1. What you get

<p align="center"><img src="img/office-town-night.png" alt="The Office town at night: one house per project, the order dock at the bottom" width="900"></p>
<p align="center"><sub>The Office town (a real screen; project names changed)</sub></p>

| Tab | You use it to |
|---|---|
| Inbox | answer questions, allow or deny tools, review results |
| Plans | run work in rounds: questions, versions, steps |
| Runs, Sessions | start, message and stop Claude Code on any box |
| Office | see all work as a town and drive it from the dock |
| Files | open a run's files and pictures from your PC |
| Money, Rates | VND, USD, EUR and gold at synced rates |

## 2. The parts

<p align="center"><img src="img/architecture.svg" alt="You, the page, Firebase and each box with bridge, SQLite, Claude Code and hayaku" width="900"></p>

- The page holds no agent data; each box keeps its own in SQLite.
- Firebase only signs you in (the lock) and lists the boxes.
- Each box talks to the page through its own Cloudflare Tunnel.
- No Claude token leaves your box.

## 3. Install and setup

<p align="center"><img src="img/guide-setup.svg" alt="Seven steps: Firebase, .env, the lock, the page, then per box clone, tunnel, setup-box" width="900"></p>

Once per install:

```bash
cp .env.example .env          # 2. fill OWNER_EMAIL and the FIREBASE values
npm install
npm run rules:deploy          # 3. only your email gets in
```

4. In Cloudflare Workers, connect this repo. Build `npm run build`, deploy `npx wrangler deploy`, the `VITE_FIREBASE_*` values as build variables. From then on, a push to `main` ships the page.

Once per box:

```bash
# 7. Linux, macOS
sh bridge/setup-box.sh --url https://<box address> --roots "name=/path;..."
```

```powershell
# 7. Windows
powershell -ExecutionPolicy Bypass -File bridge\setup-box.ps1 -Url https://<box address> -Roots "name=path;..."
```

- Add `--dry-run` (`-DryRun`) to see what it would do.
- Done when the box shows under Bridge health.

Optional:

| Want | Do |
|---|---|
| Phone push | `python -m agent_bridge push-setup`, then on iPhone: Safari, Add to Home Screen, Turn on notifications |
| Claude's own question box in the inbox | add the `ask-hook` (copy from [GUIDE.md](GUIDE.md#claude-codes-own-question-box)) |
| hayaku avatar <br><img src="img/hayaku-menu.png" alt="hayaku ring and MENU box" width="260"> | Windows `cd avatar && cargo build --release`, then `avatar\install-startup.ps1`; WSL `bash avatar/install-hayaku-wsl.sh` |

## 4. Every day

<p align="center"><img src="img/guide-daily.svg" alt="A session asks, the inbox pushes to your phone, you answer, the session goes on" width="900"></p>

<p align="center"><img src="img/inbox.png" alt="The Inbox: a result to review, in the report layout" width="900"></p>
<p align="center"><sub>Inbox: a result to review (a real screen; all text invented)</sub></p>

## 5. A run

<p align="center"><img src="img/run-flow.svg" alt="A run: start, the box runs it, it asks you, you answer, you review" width="900"></p>

- Approvals Manual: each tool call that needs it waits in the inbox (25 min, then denied).
- Approvals Auto: Claude Code's own safety check; the inbox still gets what it pauses on.

## 6. Plans

<p align="center"><img src="img/guide-plan.svg" alt="Six phases, six parts, versions and steps" width="900"></p>

<p align="center"><img src="img/plans.png" alt="The Plans tab: a plan with its phase, its Now box and its next step" width="900"></p>
<p align="center"><sub>Plans: one plan, its phase and what is next (a real screen; all text invented)</sub></p>

## 7. Office

<p align="center"><img src="img/guide-office.svg" alt="Town, floor, worker, red !, and the order dock" width="900"></p>

<p align="center"><img src="img/office-now.png" alt="The Now panel over the town at noon: runs and plans with Open, Stop and Run all" width="900"></p>
<p align="center"><sub>Now: every live run and open plan, one tap to open, stop or run</sub></p>

<p align="center"><img src="img/office-galaxy.png" alt="The Galaxy theme: each project a star system" width="900"></p>
<p align="center"><sub>Galaxy theme: the same data as space (pictures: real screens; names changed)</sub></p>

## 8. Move around with the keyboard

<p align="center"><img src="img/guide-keys.svg" alt="Ctrl + Space, Enter or Tab, the item popup, Hold Tab; codes in the same box; more keys" width="900"></p>

Go to a place:

| Step | Press | You get |
|---|---|---|
| 1 | `Ctrl + Space` | the box: tabs first, then actions |
| 2 | type a few letters | the rows that match move up |
| 3 | `Enter` or `Tab` | the marked row opens |
| 4 | `Up`, `Down`, then `Enter` | one item of that tab: a plan, a session, an inbox item |
| 5 | hold `Tab`, then `1` to `9` | one section of the page opens; `Tab` moves inside it |

Do the work from the same box:

| Type | It does |
|---|---|
| `/r fix the failing test` | starts a session with this prompt |
| `/p plan the new report page` | starts a plan with this prompt |
| `/a 2` | answers the marked inbox question with option 2 |
| `/s go on with the next step` | sends a message to the marked session |
| `/o payments` | opens a project, a plan or a session |
| `/?` | lists every code with an example |

- `Esc` closes any popup. `?` lists every key.
- A phone or a window under 900 px: the ☰ button opens the same box.
- Every key and code: [GUIDE.md](GUIDE.md#keyboard-and-the-ctrl--space-box).

## 9. When something is off

| You see | Do |
|---|---|
| A box named as off | start its bridge service; the page tries again by itself |
| No data at all | every bridge is off; start one |
| No push on the phone | `python -m agent_bridge push-test` on the box |
| A message waits | the session is open in the app or a terminal; use Remote Control or Send anyway |
