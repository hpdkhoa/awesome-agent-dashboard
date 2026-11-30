// Needs per step and Run selected (the owner, 2026-11-30), the page's twin of bridge/tests/test_needs.py.
import { describe, expect, it } from "vitest";
import { needsLabel, needsNote, needsOf, selectedState } from "../web/src/needs";

const steps = [{ id: "a" }, { id: "b", needs: [] }, { id: "c", needs: ["a"] }, { id: "d", needs: ["c", "gone", "d"] }];

describe("needs", () => {
  it("reads the session's list, the owner's row wins", () => {
    expect(needsOf(steps)).toEqual({ a: null, b: [], c: ["a"], d: ["c"] });
    expect(needsOf(steps, { b: { needs: ["a"] }, c: { needs: "earlier" }, d: { needs: null } })).toEqual({ a: null, b: ["a"], c: null, d: ["c"] });
  });
  it("says the same words as the bridge", () => {
    expect([needsNote(null), needsNote([]), needsNote(["s1", "s2"])]).toEqual(["", " It needs no earlier step done.", " It needs: s1, s2."]);
    expect([needsLabel(null), needsLabel([]), needsLabel(["a"])]).toEqual(["all earlier", "none", "a"]);
  });
  it("shows which ticked steps start, wait or cannot start", () => {
    const n = needsOf(steps);
    const s = selectedState(steps, n, ["b", "d"], () => undefined);
    expect(s.b).toEqual({ can: true, wait: [], miss: [] });
    expect(s.d).toEqual({ can: false, wait: [], miss: ["c"] });
    const t = selectedState(steps, n, ["a", "c", "d"], () => undefined);
    expect([t.a.can, t.c.wait, t.d.wait]).toEqual([true, ["a"], ["c"]]);
    expect(selectedState(steps, n, ["c"], (x) => (x === "a" ? "checking" : undefined)).c).toEqual({ can: true, wait: ["a"], miss: [] });
    const loop = [{ id: "x", needs: ["y"] }, { id: "y", needs: ["x"] }];
    expect(selectedState(loop, needsOf(loop), ["x", "y"], () => undefined).x.can).toBe(false);
  });
});
