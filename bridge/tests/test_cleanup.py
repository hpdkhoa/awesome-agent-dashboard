import os
import stat
import time

import pytest

from agent_bridge.cleanup import TempClean, refuse_root
from agent_bridge.files import Files, serve
from agent_bridge.health import Health
from test_health import post, repo_at, verify

DAY = 86400


def wait(t: TempClean):
    for _ in range(500):
        if not t.doing:
            return t.state()
        time.sleep(0.01)
    raise AssertionError("still " + t.doing)


def age(path, seconds):
    then = time.time() - seconds
    for d, dirs, files in os.walk(path):
        for n in files + dirs:
            os.utime(os.path.join(d, n), (then, then))
    os.utime(path, (then, then))


def setup(tmp_path):
    root = tmp_path / "tmp"
    (root / "old" / "sub").mkdir(parents=True)
    (root / "old" / "sub" / "a.bin").write_bytes(b"x" * 1000)
    ro = root / "old" / "ro.txt"
    ro.write_text("r")
    os.chmod(ro, stat.S_IREAD)  # a read-only file, like git objects on Windows
    (root / "new").mkdir()
    (root / "new" / "b.bin").write_bytes(b"y" * 500)
    (root / "busy").mkdir()
    (root / "busy" / "c.bin").write_bytes(b"z" * 10)
    (root / "loose.log").write_text("l" * 20)
    (root / "mixed").mkdir()
    (root / "mixed" / "old.bin").write_bytes(b"o" * 10)
    age(root / "old", 3 * DAY)
    age(root / "busy", 3 * DAY)
    age(root / "loose.log", 3 * DAY)
    age(root / "mixed", 3 * DAY)
    (root / "mixed" / "fresh.txt").write_text("f")  # one new file keeps the whole item
    data = tmp_path / "data"
    data.mkdir()
    return root, data


def test_scan_keeps_new_and_busy_items_and_clean_deletes_only_old_ones(tmp_path):
    root, data = setup(tmp_path)
    t = TempClean(data, root_fn=lambda: str(root), cwds_fn=lambda: [os.path.normcase(os.path.realpath(root / "busy"))])
    t.answer({"action": "scan", "hours": 24})
    s = wait(t)["scan"]
    keep = {x["name"]: x["keep"] for x in s["items"]}
    assert keep["old"] == "" and keep["loose.log"] == ""
    assert keep["new"].startswith("changed within") and keep["mixed"].startswith("changed within")
    assert keep["busy"] == "a running process works inside it"
    assert s["oldCount"] == 2 and s["oldBytes"] == 1001 + 20

    with pytest.raises(ValueError):
        t.answer({"action": "clean", "hours": 24, "names": ["old"]})  # no confirm tap
    t.answer({"action": "clean", "hours": 24, "confirm": True,
              "names": ["old", "loose.log", "new", "busy", "..", "nope"]})
    c = wait(t)["clean"]
    assert sorted(x["name"] for x in c["deleted"]) == ["loose.log", "old"]
    assert {x["name"] for x in c["kept"]} == {"new", "busy", "..", "nope"}
    assert sorted(os.listdir(root)) == ["busy", "mixed", "new"]
    assert "deleted old 1001" in (data / "cleanup.log").read_text()
    assert {x["name"] for x in t.state()["scan"]["items"]} == {"new", "busy", "mixed"}


def test_refusals(tmp_path):
    assert "not set" in refuse_root("")
    assert "drive root" in refuse_root(os.path.abspath(os.sep))
    assert "user folder" in refuse_root(os.path.expanduser("~"))
    t = TempClean(tmp_path, root_fn=lambda: "")
    with pytest.raises(ValueError, match="not set"):
        t.answer({"action": "scan", "hours": 24})
    t = TempClean(tmp_path, root_fn=lambda: str(tmp_path))
    with pytest.raises(ValueError, match="at least"):
        t.answer({"action": "scan", "hours": 0})


def test_cleanup_over_the_signed_port(tmp_path):
    root, data = setup(tmp_path)
    h = Health(repo_at(tmp_path, "9ced7b6aaaa"), data, "PC")
    h.cleanup.root_fn = lambda: str(root)
    h.cleanup.cwds_fn = lambda: []
    srv = serve(Files([], verify), ["https://agent.example.com"], 0, health=h)
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    try:
        assert post(base, "/cleanup", {"action": "state"}, token="stranger")[0] == 401  # owner only
        code, a = post(base, "/cleanup", {"action": "scan", "hours": 24})
        assert code == 200 and a["root"] == str(root)
        s = wait(h.cleanup)["scan"]
        assert s["count"] == 5
        assert post(base, "/cleanup", {"action": "clean", "hours": 24})[0] == 400
    finally:
        srv.shutdown()
