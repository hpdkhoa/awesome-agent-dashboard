import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { LedgerBody, LedgerSection } from "../web/src/LedgerView";
import type { Plan } from "../web/src/data";
import type { Ledger } from "../web/src/ledger";

// Plan 744e27b6 s7: "A folded Ledger section on the plan: one row per slot with its state, the owner's words and the
// round that closed it; the count per round ("open 6 -> 2"); a Waive tick, owner only. [...] a Tick on an assumed slot,
// an Ask again on a closed slot, and one row per feature with its spec line and an Approve button [...] the section
// shows what still locks Build".
type Stage = { stage: string; features: string[]; ledger: Ledger; buildLocked: string[] };
const stages = JSON.parse(readFileSync(new URL("./fixtures/ledger.json", import.meta.url), "utf8")) as Stage[];
const at = (name: string) => stages.find((s) => s.stage.startsWith(name))!;
const draw = (name: string) => {
  const s = at(name);
  return renderToStaticMarkup(createElement(LedgerBody, { led: s.ledger, features: s.features, press: () => undefined }));
};
const row = (html: string, attr: string) => html.split("<li ").find((x) => x.startsWith(attr)) ?? "";

describe("the Ledger section", () => {
  it("starts folded on the plan", () => {
    const html = renderToStaticMarkup(createElement(LedgerSection, { plan: { id: "p1", machine: "PC" } as Plan }));
    expect(html).toContain("Ledger");
    expect(html).toContain('aria-expanded="false"');
  });
  it("has one row per slot, in the ledger's order", () => {
    const html = draw("fresh");
    expect([...html.matchAll(/data-slot="([a-z_]+)"/g)].map((m) => m[1])).toEqual(["goal", "done_means", "limits", "out_of_scope", "edge_cases", "walls"]);
  });
  it("shows the state, the owner's words and the round that closed a slot", () => {
    const goal = row(draw("round 1 answered"), 'data-slot="goal"');
    expect(goal).toContain('data-state="answered"');
    expect(goal).toContain("Your words: </span>“B; note: only invoices over 30 days”");
    expect(goal).toContain("closed by round 1");
  });
  it("shows the count per round", () => {
    expect(draw("round 1 answered")).toContain("<b>Round 1</b>: open 6 -&gt; 2");
  });
  it("offers Waive on an open slot only, Tick on an assumed one, Ask again on a closed one", () => {
    const html = draw("walls assumed");
    expect([...html.matchAll(/data-press="waive:([a-z_]+)"/g)].map((m) => m[1])).toEqual(["out_of_scope", "walls"]);
    expect([...html.matchAll(/data-press="tick:([a-z_]+)"/g)].map((m) => m[1])).toEqual(["walls"]);
    expect([...html.matchAll(/data-ask="([a-z_]+)"/g)].map((m) => m[1])).toEqual(["goal", "done_means", "limits", "edge_cases", "walls"]); // also the assumption that waits
    expect(row(html, 'data-slot="walls"')).toContain("The session assumes: </span>“No wall beyond the global rules”");
  });
  it("has one row per feature with its spec line, and Approve only on a line that waits", () => {
    const html = draw("one spec line approved");
    expect([...html.matchAll(/data-feature="([^"]+)"/g)].map((m) => m[1])).toEqual(["Late list", "Export  CSV"]);
    expect(row(html, 'data-feature="Late list"')).toContain("Lists every invoice later than 30 days, newest first.");
    expect(row(html, 'data-feature="Late list"')).toContain(">approved<");
    expect([...html.matchAll(/data-press="approve_spec:([^"]+)"/g)].map((m) => m[1])).toEqual(["Export  CSV"]);
    expect(row(draw("one spec line written"), 'data-feature="Export  CSV"')).toContain("no spec line yet");
  });
  it("shows what still locks Build, in the bridge's lines, and says so when nothing does", () => {
    const s = at("out_of_scope waived"), html = draw("out_of_scope waived");
    expect(s.buildLocked.length).toBe(3);
    for (const line of s.buildLocked) expect(html).toContain(`<li>${line}</li>`);
    expect(html).toContain("Build is locked");
    const free = draw("all approved");
    expect(free).toContain("Nothing in the ledger locks Build");
    expect(free).not.toContain("gate 1");
    expect(free).not.toContain("gate 2");
  });
  it("offers no press while one is on its way, or with nobody to take it", () => {
    const s = at("walls assumed");
    const sent = renderToStaticMarkup(createElement(LedgerBody, { led: s.ledger, features: s.features, press: () => undefined, sent: "waive:walls:" }));
    expect(sent.match(/data-press="[^"]+"/g)!.length).toBe((sent.match(/disabled=""/g) ?? []).length - (sent.match(/data-ask=/g) ?? []).length);
    expect(sent).toContain("Sent");
  });
});

describe("the Resume ledger button", () => {
  const s = stages.find((x) => x.stage.startsWith("fresh"))!;
  const done = stages.find((x) => x.stage.startsWith("all approved"))!;
  const html = (st: Stage, resume?: (t: string) => void, resumed = false) =>
    renderToStaticMarkup(createElement(LedgerBody, { led: st.ledger, features: st.features, press: () => undefined, resume, resumed }));
  it("is on when the session has work, and says what it will do", () => {
    const h = html(s, () => undefined);
    expect(h).toMatch(/<button class="chip" data-press="resume">Resume ledger<\/button>/);
    expect(h).toContain("The session will ask 6 open slots");
  });
  it("is off with nothing for the session, after a press, and with no session to take it", () => {
    expect(html(done, () => undefined)).toMatch(/disabled="" data-press="resume"/);
    expect(html(done, () => undefined)).toContain("Nothing for the session to do");
    expect(html(s, () => undefined, true)).toContain("Sent to the plan&#x27;s session");
    expect(html(s)).toMatch(/disabled="" data-press="resume"/);
  });
});
