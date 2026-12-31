#!/usr/bin/env bash
# This box leaves the dashboard: hayaku, the bridge, the tunnel, the sign-ins, every file, and what the install added
# (Python stays). The owner's words, 2026-12-09: "remove hayaku, every files, every installation expect python, remove
# tunnel, credentials, plug out everything when I leave, this remove button I'll need it stay inside hayaku config page
# with double confim before execute." The owner's answers (2026-12-09): confirm "List, then type the box name"; boxes
# "Linux and WSL only"; the box's records "Delete"; packages "Only what the install added"; the dashboard entry
# "Delete the entry"; the address in Cloudflare "Delete it through Cloudflare".
#
#   bash bridge/remove-box.sh              the list, then type the box name to go on (in a terminal)
#   bash bridge/remove-box.sh --list       the list only, nothing changes (hayaku's first confirm shows it)
#   bash bridge/remove-box.sh --yes NAME   no question; NAME must be this box's name (hayaku's second confirm)
#   bash ~/hayaku-remove-packages.sh       left behind only when the packages needed a sudo password and no
#                                          terminal was there to type it: removes those packages, then its 3 files
#
# Never touched: Python, Claude Code itself and its session logs, the work folders, /etc/wsl.conf.
# A part that fails is said, and the other parts still go. Not tested on a real box yet (2026-12-09).
set -uo pipefail

MODE="ask"; GIVEN=""
case "${1:-}" in
  --list) MODE="list" ;;
  --yes) MODE="yes"; GIVEN="${2:-}" ;;
  --packages-from) MODE="packages"; GIVEN="${2:-}" ;;
  "") ;;
  *) printf 'STOP: unknown option %s (--list, --yes NAME)\n' "$1" >&2; exit 2 ;;
esac
[ "$(uname -s)" = "Linux" ] || { echo "STOP: Linux and WSL only (the owner's answer, 2026-12-09)" >&2; exit 2; }
[ "$(id -u)" -ne 0 ] || { echo "STOP: run as your own user, not root" >&2; exit 2; }
export PATH="$HOME/.local/bin:$HOME/.cargo/bin:$PATH"   # claude, rustup: a systemd-run start has the short PATH

say()  { printf '%s\n' "$*"; }
step() { printf '\n== %s\n' "$*"; }
have() { command -v "$1" >/dev/null 2>&1; }
FAILS=0
bad()  { say "FAILED: $*"; FAILS=$((FAILS + 1)); }

# ------------------------------------------------------------------------------------------------- the packages
# the apt packages install-hayaku-wsl.sh names (steps 2 and 3): an apt history entry made only of these is the install's
OURS="build-essential curl wget file git pkg-config ca-certificates libwebkit2gtk-4.1-dev libgtk-3-dev
libayatana-appindicator3-dev librsvg2-dev libxdo-dev libasound2-dev libdbus-1-dev cmake clang libclang-dev gnome-keyring
libsecret-1-0 dbus-user-session xdg-utils openssh-client software-properties-common"
SUDO_OK=0; sudo -n true 2>/dev/null && SUDO_OK=1
remove_packages() {   # remove_packages PKG...: only the ones no other package needs; marks put back on the kept
  local inst=() p manual plan extra
  for p in "$@"; do dpkg-query -W -f='${db:Status-Status}' "$p" 2>/dev/null | grep -qx installed && inst+=("$p"); done
  [ "${#inst[@]}" -gt 0 ] || { say "none of them is installed now"; return 0; }
  manual="$(apt-mark showmanual "${inst[@]}" 2>/dev/null | tr '\n' ' ')"
  sudo apt-mark auto "${inst[@]}" >/dev/null || { bad "apt-mark"; return 1; }
  # what apt itself would take: nothing that a package outside the list still needs
  plan="$(apt-get -s autoremove 2>/dev/null | awk '/^Remv /{print $2}' | grep -Fxf <(printf '%s\n' "${inst[@]}") | tr '\n' ' ')"
  extra=""
  if [ -n "$plan" ]; then
    # shellcheck disable=SC2086
    extra="$(apt-get -s remove $plan 2>/dev/null | awk '/^Remv /{print $2}' | grep -Fvxf <(printf '%s\n' $plan) | tr '\n' ' ')"
  fi
  if [ -n "$extra" ]; then
    bad "apt would also take packages the install did not add ($extra): nothing removed"
    plan=""
  elif [ -n "$plan" ]; then
    # shellcheck disable=SC2086
    sudo apt-get remove -y $plan && say "removed: $plan" || bad "apt-get remove"
  fi
  for p in $manual; do   # the kept ones that were installed by name stay installed by name
    case " $plan " in *" $p "*) ;; *) sudo apt-mark manual "$p" >/dev/null ;; esac
  done
  local kept=()
  for p in "${inst[@]}"; do case " $plan " in *" $p "*) ;; *) kept+=("$p") ;; esac; done
  [ "${#kept[@]}" -eq 0 ] || say "kept, other packages still need them: ${kept[*]}"
}
if [ "$MODE" = "packages" ]; then   # the leftover run: the list file, then this copy and the list go
  [ -f "$GIVEN" ] || { say "STOP: no list $GIVEN"; exit 2; }
  step "Packages the install added"
  mapfile -t P < "$GIVEN"
  remove_packages "${P[@]}"
  rm -f "$GIVEN" "$0" "$HOME/hayaku-remove-packages.sh"
  say "done ($FAILS failed)"
  exit 0
fi

# ------------------------------------------------------------------------------------------------- what is here
BRIDGE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO="$(dirname "$BRIDGE")"
DATA="${XDG_DATA_HOME:-$HOME/.local/share}/agent-avatar"            # hayaku: firebase.json, box.conf, avatars, logs
APPID="co.500kv.agent-avatar"                                         # avatar/tauri.conf.json: the window's own data
UNITS="$HOME/.config/systemd/user"
CF="$HOME/.cloudflared"
OPENER="$HOME/.local/bin/hayaku-open-url"
PYB=""
[ -x "$BRIDGE/.venv/bin/python" ] && PYB="$BRIDGE/.venv/bin/python"
[ -n "$PYB" ] || { have python3 && (cd "$BRIDGE" && python3 -c 'import agent_bridge, keyring') >/dev/null 2>&1 && PYB="$(command -v python3)"; }
bridge_cli() { (cd "$BRIDGE" && env -u ANTHROPIC_API_KEY "$PYB" -m agent_bridge "$@"); }
NAME=""; BDATA=""; DB=""
if [ -n "$PYB" ] && OUT="$(bridge_cli leave --dry-run 2>/dev/null)"; then
  NAME="$(sed -n 's/^name=//p' <<< "$OUT")"; BDATA="$(sed -n 's/^data=//p' <<< "$OUT")"; DB="$(sed -n 's/^db=//p' <<< "$OUT")"
fi
[ -n "$NAME" ] || NAME="$(sed -n 's/^MACHINE_NAME=//p' "$REPO/.env" 2>/dev/null | tail -n 1)"
[ -n "$NAME" ] || NAME="$(hostname)"
[ -n "$BDATA" ] || BDATA="${XDG_CONFIG_HOME:-$HOME/.config}/awesome-agent-dashboard"
# the tunnels the install made: one config file each (hayaku-<tunnel name>.yml), its id, address and key file
TUNNELS=()
for y in "$CF"/hayaku-*.yml; do [ -f "$y" ] && TUNNELS+=("$y"); done
yv() { sed -n "s/^[[:space:]-]*$2:[[:space:]]*//p" "$1" | head -n 1; }

# what the install added: its own record (install-hayaku-wsl.sh writes installed.list), else apt's own history
PKGS=(); RUSTUP=0; PKG_WHY=""
if [ -f "$DATA/installed.list" ]; then
  mapfile -t PKGS < <(sed -n 's/^apt //p' "$DATA/installed.list" | sort -u)
  grep -qx rustup "$DATA/installed.list" && RUSTUP=1
  PKG_WHY="the install's own record ($DATA/installed.list)"
elif have python3; then
  HIST="$(python3 - "$OURS" <<'PYEOF'
import glob, gzip, re, sys
ours = set(sys.argv[1].split())
ourpy = re.compile(r"^python3\.\d+(-venv)?$")
pk, first = set(), ""
for f in sorted(glob.glob("/var/log/apt/history.log*")):
    try:
        text = (gzip.open(f, "rt", errors="replace") if f.endswith(".gz") else open(f, errors="replace")).read()
    except OSError:
        continue
    for block in text.split("\n\n"):
        cmd = re.search(r"^Commandline: (.*)$", block, re.M)
        ins = re.search(r"^Install: (.*)$", block, re.M)
        when = re.search(r"^Start-Date: (.*)$", block, re.M)
        if not (cmd and ins):
            continue
        words = cmd.group(1).split()
        if len(words) < 3 or words[0] not in ("apt-get", "apt") or words[1] != "install":
            continue
        args = [w for w in words[2:] if not w.startswith("-")]
        if not args or not all(a in ours or ourpy.match(a) for a in args):
            continue
        pk.update(re.findall(r"(?:^|, )([^\s,:()]+):[a-z0-9]+ \(", ins.group(1)))
        if when and (not first or when.group(1) < first):
            first = when.group(1)
print(first)
for p in sorted(pk):
    print(p)
PYEOF
)"
  FIRST="$(head -n 1 <<< "$HIST")"
  mapfile -t PKGS < <(tail -n +2 <<< "$HIST" | sed '/^$/d')
  PKG_WHY="apt's own history (no install record on this box)"
  if [ -n "$FIRST" ]; then   # Rust and cloudflared have no apt history: counted as the install's when they came after it
    start="$(date -d "$FIRST" +%s 2>/dev/null || echo 0)"
    [ -f "$HOME/.cargo/env" ] && [ "$(stat -c %Y "$HOME/.cargo/env")" -ge "$start" ] && RUSTUP=1
    if dpkg-query -W -f='${db:Status-Status}' cloudflared 2>/dev/null | grep -qx installed; then
      cft="$(zgrep -h ' install cloudflared' /var/log/dpkg.log* 2>/dev/null | sort | head -n 1 | cut -c1-19)"
      [ -n "$cft" ] && [ "$(date -d "$cft" +%s 2>/dev/null || echo 0)" -ge "$start" ] && PKGS+=("cloudflared")
    fi
  fi
fi
# Python stays (the owner: "every installation expect python")
mapfile -t PKGS < <(printf '%s\n' "${PKGS[@]}" | grep -v -E '^(lib)?python' | sed '/^$/d' | sort -u)

# the repo's own work that is not pushed: shown in the list before it goes
REPO_OK=0
[ -d "$REPO/bridge/agent_bridge" ] && [ -f "$REPO/avatar/Cargo.toml" ] && [ "$REPO" != "$HOME" ] && [ "$REPO" != "/" ] && REPO_OK=1
UNPUSHED=""; CHANGED=""
if [ "$REPO_OK" = 1 ] && have git && [ -d "$REPO/.git" ]; then
  CHANGED="$(git -C "$REPO" status --porcelain 2>/dev/null | grep -v -E '^\?\? (bridge/\.venv/|\.env$)' | wc -l)"
  UNPUSHED="$(git -C "$REPO" log --oneline '@{u}..' 2>/dev/null | wc -l)"
fi

# --------------------------------------------------------------------------------------------------- the list
show_list() {
  say "NAME $NAME"
  say "- services: hayaku, hayaku-tunnel, agent-dashboard-bridge (stopped, then their files)"
  say "- the dashboard entry of '$NAME' (Resource manager, every hayaku's box list)"
  say "- this bridge's sign-in and hayaku's sign-in (the key store)"
  for y in "${TUNNELS[@]}"; do
    say "- Cloudflare tunnel $(yv "$y" tunnel), its address $(yv "$y" hostname) (the DNS record), its key file"
  done
  [ ! -f "$CF/cert.pem" ] || say "- the Cloudflare login file $CF/cert.pem"
  say "- the inbox in Claude Code (agent-inbox)"
  say "- the box's records: $BDATA (sessions, inbox, plans of this box; the only copy)"
  say "- hayaku's files: $DATA (sign-in file, box.conf, pictures, logs), $HOME/.local/share/$APPID, $HOME/.cache/$APPID"
  [ "$REPO_OK" = 1 ] && say "- the repo with the build and .env: $REPO" || say "! the repo at $REPO does not look like the dashboard repo: it stays"
  [ "${#PKGS[@]}" -eq 0 ] && say "- packages: none recorded as added by the install" \
    || say "- packages the install added (${#PKGS[@]}, from $PKG_WHY): ${PKGS[*]}"
  [ "$RUSTUP" = 0 ] || say "- Rust (rustup, ~/.cargo, ~/.rustup): added by the install"
  say "- stays: Python, Claude Code and its session logs, your work folders, /etc/wsl.conf"
  [ -z "$CHANGED" ] || [ "$CHANGED" = 0 ] || say "! the repo has $CHANGED changed file(s) not committed: they go too"
  [ -z "$UNPUSHED" ] || [ "$UNPUSHED" = 0 ] || say "! the repo has $UNPUSHED commit(s) not pushed: they go too"
  [ "${#PKGS[@]}" -eq 0 ] || [ "$SUDO_OK" = 1 ] || [ -t 0 ] \
    || say "! the packages need your sudo password: afterwards run  bash ~/hayaku-remove-packages.sh  in a terminal"
  [ -n "$PYB" ] || say "! no bridge Python here: the dashboard entry and the bridge's sign-in cannot be removed from this box"
}

if [ "$MODE" = "list" ]; then show_list; exit 0; fi
if [ "$MODE" = "ask" ]; then
  show_list
  [ -t 0 ] || { say "STOP: no terminal to ask: use --yes NAME"; exit 2; }
  printf '\nType the box name (%s) to remove everything above, anything else stops: ' "$NAME"
  read -r GIVEN
fi
[ -n "$GIVEN" ] && [ "$GIVEN" = "$NAME" ] || { say "STOP: '$GIVEN' is not this box's name ($NAME): nothing removed"; exit 1; }
say "Removing box $NAME, $(date '+%Y-%m-%d %H:%M:%S')"

# ---------------------------------------------------------------------------------------------- 1. stop
step "1. Stop the services"
if systemctl --user show-environment >/dev/null 2>&1; then
  for u in hayaku-tunnel agent-dashboard-bridge hayaku; do
    systemctl --user disable --now "$u" >/dev/null 2>&1 && say "stopped $u" || say "$u: not there"
  done
fi
pkill -u "$(id -u)" -x agent-avatar 2>/dev/null && say "stopped hayaku (started by hand)"
pkill -u "$(id -u)" -f 'agent_bridge watch' 2>/dev/null && say "stopped the bridge (started by hand)"
sleep 2

# ------------------------------------------------------------------------------------- 2. entry and sign-ins
step "2. The dashboard entry and the sign-ins"
if [ -n "$PYB" ]; then
  OUT="$(bridge_cli leave 2>&1)"; say "$OUT"
  grep -q '^entry=deleted' <<< "$OUT" || bad "the dashboard entry of $NAME: delete it on the page (Resource manager)"
  # hayaku's own sign-in: avatar/src/auth.rs keeps it in the key store as agent-avatar / firebase-user
  "$PYB" - <<'PYEOF' || bad "hayaku's sign-in in the key store"
import keyring
try:
    if keyring.get_password("agent-avatar", "firebase-user"):
        keyring.delete_password("agent-avatar", "firebase-user")
        print("hayaku's sign-in: removed from the key store")
    else:
        print("hayaku's sign-in: none kept")
except Exception as e:
    raise SystemExit(f"hayaku's sign-in: {e}")
PYEOF
else
  bad "no bridge Python: the dashboard entry of $NAME stays (delete it on the page, Resource manager)"
fi

# ---------------------------------------------------------------------------------------------- 3. Cloudflare
step "3. Cloudflare: the address, the tunnel, the login file"
for y in "${TUNNELS[@]}"; do
  TID="$(yv "$y" tunnel)"; HOST="$(yv "$y" hostname)"; CRED="$(yv "$y" credentials-file)"
  if [ -f "$CF/cert.pem" ] && have python3; then
    python3 - "$CF/cert.pem" "$HOST" "$TID" <<'PYEOF' || bad "the DNS record $HOST: delete it by hand in Cloudflare (DNS, the CNAME to $TID.cfargotunnel.com)"
import base64, json, re, sys, urllib.request, urllib.error
pem, host, tid = open(sys.argv[1]).read(), sys.argv[2], sys.argv[3]
m = re.search(r"-----BEGIN ARGO TUNNEL TOKEN-----(.*?)-----END ARGO TUNNEL TOKEN-----", pem, re.S)
if not m:
    raise SystemExit("the login file holds no Cloudflare token")
t = json.loads(base64.b64decode("".join(m.group(1).split())))
api = f"https://api.cloudflare.com/client/v4/zones/{t['zoneID']}/dns_records"
def call(url, method="GET"):
    r = urllib.request.Request(url, method=method, headers={"Authorization": f"Bearer {t['apiToken']}"})
    try:
        return json.load(urllib.request.urlopen(r, timeout=30))
    except urllib.error.HTTPError as e:
        raise SystemExit(f"Cloudflare said {e.code}: {e.read()[:200]!r}")
rows = [r for r in call(f"{api}?type=CNAME&name={host}").get("result", []) if r.get("content", "").lower() == f"{tid}.cfargotunnel.com"]
if not rows:
    print(f"DNS record {host}: none points at this tunnel (already gone, or on another domain)")
for r in rows:   # only a record that points at this box's own tunnel
    call(f"{api}/{r['id']}", "DELETE")
    print(f"DNS record {host}: deleted")
PYEOF
  else
    bad "no login file: the DNS record $HOST stays (delete it by hand in Cloudflare)"
  fi
  if have cloudflared && [ -f "$CF/cert.pem" ]; then
    cloudflared tunnel cleanup "$TID" >/dev/null 2>&1
    cloudflared tunnel delete -f "$TID" && say "tunnel $TID: deleted" || bad "tunnel $TID: delete it by hand in Cloudflare (Zero Trust, Tunnels)"
  else
    bad "tunnel $TID stays (no cloudflared or no login file): delete it by hand in Cloudflare"
  fi
  rm -f "$y" "$CRED" && say "removed $y and its key file"
done
[ ! -f "$CF/cert.pem" ] || { rm -f "$CF/cert.pem" && say "removed the Cloudflare login file"; }
rmdir "$CF" 2>/dev/null && say "removed $CF (empty)"

# ------------------------------------------------------------------------------------------- 4. Claude Code
step "4. The inbox in Claude Code"
if have claude; then
  claude mcp remove --scope user agent-inbox >/dev/null 2>&1 && say "removed agent-inbox" || say "agent-inbox: not there"
else
  say "no claude CLI here: nothing to remove"
fi

# -------------------------------------------------------------------------------------------- 5. packages
# before the files: the leftover copy below is this script, and it sits in the repo
step "5. What the install added (Python stays)"
if [ "${#PKGS[@]}" -gt 0 ]; then
  if [ "$SUDO_OK" = 1 ] || { [ -t 0 ] && sudo -v; }; then
    remove_packages "${PKGS[@]}"
  else
    # a copy of this script and the list stay behind; the small file runs them, and all three go when done
    printf '%s\n' "${PKGS[@]}" > "$HOME/hayaku-remove-packages.list"
    cp "$0" "$HOME/.hayaku-remove-box.sh"
    printf '#!/usr/bin/env bash\nexec bash "$HOME/.hayaku-remove-box.sh" --packages-from "$HOME/hayaku-remove-packages.list"\n' \
      > "$HOME/hayaku-remove-packages.sh"
    bad "the packages need your sudo password and there is no terminal here. In a terminal: bash ~/hayaku-remove-packages.sh"
  fi
else
  say "no apt package recorded as added by the install"
fi
if [ "$RUSTUP" = 1 ] && have rustup; then
  rustup self uninstall -y >/dev/null 2>&1 && say "removed Rust (rustup)" || bad "rustup self uninstall"
fi

# ------------------------------------------------------------------------------------------------ 6. files
step "6. Files"
gone() { [ -e "$1" ] || return 0; rm -rf -- "$1" && say "removed $1" || bad "could not remove $1"; }
for u in hayaku hayaku-tunnel agent-dashboard-bridge; do gone "$UNITS/$u.service"; done
systemctl --user daemon-reload >/dev/null 2>&1
gone "$OPENER"
case "$BDATA" in */awesome-agent-dashboard) gone "$BDATA" ;; *) bad "the records folder $BDATA has an unexpected name: it stays" ;; esac
[ -z "$DB" ] || case "$DB" in "$BDATA"/*) ;; *) gone "$DB" ;; esac
case "$DATA" in */agent-avatar) gone "$DATA" ;; esac
gone "$HOME/.local/share/$APPID"
gone "$HOME/.cache/$APPID"
if [ "$REPO_OK" = 1 ]; then
  cd "$HOME" || exit 1
  gone "$REPO"   # this script is in it: bash keeps reading the open file
fi

step "Done"
say "box $NAME removed, $FAILS part(s) failed (said above as FAILED)"
[ "$FAILS" = 0 ]
