"""The rows added to the money and delete gate's list on 2026-12-23 (the owner, on the report "what the list lets pass
today": "add and prevent them"): each command of that report asks, with its own reason, and its harmless neighbour
does not. The write over a file that holds data is found on the disk (cmdcheck.py) and asks outside the scratch
folders (the owner, 2026-12-23: "A. Ask outside scratch only"). The tests' own folder is in scratch, so the fixture
names no scratch folder; the last tests put it back."""

import pytest

from agent_bridge import dangerhook
from agent_bridge.dangerhook import answer, check

ASK = [
    ("Bash", "find K:/tmp/x -type f -delete", "deletes files (find or sync)"),
    ("Bash", "rsync -a --delete src/ dst/", "deletes files (find or sync)"),
    ("PowerShell", "robocopy K:\\a K:\\b /MIR", "deletes files (find or sync)"),
    ("Bash", "truncate -s 0 K:/tmp/a.log", "empties a file"),
    ("Bash", "sqlite3 a.db \"UPDATE docs SET data = ''\"", "changes every database row"),
    ("Bash", "kubectl delete pod web-1", "deletes in a cluster"),
    ("Bash", "pip uninstall -y requests", "removes installed packages"),
    ("Bash", "python -m pip uninstall requests", "removes installed packages"),
    ("Bash", "npm uninstall left-pad", "removes installed packages"),
    ("Bash", "kill -9 1234", "stops a process"),
    ("Bash", "/usr/bin/pkill -f server.py", "stops a process"),
    ("PowerShell", "Stop-Process -Id 1234 -Force", "stops a process"),
    ("PowerShell", "taskkill /PID 1234 /F", "stops a process"),
    ("Bash", "git rebase -i HEAD~3", "rewrites git history"),
    ("Bash", "git rebase origin/main", "rewrites git history"),
    ("Bash", "git commit --amend -m \"again\"", "rewrites git history"),
    ("Bash", "npx wrangler deploy", "outward: deploys by hand"),
    ("Bash", "cd web && wrangler pages deploy dist", "outward: deploys by hand"),
    ("PowerShell", "npx wrangler deploy --minify", "outward: deploys by hand"),
    ("Bash", "firebase deploy --only firestore:rules", "outward: deploys by hand"),
    ("Bash", "gh pr merge 2 --squash", "outward: merges a pull request"),
    ("Bash", "bash <<'EOF'\ncd web\nnpx wrangler deploy\nEOF", "outward: deploys by hand"),
    ("Bash", "echo \"$(gh pr merge 2)\"", "outward: merges a pull request"),
    ("Bash", "python -c \"import subprocess; subprocess.run(['gh', 'pr', 'merge', '2'])\"", "outward: merges a pull request"),
    ("Bash", "curl -X POST https://api.stripe.com/v1/charges -d amount=100", "money: calls a payment API"),
    ("Bash", "aws ec2 run-instances --image-id ami-1 --count 1", "money: starts paid cloud machines"),
]

PASS = [
    ("Bash", "find K:/tmp/x -type f -name '*.py'"),
    ("Bash", "rsync -a src/ dst/"),
    ("PowerShell", "robocopy K:\\a K:\\b /E"),
    ("Bash", "sqlite3 a.db \"UPDATE docs SET data = '' WHERE path = 'a'\""),
    ("Bash", "kubectl get pods"),
    ("Bash", "pip install requests && npm install"),
    ("Bash", "kill -0 1234"),
    ("Bash", "git pull --rebase"),
    ("Bash", "git rebase --continue"),
    ("Bash", "git commit -m \"amend the rebase note\""),
    ("Bash", "npx wrangler tail"),
    ("Bash", "sed -i 's/never run wrangler deploy by hand/x/' K:/tmp/notes.md"),
    ("Bash", "echo 'never run wrangler deploy, and no gh pr merge' >> K:/tmp/notes.md"),
    ("Bash", "gh pr view 2 && gh pr list"),
    ("Bash", "cat >> K:/tmp/notes.md <<'EOF'\nnpx wrangler deploy was refused\ngh pr merge 2\nEOF"),
    ("Bash", "sed -i 's/x/never run `wrangler deploy` by hand/' K:/tmp/notes.md"),
    ("Bash", "echo npx wrangler deploy"),
    ("Bash", "aws ec2 describe-instances"),
]


@pytest.mark.parametrize("tool,cmd,want", ASK)
def test_each_row_of_the_report_asks(tool, cmd, want):
    got = check(tool, {"command": cmd})
    assert any(w.startswith(want + ":") for w in got), got


@pytest.mark.parametrize("tool,cmd", PASS)
def test_its_harmless_neighbour_does_not(tool, cmd):
    assert check(tool, {"command": cmd}) == []


def test_outward_and_money_are_asked_in_auto_mode_with_auto_delete_on(tmp_path):
    import json
    import sqlite3

    db = tmp_path / "data.sqlite"
    con = sqlite3.connect(db)
    con.execute("create table docs (path text primary key, data text)")
    con.execute("insert into docs values ('meta/runs', ?)", (json.dumps({"autoDelete": True}),))
    con.commit()
    con.close()

    def ev(cmd):
        return {"tool_name": "Bash", "tool_input": {"command": cmd}, "permission_mode": "auto"}

    assert answer(ev("kill -9 1234"), db) is None  # a delete kind: the owner's toggle lets auto mode decide
    out = answer(ev("npx wrangler deploy && kill -9 1"), db)
    why = out["hookSpecificOutput"]["permissionDecisionReason"]
    assert "outward: deploys by hand" in why and "stops a process" not in why
    assert "money: calls a payment API" in answer(ev("curl https://api.stripe.com/v1/charges -d a=1"), db)["hookSpecificOutput"]["permissionDecisionReason"]


# ---- a write over a file that holds data (cmdcheck.py), switched on --------------------------------------------
@pytest.fixture
def box(tmp_path, monkeypatch):
    monkeypatch.setattr(dangerhook, "scratch", lambda: [])
    (tmp_path / "full.txt").write_text("data\n", encoding="utf-8")
    (tmp_path / "empty.txt").write_text("", encoding="utf-8")
    (tmp_path / "src.txt").write_text("new\n", encoding="utf-8")
    (tmp_path / "dir").mkdir()
    (tmp_path / "dir" / "src.txt").write_text("old\n", encoding="utf-8")
    (tmp_path / "dir" / "full.txt").write_text("deep\n", encoding="utf-8")
    return str(tmp_path)


OVER = [
    ("Bash", "echo hi > full.txt", "overwrites a file: > full.txt"),
    ("Bash", "echo hi >full.txt 2>&1", "overwrites a file: > full.txt"),
    ("Bash", "X=full.txt; date > \"$X\"", "overwrites a file: > full.txt"),
    ("Bash", "cd dir && echo hi > full.txt", "overwrites a file: > full.txt"),
    ("Bash", "cp src.txt full.txt", "overwrites a file: cp full.txt"),
    ("Bash", "mv -f src.txt dir/", "overwrites a file: mv onto src.txt"),
    ("Bash", "cp s*.txt dir", "overwrites a file: cp onto src.txt"),
    ("Bash", "python -c \"open('full.txt', 'w').write('x')\"", "overwrites a file (code): open(w) full.txt"),
    ("Bash", "python - <<'EOF'\nfrom pathlib import Path\nout = Path('dir') / 'full.txt'\nout.write_text('x')\nEOF",
     "overwrites a file (code): .write_text() full.txt"),
    ("Bash", "python -c \"import os; os.replace('src.txt', 'full.txt')\"", "overwrites a file (code): os.replace() full.txt"),
    ("Bash", "python -c \"import shutil; shutil.copy('src.txt', 'dir')\"", "overwrites a file (code): shutil.copy() onto src.txt"),
    ("PowerShell", "'x' | Set-Content full.txt", "overwrites a file: Set-Content full.txt"),
    ("PowerShell", "Get-Date | Out-File -FilePath 'full.txt' -Encoding utf8", "overwrites a file: Out-File full.txt"),
    ("PowerShell", "Get-Date > full.txt", "overwrites a file: > full.txt"),
    ("PowerShell", "Move-Item src.txt dir -Force", "overwrites a file: Move-Item onto src.txt"),
    ("PowerShell", "Copy-Item -Path src.txt -Destination full.txt", "overwrites a file: Copy-Item full.txt"),
    ("PowerShell", "Set-Location dir; 'x' > full.txt", "overwrites a file: > full.txt"),
]

KEEPS = [
    ("Bash", "echo hi > new.txt"),
    ("Bash", "echo hi > empty.txt"),
    ("Bash", "echo hi >> full.txt"),
    ("Bash", "cat full.txt > /dev/null 2>&1"),
    ("Bash", "cat < full.txt"),
    ("Bash", "echo 'a > full.txt'"),
    ("Bash", "cp -n src.txt full.txt"),
    ("Bash", "cp full.txt copy.txt"),
    ("Bash", "echo hi > $OUT"),
    ("Bash", "python -c \"open('full.txt').read(); open('full.txt', 'a').write('x'); open('new.txt', 'w')\""),
    ("PowerShell", "'x' | Out-File full.txt -Append"),
    ("PowerShell", "'x' | Add-Content full.txt"),
    ("PowerShell", "Move-Item src.txt dir"),
    ("PowerShell", "Get-Content full.txt | Select-Object -First 3 > $null"),
    ("PowerShell", "'x' | Set-Content new.txt"),
]


@pytest.mark.parametrize("tool,cmd,want", OVER)
def test_a_write_over_a_file_that_holds_data_asks(box, tool, cmd, want):
    assert check(tool, {"command": cmd}, box) == [want]


@pytest.mark.parametrize("tool,cmd", KEEPS)
def test_a_write_that_loses_nothing_does_not_ask(box, tool, cmd):
    assert check(tool, {"command": cmd}, box) == []


def test_a_python_target_the_code_and_the_command_line_fix_is_followed(box, tmp_path):
    """The owner, 2026-12-23, on "a write to a path made at run time": "complete this point". What reading can add:
    the script's arguments, its own path, a name given a few values, a for loop over a written list."""
    (tmp_path / "tool.py").write_text(
        "import sys, os\nfrom pathlib import Path\n"
        "HERE = Path(__file__).resolve().parent\n"
        "out = Path(sys.argv[1])\n"
        "out.write_text('x')\n"
        "(HERE / 'dir' / 'full.txt').write_bytes(b'x')\n"
        "open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'src.txt'), 'w')\n", encoding="utf-8")
    assert check("Bash", {"command": "python tool.py full.txt"}, box) == [
        "overwrites a file (code): .write_text() full.txt (in tool.py)",
        "overwrites a file (code): .write_bytes() full.txt (in tool.py)",
        "overwrites a file (code): open(w) src.txt (in tool.py)"]
    assert check("Bash", {"command": "python tool.py new.txt"}, box) == [
        "overwrites a file (code): .write_bytes() full.txt (in tool.py)",
        "overwrites a file (code): open(w) src.txt (in tool.py)"]
    assert check("Bash", {"command": "python -c \"import sys; open(sys.argv[1], 'w')\" full.txt"}, box) == [
        "overwrites a file (code): open(w) full.txt"]
    loop = "python - <<'EOF'\nfor name in ('new.txt', 'full.txt'):\n    open(name, 'w')\nEOF"
    assert check("Bash", {"command": loop}, box) == ["overwrites a file (code): open(w) full.txt"]
    twice = "python - <<'EOF'\np = 'new.txt'\nopen(p, 'w')\np = 'dir/' + 'full.txt'\nopen(p, 'w')\nEOF"
    assert check("Bash", {"command": twice}, box) == ["overwrites a file (code): open(w) full.txt"]
    fs = "python - <<'EOF'\nfrom pathlib import Path\nd = 'dir'\nn = 'full'\nPath(f'{d}/{n}.txt').with_suffix('.txt').write_text('x')\nEOF"
    assert check("Bash", {"command": fs}, box) == ["overwrites a file (code): .write_text() full.txt"]
    run_time = "python - <<'EOF'\nimport json\np = json.load(open('src.txt'))['out']\nopen(p, 'w')\ndef f(q):\n    open(q, 'w')\nf('full.txt')\nEOF"
    assert check("Bash", {"command": run_time}, box) == ["writes a file at a path made at run time: open(w)"]


def test_a_python_write_at_a_path_made_at_run_time_asks(box, tmp_path):
    """The owner, 2026-12-23, question dff0c87f357e4c8c9cb0: "A. Ask when the path is not known"."""
    (tmp_path / "other.py").write_text("OUT = 'full.txt'\n", encoding="utf-8")
    (tmp_path / "job.py").write_text(
        "import other, shutil\nfrom pathlib import Path\n"
        "Path(other.OUT).write_text('x')\n"
        "shutil.copy('src.txt', other.OUT)\n", encoding="utf-8")
    assert check("Bash", {"command": "python job.py"}, box) == [
        "writes a file at a path made at run time: .write_text() (in job.py)",
        "writes a file at a path made at run time: shutil.copy() (in job.py)"]
    assert check("PowerShell", {"command": "python job.py"}, box) == [
        "writes a file at a path made at run time: .write_text() (in job.py)",
        "writes a file at a path made at run time: shutil.copy() (in job.py)"]
    keeps = ("python - <<'EOF'\nimport tempfile, json, sys\nfrom pathlib import Path\n"
             "d = Path(tempfile.mkdtemp())\n(d / 'a.json').write_text('x')\n"
             "open(sys.argv[0] + '.new', 'r')\nopen(json.load(sys.stdin)['p']).read()\nopen(json.load(sys.stdin)['p'], 'a')\nEOF")
    assert check("Bash", {"command": keeps}, box) == []  # the temp folder is scratch; a read and an append lose nothing


def test_a_write_inside_a_scratch_folder_does_not_ask(box, monkeypatch, tmp_path):
    import os

    assert check("Bash", {"command": "echo hi > dir/full.txt; cp src.txt full.txt"}, box) == [
        "overwrites a file: > full.txt", "overwrites a file: cp full.txt"]
    monkeypatch.setattr(dangerhook, "scratch", lambda: [os.path.join(box, "dir")])
    assert check("Bash", {"command": "echo hi > dir/full.txt; cp src.txt dir"}, box) == []
    assert check("Bash", {"command": "echo hi > dir/full.txt; cp src.txt full.txt"}, box) == ["overwrites a file: cp full.txt"]
    assert check("PowerShell", {"command": "'x' | Set-Content dir\\full.txt"}, box) == []
    (tmp_path / "dir2").mkdir()
    (tmp_path / "dir2" / "full.txt").write_text("data", encoding="utf-8")
    assert check("Bash", {"command": "echo hi > dir2/full.txt"}, box) == ["overwrites a file: > full.txt"]  # dir2 is not dir


def test_the_scratch_folders_are_the_owners_pick():
    import tempfile

    assert dangerhook.OVERWRITE_ASKS is True
    assert dangerhook.scratch() == ["K:/tmp", tempfile.gettempdir()]
