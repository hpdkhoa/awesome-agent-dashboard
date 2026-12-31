// The report flight (the owner's go, 2026-12-31: "done then push"). The owner, 2026-12-31: "when the report action called from
// leader in report hall, I want the screen to move back (zoom out to the town view) then aircraft fly toward the buildings
// and circle or landing to see the progress as check the status, if a building is having UI/UX error marked by the UI/UX
// Hall, the mothership will fly toward that building and drop pods to them." / "This is an animation script to see the
// progress of the report status, then after all done, everything fly back to the mothership and show the report in report
// hall with a report view show up."
// His picks (question bfdc4aa79fd34647af56): jet look "D" (jetB circles a house with a run at work, jetC a house that waits
// for him), length "A" (the flight plays until the report run ends: the jets keep their work loop, the return starts when the
// report card arrives), circle or land "B" with his note "circle at first for 3 seconds then begin landing", pods "B" (only in
// the flight: they go back up with everything else). Each pick is a knob (sessionStorage), so another answer only flips it:
//   aad.office.rf.jets  D | A | B | C      (D: B at work, C waits, A idle; A/B/C: every house that look)
//   aad.office.rf.idle  A | none           (the jet of a house with no run and nothing waiting; my reading of "the buildings")
//   aad.office.rf.circle seconds (3)       circle time before the landing
//   aad.office.rf.land  1 | 0              (0: the jets keep circling, no landing)
//   aad.office.rf.pods  B | A              (A: the pods stay by the house until its fails clear)
//   aad.office.rf.pod   A | B | C          (the pod look)
//   aad.office.rf.npod  pods per failed house (3)
//   aad.office.rf.len   seconds: the return starts by itself after N s (checks; 0 = wait for the report card)
//   aad.office.rf.jetk, rf.podk  the display scale over the craft's own scale (1 m = 0.262857 town units)
// The craft are builder 2's models (cc/dashboard/units, export_craft.py), split one file per craft into town3d/craft/.
type V3 = [number, number, number];
type Part = { pivot: number[]; axis: number[]; open_deg: number };
type Noz = { pos: number[]; dir: number[]; r: number; kind: string };
type Veh = { parts: Record<string, Part>; nozzles: Noz[]; lights: { pos: number[]; rgb: number[] }[]; lo: number[]; hi: number[] };
type CraftFile = { vbytes: number; meshes: { name: string; v0: number; nv: number; i0: number; ni: number }[]; veh: Veh };
export type RfHouse = { id: string; x: number; y: number; top: number; r: number; work: boolean; waits: boolean; fail: boolean };
export type RfCam = { tx: number; ty: number; tz: number; yaw: number; pitch: number; dist: number };
export type RfShip = { x: number; y: number; z: number; yaw: number; k: number };
type Eng = { add_mesh: (v: Uint8Array, i: Uint32Array) => number; add_mesh_fx?: (v: Uint8Array, i: Uint32Array) => number };
type Put = (m: number | undefined, M: number[], glow?: number, ph?: number, tr?: number, tg?: number, tb?: number) => void;

const sm = (v: number) => { const c = Math.max(0, Math.min(1, v)); return c * c * (3 - 2 * c); };
const fr = (v: number) => v - Math.floor(v);
const nrm = (a: number[]): V3 => { const l = Math.hypot(a[0], a[1], a[2]) || 1; return [a[0] / l, a[1] / l, a[2] / l]; };
const crs = (a: number[], b: number[]): V3 => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
const mm = (a: number[], b: number[]) => { const o = new Array<number>(16); for (let c = 0; c < 4; c++) for (let r = 0; r < 4; r++) o[c * 4 + r] = a[r] * b[c * 4] + a[4 + r] * b[c * 4 + 1] + a[8 + r] * b[c * 4 + 2] + a[12 + r] * b[c * 4 + 3]; return o; };
const T = (x: number, y: number, z: number) => [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, x, y, z, 1];
const S = (x: number, y: number, z: number) => [x, 0, 0, 0, 0, y, 0, 0, 0, 0, z, 0, 0, 0, 0, 1];
const Rz = (a: number) => { const c = Math.cos(a), s = Math.sin(a); return [c, s, 0, 0, -s, c, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]; };
/** a turn of a radians about a unit axis (Rodrigues), column major */
const Ra = (ax: number[], a: number) => { const [x, y, z] = nrm(ax), c = Math.cos(a), s = Math.sin(a), t = 1 - c;
  return [t * x * x + c, t * x * y + s * z, t * x * z - s * y, 0, t * x * y - s * z, t * y * y + c, t * y * z + s * x, 0, t * x * z + s * y, t * y * z - s * x, t * z * z + c, 0, 0, 0, 0, 1]; };
/** a frame: x along F, z near U, at P, scale k */
const basis = (F: number[], U: number[], P: number[], k = 1) => { const x = nrm(F), y = nrm(crs(U, x)), z = crs(x, y);
  return [x[0] * k, x[1] * k, x[2] * k, 0, y[0] * k, y[1] * k, y[2] * k, 0, z[0] * k, z[1] * k, z[2] * k, 0, P[0], P[1], P[2], 1]; };
const pt = (M: number[], p: number[]): V3 => [M[0] * p[0] + M[4] * p[1] + M[8] * p[2] + M[12], M[1] * p[0] + M[5] * p[1] + M[9] * p[2] + M[13], M[2] * p[0] + M[6] * p[1] + M[10] * p[2] + M[14]];
const dirOf = (M: number[], d: number[]): V3 => nrm([M[0] * d[0] + M[4] * d[1] + M[8] * d[2], M[1] * d[0] + M[5] * d[1] + M[9] * d[2], M[2] * d[0] + M[6] * d[1] + M[10] * d[2]]);
const bez = (a: number[], b: number[], c: number[], d: number[], u: number): V3 => { const v = 1 - u; return [0, 1, 2].map((j) => v * v * v * a[j] + 3 * v * v * u * b[j] + 3 * v * u * u * c[j] + u * u * u * d[j]) as V3; };
const bezD = (a: number[], b: number[], c: number[], d: number[], u: number): V3 => { const v = 1 - u; return [0, 1, 2].map((j) => 3 * v * v * (b[j] - a[j]) + 6 * v * u * (c[j] - b[j]) + 3 * u * u * (d[j] - c[j])) as V3; };
const blen = (a: number[], b: number[], c: number[], d: number[]) => { let L = 0, p = a; for (let k = 1; k <= 16; k++) { const q = bez(a, b, c, d, k / 16); L += Math.hypot(q[0] - p[0], q[1] - p[1], q[2] - p[2]); p = q; } return L; };

// ---- meshes made here, in the engine's vertex layout (pos f32 x3, normal snorm8 x4, colour unorm8 x4, params unorm8 x4) ----
function raw(vs: number[][], idx: number[], rough: number, flag: number, both = false) {
  const v = new ArrayBuffer(vs.length * 24), dv = new DataView(v);
  vs.forEach((q, k) => { const o = k * 24; for (let j = 0; j < 3; j++) dv.setFloat32(o + j * 4, q[j], true);
    [q[3], q[4], q[5], 0].forEach((c, j) => dv.setInt8(o + 12 + j, Math.round(c * 127)));
    [q[6], q[7], q[8]].forEach((c, j) => dv.setUint8(o + 16 + j, Math.round(Math.max(0, Math.min(1, c)) * 255))); dv.setUint8(o + 19, Math.round(Math.min(8, q[9]) / 8 * 255));
    [Math.round(rough * 255), 0, flag * 60, 0].forEach((c, j) => dv.setUint8(o + 20 + j, c)); });
  if (both) { const n = idx.length; for (let k = 0; k < n; k += 3) idx.push(idx[k], idx[k + 2], idx[k + 1]); }
  return { v: new Uint8Array(v), i: new Uint32Array(idx) };
}
/** see-through light for the engine's fx pass: params.x face-on share, params.y glow share (units/page/mesh.js) */
function fxRaw(vs: number[][], idx: number[], face: number, glow: number) { const m = raw(vs, idx, 0, 0, true), dv = new DataView(m.v.buffer);
  for (let k = 0; k < vs.length; k++) { dv.setUint8(k * 24 + 20, Math.round(face * 255)); dv.setUint8(k * 24 + 21, Math.round(glow * 255)); dv.setUint8(k * 24 + 22, 0); }
  return m; }
/** a flame along -x, unit ring at 0, tip at -1, unlit, colour c0 at the bell to c1 at the tip (town3d.ts flameMesh) */
function flame(c0: number[], c1: number[], e0: number, e1: number) { const vs: number[][] = [], idx: number[] = [], n = 20, rings: [number, number, number][] = [[0, 0.86, 0], [-0.22, 1, 0.25], [-0.6, 0.5, 0.65]];
  const mix = (k: number) => [c0[0] + (c1[0] - c0[0]) * k, c0[1] + (c1[1] - c0[1]) * k, c0[2] + (c1[2] - c0[2]) * k, e0 + (e1 - e0) * k];
  for (const [x, r, k] of rings) for (let i = 0; i < n; i++) { const a = i * 2 * Math.PI / n; vs.push([x, r * Math.cos(a), r * Math.sin(a), 0, Math.cos(a), Math.sin(a), ...mix(k)]); }
  vs.push([-1, 0, 0, -1, 0, 0, ...mix(1)], [0, 0, 0, 1, 0, 0, ...mix(0)]); const tip = 3 * n, cap = 3 * n + 1;
  for (let q = 0; q < 2; q++) for (let i = 0; i < n; i++) { const a = q * n + i, b2 = q * n + (i + 1) % n; idx.push(a, b2, b2 + n, a, b2 + n, a + n); }
  for (let i = 0; i < n; i++) idx.push(2 * n + i, 2 * n + (i + 1) % n, tip, (i + 1) % n, i, cap);
  return raw(vs, idx, 0.5, 3, true); }
function ball(rgb: number[], emit: number, flag: number, R = 8, Sg = 14) { const vs: number[][] = [], idx: number[] = [];
  for (let r = 0; r <= R; r++) { const el = (r / R - 0.5) * Math.PI; for (let q = 0; q < Sg; q++) { const a = q * 2 * Math.PI / Sg, x = Math.cos(el) * Math.cos(a), y = Math.cos(el) * Math.sin(a), z = Math.sin(el); vs.push([x, y, z, x, y, z, ...rgb, emit]); } }
  for (let r = 0; r < R; r++) for (let q = 0; q < Sg; q++) { const a = r * Sg + q, b2 = r * Sg + (q + 1) % Sg, c = a + Sg, d = b2 + Sg; idx.push(a, b2, d, a, d, c); }
  return raw(vs, idx, 0.95, flag); }
/** a billow: five lumpy balls in one mesh (dust and smoke read as a cauliflower, not a stone); units/page/mesh.js */
function billow(rgb: number[]) { const vs: number[][] = [], idx: number[] = [], R = 7, Sg = 12;
  for (const [cx, cy, cz, r] of [[0, 0, 0.1, 0.62], [0.42, 0.1, -0.05, 0.48], [-0.38, 0.22, -0.08, 0.46], [0.05, -0.42, -0.06, 0.45], [-0.1, 0.05, 0.48, 0.42]]) {
    const b = vs.length; for (let i = 0; i <= R; i++) { const el = (i / R - 0.5) * Math.PI; for (let q = 0; q < Sg; q++) { const a = q * 2 * Math.PI / Sg, k = 1 + 0.12 * Math.sin(a * 4 + el * 3 + cx * 9) + 0.08 * Math.sin(a * 7 - el * 5);
      const x = Math.cos(el) * Math.cos(a), y = Math.cos(el) * Math.sin(a), z = Math.sin(el); vs.push([cx + x * r * k, cy + y * r * k, cz + z * r * k, x, y, z, ...rgb, 0]); } }
    for (let i = 0; i < R; i++) for (let q = 0; q < Sg; q++) { const a = b + i * Sg + q, b2 = b + i * Sg + (q + 1) % Sg; idx.push(a, b2, b2 + Sg, a, b2 + Sg, a + Sg); } }
  return raw(vs, idx, 1, 0); }
/** a see-through glow cone along -x (the pod's fire trail, a nozzle's heat): unit long, radius r0 -> r1 */
function glowCone(rgb: number[], r0: number, r1: number, face: number) { const vs: number[][] = [], idx: number[] = [], n = 20, L = 8;
  for (let l = 0; l <= L; l++) { const u = l / L, r = r0 + (r1 - r0) * u, e = 8 * Math.pow(1 - u, 1.6);
    for (let i = 0; i < n; i++) { const a = i * 2 * Math.PI / n; vs.push([-u, r * Math.cos(a), r * Math.sin(a), 0, Math.cos(a), Math.sin(a), ...rgb, e]); } }
  for (let l = 0; l < L; l++) for (let i = 0; i < n; i++) { const a = l * n + i, b = l * n + (i + 1) % n; idx.push(a, b, b + n, a, b + n, a + n); }
  return fxRaw(vs, idx, face, 0.8); }

const knobS = (k: string, d: string) => { try { return sessionStorage.getItem("aad.office.rf." + k) || d; } catch { return d; } };
const knobN = (k: string, d: number) => { const v = Number(knobS(k, "")); return knobS(k, "") !== "" && Number.isFinite(v) ? v : d; };

/** the report flight: load the craft on start, then each frame draw it, steer the ship and give the camera */
export function makeReportFlight(eng: Eng, base: string) {
  const ids: Record<string, number> = {}, vehs: Record<string, Veh> = {}, files: Record<string, Promise<void>> = {};
  const load = (n: string) => files[n] ??= Promise.all([fetch(base + "craft/" + n + ".json").then((r) => r.json() as Promise<CraftFile>), fetch(base + "craft/" + n + ".bin").then((r) => r.arrayBuffer())])
    .then(([j, b]) => { for (const m of j.meshes) ids[m.name] = eng.add_mesh(new Uint8Array(b, m.v0, m.nv * 24), new Uint32Array(b, j.vbytes + m.i0, m.ni)); vehs[n] = j.veh; })
    .catch(() => { delete files[n]; });
  let made = false;
  const fx: Record<string, number | undefined> = {};
  const makeFx = () => { if (made) return; made = true; const add = (m: { v: Uint8Array; i: Uint32Array }) => eng.add_mesh(m.v, m.i), addFx = (m: { v: Uint8Array; i: Uint32Array }) => (eng.add_mesh_fx ? eng.add_mesh_fx(m.v, m.i) : undefined);
    fx.bOut = add(flame([0.3, 0.6, 1], [0.05, 0.12, 0.55], 2.2, 0.2)); fx.bMid = add(flame([0.7, 0.88, 1], [0.15, 0.4, 1], 5, 1)); fx.bIn = add(flame([1, 1, 1], [0.7, 0.9, 1], 8, 5));
    fx.fOut = add(flame([1, 0.55, 0.2], [0.6, 0.12, 0.02], 2.6, 0.2)); fx.fMid = add(flame([1, 0.85, 0.5], [1, 0.4, 0.08], 5, 1)); fx.fIn = add(flame([1, 1, 0.95], [1, 0.85, 0.6], 8, 5));
    fx.smoke = add(ball([0.86, 0.85, 0.83], 0, 0)); fx.dust = add(billow([0.72, 0.66, 0.56])); fx.ember = add(ball([1, 0.55, 0.2], 6, 3));
    fx.lampR = add(ball([1, 0.2, 0.15], 8, 3, 5, 8)); fx.lampG = add(ball([0.2, 1, 0.4], 8, 3, 5, 8)); fx.lampW = add(ball([1, 1, 1], 8, 3, 5, 8));
    fx.plasma = addFx(glowCone([1, 0.5, 0.2], 1, 1.35, 0.1)); fx.heat = addFx(glowCone([1, 0.62, 0.3], 1, 1.8, 0.08)); };

  // ---- the plan of one flight ----
  type Jet = { h: RfHouse; veh: string; i: number; tL: number; P0: V3; c0: V3; c1: V3; E: V3; Lout: number; a0: number; rc: number; hz: number; w: number; tC: number; tLand: number; tDown: number; S: V3; F: V3; tR: number; up: V3; Lret: number; dock: boolean; hidden: boolean };
  type Pod = { h: RfHouse; i: number; veh: string; tD: number; from: V3; to: V3; spin: number; tR: number; lift: V3; done: boolean };
  type Run = { t0: number; out: number; cam0: RfCam; yaw0: number; houses: RfHouse[]; jets: Jet[]; pods: Pod[]; ship0: RfShip; ship: { x: number; y: number; yaw: number; v: number; roll: number }; targets: RfHouse[]; tgt: number; arrived: number;
    ret: number; fast: number; end: number; podFocus: RfHouse | null; podFocusUntil: number; cam: RfCam; over: RfCam; loaded: boolean; tour: number; wk: number };
  let run: Run | null = null, stay: Pod[] = [], onEnd: (() => void) | null = null;
  const K = { jets: knobS("jets", "D"), idle: knobS("idle", "A"), circle: knobN("circle", 3), land: knobN("land", 1), pods: knobS("pods", "B"), pod: knobS("pod", "A"), npod: Math.max(1, Math.round(knobN("npod", 3))), len: knobN("len", 0), jk: knobN("jetk", 0.5), pk: knobN("podk", 0.8) };
  const pick = (h: RfHouse) => { const j = K.jets.toUpperCase(); if (j === "A" || j === "B" || j === "C") return "jet" + j; return h.waits ? "jetC" : h.work ? "jetB" : K.idle === "none" ? "" : "jet" + K.idle; };
  const V_JET = 9, V_BACK = 14, V_SHIP = 12, BAY: V3 = [-2, 0, -1.8];   // jet speed, ship speed (units / s), the belly bay in ship space (no hangar door in the ship model: the bay is inside the hull's belly)
  const shipM = (s: { x: number; y: number; yaw: number; roll?: number }, z: number, k: number) => { const c = Math.cos(s.yaw), sn = Math.sin(s.yaw), r = s.roll ?? 0, cr = Math.cos(r), sr = Math.sin(r);
    return [c * k, sn * k, 0, 0, -sn * cr * k, c * cr * k, sr * k, 0, sn * sr * k, -c * sr * k, cr * k, 0, s.x, s.y, z, 1]; };
  let shipZ = 18.5;
  const bayAt = (r: Run, off = 0): V3 => pt(shipM(r.ship, shipZ, r.ship0.k), [BAY[0] + off, BAY[1], BAY[2]]);

  /** start: the houses (each with its state), the ship now, the camera now, the overview camera, the time (s) */
  const start = (houses: RfHouse[], ship: RfShip, cam: RfCam, over: RfCam, t: number, wk = 1) => {
    K.len = knobN("len", 0);   // read again on each start: the Office demo sets its own length (officeDemo.ts)
    makeFx(); shipZ = ship.z; stay = [];
    const plan = houses.map((h) => ({ h, veh: pick(h) })).filter((q) => q.veh);
    for (const v of new Set([...plan.map((q) => q.veh), "pod" + K.pod])) void load(v);
    const r: Run = { t0: t, out: 3.6, cam0: { ...cam }, yaw0: ship.yaw, houses, jets: [], pods: [], ship0: { ...ship }, ship: { x: ship.x, y: ship.y, yaw: ship.yaw, v: 0, roll: 0 }, targets: houses.filter((h) => h.fail),
      tgt: 0, arrived: -1, ret: -1, fast: 1, end: -1, podFocus: null, podFocusUntil: 0, cam: { ...cam }, over, loaded: false, tour: -1, wk };
    plan.forEach((q, i) => { const h = q.h, tL = 2.4 + i * 0.4, rc = Math.max(2.6, h.r + 1.7), hz = h.top + 2.2 + (i % 3) * 0.6;
      const P0 = bayAt(r), a0 = Math.atan2(P0[1] - h.y, P0[0] - h.x), E: V3 = [h.x + rc * Math.cos(a0), h.y + rc * Math.sin(a0), hz], tg: V3 = [-Math.sin(a0), Math.cos(a0), 0];
      const fw: V3 = [Math.cos(ship.yaw), Math.sin(ship.yaw), 0], c0: V3 = [P0[0] + fw[0] * 3, P0[1] + fw[1] * 3, P0[2] - 3], c1: V3 = [E[0] - tg[0] * 6, E[1] - tg[1] * 6, E[2] + 1];
      const Lout = blen(P0, c0, c1, E), w = V_JET * 0.75 / rc, tC = tL + Lout / V_JET, tLand = tC + K.circle;
      const ac = a0 + w * K.circle, S: V3 = [h.x, h.y, h.top];
      r.jets.push({ h, veh: q.veh, i, tL, P0, c0, c1, E, Lout, a0, rc, hz, w, tC, tLand, tDown: tLand + 2.8, S, F: [-Math.sin(ac), Math.cos(ac), 0], tR: -1, up: [0, 0, 0], Lret: 1, dock: false, hidden: false }); });
    run = r;
  };
  /** the report card came (or Skip): everything flies back; fast = 2 for Skip */
  const ret = (fast = false) => { if (!run || run.ret >= 0) return; run.fast = fast ? 2 : 1; run.ret = -2; };   // the next frame sets its time
  const ease = (from: number, to: number, a: number) => from + (to - from) * a;
  const angTo = (from: number, to: number) => from + Math.atan2(Math.sin(to - from), Math.cos(to - from));

  /** each frame: draws the craft and their fire, steers the ship; t in seconds (the page clock), dt seconds */
  const frame = (t: number, dt: number, put: Put, night: boolean, eye: number[]) => {
    const PO = (n: string) => fx[n];
    // pods that stay by a failed house after the flight (pods "A")
    for (const p of stay) drawPod(p, 1e9, t, put, night, true);
    const r = run; if (!r) return;
    const lt = (t - r.t0);
    if (!r.loaded) r.loaded = r.jets.every((j) => vehs[j.veh]) && !!vehs["pod" + K.pod];
    if (r.ret === -2) { r.ret = lt; }
    if (K.len > 0 && r.ret < 0 && lt > K.len) r.ret = lt;
    const f = r.fast;
    // ---- the ship: over each failed house in turn, pods dropped, back to its place ----
    const s = r.ship, retT = r.ret >= 0 ? r.ret : Infinity;
    let goal: number[] | null = null;
    if (lt > 2.6 && r.tgt < r.targets.length && lt < retT) { const h = r.targets[r.tgt]; goal = [h.x, h.y];
      const d = Math.hypot(h.x - s.x, h.y - s.y);
      if (d < 1.2 && s.v < 1.2) { if (r.arrived < 0) { r.arrived = lt; for (let k = 0; k < K.npod; k++) { const a = Math.atan2(eye[1] - h.y, eye[0] - h.x) + [Math.PI / 2, -Math.PI / 2, Math.PI, 2.3, -2.3][k % 5], rr = h.r + 1.25;   // at the house's sides and back, never between it and the camera
          const from = bayAt(r, (k - 1) * 1.2); r.pods.push({ h, i: r.pods.length, veh: "pod" + K.pod, tD: lt + 0.2 + k * 0.45, from, to: [h.x + rr * Math.cos(a), h.y + rr * Math.sin(a), 0], spin: k * 1.3, tR: -1, lift: [0, 0, 0], done: false }); }
          r.podFocus = h; r.podFocusUntil = lt + 0.2 + K.npod * 0.45 + 4.2; } }
      if (r.arrived >= 0 && lt - r.arrived > 1.4 + K.npod * 0.45) { r.tgt++; r.arrived = -1; } }
    else if (lt > 2.6) goal = [r.ship0.x, r.ship0.y];
    if (goal) { const dx = goal[0] - s.x, dy = goal[1] - s.y, d = Math.hypot(dx, dy);
      const home = goal[0] === r.ship0.x && goal[1] === r.ship0.y;
      const want = d > 0.6 ? Math.atan2(dy, dx) : home ? r.yaw0 : s.yaw, err = Math.atan2(Math.sin(want - s.yaw), Math.cos(want - s.yaw)), turn = Math.max(-0.5, Math.min(0.5, err * (d < 0.6 ? 2.2 : 0.9))) * f;
      s.yaw += turn * dt; s.roll = ease(s.roll, -turn * 0.3, 1 - Math.exp(-dt * 2));
      const vWant = d < 0.6 ? 0 : Math.min(V_SHIP * f, Math.sqrt(2 * 1.4 * d)) * Math.max(0.1, Math.cos(err));
      s.v = ease(s.v, vWant, 1 - Math.exp(-dt * 1.2)); s.x += Math.cos(s.yaw) * s.v * dt; s.y += Math.sin(s.yaw) * s.v * dt;
      if (home && d < 0.6) { s.x = ease(s.x, goal[0], 1 - Math.exp(-dt * 3)); s.y = ease(s.y, goal[1], 1 - Math.exp(-dt * 3)); } }
    // ---- the jets ----
    const JK = K.jk;
    let docked = 0, landed = 0, out = 0;
    for (const j of r.jets) { const V = vehs[j.veh]; if (!V) { if (r.ret >= 0) docked++; continue; }
      if (r.ret >= 0 && j.tR < 0) { j.tR = r.ret + (j.i % 6) * 0.22; }
      const dock = bayAt(r);
      let P: V3, F: V3, U: V3 = [0, 0, 1], gear = 1, canopy = 0, thrust = 0, lift = 0, show = true;
      if (lt < j.tL) { show = false; P = j.P0; F = [1, 0, 0]; }
      else if (j.tR >= 0 && lt >= j.tR) {   // back to the ship: off the roof (or out of the circle), then to the bay
        const u0 = (lt - j.tR) * f;
        if (!j.up[2] && !j.up[0]) { const at = place(j, j.tR); j.up = at.P; j.F = at.F; const up2: V3 = [at.P[0], at.P[1], at.P[2] + 2.2]; j.Lret = blen(up2, [up2[0] + j.F[0] * 3, up2[1] + j.F[1] * 3, up2[2] + 0.5], [dock[0], dock[1], dock[2] - 4], dock); }
        const onRoof = j.up[2] <= j.h.top + 0.05, tUp = onRoof ? 1.4 : 0;
        if (u0 < tUp) { const k = sm(u0 / tUp); P = [j.up[0], j.up[1], j.up[2] + 2.2 * k]; F = j.F; gear = k; canopy = 1 - sm(u0 / 0.5); lift = 1; thrust = 0.2; }
        else { const up2: V3 = [j.up[0], j.up[1], j.up[2] + (onRoof ? 2.2 : 0)], c1: V3 = [up2[0] + j.F[0] * 3, up2[1] + j.F[1] * 3, up2[2] + 0.5], c2: V3 = [dock[0], dock[1], dock[2] - 4];
          const u = Math.min(1, (u0 - tUp) * V_BACK / j.Lret); P = bez(up2, c1, c2, dock, u); F = bezD(up2, c1, c2, dock, Math.min(0.98, u)); thrust = 0.8;
          if (u >= 1) { show = false; j.dock = true; } } }
      else { const a = place(j, lt); P = a.P; F = a.F; U = a.U; gear = a.gear; canopy = a.canopy; thrust = a.thrust; lift = a.lift; }
      if (j.dock) docked++; else if (show && lt >= j.tDown && r.ret < 0 && K.land) landed++; else if (show) out++;
      if (!show) continue;
      const Fh = Math.hypot(F[0], F[1]) > 0.05 ? nrm([F[0], F[1], F[2] * 0.4]) : nrm([j.F[0], j.F[1], 0]);
      const M = basis(Fh, U, P, JK); drawVeh(j.veh, V, M, { gear, canopy, flap: 0, turret: 0.6 * Math.sin(t * 0.5), gun: 0 }, put);
      jetFire(V, M, thrust, lift, JK, t, j.i, put, night); }
    // ---- the pods ----
    for (const p of r.pods) drawPod(p, lt, t, put, night, false);
    const podsUp = r.pods.every((p) => p.done);
    // the end: every jet in the bay, every pod back in the ship (or left by its house), the ship at its place
    if (r.ret >= 0 && r.end < 0 && docked >= r.jets.length && (podsUp || K.pods === "A") && Math.hypot(s.x - r.ship0.x, s.y - r.ship0.y) < 0.7 && Math.abs(Math.atan2(Math.sin(s.yaw - r.yaw0), Math.cos(s.yaw - r.yaw0))) < 0.05) {
      r.end = lt; s.yaw = r.yaw0; s.roll = 0;
      if (K.pods === "A") stay = r.pods.map((p) => ({ ...p, tR: -1 }));
      const cb = onEnd; run = null; cb?.(); return; }
    // ---- the camera: out of the hall to the overview, near a house while its pods land, a slow drift while it waits ----
    const want: RfCam = { ...r.over, yaw: r.over.yaw + 0.025 * Math.max(0, lt - r.out) };
    const allDown = K.land && r.jets.length > 0 && landed >= r.jets.length && r.tgt >= r.targets.length;
    if (r.podFocus && lt < r.podFocusUntil && r.ret < 0) Object.assign(want, { tx: r.podFocus.x, ty: r.podFocus.y, tz: 1.2, pitch: 0.5, dist: 26 });
    else if (allDown && r.ret < 0) { if (r.tour < 0) r.tour = lt;   // the houses clear of the parked ship (its half length 38 units)
      const far = r.jets.filter((j) => Math.hypot(j.h.x - s.x, j.h.y - s.y) > 40 * r.ship0.k), list = far.length ? far : r.jets, q = list[Math.floor((lt - r.tour) / 5) % list.length].h;
      Object.assign(want, { tx: q.x, ty: q.y, tz: q.top * 0.6, pitch: 0.5, dist: (12 + q.top * 1.6) * Math.pow(r.wk, 0.6) }); }   // an upright screen (a phone) backs off, as the town's own views do
    if (lt < r.out) { const k = sm(lt / r.out), c0 = r.cam0; r.cam = { tx: ease(c0.tx, want.tx, k), ty: ease(c0.ty, want.ty, k), tz: ease(c0.tz, want.tz, k), yaw: ease(c0.yaw, angTo(c0.yaw, want.yaw), k), pitch: ease(c0.pitch, want.pitch, k), dist: c0.dist * Math.pow(want.dist / c0.dist, k) }; }
    else { const a = 1 - Math.exp(-dt / 1.3), c = r.cam; c.tx = ease(c.tx, want.tx, a); c.ty = ease(c.ty, want.ty, a); c.tz = ease(c.tz, want.tz, a); c.yaw = ease(c.yaw, angTo(c.yaw, want.yaw), a); c.pitch = ease(c.pitch, want.pitch, a); c.dist *= Math.pow(want.dist / c.dist, a); }
    NOW = { phase: lt < r.out ? "out" : r.ret >= 0 ? "back" : r.tgt < r.targets.length ? (r.arrived >= 0 ? "pods" : lt > 2.6 && r.targets.length ? "ship" : "jets") : landed >= r.jets.length || !K.land ? "wait" : "jets",
      t: +lt.toFixed(2), jets: r.jets.length, out, landed, docked, pods: r.pods.length, podsDown: r.pods.filter((p) => lt > p.tD + 2.3 && p.tR < 0).length, fails: r.targets.length, loaded: r.loaded, ret: r.ret };
  };
  let NOW: Record<string, unknown> = { phase: "off" };
  /** a jet's place before its return: out of the bay, the circle, the landing, on the roof */
  function place(j: Jet, lt: number) { let P: V3, F: V3, U: V3 = [0, 0, 1], gear = 1, canopy = 0, thrust = 0.75, lift = 0;
    if (lt < j.tC) { const u = Math.min(1, (lt - j.tL) * V_JET / j.Lout), e = sm(u * 1.0); P = bez(j.P0, j.c0, j.c1, j.E, u); F = bezD(j.P0, j.c0, j.c1, j.E, Math.max(0.02, u)); void e; }
    else if (lt < j.tLand || !K.land) { const a = j.a0 + j.w * (lt - j.tC); P = [j.h.x + j.rc * Math.cos(a), j.h.y + j.rc * Math.sin(a), j.hz]; F = [-Math.sin(a), Math.cos(a), 0];
      const bank = 0.38; U = nrm([Math.cos(a) * -Math.sin(bank), Math.sin(a) * -Math.sin(bank), Math.cos(bank)]); thrust = 0.55; }
    else if (lt < j.tDown) { const ac = j.a0 + j.w * K.circle, E: V3 = [j.h.x + j.rc * Math.cos(ac), j.h.y + j.rc * Math.sin(ac), j.hz], tg: V3 = [-Math.sin(ac), Math.cos(ac), 0];
      const u = sm((lt - j.tLand) / (j.tDown - j.tLand)), c1: V3 = [E[0] + tg[0] * 2.4, E[1] + tg[1] * 2.4, E[2]], c2: V3 = [j.S[0], j.S[1], j.S[2] + 2.6];
      P = bez(E, c1, c2, j.S, u); F = tg; gear = 1 - sm((lt - j.tLand) / 1.6); thrust = 0.35 * (1 - u); lift = 0.5 + 0.5 * u; }
    else { const w = lt - j.tDown; P = [j.S[0], j.S[1], j.S[2]]; F = j.F; gear = 0; lift = 0; thrust = 0; canopy = sm((w - 0.6) / 1.4); }
    return { P, F, U, gear, canopy, thrust, lift }; }
  function drawVeh(name: string, V: Veh, M: number[], a: Record<string, number>, put: Put) {
    for (const p in V.parts) { const P = V.parts[p], id = ids[`c:${name}:${p}`]; if (id === undefined) continue; const pv = P.pivot ?? [0, 0, 0];
      const g = /^gear/.test(p) ? a.gear : /^canopy/.test(p) ? a.canopy : /^door/.test(p) ? a.door : /^clamp/.test(p) ? a.clamp : /^claw/.test(p) ? a.claw : /^fin/.test(p) ? a.fin : /^turret/.test(p) ? a.turret : /^gun/.test(p) ? a.gun : 0;
      put(id, g && P.axis && P.open_deg ? mm(M, mm(T(pv[0], pv[1], pv[2]), Ra(P.axis, (g || 0) * P.open_deg * Math.PI / 180))) : mm(M, T(pv[0], pv[1], pv[2]))); } }
  const nozF = (M: number[], pos: number[], dir: number[]) => { const w = pt(M, pos), d = dirOf(M, dir), x: V3 = [-d[0], -d[1], -d[2]], up = Math.abs(x[2]) > 0.9 ? [1, 0, 0] : [0, 0, 1]; return basis(x, up, w); };
  function fire(N: number[], len: number, rad: number, t: number, i: number, blue: boolean, put: Put) { if (len <= 0.001) return;
    const o = blue ? [fx.bOut, fx.bMid, fx.bIn] : [fx.fOut, fx.fMid, fx.fIn], wob = 1 + 0.08 * Math.sin(t * 37 + i * 1.3) + 0.05 * Math.sin(t * 23 + i);
    put(o[0], mm(N, S(len, rad * 0.8 * wob, rad * 0.8 * wob))); put(o[1], mm(N, S(len * 0.58, rad * 0.52, rad * 0.52))); put(o[2], mm(N, S(len * 0.26, rad * 0.3, rad * 0.3))); }
  function jetFire(V: Veh, M: number[], thrust: number, lift: number, k: number, t: number, i: number, put: Put, night: boolean) {
    V.nozzles.forEach((n, q) => { const p = n.kind === "lift" ? lift : thrust; if (p <= 0.02) return; const r0 = n.r * k; fire(nozF(M, n.pos, n.dir), r0 * (5 + 5 * p) * (0.92 + 0.08 * Math.sin(t * 9 + q + i)), r0 * 0.95, t, q + i, true, put); });
    V.lights.forEach((L, q) => { const blink = q >= 2 ? (fr(t * 1.1 + q * 0.3 + i * 0.17) < 0.1 ? 1 : 0) : 1; if (!blink) return; const w = pt(M, L.pos), s = 0.05 * (night ? 1.4 : 1);
      put(L.rgb[0] > 0.8 && L.rgb[1] > 0.8 ? fx.lampW : L.rgb[1] > L.rgb[0] ? fx.lampG : fx.lampR, mm(T(w[0], w[1], w[2]), S(s, s, s))); }); }
  /** a pod: dropped from the bay (fire trail, smoke), the retro burn, the touch down (dust ring), the doors; on the return
   *  the doors close and it burns back up into the ship */
  function drawPod(p: Pod, lt: number, t: number, put: Put, night: boolean, still: boolean) {
    const V = vehs[p.veh]; if (!V) return; const PK = K.pk, H = (V.hi[2] - V.lo[2]) * PK, R = Math.max(V.hi[0] - V.lo[0], V.hi[1] - V.lo[1]) / 2 * PK;
    const u = still ? 99 : lt - p.tD; if (u < 0) return;
    const TF = 1.7, TI = 2.5;   // falling until TF, the retro burn to TI (touch down)
    let x: number, y: number, z: number, spin = p.spin, fall = false, retro = false, lift = 0;
    const a: Record<string, number> = { door: 0, clamp: 0, claw: 0, fin: 1 };
    if (u < TF) { const k = Math.pow(u / TF, 1.5); x = ease(p.from[0], p.to[0], sm(u / TI)); y = ease(p.from[1], p.to[1], sm(u / TI)); z = ease(p.from[2] - H, 2.2, k); fall = true; spin += u * 0.6; }
    else if (u < TI) { const k = (u - TF) / (TI - TF); x = ease(p.from[0], p.to[0], sm(u / TI)); y = ease(p.from[1], p.to[1], sm(u / TI)); z = 2.2 * Math.pow(1 - k, 1.7); retro = true; spin += TF * 0.6; a.claw = sm((u - TF) / (TI - TF)); }
    else { x = p.to[0]; y = p.to[1]; z = 0; spin += TF * 0.6; a.claw = 1; a.clamp = sm((u - TI - 0.3) / 1); a.door = sm((u - TI - 0.9) / 1.6); }
    const shake = u > TI && u < TI + 1 ? 0.04 * Math.exp(-(u - TI) * 5) * Math.sin((u - TI) * 60) : 0;
    // the return: doors shut, then up on its burn and into the bay
    if (p.tR >= 0 || (run && run.ret >= 0 && !still)) { if (p.tR < 0 && run) p.tR = Math.max(run.ret + 0.3 * (p.i % 4), p.tD + TI + 0.5); const w = (lt - p.tR) * (run?.fast ?? 1);
      if (w > 0) { a.door = Math.min(a.door, 1 - sm(w / 0.7)); a.clamp = Math.min(a.clamp, 1 - sm(w / 0.7)); a.claw = 1 - sm((w - 0.7) / 0.4);
        if (w > 0.8) { if (!p.lift[0] && !p.lift[1]) p.lift = [x, y, 0]; const v = w - 0.8, dock = run ? bayAt(run) : p.from, up: V3 = [p.lift[0], p.lift[1], 3], L = Math.hypot(dock[0] - up[0], dock[1] - up[1], dock[2] - up[2]) + 3;
          if (v < 0.9) { z = 3 * sm(v / 0.9); x = p.lift[0]; y = p.lift[1]; } else { const q = Math.min(1, (v - 0.9) * 7 / L); const P = bez(up, [up[0], up[1], up[2] + 3], [dock[0], dock[1], dock[2] - 3], dock, q); [x, y, z] = P; if (q >= 1) { p.done = true; return; } }
          lift = 1; } } }
    const M = mm(T(x, y, z + shake), mm(Rz(spin), S(PK, PK, PK))); drawVeh(p.veh, V, M, a, put);
    if (fall) { const top = pt(M, [0, 0, V.hi[2] * 0.97]), base = pt(M, [0, 0, V.lo[2]]), N = basis([0, 0, -1], [1, 0, 0], top), heat = 0.6 + 0.4 * Math.min(1, u / 0.8);
      fire(N, H * 1.8 * heat, R * 0.95, t, p.i, false, put);
      const fl = 0.92 + 0.08 * Math.sin(t * 41); put(fx.ember, mm(T(base[0], base[1], base[2] - R * 0.12), S(R * 1.08 * fl, R * 1.08 * fl, R * 0.3)), 0, 0, heat, heat * 0.9, heat * 0.8);
      put(fx.plasma, mm(basis([0, 0, -1], [1, 0, 0], pt(M, [0, 0, V.hi[2] * 0.9])), S(H * 2.2 * heat, R, R)), 0, 0, 0.06 * heat, 0.055 * heat, 0.05 * heat); }
    // the smoke trail: a puff every 0.08 s along the fall, each grows and shrinks away by 3 s
    if (!still) for (let k = 0; k < 24; k++) { const tk = k * 0.08; if (tk > Math.min(u, TF)) break; const age = u - tk; if (age > 3) continue; const q = Math.pow(tk / TF, 1.5);
      const px = ease(p.from[0], p.to[0], sm(tk / TI)), py = ease(p.from[1], p.to[1], sm(tk / TI)), pz = ease(p.from[2] - H, 2.2, q) + H * 1.4, s = R * (0.3 + 0.6 * (1 - Math.exp(-age * 1.2))) * (1 - sm((age - 1.6) / 1.2));
      if (s > 0.01) put(fx.smoke, mm(T(px + Math.sin(k * 2.1) * age * 0.25, py + Math.cos(k * 1.7) * age * 0.25, pz + age * 0.35), S(s, s, s * 0.9)), 0, 0, 0.95, 0.95, 0.96); }
    if (retro || lift) V.nozzles.forEach((n, q) => { if (n.kind !== "retro" && n.kind !== "main") return; const r0 = Math.max(0.04, n.r) * PK; fire(nozF(M, n.pos, n.dir), r0 * 14 * (0.9 + 0.1 * Math.sin(t * 13 + q)), r0 * 1.2, t, q + p.i, false, put); });
    // the dust ring: kicked up by the burn, then the touch down's ring of flat puffs that run out and shrink away
    if (!still && u > TF - 0.3 && u < TI + 4.5) { const air = night ? [0.25, 0.27, 0.32] : [0.86, 0.86, 0.84];
      for (let k = 0; k < 28; k++) { const ang = k / 28 * 2 * Math.PI + Math.sin(k * 3.3) * 0.05, sp = 0.7 + 0.6 * fr(Math.sin(k * 7.1) * 99), t0 = TF - 0.3 + 0.6 * fr(Math.sin(k * 3.7) * 57); if (u < t0) continue;
        const age = u - t0, imp = u >= TI ? u - TI : 0, life = 2.8 + sp; if (age > life) continue;
        const rr = R * (1.05 + 0.25 * sp) + 0.3 * age + 2.2 * sp * (1 - Math.exp(-imp * 1.8)), sz = R * (0.16 + 0.3 * (1 - Math.exp(-age * 1.2)) + 0.2 * (1 - Math.exp(-imp * 2))) * (1 - sm((age - life + 1.2) / 1.2));
        const fade = Math.min(1, age / life) * 0.7, c = [0.95 + (air[0] / 0.66 - 0.95) * fade, 0.9 + (air[1] / 0.66 - 0.9) * fade, 0.82 + (air[2] / 0.66 - 0.82) * fade];
        if (sz > 0.004) put(fx.dust, mm(T(p.to[0] + Math.cos(ang) * rr, p.to[1] + Math.sin(ang) * rr, sz * 0.35 + age * 0.05), mm(Rz(k * 1.7), S(sz * 1.3, sz, sz * 0.6))), 0, 0, c[0], c[1], c[2]); } }
  }
  return {
    start, ret, frame,
    /** the camera the flight wants now (null: not flying) */
    cam: () => (run ? run.cam : null),
    /** the ship's place now (null: the ship flies its own circle) */
    ship: () => (run ? { x: run.ship.x, y: run.ship.y, yaw: run.ship.yaw, roll: run.ship.roll } : null),
    /** 0..1 how far the hall is still open (the hall sinks and the deck closes in the first seconds of the way out) */
    hallOpen: (t: number) => (run ? 1 - sm((t - run.t0) / 1.8) : 0),
    active: () => !!run,
    /** still on the way out of the hall (the camera starts inside the ship) */
    leaving: (t: number) => (run ? t - run.t0 < run.out : false),
    now: () => ({ ...NOW, active: !!run, stay: stay.length, knobs: K, ids: Object.keys(ids).length }),
    onEnd: (cb: (() => void) | null) => { onEnd = cb; },
    /** pods "A": drop the ones whose house is clear now */
    clear: (fail: (id: string) => boolean) => { stay = stay.filter((p) => fail(p.h.id)); },
  };
}
