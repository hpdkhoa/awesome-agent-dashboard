// The UX check button's run (plan 5061060a s4b): it measures and proposes, and never builds (dec:704).
import { describe, expect, it, vi } from "vitest";
vi.mock("../web/src/data", () => ({ startRun: vi.fn() }));
vi.mock("../web/src/runTarget", () => ({ RunTargetPicker: () => null, useRunTarget: () => ({}) }));
import { UX_PROMPT } from "../web/src/UxCheck";

describe("UX check prompt", () => {
  it("runs the ui-ux agent with the uxlab gate on every tab, both sizes", () => {
    expect(UX_PROMPT).toMatch(/ui-ux agent/);
    expect(UX_PROMPT).toMatch(/measure_tabs/);
    expect(UX_PROMPT).toMatch(/1920 x 1080/);
    expect(UX_PROMPT).toMatch(/390 x 844/);
  });
  it("posts one card and builds nothing", () => {
    expect(UX_PROMPT).toMatch(/one result card with inbox_result/);
    expect(UX_PROMPT).toMatch(/Build nothing/);
  });
});
