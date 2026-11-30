// Proof lines (the owner, 2026-12-01), the page's twin of bridge/tests/test_proof.py.
import { describe, expect, it } from "vitest";
import { linesOf, proofLabel, proofNote, share, type ProofLine } from "../web/src/proof";

const proof: ProofLine[] = [{ id: "p1", line: "all tests pass.", by: "command", command: "exit 0" }, { id: "p2", line: "the page shows it", by: "picture" }];

describe("proof", () => {
  it("says the same words as the bridge", () => {
    expect(proofNote({ id: "s1", check: "c", proof })).toBe(
      " Proof needed: p1 all tests pass (the bridge runs its command); p2 the page shows it (attach a picture that shows it).");
    expect(proofNote({ id: "s3", check: "c" })).toBe(" This step has no proof lines: first split its check with plan_version patch steps.s3.proof"
      + " = [line, by (command, picture or owner), command] in the check's own words, then make that proof while you work.");
    expect(proofNote({ id: "s3", check: " " })).toBe("");
  });
  it("shows the round's lines, else the plan's as open", () => {
    expect(linesOf(proof).map((x) => x.state)).toEqual(["open", "open"]);
    expect(linesOf(proof, { id: "a", planId: "p", stepId: "s", at: "t", lines: [{ ...proof[0], state: "pass" }] }).map((x) => x.state)).toEqual(["pass"]);
    expect(proofLabel(proof)).toContain("p1 all tests pass. (command: exit 0)");
    expect([share(8, 10), share(0, 0)]).toEqual(["80%", "none yet"]);
  });
});
