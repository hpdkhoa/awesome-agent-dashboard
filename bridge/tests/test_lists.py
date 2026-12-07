"""The lists a question asks the owner to approve (inbox.py clean_lists). The owner, 2026-12-07: "sửa luôn dashboard để
câu hỏi cần duyệt như thế này thì show cái list cho tôi duyệt trong collapsed section đi, câu hỏi không có trích dẫn
list thì tôi không duyệt được"."""
import pytest

from agent_bridge import coordinator, pendingfiles
from agent_bridge.inbox import LIST_ROWS, Inbox, clean_lists
from test_inbox import FakeStore

OPTS = [{"label": "A", "differs": "keep"}, {"label": "B", "differs": "change"}]
TABLE = {"title": "Biến thể", "columns": ["Tên", "Làm gì", "Bậc"], "file": "K:/game/bien-the.json",
         "rows": [["Sắc", "thêm 1 xúc xắc mỗi bậc", 3], ["Nhẹ", "giá giảm một nửa", 2]]}
PLAIN = {"title": "Tên thành phố", "rows": ["Vọng Nguyệt Thành", "Lạc Nhật Đô"]}


def make(tmp_path=None):
    store = FakeStore()
    cwd = str(tmp_path) if tmp_path else "K:/labs/x"
    return store, Inbox(store, "PC", [("labs", "K:/labs")], "s1", cwd)


def test_a_table_and_a_plain_list_are_stored_whole_with_the_question():
    store, ib = make()
    q = ib.post("question", "Duyệt bảng?", "which", OPTS, 0, lists=[TABLE, PLAIN])
    lists = store.get(f"inbox/{q}")["lists"]
    assert [x["title"] for x in lists] == ["Biến thể", "Tên thành phố"]
    assert lists[0]["columns"] == ["Tên", "Làm gì", "Bậc"] and lists[0]["rows"][0] == {"c": ["Sắc", "thêm 1 xúc xắc mỗi bậc", "3"]}
    assert lists[1]["columns"] == [] and lists[1]["rows"] == [{"c": ["Vọng Nguyệt Thành"]}, {"c": ["Lạc Nhật Đô"]}]
    # a row is an object: the store keeps no list inside a list
    assert all(isinstance(r, dict) for x in lists for r in x["rows"])
    # the file a list comes from is one of the question's files (a preview link on the page)
    assert "K:/game/bien-the.json" in store.get(f"inbox/{q}")["files"]


def test_a_question_without_lists_has_no_lists_field_and_other_kinds_take_none():
    store, ib = make()
    q = ib.post("question", "Plain?", "which", OPTS)
    s = ib.post("suggestion", "Idea", "do X", lists=[PLAIN])
    assert "lists" not in store.get(f"inbox/{q}") and "lists" not in store.get(f"inbox/{s}")


@pytest.mark.parametrize("bad, why", [
    ([{"title": "", "rows": ["a"]}], "needs title"),
    ([{"title": "T", "rows": []}], "needs title"),
    ([{"title": "T"}], "needs title"),
    ([{"title": "T", "columns": ["a", "b"], "rows": [["1"]]}], "1 cells"),
    ([{"title": "T", "rows": ["a", "  "]}], "row 2 is empty"),
    ([{"title": "T", "rows": ["r"] * (LIST_ROWS + 1)}], "over"),
    (["not a dict"], "must be"),
])
def test_a_bad_list_is_refused_with_its_reason(bad, why):
    with pytest.raises(ValueError, match=why):
        clean_lists(bad)


def test_a_batch_with_one_bad_list_stores_no_question():
    store, ib = make()
    with pytest.raises(ValueError):
        ib.post_batch([{"title": "one", "text": "x", "options": OPTS, "lists": [PLAIN]},
                       {"title": "two", "text": "y", "options": OPTS, "lists": [{"title": "T", "rows": []}]}])
    assert not [p for p in store.docs if p.startswith("inbox/")]


def test_inbox_ask_gives_each_question_of_a_batch_its_own_lists():
    store, ib = make()
    party, ids = coordinator.ask(ib, "Duyệt bảng biến thể?", "Biến thể", OPTS, 0, "", [
        {"question": "Duyệt tên?", "title": "Tên", "options": OPTS, "route": "approval", "lists": [PLAIN]},
        {"question": "Push?", "title": "Push", "options": OPTS, "route": "approval"}], "approval", None, "none", [TABLE])
    got = [store.get(f"inbox/{i}") for i in ids]
    assert party == "owner" and [len(g.get("lists") or []) for g in got] == [1, 1, 0]
    assert got[0]["lists"][0]["title"] == "Biến thể" and got[1]["lists"][0]["title"] == "Tên thành phố"
    # one question, no batch
    _, one = coordinator.ask(ib, "Chỉ một câu?", "Một", OPTS, 0, "", None, "approval", None, "none", [PLAIN])
    assert store.get(f"inbox/{one[0]}")["lists"][0]["rows"][1] == {"c": ["Lạc Nhật Đô"]}


def test_the_waiting_file_holds_the_lists_whole(tmp_path):
    store, ib = make(tmp_path)
    ib.pending_dir = tmp_path / "pending"
    ib.post("question", "Duyệt bảng", "which", OPTS, lists=[TABLE, PLAIN])
    folder = tmp_path / pendingfiles.FOLDER
    text = next(folder.iterdir()).read_text(encoding="utf-8")
    assert "## Danh sách cần duyệt: Biến thể (2)" in text and "| Tên | Làm gì | Bậc |" in text
    assert "| Sắc | thêm 1 xúc xắc mỗi bậc | 3 |" in text and "- File: K:/game/bien-the.json" in text
    assert "## Danh sách cần duyệt: Tên thành phố (2)" in text and "2. Lạc Nhật Đô" in text
