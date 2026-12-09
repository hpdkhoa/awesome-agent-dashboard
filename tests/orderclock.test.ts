// The orders log v2 on the page (the owner, 2026-12-09: "Hybrid logical clock"): newest first by the clock.
import { describe, expect, it } from "vitest";
import { byClock, stampOf } from "../web/src/field";

const o = (id: string, at: string, hlc?: string, machine = "A") => ({ id, at, hlc, machine });

describe("orders sort by the hybrid logical clock", () => {
  it("an answer on box B whose wall clock is behind still shows after the ask on box A", () => {
    const ask = o("ask", "2026-12-09T10:00:02.000Z", "1796810402000.0000.A");
    const answer = o("answer", "2026-12-09T10:00:01.000Z", "1796810402000.0001.B", "B"); // B's wall is 1 s behind
    expect(byClock([ask, answer])!.map((x) => x.id)).toEqual(["answer", "ask"]);
  });
  it("an older line with no stamp sorts by its wall time, like the bridge", () => {
    expect(stampOf(o("x", "1970-01-01T00:00:01.000Z"))).toBe("0000000001000.0000.A");
    const old = o("old", "2026-12-08T05:09:13.570Z"), now = o("now", "2026-12-09T10:00:00.000Z", "1796810400000.0000.A");
    expect(byClock([old, now])!.map((x) => x.id)).toEqual(["now", "old"]);
  });
  it("no rows stays no rows", () => expect(byClock(null)).toBeNull());
});
