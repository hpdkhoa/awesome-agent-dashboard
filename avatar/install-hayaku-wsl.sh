#!/usr/bin/env bash
# hayaku and its bridge on a new WSL box, one command to the end: install what the build needs, clone the dashboard
# repo, build hayaku, make this box's own Cloudflare Tunnel, write .env, set the bridge up, start hayaku as a service.
# No other box has to be online: .env comes from firebase.json and the page address, not from a copy.
#
#   bash install-hayaku-wsl.sh            everything (safe to run again: a step that is done is skipped)
#   bash install-hayaku-wsl.sh start      start hayaku only
#   bash install-hayaku-wsl.sh update     pull the repo; rebuild and restart hayaku when its Rust files changed
#                                         (avatar/update.sh, the same as hayaku's MENU > UPDATE)
#   bash install-hayaku-wsl.sh check      say what is there and what is missing, change nothing
#
# The box's values: asked once in the terminal, kept in ~/.local/share/agent-avatar/box.conf, never asked again.
# Give them ahead with a flag, the same name in the environment, or a box.conf next to this script (KEY=value lines):
#   --name NAME         BOX_NAME       the box's name on the dashboard (letters, digits, - or _)
#   --roots "a=/p;b=/q" WORK_ROOTS     the folders runs may touch on this box
#   --tunnel NAME       TUNNEL_NAME    the Cloudflare Tunnel's name in your account (asked: your pick)
#   --host HOST         BOX_HOST       this box's own address, for example wsl-files.example.com (asked: your pick)
#   --domain DOMAIN     DOMAIN         only gives --host its default: <box name>-files.DOMAIN
#   --origins "..."     SITE_ORIGINS   the dashboard page's address(es), ; between them
#   --port N            FILES_PORT     the local port the address routes to (default 8793)
#   --no-tunnel                        leave the tunnel alone (you route BOX_HOST to the port yourself)
#   --no-bridge                        stop after the tunnel: no .env, no bridge setup
#
# Other settings (environment):
#   REPO_DIR=...                 where the repo is or goes (default: the clone this script is in, when it is inside WSL;
#                                else awesome-agent-dashboard next to this script when it is there, else
#                                $HOME/awesome-agent-dashboard; keep it inside WSL, not /mnt/..)
#   PY_VERSION=3.12              the Python the bridge gets (its own venv in bridge/.venv)
#   FIREBASE_JSON=/path/firebase.json   hayaku's sign-in file from a working box (else: next to this script, else asked)
#
# Needs: WSL 2 with an apt system (Ubuntu 22.04 or newer, Debian 12 or newer), WSLg for the window, sudo for apt,
# a domain in your Cloudflare account for the tunnel.
# Steps 1 to 10 ran on a real WSL box (2026-12-09). Steps 11 to 13 and the hayaku service are not tested on one yet:
# every step says what it does and stops on the first error.
set -euo pipefail

MODE="install"
case "${1:-}" in install|start|check|update) MODE="$1"; shift ;; esac
BOX_NAME="${BOX_NAME:-}"; WORK_ROOTS="${WORK_ROOTS:-}"; TUNNEL_NAME="${TUNNEL_NAME:-}"; BOX_HOST="${BOX_HOST:-}"
DOMAIN="${DOMAIN:-}"; SITE_ORIGINS="${SITE_ORIGINS:-}"; FILES_PORT="${FILES_PORT:-}"; DO_TUNNEL=1; DO_BRIDGE=1
while [ $# -gt 0 ]; do
  case "$1" in
    --name) BOX_NAME="${2:?--name needs a value}"; shift 2 ;;
    --roots) WORK_ROOTS="${2:?--roots needs a value}"; shift 2 ;;
    --tunnel) TUNNEL_NAME="${2:?--tunnel needs a value}"; shift 2 ;;
    --host) BOX_HOST="${2:?--host needs a value}"; shift 2 ;;
    --domain) DOMAIN="${2:?--domain needs a value}"; shift 2 ;;
    --origins) SITE_ORIGINS="${2:?--origins needs a value}"; shift 2 ;;
    --port) FILES_PORT="${2:?--port needs a value}"; shift 2 ;;
    --no-tunnel) DO_TUNNEL=0; shift ;;
    --no-bridge) DO_BRIDGE=0; shift ;;
    *) printf 'STOP: unknown option or mode: %s (modes: install, start, check, update)\n' "$1" >&2; exit 2 ;;
  esac
done
REPO_URL="https://github.com/hpdkhoa/awesome-agent-dashboard"
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
if [ -z "${REPO_DIR:-}" ]; then
  # run from the repo (avatar/install-hayaku-wsl.sh in a clone inside WSL): that clone; a Windows checkout (/mnt/..) is
  # never used, it gets its own clone in WSL
  if [ -f "$HERE/Cargo.toml" ] && [ -d "$HERE/../.git" ] && [ "${HERE#/mnt/}" = "$HERE" ]; then REPO_DIR="$(dirname "$HERE")"
  elif [ -d "$HERE/awesome-agent-dashboard/.git" ]; then REPO_DIR="$HERE/awesome-agent-dashboard"
  else REPO_DIR="$HOME/awesome-agent-dashboard"; fi
fi
# a relative REPO_DIR (./awesome-agent-dashboard) breaks after the cd before the start: make it a full path once, here
case "$REPO_DIR" in /*) ;; *) REPO_DIR="$PWD/${REPO_DIR#./}" ;; esac
REPO_DIR="${REPO_DIR%/}"
PY_VERSION="${PY_VERSION:-3.12}"
DATA="${XDG_DATA_HOME:-$HOME/.local/share}/agent-avatar"   # avatar.rs dir(): the avatars folder's parent
EXE="$REPO_DIR/avatar/target/release/agent-avatar"
LOG="$DATA/hayaku.log"
OPENER="$HOME/.local/bin/hayaku-open-url"
CONF="$DATA/box.conf"
UNITS="$HOME/.config/systemd/user"
CF_DIR="$HOME/.cloudflared"
SELF="$HERE/$(basename "${BASH_SOURCE[0]}")"

say()  { printf '%s\n' "$*"; }
step() { printf '\n== %s\n' "$*"; }
fail() { printf 'STOP: %s\n' "$*" >&2; exit 1; }
have() { command -v "$1" >/dev/null 2>&1; }

systemd_user_ok() { systemctl --user show-environment >/dev/null 2>&1; }
display_ok()      { [ -n "${WAYLAND_DISPLAY:-}" ] || [ -n "${DISPLAY:-}" ]; }
running()         { pgrep -u "$(id -u)" -x agent-avatar >/dev/null 2>&1; }

# the box's values: flag or environment first, then the kept file, then a box.conf next to this script, then asked
conf_get() { if [ -f "$2" ]; then sed -n "s/^$1=//p" "$2" | tail -n 1; fi; }
pick() {
  local v="${!1:-}"
  [ -n "$v" ] || v="$(conf_get "$1" "$CONF")"
  [ -n "$v" ] || v="$(conf_get "$1" "$HERE/box.conf")"
  printf -v "$1" '%s' "$v"
}
ask() {   # ask VAR "question" "default"
  [ -z "${!1:-}" ] || return 0
  [ -t 0 ] || fail "no value for $1 and no terminal to ask: pass it (the list is at the top of this script)"
  local a
  read -r -p "$2${3:+ [$3]}: " a
  a="${a:-${3:-}}"
  [ -n "$a" ] || fail "$1 is empty"
  printf -v "$1" '%s' "$a"
}
ok_name() { [[ "$1" =~ ^[A-Za-z0-9_-]{1,40}$ ]]; }
ok_host() { [ "${#1}" -le 190 ] && [[ "$1" =~ ^[a-z0-9-]+(\.[a-z0-9-]+)+$ ]] && [[ "$1" != -* ]] && [[ "$1" != *.-* ]] && [[ "$1" != *-.* ]]; }
ok_port() { [[ "$1" =~ ^[0-9]{4,5}$ ]] && [ "$1" -ge 1024 ] && [ "$1" -le 65535 ]; }
ok_origins() {
  local o parts
  [ -n "$1" ] || return 1
  IFS=';' read -r -a parts <<< "$1"
  for o in "${parts[@]}"; do
    [[ "$o" =~ ^https://[A-Za-z0-9.:/-]+$ ]] || [[ "$o" =~ ^http://localhost:[0-9]+$ ]] || return 1
  done
}
ok_roots() {   # name=/absolute/folder;... and every folder is there
  local part n d parts
  [ -n "$1" ] || return 1
  IFS=';' read -r -a parts <<< "$1"
  for part in "${parts[@]}"; do
    n="${part%%=*}"; d="${part#*=}"
    if [ "$part" = "$n" ] || ! ok_name "$n"; then say "not name=/absolute/folder: $part"; return 1; fi
    case "$d" in /*) ;; *) say "not an absolute folder: $d"; return 1 ;; esac
    case "$d" in *[\"\'\`\$\&\|\<\>\*\?%!]*|*..*) say "a character in this folder name is not allowed: $d"; return 1 ;; esac
    [ -d "$d" ] || { say "no such folder on this box: $d"; return 1; }
  done
}
session_bus() {   # the sign-ins are kept by the desktop's key store (Secret Service): it needs the session bus
  if [ -z "${DBUS_SESSION_BUS_ADDRESS:-}" ] && [ -S "/run/user/$(id -u)/bus" ]; then
    export DBUS_SESSION_BUS_ADDRESS="unix:path=/run/user/$(id -u)/bus"
  fi
}
hayaku_unit() {   # hayaku as a systemd user service: it starts with the WSL session, and again after a crash
  mkdir -p "$UNITS" "$DATA"
  cat > "$UNITS/hayaku.service" <<UNITEOF
[Unit]
Description=hayaku, the dashboard desktop avatar

[Service]
WorkingDirectory=$REPO_DIR/avatar
Environment=BROWSER=$OPENER
Environment=WEBKIT_DISABLE_DMABUF_RENDERER=${WEBKIT_DISABLE_DMABUF_RENDERER:-1}
Environment=DISPLAY=${DISPLAY:-:0}
Environment=WAYLAND_DISPLAY=${WAYLAND_DISPLAY:-wayland-0}
ExecStart=$EXE
Restart=on-failure
RestartSec=15
StandardOutput=append:$LOG
StandardError=append:$LOG

[Install]
WantedBy=default.target
UNITEOF
  systemctl --user daemon-reload
  systemctl --user enable hayaku >/dev/null 2>&1 || say "note: could not enable the hayaku service"
}

# ---------------------------------------------------------------------------------------------------------- start
start_hayaku() {
  step "Start hayaku"
  [ -x "$EXE" ] || fail "no $EXE: run this script without 'start' first"
  display_ok || fail "no display: WSLg is not running (Windows: wsl --update, then wsl --shutdown)"
  mkdir -p "$DATA"
  if systemd_user_ok; then
    hayaku_unit
    if running && ! systemctl --user is-active --quiet hayaku; then
      say "hayaku already runs (started by hand). The service is installed and takes over at the next WSL start."
      return 0
    fi
    # a rebuild (step 7, or update) runs only after a restart: restart when it runs already
    if systemctl --user is-active --quiet hayaku; then systemctl --user restart hayaku; else systemctl --user start hayaku; fi
    sleep 3
    if systemctl --user is-active --quiet hayaku && running; then
      say "hayaku runs as the service 'hayaku' (it starts with the WSL session). Log: $LOG"
      say "Stop: systemctl --user stop hayaku    No start with WSL: systemctl --user disable hayaku"
      return 0
    fi
    say "the hayaku service stopped at once. Last lines of $LOG:"; tail -n 20 "$LOG" || true; exit 1
  fi
  # no systemd user services: started by hand, in the background
  if running; then say "hayaku already runs (a new build runs after: pkill -x agent-avatar, then this script with 'start')"; return 0; fi
  local run=()
  session_bus
  if [ -z "${DBUS_SESSION_BUS_ADDRESS:-}" ] && have dbus-run-session; then
    run=(dbus-run-session --); say "no session bus: hayaku gets its own (the sign-in may be asked again next start)"
  fi
  # links (sign-in, the dashboard) open in the Windows browser; a WebKit window in WSLg can stay blank without the next line
  export BROWSER="$OPENER"
  export WEBKIT_DISABLE_DMABUF_RENDERER="${WEBKIT_DISABLE_DMABUF_RENDERER:-1}"
  (cd "$REPO_DIR/avatar" && nohup "${run[@]}" "$EXE" >>"$LOG" 2>&1 &)
  sleep 3
  if running; then
    say "hayaku runs. Log: $LOG"
  else
    say "hayaku stopped at once. Last lines of $LOG:"; tail -n 20 "$LOG" || true; exit 1
  fi
}

# --------------------------------------------------------------------------------------------------------- update
# The owner, 2026-12-09: "check again the install-hayaku-wsl.sh has the rebuild hayaku or not, if not include it".
# It runs the repo's avatar/update.sh: git pull --ff-only, a build into target-next only when Rust files changed since
# the running build, then stop, swap and start (the hayaku service when it is there).
update_hayaku() {
  step "Update hayaku"
  [ -d "$REPO_DIR/.git" ] || fail "no repo at $REPO_DIR: run this script without 'update' first"
  [ ! -f "$HOME/.cargo/env" ] || . "$HOME/.cargo/env"
  have cargo || fail "no cargo: run this script without 'update' first"
  # a repo from before update.sh: pull once so it is there
  [ -f "$REPO_DIR/avatar/update.sh" ] || git -C "$REPO_DIR" pull --no-rebase --ff-only || fail "git pull --ff-only failed"
  [ -f "$REPO_DIR/avatar/update.sh" ] || fail "no avatar/update.sh in $REPO_DIR after the pull"
  local force=()
  # a build from before update.sh has no commit file: build once, so the next update knows what it runs
  [ -f "$EXE.commit" ] || force=(--rebuild)
  session_bus
  export BROWSER="$OPENER" WEBKIT_DISABLE_DMABUF_RENDERER="${WEBKIT_DISABLE_DMABUF_RENDERER:-1}"
  say "pull, then a build when Rust files changed (the build takes minutes)"
  bash "$REPO_DIR/avatar/update.sh" "${force[@]}"
  local st="$REPO_DIR/avatar/target-next/update-status.txt"
  say "$(cat "$st")"
  grep -q " OK " "$st" || { say "log: $REPO_DIR/avatar/target-next/update.log"; tail -n 15 "$REPO_DIR/avatar/target-next/update.log"; exit 1; }
}

# ---------------------------------------------------------------------------------------------------------- check
check() {
  step "Check (nothing is changed)"
  grep -qi microsoft /proc/version 2>/dev/null && say "WSL: yes" || say "WSL: no (this script is made for WSL)"
  have apt-get && say "apt: yes" || say "apt: NO (Ubuntu or Debian is needed)"
  display_ok && say "display (WSLg): yes" || say "display (WSLg): NO"
  systemd_user_ok && say "systemd user services: yes" || say "systemd user services: NO (the bridge service needs them)"
  for c in git curl cmake clang pkg-config cargo "python$PY_VERSION" claude; do
    have "$c" && say "$c: $(command -v "$c")" || say "$c: missing"
  done
  [ -d "$REPO_DIR/.git" ] && say "repo: $REPO_DIR" || say "repo: not cloned"
  [ -x "$EXE" ] && say "hayaku: built" || say "hayaku: not built"
  [ -f "$DATA/firebase.json" ] && say "sign-in file: $DATA/firebase.json" || say "sign-in file: missing"
  [ -x "$REPO_DIR/bridge/.venv/bin/python" ] && say "bridge Python: $("$REPO_DIR/bridge/.venv/bin/python" --version)" || say "bridge Python: no venv yet"
  if [ -f "$CONF" ]; then say "box values ($CONF):"; sed 's/^/  /' "$CONF"; else say "box values: not asked yet"; fi
  have cloudflared && say "cloudflared: $(cloudflared --version 2>/dev/null | head -n 1)" || say "cloudflared: missing"
  [ -f "$CF_DIR/cert.pem" ] && say "Cloudflare login: done" || say "Cloudflare login: not yet"
  [ -f "$REPO_DIR/.env" ] && say ".env: there" || say ".env: missing"
  local u
  for u in hayaku-tunnel agent-dashboard-bridge hayaku; do
    say "service $u: $(systemctl --user is-active "$u" 2>/dev/null || true)"
  done
}

case "$MODE" in
  start) start_hayaku; exit 0 ;;
  update) update_hayaku; exit 0 ;;
  check) check; exit 0 ;;
esac

# -------------------------------------------------------------------------------------------------------- install
step "1. The box"
grep -qi microsoft /proc/version 2>/dev/null || say "note: this does not look like WSL; going on"
have apt-get || fail "no apt-get: this script needs Ubuntu or Debian"
have sudo || fail "no sudo"
[ "$(id -u)" -ne 0 ] || fail "run as your own user, not root (the script asks sudo for apt only)"
case "$REPO_DIR" in /mnt/*) say "note: $REPO_DIR is a Windows drive: the build is much slower there" ;; esac
display_ok && say "display: ok" || say "note: no display yet (WSLg). The build still runs; the start needs it"

step "2. Packages (sudo apt)"
# the record of what this install adds (bridge/remove-box.sh takes only these; the owner's answer, 2026-12-09: "Only
# what the install added"): the packages before, compared after step 3; Rust and cloudflared when they were not here
mkdir -p "$DATA"
RECORD="$DATA/installed.list"
record() { grep -qxF "$1" "$RECORD" 2>/dev/null || echo "$1" >> "$RECORD"; }
dpkg-query -W -f='${Package}\n' 2>/dev/null | sort -u > "$DATA/.packages-before"
# Tauri 2 on Linux: WebKitGTK 4.1, tray, xdo, rsvg. cpal: ALSA. keyring: D-Bus. whisper-rs: cmake + clang (bindgen).
sudo apt-get update
sudo apt-get install -y \
  build-essential curl wget file git pkg-config ca-certificates \
  libwebkit2gtk-4.1-dev libgtk-3-dev libayatana-appindicator3-dev librsvg2-dev libxdo-dev \
  libasound2-dev libdbus-1-dev cmake clang libclang-dev \
  gnome-keyring libsecret-1-0 dbus-user-session xdg-utils openssh-client

step "3. Python $PY_VERSION"
if ! have "python$PY_VERSION"; then
  sudo apt-get install -y "python$PY_VERSION" "python$PY_VERSION-venv" || {
    . /etc/os-release
    [ "${ID:-}" = "ubuntu" ] || fail "apt has no python$PY_VERSION here: install it, or set PY_VERSION to one apt has"
    say "apt has no python$PY_VERSION: adding the deadsnakes PPA"
    sudo apt-get install -y software-properties-common
    sudo add-apt-repository -y ppa:deadsnakes/ppa
    sudo apt-get update
    sudo apt-get install -y "python$PY_VERSION" "python$PY_VERSION-venv"
  }
else
  sudo apt-get install -y "python$PY_VERSION-venv"
fi
"python$PY_VERSION" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)' \
  || fail "the bridge needs Python 3.11 or newer (PY_VERSION=$PY_VERSION)"
say "$("python$PY_VERSION" --version) at $(command -v "python$PY_VERSION")"
dpkg-query -W -f='${Package}\n' 2>/dev/null | sort -u | comm -13 "$DATA/.packages-before" - | while read -r p; do record "apt $p"; done
rm -f "$DATA/.packages-before"
say "the install's record: $RECORD ($(grep -c '^apt ' "$RECORD" 2>/dev/null || echo 0) packages added so far)"

step "4. Rust (rustup, your user only)"
# shellcheck disable=SC1091
[ ! -f "$HOME/.cargo/env" ] || . "$HOME/.cargo/env"
if have cargo; then rustup update stable >/dev/null 2>&1 || true
else
  curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh -s -- -y --profile minimal --default-toolchain stable
  record rustup
  # shellcheck disable=SC1091
  . "$HOME/.cargo/env"
fi
say "$(cargo --version)"   # avatar/Cargo.toml: edition 2024, so 1.85 or newer

step "5. The repo"
if [ -d "$REPO_DIR/.git" ]; then
  say "already at $REPO_DIR (left as it is; to update it and hayaku: bash $(basename "$SELF") update)"
elif [ -e "$REPO_DIR" ] && [ -n "$(ls -A "$REPO_DIR" 2>/dev/null)" ]; then
  fail "$REPO_DIR exists and is not empty"
else
  git clone "$REPO_URL" "$REPO_DIR"
fi
[ -f "$REPO_DIR/avatar/Cargo.toml" ] || fail "no avatar/Cargo.toml in $REPO_DIR"

step "6. The bridge's Python: its own venv with $PY_VERSION"
# bridge/setup-box.sh uses bridge/.venv when it is there, so the bridge hayaku sets up runs on this Python
if [ -x "$REPO_DIR/bridge/.venv/bin/python" ] && ! "$REPO_DIR/bridge/.venv/bin/python" -m pip --version >/dev/null 2>&1; then
  say "bridge/.venv has no pip (an earlier try stopped half way): made again"
  rm -rf "$REPO_DIR/bridge/.venv"
fi
if [ -x "$REPO_DIR/bridge/.venv/bin/python" ]; then
  say "already there: $("$REPO_DIR/bridge/.venv/bin/python" --version)"
else
  "python$PY_VERSION" -m venv "$REPO_DIR/bridge/.venv"
  "$REPO_DIR/bridge/.venv/bin/python" -m pip install --quiet --upgrade pip
  say "made $REPO_DIR/bridge/.venv ($("$REPO_DIR/bridge/.venv/bin/python" --version))"
fi

step "7. Build hayaku (the first build takes a long time)"
(cd "$REPO_DIR/avatar" && cargo build --release)
[ -x "$EXE" ] || fail "the build ended without $EXE"
git -C "$REPO_DIR" rev-parse HEAD > "$EXE.commit"   # avatar/update.sh: the commit this build is from
say "built: $EXE"

step "8. hayaku's sign-in file"
mkdir -p "$DATA/avatars" "$(dirname "$OPENER")"
if [ -f "$DATA/firebase.json" ]; then
  say "already there: $DATA/firebase.json"
else
  SRC="${FIREBASE_JSON:-}"
  [ -n "$SRC" ] || { [ ! -f "$HERE/firebase.json" ] || SRC="$HERE/firebase.json"; }
  if [ -n "$SRC" ]; then
    [ -f "$SRC" ] || fail "no file $SRC"
    cp "$SRC" "$DATA/firebase.json"
  elif [ -t 0 ]; then
    say "No firebase.json given. Type the 4 values (from a working box: %APPDATA%\\agent-avatar\\firebase.json, or its .env)."
    read -r -p "apiKey (VITE_FIREBASE_API_KEY): " F_KEY
    read -r -p "authDomain (VITE_FIREBASE_AUTH_DOMAIN): " F_DOMAIN
    read -r -p "projectId (VITE_FIREBASE_PROJECT_ID): " F_PROJECT
    read -r -p "ownerEmail (OWNER_EMAIL): " F_EMAIL
    F_KEY="$F_KEY" F_DOMAIN="$F_DOMAIN" F_PROJECT="$F_PROJECT" F_EMAIL="$F_EMAIL" "python$PY_VERSION" - "$DATA/firebase.json" <<'PYEOF'
import json, os, sys
v = {"apiKey": os.environ["F_KEY"].strip(), "authDomain": os.environ["F_DOMAIN"].strip(),
     "projectId": os.environ["F_PROJECT"].strip(), "ownerEmail": os.environ["F_EMAIL"].strip()}
if not all(v.values()):
    raise SystemExit("STOP: one of the 4 values is empty: nothing written")
json.dump(v, open(sys.argv[1], "w", encoding="utf-8"), indent=2)
PYEOF
  else
    say "note: no firebase.json and no terminal to ask: hayaku starts without a sign-in. Put the file at $DATA/firebase.json"
  fi
fi
if [ -f "$DATA/firebase.json" ]; then
  chmod 600 "$DATA/firebase.json"
  "python$PY_VERSION" - "$DATA/firebase.json" <<'PYEOF' || fail "$DATA/firebase.json is not the 4-value file hayaku reads"
import json, sys
v = json.load(open(sys.argv[1], encoding="utf-8-sig"))
raise SystemExit(0 if all(isinstance(v.get(k), str) and v[k] for k in ("apiKey", "authDomain", "projectId", "ownerEmail")) else 1)
PYEOF
  say "sign-in file: ok"
fi

step "9. Links open in the Windows browser"
cat > "$OPENER" <<'OPENEOF'
#!/bin/sh
# hayaku calls xdg-open; in WSL this sends the link to the Windows browser (localhost reaches WSL from there)
for w in /mnt/c/Windows/System32/rundll32.exe "$(command -v rundll32.exe 2>/dev/null)"; do
  [ -n "$w" ] && [ -x "$w" ] && exec "$w" url.dll,FileProtocolHandler "$1"
done
echo "open this link in a browser: $1" >&2
OPENEOF
chmod +x "$OPENER"
say "made $OPENER"

step "10. systemd in WSL (the bridge service hayaku installs is a systemd user service)"
NEED_RESTART=0
if systemd_user_ok; then
  say "on"
elif grep -qs '^[[:space:]]*systemd[[:space:]]*=[[:space:]]*true' /etc/wsl.conf; then
  say "set in /etc/wsl.conf, not running yet: WSL needs a restart"; NEED_RESTART=1
elif grep -qs '^\[boot\]' /etc/wsl.conf; then
  say "/etc/wsl.conf has a [boot] part already: add the line  systemd=true  under it by hand"; NEED_RESTART=1
else
  printf '\n[boot]\nsystemd=true\n' | sudo tee -a /etc/wsl.conf >/dev/null
  say "added [boot] systemd=true to /etc/wsl.conf"; NEED_RESTART=1
fi

if [ "$NEED_RESTART" = 1 ]; then
  step "Almost done: restart WSL once"
  say "1. In Windows PowerShell:  wsl --shutdown"
  say "2. Open WSL again and run this script again, the same way: the steps that are done are skipped,"
  say "   then it makes the tunnel, sets the bridge up and starts hayaku (they need systemd)."
  say "   REPO_DIR=$REPO_DIR bash $SELF"
  exit 0
fi
session_bus
export BROWSER="$OPENER"   # every sign-in link below opens in the Windows browser

step "11. This box's values (asked once, kept in $CONF)"
for k in BOX_NAME WORK_ROOTS TUNNEL_NAME BOX_HOST DOMAIN SITE_ORIGINS FILES_PORT; do pick "$k"; done
FILES_PORT="${FILES_PORT:-8793}"
DEF_NAME="$(hostname | tr -c 'A-Za-z0-9_\n-' '-' | cut -c1-40)"
ask BOX_NAME "BOX NAME (its name on the dashboard)" "$DEF_NAME"
ok_name "$BOX_NAME" || fail "BOX NAME: 1 to 40 letters, digits, - or _"
LOW="$(printf '%s' "$BOX_NAME" | tr 'A-Z_' 'a-z-')"
ROOT_DEF="$(dirname "$REPO_DIR")"
ROOT_NAME="$(basename "$ROOT_DEF" | tr -c 'A-Za-z0-9_\n-' '-')"
ask WORK_ROOTS "WORK FOLDERS (name=/folder;name=/folder, what runs may touch)" "$ROOT_NAME=$ROOT_DEF"
ok_roots "$WORK_ROOTS" || fail "WORK FOLDERS: name=/absolute/folder, ; between them, each folder there"
if [ "$DO_TUNNEL" = 1 ]; then
  ask TUNNEL_NAME "CLOUDFLARE TUNNEL NAME (its name in your Cloudflare account)" "hayaku-$LOW"
  [[ "$TUNNEL_NAME" =~ ^[A-Za-z0-9_-]{1,60}$ ]] || fail "TUNNEL NAME: letters, digits, - or _"
fi
ask BOX_HOST "THIS BOX'S ADDRESS (a host name on your Cloudflare domain, not one another box uses)" "${DOMAIN:+$LOW-files.$DOMAIN}"
BOX_HOST="$(printf '%s' "$BOX_HOST" | sed 's#^https://##; s#/*$##' | tr 'A-Z' 'a-z')"
ok_host "$BOX_HOST" || fail "ADDRESS: a host name such as $LOW-files.example.com"
if [ "$DO_BRIDGE" = 1 ] && [ ! -f "$REPO_DIR/.env" ]; then
  ask SITE_ORIGINS "DASHBOARD PAGE ADDRESS (SITE_ORIGINS, ; between several)" ""
  ok_origins "$SITE_ORIGINS" || fail "SITE_ORIGINS: https://... or http://localhost:<port>, ; between them"
fi
ok_port "$FILES_PORT" || fail "PORT: 1024 to 65535"
mkdir -p "$DATA"
for k in BOX_NAME WORK_ROOTS TUNNEL_NAME BOX_HOST DOMAIN SITE_ORIGINS FILES_PORT; do
  [ -z "${!k}" ] || printf '%s=%s\n' "$k" "${!k}"
done > "$CONF.tmp"
mv "$CONF.tmp" "$CONF"
say "name $BOX_NAME | address https://$BOX_HOST -> 127.0.0.1:$FILES_PORT | tunnel ${TUNNEL_NAME:-not made here}"
say "folders $WORK_ROOTS"
say "to change one later: edit $CONF, or pass its flag"

step "12. Cloudflare Tunnel: https://$BOX_HOST to 127.0.0.1:$FILES_PORT"
if [ "$DO_TUNNEL" = 0 ]; then
  say "skipped (--no-tunnel): route https://$BOX_HOST to http://127.0.0.1:$FILES_PORT yourself"
else
  if ! have cloudflared; then
    ARCH="$(dpkg --print-architecture)"
    case "$ARCH" in amd64|arm64|armhf|386) ;; *) fail "no cloudflared package for $ARCH: install cloudflared by hand, then run again" ;; esac
    TMPD="$(mktemp -d)"
    curl -fL --proto '=https' --tlsv1.2 -o "$TMPD/cloudflared.deb" \
      "https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-$ARCH.deb"
    sudo dpkg -i "$TMPD/cloudflared.deb"
    record "apt cloudflared"
    rm -rf "$TMPD"
  fi
  say "$(cloudflared --version | head -n 1)"
  if [ -f "$CF_DIR/cert.pem" ]; then
    say "Cloudflare login: already done"
  else
    say "Cloudflare login, once: a page opens in the Windows browser. Pick the domain of $BOX_HOST there."
    say "If no page opens, copy the link printed below into a browser."
    cloudflared tunnel login
    [ -f "$CF_DIR/cert.pem" ] || fail "the Cloudflare login did not finish (no $CF_DIR/cert.pem)"
  fi
  tunnel_id() {
    cloudflared tunnel list --output json --name "$TUNNEL_NAME" 2>/dev/null | "python$PY_VERSION" -c '
import json, sys
try:
    rows = json.load(sys.stdin) or []
except Exception:
    rows = []
ids = [r.get("id", "") for r in rows if r.get("name") == sys.argv[1]]
print(ids[0] if ids else "")' "$TUNNEL_NAME"
  }
  TID="$(tunnel_id)"
  if [ -n "$TID" ]; then
    say "tunnel '$TUNNEL_NAME' is already in your account ($TID)"
  else
    cloudflared tunnel create "$TUNNEL_NAME"
    TID="$(tunnel_id)"
    [ -n "$TID" ] || fail "tunnel '$TUNNEL_NAME' was not made"
  fi
  CRED="$CF_DIR/$TID.json"
  [ -f "$CRED" ] || fail "tunnel '$TUNNEL_NAME' exists in your account but its key file is not on this box (it was made on another box): run again with --tunnel <another name>"
  # never takes an address over: cloudflared refuses when the host name already points somewhere else
  cloudflared tunnel route dns "$TID" "$BOX_HOST" \
    || fail "could not point $BOX_HOST at the tunnel: the name is in use (another box?) or not on the domain you picked at login. Nothing was overwritten. Run again with --host <another name>"
  CF_CONF="$CF_DIR/hayaku-$TUNNEL_NAME.yml"
  cat > "$CF_CONF" <<CFEOF
# written by install-hayaku-wsl.sh: this box's address to the bridge's file viewer, nothing else
tunnel: $TID
credentials-file: $CRED
ingress:
  - hostname: $BOX_HOST
    service: http://127.0.0.1:$FILES_PORT
  - service: http_status:404
CFEOF
  cloudflared tunnel --config "$CF_CONF" ingress validate
  mkdir -p "$UNITS"
  cat > "$UNITS/hayaku-tunnel.service" <<UNITEOF
[Unit]
Description=Cloudflare Tunnel $TUNNEL_NAME: https://$BOX_HOST to the dashboard bridge on this box
After=network-online.target

[Service]
ExecStart=$(command -v cloudflared) tunnel --no-autoupdate --config $CF_CONF run
Restart=always
RestartSec=10

[Install]
WantedBy=default.target
UNITEOF
  systemctl --user daemon-reload
  systemctl --user enable hayaku-tunnel >/dev/null
  systemctl --user restart hayaku-tunnel
  sleep 4
  if ! systemctl --user is-active --quiet hayaku-tunnel; then
    journalctl --user -u hayaku-tunnel -n 20 --no-pager || true
    fail "the tunnel service does not stay up (lines above)"
  fi
  say "tunnel service 'hayaku-tunnel' runs. Log: journalctl --user -u hayaku-tunnel -f"
fi

step "13. The bridge: .env, then bridge/setup-box.sh"
if [ "$DO_BRIDGE" = 0 ]; then
  say "skipped (--no-bridge)"
else
  if [ -f "$REPO_DIR/.env" ]; then
    say ".env is already there: kept (setup-box writes only this box's own lines into it)"
  else
    [ -f "$DATA/firebase.json" ] || fail "no $DATA/firebase.json: .env is made from it (step 8)"
    SITE_ORIGINS="$SITE_ORIGINS" "python$PY_VERSION" - "$DATA/firebase.json" "$REPO_DIR/.env" <<'PYEOF'
import json, os, sys
v = json.load(open(sys.argv[1], encoding="utf-8-sig"))
plain = lambda s, extra: bool(s) and len(s) <= 400 and all(c.isascii() and (c.isalnum() or c in extra) for c in s)
if not (plain(v["projectId"], ".-") and plain(v["authDomain"], ".-") and plain(v["apiKey"], "-_")
        and plain(v["ownerEmail"], "._%+-@") and v["ownerEmail"].count("@") == 1):
    raise SystemExit("STOP: firebase.json holds a value that is not a plain one: no .env written")
lines = ["# written by install-hayaku-wsl.sh: 4 values from hayaku's firebase.json, the page address as given",
         "FIREBASE_PROJECT_ID=" + v["projectId"], "VITE_FIREBASE_PROJECT_ID=" + v["projectId"],
         "VITE_FIREBASE_AUTH_DOMAIN=" + v["authDomain"], "OWNER_EMAIL=" + v["ownerEmail"],
         "SITE_ORIGINS=" + os.environ["SITE_ORIGINS"], "VITE_FIREBASE_API_KEY=" + v["apiKey"]]
open(sys.argv[2], "w", encoding="utf-8", newline="\n").write("\n".join(lines) + "\n")
PYEOF
    chmod 600 "$REPO_DIR/.env"
    say "wrote $REPO_DIR/.env (6 lines; the same 6 hayaku's SET UP BRIDGE writes)"
  fi
  have claude || say "note: no claude CLI on this box yet: runs need it (install Claude Code, sign in, run this script again)"
  say "The bridge's sign-in opens in the Windows browser: sign in with the owner email."
  sh "$REPO_DIR/bridge/setup-box.sh" --url "https://$BOX_HOST" --roots "$WORK_ROOTS" --name "$BOX_NAME" --port "$FILES_PORT"
fi

start_hayaku
step "Done"
say "1. In hayaku: right click, Sign in with Google (once)."
say "2. The box '$BOX_NAME' shows on the dashboard under Bridge health, and in every hayaku's box list."
say "Look again any time:  bash $SELF check"
