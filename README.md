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

<p align="center"><img src="docs/img/office-sample.png" alt="The Office view: AI workers at desks in project rooms, a sample replay" width="820"></p>
<p align="center"><sub>The Office view (a sample replay with invented work; the real one shows only to the owner)</sub></p>

## What it does

- **Inbox**: approvals, questions, suggestions and results from every session, with a push to your phone.
- **Plans**: rounds of questions and versions, as a list or a tree; run a step from the page.
- **Runs and Sessions**: start, continue and stop your own Claude Code on any of your boxes.
- **Office**: who works on what, now or as a replay.
- **Files**: open a run's files and pictures straight from your PC.
- **Money and Rates**: VND, USD, EUR and gold, valued at rates you sync with one button.

## How it works

<p align="center"><img src="docs/img/architecture.svg" alt="The page, Firebase and each box: bridge, SQLite, Claude Code and hayaku, linked by each box's own Cloudflare Tunnel" width="820"></p>
<p align="center"><img src="docs/img/run-flow.svg" alt="A run: start, the box runs it, it asks you, you answer, you review" width="820"></p>

## hayaku, the desktop avatar

<img align="right" src="docs/img/hayaku-menu.png" alt="hayaku: the ring of buttons and the MENU box with UPDATE" width="360">

An always-on-top badge with a ring: status, rates, SEND, NEED, CONFIG and MENU.

- Windows: `cd avatar && cargo build --release`, then `avatar\install-startup.ps1`.
- WSL: `bash avatar/install-hayaku-wsl.sh` (also `check`, `start`, `update`).
- Update: MENU > UPDATE > CHECK, then UPDATE. It rebuilds only when Rust changed; a UI change shows at once.

<br clear="right">

## Start

1. A Firebase project with Google sign-in, and `.env` from `.env.example`.
2. `npm run rules:deploy`, then deploy the page to Cloudflare (`npm run build`, `npx wrangler deploy`).
3. On each box: `bridge/setup-box.sh` or `bridge\setup-box.ps1`.

Every step, part and setting: **[docs/GUIDE.md](docs/GUIDE.md)**.

## Claude Code terms

One person's own use of their own plan, the unmodified `claude` program, and no Claude credentials collected, stored or
passed on. See [Legal and compliance](https://code.claude.com/docs/en/legal-and-compliance).
