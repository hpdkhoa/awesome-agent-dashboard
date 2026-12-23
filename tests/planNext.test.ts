import { describe, expect, it } from "vitest";
import { endedChain, nextPhase } from "../web/src/planNext";
import { missedBoxes, noDataText } from "../web/src/bridgeHealth";

describe("a plan with every step done", () => {
  it("offers the next phase in the board's order, and none after Done", () => {
    expect(nextPhase("build")).toBe("verify");
    expect(nextPhase("optimize")).toBe("done");
    expect(nextPhase("done")).toBeNull();
  });
  it("drops the red line of an old stop once no step is left, and keeps it while one is", () => {
    const c = { state: "stopped" as const, reason: "step s1: the run ended with no done report" };
    expect(endedChain(c, 0)).toBeNull();
    expect(endedChain(c, 2)).toEqual({ bad: true, text: `stopped · ${c.reason}` });
    expect(endedChain({ state: "done", reason: "7 steps" }, 0)).toEqual({ bad: false, text: "all done · 7 steps" });
    expect(endedChain({ state: "on" }, 3)).toBeNull();
  });
});

describe("no box is read", () => {
  it("reads the boxes again when a plugged one keeps data here, and only then", () => {
    expect(missedBoxes(true, [{ plugged: true, db: "local" }])).toBe(true);
    expect(missedBoxes(false, [{ plugged: true, db: "local" }])).toBe(false);
    expect(missedBoxes(true, [{ plugged: false, db: "local" }, { plugged: true, db: "host" }])).toBe(false);
  });
  it("never says no bridge while one is plugged in", () => {
    expect(noDataText([{ plugged: true }])).toMatch(/^bridge on/);
    expect(noDataText([{ plugged: false }])).toMatch(/^no bridge plugged in/);
    expect(noDataText(null)).toMatch(/^no bridge plugged in/);
  });
});
