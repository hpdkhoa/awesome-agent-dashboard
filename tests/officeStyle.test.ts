import { afterEach, expect, it, vi } from "vitest";
import { saveStyle, savedStyle } from "../web/src/officeStyle";

afterEach(() => vi.unstubAllGlobals());

it("the Office's style reads back; nothing saved, an unknown value or no storage is Soft", () => {
  const kept = new Map<string, string>();
  vi.stubGlobal("localStorage", { getItem: (k: string) => kept.get(k) ?? null, setItem: (k: string, v: string) => kept.set(k, v) });
  expect(savedStyle()).toBe("soft");
  saveStyle("neo"); expect(savedStyle()).toBe("neo");
  saveStyle("soft"); expect(savedStyle()).toBe("soft");
  kept.set("aad.office.style", "other"); expect(savedStyle()).toBe("soft");
  vi.stubGlobal("localStorage", { getItem: () => { throw new Error("no storage"); }, setItem: () => { throw new Error("no storage"); } });
  saveStyle("neo"); expect(savedStyle()).toBe("soft");
});
