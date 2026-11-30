"""Which database this process uses (the owner's words, 2026-11-13: "switch firestore into local DB in the place bridge
is hosted"; pick 4a: other machines call this PC's bridge; 2026-11-29: "only the data about run, session, plan, inbox
will no need write anymore, no need backup agent work data to firestore").

- DB_HOST_URL set: another machine: the bridge that hosts the database, over its data API (RemoteStore).
- else the local file (made by `agent-bridge init-local`). Agent data is never read from or written to Firestore.
"""

from __future__ import annotations

import os
from pathlib import Path

from .auth import Session
from .localdb import LocalStore, RemoteStore

DB_FILE = "data.sqlite"


def db_path() -> Path:
    """The local database's file: in the user's own folder, not under AppData. A process the Claude desktop app starts
    (a session's inbox server, a shell) gets a private copy of AppData, so a file there is not the one the bridge sees
    (found 2026-11-13: the import made a file the task-started bridge could not see). AAD_DB_FILE overrides."""
    from .config import data_dir

    p = Path(os.environ.get("AAD_DB_FILE") or data_dir() / DB_FILE)
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def open_store(cfg):
    if getattr(cfg, "db_host_url", ""):
        return RemoteStore(cfg.db_host_url, Session(cfg))
    if db_path().is_file():
        return LocalStore(db_path())
    raise SystemExit(f"No local database at {db_path()}: run `python -m agent_bridge init-local` once.")


def is_local(store) -> bool:
    return isinstance(store, LocalStore)
