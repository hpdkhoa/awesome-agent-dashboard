// The floor inside its building, topless cut, in the 3D town (the owner, 2026-12-18: "the office floor (inside layer) need
// to render the building, the town outside, the environment, use the topless cut style to display the wall the
// environment outside then inside is the office inferior"; picked "B. Near walls low"). Meshes: scripts/town/city3d/
// cut_floor.py + interiors.py. The workers (the owner, 2026-12-19: "remove the route line so avatar can move freely but
// with some path to the work station or roaming free or notify the request"): no route lines, no docks; each walks its
// own free path round the furniture on the room's walk map (rooms/<style>-<v>.json nav) to a desk (a run going), to the
// request board (something waits for the owner), to a lounge seat or a free spot on the floor (nothing going: rest or roam).
import type { RoleNow } from "./floorSim";
const ROLES = ["PO", "Leader", "Dev", "DBA", "QA"] as const;
const busyRole = (r: RoleNow) => r.now > 0 || (r.role === "PO" && (r.wait ?? 0) > 0);

export type CutMan = { meshes: { name: string; v0: number; nv: number; i0: number; ni: number; lo: number[]; hi: number[] }[]; vbytes: number;
  wall_h: number; low: number; half: number; inside: number; floor: Record<string, number>; room?: Record<string, number[]>;
  /** worker spots in the room's own coordinates: [x, y, facing] */
  desks: number[][]; rest: number[][]; ask: number[]; board: number[];
  /** per house: the top floor's floor, where the roof starts, the room's outer half size */
  top?: Record<string, number[]> };
export type Nav = { x0: number; c: number; n: number; g: string };
type P2 = [number, number];
type Spot = { x: number; y: number; rz: number; kind: "desk" | "rest" | "ask" | "roam"; seat?: boolean; di?: number };   // di: the desk index (picks the fitted pose of the desk's kind: Rig fit.deskKind)   // seat: a desk worked sitting (4th spot value 1)
type Bot = { role: string; data: RoleNow; ph: "work" | "rest" | "ask" | "roam" | "move"; at: Spot; to?: Spot; until: number; path?: P2[]; L?: number; t0?: number; rz: number; held?: number };
export const ROLE_RGB: Record<string, number[]> = { PO: [0.48, 0.3, 0.76], Leader: [0.76, 0.26, 0.1], Dev: [0.18, 0.44, 0.69], DBA: [0.75, 0.54, 0.07], QA: [0.11, 0.56, 0.45] };
const EYE: Record<string, number[]> = { PO: [0.71, 0.55, 1], Leader: [0.35, 0.72, 1], Dev: [0.35, 0.72, 1], DBA: [0.35, 0.72, 1], QA: [0.35, 0.72, 1] };
const SPD = 0.3; // units a second

const plen = (p: P2[]) => p.slice(1).reduce((a, q, i) => a + Math.hypot(q[0] - p[i][0], q[1] - p[i][1]), 0);
const along = (p: P2[], d: number): [number, number, number] => {
  for (let i = 0; i < p.length - 1; i++) { const [x0, y0] = p[i], [x1, y1] = p[i + 1], l = Math.hypot(x1 - x0, y1 - y0);
    if (d <= l && l > 0) return [x0 + (x1 - x0) * d / l, y0 + (y1 - y0) * d / l, Math.atan2(y1 - y0, x1 - x0)]; d -= l; }
  const n = p.length - 1; return [p[n][0], p[n][1], Math.atan2(p[n][1] - p[Math.max(0, n - 1)][1], p[n][0] - p[Math.max(0, n - 1)][0])];
};
const rnd = <T,>(a: T[]) => a[Math.floor(Math.random() * a.length)];
const turn = (a: number, b: number, k: number) => { const d = ((b - a + Math.PI) % (2 * Math.PI) + 2 * Math.PI) % (2 * Math.PI) - Math.PI; return a + d * k; };

/** A free path on the walk map: A* over 8 neighbours (no corner cutting), pulled straight where the line of sight is
 *  clear, then its corners rounded (Chaikin, kept only where the rounded point is still on a free cell). */
export function walk(nav: Nav, a: P2, b: P2): P2[] {
  const { x0, c, n, g } = nav, at = (i: number, j: number) => i < 0 || j < 0 || i >= n || j >= n || g.charCodeAt(j * n + i) === 49;
  const cell = (p: P2) => [Math.min(n - 1, Math.max(0, Math.floor((p[0] - x0) / c))), Math.min(n - 1, Math.max(0, Math.floor((p[1] - x0) / c)))];
  const mid = (i: number, j: number): P2 => [x0 + (i + 0.5) * c, x0 + (j + 0.5) * c];
  const free = (p: P2) => { const [i, j] = cell(p); return !at(i, j); };
  const [si, sj] = cell(a), [ti, tj] = cell(b), S = sj * n + si, T = tj * n + ti;
  const gs = new Float32Array(n * n).fill(Infinity), from = new Int32Array(n * n).fill(-1), done = new Uint8Array(n * n), open: number[] = [S];
  const h = (k: number) => Math.hypot((k % n) - ti, Math.floor(k / n) - tj); gs[S] = 0;
  while (open.length) {
    let bi = 0; for (let q = 1; q < open.length; q++) if (gs[open[q]] + h(open[q]) < gs[open[bi]] + h(open[bi])) bi = q;
    const k = open.splice(bi, 1)[0]; if (k === T) break; if (done[k]) continue; done[k] = 1;
    const i = k % n, j = Math.floor(k / n);
    for (let dj = -1; dj <= 1; dj++) for (let di = -1; di <= 1; di++) {
      if (!di && !dj) continue; const ni = i + di, nj = j + dj, m = nj * n + ni;
      if (at(ni, nj) && m !== T) continue; if (di && dj && (at(i + di, j) || at(i, j + dj))) continue;
      const w = gs[k] + (di && dj ? 1.414 : 1); if (w < gs[m]) { gs[m] = w; from[m] = k; open.push(m); }
    }
  }
  if (from[T] < 0 && S !== T) return [a, b];
  const cells: P2[] = []; for (let k = T; k >= 0 && k !== S; k = from[k]) cells.push(mid(k % n, Math.floor(k / n)));
  const raw: P2[] = [a, ...cells.reverse().slice(0, -1), b];
  const sight = (p: P2, q: P2) => { const L = Math.hypot(q[0] - p[0], q[1] - p[1]), m = Math.ceil(L / (c * 0.2)); for (let u = 1; u < m; u++) if (!free([p[0] + (q[0] - p[0]) * u / m, p[1] + (q[1] - p[1]) * u / m])) return false; return true; };
  const pull: P2[] = [raw[0]]; let i0 = 0;
  while (i0 < raw.length - 1) { let j = raw.length - 1; while (j > i0 + 1 && !sight(raw[i0], raw[j])) j--; pull.push(raw[j]); i0 = j; }
  let p = pull;
  for (let it = 0; it < 2; it++) { const q: P2[] = [p[0]]; for (let k = 0; k < p.length - 1; k++) { const A = p[k], B = p[k + 1];
      const u: P2 = [A[0] * 0.75 + B[0] * 0.25, A[1] * 0.75 + B[1] * 0.25], v: P2 = [A[0] * 0.25 + B[0] * 0.75, A[1] * 0.25 + B[1] * 0.75];
      if (k > 0 && free(u)) q.push(u); if (k < p.length - 2 && free(v)) q.push(v); } q.push(p[p.length - 1]);
    if (q.some((w, k) => k > 0 && !sight(q[k - 1], w))) break; p = q; }   // a rounded corner that cuts a blocked cell is not taken
  return p;
}

/** One floor's workers, in the house's own coordinates (x across, y deep, z up from the floor). */
export function makeFloor(man: CutMan) {
  const desks: Spot[] = man.desks.map(([x, y, rz, st], di) => ({ x, y, rz, kind: "desk", seat: !!st, di }));
  const rest: Spot[] = man.rest.map(([x, y, rz]) => ({ x, y, rz, kind: "rest" }));
  const ask: Spot = { x: man.ask[0], y: man.ask[1], rz: man.ask[2], kind: "ask" };
  let nav: Nav | null = null, bots: Bot[] = [];
  const taken = () => new Set<Spot>(bots.flatMap((b) => [b.at, b.to].filter(Boolean) as Spot[]));
  const freeOf = (a: Spot[]) => { const t = taken(); return a.filter((d) => !t.has(d)); };
  // room kinds (2027-01-01): a worker takes only a desk whose kind has a fitted pose for them (fit.workBy / worksitBy); a desk kind
  // with no pose that keeps 0 cm inside (a table too high for the person) is never used by that person (no default pose there)
  let canWork: (role: string, di: number | undefined) => boolean = () => true;
  const deskFor = (b: Bot) => freeOf(desks).filter((d) => canWork(b.role, d.di));
  // a person with no fitted seat (the rest seat fit failed: no rig seat) never sits at a rest spot: they roam or stand at the board
  let canRest: (role: string) => boolean = () => true;
  const restOf = (b: Bot) => rest[ROLES.indexOf(b.role as typeof ROLES[number]) % rest.length];
  const roamSpot = (): Spot | null => {
    if (!nav) return null; const { x0, c, n, g } = nav;
    for (let k = 0; k < 40; k++) { const i = Math.floor(Math.random() * n), j = Math.floor(Math.random() * n); if (g.charCodeAt(j * n + i) === 49) continue;
      const x = x0 + (i + 0.5) * c, y = x0 + (j + 0.5) * c; if (bots.some((b) => Math.hypot((b.to ?? b.at).x - x, (b.to ?? b.at).y - y) < 0.25)) continue;
      return { x, y, rz: Math.random() * 6.28, kind: "roam" }; }
    return null;
  };
  const waits = (b: Bot) => (b.data.wait ?? 0) > 0;
  const busy = (b: Bot) => (b.data.now ?? 0) > 0;
  /** a failed run (last 24 h) with no run going: the worker goes to the request board for the owner; a wait goes first */
  const failedIdle = (b: Bot) => (b.data.failed ?? 0) > 0 && !busy(b);
  const go = (b: Bot, to: Spot, t: number) => { b.path = nav ? walk(nav, [b.at.x, b.at.y], [to.x, to.y]) : [[b.at.x, b.at.y], [to.x, to.y]]; b.to = to; b.L = plen(b.path); b.t0 = t; b.ph = "move"; };
  /** what a worker does next: a wait for the owner -> the request board; a run going -> a free desk; nothing -> rest or roam */
  const next = (b: Bot, t: number) => {
    if (waits(b) && (b.at === ask || !taken().has(ask))) { if (b.at !== ask) return go(b, ask, t); b.until = t + 3; return; }
    if (failedIdle(b) && !waits(b)) {
      const waiter = bots.some((o) => o !== b && waits(o));                 // a worker with a wait takes the board from a failed one
      if (!waiter && (b.at === ask || !taken().has(ask))) { if (b.at !== ask) return go(b, ask, t); b.until = t + 3; return; }
      if (waiter && b.at === ask) { if (canRest(b.role)) return go(b, restOf(b), t); const s = roamSpot(); if (s) return go(b, s, t); }
    }
    if (busy(b)) { if (b.at.kind === "desk" && Math.random() > 0.2) { b.until = t + 6 + Math.random() * 6; return; } const f = deskFor(b); if (f.length) return go(b, rnd(f), t); }
    if ((!busy(b) && b.at.kind === "desk" || Math.random() < 0.5) && canRest(b.role)) { const r = restOf(b); if (b.at !== r) return go(b, r, t); }
    const s = roamSpot(); if (s) return go(b, s, t); b.until = t + 3;
  };
  const arrive = (b: Bot, t: number) => { b.at = b.to!; b.to = undefined; b.ph = b.at.kind === "desk" ? "work" : b.at.kind; b.until = t + (b.ph === "work" ? 8 + Math.random() * 6 : b.ph === "roam" ? 2 + Math.random() * 3 : 5 + Math.random() * 5); };
  const start = (roles: RoleNow[]) => {
    bots = ROLES.map((role) => ({ role, data: roles.find((x) => x.role === role) ?? { role, now: 0, failed: 0, runs: 0 }, ph: "rest", at: rest[0], until: 0, rz: 0 } as Bot));
    for (const b of bots) { b.at = canRest(b.role) ? restOf(b) : { ...ask, kind: "roam" }; b.ph = b.at.kind === "roam" ? "roam" : "rest"; b.rz = b.at.rz; b.until = 0.5 + Math.random() * 2; }
    for (const b of bots.filter(busy)) { const d = rnd(deskFor(b)); if (!d) continue; b.at = d; b.ph = "work"; b.rz = d.rz; b.until = 3 + Math.random() * 8; }
  };
  let roles0: RoleNow[] = [];
  const set = (roles: RoleNow[]) => { roles0 = roles; if (!bots.length) start(roles); else for (const b of bots) b.data = roles.find((x) => x.role === b.role) ?? b.data; };
  /** a new room (a new visit): its walk map and, for a room with its own plan, its own spots; the workers start again */
  const useNav = (nv: Nav | undefined, sp?: { desks: number[][]; rest: number[][]; ask: number[] }) => {
    if (!nv || nv === nav) return; nav = nv;
    const S = sp ?? { desks: man.desks, rest: man.rest, ask: man.ask };
    desks.splice(0, desks.length, ...S.desks.map(([x, y, rz, st], di) => ({ x, y, rz, kind: "desk" as const, seat: !!st, di })));
    rest.splice(0, rest.length, ...S.rest.map(([x, y, rz]) => ({ x, y, rz, kind: "rest" as const })));
    Object.assign(ask, { x: S.ask[0], y: S.ask[1], rz: S.ask[2] });
    start(roles0);
  };
  let last = 0;
  /** where each worker is now: x, y, z lift, turn, state */
  const tick = (t: number) => {
    const dt = Math.min(0.1, Math.max(0, t - (last || t))); last = t;
    const posOf = bots.map((b) => (b.ph === "move" ? along(b.path!, (t - b.t0!) * SPD) : [b.at.x, b.at.y, 0]));
    const out = bots.map((b, i) => {
      if (b.ph === "move") {
        // never walk through another worker: a step that would come within 0.13 of one ahead waits (the later one in
        // the list yields, so two never wait on each other)
        const [px, py] = along(b.path!, (t - b.t0!) * SPD), [qx, qy] = along(b.path!, (t - b.t0!) * SPD + 0.06);
        const block = bots.some((o, j) => j !== i && (j < i || o.ph !== "move") && Math.hypot(posOf[j][0] - qx, posOf[j][1] - qy) < 0.13 && Math.hypot(posOf[j][0] - qx, posOf[j][1] - qy) < Math.hypot(posOf[j][0] - px, posOf[j][1] - py));
        if (block && (t - b.t0!) * SPD > 0.05) { b.t0! += dt; b.held = (b.held ?? 0) + dt; if (b.held > 4) { b.held = 0; b.t0 = t - b.L! / SPD; } }
        else b.held = 0;
        if ((t - b.t0!) * SPD >= b.L!) arrive(b, t);
      } else if (t >= b.until) next(b, t);
      let x: number, y: number, face: number, lift = 0;
      if (b.ph === "move") { [x, y, face] = along(b.path!, (t - b.t0!) * SPD); }
      else { x = b.at.x; y = b.at.y; face = b.ph === "roam" ? b.at.rz + Math.sin(t * 0.7 + i) * 0.9 : b.at.rz; }
      b.rz = turn(b.rz, face, Math.min(1, dt * 8));
      let rz = b.rz;
      const working = b.ph === "work", moving = b.ph === "move";
      if (b.role === "PO") lift = 0.03 + Math.sin(t * 2.2 + i) * 0.012;
      else if (b.role === "Leader") rz += Math.sin(t * 1.7 + i) * 0.08;
      else if (b.role === "Dev") lift = working ? Math.abs(Math.sin(t * 10)) * 0.004 : 0;
      else if (b.role === "DBA") lift = working ? Math.abs(Math.sin(t * 6)) * 0.03 : 0;
      else if (working) rz += Math.sin(t * 1.5) * 0.4;
      if (b.ph === "ask") lift += Math.abs(Math.sin(t * 5)) * 0.02;
      return { role: b.role, x, y, lift, rz, face: b.rz, state: b.ph === "work" && b.at.seat ? "worksit" : b.ph, desk: b.ph === "work" ? b.at.di : undefined, failed: b.data.failed > 0, moving, walked: moving ? (t - b.t0!) * SPD : 0, path: moving ? b.path! : null };
    });
    return { bots: out };
  };
  return { set, tick, useNav, setCanWork: (fn: (role: string, di: number | undefined) => boolean) => { canWork = fn; }, setCanRest: (fn: (role: string) => boolean) => { canRest = fn; }, eye: (role: string, failed: boolean) => (failed ? [1, 0.25, 0.2] : EYE[role]) };
}

// ---- people (real trade houses, themed.py): 9 rigid parts on one skeleton; each part's joint is its mesh origin ----
export const RIG: Rig = { sh: [0, 0.062, 0.355], ua: 0.09, hip: [0, 0.028, 0.235], th: 0.11, seat: 0.118, height: 0.46 };
/** PREVIEW (branch mh-people; the owner, 2026-12-30: "B passed", "keep it realistic"): a person built on the MPFB base mesh
 *  has its own joints (each person their own height) and its own fit to the furniture (units/office/fit.py: hips on the
 *  seat, soles on the floor, hands on the keyboard), read from the bots file's "rigs"; people without one use RIG */
export type Rig = { sh: number[]; ua: number; hip: number[]; th: number; seat: number; height: number;
  fit?: { sit?: { th: number; sh: number; ua?: [number, number]; fa?: [number, number]; tw?: [number, number] }; work?: { ua: [number, number]; fa: [number, number]; dx?: number; tw?: [number, number] };
    /** round 2 (the owner, 2026-12-31: "Props back, own hold poses"): the right arm's angles of each hold, solved by
     *  units/office/hold_fit.py (prop and hand clear of the body, legs and other arm at every frame; elbow and shoulder in limits) */
    prop?: { kind: string; poses: Record<string, number[]> };
    /** room kinds (units/office/fit_spots.py): the fitted seated desk pose, per desk kind, and each desk spot's kind */
    worksit?: WorkSit; worksitBy?: Record<string, WorkSit>; workBy?: Record<string, { ua: [number, number]; fa: [number, number]; dx?: number; tw?: [number, number] }>; deskKind?: string[] } };
type WorkSit = { dz: number; th: number; sh: number; ua: [number, number]; fa: [number, number]; dx?: number; tw?: [number, number] };   // [ua, fa] or [ua, fa, tw] (round 3: the sip turns the forearm in)
/** dx: a step forward (to the desk); hold: the right hand holds its prop (the bots file's faRh and prop meshes); tw: each forearm
 *  turned in at the elbow round the upright axis (rad; the upper arm turning in on its own axis). HQ round 3: with forward swings
 *  only, broad shoulders put the hands beside the keyboard and beside the thighs; units/office/fit.py and hold_fit.py solve it */
export type Pose = { dz: number; ua: [number, number]; fa: [number, number]; th: [number, number]; sh: [number, number]; dx?: number; hold?: boolean; tw?: [number, number] };
/** joint angles (radians about the worker's side axis; negative swings forward) for a state. Knees only bend with the
 *  foot going back and elbows only with the hand going forward (the joint rule). Index 0 = left (+y), 1 = right. */
export function poseOf(state: string, t: number, walked: number, i: number, R: Rig = RIG, desk?: number): Pose {
  const P = poseBase(state, t, walked, i, R, desk), pr = R.fit?.prop;
  if (!pr || state === "work" || state === "worksit") return P;   // at the desk the prop lies on the desk (town3d.ts propd)
  const q = pr.poses, mix = (a: number[] | undefined, b: number[] | undefined, k: number): number[] | undefined => (a && b ? [0, 1, 2].map((j) => (a[j] ?? 0) + ((b[j] ?? 0) - (a[j] ?? 0)) * k) : a ?? b);
  // the mug: a sip every 9 s (up 0.6 s, at the lips 1.2 s, down 0.6 s), else held
  const cyc = (t + i * 2.3) % 9, sip = cyc < 0.6 ? cyc / 0.6 : cyc < 1.8 ? 1 : cyc < 2.4 ? 1 - (cyc - 1.8) / 0.6 : 0, sm = sip * sip * (3 - 2 * sip);
  let a: number[] | undefined;
  if (state === "move") { a = q.carry; if (a) { const sw = -0.15 * P.th[1]; a = [a[0] + sw, a[1] + sw]; } }
  else if (state === "rest") a = pr.kind === "mug" ? mix(q.sit, q.sipsit, sm) : q.readsit;
  else a = pr.kind === "mug" ? mix(q.use, q.sip, sm) : (q.read ?? q.use);
  if (!a) return P;
  const ua: [number, number] = [P.ua[0], a[0]], fa: [number, number] = [P.fa[0], a[1]];
  if (state === "ask") { const w = 0.15 * Math.sin(t * 6); ua[0] = -2.3 + w * 0.3; fa[0] = -2.6 + w; }   // the free (left) hand waves
  const tl = state === "ask" ? 0 : P.tw?.[0] ?? 0, tr = a[2] ?? 0;   // the free arm keeps its own turn; the holding arm takes its pose's (0 unless solved, the sip)
  return { ...P, ua, fa, hold: true, tw: tl || tr ? [tl, tr] : undefined };
}
function poseBase(state: string, t: number, walked: number, i: number, R: Rig, desk?: number): Pose {
  const st = R.fit?.sit, wk = ((desk !== undefined && R.fit?.deskKind?.[desk]) ? R.fit?.workBy?.[R.fit.deskKind[desk]] : undefined) ?? R.fit?.work, sth: [number, number] = st ? [st.th, st.th] : [-Math.PI / 2, -Math.PI / 2], ssh: [number, number] = st ? [st.sh, st.sh] : [0.05, 0.05];
  if (state === "move") {
    const ph = walked / 0.075 * Math.PI, sw = 0.42 * Math.sin(ph);
    const th: [number, number] = [sw, -sw];
    const knee = (a: number, o: number) => a + 0.55 * Math.max(0, Math.sin(ph + o + 0.9));
    return { dz: 0.004 * Math.abs(Math.cos(ph)), th, sh: [knee(th[0], 0), knee(th[1], Math.PI)], ua: [-0.6 * th[0], -0.6 * th[1]], fa: [-0.6 * th[0] - 0.3, -0.6 * th[1] - 0.3] };
  }
  // round 2: the typing swing 0.025 rad (0.07 lifted the hands 4.5 to 5.2 cm off the keys: "hands in the air"); units/office/fit.py solves the arms on the same swing
  if (state === "work") { const k = 0.025 * Math.sin(t * 13 + i), q = 0.025 * Math.sin(t * 11 + i + 1.3);
    return { dz: 0, dx: wk?.dx ?? 0, th: [0, 0], sh: [0, 0], ua: wk ? [wk.ua[0], wk.ua[1]] : [-0.35, -0.35], fa: wk ? [wk.fa[0] + k, wk.fa[1] + q] : [-1.75 + k, -1.75 + q], tw: wk?.tw }; }
  // room kinds (2027-01-01, units/office/fit_spots.py): a seated desk's fitted pose (hips on the chair, legs under the desk, pads on its
  // keyboard or top, 0 cm inside desk and chair); a house with several kinds picks by the desk's kind (fit.deskKind[desk])
  const dk = desk !== undefined ? R.fit?.deskKind?.[desk] : undefined, ws = (dk && R.fit?.worksitBy?.[dk]) || R.fit?.worksit;
  if (state === "worksit" && ws) { const k = 0.025 * Math.sin(t * 13 + i), q = 0.025 * Math.sin(t * 11 + i + 1.3);
    return { dz: ws.dz, dx: ws.dx ?? 0, th: [ws.th, ws.th], sh: [ws.sh, ws.sh], ua: [ws.ua[0], ws.ua[1]], fa: [ws.fa[0] + k, ws.fa[1] + q], tw: ws.tw }; }
  if (state === "worksit") { const k = 0.06 * Math.sin(t * 13 + i), q = 0.06 * Math.sin(t * 11 + i + 1.3);   // seated at a desk (top 0.185): hands on the desk
    return { dz: R.seat - R.hip[2], th: sth, sh: ssh, ua: [-0.6, -0.6], fa: [-1.9 + k, -1.9 + q] }; }
  if (state === "rest" && !Number.isFinite(R.seat)) return poseBase("roam", t, walked, i, R, desk);   // no fitted seat: never a NaN pose (makeFloor keeps such a person off the rest spots)
  if (state === "rest") { const b = 0.01 * Math.sin(t * 1.4 + i);
    // round 2: the hands rest on the thighs (units/office/hold_fit.py; round 1 left them floating over the knees)
    return { dz: R.seat - R.hip[2], th: sth, sh: ssh, ua: st?.ua ? [st.ua[0] + b, st.ua[1]] : [-0.3 + b, -0.35], fa: st?.fa ? [st.fa[0], st.fa[1] + b * 0.5] : [-1.0, -1.1 + b], tw: st?.tw }; }
  if (state === "ask") { const w = 0.15 * Math.sin(t * 6);
    return { dz: 0.003 * Math.abs(Math.sin(t * 5)), th: [0, 0], sh: [0, 0], ua: [0.05, -2.3 + w * 0.3], fa: [-0.15, -2.6 + w] }; }
  const br = 0.015 * Math.sin(t * 1.6 + i);   // standing (roam): breathing arms
  return { dz: 0, th: [0, 0], sh: [0, 0], ua: [0.04 + br, 0.04 - br], fa: [-0.18, -0.18] };
}
