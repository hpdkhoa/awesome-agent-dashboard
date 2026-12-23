"""The parse check of the money and delete gate (the owner, 2026-12-23: "can do an AST check or something like that
idea?", then "So I need the text gate check and the AST check build up now. When done push it").

The text gate (dangerhook.py) searches its patterns in the command as it is written. A command can hide a listed
word from that search: quotes inside the word (r""m), a backslash (\\rm), a full path (/bin/rm), a variable
(X=rm; $X), a wrapper (bash -c, eval, env), a script file, or Python code that reaches the call by another name
(from os import remove as r). This module reads the command's structure instead and gives the same rules what the
shell or Python would really run. It adds asks; it never takes one away, and it holds no list of its own:

- Shell (Bash, job_start): the command is split into simple commands (shlex, operators kept). In each one quotes are
  removed, variables set in the same command are filled in, a leading path is cut to the program's name and wrappers
  (sudo, env, command, nohup, time, timeout, xargs, exec) are stepped over; the rules are searched in that plain form.
  A command given as text is read the same way, 3 levels deep: bash/sh/zsh -c, eval, ssh's command, $(...) and
  backticks, and a here-document.
- PowerShell: backticks inside words are removed and the rules searched again; -EncodedCommand is decoded and read.
- Python (python -c, a here-document to python or to a .py file, a .py file the command runs): the code is parsed
  (ast). Names are followed through imports and aliases; a call that the list's "deletes files (code)" rule names
  (os.remove, os.unlink, os.rmdir, os.removedirs, shutil.rmtree, any .unlink() .rmdir() .rmtree()) asks. A shell
  command given as a text to os.system, os.popen or subprocess.* is read as a shell command.
- A script file the command runs (python x.py, bash x.sh, ./x.sh, source x, node x.js, pwsh -File x.ps1), when it
  exists and is under MAX_FILE bytes: a .py file is parsed, any other one gets the text rules.
- What no reader can know before the run asks with that reason: a command name that is a variable or a substitution
  with no value in the command, eval of a variable, text decoded and piped into a shell (base64 -d | sh), Invoke-
  Expression, and in Python exec/eval of a value, getattr on os or shutil with a built name, __import__ of a built
  name.

Limits, said plainly: a value made at run time (a path read from a file, a name from the network) is not seen; a
script file that does not exist yet when the hook runs is read only if the same command writes it by a here-document;
only Python is parsed as code, other languages get the text rules. Standard library only; any error here gives no
answer, so the text gate decides alone.
"""

from __future__ import annotations

import ast
import base64
import os
import re
import shlex
from pathlib import Path

MAX_FILE = 1_000_000  # bytes of a script file that is read
MAX_DEPTH = 3
WRAPPERS = {"sudo", "env", "command", "nohup", "time", "exec", "builtin", "nice", "stdbuf", "winpty",
            "do", "then", "else", "elif", "if", "while", "until", "!", "{"}  # and the shell's own words before a command
SHELLS = {"bash", "sh", "zsh", "dash", "ksh"}
PYTHONS = re.compile(r"^(python[\d.]*|py|pypy[\d.]*)(\.exe)?$", re.I)
PWSH = re.compile(r"^(pwsh|powershell)(\.exe)?$", re.I)
OPS = {";", "&&", "||", "|", "&", "|&", "(", ")", "{", "}", "\n", ";;"}
SCRIPT_EXT = (".sh", ".bash", ".ps1", ".js", ".mjs", ".cjs", ".ts", ".bat", ".cmd", ".pl", ".rb")
SHELL_EXT = (".sh", ".bash", ".ps1", ".bat", ".cmd", "")  # files whose words are commands; "" is no extension
# the rule that lists command words (rm, del, rd): in a code file (.js, .rb) those are names, not commands, so that
# one rule is searched only in shell files; the hook names it, this module holds no list
WORD_RULES = {"deletes files", "stops a process"}
_VAR = re.compile(r"\$(\w+)|\$\{(\w+)\}")
_SUBST = re.compile(r"\$\(|`")
_HEREDOC = re.compile(r"<<-?\s*(['\"]?)(\w+)\1[^\n]*\n(.*?)\n[ \t]*\2[ \t]*(?=\n|$)", re.S)
_ASSIGN = re.compile(r"^(\w+)=(.*)$", re.S)

# Python calls the list's "deletes files (code)" rule names, as (module, name); and method names that delete on any
# object. remove alone is not here: list.remove and set.remove are not deletes.
PY_CALLS = {("os", "remove"), ("os", "unlink"), ("os", "rmdir"), ("os", "removedirs"), ("shutil", "rmtree")}
PY_METHODS = {"unlink", "rmdir", "rmtree", "removedirs"}
PY_SHELL = {("os", "system"), ("os", "popen"), ("subprocess", "run"), ("subprocess", "call"), ("subprocess", "Popen"),
            ("subprocess", "check_call"), ("subprocess", "check_output"), ("subprocess", "getoutput"),
            ("subprocess", "getstatusoutput")}
PY_GUARDED = {"os", "shutil", "subprocess", "pathlib"}


class Found(list):
    """The reasons, each once, in the order found."""

    def add(self, why: str) -> None:
        if why not in self:
            self.append(why)


def _rules_hit(text: str, rules, out: Found, where: str = "") -> None:
    for why, rx in rules:
        m = rx.search(text)
        if m:
            out.add(f"{why}: {m.group(0).strip()[:60]}{where}")


# ---- Python ----------------------------------------------------------------------------------------------------
def _dotted(node, names: dict) -> tuple[str, str] | None:
    """(module, name) a call's function stands for, through the imports and aliases seen; None when not known."""
    if isinstance(node, ast.Name):
        v = names.get(node.id)
        return v if isinstance(v, tuple) else None
    if isinstance(node, ast.Attribute):
        base = node.value
        if isinstance(base, ast.Name) and isinstance(names.get(base.id), str):
            return names[base.id], node.attr
        if isinstance(base, ast.Attribute) and isinstance(base.value, ast.Name) and names.get(base.value.id) == "os" \
                and base.attr == "path":
            return "os.path", node.attr
        if isinstance(base, ast.Call) and isinstance(base.func, ast.Name) and base.func.id == "__import__" and base.args \
                and _const(base.args[0]) is not None:
            return _const(base.args[0]).split(".")[0], node.attr
    return None


def _const(node) -> str | None:
    """A text the code writes in pieces, put together: "a" + "b", an f-string of fixed parts, "".join([...])."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        left, right = _const(node.left), _const(node.right)
        return left + right if left is not None and right is not None else None
    if isinstance(node, ast.JoinedStr):
        parts = [_const(v.value if isinstance(v, ast.FormattedValue) else v) for v in node.values]
        return "".join(parts) if all(x is not None for x in parts) else None
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "join" and len(node.args) == 1 \
            and isinstance(node.args[0], (ast.List, ast.Tuple)):
        sep, parts = _const(node.func.value), [_const(e) for e in node.args[0].elts]
        return sep.join(parts) if sep is not None and all(x is not None for x in parts) else None
    return None


def _literal(node) -> str | None:
    """A command given to os.system or subprocess as one text or as a list of texts, as a shell line."""
    one = _const(node)
    if one is not None:
        return one
    if isinstance(node, (ast.List, ast.Tuple)) and node.elts:
        parts = [_const(e) for e in node.elts]
        if all(x is not None for x in parts):
            return " ".join(shlex.quote(x) for x in parts)
    return None


def python_code(code: str, rules, out: Found, depth: int = 0, where: str = "", cwd: str = "",
                argv: list | None = None, file: str | None = None) -> None:
    try:
        tree = ast.parse(code)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return
    names: dict = {}  # a local name -> a module's name (str) or (module, function)
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            for a in n.names:
                names[a.asname or a.name.split(".")[0]] = a.name.split(".")[0] if not a.asname else a.name
        elif isinstance(n, ast.ImportFrom) and n.module:
            for a in n.names:
                names[a.asname or a.name] = (n.module.split(".")[0], a.name)
    for n in ast.walk(tree):  # x = os.remove, rm = shutil.rmtree, o = os
        if isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name):
            got = _dotted(n.value, names)
            if got:
                names[n.targets[0].id] = got
            elif isinstance(n.value, ast.Name) and n.value.id in names:
                names[n.targets[0].id] = names[n.value.id]
    consts = _py_consts(tree)
    consts.argv, consts.file = argv, file
    for n in ast.walk(tree):
        if not isinstance(n, ast.Call):
            continue
        f = n.func
        got = _dotted(f, names)
        try:
            _py_writes(n, f, got, names, consts, out, where, cwd)
        except Exception:  # noqa: BLE001: the overwrite look never stops the list's own checks
            pass
        if got in PY_CALLS:
            out.add(f"deletes files (code): {got[0]}.{got[1]}(){where}")
        elif isinstance(f, ast.Attribute) and f.attr in PY_METHODS:
            out.add(f"deletes files (code): .{f.attr}(){where}")
        elif got in PY_SHELL and n.args:
            text = _literal(n.args[0])
            if text is not None:
                shell(text, rules, out, depth + 1, where, cwd)
        elif isinstance(f, ast.Name) and f.id in ("exec", "eval") and f.id not in names and n.args:
            code_text = _const(n.args[0])
            if code_text is not None:
                python_code(code_text, rules, out, depth + 1, where, cwd)
            elif not isinstance(n.args[0], ast.Constant):
                out.add(f"runs code built at run time: {f.id}(){where}")
        elif isinstance(f, ast.Name) and f.id == "getattr" and len(n.args) >= 2:
            base, attr = n.args[0], _const(n.args[1])
            mod = names.get(base.id) if isinstance(base, ast.Name) else None
            if not isinstance(mod, str):
                continue
            if attr is None and mod.split(".")[0] in PY_GUARDED:
                out.add(f"runs code built at run time: getattr({mod}, ...){where}")
            elif (mod, attr) in PY_CALLS:
                out.add(f"deletes files (code): {mod}.{attr}(){where}")
        elif isinstance(f, ast.Name) and f.id == "__import__" and n.args and _const(n.args[0]) is None:
            out.add(f"runs code built at run time: __import__(){where}")


# ---- overwrites -------------------------------------------------------------------------------------------------
# A write over a file that holds data loses that data with no delete word in the command (the owner, 2026-12-23, on
# the report of what the list lets pass: "add and prevent them"). No pattern can tell "> out.log" that makes a new
# file from one that empties an old one, so this look asks the disk: the target is worked out as the shell, PowerShell
# or Python would (quotes off, variables of the same command filled, the folder followed through cd) and the call asks
# only when that file is there now and is not empty, when the hook turns the look on (its OVERWRITE_ASKS) and the file
# is outside the hook's scratch folders (the owner, 2026-12-23: "A. Ask outside scratch only"); what is found is
# counted in `hits` either way. A target that cannot be known before the run (a shell variable with
# no value, a glob, a Python value read from a file, another module or a function's argument) is not asked; it is counted in `unknown` so a measure can say how many there are.
OVER = "overwrites a file"
# A Python write whose path no reader can know before the run (a value of another module, a file read at run time, a
# function's argument) asks with this reason (the owner, 2026-12-23, question dff0c87f357e4c8c9cb0: "A. Ask when
# the path is not known"): the gate cannot tell whether a file with data is there, or whether it is in scratch.
BLIND = "writes a file at a path made at run time"
unknown: list[str] = []
hits: list[tuple[str, str]] = []  # (how, full path) of each write over a file of the last parse; for measures only
asks = [False]  # whether such a write asks: the hook's OVERWRITE_ASKS, set by parse_check for its parse
skip_under: list[str] = []  # the hook's scratch folders: a write over a file inside one is not asked


def _asked(full: str) -> bool:
    """Whether a write over this file asks: the look is on and the file is not inside a scratch folder."""
    if not asks[0]:
        return False
    here = os.path.normcase(os.path.normpath(full))
    for root in skip_under:
        r = os.path.normcase(os.path.normpath(root))
        if r and (here == r or here.startswith(r.rstrip("\\/") + os.sep)):
            return False
    return True
_NOWHERE = {"nul", "$null", "con", "-"}
_DRIVE = re.compile(r"^/([a-zA-Z])(?:/(.*))?$")
_REDIR = re.compile(r"^(?:\d*|&)>\|?(?![>&(])(.*)$", re.S)


def _unknowable(path: str) -> bool:
    return "$" in path or "`" in path


def _resolve(path: str, cwd: str) -> str | None:
    """The full path of a target as this machine sees it; None for a device (/dev/null, NUL) or a place not known."""
    p = path.strip()
    if not p or p.lower() in _NOWHERE or p.startswith(("/dev/", "/proc/")):
        return None
    if p == "~" or p.startswith(("~/", "~\\")):
        p = os.path.expanduser("~") + p[1:]
    if os.name == "nt" and p.startswith("/"):  # Git Bash: /k/x is K:/x, /tmp is the user's temp folder
        m = _DRIVE.match(p)
        if m:
            p = f"{m.group(1)}:/{m.group(2) or ''}"
        elif p == "/tmp" or p.startswith("/tmp/"):
            p = (os.environ.get("TEMP") or os.environ.get("TMP") or "") + p[4:]
            if p.startswith("/"):
                return None
        else:
            return None
    if not os.path.isabs(p):
        if not cwd:
            return None
        p = os.path.join(cwd, p)
    return os.path.normpath(p)


def _holds_data(full: str | None) -> bool:
    try:
        return bool(full) and os.path.isfile(full) and os.path.getsize(full) > 0
    except OSError:
        return False


def _over(path: str, cwd: str, out: Found, how: str, where: str = "", code: bool = False) -> None:
    """One write to `path`: asks when that file is there with data in it."""
    label = OVER + (" (code)" if code else "")
    if _unknowable(path) or any(c in path for c in "*?"):
        unknown.append(f"{how} {path}")
        return
    full = _resolve(path, cwd)
    if _holds_data(full):
        hits.append((how, full))
        if _asked(full):
            out.add(f"{label}: {how} {os.path.basename(full)}{where}")


def _over_copy(srcs: list[str], dest: str, cwd: str, out: Found, how: str, where: str = "", code: bool = False) -> None:
    """A copy or a move of srcs to dest: asks when dest is a file with data, or a folder that already holds a file
    by a source's name."""
    import glob

    if _unknowable(dest):
        unknown.append(f"{how} {dest}")
        return
    full = _resolve(dest, cwd)
    if not full or not os.path.isdir(full):
        _over(dest, cwd, out, how, where, code)
        return
    label = OVER + (" (code)" if code else "")
    for s in srcs:
        if _unknowable(s):
            unknown.append(f"{how} {s} -> {dest}")
            continue
        sf = _resolve(s, cwd)
        if not sf:
            continue
        names = [os.path.basename(x) for x in glob.glob(sf)[:500]] if any(c in s for c in "*?[") \
            else [os.path.basename(sf.rstrip("/\\"))]
        for nm in names:
            if _holds_data(os.path.join(full, nm)):
                hits.append((how, os.path.join(full, nm)))
                if _asked(os.path.join(full, nm)):
                    out.add(f"{label}: {how} onto {nm}{where}")
                return


def _shell_redirects(raw: list[str], words: list[str], env: dict, cwd: str, out: Found, where: str) -> list[str]:
    """Each > target of one simple command is looked at; the words come back without the redirects, so mv and cp
    read only their own arguments. >> adds to a file and >&2 names a stream: neither is a write over a file."""
    keep, skip = [], False
    for x, rw in enumerate(raw):
        if skip:
            skip = False
            continue
        m = _REDIR.match(rw)
        if m is None:
            other = re.match(r"^(?:\d*<<?<?|\d*>>|&>>|\d*>&)(.*)$", rw, re.S)
            if other is None:
                keep.append(words[x])
            elif not other.group(1) and not rw.endswith(">&"):
                skip = True  # the next word is this redirect's file
            continue
        target = m.group(1)
        if not target:
            if x + 1 >= len(raw):
                continue
            target, skip = raw[x + 1], True
        plain, live = _unquote(target)
        if live:
            plain = _fill(plain, env)[0]
        _over(plain, cwd, out, ">", where)
    return keep


def _shell_copy(prog: str, args: list[str], cwd: str, out: Found, where: str) -> None:
    flags, paths, into, rest = [], [], None, False
    it = iter(args)
    for a in it:
        if rest or not a.startswith("-") or a == "-":
            paths.append(a)
        elif a == "--":
            rest = True
        elif a in ("-t", "--target-directory"):
            into = next(it, None)
        elif a.startswith("--target-directory="):
            into = a.split("=", 1)[1]
        else:
            flags.append(a)
    if any(f in ("--no-clobber", "--update=none") or (not f.startswith("--") and "n" in f[1:]) for f in flags):
        return  # -n never writes over a file
    if into is None and len(paths) >= 2:
        into, paths = paths[-1], paths[:-1]
    if into and paths:
        _over_copy(paths, into, cwd, out, prog, where)


# Python: a call that opens a file for writing from its start, or puts a file in another one's place
PY_PLACE = {("os", "replace"), ("os", "rename"), ("shutil", "move"), ("shutil", "copy"), ("shutil", "copy2"),
            ("shutil", "copyfile")}
PY_PATH = {("pathlib", "Path"), ("pathlib", "PurePath"), ("pathlib", "WindowsPath"), ("pathlib", "PosixPath")}


class _Consts(dict):
    """A name the code gives one value -> that value's node. multi: a name given a few values (several plain
    assignments, or a for loop over a written list) -> those nodes. argv, file: the script's arguments and its own
    path, when the command shows them."""
    multi: dict = {}
    argv: list | None = None
    file: str | None = None


MAX_PATHS = 8  # the most values one target is followed through


def _py_consts(tree) -> _Consts:
    """What the code alone says a name holds: out = "K:/tmp/a.json" then open(out, "w") is a known target; so is
    each value of a name written two or three times, and each item of for name in ("a.json", "b.json")."""
    vals: dict[str, list] = {}
    bad: set[str] = set()
    for n in ast.walk(tree):
        targets = []
        if isinstance(n, ast.Assign):
            if len(n.targets) == 1 and isinstance(n.targets[0], ast.Name):
                vals.setdefault(n.targets[0].id, []).append(n.value)
                continue
            targets = list(n.targets)
        elif isinstance(n, (ast.For, ast.AsyncFor, ast.comprehension)):
            if isinstance(n.target, ast.Name) and isinstance(n.iter, (ast.Tuple, ast.List)) and n.iter.elts:
                vals.setdefault(n.target.id, []).extend(n.iter.elts)
                continue
            targets = [n.target]
        elif isinstance(n, (ast.AugAssign, ast.AnnAssign, ast.NamedExpr)):
            targets = [n.target]
        elif isinstance(n, ast.arg):
            bad.add(n.arg)
        elif isinstance(n, ast.withitem) and n.optional_vars is not None:
            targets = [n.optional_vars]
        elif isinstance(n, (ast.Global, ast.Nonlocal)):
            bad.update(n.names)
        for t in targets:
            for nm in ast.walk(t):
                if isinstance(nm, ast.Name) and isinstance(nm.ctx, ast.Store):
                    bad.add(nm.id)
    one = _Consts({k: v[0] for k, v in vals.items() if k not in bad and len(v) == 1})
    one.multi = {k: v for k, v in vals.items() if k not in bad and 1 < len(v) <= MAX_PATHS}
    return one


def _each(parts: list[list[str]], join) -> list[str]:
    """Every way to put one value of each part together, MAX_PATHS at most; none when a part has no value."""
    out = [""]
    first = True
    for vals in parts:
        if not vals:
            return []
        out = [v if first else join(a, v) for a in out for v in vals][:MAX_PATHS]
        first = False
    return [] if first else out


def _py_paths(node, consts, names: dict, depth: int = 0) -> list[str]:
    """The paths an expression can stand for when the code and the command line fix them; none when the value is
    made at run time (read from a file, another module, the network, a function's argument)."""
    if depth > 8 or node is None:
        return []
    text = _const(node)
    if text is not None:
        return [text]
    go = lambda x: _py_paths(x, consts, names, depth + 1)  # noqa: E731
    multi, argv, file = getattr(consts, "multi", {}), getattr(consts, "argv", None), getattr(consts, "file", None)
    if isinstance(node, ast.Name):
        if node.id in consts:
            return go(consts[node.id])
        if node.id in multi:
            return [p for v in multi[node.id] for p in go(v)][:MAX_PATHS]
        return [file] if node.id == "__file__" and file else []
    if isinstance(node, ast.JoinedStr):
        parts = []
        for v in node.values:
            if isinstance(v, ast.FormattedValue):
                parts.append(go(v.value) if v.format_spec is None and v.conversion == -1 else [])
            else:
                parts.append(go(v))
        return _each(parts, lambda a, b: a + b)
    if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Div, ast.Add)):
        return _each([go(node.left), go(node.right)], os.path.join if isinstance(node.op, ast.Div) else lambda a, b: a + b)
    if isinstance(node, ast.Subscript):
        at = node.slice.value if isinstance(node.slice, ast.Constant) and isinstance(node.slice.value, int) else None
        base = node.value
        if at is None:
            return []
        if _dotted(base, names) == ("sys", "argv"):
            return [argv[at]] if argv is not None and -len(argv) <= at < len(argv) else []
        if isinstance(base, ast.Attribute) and base.attr == "parents" and at >= 0:
            out = go(base.value)
            for _ in range(at + 1):
                out = [os.path.dirname(x) for x in out]
            return out
        return []
    if isinstance(node, ast.Attribute):
        if node.attr in ("parent", "name", "stem", "suffix"):
            pick = {"parent": os.path.dirname, "name": os.path.basename,
                    "stem": lambda x: os.path.splitext(os.path.basename(x))[0],
                    "suffix": lambda x: os.path.splitext(x)[1]}[node.attr]
            return [pick(x) for x in go(node.value)]
        return []
    if isinstance(node, ast.Call):
        f, got = node.func, _dotted(node.func, names)
        args = [go(a) for a in node.args]
        if node.keywords or any(isinstance(a, ast.Starred) for a in node.args):
            return []
        if got in PY_PATH or got == ("os.path", "join"):
            return _each(args, os.path.join)
        if got in (("tempfile", "mkdtemp"), ("tempfile", "gettempdir")):  # a folder made now inside the temp folder
            import tempfile

            return [os.path.join(tempfile.gettempdir(), "made-at-run-time") if got[1] == "mkdtemp" else tempfile.gettempdir()]
        if got in (("os.path", "abspath"), ("os.path", "realpath"), ("os.path", "expanduser"), ("os.path", "normpath"),
                   ("os", "fspath")) or (isinstance(f, ast.Name) and f.id == "str" and "str" not in names):
            return args[0] if len(args) == 1 else []
        if got in (("os.path", "dirname"), ("os.path", "basename")) and len(args) == 1:
            return [(os.path.dirname if got[1] == "dirname" else os.path.basename)(x) for x in args[0]]
        if isinstance(f, ast.Attribute) and got is None:
            base = go(f.value)
            if f.attr in ("resolve", "absolute", "expanduser", "as_posix", "__str__", "__fspath__") and not args:
                return base
            if f.attr == "joinpath":
                return _each([base, *args], os.path.join)
            if f.attr == "with_name" and len(args) == 1:
                return _each([[os.path.dirname(x) for x in base], args[0]], os.path.join)
            if f.attr == "with_suffix" and len(args) == 1:
                return _each([[os.path.splitext(x)[0] for x in base], args[0]], lambda a, b: a + b)
    return []


def _py_arg(n: ast.Call, at: int, name: str):
    if len(n.args) > at:
        return n.args[at]
    return next((k.value for k in n.keywords if k.arg == name), None)


def _py_writes(n: ast.Call, f, got, names: dict, consts, out: Found, where: str, cwd: str) -> None:
    def not_known(how: str) -> None:
        unknown.append(f"{how} (python)")
        if asks[0]:
            out.add(f"{BLIND}: {how}{where}")

    def look(target, how: str) -> None:
        paths = _py_paths(target, consts, names)
        if not paths:
            not_known(how)
        for path in paths:
            _over(path, cwd, out, how, where, code=True)

    def mode_of(at: int) -> str:
        node = _py_arg(n, at, "mode")
        return "r" if node is None else (_const(node) or "")

    if (isinstance(f, ast.Name) and f.id == "open" and "open" not in names) or got in (("io", "open"), ("codecs", "open")):
        if mode_of(1).startswith("w"):
            look(_py_arg(n, 0, "file"), "open(w)")
    elif isinstance(f, ast.Attribute) and f.attr == "open" and got is None:
        if mode_of(0).startswith("w"):
            look(f.value, ".open(w)")
    elif isinstance(f, ast.Attribute) and f.attr in ("write_text", "write_bytes"):
        look(f.value, f".{f.attr}()")
    elif got in PY_PLACE and len(n.args) >= 2:
        how = f"{got[0]}.{got[1]}()"
        dests, srcs = _py_paths(n.args[1], consts, names), _py_paths(n.args[0], consts, names)
        if not dests:
            not_known(how)
        for dest in dests:
            _over_copy(srcs, dest, cwd, out, how, where, code=True)


# PowerShell: the statements of a text as lists of (word, kind); kind is "bare", "'" or '"'
PS_VALUED = ("path", "literalpath", "destination", "filepath", "value", "encoding", "filter", "include", "exclude", "width",
             "inputobject", "stream", "credential", "erroraction")
PS_SWITCH = ("force", "recurse", "nonewline", "passthru", "append", "noclobber", "whatif", "confirm", "verbose",
             "asbytestream", "container")
PS_WRITE = {"set-content": "path", "sc": "path", "out-file": "filepath"}
PS_COPY = {"copy-item", "cp", "copy", "cpi"}
PS_MOVE = {"move-item", "mv", "move", "mi"}
PS_CD = {"set-location", "cd", "sl", "chdir", "push-location", "pushd"}
_PS_REDIR = re.compile(r"^[1-6*]?>(?![>&])(.*)$", re.S)
_PS_HERE = re.compile(r"@(['\"])\r?\n.*?\r?\n\1@", re.S)


def _ps_statements(text: str) -> list[list[tuple[str, str]]]:
    text = re.sub(r"`\r?\n", " ", text)
    text = _PS_HERE.sub(" '' ", text)  # a here-string is a value, not a command
    out, cur, word, i, n = [], [], [], 0, len(text)
    kind = ["bare"]

    def end_word():
        if word or kind[0] != "bare":
            cur.append(("".join(word), kind[0]))
        word.clear()
        kind[0] = "bare"

    def end_stmt():
        end_word()
        if cur:
            out.append(list(cur))
            cur.clear()

    while i < n:
        ch = text[i]
        if ch == "'":
            j = i + 1
            while j < n and not (text[j] == "'" and text[j + 1:j + 2] != "'"):
                j += 2 if text[j] == "'" else 1
            kind[0] = "'" if kind[0] == "bare" and not word else ('"' if kind[0] == '"' else kind[0] if word else "'")
            word.append(text[i + 1:j].replace("''", "'"))
            i = j + 1
        elif ch == '"':
            j = i + 1
            while j < n and text[j] != '"':
                j += 2 if text[j] == "`" else 1
            word.append(text[i + 1:j])
            kind[0] = '"'
            i = j + 1
        elif ch in ";|\n(){}":
            end_stmt()
            i += 1
        elif ch in " \t\r":
            end_word()
            i += 1
        else:
            word.append(ch)
            i += 1
    end_stmt()
    return out


def _ps_args(toks: list[tuple[str, str]]) -> tuple[dict, list]:
    named, pos, i = {}, [], 0
    while i < len(toks):
        v, kind = toks[i]
        if kind == "bare" and re.fullmatch(r"-[A-Za-z]+(:.*)?", v):
            key, _, glued = v[1:].lower().partition(":")
            full = next((x for x in PS_VALUED + PS_SWITCH if x == key), None) or \
                next((x for x in PS_VALUED + PS_SWITCH if x.startswith(key)), key)
            if glued:
                named[full] = (glued, "bare")
            elif full in PS_SWITCH:
                named[full] = ("", "switch")
            else:
                named[full] = toks[i + 1] if i + 1 < len(toks) else ("", "missing")
                i += 1
        else:
            pos.append(toks[i])
        i += 1
    return named, pos


def _ps_known(tok) -> str | None:
    """The path of a PowerShell word when the text alone fixes it."""
    if tok is None:
        return None
    v, kind = tok
    if kind == "missing" or (kind != "'" and ("$" in v or "`" in v)) or (kind == "bare" and v.startswith(("@", "["))):
        return None
    return v


def _ps_overwrites(text: str, out: Found, where: str, cwd: str) -> None:
    here = cwd
    for toks in _ps_statements(text):
        if toks and toks[0] == ("&", "bare"):
            toks = toks[1:]
        keep, skip = [], False
        for x, (v, kind) in enumerate(toks):  # > file, 2> file
            if skip:
                skip = False
                continue
            m = _PS_REDIR.match(v) if kind == "bare" else None
            if m is None:
                keep.append((v, kind))
                continue
            tok = (m.group(1), "bare") if m.group(1) else (toks[x + 1] if x + 1 < len(toks) else None)
            skip = not m.group(1)
            if tok is None:
                continue
            path = _ps_known(tok)
            if path is None:
                unknown.append("> (powershell)")
            else:
                _over(path, here, out, ">", where)
        if not keep or keep[0][1] != "bare":
            continue
        name = keep[0][0].lower()
        if name not in PS_WRITE and name not in PS_COPY and name not in PS_MOVE and name not in PS_CD:
            continue
        named, pos = _ps_args(keep[1:])
        src_named = named.get("path") or named.get("literalpath")
        if "whatif" in named:
            continue
        if name in PS_CD:
            to = _ps_known(src_named or (pos[0] if pos else None))
            here = (_resolve(to, here) or "") if to else ""
        elif name in PS_WRITE:
            if name == "out-file" and ("append" in named or "noclobber" in named):
                continue
            tok = named.get(PS_WRITE[name]) or src_named or (pos[0] if pos else None)
            if tok is None:
                continue
            path = _ps_known(tok)
            if path is None:
                unknown.append(f"{keep[0][0]} (powershell)")
            else:
                _over(path, here, out, keep[0][0], where)
        else:
            if name in PS_MOVE and "force" not in named:
                continue  # without -Force a move onto a file fails and loses nothing
            src = src_named or (pos[0] if pos else None)
            dest = named.get("destination") or (pos[0] if src_named and pos else pos[1] if len(pos) > 1 else None)
            if dest is None:
                continue
            d, s = _ps_known(dest), _ps_known(src)
            if d is None:
                unknown.append(f"{keep[0][0]} (powershell)")
            else:
                _over_copy([s] if s is not None else [], d, here, out, keep[0][0], where)


# ---- files ------------------------------------------------------------------------------------------------------
def _read(path: str, cwd: str) -> str | None:
    try:
        p = Path(path) if os.path.isabs(path) else Path(cwd or ".") / path
        if not p.is_file() or p.stat().st_size > MAX_FILE:
            return None
        return p.read_text(encoding="utf-8", errors="replace")
    except (OSError, ValueError):
        return None


def script_file(path: str, cwd: str, rules, out: Found, depth: int, written: dict | None = None,
                argv: list | None = None) -> None:
    """A script the command runs: the text the same command writes to it by a here-document, else the file."""
    if depth > MAX_DEPTH:
        return
    name = path.replace("\\", "/").rsplit("/", 1)[-1]
    text = (written or {}).get(path)
    if text is None:
        text = _read(path, cwd)
    if text is None:
        return
    where = f" (in {name})"
    if name.lower().endswith((".py", ".pyw")):
        python_code(text, rules, out, depth + 1, where, cwd, argv, _resolve(path, cwd) or path)
    else:
        ext = os.path.splitext(name)[1].lower()
        use = rules if ext in SHELL_EXT else [r for r in rules if r[0].removeprefix("money: ").removeprefix("outward: ") not in WORD_RULES]
        _rules_hit(text, use, out, where)


# ---- shell ------------------------------------------------------------------------------------------------------
def _split(text: str) -> list[list[str]] | None:
    """The simple commands of a shell text, each a list of raw words (quotes kept); None when it cannot be read
    (a quote left open). Operators ; & | ( ) and line ends part the commands; $(...) and backticks stay in their
    word; a # at the start of a word opens a comment to the line's end."""
    cmds, cur, word, i, n = [], [], [], 0, len(text)

    def end_word():
        if word:
            cur.append("".join(word))
            word.clear()

    def end_cmd():
        end_word()
        if cur:
            cmds.append(list(cur))
            cur.clear()

    while i < n:
        ch = text[i]
        if ch == "\\" and i + 1 < n:
            if text[i + 1] == "\n":  # a line carried on
                i += 2
                continue
            word.append(text[i:i + 2])
            i += 2
        elif ch == "'":
            j = text.find("'", i + 1)
            if j < 0:
                return None
            word.append(text[i:j + 1])
            i = j + 1
        elif ch == '"':
            j = i + 1
            while j < n and text[j] != '"':
                j += 2 if text[j] == "\\" else 1
            if j >= n:
                return None
            word.append(text[i:j + 1])
            i = j + 1
        elif ch == "`":
            j = text.find("`", i + 1)
            if j < 0:
                return None
            word.append(text[i:j + 1])
            i = j + 1
        elif ch == "$" and text[i + 1:i + 2] == "(":
            depth, j = 1, i + 2
            while j < n and depth:
                depth += text[j] == "("
                depth -= text[j] == ")"
                j += 1
            if depth:
                return None
            word.append(text[i:j])
            i = j
        elif ch == "#" and not word:
            j = text.find("\n", i)
            i = n if j < 0 else j
        elif ch in ";&|()\n":
            if ch in "&|" and word and word[-1] in (">", "<") or (ch == "&" and text[i + 1:i + 2] == ">"):
                word.append(ch)  # 2>&1, >&2, &>file: a redirect, not an operator
                i += 1
                continue
            end_cmd()
            i += 1
        elif ch in " \t\r":
            end_word()
            i += 1
        else:
            word.append(ch)
            i += 1
    end_cmd()
    return cmds


def _unquote(word: str) -> tuple[str, bool]:
    """(the word as the shell passes it, whether an unquoted or double-quoted $ or a substitution is left in it)."""
    out, live, i, n = [], False, 0, len(word)
    while i < n:
        ch = word[i]
        if ch == "'":
            j = word.find("'", i + 1)
            j = n if j < 0 else j
            out.append(word[i + 1:j])
            i = j + 1
        elif ch == '"':
            j = i + 1
            while j < n and word[j] != '"':
                if word[j] == "\\" and j + 1 < n:
                    j += 1
                j += 1
            inner = re.sub(r'\\(["\\$`])', r"\1", word[i + 1:j])
            live = live or "$" in word[i + 1:j] or "`" in word[i + 1:j]
            out.append(inner)
            i = j + 1
        elif ch == "\\" and i + 1 < n:
            out.append(word[i + 1])
            i += 2
        else:
            live = live or ch in "$`"
            out.append(ch)
            i += 1
    return "".join(out), live


def _fill(word: str, env: dict) -> tuple[str, bool]:
    """Variables set in the same command filled in; True when one with no known value, or a substitution, is left."""
    left = [False]

    def one(m):
        k = m.group(1) or m.group(2)
        if k in env:
            return env[k]
        left[0] = True
        return m.group(0)

    filled = _VAR.sub(one, word)
    return filled, left[0] or bool(_SUBST.search(filled))


def _base(prog: str) -> str:
    b = prog.replace("\\", "/").rsplit("/", 1)[-1]
    return b[:-4] if b.lower().endswith(".exe") else b


def _no_single(text: str) -> str:
    """The text without its single-quoted parts: there a $( or a backtick is plain text, not a substitution. A text
    given to bash -c, eval or ssh in single quotes is read as a command by its own branch."""
    out, i, n, dq = [], 0, len(text), False
    while i < n:
        ch = text[i]
        if ch == "\\" and i + 1 < n:
            out.append(text[i:i + 2])
            i += 2
            continue
        if ch == '"':
            dq = not dq
        elif ch == "'" and not dq:
            j = text.find("'", i + 1)
            if j < 0:
                break
            out.append("''")
            i = j + 1
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def _substitutions(text: str) -> list[str]:
    """The texts inside $(...) and backticks, outermost only."""
    out, i = [], 0
    while True:
        i = text.find("$(", i)
        if i < 0:
            break
        depth, j = 1, i + 2
        while j < len(text) and depth:
            depth += text[j] == "("
            depth -= text[j] == ")"
            j += 1
        inner = text[i + 2:j - 1]
        if inner.startswith("("):  # $(( ... )): arithmetic, not a command; a substitution inside it still is one
            out += _substitutions(inner)
        else:
            out.append(inner)
        i = j
    out += re.findall(r"`([^`]+)`", text)
    return out


def shell(text: str, rules, out: Found, depth: int = 0, where: str = "", cwd: str = "") -> None:
    if depth > MAX_DEPTH or not text.strip():
        return
    written: dict[str, str] = {}  # a file this command writes by a here-document -> its text
    for m in _HEREDOC.finditer(text):
        head = text[text.rfind("\n", 0, m.start()) + 1:m.start()]
        tail = text[m.start():text.find("\n", m.start())]
        body = m.group(3)
        last = re.split(r"[;&|]+", head)[-1]  # the simple command the here-document feeds
        target = re.search(r"(?<![<\d&])>>?\s*([^\s;|&<>]+)", last + " " + tail.split("<<", 1)[-1].split(None, 1)[-1]
                           if len(tail.split("<<", 1)[-1].split(None, 1)) > 1 else last)
        words = re.findall(r"[^\s|;&<>]+", last)
        runner = next((_base(w) for w in words if PYTHONS.match(_base(w)) or _base(w) in SHELLS), "")
        if PYTHONS.match(runner):
            python_code(body, rules, out, depth + 1, where, cwd)
        elif runner in SHELLS:
            shell(body, rules, out, depth + 1, where, cwd)
        elif target:
            name = _unquote(target.group(1))[0]
            written[name] = body
            if name.lower().endswith((".py", ".pyw")):
                python_code(body, rules, out, depth + 1, f" (in {name.replace(chr(92), '/').rsplit('/', 1)[-1]})", cwd)
    plain = _HEREDOC.sub("\n", text)
    for inner in _substitutions(_no_single(plain)):
        shell(inner, rules, out, depth + 1, where, cwd)
    cmds = _split(plain)
    if cmds is None:
        return
    env: dict[str, str] = {}
    here = cwd  # the folder the next simple command runs in: followed through cd
    for i, raw in enumerate(cmds):
        words: list[str] = []
        k = 0
        while k < len(raw):  # leading NAME=value words set a variable
            m = _ASSIGN.match(raw[k])
            if not m or not re.fullmatch(r"\w+", m.group(1)):
                break
            val, live = _unquote(m.group(2))
            val, unknown = _fill(val, env) if live else (val, False)
            if not unknown:
                env[m.group(1)] = val
            else:
                env.pop(m.group(1), None)
            k += 1
        for w in raw[k:]:
            plain_w, live = _unquote(w)
            if live:
                plain_w = _fill(plain_w, env)[0]
            words.append(plain_w)
        try:
            words = _shell_redirects(raw[k:], words, env, here, out, where)
        except Exception:  # noqa: BLE001
            pass
        if not words:
            continue
        # step over wrappers to the program that runs
        p = 0
        while p < len(words):
            b = _base(words[p])
            if b in WRAPPERS or (b in ("timeout", "xargs") and p + 1 < len(words)):
                p += 1
                while p < len(words) and (words[p].startswith("-") or _ASSIGN.match(words[p])
                                          or (b == "timeout" and re.fullmatch(r"[\d.]+[smhd]?", words[p]))):
                    p += 1
                continue
            break
        if p >= len(words):
            continue
        prog, args = _base(words[p]), words[p + 1:]
        if _VAR.fullmatch(words[p]) or (words[p].startswith(("$(", "`")) and not words[p].startswith("$((")):
            out.add(f"command name built at run time: {words[p][:40]}{where}")
        _rules_hit(" ".join([prog, *args]), rules, out, where)
        low = prog.lower()
        if low in ("cd", "pushd"):
            to = next((a for a in args if not a.startswith("-")), "")
            here = "" if not to or _unknowable(to) else (_resolve(to, here) or "")
        elif low in ("mv", "cp"):
            try:
                _shell_copy(low, args, here, out, where)
            except Exception:  # noqa: BLE001
                pass
        if low == "eval":
            joined = " ".join(args)
            if _VAR.search(joined) or _SUBST.search(joined):
                out.add(f"runs a command built at run time: eval {joined[:40]}{where}")
            shell(joined, rules, out, depth + 1, where, here)
        elif low in SHELLS or PWSH.match(prog):
            code = next((args[x + 1] for x, a in enumerate(args[:-1]) if a.lower() in ("-c", "-lc", "-ic", "-command")), None)
            enc = next((args[x + 1] for x, a in enumerate(args[:-1]) if a.lower() in ("-encodedcommand", "-enc", "-e", "-ec")
                        and PWSH.match(prog)), None)
            if code is not None:
                (powershell if PWSH.match(prog) else shell)(code, rules, out, depth + 1, where, here)
            elif enc is not None:
                powershell_encoded(enc, rules, out, depth + 1, where, here)
            else:
                files = [a for a in args if not a.startswith("-")]
                if "-n" in args:  # a syntax check: the file is read by the shell, not run
                    files = []
                if files:
                    script_file(files[0], here, rules, out, depth + 1, written)
                elif i and _decodes(cmds[i - 1]):
                    out.add(f"runs text decoded at run time: {' '.join(cmds[i - 1])[:40]} | {prog}{where}")
        elif PYTHONS.match(prog):
            code = next((args[x + 1] for x, a in enumerate(args[:-1]) if a == "-c"), None)
            if code is not None:
                python_code(code, rules, out, depth + 1, where, here, ["-c", *args[args.index(code) + 1:]])
            else:
                skip = False
                for a in args:
                    if skip:
                        skip = False
                    elif a in ("-m", "-W", "-X"):
                        skip = True
                        if a == "-m":
                            break
                    elif a == "-":
                        break
                    elif not a.startswith("-"):
                        script_file(a, here, rules, out, depth + 1, written, args[args.index(a):])
                        break
        elif low in ("ssh",):
            rest = [a for a in args if not a.startswith("-")]
            if len(rest) >= 2:
                shell(" ".join(rest[1:]), rules, out, depth + 1, where, here)
        elif low in ("source", ".") and args:
            script_file(args[0], here, rules, out, depth + 1, written)
        elif low in ("node", "deno", "bun", "perl", "ruby") and args:
            f = next((a for a in args if not a.startswith("-")), None)
            if f and not any(a in ("-e", "--eval", "-p") for a in args):
                script_file(f, here, rules, out, depth + 1, written)
        elif words[p].lower().endswith(SCRIPT_EXT + (".py",)) or (("/" in words[p] or "\\" in words[p]) and words[p] in written):
            script_file(words[p], here, rules, out, depth + 1, written)


def _decodes(raw: list[str]) -> bool:
    words = [_unquote(w)[0] for w in raw]
    b = _base(words[0]).lower() if words else ""
    return (b in ("base64", "base32") and any(a in ("-d", "--decode", "-D") for a in words[1:])) or \
        (b == "xxd" and "-r" in words[1:]) or (b == "openssl" and "-d" in words[1:])


# ---- PowerShell -------------------------------------------------------------------------------------------------
_PS_TICK = re.compile(r"(?<=\w)`(?=\w)")
_PS_IEX = re.compile(r"(?<![\w\-])(iex|Invoke-Expression)(?![\w\-])", re.I)
_PS_ENC = re.compile(r"(?<![\w])-(?:EncodedCommand|enc|ec|e)\s+([A-Za-z0-9+/=]{16,})", re.I)
_PS_PY = re.compile(r"(?<![\w\-/\\])(?:python[\d.]*|py)(?:\.exe)?\s+(?:-\w+\s+)*-c\s+(\"(?:[^\"`]|`.|\"\")*\"|'(?:[^']|'')*')", re.I)
_PS_FILE = re.compile(r"(?<![\w\-/\\])(?:python[\d.]*|py|pwsh|powershell|node|bash|sh)(?:\.exe)?\s+(?:-(?:File|u|B)\s+)*"
                      r"[\"']?([^\s\"'|;&]+\.(?:py|ps1|sh|js|mjs))[\"']?", re.I)
_PS_OWN = re.compile(r"(?:^|[;&|\n(]\s*)(?:&\s*)?[\"']?([^\s\"'|;&]+\.(?:ps1|py|sh|bat|cmd))[\"']?", re.I)


def powershell_encoded(b64: str, rules, out: Found, depth: int, where: str, cwd: str) -> None:
    try:
        code = base64.b64decode(b64 + "=" * (-len(b64) % 4)).decode("utf-16-le")
    except (ValueError, UnicodeDecodeError):
        return
    powershell(code, rules, out, depth + 1, where + " (encoded)", cwd)


def powershell(text: str, rules, out: Found, depth: int = 0, where: str = "", cwd: str = "") -> None:
    if depth > MAX_DEPTH or not text.strip():
        return
    plain = _PS_TICK.sub("", text)
    if plain != text or depth:
        _rules_hit(plain, rules, out, where)
    m = _PS_IEX.search(plain)
    if m:
        out.add(f"runs a command built at run time: {m.group(0)}{where}")
    for m in _PS_ENC.finditer(plain):
        powershell_encoded(m.group(1), rules, out, depth, where, cwd)
    for m in _PS_PY.finditer(plain):
        q = m.group(1)
        code = q[1:-1].replace('""', '"').replace("`\"", '"') if q[0] == '"' else q[1:-1].replace("''", "'")
        python_code(code, rules, out, depth + 1, where, cwd)
    seen = set()
    for rx in (_PS_FILE, _PS_OWN):
        for m in rx.finditer(plain):
            if m.group(1) not in seen:
                seen.add(m.group(1))
                script_file(m.group(1), cwd, rules, out, depth + 1)
    for m in re.finditer(r"@'\r?\n(.*?)\r?\n'@\s*\|\s*(?:python[\d.]*|py)(?:\.exe)?\b", plain, re.S | re.I):
        python_code(m.group(1), rules, out, depth + 1, where, cwd)
    try:
        _ps_overwrites(plain, out, where, cwd)
    except Exception:  # noqa: BLE001: the overwrite look never stops the list's own checks
        pass


def parse_check(tool: str, command: str, rules, cwd: str = "", overwrites: bool = False, scratch=()) -> list[str]:
    """The reasons the parse finds in one tool call's command; the text gate's own search is not repeated here."""
    out = Found()
    unknown.clear()
    hits.clear()
    asks[0] = overwrites
    skip_under[:] = list(scratch)
    if tool == "PowerShell":
        powershell(command, rules, out, 0, "", cwd)
    else:
        shell(command, rules, out, 0, "", cwd)
    return list(out)
