"""Plan 1c08f4c2 s8 (the owner, 2026-11-29): "only the data about run, session, plan, inbox will no need write anymore, no
need backup agent work data to firestore"; "firestore holds claim"; "Export, then you OK a delete."."""
import json
import re
from pathlib import Path

import pytest

import agent_bridge
from agent_bridge import firestore as fsm
from agent_bridge import oldcloud
from agent_bridge.claims import Claims
from agent_bridge.config import Config
from agent_bridge.localdb import LocalStore
from agent_bridge.registry import Registry
from agent_bridge.status import Publisher
from agent_bridge.store import is_local, open_store

SRC = Path(agent_bridge.__file__).parent


class Net:
    """Stands in for the network under every Firestore client: keeps the documents each call wrote."""

    def __init__(self, monkeypatch):
        self.calls: list[tuple[str, str, str]] = []
        monkeypatch.setattr(fsm.Firestore, "_send", self.send)

    def send(self, url, method, data, headers):
        self.calls.append((method, url, (data or b"").decode()))
        return 200, b"{}"

    def touched(self) -> set[str]:
        out = set()
        for _, url, body in self.calls:
            out |= set(re.findall(r"/documents/([A-Za-z]+)", url + " " + body))
            out |= set(re.findall(r'"collectionId": ?"(\w+)"', body))
        return out


class Sess:
    cfg = type("C", (), {"project_id": "p"})

    def token(self):
        return "t"


def cfg(tmp_path, **f):
    return Config("p", "k", "PC", tmp_path, [], **f)


def test_agent_data_makes_no_firestore_call_and_claims_and_the_bridge_list_do(tmp_path, monkeypatch):
    net = Net(monkeypatch)
    monkeypatch.setenv("AAD_DB_FILE", str(tmp_path / "data.sqlite"))
    LocalStore(tmp_path / "data.sqlite")
    store = open_store(cfg(tmp_path))
    assert is_local(store)
    for path in ("commands/c", "sessions/s", "plans/p", "planVersions/p_v1", "inbox/i", "usage/2026-11-30", "records/dec:1"):
        store.put_many({path: {"id": path}})
        store.update(path, {"x": 1})
    store.put_many({"machines/PC": {"name": "PC"}})
    assert Publisher(store, "PC").publish({"status": "done"}, force=True)
    store.delete("commands/c")
    store.trim_changes(store.seq() - 5000)
    assert net.calls == []  # 0 Firestore calls for agent data
    control = fsm.Firestore(Sess())
    Registry(control, "PC", "https://x", "local").step(force=True)
    Claims(control, store, "PC").take("step", "sid", plan_id="p", step_id="s1")
    assert net.calls and net.touched() <= {"bridges", "claims"}


def test_the_change_log_is_still_trimmed(tmp_path):
    s = LocalStore(tmp_path / "data.sqlite")
    for i in range(20):
        s.put_many({f"commands/{i}": {"id": str(i)}})
    s.trim_changes(s.seq() - 5)
    assert len(s.changes(0)[1]) == 5 and s.seq() == 20


def test_no_local_database_says_what_to_do_and_db_firestore_is_gone(tmp_path, monkeypatch):
    monkeypatch.setenv("AAD_DB_FILE", str(tmp_path / "none.sqlite"))
    with pytest.raises(SystemExit, match="init-local"):
        open_store(cfg(tmp_path))
    LocalStore(tmp_path / "none.sqlite")
    env = tmp_path / ".env"
    env.write_text("FIREBASE_PROJECT_ID=p\nVITE_FIREBASE_API_KEY=k\nDB=firestore\n")
    assert is_local(open_store(Config.load(env)))


def test_only_these_files_open_a_firestore_client():
    makes = {p.name for p in SRC.glob("*.py") if re.search(r"(?<!class )\bFirestore\(Session", p.read_text(encoding="utf-8"))}
    assert makes == {"cli.py", "inboxserver.py"}  # the inbox server moved out of inbox.py (2026-12-05)
    cli = (SRC / "cli.py").read_text(encoding="utf-8")
    assert cli.count("Firestore(Session") == 4  # sign-in check, box names in the bridge list, export, claims + bridge list
    assert (SRC / "inboxserver.py").read_text(encoding="utf-8").count("Firestore(Session") == 1  # the claim tool
    for p in SRC.glob("*.py"):
        assert "google.cloud" not in p.read_text(encoding="utf-8"), p.name
    assert not (SRC / "mirror.py").exists()


class Cloud:
    """A Firestore with documents, for the export: runQuery by pages and its own count."""

    base, root = "b", "r"

    def __init__(self, docs, lie=0):
        self.docs, self.lie, self.seen = docs, lie, []

    def _call(self, url, body=None, method=None):
        self.seen.append((url, method))
        if url.endswith(":runAggregationQuery"):
            c = body["structuredAggregationQuery"]["structuredQuery"]["from"][0]["collectionId"]
            n = sum(1 for p in self.docs if p.startswith(c + "/")) + self.lie
            return [{"result": {"aggregateFields": {"n": {"integerValue": str(n)}}}}]
        q = body["structuredQuery"]
        c = q["from"][0]["collectionId"]
        names = sorted(f"x/documents/{p}" for p in self.docs if p.startswith(c + "/"))
        if "startAt" in q:
            names = [n for n in names if n > q["startAt"]["values"][0]["referenceValue"]]
        return [{"document": {"name": n, "fields": {"v": fsm.to_value(self.docs[n.split("/documents/")[1]])}}}
                for n in names[:q["limit"]]] or [{"readTime": "x"}]


def test_export_keeps_every_document_compares_counts_and_leaves_the_owner_record(tmp_path):
    docs = {f"plans/{i:04}": i for i in range(650)} | {"meta/owner": 1, "meta/runs": 2, "bridges/PC": 3, "claims/a": 4}
    cloud = Cloud(docs)
    to = tmp_path / "x" / "out.json"
    got = oldcloud.export(cloud, to, ["plans", "meta"], say=lambda *_: None)
    assert got["equal"] and got["counts"] == {"plans": 650, "meta": 1} and got["kept"]["meta"] == ["owner"]
    back = json.loads(to.read_text(encoding="utf-8"))["collections"]
    assert back["plans"]["0649"] == {"v": 649} and "owner" not in back["meta"]
    assert all(m is None for _, m in cloud.seen) and all(u.endswith(("Query",)) for u, _ in cloud.seen)  # reads only
    with pytest.raises(SystemExit):
        oldcloud.export(cloud, to, ["plans"], say=lambda *_: None)  # never replaces an export
    assert not oldcloud.export(Cloud(docs, lie=1), tmp_path / "b.json", ["plans"], say=lambda *_: None)["equal"]


def test_what_stays_is_never_exported(tmp_path):
    assert not set(oldcloud.COLLECTIONS) & oldcloud.STAYS
    for c in ("moneyEntries", "bridges", "claims"):
        with pytest.raises(ValueError):
            oldcloud.export(Cloud({}), tmp_path / f"{c}.json", [c], say=lambda *_: None)
