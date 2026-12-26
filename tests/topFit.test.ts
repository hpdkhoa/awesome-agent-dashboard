import { describe, expect, it } from "vitest";
import { readFileSync } from "node:fs";
import { keepOnScreen } from "../web/src/topFit";

// the ⋯ menu stays on the screen (the owner, 2026-12-26: "the hamburger button show need to go with responsive so it
// won't go out of the screen or block the view")
describe("keepOnScreen", () => {
  it("leaves a menu that is inside the screen where it is", () => {
    expect(keepOnScreen({ left: 1200, right: 1900, top: 60 }, 1920, 1080)).toEqual({ dx: 0, maxH: 1012 });
  });
  it("shifts a menu that passes the left edge back in", () => {
    // the ⋯ button near the left of a narrow bar: the menu, right edges in line, would start at -180
    expect(keepOnScreen({ left: -180, right: 120, top: 50 }, 390, 844).dx).toBe(188);
  });
  it("shifts a menu that passes the right edge back in", () => {
    expect(keepOnScreen({ left: 200, right: 420, top: 50 }, 390, 844).dx).toBe(-38);
  });
  it("keeps the left edge on screen when the menu is wider than the screen", () => {
    expect(keepOnScreen({ left: -40, right: 400, top: 50 }, 390, 844).dx).toBe(48);
  });
  it("caps the height at the room down to the screen's bottom", () => {
    expect(keepOnScreen({ left: 10, right: 300, top: 700 }, 390, 844).maxH).toBe(136);
    expect(keepOnScreen({ left: 10, right: 300, top: 840 }, 390, 844).maxH).toBe(96); // never a sliver
  });
});

// the Personal | Agent governor switch left the top bar (the owner, 2026-12-26: "no need of personal/Agent governor
// toggle anymore")
describe("top bar", () => {
  const page = readFileSync("web/src/Dashboard.tsx", "utf8");
  const css = readFileSync("web/src/ui.css", "utf8");
  it("draws no view switch", () => {
    expect(page).not.toContain("<ViewSwitch");
    expect(css).not.toContain(".view-switch");
  });
  it("has no Personal view: no Home page, no view state", () => {
    expect(page).not.toContain("PersonalHome");
    expect(page).not.toContain("switchView");
    expect(page).not.toContain('tab === "home"');
  });
  it("puts the middle into the ⋯ menu when the bar is tight", () => {
    expect(page).toContain('topTight ? [{ id: "waiting"');
    expect(page).toContain("{!topTight && <button className={waitCount");
  });
});
