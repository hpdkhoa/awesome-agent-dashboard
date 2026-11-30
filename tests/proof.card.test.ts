// The step card's proof lines and the score section (the owner, 2026-12-01).
import { createElement as h } from "react";
import { renderToString } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { ProofLines, ScoreSection } from "../web/src/ProofView";
import { Section } from "../web/src/Section";

const text = (x: string) => x.replace(/<!-- -->/g, "").replace(/<[^>]+>/g, " ").replace(/\s+/g, " ");

describe("proof card", () => {
  it("counts the proven lines on its header and shows a run sent back", () => {
    const t = text(renderToString(h(ProofLines, { planId: "p", stepId: "s1", round: { id: "a", planId: "p", stepId: "s1", at: "t", tries: 1,
      fix: { commandId: "c", at: "t" }, lines: [{ id: "p1", line: "tests pass", by: "command", state: "pass" }, { id: "p2", line: "x", by: "picture", state: "fail" }] } })));
    expect(t).toContain("Proof lines");
    expect(t).toContain("1 of 2 proven · back with the run, try 1 of 2");
    expect(renderToString(h(ProofLines, { planId: "p", stepId: "s1" }))).toBe("");
  });
  it("shows the score on its header, and nothing when there is no verdict", () => {
    const s = { id: "p", planId: "p", answered: 10, overruled: 8, passes: 2, passesFailed: 0,
      rows: [{ at: "2026-11-25T04:35:00+00:00", stepId: "s1", llm: "not passed" as const, owner: "done" as const, overruled: true }] };
    expect(text(renderToString(h(ScoreSection, { s, planId: "p" })))).toContain("8 of 10 answered · 80%");
    expect(renderToString(h(ScoreSection, { s: null, planId: "p" }))).toBe("");
    expect(Section).toBeTruthy();
  });
});
