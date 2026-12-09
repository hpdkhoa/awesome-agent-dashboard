"""The file viewer: the page shows a file from this machine, sent straight from here, never stored (the owner's idea,
2026-11-01: "how about open connection without store the file? just move binary to render it on the page using my
local instance?", then "do 1": through a Cloudflare Tunnel).

A small HTTP server on 127.0.0.1 only. The owner's Cloudflare Tunnel routes FILES_URL to it; the bridge never changes
the tunnel. Two calls:

- POST /ticket with the owner's Firebase ID token and {path, cwd}: checks the token (Google's signature, this project,
  the owner's verified Google email, the same lock as the Firestore rules), resolves the path inside a WORK_ROOTS
  folder, and returns a ticket URL that works for 10 minutes.
- GET /t/<ticket>/<path in that root>: the file's bytes. The ticket covers the file's root, so an html page also loads
  its own images and css. Nothing outside WORK_ROOTS is ever served, with one case (the owner's pick, 2026-11-16,
  "Phục vụ đúng ảnh đã đính kèm"; widened 2026-11-17: "the image ... is coorect but the files is not, I check a md file
  still not show"): a file outside WORK_ROOTS whose exact path a report attached (a step's evidence set or a result's
  files), any kind but a secret, is served alone, on a ticket for that one file; its folder and siblings stay closed.
  The same one-file ticket serves a picture a run made (allow_made) and a text file a run named (allow_named).
- POST /usage with the owner's token and {what: "claude" | "firestore"}: the Claude plan windows or the bridge's
  Firestore counts for today (usage.py), never stored (the owner's pick, 2026-11-09: "Both ... two separated button
  for claude and firestore").
- POST /text with the owner's token and {session, turn} or {run}: the whole text of a session's turn or of a run's
  result, read from this PC (texts.py), never stored (the owner's choice, 2026-11-08: "do option 3, the dashboard
  only load the file stored on the PC").

Every answer carries no-store, no-referrer and a sandbox CSP (an html page runs with no origin of its own, so it can
never reach the dashboard or the sign-in).
"""

from __future__ import annotations

import json
import mimetypes
import os
import secrets
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit

TICKET_SECONDS = 600
JWK_URL = "https://www.googleapis.com/service_accounts/v1/jwk/securetoken%40system.gserviceaccount.com"
CHUNK = 64 * 1024
SANDBOX = "sandbox allow-scripts allow-forms allow-popups allow-modals allow-downloads"

KINDS = {
    "image": {".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".bmp", ".avif"},
    "html": {".html", ".htm"},
    "pdf": {".pdf"},
    "md": {".md", ".markdown"},
    "video": {".mp4", ".webm", ".mov"},
    "text": {".txt", ".log", ".json", ".jsonl", ".csv", ".tsv", ".py", ".ts", ".tsx", ".js", ".mjs", ".go", ".rs", ".c",
             ".h", ".cpp", ".cu", ".css", ".yml", ".yaml", ".toml", ".ini", ".sh", ".ps1", ".sql", ".xml"},
}


# never served, even inside WORK_ROOTS: env files, keys, credentials
SECRET_NAMES = (".env", "id_rsa", "id_ed25519", "credentials", ".npmrc", ".netrc", ".pypirc")
LIST_MAX = 500  # entries one folder listing sends (s5 file picker)
SECRET_EXTS = {".pem", ".key", ".p12", ".pfx", ".keystore", ".jks"}


def secret(name: str) -> bool:
    n = os.path.basename(name).lower()
    return n.startswith(SECRET_NAMES) or os.path.splitext(n)[1] in SECRET_EXTS


# a text file a run named outside WORK_ROOTS is never served under a name like these (allow_named)
KEY_WORDS = ("token", "secret", "credential", "service-account", "service_account")
KEY_NAMES = (".claude.json",)
TEXT_EXTS = tuple(sorted(KINDS["text"] | KINDS["md"]))


def key_like(name: str) -> bool:
    n = os.path.basename(name).lower()
    return secret(n) or n.startswith(KEY_NAMES) or any(w in n for w in KEY_WORDS)


def kind_of(name: str) -> str:
    ext = os.path.splitext(name)[1].lower()
    return next((k for k, exts in KINDS.items() if ext in exts), "file")


def clean(path: str) -> str:
    """A path as a session wrote it: `code`, file:///, a #anchor or a :line suffix, url-encoded spaces."""
    p = path.strip().strip("`'\"<>")
    if p.lower().startswith("file:"):
        p = urlsplit(p).path
        if len(p) > 2 and p[0] == "/" and p[2] == ":":
            p = p[1:]
    p = unquote(p.split("#", 1)[0].split("?", 1)[0])
    head, sep, tail = p.rpartition(":")
    if sep and tail.isdigit() and len(head) > 2:  # web/a.html:42, but not K:
        p = head
    return p


def _norm(p: str) -> str:
    return os.path.normcase(os.path.realpath(p))


def inside(path: str, root: str) -> bool:
    p, r = _norm(path), _norm(root)
    return p == r or p.startswith(r.rstrip(os.sep) + os.sep)


def firebase_verifier(project_id: str, owner_email: str):
    """Checks a Firebase ID token like the Firestore rules do: signed by Google for this project, the owner's verified
    email, signed in with Google."""
    import jwt

    jwks = jwt.PyJWKClient(JWK_URL, cache_keys=True, lifespan=3600)

    def verify(token: str) -> None:
        key = jwks.get_signing_key_from_jwt(token).key
        c = jwt.decode(token, key, algorithms=["RS256"], audience=project_id,
                       issuer=f"https://securetoken.google.com/{project_id}", leeway=30)
        if not (owner_email and c.get("email") == owner_email and c.get("email_verified") is True
                and (c.get("firebase") or {}).get("sign_in_provider") == "google.com"):
            raise PermissionError("not the owner")

    return verify


ATTACHED_REFRESH = 5.0  # seconds between two reads of the attached list, at most


class Files:
    def __init__(self, roots: list[tuple[str, str]], verify, clock=time.time, attached=None):
        self.roots = [r for _, r in roots if r]
        self.verify, self.clock = verify, clock
        self.attached = attached  # () -> the paths reports attached (evidence pictures, result files)
        self._att: set[str] = set()
        self._att_at = float("-inf")
        # the exact pictures a run made (allow_made) and the text files a run named (allow_named), as the bridge listed them
        self.made: set[str] = set()
        self.tickets: dict[str, tuple[str, float]] = {}  # ticket -> (root, expiry)
        self.lock = threading.Lock()

    def add_root(self, root: str) -> None:
        """A work folder added on the page (step i4) is served at once, with no restart."""
        if root and root not in self.roots:
            self.roots.append(root)

    def allow_made(self, paths) -> None:
        """The pictures a run made are served by their exact path, as an attached file is (the owner, 2026-12-08, asked
        "Should it also serve the exact pictures a run made?": "serve for pictures too"). Only the bridge's own
        listing (texts.py pictures_of) reaches here, never a path the page sends; pictures only, secret names never."""
        from .texts import PIC_EXTS

        with self.lock:
            self.made.update(_norm(p) for p in paths if os.path.isabs(p) and p.lower().endswith(PIC_EXTS) and not secret(p))

    def allow_named(self, paths) -> None:
        """The text files a run or a session named in a text the bridge itself sent to the page are served by their
        exact path, old or new, each alone (the owner, 2026-12-09, question "Which json files outside the work folders
        should the file viewer open?": "Json a run named", note "all text files included"). Only the bridge's own
        reading of its own text reaches here (texts.py Texts._name), never a path the page sends; text kinds only; a
        secret name or a name like a key (key_like) never."""
        with self.lock:
            self.made.update(_norm(p) for p in paths
                             if os.path.isabs(p) and p.lower().endswith(TEXT_EXTS) and not key_like(p))

    def is_attached(self, full: str) -> bool:
        """The exact file a report attached (the owner's pick "Phục vụ đúng ảnh đã đính kèm", widened to every file kind
        on 2026-11-17). The list is read
        again on a miss, at most every ATTACHED_REFRESH seconds, so a report just sent is found."""
        if secret(full) or (self.attached is None and not self.made):
            return False
        key = _norm(full)
        if key in self.made:
            return True
        if key not in self._att and self.clock() - self._att_at >= ATTACHED_REFRESH:
            att = set()
            try:
                for p in self.attached() or []:
                    p = clean(str(p or ""))
                    if p and os.path.isabs(p):
                        att.add(_norm(p))
            except Exception:  # the store is busy: keep the last list
                att = self._att
            with self.lock:
                self._att, self._att_at = att, self.clock()
        return key in self._att

    def resolve(self, path: str, cwd: str) -> tuple[str, str]:
        """(root, the file's path inside it, with /). Raises ValueError with the reason. An attached picture outside
        WORK_ROOTS comes back as (the file itself, its name): its ticket covers that one file."""
        p = clean(path)
        if not p:
            raise ValueError("no path")
        full = p if os.path.isabs(p) else os.path.join(cwd or "", p)
        if not os.path.isabs(full):
            raise ValueError("a relative path with no folder")
        root = next((r for r in self.roots if inside(full, r)), None)
        real = os.path.realpath(full)
        if root is None:
            if os.path.isfile(real) and not secret(real) and self.is_attached(real):
                return real, os.path.basename(real)
            raise ValueError("outside WORK_ROOTS")
        if not os.path.isfile(real):
            raise ValueError("no such file")
        if secret(real):
            raise ValueError("a secret file is never sent")
        return root, os.path.relpath(real, os.path.realpath(root)).replace(os.sep, "/")

    def listing(self, token: str, folder: str) -> dict:
        """s5 (plan 1c08f4c2) the local run's file picker: one folder's entries, folders first. No folder: the WORK_ROOTS
        themselves. A folder outside WORK_ROOTS is refused; secret files are never listed; at most LIST_MAX entries."""
        self.verify(token)
        if not folder.strip():
            return {"folder": "", "parent": None, "entries": [{"name": r, "path": r, "dir": True} for r in self.roots]}
        full = os.path.realpath(clean(folder))
        root = next((r for r in self.roots if inside(full, r)), None)
        if root is None:
            raise ValueError("outside WORK_ROOTS")
        if not os.path.isdir(full):
            raise ValueError("no such folder")
        out = []
        with os.scandir(full) as it:
            for e in it:
                try:
                    d = e.is_dir()
                    if not d and secret(e.name):
                        continue
                    out.append({"name": e.name, "path": os.path.join(full, e.name), "dir": d,
                                **({} if d else {"size": e.stat().st_size, "kind": kind_of(e.name)})})
                except OSError:
                    continue
        out.sort(key=lambda x: (not x["dir"], x["name"].lower()))
        top = _norm(full) == _norm(root)
        return {"folder": full, "parent": "" if top else os.path.dirname(full), "entries": out[:LIST_MAX],
                "more": max(0, len(out) - LIST_MAX)}

    def ticket(self, token: str, path: str, cwd: str) -> dict:
        self.verify(token)
        root, rel = self.resolve(path, cwd)
        t = secrets.token_urlsafe(24)
        now = self.clock()
        with self.lock:
            self.tickets = {k: v for k, v in self.tickets.items() if v[1] > now}
            self.tickets[t] = (root, now + TICKET_SECONDS)
        full = root if os.path.isfile(root) else os.path.join(os.path.realpath(root), rel)
        return {"url": f"/t/{t}/{quote(rel)}", "name": os.path.basename(rel), "path": rel,
                "kind": kind_of(rel), "size": os.path.getsize(full), "dir": os.path.dirname(full)}

    def open(self, ticket: str, rel: str) -> str | None:
        """The file a ticket URL points to, or None (unknown or old ticket, outside its root, not a file)."""
        with self.lock:
            root, exp = self.tickets.get(ticket, ("", 0.0))
        if not root or exp <= self.clock():
            return None
        if os.path.isfile(root):  # a one-file ticket (an attached picture outside WORK_ROOTS): that file only
            return root if unquote(rel) == os.path.basename(root) and not secret(root) else None
        full = os.path.join(os.path.realpath(root), unquote(rel))
        return full if inside(full, root) and os.path.isfile(full) and not secret(full) else None


def handler(files: Files, origins: list[str], texts=None, usage=None, health=None, data=None, packs=None, sends=None):
    class H(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *a):  # the bridge log stays quiet: no paths, no tickets
            pass

        def _head(self, status: int, ctype: str, length: int, extra: dict | None = None) -> None:
            self.send_response(status)
            origin = self.headers.get("Origin", "")
            if origin in origins:
                self.send_header("Access-Control-Allow-Origin", origin)
                self.send_header("Vary", "Origin")
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(length))
            self.send_header("Cache-Control", "private, no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Content-Type-Options", "nosniff")
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()

        def _json(self, status: int, body: dict) -> None:
            data = json.dumps(body).encode()
            self._head(status, "application/json", len(data))
            self.wfile.write(data)

        def do_OPTIONS(self):
            self._head(204, "text/plain", 0, {"Access-Control-Allow-Methods": "POST, GET",
                                              "Access-Control-Allow-Headers": "Authorization, Content-Type",
                                              "Access-Control-Max-Age": "600"})

        def do_POST(self):
            if self.path == "/data" and data is not None:
                # the data API (dataapi.py): the local database, for the owner's page and the owner's other machines
                auth = self.headers.get("Authorization", "")
                try:
                    body = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 4 * 1024 * 1024)) or b"{}")
                    if not auth.startswith("Bearer "):
                        raise PermissionError("no sign-in")
                    files.verify(auth[7:])
                except Exception:
                    return self._json(401, {"error": "sign in again"})
                try:
                    return self._json(200, data.answer(body))
                except ValueError as e:
                    return self._json(400, {"error": str(e)})
                except Exception as e:
                    return self._json(500, {"error": f"the database refused: {type(e).__name__}"})
            if self.path == "/packs" and packs is not None:
                # hayaku avatar packs (avatarpacks.py): a .hayaku file is up to 80 MB, so this route reads more
                from .avatarpacks import MAX_BODY
                auth = self.headers.get("Authorization", "")
                size = int(self.headers.get("Content-Length") or 0)
                if size > MAX_BODY:
                    self.close_connection = True   # the body is not read
                    return self._json(413, {"error": "the pack is over 80 MB"})
                try:
                    body = json.loads(self.rfile.read(size) or b"{}")
                    if not auth.startswith("Bearer "):
                        raise PermissionError("no sign-in")
                    files.verify(auth[7:])
                except Exception:
                    return self._json(401, {"error": "sign in again"})
                try:
                    return self._json(200, packs.answer(body))
                except ValueError as e:
                    return self._json(400, {"error": str(e)})
                except Exception as e:
                    return self._json(500, {"error": f"the pack store refused: {type(e).__name__}"})
            if self.path not in ("/ticket", "/list", *(("/send",) if sends is not None else ()), "/text", "/usage", "/health", "/restart", "/host", "/cleanup") or (self.path == "/text" and texts is None) or (self.path == "/usage" and usage is None) or (self.path in ("/health", "/restart", "/host", "/cleanup") and health is None):
                size = int(self.headers.get("Content-Length") or 0)
                self.rfile.read(min(size, 4 * 1024 * 1024))  # an unread body is taken as the next request on this connection
                self.close_connection = self.close_connection or size > 4 * 1024 * 1024
                return self._json(404, {"error": "not found"})
            auth = self.headers.get("Authorization", "")
            try:
                body = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 8192)) or b"{}")
                if not auth.startswith("Bearer "):
                    raise PermissionError("no sign-in")
                if self.path == "/text":
                    files.verify(auth[7:])
                    return self._json(200, texts.answer(body))
                if self.path == "/usage":
                    files.verify(auth[7:])
                    return self._json(200, usage.answer(body))
                if self.path in ("/health", "/restart", "/host", "/cleanup"):  # step i10: the health panel; the sign-in is the owner's
                    files.verify(auth[7:])
                    if self.path == "/cleanup":  # the Temp clean-up section (cleanup.py)
                        return self._json(200, health.cleanup.answer(body, "the owner"))
                    if self.path == "/host":  # a STATUS_HOSTS box: look or sleep (hostbox.py)
                        return self._json(200, health.hostboxes.answer(body, "the owner"))
                    if self.path == "/health":
                        return self._json(200, health.answer(body))
                    return self._json(200, health.restart(body, "the owner"))
                if self.path == "/send":  # a run's copy to another box (sends.py, plan 765e20f1 s9)
                    files.verify(auth[7:])
                    return self._json(200, sends.answer(body))
                if self.path == "/list":  # s5: the local run's file picker
                    return self._json(200, files.listing(auth[7:], str(body.get("folder", ""))))
                self._json(200, files.ticket(auth[7:], str(body.get("path", "")), str(body.get("cwd", ""))))
            except ValueError as e:
                self._json(404 if str(e).startswith("no ") else 400, {"error": str(e)})
            except Exception:  # a bad, old or foreign token
                self._json(401, {"error": "sign in again"})

        def _copy(self, ticket: str, what: str) -> None:
            """A run's copy for the box its ticket is for (sends.py): its list, then every file in one stream."""
            box = self.headers.get("X-Box", "")
            if what == "list":
                got = sends.listed(ticket, box)
                return self._json(200, got) if got is not None else self._json(404, {"error": "not found or expired"})
            if what == "end" and sends.end(ticket, box):
                return self._json(200, {"ok": True})
            got = sends.data(ticket, box) if what == "data" else None
            if got is None:
                return self._json(404, {"error": "not found or expired"})
            from .copies import lp
            root, rows, total = got
            try:
                self.close_connection = True
                self._head(200, "application/octet-stream", total)
                for row in rows:
                    left = row["size"]
                    with open(lp(os.path.join(root, row["rel"])), "rb") as f:
                        while left and (chunk := f.read(min(CHUNK, left))):
                            self.wfile.write(chunk)
                            left -= len(chunk)
                    if left:
                        return  # the file got shorter: the stream ends early and the send fails
            except OSError:
                return  # the other box went away, or a file did
            finally:
                sends.drop(ticket)

        def do_GET(self):
            path, _, query = self.path.partition("?")
            parts = path.split("/", 3)  # "", "t", ticket, rel
            if sends is not None and len(parts) == 4 and parts[1] == "copy":
                return self._copy(parts[2], parts[3])
            full = files.open(parts[2], parts[3]) if len(parts) == 4 and parts[1] == "t" else None
            if full is None:
                return self._json(404, {"error": "not found or expired"})
            ctype = mimetypes.guess_type(full)[0] or "application/octet-stream"
            if ctype.startswith("text/") or ctype in ("application/json", "image/svg+xml"):
                ctype += "; charset=utf-8"
            # a PDF opens in the browser's own viewer, which a sandbox CSP blocks
            extra = {} if ctype == "application/pdf" else {"Content-Security-Policy": SANDBOX}
            if "download=1" in query.split("&"):  # the Download button (the owner's words, 2026-11-08: "replace the new
                # tab button when see the file by download button"); a cross-site link's download attribute is ignored
                name = os.path.basename(full)
                ascii_name = name.encode("ascii", "replace").decode().replace('"', "_").replace("?", "_")
                extra["Content-Disposition"] = f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(name)}"
            size = os.path.getsize(full)
            self._head(200, ctype, size, extra)
            with open(full, "rb") as f:
                while chunk := f.read(CHUNK):
                    self.wfile.write(chunk)

    return H


class Server(ThreadingHTTPServer):
    request_queue_size = 128  # the page asks for every list at once when a bridge comes back; 5 (the default) refused some


def serve(files: Files, origins: list[str], port: int, texts=None, usage=None, health=None, data=None, packs=None,
          sends=None) -> ThreadingHTTPServer:
    """Starts the server on 127.0.0.1:port in a daemon thread. texts: a texts.Texts, for POST /text. usage: a
    usage.UsageCheck for POST /usage; the bridge's default one when texts is given and usage is not."""
    if usage is None and texts is not None:
        from . import firestore as fs
        from .config import data_dir
        from .usage import Counter, UsageCheck, default_creds_path

        if fs.counter is None:
            fs.set_counter(Counter(data_dir() / "firestore-usage.json"))
        usage = UsageCheck(fs.counter, default_creds_path())
    srv = Server(("127.0.0.1", port), handler(files, origins, texts, usage, health, data, packs, sends))
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv
