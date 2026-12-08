// Text boxes on a phone (the owner, 2026-12-08: "on mobile the input textbox is not resize, I need to place it on the
// screen good enough to stay on 1 screen with room for me to drag the page around the text box, use iphone 13 pro as
// default specs").
import { describe, expect, it } from "vitest";
import fs from "node:fs";
import { BOX_SHARE, PHONE_DEFAULT, boxCap, boxHeight } from "../web/src/phoneBox";

describe("a phone text box", () => {
  it("takes at most 40% of the visible screen, so more than half stays free to drag the page", () => {
    expect(BOX_SHARE).toBeLessThan(0.5);
    expect(boxCap(844)).toBe(337); // iPhone 13 Pro, the whole screen
    expect(boxCap(664)).toBe(265); // with the browser bars
    expect(boxCap(380)).toBe(152); // with the keyboard open
  });
  it("falls back to the iPhone 13 Pro screen when the browser gives no height", () => {
    expect(PHONE_DEFAULT).toEqual({ width: 390, height: 844 });
    expect(boxCap(0)).toBe(337);
  });
  it("is as tall as its text up to the cap, then the text scrolls inside", () => {
    expect(boxHeight(120, 95, 265)).toEqual({ height: 120, scroll: false });
    expect(boxHeight(3076, 95, 265)).toEqual({ height: 265, scroll: true });
  });
  it("is never shorter than the empty box", () => {
    expect(boxHeight(20, 95, 265)).toEqual({ height: 95, scroll: false });
    expect(boxHeight(300, 95, 60)).toEqual({ height: 95, scroll: true });
  });
});

describe("word wrap", () => {
  const css = fs.readFileSync("web/src/ui.css", "utf8");
  it("breaks a long word inside the step card, the report cards and every text box", () => {
    expect(css).toMatch(/\.step-card \{[^}]*min-width: 0;[^}]*overflow-wrap: anywhere/);
    expect(css).toMatch(/\.board-box, \.run-report, \.result-report[^{]*\{ overflow-wrap: anywhere/);
    expect(css).toMatch(/textarea, \.resize-box[^{]*\{ white-space: pre-wrap; overflow-wrap: anywhere/);
  });
});
