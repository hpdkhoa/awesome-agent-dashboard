// Radial: a plan and its forks (plan 765e20f1 s7; the owner, 2026-11-30: "radial use for multiple plan branching out").
import { describe, expect, it } from "vitest";
import { above, around, family, goalLines, letter, radial, type Member } from "../web/src/radial";
import { BH, BW, GOAL, runTree, type Layout, type Tree, type TreeNode } from "../web/src/runTree";
import type { PlanMove, PlanResult, PlanStep } from "../web/src/data";

const at = (m: number) => new Date(Date.UTC(2026, 10, 30, 10, m)).toISOString();
const R = (id: string, stepId: string, run: number, from: string[], m: number, state = "done", f: Partial<PlanResult> = {}) =>
  ({ id, planId: "p", stepId, run, runId: "c" + id, machine: "", sessionId: "", from, state, reply: id, startedAt: at(m), endedAt: at(m + 1), minutes: 1, runStatus: "done", versions: [{ state }], ...f }) as PlanResult;
const step = (stepId: string, resultId: string) => ({ id: stepId, planId: "p", stepId, state: "done", updatedAt: "", resultId, versions: [] }) as unknown as PlanStep;
const S = ["s1", "s2", "s3"].map((id) => ({ id })), none = { s1: null, s2: null, s3: null };
const T = (rows: PlanResult[], steps: PlanStep[] = [], moves: PlanMove[] = []) => runTree({ createdAt: at(0) }, S, none, steps, rows, moves, []);
const M = (id: string, m: number, tree: Tree, forkOf?: Member["forkOf"]): Member => ({ id, createdAt: at(m), tree, forkOf });

// the four plans of preview round 3
const PREVIEW: Member[] = [
  M("pD", 30, T([R("h1", "s1", 1, [], 31)], [step("s1", "h1")]), { planId: "pB", resultId: "e2" }),
  M("pC", 20, T([R("f1", "s1", 1, [], 21, "now", { runStatus: "running" }), R("f2", "s1", 2, [], 22, "failed")], [step("s1", "f1")]), { planId: "pA", resultId: "d1" }),
  M("pB", 10, T([R("e1", "s1", 1, [], 11), R("e2", "s2", 1, ["e1"], 12), R("e3", "s2", 2, ["e1"], 13, "checking")], [step("s1", "e1"), step("s2", "e2")]), { planId: "pA", resultId: "d1" }),
  M("pA", 0, T([R("d1", "s1", 1, [], 1), R("d2", "s2", 1, ["d1"], 2), R("d3", "s3", 1, ["d2"], 3, "checking"), R("d4", "s2", 2, ["d1"], 4)], [step("s1", "d1"), step("s2", "d2"), step("s3", "d3")])),
];
// walked point by point, apart from the code that draws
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
function apart(l: Layout): number {
  const v = [...l.at.values()];
  return v.reduce((s, a, i) => s + v.slice(i + 1).filter((b) => Math.abs(a.x - b.x) < 2 * BW && Math.abs(a.y - b.y) < 2 * BH).length, 0);
}
// every line starts and ends on its own two boxes
const tied = (l: Layout) => l.lines.every((x) => ([[x.pts[0], x.from], [x.pts[x.pts.length - 1], x.to]] as const).every(([p, id]) => {
  const c = l.at.get(id)!;
  return Math.abs(p[0] - c.x) <= BW + 4 && Math.abs(p[1] - c.y) <= BH + 4;
}));

describe("a family of 4 plans", () => {
  const f = family("pA", PREVIEW), l = radial(f);
  const of = (id: string) => f.nodes.find((n) => n.id === id)!;
  it("4 goals and all 10 results, each plan with its letter, the open plan first", () => {
    expect(f.nodes.filter((n) => n.kind === "goal").map((n) => [n.letter, n.planId])).toEqual([["A", "pA"], ["B", "pB"], ["C", "pC"], ["D", "pD"]]);
    expect(f.nodes.filter((n) => n.kind === "result").map((n) => n.own).sort()).toEqual(["d1", "d2", "d3", "d4", "e1", "e2", "e3", "f1", "f2", "h1"]);
    expect(l.at.size).toBe(14);
    expect(f.nodes[0].id).toBe(`pA/${GOAL}`);
  });
  it("each fork hangs on the result it grew from, on a fork line", () => {
    expect(["pB", "pC", "pD"].map((p) => of(`${p}/${GOAL}`).p)).toEqual(["pA/d1", "pA/d1", "pB/e2"]);
    expect(l.lines.filter((x) => x.kind === "fork").map((x) => [x.from, x.to]).sort()).toEqual([["pA/d1", "pB/goal"], ["pA/d1", "pC/goal"], ["pB/e2", "pD/goal"]]);
    expect(l.lines).toHaveLength(13);
  });
  it("each plan keeps its own chosen path and where it stands", () => {
    expect([...f.here].sort()).toEqual(["pA/d3", "pB/e2", "pC/f1", "pD/h1"]);
    expect(l.lines.filter((x) => x.kind === "on").map((x) => x.to).sort()).toEqual(["pA/d1", "pA/d2", "pA/d3", "pB/e1", "pB/e2", "pC/f1", "pD/h1"]);
    expect(l.lines.find((x) => x.to === "pA/d4")!.kind).toBe("off");
  });
  it("0 lines over a box, 0 boxes over a box, every line on its own two boxes", () => {
    expect([l.over, l.overlap, walked(l), apart(l), tied(l)]).toEqual([0, 0, 0, 0, true]);
  });
  it("the first split in the middle, the plan before it to the left, the rest around it", () => {
    const c = l.at.get("pA/d1")!, g = l.at.get(`pA/${GOAL}`)!, out = [...l.at].filter(([id]) => id !== "pA/d1" && id !== `pA/${GOAL}`).map(([, p]) => p);
    expect([g.x < c.x, g.y === c.y]).toEqual([true, true]);
    expect([out.some((p) => p.x < c.x), out.some((p) => p.x > c.x), out.some((p) => p.y < c.y), out.some((p) => p.y > c.y)]).toEqual([true, true, true, true]);
  });
  it("a plan's own runs come before its forks", () => {
    const turn = (id: string) => Math.atan2(l.at.get(id)!.y - l.at.get("pA/d1")!.y, l.at.get(id)!.x - l.at.get("pA/d1")!.x);
    expect([turn("pA/d2") < turn("pB/goal"), turn("pA/d4") < turn("pB/goal"), turn("pB/goal") < turn("pC/goal")]).toEqual([true, true, true]);
  });
  it("opened on a fork: up to the first plan, so the whole family", () => {
    const m = (id: string) => PREVIEW.find((x) => x.id === id)!;
    expect([above([m("pD")]), above([m("pD"), m("pB")]), above([m("pD"), m("pB"), m("pA")])]).toEqual(["pB", "pA", null]);
    const c = { id: "c", forkOf: { planId: "d" } }, d = { id: "d", forkOf: { planId: "c" } };
    expect([above([c]), above([c, d])]).toEqual(["d", null]); // a circle ends
  });
  it("every box is whole inside the picture, the left kept for the plan before the split", () => {
    const c = l.at.get("pA/d1")!;
    for (const [id, p] of l.at) {
      expect([id, p.x - BW > 0, p.y - BH > 0, p.x + BW < l.w, p.y + BH < l.h]).toEqual([id, true, true, true, true]);
      if (id !== "pA/d1" && id !== `pA/${GOAL}`) expect(Math.abs(Math.atan2((p.y - c.y) / 0.6, p.x - c.x))).toBeLessThan(Math.PI - 0.75);
    }
  });
  it("the first plan is A also when its box's clock is late", () => {
    const g = T([R("x", "s1", 1, [], 1)]);
    expect([...family("a", [M("b", 1, g, { planId: "a", resultId: "x" }), M("a", 9, g)]).letters.keys()]).toEqual(["a", "b"]);
  });
  it("only what grew from the first plan", () => {
    const b = family("pB", PREVIEW);
    expect([...b.letters]).toEqual([["pB", "A"], ["pD", "B"]]);
    expect(b.nodes[0].p).toBeNull();
    expect(b.nodes).toHaveLength(6);
  });
});

describe("what is in the family", () => {
  it("a plan of another family and a circle of forks stay out", () => {
    const g = T([]);
    expect([...family("a", [M("a", 0, g), M("b", 1, g, { planId: "other", resultId: "x" }), M("c", 2, g, { planId: "d", resultId: "x" }), M("d", 3, g, { planId: "c", resultId: "x" })]).letters.keys()]).toEqual(["a"]);
  });
  it("a fork whose result is not in the old plan any more hangs on the old plan", () => {
    const f = family("a", [M("a", 0, T([R("x", "s1", 1, [], 1)])), M("b", 1, T([]), { planId: "a", resultId: "gone" })]), n = f.nodes.find((x) => x.planId === "b")!;
    expect([n.p, n.sure]).toEqual([`a/${GOAL}`, false]);
  });
  it("joins and backward lines stay inside their plan; old runs are drawn, by time", () => {
    const m = { id: "m", planId: "p", kind: "back", resultId: "a", stepId: "s1", run: 1, shown: { s2: "b" }, cleared: [], at: at(9) } as PlanMove;
    const t = runTree({ createdAt: at(0) }, S, none, [], [R("a", "s1", 1, [], 1), R("b", "s2", 1, ["a"], 3), R("b2", "s2", 2, ["a"], 4), R("c", "s3", 1, ["b", "b2"], 5)], [m],
      [{ id: "o1", action: "message", planId: "p", stepId: "s1", status: "done", startedAt: at(0), endedAt: at(1) }, { id: "o2", action: "message", planId: "p", stepId: "s2", status: "done", startedAt: at(2), endedAt: at(3) }]);
    const f = family("p", [M("p", 0, t), M("q", 1, t, { planId: "p", resultId: "c" })]), l = radial(f);
    expect(l.lines.filter((x) => x.kind === "join").map((x) => [x.from, x.to]).sort()).toEqual([["p/b2", "p/c"], ["q/b2", "q/c"]]);
    expect(l.lines.filter((x) => x.kind === "back").map((x) => [x.from, x.to]).sort()).toEqual([["p/b", "p/a"], ["q/b", "q/a"]]);
    expect(f.nodes.filter((n) => n.kind === "old")).toHaveLength(4);
    expect(l.lines.filter((x) => x.kind.startsWith("time"))).toHaveLength(2);
    expect([l.over, l.overlap, walked(l), apart(l), tied(l)]).toEqual([0, 0, 0, 0, true]);
    // two lines between the same two boxes do not cover each other
    const mid = (p: readonly (readonly number[])[]) => p[Math.floor(p.length / 2)], ab = l.lines.filter((x) => [x.from, x.to].sort().join() === "p/a,p/b").map((x) => mid(x.pts));
    expect(ab).toHaveLength(2);
    expect(Math.hypot(ab[0][0] - ab[1][0], ab[0][1] - ab[1][1])).toBeGreaterThan(10);
  });
  it("letters go on after Z", () => expect([0, 25, 26, 27, 701, 702].map(letter)).toEqual(["A", "Z", "AA", "AB", "ZZ", "AAA"]));
  it("a plan alone, and a family in one row", () => {
    expect(radial(family("a", [M("a", 0, T([]))])).at.size).toBe(1);
    const l = radial(family("a", [M("a", 0, T([R("x", "s1", 1, [], 1)])), M("b", 1, T([]), { planId: "a", resultId: "x" })]));
    expect([l.at.size, l.over, l.overlap, new Set([...l.at.values()].map((p) => p.y)).size]).toEqual([3, 0, 0, 1]);
  });
});

describe("the goal on its box", () => {
  it("whole on one or two lines, or not at all", () => {
    expect(goalLines("second goal")).toEqual(["second goal"]);
    expect(goalLines("- a page that shows every plan and fork")).toEqual(["a page that shows every", "plan and fork"]);
    expect(goalLines("a page that shows every plan and fork, then one more line")).toBeNull();
    expect(goalLines("twentyfivecharactersinone")).toBeNull();
    expect([goalLines("- one\n- two"), goalLines("a **bold** goal"), goalLines("  ")]).toEqual([null, null, null]);
  });
  it("no word is lost", () => {
    for (const t of ["x", "one two three four five six seven eight", "123456789012345678901234 123456789012345678901234"]) expect(goalLines(t)!.join(" ")).toBe(t);
  });
});

describe("layout", () => {
  const g: TreeNode = { id: GOAL, kind: "goal", stepId: "", run: 0, state: "done", minutes: null, at: at(0), end: "", p: null, sure: true, extra: [], reply: "" };
  it("random families with joins and backward lines: 0 lines over a box, 0 boxes over a box, every box placed", () => {
    let boxes = 0;
    for (let seed = 1; seed <= 120; seed++) {
      let x = seed * 7919;
      const rnd = (k: number) => Math.floor(((x = (x * 1103515245 + 12345) % 2147483648) / 2147483648) * k);
      const members: Member[] = [];
      for (let p = 0, all = 1 + rnd(6); p < all; p++) {
        const nodes: TreeNode[] = [g], n = rnd(16);
        for (let i = 1; i <= n; i++) nodes.push({ ...g, id: `n${i}`, kind: rnd(3) ? "result" : "old", run: i, p: nodes[rnd(nodes.length)].id, sure: rnd(3) > 0, extra: i > 2 && rnd(4) === 0 ? [`n${1 + rnd(i - 1)}`] : [] });
        const moves = n ? Array.from({ length: rnd(3) }, (_, i) => ({ id: `m${i}`, from: `n${1 + rnd(n)}`, to: `n${1 + rnd(n)}` })).filter((m) => m.from !== m.to) : [];
        const up = members[rnd(members.length)];
        members.push(M(`p${p}`, p, { nodes, on: new Set([GOAL]), here: null, moves }, p ? { planId: up.id, resultId: `n${1 + rnd(16)}` } : undefined));
      }
      const f = family("p0", members), l = radial(f);
      boxes += l.at.size;
      expect([seed, l.over, l.overlap, walked(l), apart(l), l.at.size, tied(l)]).toEqual([seed, 0, 0, 0, 0, members.reduce((s, m) => s + m.tree.nodes.length, 0), true]);
      expect(l.lines).toHaveLength(f.nodes.length - 1 + f.nodes.reduce((s, y) => s + y.extra.length, 0) + f.moves.length);
    }
    expect(boxes).toBeGreaterThan(1500);
  }, 60000);
  it("around: a way between any two boxes of a tight grid, over no box", () => {
    const boxes: Layout["at"] = new Map();
    for (let i = 0; i < 6; i++) for (let j = 0; j < 5; j++) boxes.set(`${i},${j}`, { x: 300 + i * (2 * BW + 14), y: 300 + j * (2 * BH + 36) });
    for (const [a, b] of [["0,0", "5,4"], ["2,2", "3,2"], ["1,4", "1,0"], ["4,1", "0,3"]]) {
      const pts = around(boxes, a, b);
      const l: Layout = { at: boxes, w: 9999, h: 9999, over: 0, overlap: 0, lines: [{ key: "", from: a, to: b, kind: "join", pts, d: "" }] };
      expect([a, b, walked(l), tied(l)]).toEqual([a, b, 0, true]);
    }
    expect(around(boxes, "2,2", "3,2")).toHaveLength(2); // beside each other: straight
  });
  it("a large family is drawn in time", () => {
    const nodes: TreeNode[] = [g];
    for (let i = 1; i < 60; i++) nodes.push({ ...g, id: `n${i}`, kind: "result", run: i, p: i < 4 ? nodes[i - 1].id : `n${1 + ((i * 7) % (i - 1))}` });
    const members = [0, 1, 2, 3].map((p) => M(`p${p}`, p, { nodes, on: new Set([GOAL]), here: null, moves: [] }, p ? { planId: "p0", resultId: `n${p * 9}` } : undefined));
    const t0 = Date.now(), l = radial(family("p0", members)), took = Date.now() - t0;
    expect([l.at.size, l.over, l.overlap, walked(l)]).toEqual([240, 0, 0, 0]);
    expect(took).toBeLessThan(8000);
  }, 60000);
});
