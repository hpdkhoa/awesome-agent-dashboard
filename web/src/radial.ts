// Radial: a plan and its forks (plan 765e20f1 s7; preview round 3, dashboard/plan-fork/preview3.html; the owner, 2026-11-30:
// "radial use for multiple plan branching out"). Every plan's boxes are its own Tree's (runTree.ts); a fork's goal hangs on
// the result it grew from. Pure: no React, no store.
import { BH, BW, GOAL, boxesOver, poly, route, type Layout, type Line, type Pt, type Tree, type TreeNode } from "./runTree";

export type Member = { id: string; createdAt: string; forkOf?: { planId: string; resultId: string }; tree: Tree };
export type RadialNode = TreeNode & { planId: string; letter: string; own: string }; // own: its id in its own plan's tree
export type Family = { nodes: RadialNode[]; on: Set<string>; here: Set<string>; moves: Tree["moves"]; letters: Map<string, string> };

// A, B, ... Z, AA: the first plan, then its forks by the time they were made
export const letter = (i: number): string => (i >= 26 ? letter(Math.floor(i / 26) - 1) : "") + String.fromCharCode(65 + (i % 26));

// the plan a line of plans goes on up to (the owner, 2026-12-01: "The whole family."); null: its last is the first plan
export function above(line: { id: string; forkOf?: { planId: string } }[]): string | null {
  const up = line[line.length - 1].forkOf?.planId;
  return up && !line.some((p) => p.id === up) ? up : null;
}

export function family(root: string, members: Member[]): Family {
  const by = new Map(members.map((m) => [m.id, m] as const));
  const inside = (m: Member) => { // a chain of forks that leads to the first plan
    const seen = new Set<string>();
    for (let x: Member | undefined = m; x && !seen.has(x.id); x = x.forkOf && by.get(x.forkOf.planId)) {
      if (x.id === root) return true;
      seen.add(x.id);
    }
    return false;
  };
  const row = [...by.values()].filter(inside).sort((a, b) => Number(b.id === root) - Number(a.id === root) || a.createdAt.localeCompare(b.createdAt));
  const letters = new Map(row.map((m, i) => [m.id, letter(i)] as const));
  const key = (m: string, id: string) => `${m}/${id}`;
  const out: Family = { nodes: [], on: new Set(), here: new Set(), moves: [], letters };
  for (const m of row) {
    for (const n of m.tree.nodes) {
      const x: RadialNode = { ...n, id: key(m.id, n.id), own: n.id, planId: m.id, letter: letters.get(m.id)!, p: n.p && key(m.id, n.p), extra: n.extra.map((e) => key(m.id, e)) };
      if (n.kind === "goal" && m.id !== root) {
        const up = by.get(m.forkOf!.planId)!, from = up.tree.nodes.find((y) => y.id === m.forkOf!.resultId);
        [x.p, x.sure] = [key(up.id, from?.id ?? GOAL), !!from]; // its result is not in the old plan any more: the old plan
      }
      out.nodes.push(x);
    }
    m.tree.on.forEach((id) => out.on.add(key(m.id, id)));
    if (m.tree.here) out.here.add(key(m.id, m.tree.here));
    out.moves.push(...m.tree.moves.map((v) => ({ id: key(m.id, v.id), from: key(m.id, v.from), to: key(m.id, v.to) })));
  }
  return out;
}

// --- where the boxes are: the first split in the middle, the boxes before it out to the left, the rest on rings around it
const GAPX = 2 * BW + 14, GAPY = 2 * BH + 36, SQUASH = 0.6, STEP = 260;
const clear = (a: { x: number; y: number }, b: { x: number; y: number }) => Math.abs(a.x - b.x) >= GAPX || Math.abs(a.y - b.y) >= GAPY;

export function radial({ nodes, on, moves }: Pick<Family, "nodes" | "on" | "moves">): Layout {
  const kids = new Map<string, RadialNode[]>();
  for (const n of nodes) if (n.p) kids.set(n.p, [...(kids.get(n.p) ?? []), n]);
  for (const ks of kids.values()) ks.sort((a, b) => Number(a.kind === "goal") - Number(b.kind === "goal")); // a plan's own runs, then its forks
  const at: Layout["at"] = new Map();
  const tail: RadialNode[] = [];
  let c = nodes[0];
  while (kids.get(c.id)?.length === 1) tail.push(c), (c = kids.get(c.id)![0]);
  tail.forEach((n, i) => at.set(n.id, { x: (i - tail.length) * STEP, y: 0 }));
  at.set(c.id, { x: 0, y: 0 });
  const rings: { id: string; turn: number }[][] = [];
  let leaf = 0;
  const walk = (n: RadialNode, d: number): number => {
    const turns = (kids.get(n.id) ?? []).map((k) => walk(k, d + 1));
    const turn = turns.length ? (turns[0] + turns[turns.length - 1]) / 2 : leaf++;
    if (d) (rings[d] ??= []).push({ id: n.id, turn });
    return turn;
  };
  walk(c, 0);
  const free = tail.length ? 0.75 : 0; // the angle each side of the left kept for the boxes before the split
  const turned = (t: number) => -Math.PI + free + ((t + 0.5) / leaf) * 2 * (Math.PI - free);
  let r = 0;
  for (const ring of rings.slice(1)) {
    for (r += 150; ; r += 10) { // the smallest ring whose boxes stay clear of every box already placed and of each other
      const put = ring.map((x) => ({ id: x.id, x: r * Math.cos(turned(x.turn)), y: r * SQUASH * Math.sin(turned(x.turn)) }));
      const placed = [...at.values()];
      if (!put.every((a, i) => placed.every((b) => clear(a, b)) && put.slice(i + 1).every((b) => clear(a, b)))) continue;
      put.forEach(({ id, x, y }) => at.set(id, { x, y }));
      break;
    }
  }
  const kindOf = new Map(nodes.map((n) => [n.id, n.kind] as const));
  const wide: Omit<Line, "pts" | "d">[] = [
    ...nodes.filter((n) => n.p).map((n) => {
      const both = on.has(n.id) && on.has(n.p!), time = !n.sure && kindOf.get(n.p!) !== "goal";
      return { key: `tree ${n.id}`, from: n.p!, to: n.id, kind: n.kind === "goal" ? "fork" as const : (`${time ? "time " : ""}${both ? "on" : time ? "" : "off"}`.trim() as Line["kind"]) };
    }),
    ...nodes.flatMap((n) => n.extra.filter((x) => at.has(x)).map((x) => ({ key: `join ${x} ${n.id}`, from: x, to: n.id, kind: "join" as const }))),
    ...moves.map((m) => ({ key: `back ${m.id}`, from: m.from, to: m.to, kind: "back" as const })),
  ];
  const xs = [...at.values()].map((p) => p.x), ys = [...at.values()].map((p) => p.y);
  const x0 = Math.min(...xs) - BW - 38, y0 = Math.min(...ys) - 76;
  for (const p of at.values()) (p.x -= x0), (p.y -= y0);
  const w = Math.max(...xs) - x0 + BW + 38, h = Math.max(...ys) - y0 + 76;
  const pair = (a: string, b: string) => [a, b].sort().join(" ");
  const taken = new Set<string>(); // the pairs whose line runs between them: the next one bends
  const lines = wide.map((l): Line => {
    const pts = route(at, l.from, l.to, w, h, taken.has(pair(l.from, l.to))) ?? around(at, l.from, l.to);
    taken.add(pair(l.from, l.to));
    return { ...l, pts, d: poly(pts) };
  });
  const top = (l: Line) => Number(l.kind.endsWith("on"));
  lines.sort((x, y) => top(x) - top(y));
  const all = [...at.values()];
  const overlap = all.reduce((s, a, i) => s + all.slice(i + 1).filter((b) => Math.abs(a.x - b.x) < 2 * BW && Math.abs(a.y - b.y) < 2 * BH).length, 0);
  return { at, w, h, lines, over: lines.reduce((s, l) => s + boxesOver(l.pts, at, [l.from, l.to], 0).length, 0), overlap };
}

// the way that is always there: through the gaps between the boxes (every box has 14 px beside it or 36 px above it), the
// shortest with the fewest corners
const OX = BW + 7, OY = BH + 12;
export function around(at: Layout["at"], from: string, to: string): Pt[] {
  const a = at.get(from)!, b = at.get(to)!;
  const sorted = (v: number[]) => [...new Set(v)].sort((p, q) => p - q);
  const xs = sorted([...at.values()].flatMap((p) => [p.x - OX, p.x + OX]).concat(a.x, b.x)), ys = sorted([...at.values()].flatMap((p) => [p.y - OY, p.y + OY]).concat(a.y, b.y));
  const ix = new Map(xs.map((v, i) => [v, i])), iy = new Map(ys.map((v, i) => [v, i]));
  const ends = (p: { x: number; y: number }): { at: Pt; edge: Pt }[] => [
    { at: [p.x + OX, p.y], edge: [p.x + BW, p.y] }, { at: [p.x - OX, p.y], edge: [p.x - BW, p.y] },
    { at: [p.x, p.y + OY], edge: [p.x, p.y + BH] }, { at: [p.x, p.y - OY], edge: [p.x, p.y - BH] }];
  const id = (i: number, j: number, dir: number) => (j * xs.length + i) * 2 + dir;
  const cost = new Map<number, number>(), prev = new Map<number, number>();
  const heap: [number, number][] = []; // [cost so far + least cost left, state]
  const push = (k: [number, number]) => {
    let i = heap.push(k) - 1;
    for (let u = (i - 1) >> 1; i > 0 && heap[u][0] > heap[i][0]; i = u, u = (i - 1) >> 1) [heap[u], heap[i]] = [heap[i], heap[u]];
  };
  const pop = () => {
    const first = heap[0], last = heap.pop()!;
    if (heap.length) {
      heap[0] = last;
      for (let i = 0; ; ) {
        const l = 2 * i + 1, k = l + 1 < heap.length && heap[l + 1][0] < heap[l][0] ? l + 1 : l;
        if (k >= heap.length || heap[k][0] >= heap[i][0]) break;
        [heap[k], heap[i]] = [heap[i], heap[k]];
        i = k;
      }
    }
    return first;
  };
  const goals = new Map<number, Pt>(), starts = new Map<number, Pt>();
  const left = (x: number, y: number) => Math.max(0, Math.abs(x - b.x) - OX) + Math.max(0, Math.abs(y - b.y) - OY);
  const place = (p: Pt) => [ix.get(p[0])!, iy.get(p[1])!] as const;
  for (const e of ends(b)) {
    const [i, j] = place(e.at);
    for (const d of [0, 1]) goals.set(id(i, j, d), e.edge);
  }
  for (const e of ends(a)) {
    const [i, j] = place(e.at), s = id(i, j, e.at[1] === a.y ? 0 : 1);
    if (boxesOver([e.edge, e.at], at, [from], 3, true).length) continue;
    cost.set(s, 0);
    starts.set(s, e.edge);
    push([left(...e.at), s]);
  }
  const done = new Set<number>();
  while (heap.length) {
    const s = pop()[1];
    if (done.has(s)) continue;
    done.add(s);
    const dir = s % 2, k = (s - dir) / 2, i = k % xs.length, j = (k - i) / xs.length;
    if (goals.has(s)) {
      const pts: Pt[] = [goals.get(s)!];
      let first = s;
      for (let x: number | undefined = s; x !== undefined; first = x, x = prev.get(x)) {
        const q: number = (x - (x % 2)) / 2, qi = q % xs.length;
        pts.unshift([xs[qi], ys[(q - qi) / xs.length]]);
      }
      pts.unshift(starts.get(first)!);
      const straight = (p: Pt, q: Pt, z: Pt) => (p[0] === q[0] && q[0] === z[0]) || (p[1] === q[1] && q[1] === z[1]);
      return pts.filter((p, n) => n === 0 || n === pts.length - 1 || !straight(pts[n - 1], p, pts[n + 1]));
    }
    for (const [di, dj] of [[1, 0], [-1, 0], [0, 1], [0, -1]]) {
      const u = i + di, v = j + dj;
      if (u < 0 || v < 0 || u >= xs.length || v >= ys.length) continue;
      const d = dj ? 1 : 0, t = id(u, v, d), far = cost.get(s)! + Math.abs(xs[u] - xs[i]) + Math.abs(ys[v] - ys[j]) + (d === dir ? 0 : 60);
      if (done.has(t) || far >= (cost.get(t) ?? Infinity) || boxesOver([[xs[i], ys[j]], [xs[u], ys[v]]], at, [], 3, true).length) continue;
      cost.set(t, far);
      prev.set(t, s);
      push([far + left(xs[u], ys[v]), t]);
    }
  }
  throw new Error(`no way from ${from} to ${to}`); // boxes this far apart (clear) always leave one
}

// the goal on its box: whole, on one or two lines; null when it does not fit (nothing is cut)
export function goalLines(goal: string, most = 24): string[] | null {
  const t = goal.trim().replace(/^- /, "");
  if (!t || /\n|[*_`[\]#]/.test(t)) return null;
  const out: string[] = [""];
  for (const w of t.split(/\s+/)) {
    const i = out.length - 1, long = out[i] ? `${out[i]} ${w}` : w;
    if (long.length <= most) out[i] = long;
    else out.push(w);
  }
  return out.length <= 2 && out.every((x) => x.length <= most) ? out : null;
}
