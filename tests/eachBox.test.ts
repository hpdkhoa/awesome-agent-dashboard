// The owner, 2026-12-01, on the panels that asked only the first bridge (usage check, session and records search, the
// file picker): "build them all".
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { Box } from "../web/src/bridge";
import { boxFor, byId, fuse, silent, sumOf } from "../web/src/eachBox";

const reg = vi.hoisted(() => ({ docs: {} as Record<string, unknown> }));
vi.mock("../web/src/firebase", () => ({ db: {}, auth: { currentUser: { getIdToken: async () => "t" } } }));
vi.mock("firebase/firestore", () => ({
  collection: () => null, doc: () => null, setDoc: async () => undefined,
  getDocs: async () => ({ docs: Object.entries(reg.docs).map(([id, d]) => ({ id, data: () => d })) }),
}));
const { bridgePostEach } = await import("../web/src/bridge");
const box = (name: string, more: Partial<Box> = {}): Box => ({ name, url: `https://${name}`, plugged: true, db: "local", ...more });

describe("an ask to every bridge", () => {
  beforeEach(() => {
    reg.docs = { A: box("A"), B: box("B"), H: box("H", { db: "host", dbHost: "https://A" }), U: box("U", { plugged: false }) };
    vi.stubGlobal("fetch", async (u: string) => {
      if (u.startsWith("https://B")) throw new Error("off");
      if (u.startsWith("https://H")) return { ok: false, status: 400, json: async () => ({ error: "no Claude sign-in" }) };
      return { ok: true, status: 200, json: async () => ({ from: u }) };
    });
  });
  it("every plugged bridge is asked, one that is off or refuses is named, the others still answer", async () => {
    const got = await bridgePostEach<{ from: string }>("/usage", {});
    expect(got).toEqual([{ box: "A", got: { from: "https://A/usage" } }, { box: "B", error: "its bridge does not answer" }, { box: "H", error: "no Claude sign-in" }]);
    expect(silent(got)).toEqual(["B: its bridge does not answer", "H: no Claude sign-in"]);
  });
  it("no bridge to ask: it says so", async () => {
    await expect(bridgePostEach("/usage", {}, [])).rejects.toThrow("No bridge is plugged in");
  });
});

describe("the answers put together", () => {
  it("the search hits of two bridges are ranked together, word for word first", () => {
    const rows = [
      { id: "a1", meaning: 0.9, words: 0.2 }, { id: "a2", meaning: 0.4, words: 0.1 },
      { id: "b1", meaning: 0.95, words: 1 }, { id: "b2", meaning: 0.3, words: 1, exact: true },
    ];
    expect(fuse(rows).map((r) => r.id)).toEqual(["b2", "b1", "a1", "a2"]);
    expect(fuse([...rows].reverse()).map((r) => r.id)).toEqual(["b2", "b1", "a1", "a2"]); // the order of the bridges decides nothing
  });
  it("a bridge with no meaning (its Ollama is off) is ranked by words only", () => {
    expect(fuse([{ id: "n", meaning: null, words: 0 }, { id: "m", meaning: 0.7, words: 0.5 }]).map((r) => r.id)).toEqual(["m", "n"]);
  });
  it("one row per id", () => {
    expect(byId([{ id: "x", n: 1 }, { id: "x", n: 2 }, { id: "y", n: 3 }], (r) => r.id).map((r) => r.n)).toEqual([1, 3]);
  });
  it("the Firestore counts are added up, each share named; a bridge that is off adds none", () => {
    const all = [{ box: "A", got: { today: { reads: 1200 } } }, { box: "B", error: "off" }, { box: "C", got: { today: { reads: 30, writes: 4 } } }];
    expect(sumOf(all, "reads")).toEqual({ total: 1230, parts: [{ box: "A", n: 1200 }, { box: "C", n: 30 }] });
    expect(sumOf(all, "writes").total).toBe(4);
  });
  it("the file picker asks its machine's own bridge and never another", () => {
    const list = [box("A"), box("H", { db: "host" }), box("U", { plugged: false })];
    expect([boxFor(list, "A").url, boxFor(list, "H").url]).toEqual(["https://A", "https://H"]);
    expect(() => boxFor(list, "U")).toThrow("unplugged");
    expect(() => boxFor(list, "X")).toThrow("has not registered");
  });
});
