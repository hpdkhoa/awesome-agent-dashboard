"""A plan version whose file links the page cannot open is refused (filelinks.py; the owner, 2026-11-10: "do as
suggested": the bridge refuses a file it can't find and asks the session for the full path)."""
import pytest

from agent_bridge.filelinks import dead_links, file_refs
from test_inbox import FakeStore


def test_finds_the_links_the_page_makes():
    text = ("See `2_solve3.png`, ![a](pics/a.png), [doc](docs/X.md), [web](https://x.io/a.png), `npm run build`,\n"
            "```\n`inside.png`\n```\n`K:/w/b.svg:12` and `2_solve3.png` again")
    assert file_refs(text) == ["pics/a.png", "docs/X.md", "2_solve3.png", "K:/w/b.svg:12"]


def test_a_link_must_exist_inside_a_work_folder(tmp_path):
    (tmp_path / "labs").mkdir()
    (tmp_path / "labs" / "2_solve3.png").write_bytes(b"x")
    out = tmp_path.parent / "elsewhere.md"
    out.write_text("x")
    text = f"`2_solve3.png` `labs/2_solve3.png` `{tmp_path / 'labs' / '2_solve3.png'}` `{out}`"
    assert dead_links(text, str(tmp_path), [str(tmp_path)]) == [
        "2_solve3.png (not found)", f"{out} (outside the folders the viewer serves)"]


def test_plan_version_refuses_dead_links_but_a_plain_version_keeps_old_text(tmp_path):
    from agent_bridge.inbox import Inbox

    store = FakeStore()
    (tmp_path / "a.png").write_bytes(b"x")
    inbox = Inbox(store, "PC", [("cc", str(tmp_path))], "s1", str(tmp_path))
    store.put_many({"plans/p1": {"id": "p1", "cwd": str(tmp_path), "current": 1, "phase": "explore"},
                    "planVersions/p1_v1": {"text": "old `gone.png`"}})
    with pytest.raises(ValueError, match=r"gone\.png \(not found\).*full path"):
        inbox.plan_version("p1", "new text with `gone.png` and `a.png`")
    assert inbox.plan_version("p1", "new text with `a.png`") == 2
    assert inbox.plan_version("p1", "", phase="build", order="Move the plan to Build.") == 3  # copies v2: no check


def test_attached_paths_takes_report_text_links():
    # the owner, 2026-11-17: "cover this too" (links written in a report's text)
    from agent_bridge.filelinks import attached_paths

    class S:
        docs = {"plans/p1": {"cwd": r"K:\work"}, "planVersions/p1_v2": {"parts": {"board": {"materials": [
            {"name": "World", "path": r"K:\story\the-gioi-v1.md", "kind": "story"}, {"name": "Material #19", "kind": "material"}]}}}}

        def query(self, coll):
            return {"plans": [{"id": "p1", "current": 2, "cwd": r"K:\work"}], "planEvidence": [{"sets": [{"pictures": [r"K:\out\a.png"]}]}],
                    "inbox": [{"kind": "result", "cwd": r"K:\res", "files": ["e.png"], "text": r"see `K:\story\f.md`, and K:\plain.md."},
                              {"kind": "question", "cwd": r"K:\q", "files": [r"K:\ask\g.png"], "text": "q",
                               "options": [{"label": "a", "detail": "look at `K:/ask/h.html`"}], "thread": [{"text": r"reply K:\ask\i.txt"}]}],
                    "planResults": [{"planId": "p1", "versions": [{"reply": r"`K:\story\j.md`"}]}],
                    "planSteps": [{"planId": "p1", "versions": [{"reply": r"- wrote `K:\story\b.md` and `notes/c.md`",
                                                                  "report": {"built": ["[map](K:/story/d.svg)"]}}]}]}[coll]

        def where(self, coll, field, value):
            raise AssertionError("every inbox ask is read, not only results")

        def get(self, path):
            return self.docs.get(path)

    got = list(attached_paths(S()))
    for want in (r"K:\out\a.png", r"K:\story\b.md", "K:/story/d.svg", r"K:\story\f.md"):
        assert want in got
    assert any(g.endswith("c.md") and g.startswith(r"K:\work") for g in got)  # relative: from the plan's folder
    assert any(g.endswith("e.png") and g.startswith(r"K:\res") for g in got)
    assert r"K:\plain.md" in got  # 2026-11-18 "yes widen it": a plain drive path in an ask opens too
    for want in (r"K:\ask\g.png", "K:/ask/h.html", r"K:\ask\i.txt"):  # a question's files, option details, thread
        assert want in got
    assert r"K:\story\the-gioi-v1.md" in got  # a board material opens too


def test_every_text_kind_the_viewer_shows_is_a_file_link():
    # the owner, 2026-12-09, "Script paths as links": "All text kinds the viewer shows"
    from agent_bridge.files import KINDS
    from agent_bridge.filelinks import looks_like_file

    for ext in sorted(KINDS["text"] | KINDS["md"] - {".markdown"}):
        assert looks_like_file("K:/w/tools/run" + ext), ext
    assert file_refs("`wsl/install-hayaku-wsl.sh` `a/b.ps1` `conf.yaml` `x.exe`") == ["wsl/install-hayaku-wsl.sh", "a/b.ps1", "conf.yaml"]
