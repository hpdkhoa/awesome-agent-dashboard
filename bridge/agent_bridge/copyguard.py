"""The write block of a run that works in a copy (copies.py; plan 765e20f1 s2; the owner, 2026-11-30: "Block and hash."; a
result's files go to the real folder only by the owner's button, dec:573). Claude Code runs it before every tool call
(PreToolUse); exit 2 refuses the call and its stderr is what the session reads. Standalone, no imports of the bridge: it
starts for every call. Usage: copyguard.py <guard file>, the call as JSON on stdin.

Refused: a file tool on a file inside a real folder (a live file is free); a command that names a real folder, or goes
into it, unless every part of it only reads; a push that skips the hooks. A command that builds the path itself is not
seen here: the hash before and after the run is what shows it.
"""
import json
import os
import re
import sys

READ = {"ls", "dir", "cat", "head", "tail", "wc", "stat", "du", "file", "grep", "egrep", "rg", "diff", "cmp", "type", "sort",
        "sha256sum", "md5sum", "test", "[", "echo", "printf", "pwd", "tree", "less", "realpath", "basename", "dirname",
        "get-content", "gc", "get-childitem", "gci", "select-string", "sls", "test-path", "get-item", "get-filehash",
        "measure-object", "resolve-path", "select-object", "where-object", "format-list", "format-table", "compare-object"}
COPY = {"cp", "copy", "copy-item", "xcopy", "robocopy", "scp", "rsync"}  # allowed when the real folder is only read from
GIT_READ = {"log", "show", "diff", "status", "ls-files", "rev-parse", "blame", "grep", "branch", "cat-file", "rev-list",
            "describe", "shortlog", "ls-tree", "merge-base"}
FILE_TOOLS = {"Edit", "Write", "MultiEdit", "NotebookEdit"}
READ_TOOLS = {"Read", "Grep", "Glob", "LS", "NotebookRead", "TodoWrite", "ToolSearch", "WebSearch", "WebFetch"}


def slashes(s):
    """A path or a command as one spelling: lower case, /, K:/x for /k/x, \\\\?\\ and doubled slashes gone."""
    s = s.replace("\\", "/").lower()
    s = re.sub(r"/{2,}\?/", "", s)
    s = re.sub(r"(?<![:/\w.])/(?:cygdrive/|mnt/)?([a-z])/", r"\1:/", s)
    return re.sub(r"(?<!:)/{2,}", "/", re.sub(r":/{2,}(?=[^/])", ":/", s))


def inside(path, root):
    root = root.rstrip("/")
    return path == root or path.startswith(root + "/")


def names(text, root):
    """The text names the root itself or something in it (not a sibling whose name only starts the same)."""
    return re.search(re.escape(root.rstrip("/")) + r"(?![\w.-]|-)", text) is not None


def without_live(text, live):
    for x in sorted(live, key=len, reverse=True):
        text = re.sub(re.escape(x) + r"(?![\w.-])", "<live>", text)
    return text


def full(p, cwd):
    """The path the call means, links followed, one spelling."""
    p = p.strip().strip("'\"")
    m = re.match(r"^/(?:cygdrive/|mnt/)?([a-zA-Z])(/|$)", p.replace("\\", "/"))
    if os.name == "nt" and m:
        p = m.group(1) + ":/" + p.replace("\\", "/")[m.end():]
    return slashes(os.path.realpath(os.path.join(cwd or ".", os.path.expandvars(os.path.expanduser(p)))))


def words(seg):
    return [w.strip("'\"") for w in re.findall(r"'[^']*'|\"[^\"]*\"|\S+", seg)]


def command_refused(cmd, cwd, roots, live):
    # a relative or ~ path that leads into a real folder is read as its full path
    for w in dict.fromkeys(re.findall(r"[^\s'\"|<>;&()=,]+", cmd)):
        if ".." in w or w.startswith("~") or "$HOME" in w.upper():
            p = full(w, cwd)
            if any(inside(p, r) for r in roots):
                cmd = cmd.replace(w, p)
    flat = without_live(slashes(cmd), live)
    if re.search(r"\bgit\b[^\n;&|]*\bpush\b", flat) and re.search(r"--no-verify|core\.hookspath", flat):
        return "a push that skips the copy's hooks"
    hit = [r for r in roots if names(flat, r)]
    if not hit:
        return ""
    for seg in re.split(r"\|\||&&|[;|\n]|(?<![0-9>])&(?![0-9>])", flat):
        ws = words(seg)
        if not any(names(seg, r) for r in roots):
            continue
        for target in re.findall(r"(?:[0-9&]?>>?)\s*(\S+)", seg):
            if any(names(target, r) for r in roots):
                return "a command that writes into the real folder"
        while ws and (re.match(r"^\w+=", ws[0]) or ws[0] in ("sudo", "env", "time", "command", "(", "{")):
            ws = ws[1:]
        head = os.path.basename(ws[0]).removesuffix(".exe") if ws else ""
        if head == "git":
            rest = ws[1:]
            while rest and rest[0].startswith("-"):
                rest = rest[2:] if rest[0] in ("-c", "-C".lower(), "--git-dir", "--work-tree") else rest[1:]
            verb = rest[0] if rest else ""
            if verb in GIT_READ and not (verb == "branch" and len(rest) > 1 and any(not x.startswith("-") for x in rest[1:])):
                continue
            if verb == "clone" and len(rest) > 2 and not any(names(rest[-1], r) for r in roots):
                continue
            return f"git {verb or ''} on the real folder"
        if head in READ:
            continue
        if head == "find" and not re.search(r"-(delete|exec|execdir|ok|fprint)", seg):
            continue
        if head in COPY:
            to = next((ws[i + 1] for i, w in enumerate(ws[:-1]) if w in ("-destination", "-t", "--target-directory")), None)
            to = to or (ws[2] if head in ("robocopy", "xcopy") and len(ws) > 2 else ws[-1])
            if not any(names(to, r) for r in roots) and not re.search(r"/mir|/mov|--remove-source", seg):
                continue
        return f"{head or 'a command'} on the real folder"
    return ""


def refused(call, guard):
    roots = [slashes(os.path.realpath(r)) for r in guard["real"]] + [slashes(r) for r in guard["real"]]
    roots = list(dict.fromkeys(r.rstrip("/") for r in roots))
    live = [slashes(x) for x in guard.get("live") or []]
    tool, inp, cwd = call.get("tool_name") or "", call.get("tool_input") or {}, call.get("cwd") or guard["copy"]
    if tool in READ_TOOLS:
        return ""
    if tool in FILE_TOOLS:
        p = str(inp.get("file_path") or inp.get("notebook_path") or "")
        for q in (full(p, cwd), slashes(os.path.normpath(os.path.join(cwd, p)))):
            if any(inside(q, r) for r in roots) and q not in live:
                return f"{tool} on {p}"
        return ""
    if tool in ("Bash", "PowerShell"):
        return command_refused(str(inp.get("command") or ""), cwd, roots, live)
    if tool.endswith("__job_start"):
        c = str(inp.get("cwd") or "")
        if c and any(inside(full(c, cwd), r) for r in roots):
            return "a job in the real folder"
        return command_refused(str(inp.get("command") or ""), cwd, roots, live)
    return ""


def main():
    try:
        with open(sys.argv[1], encoding="utf-8") as f:
            guard = json.load(f)
        call = json.loads(sys.stdin.buffer.read().decode("utf-8"))
        why = refused(call, guard)
    except Exception as e:  # a guard that cannot tell refuses: nothing reaches the real folder on a guess
        print(f"The copy's write block could not read this call ({type(e).__name__}: {e}); refused.", file=sys.stderr)
        return 2
    if not why:
        return 0
    pairs = "; ".join(f"{a} -> {b}" for a, b in guard.get("pairs") or [])
    print(f"Refused: {why}. This run works in its own copy; only the owner's button writes to the real folder. Use the copy: "
          f"{pairs}. Reading the real folder is free.", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
