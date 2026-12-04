"""hostbox.py: the Linux box look and sleep over SSH (the owner, 2026-12-03, "on the dashboard not via cli or ssh")."""

import pytest

from agent_bridge.hostbox import LOOK, SLEEP, HostBoxes, parse

OUT = """@@up
93784.21 180000.00
0.52 0.40 0.31 2/900 1234
16
@@mem
Mem:   33000000000 9000000000 1000000000 50000000 23000000000 23500000000
@@ps
1872043 20.9  4.8    1318 ollama           /usr/local/bin/ollama runner --model x --port 40927
  4313  1.7  0.2  184953 kai-hoang        /usr/bin/python3 trcc gui
@@gpu
NVIDIA GeForce RTX 4060 Ti, 0, 10400, 16380, 39
@@gpuproc
1872043, /usr/local/bin/ollama, 9386
@@ollama
{"models":[{"name":"qwen3:14b","size":10000000000,"size_vram":10000000000,"expires_at":"2026-12-03T10:00:00Z"}]}
@@docker
@@end
"""


def test_parse_reads_every_part():
    d = parse(OUT)
    assert d["uptimeS"] == 93784 and d["load"] == [0.52, 0.40, 0.31] and d["cores"] == 16
    assert d["ramTotalGB"] == 33.0 and d["ramGB"] == 23.5
    assert d["procs"][0] == {"pid": 1872043, "cpu": 20.9, "mem": 4.8, "upS": 1318, "user": "ollama",
                             "cmd": "/usr/local/bin/ollama runner --model x --port 40927"}
    assert d["gpus"][0]["usedMB"] == 10400 and d["gpuProcs"][0]["usedMB"] == 9386
    assert d["ollama"] == [{"name": "qwen3:14b", "sizeGB": 10.0, "gpuPct": 100, "until": "2026-12-03T10:00:00Z"}]
    assert d["docker"] == [] and d["complete"] is True


def test_look_uses_the_name_and_host_and_says_no_answer():
    calls = []
    hb = HostBoxes([("linux", "192.168.1.222")], run=lambda n, h, c: calls.append((n, h, c)) or (0, OUT, ""))
    assert hb.look("linux")["ok"] is True and calls == [("linux", "192.168.1.222", LOOK)]
    down = HostBoxes([("linux", "10.0.0.9")], run=lambda n, h, c: (255, "", "ssh: connect to host 10.0.0.9 port 22: timed out\n"))
    r = down.look("linux")
    assert r["ok"] is False and "timed out" in r["error"]
    with pytest.raises(ValueError, match="^no box"):
        hb.look("other")


def test_sleep_needs_confirm_and_the_sudoers_line(tmp_path):
    log = tmp_path / "restarts.log"
    hb = HostBoxes([("linux", "h")], log, run=lambda n, h, c: (3, "NOSUDO\n", ""))
    with pytest.raises(ValueError, match="confirm"):
        hb.answer({"name": "linux", "action": "sleep"}, "the owner")
    r = hb.answer({"name": "linux", "action": "sleep", "confirm": True}, "the owner")
    assert r["ok"] is False and "sudoers" in r["setup"] and not log.exists()
    sent = []
    ok = HostBoxes([("linux", "h")], log, run=lambda n, h, c: sent.append(c) or (0, "OK\n", ""))
    assert ok.answer({"name": "linux", "action": "sleep", "confirm": True}, "the owner")["ok"] is True
    assert sent == [SLEEP] and "sleep linux (h) asked by the owner" in log.read_text()
    with pytest.raises(ValueError, match="action"):
        ok.answer({"name": "linux", "action": "reboot"}, "the owner")


def test_look_ends_the_ollama_line_before_the_next_marker():
    """Measured 2026-12-03: curl's /api/ps answer has no newline, so "@@docker" landed on the JSON line and the model
    loaded on the box showed as none."""
    assert "api/ps 2>/dev/null; echo" in LOOK


NET = OUT.replace("@@end", "@@net\nwlp9s0\n50:FE:0C:28:0B:4E\n192.168.1.255\nmagic\n@@end")


def test_look_keeps_the_wake_address_and_wake_sends_the_magic_packet(tmp_path):
    from agent_bridge.hostbox import magic
    sent = []
    log = tmp_path / "restarts.log"
    hb = HostBoxes([("linux", "h")], log, run=lambda n, h, c: (0, NET, ""), send=lambda m, to: sent.append((m, to)))
    assert hb.wake("linux", "the owner")["ok"] is False and not sent  # never looked: address unknown
    d = hb.look("linux")
    assert d["wake"] == {"iface": "wlp9s0", "mac": "50:fe:0c:28:0b:4e", "broadcast": "192.168.1.255", "wifiWake": "magic"}
    r = hb.answer({"name": "linux", "action": "wake"}, "the owner")
    assert r["ok"] and sent == [("50:fe:0c:28:0b:4e", ["192.168.1.255", "255.255.255.255"])]
    assert "wake linux" in log.read_text()
    # kept on disk: a new bridge process (after a restart) wakes a sleeping box without a look
    again = HostBoxes([("linux", "h")], log, run=lambda n, h, c: (255, "", "down"), send=lambda m, to: sent.append(m))
    assert again.wake("linux", "the owner")["ok"]
    p = magic("50:fe:0c:28:0b:4e")
    assert len(p) == 102 and p[:6] == b"\xff" * 6 and p[6:12] == bytes.fromhex("50fe0c280b4e")
