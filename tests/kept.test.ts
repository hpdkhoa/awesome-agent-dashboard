// Text typed and not sent stays in this browser (web/src/kept.ts; the owner, 2026-11-30: "Keep it in the browser.").
import { beforeEach, describe, expect, it } from "vitest";
import { forgetText, keepText, keptText } from "../web/src/kept";

const store = new Map<string, string>();
let blocked = false;
(globalThis as any).localStorage = {
  getItem: (k: string) => { if (blocked) throw new Error("blocked"); return store.get(k) ?? null; },
  setItem: (k: string, v: string) => { if (blocked) throw new Error("full"); store.set(k, v); },
  removeItem: (k: string) => store.delete(k),
};
const DAY = 86400000;

describe("kept text", () => {
  beforeEach(() => (store.clear(), void (blocked = false)));
  it("keeps each box's own text, whole, with its spaces and lines", () => {
    keepText("plan.A", "one\n two ");
    keepText("plan.B", "three");
    expect(keptText("plan.A")).toBe("one\n two ");
    expect(keptText("plan.B")).toBe("three");
    expect(keptText("plan.C")).toBeNull();
  });
  it("drops a text that was emptied, sent, or is the saved one", () => {
    keepText("a", "x");
    keepText("a", "  ");
    keepText("b", "x");
    forgetText("b");
    keepText("c", "x");
    keepText("c", "saved ", "saved");
    expect(store.size).toBe(0);
  });
  it("drops a text not touched for 30 days, keeps one of 29", () => {
    const now = 100 * DAY;
    keepText("old", "x", "", now - 30 * DAY);
    keepText("new", "y", "", now - 29 * DAY);
    expect(keptText("old", now)).toBeNull();
    expect(keptText("new", now)).toBe("y");
  });
  it("a broken or blocked storage never breaks the box", () => {
    store.set("aad.kept", "{broken");
    expect(keptText("a")).toBeNull();
    keepText("a", "x");
    expect(keptText("a")).toBe("x");
    blocked = true;
    expect(() => (keepText("a", "y"), forgetText("a"))).not.toThrow();
    expect(keptText("a")).toBeNull();
  });
});
