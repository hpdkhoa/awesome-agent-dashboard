"""The waiting files (pendingfiles.py): one whole file per question, suggestion and approval in the project folder,
removed once the item no longer waits. The owner, 2026-12-07."""
import os
import time

from agent_bridge import pendingfiles
from agent_bridge.inbox import Inbox
from test_inbox import FakeStore, owner_answers

LONG = "dòng chi tiết " * 600  # 8,400 characters: the card cuts at 4,000


def make(tmp_path):
    store, cwd, pending = FakeStore(), tmp_path / "du-an", tmp_path / "data" / "pending"
    cwd.mkdir()
    inbox = Inbox(store, "box", [], "sess", str(cwd))
    inbox.pending_dir = pending
    return store, cwd, pending, inbox


def files(cwd):
    d = cwd / pendingfiles.FOLDER
    return sorted(p.name for p in d.iterdir()) if d.is_dir() else []


def rows(store):
    return [d for p, d in store.docs.items() if p.startswith("inbox/") and d["status"] in ("open", "answered", "delivering")]


def sweep(store, pending, **kw):
    return pendingfiles.sweep(pending, rows(store), lambda i: store.get(f"inbox/{i}"), **kw)


def test_a_question_gets_its_whole_file_in_the_project_folder(tmp_path):
    store, cwd, pending, inbox = make(tmp_path)
    detail = "chi tiết dài " * 100  # 1,300 characters: the card cuts at 400
    i = inbox.post("question", "Chọn: A/B?", LONG, [{"label": "A", "detail": detail, "differs": "một"},
                                                    {"label": "B", "differs": "hai", "example": {"type": "text", "draft": "nháp B"}}], 1)
    day = time.strftime("%Y-%m-%d")  # this box's day, not UTC's
    assert files(cwd) == [f"{day}--Chọn A B.md"]  # the owner's form: date--name; no character Windows refuses
    text = (cwd / pendingfiles.FOLDER / files(cwd)[0]).read_text(encoding="utf-8")
    assert len(store.get(f"inbox/{i}")["text"]) == 4000 and LONG.strip() in text and detail.strip() in text
    assert "### 2. B (đề nghị)" in text and "nháp B" in text and i in text


def test_suggestion_and_approval_get_a_file(tmp_path):
    store, cwd, pending, inbox = make(tmp_path)
    inbox.post("suggestion", "Ý tưởng", "làm x")
    inbox.post("approval", "Allow Bash?", "cut", full="the whole call")
    names = files(cwd)
    assert len(names) == 2
    assert "the whole call" in (cwd / pendingfiles.FOLDER / [n for n in names if "Allow" in n][0]).read_text(encoding="utf-8")


def test_same_day_and_title_keep_their_own_files_and_secrets_are_masked(tmp_path):
    store, cwd, pending, inbox = make(tmp_path)
    inbox.post("suggestion", "Trùng tên", "một")
    inbox.post("suggestion", "Trùng tên", "hai, token=abc123456")
    assert len(files(cwd)) == 2
    assert all("abc123456" not in (cwd / pendingfiles.FOLDER / n).read_text(encoding="utf-8") for n in files(cwd))


def test_no_file_without_the_server_or_a_real_folder(tmp_path):
    store, cwd, pending, inbox = make(tmp_path)
    inbox.pending_dir = None
    inbox.post("suggestion", "Không", "x")
    inbox.pending_dir, inbox.cwd = pending, str(tmp_path / "missing")
    inbox.post("suggestion", "Không", "x")  # never stops the ask
    assert files(cwd) == [] and not pending.exists()


def test_an_answered_item_loses_only_its_file(tmp_path):
    store, cwd, pending, inbox = make(tmp_path)
    a = inbox.post("suggestion", "Một", "x")
    b = inbox.post("suggestion", "Hai", "y")
    assert sweep(store, pending) == [] and len(files(cwd)) == 2  # both wait
    owner_answers(store, a, "ok")
    log = sweep(store, pending)
    assert len(log) == 1 and a in log[0] and [n for n in files(cwd) if "Hai" in n] == files(cwd)
    assert store.get(f"inbox/{a}")["status"] == "answered"  # the card and its answer stay
    owner_answers(store, b, "ok")
    sweep(store, pending)
    assert not (cwd / pendingfiles.FOLDER).exists() and list(pending.glob("*.json")) == []  # the empty folder goes too


def test_a_withdrawn_or_deleted_item_loses_its_file_after_the_settle_time(tmp_path):
    store, cwd, pending, inbox = make(tmp_path)
    a = inbox.post("question", "Rút", "x", [{"label": "A", "differs": "a"}])
    b = inbox.post("suggestion", "Xóa", "y")
    assert inbox.withdraw(a, "moot") == ""
    store.delete(f"inbox/{b}")
    assert sweep(store, pending) == [] and len(files(cwd)) == 2  # too young: maybe not in the bridge's rows yet
    assert len(sweep(store, pending, now=time.time() + pendingfiles.SETTLE_SECONDS + 1)) == 2 and files(cwd) == []


def test_an_open_item_missing_from_the_rows_keeps_its_file(tmp_path):
    store, cwd, pending, inbox = make(tmp_path)
    i = inbox.post("suggestion", "Còn chờ", "x")
    late = time.time() + pendingfiles.SETTLE_SECONDS + 1
    assert pendingfiles.sweep(pending, [], lambda k: store.get(f"inbox/{k}"), now=late) == [] and len(files(cwd)) == 1


def test_a_redraw_writes_the_file_again_whole(tmp_path):
    store, cwd, pending, inbox = make(tmp_path)
    i = inbox.post("question", "Vẽ lại", "cũ", [{"label": "A", "differs": "a"}, {"label": "B", "differs": "b"}], 0)
    assert inbox.redraw(i, "", question="mới " + LONG, options=[{"label": "C", "differs": "c"}]) == ""
    text = (cwd / pendingfiles.FOLDER / files(cwd)[0]).read_text(encoding="utf-8")
    assert len(files(cwd)) == 1 and LONG.strip() in text and "### 1. C" in text and "### 2. B" not in text


def test_a_result_gets_its_whole_file_and_an_edit_writes_it_again(tmp_path):
    """The owner, 2026-12-07, on review d61c6822: "Thêm thẻ kết quả (inbox_result) không có file"."""
    store, cwd, pending, inbox = make(tmp_path)
    report = {"status": "Completed", "bottom_line": "Xong việc.", "created": ["a.py"], "updated": [], "sent": [],
              "decisions": ["tự chọn x"], "skipped": [{"item": "chưa thử", "fix": "thử sau"}], "next": "không"}
    i, n = inbox.result("Kết quả một", LONG, result_report=report, new=True)
    assert n == 1 and len(files(cwd)) == 1 and "Kết quả một" in files(cwd)[0]
    text = (cwd / pendingfiles.FOLDER / files(cwd)[0]).read_text(encoding="utf-8")
    assert LONG.strip() in text and "Tóm lại: Xong việc." in text and "Cách xử lý: thử sau" in text and "tự chọn x" in text
    owner_answers(store, i, "Reviewed, see note", "thêm y")
    assert len(sweep(store, pending)) == 1 and files(cwd) == []  # reviewed: only the file goes
    j, n = inbox.result("Kết quả hai", "đã thêm y", edit_of=i)
    assert (j, n) == (i, 2) and len(files(cwd)) == 1 and "Kết quả hai" in files(cwd)[0]  # open again: its file is back
    assert "đã thêm y" in (cwd / pendingfiles.FOLDER / files(cwd)[0]).read_text(encoding="utf-8")
    inbox.result("Kết quả ba", "lần ba", edit_of=i)
    assert len(files(cwd)) == 1 and "Kết quả ba" in files(cwd)[0] and len(list(pending.glob("*.json"))) == 1  # one file per card
