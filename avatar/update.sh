#!/usr/bin/env bash
# hayaku update on Linux, WSL and macOS (MENU > UPDATE > UPDATE starts it; it also runs by hand). The Windows twin is
# update.ps1. The owner's words (2026-12-09):
# "Rust changes rebuild: an update.ps1 runs git pull --ff-only, then cargo build --release --target-dir target-next
# (so the running exe isn't locked), then stops the AgentAvatar task, copies the new exe over and starts the task"
# "UI changes (css/js/html) refresh live: hayaku reads ui/ from disk and watches it ... A git pull then shows in about 1 s"
# Here the task is the systemd user service "hayaku" (avatar/install-hayaku-wsl.sh makes it); without it the process.
#   Run:   bash avatar/update.sh             (--rebuild: build even when no Rust file changed, for a build of unknown commit)
set -u
REBUILD=0; [ "${1:-}" = --rebuild ] && REBUILD=1
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(dirname "$HERE")"
NEXT="$HERE/target-next"
mkdir -p "$NEXT"
LOG="$NEXT/update.log"
STATUS="$NEXT/update-status.txt"
EXE="$HERE/target/release/agent-avatar"
COMMIT_FILE="$HERE/target/release/agent-avatar.commit"
# the same list as RUST_PATHS in src/update.rs
RUST_PATHS=(avatar/src avatar/capabilities avatar/icons avatar/Cargo.toml avatar/Cargo.lock avatar/build.rs
  avatar/tauri.conf.json avatar/tauri.macos.conf.json)

say()  { printf '%s %s\n' "$(date +%Y-%m-%dT%H:%M:%S)" "$*" >>"$LOG"; }
done_() { say "$*"; printf '%s %s\n' "$(date +%Y-%m-%dT%H:%M:%S)" "$*" >"$STATUS"; exit 0; }
has()  { command -v "$1" >/dev/null 2>&1; }
running() { pgrep -x agent-avatar >/dev/null 2>&1; }
service() { has systemctl && systemctl --user cat hayaku >/dev/null 2>&1; }

printf '%s RUNNING\n' "$(date +%Y-%m-%dT%H:%M:%S)" >"$STATUS"
say "---- update start"
export GIT_TERMINAL_PROMPT=0
before="$(git -C "$ROOT" rev-parse HEAD)"
git -C "$ROOT" pull --no-rebase --ff-only >>"$LOG" 2>&1 || done_ "FAIL git pull --ff-only: hayaku unchanged; see update.log"
head="$(git -C "$ROOT" rev-parse HEAD)"

base="$before"
if [ -f "$COMMIT_FILE" ]; then
  c="$(tr -d '[:space:]' <"$COMMIT_FILE")"
  [[ "$c" =~ ^[0-9a-f]{40}$ ]] && base="$c"
fi
rust="$(git -C "$ROOT" diff --name-only "$base" "$head" -- "${RUST_PATHS[@]}")"
[ "$REBUILD" = 1 ] && rust="${rust:-(--rebuild)}"
if [ -z "$rust" ]; then
  [ "$before" = "$head" ] && done_ "OK up to date at ${head:0:7}, no build"
  done_ "OK pulled ${head:0:7}: UI only, reloaded live, no build"
fi
say "Rust files changed since ${base:0:7}: $(echo $rust)"

[ ! -f "$HOME/.cargo/env" ] || . "$HOME/.cargo/env"
has cargo || done_ "FAIL no cargo on this box: hayaku unchanged"
(cd "$HERE" && cargo build --release --target-dir "$NEXT") >>"$LOG" 2>&1 \
  || done_ "FAIL cargo build: hayaku keeps the old build; see update.log"
NEW="$NEXT/release/agent-avatar"
[ -x "$NEW" ] || done_ "FAIL no $NEW after the build"

# stop hayaku, swap the exe, start it again (the service when it is there, else the process)
if service; then systemctl --user stop hayaku; else pkill -x agent-avatar || true; fi
for _ in $(seq 20); do running || break; sleep 0.5; done
copied=0
mkdir -p "$(dirname "$EXE")"
cp -f "$NEW" "$EXE.new" && mv -f "$EXE.new" "$EXE" && copied=1
[ "$copied" = 1 ] && printf '%s\n' "$head" >"$COMMIT_FILE"
if service; then systemctl --user start hayaku
elif [ "$(uname -s)" = Darwin ]; then (cd "$HERE" && nohup "$EXE" >/dev/null 2>&1 &)
else (cd "$HERE" && setsid -f "$EXE" >/dev/null 2>&1 </dev/null)
fi
[ "$copied" = 1 ] || done_ "FAIL copy to $EXE: hayaku started on the old build"
done_ "OK built ${head:0:7} and restarted hayaku"
