// The Tree of a plan's runs (plan 765e20f1 s6; the owner, 2026-11-30: "tree first"; "Every old run, marked.").
import { describe, expect, it } from "vitest";
import { BH, BW, GOAL, clampZoom, fitZoom, layout, oldRuns, runTree, stepZoom, type Layout, type StepCommand, type Tree, type TreeNode } from "../web/src/runTree";
import type { PlanMove, PlanResult, PlanStep } from "../web/src/data";

const at = (m: number) => new Date(Date.UTC(2026, 10, 30, 10, m)).toISOString();
const plan = { createdAt: at(0) };
const S = (...ids: string[]) => ids.map((id) => ({ id }));
const none = (...ids: string[]) => Object.fromEntries(ids.map((i) => [i, null]));
const R = (id: string, stepId: string, run: number, from: string[], m: number, state = "done", f: Partial<PlanResult> = {}) =>
  ({ id, planId: "p", stepId, run, runId: "c" + id, machine: "", sessionId: "", from, state, reply: id, startedAt: at(m), endedAt: at(m + 1), minutes: 1, runStatus: "done", versions: [{ state }], ...f }) as PlanResult;
const ver = (m: number, state: string, f: object = {}) => ({ n: 1, state, reply: `said ${m}`, at: at(m), planVersion: 1, ...f });
const step = (stepId: string, state: string, resultId: string | null, ...versions: ReturnType<typeof ver>[]) => ({ id: stepId, planId: "p", stepId, state, updatedAt: "", resultId, versions }) as PlanStep;
const C = (id: string, stepId: string, a: number, b: number | null, f: Partial<StepCommand> = {}): StepCommand =>
  ({ id, action: "message", planId: "p", stepId, status: "done", startedAt: at(a), endedAt: b === null ? undefined : at(b), ...f });
const of = (t: Tree, id: string) => t.nodes.find((n) => n.id === id)!;

describe("results", () => {
  const rows = [R("a", "s1", 1, [], 1), R("b1", "s2", 1, ["a"], 3), R("b2", "s2", 2, ["a"], 5, "failed"), R("c", "s3", 1, ["b1"], 7), R("d", "s4", 1, ["c", "b2"], 9, "now", { runStatus: undefined, minutes: null })];
  const steps = [step("s1", "done", "a"), step("s2", "done", "b1"), step("s3", "done", "c"), step("s4", "now", "d")];
  const t = runTree(plan, S("s1", "s2", "s3", "s4"), none("s1", "s2", "s3", "s4"), steps, rows, [], []);

  it("one box per run, each on the result it started from, the rest of its results as joins", () => {
    expect(t.nodes.map((n) => n.id)).toEqual([GOAL, "a", "b1", "b2", "c", "d"]);
    expect(t.nodes.map((n) => [n.id, n.p])).toEqual([[GOAL, null], ["a", GOAL], ["b1", "a"], ["b2", "a"], ["c", "b1"], ["d", "c"]]);
    expect(of(t, "d").extra).toEqual(["b2"]);
    expect(t.nodes.slice(2).every((n) => n.sure)).toBe(true);
  });
  it("states, the chosen path and where the plan stands", () => {
    expect(t.nodes.map((n) => n.state)).toEqual(["done", "done", "done", "failed", "done", "run"]);
    expect([...t.on].sort()).toEqual(["a", "b1", "c", "d", GOAL].sort());
    expect(t.here).toBe("d");
    expect(runTree(plan, S("s1"), none("s1"), [], [R("x", "s1", 1, [], 1, "checking"), R("y", "s1", 2, [], 2, "now")], [], []).nodes.map((n) => n.state)).toEqual(["done", "review", "none"]);
  });
  it("a move back is drawn from the farthest run left; a move to another branch is not backward", () => {
    const m = (id: string, resultId: string, shown: Record<string, string | null>) => ({ id, planId: "p", kind: "back", resultId, stepId: "s1", run: 1, shown, cleared: [], at: at(20) }) as PlanMove;
    const go = (...ms: PlanMove[]) => runTree(plan, S("s1", "s2", "s3", "s4"), none("s1", "s2", "s3", "s4"), steps, rows, ms, []).moves;
    expect(go(m("m1", "a", { s2: "b1", s3: "c", s4: "d" }))).toEqual([{ id: "m1", from: "d", to: "a" }]);
    expect(go(m("m2", "b2", { s2: "b1", s3: "c" }), m("m3", "gone", { s2: "b1" }))).toEqual([]);
  });
  it("a result with nothing recorded hangs, by time, on the run of the step before it", () => {
    const u = runTree(plan, S("s1", "s2", "s3"), none("s1", "s2", "s3"), [], [R("a", "s1", 1, [], 1), R("late", "s1", 2, [], 9), R("c", "s3", 1, [], 5)], [], []);
    expect([of(u, "c").p, of(u, "c").sure]).toEqual(["a", false]); // s2 has no run: the one before it
    const v = runTree(plan, S("s1", "s2", "s3"), { s1: [], s2: [], s3: ["s1"] }, [], [R("a", "s1", 1, [], 1), R("b", "s2", 1, [], 2), R("c", "s3", 1, [], 5)], [], []);
    expect([of(v, "b").p, of(v, "c").p]).toEqual([GOAL, "a"]);
  });
  it("a step not in the plan any more keeps its box; a circle hangs on the plan", () => {
    const u = runTree(plan, S("s1"), none("s1"), [], [R("x", "gone", 1, [], 1), R("y", "s1", 1, ["z"], 2), R("z", "s1", 2, ["y"], 3)], [], []);
    expect(u.nodes).toHaveLength(4);
    expect(layout(u).at.size).toBe(4);
  });
});

describe("old runs", () => {
  const old = (vs: ReturnType<typeof ver>[], cs: StepCommand[], rs: PlanResult[] = []) => oldRuns("s1", vs as never, rs, cs).map((n) => [n.run, n.state, n.minutes, n.reply]);
  it("one per Run step message, each with its own reports", () => {
    expect(old([ver(2, "now"), ver(5, "checking"), ver(6, "failed", { by: "llm" }), ver(12, "now"), ver(15, "done")], [C("c1", "s1", 1, 7), C("c2", "s1", 11, 16)]))
      .toEqual([[1, "failed", 6, "said 5"], [2, "done", 5, "said 15"]]);
  });
  it("a continued run is the same run; its minutes are added", () => {
    expect(old([ver(2, "now"), ver(22, "done")], [C("c1", "s1", 1, 4), C("c2", "s1", 20, 23, { continueOf: "c1" })])).toEqual([[1, "done", 6, "said 22"]]);
  });
  it("a run that never reported, one still going, one never started, and a message of another kind", () => {
    expect(old([], [C("c1", "s1", 1, 4, { status: "stopped" }), C("c2", "s1", 5, null, { status: "running" }), C("c3", "s1", 6, 7, { startedAt: undefined, status: "cancelled" }),
      C("c4", "s1", 8, 9, { kind: "qa" }), C("c5", "s1", 8, 9, { action: "evidence" }), C("c6", "s2", 8, 9)])).toEqual([[1, "none", 3, ""], [2, "run", 0, ""]]);
  });
  it("reports with no message are runs of a session", () => {
    expect(old([ver(1, "now"), ver(3, "done"), ver(4, "done", { by: "llm" }), ver(9, "now")], [])).toEqual([[1, "done", 3, "said 3"], [2, "none", null, "said 9"]]);
    expect(old([ver(1, "done")], [C("c1", "s1", 5, 6)])).toEqual([[1, "done", null, "said 1"], [2, "none", 1, ""]]);
  });
  it("a run with a result, its reports and the owner's clears are not old runs", () => {
    expect(old([ver(2, "done"), ver(12, "done", { resultId: "r" }), ver(13, "next", { by: "owner" })], [C("c1", "s1", 1, 3), C("c2", "s1", 11, 14)], [R("r", "s1", 1, [], 11, "done", { runId: "c2" })]))
      .toEqual([[1, "done", 2, "said 2"]]);
  });
  it("times written Z and +00:00 are the same time", () => {
    const z = (m: number) => at(m).replace(".000Z", "+00:00");
    expect(old([{ ...ver(2, "now"), at: z(2) }, { ...ver(12, "done"), at: z(12) }], [C("c1", "s1", 1, 3, { startedAt: z(1), endedAt: z(3) }), C("c2", "s1", 11, 14)])).toEqual([[1, "none", 2, "said 2"], [2, "done", 3, "said 12"]]);
  });
  it("the newest old run of a step with no result is on the chosen path; a cleared step has none", () => {
    const t = runTree(plan, S("s1", "s2"), none("s1", "s2"), [step("s1", "done", null, ver(2, "failed"), ver(12, "done")), step("s2", "next", null, ver(15, "done"))], [], [],
      [C("c1", "s1", 1, 3), C("c2", "s1", 11, 13), C("c3", "s2", 14, 16)]);
    expect([...t.on].sort()).toEqual([GOAL, "old~c2"].sort());
    expect(of(t, "old~c3").p).toBe("old~c2");
  });
});

// the lines are walked point by point, apart from the code that draws them
function walked(l: Layout): number {
  let n = 0;
  for (const x of l.lines) {
    const hit = new Set<string>();
    for (let i = 1; i < x.pts.length; i++) {
      const [a, b] = [x.pts[i - 1], x.pts[i]], k = Math.max(1, Math.ceil(Math.hypot(b[0] - a[0], b[1] - a[1]) / 2));
      for (let j = 0; j <= k; j++) {
        const px = a[0] + ((b[0] - a[0]) * j) / k, py = a[1] + ((b[1] - a[1]) * j) / k;
        for (const [id, c] of l.at) {
          const pad = id === x.from || id === x.to ? 5 : 0;
          if (Math.abs(px - c.x) < BW - pad && Math.abs(py - c.y) < BH - pad) hit.add(id);
        }
        if (px < 0 || py < 0 || px > l.w || py > l.h) hit.add("outside");
      }
    }
    n += hit.size;
  }
  return n;
}

describe("layout", () => {
  it("random trees with joins and backward lines: 0 lines over a box, 0 boxes over a box, every box placed", () => {
    for (let seed = 1; seed <= 150; seed++) {
      let x = seed * 7919;
      const rnd = (k: number) => (x = (x * 1103515245 + 12345) % 2147483648) % k;
      const nodes: TreeNode[] = [{ id: GOAL, kind: "goal", stepId: "", run: 0, state: "done", minutes: null, at: at(0), end: "", p: null, sure: true, extra: [], reply: "" }];
      const n = 1 + rnd(40);
      for (let i = 1; i <= n; i++) {
        const others = nodes.slice(1).map((y) => y.id);
        nodes.push({ ...nodes[0], id: `n${i}`, kind: "result", stepId: "s", run: i, p: nodes[rnd(nodes.length)].id, sure: rnd(3) > 0, extra: others.length && rnd(4) === 0 ? [others[rnd(others.length)]] : [] });
      }
      const moves = Array.from({ length: rnd(5) }, (_, i) => ({ id: `m${i}`, from: `n${1 + rnd(n)}`, to: `n${1 + rnd(n)}` })).filter((m) => m.from !== m.to);
      const l = layout({ nodes, on: new Set([GOAL]), here: null, moves });
      expect([seed, l.over, l.overlap, walked(l), l.at.size]).toEqual([seed, 0, 0, 0, nodes.length]);
      expect(l.lines).toHaveLength(n + nodes.reduce((s, y) => s + y.extra.length, 0) + moves.length);
    }
  });
  it("the counts find a line over a box and two boxes on one place", () => {
    const g: TreeNode = { id: GOAL, kind: "goal", stepId: "", run: 0, state: "done", minutes: null, at: at(0), end: "", p: null, sure: true, extra: [], reply: "" };
    const l = layout({ nodes: [g, { ...g, id: "a", p: GOAL }, { ...g, id: "b", p: "a" }], on: new Set(), here: null, moves: [] });
    const bad = { ...l, lines: [{ ...l.lines[0], from: GOAL, to: "b", pts: [[l.at.get(GOAL)!.x + BW, l.at.get(GOAL)!.y], [l.at.get("b")!.x - BW, l.at.get("b")!.y]] as [number, number][] }] };
    expect(walked(bad)).toBe(1);
  });
});

// the owner, 2026-12-01: "add zoom"
describe("zoom", () => {
  it("the whole tree fits both ways and never grows past reading size", () => {
    expect(fitZoom(4940, 800, 988, 700)).toBeCloseTo(0.2);
    expect(fitZoom(400, 2800, 988, 700)).toBeCloseTo(0.25);
    expect(fitZoom(400, 300, 988, 700)).toBe(1);
    expect(fitZoom(400, 300, 0, 0)).toBe(1);
  });
  it("stays between the whole tree (or 10%) and 300%", () => {
    expect(clampZoom(9, 0.2)).toBe(3);
    expect(clampZoom(0.01, 0.2)).toBe(0.1);
    expect(clampZoom(0.01, 0.05)).toBe(0.05);
    expect(clampZoom(0.7, 0.2)).toBe(0.7);
  });
  it("a step stops at reading size, both ways, and goes on from it", () => {
    expect(stepZoom(0.9, 1, 0.2)).toBe(1);
    expect(stepZoom(1.1, -1, 0.2)).toBe(1);
    expect(stepZoom(1, 1, 0.2)).toBe(1.25);
    expect(stepZoom(1, -1, 0.2)).toBe(0.8);
    expect(stepZoom(2.9, 1, 0.2)).toBe(3);
  });
});
