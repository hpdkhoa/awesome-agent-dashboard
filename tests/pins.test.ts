// Pinned sessions (pins.ts): this browser keeps the pins; pinned rows come first in pin order.
import { beforeEach, describe, expect, it } from "vitest";
// a plain store for node (no jsdom here): localStorage and window events
const store = new Map<string, string>();
Object.assign(globalThis, {
  localStorage: { getItem: (k: string) => store.get(k) ?? null, setItem: (k: string, v: string) => void store.set(k, v), removeItem: (k: string) => void store.delete(k), clear: () => store.clear() },
  window: { dispatchEvent: () => true },
});
import { PINS_KEY, pinnedFirst, readPins, togglePin } from "../web/src/pins";

describe("session pins", () => {
  beforeEach(() => localStorage.clear());
  it("pins and unpins, newest pin first", () => {
    togglePin("a"); togglePin("b");
    expect(readPins()).toEqual(["b", "a"]);
    togglePin("b");
    expect(readPins()).toEqual(["a"]);
    togglePin("a");
    expect(localStorage.getItem(PINS_KEY)).toBeNull();
  });
  it("reads bad storage as no pins", () => {
    localStorage.setItem(PINS_KEY, "{not json");
    expect(readPins()).toEqual([]);
    localStorage.setItem(PINS_KEY, JSON.stringify([1, "x", ""]));
    expect(readPins()).toEqual(["x"]);
  });
  it("puts pinned rows first in pin order, the rest keep their order", () => {
    const rows = ["s1", "s2", "s3", "s4"].map((id) => ({ id }));
    const g = pinnedFirst(rows, ["s3", "gone", "s1"]);
    expect(g.pinned.map((r) => r.id)).toEqual(["s3", "s1"]);
    expect(g.rest.map((r) => r.id)).toEqual(["s2", "s4"]);
  });
});
