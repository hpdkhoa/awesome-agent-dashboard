// plan 6ac2e964 s4: only filled intent fields go to the bridge; an all-empty box sends nothing
import { describe, expect, it } from "vitest";
import { filledIntent, INTENT_FIELDS } from "../web/src/IntentBox";

describe("intent box", () => {
  it("keeps filled fields, trimmed, and drops empty ones", () => {
    expect(filledIntent({ goal: "  titles on phone ", why: "", limits: "390 px" })).toEqual({ goal: "titles on phone", limits: "390 px" });
  });
  it("sends nothing when every field is empty", () => {
    expect(filledIntent({ goal: " ", done: "" })).toBeNull();
  });
  it("asks the idea-shaper fields in the bridge's order", () => {
    expect(INTENT_FIELDS.map(([k]) => k)).toEqual(["goal", "why", "limits", "done", "good", "bad"]);
  });
});
