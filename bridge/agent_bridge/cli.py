"""agent-bridge signin | sync | watch | inbox | ask-hook.

sync and watch read Claude Code's logs. watch also delivers the owner's answers to closed sessions by resuming them
(deliver.py), starts and stops the runs the owner asks for on the page (runs.py), and serves the file viewer
(files.py). inbox is the MCP server each
session starts.
"""

from __future__ import annotations

import argparse
import os
import sys
import threading
import time
from pathlib import Path

from .auth import Session, sign_in
from .config import Config, data_dir
from .firestore import Firestore
from . import orders, pendingfiles
from .deliver import deliver, find_claude, settle_cancels
from .runs import Runs
from .sync import run

KEEP_CHANGES = 5000  # the change log's newest rows kept for the page's live updates
COMMAND_SECONDS = 5  # how often watch acts on the commands the listener holds and checks its runs


_LOCK = None


def one_bridge(folder) -> bool:
    """Holds watch.lock for the life of this process; False when another bridge holds it (step i10: the task
    watchdog must never start a second bridge). The lock goes with the process, so a killed bridge frees it."""
    global _LOCK
    f = open(folder / "watch.lock", "a+")
    try:
        if os.name == "nt":
            import msvcrt

            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        f.close()
        return False
    _LOCK = f
    return True


def patient(what: str, fn, sleep=time.sleep, wait: float = 60.0):
    """A Firestore call at start that is refused (429 quota exceeded, 503) waits and tries again instead of ending the
    bridge (the owner's words, 2026-11-13: "fix the start so a 429 waits and retries instead of exiting"). Any other
    refusal (403: not the owner) still ends it."""
    while True:
        try:
            return fn()
        except SystemExit as e:
            text = str(e)
            if "Firestore refused (429)" not in text and "Firestore refused (503)" not in text:
                raise
            print(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {what}: {text.splitlines()[0]} trying again in {wait:.0f} s", flush=True)
            sleep(wait)


def _packs(store):
    from .avatarpacks import Packs
    from .config import data_dir

    return Packs(store, data_dir() / "avatar-packs")


def _data_api(store):
    from .dataapi import DataApi

    return DataApi(store)


def main(argv: list[str] | None = None) -> None:
    moved = []
    if (argv if argv is not None else sys.argv[1:])[:1] == ["watch"]:
        from .config import move_old_data

        moved = move_old_data()  # before the log and the lock open in the new folder
    if sys.stdout is None:
        # Started without a console (pythonw, a scheduled task): write to a log file next to the bridge's state.
        sys.stdout = sys.stderr = open(data_dir() / "bridge.log", "a", encoding="utf-8", buffering=1)
    elif os.environ.get("INVOCATION_ID") and (argv if argv is not None else sys.argv[1:])[:1] == ["watch"]:
        # The bridge as a systemd service: its lines go to the journal and to bridge.log, the file the health panel
        # counts errors in (the owner, 2026-12-01: "Write bridge.log on linux too").
        from .servicelog import to_both

        sys.stdout, sys.stderr = to_both(data_dir() / "bridge.log", sys.stdout, sys.stderr)
    from .config import use_temp_dir

    if said := use_temp_dir():
        print(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {said}", file=sys.stderr, flush=True)
    for line in moved:
        print(f"{time.strftime('%Y-%m-%d %H:%M:%S')} data folder: {line}", flush=True)
    p = argparse.ArgumentParser(prog="agent-bridge")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("signin", help="sign in once with your Google account")
    s.add_argument("--port", type=int, default=0, help="fixed port, for an ssh tunnel from another machine")
    s.add_argument("--no-browser", action="store_true", help="print the link instead of opening a browser")
    for name in ("sync", "watch"):
        c = sub.add_parser(name, help="send sessions and spend once" if name == "sync" else "sync every --every seconds")
        c.add_argument("--days", type=float, default=30, help="only sessions touched in the last N days")
        c.add_argument("--dry-run", action="store_true", help="read and count, write nothing")
        if name == "watch":
            c.add_argument("--every", type=float, default=60)
            c.add_argument("--local", action="store_true",
                           help="local mode (start-local.ps1, start-local.sh): the page and its data on http://localhost only, signed in "
                                "with the .env account; no Google, no Firestore, no tunnel")
    sub.add_parser("local-account", help="local mode: set the account's name and password (a scrypt hash goes into .env)")
    sub.add_parser("inbox", help="the inbox MCP server (started by Claude Code, not by hand)")
    sub.add_parser("ask-hook", help="the question hook: Claude Code's question box goes to the inbox first")
    sub.add_parser("kb-hook", help="the KB hook (UserPromptSubmit): the records that match a terminal prompt go to the session")
    sub.add_parser("kb-stop", help="the KB Stop hook: a terminal reply must cite the records its prompt got, asked once")
    sub.add_parser("busy", help="what a restart would cut now (open runs, live sessions with sub agents); exit 1 when busy")
    sub.add_parser("logs-backup", help="copy Claude Code's session logs to LOGS_BACKUP once now (the bridge does it every 10 min)")
    sub.add_parser("push-setup", help="make this machine's push key once and publish its public half for the page")
    sub.add_parser("push-test", help="send a test notification to every subscribed phone")
    e = sub.add_parser("export-firestore", help="s8: the old agent data on Firestore into one file on this PC, counts compared; reads only")
    e.add_argument("--to", default="", help="the file to write (default: the data folder's exports)")
    lv = sub.add_parser("leave", help="this box leaves the dashboard: its registry entry and this bridge's sign-in go (bridge/remove-box.sh)")
    lv.add_argument("--dry-run", action="store_true", help="say the box's name and folders, change nothing")
    sub.add_parser("init-local", help="a new box: make an empty local database; the bridge then registers this box by itself")
    r = sub.add_parser("records-import", help="F1: import the owner feedback logs, the plans' lessons and CLAUDE.md into the records, once")
    r.add_argument("--log", action="append", default=[], metavar="PATH=AREA", help="an owner feedback log and its area")
    r.add_argument("--claude-md", default=str(Path.home() / ".claude" / "RULES-FULL.md"))
    a = p.parse_args(argv)
    if a.cmd == "local-account":
        import getpass

        from .localauth import set_account

        user = input("Local account name: ")
        pw = getpass.getpass("Password (at least 8 characters, not shown): ")
        if pw != getpass.getpass("The password again: "):
            raise SystemExit("The two passwords differ: nothing was written.")
        try:
            set_account(user, pw)
        except ValueError as e:
            raise SystemExit(f"Not set: {e}") from None
        print("Written to .env: LOCAL_USER and LOCAL_PASS_HASH (a one-way scrypt hash; the password is not in the file).")
        print("The login stays off until .env says LOCAL_LOGIN=on. Start local mode with start-local.ps1 or start-local.sh in the repo root.")
        return
    if getattr(a, "local", False):
        os.environ["AAD_LOCAL"] = "1"  # Config.load: no Firebase project is needed

    if a.cmd == "inbox":
        from .startlog import StartLog

        slog = StartLog(data_dir() / "inbox-start.log", os.environ.get("CLAUDE_CODE_SESSION_ID", ""))
        slog.step("python")
        from .inbox import server

        slog.step("inbox-code")
        server(slog)
        return
    if a.cmd == "ask-hook":
        from .ask import main as ask_main

        ask_main()
        return
    if a.cmd == "kb-hook":
        from .records import kb_hook

        kb_hook()
        return
    if a.cmd == "kb-stop":
        from .records import kb_stop

        kb_stop()
        return
    if a.cmd == "busy":  # restartsafe.py: every restart script waits on this (exit 0 = idle)
        import json as _json

        from .restartsafe import busy, busy_line
        from .restartsafe import ReadOnlyRows
        from .store import db_path
        try:
            machine = Config.load().machine
        except (SystemExit, Exception):  # noqa: BLE001: a box with no .env still answers
            machine = None
        b = busy(ReadOnlyRows(db_path()), data_dir(), machine)
        print(busy_line(b))
        print(_json.dumps(b))
        raise SystemExit(1 if b["busy"] else 0)
    if a.cmd == "logs-backup":
        from .logbackup import backup_root, mirror

        to = backup_root()
        if not to:
            raise SystemExit("Set LOGS_BACKUP in .env: the folder that keeps the session logs.")
        logs = Config.load().logs
        print(f"{logs} -> {to}: {mirror(logs, to)}")
        return

    if os.environ.get("ANTHROPIC_API_KEY"):
        # Terms T7: the bridge must never make Claude Code bill an API account by mistake.
        raise SystemExit("ANTHROPIC_API_KEY is set. Unset it: the bridge works only with your Claude plan sign-in.")

    cfg = Config.load()
    if a.cmd == "signin":
        where = sign_in(cfg, port=a.port, open_browser=not a.no_browser)
        Firestore(Session(cfg)).check_owner()
        print(f"Signed in as the owner. Token stored in {where}.")
        return

    if a.cmd == "leave":
        # bridge/remove-box.sh (the owner, 2026-12-09: "plug out everything when I leave"; answer "Delete the entry").
        # The bridge service is stopped first: a running bridge would register the box again within its keepalive.
        from .auth import forget_token
        from .store import db_path

        print(f"name={cfg.machine}")
        print(f"data={data_dir()}")
        print(f"db={db_path()}")
        if a.dry_run:
            return
        try:
            Firestore(Session(cfg)).delete(f"bridges/{cfg.machine}")
            print(f"entry=deleted bridges/{cfg.machine}")
        except (SystemExit, Exception) as e:  # not signed in, or no network: said, and the rest still goes
            print(f"entry=failed {str(e)[:200]}")
        print(f"signin={forget_token()}")
        return

    if a.cmd in ("push-setup", "push-test"):
        from .push import pusher, setup

        from .store import open_store

        store = open_store(cfg)
        if a.cmd == "push-setup":
            print(f"Push key ready. Public key: {setup(store)}")
        else:
            n = pusher(store, cfg.owner_email).notify("Test from the agent dashboard", "Notifications work.", "/", "test")
            print(f"Sent to {n} device(s).")
        return

    if a.cmd == "init-local":
        # plug and play (the owner's words, 2026-11-13: "plug and play another box in this dashboard")
        from .localdb import LocalStore
        from .store import db_path

        if db_path().exists():
            print(f"{db_path()} is already there: nothing to do.")
            return
        if not cfg.files_url:
            raise SystemExit("Set FILES_URL in .env first: this box's own tunnel address, so the page can reach it.")
        LocalStore(db_path())
        print(f"made {db_path()}. Start the bridge: it registers this box as {cfg.machine} at {cfg.files_url}, and the dashboard shows it.")
        return

    if a.cmd == "records-import":
        # plan bf73af63 F1 (the owner, 2026-11-18: "I pick best"): the one-time import of the md feedback logs and more
        from .records import Records, import_feedback, import_lessons
        from .store import open_store

        store = open_store(cfg)
        rec = Records(store, by="import")
        for item in a.log:
            path, _, area = item.partition("=")
            made, skipped = import_feedback(rec, Path(path), area or "general")
            print(f"{path}: {made} decisions made, {skipped} already there")
        made, skipped = import_lessons(rec, store)
        print(f"plan lessons: {made} lessons made, {skipped} already there")
        got = rec.sync_rules(Path(a.claude_md))
        print(f"CLAUDE.md: {len(got['new'])} rules made, {len(got['changed'])} new versions, {len(got['versions'])} rules in all")
        print(f"embedded: {rec.reindex()} records")
        return

    if a.cmd == "export-firestore":
        # plan 1c08f4c2 s8 (the owner's pick, 2026-11-29: "Export, then you OK a delete."): reads only
        from .oldcloud import export

        fs = Firestore(Session(cfg))
        fs.check_owner()
        to = Path(a.to) if a.to else data_dir() / "exports" / f"firestore-{time.strftime('%Y-%m-%d-%H%M%S')}.json"
        got = export(fs, to)
        print(f"{sum(got['counts'].values())} documents of {len(got['counts'])} collections in {to}")
        print(f"counts equal: {got['equal']}, {got['bytes']} bytes, sha256 {got['sha256']}")
        if not got["equal"]:
            raise SystemExit(1)
        return

    if a.cmd == "watch" and not one_bridge(data_dir()):
        # the task watchdog fires every minute; a bridge started by hand already runs: this one stops quietly
        print(f"{time.strftime('%Y-%m-%d %H:%M:%S')} another bridge is running on this PC: not starting", flush=True)
        return
    store = None
    from .store import is_local, open_store

    if not getattr(a, "dry_run", False):
        store = open_store(cfg)
        patient("owner check", store.check_owner)
        from .store import db_path

        print(f"{time.strftime('%Y-%m-%d %H:%M:%S')} database: "
              f"{'the local file ' + str(db_path()) if is_local(store) else 'the host bridge at ' + cfg.db_host_url}", flush=True)
    registry = None
    claude = find_claude(cfg.claude_bin)
    runs = gone = publisher = health = None
    if store is not None and a.cmd == "watch":
        from .push import pusher

        runs = Runs(store, cfg.machine, cfg.roots, claude, data_dir() / "runs", logs=cfg.logs,
                    push=pusher(store, cfg.owner_email))
        # runs whose turn ended while their agents still work stay in the running list (agentswork.py; the owner,
        # 2026-12-30: "A. All 3 fixes")
        from .agentswork import AgentsAtWork
        from .logbackup import backup_root as _backup_root
        from .texts import Texts as _Texts

        runs.agents_work = AgentsAtWork(store, cfg.machine, _Texts(cfg.logs, data_dir() / "runs", None, store, backup=_backup_root()),
                                        data_dir() / "runs")
        # a box that changed its name keeps its runs, plans and questions (identity.py)
        from .identity import settle

        try:
            id_lines, former = settle(store, cfg.machine, data_dir(), Firestore(Session(cfg)) if is_local(store) and not cfg.local else None)
            runs.former = set(former)
            for line in id_lines:
                print(f"{time.strftime('%Y-%m-%d %H:%M:%S')} box name: {line}", flush=True)
        except (Exception, SystemExit) as e:  # a failed move never stops the bridge
            print(f"{time.strftime('%Y-%m-%d %H:%M:%S')} box name: not settled: {e}", flush=True)
        from .budget import Budget
        from .usage import default_creds_path, shared_usage

        # step i5: a plan from a session pauses before a page that does not fit in the 5-hour window
        runs.budget = Budget(data_dir() / "budget.json", lambda: shared_usage(default_creds_path()), data_dir() / "runs" / "plans")
        # A and B (liveturn.py, runs.py _fork_turn; the owner, 2026-12-02: "Build A + B, with Beside guards"; "Commit and push A now and B after the guards"): on unless .env says off
        runs.live_input = os.environ.get("LIVE_INPUT", "on").lower() != "off"
        runs.fork_turns = os.environ.get("FORK_TURNS", "on").lower() != "off"  # B: warm fork + join back
        if is_local(store):  # plan 54825b10: project kai and the default; plans and records with no project go to kai
            try:
                from .projects import ensure as ensure_projects

                got = ensure_projects(store)
                print(f"{time.strftime('%Y-%m-%d %H:%M:%S')} projects: kai made {got['projectMade']}, "
                      f"plans moved {got['plans']}, records moved {got['records']}", flush=True)
            except Exception as e:  # noqa: BLE001: the bridge goes on; the next start tries again
                print(f"{time.strftime('%Y-%m-%d %H:%M:%S')} projects: not settled: {e}", flush=True)
        for line in patient("runs left running", runs.forget_lost):
            print(f"{time.strftime('%Y-%m-%d %H:%M:%S')} run {line}", flush=True)
        try:  # plan questions answered before snapshots existed (snapshot.py), once per start
            from .snapshot import backfill

            for line in backfill(store, cfg.machine):
                print(f"{time.strftime('%Y-%m-%d %H:%M:%S')} snapshot {line}", flush=True)
        except Exception as e:
            print(f"snapshot backfill failed: {e}", flush=True)
        def move_versions() -> None:
            """Result cards written before 2026-12-19 carry their versions inside: each to its own records, once. In a
            thread: the first move of the owner's data (634 versions, 170 cards) took minutes on a copy of it, and an
            edit meanwhile moves its own card first (inbox.py result), so nothing waits on it."""
            try:
                from .resultversions import move_all

                got = move_all(store)
                if got["cards"]:
                    print(f"{time.strftime('%Y-%m-%d %H:%M:%S')} result versions: {got['versions']} moved out of {got['cards']} cards", flush=True)
            except Exception as e:  # noqa: BLE001: the bridge goes on; the next start or the next edit moves them
                print(f"result versions not moved: {e}", flush=True)

        import threading

        threading.Thread(target=move_versions, name="result-versions", daemon=True).start()
        if cfg.files_url:
            from .files import Files, firebase_verifier, serve

            # the pages and notes a plan from a session was built from open in the viewer too
            plans = data_dir() / "runs" / "plans"
            plans.mkdir(parents=True, exist_ok=True)
            from .texts import Texts

            from .config import REPO
            from .health import Health

            health = Health(REPO, data_dir(), cfg.machine, runs, hosts=cfg.status_hosts)
            threading.Thread(target=health.diskwatch.loop, daemon=True).start()  # 20% free: alert + scan (diskwatch.py)
            # step i6: local search and the daily digest on this PC's Ollama; the index refreshes every 10 min and
            # yesterday's digest is written once, in a thread so a slow model never holds the bridge
            from .localsearch import LocalSearch

            from .logbackup import backup_root, mirror

            backup = backup_root()
            local = LocalSearch(cfg.logs, data_dir() / "search", backup=backup)

            def _local_loop():
                while True:
                    try:
                        if backup:  # before Claude Code's 30-day cleanup deletes a log (logbackup.py)
                            b = mirror(cfg.logs, backup)
                            if b["copied"] or b["failed"]:
                                print(f"{time.strftime('%Y-%m-%d %H:%M:%S')} logs backup: {b['copied']} of {b['files']} copied "
                                      f"({b['bytes'] // 1_000_000} MB), {b['failed']} failed, in {b['seconds']} s", flush=True)
                        for line in local.daily():
                            print(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {line}", flush=True)
                    except Exception as e:  # Ollama off or busy: try again next round
                        print(f"{time.strftime('%Y-%m-%d %H:%M:%S')} local search: {e}", flush=True)
                    time.sleep(600)

            threading.Thread(target=_local_loop, daemon=True).start()
            from .filelinks import attached_paths

            local_site = None
            if cfg.local:  # the .env account signs in on this machine (localauth.py); the built page comes from here too
                from .localauth import LocalAuth, LocalSite, session_key

                local_site = LocalSite(LocalAuth(session_key()), REPO / "dist", cfg.machine)
            files = Files([*cfg.roots, ("plans", str(plans))],
                          local_site.auth.verify if local_site else firebase_verifier(cfg.project_id, cfg.owner_email),
                          attached=lambda: list(attached_paths(store)))
            from .copies import copies_dir

            files.add_root(copies_dir())  # the runs' folder copies: their reports' files open on the page
            if runs is not None:  # step i4: a folder added on the page is served at once
                runs.on_roots.append(lambda roots: [files.add_root(r) for _, r in roots])
            serve(files,
                  list(cfg.site_origins), cfg.files_port, Texts(cfg.logs, data_dir() / "runs", local, store, on_pictures=files.allow_made, on_named=files.allow_named, backup=backup), health=health,
                  data=_data_api(store) if is_local(store) else None,
                  packs=_packs(store) if is_local(store) else None, sends=runs.sends if runs is not None else None,
                  local=local_site)
            store.put_many({"meta/files": {"url": cfg.files_url}})
            print(f"file viewer on 127.0.0.1:{cfg.files_port} for {cfg.files_url}", flush=True)
            if local_site is not None:
                print(f"{time.strftime('%Y-%m-%d %H:%M:%S')} local mode: open {cfg.files_url} (local login {local_site.auth.state()}; "
                      f"page {'built' if (REPO / 'dist' / 'index.html').is_file() else 'NOT built: run npm run build'})", flush=True)
        from .status import Publisher, Status, serve as serve_status

        status = Status(store, cfg.machine, cfg.status_hosts, runs)
        serve_status(status, cfg.status_port)
        publisher = Publisher(store, cfg.machine)
        print(f"avatar status on 127.0.0.1:{cfg.status_port}/status", flush=True)
        if is_local(store):  # s123 (plan b903c5db): a game's Claude calls, inside a session the owner opens on the page
            from .playcalls import Play, serve as serve_play

            serve_play(Play(store, cfg.claude_bin), cfg.play_port)
            print(f"play sessions on 127.0.0.1:{cfg.play_port}", flush=True)
        feed = gone = None
        # the local database (or its host) answers the feeds. Firestore holds the bridge list and the claims only
        from .listen import STATUSES, LocalAccountFeeds
        from .localdb import LocalDeletedFeed, command_feed, doc_feed

        feed, gone = command_feed(store, STATUSES), LocalDeletedFeed(store)
        status.feeds = LocalAccountFeeds(store)
        if runs is not None:
            runs.prefs_feed = doc_feed(store, "meta/runs")
        if runs is not None:  # s9: this box's address, and the database it works on
            runs.sends.url, runs.sends.db = cfg.files_url, cfg.db_host_url or cfg.files_url
        if (is_local(store) or cfg.db_host_url) and not cfg.local:  # local mode: no control plane, this box alone
            from .registry import Registry

            control = Firestore(Session(cfg))
            if runs is not None:  # F8: claims on the control plane every box shares
                from .claims import Claims
                runs.claims = Claims(control, store, cfg.machine, former=runs.former)
            registry = Registry(control, cfg.machine, cfg.files_url, "local" if is_local(store) else "host", host=cfg.db_host_url)
    stamp = lambda: time.strftime("%Y-%m-%d %H:%M:%S")
    next_sync = 0.0
    next_minute = 0.0
    next_archive = 0.0
    wake = None
    if a.cmd == "watch" and runs is not None and store is not None and is_local(store):
        from .calm import Calm
        from .wake import Wake

        wake = Wake(store, runs.wants)  # a new command ends the wait between two rounds (wake.py)
        runs.calm = Calm()  # the retry after a lost inbox server waits for a calm box (calm.py)
    stats_state: dict = {}
    while True:
        try:
            if time.time() >= next_sync:
                next_sync = time.time() + getattr(a, "every", 0)  # sync has no --every: it runs once
                r = run(cfg, a.days, store, dry_run=a.dry_run, deleted=gone.paths if gone is not None else lambda: None)
                print(
                    f"{stamp()} sessions {r['sessions']}, tokens {r['tokens']:,}, "
                    f"list-price estimate ${r['costUsd']:,}, documents {'to write' if a.dry_run else 'written'} "
                    f"{r['toWrite'] if a.dry_run else r['written']}",
                    flush=True,
                )
                if health is not None:
                    health.synced()
                if store is not None and a.cmd == "watch":
                    # p10: this bridge's state into machines/<this machine>, on a change or every 5 min; at once when
                    # the sync above replaced that record (which drops the published fields)
                    publisher.publish(status.publish_state(), force=r.get("machineWritten", False))
                if store is not None:
                    inbox = status.feeds.inbox.current() if a.cmd == "watch" and status.feeds is not None else None
                    for line in deliver(store, cfg.machine, claude, inbox):
                        print(f"{stamp()} inbox {line}", flush=True)
                    # an item that no longer waits loses its file in the project folder (pendingfiles.py)
                    for line in pendingfiles.sweep(data_dir() / "pending", inbox or [], lambda i: store.get(f"inbox/{i}")):
                        print(f"{stamp()} inbox {line}", flush=True)
            if a.cmd == "watch" and status.feeds is not None:
                for line in settle_cancels(store, cfg.machine, status.feeds.inbox.current() or []):
                    print(f"{stamp()} inbox {line}", flush=True)
            if runs is not None:
                for line in runs.step(feed.current() if feed is not None else None):
                    print(f"{stamp()} run {line}", flush=True)
                if runs.agents_work is not None:
                    for line in runs.agents_work.step():
                        print(f"{stamp()} agents {line}", flush=True)
                if store is not None and is_local(store):  # the Projects page: sessions, runs and cost per project
                    from .projects import publish_stats

                    publish_stats(store, stats_state)
            if registry is not None and time.time() >= next_minute:
                next_minute = time.time() + 60
                try:  # this box in the registry: on start, then every 15 minutes
                    line = registry.step()
                    if line:
                        print(f"{stamp()} {line}", flush=True)
                except (Exception, SystemExit) as e:
                    print(f"{stamp()} registry waits: {str(e).splitlines()[0][:120]}", flush=True)
                if is_local(store):
                    store.trim_changes(store.seq() - KEEP_CHANGES)  # the page's live updates never look further back
                    if time.time() >= next_archive:  # the owner, 2026-12-09: "Move to a monthly file after 90 days"
                        next_archive = time.time() + 24 * 3600
                        moved = orders.archive(store, data_dir() / "orders")
                        if moved:
                            print(f"{stamp()} orders: {moved} older than {orders.KEEP_DAYS} days moved to their monthly file", flush=True)
            if publisher is not None:
                # p11: every 5 s turn; writes only when a value changed (an avatar sees it within ~5 s), else nothing
                publisher.publish(status.publish_state())
        except (Exception, SystemExit) as e:
            if a.cmd == "sync":
                raise
            # watch keeps going through a network drop or a refused write, and tries again next round
            print(f"{stamp()} failed, retrying: {e}", flush=True)
        if a.cmd == "sync":
            return
        if wake is not None:
            wake.wait(COMMAND_SECONDS)
        else:
            time.sleep(COMMAND_SECONDS)
