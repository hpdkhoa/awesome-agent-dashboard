"""A folder copy per run (copies.py, copyguard.py; plan 765e20f1 s2; the owner, 2026-11-30: "A folder copy per run."; "Only the
plan's folders."; "Leave ignored files out."; "You list skips once."; "Block and hash."; "Commit and push a branch.";
"Always the real log."; "Close at once, ask after.")."""
import hashlib
import json
import os
import random
import subprocess
import sys
import time
from pathlib import Path

import pytest

from agent_bridge import copies, results
from agent_bridge.aggregate import work_type_of
from agent_bridge.copies import KEEP, REMOVE, Copies, hashes, taken
from agent_bridge.copyguard import refused
from agent_bridge.deliver import deliver
from agent_bridge.inbox import PLAN_FORMAT, Inbox
from agent_bridge.runs import Runs
from agent_bridge.stepcheck import StepChecks, check_hash
from test_inbox import FakeStore
from test_stepcheck import REP

# A stand-in for claude: writes the run's own words into same.txt where it starts, or does what DO <json> says.
FAKE = r'''
import json, os, sys, subprocess
prompt = sys.stdin.buffer.read().decode("utf-8")
open("args.json", "w").write(json.dumps(sys.argv)) if "DO" in prompt else None
if "WRITE" in prompt:
    open("same.txt", "w", newline="").write(prompt.split("WRITE ")[1].split()[0])
if "OUTSIDE" in prompt:
    open(os.environ["REAL_FILE"], "a").write("from a script")
print(json.dumps({"type": "result", "result": "ok in " + os.getcwd(), "total_cost_usd": 0.1, "args": sys.argv}))
'''


def sh(cwd, *args, ok=True):
    r = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
    assert r.returncode == 0 or not ok, r.stderr
    return r.stdout.strip() if ok else r


def repo(path: Path, files: dict) -> Path:
    put(path, files)
    sh(path, "init", "-q", "-b", "main")
    sh(path, "config", "user.email", "t@example.com")
    sh(path, "config", "user.name", "t")
    sh(path, "add", "-A")
    sh(path, "commit", "-qm", "first")
    return path


def put(path: Path, files: dict) -> Path:
    for n, t in files.items():
        (path / n).parent.mkdir(parents=True, exist_ok=True)
        (path / n).write_bytes(t.encode() if isinstance(t, str) else t)
    return path


def tree(path: Path) -> dict:
    """Every byte of a folder, .git and ignored files too."""
    return {str(p.relative_to(path)).replace(os.sep, "/"): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(path.rglob("*")) if p.is_file()}


@pytest.fixture
def world(tmp_path, monkeypatch):
    base = tmp_path / "copies"
    monkeypatch.setenv("COPIES_DIR", str(base))
    work = tmp_path / "work"
    work.mkdir()
    fake = tmp_path / "fake.py"
    fake.write_text(FAKE)

    def popen(cmd, **kw):
        return subprocess.Popen([sys.executable, str(fake), *cmd[1:]], **kw)
    store = FakeStore()
    logs = tmp_path / "logs"
    (logs / "p").mkdir(parents=True)
    runs = Runs(store, "PC", [("labs", str(work))], "claude", tmp_path / "state" / "out", popen=popen, logs=logs, procs=lambda: {})
    runs.wait_reason = lambda *a: None
    monkeypatch.setattr("agent_bridge.resources.low", lambda m: [])
    code = repo(work / "code", {"a.py": "print(1)\n", ".gitignore": "node_modules/\n.env\n*.log\n", "sub/b.py": "2\n",
                                "OWNER_FEEDBACK.md": "log\n"})
    put(code, {"node_modules/x/index.js": "big", ".env": "SECRET", "run.log": "x", "new.py": "untracked\n", "a.py": "print('edited')\n"})
    store.put_many({"plans/p1": {"id": "p1", "title": "P", "cwd": str(work), "sessionId": "s0", "current": 1, "status": "open",
                                 "machine": "PC", "phase": "build", "workType": "labs", "format": PLAN_FORMAT},
                    "planVersions/p1_v1": {"parts": {"steps": [{"id": "S1", "title": "one", "does": "d", "check": "c"},
                                                               {"id": "S2", "title": "two", "does": "d", "check": "c"}]}},
                    "planFolders/p1": {"planId": "p1", "folders": [str(code)], "skip": "", "live": ["OWNER_FEEDBACK.md"]}})

    class W:
        pass
    w = W()
    w.store, w.runs, w.work, w.code, w.base, w.tmp = store, runs, work, code, base, tmp_path
    return w


def send(w, cid, prompt, step="S1", **f):
    w.store.put_many({f"commands/{cid}": {"id": cid, "action": "message", "machine": "PC", "status": "new", "planId": "p1", "stepId": step,
                                          "sessionId": f"sess-{cid}", "cwd": str(w.work), "prompt": prompt, "createdAt": f"2026-11-30T10:{len(w.store.docs):02d}", **f}})


def go(w, *cids, seconds=60):
    end = time.time() + seconds
    while time.time() < end:
        w.runs.step()
        if all(w.store.get(f"commands/{c}")["status"] not in ("new", "waiting", "running") for c in cids):
            for t in w.runs.copies.ends:
                t.join()
            return [w.store.get(f"commands/{c}") for c in cids]
        time.sleep(0.05)
    raise AssertionError([w.store.get(f"commands/{c}") for c in cids])


def rec(w, cid, step="S1"):
    return w.store.get(f"planCopies/p1_{step}_{cid}")


def test_two_runs_of_one_step_write_one_file_in_two_copies_and_the_real_folder_is_byte_equal(world):
    w = world
    before = tree(w.code)
    send(w, "r1", "DO WRITE one")
    send(w, "r2", "DO WRITE two")
    c1, c2 = go(w, "r1", "r2")
    assert (c1["status"], c2["status"]) == ("done", "done"), (c1, c2)
    a, b = rec(w, "r1"), rec(w, "r2")
    assert a["path"] != b["path"] and c1["cwd"] == a["cwd"] and c2["cwd"] == b["cwd"]
    assert Path(a["cwd"], "same.txt").read_text() == "one" and Path(b["cwd"], "same.txt").read_text() == "two"
    assert tree(w.code) == before  # .git, ignored and live files too
    for r, n in ((a, "r1"), (b, "r2")):
        assert r["state"] == "ready" and r["machine"] == "PC" and r["checks"][0]["changed"] == [] and r["checks"][0]["files"] == 4
        res = w.store.get(f"planResults/p1_S1_{n}")
        assert res["copy"] == {"machine": "PC", "path": r["path"], "cwd": r["cwd"]} and res["machine"] == "PC"
    assert {a["run"], b["run"]} == {1, 2}


def test_a_copy_holds_what_git_lists_as_it_is_on_disk_and_no_live_or_ignored_file(world):
    w = world
    send(w, "r1", "DO WRITE x")
    go(w, "r1")
    got = {str(p.relative_to(rec(w, "r1")["cwd"])).replace(os.sep, "/") for p in Path(rec(w, "r1")["cwd"]).rglob("*")
           if p.is_file() and ".git" not in p.parts}
    assert got == {"a.py", ".gitignore", "sub/b.py", "new.py", "same.txt", "args.json"}
    assert Path(rec(w, "r1")["cwd"], "a.py").read_text() == "print('edited')\n"
    r = rec(w, "r1")
    assert r["files"] == 4 and r["bytes"] == sum((w.code / f).stat().st_size for f in ("a.py", ".gitignore", "sub/b.py", "new.py"))


def rules_and_files(rng):
    names = ["a", "b", "log", "tmp", "data", "x y", "é"]
    exts = ["txt", "log", "bin", "md"]
    files = set()
    for _ in range(60):
        d = [rng.choice(names) for _ in range(rng.randint(0, 3))]
        files.add("/".join([*d, f"{rng.choice(names)}.{rng.choice(exts)}"]))
    files = {f for f in files if not any(g.startswith(f + "/") for g in files)}
    pat = ["*.log", "tmp/", "/data/", "a/**/b.txt", "**/log/*", "!log/log.txt", "x y/", "[ab].bin", "data/*.md", "!a.md", "/b.txt", "# c", "",
           "é/", "*.md", "!*.md", "b/*/"]
    return rng.sample(pat, rng.randint(1, 8)), files


@pytest.mark.parametrize("seed", range(25))
def test_a_skip_file_per_plan_and_per_folder_leaves_out_what_gitignore_would(seed, tmp_path):
    rng = random.Random(seed)
    rules, files = rules_and_files(rng)
    text = "\n".join(rules) + "\n"
    g, n, m = tmp_path / "git", tmp_path / "folder", tmp_path / "plan"
    for d in (g, n, m):
        put(d, {f: f for f in files})
    sh(g, "init", "-q")
    (g / ".gitignore").write_text(text, encoding="utf-8")
    (n / ".copyskip").write_text(text, encoding="utf-8")
    sub = rng.choice([""] + sorted({f.split("/")[0] for f in files if "/" in f}))
    if sub:  # rules of a folder inside, as .gitignore has them too
        (g / sub / ".gitignore").write_text("*.bin\n!b.bin\n")
        (n / sub / ".copyskip").write_text("*.bin\n!b.bin\n")
        (m / sub / ".copyskip").write_text("*.bin\n!b.bin\n")
    want = [f for f in subprocess.run(["git", "ls-files", "-z", "-o", "--exclude-standard"], cwd=g, capture_output=True).stdout.decode().split("\0")
            if f and not f.endswith(".gitignore")]
    drop = lambda fs: sorted(f for f in fs if not f.endswith(".copyskip"))
    assert drop(taken(str(n), "", [])[0]) == sorted(want)
    assert drop(taken(str(m), text, [])[0]) == sorted(want)


def test_the_folders_own_skip_file_serves_every_plan_and_the_plans_rules_only_that_plan(world):
    w = world
    notes = put(w.work / "notes", {"keep.md": "k", "big.bin": "b", "draft.tmp": "d", ".copyskip": "*.bin\n"})
    before = tree(notes)
    w.store.update("planFolders/p1", {"folders": [str(notes)], "skip": "*.tmp\n"})
    send(w, "r1", "DO WRITE x")
    go(w, "r1")
    assert {p.name for p in Path(rec(w, "r1")["cwd"]).iterdir()} == {"keep.md", ".copyskip", "same.txt", "args.json"}
    w.store.update("planFolders/p1", {"skip": ""})
    send(w, "r2", "DO WRITE x")
    go(w, "r2")
    assert "draft.tmp" in os.listdir(rec(w, "r2")["cwd"]) and "big.bin" not in os.listdir(rec(w, "r2")["cwd"])
    assert tree(notes) == before and rec(w, "r1")["folders"][0]["git"] is False


def test_a_git_repo_in_a_plain_folder_follows_its_own_rules(tmp_path):
    f = put(tmp_path / "f", {"top.txt": "t"})
    repo(f / "inner", {".gitignore": "skipme\n", "in.txt": "i"})
    put(f / "inner", {"skipme": "s"})
    assert taken(str(f), "", [])[0] == ["inner/.gitignore", "inner/in.txt", "top.txt"]


def test_a_link_is_never_copied(tmp_path):
    f = put(tmp_path / "f", {"a.txt": "a"})
    try:
        os.symlink(tmp_path, f / "out", target_is_directory=True)
    except OSError:
        pytest.skip("this account makes no links")
    files, links = taken(str(f), "", [])
    assert files == ["a.txt"] and links and links[0].startswith("out")


def test_a_plan_with_no_folders_runs_as_before(world):
    w = world
    w.store.delete("planFolders/p1")
    send(w, "r1", "DO WRITE x")
    c, = go(w, "r1")
    assert c["cwd"] == str(w.work) and "copyId" not in c and not w.base.exists() and (w.work / "same.txt").exists()
    args = json.loads((w.work / "args.json").read_text())  # the headline reminder's settings only: no write block
    assert list(json.loads(Path(args[args.index("--settings") + 1]).read_text())["hooks"]) == ["PostToolUse"]
    assert w.store.get("planResults/p1_S1_r1")["copy"] is None


def test_the_run_gets_the_write_block_the_projects_memory_and_the_note(world):
    w = world
    send(w, "r1", "DO WRITE x")
    go(w, "r1")
    args = json.loads(Path(rec(w, "r1")["cwd"], "args.json").read_text())
    s = json.loads(Path(args[args.index("--settings") + 1]).read_text())
    assert "copyguard.py" in s["hooks"]["PreToolUse"][0]["hooks"][0]["command"]
    assert s["autoMemoryDirectory"] == copies.project_memory(str(w.work)).replace("\\", "/")
    assert not any(rec(w, "r1")["path"] in args[i] for i in (args.index("--settings") + 1,))  # outside the copy
    n = w.runs.copies.note(rec(w, "r1"))
    assert str(w.code) in n and rec(w, "r1")["cwd"] in n and "OWNER_FEEDBACK.md" in n and "plan-p1-S1-run-1" in n


def test_a_write_that_gets_past_the_block_is_named_on_the_copy(world, monkeypatch):
    w = world
    monkeypatch.setenv("REAL_FILE", str(w.code / "a.py"))
    send(w, "r1", "DO OUTSIDE")
    go(w, "r1")
    assert rec(w, "r1")["checks"][0]["changed"] == [f"{w.code}{os.sep}a.py changed"]
    monkeypatch.setenv("REAL_FILE", str(w.code / "OWNER_FEEDBACK.md"))  # the live log is meant to be written
    send(w, "r2", "DO OUTSIDE")
    go(w, "r2")
    assert rec(w, "r2")["checks"][0]["changed"] == []


def test_an_answer_goes_on_in_the_runs_own_copy(world):
    w = world
    send(w, "r1", "DO WRITE one")
    go(w, "r1")
    cwd = rec(w, "r1")["cwd"]
    w.store.put_many({"commands/a1": {"id": "a1", "action": "message", "machine": "PC", "status": "new", "planId": "p1",
                                      "sessionId": "sess-r1", "cwd": cwd, "prompt": "DO WRITE answer", "createdAt": "2026-11-30T11"}})
    c, = go(w, "a1")
    assert Path(cwd, "same.txt").read_text() == "answer" and c["copyId"] == "p1_S1_r1"
    assert "--settings" in json.loads(Path(cwd, "args.json").read_text()) and len(rec(w, "r1")["checks"]) == 2
    assert len(w.store.where("planCopies", "planId", "p1")) == 1


def test_a_continued_run_is_the_same_run_in_the_same_copy(world):
    w = world
    send(w, "r1", "DO WRITE one")
    go(w, "r1")
    send(w, "r1b", "DO WRITE more", continueOf="r1", sessionId="sess-r1")
    c, = go(w, "r1b")
    assert c["cwd"] == rec(w, "r1")["cwd"] and Path(c["cwd"], "same.txt").read_text() == "more"
    assert len(w.store.where("planCopies", "planId", "p1")) == 1


def test_the_copy_has_its_own_history_and_pushes_only_its_branch(world):
    w = world
    origin = w.tmp / "origin.git"
    sh(w.tmp, "init", "-q", "--bare", "-b", "main", str(origin))
    sh(w.code, "remote", "add", "origin", str(origin))
    sh(w.code, "push", "-q", "origin", "main")
    put(w.code / ".githooks", {"pre-commit": "#!/bin/sh\nif git diff --cached --name-only | grep -q secret; then echo SECRET >&2; exit 1; fi\n"})
    sh(w.code, "config", "core.hooksPath", ".githooks")
    before = tree(w.code)
    send(w, "r1", "DO WRITE one")
    go(w, "r1")
    cwd, br = rec(w, "r1")["cwd"], rec(w, "r1")["folders"][0]["branch"]
    assert sh(cwd, "rev-parse", "--abbrev-ref", "HEAD") == br and sh(cwd, "rev-parse", "HEAD") == sh(w.code, "rev-parse", "HEAD")
    st = set(sh(cwd, "status", "--porcelain").splitlines())
    assert {"M a.py", "?? new.py", "?? same.txt"} <= {x.strip() for x in st}
    sh(cwd, "add", "same.txt", "a.py")
    sh(cwd, "commit", "-qm", "the run's work")
    assert "run's copy pushes only" in sh(cwd, "push", "origin", "HEAD:main", ok=False).stderr
    sh(cwd, "push", "-q")
    assert sh(origin, "rev-parse", br) == sh(cwd, "rev-parse", "HEAD") and sh(origin, "rev-parse", "main") == sh(w.code, "rev-parse", "HEAD")
    put(Path(cwd), {"secret.txt": "x"})
    sh(cwd, "add", "secret.txt")
    assert "SECRET" in sh(cwd, "commit", "-m", "x", ok=False).stderr  # the real folder's hooks work in the copy
    assert tree(w.code) == before


def test_a_git_worktree_is_copied_with_its_own_history(world):
    w = world
    wt = w.work / "wt"
    sh(w.code, "worktree", "add", "-q", "-b", "feature", str(wt))
    put(wt, {"only.txt": "here"})
    sh(wt, "add", "-A")
    sh(wt, "commit", "-qm", "on feature")
    before = tree(w.code), tree(wt)
    w.store.update("planFolders/p1", {"folders": [str(wt)]})
    send(w, "r1", "DO WRITE x")
    go(w, "r1")
    cwd = rec(w, "r1")["cwd"]
    assert Path(cwd, ".git").is_dir() and sh(cwd, "log", "-1", "--format=%s") == "on feature"
    sh(cwd, "add", "-A")
    sh(cwd, "commit", "-qm", "in the copy")
    assert (tree(w.code), tree(wt)) == before


def test_a_folder_inside_a_git_tree_copies_only_that_folder(world):
    w = world
    w.store.update("planFolders/p1", {"folders": [str(w.code / "sub")]})
    send(w, "r1", "DO WRITE x")
    go(w, "r1")
    r = rec(w, "r1")
    assert Path(r["cwd"]).name == "sub" and not Path(r["cwd"], "..", "a.py").exists()
    assert sh(r["cwd"], "status", "--porcelain").split() == ["??", "sub/args.json", "??", "sub/same.txt"]


def test_two_folders_start_the_run_at_the_copies_root_and_the_plans_own_folder_at_its_place(world):
    w = world
    notes = put(w.work / "notes", {"n.md": "n"})
    w.store.update("planFolders/p1", {"folders": [str(w.code), str(notes), str(w.code / "sub")]})  # sub is in code already
    send(w, "r1", "DO WRITE x")
    go(w, "r1")
    r = rec(w, "r1")
    assert r["cwd"] == r["path"] and [f["real"] for f in r["folders"]] == [str(w.code), str(notes)]
    w.store.update("plans/p1", {"cwd": str(w.code / "sub")})
    send(w, "r2", "DO WRITE x")
    go(w, "r2")
    assert Path(rec(w, "r2")["cwd"]).name == "sub"


@pytest.mark.parametrize("bad,why", [("C:/no/such" if os.name == "nt" else "/no/such", "no such folder"), ("rel", "whole path")])
def test_a_folder_that_cannot_be_copied_fails_the_run_with_the_reason(world, bad, why):
    w = world
    w.store.update("planFolders/p1", {"folders": [bad]})
    send(w, "r1", "DO WRITE x")
    c, = go(w, "r1")
    assert c["status"] == "failed" and why in c["error"] and not (w.work / "same.txt").exists()


def test_a_folder_outside_the_work_folders_or_holding_the_copies_is_refused(world, monkeypatch):
    w = world
    out = put(w.tmp / "elsewhere", {"a": "a"})
    w.store.update("planFolders/p1", {"folders": [str(out)]})
    send(w, "r1", "DO WRITE x")
    assert "not inside a work folder" in go(w, "r1")[0]["error"]
    monkeypatch.setenv("COPIES_DIR", str(w.work / "in"))
    w.store.update("planFolders/p1", {"folders": [str(w.work)]})
    send(w, "r2", "DO WRITE x")
    assert "copies folder" in go(w, "r2")[0]["error"]
    monkeypatch.setenv("COPIES_DIR", "")
    send(w, "r3", "DO WRITE x")
    assert "COPIES_DIR" in go(w, "r3")[0]["error"]


def test_a_copy_that_would_fill_the_drive_is_not_made(world, monkeypatch):
    w = world
    monkeypatch.setattr(copies, "FREE_LEFT", 2**60)
    send(w, "r1", "DO WRITE x")
    c, = go(w, "r1")
    assert c["status"] == "failed" and "free" in c["error"] and rec(w, "r1")["state"] == "failed"


def test_a_half_made_copy_is_made_again(world):
    w = world
    half = put(w.base / "labs" / "p1" / "S1-run1", {"code/half.txt": "x"})
    w.store.put_many({"planResults/p1_S1_r1": {"id": "p1_S1_r1", "planId": "p1", "stepId": "S1", "run": 1},
                      "planCopies/p1_S1_r1": {"id": "p1_S1_r1", "planId": "p1", "stepId": "S1", "machine": "PC", "state": "making", "path": str(half)}})
    send(w, "r1", "DO WRITE x")
    go(w, "r1")
    assert rec(w, "r1")["state"] == "ready" and "half.txt" not in os.listdir(rec(w, "r1")["cwd"])


def test_a_copy_is_its_plans_work_type_and_the_step_check_runs_in_it(world):
    w = world
    send(w, "r1", "DO WRITE x")
    go(w, "r1")
    cwd = rec(w, "r1")["cwd"]
    assert work_type_of(cwd, w.runs.roots) == "labs" and work_type_of(str(w.base / "other" / "x"), w.runs.roots) == "other"
    w.store.update("commands/r1", {"status": "running"})
    ib = Inbox(w.store, "PC", w.runs.roots, "sess-r1", cwd)
    w.store.put_many({"planChecks/p1_S1": {"id": "p1_S1", "planId": "p1", "stepId": "S1", "command": "x", "tick": {"ok": True, "hash": check_hash("x")}}})
    ib.step_update("p1", "S1", "done", "made same.txt", report=REP, evidence=["same.txt"])
    assert os.path.join(cwd, "same.txt") in w.store.get("planResults/p1_S1_r1")["files"]
    seen = []
    ch = StepChecks(w.store, "PC", w.runs.roots, runner=lambda c, d: (seen.append(d), (0, "", 0.1))[1])
    ch.start(w.store.where("commands", "action", "step_check")[0], wait=True)
    assert seen == [cwd]


# --- the write block
def guard(w):
    return {"real": [str(w.code)], "copy": str(w.base), "live": [str(w.code / "OWNER_FEEDBACK.md")], "pairs": []}


def spell(p: Path):
    s = str(p).replace("\\", "/")
    out = [str(p), s, s.upper()]
    if os.name == "nt":
        out += [f"/{s[0].lower()}{s[2:]}", s.lower(), str(p).replace("\\", "\\\\")]
    return out


def test_the_block_refuses_writes_in_the_real_folder_and_frees_reads_the_copy_and_live_files(world):
    w = world
    g, cwd = guard(w), str(w.base)
    say = lambda tool, **i: refused({"tool_name": tool, "tool_input": i, "cwd": cwd}, g)
    for p in spell(w.code / "a.py") if os.name == "nt" else [str(w.code / "a.py")]:
        for bad in (f"echo x > {p}", f"cat y >> {p}", f"rm -rf {p}", f"sed -i s/a/b/ {p}", f"python {p}", f"cp y {p}", f"cd {w.code} && echo x > z",
                    f"git -C {w.code} commit -am x", f"git -C {w.code} checkout main", f"mv {p} /tmp/x", f"Set-Content {p} x", f"echo 1; rm {p}",
                    f"cat a | tee {p}", f"find {w.code} -delete", f"robocopy /mir {w.code} d", f"npm --prefix {w.code} install", f'rm "{p}"'):
            assert say("Bash", command=bad), bad
        for good in (f"cat {p}", f"grep -r x {w.code}", f"git -C {w.code} log -1", f"cp {p} ./here.py", f"diff {p} a.py", f"ls {w.code} | head",
                     f"git clone {w.code} here", "echo x > a.py", "npm test", f"cat {p} > here.txt 2>&1"):
            assert not say("Bash", command=good), good
        assert say("Edit", file_path=p) and say("Write", file_path=p) and not say("Read", file_path=p)
    log = w.code / "OWNER_FEEDBACK.md"
    assert not say("Edit", file_path=str(log)) and not say("Bash", command=f"cat x >> {log}")
    assert say("Bash", command=f"cat x >> {log}; echo 1 > {w.code / 'a.py'}")
    assert not say("Write", file_path=str(w.base / "x.py")) and not say("Write", file_path="x.py")
    assert not say("Bash", command=f"echo x > {w.code}-other/y")  # a sibling whose name only starts the same
    rel = os.path.relpath(w.code / "a.py", w.base)
    assert say("Write", file_path=rel) and say("Bash", command=f"echo x > {rel}".replace("\\", "/"))
    assert say("Bash", command="git push --no-verify") and not say("Bash", command="git push")
    assert say("mcp__agent-inbox__job_start", command="x", cwd=str(w.code)) and not say("mcp__agent-inbox__headline", now=str(w.code))


def test_the_block_as_a_program_refuses_with_2_and_refuses_what_it_cannot_read(world, tmp_path):
    w = world
    gf = tmp_path / "g.json"
    gf.write_text(json.dumps(guard(w)))
    script = Path(copies.__file__).with_name("copyguard.py")
    run = lambda data: subprocess.run([sys.executable, "-I", str(script), str(gf)], input=data, capture_output=True)
    call = {"tool_name": "Write", "tool_input": {"file_path": str(w.code / "a.py")}, "cwd": str(w.base)}
    r = run(json.dumps(call).encode())
    assert r.returncode == 2 and b"Refused" in r.stderr
    call["tool_input"]["file_path"] = str(w.base / "a.py")
    assert run(json.dumps(call).encode()).returncode == 0
    assert run(b"not json").returncode == 2


# --- closing a plan
def closed(w, *, n=2):
    for k in range(n):
        send(w, f"r{k}", f"DO WRITE {k}")
        go(w, f"r{k}")
    w.store.update("plans/p1", {"status": "closed"})
    return w


def scan(w):
    w.runs.copies.next_ask = 0
    return w.runs.copies.scan()


def ask_of(w):
    return [i for i in w.store.where("inbox", "planId", "p1") if i.get("copiesGate")]


def answer(w, item, choice, text=""):
    w.store.update(f"inbox/{item['id']}", {"status": "answered", "answer": {"choice": choice, "text": text, "at": "x"}})
    deliver(w.store, "PC", "claude")
    w.runs.step()


def test_closing_removes_nothing_without_the_owners_yes_and_lists_every_copy_with_its_size(world):
    w = closed(world)
    before = tree(w.base)
    assert scan(w) and scan(w) == []  # asked once
    q, = ask_of(w)
    assert q["status"] == "open" and set(q["copiesGate"]) == {"p1_S1_r0", "p1_S1_r1"}
    for c in ("r0", "r1"):
        line = next(x for x in q["text"].splitlines() if f"run {rec(w, c)['run']} on PC" in x)
        assert copies.size(Copies._size(rec(w, c)["path"])) in line and rec(w, c)["path"] in q["text"]
    assert tree(w.base) == before
    answer(w, q, KEEP)
    assert tree(w.base) == before and scan(w) == [] and w.store.get(f"inbox/{q['id']}")["status"] == "closed"


def test_words_without_a_button_remove_nothing(world):
    w = closed(world)
    scan(w)
    before = tree(w.base)
    answer(w, ask_of(w)[0], "", "yes remove")
    q, = ask_of(w)
    assert tree(w.base) == before and q["status"] == "open" and "Nothing was removed" in q["error"]


def test_a_yes_removes_only_the_listed_copies_and_the_results_stay(world):
    w = closed(world)
    scan(w)
    q, = ask_of(w)
    send(w, "late", "DO WRITE late")  # closed is a label: a run may still start; its copy was not listed
    go(w, "late")
    put(w.base / "labs" / "p2" / "S1-run1", {"x": "another plan's"})
    res = {r["id"]: r for r in json.loads(json.dumps(w.store.where("planResults", "planId", "p1")))}
    answer(w, q, REMOVE)
    assert not os.path.exists(rec(w, "r0")["path"]) and not os.path.exists(rec(w, "r1")["path"])
    assert rec(w, "r0")["state"] == "removed" and Path(rec(w, "late")["cwd"], "same.txt").read_text() == "late"
    assert (w.base / "labs" / "p2" / "S1-run1" / "x").exists() and (w.code / "a.py").exists()
    for r in w.store.where("planResults", "planId", "p1"):
        same = {k: v for k, v in r.items() if k not in ("copy", "updatedAt")}
        assert same == {k: v for k, v in res[r["id"]].items() if k not in ("copy", "updatedAt")}
    assert w.store.get("planResults/p1_S1_r0")["copy"]["removedAt"]
    assert scan(w) and len(ask_of(w)) == 2  # the late copy is asked about on its own


def test_a_file_a_report_shows_stays_when_its_copy_goes(world):
    w = closed(world, n=1)
    pic = put(Path(rec(w, "r0")["cwd"]), {"shot.png": "p"}) / "shot.png"
    w.store.put_many({"inbox/res": {"id": "res", "kind": "result", "planId": "p1", "files": [str(pic)], "status": "open"}})
    scan(w)
    answer(w, ask_of(w)[0], REMOVE)
    left = [p for p in Path(rec(w, "r0")["path"]).rglob("*") if p.is_file()]
    assert left == [pic] and rec(w, "r0")["keptFiles"] == 1


def test_a_copy_in_use_and_a_wrong_path_are_never_removed(world):
    w = closed(world, n=1)
    scan(w)
    q, = ask_of(w)
    w.store.update("commands/r0", {"status": "paused"})
    answer(w, q, REMOVE)
    assert os.path.isdir(rec(w, "r0")["path"]) and "a run works in it" in w.store.get(f"inbox/{q['id']}")["error"]
    w.store.update("commands/r0", {"status": "done"})
    for bad in (str(w.code), str(w.base), str(w.base / "labs"), str(w.base / "labs" / "p1"), str(w.base / "labs" / "p1" / "S1-run1" / "code"), ""):
        w.store.update("planCopies/p1_S1_r0", {"path": bad})
        assert w.runs.copies.remove("p1_S1_r0"), bad
    assert (w.code / "a.py").exists() and (w.base / "labs" / "p1" / "S1-run1" / "code" / "a.py").exists()


def test_a_plan_opened_again_takes_its_question_back(world):
    w = closed(world, n=1)
    scan(w)
    w.store.update("plans/p1", {"status": "open"})
    scan(w)
    assert ask_of(w)[0]["status"] == "closed" and os.path.isdir(rec(w, "r0")["path"])
    w.store.update("plans/p1", {"status": "closed"})
    scan(w)
    assert [q["status"] for q in ask_of(w)].count("open") == 1
    q = next(q for q in ask_of(w) if q["status"] == "open")
    w.store.update("plans/p1", {"status": "open"})  # opened between the question and the yes
    answer(w, q, REMOVE)
    assert os.path.isdir(rec(w, "r0")["path"])


def test_an_answer_after_the_copy_went_starts_in_the_plans_folder_with_the_block_on(world):
    w = closed(world, n=1)
    cwd = rec(w, "r0")["cwd"]
    scan(w)
    answer(w, ask_of(w)[0], REMOVE)
    w.store.put_many({"commands/a1": {"id": "a1", "action": "message", "machine": "PC", "status": "new", "planId": "p1", "sessionId": "sess-r0",
                                      "cwd": cwd, "prompt": "DO", "createdAt": "2026-11-30T12"}})
    c, = go(w, "a1")
    assert c["status"] == "done" and c["cwd"] == str(w.work), c
    assert "--settings" in json.loads((w.work / "args.json").read_text())
    send(w, "r0b", "DO WRITE x", continueOf="r0")
    assert "gone" in go(w, "r0b")[0]["error"]
