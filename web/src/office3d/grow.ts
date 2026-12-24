// The town past its 9 ring houses. The owner, 2026-12-21: "the office map need to have flexible display for building so
// more or less number of building still can draw on the town"; 2026-12-22: "can we have a random effect like cities in the
// real world?", picked "E. Grown streets (recommended)" and "A. Fixed (recommended)".
// The streets and house places are made once by scripts/town/city3d/grow.py (fixed seed) and shipped in city.json
// ("grow"), in the order they are made: project 10 takes place 1, project 11 place 2, and so on, and only the streets
// made up to the last used place are drawn. So the town is the same on every open, and a new project never moves an
// older one. Here: the part of that list a town of n grown houses uses, how far the town then reaches, and the green
// that fills the land between the streets (never bare). Pure functions, no engine: tests/grow.test.ts checks them.
export type Grow = { segs: number[][]; slots: number[][]; lot: number; lamp: [number, number, string] };
export type Seg = { x0: number; y0: number; x1: number; y1: number; len: number; ang: number };
export type Layout = { segs: Seg[]; lots: { x: number; y: number }[]; ext: number; d: number; half: number; lamps: { x: number; y: number }[] };
export type Green = { kind: "tree" | "pond" | "bed"; x: number; y: number; s: number; v: number };
export const AVE_HW = 0.56;

const segD = (px: number, py: number, s: Seg) => { const vx = s.x1 - s.x0, vy = s.y1 - s.y0, t = Math.max(0, Math.min(1, ((px - s.x0) * vx + (py - s.y0) * vy) / (vx * vx + vy * vy)));
  return Math.hypot(px - s.x0 - t * vx, py - s.y0 - t * vy); };

/** The grown part of a town with n houses past the ring: its streets, lots, reach (ext), how far the land outside the
 *  ring moves out (d = ext - the ring road's radius) and the map's half size. n = 0: today's town, d = 0. */
export function grownTown(g: Grow | undefined, n: number, outer: number, half0: number): Layout {
  const use = g ? g.slots.slice(0, Math.max(0, n)) : [], ns = use.length ? use[use.length - 1][2] + 1 : 0;
  const segs: Seg[] = (g ? g.segs.slice(0, ns) : []).map(([x0, y0, x1, y1]) => ({ x0, y0, x1, y1, len: Math.hypot(x1 - x0, y1 - y0), ang: Math.atan2(y1 - y0, x1 - x0) }));
  const lots = use.map(([x, y]) => ({ x, y })), lot = g?.lot ?? 1.75;
  const ext = Math.max(outer, ...lots.map((p) => Math.hypot(p.x, p.y) + lot * Math.SQRT2), ...segs.map((s) => Math.hypot(s.x1, s.y1) + 0.6)), d = ext - outer;
  // a lamp at each street's end, on the first corner beside it that is clear of every street and lot
  const lamps: { x: number; y: number }[] = [];
  for (const s of segs) for (const [dx, dy] of [[0.75, -0.75], [-0.75, 0.75], [0.75, 0.75], [-0.75, -0.75]]) {
    const x = s.x1 + dx, y = s.y1 + dy;
    if (segs.some((q) => segD(x, y, q) < AVE_HW + 0.12) || lots.some((p) => Math.abs(x - p.x) < lot + 0.15 && Math.abs(y - p.y) < lot + 0.15)) continue;
    lamps.push({ x, y }); break; }
  return { segs, lots, ext, d, half: half0 + d, lamps };
}

/** The two walls of a layout (also checked for every town size by grow.py): lots that overlap, lots on a street. */
export function layoutFaults(L: Layout, lot = 1.75) {
  let overlap = 0, onRoad = 0;
  L.lots.forEach((a, i) => { for (const b of L.lots.slice(i + 1)) if (Math.abs(a.x - b.x) < 2 * lot && Math.abs(a.y - b.y) < 2 * lot) overlap++;
    const pts: number[][] = []; for (let u = -2; u <= 2; u++) for (let v = -2; v <= 2; v++) if (Math.abs(u) === 2 || Math.abs(v) === 2) pts.push([a.x + u * lot / 2, a.y + v * lot / 2]);
    if (pts.some(([px, py]) => L.segs.some((s) => segD(px, py, s) < AVE_HW))) onRoad++; });
  return { overlap, onRoad };
}

const hash = (i: number, j: number, k: number) => { let h = Math.imul(i * 374761393 + j * 668265263 + k * 2147483647, 1274126177); h ^= h >>> 13; h = Math.imul(h, 1274126177); h ^= h >>> 16; return (h >>> 0) / 4294967296; };
/** Trees, ponds and flower beds on the land outside the ring road: one try per 2 x 2 cell of a fixed grid, so a tree
 *  stands where it stood until a street or a house takes its ground. Clear of streets, lots, the four roads out and the
 *  boxes in `busy` ([x0, y0, x1, y1]: the river, the rides, the park, the fields, the hall). */
export function greenOf(L: Layout, outer: number, busy: number[][], lot = 1.75, ns = true): Green[] {
  const out: Green[] = [], C = 2, n = Math.ceil(L.half / C), r0 = outer + 2.2;
  for (let i = -n; i < n; i++) for (let j = -n; j < n; j++) {
    if (hash(i, j, 1) > 0.5) continue;
    const x = (i + 0.15 + 0.7 * hash(i, j, 2)) * C, y = (j + 0.15 + 0.7 * hash(i, j, 3)) * C, pick = hash(i, j, 4);
    if (Math.hypot(x, y) < r0 || Math.abs(x) > L.half - 0.5 || Math.abs(y) > L.half - 0.5 || (ns && Math.abs(x) < 1.1) || Math.abs(y) < 1.1) continue;
    const kind = pick < 0.07 ? "pond" : pick < 0.14 ? "bed" : "tree", pad = kind === "pond" ? 1.0 : kind === "bed" ? 0.7 : 0;
    if (busy.some((b) => x > b[0] - pad && x < b[2] + pad && y > b[1] - pad && y < b[3] + pad)) continue;
    if (L.lots.some((p) => Math.abs(x - p.x) < lot + 0.9 + pad && Math.abs(y - p.y) < lot + 0.9 + pad)) continue;
    if (L.segs.some((s) => segD(x, y, s) < 1.5 + pad) || L.lamps.some((p) => Math.hypot(x - p.x, y - p.y) < 0.5 + pad)) continue;
    if (pad && ((ns && Math.abs(x) < 1.6 + pad) || Math.abs(y) < 1.6 + pad)) continue;
    out.push({ kind, x, y, s: 0.85 + 0.45 * hash(i, j, 5), v: Math.floor(hash(i, j, 6) * 7) });
  }
  return out;
}

/** The grown streets as whole streets: for every street end (a stretch nothing grows from), the points from the ring road
 *  out to that end. A stretch starts where the stretch before it ends. The walkers' loops follow these (freeWalk.ts). */
export function chainsOf(segs: Seg[]): [number, number][][] {
  const same = (ax: number, ay: number, bx: number, by: number) => Math.abs(ax - bx) < 1e-6 && Math.abs(ay - by) < 1e-6;
  const parent = segs.map((s) => segs.findIndex((q) => q !== s && same(q.x1, q.y1, s.x0, s.y0)));
  const leaf = segs.map((s, i) => !parent.some((p) => p === i));
  const out: [number, number][][] = [];
  segs.forEach((s, i) => { if (!leaf[i]) return; const pts: [number, number][] = [[s.x1, s.y1]]; let k = i;
    while (k >= 0) { pts.unshift([segs[k].x0, segs[k].y0]); k = parent[k]; } out.push(pts); });
  return out;
}
