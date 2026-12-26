// The shortcut map (the owner, 2026-12-15: "I want the shortcut mapping section, create it"; "List + remap").
import { beforeEach, describe, expect, it } from "vitest";

const store = new Map<string, string>();
(globalThis as { localStorage?: unknown }).localStorage = {
  getItem: (k: string) => store.get(k) ?? null, setItem: (k: string, v: string) => void store.set(k, v), removeItem: (k: string) => void store.delete(k),
};
const { KEYS, hit, keyName, parse, refuse, resetAll, setKey, show } = await import("../web/src/keyMap");
const { isSearchKey, isItemKey, pageKey, cursorKey } = await import("../web/src/keyNav");
const { isSendKey } = await import("../web/src/sendKey");

const el = (tagName: string, o: object = {}) => ({ tagName, ...o }) as unknown as EventTarget;
const k = (o: object) => ({ key: "", code: "", ctrlKey: false, metaKey: false, altKey: false, shiftKey: false, target: el("MAIN"), ...o });

describe("shortcut map", () => {
  beforeEach(() => resetAll());

  it("every default can be set again, and no two defaults clash", () => {
    for (const d of KEYS) expect(refuse(d.id, parse(d.chord)), d.id).toBe("");
  });

  it("shows names as the page writes them", () => {
    expect(keyName("search")).toBe("Ctrl + Space");
    expect(keyName("keys")).toBe("?");
    expect(keyName("lineStart")).toBe("Alt + 6");
    expect(show(parse("Ctrl+ArrowUp"))).toBe("Ctrl + Up");
  });

  it("a changed key works in its handler and the old one stops", () => {
    expect(setKey("search", parse("Alt+KeyK"))).toBe("");
    expect(isSearchKey(k({ key: "k", code: "KeyK", altKey: true }))).toBe(true);
    expect(isSearchKey(k({ key: " ", code: "Space", ctrlKey: true }))).toBe(false);
    expect(keyName("search")).toBe("Alt + K");
    expect(setKey("pageDown", parse("Ctrl+KeyJ"))).toBe("");
    expect(pageKey(k({ key: "j", code: "KeyJ", ctrlKey: true }))).toBe(1);
    expect(setKey("send", parse("Alt+Enter"))).toBe("");
    expect(isSendKey({ key: "Enter", code: "Enter", altKey: true, ctrlKey: false, metaKey: false, preventDefault() {} })).toBe(true);
    expect(isSendKey({ key: "Enter", code: "Enter", ctrlKey: true, metaKey: false, preventDefault() {} })).toBe(false);
    expect(setKey("lineStart", parse("Alt+KeyH"))).toBe("");
    expect(cursorKey(k({ code: "KeyH", altKey: true, shiftKey: true, target: el("TEXTAREA") }))).toEqual({ to: "lineStart", select: true });
  });

  it("refuses a clash, a typing key, a browser key and AltGr, with the reason", () => {
    expect(setKey("items", parse("Ctrl+Space"))).toMatch(/already "Search tabs/);
    expect(setKey("boxStart", parse("Alt+Shift+Digit6"))).toMatch(/already "Cursor to line start/); // Shift selects on Alt + 6
    expect(setKey("send", parse("KeyQ"))).toMatch(/would type/);
    expect(setKey("keys", parse("Digit5"))).toMatch(/kept for moving/);
    expect(setKey("search", parse("Ctrl+KeyC"))).toMatch(/browser's own/);
    expect(setKey("search", parse("Ctrl+Alt+KeyQ"))).toMatch(/AltGr/);
    expect(keyName("search")).toBe("Ctrl + Space");
  });

  it("the same press may serve keys that never meet: inside and outside a text box", () => {
    expect(setKey("items", parse("Alt+Digit6"))).toBe(""); // Alt + 6 is line start only inside a text box
    expect(isItemKey(k({ code: "Digit6", altKey: true }))).toBe(true);
    expect(isItemKey(k({ code: "Digit6", altKey: true, target: el("TEXTAREA") }))).toBe(false);
  });

  it("outside keys stay off in a text box; ? opens the map outside only", () => {
    expect(hit(k({ key: "?", code: "Slash", shiftKey: true }), "keys")).toBeTruthy();
    expect(hit(k({ key: "?", code: "Slash", shiftKey: true, target: el("TEXTAREA") }), "keys")).toBe(false);
  });

  it("Default and Reset all go back, and the choice is kept in this browser", () => {
    setKey("work", parse("Alt+KeyW"));
    expect(store.get("aad.keys")).toContain("Alt+KeyW");
    resetAll();
    expect(keyName("work")).toBe("Alt + 1");
  });
});
