// What a running run's line says (web/src/pulse.ts); the bridge side is bridge/tests/test_pulse.py.
import { describe, expect, it, vi } from "vitest";
vi.mock("../web/src/bridge", () => ({ boxes: async () => [], postTo: async () => ({}) }));
import { pulseSay, type Got, type PulseRow } from "../web/src/pulse";

const T = Date.parse("2026-12-01T00:10:00Z");
const got = (row: Partial<PulseRow> | undefined = {}, more: Partial<Got> = {}, age = 1): Got => ({
  row: row && ({ run: "r", state: "thinking", hash: "ab12cd34", quiet: 3, ...row } as PulseRow),
  answer: { now: "2026-12-01T00:10:00Z", readAt: "", age, still: 120, rows: [], error: "" }, at: T, ...more,
});
const tool = { name: "Bash", what: "Run all tests", since: "2026-12-01T00:04:00Z", open: 1 };

describe("pulse line", () => {
  it("says the work, its hash and the running command with its time", () => {
    expect(pulseSay(got(), T).text).toBe("● working ab12cd34 · moved 3 s ago");
    expect(pulseSay(got({ state: "command", tool }), T).text).toBe("● command running ab12cd34 · moved 3 s ago · Bash: Run all tests · sent 6 min ago");
    expect(pulseSay(got({ state: "command", tool: { ...tool, atLeast: true } }), T).text).toContain("sent over 6 min ago");
  });
  it("marks no movement, a gone process and the owner's wait", () => {
    expect(pulseSay(got({ state: "still", quiet: 240, tool }), T)).toMatchObject({ tone: "warn", text: expect.stringContaining("no movement for 4 min") });
    expect(pulseSay(got({ state: "gone" }), T).tone).toBe("warn");
    expect(pulseSay(got({ state: "you" }), T)).toEqual({ tone: "you", text: "● waits for your answer" });
  });
  it("never shows an old look as work going on", () => {
    expect(pulseSay(got({}, {}, 11), T).text).toContain("not seen for 11 s");
    expect(pulseSay(got(), T + 12000).text).toContain("not seen for 13 s");
    expect(pulseSay(got({}, { error: "The PC does not answer" }), T).tone).toBe("warn");
    expect(pulseSay({ at: T, error: "no pulse on this PC" }, T).text).toContain("no pulse on this PC");
    expect(pulseSay(undefined, T).tone).toBe("ask");
  });
  it("never says stale or idle", () => {
    for (const s of ["thinking", "command", "you", "still", "gone", "ending", "unread"] as const)
      expect(pulseSay(got({ state: s, tool }), T).text).not.toMatch(/stale|idle/i);
  });
});
