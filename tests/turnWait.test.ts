import { describe, expect, it } from "vitest";
import { turnWords } from "../web/src/TurnWait";

// the owner, 2027-01-01, "Long turn wait": "A. Show it + Send now"
describe("turnWords", () => {
  const now = Date.parse("2027-01-01T10:00:00Z");
  it("names the turn, how long it runs and what it works on", () => {
    expect(turnWords({ run: "568bf9720ce147f2a61f", startedAt: "2027-01-01T07:19:00Z", text: "build the floors" }, now))
      .toBe('Waits for turn 568bf972, running 2 h 41 min: "build the floors".');
    expect(turnWords({ run: "abcdef1234", startedAt: "2027-01-01T09:55:00Z" }, now)).toBe("Waits for turn abcdef12, running 5 min.");
  });
  it("says so when the turn is outside this bridge", () => {
    expect(turnWords(null, now)).toBe("Waits for the session's turn (outside this bridge) to end.");
  });
});
