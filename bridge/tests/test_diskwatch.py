from collections import namedtuple

from agent_bridge.diskwatch import DiskWatch

U = namedtuple("U", "total used free")
GB = 1 << 30


class Push:
    def __init__(self):
        self.sent = []

    def notify(self, title, body, url="/", tag="", full=""):
        self.sent.append((title, body))
        return 1


class Clean:
    def __init__(self):
        self.asked = []

    def answer(self, body, who="the owner"):
        self.asked.append(body)
        return {"doing": "scanning"}


def test_alert_once_at_20_percent_scan_and_never_clean(tmp_path):
    free = [100 * GB]
    push, clean = Push(), Clean()
    w = DiskWatch(tmp_path, lambda: ["K:\\Projects"], clean, push, lambda: "K:\\tmp",
                  usage_fn=lambda d: U(1000 * GB, 1000 * GB - free[0], free[0]))
    lines = w.check()
    assert len(push.sent) == 1 and "10.0% free" in push.sent[0][0] and "The clean waits for you" in push.sent[0][1]
    assert clean.asked == [{"action": "scan", "hours": 24}]  # a scan only: no clean is ever asked
    assert "alert pushed to 1" in lines[0]
    assert w.check() == [] and len(push.sent) == 1  # one alert per drive
    again = DiskWatch(tmp_path, lambda: ["K:\\Projects"], clean, push, lambda: "K:\\tmp",
                      usage_fn=lambda d: U(1000 * GB, 1000 * GB - free[0], free[0]))
    assert again.check() == [] and len(push.sent) == 1  # a restart keeps it
    free[0] = 300 * GB
    assert "armed again" in w.check()[0]
    free[0] = 150 * GB
    w.check()
    assert len(push.sent) == 2 and w.state()["alerts"]


def test_no_alert_over_20_percent(tmp_path):
    push = Push()
    w = DiskWatch(tmp_path, lambda: ["K:\\x"], None, push, None, usage_fn=lambda d: U(100 * GB, 79 * GB, 21 * GB))
    assert w.check() == [] and push.sent == []
