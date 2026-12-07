"""Writes tests/fixtures/ledger.json: ledgers made by the bridge's own code (ledger.py) at each stage of a run, each with
the bridge's counts and its view's buildLocked. The page test (tests/ledger.test.ts) must give the same numbers and lines.
    python bridge/scripts/ledger_fixture.py bridge tests/fixtures/ledger.json"""
import json, pathlib, sys
root = pathlib.Path(sys.argv[1]); sys.path[:0] = [str(root), str(root / "tests")]
from agent_bridge import ledger
from agent_bridge.inbox import Inbox
from test_inbox import FakeStore, owner_answers
from test_ledger import PARTS, q
ledger.kb_decision = lambda store, by="bridge": (lambda text, words, plan, source: "dec:1")
ledger._now = lambda: "2026-12-07T10:00:00+00:00"
parts = {**PARTS, "board": {**PARTS["board"], "product": [{"feature": "Late list", "steps": ["s1"]}, {"feature": "Export  CSV", "steps": ["s1"]}]}}
feats = ledger.features_of(parts)
store = FakeStore(); ib = Inbox(store, "PC", [], "s1", "/x"); pid = ib.plan_start("p", parts=parts)
out = []
def snap(stage):
    led = json.loads(json.dumps(store.get(f"planLedgers/{pid}")))
    v = ledger.view(store, pid, parts)
    out.append({"stage": stage, "features": feats, "ledger": led, "counts": v["counts"], "buildLocked": v["buildLocked"]})
snap("fresh: six open slots")
ids = ib.post_batch([q("goal"), q("done_means"), q("limits"), q("edge_cases")])
snap("round 1 asked, no answer yet")
for i, c in zip(ids, "BAAA"):
    owner_answers(store, i, c, "only invoices over 30 days" if i == ids[0] else ""); ib.take_answer(i)
snap("round 1 answered: open 6 -> 2")
ledger.assume(store, pid, "walls", "No wall beyond the global rules")
snap("walls assumed, not ticked")
ledger.spec_set(store, pid, "Late list", "Lists every invoice later than 30 days, newest first.", parts)
snap("one spec line written, one feature with none")
ledger.owner(store, pid, "waive", slot="out_of_scope", words="Waive")
snap("out_of_scope waived")
ledger.owner(store, pid, "tick", slot="walls", words="Tick")
snap("walls ticked: gate 1 passes")
ledger.spec_set(store, pid, "export csv", "Exports the late list as a CSV file.", parts)
ledger.owner(store, pid, "approve_spec", feature="Late list", words="Approve")
snap("one spec line approved, one waits")
ledger.owner(store, pid, "approve_spec", feature="Export CSV", words="Approve")
snap("all approved: nothing locks Build")
ledger.spec_set(store, pid, "Late list", "Lists every invoice later than 60 days.", parts)
snap("a changed spec line loses its approval")
ledger.owner(store, pid, "reopen", slot="goal", words="Ask again")
snap("goal asked again: open")
pathlib.Path(sys.argv[2]).parent.mkdir(parents=True, exist_ok=True)
pathlib.Path(sys.argv[2]).write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
for o in out: print(o["stage"], "|", o["counts"], "|", o["buildLocked"])
