"""Records with ids (plan bf73af63 step F1). Its check: record_add then record_query finds it; a run on a plan step gets
its matching records and cites them; a repeat of a rejected attempt without a new reason is refused with its id; a rule
edit makes v(n+1) with the owner's words."""

import pytest

from agent_bridge.localdb import LocalStore
from agent_bridge.records import (DUP, Records, Refused, cited_ids, feedback_rows, import_feedback, owner_words, sections,
                                  unit)


def fake_embed(texts, kind="document"):
    """A bag-of-letters vector: the same words give the same vector, other words a different one."""
    out = []
    for t in texts:
        v = [0.0] * 64
        for w in t.lower().split():
            v[hash(w) % 64] += 1.0
        out.append(unit(v))
    return out


def down(texts, kind="document"):
    raise OSError("Ollama down")


@pytest.fixture
def rec(tmp_path):
    return Records(LocalStore(tmp_path / "db.sqlite"), fake_embed, by="s1")


def test_add_then_query_finds_it(rec):
    rid = rec.add("dec", "Health keeps the watchdog only", words_='(2026-11-12) "keep the watchdog only"', area="dashboard")
    assert rid == "dec:1"
    got = rec.search("watchdog health")["results"]
    assert got[0]["id"] == "dec:1" and got[0]["meaning"] is not None
    assert rec.add("dec", "Bridge restarts only on the owner's word", new=True) == "dec:2"


def test_repeat_of_rejected_attempt_is_refused_with_its_id(rec):
    a = rec.add("att", "Detached bridge restart through a scheduled task", outcome="rejected", why="0 of 4 ran")
    with pytest.raises(Refused) as e:
        rec.add("att", "Detached bridge restart through a scheduled task")
    assert a in str(e.value) and "0 of 4 ran" in str(e.value)
    b = rec.add("att", "Detached bridge restart through a scheduled task", new_reason="the task now runs as the owner")
    assert rec.get(b)["links"]["retryOf"] == a


def test_near_duplicate_needs_duplicate_of_or_new(rec):
    a = rec.add("find", "7 of 40 done steps have pictures")
    with pytest.raises(Refused) as e:
        rec.add("find", "7 of 40 done steps have pictures")
    assert a in str(e.value)
    d = rec.add("find", "7 of 40 done steps have pictures", duplicate_of=a)
    assert rec.get(d)["status"] == "duplicate" and rec.get(a)["links"]["duplicates"] == [d]
    assert rec.add("find", "7 of 40 done steps have pictures", new=True) != a


def test_edit_makes_next_version_with_owner_words(rec):
    r = rec.add("rule", "Least verbose", words_="(10-29) do least verbose")
    with pytest.raises(ValueError):
        rec.edit(r, "Least verbose, bullet points")  # no owner's words
    assert rec.edit(r, "Least verbose, bullet points", words_="(11-08) all response must be bullet points") == 2
    got = rec.get(r)
    assert [v["v"] for v in got["versions"]] == [1, 2] and got["versions"][1]["words"].startswith("(11-08)")


def test_supersedes_and_links(rec):
    old = rec.add("dec", "Sync every 15 minutes")
    new = rec.add("dec", "Sync by hand only for this POC", supersedes=[old])
    assert rec.get(old)["status"] == "superseded" and rec.get(old)["links"]["supersededBy"] == [new]
    rec.link(new, plan="p1", step="F1", files=["bridge/agent_bridge/sync.py"])
    assert rec.get(new)["files"] == ["bridge/agent_bridge/sync.py"]


def test_gate_gives_matching_and_pinned_records_and_checks_cites(rec):
    pin = rec.add("les", "Send the whole harness in every plan_version", plan="p1", step="F8")
    hit = rec.add("dec", "claims boxes refuse a second box", new=True)
    rec.add("dec", "gold price typed by hand", new=True)
    g = rec.gate_for_run("step F8: claims boxes refuse a second box", "p1", "F8")
    assert g["ids"][0] == pin and hit in g["ids"] and "<kb-records>" in g["block"]
    assert rec.check_cites(g["ids"], f"used {pin}") == [x for x in g["ids"] if x != pin]
    assert rec.check_cites(g["ids"], " ".join(g["ids"])) == []
    assert cited_ids("per dec:41, att:9 and dec:41") == ["dec:41", "att:9"]


def test_words_only_when_ollama_is_down(tmp_path):
    rec = Records(LocalStore(tmp_path / "db.sqlite"), down)
    rec.add("dec", "watchdog only for health", check=False)
    got = rec.search("health watchdog")
    assert got["how"].startswith("words only") and got["results"][0]["id"] == "dec:1"


def test_rules_from_claude_md_version_on_edit(rec, tmp_path):
    md = tmp_path / "CLAUDE.md"
    md.write_text("# Rules\n\n## Least verbose\n\nThe owner's words (2026-10-29): \"do least verbose\".\n\n1. bullets\n\n"
                  "## Walls\n\n1. never scored\n", encoding="utf-8")
    first = rec.sync_rules(md)
    assert len(first["new"]) == 2 and set(first["versions"].values()) == {1}
    md.write_text(md.read_text(encoding="utf-8").replace("1. bullets", "1. bullets\n\nThe owner's words (2026-11-10): \"apply it to every new messages\".\n"), encoding="utf-8")
    second = rec.sync_rules(md)
    rid = second["changed"][0]
    assert second["versions"][rid] == 2 and "apply it to every new messages" in rec.get(rid)["versions"][1]["words"]
    assert rec.sync_rules(md)["changed"] == []
    with pytest.raises(ValueError, match="CLAUDE.md"):
        rec.edit(rid, "x", words_="(11-18) y")  # a CLAUDE.md rule changes only in the file


def test_feedback_log_forms(tmp_path):
    a = tmp_path / "a.md"
    a.write_text("| Date | Owner's words | Good / bad | What it means |\n|---|---|---|---|\n"
                 "| 2026-11-16 | \"Board open, rest folded\" | decision | Report board opens on load. |\n", encoding="utf-8")
    b = tmp_path / "b.md"
    b.write_text("## 2026-10-22\n\n| Owner's words | Good / bad | What it means |\n|---|---|---|\n"
                 "| \"use 1\" | decision | Grip axis from the well line. |\n", encoding="utf-8")
    c = tmp_path / "c.md"
    c.write_text("2026-10-31, the owner: \"check usage term for me\"\nDone: T1 to T8.\n", encoding="utf-8")
    assert [r["date"] for r in feedback_rows(a) + feedback_rows(b) + feedback_rows(c)] == ["2026-11-16", "2026-10-22", "2026-10-31"]
    rec = Records(LocalStore(tmp_path / "db.sqlite"), fake_embed)
    assert import_feedback(rec, a, "dashboard") == (1, 0)
    assert import_feedback(rec, a, "dashboard") == (0, 1)
    assert rec.get("dec:1")["words"] == '(2026-11-16) "Board open, rest folded"'


def test_sections_and_owner_words():
    s = sections("## A\n\nThe owner's words (2026-11-03): \"x y\".\n\n## B\n\nz")
    assert [h for h, _ in s] == ["A", "B"] and owner_words(s[0][1]) == '(2026-11-03) "x y".'


def test_human_copy_lists_live_records(rec):
    a = rec.add("dec", "one", area="dashboard", check=False)
    rec.add("dec", "two", area="dashboard", supersedes=[a], check=False)
    text = rec.human_copy("dashboard")
    assert "dec:2" in text and "dec:1" not in text
    assert 0 < DUP <= 1


def test_reads_page_past_the_data_api_cap(rec, monkeypatch):
    import agent_bridge.records as R

    monkeypatch.setattr(R, "PAGE", 2)
    ids = [rec.add("dec", f"decision number {i} about topic {i * 7}", check=False) for i in range(5)]
    assert [r["id"] for r in rec.all("dec")] == ids and len(rec._vecs()) == 5


def test_family_gives_at_most_two_parts_and_names_the_parent(rec):
    # the owner, 2026-12-10: "A. Family link": rule:24 to rule:33 are parts of rule:34; a run gets at most 2 parts
    from agent_bridge.records import FAMILY, families

    p = rec.add("rule", "Report board attention rules")
    kids = [rec.add("rule", f"Board B{i} line {w}", new=True) for i, w in enumerate(["one", "two", "three"], 1)]
    for k in kids:
        rec.link(k, parent=p)
    other = rec.add("rule", "Commit only what is done", new=True)
    rows = rec.all()
    by = {r["id"]: r for r in rows}
    got = [r["id"] for r in families([by[i] for i in kids + [p, other]], rows)]
    assert FAMILY == 2 and got == kids[:2] + [other]
    assert [r["id"] for r in families([by[p], by[other]], rows)] == [p, other]
    with pytest.raises(ValueError):
        rec.link(p, parent=kids[0])  # a part can not be a parent: one level
    with pytest.raises(ValueError):
        rec.link(kids[0], parent="rule:99")
    block = rec.gate_for_run("Board B1 line one")["block"]
    assert f"{kids[0]} [rule] Board B1 line one (part of {p})" in block


def test_topic_page_groups_decided_rejected_and_replaced(rec):
    """The page per việc (the owner, 2026-12-15): a rejected option and a replaced decision are named as such."""
    old = rec.add("dec", "invite ticket drops at 20 percent", words_="(12-01) 20 percent", area="ChoiNao")
    new = rec.add("dec", "invite ticket drops at 35 percent", words_="(12-07) 35 percent", supersedes=[old], new=True, area="ChoiNao")
    bad = rec.add("att", "invite ticket sold only by bots", outcome="rejected", why="the owner wants the market")
    rec.add("find", "the boss room has six floors")
    page = rec.topic_page("invite ticket")
    assert f"**{new}**" in page and f"**{bad}**" in page and f"**{old}**" in page
    assert page.index("## Decided") < page.index(f"**{new}**") < page.index("## Rejected")
    assert page.index("## Replaced") < page.index(f"**{old}**") and f"→ {new}" in page
    assert "the owner wants the market" in page and "six floors" not in page
    assert rec.answer({"recordsTopic": "invite ticket", "area": "ChoiNao"})["text"].count("**dec:") == 2


def test_kb_hook_adds_matching_records_and_skips_a_dashboard_prompt(rec, monkeypatch):
    import io
    import json as js

    import agent_bridge.config as cfgmod
    import agent_bridge.records as recmod
    import agent_bridge.store as storemod

    rec.add("dec", "bridge restarts only on the owner word", area="dashboard")
    monkeypatch.setattr(cfgmod.Config, "load", classmethod(lambda cls: None))
    monkeypatch.setattr(storemod, "open_store", lambda cfg: rec.store)
    monkeypatch.setattr(recmod, "ollama_embed", lambda t, k="document", timeout=0: fake_embed(t, k))
    out = io.BytesIO()
    recmod.kb_hook(io.BytesIO(js.dumps({"prompt": "bridge restarts only on the owner word"}).encode()), out)
    ctx = js.loads(out.getvalue())["hookSpecificOutput"]["additionalContext"]
    assert "dec:1" in ctx and "In your reply, cite each id" in ctx and "step_update" not in ctx
    out = io.BytesIO()
    recmod.kb_hook(io.BytesIO(js.dumps({"prompt": "go\n<kb-records>\n- dec:1\n</kb-records>"}).encode()), out)
    assert out.getvalue() == b""
    monkeypatch.setattr(storemod, "open_store", lambda cfg: (_ for _ in ()).throw(SystemExit("no db")))
    out = io.BytesIO()
    recmod.kb_hook(io.BytesIO(js.dumps({"prompt": "bridge restarts"}).encode()), out)
    assert out.getvalue() == b""  # never stops a prompt


def test_kb_stop_sends_back_once_a_reply_that_misses_an_id(rec, monkeypatch, tmp_path):
    """The Stop hook (the owner, 2026-12-15, review 003d1f20: "add the stop hook")."""
    import io
    import json as js

    import agent_bridge.config as cfgmod
    import agent_bridge.records as recmod
    import agent_bridge.store as storemod

    rec.add("dec", "bridge restarts only on the owner word", area="dashboard")
    monkeypatch.setattr(cfgmod, "data_dir", lambda: tmp_path)
    monkeypatch.setattr(cfgmod.Config, "load", classmethod(lambda cls: None))
    monkeypatch.setattr(storemod, "open_store", lambda cfg: rec.store)
    monkeypatch.setattr(recmod, "ollama_embed", lambda t, k="document", timeout=0: fake_embed(t, k))

    def ask(prompt):
        recmod.kb_hook(io.BytesIO(js.dumps({"prompt": prompt, "session_id": "s-1"}).encode()), io.BytesIO())

    def stop(reply, active=False):
        out = io.BytesIO()
        recmod.kb_stop(io.BytesIO(js.dumps({"session_id": "s-1", "last_assistant_message": reply, "stop_hook_active": active}).encode()), out)
        return js.loads(out.getvalue()) if out.getvalue() else None

    ask("bridge restarts only on the owner word")
    got = stop("done")
    assert got["decision"] == "block" and "dec:1" in got["reason"]
    assert stop("done") is None  # asked once per prompt
    ask("bridge restarts only on the owner word")
    assert stop("- dec:1 applied: no restart") is None
    ask("bridge restarts only on the owner word")
    assert stop("done", active=True) is None  # the second stop always goes
    ask("bridge restarts only on the owner word")
    ask("zzz qqq")  # a new prompt with no match clears the old ids
    assert stop("done") is None


def test_query_of_drops_the_bridge_wrapper():
    from agent_bridge.inbox import _answer_text, parent_note
    from agent_bridge.records import query_of

    item = {"kind": "result", "title": "Office town: grown streets", "answer": {"choice": "Reviewed, see note", "text": "walk all streets"}}
    text = _answer_text(item) + "\n\n" + parent_note(["86890789e6e74963b9e0"])
    assert query_of(text) == '"Office town: grown streets" Choice: Reviewed, see note. Note: walk all streets'
    assert query_of("The owner answered 2 items; all their answers come together in this message.\n\n" + text).startswith('"Office town')
    assert query_of("plain message") == "plain message" and query_of("on the dashboard.") == "on the dashboard."


def test_search_vector_holds_the_owners_words_and_the_same_fact_vector_does_not(rec):
    rid = rec.add("dec", "Ship by push only", words_='(2026-12-19) "never do this, only push to github"', check=False)
    plain = rec.add("dec", "No words here", check=False)
    d = rec.store.get(f"recordVecs/{rid}")
    assert d["v"] == fake_embed(["Ship by push only"])[0] and d["w"] != d["v"] and "w" not in rec.store.get(f"recordVecs/{plain}")
    assert list(rec._vecs()[rid]) == d["v"] and list(rec._vecs(search=True)[rid]) == d["w"] and rec._vecs(search=True)[plain]  # kept in memory as arrays: the same numbers
    assert rec.search("never do this, only push to github", k=1)["results"][0]["id"] == rid
    rec.store.put_many({f"recordVecs/{rid}": {"v": d["v"], "hash": d["hash"]}}, log=False)  # a vector made by the older code
    assert rec.reindex() == 1 and rec.store.get(f"recordVecs/{rid}")["w"] == d["w"] and rec.reindex() == 0


def test_a_plan_with_many_records_gives_three_closest_and_leaves_room(rec):
    from agent_bridge.records import PLAN_GIVE

    for i in range(8):
        rec.add("dec", f"plan note {i} about topic{i}", plan="p1", check=False)
    own = rec.add("dec", "the step's own record", plan="p1", step="s2", check=False)
    free = rec.add("dec", "galaxy black hole glow", check=False)
    g = rec.gate_for_run("galaxy black hole glow and topic5", "p1", "s2")["ids"]
    loose = [i for i in g if i not in (own, free)]
    assert g[0] == own and free in g and len(loose) == PLAN_GIVE and "dec:6" in loose
    few = Records(rec.store, fake_embed)
    assert len(few.gate_for_run("anything", "p1", "s9")["ids"]) <= 4  # 3 plan records at most, plus a match


def test_bullet_log_rows_and_rows_a_session_already_stored(tmp_path):
    log = tmp_path / "log.md"
    log.write_text('- 2026-12-19, the owner (on "deploy was refused", galaxy 1bf0564): "never do this, only push to github". Meaning: (rule) ship by push only.\n'
                   "  Done: written.\n"
                   '- 2026-12-22, the owner (terminal): "walk all streets and push"\n  Meaning: walkers use the grown streets.\n'
                   '- 2026-12-22, the owner: "add the hook" Means: a hook keeps the copy fresh.\n', encoding="utf-8")
    rows = feedback_rows(log)
    assert [(r["date"], r["means"]) for r in rows] == [("2026-12-19", "(rule) ship by push only."), ("2026-12-22", "walkers use the grown streets."),
                                                       ("2026-12-22", "a hook keeps the copy fresh.")]
    assert rows[0]["words"] == '(on "deploy was refused", galaxy 1bf0564) "never do this, only push to github".'
    rec = Records(LocalStore(tmp_path / "db.sqlite"), fake_embed)
    by_hand = rec.add("dec", '2026-12-22, the owner (terminal): "walk all streets and push"; meaning the walkers', check=False)
    same = []
    assert import_feedback(rec, log, "dashboard", dry=True) == (2, 1) and len(rec.all()) == 1
    assert import_feedback(rec, log, "dashboard", project="kai", same=same) == (2, 1) and same == [[3, by_hand]]
    assert import_feedback(rec, log, "dashboard") == (0, 3)
    made = rec.all("dec")[1]
    assert made["text"] == "(rule) ship by push only." and made["project"] == "kai" and made["date"] == "2026-12-19"


def test_new_log_rows_are_imported_once_per_change(tmp_path):
    from agent_bridge.records import import_new_rows

    log = tmp_path / "log.md"
    log.write_text('- 2026-12-01, the owner: "first row here"\n', encoding="utf-8")
    rec = Records(LocalStore(tmp_path / "db.sqlite"), fake_embed)
    state = tmp_path / "state.json"
    assert import_new_rows(rec, state) == {}  # the KB holds no row of any log yet
    assert import_feedback(rec, log, "dashboard") == (1, 0)
    assert import_new_rows(rec, state) == {str(log): [0, 1]} and import_new_rows(rec, state) == {}
    log.write_text(log.read_text(encoding="utf-8") + '- 2026-12-02, the owner: "a second row, new"\n', encoding="utf-8")
    assert import_new_rows(rec, state, dry=True) == {str(log): [1, 1]} and len(rec.all()) == 1
    assert import_new_rows(rec, state) == {str(log): [1, 1]} and import_new_rows(rec, state) == {}
    assert rec.all("dec")[1]["area"] == "dashboard"


# -- the record vectors kept in memory (the owner, 2026-12-22, review a35f6191 v6: "A. Build it, measure, report before a push")

def test_the_vectors_in_memory_are_the_stored_ones_and_follow_every_write(rec, tmp_path):
    from agent_bridge.records import cached_vecs
    a = rec.add("dec", "Health keeps the watchdog only", check=False)
    stored = lambda: {d["__id"]: d for d in rec.store.find("recordVecs", with_id=True)}
    assert list(rec._vecs()[a]) == stored()[a]["v"]
    b = rec.add("dec", "The inbox shows every question under its review", words_="show the questions", check=False)
    got = rec._vecs(search=True)
    assert set(got) == {a, b} and list(got[b]) == stored()[b]["w"] and list(rec._vecs()[b]) == stored()[b]["v"]
    other = Records(LocalStore(tmp_path / "db.sqlite"), fake_embed, by="s2")  # another process writes: seen at the next read
    other.edit(a, text="Health keeps the watchdog and the restart log", words_="keep the restart log too")
    assert list(rec._vecs()[a]) == stored()[a]["v"]
    rec.store.delete(f"recordVecs/{b}")
    assert set(rec._vecs()) == {a} and set(cached_vecs(rec.store)) == {a}


def test_a_search_gives_the_same_records_with_the_vectors_in_memory(rec, monkeypatch):
    import agent_bridge.records as R
    for i, t in enumerate(["the watchdog restarts the bridge", "the inbox lists questions", "a plan has six parts", "the bridge restarts when idle"]):
        rec.add("dec", t, check=False)
    kept = [(r["id"], r["meaning"]) for r in rec.search("bridge restarts", k=4)["results"]]
    monkeypatch.setattr(R, "cached_vecs", lambda store: None)  # the old read, every vector from the database
    assert [(r["id"], r["meaning"]) for r in rec.search("bridge restarts", k=4)["results"]] == kept


def test_important_records_open_every_run_of_their_project(tmp_path):
    """The owner, 2026-12-24: "I want important for this knowledge"; "A. A real mark: shown first in every run and on
    the Knowledge page"."""
    from agent_bridge.localdb import LocalStore
    from agent_bridge.records import IMPORTANT_HEAD
    store = LocalStore(tmp_path / "data.sqlite")
    rec = Records(store, lambda t, k="document": (_ for _ in ()).throw(OSError("no ollama")), by="t")
    a = rec.add("rule", "The lookup is kept by triggers inside the database\nlong detail " * 3, words_="keep it", check=False)
    b = rec.add("dec", "Galaxy black hole glow is purple", words_="purple", check=False)
    c = rec.add("find", "A page gets at most 500 rows from one search", check=False)
    plain = rec.gate_for_run("galaxy black hole glow")
    assert IMPORTANT_HEAD not in plain["block"] and b in plain["ids"]  # no mark: the block is as before
    with pytest.raises(ValueError):
        rec.mark(a, True)  # an agent marks only with the owner's words
    rec.mark(a, True, "A. Approve all 12")
    rec.mark(c, True, "A. Approve all 12")
    got = rec.gate_for_run("galaxy black hole glow")
    lines = got["block"].splitlines()
    assert lines[0] == "<kb-records>" and lines[1] == IMPORTANT_HEAD
    assert lines[2].startswith(f"- {c} [finding] A page gets at most 500 rows") and lines[3] == f"- {a} [rule] The lookup is kept by triggers inside the database"
    assert lines[4].startswith("KB first: these records match") and got["ids"] == [b]  # important ones ask for no cite
    off = rec.gate_for_run("nothing that matches any record at all zzz")
    assert off["ids"] == [] and off["block"].splitlines()[1] == IMPORTANT_HEAD and off["block"].endswith("</kb-records>")  # shown with no match too
    rec.mark(a, True, "again"); rec.mark(a, False, "take it off")
    assert f"- {a} " not in rec.gate_for_run("galaxy")["block"] and rec.get(a)["importantWords"] == "take it off"
    other = Records(store, rec.embed, project="another")
    assert other.gate_for_run("galaxy black hole glow")["block"] == ""  # another project's runs never get them
