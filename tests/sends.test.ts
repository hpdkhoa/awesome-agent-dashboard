// Continue on the box you pick (plan 765e20f1 s9; the owner: "Any box, send the copy."; "One ticket per copy and box, kept in
// no record."; "Boxes on the same database.").
import { beforeEach, describe, expect, it, vi } from "vitest";

const sent = vi.hoisted(() => ({ rows: [] as unknown[][] }));
vi.mock("../web/src/firebase", () => ({ db: {}, auth: {} }));
vi.mock("../web/src/data", () => ({
  sendMove: async (...a: unknown[]) => (sent.rows.push(["move", ...a.slice(1)]), "c1"),
  sendMoveOn: async (...a: unknown[]) => (sent.rows.push(["moveOn", ...a.slice(1)]), "c2"),
}));
vi.mock("../web/src/bridge", () => ({ BridgeDown: class BridgeDown extends Error {}, postTo: () => { throw new Error("no"); }, registry: async () => [] }));
const { places, continueOn } = await import("../web/src/sends");
const { BridgeDown } = await import("../web/src/bridge");

const B = (name: string, f: object = {}) => ({ name, url: `https://${name.toLowerCase()}`, plugged: true, db: "local", ...f });
const A = B("A"), BB = B("B", { db: "host", dbHost: "https://a/" }), C = B("C"), D = B("D", { plugged: false });
const up = (o: Record<string, "on" | "off" | "old"> = {}) => new Map(["a", "b", "c"].map((x) => [`https://${x}`, o[x] ?? "on"] as const));
const plan = { machine: "A" };
const on = (m = "A", state = "ready") => ({ machine: m, state }) as never;
const why = (ps: { name: string; why: string }[]) => Object.fromEntries(ps.map((p) => [p.name, p.why]));

describe("the boxes Continue can go to", () => {
  it("one box only, or a plan of a box not registered: no list, as before", () => {
    expect(places([A], up(), plan, on())).toEqual([]);
    expect(places([A, D], up(), plan, on())).toEqual([]);
    expect(places([BB, C], up(), plan, on())).toEqual([]);
  });
  it("the box that has the copy first; a box on the same database can be picked, one with its own cannot; unplugged left out", () => {
    const p = places([C, BB, A, D], up(), plan, on());
    expect(p.map((x) => x.name)).toEqual(["A", "B", "C"]);
    expect(why(p)).toEqual({ A: "", B: "", C: "it has its own database: it does not see this plan" });
    expect(places([A, BB], up(), plan, on("B")).map((x) => x.name)).toEqual(["B", "A"]);
  });
  it("the box that has the copy is off: the others say so; a box that is off says so", () => {
    expect(why(places([A, BB], up({ b: "off" }), plan, on("B")))).toEqual({ B: "its bridge is off", A: "box B, which has the copy, is off" });
    expect(why(places([A, BB], up({ b: "off" }), plan, on()))).toEqual({ A: "", B: "its bridge is off" });
    expect(why(places([A, BB], up({ b: "old" }), plan, on()))).toEqual({ A: "", B: "update its bridge first" });
    expect(why(places([A, BB], up({ b: "old" }), plan, on("B")))).toEqual({ B: "update its bridge first", A: "update the bridge of box B first, it has the copy" });
    expect(why(places([A, BB], up(), plan, on("Z")))).toEqual({ A: "box Z, which has the copy, is not plugged in", B: "box Z, which has the copy, is not plugged in" });
  });
  it("no copy, or one that is gone: its own box only", () => {
    expect(why(places([A, BB], up(), plan, undefined))).toEqual({ A: "", B: "this run has no copy to send" });
    expect(why(places([A, BB], up(), plan, on("A", "removed")))).toEqual({ A: "", B: "the run's copy is not there any more" });
  });
});

describe("the press", () => {
  const calls: [string, Record<string, unknown>][] = [];
  const answers = (need: unknown[], fail: Record<string, Error> = {}) => (async (url: string, _p: string, body: Record<string, unknown>) => {
    calls.push([url, body]);
    if (fail[`${url} ${body.op}`]) throw fail[`${url} ${body.op}`];
    return body.op === "need" ? { copies: need } : body.op === "ticket" ? { ticket: `T-${body.copyId}` } : { sendId: `S-${body.copyId}` };
  }) as never;
  const r = { id: "r1", stepId: "s1", run: 1 } as never, p = { id: "p", machine: "A" } as never;
  const need = (id: string, machine: string) => ({ id, machine, stepId: "s1", run: 1 });
  beforeEach(() => { calls.length = 0; sent.rows.length = 0; });

  it("a ticket from the box that has the copy, for the picked box; the picked box takes it; then the move", async () => {
    expect(await continueOn(p, r, "s2", { name: "B", url: "https://b", why: "" }, [A, BB], answers([need("r1", "A")]))).toBe("c2");
    expect(calls).toEqual([
      ["https://b", { op: "need", planId: "p", resultId: "r1", next: "s2" }],
      ["https://a", { op: "ticket", copyId: "r1", box: "B" }],
      ["https://b", { op: "take", copyId: "r1", url: "https://a", ticket: "T-r1" }]]);
    expect(sent.rows).toEqual([["moveOn", r, "s2", "B", { r1: "S-r1" }]]);
    expect(JSON.stringify(sent.rows)).not.toContain("T-r1"); // no record has the ticket
  });
  it("two copies on two boxes", async () => {
    await continueOn(p, r, "s3", { name: "B", url: "https://b", why: "" }, [A, BB, B("E", { dbHost: "https://a" })], answers([need("r1", "A"), need("r2", "E")]));
    expect(sent.rows[0][4]).toEqual({ r1: "S-r1", r2: "S-r2" });
    expect(calls.filter(([, b]) => b.op === "ticket").map(([u]) => u)).toEqual(["https://a", "https://e"]);
  });
  it("on the plan's own box with nothing to send: the move as before", async () => {
    expect(await continueOn(p, r, "s2", { name: "A", url: "https://a", why: "" }, [A, BB], answers([]))).toBe("c1");
    expect(sent.rows).toEqual([["move", r, "continue", "s2"]]);
  });
  it("on another box that has it already: that box makes the move, nothing is sent", async () => {
    expect(await continueOn(p, r, "s2", { name: "B", url: "https://b", why: "" }, [A, BB], answers([]))).toBe("c2");
    expect(sent.rows).toEqual([["moveOn", r, "s2", "B", {}]]);
  });
  it("the box that has it is off, unplugged or refuses: no move", async () => {
    const go = (fail: Record<string, Error>, boxes = [A, BB]) => continueOn(p, r, "s2", { name: "B", url: "https://b", why: "" }, boxes as never, answers([need("r1", "A")], fail));
    await expect(go({ "https://a ticket": new BridgeDown("x") })).rejects.toThrow("Box A, which has the copy of s1 run 1, is off: nothing was sent.");
    await expect(go({ "https://a ticket": new Error("a run works in that copy now") })).rejects.toThrow("a run works in that copy now");
    await expect(go({ "https://b take": new Error("no room") })).rejects.toThrow("no room");
    await expect(go({}, [BB])).rejects.toThrow("is on box A, which is not plugged in");
    expect(sent.rows).toEqual([]);
  });
});
