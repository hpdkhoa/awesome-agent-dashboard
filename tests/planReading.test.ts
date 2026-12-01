// A plan is never shown as empty while its records are not read (the owner, 2026-12-01: "sometime the plan loaded but
// without the step status and the run data, loaded as empty and new plan"; pick "All three"): web/src/fs.ts against two
// boxes in memory, one with the plan ("win") and one with nothing ("lin").
import { beforeEach, describe, expect, it, vi } from "vitest";
import { FakeBox } from "./fakeBox";

const st = vi.hoisted(() => ({ win: null as any, lin: null as any, refuse: {} as Record<string, number>, drop: {} as Record<string, number> }));
vi.mock("../web/src/bridge", () => {
  class BridgeDown extends Error {}
  return {
    BridgeDown,
    boxes: async () => [st.win, st.lin].filter(Boolean).map((b) => ({ name: b.name, url: b.url, db: "local", plugged: true })),
    postTo: async (url: string, _path: string, body: { op: string }) => {
      const b = url === st.win.url ? st.win : st.lin;
      const key = b.name + body.op;
      if (st.refuse[key] > 0) {
        st.refuse[key]--;
        throw Object.assign(new Error("sign in again"), { status: 401 });
      }
      if (st.drop[key] > 0) {
        st.drop[key]--;
        throw new BridgeDown("no answer");
      }
      if (b.off) throw new BridgeDown("off");
      return b.answer(body);
    },
  };
});

const wait = (ms: number) => new Promise((r) => setTimeout(r, ms));
type Fs = typeof import("../web/src/fs");
let fs: Fs;
beforeEach(async () => {
  vi.resetModules();
  st.refuse = {};
  st.drop = {};
  st.win = new FakeBox("win", "http://win");
  st.lin = new FakeBox("lin", "http://lin");
  for (const s of ["s1", "s2", "s3"]) st.win.put(`planSteps/p_${s}`, { planId: "p", stepId: s, state: "done" });
  st.win.put("planPicks/p", { planId: "p" });
  st.lin.put("sessions/l1", { id: "l1" });
  st.win.put("sessions/w1", { id: "w1" });
  fs = await import("../web/src/fs");
});
const steps = (got: number[]) =>
  fs.onSnapshot(fs.query(fs.collection(null, "planSteps"), fs.where("planId", "==", "p")) as never, ((s: { size: number }) => got.push(s.size)) as never);
const picks = (got: boolean[]) => fs.onSnapshot(fs.doc(null, "planPicks", "p"), (s) => got.push(s.exists()));

describe("a plan's records with a second, empty box", () => {
  it("a refused first read shows nothing, names the box, and is asked again", async () => {
    st.refuse.winfind = 1;
    const got: number[] = [];
    const stop = steps(got);
    await wait(500);
    expect(got).toEqual([]);
    expect(fs.stuckBoxes()).toEqual(["win"]);
    await wait(5500);
    expect(got).toEqual([3]);
    expect(fs.stuckBoxes()).toEqual([]);
    stop();
  });

  it("a box that keeps refusing never gives an empty plan", async () => {
    st.refuse.winfind = 1000;
    const got: number[] = [];
    const stop = steps(got);
    await wait(11500);
    expect(got).toEqual([]);
    expect(st.refuse.winfind).toBeLessThanOrEqual(998); // asked again, more than once
    expect(fs.stuckBoxes()).toEqual(["win"]);
    stop();
    expect(fs.stuckBoxes()).toEqual([]);
  });

  it("a refused later read keeps the last good rows, and the other box's change still shows", async () => {
    const got: number[] = [];
    const stop = steps(got);
    await wait(300);
    st.refuse.winfind = 1000;
    st.lin.put("planSteps/p_s4", { planId: "p", stepId: "s4", state: "done" });
    await wait(1500);
    expect(got).toEqual([3, 4]);
    st.refuse.winfind = 0;
    st.win.put("planSteps/p_s5", { planId: "p", stepId: "s5", state: "now" });
    await wait(6000);
    expect(got[got.length - 1]).toBe(5);
    expect(Math.min(...got)).toBe(3);
    stop();
  });

  it("one record: dropped reads of a box that is on are not 'no such record'", async () => {
    st.drop.winget = 4;
    const got: boolean[] = [];
    const stop = picks(got);
    await wait(14000);
    expect(got).toEqual([true]);
    stop();
  });

  it("one record: a refused read is not 'no such record'", async () => {
    st.refuse.winget = 1;
    const got: boolean[] = [];
    const stop = picks(got);
    await wait(6000);
    expect(got).toEqual([true]);
    stop();
  });

  it("a record no box has is still 'none'", async () => {
    const got: boolean[] = [];
    const stop = fs.onSnapshot(fs.doc(null, "planPicks", "other"), (s) => got.push(s.exists()));
    await wait(300);
    expect(got).toEqual([false]);
    stop();
  });

  it("a plan with no records is still read as empty", async () => {
    const got: number[] = [];
    const stop = fs.onSnapshot(fs.query(fs.collection(null, "planSteps"), fs.where("planId", "==", "new")) as never, ((s: { size: number }) => got.push(s.size)) as never);
    await wait(300);
    expect(got).toEqual([0]);
    stop();
  });
});

describe("the rest of the page", () => {
  it("a box that keeps refusing does not block a list of no one plan", async () => {
    st.refuse.linfind = 1000;
    const got: string[][] = [];
    const stop = fs.onSnapshot(fs.collection(null, "sessions") as never, ((s: { docs: { id: string }[] }) => got.push(s.docs.map((d) => d.id))) as never);
    await wait(300);
    expect(got).toEqual([["w1"]]);
    expect(fs.stuckBoxes()).toEqual(["lin"]);
    st.refuse.linfind = 0;
    await wait(5500);
    expect(got[got.length - 1].sort()).toEqual(["l1", "w1"]);
    stop();
  });

  it("a box that is off shows none of its records, as before", async () => {
    const got: number[] = [];
    const stop = steps(got);
    await wait(300);
    st.win.off = true;
    await wait(5000);
    expect(got[got.length - 1]).toBe(0);
    st.win.off = false;
    await wait(8000);
    expect(got[got.length - 1]).toBe(3);
    stop();
  });
});

describe("not read is not empty", () => {
  it("names what is not read; an empty list that was read is read", async () => {
    const { NOT_READ, isRead, notRead } = await import("../web/src/data");
    expect(notRead({ a: null, b: NOT_READ, c: [], d: false, e: true, f: {} })).toEqual(["a", "b", "d"]);
    expect([isRead(NOT_READ), isRead(null), isRead([])]).toEqual([false, false, true]);
  });
});
