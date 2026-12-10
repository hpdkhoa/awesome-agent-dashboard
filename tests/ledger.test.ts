import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { buildLocked, closed, counts, featureRows, ledgerExtra, refusalNow, resumeLedger, roundLine, slotOps, slotRow, type Ledger } from "../web/src/ledger";

// Plan 744e27b6 s7, the step's check: "the counts match the store". The fixture is written by the bridge's own code
// (bridge/scripts/ledger_fixture.py: ledger.py on a store, one record per stage of a run), with the bridge's counts and
// its view's buildLocked beside each record. The page must give the same numbers and the same lock lines.
type Stage = { stage: string; features: string[]; ledger: Ledger; counts: Record<string, number>; buildLocked: string[] };
const stages = JSON.parse(readFileSync(new URL("./fixtures/ledger.json", import.meta.url), "utf8")) as Stage[];
const at = (name: string) => stages.find((s) => s.stage.startsWith(name))!;

describe("the ledger's numbers on the page are the store's", () => {
  it("has every stage of the bridge's run", () => expect(stages.length).toBe(11));
  for (const s of stages) {
    it(`counts and lock lines, ${s.stage}`, () => {
      expect(counts(s.ledger)).toEqual(s.counts);
      expect(buildLocked(s.ledger, s.features)).toEqual(s.buildLocked);
    });
  }
  it("says the count per round as the step words it", () => {
    expect(roundLine(at("round 1 answered").ledger.rounds[0])).toBe("open 6 -> 2");
    expect(roundLine(at("round 1 asked").ledger.rounds[0])).toBe("open 6 -> 6");
  });
});

describe("a slot's row", () => {
  const led = at("one spec line approved").ledger;
  const slot = (id: string, l = led) => l.slots.find((s) => s.id === id)!;
  it("shows the owner's words and the round that closed it", () => {
    expect(slotRow(slot("goal"))).toEqual({ state: "answered", words: "B; note: only invoices over 30 days", whose: "owner", closedBy: "round 1" });
    expect(slotRow(slot("out_of_scope"))).toEqual({ state: "waived", words: "Waive", whose: "owner", closedBy: "your Waive" });
  });
  it("never shows a session's assumption as the owner's words", () => {
    const waits = slot("walls", at("walls assumed").ledger);
    expect(slotRow(waits)).toMatchObject({ state: "assumed, waits for your tick", whose: "session", closedBy: "" });
    expect(closed(waits)).toBe(false);
    expect(slotRow(slot("walls"))).toMatchObject({ state: "assumed, ticked", whose: "session", closedBy: "your Tick" });
  });
  it("says an open slot that was asked is still open", () => {
    expect(slotRow(slot("goal", at("round 1 asked").ledger)).state).toBe("open, asked in round 1");
    expect(slotRow(slot("walls", at("fresh").ledger)).state).toBe("open");
  });
  it("offers only the moves the bridge takes on that state", () => {
    expect(slotOps(slot("walls", at("fresh").ledger))).toEqual(["waive"]);
    expect(slotOps(slot("walls", at("walls assumed").ledger))).toEqual(["tick", "waive", "reopen"]); // the owner: "add ask again"
    expect(slotOps(slot("walls"))).toEqual(["reopen"]);
    expect(slotOps(slot("goal"))).toEqual(["reopen"]);
    expect(slotOps(slot("out_of_scope"))).toEqual(["reopen"]);
  });
});

describe("a feature's row", () => {
  it("is approved only while the approved line is the line it has now", () => {
    const ok = at("all approved"), changed = at("a changed spec line");
    expect(featureRows(ok.ledger, ok.features).map((r) => r.approved)).toEqual([true, true]);
    expect(featureRows(changed.ledger, changed.features)).toMatchObject([
      { feature: "Late list", line: "Lists every invoice later than 60 days.", approved: false },
      { feature: "Export  CSV", approved: true },
    ]);
  });
  it("finds the spec line whatever the feature's letter case or spaces", () => {
    const s = at("all approved");
    expect(featureRows(s.ledger, ["  export   csv "])[0]).toMatchObject({ line: "Exports the late list as a CSV file.", approved: true });
  });
  it("has no line for a feature the session has not written", () => {
    const s = at("one spec line written");
    expect(featureRows(s.ledger, s.features)[1]).toEqual({ feature: "Export  CSV", line: "", approved: false, at: "" });
  });
});

describe("the section's header", () => {
  it("says the store's numbers and whether Build is locked", () => {
    const a = at("round 1 answered"), b = at("all approved"), c = at("walls assumed");
    expect(ledgerExtra(a.ledger, a.features)).toBe("4 of 6 slots closed · open 2 · 0 of 2 spec lines approved · Build locked");
    expect(ledgerExtra(c.ledger, c.features)).toBe("4 of 6 slots closed · open 1 · to tick 1 · 0 of 2 spec lines approved · Build locked");
    expect(ledgerExtra(b.ledger, b.features)).toBe("6 of 6 slots closed · open 0 · 2 of 2 spec lines approved · Build not locked");
  });
});

// Resume ledger (the owner, 2026-12-10: "add one more button in the ledge to auto resume the process of idea ledger").
describe("Resume ledger", () => {
  type St = { stage: string; features: string[]; ledger: Ledger };
  const all = JSON.parse(readFileSync(new URL("./fixtures/ledger.json", import.meta.url), "utf8")) as St[];
  const r = (name: string) => { const s = all.find((x) => x.stage.startsWith(name))!; return resumeLedger(s.ledger, s.features); };
  it("asks every open slot and writes every missing spec line on a fresh plan", () => {
    const x = r("fresh");
    expect(x.todo[0]).toBe("ask 6 open slots: Goal, Done means, Limits, Out of scope, Edge cases, Walls");
    expect(x.todo[1]).toMatch(/^write 2 spec lines: /);
    for (const id of ["goal", "done_means", "limits", "out_of_scope", "edge_cases", "walls"]) expect(x.text).toContain(`- ${id}: `);
    expect(x.text).toContain("ledger(op=get)");
  });
  it("never sends again a slot asked and waiting; lists it as the owner's", () => {
    const x = r("round 1 asked");
    expect(x.todo[0]).toBe("ask 2 open slots: Out of scope, Walls");
    expect(x.text).not.toContain("- goal: ");
    expect(x.owner[0]).toContain("Goal (round 1)");
  });
  it("leaves Tick and Approve to the owner", () => {
    const x = r("one spec line approved, one waits");
    expect(x.todo).toEqual([]);
    expect(x.text).toBe("");
    expect(x.owner.join(" ")).toContain("your Approve on");
  });
  it("asks again a slot the owner opened with Ask again", () => {
    expect(r("goal asked again").todo).toEqual(["ask 1 open slot: Goal"]);
  });
  it("has nothing to send when nothing locks Build", () => {
    const x = r("all approved");
    expect(x.todo).toEqual([]);
    expect(x.owner).toEqual([]);
  });
});

// The status bar's refused phase move as it stands now (the owner, 2026-12-10: "why this red line still on? the status
// need to reflect the real current one, not stale or deprecated").
describe("refused phase move, as it stands now", () => {
  type St = { stage: string; features: string[]; ledger: Ledger };
  const all = JSON.parse(readFileSync(new URL("./fixtures/ledger.json", import.meta.url), "utf8")) as St[];
  const at = (name: string) => all.find((x) => x.stage.startsWith(name))!;
  const old = "Build is locked by the idea ledger (the owner's pick \"3 gates\"): gate 2, features with no spec line: Late list. Only the owner closes these, on the plan page. Nothing was saved.";
  it("shows nothing once the ledger locks nothing (the owner's case)", () => {
    const s = at("all approved");
    expect(refusalNow(old, "build", "explore", s.ledger, s.features)).toBe("");
  });
  it("shows the lines of now, not the old ones, while the ledger still locks", () => {
    const s = at("one spec line approved, one waits");
    const now = refusalNow(old, "build", "explore", s.ledger, s.features);
    expect(now).toMatch(/^Build is locked by the idea ledger: gate 2, spec lines the owner has not approved: /);
    expect(now).not.toContain("no spec line: Late list");
  });
  it("shows nothing while the ledger is not read yet", () => {
    expect(refusalNow(old, "build", "explore", undefined, [])).toBe("");
  });
  it("shows nothing once the plan is in the asked phase", () => {
    expect(refusalNow("some other reason", "build", "build", null, [])).toBe("");
  });
  it("keeps any other reason as the bridge gave it", () => {
    expect(refusalNow("no plan p9", "build", "explore", null, [])).toBe("no plan p9");
  });
});
