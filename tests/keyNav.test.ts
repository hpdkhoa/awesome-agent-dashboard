// s11 (the owner, 2026-12-14): Ctrl + Space opens the search popup; Ctrl + Backspace opens the item popup again,
// "Outside text boxes"; "Ctrl + Space only".
import { describe, expect, it } from "vitest";
import { isItemKey, isSearchKey, isTextBox, markJump, matches, nextAt, pageTop, rank, ranked } from "../web/src/keyNav";

const k = (o: Partial<{ key: string; code: string; ctrlKey: boolean; metaKey: boolean; altKey: boolean; target: unknown }>) =>
  ({ key: "", code: "", ctrlKey: false, metaKey: false, altKey: false, target: null, ...o }) as Parameters<typeof isItemKey>[0];
const el = (tagName: string, extra: Record<string, unknown> = {}) => ({ tagName, isContentEditable: false, ...extra }) as unknown as EventTarget;

describe("s11 keys", () => {
  it("Ctrl + Space is the search key; Ctrl + K and Cmd + Space are not", () => {
    expect(isSearchKey(k({ key: " ", code: "Space", ctrlKey: true }))).toBe(true);
    expect(isSearchKey(k({ key: "k", code: "KeyK", ctrlKey: true }))).toBe(false);
    expect(isSearchKey(k({ key: " ", code: "Space", metaKey: true }))).toBe(false);
    expect(isSearchKey(k({ key: " ", code: "Space" }))).toBe(false);
  });
  it("Ctrl + Backspace opens the items outside a text box and keeps word delete inside one", () => {
    expect(isItemKey(k({ key: "Backspace", ctrlKey: true, target: el("MAIN") }))).toBe(true);
    expect(isItemKey(k({ key: "Backspace", ctrlKey: true, target: el("BUTTON") }))).toBe(true);
    expect(isItemKey(k({ key: "Backspace", ctrlKey: true, target: el("INPUT", { type: "checkbox" }) }))).toBe(true);
    expect(isItemKey(k({ key: "Backspace", ctrlKey: true, target: el("TEXTAREA") }))).toBe(false);
    expect(isItemKey(k({ key: "Backspace", ctrlKey: true, target: el("INPUT", { type: "search" }) }))).toBe(false);
    expect(isItemKey(k({ key: "Backspace", ctrlKey: true, target: el("DIV", { isContentEditable: true }) }))).toBe(false);
    expect(isItemKey(k({ key: "Backspace", target: el("MAIN") }))).toBe(false);
    expect(isTextBox(null)).toBe(false);
  });
  it("search holds every word in any order; arrows stop at the ends", () => {
    expect(matches("UI/UX agent for the dashboard", "dash agent")).toBe(true);
    expect(matches("UI/UX agent for the dashboard", "dash plan")).toBe(false);
    expect(matches("anything", "  ")).toBe(true);
    expect(nextAt(2, 3, 1)).toBe(2); // stops at the last row
    expect(nextAt(0, 3, -1)).toBe(0); // stops at the top, never goes to the end
    expect(nextAt(1, 3, -1)).toBe(0);
    expect(nextAt(1, 3, 1)).toBe(2);
    expect(nextAt(0, 0, 1)).toBe(0);
  });
});

describe("Ctrl + Up and Down scroll one screen", () => {
  it("Ctrl + Up is -1, Ctrl + Down is 1; one-line boxes scroll, text areas keep the cursor move (\"One-line boxes scroll\")", async () => {
    const { pageKey } = await import("../web/src/keyNav");
    expect(pageKey(k({ key: "ArrowUp", ctrlKey: true, target: el("MAIN") }))).toBe(-1);
    expect(pageKey(k({ key: "ArrowDown", ctrlKey: true, target: el("BUTTON") }))).toBe(1);
    expect(pageKey(k({ key: "ArrowDown", target: el("MAIN") }))).toBe(0);
    expect(pageKey(k({ key: "ArrowDown", ctrlKey: true, target: el("TEXTAREA") }))).toBe(0);
    expect(pageKey(k({ key: "ArrowUp", ctrlKey: true, target: el("INPUT", { type: "search" }) }))).toBe(-1);
    expect(pageKey(k({ key: "ArrowDown", ctrlKey: true, target: el("INPUT", { type: "text" }) }))).toBe(1);
    expect(pageKey(k({ key: "ArrowDown", ctrlKey: true, target: el("DIV", { isContentEditable: true }) }))).toBe(0);
  });
});

describe("a lone Alt leaves a text box", () => {
  it("Alt down and up in a text box: out; Alt + a key, or outside a box, or AltGr: no", async () => {
    const { loneAlt } = await import("../web/src/keyNav");
    const box = el("TEXTAREA"), main = el("MAIN");
    let a = loneAlt(); a.down(k({ key: "Alt", altKey: true, target: box })); expect(a.up(k({ key: "Alt", target: box }))).toBe(true);
    a = loneAlt(); a.down(k({ key: "Alt", altKey: true, target: box })); a.down(k({ key: "d", altKey: true, target: box })); expect(a.up(k({ key: "Alt", target: box }))).toBe(false);
    a = loneAlt(); a.down(k({ key: "Alt", altKey: true, target: main })); expect(a.up(k({ key: "Alt", target: main }))).toBe(false);
    a = loneAlt(); a.down(k({ key: "Alt", altKey: true, ctrlKey: true, target: box })); expect(a.up(k({ key: "Alt", target: box }))).toBe(false);
  });
});

// two views (plan 320158045dcd43998eaf part V): dec:738 Ctrl + Shift + Space switches; dec:740 the owner's table
describe("two views: the switch key and each view's rows", () => {
  it("Ctrl + Shift + Space switches the view anywhere and is not the search key", async () => {
    const { isViewKey } = await import("../web/src/keyNav");
    const box = el("TEXTAREA");
    expect(isViewKey(k({ key: " ", code: "Space", ctrlKey: true, shiftKey: true } as never))).toBe(true);
    expect(isViewKey(k({ key: " ", code: "Space", ctrlKey: true, shiftKey: true, target: box } as never))).toBe(true);
    expect(isSearchKey(k({ key: " ", code: "Space", ctrlKey: true, shiftKey: true } as never))).toBe(false);
    expect(isViewKey(k({ key: " ", code: "Space", ctrlKey: true }))).toBe(false);
    expect(isViewKey(k({ key: " ", code: "Space", metaKey: true, shiftKey: true } as never))).toBe(false);
    expect(isViewKey(k({ key: " ", code: "Space", ctrlKey: true, altKey: true, shiftKey: true } as never))).toBe(false);
  });
  it("each view lists the rows of the table, the switch row on top with its chord", async () => {
    const { rowsFor } = await import("../web/src/views");
    expect(rowsFor("personal", "").map((r) => r.label)).toEqual(
      ["Switch to Agent governor", "Home", "Plans", "Sessions", "Runs", "Money", "Rates", "Storage", "Settings", "+ New task"]);
    expect(rowsFor("agent", "").map((r) => r.label)).toEqual(
      ["Switch to Personal", "Inbox", "Plans", "Sessions", "Runs", "Report", "Projects", "Records", "Office", "Settings", "+ Start"]);
    expect(rowsFor("personal", "")[0].chord).toBe("Ctrl + Shift + Space");
    expect(rowsFor("agent", "").some((r) => r.mark)).toBe(false);
  });
  it("typing finds the other view's tab, marked with that view; hidden tabs never show", async () => {
    const { rowsFor, viewOf } = await import("../web/src/views");
    expect(rowsFor("personal", "inbox")).toEqual([{ id: "inbox", label: "Inbox", mark: "Agent governor" }]);
    expect(rowsFor("agent", "mon")).toEqual([{ id: "money", label: "Money", mark: "Personal" }]);
    expect(rowsFor("personal", "rec").map((r) => r.mark)).toEqual(["Agent governor"]);
    expect(rowsFor("personal", "home")).toEqual([{ id: "home", label: "Home" }]);
    expect(rowsFor("agent", "home")).toEqual([]);
    expect(rowsFor("agent", "money", ["money"])).toEqual([]);
    expect(viewOf("inbox", "personal")).toBe("agent");
    expect(viewOf("plans", "personal")).toBe("personal");
    expect(viewOf("storage", "agent")).toBe("personal");
  });
  it("personal work is read from one field; a row without it is agent work", async () => {
    const { inView, isPersonal, firstTab } = await import("../web/src/views");
    const rows = [{ id: "a" }, { id: "b", personal: true }, { id: "c", personal: "yes" }];
    expect(rows.filter(isPersonal).map((r) => r.id)).toEqual(["b"]);
    expect(inView("personal", rows).map((r) => r.id)).toEqual(["b"]);
    expect(inView("agent", rows).map((r) => r.id)).toEqual(["a", "c"]); // Q13: personal work is hidden in Agent governor
    expect(firstTab("personal", "inbox")).toBe("home");
    expect(firstTab("personal", "money")).toBe("money");
    expect(firstTab("agent", "money")).toBe("inbox");
    expect(firstTab("agent", "plans")).toBe("plans");
  });
});

// the owner, 2026-12-15: "search will only search and sort the list, I can move like old time" (pick "Rank + keep all")
// and "I'll need the way to faster transverse in search box" (picks Ctrl + Up / Down one screen, Ctrl + Home / End)
describe("popup search ranks and keeps every row; the mark moves a screen at a time", () => {
  it("a start match beats a word start, which beats a match inside; no match is -1", () => {
    expect(rank("Plans", "pla")).toBe(0);
    expect(rank("Start plan", "pla")).toBe(1);
    expect(rank("Explain", "pla")).toBe(2);
    expect(rank("Inbox", "pla")).toBe(-1);
    expect(rank("Inbox", "  ")).toBe(0);
  });
  it("matches come first, best first, ties keep their place; the rest follow in their own order", () => {
    const rows = ["Inbox", "Explain", "Start plan", "Office", "Plans", "Plan parts"];
    const out = ranked(rows, "pla", (r) => r);
    expect(out.map((x) => x.row)).toEqual(["Plans", "Plan parts", "Start plan", "Explain", "Inbox", "Office"]);
    expect(out.map((x) => x.hit)).toEqual([true, true, true, true, false, false]);
  });
  it("Ctrl + Down / Up move one screen and stop at the ends; Ctrl + Home / End go to the first / last row", () => {
    const c = (key: string, code = key) => k({ key, code, ctrlKey: true });
    expect(markJump(c("ArrowDown"), 0, 40, 12)).toBe(12);
    expect(markJump(c("ArrowDown"), 35, 40, 12)).toBe(39);
    expect(markJump(c("ArrowUp"), 5, 40, 12)).toBe(0);
    expect(markJump(c("End"), 3, 40, 12)).toBe(39);
    expect(markJump(c("Home"), 30, 40, 12)).toBe(0);
    expect(markJump(k({ key: "ArrowDown", code: "ArrowDown" }), 0, 40, 12)).toBe(null);
    expect(markJump(c("ArrowDown"), 0, 0, 12)).toBe(null);
  });
});

// the owner (2026-12-17): "the Ctrl + Up and Ctrl + Down need a hold action to do page up and page down continously"
describe("a held Ctrl + Up or Down pages on", () => {
  const h = 900, max = 9000;
  it("a press at rest moves one screen from where the page is", () => {
    expect(pageTop({ top: 100, last: null, max, h, by: 1, repeat: false })).toBe(1000);
    expect(pageTop({ top: 100, last: 100, max, h, by: -1, repeat: false })).toBe(0);
  });
  it("a hold walks the page down: each repeat counts from the last stop once the running page is half done", () => {
    let top = 0, last: number | null = null, steps = 0;
    for (let i = 0; i < 60; i++) {
      const t = pageTop({ top, last, max, h, by: 1, repeat: i > 0 });
      if (t !== null) { last = t; steps++; }
      top = Math.min(last!, top + 300); // the smooth scroll moves 300 px per repeat
    }
    expect(top).toBe(max);
    expect(steps).toBeGreaterThan(9);
  });
  it("a repeat early in a running page waits; a let go stops within one screen", () => {
    expect(pageTop({ top: 100, last: 900, max, h, by: 1, repeat: true })).toBeNull();
    expect(pageTop({ top: 500, last: 900, max, h, by: 1, repeat: true })).toBe(1800);
  });
  it("stops at the ends", () => {
    expect(pageTop({ top: 8800, last: null, max, h, by: 1, repeat: true })).toBe(max);
    expect(pageTop({ top: 0, last: 0, max, h, by: -1, repeat: true })).toBe(0);
  });
});
