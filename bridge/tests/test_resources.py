"""F10 disk and resource check (plan bf73af63): under the limit the run waits with the number; above it, it starts."""
import sys

import pytest

from agent_bridge.resources import low
from test_runs import cmd, setup


def reading(disk=50.0, ram=8.0, gpu=2.0, lim=(5, 2, 0)):
    return {"disks": [{"drive": "K:\\", "freeGB": disk, "totalGB": 931.5}], "ramGB": ram, "ramTotalGB": 31.8,
            "gpus": [{"name": "GTX 1060", "freeGB": gpu, "totalGB": 3.0}],
            "limits": {"diskGB": lim[0], "ramGB": lim[1], "gpuGB": lim[2]}}


def test_low_names_each_reading_under_its_limit_with_its_number():
    assert low(reading()) == []
    assert low(reading(disk=3.1)) == ["disk K:\\ 3.1 GB free, limit 5 GB"]
    assert low(reading(ram=1.5, gpu=0.4, lim=(5, 2, 1))) == ["RAM 1.5 GB free, limit 2 GB", "GPU GTX 1060 0.4 GB free, limit 1 GB"]
    assert low(reading(disk=0.1, ram=0.1, gpu=0.0, lim=(0, 0, 0))) == []  # 0 turns a check off


def test_low_disk_blocks_the_run_with_the_number_then_it_starts(tmp_path, monkeypatch):
    store, runs, work = setup(tmp_path, monkeypatch)
    monkeypatch.setenv("AAD_MIN_DISK_GB", "1000000")
    cmd(store, "c1", action="start", folder=str(work), prompt="hello")
    runs.step()
    c = store.get("commands/c1")
    assert c["status"] == "waiting" and c["waitReason"] == "resources" and "pid" not in c
    assert c["resources"]["low"][0].startswith("disk ") and "limit 1000000 GB" in c["resources"]["low"][0]
    runs.step()
    assert store.get("commands/c1")["status"] == "waiting"
    monkeypatch.setenv("AAD_MIN_DISK_GB", "0.001")
    runs.step()
    c = store.get("commands/c1")
    assert c["status"] == "running" and c["resources"]["low"] == []


def test_temps_per_system():
    """The owner, 2026-12-02: temperature in Bridge health on Windows, the linux box, mac as placeholder."""
    from collections import namedtuple
    from agent_bridge import temps
    T = namedtuple("T", "label current high critical")
    got, missing = temps.linux({"k10temp": [T("Tctl", 60.75, None, None)], "nvme": [T("Composite", 52.85, 81.85, 84.85), T("Sensor 1", 52.85, 65261.85, None)],
                                "jc42": [T("", 43.5, None, None), T("", 43.75, None, None)]})
    assert missing == []
    assert got == [{"name": "k10temp Tctl", "kind": "cpu", "c": 60.8}, {"name": "nvme Composite", "kind": "disk", "c": 52.9, "highC": 81.8},
                   {"name": "nvme Sensor 1", "kind": "disk", "c": 52.9}, {"name": "jc42 1", "kind": "ram", "c": 43.5}, {"name": "jc42 2", "kind": "ram", "c": 43.8}]
    assert temps.linux({})[1][0].startswith("CPU:")
    mac = temps.read("darwin", clock=lambda: 1e12)
    assert mac["sensors"] == [] and "placeholder" in mac["missing"][0]


def test_usage_gives_each_run_its_own_processes_and_the_bridge_the_rest(monkeypatch):
    """The page's status bar: a run's row holds what its process started, and is not counted again under the bridge."""
    import subprocess
    import sys
    import threading
    import time
    from agent_bridge import resources
    monkeypatch.setattr(resources, "_usage", {"at": 0.0, "box": (0.0, 0.0), "cpu": {}, "answer": None})
    busy = "while True: pass"
    parent = f"import subprocess, sys; subprocess.run([sys.executable, '-c', {busy!r}])"
    run = subprocess.Popen([sys.executable, "-c", parent])
    idle = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    try:  # 10% of one core: a busy test machine gives the loop only a part of it
        time.sleep(1)
        u = resources.usage({"a": run.pid, "b": run.pid, "c": idle.pid, "gone": 2**22 + 12345})
        rows = {tuple(p["runs"]): p for p in u["procs"]}
        assert u["procs"][0]["runs"] == [] and set(rows) == {(), ("a", "b"), ("c",)}  # one process may serve two runs; an ended one has no row
        assert rows["a", "b"]["count"] >= 2 and rows["a", "b"]["cpuPct"] > 10 / u["cores"] > rows["c",]["cpuPct"]
        assert all(0 < p["ramGB"] and p["cpuPct"] <= 100 for p in u["procs"])
        assert resources.usage({}) is u  # asked again at once: the same answer
        assert u["cpuPct"] > 10 / u["cores"]
        monkeypatch.setattr(resources, "USAGE_FRESH", 0)
        time.sleep(0.5)
        got = []
        t = threading.Thread(target=lambda: got.append(resources.usage({"a": run.pid})))  # each request is a thread of its own
        t.start(), t.join()
        assert got[0]["cpuPct"] > 10 / u["cores"] and got[0]["procs"][1]["cpuPct"] > 10 / u["cores"]
    finally:
        for p in resources._tree(run.pid):
            p.kill()
        idle.kill()
        run.wait(), idle.wait()


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="only Linux keeps the CPU time of ended children")
def test_usage_counts_the_short_processes_of_a_run(monkeypatch):
    """A build or a test suite is many processes that each end before the next reading."""
    import subprocess
    import time
    from agent_bridge import resources
    monkeypatch.setattr(resources, "_usage", {"at": 0.0, "box": (0.0, 0.0), "cpu": {}, "answer": None})
    monkeypatch.setattr(resources, "USAGE_FRESH", 0)
    one = "import time; t = time.time()\nwhile time.time() - t < .3: pass"
    run = subprocess.Popen([sys.executable, "-c", f"import subprocess, sys\nwhile True: subprocess.run([sys.executable, '-c', {one!r}])"])
    try:
        resources.usage({"a": run.pid})
        time.sleep(3)
        u = resources.usage({"a": run.pid})
        assert 50 / u["cores"] < u["procs"][1]["cpuPct"] < 130 / u["cores"]  # about one core, no child counted twice
    finally:
        for p in resources._tree(run.pid):
            p.kill()
        run.wait()
    assert resources.usage({})["procs"][0]["cpuPct"] < 50 / u["cores"]  # the ended run does not land on the bridge's row
