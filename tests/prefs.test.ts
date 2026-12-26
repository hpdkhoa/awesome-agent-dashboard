// Settings tab (the owner, 2026-11-14: "this setting is browser/instance only"): a saved or imported file is cleaned to
// valid settings, only changes are saved, and the defaults keep the page as it was.
import { describe, expect, it } from "vitest";
import { DEFAULTS, diff, normalize } from "../web/src/prefs";

describe("browser settings", () => {
  it("defaults: P1 text size, 32 px root (body 30 px) and 19 px on a phone; line height 1.5, system font and theme", () => {
    expect(DEFAULTS).toMatchObject({ size: 32, phoneSize: 19, lineHeight: 1.5, font: "system", theme: "system", density: "normal", startTab: "inbox" });
    expect(diff(DEFAULTS)).toEqual({});
  });
  it("unknown keys go, wrong values fall back, numbers are clamped", () => {
    const s = normalize({ size: 99, lineHeight: "big", theme: "neon", font: "tahoma", evil: 1, phoneSize: 5 });
    expect(s.size).toBe(40);
    expect(s.lineHeight).toBe(1.5);
    expect(s.theme).toBe("system");
    expect(s.font).toBe("tahoma");
    expect(s.phoneSize).toBe(13);
    expect("evil" in s).toBe(false);
  });
  it("a custom font name cannot carry CSS; an accent must be #rrggbb", () => {
    const s = normalize({ fontCustom: "Arial; } body { background: url(x)", accent: "red" });
    expect(s.fontCustom).not.toMatch(/[;{}()]/);
    expect(s.accent).toBe("");
    expect(normalize({ accent: "#12abEF" }).accent).toBe("#12abEF");
  });
  it("only Storage can hide (Money and Rates left the page: a saved money tab is dropped), and a hidden start tab falls back to Inbox", () => {
    const s = normalize({ hiddenTabs: ["storage", "money", "inbox", "plans"], startTab: "money" });
    expect(s.hiddenTabs).toEqual(["storage"]);
    expect(s.startTab).toBe("inbox");
  });
  it("only changes are saved", () => {
    expect(diff({ ...DEFAULTS, size: 18, tabular: true })).toEqual({ size: 18, tabular: true });
  });
});

describe("the Office tab", () => {
  it("can be the tab this browser opens on, and cannot be hidden", () => {
    expect(normalize({ startTab: "office" }).startTab).toBe("office");
    expect(normalize({ startTab: "home" }).startTab).toBe(normalize({}).startTab); // Home left with the Personal view (2026-12-26): a saved "home" falls back
    expect(normalize({ hiddenTabs: ["office"] }).hiddenTabs).toEqual([]);
  });
});
