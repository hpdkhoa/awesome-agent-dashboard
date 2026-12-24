// A house's floors are read in one call (the owner, 2026-12-24: "in the office view, current reading floor is too long,
// check how it is running now and optimize loading phase"). Before: one search per floor, each reading every plan
// version on the bridge. Now: records asked by id at the same moment go to a box as one "many" call (web/src/fs.ts).
import { beforeEach, describe, expect, it, vi } from "vitest";
import { FakeBox, fakeBridge } from "./fakeBox";

const state = vi.hoisted(() => ({ boxes: [] as never[] }));
vi.mock("../web/src/firebase", () => ({ db: {}, auth: {} }));
vi.mock("../web/src/bridge", () => fakeBridge(state as never));
const { doc, getDoc, onSnapshot, picked, reloadBoxes } = await import("../web/src/fs");

let pc: FakeBox, linux: FakeBox, run = 0; // a new address each test: the page keeps a box's change number by its address
const tick = (ms = 30) => new Promise((r) => setTimeout(r, ms));
const reads = (b: FakeBox) => b.calls.filter((c) => c.op === "get" || c.op === "many" || c.op === "find").map((c) => c.op);
const version = (plan: string, n: number, steps: number) => ({ id: `${plan}_v${n}`, planId: plan, n, parts: { steps: Array.from({ length: steps }, (_, k) => ({ id: "s" + k, title: "Step " + k })) } });

beforeEach(async () => {
  pc = new FakeBox("PC", "http://pc" + ++run);
  linux = new FakeBox("Linux", "http://linux" + run);
  state.boxes = [pc] as never[];
  await reloadBoxes();
});

describe("records asked by id at the same moment", () => {
  it("22 floors are one call, and every floor gets its own record", async () => {
    for (let k = 0; k < 22; k++) pc.put(`planVersions/p${k}_v3`, version("p" + k, 3, k));
    pc.calls = [];
    const got: Record<string, number> = {};
    const offs = Array.from({ length: 22 }, (_, k) => onSnapshot(doc(null, "planVersions", `p${k}_v3`), (s) => { got["p" + k] = ((s.data() as any)?.parts.steps ?? []).length; }));
    await tick();
    expect(reads(pc)).toEqual(["many"]);
    expect(Object.keys(got).length).toBe(22);
    for (let k = 0; k < 22; k++) expect(got["p" + k]).toBe(k);
    offs.forEach((f) => f());
  });
  it("one record alone is a plain get; a record that is not there reads as none", async () => {
    pc.put("planVersions/a_v1", version("a", 1, 2));
    pc.calls = [];
    expect((await getDoc(doc(null, "planVersions", "a_v1"))).exists()).toBe(true);
    expect(reads(pc)).toEqual(["get"]);
    const [a, none] = await Promise.all([getDoc(doc(null, "planVersions", "a_v1")), getDoc(doc(null, "planVersions", "zz_v9"))]);
    expect([a.exists(), none.exists()]).toEqual([true, false]);
  });
  it("more than 40 go in calls of at most 40", async () => {
    for (let k = 0; k < 95; k++) pc.put(`planVersions/q${k}_v1`, version("q" + k, 1, 1));
    pc.calls = [];
    const all = await Promise.all(Array.from({ length: 95 }, (_, k) => getDoc(doc(null, "planVersions", `q${k}_v1`))));
    expect(all.filter((d) => d.exists()).length).toBe(95);
    expect(reads(pc)).toEqual(["many", "many", "many"]);
  });
  it("a listener is told again only when its own record changes", async () => {
    pc.put("planVersions/a_v1", version("a", 1, 1));
    pc.put("planVersions/b_v1", version("b", 1, 1));
    let a = 0, b = 0;
    const offs = [onSnapshot(doc(null, "planVersions", "a_v1"), () => void a++), onSnapshot(doc(null, "planVersions", "b_v1"), () => void b++)];
    await tick(60);
    expect([a, b]).toEqual([1, 1]);
    pc.put("planVersions/b_v1", version("b", 1, 4));
    await tick(120);
    expect([a, b]).toEqual([1, 2]);
    offs.forEach((f) => f());
  });
  it("a picked read brings only the named fields, alone and in one call with others", async () => {
    const whole = { ...version("a", 1, 3), text: "x".repeat(5000), parts: { steps: [{ id: "s0", title: "One", body: "long" }, { id: "s1", title: "Two", body: "long" }], rules: ["r"] } };
    pc.put("planVersions/a_v1", whole);
    pc.put("planVersions/b_v1", whole);
    const pick = ["parts.steps.id", "parts.steps.title"];
    const slim = { parts: { steps: [{ id: "s0", title: "One" }, { id: "s1", title: "Two" }] } };
    expect((await getDoc(picked(doc(null, "planVersions", "a_v1"), pick))).data()).toEqual(slim);
    const [a, b, full] = await Promise.all([getDoc(picked(doc(null, "planVersions", "a_v1"), pick)), getDoc(picked(doc(null, "planVersions", "b_v1"), pick)), getDoc(doc(null, "planVersions", "a_v1"))]);
    expect([a.data(), b.data()]).toEqual([slim, slim]);
    expect((full.data() as any).text.length).toBe(5000); // a read without pick in the same call stays whole
  });
  it("two boxes: each record comes from the box that holds it", async () => {
    state.boxes = [pc, linux] as never[];
    await reloadBoxes();
    pc.put("planVersions/a_v1", version("a", 1, 1));
    linux.put("planVersions/b_v1", version("b", 1, 5));
    const [a, b] = await Promise.all([getDoc(doc(null, "planVersions", "a_v1")), getDoc(doc(null, "planVersions", "b_v1"))]);
    expect([(a.data() as any).parts.steps.length, (b.data() as any).parts.steps.length]).toEqual([1, 5]);
  });
  it("a call that gets no answer once is asked again, and nothing reads as missing", async () => {
    for (let k = 0; k < 5; k++) pc.put(`planVersions/r${k}_v1`, version("r" + k, 1, 1));
    pc.failNext = 1;
    const all = await Promise.all(Array.from({ length: 5 }, (_, k) => getDoc(doc(null, "planVersions", `r${k}_v1`))));
    expect(all.filter((d) => d.exists()).length).toBe(5);
  }, 15000);
});

// The plan page reads the display rows of every version first, with the whole record of the versions it shows at once
// (the owner, 2026-12-24: "make it read the display rows first").
describe("a plan's versions, display rows first", () => {
  const big = (plan: string, n: number, parent?: number) => ({ ...version(plan, n, 2), parent, note: "note " + n, createdAt: "2026-12-0" + n, text: "t".repeat(3000),
    parts: { goal: "goal " + n, rules: ["r"], steps: [{ id: "s0", title: "One", body: "b".repeat(500) }, { id: "s1", title: "Two", body: "b" }] } });
  it("the versions shown at once, the newest and their parents come whole; the others as slim rows", async () => {
    const { versionsFirst } = await import("../web/src/data");
    for (let n = 1; n <= 6; n++) pc.put(`planVersions/p_v${n}`, big("p", n, n === 5 ? 2 : n - 1));
    pc.put("planVersions/q_v1", big("q", 1));
    pc.calls = [];
    const rows = await versionsFirst("p", [5]);
    expect(rows.map((r) => r.n)).toEqual([1, 2, 3, 4, 5, 6]);
    expect(rows.filter((r) => !r.slim).map((r) => r.n)).toEqual([2, 5, 6]); // 5 asked, 2 its parent, 6 the newest (its parent 5)
    const whole = rows.find((r) => r.n === 5)!, slimRow = rows.find((r) => r.n === 3)!;
    expect([whole.text.length, whole.parts?.goal]).toEqual([3000, "goal 5"]);
    expect([slimRow.slim, slimRow.text, slimRow.note, slimRow.parts?.goal, slimRow.parts?.rules]).toEqual([true, "", "note 3", "", []]);
    expect(slimRow.parts?.steps).toEqual([{ id: "s0", title: "One" }, { id: "s1", title: "Two" }]);
    expect(reads(pc)).toEqual(["find", "many"]); // one search of rows, one call for the whole ones
  });
  it("a bridge that does not know pick answers whole: every version is whole, nothing is slim", async () => {
    const { versionsFirst } = await import("../web/src/data");
    for (let n = 1; n <= 3; n++) pc.put(`planVersions/p_v${n}`, big("p", n, n - 1));
    const answer = pc.answer.bind(pc);
    pc.answer = ((b: any) => answer(b.op === "find" ? { ...b, pick: undefined } : b)) as never;
    const rows = await versionsFirst("p", [3]);
    expect(rows.map((r) => [r.n, r.slim, r.text.length])).toEqual([[1, undefined, 3000], [2, undefined, 3000], [3, undefined, 3000]]);
  });
});
