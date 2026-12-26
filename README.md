# awesome-agent-dashboard

<p align="center">
  <a href="https://github.com/hpdkhoa/awesome-agent-dashboard/actions/workflows/ci.yml"><img alt="ci" src="https://github.com/hpdkhoa/awesome-agent-dashboard/actions/workflows/ci.yml/badge.svg"></a>
  <a href="https://code.claude.com/docs/en/legal-and-compliance"><img alt="Claude Code: your own" src="https://img.shields.io/badge/Claude%20Code-your%20own-d97757?logo=anthropic&logoColor=white"></a>
  <a href="#how-it-works"><img alt="one owner" src="https://img.shields.io/badge/owner-one%20Google%20account-4285f4?logo=google&logoColor=white"></a>
  <a href="package.json"><img alt="React 18" src="https://img.shields.io/badge/React-18-61dafb?logo=react&logoColor=black"></a>
  <a href="package.json"><img alt="TypeScript 5" src="https://img.shields.io/badge/TypeScript-5-3178c6?logo=typescript&logoColor=white"></a>
  <a href="wrangler.jsonc"><img alt="Cloudflare Workers" src="https://img.shields.io/badge/Cloudflare-Workers%20%2B%20Tunnel-f38020?logo=cloudflare&logoColor=white"></a>
  <a href="firestore.rules.template"><img alt="Firebase" src="https://img.shields.io/badge/Firebase-sign--in%20%2B%20rules-ffca28?logo=firebase&logoColor=black"></a>
  <a href="bridge/pyproject.toml"><img alt="Python 3.10+" src="https://img.shields.io/badge/bridge-Python%203.10%2B-3776ab?logo=python&logoColor=white"></a>
  <a href="docs/GUIDE.md#the-local-database"><img alt="SQLite" src="https://img.shields.io/badge/data-SQLite%20on%20your%20PC-003b57?logo=sqlite&logoColor=white"></a>
  <a href="avatar/Cargo.toml"><img alt="Tauri 2" src="https://img.shields.io/badge/hayaku-Tauri%202%20%2B%20Rust-24c8db?logo=tauri&logoColor=white"></a>
  <a href="#hayaku-the-desktop-avatar"><img alt="Windows, Linux, macOS, WSL" src="https://img.shields.io/badge/boxes-Windows%20%C2%B7%20Linux%20%C2%B7%20macOS%20%C2%B7%20WSL-555"></a>
</p>

A one-owner portal over your own Claude Code: see every session, answer its questions, run plans and approve results,
from the page, your phone or a desktop avatar.

<p align="center"><img src="docs/img/office-zoom.gif" alt="Demo: from the Office town, a tap on a house zooms to it and lists its plans as floors; a tap on a plan zooms into its floor, where the plan's team works" width="640"></p>
<p align="center"><sub>Demo: zoom from the town into a house, then into one plan's floor (a real screen; names changed; the list load wait is cut)</sub></p>
<p align="center"><img src="docs/img/office-galaxy.gif" alt="Demo: the Galaxy theme, the same projects as star systems; the view turns under a drag, with the same order dock" width="640"></p>
<p align="center"><sub>Demo: the Galaxy theme, the same projects as star systems</sub></p>
<p align="center">
  <img src="docs/img/office-now.png" alt="The Now panel: each live run with Open and Stop, each open plan with its step bar and Run all" width="405">
  <img src="docs/img/office-galaxy.png" alt="The Galaxy theme: the same projects as star systems, with the same order dock" width="405">
</p>
<p align="center"><sub>Now panel (left) and the Galaxy theme (right): the same data</sub></p>
<p align="center">
  <img src="docs/img/inbox.png" alt="The Inbox: a result to review, in the report layout" width="405">
  <img src="docs/img/plans.png" alt="The Plans tab: a plan with its phase, its Now box and its next step" width="405">
</p>
<p align="center"><sub>Inbox (left) and Plans (right): real screens, all text invented</sub></p>

<p align="center"><b><a href="docs/HOW-IT-WORKS.md">How it works, install and setup, in pictures</a></b></p>

## What it does

- **Inbox**: approvals, questions, suggestions and results from every session, with a push to your phone.
- **Plans**: rounds of questions and versions, as a list or a tree; run a step from the page.
- **Runs and Sessions**: start, continue and stop your own Claude Code on any of your boxes.
- **Office**: all work as a town (or a galaxy): a house per project, a floor per plan, a red ! where you are needed; start and stop work from its dock.
- **Files**: open a run's files and pictures straight from your PC.
- **Money and Rates** moved out to the personal tools site (repo `hpdkhoa/personal-tools`).

## Keyboard first

<p align="center"><img src="docs/img/guide-keys.svg" alt="Keyboard: Ctrl + Space opens the box of tabs and actions; Enter or Tab opens the marked row; the item popup picks a plan, a run or an inbox item; Hold Tab numbers the sections; codes /r /p /a /s /o run from the same box" width="820"></p>

- **Ctrl + Space** opens one box from anywhere: type a tab or an action, then Enter.
- **A code** in the same box does the work: `/r fix the failing test` starts a session, `/a 2` answers a question.
- **Hold Tab** numbers the sections of the page; a number opens one.
- **?** lists every key. Change a key in Settings > Shortcuts.

Every key and code: **[docs/GUIDE.md](docs/GUIDE.md#keyboard-and-the-ctrl--space-box)**.

## How it works

<p align="center"><img src="docs/img/architecture.svg" alt="The page, Firebase and each box: bridge, SQLite, Claude Code and hayaku, linked by each box's own Cloudflare Tunnel" width="820"></p>
<p align="center"><img src="docs/img/guide-daily.svg" alt="Every day: a session asks, your phone gets a push, you answer, the session goes on" width="820"></p>
<p align="center"><img src="docs/img/run-flow.svg" alt="A run: start, the box runs it, it asks you, you answer, you review" width="820"></p>

## hayaku, the desktop avatar

<img align="right" src="docs/img/hayaku-menu.png" alt="hayaku: the ring of 7 buttons and the MENU box" width="360">

An always-on-top badge with a ring: status, rates, SEND, NEED, CONFIG, ALARM and MENU.

- Windows: `cd avatar && cargo build --release`, then `avatar\install-startup.ps1`.
- WSL: `bash avatar/install-hayaku-wsl.sh` (also `check`, `start`, `update`).
- Update: MENU > UPDATE > CHECK, then UPDATE. It rebuilds only when Rust changed; a UI change shows at once.

<br clear="right">

## Start

1. A Firebase project with Google sign-in, and `.env` from `.env.example`.
2. `npm run rules:deploy`, then connect the repo in Cloudflare Workers: each push to `main` ships the page.
3. On each box: `bridge/setup-box.sh` or `bridge\setup-box.ps1`.

In pictures: **[docs/HOW-IT-WORKS.md](docs/HOW-IT-WORKS.md)**. Every step, part and setting: **[docs/GUIDE.md](docs/GUIDE.md)**.

## Claude Code terms

One person's own use of their own plan, the unmodified `claude` program, and no Claude credentials collected, stored or
passed on. See [Legal and compliance](https://code.claude.com/docs/en/legal-and-compliance).

## License

[PolyForm Noncommercial 1.0.0](LICENSE). Free to use, change and share for noncommercial purposes. Commercial use is
not allowed without written permission from the owner.
