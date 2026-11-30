import json

from agent_bridge.push import Pusher, public_key
from test_inbox import FakeStore
from test_runs import cmd, setup, wait_done


def subscribed(store, *ids):
    for i in ids:
        store.put_many({f"pushSubs/{i}": {"id": i, "kind": "webpush", "endpoint": f"https://push.example/{i}", "keys": {"p256dh": "k", "auth": "a"}}})


def test_each_device_gets_it_and_a_gone_device_is_removed():
    store = FakeStore()
    subscribed(store, "phone", "old")
    sent = []

    def send(sub, data):
        sent.append((sub["endpoint"], json.loads(data)))
        return 410 if sub["endpoint"].endswith("old") else 201

    assert Pusher(store, "mailto:x", send).notify("Approval needed: Bash", "git status", "/?item=1", "1") == 1
    assert sent[0][1] == {"title": "Approval needed: Bash", "body": "git status", "url": "/?item=1", "tag": "1"}
    assert "pushSubs/old" not in store.docs and "pushSubs/phone" in store.docs


def test_a_failing_push_never_raises():
    store = FakeStore()
    subscribed(store, "phone")

    def send(sub, data):
        raise OSError("offline")

    assert Pusher(store, "mailto:x", send).notify("t", "b") == 0
    assert Pusher(FakeStore(), "mailto:x", send).notify("t", "b") == 0  # nobody subscribed


def test_every_notice_is_kept_in_full_for_hayaku_with_or_without_a_phone():
    store = FakeStore()
    Pusher(store, "mailto:x", lambda s, d: 201).notify("Check failed: step s1", "cut", "/?plan=p1", "plan-p1-s1", "long " * 200)
    (path, n), = [(k, v) for k, v in store.docs.items() if k.startswith("notices/")]
    assert path == f"notices/{n['id']}" and n["title"] == "Check failed: step s1" and n["url"] == "/?plan=p1"
    assert n["text"] == ("long " * 200).strip() and n["at"].endswith("+00:00")


def test_a_notice_that_cannot_be_kept_never_stops_the_push():
    class Broken(FakeStore):
        def put_many(self, docs):
            if any(k.startswith("notices/") for k in docs):
                raise OSError("locked")
            return super().put_many(docs)

    store = Broken()
    subscribed(store, "phone")
    assert Pusher(store, "mailto:x", lambda s, d: 201).notify("t", "b") == 1


def test_finished_runs_notify_with_their_first_line(tmp_path, monkeypatch):
    store, runs, work = setup(tmp_path, monkeypatch)
    got = []
    runs.push = type("P", (), {"notify": lambda self, *a: got.append(a)})()
    cmd(store, "c1", action="start", folder=str(work), prompt="hello")
    cmd(store, "c2", action="start", folder=str(work), prompt="fail")
    wait_done(runs, "c1", store)
    wait_done(runs, "c2", store)
    by = {a[3]: a for a in got}
    assert by["c1"][0] == "Run done: labs" and by["c1"][1].startswith("did: hello") and by["c1"][2] == "/?run=c1"
    assert by["c2"][0] == "Run failed: labs" and "boom" in by["c2"][1]


def test_public_key_is_the_uncompressed_point():
    from py_vapid import Vapid02

    v = Vapid02()
    v.generate_keys()
    k = public_key(v.private_pem().decode())
    assert len(k) == 87 and k.startswith("B")


def test_questions_suggestions_results_and_plan_versions_push():
    from agent_bridge.inbox import Inbox

    store = FakeStore()
    got = []
    ib = Inbox(store, "PC", [("labs", "K:/labs")], "s1", "K:/labs/x", type("P", (), {"notify": lambda self, *a: got.append(a)})())
    pid = ib.plan_start("Plans tab", "", "first draft", parts={"goal": "g", "summary": "s", "rules": [], "lessons": [], "leftover": [], "steps": []})
    q = ib.post("question", "List or graph?", "\nPick one.", [{"label": "List", "differs": "d", "example": {"type": "text", "draft": "x"}}])
    h = ib.post("question", "Hook question", "Which?", [{"label": "A", "differs": "d", "example": {"type": "text", "draft": "x"}}], extra={"via": "hook"})
    ib.post("suggestion", "Idea", "Try this")
    ib.post("result", "Done", "All tests pass")
    ib.post("approval", "Allow Bash?", "{}")
    titles = [a[0] for a in got]
    assert titles == ["Plan v1: Plans tab", "Question: List or graph?", "Question: Hook question", "Suggestion: Idea", "Result to review: Done"]
    assert got[0][1] == "first draft" and got[0][2] == f"/?plan={pid}"
    assert got[1][1] == "Pick one." and got[1][2] == f"/?item={q}"
    assert got[2][1].startswith("Answer within 10 minutes") and got[2][3] == h
