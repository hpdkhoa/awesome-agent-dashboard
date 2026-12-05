# Install your own copy

One install is one owner. You bring your own Google account, Firebase project, Cloudflare account, PC and Claude plan.
Nothing is shared with any other install. This page puts the steps of the README in the order you do them.

## What you need first

| Thing | Why |
|---|---|
| A Google account | It is the only account that can sign in. |
| A Firebase project (free plan) | Google sign-in, the list of your boxes, and the Money data. |
| A Cloudflare account with your own domain | It serves the page, and a Cloudflare Tunnel gives each box its address. |
| A PC with Claude Code, signed in through Anthropic's own sign-in | The bridge runs your own `claude` there. No Claude token is stored anywhere. |
| Python 3.11 or newer on that PC | The bridge. The setup script stops on an older Python. |
| Node 22 | Building the page (the same version the checks on GitHub use). |
| Java 11 or newer | Only for `npm test` (the Firestore emulator). |

## The steps, in order

### 1. Firebase

1. Create a Firebase project.
2. In Authentication, turn on the Google provider only. Leave every other provider off.
3. Add your site's domain to the authorized domains.

### 2. The repo and `.env`

```bash
git clone https://github.com/hpdkhoa/awesome-agent-dashboard
cd awesome-agent-dashboard
npm ci
cp .env.example .env
```

Fill in `OWNER_EMAIL`, `FIREBASE_PROJECT_ID` and the four `VITE_FIREBASE_*` values. `.env` is never committed. The
table at the end lists every key.

### 3. The lock

```bash
npm run rules:deploy
```

It writes `firestore.rules` from the template with your email, on your machine only, and sends it to your Firebase
project. The rules are the real lock: only your verified Google account reads or writes.

### 4. The page

Cloudflare Workers with static assets (`wrangler.jsonc`):

- build command: `npm run build`
- deploy command: `npx wrangler deploy`
- build variables: the `VITE_FIREBASE_*` values from your `.env`. Your email is not one of them.

### 5. The box's address

The page reads and writes all agent data through the bridge on your PC, so the bridge needs an address the page can
reach.

1. In your Cloudflare Tunnel, add a public hostname for this box.
2. Route it to `http://127.0.0.1:8793` (`FILES_PORT`).
3. Put your page's address in `SITE_ORIGINS` in `.env`. Only those origins may ask the bridge.

The setup script never touches the tunnel.

### 6. The box

Windows:

```powershell
powershell -ExecutionPolicy Bypass -File bridge\setup-box.ps1 -Url https://<its address> -Roots "name=path;name=path"
```

Linux and macOS:

```bash
sh bridge/setup-box.sh --url https://<its address> --roots "name=/path;name=/path"
```

`-Roots` names your work folders: one name per type of work. The script:

1. checks Python
2. installs the bridge's packages
3. writes this box's lines into `.env`
4. signs you in with Google, once (the refresh token stays in the OS key store)
5. makes the empty local database
6. registers the inbox tools with Claude Code
7. installs and starts the background service
8. waits until the bridge says it registered this box

`-DryRun` (`--dry-run`) says what it would do and changes nothing. Over ssh add `--signin-port 8790`. It is safe to
run again: a step already done is skipped.

### 7. Check it

1. Open your page and sign in with your Google account.
2. The box shows under Bridge health, on.
3. Another Google account is refused.

### 8. Optional

| What | How |
|---|---|
| Phone notifications | `python -m agent_bridge push-setup` once on the box, then on the phone add the page to the Home Screen and tap "Turn on notifications". `python -m agent_bridge push-test` sends a test. |
| Claude Code's own question box in the inbox | Add the `ask-hook` lines from the README to `~/.claude/settings.json`. |
| Temp files on a drive you choose | `TEMP_DIR` in `.env`. |
| Plan steps that work on a copy of their folders | `COPIES_DIR` in `.env`, a full path outside every project. |
| A second box | Clone the repo there, copy `.env` from a box that works, do steps 5 and 6. Each box keeps its own local database. |
| A box that uses another box's database | `DB_HOST_URL` in its `.env`, set to the host box's `FILES_URL`. |

## Every `.env` key

| Key | Needed | Meaning |
|---|---|---|
| `OWNER_EMAIL` | yes | The one Google account allowed in. Used to build the rules on your machine and as the push contact. Never sent to the web build. |
| `FIREBASE_PROJECT_ID` | yes | Your Firebase project. |
| `VITE_FIREBASE_API_KEY`, `VITE_FIREBASE_AUTH_DOMAIN`, `VITE_FIREBASE_PROJECT_ID`, `VITE_FIREBASE_APP_ID` | yes | The page's Firebase config. Public by design: the rules are the lock. |
| `WORK_ROOTS` | yes, the setup script writes it | Work types as `name=folder` pairs, separated by `;`. A session belongs to the type whose folder holds its working folder. |
| `FILES_URL` | yes, the setup script writes it | This box's public address (your tunnel). |
| `FILES_PORT` | no, default 8793 | The local port that address routes to. |
| `SITE_ORIGINS` | yes | The page origins allowed to ask the bridge, separated by `;`. |
| `MACHINE_NAME` | no | This box's name on the dashboard, if not the host name. |
| `CLAUDE_LOGS` | no | Claude Code's log folder, if not `~/.claude/projects`. |
| `CLAUDE_BIN` | no | The `claude` program, if it is not on PATH. |
| `TEMP_DIR` | no | Where the bridge, its runs and the tests keep temp files. Empty: the machine's own temp folder. |
| `COPIES_DIR` | no | Where a run's copy of its plan's folders is kept. Empty: a plan with folders named can't run its steps on this box. |
| `DB_HOST_URL` | no | Another box's `FILES_URL`, when this box uses that box's database. Not in `.env.example` yet. |
| `VLLM_URL` | no | A vLLM server on this box, for local prompt runs. |
| `STATUS_PORT` | no, default 8794 | The desktop avatar's status port, 127.0.0.1 only. |
| `STATUS_HOSTS` | no | Other boxes as `name=host` pairs, for Bridge health. |
| `PLAY_PORT` | no, default 8796 | The play-session port, 127.0.0.1 only, never tunnelled. Not in `.env.example` yet. |

The bridge refuses to start when `ANTHROPIC_API_KEY` is set, so it never bills an API account by mistake.

## Your data

All agent data (runs, sessions, plans, inbox) is one SQLite file on the box:
`%USERPROFILE%\.awesome-agent-dashboard\data.sqlite` on Windows. Firestore is no backup of it. Keep your own copy.

## Checks before you change code

| Command | Checks |
|---|---|
| `npm test` | The rules against the Firestore emulator: the owner gets in, everyone else is refused. Needs port 8080 free. |
| `cd bridge && python -m pytest` | The bridge. |
| `npm run check:secrets` | No email, key, token or env file that git would commit. |
| `git config core.hooksPath .githooks` | Runs the secret check before every commit. |
