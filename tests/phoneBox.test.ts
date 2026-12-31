// Text boxes on a phone (the owner, 2026-12-08: "on mobile the input textbox is not resize, I need to place it on the
// screen good enough to stay on 1 screen with room for me to drag the page around the text box, use iphone 13 pro as
// default specs").
import { describe, expect, it } from "vitest";
import fs from "node:fs";
import { BOX_SHARE, GRIP, HAND_SHARE, PHONE_DEFAULT, boxCap, boxHeight, handHeight, inGrip } from "../web/src/phoneBox";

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

// the owner, 2026-12-08, on review 333a612b: "I want drag handle, markdown wordwrap"
describe("the phone drag handle", () => {
  it("is the bottom 44 px of the box", () => {
    expect(GRIP).toBe(44);
    expect(inGrip(590, 600)).toBe(true);
    expect(inGrip(556, 600)).toBe(true);
    expect(inGrip(555, 600)).toBe(false);
    expect(inGrip(601, 600)).toBe(false);
  });
  it("follows the finger, from the empty box up to 75% of the visible screen", () => {
    expect(HAND_SHARE).toBe(0.75);
    expect(handHeight(265, 150, 72, 664)).toBe(415);
    expect(handHeight(415, -200, 72, 664)).toBe(215);
    expect(handHeight(215, -900, 72, 664)).toBe(72);
    expect(handHeight(265, 900, 72, 664)).toBe(498);
  });
});

describe("word wrap", () => {
  // P7 (the owner, 2026-12-12: "Build and push P7"): text wraps between whole words; a word breaks only when it is wider
  // than its box. P8 (the owner, 2026-12-13: "Build and push P8"): code blocks keep their lines and scroll sideways.
  // Rewritten to these rules (the owner, 2026-12-13: "ok on update"); the old checks wanted "anywhere" and pre-wrap.
  const css = fs.readFileSync("web/src/ui.css", "utf8");
  it("wraps whole words inside the step card, the report cards and every box, and breaks code in text boxes", () => {
    expect(css).toMatch(/\.step-card \{ min-width: 0; overflow-wrap: break-word; \}/);
    expect(css).toMatch(/\.main, \.side, \.res-pop, \.modal \{ overflow-wrap: break-word; \}/);
    expect(css).toMatch(/textarea, \.resize-box[^{]*\{ white-space: pre-wrap; overflow-wrap: anywhere/);
    expect(css).not.toMatch(/\.(step-card|board-box|run-report|result-report)[^{]*\{[^}]*overflow-wrap: anywhere/);
  });
  it("keeps a markdown code block's lines whole and scrolls it sideways", () => {
    expect(css).toMatch(/\.md pre \{[^}]*overflow-x: auto/);
    expect(css).not.toMatch(/\.md pre[^{]*\{[^}]*white-space: pre-wrap/);
  });
});
