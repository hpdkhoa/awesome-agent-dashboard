import os
import stat
import subprocess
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
    part = {x["name"]: x["partial"] for x in s["items"]}  # the walk stops at a recent change: size is a floor
    assert part["new"] and part["mixed"] and not part["old"] and not part["busy"]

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


def git(cwd, *args):
    r = subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "init.defaultBranch=main", *args],
                       cwd=cwd, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return r.stdout


def git_setup(tmp_path):
    """A main repo outside the temp folder, and in the temp folder: clean worktree, dirty worktree, one nested 2 levels
    down, a full clone with an unpushed commit, a folder of scripts, a junk folder."""
    main = tmp_path / "main"
    main.mkdir()
    git(main, "init")
    (main / "a.txt").write_text("a")
    git(main, "add", "a.txt")
    git(main, "commit", "-m", "a")
    root = tmp_path / "tmp"
    root.mkdir()
    git(main, "worktree", "add", str(root / "wt-clean"), "-b", "clean")
    git(main, "worktree", "add", str(root / "wt-dirty"), "-b", "round18")
    (root / "wt-dirty" / "new.py").write_text("print(1)")  # untracked, not ignored
    (root / "deep" / "level1").mkdir(parents=True)
    git(main, "worktree", "add", str(root / "deep" / "level1" / "wt18"), "-b", "deep")
    (root / "deep" / "level1" / "wt18" / "a.txt").write_text("changed")
    git(tmp_path, "clone", "-q", str(main), str(root / "clone"))
    (root / "clone" / "b.txt").write_text("b")
    git(root / "clone", "add", "b.txt")
    git(root / "clone", "commit", "-m", "b")  # on no remote
    (root / "specs").mkdir()
    for n in ("run.sh", "mk.py", "HANDOFF.md", "spec_gun.json", "tool.ps1", "notes.md"):
        (root / "specs" / n).write_text("x")
    (root / "junk" / "node_modules" / "m").mkdir(parents=True)
    for i in range(10):
        (root / "junk" / "node_modules" / "m" / f"i{i}.js").write_text("x")
    (root / "junk" / "frame.png").write_bytes(b"p" * 100)
    for n in os.listdir(root):
        age(root / n, 3 * DAY)
    data = tmp_path / "data"
    data.mkdir()
    return main, root, data


def test_git_work_is_kept_scripts_warn_and_worktrees_are_pruned(tmp_path):
    main, root, data = git_setup(tmp_path)
    t = TempClean(data, root_fn=lambda: str(root), cwds_fn=lambda: [])
    t.answer({"action": "scan", "hours": 24})
    s = wait(t)["scan"]
    by = {x["name"]: x for x in s["items"]}
    assert by["wt-clean"]["keep"] == "" and by["wt-clean"]["warn"] == ""
    assert by["wt-dirty"]["keep"] == "git worktree wt-dirty (branch round18): 1 uncommitted files"
    assert by["deep"]["keep"] == "git worktree deep/level1/wt18 (branch deep): 1 uncommitted files"
    assert by["clone"]["keep"] == "git clone clone (branch main): 1 commits on no remote"
    assert by["specs"]["keep"] == "" and by["specs"]["warn"].startswith("6 scripts and notes in no git (")
    assert by["junk"]["keep"] == "" and by["junk"]["warn"] == ""
    assert s["oldCount"] == 2 and s["warnCount"] == 1 and s["keepCount"] == 3
    assert "wt-clean" in git(main, "worktree", "list")

    names = ["wt-clean", "wt-dirty", "deep", "clone", "specs", "junk"]
    t.answer({"action": "clean", "hours": 24, "confirm": True, "names": names})
    c = wait(t)["clean"]
    assert sorted(x["name"] for x in c["deleted"]) == ["junk", "wt-clean"]
    kept = {x["name"]: x["why"] for x in c["kept"]}
    assert kept["specs"].startswith("6 scripts and notes in no git")  # warned, not forced: kept
    assert set(kept) == {"wt-dirty", "deep", "clone", "specs"}
    assert "wt-clean" not in git(main, "worktree", "list")  # pruned after the delete
    assert "wt-dirty" in git(main, "worktree", "list")

    t.answer({"action": "clean", "hours": 24, "confirm": True, "names": ["specs"], "force": ["specs"]})
    c = wait(t)["clean"]
    assert [x["name"] for x in c["deleted"]] == ["specs"] and c["deleted"][0]["forced"]
    log = (data / "cleanup.log").read_text()
    assert "(1 forced)" in log and "deleted specs 6 forced: 6 scripts" in log
    assert sorted(os.listdir(root)) == ["clone", "deep", "wt-dirty"]


def test_a_git_call_that_times_out_keeps_the_item(tmp_path):
    main, root, data = git_setup(tmp_path)

    def slow(args, cwd):
        raise subprocess.TimeoutExpired(["git", *args], 10)

    t = TempClean(data, root_fn=lambda: str(root), cwds_fn=lambda: [], git=slow)
    t.answer({"action": "clean", "hours": 24, "confirm": True, "names": ["wt-clean"]})
    c = wait(t)["clean"]
    assert c["deleted"] == [] and c["kept"][0]["why"] == "can't be read: git in wt-clean took over 10 s"
    assert (root / "wt-clean" / "a.txt").exists()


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
