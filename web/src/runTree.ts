// The Tree of a plan's runs (plan 765e20f1 s6; preview round 3, dashboard/plan-fork/preview3.html; the owner, 2026-11-30:
// "revise the graph, current graph is based on version and linear"; "tree first"; "Replace graph, keep list."; "Every old
// run, marked."). One box per run of a step: a result (planResults), or an old run from before results, read from its Run
// step messages and the step's reports. Pure: no React, no store.
import { chosen } from "./branches";
import { startsFrom } from "./needs";
import type { PlanMove, PlanResult, PlanStep } from "./data";

// the fields read of a Run step message
export type StepCommand = { id: string; action: string; planId?: string; stepId?: string; kind?: string; status: string; startedAt?: string; endedAt?: string; continueOf?: string };
export type State = "done" | "run" | "review" | "failed" | "none";
export type TreeNode = {
  id: string; kind: "goal" | "result" | "old"; stepId: string; run: number; state: State; minutes: number | null; at: string; end: string;
  p: string | null; // the box it hangs on
  sure: boolean; // the record says it started from p; else p is the run of the step before it in time
  extra: string[]; // the other results it uses (a join)
  reply: string;
};
export type Back = { id: string; from: string; to: string };
export type Tree = { nodes: TreeNode[]; on: Set<string>; here: string | null; moves: Back[] };

export const GOAL = "goal";
const REPORTED = ["checking", "done", "failed"];
const ms = (a?: string, b?: string) => (a && b ? Date.parse(b) - Date.parse(a) : NaN);
const minutes = (x: number) => (Number.isFinite(x) ? Math.round(x / 6000) / 10 : null);
export const isStepRun = (c: StepCommand) => c.action === "message" && !!c.planId && !!c.stepId && !c.kind;

type Ver = NonNullable<PlanStep["versions"]>[number];
// Every old run of a step: its Run step messages (a continued one is the same run) that made no result, each with the
// step's reports until the next one started; reports with no message before them are a run of a session outside Run step.
export function oldRuns(stepId: string, versions: Ver[], results: PlanResult[], commands: StepCommand[]): TreeNode[] {
  const by = new Map(commands.map((c) => [c.id, c] as const));
  const root = (c: StepCommand) => {
    const seen = new Set<string>();
    let x = c;
    while (x.continueOf && by.has(x.continueOf) && !seen.has(x.id)) (seen.add(x.id), (x = by.get(x.continueOf)!));
    return x.id;
  };
  const isNew = new Set(results.map((r) => r.runId));
  const groups = new Map<string, StepCommand[]>();
  for (const c of commands) if (isStepRun(c) && c.stepId === stepId && c.startedAt) groups.set(root(c), [...(groups.get(root(c)) ?? []), c]);
  type Run = { id: string; cs: StepCommand[]; at: string; vs: Ver[]; made: boolean };
  const runs: Run[] = [...groups].map(([id, cs]) => {
    const row = [...cs].sort((a, b) => a.startedAt!.localeCompare(b.startedAt!));
    return { id, cs: row, at: row[0].startedAt!, vs: [], made: isNew.has(id) };
  }).sort((a, b) => a.at.localeCompare(b.at));
  const key = (t: string) => Date.parse(t) || 0; // "...Z" and "+00:00" are both used
  let out: Run | null = null, n = 0;
  for (const v of versions) {
    if (v.resultId || v.state === "next") continue;
    const own = [...runs].reverse().find((r) => r.cs.length && key(r.at) <= key(v.at) && !r.made);
    const newer = [...runs].reverse().find((r) => r.cs.length && key(r.at) <= key(v.at));
    if (own && own === newer) own.vs.push(v);
    else {
      const ended = out && out.vs.some((x) => REPORTED.includes(x.state));
      if (!out || (v.state === "now" && ended)) runs.push((out = { id: `${stepId}~${++n}`, cs: [], at: v.at, vs: [], made: false }));
      out.vs.push(v);
    }
  }
  return runs.filter((r) => !r.made).sort((a, b) => key(a.at) - key(b.at)).map((r, i) => {
    const last = r.vs[r.vs.length - 1], words = [...r.vs].reverse().find((v) => !v.by);
    const going = r.cs.some((c) => c.status === "running" || c.status === "stopping" || c.status === "paused");
    const end = [...r.cs.map((c) => c.endedAt ?? ""), last?.at ?? ""].sort((a, b) => key(a) - key(b)).pop() ?? "";
    const state: State = going ? "run" : last?.state === "done" ? "done" : last?.state === "failed" ? "failed" : last?.state === "checking" ? "review" : "none";
    const spent = r.cs.length ? r.cs.reduce((s, c) => s + (ms(c.startedAt, c.endedAt) || 0), 0) : r.vs.length > 1 ? ms(r.vs[0].at, last!.at) : NaN;
    return { id: `old~${r.id}`, kind: "old", stepId, run: i + 1, state, minutes: minutes(spent), at: r.at, end, p: null, sure: false, extra: [], reply: words?.reply ?? "" };
  });
}

const resultState = (r: PlanResult): State =>
  r.state === "done" ? "done" : r.state === "failed" ? "failed" : r.state === "checking" ? "review" : !r.runStatus || r.runStatus === "running" ? "run" : "none";

export function runTree(plan: { createdAt: string }, stepRows: { id: string }[], needs: Record<string, string[] | null>, steps: PlanStep[],
  results: PlanResult[], moves: PlanMove[], commands: StepCommand[]): Tree {
  const t = (n: { at: string }) => Date.parse(n.at) || 0;
  const goal: TreeNode = { id: GOAL, kind: "goal", stepId: "", run: 0, state: "done", minutes: null, at: plan.createdAt, end: "", p: null, sure: true, extra: [], reply: "" };
  // a step with only runs (its messages or results), or no longer in the plan, has its boxes too
  const ids = [...new Set([...stepRows.map((s) => s.id), ...steps.map((s) => s.stepId), ...results.map((r) => r.stepId), ...commands.filter(isStepRun).map((c) => c.stepId!)])];
  const nodes: TreeNode[] = [goal];
  for (const id of ids) {
    const sv = steps.find((s) => s.stepId === id), mine = results.filter((r) => r.stepId === id);
    nodes.push(...oldRuns(id, sv?.versions ?? [], mine, commands));
    for (const r of mine) nodes.push({ id: r.id, kind: "result", stepId: id, run: r.run, state: resultState(r), minutes: r.minutes ?? null, at: r.startedAt, end: r.endedAt ?? "", p: null, sure: false, extra: [], reply: r.reply ?? "" });
  }
  const by = new Map(nodes.map((n) => [n.id, n] as const));
  const before = (stepId: string, n: TreeNode) => nodes.filter((x) => x.stepId === stepId && x.kind !== "goal" && t(x) < t(n)).sort((a, b) => t(b) - t(a) || b.run - a.run)[0];
  for (const n of nodes) {
    if (n.kind === "goal") continue;
    const from = n.kind === "result" ? (results.find((r) => r.id === n.id)!.from ?? []).filter((x) => by.has(x) && x !== n.id) : [];
    if (from.length) {
      [n.p, n.sure] = [from[0], true];
      n.extra = from.slice(1);
      continue;
    }
    // not recorded: the newest run, by time, of the steps it starts from; none of those: the steps before those
    let look = startsFrom(stepRows, needs, n.stepId);
    const seen = new Set<string>();
    let hit: TreeNode | undefined;
    while (look.length && !hit) {
      hit = look.map((s) => before(s, n)).filter((x): x is TreeNode => !!x).sort((a, b) => t(b) - t(a))[0];
      look.forEach((s) => seen.add(s));
      if (!hit) look = [...new Set(look.flatMap((s) => startsFrom(stepRows, needs, s)))].filter((s) => !seen.has(s));
    }
    n.p = hit?.id ?? GOAL;
  }
  // a record that runs in a circle hangs on the goal
  for (const n of nodes) {
    const seen = new Set<string>();
    for (let x: TreeNode | undefined = n; x?.p; x = by.get(x.p)) {
      if (seen.has(x.id)) { [x.p, x.sure] = [GOAL, false]; break; }
      seen.add(x.id);
    }
  }
  const on = new Set<string>([GOAL, ...chosen(steps, results)]);
  for (const s of steps) {
    if ((s.resultId && by.has(s.resultId)) || s.state === "next" || results.some((r) => r.stepId === s.stepId && on.has(r.id))) continue;
    const last = nodes.filter((x) => x.kind === "old" && x.stepId === s.stepId).sort((a, b) => t(b) - t(a) || b.run - a.run)[0];
    if (last) on.add(last.id);
  }
  const here = nodes.filter((n) => n.kind !== "goal" && on.has(n.id)).sort((a, b) => t(b) - t(a))[0]?.id ?? null;
  const path = (id: string) => { const out: string[] = []; for (let x = by.get(id); x; x = x.p ? by.get(x.p) : undefined) out.push(x.id); return out; };
  const backs: Back[] = [];
  for (const m of moves) {
    const was = Object.values(m.shown ?? {}).filter((x): x is string => !!x && x !== m.resultId && by.has(x) && path(x).includes(m.resultId));
    const far = was.sort((a, b) => path(b).length - path(a).length || t(by.get(b)!) - t(by.get(a)!))[0];
    if (far) backs.push({ id: m.id, from: far, to: m.resultId }); // the new place is earlier on the same path: a move backward
  }
  return { nodes, on, here, moves: backs };
}

// --- where the boxes and lines are
export const BW = 112, BH = 34;
export type Pt = [number, number];
export type Line = { key: string; from: string; to: string; kind: "on" | "off" | "time" | "time on" | "join" | "back" | "fork"; pts: Pt[]; d: string };
export type Layout = { at: Map<string, { x: number; y: number }>; w: number; h: number; lines: Line[]; over: number; overlap: number };

// the part of a line that runs through a box
const through = (a: Pt, b: Pt, c: { x: number; y: number }, w: number, h: number) => {
  let t0 = 0, t1 = 1;
  for (let i = 0; i < 2; i++) {
    const s = a[i], d = b[i] - s, mid = i ? c.y : c.x, half = i ? h : w;
    if (d === 0) { if (s <= mid - half || s >= mid + half) return false; continue; }
    const u = (mid - half - s) / d, v = (mid + half - s) / d;
    t0 = Math.max(t0, Math.min(u, v));
    t1 = Math.min(t1, Math.max(u, v));
    if (t0 >= t1) return false;
  }
  return true;
};
export function boxesOver(pts: Pt[], at: Layout["at"], ends: string[], pad = 3, first = false): string[] {
  const out: string[] = [];
  let x0 = Infinity, x1 = -Infinity, y0 = Infinity, y1 = -Infinity;
  for (const [x, y] of pts) (x0 = Math.min(x0, x)), (x1 = Math.max(x1, x)), (y0 = Math.min(y0, y)), (y1 = Math.max(y1, y));
  for (const [id, c] of at) {
    if (c.x + BW + pad <= x0 || c.x - BW - pad >= x1 || c.y + BH + pad <= y0 || c.y - BH - pad >= y1) continue; // nowhere near
    if (first && out.length) break;
    const own = ends.includes(id); // a line may touch the edge of its own boxes, never run inside
    const w = own ? BW - 4 : BW + pad, h = own ? BH - 4 : BH + pad;
    if (pts.some((p, i) => i > 0 && through(pts[i - 1], p, c, w, h))) out.push(id);
  }
  return out;
}
export const poly = (pts: Pt[]) => "M" + pts.map((p) => p.map((x) => Math.round(x * 10) / 10).join(",")).join("L");

export function layout({ nodes, on, moves }: Tree): Layout {
  const kids = new Map<string, TreeNode[]>();
  for (const n of nodes) if (n.p) kids.set(n.p, [...(kids.get(n.p) ?? []), n]);
  const at: Layout["at"] = new Map();
  let leaf = 0;
  const walk = (n: TreeNode, d: number): number => {
    const ks = kids.get(n.id) ?? [];
    const ys = ks.map((k) => walk(k, d + 1));
    const y = ys.length ? (ys[0] + ys[ys.length - 1]) / 2 : leaf++;
    at.set(n.id, { x: d * 290, y: y * 108 });
    return y;
  };
  walk(nodes[0], 0);
  const wide = nodes.flatMap((n) => n.extra.filter((x) => at.has(x)).map((x) => ({ key: `join ${x} ${n.id}`, from: x, to: n.id, kind: "join" as const })))
    .concat(moves.map((m) => ({ key: `back ${m.id}`, from: m.from, to: m.to, kind: "back" as const })) as never[]);
  const top = 76 + wide.length * 14; // the lanes above every box
  for (const c of at.values()) (c.x += BW + 38, (c.y += top));
  const w = Math.max(...[...at.values()].map((c) => c.x)) + BW + 38, h = Math.max(...[...at.values()].map((c) => c.y)) + 76;
  const lines: Line[] = nodes.filter((n) => n.p).map((n) => {
    const a = at.get(n.p!)!, b = at.get(n.id)!, m = b.x - BW - 28;
    const pts: Pt[] = [[a.x + BW, a.y], [m, a.y], [m, b.y], [b.x - BW, b.y]];
    return { key: `tree ${n.id}`, from: n.p!, to: n.id, kind: `${!n.sure && n.p !== GOAL ? "time " : ""}${on.has(n.id) && on.has(n.p!) ? "on" : !n.sure && n.p !== GOAL ? "" : "off"}`.trim() as Line["kind"], pts, d: poly(pts) };
  });
  wide.forEach((x, i) => {
    const next = nodes.some((n) => (n.id === x.from && n.p === x.to) || (n.id === x.to && n.p === x.from)); // their own line runs between them
    const pts = route(at, x.from, x.to, w, h, next) ?? lane(at, x.from, x.to, 30 + i * 14);
    lines.push({ ...x, pts, d: poly(pts) });
  });
  const top_ = (l: Line) => Number(l.kind.endsWith("on")); // the chosen path is drawn over the others
  lines.sort((x, y) => top_(x) - top_(y));
  const all = [...at.values()];
  const overlap = all.reduce((s, a, i) => s + all.slice(i + 1).filter((b) => Math.abs(a.x - b.x) < 2 * BW && Math.abs(a.y - b.y) < 2 * BH).length, 0);
  return { at, w, h, lines, over: lines.reduce((s, l) => s + boxesOver(l.pts, at, [l.from, l.to], 0).length, 0), overlap };
}

// the shortest curve between two boxes that passes no box; null when there is none
export function route(at: Layout["at"], from: string, to: string, w: number, h: number, next: boolean): Pt[] | null {
  const a = at.get(from)!, b = at.get(to)!;
  const ports = (p: { x: number; y: number }): Pt[] => [...(next ? [] : [[p.x + BW + 3, p.y], [p.x - BW - 3, p.y]] as Pt[]), ...[0, 60, -60].flatMap((k) => [[p.x + k, p.y + BH + 3], [p.x + k, p.y - BH - 3]] as Pt[])];
  // the cheapest first, so the first one that passes no box is the shortest
  const ways = ports(a).flatMap((s) => ports(b).flatMap((e) => {
    const dx = e[0] - s[0], dy = e[1] - s[1], l = Math.hypot(dx, dy) || 1;
    return [...(next ? [] : [0]), 30, -30, 70, -70, 120, -120, 200, -200, 300, -300, 420, -420].map((k) => ({ s, e, k, dx, dy, l, cost: l + Math.abs(k) * 1.2 }));
  })).sort((x, y) => x.cost - y.cost);
  for (const { s, e, k, dx, dy, l } of ways) {
    const c: Pt = [(s[0] + e[0]) / 2 - (dy / l) * k, (s[1] + e[1]) / 2 + (dx / l) * k];
    const pts = Array.from({ length: 41 }, (_, i): Pt => { const t = i / 40, u = 1 - t; return [u * u * s[0] + 2 * u * t * c[0] + t * t * e[0], u * u * s[1] + 2 * u * t * c[1] + t * t * e[1]]; });
    if (pts.some(([x, y]) => x < 4 || y < 4 || x > w - 4 || y > h - 4) || boxesOver(pts, at, [from, to], 3, true).length) continue;
    return pts;
  }
  return null;
}
// the way that is always free: the gap right of the box, a lane above every box, the gap left of the other box
function lane(at: Layout["at"], from: string, to: string, y: number): Pt[] {
  const a = at.get(from)!, b = at.get(to)!;
  return [[a.x + BW, a.y], [a.x + BW + 12, a.y], [a.x + BW + 12, y], [b.x - BW - 12, y], [b.x - BW - 12, b.y], [b.x - BW, b.y]];
}

// Zoom (the owner, 2026-12-01: "add zoom"): 1 is reading size; the whole tree fits the box it is shown in
export const ZOOM_MAX = 3, ZOOM_STEP = 1.25;
export const fitZoom = (w: number, h: number, boxW: number, boxH: number) => (boxW > 0 && boxH > 0 ? Math.min(1, boxW / w, boxH / h) : 1);
export const clampZoom = (z: number, fit: number) => Math.min(ZOOM_MAX, Math.max(Math.min(0.1, fit), z));
// a step in or out stops at reading size when it would pass it
export const stepZoom = (z: number, dir: 1 | -1, fit: number) => {
  const n = dir > 0 ? z * ZOOM_STEP : z / ZOOM_STEP;
  return clampZoom((z < 0.999 && n > 1) || (z > 1.001 && n < 1) ? 1 : n, fit);
};
