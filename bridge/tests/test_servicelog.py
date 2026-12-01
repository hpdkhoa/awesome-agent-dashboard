"""The owner, 2026-12-01: "Write bridge.log on linux too"."""
import io
import os
import subprocess
import sys
import time
from pathlib import Path

from agent_bridge.health import log_errors
from agent_bridge.servicelog import to_both

BRIDGE = Path(__file__).resolve().parents[1]


def test_a_line_goes_to_the_stream_and_the_log_and_the_panel_counts_it(tmp_path):
    out, err = io.StringIO(), io.StringIO()
    o, e = to_both(tmp_path / "bridge.log", out, err)
    stamp = time.strftime("%Y-%m-%d %H:%M:%S")
    print(f"{stamp} sessions 3", file=o, flush=True)
    print(f"{stamp} failed, retrying: [Errno 2] no projects", file=e, flush=True)
    assert "sessions 3" in out.getvalue() and "failed, retrying" in err.getvalue()
    got = log_errors(tmp_path / "bridge.log", time.time())
    assert got["count"] == 1 and "no projects" in got["last"][0]["line"]


def test_a_log_that_cannot_be_written_never_stops_the_bridge(tmp_path):
    out, err = io.StringIO(), io.StringIO()
    assert to_both(tmp_path / "no-folder" / "bridge.log", out, err) == (out, err)
    assert "not written" in err.getvalue()
    o, _ = to_both(tmp_path / "bridge.log", out, err)
    o.log.close()
    print("still here", file=o, flush=True)
    assert "still here" in out.getvalue()


def _start(tmp_path, args, service):
    env = {**os.environ, "AAD_DATA_DIR": str(tmp_path), "PYTHONIOENCODING": "utf-8"}
    env.pop("INVOCATION_ID", None)
    if service:
        env["INVOCATION_ID"] = "0" * 32
    return subprocess.run([sys.executable, "-m", "agent_bridge", *args], cwd=BRIDGE, env=env, capture_output=True, timeout=60)


def test_only_the_service_watch_writes_it(tmp_path):
    # --help stops at once: no sign-in, no sync, no other file
    for name, args, service, has in (("a", ["watch", "--help"], True, True), ("b", ["watch", "--help"], False, False),
                                     ("c", ["sync", "--help"], True, False)):
        d = tmp_path / name
        d.mkdir()
        r = _start(d, args, service)
        assert r.returncode == 0 and b"usage" in r.stdout
        assert (d / "bridge.log").exists() is has
        if has:
            assert "usage" in (d / "bridge.log").read_text(encoding="utf-8")
