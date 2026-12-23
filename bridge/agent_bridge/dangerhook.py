"""The money and delete gate (the owner, 2026-12-15: "như những gì đụng đến tiền, xóa dữ liệu, những data quan trọng
thì phải hỏi tôi trước"; then "có, list hành động tốn tiền tính sau" to "Hook chặn hành động tiền và xoá: hỏi anh qua
inbox, áp cho cả Claude lẫn job_start").

A Claude Code PreToolUse hook (~/.claude/settings.json, matcher Bash|PowerShell|mcp__agent-inbox__job_start). It reads
the tool call on stdin. A command that deletes data (DELETE_RULES) or spends money (MONEY_RULES, the owner's list comes
later) answers permissionDecision "ask", in every permission mode, auto included:
- a dashboard run (claude -p --permission-prompt-tool inbox_approve): the question goes to the owner's inbox, and only
  the owner's Allow runs it; no answer in time is a deny (inbox.approval_reply)
- a session in a terminal or the Claude app: the owner's own permission prompt
Anything else gets no answer from this hook, so the normal permission rules decide. The hook never allows a call by
itself, and a broken input never blocks: it answers nothing and exits 0.

Auto delete (the owner, 2026-12-18, picked "B. Auto mode skips the delete gate", note "and the auto delete is a toggle
I can switch on and off"): when the session runs in auto mode (the event's permission_mode) and the toggle
meta/runs autoDelete is on (the Runs tab, read live from the dashboard's local database on every call), a delete is
not asked: Claude Code's own auto check decides it. Money and outward actions (a hand deploy, a merge) are still asked. Toggle off, a manual session, or a database
that cannot be read: the gate asks as before.

Run: python -m agent_bridge.dangerhook (no package import beyond the standard library, so it starts fast).
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
import sys
from pathlib import Path

DB = Path(os.path.expanduser("~")) / ".awesome-agent-dashboard" / "data.sqlite"

# (why, pattern). Each pattern is searched in the command with the git commit message taken out.
_W = r"(?<![\w.\-/\\])"  # the start of a word, not inside a path or a longer name
_E = r"(?![\w\-])"
DELETE_RULES: list[tuple[str, re.Pattern]] = [(why, re.compile(p, re.I | re.M)) for why, p in [
    ("deletes files", _W + r"(rm|rmdir|unlink|shred|del|erase|rd|ri|Remove-Item|Clear-Content|Clear-RecycleBin)" + _E),
    ("deletes files (code)", r"shutil\.rmtree|os\.(remove|unlink|rmdir|removedirs)\s*\(|\.unlink\s*\(|\.rmdir\s*\(|rmSync|"
                             r"unlinkSync|rmdirSync|\brimraf\b|fs(\.promises)?\.(rm|unlink|rmdir)\s*\(|"
                             r"\[(System\.)?IO\.(File|Directory)\]::Delete"),
    ("throws away git work", r"\bgit\b[^\n|;&]*?\s(reset\s+--hard|clean\s+-\w*[fdx]|branch\s+-D\b|branch\s+--delete|"
                             r"checkout\s+(-f\b|--\s|\.\s*$)|restore\b|stash\s+(drop|clear)|filter-branch|filter-repo|"
                             r"worktree\s+remove|update-ref\s+-d|tag\s+-d|reflog\s+expire|gc\s+--prune|rm\b)"),
    ("rewrites or deletes on the remote", r"\bgit\b[^\n|;&]*?\spush\b[^\n|;&]*?(\s--force\b|\s-f\b|\s--force-with-lease|"
                                          r"\s--delete\b|\s-d\b|\s\+\S|\s:\S|\s--mirror\b|\s--prune\b)"),
    ("deletes on GitHub", r"\bgh\s+(repo|release|gist|secret|variable|run|cache|label|ruleset|project|issue|pr)\s+"
                          r"(delete|close|lock)\b|\bgh\s+api\b[^\n]*(-X\s*DELETE|--method\s+DELETE)"),
    ("deletes database rows", r"\b(DROP\s+(TABLE|DATABASE|SCHEMA|INDEX|VIEW|COLLECTION)|TRUNCATE(\s+TABLE)?\s+\w|"
                              r"DELETE\s+FROM)\b|\.drop\(\)|\.delete_many\(|deleteMany\("),
    ("deletes in the cloud", r"\bwrangler\b[^\n]*\s(delete|rm)\b|\bfirebase\s+[\w:]*(delete|disable|destroy)|"
                             r"\bgcloud\b[^\n]*\s(delete|remove)\b|\bcft\s+remove\b|\bcloudflared\s+tunnel\s+(delete|cleanup)\b|"
                             r"\bnpm\s+unpublish\b|\baws\b[^\n]*\s(rm|rb|delete-\w+)\b|\bterraform\s+destroy\b"),
    ("an HTTP DELETE", r"(-X|--request)\s*['\"]?DELETE\b|method\s*[:=]\s*['\"]DELETE['\"]|Invoke-RestMethod[^\n]*-Method\s+Delete"),
    ("deletes containers or models", r"\bdocker\s+(rm|rmi|(volume|image|container|network|system|builder)\s+(rm|prune))\b|"
                                     r"\bollama\s+rm\b|\bpodman\s+(rm|rmi)\b"),
    ("wipes a disk", r"\bformat(\.com)?\s+[a-z]:|\bdiskpart\b|\bmkfs\b|\bdd\b[^\n]*\bof=|\bcipher\s+/w\b|Format-Volume|Clear-Disk"),
    # The rows of the report "what the list lets pass today" (the owner, 2026-12-23: "add and prevent them"). A write
    # over a file that holds data (> file, mv, cp, Set-Content, Move-Item -Force, open(file, "w"), os.replace) is not
    # a pattern: cmdcheck.py asks the disk whether the target is there, under the reason "overwrites a file"; that
    # one look is switched by OVERWRITE_ASKS below and leaves the scratch folders out.
    ("deletes files (find or sync)", _W + r"find\b[^\n|;&]*\s-delete\b|" + _W + r"rsync\b[^\n|;&]*\s--(delete|del\b|remove-source-files)|"
                                     + _W + r"robocopy(\.exe)?\b[^\n|;&]*\s/(MIR|PURGE|MOVE?)\b"),
    ("empties a file", _W + r"truncate\s+-"),
    ("changes every database row", r"\bUPDATE\s+[\w.\"`\[\]]+\s+SET\b(?![^;]*?\bWHERE\b)"),
    ("deletes in a cluster", r"\bkubectl\b[^\n|;&]*\sdelete\b"),
    ("removes installed packages", r"\bpip[\d.]*\s+uninstall\b|\bnpm\s+(uninstall|remove|rm|un|r)\b"),
    ("stops a process", _W + r"(kill|pkill|killall|taskkill|Stop-Process|spps)" + _E + r"(?!\s+-0\b)"),
    ("rewrites git history", r"\bgit\b[^\n|;&]*?\s(rebase\b(?!\s+--(abort|continue|skip|quit)\b)|commit\b[^\n|;&]*?\s--amend\b)"),
]]

# Where a command starts: the line's start, after ; & | ( {, or after a runner word. A money or outward rule that names
# a program is searched only there, since these are asked in every mode: "wrangler deploy" inside a note, a sed
# pattern or a log line must not hold an unattended run. In a Bash command the text gate reads these rules with the
# here-documents' text taken out (a line of a note may start with the words); the parse still reads a here-document
# that is run (python, bash) as code.
_C = r"(?:^\s*|[;&|({]\s*)(?:(?:npx|bunx|sudo|exec|env|call|node|then|do)\s+(?:-\S+\s+)*)?(?:[\w./\\:-]*[/\\])?"
AT_COMMAND = {"deploys by hand", "merges a pull request", "starts paid cloud machines"}  # the rules that start with _C
_DOC = re.compile(r"<<-?\s*(['\"]?)(\w+)\1[^\n]*\n.*?\n[ \t]*\2[ \t]*(?=\n|$)", re.S)  # a here-document with its text

# A write over a file that holds data, found by cmdcheck.py on the disk. On 14 days of the owner's real commands
# every such write would ask on 1,845 of 12,377 (15%), 1,061 of them only in K:/tmp. The owner picked its range
# (2026-12-23, question b1d470b797f64730b10c: "A. Ask outside scratch only"): it asks, except when the file is
# inside a scratch folder, K:/tmp or the temp folder. A Python write whose path is made at run time asks too
# (2026-12-23, question dff0c87f357e4c8c9cb0: "A. Ask when the path is not known"), with its own reason.
OVERWRITE_ASKS = True


def scratch() -> list[str]:
    import tempfile

    return ["K:/tmp", tempfile.gettempdir()]

# Money (2026-12-15: "list hành động tốn tiền tính sau"; these two rows from the report of 2026-12-23: "add and
# prevent them"). Same shape as DELETE_RULES. The payment hosts are the ones known by name; the owner's own list of
# paid services still comes from him.
MONEY_RULES: list[tuple[str, re.Pattern]] = [(why, re.compile(p, re.I | re.M)) for why, p in [
    ("calls a payment API", r"\bapi\.stripe\.com\b|\bapi(-m)?\.(sandbox\.)?paypal\.com\b|\bconnect\.squareup\.com\b|"
                            r"\b[\w-]+\.adyen\.com\b|\bapi\.braintreegateway\.com\b"),
    ("starts paid cloud machines", _C + r"(aws\s+ec2\s+run-instances|gcloud\s+compute\s+instances\s+create|az\s+vm\s+create)\b"),
]]

# Outward actions that cannot be taken back, from the same report. Asked in every mode like money: the auto delete
# toggle does not skip them. A hand deploy is also the owner's standing rule (2026-12-19: "never do this, only push
# to github").
OUTWARD_RULES: list[tuple[str, re.Pattern]] = [(why, re.compile(p, re.I | re.M)) for why, p in [
    ("deploys by hand", _C + r"(wrangler(\.cmd)?\b[^\n|;&]*\s(deploy|publish)|firebase(\.cmd)?\s+deploy)\b"),
    ("merges a pull request", _C + r"gh(\.exe)?\s+pr\s+merge\b"),
]]
def _kinds():
    return (("money", MONEY_RULES), ("outward", OUTWARD_RULES), ("delete", DELETE_RULES))

# a git commit message is text, not a command: "remove the rm call" must not ask
_MSG = re.compile(r"""(\bgit\b[^\n]*?\bcommit\b[^\n]*?)\s(-m|--message)(\s+|=)("(?:[^"\\]|\\.)*"|'[^']*'|\$\(cat\s+<<-?'?(\w+)'?.*?^\5\s*\))""",
                  re.S | re.M)
_HEREDOC = re.compile(r"@'\r?\n.*?\r?\n'@", re.S)  # a PowerShell here-string given to git commit -m


def _plain(cmd: str) -> str:
    cmd = _MSG.sub(lambda m: m.group(1), cmd)
    if re.search(r"\bgit\b[^\n]*\bcommit\b", cmd):
        cmd = _HEREDOC.sub("", cmd)
    return cmd


def check(tool: str, tool_input: dict, cwd: str = "") -> list[str]:
    """The reasons this call must be asked; empty when none. First the text gate: each rule searched in the command
    as written. Then the parse check (cmdcheck.py; the owner, 2026-12-23: "I need the text gate check and the AST
    check build up now"): the same rules on what the shell or Python would really run, through quotes, variables,
    wrappers, script files and Python aliases. The parse only adds reasons; an error in it adds none."""
    cmd = str((tool_input or {}).get("command") or "")
    if not cmd.strip():
        return []
    text = _plain(cmd)
    out = []
    bare = text if tool == "PowerShell" else _DOC.sub("\n", text)
    for kind, rules in _kinds():
        for why, rx in rules:
            m = rx.search(bare if why in AT_COMMAND else text)
            if m:
                out.append(f"{'' if kind == 'delete' else kind + ': '}{why}: {m.group(0).strip()[:60]}")
    try:  # one parse for every list; a money or outward rule's reason keeps its mark
        from .cmdcheck import parse_check

        both = [(("" if kind == "delete" else kind + ": ") + why, rx) for kind, rules in _kinds() for why, rx in rules]
        more = parse_check("PowerShell" if tool == "PowerShell" else "Bash", text, both, cwd, OVERWRITE_ASKS, scratch())
    except Exception:  # noqa: BLE001: the parse never blocks and never hides the text gate's answer
        more = []
    label = lambda w: w.rsplit(": ", 1)[0]  # noqa: E731: "money: deletes files" of "money: deletes files: rm"
    seen = {label(w) for w in out}
    for w in more:
        if label(w) in seen and " (in " not in w and "(encoded)" not in w:
            continue  # the text gate already asks for this rule
        if w not in out:
            out.append(w)
    return out


def auto_delete_on(db: Path | None = None) -> bool:
    """The owner's toggle meta/runs autoDelete, read now; off when the database cannot be read."""
    try:
        con = sqlite3.connect(f"file:{(db or DB).as_posix()}?mode=ro", uri=True, timeout=2)
        try:
            row = con.execute("select data from docs where path='meta/runs'").fetchone()
        finally:
            con.close()
        return bool(row and json.loads(row[0]).get("autoDelete") is True)
    except Exception:
        return False


def answer(event: dict, db: Path | None = None) -> dict | None:
    tool = str(event.get("tool_name") or "")
    if tool not in ("Bash", "PowerShell") and not tool.endswith("job_start"):
        return None
    why = check(tool, event.get("tool_input") or {}, str(event.get("cwd") or ""))
    if why and event.get("permission_mode") == "auto" and auto_delete_on(db):
        why = [w for w in why if w.startswith(("money:", "outward:"))]
    if not why:
        return None
    return {"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "ask",
        "permissionDecisionReason": ("The owner's rule (2026-12-15): money and deletes are asked first. "
                                     + "; ".join(why))}}


def main() -> int:
    try:
        event = json.loads(sys.stdin.buffer.read().decode("utf-8", "replace") or "{}")
        out = answer(event)
    except Exception:
        return 0  # never block on a broken input; the normal rules decide
    if out:
        sys.stdout.write(json.dumps(out, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
