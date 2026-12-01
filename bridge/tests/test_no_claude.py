"""A box without Claude (plan c5cb9485 s14; the owner, 2026-12-01: "First my Linux box will not have Claude"): its sync has no
sessions, no error, and still writes the box's own record, so hayaku and the page list it."""
from agent_bridge import sync
from agent_bridge.config import Config
from agent_bridge.logs import session_files
from test_inbox import FakeStore


def test_a_box_with_no_claude_folder_syncs_and_writes_its_record(tmp_path, monkeypatch):
    monkeypatch.setattr(sync, "data_dir", lambda: tmp_path)
    logs = tmp_path / ".claude" / "projects"
    assert session_files(logs, 30) == {}
    store = FakeStore()
    cfg = Config("p", "k", "linux", logs, [("bridge", "/home/x/bridge")])
    r = sync.run(cfg, 30, store)
    assert r["sessions"] == 0 and r["machineWritten"] and store.docs["machines/linux"]["name"] == "linux"
    assert not logs.exists()
