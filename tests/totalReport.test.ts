// The Total report (web/src/TotalReport.tsx; the owner, 2026-12-31: "make me wow with this total report page and this page
// can select plan/project report details as change channel in the machine screen", then "done then push"): every project's
// status comes in one "many" per box; an older bridge that drops projectStatus from "many" is asked one project at a time.
import { beforeEach, describe, expect, it, vi } from "vitest";
import { FakeBox, fakeBridge } from "./fakeBox";

const state = vi.hoisted(() => ({ boxes: [] as never[] }));
vi.mock("../web/src/firebase", () => ({ db: {}, auth: {} }));
vi.mock("../web/src/bridge", () => fakeBridge(state as never));
const { projectStatuses, reloadBoxes } = await import("../web/src/fs");
const { trOrder, trTotals, trGroups, trParse } = await import("../web/src/TotalReport");

type St = { project: string; name: string; at: string; plans: any[]; runs24: Record<string, number>; live: any[]; waits: any[]; newest: any; report: any };
const st = (project: string, plans = 1, extra: Partial<St> = {}): St => ({ project, name: project.toUpperCase(), at: "2026-12-31T00:00", runs24: {}, live: [], waits: [], newest: null, report: null,
  plans: Array.from({ length: plans }, (_, k) => ({ id: `${project}-p${k}`, title: `plan ${k}`, phase: "build", updated: `2026-12-2${k}`, agents: {}, runs: 0, live: [], waits: [],
    steps: [{ id: "s1", title: "a", does: "", state: "done", runs: 1, card: null }, { id: "s2", title: "b", does: "", state: k ? "failed" : "todo", runs: 0, card: null }] })), ...extra });

class StatusBox extends FakeBox {
  statuses: Record<string, St> = {};
  inMany = true; // false: a bridge from before projectStatus rode in "many" (it drops those calls)
  async answer(b: Record<string, any>): Promise<unknown> {
    if (b.op === "projectStatus") { this.calls.push({ op: b.op }); if (!this.statuses[b.project]) throw new Error("No project"); return { status: this.statuses[b.project] }; }
    if (b.op === "many" && b.calls.some((c: any) => c.op === "projectStatus")) {
      this.calls.push({ op: b.op });
      return { results: this.inMany ? b.calls.map((c: any) => (this.statuses[c.project] ? { status: this.statuses[c.project] } : { error: "No project" })) : [] };
    }
    return super.answer(b);
  }
}
let pc: StatusBox, run = 0;
const ops = (b: FakeBox) => b.calls.map((c) => c.op).filter((o) => o === "many" || o === "projectStatus");

beforeEach(async () => {
  pc = new StatusBox("PC", "http://tr" + ++run);
  state.boxes = [pc] as never[];
  await reloadBoxes();
});

describe("every project's status", () => {
  it("is one call for 14 projects, and a project the box does not know is left out", async () => {
    for (let k = 0; k < 14; k++) pc.statuses["p" + k] = st("p" + k, k % 3);
    pc.calls = [];
    const got = await projectStatuses<St>([...Array.from({ length: 14 }, (_, k) => "p" + k), "gone"]);
    expect(ops(pc)).toEqual(["many"]);
    expect(Object.keys(got!).length).toBe(14);
    expect(got!.p4.plans.length).toBe(1);
  });
  it("an older bridge is asked one project at a time", async () => {
    pc.inMany = false;
    pc.statuses = { a: st("a"), b: st("b", 2) };
    pc.calls = [];
    const got = await projectStatuses<St>(["a", "b"]);
    expect(ops(pc)).toEqual(["many", "projectStatus", "projectStatus"]);
    expect(got!.b.plans.length).toBe(2);
  });
  it("no box: null, never an empty report", async () => {
    pc.off = true;
    expect(await projectStatuses<St>(["a"])).toBeNull();
  });
});

describe("the screen's order, totals, report lines and channel numbers", () => {
  const P = trOrder([st("idle", 1, { newest: { id: "c", title: "t", at: "2026-12-30", status: "open" } }), st("busy", 2, { live: [{ id: "r", plan: "busy-p0", now: "x" }] }),
    st("waiting", 1, { waits: [{ id: "w", kind: "result", title: "t", plan: "" }] })]);
  it("puts work first, then waiting, then the latest work", () => {
    expect(P.map((p) => p.project)).toEqual(["busy", "waiting", "idle"]);
    expect(P[2].lastWork).toBe("2026-12-30");
  });
  it("counts every step of every open plan", () => {
    expect(trTotals(P)).toMatchObject({ projects: 3, plans: 4, steps: 8, done: 4, sfail: 1, live: 1, waits: 1 });
  });
  it("folds the written report by its first word, no line dropped", () => {
    expect(trGroups("- Waits for you: a\n- Open: b\n- Done: c\n- Note: d\nloose")).toEqual([["Waits for you", ["a"]], ["Open", ["b"]], ["Done", ["c"]], ["Notes", ["d", "loose"]]]);
  });
  it("tunes 0, 2, 02, 1.2 and refuses a channel that is not there", () => {
    expect(trParse("0", P)).toEqual({ p: null, pl: null });
    expect(trParse("02", P)).toEqual({ p: 1, pl: null });
    expect(trParse("1.2", P)).toEqual({ p: 0, pl: 1 });
    expect(trParse("1.3", P)).toBeNull();
    expect(trParse("9", P)).toBeNull();
  });
});

describe("Total report looks", () => {
  it("offers the Plain panel (fork PR #17's report) as a 4th look and keeps it as the setting", async () => {
    const { LOOKS, savedLook } = await import("../web/src/TotalReport");
    expect(LOOKS.map(([k]) => k)).toEqual(["green", "amber", "red", "plain"]);
    const store: Record<string, string> = {};
    vi.stubGlobal("localStorage", { getItem: (k: string) => store[k] ?? null, setItem: (k: string, v: string) => { store[k] = v; } });
    expect(savedLook()).toBe("green");
    store["aad.office.totallook"] = "plain"; expect(savedLook()).toBe("plain");
    store["aad.office.totallook"] = "neon"; expect(savedLook()).toBe("green");
    vi.unstubAllGlobals();
  });
});
