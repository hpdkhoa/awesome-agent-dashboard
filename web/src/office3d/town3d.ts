// The town in real 3D on our engine (mode 4). The owner, 2026-12-17: "B: Full 3D town in our engine" (over the older
// "A. 4 fixed angles (turn 90°)") and "Build as shown" for city v3: "spacing the building apart ... the garden the pond and
// other amusement to full fill the emptiness", "maybe can add the globe in the middle for more fun", "no unused house".
// The city is modelled in Blender (scripts/town/city3d: globe plaza, houses on a ring, avenues, ponds, gardens, rides,
// river and harbour) and exported as meshes (public/town3d/city.bin + city.json). Here: a free camera (drag turns and
// tilts, Shift or right drag pans, wheel or pinch zooms), cars on the rings and avenues, robots walking, the Ferris wheel,
// the carousel and the globe turning, noon and night (lamps on), rain and snow. One house per project, nothing else.
import { scenesHeld } from "./hold";
import type { Stage } from "./stage";
import { styleOf, type Tod } from "./styles";
import { makeFloor, ROLE_RGB, RIG, poseOf, type CutMan, type Nav, type Rig } from "./cutFloor";
import type { RoleNow } from "./floorSim";
import { avenuesOf, makeWalk, WALK, type FreeSess, type Hall } from "./freeWalk";
import { grownTown, greenOf, chainsOf, type Grow } from "./grow";
import { tagsAll, nearPx } from "./tagMode";
import { makeReportFlight, type RfHouse } from "./reportFlight";
export type TownFloor = { id: string; working: number; waits: number };
/** slot: its number in the whole project list, archived ones counted, so a house stands where it stood when another is archived */
export type TownTower = { id: string; name: string; colour: string; floors: TownFloor[]; slot?: number };
export type Wx = "clear" | "rain" | "snow";
export type { Tod };

type M3 = { name: string; v0: number; nv: number; i0: number; ni: number; lo: number[]; hi: number[]; pivot: number[] };
type Man = { meshes: M3[]; houses: { id: string; x: number; y: number; mesh: string }[]; robots: number[][];
  cars: { x: number; y: number; ang: number; col: string; bus: boolean }[]; cabins: { x: number; y: number; z: number; col: string }[];
  lights: [number, number, number, number, string][]; extra_slots: number[][]; rings: { plaza: number; inner: number; house: number; outer: number; half: number };
  ferris: number[]; carousel: number[]; vbytes: number; hall?: Hall;
  /** the grown town (grow.ts): the streets and house places past the ring; which way each piece of land outside the ring
   *  moves out, and the piece each night light belongs to */
  grow?: Grow; zones?: Record<string, number[]>; light_zone?: string[] };
const VW = 1280, VH = 720, INST = 24, FOV = 32 * Math.PI / 180;
const base = "/town3d/";
let assets: Promise<{ man: Man; bin: ArrayBuffer }> | null = null;

// ---- small matrix helpers (column major, z up, WebGPU depth 0..1) ----
type V3 = [number, number, number];
const sub = (a: V3, b: V3): V3 => [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
const cross = (a: V3, b: V3): V3 => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
const dot = (a: V3, b: V3) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
const norm = (a: V3): V3 => { const l = Math.hypot(...a) || 1; return [a[0] / l, a[1] / l, a[2] / l]; };
const mul = (a: number[], b: number[]) => { const o = new Array(16).fill(0); for (let c = 0; c < 4; c++) for (let r = 0; r < 4; r++) for (let k = 0; k < 4; k++) o[c * 4 + r] += a[k * 4 + r] * b[c * 4 + k]; return o; };
const look = (eye: V3, at: V3, up: V3 = [0, 0, 1]) => { const z = norm(sub(eye, at)), x = norm(cross(up, z)), y = cross(z, x);
  return [x[0], y[0], z[0], 0, x[1], y[1], z[1], 0, x[2], y[2], z[2], 0, -dot(x, eye), -dot(y, eye), -dot(z, eye), 1]; };
const persp = (fov: number, a: number, n: number, f: number) => { const t = 1 / Math.tan(fov / 2); return [t / a, 0, 0, 0, 0, t, 0, 0, 0, 0, f / (n - f), -1, 0, 0, n * f / (n - f), 0]; };
const ortho = (h: number, n: number, f: number) => [1 / h, 0, 0, 0, 0, 1 / h, 0, 0, 0, 0, 1 / (n - f), 0, 0, 0, n / (n - f), 1];
const xf = (m: number[], p: number[]) => [0, 1, 2, 3].map((r) => m[r] * p[0] + m[4 + r] * p[1] + m[8 + r] * p[2] + m[12 + r] * (p[3] ?? 1));
// one scratch matrix, filled in place each call (the frame loop makes no garbage: no pauses for the collector)
const MT = new Array<number>(16).fill(0);
const trs = (x: number, y: number, z: number, rz = 0, ry = 0, s = 1) => { const cz = Math.cos(rz), sz = Math.sin(rz), cy = Math.cos(ry), sy = Math.sin(ry);
  // R = Rz * Ry
  MT[0] = cz * cy * s; MT[1] = sz * cy * s; MT[2] = -sy * s; MT[3] = 0; MT[4] = -sz * s; MT[5] = cz * s; MT[6] = 0; MT[7] = 0;
  MT[8] = cz * sy * s; MT[9] = sz * sy * s; MT[10] = cy * s; MT[11] = 0; MT[12] = x; MT[13] = y; MT[14] = z; MT[15] = 1; return MT; };
/** a turn round z with its own scale on each axis (a route piece stretched to its length) */
const trsS = (x: number, y: number, z: number, rz: number, sx: number, sy: number, sz: number) => { const c = Math.cos(rz), s = Math.sin(rz);
  MT[0] = c * sx; MT[1] = s * sx; MT[2] = 0; MT[3] = 0; MT[4] = -s * sy; MT[5] = c * sy; MT[6] = 0; MT[7] = 0;
  MT[8] = 0; MT[9] = 0; MT[10] = sz; MT[11] = 0; MT[12] = x; MT[13] = y; MT[14] = z; MT[15] = 1; return MT; };
const hex = (h: string) => { const n = parseInt(h.slice(1), 16); return [(n >> 16) / 255, ((n >> 8) & 255) / 255, (n & 255) / 255].map((c) => (c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4)); };

/** a mesh made here (rain streak, snow flake): boxes in the engine's vertex layout; flag 3 = drawn unlit, no shadow */
function boxMesh(w: number, d: number, h: number, rgb: number[], emit: number) {
  const v = new ArrayBuffer(24 * 24), dv = new DataView(v), idx: number[] = []; let k = 0;
  const faces: [V3, V3[]][] = [[[0, 0, 1], [[-1, -1, 1], [1, -1, 1], [1, 1, 1], [-1, 1, 1]]], [[0, 0, -1], [[-1, 1, -1], [1, 1, -1], [1, -1, -1], [-1, -1, -1]]],
    [[1, 0, 0], [[1, -1, -1], [1, 1, -1], [1, 1, 1], [1, -1, 1]]], [[-1, 0, 0], [[-1, 1, -1], [-1, -1, -1], [-1, -1, 1], [-1, 1, 1]]],
    [[0, 1, 0], [[1, 1, -1], [-1, 1, -1], [-1, 1, 1], [1, 1, 1]]], [[0, -1, 0], [[-1, -1, -1], [1, -1, -1], [1, -1, 1], [-1, -1, 1]]]];
  for (const [n, q] of faces) {
    const b = k; for (const p of q) { const o = k * 24; dv.setFloat32(o, p[0] * w / 2, true); dv.setFloat32(o + 4, p[1] * d / 2, true); dv.setFloat32(o + 8, p[2] * h / 2, true);
      [n[0], n[1], n[2], 0].forEach((c, j) => dv.setInt8(o + 12 + j, Math.round(c * 127)));
      [...rgb.map((c) => Math.round(c * 255)), Math.round(emit / 8 * 255)].forEach((c, j) => dv.setUint8(o + 16 + j, c));
      [200, 0, 180, 0].forEach((c, j) => dv.setUint8(o + 20 + j, c)); k++; }
    idx.push(b, b + 1, b + 2, b, b + 2, b + 3);
  }
  return { v: new Uint8Array(v), i: new Uint32Array(idx) };
}
/** PREVIEW (mothership): a mesh from points [x, y, z, nx, ny, nz, r, g, b, emit] (colour 0..1 sRGB) in the engine's vertex
 * layout; flag 0 lit, 1 water, 3 unlit; both = also the back faces */
function rawMesh(vs: number[][], idx: number[], rough: number, flag: number, both = false, metal = 0) {
  const v = new ArrayBuffer(vs.length * 24), dv = new DataView(v);
  vs.forEach((q, k) => { const o = k * 24; for (let j = 0; j < 3; j++) dv.setFloat32(o + j * 4, q[j], true);
    [q[3], q[4], q[5], 0].forEach((c, j) => dv.setInt8(o + 12 + j, Math.round(c * 127)));
    [q[6], q[7], q[8]].forEach((c, j) => dv.setUint8(o + 16 + j, Math.round(c * 255))); dv.setUint8(o + 19, Math.round(Math.min(8, q[9]) / 8 * 255));
    [Math.round(rough * 255), Math.round(metal * 255), flag * 60, 0].forEach((c, j) => dv.setUint8(o + 20 + j, c)); });
  if (both) { const n = idx.length; for (let k = 0; k < n; k += 3) idx.push(idx[k], idx[k + 2], idx[k + 1]); }
  return { v: new Uint8Array(v), i: new Uint32Array(idx) };
}
/** an engine flame: a teardrop along -x (a unit ring at x = 0, a wider ring at -0.22, a narrow one at -0.6, the tip at
 * -1), unlit; its colour and glow run from c0 at the bell to c1 at the tip, so it fades out instead of ending as a solid cone */
function flameMesh(c0: number[], c1: number[], e0: number, e1: number) { const vs: number[][] = [], idx: number[] = [], n = 20, rings: [number, number, number][] = [[0, 0.86, 0], [-0.22, 1, 0.25], [-0.6, 0.5, 0.65]];
  const mix = (k: number) => [c0[0] + (c1[0] - c0[0]) * k, c0[1] + (c1[1] - c0[1]) * k, c0[2] + (c1[2] - c0[2]) * k, e0 + (e1 - e0) * k];
  for (const [x, r, k] of rings) for (let i = 0; i < n; i++) { const a = i * 2 * Math.PI / n; vs.push([x, r * Math.cos(a), r * Math.sin(a), 0, Math.cos(a), Math.sin(a), ...mix(k)]); }
  vs.push([-1, 0, 0, -1, 0, 0, ...mix(1)], [0, 0, 0, 1, 0, 0, ...mix(0)]); const tip = 3 * n, cap = 3 * n + 1;
  for (let q = 0; q < 2; q++) for (let i = 0; i < n; i++) { const a = q * n + i, b2 = q * n + (i + 1) % n; idx.push(a, b2, b2 + n, a, b2 + n, a + n); }
  for (let i = 0; i < n; i++) idx.push(2 * n + i, 2 * n + (i + 1) % n, tip, (i + 1) % n, i, cap);
  return rawMesh(vs, idx, 0.5, 3, true); }
/** a shock diamond in a flame: two cones base to base along x, unit size */
function diamondMesh(rgb: number[]) { const vs: number[][] = [], idx: number[] = [], n = 12;
  for (let i = 0; i < n; i++) { const a = i * 2 * Math.PI / n; vs.push([0, Math.cos(a), Math.sin(a), 0, Math.cos(a), Math.sin(a), ...rgb, 8]); }
  vs.push([-1, 0, 0, -1, 0, 0, ...rgb, 8], [1, 0, 0, 1, 0, 0, ...rgb, 8]);
  for (let i = 0; i < n; i++) idx.push(i, (i + 1) % n, n, (i + 1) % n, i, n + 1);
  return rawMesh(vs, idx, 0.5, 3, true); }
/** a running light: a small glowing ball */
function lampMesh(rgb: number[]) { const vs: number[][] = [], idx: number[] = [], R = 6, S = 10;
  for (let r = 0; r <= R; r++) { const el = (r / R - 0.5) * Math.PI; for (let q = 0; q < S; q++) { const a = q * 2 * Math.PI / S, x = Math.cos(el) * Math.cos(a), y = Math.cos(el) * Math.sin(a), z = Math.sin(el); vs.push([x, y, z, x, y, z, ...rgb, 8]); } }
  for (let r = 0; r < R; r++) for (let q = 0; q < S; q++) { const a = r * S + q, b2 = r * S + (q + 1) % S, c = a + S, d = b2 + S; idx.push(a, b2, d, a, d, c); }
  return rawMesh(vs, idx, 0.5, 3, true); }
/** PREVIEW (mothership; the owner, 2026-12-24: "I want a void shield which has an interval of 5 seconds turned on and 5
 * seconds turned off"): the void shield, an egg of light round the ship with its long axis on x (half sizes A, B, C), cut
 * into NB bands from bow to stern so the light can run down it. Each band: a strip of the shell (seen mostly at its rim)
 * and the honeycomb lines that lie on it (seen face on too). Drawn by the engine's see-through pass (add_mesh_fx). */
function shieldBands(A: number, B: number, C: number, NB: number, look: number) {
  const at = (th: number, ph: number): V3 => [A * Math.cos(th), B * Math.sin(th) * Math.cos(ph), C * Math.sin(th) * Math.sin(ph)];
  const nrm = (p: V3): V3 => { const n: V3 = [p[0] / (A * A), p[1] / (B * B), p[2] / (C * C)], l = Math.hypot(n[0], n[1], n[2]) || 1; return [n[0] / l, n[1] / l, n[2] / l]; };
  // the owner, 2026-12-24: "weaker color, no cell": no honeycomb; a pale shell. look 0 plain, 1 water, 2 flare (mesh.wgsl fs_fx)
  const out: { v: Uint8Array; i: Uint32Array }[] = [], S = 64, SUB = 4, COL = look === 1 ? [0.5, 0.82, 0.95] : look === 2 ? [0.62, 0.72, 1] : [0.55, 0.7, 1], EM = look === 1 ? 0.05 : look === 2 ? 0.07 : 0.042;
  for (let b = 0; b < NB; b++) { const t0 = b * Math.PI / NB, t1 = (b + 1) * Math.PI / NB, vs: number[][] = [], idx: number[] = [];
    for (let r = 0; r <= SUB; r++) for (let q = 0; q <= S; q++) { const p = at(t0 + (t1 - t0) * r / SUB, q * 2 * Math.PI / S), n = nrm(p); vs.push([...p, ...n, ...COL, EM]); }
    for (let r = 0; r < SUB; r++) for (let q = 0; q < S; q++) { const a = r * (S + 1) + q, c = a + S + 1; idx.push(a, a + 1, c + 1, a, c + 1, c); }
    out.push(rawMesh(vs, idx, look === 2 ? 0.02 : 0.05, look, false, 0.3)); }
  return out; }
/** PREVIEW island: a hill (kind 0) or a mountain (kind 1) as smooth terrain over a wobbly disc of radius 1, height up to 1:
 * one mesh with a normal and a colour per point, so the grass, rock and snow run into one another with no steps. */
function terrainMesh(kind: number) { const R = 56, S = 176, vs: number[][] = [], idx: number[] = [], ph = kind ? [1.1, 4.2, 2.7, 0.4, 5.1, 3.3] : [2.9, 0.7, 5.4, 1.8, 3.9, 0.2], wb = kind ? 0.14 : 0.1;
  const wob = (a: number) => 1 + wb * (Math.sin(2 * a + ph[0]) + 0.6 * Math.sin(3 * a + ph[1]) + 0.35 * Math.sin(5 * a + ph[2]));
  const nz = (a: number, r: number) => 0.5 + 0.35 * Math.sin(4 * a + ph[3] + 5 * r) * Math.cos(7 * r + ph[4] + 2 * a) + 0.15 * Math.sin(11 * a + ph[5] + 9 * r);
  const ridge = (a: number, r: number) => kind ? 0.1 * Math.abs(Math.sin(3.5 * a + ph[1] + 2 * r)) * r * (1 - r) * 4 : 0;
  const H = (r: number, a: number) => r >= 1 ? 0 : Math.max(0, (kind ? Math.pow(1 - r, 1.3) * (0.88 + 0.12 * Math.cos(9 * r)) - ridge(a, r) * 0.5 : Math.pow(0.5 + 0.5 * Math.cos(Math.PI * r), 1.3)) * (1 + 0.4 * (nz(a, r) - 0.5) * (1 - r)));
  const P3 = (i: number, j: number): V3 => { const r = Math.max(0, Math.min(1, i / R)), a = j * 2 * Math.PI / S; return [r * wob(a) * Math.cos(a), r * wob(a) * Math.sin(a), H(r, a)]; };
  const mix = (a: number[], b: number[], k: number) => a.map((v, q) => v + (b[q] - v) * Math.max(0, Math.min(1, k))), ss = (e0: number, e1: number, x: number) => { const k = Math.max(0, Math.min(1, (x - e0) / (e1 - e0))); return k * k * (3 - 2 * k); };
  const G1 = [0.612, 0.8, 0.471], G2 = [0.5, 0.72, 0.38], K1 = [0.62, 0.59, 0.55], K2 = [0.46, 0.43, 0.4], SN = [0.97, 0.98, 1];
  for (let i = 0; i <= R; i++) for (let j = 0; j <= S; j++) { const p = P3(i, j), a = j * 2 * Math.PI / S, r = i / R, n0 = nz(a, r);
    const u = P3(i + 1, j), d = P3(i - 1, j), e = P3(i, j + 1), w = P3(i, j - 1), ax = u[0] - d[0], ay = u[1] - d[1], az = u[2] - d[2], bx2 = e[0] - w[0], by2 = e[1] - w[1], bz2 = e[2] - w[2];
    let nx = ay * bz2 - az * by2, ny = az * bx2 - ax * bz2, nzz = ax * by2 - ay * bx2; const l = Math.hypot(nx, ny, nzz); if (i === 0 || l < 1e-9) { nx = 0; ny = 0; nzz = 1; } else { nx /= l; ny /= l; nzz /= l; }
    let c = mix(G1, G2, ss(0.45, 0.8, n0));
    if (kind) { const steep = 1 - nzz; c = mix(c, mix(K1, K2, ss(0.3, 0.75, n0)), ss(0.2 + 0.1 * n0, 0.3 + 0.1 * n0, p[2] + steep * 0.12)); c = mix(c, SN, ss(0.56 + 0.1 * n0, 0.64 + 0.1 * n0, p[2])); }
    vs.push([...p, nx, ny, nzz, ...c, 0]); }
  for (let i = 0; i < R; i++) for (let j = 0; j < S; j++) { const a = i * (S + 1) + j, b = a + S + 1; idx.push(a, b, b + 1, a, b + 1, a + 1); }
  return rawMesh(vs, idx, 0.92, 0); }
/** a x b for two 4 x 4 matrices in the engine's column order */
function mulM(a: ArrayLike<number>, b: ArrayLike<number>) { const o = new Array<number>(16);
  for (let c = 0; c < 4; c++) for (let r = 0; r < 4; r++) o[c * 4 + r] = a[r] * b[c * 4] + a[4 + r] * b[c * 4 + 1] + a[8 + r] * b[c * 4 + 2] + a[12 + r] * b[c * 4 + 3];
  return o; }
/** the sea: a flat disc, radius 1, water */
function seaMesh() { const vs: number[][] = [[0, 0, 0, 0, 0, 1, 0.13, 0.42, 0.72, 0]], idx: number[] = [], n = 64;
  for (let i = 0; i < n; i++) { const a = i * 2 * Math.PI / n; vs.push([Math.cos(a), Math.sin(a), 0, 0, 0, 1, 0.13, 0.42, 0.72, 0]); idx.push(0, 1 + i, 1 + (i + 1) % n); }
  return rawMesh(vs, idx, 0.08, 1); }
/** the sky: half a ball of radius 1 seen from inside, pale at the horizon, deep blue overhead; unlit */
function skyMesh() { const vs: number[][] = [], idx: number[] = [], R = 14, S = 40;
  for (let r = 0; r <= R; r++) { const el = (r / R) * Math.PI / 2 - 0.06, k = Math.pow(Math.max(0, r / R), 0.7), c = [0.74 + (0.2 - 0.74) * k, 0.87 + (0.46 - 0.87) * k, 0.96 + (0.86 - 0.96) * k];
    for (let q = 0; q < S; q++) { const a = q * 2 * Math.PI / S; vs.push([Math.cos(el) * Math.cos(a), Math.cos(el) * Math.sin(a), Math.sin(el), 0, 0, -1, ...c, 0]); } }
  for (let r = 0; r < R; r++) for (let q = 0; q < S; q++) { const a = r * S + q, b = r * S + (q + 1) % S, c = a + S, d = b + S; idx.push(a, b, d, a, d, c); }
  return rawMesh(vs, idx, 1, 3, true); }
/** a cloud puff: a white ball of radius 1 */
function puffMesh() { const vs: number[][] = [], idx: number[] = [], R = 10, S = 16;
  for (let r = 0; r <= R; r++) { const el = (r / R - 0.5) * Math.PI; for (let q = 0; q < S; q++) { const a = q * 2 * Math.PI / S, x = Math.cos(el) * Math.cos(a), y = Math.cos(el) * Math.sin(a), z = Math.sin(el); vs.push([x, y, z, x, y, z, 1, 1, 1, 0.5]); } }
  for (let r = 0; r < R; r++) for (let q = 0; q < S; q++) { const a = r * S + q, b = r * S + (q + 1) % S, c = a + S, d = b + S; idx.push(a, b, d, a, d, c); }
  return rawMesh(vs, idx, 1, 0); }
/** a lit slab made here: x, y in -1..1 (a square, or round with 48 sides), z 0..1; colour in sRGB bytes, roughness 0..1 */
function slabMesh(round: boolean, rgb: number[], rough: number) {
  const ring: number[][] = round ? Array.from({ length: 48 }, (_, i) => [Math.cos(i * Math.PI / 24), Math.sin(i * Math.PI / 24)]) : [[-1, -1], [1, -1], [1, 1], [-1, 1]];
  const vs: number[][] = [], idx: number[] = [], n = ring.length;
  const at = (x: number, y: number, z: number, nx: number, ny: number, nz: number) => { vs.push([x, y, z, nx, ny, nz]); return vs.length - 1; };
  const top = ring.map(([x, y]) => at(x, y, 1, 0, 0, 1)), bot = ring.map(([x, y]) => at(x, y, 0, 0, 0, -1));
  for (let i = 1; i < n - 1; i++) { idx.push(top[0], top[i], top[i + 1], bot[0], bot[i + 1], bot[i]); }
  for (let i = 0; i < n; i++) { const [x0, y0] = ring[i], [x1, y1] = ring[(i + 1) % n], mx = (x0 + x1) / 2, my = (y0 + y1) / 2, l = Math.hypot(mx, my) || 1;
    const a = at(x0, y0, 0, mx / l, my / l, 0), b = at(x1, y1, 0, mx / l, my / l, 0), c = at(x1, y1, 1, mx / l, my / l, 0), d = at(x0, y0, 1, mx / l, my / l, 0); idx.push(a, b, c, a, c, d); }
  const v = new ArrayBuffer(vs.length * 24), dv = new DataView(v);
  vs.forEach((q, k) => { const o = k * 24; for (let j = 0; j < 3; j++) dv.setFloat32(o + j * 4, q[j], true);
    [q[3], q[4], q[5], 0].forEach((c, j) => dv.setInt8(o + 12 + j, Math.round(c * 127))); [...rgb, 0].forEach((c, j) => dv.setUint8(o + 16 + j, c));
    [Math.round(rough * 255), 0, 0, 0].forEach((c, j) => dv.setUint8(o + 20 + j, c)); });
  return { v: new Uint8Array(v), i: new Uint32Array(idx) };
}

/** UI/UX Hall watchtower: a mesh from points [x, y, z, nx, ny, nz, r, g, b, emit] in the engine's vertex layout, both sides */
function uxRaw(vs: number[][], idx: number[], rough: number) {
  const v = new ArrayBuffer(vs.length * 24), dv = new DataView(v);
  vs.forEach((q, k) => { const o = k * 24; for (let j = 0; j < 3; j++) dv.setFloat32(o + j * 4, q[j], true);
    [q[3], q[4], q[5], 0].forEach((c, j) => dv.setInt8(o + 12 + j, Math.round(c * 127)));
    [q[6], q[7], q[8]].forEach((c, j) => dv.setUint8(o + 16 + j, Math.round(c * 255))); dv.setUint8(o + 19, Math.round(Math.min(8, q[9]) / 8 * 255));
    [Math.round(rough * 255), 0, 0, 0].forEach((c, j) => dv.setUint8(o + 20 + j, c)); });
  const n = idx.length; for (let k = 0; k < n; k += 3) idx.push(idx[k], idx[k + 2], idx[k + 1]);
  return { v: new Uint8Array(v), i: new Uint32Array(idx) };
}
/** UI/UX Hall: the beam, a shaft of light along +x from x = 0 (radius r0) to x = 1 (radius r1), bright at the lamp
 * and fading to the far end; drawn by the engine's see-through pass, seen mostly at its rim */
function uxBeam(r0: number, r1: number, e0: number, e1: number, rough: number) { const vs: number[][] = [], idx: number[] = [], n = 28, R = 10;
  for (let q = 0; q <= R; q++) { const u = q / R, r = r0 + (r1 - r0) * u, em = e0 + (e1 - e0) * Math.sqrt(u);
    for (let i = 0; i < n; i++) { const a = i * 2 * Math.PI / n; vs.push([u, r * Math.cos(a), r * Math.sin(a), 0, Math.cos(a), Math.sin(a), 1, 1, 1, em]); } }
  for (let q = 0; q < R; q++) for (let i = 0; i < n; i++) { const a = q * n + i, b = q * n + (i + 1) % n; idx.push(a, b, b + n, a, b + n, a + n); }
  return uxRaw(vs, idx, rough); }
/** UI/UX Hall: the mark on the ground round a house: a ring of light (inner r 0.9, outer 1) and a faint pool inside */
function uxRing() { const vs: number[][] = [], idx: number[] = [], n = 72;
  for (let i = 0; i < n; i++) { const a = i * 2 * Math.PI / n, c = Math.cos(a), sn = Math.sin(a); vs.push([0.93 * c, 0.93 * sn, 0, 0, 0, 1, 1, 1, 1, 0.5], [c, sn, 0, 0, 0, 1, 1, 1, 1, 0.5], [0.2 * c, 0.2 * sn, 0, 0, 0, 1, 1, 1, 1, 0.0], [0.93 * c, 0.93 * sn, 0, 0, 0, 1, 1, 1, 1, 0.07]); }
  for (let i = 0; i < n; i++) { const a = i * 4, b = ((i + 1) % n) * 4; idx.push(a, a + 1, b + 1, a, b + 1, b, a + 2, a + 3, b + 3, a + 2, b + 3, b + 2); }
  return uxRaw(vs, idx, 1); }

export async function runTown3d(st: Stage, towers: TownTower[], tags: Record<string, HTMLElement | null>) {
  // PREVIEW (the owner, 2026-12-24: "the shape can expand and building bigger also unlock the circle pattern in the center of
  // city, let it free style too"): aad.office.free = "1" loads the town with no ring of houses (city-free.*, streets and
  // house places grown from the plaza, scripts/town/city3d/grow.py grow_free); "big" the same with bigger lots and houses
  // The owner approved it (2026-12-25: "I approved"; "both" = the city built bigger and the houses bigger): "big" is the town; "ring" in aad.office.free brings the old ring town back for a check
  let FREEK = "big"; try { FREEK = sessionStorage.getItem("aad.office.free") || "big"; } catch { /* no storage */ }
  if (FREEK === "ring") FREEK = "";
  if (FREEK) assets = Promise.all([fetch(base + (FREEK === "big" ? "city-freebig.json" : "city-free.json")).then((r) => r.json()), fetch(base + "city-free.bin").then((r) => r.arrayBuffer())]).then(([man, bin]) => ({ man, bin }));
  assets ??= Promise.all([fetch(base + "city.json").then((r) => r.json()), fetch(base + "city.bin").then((r) => r.arrayBuffer())]).then(([man, bin]) => ({ man, bin }));
  const { man, bin } = await assets;
  const FREE = !!(man as unknown as { free?: boolean }).free, HK = (man as unknown as { housek?: number }).housek ?? 1;
  const eng = st.eng; eng.set_mode(4);
  // the report flight (reportFlight.ts; the owner's go, 2026-12-31: "done then push"): jets to every house, pods on the UI/UX-failed ones, back into the ship
  const rf = makeReportFlight(eng as unknown as Parameters<typeof makeReportFlight>[0], base); let rfEnd: (() => void) | null = null;
  const id: Record<string, number> = {}, mesh: Record<string, M3> = {};
  for (const m of man.meshes) { mesh[m.name] = m; id[m.name] = eng.add_mesh(new Uint8Array(bin, m.v0, m.nv * 24), new Uint32Array(bin, man.vbytes + m.i0, m.ni)); }
  // PREVIEW (branch mothership-preview; the owner, 2026-12-24: "I want the mothership is a 3D like the city", "make the ship
  // fly around, not stay at fixed place, with booster animation too", "with the ship fly higher", "now try the sky and sea
  // outside of the city map"): the Report mothership (public/town3d/ship.bin + ship.json, made by
  // cc/dashboard/mothership/export_ship.py) flies a slow circle above the town; the circle's middle glides to the far
  // side of the town from the camera, so the ship passes behind the houses more than before them; its engines burn.
  // Round the map: a beach, the sea to the horizon, a sky with clouds.
  let ship: { nozzles: number[][]; turrets: number[][]; radars: number[][]; lights: number[][]; top: number; bottom: number; length: number } | null = null;
  // PREVIEW knobs for the size question (the owner, 2026-12-24: "bigger the city or smaller the ship ... calculate the size and
  // the performance and bring back two options"): aad.office.shipk = the ship's scale, aad.office.townn = how many street
  // places of the grown town are laid out as land, streets and green (no houses added)
  const knob = (k: string, d: number) => { try { const v = Number(sessionStorage.getItem(k)); return v > 0 ? v : d; } catch { return d; } };
  const SHIPK = knob("aad.office.shipk", 1), TOWNN = Math.round(knob("aad.office.townn", FREEK ? 40 : 0));
  let SK = "W"; try { SK = sessionStorage.getItem("aad.office.ship") || "W"; } catch { /* no storage */ }   // W: the short ship, no tower bridge (the owner, 2026-12-24: "B. Short ship, 55.5")
  const SHIP = { x: 0, y: 12, z: 18.5, yaw: 0, cx: 0, cy: 0, hold: null as number | null, r: 11, a: 0, off: 0, lv: 0, zn: 18.5 };
  // the hall inside the ship (the owner, 2026-12-24: "Need a new hall for the mothership which is very big. Each agent avatar
  // is the project name inside this hall, the leader will be the main interact agent"; 2026-12-25: "The hall inside the
  // ship, the Report tag, tap and fly-in on the ship" / "do it"): public/town3d/shiphall.bin + .json (scripts/town/ship/
  // hall_kit.py, export_hall.py), loaded the first time the camera flies into the ship. The ship stops and lies level, it is
  // cut open at its deck (all above goes, as in a house), and the hall stands where its cathedral stood.
  // the second hall (the owner, 2026-12-25: "use it at the second hall to display the multiple projects"; his pick "C. Split
  // over both halls"): it stands on the foot of the stern citadel, turned half round so the two doors look at each other;
  // the projects fill both halls evenly in the town's order (6 and 6 of 12; 16 bays each)
  type HallPart = { hx: number; hy: number; at: number[]; yaw?: number; table: number[]; lamps: number[][]; slots: { x: number; y: number; face: number; win: number[]; cloth: number[]; side: string }[] };
  type HallMan = { hall2?: HallPart; yaw?: number; hx: number; hy: number; wh: number; pk: number; at: number[]; cut: number; plinth: number; top: number; leader: number[]; table: number[]; lamps: number[][]; people: string[];
    slots: { x: number; y: number; face: number; win: number[]; cloth: number[]; side: string }[]; meshes: M3[]; vbytes: number };
  let hallMan: HallMan | null = null, hallFile: Promise<void> | null = null;
  const loadShipHall = () => hallFile ??= Promise.all([fetch(base + "shiphall.json").then((r) => r.json()), fetch(base + "shiphall.bin").then((r) => r.arrayBuffer())])
    .then(([hm, hb]: [HallMan, ArrayBuffer]) => { for (const m of hm.meshes) id["shiphall|" + m.name] = eng.add_mesh(new Uint8Array(hb, m.v0, m.nv * 24), new Uint32Array(hb, hm.vbytes + m.i0, m.ni)); hallMan = hm; lampKey = ""; })
    .catch(() => { hallFile = null; });
  const HALL2_AT = [-18.55, 0, 1.75], HALL2_HX = 6.4, HALL2_HY = 2.75;   // the second hall, the same way
  const HALL_AT = [-1.85, 0, 1.75], HALL_HX = 6.4, HALL_HY = 2.5;   // the hall's middle in ship space and its half sizes, until its file is read
  try { const [sm, sb] = await Promise.all([fetch(base + "ship-" + SK + ".json").then((r) => (r.ok ? r.json() : null)), fetch(base + "ship-" + SK + ".bin").then((r) => (r.ok ? r.arrayBuffer() : null))]);
    if (sm && sb) { for (const m of sm.meshes) { if (m.name === "ship") mesh.ship = m as M3; id[m.name] = eng.add_mesh(new Uint8Array(sb, m.v0, m.nv * 24), new Uint32Array(sb, sm.vbytes + m.i0, m.ni)); } ship = sm; } } catch { /* no ship in this build */ }
  // PREVIEW (the owner, 2026-12-24: "A. Bigger city", "Draw more thing to the map, current one is too empty, and the island
  // need the shape, not this square block"): the island's props (public/town3d/island.bin, cc/dashboard/mothership/island_kit.py)
  if (ship && TOWNN > 0) try { const [im, ib] = await Promise.all([fetch(base + "island.json").then((r) => (r.ok ? r.json() : null)), fetch(base + "island.bin").then((r) => (r.ok ? r.arrayBuffer() : null))]);
    if (im && ib) for (const m of im.meshes) id["isl:" + m.name] = eng.add_mesh(new Uint8Array(ib, m.v0, m.nv * 24), new Uint32Array(ib, im.vbytes + m.i0, m.ni)); } catch { /* no island in this build */ }
  // the void shield: an egg 4 clear of the hull every way; 30 bands; on 5 s, off 5 s
  const NB = 30, SHA = ship ? (ship.length ?? 70) / 2 + 5.5 : 40, SHB = 14.5, SHZ = ship ? ((ship.top ?? 19) - (ship.bottom ?? 8.4)) / 2 : 5, SHC = ship ? ((ship.top ?? 19) + (ship.bottom ?? 8.4)) / 2 + 3 : 17;
  const fxAdd = (eng as unknown as { add_mesh_fx?: (v: Uint8Array, i: Uint32Array) => number }).add_mesh_fx?.bind(eng);
  let SLOOK = 1; try { SLOOK = ({ plain: 0, water: 1, flare: 2 } as Record<string, number>)[sessionStorage.getItem("aad.office.shield") || "water"] ?? 1; } catch { /* no storage */ }
  const shieldIds = ship && fxAdd ? shieldBands(SHA, SHB, SHC, NB, SLOOK).map((m) => fxAdd(m.v, m.i)) : [];
  const SHIELD = { hold: null as number | null, on: 0 };
  // PREVIEW (the owner, 2026-12-24: "B. Weaker by day."): aad.office.shieldday = the shield's strength by day against the night (1 = the same)
  const SDAY = knob("aad.office.shieldday", 0.35);   // the owner, 2026-12-24: "A. 35% by day."
  // PREVIEW (the owner, 2026-12-24: "the animation need to be longer, the effect turn on and off at longer duration so it is
  // smoother when effect running"): seconds the light takes to run on (shieldin) and to fold off (shieldout), seconds on and
  // off (shieldon, shieldoff), and the width of the soft edge of the running light as a part of the hull (shieldsoft, 0 = hard)
  const S_IN = knob("aad.office.shieldin", 4), S_OUT = knob("aad.office.shieldout", 4), S_ON = knob("aad.office.shieldon", 10), S_OFF = knob("aad.office.shieldoff", 10), S_SOFT = knob("aad.office.shieldsoft", 0.35);   // the owner, 2026-12-24: "B. 4 s on, 4 s off turn; cycle 10 s and 10 s."
  const fOut = flameMesh([0.3, 0.6, 1], [0.05, 0.12, 0.55], 2.2, 0.2), fMid = flameMesh([0.7, 0.88, 1], [0.15, 0.4, 1], 5, 1), fIn = flameMesh([1, 1, 1], [0.7, 0.9, 1], 8, 5), dia = diamondMesh([0.85, 0.95, 1]), lmp = [lampMesh([0.2, 1, 0.4]), lampMesh([1, 0.22, 0.15]), lampMesh([1, 1, 1])], seaM = seaMesh(), skyM = skyMesh(), puffM = puffMesh(), sandM = slabMesh(false, [0xe8, 0xd6, 0xa8], 0.95);
  const flameOut = eng.add_mesh(fOut.v, fOut.i), flameMid = eng.add_mesh(fMid.v, fMid.i), flameIn = eng.add_mesh(fIn.v, fIn.i), diaId = eng.add_mesh(dia.v, dia.i), lampIds = lmp.map((m) => eng.add_mesh(m.v, m.i)), seaId = eng.add_mesh(seaM.v, seaM.i), skyId = eng.add_mesh(skyM.v, skyM.i), puffId = eng.add_mesh(puffM.v, puffM.i), sandId = eng.add_mesh(sandM.v, sandM.i);
  const fr0 = (v: number) => v - Math.floor(v);
  const CLOUDS = Array.from({ length: 16 }, (_, k) => { const a = k * 2.399 + 0.4, r = 125 + 90 * fr0(Math.sin(k * 7.13) * 4375.5); return { a, r, z: 16 + 26 * fr0(Math.sin(k * 3.7) * 917.3), s: 5 + 6 * fr0(Math.sin(k * 1.9) * 553.1), k }; });
  const rainM = boxMesh(0.012, 0.012, 0.32, [0.85, 0.9, 1], 0.6), snowM = boxMesh(0.05, 0.05, 0.05, [1, 1, 1], 1.2);
  const rainId = eng.add_mesh(rainM.v, rainM.i), snowId = eng.add_mesh(snowM.v, snowM.i);
  // a failed run's mark over the worker's head: a red "!" (bar and dot), flat, glowing, with a white rim, turned to face the
  // camera so it reads as "!" from the high view (the owner, 2026-12-19: "Both"; "lift it higher and make it easier to see")
  const RED = [0.98, 0.1, 0.08], WHITE = [1, 1, 1];
  const failBarM = boxMesh(0.008, 0.03, 0.095, RED, 3.2), failDotM = boxMesh(0.008, 0.032, 0.032, RED, 3.2);
  const rimBarM = boxMesh(0.006, 0.044, 0.109, WHITE, 1.6), rimDotM = boxMesh(0.006, 0.046, 0.046, WHITE, 1.6);
  const failBar = eng.add_mesh(failBarM.v, failBarM.i), failDot = eng.add_mesh(failDotM.v, failDotM.i);
  const rimBar = eng.add_mesh(rimBarM.v, rimBarM.i), rimDot = eng.add_mesh(rimDotM.v, rimDotM.i);
  const MARK = { gap: 0.09, dot: 0.032, space: 0.018, bar: 0.095, tag: 0.03 };   // above the head: gap, dot, space, bar, then the tag
  // an opened lower floor's plate (cut_floor.py colours: floorwood #e9c193, dockgrass #a9d48a), square or round
  const slab = (round: boolean, rgb: number[], r: number) => { const m = slabMesh(round, rgb, r); return eng.add_mesh(m.v, m.i); };
  const woodSq = slab(false, [0xe9, 0xc1, 0x93], 0.7), woodRd = slab(true, [0xe9, 0xc1, 0x93], 0.7), grassSq = slab(false, [0xa9, 0xd4, 0x8a], 0.9);
  // the floor inside its house (topless cut, near walls low), loaded the first time a floor opens
  let cut: { man: CutMan; floor: ReturnType<typeof makeFloor> } | null = null, cutLoading = false, roles: RoleNow[] = [];
  let botTags: Record<string, HTMLElement | null> = {};
  let cutSt = "";   // the house style whose floor is open (drawCut), for the desk filter
  const loadCut = async () => {
    if (cut || cutLoading) return; cutLoading = true;
    try {
      const [cm, cb] = await Promise.all([fetch(base + "cut.json").then((r) => r.json() as Promise<CutMan>), fetch(base + "cut.bin").then((r) => r.arrayBuffer())]);
      for (const m of cm.meshes) { mesh[m.name] = m as M3; id[m.name] = eng.add_mesh(new Uint8Array(cb, m.v0, m.nv * 24), new Uint32Array(cb, cm.vbytes + m.i0, m.ni)); }
      cut = { man: cm, floor: makeFloor(cm) }; cut.floor.set(roles); lampKey = "";
      // room kinds (2027-01-01): a desk is taken only by a person with a fitted pose of its kind (rigs fit.deskKind, workBy, worksitBy)
      cut.floor.setCanRest((role) => { const R = rigsOf[`${cutSt}-bots`]?.[role]; return !R || Number.isFinite(R.seat); });
      cut.floor.setCanWork((role, di) => { const F = rigsOf[`${cutSt}-bots`]?.[role]?.fit, dk = di !== undefined ? F?.deskKind?.[di] : undefined; return !dk || !!(F?.workBy?.[dk] || F?.worksitBy?.[dk]); });
    } finally { cutLoading = false; }
  };
  // each house's own office and workers (the owner, 2026-12-18: "the office view need the inferior design different in
  // each kind of building, and the avatar need another kind of workers inside each type of building too ... more variant
  // to randomly display each time come into the office"): rooms/<style>-<v>.bin (the inside, variant v of 3) and
  // rooms/<style>-bots.bin (its 5 workers), loaded when the floor opens; a new variant at random on every visit
  const navOf: Record<string, Nav> = {}, spotsOf: Record<string, { desks: number[][]; rest: number[][]; ask: number[] }> = {};
  const roomPick: Record<string, number> = {}, roomFile: Record<string, Promise<void> | "ok"> = {};
  // PREVIEW (branch mh-people): each MPFB person's own joints and furniture fit, from the bots file ("rigs"); else RIG
  const rigsOf: Record<string, Record<string, Rig>> = {};
  let NOSHADOW = false; try { NOSHADOW = sessionStorage.getItem("aad.office.noshadow") === "1"; } catch { /* no storage */ }
  // PREVIEW check knob (branch mh-people): sessionStorage aad.office.near = the near plane (default 0.3), so the eye check can come
  // close enough to a face to read its pupils (the owner, 2026-12-31: "make the eyes with pupil too, last time I check eyes are pale")
  let NEAR0 = 0.3; try { const q = parseFloat(sessionStorage.getItem("aad.office.near") ?? ""); if (q > 0) NEAR0 = q; } catch { /* no storage */ }
  const rigOf = (prefix: string, role: string): Rig => rigsOf[prefix.slice(0, -1)]?.[role] ?? RIG;
  let peopleNow: { role: string; x: number; y: number; z: number; face: number; k: number; h: number; state: string; dz: number; th: number }[] = [];   // the HQ check reads it
  const loadRoom = (name: string) => {
    if (roomFile[name]) return roomFile[name] === "ok" ? Promise.resolve() : roomFile[name] as Promise<void>;
    const p = Promise.all([fetch(base + "rooms/" + name + ".json").then((r) => r.json()), fetch(base + "rooms/" + name + ".bin").then((r) => r.arrayBuffer())])
      .then(([rm, rb]) => { if (rm.nav) navOf[name] = rm.nav; if (rm.spots) spotsOf[name] = rm.spots; if (rm.rigs) { rigsOf[name] = rm.rigs;   // the check: every person who may rest has a finite rest pose (a NaN pose is a page error)
        for (const [role, R] of Object.entries(rm.rigs as Record<string, Rig>)) { if (!Number.isFinite(R.seat)) continue; const P = poseOf("rest", 0, 0, 0, R); if ([P.dz, ...P.ua, ...P.fa, ...P.th, ...P.sh].some((v) => !Number.isFinite(v))) setTimeout(() => { throw new Error(`rest pose NaN: ${name} ${role}`); }); } } for (const m of rm.meshes) id[name + "|" + m.name] = eng.add_mesh(new Uint8Array(rb, m.v0, m.nv * 24), new Uint32Array(rb, rm.vbytes + m.i0, m.ni)); roomFile[name] = "ok"; })
      .catch(() => { delete roomFile[name]; });
    roomFile[name] = p; return p;
  };
  const pickRoom = (style: string) => { const was = roomPick[style]; let v = Math.floor(Math.random() * 3); if (v === was) v = (v + 1 + Math.floor(Math.random() * 2)) % 3;
    roomPick[style] = v; st.canvas.dataset.room = `${style}-${v}`; // read by the floor checks
    void loadRoom(`${style}-${v}`); void loadRoom(`${style}-bots`); };
  const R = man.rings, RC = FREE ? R.inner + 0.5 : R.outer;   // RC: the radius nothing of the grown land may stand inside

  // ---- houses: each project on its slot of the ring (its own house where the city has it, else the next free slot) ----
  let T = towers;
  // Past the 9 ring houses the town grows (the owner, 2026-12-22: "E. Grown streets (recommended)", "A. Fixed (recommended)"):
  // the next project takes the next place on the grown streets (grow.ts), in the order the places were made, so every
  // project has a house, the town is the same on every open, and a new project never moves an older one.
  const G = man.grow;
  const slots = FREE ? [] : [...man.houses.map((h) => ({ x: h.x, y: h.y, style: h.id })), ...(G ? [] : man.extra_slots.map(([x, y]) => ({ x, y, style: "" })))];
  // Houses far apart (the owner, 2026-12-27: "I need the building to move far from each other more because now the tag is
  // too dense in one area"): on the island city the projects no longer fill the grown places nearest the plaza first; they
  // take the laid-out places (TOWNN, 40) in a fixed far-first order: each next house goes to the free place farthest from
  // every house before it. The order is the same on every open and a new project never moves an older one (the rule of
  // "A. Fixed"); past those places the next ones follow in the order they were made.
  let grownN = 0, usedG: number[] = [];
  const spread = (() => { if (!G || !FREE) return null; const pool = Math.min(G.slots.length, TOWNN || 40), o = [0];
    while (o.length < pool) { let bi = -1, bd = -1; for (let i = 0; i < pool; i++) { if (o.includes(i)) continue; const d = Math.min(...o.map((j) => Math.hypot(G.slots[i][0] - G.slots[j][0], G.slots[i][1] - G.slots[j][1]))); if (d > bd) { bd = d; bi = i; } } o.push(bi); }
    return o; })();
  const place = () => {
    const used = new Set<number>(), at: { t: TownTower; style: string; x: number; y: number }[] = []; let g = 0; usedG = [];
    const own = (t: TownTower, i: number) => { const n = t.slot ?? i; return spread && n < spread.length ? spread[n] : n; };
    // a place per project; past the last place (120) a house takes one an archived project left
    const held = new Set(FREE ? T.map(own) : []); let free = 0;
    T.forEach((t, i) => { const s = styleOf(t.id, t.slot ?? i), style = mesh["house:" + s] ? s : "core"; let k = slots.findIndex((q, j) => q.style === s && !used.has(j)); if (k < 0) k = slots.findIndex((_, j) => !used.has(j));
      if (k >= 0) { used.add(k); at.push({ t, style, x: slots[k].x, y: slots[k].y }); return; }
      let gi = FREE ? own(t, i) : g; if (FREE && G && !G.slots[gi]) { while (held.has(free)) free++; gi = free++; }
      const q = G?.slots[gi]; if (!q) return; g++; usedG.push(gi); at.push({ t, style, x: q[0], y: q[1] }); });
    grownN = usedG.length ? Math.max(...usedG) + 1 : 0; return at;
  };
  let H = place();
  // the grown part: its streets and lots, how far the land outside the ring moves out (d), the map's half size
  const L = grownTown(G, Math.max(grownN, ship ? TOWNN : 0), R.outer, R.half), D = L.d, HALF = L.half, FK = HALF / R.half, Z = man.zones ?? {};
  const hLots = () => usedG.map((i) => L.lots[i]).filter(Boolean);   // the lots that hold a house (no bare lot: "no unused house")
  const zx = (z: string) => (Z[z]?.[0] ?? 0) * D, zy = (z: string) => (Z[z]?.[1] ?? 0) * D;
  const hall: Hall | undefined = man.hall ? { ...man.hall, x: man.hall.x + zx("out:east"), door: [man.hall.door[0] + zx("out:east"), man.hall.door[1]], gate: [man.hall.gate[0] + zx("out:east"), man.hall.gate[1]] } : undefined;
  // the UI/UX Hall watchtower (the owner, 2026-12-24: "same idea with the report, I want another "UI/UX Hall" goes default
  // with the dashboard", picks "B. Watchtower with a scanning beam", "A. Gothic beacon", "A. In the sea, off the west
  // coast"; 2026-12-25: "the UI/UX tower and hall is not here, apply it"): public/town3d/tower-A.bin (scripts/town/uxhall/
  // tower_kit.py, export_tower.py) on a rock islet off the island's west coast; its lamp head turns and its beam goes from
  // house to house, stopping only on a house whose project has an app with a UI (the project's apps, set by ux()). The
  // beam and the mark take the state's colour: red wall fails, green clear, grey not measured.
  // Knobs for the checks (sessionStorage): aad.office.uxk = the tower's scale, aad.office.uxg = the beam's strength,
  // aad.office.uxapps = the apps forced as JSON {project id: {app, fails}}, aad.office.uxat, uxang, uxoff = its place.
  type UxApp = { app: string; fails: number | null };
  let tower: { lamp: number[]; top: number; ray: number } | null = null, UXA: Record<string, UxApp> = {}, UXF = false, UTK = "A", UXK = 1, UXG = 1;
  try { UTK = sessionStorage.getItem("aad.office.uxtower") || "A"; UXK = Number(sessionStorage.getItem("aad.office.uxk")) || 1; UXG = Number(sessionStorage.getItem("aad.office.uxg")) || 1; const f = sessionStorage.getItem("aad.office.uxapps"); if (f) { UXA = JSON.parse(f); UXF = true; } } catch { /* no storage */ }
  try { const [tm, tb] = await Promise.all([fetch(base + "tower-" + UTK + ".json").then((r) => (r.ok ? r.json() : null)), fetch(base + "tower-" + UTK + ".bin").then((r) => (r.ok ? r.arrayBuffer() : null))]);
    if (tm && tb) { for (const m of tm.meshes) id[m.name] = eng.add_mesh(new Uint8Array(tb, m.v0, m.nv * 24), new Uint32Array(tb, tm.vbytes + m.i0, m.ni)); tower = tm; } } catch { /* no tower in this build */ }
  const uxFx = (eng as unknown as { add_mesh_fx?: (v: Uint8Array, i: Uint32Array) => number }).add_mesh_fx?.bind(eng);
  const uxMk = (m: { v: Uint8Array; i: Uint32Array }) => (tower && uxFx ? uxFx(m.v, m.i) : undefined);
  const uxShaft = uxMk(uxBeam(0.1, 1, 1.0, 0.22, 0.06)), uxCore = uxMk(uxBeam(0.05, 0.3, 1.6, 0.3, 0.2)), uxMark = uxMk(uxRing());
  const TW = { x: -17.3 + zx("out:river"), y: 8 + zy("out:river"), hold: null as number | null, on: "", state: "", yaw: 0, dirty: true, tag: null as HTMLElement | null, mark: null as HTMLElement | null };
  const UXM = new Array<number>(16).fill(0);
  const uxStops = () => H.filter((h) => UXA[h.t.id]).sort((a, b) => Math.atan2(a.y - TW.y, a.x - TW.x) - Math.atan2(b.y - TW.y, b.x - TW.x));
  // the gate hall inside the tower (the owner, 2026-12-24: inside "B. One gate per rule", note "the UI/UX Hall working unit
  // is the individual app/project which has UI UX, even the dashboard still count as one."; he accepted: avatars stand at
  // the gate of their worst wall, an app with 0 wall fails stands in the clear court, "A. Waiting mats by the door";
  // 2026-12-25: "the UI/UX tower and hall is not here, apply it", "B. Build and push straight"): public/town3d/uxhall.bin +
  // .json (scripts/town/uxhall/gate_kit.py, export_gate.py), read the first time the camera flies into the tower. The
  // tower is cut off above its rock (all above goes, as in a house and in the ship) and the round hall stands there on
  // its drum: 4 wall gates, 13 stands of the scored rules, the leader on the dais before the rules board, the clear
  // court round the dais, the waiting mats by the door. The wall's far pieces stand whole, the near ones low.
  // Knob for the checks (sessionStorage): aad.office.uxhall = the apps forced as JSON [{pid, app, walls, by, taps}].
  type UxHallApp = { pid: string; app: string; walls: number | null; by?: Record<string, number>; taps?: number | null };
  type UxMan = { vbytes: number; meshes: { name: string; v0: number; nv: number; i0: number; ni: number }[]; r: number; out: number; wh: number; pk: number; door: number; sect: number; drum: number; gate_r: number; stand_r: number;
    gates: [string, number][]; stands: [string, number][]; leader: number[]; tile: number[]; lamps: number[][] };
  let uxMan: UxMan | null = null, uxFile: Promise<void> | null = null, UXL: UxHallApp[] = [], UXLF = false, uxTapCb: (() => void) | null = null, uxAskCb: (() => void) | null = null, uxAppCb: ((pid: string) => void) | null = null;
  try { const f = sessionStorage.getItem("aad.office.uxhall"); if (f) { UXL = JSON.parse(f); UXLF = true; } } catch { /* no storage */ }
  const UXHK = 0.6, UXHZ = 0.98, UXCUT = 0.63, UXYAW = Math.PI / 2;   // the hall's scale, its floor's height, the tower's cut (just above the rock's grass), the door to the town
  const loadUxHall = () => uxFile ??= Promise.all([fetch(base + "uxhall.json").then((r) => r.json()), fetch(base + "uxhall.bin").then((r) => r.arrayBuffer())])
    .then(([um, ub]: [UxMan, ArrayBuffer]) => { for (const m of um.meshes) id["uxhall|" + m.name] = eng.add_mesh(new Uint8Array(ub, m.v0, m.nv * 24), new Uint32Array(ub, um.vbytes + m.i0, m.ni)); uxMan = um; lampKey = ""; })
    .catch(() => { uxFile = null; });
  // the rules' short names (cc/dashboard/UX_RULES.md): the 4 walls and the 13 scored rules
  const UXN: Record<string, string> = { W1: "Contrast 4.5:1", W2: "No cut text", W3: "Font size", W4: "Fits 390 px", S1: "Tap size 24 px", S2: "Border contrast 3:1", S3: "Line height 1.5", S4: "Focus visible", S5: "Hover pop-ups",
    S6: "Board attention", S7: "Sections fold", S8: "Charts complete", S9: "Phone text box", S10: "Phone file link", S11: "Rare on 2nd screen", S12: "First words", S13: "One job one screen" };
  const UXC = { fail: [1, 0.23, 0.19], clear: [0.21, 0.82, 0.5], none: [0.55, 0.59, 0.64] } as const, UXCS = { fail: "#ff6b5e", clear: "#6fe08a", none: "#b8bfc9" } as const;
  type UxSt = "fail" | "clear" | "none";
  /** the hall's state from its apps: each gate and stand, and where each app stands (a gate, the court, a mat, the carpet) */
  const uxState = () => { const rule: Record<string, { st: UxSt; n: number; apps: number }> = {};
    for (const w of ["W1", "W2", "W3", "W4"]) { const f = UXL.reduce((a, x) => a + (x.by?.[w] ?? 0), 0), fa = UXL.filter((x) => (x.by?.[w] ?? 0) > 0).length, m = UXL.filter((x) => x.walls === 0 || (x.walls !== null && x.by)).length;
      rule[w] = { st: f > 0 ? "fail" : m > 0 ? "clear" : "none", n: f, apps: fa }; }
    for (let k = 1; k <= 13; k++) rule["S" + k] = { st: "none", n: 0, apps: 0 };
    { const t = UXL.filter((x) => typeof x.taps === "number"), f = t.reduce((a, x) => a + (x.taps ?? 0), 0); if (t.length) rule.S1 = { st: f > 0 ? "fail" : "clear", n: f, apps: t.filter((x) => (x.taps ?? 0) > 0).length }; }
    const at = UXL.map((x) => { if (x.walls === null) return "wait"; if (x.walls === 0) return "clear"; const b = Object.entries(x.by ?? {}).filter(([k, v]) => /^W[1-4]$/.test(k) && v > 0).sort((p, q) => q[1] - p[1] || (p[0] < q[0] ? -1 : 1)); return b.length ? b[0][0] : "carpet"; });
    return { rule, at }; };
  let uxS = uxState(), uxDirty = true;
  // PREVIEW island: the coast as a radius for each of 360 directions. A wavy base (bays and headlands), pushed out
  // where the land must hold something (the fair, the park, the sports field, the playground, the hall, every street
  // end, the ends of the roads out), smoothed; the west side stays a straight shore beside the river and harbour.
  const ISL = !!ship && TOWNN > 0 && id["isl:hill"] !== undefined, CN = 360, coast = new Float32Array(CN);
  const ZB = [[9.3 + D, 9.6 + D, 19.5 + D, 19.5 + D], [-16.2 - D, -18.8 - D, -8.6 - D, -9.2 - D], [9.4 + D, -16.2 - D, 16.2 + D, -11.6 - D], [-3.6, 15.2 + D, 1.9, 19.5 + D], [15.2 + D, -4.6, 19.5 + D, -1.1]];
  if (ISL) { const kk = HALF / 44.7, must: number[][] = [];
    for (const q of ZB) must.push([q[0], q[1], 4], [q[2], q[1], 4], [q[2], q[3], 4], [q[0], q[3], 4]);
    for (const sg of L.segs) must.push([sg.x1, sg.y1, 6]); must.push([HALF + 0.6, 0, 3], [0, HALF + 0.6, 3], [0, -HALF - 0.6, 3]);
    for (let i = 0; i < CN; i++) { const a = i * 2 * Math.PI / CN; let r = kk * (64 + 3.8 * Math.sin(3 * a + 1) + 2.8 * Math.sin(5 * a + 2.3) + 1.7 * Math.sin(8 * a + 0.7) + 0.9 * Math.sin(13 * a + 4));
      for (const [x, y, pad] of must) { const rho = Math.hypot(x, y) + pad; let da = Math.abs(a - Math.atan2(y, x)); if (da > Math.PI) da = 2 * Math.PI - da; if (rho > r) r += (rho - r) * Math.exp(-Math.pow(da / 0.2, 2)); }
      coast[i] = r; }
    for (let q = 0; q < 3; q++) { const c = coast.slice(); for (let i = 0; i < CN; i++) coast[i] = (c[(i + CN - 2) % CN] + c[(i + CN - 1) % CN] + c[i] * 2 + c[(i + 1) % CN] + c[(i + 2) % CN]) / 6; }
    for (let i = 0; i < CN; i++) { const c = Math.cos(i * 2 * Math.PI / CN); const a = i * 2 * Math.PI / CN; if (c < -0.05) coast[i] = Math.min(coast[i], (HALF + 5.5 + 3 * Math.sin(3.3 * a) + 2 * Math.sin(7 * a + 1)) / -c); } }
  const coastAt = (a: number) => { const f = ((a / (2 * Math.PI)) % 1 + 1) % 1 * CN, i = Math.floor(f), u = f - i; return coast[i % CN] * (1 - u) + coast[(i + 1) % CN] * u; };
  const inland = (x: number, y: number, m = 0) => Math.hypot(x, y) < coastAt(Math.atan2(y, x)) - m;
  const ISLR = ISL ? Math.max(...coast) : HALF;
  let UXAT = "coast", UXANG = 180, UXOFF = 5; try { UXAT = sessionStorage.getItem("aad.office.uxat") || "coast"; UXANG = Number(sessionStorage.getItem("aad.office.uxang") ?? 180); UXOFF = Number(sessionStorage.getItem("aad.office.uxoff") ?? 5); } catch { /* no storage */ }
  if (ISL && UXAT === "coast") { const a = UXANG * Math.PI / 180, r = coastAt(a) + UXOFF; TW.x = Math.cos(a) * r; TW.y = Math.sin(a) * r; }   // UI/UX Hall: off the coast
  // the land (grass to the coast), the beach that slopes into the sea, a band of pale shallow water round it
  let islGrass: number | undefined, islSand: number | undefined, islShal: number | undefined;
  if (ISL) { const G0 = [0.612, 0.8, 0.471], SA = [0.91, 0.84, 0.66], gv: number[][] = [[0, 0, 0, 0, 0, 1, ...G0, 0]], gi: number[] = [], sv: number[][] = [], si: number[] = [], wv: number[][] = [], wi: number[] = [];
    for (let i = 0; i < CN; i++) { const a = i * 2 * Math.PI / CN, c = Math.cos(a), sn = Math.sin(a), r = coast[i], j = (i + 1) % CN;
      gv.push([c * r, sn * r, 0, 0, 0, 1, ...G0, 0]); gi.push(0, 1 + i, 1 + j);
      sv.push([c * (r - 0.5), sn * (r - 0.5), 0.006, 0, 0, 1, ...SA, 0], [c * (r + 0.6), sn * (r + 0.6), -0.05, c * 0.1, sn * 0.1, 0.99, ...SA, 0], [c * (r + 4.2), sn * (r + 4.2), -0.6, c * 0.15, sn * 0.15, 0.98, ...SA, 0]);
      si.push(3 * i, 3 * j, 3 * j + 1, 3 * i, 3 * j + 1, 3 * i + 1, 3 * i + 1, 3 * j + 1, 3 * j + 2, 3 * i + 1, 3 * j + 2, 3 * i + 2);
      wv.push([c * (r + 0.9), sn * (r + 0.9), 0, 0, 0, 1, 0.42, 0.82, 0.86, 0], [c * (r + 8.5), sn * (r + 8.5), 0, 0, 0, 1, 0.2, 0.55, 0.8, 0]); wi.push(2 * i, 2 * j, 2 * j + 1, 2 * i, 2 * j + 1, 2 * i + 1); }
    const g = rawMesh(gv, gi, 0.95, 0), sa = rawMesh(sv, si, 0.95, 0), sh = rawMesh(wv, wi, 0.08, 1); islGrass = eng.add_mesh(g.v, g.i); islSand = eng.add_mesh(sa.v, sa.i); islShal = eng.add_mesh(sh.v, sh.i); }
  const terr = ISL ? [0, 1].map((k) => { const m = terrainMesh(k); return eng.add_mesh(m.v, m.i); }) : [];
  // things that move on and round the island: 0 windmill sails, 1 turbine rotor, 2 sailing boat, 3 hot air balloon
  let propN = 0; const SPOTS: { n: string; x: number; y: number }[] = [];
  const DYN: { k: number; x: number; y: number; rz: number; ph: number; r: number; w: number; z: number }[] = [];

  // ---- camera: target, turn (yaw), tilt (pitch), distance ----
  const hr = new Date().getHours();
  const view = { tx: 0, ty: 0, tz: 0.8, yaw: -Math.PI / 4, pitch: 0.7, dist: 30, to: -Math.PI / 4, spin: null as null | { from: number; to: number; t0: number },
    tod: (hr >= 6 && hr < 18 ? "noon" : "night") as Tod, wx: "clear" as Wx, aspect: VW / VH };
  // drag, pan and zoom move a goal; each frame eases the view to it, so mouse events that come out of step with the
  // frames never jerk the camera (the owner, 2026-12-18: "the town view got shuttering effect when drag and rotate")
  const goal = { tx: view.tx, ty: view.ty, yaw: view.yaw, pitch: view.pitch, dist: view.dist };
  const syncGoal = () => { goal.tx = view.tx; goal.ty = view.ty; goal.yaw = view.yaw; goal.pitch = view.pitch; goal.dist = view.dist; };
  let lastNow = 0;
  const HOME = { tx: 0, ty: 0, tz: 0.8, pitch: 0.7, dist: 30 }, WHOLE = { tx: 0, ty: 0, tz: 0, pitch: 0.9, dist: 58 * FK * (ISL ? ISLR / HALF * 0.82 : 1) }, FAR = Math.max(400, 170 * FK);
  const BK = Math.max(1, HALF / 27.29);   // PREVIEW: how much wider the land is than today's (27.29 half size with 10 projects)
  if (ship) { Object.assign(HOME, { tz: 8, pitch: 0.47, dist: 54 * BK }); Object.assign(view, { tz: 8, pitch: 0.47, dist: 54 * BK }); syncGoal(); SHIP.r = 11 * BK; SHIP.z = 8 + 10.5 * SHIPK;
    SHIP.x = SHIP.r; SHIP.y = 0; SHIP.yaw = Math.PI / 2; }   // where its circle starts: a reload in its hall aims the camera before the first frame
    // PREVIEW: the wider home view (the owner: "B. Wider home view")
  // levels in one world (the owner, 2026-12-18: "zoom in will match the style and no glitch for user to see"): the town,
  // the street in front of a house (its approved front stands on the page over it, "B. Approved front, live town behind"),
  // and the house's floor cut open ("B. Near walls low"); a move between them is one camera flight
  type Cam = { tx: number; ty: number; tz: number; yaw: number; pitch: number; dist: number };
  // the open floor: n of N (1 = ground); the top floor (n = N, or none given) is the prebuilt roof-off cut
  let focus: { kind: "town" | "street" | "cut" | "ship" | "ux"; id: string; n?: number; N?: number } = { kind: "town", id: "" };
  // line: the eye goes on one straight line at one heading, no turn (the owner, 2026-12-18: "I want the camera view zoom
  // directly into the building then the floor list will show up as the details, not rotate then zoom")
  let fly: { from: Cam; to: Cam; t0: number; ms: number; line: boolean } | null = null, flyU = 1, townCam: Cam | null = null;
  let landCb: ((kind: string, id: string) => void) | null = null, landT = 0;
  // the floor rows ride on the live 3D house (the owner's pick 2026-12-18: "A. The 3D house carries the floor rows"):
  // each style's body, where its floors sit (z0 to z1, its walls: a box hx x hy or round r); measured from build_styles.py.
  // core has real storeys: 13 to 2.036, then the setback (0.15 in) to 3.433, its top storey 0.45 tall for the office
  const BODY: Record<string, { z0: number; z1: number; hx: number; hy: number; round?: boolean; set?: [number, number] }> = {
    core: { z0: 0.03, z1: 3.433, hx: 1.71, hy: 1.71, set: [2.036, 0.15] }, hayaku: { z0: 0.06, z1: 0.9, hx: 1.05, hy: 1.05, round: true },
    choinao: { z0: 0.2, z1: 1.22, hx: 1.11, hy: 1.11 }, phetho: { z0: 0.06, z1: 0.88, hx: 1.31, hy: 1.31 }, doantau: { z0: 0.1, z1: 0.74, hx: 1.26, hy: 0.7 },
    toangtown: { z0: 0.05, z1: 0.78, hx: 1.36, hy: 1.36 }, falling: { z0: 0.12, z1: 0.98, hx: 1.36, hy: 1.36 }, kpi: { z0: 0.2, z1: 0.92, hx: 1.11, hy: 1.06 },
    ivss: { z0: 0.5, z1: 1.98, hx: 0.32, hy: 0.32, round: true } };
  // the bigger houses of the free style city (the owner, 2026-12-24: "both"): every body size grows with the house (HK)
  if (HK !== 1) for (const b of Object.values(BODY)) { b.z0 *= HK; b.z1 *= HK; b.hx *= HK; b.hy *= HK; if (b.set) b.set = [b.set[0] * HK, b.set[1] * HK]; }
  // a lower floor opened in place (the owner, 2026-12-18: "when click the list on which floor will need to open the office
  // in that floor", picked "A. Cut at the picked floor"): the house as the town draws it, all above floor n's band cut off
  // in the shader (the same bands the floor rows' leaders point at), the two walls nearest the camera cut low; the floor
  // plate on the band's floor; the office at the scale that fits the band's walls (cut_floor.py: half size 1.13, wall 0.07). The top floor keeps the prebuilt cut (roof off, known parts whole).
  type Open = { top: boolean; zf: number; k: number; rx: number; ry: number; z0?: number; z1?: number; low?: number; hx?: number; hy?: number; round?: boolean };
  const LOTZ = 0.03; // the lot plinth under every house (ring_preview lot_house): a ground floor stands on it, not under it
  const openOf = (h: { t: TownTower; style: string }): Open => {
    const top = (): Open => { const st = cut && cut.man.floor[h.style] !== undefined ? h.style : "core", [k, rx, ry] = cut?.man.room?.[st] ?? [1, 0, 0];
      const zc = cut?.man.floor[st]; return { top: true, zf: zc !== undefined ? zc * HK : (BODY[h.style] ?? BODY.core).z1 * 0.9, k: k * HK, rx: rx * HK, ry: ry * HK }; };
    const n = focus.id === h.t.id ? focus.n : undefined, N = focus.N ?? 0;
    if (!n || !N || n >= N) return top();
    const b = BODY[h.style] ?? BODY.core, z0 = b.z0 + (b.z1 - b.z0) * (n - 1) / N, z1 = b.z0 + (b.z1 - b.z0) * n / N, zm = (z0 + z1) / 2;
    const ins = b.set && zm > b.set[0] ? b.set[1] : 0, hx = b.hx - ins - 0.07 * HK, hy = b.hy - ins - 0.07 * HK;
    // the office fills the floor's walls like the top floor's (at most its scale 1): nothing stands above the cut, so a short
    // storey (core: 21 bands of 0.16) never shrinks it (the owner, 2026-12-18: "display the office with full size")
    const k = Math.round(Math.min(1, (Math.min(hx, hy) / HK - 0.03) / (1.13 * (b.round ? 1.33 : 1))) * 1000) / 1000 * HK;
    return { top: false, zf: Math.max(z0, LOTZ) + 0.015, k, rx: 0, ry: 0, z0, z1, low: z0 + Math.min(0.2 * HK, 0.25 * (z1 - z0)), hx, hy, round: b.round };
  };
  const camNow = (): Cam => ({ tx: view.tx, ty: view.ty, tz: view.tz, yaw: view.yaw, pitch: view.pitch, dist: view.dist });
  const flyTo = (to: Cam, ms = 900, line = false) => { const from = camNow(); const d = ((to.yaw - from.yaw + Math.PI) % (2 * Math.PI) + 2 * Math.PI) % (2 * Math.PI) - Math.PI;
    fly = { from, to: { ...to, yaw: from.yaw + d }, t0: performance.now(), ms, line }; flyU = 0; landT = 0; view.spin = null; };
  const offOf = (c: Cam): V3 => [c.dist * Math.cos(c.pitch) * Math.cos(c.yaw), c.dist * Math.cos(c.pitch) * Math.sin(c.yaw), c.dist * Math.sin(c.pitch)];
  const eyeOf = (): V3 => [view.tx + view.dist * Math.cos(view.pitch) * Math.cos(view.yaw), view.ty + view.dist * Math.cos(view.pitch) * Math.sin(view.yaw), view.tz + view.dist * Math.sin(view.pitch)];
  let VP: number[] = [], lensY = 0;   // lensY: how far the picture is moved up (+) or down (-) on the canvas, in clip units
  const proj = (p: V3) => { const c = xf(VP, [...p, 1]); return c[3] <= 0.01 ? null : [(c[0] / c[3] * 0.5 + 0.5) * VW, (0.5 - c[1] / c[3] * 0.5) * VH]; };
  /** the ray under a point of the view (1280 x 720 units) */
  const ray = (vx: number, vy: number) => {
    const e = eyeOf(), f = norm(sub([view.tx, view.ty, view.tz], e)), r = norm(cross(f, [0, 0, 1])), u = cross(r, f), t = Math.tan(FOV / 2);
    const nx = (vx / VW) * 2 - 1, ny = 1 - (vy / VH) * 2 - lensY;
    return { o: e, d: norm([f[0] + r[0] * nx * t * view.aspect + u[0] * ny * t, f[1] + r[1] * nx * t * view.aspect + u[1] * ny * t, f[2] + r[2] * nx * t * view.aspect + u[2] * ny * t] as V3) };
  };
  const ground = (vx: number, vy: number): V3 | null => { const { o, d } = ray(vx, vy); if (d[2] > -1e-3) return null; const s = -o[2] / d[2]; return [o[0] + d[0] * s, o[1] + d[1] * s, 0]; };
  // a box narrower than 16 : 9 (a phone, a tall column) backs the camera off so the town keeps its width (capped at 2.4x)
  const wide = () => { const c = st.canvas, a = c.clientWidth && c.clientHeight ? c.clientWidth / c.clientHeight : VW / VH; return Math.min(2.4, Math.max(1, VW / VH / a)); };
  const clampCam = (c: { tx: number; ty: number; pitch: number; dist: number }) => {
    if (focus.kind === "cut") { c.pitch = Math.max(0.35, Math.min(1.5, c.pitch)); c.dist = Math.max(1.2, Math.min(12 * wide(), c.dist)); return; }
    if (focus.kind === "ship") { c.pitch = Math.max(0.3, Math.min(1.5, c.pitch)); c.dist = Math.max(3, Math.min(160, c.dist)); return; }   // 160: two halls in a row, seen whole along their length on a small screen
    if (focus.kind === "ux") { c.pitch = Math.max(0.3, Math.min(1.5, c.pitch)); c.dist = Math.max(1.5, Math.min(60, c.dist)); return; }
    if (focus.kind === "street") return;
    c.pitch = Math.max(0.14, Math.min(1.53, c.pitch)); c.dist = Math.max(7, Math.min(Math.max(115, 64 * FK) * wide(), c.dist));
    const lim = HALF; c.tx = Math.max(-lim, Math.min(lim, c.tx)); c.ty = Math.max(-lim, Math.min(lim, c.ty)); };
  const clampView = () => clampCam(view), clampGoal = () => clampCam(goal);

  // ---- light: noon and night ----
  const SUN = norm([-0.656, -0.349, 0.669]);
  const lights = () => {
    const out: number[] = [];
    if (view.tod !== "night") return out;
    man.lights.forEach((l, i) => { const c = hex(l[4]), z = man.light_zone?.[i] ?? ""; out.push(l[0] + zx(z), l[1] + zy(z), l[2], Math.min(6, 1.0 + Math.sqrt(l[3]) * 0.4), c[0], c[1], c[2], Math.min(1.1, 0.3 + l[3] / 250)); });
    H.forEach((h) => { if (h.t.floors.some((f) => f.working > 0)) out.push(h.x, h.y, 1.4, 3.5, 1, 0.72, 0.38, 0.5); });
    // the grown streets' lamps (the same lamp as the ring's), after the old town's lights: past 64 lights they go first
    if (G) { const [lz, le, lc] = G.lamp, c = hex(lc); for (const p of L.lamps) out.push(p.x, p.y, lz, Math.min(6, 1.0 + Math.sqrt(le) * 0.4), c[0], c[1], c[2], Math.min(1.1, 0.3 + le / 250)); }
    // the open floor's own ceiling lamps, first so they always fit
    const ch = cut && focus.kind === "cut" ? H.find((h) => h.t.id === focus.id) : undefined;
    if (ch && cut) { const { zf, k, rx, ry } = openOf(ch);
      for (const [dx, dy] of [[-0.6, -0.45], [-0.6, 0.45], [0.15, 0], [0.95, 0]]) out.unshift(ch.x + rx + dx * k, ch.y + ry + dy * k, zf + 0.55 * k, 1.3 * k, 1, 0.86, 0.66, 0.9); }
    // the ship's hall, lit by its own lamps while the camera is inside (the ship is held still then)
    if (focus.kind === "ship" && hallMan) { const c = Math.cos(SHIP.yaw), sn = Math.sin(SHIP.yaw);
      for (const Mh of hallMan.hall2 ? [hallMan as HallPart, hallMan.hall2] : [hallMan as HallPart]) { const A = Mh.at, cw = Math.cos(Mh.yaw ?? 0), sw = Math.sin(Mh.yaw ?? 0);
        for (const l of Mh.lamps) { const lx = A[0] + cw * l[0] - sw * l[1], ly = A[1] + sw * l[0] + cw * l[1]; out.unshift(SHIP.x + c * lx - sn * ly, SHIP.y + sn * lx + c * ly, SHIP.z + A[2] + l[2], l[3], l[4], l[5], l[6], l[7]); } } }
    // the UI/UX gate hall, lit by its fire bowls and fill lamps while the camera is inside; each gate glows in its state's colour
    if (focus.kind === "ux" && uxMan) { const c = Math.cos(UXYAW), sn = Math.sin(UXYAW), K = UXHK;
      for (const l of uxMan.lamps) out.unshift(TW.x + K * (c * l[0] - sn * l[1]), TW.y + K * (sn * l[0] + c * l[1]), UXHZ + K * l[2], l[3] * K * 1.3, l[4], l[5], l[6], l[7]);
      for (const [w, a] of uxMan.gates) { const g = a * Math.PI / 180 + UXYAW, col = UXC[uxS.rule[w].st]; out.unshift(TW.x + K * 2.3 * Math.cos(g), TW.y + K * 2.3 * Math.sin(g), UXHZ + K * 1.2, 1.3, col[0], col[1], col[2], 0.5); } }
    return out.slice(0, 64 * 8);
  };
  // the camera block for the engine (mesh.wgsl U), one buffer for the whole run: 56 floats of camera and sun, 64 lamps,
  // then the lamp grid (32 x 32 cells over the town, each with the lamps whose reach touches it, at most 8, as bytes)
  const LAMP0 = 56, GRID0 = LAMP0 + 512, CELL0 = GRID0 + 4, GN = 32, CAM = new Float32Array(CELL0 + GN * GN * 2), CAMU = new Uint32Array(CAM.buffer);
  let lampKey = "", lampN = 0, lampDrop = 0;
  const lampGrid = () => {
    const key = view.tod + focus.kind + focus.id + ":" + (focus.n ?? "") + (cut ? 1 : 0) + H.map((h) => (h.t.floors.some((f) => f.working > 0) ? 1 : 0)).join("");
    if (key === lampKey) return; lampKey = key;
    const L = lights(); lampN = L.length / 8; CAM.fill(0, LAMP0, GRID0); CAM.set(L, LAMP0);
    const x0 = -HALF - 1, cs = (2 * HALF + 2) / GN; CAM[GRID0] = x0; CAM[GRID0 + 1] = x0; CAM[GRID0 + 2] = cs; CAM[GRID0 + 3] = GN;
    CAMU.fill(0xffffffff, CELL0); lampDrop = 0;
    for (let cy = 0; cy < GN; cy++) for (let cx = 0; cx < GN; cx++) {
      const bx = x0 + cx * cs, by = x0 + cy * cs, near: [number, number][] = [];
      for (let k = 0; k < lampN; k++) { const lx = L[k * 8], ly = L[k * 8 + 1], r = L[k * 8 + 3];
        const dx = Math.max(bx - lx, 0, lx - bx - cs), dy = Math.max(by - ly, 0, ly - by - cs); if (dx * dx + dy * dy < r * r) near.push([k, L[k * 8 + 7]]); }
      // more than 8 in one cell: keep the 8 brightest (counted in lampDrop, 0 on the city v3 layout)
      if (near.length > 8) { lampDrop++; near.sort((a, b) => b[1] - a[1]); near.length = 8; }
      near.forEach(([k], j) => { const w = CELL0 + (cy * GN + cx) * 2 + (j >> 2), sh = (j & 3) * 8; CAMU[w] = (CAMU[w] & ~(255 << sh)) | (k << sh); });
    }
  };
  // the sun's shadow map covers the whole map: it widens with a grown town
  const shadowVP = (() => { const c: V3 = [0, 0, 0], e: V3 = [SUN[0] * 60 * FK, SUN[1] * 60 * FK, SUN[2] * 60 * FK]; return mul(ortho(27 * FK, 1, 130 * FK), look(e, c, [0, 0, 1])); })();

  // ---- what moves ----
  const fr = (v: number) => v - Math.floor(v);
  const cars = man.cars.map((c, k) => {
    const r = Math.hypot(c.x, c.y), th = Math.atan2(c.y, c.x), kind = Math.abs(r - (R.outer + 0.4)) < 0.5 ? "outer" : Math.abs(r - (R.inner - 0.4)) < 0.5 ? "inner" : "ave";
    return { ...c, r, th, kind, mesh: id[`car:${c.col}:${c.bus ? 1 : 0}`], sp: (c.bus ? 0.9 : 1.4) * (0.8 + 0.4 * fr(Math.sin(k * 7.3) * 99)), ph: k * 1.7 };
  });
  const robots = man.robots.map((p, k) => ({ x: p[0], y: p[1], ph: k * 2.1, r: 0.25 + 0.2 * fr(Math.sin(k * 3.1) * 77) }));
  // sessions with no plan (freeWalk.ts): the live ones walk the sidewalks as people (the Company tower's own family,
  // loaded the first time one walks), an ended one walks into the Free work hall (the owner, 2026-12-19)
  const walk = hall ? (FREE ? makeWalk([], hall, chainsOf(L.segs), WALK.inner) : makeWalk(avenuesOf(man.houses), hall, chainsOf(L.segs))) : null, WK = 0.9, LOOKS = ["PO", "Leader", "Dev", "DBA", "QA"];
  let freeTags: Record<string, HTMLElement | null> = {}, hallTag: HTMLElement | null = null, freeLive = 0;
  let shipTag: HTMLElement | null = null, leaderTag: HTMLElement | null = null;
  // the hall now (for the tags and the checks): where each project's avatar's head is, the leader's, which walls stand whole
  // zones on the canvas in view units, read from the page twice a second: the open ask box (a name it covers is hidden)
  // and the order dock (on a phone no dot, name or walker tag stands on it); the owner, 2026-12-25: "Hide covered names
  // while the box is open", "Add the dock to the phone keep-out zone"
  let coverZ: number[][] = [], dockZ: number[][] = [], cornerZ: number[][] = [], barZ: number[][] = [];
  let tagNear: { id: string; px: number; near: boolean; shown: boolean; waits: number; hover?: boolean }[] = [];   // the house tags' near rule now (the checks read it)
  // the mouse near a house shows its name, as a hover (the owner, 2026-12-30: "check the office view when mouse close to
  // building then the building name show up like hover, now this feature is missing"): the pointer's place (view units)
  // and the house its ray enters; with no house under it, the house whose axis (foot to roof) passes within HOVER_PX
  let hoverAt: number[] | null = null, hoverHit: string | null = null, hoverId = "";
  const HOVER_PX = 60;
  let hallAt: Record<string, V3> = {}, leaderAt: V3 | null = null, leaderFt: V3 | null = null, hallWalls = "", hallOver = 0, hallOnFloor = 0, hallQuad: number[][] | null = null, hallPer: number[] = [];
  // the avatars' feet, and the hall on screen (its top edge, its bottom edge, its middle, in view units): the names stand
  // in rows outside the hall, the far side's above it and the near side's below it, each with a leader to its avatar
  let hallFt: Record<string, V3> = {}, hallScr: { top: number; bot: number; mid: number; left: number; right: number; midx: number } | null = null;
  const smooth = (v: number) => { const c = Math.max(0, Math.min(1, v)); return c * c * (3 - 2 * c); };
  // the UI/UX gate hall now (for its tags and the checks): each app's head, the leader's, people standing, apps with no place
  let uxHead: V3[] = [], uxLead: V3 | null = null, uxLive = false, uxOver = 0;
  const uxAt3 = (lx: number, ly: number, lz: number): V3 => { const c = Math.cos(UXYAW), s = Math.sin(UXYAW); return [TW.x + UXHK * (c * lx - s * ly), TW.y + UXHK * (s * lx + c * ly), UXHZ + UXHK * lz]; };
  const UXT = { root: null as HTMLElement | null, rule: {} as Record<string, HTMLElement>, lead: null as HTMLElement | null, court: null as HTMLElement | null, app: [] as HTMLElement[], line: new Map<HTMLElement, SVGLineElement>(),
    shown: 0, hidden: 0, cross: 0, cols: false, dock: -1, corner: 76 };
  // instances: one growing buffer, written in place each frame
  let IB = new Float32Array(INST * 1024), iN = 0;
  const drops = Array.from({ length: 700 }, (_, i) => ({ x: fr(Math.sin(i * 12.9898) * 43758.5) * 2 - 1, y: fr(Math.sin(i * 78.233) * 24634.6) * 2 - 1, z: fr(Math.sin(i * 3.7) * 9173.1), s: 0.7 + fr(Math.sin(i * 1.3) * 5531.7) * 0.6 }));

  const carsByMesh = cars.filter((c) => !FREE || c.kind === "inner").sort((a, b) => a.mesh - b.mesh);   // free style: the ring road and the avenues are gone, their cars with them
  // ---- the grown town's still parts, made once: [mesh, 16 matrix floats] each (stretched unit blocks and prototypes from
  // the same builders as the old town). More ground round the old square, the four roads out and the river carried on to
  // the new edge, the streets (walk, road, centre dashes, a round joint at each end), the lots, lamps, and green ----
  let grownList: number[] = [], homes = () => {}; let greenN = 0, sandDisc: number | undefined;
  const islSandDisc = () => { if (sandDisc === undefined) { const m = slabMesh(true, [0xe8, 0xd6, 0xa8], 0.95); sandDisc = eng.add_mesh(m.v, m.i); } return sandDisc; };
  const add = (m: number | undefined, M: number[]) => { if (m !== undefined) grownList.push(m, ...M); };
  if (D > 0 && id["u:grass"] !== undefined) {
    const H0 = R.half, w = HALF - H0;
    if (!ISL) for (const [cx, cy, sx, sy] of [[-(H0 + HALF) / 2, 0, w, 2 * HALF], [(H0 + HALF) / 2, 0, w, 2 * HALF], [0, -(H0 + HALF) / 2, 2 * H0, w], [0, (H0 + HALF) / 2, 2 * H0, w]]) add(id["u:grass"], trsS(cx, cy, -0.3, 0, sx, sy, 0.3));
    for (let a = 0; a < 4; a++) { if (FREE && a % 2) continue;   // free style: one main street, west to east through the plaza
      const r0 = FREE ? R.inner : H0 + 0.6, ang = a * Math.PI / 2, r = (r0 + HALF + 0.6) / 2, len = HALF + 0.6 - r0; // the baked roads out end at half + 0.6
      add(id["u:walk"], trsS(Math.cos(ang) * r, Math.sin(ang) * r, 0, ang, len, 1.12, 0.008)); add(id["u:road"], trsS(Math.cos(ang) * r, Math.sin(ang) * r, 0, ang, len, 0.8, 0.01));
      if (FREE) for (let k = 0; k < Math.floor((len - 5) / 0.45); k++) { const q = r0 + 0.4 + k * 0.45; add(id["u:line"], trsS(Math.cos(ang) * q, Math.sin(ang) * q, 0, ang, 0.22, 0.04, 0.012)); } }
    for (const sg of [-1, 1]) { let ye = HALF;   // on the island the river runs on to the sea: to the last point of its line that is on land
      if (ISL) { ye = H0; while (ye < HALF + 40 && inland(-HALF + 1.7, sg * (ye + 0.5), 0.2)) ye += 0.5; }
      add(id["u:bank"], trsS(-HALF + 1.95, sg * (H0 + ye) / 2, 0, 0, 3.9, ye - H0, 0.012)); add(id["u:water"], trsS(-HALF + 1.7, sg * (H0 + ye) / 2, 0, 0, 3.4, ye - H0, 0.03)); }
    const walkRd = slab(true, [0xe6, 0xd9, 0xc4], 0.85), roadRd = slab(true, [0x8f, 0x85, 0x7b], 0.9);
    for (const s of L.segs) { const mx = (s.x0 + s.x1) / 2, my = (s.y0 + s.y1) / 2, ux = Math.cos(s.ang), uy = Math.sin(s.ang);
      add(id["u:walk"], trsS(mx, my, 0, s.ang, s.len, 1.12, 0.014)); add(id["u:road"], trsS(mx, my, 0, s.ang, s.len, 0.8, 0.016));
      add(walkRd, trsS(s.x1, s.y1, 0, 0, 0.56, 0.56, 0.014)); add(roadRd, trsS(s.x1, s.y1, 0, 0, 0.4, 0.4, 0.016));
      for (let k = 0; k < Math.floor(s.len / 0.45); k++) { const q = 0.2 + k * 0.45; add(id["u:line"], trsS(s.x0 + ux * q, s.y0 + uy * q, 0, s.ang, 0.22, 0.04, 0.018)); } }
    const lot = G?.lot ?? 1.75;
    for (const p of L.lamps) add(id.lamp, trs(p.x, p.y, 0));
    // where no tree may stand: the river, the rides, the park, the fields, the playground, the meadow benches, the hall
    const bx = (z: string, x0: number, y0: number, x1: number, y1: number) => [x0 + zx(z), y0 + zy(z), x1 + zx(z), y1 + zy(z)];
    const busy = [[-HALF - 1, -HALF - 1, -HALF + 4.4, HALF + 1], bx("out:fun", 9.3, 9.6, 99, 99), bx("out:park", -16.2, -18.8, -8.6, -9.2), bx("out:sport", 9.4, -16.2, 16.2, -11.6),
      bx("out:play", -3.6, 15.2, 1.9, 99), bx("out:east", 15.2, -4.6, 17.2, -1.1), ...(hall ? [[hall.x - hall.lot - 0.6, hall.y - hall.lot - 1.2, hall.x + hall.lot + 0.6, hall.y + hall.lot + 0.6]] : [])];
    const TREES = ["tree:0:0", "tree:0:1", "tree:0:2", "tree:1:0", "tree:2:0", "tree:2:1", "tree:2:2"];
    // PREVIEW island: what stands on the land. Every place comes from one fixed number, so the island is the same on
    // every open. A thing is placed only where it is clear of the coast, the ring, the roads out, every street and lot,
    // the old town's land pieces and every thing placed before it.
    const props: number[][] = [];
    if (ISL) { let sd = 20261224; const rnd = () => { sd = sd + 0x6D2B79F5 | 0; let q = Math.imul(sd ^ sd >>> 15, 1 | sd); q = q + Math.imul(q ^ q >>> 7, 61 | q) ^ q; return ((q ^ q >>> 14) >>> 0) / 4294967296; };
      const I = (n: string) => id["isl:" + n], reach = Math.max(RC + 2, ...L.segs.map((q) => Math.hypot(q.x1, q.y1)));
      const sd2 = (x: number, y: number, q: { x0: number; y0: number; x1: number; y1: number }) => { const dx = q.x1 - q.x0, dy = q.y1 - q.y0, u = Math.max(0, Math.min(1, ((x - q.x0) * dx + (y - q.y0) * dy) / (dx * dx + dy * dy || 1))); return Math.hypot(x - q.x0 - u * dx, y - q.y0 - u * dy); };
      const free = (x: number, y: number, r: number) => inland(x, y, r + 1.5) && Math.hypot(x, y) > RC + 3 + r && (FREE || Math.abs(x) > 1.4 + r) && Math.abs(y) > 1.4 + r && x > -HALF + 5 + r
        && !ZB.some((q) => x > q[0] - r - 0.6 && x < q[2] + r + 0.6 && y > q[1] - r - 0.6 && y < q[3] + r + 0.6) && !L.segs.some((q) => sd2(x, y, q) < r + 1.3)
        && !L.lots.some((q) => Math.hypot(x - q.x, y - q.y) < r + 2.8) && !props.some((q) => Math.hypot(x - q[0], y - q[1]) < r + q[2] + 0.8);
      const spot = (r: number, rmin = RC + 4, tries = 700): number[] | null => { for (let k = 0; k < tries; k++) { const a = rnd() * 2 * Math.PI, d = rmin + rnd() * (ISLR - rmin), x = Math.cos(a) * d, y = Math.sin(a) * d; if (free(x, y, r)) { props.push([x, y, r]); return [x, y]; } } return null; };
      const at2 = (q: number[], rz: number, u: number, v: number) => [q[0] + u * Math.cos(rz) - v * Math.sin(rz), q[1] + u * Math.sin(rz) + v * Math.cos(rz)];
      let q = spot(10, reach + 6); if (q) { add(terr[1], trsS(q[0], q[1], -0.02, rnd() * 6, 11, 11, 8.5)); SPOTS.push({ n: "mountain", x: q[0], y: q[1] }); }
      for (let k = 0; k < 6; k++) { const r = 4.5 + rnd() * 3.5; q = spot(r * 0.92, reach); if (q) add(terr[0], trsS(q[0], q[1], -0.02, rnd() * 6, r, r, r * (0.38 + rnd() * 0.2))); }
      q = spot(3, reach + 1); if (q) { add(I("mast"), trs(q[0], q[1], 0, rnd() * 6)); SPOTS.push({ n: "spire", x: q[0], y: q[1] }); }
      q = spot(3); if (q) { add(I("stones"), trs(q[0], q[1], 0, rnd() * 6)); SPOTS.push({ n: "stones", x: q[0], y: q[1] }); }
      for (let k = 0; k < 4; k++) { const r = 3.6 + rnd() * 2.4; q = spot(r * 1.25, RC + 6); if (q) { add(I("lake"), trsS(q[0], q[1], 0, rnd() * 6, r, r, 2.2)); if (k === 0) SPOTS.push({ n: "lake", x: q[0], y: q[1] }); } }
      for (let k = 0; k < 3; k++) { q = spot(5.6, reach - 4); if (!q) continue; const rz = rnd() * Math.PI; if (k === 0) SPOTS.push({ n: "turbines", x: q[0], y: q[1] });   // a row of five wind turbines
        for (let j = -2; j <= 2; j++) { const c = at2(q, rz, j * 2.5, 0), ph = rnd() * 6; add(I("turbine"), trs(c[0], c[1], 0, rz)); DYN.push({ k: 1, x: c[0], y: c[1], rz, ph, r: 0, w: 1.3 + rnd() * 0.5, z: 0 }); } }
      for (let k = 0; k < 16; k++) { const fw = 6 + rnd() * 3.5, fh = 4 + rnd() * 2.2, rz = rnd() * Math.PI, kind = ["wheat", "crop", "lav"][k % 3]; q = spot(Math.hypot(fw, fh) / 2 * 0.92, RC + 5); if (!q) continue;
        add(I("field:" + kind), trsS(q[0], q[1], 0.004, rz, fw, fh, 1)); if (k === 0) SPOTS.push({ n: "field", x: q[0], y: q[1] });
        if (kind === "wheat") for (let j = 0; j < 5; j++) { const c = at2(q, rz, (rnd() - 0.5) * fw * 0.8, (rnd() - 0.5) * fh * 0.8); add(I("bale"), trs(c[0], c[1], 0.05, rnd() * 6)); } }
      for (let k = 0; k < 4; k++) { q = spot(1.9, RC + 5); if (!q) continue; const rz = rnd() * 6; add(I("windmill"), trs(q[0], q[1], 0, rz)); if (k === 0) SPOTS.push({ n: "windmill", x: q[0], y: q[1] }); DYN.push({ k: 0, x: q[0], y: q[1], rz, ph: rnd() * 6, r: 0, w: 0.7 + rnd() * 0.3, z: 0 }); }
      for (let k = 0; k < 6; k++) { q = spot(2.6, RC + 5); if (!q) continue; for (let j = 0; j < 9; j++) { const a = rnd() * 6.28, d = rnd() * 2.2; add(I("sheep"), trs(q[0] + Math.cos(a) * d, q[1] + Math.sin(a) * d, 0, rnd() * 6, 0, 1.7)); } }
      const TR = ["tree:0:0", "tree:0:1", "tree:0:2", "tree:1:0", "tree:2:0", "tree:2:1", "tree:2:2"];
      for (let k = 0; k < 26; k++) { q = spot(3.8, RC + 6); if (!q) continue;   // woods: thick clumps of trees
        for (let j = 0; j < 26; j++) { const a = rnd() * 6.28, d = Math.sqrt(rnd()) * 3.6; add(id[TR[Math.floor(rnd() * 7)]], trs(q[0] + Math.cos(a) * d, q[1] + Math.sin(a) * d, 0, 0, 0, 0.9 + rnd() * 0.8)); greenN++; } }
      for (let k = 0; k < 1800; k++) { const a = rnd() * 6.28, d = HALF * 0.9 + rnd() * (ISLR - HALF * 0.9), x = Math.cos(a) * d, y = Math.sin(a) * d;   // loose trees on the outer land, past the grown green
        if ((Math.abs(x) > HALF - 0.5 || Math.abs(y) > HALF - 0.5) && free(x, y, 0.35)) { add(id[TR[Math.floor(rnd() * 7)]], trs(x, y, 0, 0, 0, 0.8 + rnd() * 0.6)); greenN++; } }
      for (let k = 0; k < 34; k++) { const a = rnd() * 6.28; if (Math.cos(a) < -0.35) continue; const r = coastAt(a) + 0.05; add(I("umbrella"), trs(Math.cos(a) * r, Math.sin(a) * r, -0.02, rnd() * 6, 0, 1.4)); }
      for (let k = 0; k < 4; k++) { const a = -1.2 + k * 0.85 + rnd() * 0.3, r = coastAt(a) - 0.6; add(I("pier"), trs(Math.cos(a) * r, Math.sin(a) * r, -0.04, a)); }
      for (let k = 0; k < 14; k++) { const a = rnd() * 6.28, r = coastAt(a) + 6 + rnd() * 16; add(I("rock"), trs(Math.cos(a) * r, Math.sin(a) * r, -0.16, rnd() * 6, 0, 1.2 + rnd() * 2.4)); }
      for (let k = 0; k < 3; k++) { const a = 0.6 + k * 2.1 + rnd() * 0.5, r = coastAt(a) + 14 + rnd() * 8, hr = 4 + rnd() * 3; add(terr[0], trsS(Math.cos(a) * r, Math.sin(a) * r, -0.5, rnd() * 6, hr, hr, hr * 0.42));   // three small isles off the coast
        add(islSandDisc(), trsS(Math.cos(a) * r, Math.sin(a) * r, -0.62, 0, hr * 1.25, hr * 1.25, 0.5)); }
      for (let k = 0; k < 9; k++) DYN.push({ k: 2, x: 0, y: 0, rz: 0, ph: rnd() * 6.28, r: ISLR + 7 + rnd() * 24, w: (rnd() < 0.5 ? -1 : 1) * (0.006 + rnd() * 0.008), z: 0 });
      for (let k = 0; k < 6; k++) DYN.push({ k: 3, x: 0, y: 0, rz: 0, ph: rnd() * 6.28, r: RC + 8 + rnd() * (ISLR - RC - 12), w: (rnd() < 0.5 ? -1 : 1) * (0.003 + rnd() * 0.004), z: 3.4 + rnd() * 2.2 }); }
    propN = props.length;
    // the ground of the houses: their lots, gardens and the green between them; made again when a house comes or goes
    // (a new project, an archived one), so the town never starts over; the island's own things keep clear of every place
    homes = () => {
    for (const p of hLots()) add(id["u:lot"], trsS(p.x, p.y, 0, 0, 2 * lot, 2 * lot, 0.02));
    // PREVIEW free style: each house keeps a small garden as the ring houses had (a pond or a flower bed on one side, trees
    // at its corners), set only where it is clear of every street, the main street and every other lot
    const gard: number[][] = [];
    if (FREE) { const TRG = ["tree:0:0", "tree:0:1", "tree:0:2", "tree:1:0", "tree:2:0", "tree:2:1", "tree:2:2"], used = hLots();
      const sdd = (x: number, y: number, q: { x0: number; y0: number; x1: number; y1: number }) => { const dx = q.x1 - q.x0, dy = q.y1 - q.y0, u = Math.max(0, Math.min(1, ((x - q.x0) * dx + (y - q.y0) * dy) / (dx * dx + dy * dy || 1))); return Math.hypot(x - q.x0 - u * dx, y - q.y0 - u * dy); };
      const clear = (x: number, y: number, r: number, me: number) => Math.hypot(x, y) > R.inner + 0.6 + r && Math.abs(y) > 0.75 + r && !L.segs.some((q) => sdd(x, y, q) < 0.7 + r) && !used.some((q, j) => j !== me && Math.abs(x - q.x) < lot + r + 0.2 && Math.abs(y - q.y) < lot + r + 0.2) && !gard.some((q) => Math.hypot(x - q[0], y - q[1]) < r + q[2] + 0.1);
      used.forEach((p, k) => { let side = false;
        for (let j = 0; j < 4; j++) { const a = (j + k) * Math.PI / 2, x = p.x + Math.cos(a) * (lot + 1.15), y = p.y + Math.sin(a) * (lot + 1.15); if (side || !clear(x, y, 0.9, k)) continue; side = true; gard.push([x, y, 0.9]);
          if (k % 2) add(id.bed, trs(x, y, 0, a + Math.PI / 2)); else add(id.pond, trs(x, y, 0, a + Math.PI / 2)); }
        for (let j = 0; j < 4; j++) { const a = Math.PI / 4 + j * Math.PI / 2, x = p.x + Math.cos(a) * (lot + 0.55) * Math.SQRT2, y = p.y + Math.sin(a) * (lot + 0.55) * Math.SQRT2; if (!clear(x, y, 0.35, k)) continue; gard.push([x, y, 0.35]); greenN++;
          add(id[TRG[(k * 3 + j) % 7]], trs(x, y, 0, 0, 0, 0.85 + 0.12 * ((k + j) % 4))); } }); }
    for (const g of greenOf({ ...L, lots: hLots() }, RC, busy, lot, !FREE)) { if (ISL && (!inland(g.x, g.y, 1.2) || props.some((q) => Math.hypot(g.x - q[0], g.y - q[1]) < q[2] + 0.3))) continue; if (gard.some((q) => Math.hypot(g.x - q[0], g.y - q[1]) < q[2] + 0.5)) continue; greenN++;
      if (g.kind === "tree") add(id[TREES[g.v % TREES.length]], trs(g.x, g.y, 0, 0, 0, g.s)); else add(id[g.kind], trs(g.x, g.y, 0)); }
    };
  }
  const landI = new Float32Array(grownList), landGreen = greenN;
  const homesI = () => { grownList = []; greenN = landGreen; homes(); return new Float32Array(grownList); };
  let homeI = homesI();
  const carIds = Object.keys(id).filter((k) => k.startsWith("car:")).sort(), busIds = carIds.filter((k) => k.endsWith(":1")), autoIds = carIds.filter((k) => k.endsWith(":0"));
  const segCars = L.segs.map((s, k) => ({ s, k })).filter(({ s, k }) => k % 2 === 0 && s.len > 2 && carIds.length > 0).map(({ s, k }) => { const bus = k % 7 === 3 && busIds.length > 0, ids = bus ? busIds : autoIds.length ? autoIds : carIds;
    return { s, mesh: id[ids[k % ids.length]], sp: (bus ? 0.9 : 1.4) * (0.8 + 0.4 * fr(Math.sin(k * 5.1) * 99)), ph: k * 1.3 }; });
  const SUNC_N = [0.30, 0.36, 0.55, 0.55], SUNC_D = [1.25, 1.14, 0.98, 1], SKY_N = [0.07, 0.085, 0.16, 1], SKY_D = [0.48, 0.52, 0.6, 1];
  const GND_N = [0.02, 0.025, 0.045, 0.004], GND_D = [0.26, 0.24, 0.2, 0.0015], FOG_N = [0.012, 0.016, 0.035], FOG_D = [0.82, 0.71, 0.53];
  // cutAt > 0: the engine drops all above it; low > 0: the walls nearest the camera are cut there (mesh.wgsl clipped)
  const put = (m: number | undefined, M: number[], glow = 0, ph = 0, tr = 1, tg = 1, tb = 1, cutAt = 0, low = 0) => { if (m === undefined) return;
      if ((iN + 1) * INST > IB.length) { const nb = new Float32Array(IB.length * 2); nb.set(IB); IB = nb; }
      const o = iN * INST; IB[o] = m; for (let j = 0; j < 16; j++) IB[o + 1 + j] = M[j]; IB[o + 17] = tr; IB[o + 18] = tg; IB[o + 19] = tb; IB[o + 20] = low;
      IB[o + 21] = glow; IB[o + 22] = ph; IB[o + 23] = cutAt; iN++; };
  type Stand = { el: HTMLElement | null; p: number[] | null; on: boolean; pin?: boolean; under?: boolean; key?: boolean };
  /** shows a tag with its foot at x, y; the lower of two lies on top, so the line down from a name never strikes through another name (below: its line goes up, under all) */
  const putAt = (el: HTMLElement, x: number, y: number, below = false) => { el.style.visibility = ""; el.style.left = (x / 12.8) + "%"; el.style.top = (y / 7.2) + "%"; el.style.setProperty("--z", String(below ? 1 : 2 + Math.max(0, Math.round(y / 8)))); };
  const tagSize = new WeakMap<HTMLElement, number[]>(), nameSize = new WeakMap<HTMLElement, number[]>(); let fno = 0;
  let shipM: number[] | null = null;
  let raf = 0, alive = true;
  const frame = (now: number) => {
    if (!alive) return;
    if (scenesHeld()) { raf = requestAnimationFrame(frame); return; } // a full-screen view (the Total report) lies on top
    const t = now / 1000;
    if (fly) { const u = Math.min(1, (now - fly.t0) / fly.ms), k = u < 0.5 ? 4 * u * u * u : 1 - Math.pow(-2 * u + 2, 3) / 2, f = fly.from, g = fly.to;
      view.tx = f.tx + (g.tx - f.tx) * k; view.ty = f.ty + (g.ty - f.ty) * k; view.tz = f.tz + (g.tz - f.tz) * k;
      if (fly.line) { // eye and target each on a straight line; both ends share the heading, so the view never turns
        const a = offOf(f), b = offOf(g), o = [a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k, a[2] + (b[2] - a[2]) * k], r = Math.hypot(o[0], o[1]);
        view.yaw = f.yaw + (g.yaw - f.yaw) * k; view.pitch = Math.atan2(o[2], r); view.dist = Math.hypot(r, o[2]); }
      else { view.yaw = f.yaw + (g.yaw - f.yaw) * k; view.pitch = f.pitch + (g.pitch - f.pitch) * k; view.dist = f.dist * Math.pow(g.dist / f.dist, k); }
      flyU = u; if (u >= 1) { fly = null; landT = now; landCb?.(focus.kind, focus.id); } }
    if (view.spin) { const u = Math.min(1, (now - view.spin.t0) / 450), e = u < 0.5 ? 2 * u * u : 1 - Math.pow(-2 * u + 2, 2) / 2; view.yaw = view.spin.from + (view.spin.to - view.spin.from) * e; if (u >= 1) { view.yaw = view.spin.to; view.spin = null; } }
    const dt = lastNow ? Math.min(100, now - lastNow) : 16; lastNow = now;
    { const rc = rf.cam(); if (rc) { Object.assign(view, rc); fly = null;
      // the flight's camera never sits in the ship's hull: with its eye in the hull's box (ship space, 2 units of margin) it
      // comes nearer its target until the eye is out (not on the way out of the hall, which starts inside the ship)
      const m = mesh.ship; if (ship && m) { const c = Math.cos(SHIP.yaw), sn = Math.sin(SHIP.yaw), K = SHIPK, lo = [m.lo[0] - 2, m.lo[1] - 2, m.lo[2] - 2], hi = [m.hi[0] + 2, m.hi[1] + 2, m.hi[2] + 2];
        const loc = (p: number[]): number[] => { const dx = p[0] - SHIP.x, dy = p[1] - SHIP.y; return [(c * dx + sn * dy) / K, (-sn * dx + c * dy) / K, (p[2] - SHIP.zn) / K]; };
        const hits = () => { const a = loc(eyeOf()); return a.every((v, q) => v > lo[q] && v < hi[q]); };
        if (!rf.leaving(performance.now() / 1000)) for (let q = 0; q < 24 && hits(); q++) view.dist *= 0.9; } } }   // the report flight holds the camera
    if (fly || view.spin || rf.active()) syncGoal();
    else { const a = 1 - Math.exp(-dt / 70); // 70 ms time constant: the view follows the hand, without the steps
      view.tx += (goal.tx - view.tx) * a; view.ty += (goal.ty - view.ty) * a; view.yaw += (goal.yaw - view.yaw) * a; view.pitch += (goal.pitch - view.pitch) * a;
      view.dist *= Math.pow(goal.dist / view.dist, a); }
    // the canvas draws at the screen's own pixels (the town is sharp at any size)
    const cv = st.canvas, dpr = Math.min(2, window.devicePixelRatio || 1);
    const W = Math.max(64, Math.min(2560, Math.round(cv.clientWidth * dpr))), Hh = Math.max(36, Math.min(1440, Math.round(cv.clientHeight * dpr)));
    if (cv.width !== W || cv.height !== Hh) { cv.width = W; cv.height = Hh; }
    view.aspect = W / Hh;
    const e = eyeOf();
    // the near plane follows the camera's height over the town's top (rain tops out at 14): the street layers sit 2 mm apart
    // (walk 0.008, road 0.010, avenue 0.014 to 0.018), and with near fixed at 0.3 the depth steps at 100 units grew past
    // 2 mm, so from high up the roads fought the grass and flickered (the owner, 2026-12-18: "the town view got shuttering
    // and broken frame when the view goes higher and when view from top then all the street is broken"). Nothing sits
    // between the eye and that top, and half the height keeps the near plane clear of the frame's corners.
    // the sky dome stands round the camera; on an upright screen the camera backs off so far that the ship on the far side
    // of its circle stood outside a dome of 300 and was not seen at all (found 2026-12-25): the dome and the far plane
    // now reach past the ship's circle at any distance
    const SKYR = ship ? Math.max(300, view.dist * Math.cos(view.pitch) + 20 * BK + 45) : 300;
    VP = mul(persp(FOV, view.aspect, Math.max(NEAR0, (e[2] - (ship ? 38 : 15)) * 0.5), Math.max(FAR, SKYR * 1.25 + e[2])), look(e, [view.tx, view.ty, view.tz]));
    // a floor stands in the middle of what is free between the run bar and the dock, not of the whole canvas (on a phone the bar covered half the room)
    { const top = Math.max(0, ...barZ.filter((q) => q[0] < VW / 2 && q[2] > VW / 2).map((q) => q[3])), bot = Math.min(VH, ...dockZ.map((q) => q[1]));
      lensY += ((focus.kind === "cut" && top ? Math.max(-0.6, Math.min(0.6, 1 - (top + bot) / VH)) : 0) - lensY) * (1 - Math.exp(-dt / 200)); }
    for (let c = 0; c < 4; c++) VP[c * 4 + 1] += lensY * VP[c * 4 + 3];
    const night = view.tod === "night" ? 1 : 0;
    lampGrid();
    CAM.set(VP, 0); CAM.set(shadowVP, 16); CAM.set(e, 32); CAM[35] = t; CAM.set(SUN, 36); CAM[39] = night;
    CAM.set(night ? SUNC_N : SUNC_D, 40); CAM.set(night ? SKY_N : SKY_D, 44); CAM.set(night ? GND_N : GND_D, 48);
    if (NOSHADOW) CAM[43] = 0;   // PREVIEW check knob (branch mh-people): sessionStorage aad.office.noshadow = "1", to tell shadow-map patches from geometry
    CAM.set(night ? FOG_N : ship ? [0.72, 0.79, 0.87] : FOG_D, 52); CAM[55] = lampN;
    eng.set_cam3(CAM);
    // instances, grouped by mesh
    iN = 0;

    const ID = trs(0, 0, 0);
    put(id.static, ID);
    // the land outside the ring, each piece moved out with the grown town; the loose trees only while nothing has grown
    for (const z in Z) put(id[z], trs(zx(z), zy(z), 0));
    if (D === 0) put(id.scatter, trs(0, 0, 0));
    for (const I of [landI, homeI]) for (let k = 0; k < I.length; k += 17) put(I[k], I.subarray(k + 1, k + 17) as unknown as number[]);
    let botAt: { role: string; x: number; y: number; z: number }[] = [];
    H.forEach((h, k) => {
      if (focus.id === h.t.id && focus.kind === "cut" && cut) { botAt = drawCut(h, t, e); return; }
      const at = h.t.floors.reduce((a, f) => a + f.working, 0); put(id["house:" + h.style], trs(h.x, h.y, 0, 0, 0, HK), at ? 1 : 0, k * 1.3); });
    if (tower) {   // UI/UX Hall: the tower, its turning lamp head, the beam and the mark on the house it stops on
      // into the hall: a level plane comes down from above the spire to just above the rock while the camera flies in (all
      // above it goes), then the gate hall rises from its drum, then its people stand in it
      const inUx = focus.kind === "ux", uOpen = inUx ? (fly ? smooth((flyU - 0.06) / 0.5) : 1) : 0, uRise = inUx && uxMan ? (fly ? smooth((flyU - 0.58) / 0.34) : 1) : 0, uTop = tower.top * UXK + 0.5;
      const tcut = uOpen > 0 ? uTop + (UXCUT - uTop) * uOpen : 0;
      put(id.tower, trs(TW.x, TW.y, 0, 0, 0, UXK), 0, 0, 1, 1, 1, tcut);
      uxHead = []; uxLead = null; uxLive = false; uxOver = 0;
      if (uRise > 0 && uxMan) { const um = uxMan, K = UXHK, hid = (n: string) => id["uxhall|" + n], pk = um.pk * K, rad = Math.PI / 180;
        const hcut = uRise < 1 ? UXHZ - K * (um.drum + 0.05) + uRise * K * (um.drum + um.wh + 0.6) : 0;
        put(hid("uxhall"), trs(TW.x, TW.y, UXHZ, UXYAW, 0, K), 0, 0, 1, 1, 1, hcut);
        // the wall's pieces that face away from the camera stand whole; the ones nearest it stay low (the rule of a house's walls)
        const ex = e[0] - TW.x, ey = e[1] - TW.y, el = Math.hypot(ex, ey) || 1;
        for (let a = um.sect / 2; a < 360; a += um.sect) { if (Math.abs(a - um.door) < 1) continue; const g = a * rad + UXYAW;
          put(hid((Math.cos(g) * ex + Math.sin(g) * ey) / el <= 0.25 ? "uxhall:wall" : "uxhall:low"), trs(TW.x, TW.y, UXHZ, g, 0, K), 0, 0, 1, 1, 1, hcut); }
        // each gate's signal lamp and threshold, each stand's lamp and the rules board's tiles, in their state's colour
        const pulse = 0.82 + 0.18 * Math.sin(t * 5), tint = (s: UxSt) => { const c = UXC[s], g = (s === "fail" ? pulse : 1) * 0.6; return [c[0] * g, c[1] * g, c[2] * g]; };   // 0.6: the lamp keeps its colour, its glow does not wash it white
        um.gates.forEach(([w, a], k) => { const p = uxAt3(um.gate_r * Math.cos(a * rad), um.gate_r * Math.sin(a * rad), 0), c = tint(uxS.rule[w].st);
          put(hid("uxhall:lamp"), trs(p[0], p[1], p[2], a * rad + UXYAW, 0, K), 0, 0, c[0], c[1], c[2], hcut);
          const q = uxAt3(k * um.tile[0], 0, 0); put(hid("uxhall:tile"), trs(q[0], q[1], q[2], UXYAW, 0, K), 0, 0, c[0], c[1], c[2], hcut); });
        um.stands.forEach(([s, a], k) => { const p = uxAt3(um.stand_r * Math.cos(a * rad), um.stand_r * Math.sin(a * rad), 0), c = tint(uxS.rule[s].st);
          put(hid("uxhall:slamp"), trs(p[0], p[1], p[2], a * rad + UXYAW, 0, K), 0, 0, c[0], c[1], c[2], hcut);
          const q = uxAt3(k * um.tile[1], 0, 0); put(hid("uxhall:tile:s"), trs(q[0], q[1], q[2], UXYAW, 0, K), 0, 0, c[0], c[1], c[2], hcut); });
        if (uRise >= 1 && flyU > 0.9) { uxLive = true;
          // the leader, the checker, on the dais before the rules board, reading from her clipboard
          const L = um.leader, w = uxAt3(L[0], L[1], L[2]), br = 0.03 * Math.sin(t * 1.1);
          person("uxhall|", "checker", w[0], w[1], w[2], pk, L[3] + UXYAW, { dz: 0, th: [0, 0], sh: [0, 0], ua: [0.04, -0.55 + br], fa: [-0.18, -1.5 + br] });
          uxLead = [w[0], w[1], w[2] + pk * (RIG.height + 0.1)];
          // each app (its project's house Leader): at the gate of its worst wall, in the clear court, on a waiting mat
          // by the door, or on the carpet before the leader when its measure names no wall
          const cnt: Record<string, number> = {};
          UXL.forEach((ap, i) => { const where = uxS.at[i], j = cnt[where] = (cnt[where] ?? -1) + 1; let lx = 0, ly = 0, lz = 0.008, face = Math.PI / 2;
            if (where === "wait") { if (j >= 12) { uxOver++; return; } const sd = j % 2 ? 1 : -1, c = (j >> 1) % 3, r = ((j >> 1) / 3) | 0; lx = sd * (0.66 + c * 0.42); ly = r ? -1.24 : -1.74; lz = r ? 0.008 : 0.026; }
            else if (where === "clear") { if (j >= 7) { uxOver++; return; } const a = (200 + j * 35) * rad; lx = 1.09 * Math.cos(a); ly = 1.09 * Math.sin(a); lz = 0.01; face = a + Math.PI; }
            else if (where === "carpet") { if (j >= 4) { uxOver++; return; } ly = -1.6 - j * 0.38; lz = 0.026; }
            else { if (j >= 6) { uxOver++; return; } const a = (um.gates.find((g) => g[0] === where)?.[1] ?? 90) * rad, c = j % 3, rr = 2.05 - ((j / 3) | 0) * 0.36, off = c === 0 ? 0 : c === 1 ? -0.3 : 0.3;
              lx = rr * Math.cos(a) - off * Math.sin(a); ly = rr * Math.sin(a) + off * Math.cos(a); face = a + Math.PI; }
            const p = uxAt3(lx, ly, lz), st = H.find((h) => h.t.id === ap.pid)?.style ?? "core";
            person("shiphall|", hallMan?.people.includes(st) ? st : "core", p[0], p[1], p[2], pk, face + UXYAW, poseOf("roam", t, 0, i));
            uxHead[i] = [p[0], p[1], p[2] + pk * (RIG.height + 0.07)]; });
        }
      }
      const lz = tower.lamp[2] * UXK, stops = uxStops();
      const aim: V3 = [TW.x + 14, TW.y, 0.4]; let dwell = 0; TW.on = ""; TW.state = "";
      if (stops.length) { const SEG = 4.4, MOVE = 1.6, c = TW.hold ?? t / SEG, k = ((Math.floor(c) % stops.length) + stops.length) % stops.length, u = TW.hold === null ? (c - Math.floor(c)) * SEG : SEG;
        const cur = stops[k], prev = stops[(k + stops.length - 1) % stops.length], w = Math.min(1, u / MOVE), e2 = w * w * (3 - 2 * w), hz = (h: typeof cur) => (mesh["house:" + h.style]?.hi[2] ?? 2) * HK * 0.55;
        aim[0] = prev.x + (cur.x - prev.x) * e2; aim[1] = prev.y + (cur.y - prev.y) * e2; aim[2] = hz(prev) + (hz(cur) - hz(prev)) * e2;
        if (w >= 1) { dwell = Math.min(1, (u - MOVE) / 0.35); TW.on = cur.t.id; const f = UXA[cur.t.id].fails; TW.state = f === null ? "none" : f > 0 ? "fail" : "clear"; } }
      else { const a = t * 0.25; aim[0] = TW.x + 14 * Math.cos(a); aim[1] = TW.y + 14 * Math.sin(a); }
      const yaw = Math.atan2(aim[1] - TW.y, aim[0] - TW.x); TW.yaw = yaw;
      if (!inUx || tcut > lz + 0.4 * UXK) put(id["tower:head"], trs(TW.x, TW.y, lz, yaw, 0, UXK));
      const sx = TW.x + Math.cos(yaw) * tower.ray * UXK, sy = TW.y + Math.sin(yaw) * tower.ray * UXK, dx = aim[0] - sx, dy = aim[1] - sy, dz = aim[2] - lz, len = Math.hypot(dx, dy, dz), hl = Math.hypot(dx, dy) || 1;
      // the shaft's own frame: x along the beam (its whole length), y level across it, z across it and up; radius 1.15 at the house
      const R1 = 1.15, ax = dx / len, ay = dy / len, az = dz / len, bx = -dy / hl, by = dx / hl, cx = ay * 0 - az * by, cy = az * bx - ax * 0, cz = ax * by - ay * bx;
      UXM[0] = dx; UXM[1] = dy; UXM[2] = dz; UXM[3] = 0; UXM[4] = bx * R1; UXM[5] = by * R1; UXM[6] = 0; UXM[7] = 0; UXM[8] = cx * R1; UXM[9] = cy * R1; UXM[10] = cz * R1; UXM[11] = 0; UXM[12] = sx; UXM[13] = sy; UXM[14] = lz; UXM[15] = 1;
      const col = TW.state === "fail" ? [1, 0.2, 0.14] : TW.state === "clear" ? [0.3, 1, 0.45] : TW.state === "none" ? [0.62, 0.66, 0.72] : [1, 0.93, 0.74], white = [1, 0.93, 0.74];
      const g = UXG * (night ? 0.055 : 0.042) * (0.94 + 0.06 * Math.sin(t * 5.0)), m3 = (k: number) => white[k] + (col[k] - white[k]) * dwell;
      if (!inUx) { put(uxShaft, UXM, 0, 0, m3(0) * g, m3(1) * g, m3(2) * g); put(uxCore, UXM, 0, 0, m3(0) * g, m3(1) * g, m3(2) * g); }   // no beam while the tower is open
      if (!inUx && TW.on && dwell > 0) { const h = stops.find((q) => q.t.id === TW.on)!, mm = mesh["house:" + h.style], rr = Math.max(1.9, Math.hypot(mm?.hi[0] ?? 1.3, mm?.hi[1] ?? 1.3) * HK + 0.25), pulse = TW.state === "fail" ? 0.75 + 0.25 * Math.sin(t * 6) : 1, gg = UXG * (night ? 0.12 : 0.11) * dwell * pulse;
        put(uxMark, trsS(h.x, h.y, 0.07, 0, rr, rr, 1), 0, 0, col[0] * gg, col[1] * gg, col[2] * gg); }
    }
    const fx = man.ferris[0] + zx("out:fun"), fy = man.ferris[1] + zy("out:fun"), fz = man.ferris[2], fa = t * 0.12;
    put(id.ferris, trs(fx, fy, fz, 0, fa));
    for (const c of man.cabins) { const dx = c.x - man.ferris[0], dz = c.z - fz, x = dx * Math.cos(fa) + dz * Math.sin(fa), z = -dx * Math.sin(fa) + dz * Math.cos(fa); put(id["cabin:" + c.col], trs(fx + x, c.y + zy("out:fun"), fz + z)); }
    put(id.carousel, trs(man.carousel[0] + zx("out:fun"), man.carousel[1] + zy("out:fun"), 0, t * 0.6));
    put(id.globe, trs(0, 0, 2.2, t * 0.15));
    if (ship) {
      if (ISL) { put(islGrass, trs(0, 0, -0.002)); put(islSand, ID); put(islShal, trs(0, 0, -0.152));
        for (const d of DYN) {
          if (d.k === 0) put(id["isl:windmill:sails"], mulM([...trs(d.x, d.y, 0, d.rz)], trs(0, -0.62, 2.42, 0, t * d.w + d.ph)));
          else if (d.k === 1) put(id["isl:turbine:rotor"], mulM([...trs(d.x, d.y, 0, d.rz)], trs(0, -0.42, 4.42, 0, t * d.w + d.ph)));
          else if (d.k === 2) { const a = d.ph + t * d.w; put(id["isl:boat"], trs(Math.cos(a) * d.r, Math.sin(a) * d.r, -0.2 + 0.04 * Math.sin(t * 1.3 + d.ph), a + (d.w > 0 ? Math.PI / 2 : -Math.PI / 2), 0.05 * Math.sin(t * 1.1 + d.ph), 1.6)); }
          else { const a = d.ph + t * d.w, x = Math.cos(a) * d.r, y = Math.sin(a) * d.r;
            // a balloon next to the camera covered the house you were looking at: near ones show only in the town view
            if ((focus.kind === "town" && !fly) || Math.hypot(x - e[0], y - e[1]) > 25) put(id[Math.floor(d.ph * 10) % 2 ? "isl:balloon:0" : "isl:balloon:1"], trs(x, y, d.z + 0.35 * Math.sin(t * 0.4 + d.ph), a, 0, 1.15)); } } }
      else put(sandId, trsS(0, 0, -0.34, 0, HALF + 1.1, HALF + 1.1, 0.3));
      put(seaId, trsS(e[0], e[1], -0.16, 0, 395, 395, 1)); put(skyId, trsS(e[0], e[1], -3, 0, SKYR, SKYR, SKYR));
      for (const c of CLOUDS) { const a = c.a + t * 0.004, x = Math.cos(a) * c.r, y = Math.sin(a) * c.r;
        for (let j = 0; j < 5; j++) { const o = (j - 2) * c.s * 0.62, w = c.s * (1 - 0.14 * Math.abs(j - 2)) * (j % 2 ? 0.8 : 1); put(puffId, trsS(x + o * Math.cos(c.k), y + o * Math.sin(c.k), c.z + (j % 2 ? 0.5 : 0) * c.s * 0.3, c.k, w, w * 0.8, w * 0.42)); } }
      // the circle's middle glides to the far side of the town from the camera; the ship flies the circle, nose first
      // in the hall view the ship stops where it is and comes level (lv 0 to 1); its circle's middle stays put
      const inShip = focus.kind === "ship", rfO = rf.hallOpen(t); SHIP.lv += ((inShip || rfO > 0 ? 1 : 0) - SHIP.lv) * (1 - Math.exp(-dt / 220)); if (SHIP.lv > 0.999) SHIP.lv = 1; if (SHIP.lv < 0.001) SHIP.lv = 0;
      const rs = rf.ship();   // the report flight steers the ship
      if (!inShip && !rs) { SHIP.cx += (-7 * BK * Math.cos(view.yaw) - SHIP.cx) * 0.012; SHIP.cy += (-7 * BK * Math.sin(view.yaw) - SHIP.cy) * 0.012; }
      if (rs) { SHIP.x = rs.x; SHIP.y = rs.y; SHIP.yaw = rs.yaw; } else { const a = SHIP.hold ?? t * 0.07 + SHIP.off, cz = Math.cos(a), sz = Math.sin(a); SHIP.a = a; SHIP.x = SHIP.cx + SHIP.r * cz; SHIP.y = SHIP.cy + SHIP.r * sz; SHIP.yaw = a + Math.PI / 2; }
      // the ship's own matrix: turned to its heading, banked into its turn; every moving part rides on it
      const z = SHIP.z + Math.sin(t * 0.35) * 0.3 * (1 - SHIP.lv), cy2 = Math.cos(SHIP.yaw), sy2 = Math.sin(SHIP.yaw), roll = rs ? rs.roll : -0.11 * (1 - SHIP.lv), cr = Math.cos(roll), sr = Math.sin(roll);
      const K = SHIPK, SM = [cy2 * K, sy2 * K, 0, 0, -sy2 * cr * K, cy2 * cr * K, sr * K, 0, sy2 * sr * K, -cy2 * sr * K, cr * K, 0, SHIP.x, SHIP.y, z, 1];
      SHIP.zn = z;
      // the cut: a level plane comes down from above the spires to the deck while the camera flies in (all above it goes,
      // the hull shows its inner side); then the hall rises from its floor; then its people stand in it
      const HMn = hallMan, A = HMn?.at ?? HALL_AT, cutZ = HMn?.cut ?? 1.73, topZ = (mesh.ship?.hi[2] ?? 20) + 0.5;
      // the report flight's way out: the hall sinks into its floor, then the deck closes over it (the way in, backwards)
      const open = inShip ? (fly ? smooth((flyU - 0.06) / 0.5) : 1) : smooth(rfO / 0.7), rise = (inShip || rfO > 0) && HMn && SHIP.lv > 0.98 ? (inShip ? (fly ? smooth((flyU - 0.58) / 0.34) : 1) : smooth((rfO - 0.5) / 0.5)) : 0;
      const cutW = open > 0 ? z + K * (topZ + (cutZ - topZ) * open) : 0;
      put(id.ship, SM, 0, 0, 1, 1, 1, cutW); shipM = SM;
      hallAt = {}; hallFt = {}; hallScr = null; hallQuad = null; leaderAt = null; leaderFt = null; hallWalls = ""; hallOver = 0; hallPer = [];
      if (rise > 0 && HMn) {
        const hid = (n: string) => id["shiphall|" + n], pk = HMn.pk * K, live = (inShip ? rise >= 1 : rise > 0.97) && flyU > 0.9;
        // one hall, or two: the projects fill both evenly in the town's order, the first half in hall 1 (the owner's pick
        // "C. Split over both halls")
        const halls: { m: HallPart; n: string }[] = HMn.hall2 && hid("hall2") !== undefined ? [{ m: HMn, n: "hall" }, { m: HMn.hall2, n: "hall2" }] : [{ m: HMn, n: "hall" }];
        const cap = halls.reduce((q, hl) => q + hl.m.slots.length, 0), nH = Math.min(H.length, cap), first = halls.length > 1 ? Math.min(halls[0].m.slots.length, Math.ceil(nH / 2)) : nH;
        const tp: number[][] = [], bt: number[][] = []; let mid: V3 = [0, 0, 0], at1: ((lx: number, ly: number, lz: number) => V3) | null = null;
        halls.forEach((hl, hi) => { const Mh = hl.m, Ah = Mh.at, yw = Mh.yaw ?? 0, i0 = hi ? first : 0, cnt = hi ? nH - first : first; hallPer.push(cnt);
          const HM = [...mulM(SM, trs(Ah[0], Ah[1], Ah[2], yw))], at3 = (lx: number, ly: number, lz: number): V3 => { const q = xf(HM, [lx, ly, lz, 1]); return [q[0], q[1], q[2]]; };
          if (!hi) at1 = at3;
          const hcut = rise < 1 ? z + K * (Ah[2] - HMn.plinth - 0.05 + rise * (HMn.top + HMn.plinth + 1.3)) : 0;
          put(hid(hl.n), HM, 0, 0, 1, 1, 1, hcut);
          // the walls that face away from the camera stand whole; the ones nearest it stay low (the same rule as a house's)
          const C = at3(0, 0, 0), ex = e[0] - C[0], ey = e[1] - C[1], sx = cy2 * ex + sy2 * ey, sy = -sy2 * ex + cy2 * ey, cw = Math.cos(yw), sw = Math.sin(yw), lx = cw * sx + sw * sy, ly = -sw * sx + cw * sy, el = Math.hypot(lx, ly) || 1; const full: Record<string, boolean> = {};
          mid = [mid[0] + C[0] / halls.length, mid[1] + C[1] / halls.length, mid[2] + C[2] / halls.length];
          for (const [sd, nx, ny] of [["N", 0, 1], ["S", 0, -1], ["E", 1, 0], ["W", -1, 0]] as const) { full[sd] = (nx * lx + ny * ly) / el <= 0.3; if (full[sd]) { put(hid(hl.n + ":wall:" + sd), HM, 0, 0, 1, 1, 1, hcut); if (!hi) hallWalls += sd; } }
          // a bay per project, from the hall's head down: its window, floor pad and banner in its colour, its house on the
          // map table; bays past the projects keep a dim warm window
          const tb = Mh.table;
          Mh.slots.forEach((sl, k) => { const h = k < cnt ? H[i0 + k] : undefined, c = h ? hex(h.t.colour) : [0.3, 0.24, 0.16], g = h ? 1 : 0.45;
            if (full[sl.side]) { put(hid("hall:pane"), mulM(HM, trs(sl.win[0], sl.win[1], 0, sl.win[2])), 0, 0, c[0] * g, c[1] * g, c[2] * g, hcut); if (h) put(hid("hall:cloth"), mulM(HM, trs(sl.cloth[0], sl.cloth[1], 0, sl.cloth[2])), 0, 0, c[0], c[1], c[2], hcut); }
            if (!h) return;
            put(hid("hall:pad"), mulM(HM, trs(sl.x, sl.y, 0)), 0, 0, c[0], c[1], c[2], hcut);
            const ba = -Math.PI / 2 + k * 2 * Math.PI / Math.max(8, cnt), bh = 0.07 + 0.02 * Math.min(12, h.t.floors.length);
            put(hid("hall:blk"), mulM(HM, trsS(tb[0] + 0.42 * Math.cos(ba), tb[1] + 0.42 * Math.sin(ba), tb[2], ba, 0.075, 0.075, bh)), 0, 0, c[0], c[1], c[2], hcut);
            if (!live) return;
            // the project's avatar: the Leader of its own house (the person the owner knows from its floors), on its pad
            const w = at3(sl.x, sl.y, 0); person("shiphall|", HMn.people.includes(h.style) ? h.style : "core", w[0], w[1], w[2], pk, sl.face + SHIP.yaw + yw, poseOf("roam", t, 0, i0 + k));
            hallAt[h.t.id] = [w[0], w[1], w[2] + pk * (RIG.height + 0.07)]; hallFt[h.t.id] = w; });
          for (const [qx, qy] of [[-1, -1], [1, -1], [1, 1], [-1, 1]]) { tp.push(proj(at3(qx * (Mh.hx + 0.3), qy * (Mh.hy + 0.3), HMn.wh + 0.6)) ?? [NaN, NaN]); bt.push(proj(at3(qx * (Mh.hx + 0.3), qy * (Mh.hy + 0.3), -HMn.plinth)) ?? [NaN, NaN]); }
          for (let q = 0; q < 2; q++) put(hid("hall:ring"), mulM(HM, trs(tb[0], tb[1], tb[2] + 0.17, t * (q ? -0.7 : 0.9), q ? 1.1 : 0.5, 1.15)), 0, 0, 1, 1, 1, hcut);
        });
        // the floor of both halls as one quad on screen (a name that stands in it is counted by the name pass)
        { const xs2 = halls.flatMap((hl) => [hl.m.at[0] - hl.m.hx, hl.m.at[0] + hl.m.hx]), ym = Math.max(...halls.map((hl) => hl.m.hy)), x0 = Math.min(...xs2), x1 = Math.max(...xs2);
          const fq = [[x0, -ym], [x1, -ym], [x1, ym], [x0, ym]].map(([qx, qy]) => { const q = xf(SM, [qx, qy, A[2], 1]); return proj([q[0], q[1], q[2]]); }); hallQuad = fq.every(Boolean) ? (fq as number[][]) : null; }
        { const md = proj(mid), all = [...tp, ...bt];
          if (md && !all.some((q) => Number.isNaN(q[0]))) hallScr = { top: Math.min(...tp.map((q) => q[1])), bot: Math.max(...bt.map((q) => q[1])), mid: md[1], left: Math.min(...all.map((q) => q[0])), right: Math.max(...all.map((q) => q[0])), midx: md[0] }; }
        hallOver = Math.max(0, H.length - cap);
        if (live && at1) { const L = HMn.leader, w = (at1 as (lx: number, ly: number, lz: number) => V3)(L[0], L[1], L[2]), br = 0.03 * Math.sin(t * 1.3);
          // the Report leader on the dais of hall 1, reading from his scroll
          person("shiphall|", "admiral", w[0], w[1], w[2], pk, L[3] + SHIP.yaw, { dz: 0, th: [0, 0], sh: [0, 0], ua: [0.04, -0.55 + br], fa: [-0.18, -1.5 + br] });
          leaderAt = [w[0], w[1], w[2] + pk * (RIG.height + 0.1)]; leaderFt = w; }
      }
      const shieldK = 1 - open, deckOnly = open > 0.5;
      // the void shield: 5 s on, 5 s off. On: the light runs from the bow to the stern in 0.9 s, then holds, with a slow
      // flicker and a ripple that runs down the hull every 1.7 s. Off: it folds back from the stern to the bow in 0.6 s.
      // the report flight's camera inside the shield's egg sees it as a wash over the whole view: there it is not drawn
      const eyeOut = (() => { if (!rf.active()) return 1; const dx = e[0] - SHIP.x, dy = e[1] - SHIP.y, lx = (cy2 * dx + sy2 * dy) / SHIPK + 0.6, ly = (-sy2 * dx + cy2 * dy) / SHIPK, lz = (e[2] - z) / SHIPK - SHZ; return (lx / SHA) ** 2 + (ly / SHB) ** 2 + (lz / SHC) ** 2 > 1.05 ? 1 : 0; })();
      if (shieldIds.length) { const ph = SHIELD.hold ?? (t % (S_ON + S_OFF)), SMs = mulM(SM, trs(-0.6, 0, SHZ)); SHIELD.on = ph < S_ON ? 1 : 0;
        const sm = (v: number) => { const c = Math.max(0, Math.min(1, v)); return c * c * (3 - 2 * c); };
        for (let b = 0; b < NB; b++) { const u = (b + 0.5) / NB; let g = 0;
          const rip = Math.exp(-Math.pow((u - fr(ph / 1.7)) * 9, 2)) + Math.exp(-Math.pow((u - fr(ph / 1.7 + 0.5)) * 9, 2)), steady = 0.62 + 0.08 * Math.sin(t * 9 + b) + 0.5 * rip;
          if (S_SOFT > 0) { const f = ph < S_ON ? ph / S_IN : 1 - (ph - S_ON) / S_OUT, fq = f * (1 + S_SOFT);   // a soft edge runs down the hull and back
            if (ph < S_ON + S_OUT) g = sm((fq - u) / S_SOFT) * steady + (f < 1.3 ? 0.9 * Math.exp(-Math.pow((u - fq + S_SOFT / 2) * 5, 2)) * sm(f * 6) : 0); }
          else if (ph < S_ON) { const f = ph / S_IN; g = u < f ? steady + 2.2 * Math.exp(-Math.pow((u - f) * 10, 2)) : 0; }
          else if (ph < S_ON + S_OUT) { const f = 1 - (ph - S_ON) / S_OUT; g = u < f ? 0.62 + 2.6 * Math.exp(-Math.pow((u - f) * 10, 2)) : 0; }
          if (view.tod !== "night") g *= SDAY; g *= shieldK * eyeOut; if (g > 0.004) put(shieldIds[b], SMs, 0, 0, g, g, g); } }
      // the great turrets sweep slowly, each in its own time; the radar turns; the running lights pulse, the white ones flash
      // in the hall view only what stands on the deck stays (the turrets before the hall), nothing that stood on what is cut off
      for (const q of ship.turrets) if (!deckOnly || q[2] <= cutZ + 0.05) put(id["ship:turret"], mulM(SM, trs(q[0], q[1], q[2], q[4] * Math.PI / 180 + 0.5 * Math.sin(t * 0.22 + q[5]), 0, q[3])));
      for (const q of ship.radars) if (!deckOnly) put(id["ship:radar"], mulM(SM, trs(q[0], q[1], q[2], t * 1.3, 0, q[3])));
      for (const q of ship.lights) { if (deckOnly && q[2] > cutZ) continue; const on = q[3] === 2 ? (fr(t * 0.9) < 0.1 || (fr(t * 0.9) > 0.2 && fr(t * 0.9) < 0.3) ? 1 : 0) : 0.7 + 0.3 * Math.sin(t * 2.2 + q[3] * 3);
        if (on > 0) put(lampIds[q[3]], mulM(SM, trs(q[0], q[1], q[2], 0, 0, 0.14 * on))); }
      // the engines: three flames inside one another per bell (blue, pale, white), four shock diamonds that run down the
      // flame, a flicker on length and width, a slow surge of thrust every 16 s
      const surge = 1 + 0.35 * Math.pow(Math.max(0, Math.sin(t * 0.39)), 6);
      ship.nozzles.forEach((nz, i) => { const r = nz[3], f = 1 + 0.1 * Math.sin(t * 23 + i * 1.7) + 0.07 * Math.sin(t * 37 + i * 0.9) + 0.05 * Math.sin(t * 61 + i * 2.3), len = r * 7.5 * f * surge, wob = 1 + 0.06 * Math.sin(t * 29 + i);
        put(flameOut, mulM(SM, trsS(nz[0], nz[1], nz[2], 0, len, r * 0.8 * wob, r * 0.8 * wob))); put(flameMid, mulM(SM, trsS(nz[0], nz[1], nz[2], 0, len * 0.58, r * 0.52, r * 0.52)));
        put(flameIn, mulM(SM, trsS(nz[0], nz[1], nz[2], 0, len * 0.26, r * 0.3, r * 0.3)));
        // six thin tongues round each flame, each with its own length, so the edge licks and is never one smooth cone
        for (let q = 0; q < 6; q++) { const a = q * Math.PI / 3 + i, g = 0.55 + 0.45 * Math.abs(Math.sin(t * (17 + q * 3.1) + i * 2 + q)); put(flameMid, mulM(SM, trsS(nz[0] - 0.1 * r, nz[1] + Math.cos(a) * r * 0.5, nz[2] + Math.sin(a) * r * 0.5, 0, len * 0.5 * g, r * 0.2, r * 0.2))); }
        for (let d = 0; d < 4; d++) { const p = fr((d + t * 1.7 + i * 0.37) / 4), k = (1 - p) * (0.6 + 0.4 * Math.sin(p * Math.PI)); put(diaId, mulM(SM, trsS(nz[0] - len * (0.1 + 0.55 * p), nz[1], nz[2], 0, r * 0.5 * k, r * 0.26 * k, r * 0.26 * k))); } }); }
    for (let k = 0; k < 3; k++) put(id["orbit" + k], trs(0, 0, 2.2, t * (0.25 + 0.12 * k) * (k % 2 ? -1 : 1)));
    // cars by mesh (sorted once, below)
    for (const c of carsByMesh) {
      if (c.kind === "ave") { const L0 = R.inner + 0.7, L1 = R.outer - 0.7, s = fr((t * c.sp / (L1 - L0) + c.ph) / 2) * 2, out = s < 1, d = L0 + (out ? s : 2 - s) * (L1 - L0);
        const lane = out ? 0.2 : -0.2, nx = -Math.sin(c.th), ny = Math.cos(c.th);
        put(c.mesh, trs(Math.cos(c.th) * d + nx * lane, Math.sin(c.th) * d + ny * lane, 0, c.th + (out ? 0 : Math.PI))); }
      else { const th = c.th - t * c.sp / c.r; put(c.mesh, trs(Math.cos(th) * c.r, Math.sin(th) * c.r, 0, th - Math.PI / 2)); }
    }
    for (const r of robots) { const a = t * 0.5 + r.ph, x = r.x + Math.cos(a) * r.r, y = r.y + Math.sin(a) * r.r; put(id.robot, trs(x, y, 0.04 + 0.04 * Math.sin(t * 3 + r.ph), a + Math.PI / 2 + Math.PI / 4)); }
    // cars on the grown streets: each drives its street to the end and back, on its own side
    for (const c of segCars) { const s = c.s, u = fr((t * c.sp / (s.len - 1) + c.ph) / 2) * 2, out = u < 1, dd = 0.5 + (out ? u : 2 - u) * (s.len - 1), lane = out ? -0.2 : 0.2;
      put(c.mesh, trs(s.x0 + Math.cos(s.ang) * dd - Math.sin(s.ang) * lane, s.y0 + Math.sin(s.ang) * dd + Math.cos(s.ang) * lane, 0, s.ang + (out ? 0 : Math.PI))); }
    if (hall) put(id.hall, trs(hall.x, hall.y, 0));
    const walkAt: { id: string; x: number; y: number; z: number }[] = [];
    if (walk) { const ws = walk.tick(dt / 1000);
      if (ws.length && roomFile["core-bots"] !== "ok") void loadRoom("core-bots");
      ws.forEach((w, i) => { if (roomFile["core-bots"] !== "ok") return;
        person("core-bots|", LOOKS[w.look], w.x, w.y, 0.012, WK, w.face, poseOf("move", t, w.walked / WK, i));
        walkAt.push({ id: w.id, x: w.x, y: w.y, z: 0.012 + WK * (rigOf("core-bots|", LOOKS[w.look]).height + 0.04) }); }); }
    rf.frame(t, dt / 1000, put, night === 1, e);
    if (view.wx !== "clear") {
      // drops keep their size on screen: a close view (a floor, a street) gets smaller drops in a smaller box round the camera
      const snow = view.wx === "snow", span = Math.min(26, view.dist * 0.7), ds = Math.max(0.12, Math.min(1, view.dist / 30)), zt = 14 * Math.max(0.3, ds);
      for (const d of drops) { const z = fr(d.z - t * (snow ? 0.06 : 0.9) * d.s / Math.max(0.3, ds)) * zt; const sw = snow ? Math.sin(t + d.x * 9) * 0.4 * ds : 0;
        put(snow ? snowId : rainId, trs(view.tx + d.x * span + sw, view.ty + d.y * span, z, 0, 0, ds)); }
    }
    eng.set_inst3(IB.subarray(0, iN * INST));
    eng.frame(now, W, Hh);
    // name tags above each house; a tag never sits on another (the owner's label rule, 2026-12-16: "invent the new way for
    // the lanel display"): nearer and busier houses keep their place, the others step up above them, with a thin leader
    fno++; const cw = cv.clientWidth || 1, chh = cv.clientHeight || 1, placed: number[][] = [];
    const inHall = focus.kind === "ship";
    const order = H.map((h) => { const m = mesh["house:" + h.style]; const top = inHall ? (hallAt[h.t.id] ? proj(hallAt[h.t.id]) : null) : proj([h.x, h.y, (m?.hi[2] ?? 2) * HK + 0.5]), foot = proj([h.x, h.y, (m?.hi[2] ?? 2) * HK]), base = inHall ? null : proj([h.x, h.y, 0]);
      const busy = h.t.floors.reduce((a, f) => a + f.waits * 10 + f.working, 0), d = Math.hypot(h.x - e[0], h.y - e[1]); return { h, top, foot, base, waits: h.t.floors.reduce((a, f) => a + f.waits, 0), key: -busy * 100 + d }; }).sort((a, b) => a.key - b.key);
    // on a phone (the canvas stands upright) the town is far and its houses share a small patch, so the name tags piled up
    // over the ship and under the corner; there each house shows a state dot and its name comes on a tap (the owner,
    // 2026-12-25: "C. Dots on the phone, names on tap"). The dots are placed first; the one opened name goes last, above them.
    const dots = cw < chh || (inHall && chh < 480);   // the hall on a phone on its side too: no height for its rows of names
    if (dots) order.sort((a, b) => +(tags[a.h.t.id]?.dataset.open === "1") - +(tags[b.h.t.id]?.dataset.open === "1"));
    if (fno % 30 === 1) { const c = cv.getBoundingClientRect(), host = cv.closest(".ow-world") ?? document;   // the ask box and the dock stand in the Office's outer box, beside the stage
      const zone = (sel: string, at: ParentNode = host) => [...at.querySelectorAll<HTMLElement>(sel)].filter((q) => q.getClientRects().length).map((q) => { const r = q.getBoundingClientRect(); return [(r.left - c.left) / cw * VW, (r.top - c.top) / chh * VH, (r.right - c.left) / cw * VW, (r.bottom - c.top) / chh * VH]; });
      coverZ = zone(".oo-ask"); dockZ = zone(".oo-dock, .oo-hud, .rf-bar, .oo-demo"); cornerZ = [...zone(".ow-head-c > *"), ...zone(".split-leave", document)]; barZ = zone(".oo-strip:not(.oo-inline)"); }
    const covered = (x0: number, y0: number, x1: number, y1: number) => coverZ.some((q) => x0 < q[2] && q[0] < x1 && y0 < q[3] && q[1] < y1);
    if (dots || !inHall) placed.push(...dockZ);
    if (!inHall) placed.push(...cornerZ);   // no name under the corner's ≡ and "Town · North" chips (seen on the phone, 2026-12-27)
    if (inHall && !dots) placed.push([0, 0, 620 / cw * VW, 72 / chh * VH], [0, Math.min(VH - 86 / chh * VH, ...dockZ.map((q) => q[1])), VW, VH]);   // the hall's corner chips and the dock: no name on them
    // many houses in view (from about 25 on a full screen): the ones with work or a question and the nearest keep their
    // names, the rest show the phone's dot until you zoom in, tap one or reach it with Tab
    // shortcut: one name per 72 px of width, a guess at their size; use the measured sizes if short names leave gaps
    const most = dots || inHall ? Infinity : Math.max(8, Math.round(cw / 72)); let onFloor = 0, named = 0;
    /** the first free row from y0 (a tag's foot) up or down, for a tag of this width, height and gap */
    const row = (x: number, w: number, hh: number, mx: number, my: number, y0: number, down: boolean) => { let yy = y0;
      for (let k = 0; k < 12 + H.length; k++) { const r = [x - w / 2 - mx, yy - hh - my, x + w / 2 + mx, yy + my]; const hit = placed.find((q) => r[0] < q[2] && q[0] < r[2] && r[1] < q[3] && q[1] < r[3]); if (!hit) break; yy = down ? hit[3] + hh + 4 : hit[1] - 2; }
      return yy; };
    /** in the town a name stands above its house, or under its roof when there is no room up to the canvas edge; null: no row on the canvas */
    const townRow = (x: number, w: number, hh: number, mx: number, my: number, y0: number) => { let yy = row(x, w, hh, mx, my, y0, false); if (yy - hh < 4) yy = row(x, w, hh, mx, my, Math.max(y0 + 6, 4) + hh, true); return yy > VH - 4 ? null : yy; };
    /** a name's own size, also while it is a dot: measured as a name once, and again when the canvas changes size */
    const sizeAsName = (el: HTMLElement) => { let q = nameSize.get(el); const isDot = el.dataset.dot === "1";
      if (!q || q[3] !== cw || (!isDot && fno - q[2] > 30)) { if (isDot) { delete el.dataset.dot; el.style.removeProperty("--lx"); tagSize.delete(el); } q = [el.offsetWidth, el.offsetHeight, fno, cw]; nameSize.set(el, q); }
      return [q[0] / cw * VW, q[1] / chh * VH]; };
    /** places one tag that is not a house's: a walker's, a hall's, the ship's, a leader's */
    const stand = ({ el, p: p0, on, pin, under, key }: Stand) => {
      if (!el) return;
      if (!on || !p0 || (!pin && (p0[0] < -50 || p0[0] > VW + 50 || p0[1] < -50 || p0[1] > VH + 50))) { el.style.visibility = "hidden"; return; }
      const p = pin ? [Math.max(0, Math.min(VW, p0[0])), Math.max((el.offsetHeight + 66) / chh * VH, Math.min(VH - 8, p0[1]))] : p0;
      let sz = tagSize.get(el); if (!sz || fno - sz[2] > 30) { sz = [el.offsetWidth, el.offsetHeight, fno]; tagSize.set(el, sz); }
      const w = sz[0] / cw * VW, hh = sz[1] / chh * VH; let y = p[1];
      // whole inside the screen's sides on every screen, the leader still on its thing (the owner, 2026-12-25: "Fix Same keep-inside rule as on the phone")
      const x = Math.max(w / 2 + 8, Math.min(VW - w / 2 - 8, p[0]));
      // under: the tag stands under its thing (the Report leader among the dots on a phone) and steps down past what is there
      const fitS = (y0: number, down: boolean) => row(x, w, hh, 3, 2, y0, down);
      y = under ? fitS(p[1] + hh + 6, true) : fitS(p[1], false); if (under && y > VH - 4) y = fitS(p[1], false);
      // a walker's name pushed past the top (bigger tags, 2026-12-27) stands under its walker instead; with no room there it waits
      const top0 = key ? (66 / chh) * VH : 2;
      if (y - hh < top0) { y = fitS(p[1] + hh + 6, true); if (y > VH - 4 || y - hh < top0) { if (!key && !pin) { el.style.visibility = "hidden"; return; }
        // no free place at all: over a dot if it must, never behind the dock
        y = Math.min(VH - 4, ...dockZ.filter((q) => x - w / 2 < q[2] && q[0] < x + w / 2).map((q) => q[1] - 4), Math.max(top0 + hh, y)); } }
      placed.push([x - w / 2 - 3, y - hh - 2, x + w / 2 + 3, y + 2]);
      if (covered(x - w / 2, y - hh, x + w / 2, y)) { el.style.visibility = "hidden"; return; }
      putAt(el, x, y);
      const lift = y > p[1] ? 0 : p[1] - y; el.style.setProperty("--lead", lift > 1 ? (lift / VH * chh) + "px" : "0px");
      el.style.setProperty("--lx", ((p[0] - x) / VW * cw) + "px");
    };
    // the ship's own tag, "Report", above its cathedral (the hall is under it); in the hall the leader's tag over his head
    // The ship's tag is the way into the hall, so it never leaves the canvas: with the ship past an edge it waits at that edge
    // (under the corner chips at the top), as long as the ship is before the camera
    // it takes its place before the houses' names, so it is never the one pushed away
    if (ship && shipM) { const q = xf(shipM, [HALL_AT[0], 0, 7.4, 1]); stand({ el: shipTag, p: proj([q[0], q[1], q[2]]), on: focus.kind === "town" && !rf.active(), pin: true }); }
    // a low canvas (a phone on its side, Present on a phone) has no free row left after the dots: there the leader's name goes first
    const leader: Stand = { el: leaderTag, p: leaderAt ? proj(dots && leaderFt ? leaderFt : leaderAt) : null, on: inHall, under: dots && !!leaderFt, key: true }, leadFirst = dots && inHall && chh < 480;
    if (leadFirst) stand(leader);
    // in the town (not as phone dots) a house's tag is hidden until the camera comes close: it shows when the house stands
    // at least nearPx() tall on screen, hides again under 85% of it; a house that waits on the owner keeps its tag and its !
    // (the 2026-12-20 "!" order, held until the owner picks); the ≡ menu's "All" shows every tag
    const nearOn = !dots && !inHall && focus.kind === "town" && !tagsAll(), NP = nearPx(), tn: typeof tagNear = [];
    // the hovered house: the one under the pointer, else the nearest axis within HOVER_PX (css px); the one hovered now keeps
    // its name up to 1.3 times as far, so the name does not blink at the edge
    let hov = "";
    if (nearOn && hoverAt) { if (hoverHit && order.some((o) => o.h.t.id === hoverHit)) hov = hoverHit;
      else { let bd = HOVER_PX; const sx = cw / VW, sy = chh / VH;
        for (const o of order) { if (!o.base || !o.foot) continue; const ax = o.base[0] * sx, ay = o.base[1] * sy, bx = o.foot[0] * sx, by = o.foot[1] * sy, px = hoverAt[0] * sx, py = hoverAt[1] * sy;
          const vx = bx - ax, vy = by - ay, l2 = vx * vx + vy * vy || 1, t = Math.max(0, Math.min(1, ((px - ax) * vx + (py - ay) * vy) / l2)), d = Math.hypot(px - ax - t * vx, py - ay - t * vy) / (o.h.t.id === hoverId ? 1.3 : 1);
          if (d < bd) { bd = d; hov = o.h.t.id; } } } }
    hoverId = hov;
    for (const o of order) {
      const el = tags[o.h.t.id]; if (!el) continue; const p = o.top;
      if (focus.kind !== "town" && !inHall) { el.style.visibility = "hidden"; continue; }
      if (!p || p[0] < -50 || p[0] > VW + 50 || p[1] < -50 || p[1] > VH + 50) { el.style.visibility = "hidden"; continue; }
      if (nearOn) { const px = o.base && o.foot ? (o.base[1] - o.foot[1]) / VH * chh : 0, was = el.dataset.near === "1", hover = o.h.t.id === hov, near = hover || px >= (was ? NP * 0.85 : NP);
        if (near !== was) { if (near) el.dataset.near = "1"; else delete el.dataset.near; }
        tn.push({ id: o.h.t.id, px: Math.round(px), near, shown: near || o.waits > 0, waits: o.waits, hover });
        if (!near && o.waits === 0) { el.style.visibility = "hidden"; continue; } }
      else if (el.dataset.near) delete el.dataset.near;
      const free = el.dataset.open !== "1" && !(el === document.activeElement && el.matches(":focus-visible")); let far = free && ++named > most;
      // no row left for its name: a dot, never a name cut at the edge or under the dock
      if (free && !far && !dots && !inHall) { const [w, hh] = sizeAsName(el); far = townRow(Math.max(w / 2 + 8, Math.min(VW - w / 2 - 8, p[0])), w, hh, 3, 2, p[1]) === null; }
      const dot = dots || far;
      if (dot !== (el.dataset.dot === "1")) { if (dot) el.dataset.dot = "1"; else { delete el.dataset.dot; el.style.removeProperty("--lx"); } tagSize.delete(el); }
      if (far) { delete el.dataset.below; delete el.dataset.side; const dw = 26 / cw * VW, dh = 24 / chh * VH, x = Math.max(dw / 2, Math.min(VW - dw / 2, p[0])), y0 = Math.max(dh, Math.min(VH - 2, p[1]));
        // behind a name the dot steps over or under it, the shorter way; a long way off it stays on its house
        const y = [false, true].map((down) => row(x, dw, dh, 0, 0, y0, down)).filter((v) => v >= dh && v <= VH - 2 && Math.abs(v - y0) < 60 / chh * VH).sort((a, b) => Math.abs(a - y0) - Math.abs(b - y0))[0] ?? y0;
        if (dockZ.some((q) => x > q[0] && x < q[2] && y > q[1] && y - dh < q[3])) { el.style.visibility = "hidden"; continue; }   // its house is behind the dock
        placed.push([x - dw / 2, y - dh, x + dw / 2, y]);
        putAt(el, x, y); el.style.setProperty("--lead", y < y0 - 1 ? (y0 - y) / VH * chh + "px" : "0px"); el.style.removeProperty("--lx"); continue; }
      // tag sizes are read from the page twice a second, not every frame (each read forces a layout); at once when a dot opens
      const open = dots && el.dataset.open === "1" ? 1 : 0;
      let sz = tagSize.get(el); if (!sz || fno - sz[2] > 30 || sz[3] !== open) { sz = [el.offsetWidth, el.offsetHeight, fno, open]; tagSize.set(el, sz); }
      const w = sz[0] / cw * VW, hh = sz[1] / chh * VH; let y = p[1];
      // in the hall (not as dots) a name stands outside the hall, never on the people, with a leader to its avatar: in rows
      // (the far side's above the hall, the near side's below it) when the hall lies across the screen, in two columns
      // (left and right of it) when it runs into the screen; a name that would leave the screen goes back over its head
      const rows = inHall && !dots && hallScr ? hallScr : null, cols = !!rows && rows.right - rows.left < (rows.bot - rows.top) * 0.9;
      const fit = (x0: number, y0: number, down: boolean) => row(x0, w, hh, mx, my, y0, down);
      const mx = dots && !open ? 0 : 3, my = dots && !open ? 0 : 2, inX = (v: number) => Math.max(w / 2 + 8, Math.min(VW - w / 2 - 8, v));
      let x = inX(p[0]), side = "", below = false, ft: number[] | null = null;
      if (rows && cols) { const lf = p[0] < rows.midx; side = lf ? "l" : "r"; x = inX(lf ? rows.left - 14 - w / 2 : rows.right + 14 + w / 2); y = fit(x, p[1] + hh / 2, false); }
      else if (rows) { below = p[1] > rows.mid; ft = below ? proj(hallFt[o.h.t.id]) : null; x = inX(p[0]); y = fit(x, below ? Math.max(ft ? ft[1] : p[1], rows.bot) + hh + 8 : Math.min(p[1], rows.top) - 6, below); }
      else y = fit(x, y, false);
      const out = () => y - hh < 2 || y > VH - 2 || placed.some((q) => x - w / 2 < q[2] && q[0] < x + w / 2 && y - hh < q[3] && q[1] < y);
      // a full row (the owner, 2026-12-25: "fix the name"; one name stood on the hall floor): the name slides sideways in its
      // row, its leader still under it, then tries the other row, then a column beside the hall; only then over its head
      if (rows && !cols && out()) { const x0 = inX(p[0]), rowY = () => (below ? Math.max(ft ? ft[1] : p[1], rows.bot) + hh + 8 : Math.min(p[1], rows.top) - 6);
        const slide = () => { for (let k = 1; k * 10 <= w / 2 - 12; k++) for (const s of [1, -1]) { x = inX(x0 + s * k * 10); y = fit(x, rowY(), below); if (!out()) return true; } return false; };
        if (!slide()) { below = !below; ft = below ? proj(hallFt[o.h.t.id]) : null; x = x0; y = fit(x, rowY(), below);
          if (out() && !slide()) { below = false; const lf = p[0] < rows.midx; side = lf ? "l" : "r"; x = inX(lf ? rows.left - 14 - w / 2 : rows.right + 14 + w / 2); y = fit(x, p[1] + hh / 2, false); } } }
      if (rows && (out() || (side === "l" && x + w / 2 > p[0]) || (side === "r" && x - w / 2 < p[0]))) { side = ""; below = false; x = inX(p[0]); y = fit(x, p[1], false); }
      // in the hall a name is the way into its project's report (the owner, 2026-12-27: "I want the project avatar has their
      // report with latest status display without need to ask"), so it never stands past the canvas top or under the corner
      // chips: pushed up there, it steps down below them (on desktop names stood under the page's top bar and took no tap)
      if (inHall) { const top0 = (66 / chh) * VH; if (y - hh < top0) { side = ""; y = fit(x, top0 + hh, true); below = y > p[1]; }
        // Present on a phone: more dots than rows between the corner and the dock; the rest stand beside the column, never past the foot
        for (let k = 1; dots && y > VH - 4 && k < 9; k++) for (const s of [1, -1]) if (y > VH - 4) { x = inX(p[0] + s * k * (w + 2)); y = fit(x, top0 + hh, true); } }
      // in the town too: a short canvas (Split on a laptop) pushed names past its top edge
      else { y = townRow(x, w, hh, mx, my, p[1]) ?? Math.max(hh + 4, Math.min(VH - 4, p[1])); below = y > p[1]; }
      placed.push([x - w / 2 - mx, y - hh - my, x + w / 2 + mx, y + my]);
      if (rows && hallQuad) { const cy = y - hh / 2, sg = hallQuad.map((a, i) => { const b = hallQuad![(i + 1) % 4]; return (b[0] - a[0]) * (cy - a[1]) - (b[1] - a[1]) * (x - a[0]); }); if (sg.every((v) => v > 0) || sg.every((v) => v < 0)) onFloor++; }   // a name standing on the hall itself (checks read it: 0)
      if (covered(x - w / 2, y - hh, x + w / 2, y)) { el.style.visibility = "hidden"; continue; }
      putAt(el, x, y, below);
      if (below !== (el.dataset.below === "1")) { if (below) el.dataset.below = "1"; else delete el.dataset.below; }
      if (side !== (el.dataset.side ?? "")) { if (side) el.dataset.side = side; else delete el.dataset.side; }
      const lift = side ? (side === "l" ? p[0] - (x + w / 2) : x - w / 2 - p[0]) / VW * cw : (below ? y - hh - (ft ? ft[1] : p[1]) : p[1] - y) / VH * chh; el.style.setProperty("--lead", lift > 1 ? lift + "px" : "0px");
      if ((dots || rows || x !== p[0]) && !side) el.style.setProperty("--lx", ((p[0] - x) / VW * cw) + "px"); else if (el.style.getPropertyValue("--lx")) el.style.removeProperty("--lx");
    }
    hallOnFloor = onFloor; tagNear = tn;
    // the walkers' tags and the hall's, in the town only; placed after the houses', never on one of them
    const ftags: { el: HTMLElement | null; p: number[] | null }[] = walkAt.map((w) => ({ el: freeTags[w.id], p: proj([w.x, w.y, w.z]) }));
    for (const [sid, el] of Object.entries(freeTags)) if (el && !walkAt.some((w) => w.id === sid)) el.style.visibility = "hidden";
    if (hall) ftags.unshift({ el: hallTag, p: proj([hall.x, hall.y, (mesh.hall?.hi[2] ?? 1) + 0.35]) });
    const stags: Stand[] = ftags.map((x) => ({ ...x, on: focus.kind === "town" }));
    // key: the leader's tag is the way into his ask box, so it never hides past the top or stands under the corner chips: it
    // steps under him, and with no room there it waits below the chips (the owner, 2026-12-27: "do all and push", on the
    // desktop tap that hit the page's top bar, where his tag stood pushed up past the hall's name rows)
    if (!leadFirst) stags.push(leader);
    stags.forEach(stand);
    if (tower) {   // UI/UX Hall: "UI/UX Hall" above the tower; the state of the app above the house the beam is on
      if (!TW.tag && hallTag?.parentElement) { const mk = (cls: string) => { const el = document.createElement("div"); el.className = "ow-label ow-tower-tag " + cls; el.style.visibility = "hidden"; el.style.pointerEvents = "none"; hallTag!.parentElement!.appendChild(el); return el; };
        TW.tag = mk("ow-ux-tag"); TW.mark = mk("ow-ux-mark");
        // the tower's tag is the way into its gate hall, as the ship's "Report" tag is into its hall
        TW.tag.style.pointerEvents = "auto"; TW.tag.style.cursor = "pointer"; TW.tag.title = "The UI/UX Hall: tap to fly into its gate hall"; TW.tag.dataset.ux = "tower"; TW.tag.addEventListener("click", (ev) => { ev.stopPropagation(); uxTapCb?.(); }); }
      if (TW.tag && TW.dirty) { TW.dirty = false; tagSize.delete(TW.tag); const all = Object.values(UXA), nf = all.filter((a) => (a.fails ?? 0) > 0).length, nc = all.filter((a) => a.fails === 0).length, nn = all.filter((a) => a.fails === null).length;
        TW.tag.innerHTML = '<i class="ow-hall-dot" style="background:#ffd27a"></i>UI/UX Hall<u class="h" data-s="' + (!all.length ? "none" : nf ? "fail" : nc ? "clear" : "none") + '">' + (!all.length ? "no apps yet" : nf ? nf + " fail" : nc ? nc + " clear" : nn + " not measured") + "</u>"; }
      const h = TW.on ? H.find((q) => q.t.id === TW.on) : undefined;
      if (TW.mark) { const a = h ? UXA[h.t.id] : undefined, key = h ? h.t.id + TW.state : "";
        if (TW.mark.dataset.k !== key) { TW.mark.dataset.k = key; if (a) { const c = TW.state === "fail" ? "#ff6b5e" : TW.state === "clear" ? "#6fe08a" : "#b8bfc9";
          TW.mark.innerHTML = '<i class="ow-hall-dot" style="background:' + c + '"></i>' + a.app + '<u class="h" data-s="' + TW.state + '">' + (a.fails === null ? "not measured" : a.fails > 0 ? a.fails + " fail" : "clear") + "</u>"; tagSize.delete(TW.mark); } } }
      const mine: [HTMLElement | null, number[] | null][] = [[TW.mark, h ? proj([h.x, h.y, (mesh["house:" + h.style]?.hi[2] ?? 2) * HK + 1.3]) : null], [TW.tag, proj([TW.x, TW.y, tower.top * UXK + 0.3])]];
      const top = (cw < 600 ? 150 : 96) / chh * VH, free = (r: number[]) => !placed.some((q) => r[0] < q[2] && q[0] < r[2] && r[1] < q[3] && q[1] < r[3]);
      for (const [el, p] of mine) { if (!el) continue;
        if (focus.kind !== "town" || !p || p[0] < -50 || p[0] > VW + 50 || p[1] < -260 || p[1] > VH + 50) { el.style.visibility = "hidden"; continue; }
        let sz = tagSize.get(el); if (!sz || fno - sz[2] > 30) { sz = [el.offsetWidth, el.offsetHeight, fno]; tagSize.set(el, sz); }
        const w = sz[0] / cw * VW, hh = sz[1] / chh * VH, x = Math.min(VW - w / 2 - 8, Math.max(w / 2 + 8, p[0])), box = (y: number) => [x - w / 2 - 3, y - hh - 2, x + w / 2 + 3, y + 2];
        let y = Math.max(hh + top, p[1]), ok = false;
        for (let k = 0; k < 40 && y - hh >= top; k++) { if (free(box(y))) { ok = true; break; } y -= hh * 0.5; }   // up from its place
        if (!ok) { y = Math.max(hh + top, p[1]); for (let k = 0; k < 40 && y < VH - 90; k++) { if (free(box(y))) { ok = true; break; } y += hh * 0.5; } }   // else down
        if (!ok) { el.style.visibility = "hidden"; continue; }
        placed.push(box(y)); putAt(el, x, y);
        const lift = p[1] - y; el.style.setProperty("--lead", lift > 1 && Math.abs(x - p[0]) < 2 ? (lift / VH * chh) + "px" : "0px"); }
    }
    // the gate hall's tags, made here once: each gate's name and count above its signal lamp, the leader's and each app's
    // above the head, the clear court's on its ring; the 13 stands' names in two columns outside the hall, sorted by height,
    // each joined to its stand's lamp by a line (the owner's label rule, 2026-12-16: never stacked on the things). On a
    // narrow screen there is no room for columns: a stand shows its name only when it has a measure.
    if (tower) { const par = hallTag?.parentElement ?? null, NS = "http://www.w3.org/2000/svg";
      if (par && !UXT.root) { const root = document.createElement("div"); root.className = "ow-uxh"; root.style.display = "none";
        const svg = document.createElementNS(NS, "svg"); svg.setAttribute("viewBox", "0 0 " + VW + " " + VH); svg.setAttribute("preserveAspectRatio", "none"); root.appendChild(svg);
        const mk = (kind: string) => { const el = document.createElement("div"); el.className = "ow-label ow-tower-tag ow-uxh-tag"; el.dataset.ux = kind; el.style.visibility = "hidden"; root.appendChild(el); return el; };
        for (const k of Object.keys(UXN)) { UXT.rule[k] = mk(k); }
        UXT.lead = mk("leader"); UXT.court = mk("court");
        // the leader's tag opens her ask box (the owner, 2026-12-25: "I want 'check <app>' from her, like the Report leader's Ask")
        UXT.lead.style.cursor = "pointer"; UXT.lead.addEventListener("click", (ev) => { ev.stopPropagation(); uxAskCb?.(); }); par.appendChild(root); UXT.root = root; uxDirty = true; }
      const show = focus.kind === "ux" && uxLive && !!uxMan;
      if (UXT.root && (UXT.root.style.display !== "none") !== show) UXT.root.style.display = show ? "" : "none";
      if (show && UXT.root && uxMan) { const um = uxMan, root = UXT.root, rad = Math.PI / 180, phone = cw < 700;
        if (uxDirty || root.dataset.ph !== String(phone)) { uxDirty = false; root.dataset.ph = String(phone);
          while (UXT.app.length < UXL.length) { const el = document.createElement("div"); el.className = "ow-label ow-tower-tag ow-uxh-tag"; el.dataset.ux = "app"; el.style.visibility = "hidden"; root.appendChild(el); UXT.app.push(el);
            el.addEventListener("click", (ev) => { ev.stopPropagation(); // a tap on an app's name walks to its project's house, as a name does in the ship's hall (the owner, 2026-12-25: "go: it walks to the app's house, as in the ship hall"); on a phone the first tap opens the dot's name
              const ap = UXL[UXT.app.indexOf(el)]; if (el.dataset.dot && el.dataset.open !== "1") { for (const a of UXT.app) { delete a.dataset.open; tagSize.delete(a); } el.dataset.open = "1"; return; } if (ap) uxAppCb?.(ap.pid); }); }
          const DOT = { fail: "#d93025", clear: "#1d8f4e", none: "#8d96a3" };
          const dot = (c: string) => '<i class="ow-hall-dot" style="background:' + c + '"></i>', chip = (s: UxSt, txt: string) => '<u class="h" data-s="' + s + '">' + txt + "</u>";
          const esc = (s: string) => s.replace(/[&<>]/g, (ch) => (ch === "&" ? "&amp;" : ch === "<" ? "&lt;" : "&gt;"));
          for (const k of Object.keys(UXN)) { const r = uxS.rule[k], el = UXT.rule[k], gate = k[0] === "W";
            el.innerHTML = dot(DOT[r.st]) + (phone ? k : k + " " + UXN[k]) + (r.st === "fail" ? chip("fail", gate ? r.n + (r.n === 1 ? " fail" : " fails") : r.n + " small") : r.st === "clear" ? chip("clear", "clear") : gate ? chip("none", "no measure") : "");
            el.title = k + " " + UXN[k] + ": " + (r.st === "fail" ? r.n + (gate ? " wall fails over " : " small tap targets over ") + r.apps + (r.apps === 1 ? " app" : " apps") : r.st === "clear" ? "no app fails it" : "no measure yet"); tagSize.delete(el); }
          if (UXT.lead) { UXT.lead.innerHTML = dot("#2f8f8a") + "UI/UX · Leader" + '<u class="h">' + (UXL.length ? UXL.length + (UXL.length === 1 ? " app" : " apps") : "no apps yet") + '</u><b class="ow-ask">Ask</b>'; UXT.lead.title = "The UI/UX Hall's leader, the checker: tap to ask her for a check of an app"; tagSize.delete(UXT.lead); }
          if (UXT.court) { const n = uxS.at.filter((x) => x === "clear").length; UXT.court.innerHTML = dot(DOT.clear) + "Clear court" + chip("clear", n + (n === 1 ? " app" : " apps")); UXT.court.title = "Apps with 0 wall fails stand here"; tagSize.delete(UXT.court); }
          UXT.app.forEach((el, i) => { const ap = UXL[i]; if (!ap) { el.style.visibility = "hidden"; return; } const s: UxSt = ap.walls === null ? "none" : ap.walls > 0 ? "fail" : "clear";
            // on a phone an app is a state dot and its name comes on a tap (the owner, 2026-12-25, for the town's houses: "C. Dots on the phone, names on tap")
            if (phone) { el.dataset.dot = "1"; el.dataset.state = s === "fail" ? "wait" : s === "clear" ? "clear" : "idle"; } else { delete el.dataset.dot; delete el.dataset.open; delete el.dataset.state; }
            el.style.cursor = "pointer"; el.title = ap.app + ": tap to go to its project's house";
            el.innerHTML = dot(DOT[s]) + "<span>" + esc(ap.app) + "</span>" + chip(s, ap.walls === null ? "not measured" : ap.walls > 0 ? ap.walls + (ap.walls === 1 ? " wall fail" : " wall fails") : "clear"); tagSize.delete(el); }); }
        // the dock's top is read from the page twice a second (on a phone it is three rows tall): no name stands on it
        if (UXT.dock < 0 || fno % 30 === 0) { const d = document.querySelector(".oo-dock") as HTMLElement | null; UXT.dock = d && d.offsetParent ? Math.max(0, cv.getBoundingClientRect().bottom - d.getBoundingClientRect().top) + 8 : 24;
          const c = document.querySelector(".ow-over-s .ow-head-c") as HTMLElement | null; UXT.corner = c && c.offsetParent ? Math.max(0, c.getBoundingClientRect().bottom - cv.getBoundingClientRect().top) + 8 : 24; }
        const top = UXT.corner / chh * VH, bot = VH - Math.max(24, UXT.dock) / chh * VH, boxes: number[][] = []; let shown = 0, hidden = 0;
        const sizeOf = (el: HTMLElement) => { let sz = tagSize.get(el); if (!sz || fno - sz[2] > 30) { sz = [el.offsetWidth, el.offsetHeight, fno]; tagSize.set(el, sz); } return [sz[0] / cw * VW, sz[1] / chh * VH]; };
        const free = (r: number[]) => r[1] >= top && r[3] <= bot && r[0] >= 2 && r[2] <= VW - 2 && !boxes.some((q) => r[0] < q[2] && q[0] < r[2] && r[1] < q[3] && q[1] < r[3]);
        const setAt = (el: HTMLElement, x: number, y: number) => { putAt(el, x, y); shown++; };
        const hide = (el: HTMLElement) => { el.style.visibility = "hidden"; hidden++; };
        // a tag above its thing; where that place is taken it steps up with a leader, else it stands under the thing
        const over = (el: HTMLElement | null, p: number[] | null) => { if (!el) return; if (!p) { hide(el); return; }
          const [w, hh] = sizeOf(el), bx = (x: number, y: number) => [x - w / 2 - 3, y - hh - 2, x + w / 2 + 3, y + 2]; let at: number[] | null = null;
          // the free place nearest the thing: straight above it first, then under it, then a little to a side
          let best = 1e9; for (const dx of [0, -0.55, 0.55, -1.1, 1.1]) { const x = Math.max(w / 2 + 8, Math.min(VW - w / 2 - 8, p[0] + dx * w));
            for (let k = -16; k < 16; k++) { const y = k < 0 ? p[1] + hh + 10 + (-k - 1) * hh * 0.5 : p[1] - k * hh * 0.5, c = Math.hypot((x - p[0]) * 1.3, y - hh / 2 - p[1]) + (k < 0 ? hh * 0.4 : 0); if (c < best && free(bx(x, y))) { best = c; at = [x, y]; } } }
          if (!at) { hide(el); return; }
          const [x, y] = at, up = p[1] - y, dn = y - hh - p[1], inX = Math.abs(p[0] - x) < w / 2 - 4; boxes.push(bx(x, y)); setAt(el, x, y);
          if (dn > 1) el.dataset.below = "1"; else delete el.dataset.below;
          el.style.setProperty("--lead", inX && (up > 1 || dn > 1) ? (Math.max(up, dn) / VH * chh) + "px" : "0px"); el.style.setProperty("--lx", ((p[0] - x) / VW * cw) + "px"); };
        const leadP = uxLead ? proj(uxLead) : null; if (!phone) over(UXT.lead, leadP); const leadBox = boxes[0];
        // every other name: the things' points on screen, in the state's colour
        const things: { el: HTMLElement; p: number[] | null; c: string; data: boolean }[] = [];
        for (const [w, a] of um.gates) things.push({ el: UXT.rule[w], p: proj(uxAt3(um.gate_r * Math.cos(a * rad), um.gate_r * Math.sin(a * rad), 2.16)), c: UXCS[uxS.rule[w].st], data: true });
        for (const [s2, a] of um.stands) things.push({ el: UXT.rule[s2], p: proj(uxAt3((um.stand_r + 0.05) * Math.cos(a * rad), (um.stand_r + 0.05) * Math.sin(a * rad), 0.9)), c: UXCS[uxS.rule[s2].st], data: uxS.rule[s2].st !== "none" });
        if (UXT.court) things.push({ el: UXT.court, p: proj(uxAt3(1.09 * Math.cos(165 * rad), 1.09 * Math.sin(165 * rad), 0.05)), c: UXCS.clear, data: true });
        UXT.app.forEach((el, i) => { const ap = UXL[i]; if (!ap) return; if (!uxHead[i]) { el.style.visibility = "hidden"; return; } things.push({ el, p: proj(uxHead[i]), c: UXCS[ap.walls === null ? "none" : ap.walls > 0 ? "fail" : "clear"], data: true }); });
        // the hall on screen (its left and right edge); the two columns: a thing's name stands on its own side, the names
        // sorted by their things' height, each joined to its thing by a line
        const ring: number[][] = []; for (let a = 0; a < 360; a += 20) for (const z of [0, um.wh]) { const q = proj(uxAt3(um.out * Math.cos(a * rad), um.out * Math.sin(a * rad), z)); if (q) ring.push(q); }
        const cols = !phone && ring.length > 0, segs: number[][] = []; UXT.cols = cols;
        UXT.line.forEach((ln) => { ln.style.display = "none"; });
        const lineOf = (el: HTMLElement) => { let ln = UXT.line.get(el); if (!ln) { ln = document.createElementNS(NS, "line") as SVGLineElement; root.querySelector("svg")!.appendChild(ln); UXT.line.set(el, ln); } return ln; };
        if (cols) { const left = Math.min(...ring.map((q) => q[0])), right = Math.max(...ring.map((q) => q[0])), midx = (left + right) / 2;
          const seen = (q: number[] | null) => !!q && q[0] >= 0 && q[0] <= VW && q[1] >= top - 30 && q[1] <= bot + 30;
          for (const x of things) if (!seen(x.p)) x.el.style.visibility = "hidden";
          // a column holds what its height allows; a full one hands its innermost names to the other one
          const vis = things.filter((x) => seen(x.p)).sort((a, b) => a.p![0] - b.p![0]), hh0 = vis.length ? Math.max(...vis.map((x) => sizeOf(x.el)[1])) : 20, cap = Math.max(1, Math.floor((bot - top - 4) / (hh0 + 2)));
          const nl = Math.max(vis.length - cap, Math.min(cap, vis.filter((x) => x.p![0] < midx).length));
          for (const side of [-1, 1]) { const list = (side < 0 ? vis.slice(0, Math.max(0, nl)) : vis.slice(Math.max(0, nl))).sort((a, b) => a.p![1] - b.p![1]); if (!list.length) continue;
            const sz = list.map((x) => sizeOf(x.el)), hh = Math.max(...sz.map((q) => q[1])), slot = Math.min(hh + 7, Math.max(hh + 2, (bot - top - 4) / list.length)), tot = list.length * slot;
            const mean = list.reduce((a, x) => a + x.p![1], 0) / list.length; let y0 = Math.max(top + 2, Math.min(bot - tot - 2, mean - tot / 2));
            const x1Of = (i: number) => { const w = sz[i][0], xc = Math.max(w / 2 + 8, Math.min(VW - w / 2 - 8, side < 0 ? left - 26 - w / 2 : right + 26 + w / 2)); return side < 0 ? xc + w / 2 : xc - w / 2; }, yOf = (i: number) => ys[i] + hh / 2, sd = (a: number[], b: number[], c: number[]) => (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]);
            // the rows of the column, stepping over the leader's name where it reaches in; too long then, the column starts higher
            const ys: number[] = [], lay = () => { for (let k = 0; k < 2; k++) { let y = y0;
              list.forEach((_, i) => { const x1 = x1Of(i), a = side < 0 ? x1 - sz[i][0] : x1; if (leadBox && a - 1 < leadBox[2] && leadBox[0] < a + sz[i][0] + 1 && y - 1 < leadBox[3] && leadBox[1] < y + hh + 1) y = leadBox[3] + 2; ys[i] = y; y += slot; });
              const past = y - slot + hh + 2 - bot; if (past <= 0) return; y0 = Math.max(top + 2, y0 - past); } };
            lay();
            for (let pass = 0, moved = true; moved && pass < 40; pass++) { moved = false;
              for (let i = 0; i < list.length; i++) for (let j = i + 1; j < list.length; j++) { const a = [x1Of(i), yOf(i)], b = list[i].p!, c = [x1Of(j), yOf(j)], d = list[j].p!;
                if (sd(a, b, c) * sd(a, b, d) < 0 && sd(c, d, a) * sd(c, d, b) < 0) { const tq = list[i]; list[i] = list[j]; list[j] = tq; const ts = sz[i]; sz[i] = sz[j]; sz[j] = ts; lay(); moved = true; } } }
            list.forEach((x, i) => { const w = sz[i][0], xc = Math.max(w / 2 + 8, Math.min(VW - w / 2 - 8, side < 0 ? left - 26 - w / 2 : right + 26 + w / 2)), y = ys[i] + hh, r = [xc - w / 2 - 1, y - hh - 1, xc + w / 2 + 1, y + 1];
              if (!free(r)) { hide(x.el); return; } boxes.push(r); setAt(x.el, xc, y); x.el.style.setProperty("--lead", "0px"); delete x.el.dataset.below;
              const ln = lineOf(x.el), x1 = side < 0 ? xc + w / 2 : xc - w / 2, y1 = y - hh / 2; ln.setAttribute("x1", String(x1)); ln.setAttribute("y1", String(y1)); ln.setAttribute("x2", String(x.p![0])); ln.setAttribute("y2", String(x.p![1]));
              ln.setAttribute("stroke", x.c); ln.style.display = ""; segs.push([x1, y1, x.p![0], x.p![1]]); }); } }
        // a narrow screen has no room for columns: a name stands over its thing, and a stand shows its name only with a measure
        // the dots first (each on its app's head), then the one opened name, the gates (above their lamps), the leader's, the rest
        else { const rank = (x: { el: HTMLElement }) => (x.el.dataset.open ? 1 : x.el.dataset.dot ? 0 : (x.el.dataset.ux ?? "")[0] === "W" ? 2 : x.el === UXT.lead ? 3 : 4);
          for (const x of [...things, ...(UXT.lead ? [{ el: UXT.lead, p: leadP, c: "", data: true }] : [])].sort((a, b) => rank(a) - rank(b))) { if (!x.data) { x.el.style.visibility = "hidden"; continue; } over(x.el, x.p); } }
        // leaders that cross (0 expected): counted for the checks
        let cross = 0; const side2 = (a: number[], b: number[], c: number[]) => (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]);
        for (let i = 0; i < segs.length; i++) for (let j = i + 1; j < segs.length; j++) { const p = segs[i], q = segs[j], a = [p[0], p[1]], b = [p[2], p[3]], c = [q[0], q[1]], d = [q[2], q[3]];
          if (side2(a, b, c) * side2(a, b, d) < 0 && side2(c, d, a) * side2(c, d, b) < 0) cross++; }
        UXT.shown = shown; UXT.hidden = hidden; UXT.cross = cross; }
    }
    // the robots' role tags on the floor, above each head
    // workers walk free now (2026-12-19), so two can stand close: a tag that meets another is lifted above it, with a
    // lead line down to its head, never on top of another (nearest worker first)
    const btags = Object.entries(botTags).map(([role, el]) => { const b = botAt.find((x) => x.role === role); return { el, p: b ? proj([b.x, b.y, b.z]) : null }; })
      .sort((a, b) => (b.p ? b.p[1] : 0) - (a.p ? a.p[1] : 0));
    const head = [...barZ, ...cornerZ], bplaced: number[][] = [...head, ...dockZ];
    for (const { el, p } of btags) {
      if (!el) continue;
      if (!p || flyU < 0.7 || p[0] < 0 || p[0] > VW || p[1] < 0 || p[1] > VH) { el.style.visibility = "hidden"; continue; }
      let sz = tagSize.get(el); if (!sz || fno - sz[2] > 30) { sz = [el.offsetWidth, el.offsetHeight, fno]; tagSize.set(el, sz); }
      const w = sz[0] / cw * VW, hh = sz[1] / chh * VH; const x = Math.max(w / 2 + 6, Math.min(VW - w / 2 - 6, p[0])); let y = p[1], down = false;
      for (let k = 0; k < 24; k++) { const r = [x - w / 2 - 3, y - hh - 2, x + w / 2 + 3, y + 2]; const hit = bplaced.find((q) => r[0] < q[2] && q[0] < r[2] && r[1] < q[3] && q[1] < r[3]); if (!hit) break;
        // up to the run bar or the corner chips: from there it steps down, never behind them
        if (head.includes(hit)) down = true; y = down ? hit[3] + hh + 4 : hit[1] - 2; }
      if (y > VH - 4) { el.style.visibility = "hidden"; continue; }   // the robot stands behind the dock and no place is free
      bplaced.push([x - w / 2 - 3, y - hh - 2, x + w / 2 + 3, y + 2]);
      putAt(el, x, y);
      const lift = p[1] - y; el.style.setProperty("--lead", lift > 1 ? (lift / VH * chh) + "px" : "0px");
    }
    raf = requestAnimationFrame(frame);
  };
  /** a person (themed.py, 9 rigid parts on one skeleton): body, then each limb at its joint; a joint's place follows its
   *  parent part's swing. prefix: the family's file ("<style>-bots|"), at (x, y) standing on zf, scale k, facing face */
  const person = (prefix: string, role: string, x: number, y: number, zf: number, k: number, face: number, P: ReturnType<typeof poseOf>) => {
    const c = Math.cos(face), s = Math.sin(face), dz = P.dz, w = prefix + "w:" + role + ":", RIG = rigOf(prefix, role);
    if (P.dx) { x += k * P.dx * c; y += k * P.dx * s; }   // a step forward (a short person stands nearer the desk)
    const at3 = (lx: number, ly: number, lz: number): V3 => [x + k * (c * lx - s * ly), y + k * (s * lx + c * ly), zf + k * lz];
    put(id[w + "body"], trs(x, y, zf + k * dz, face, 0, k));
    if (id[w + "hair"] !== undefined) put(id[w + "hair"], trs(x, y, zf + k * dz, face, 0, k));   // round 2: the hair (cap and locks) on the body's frame
    const held = !!P.hold && id[w + "faRh"] !== undefined;   // round 2: the right hand on its prop (the hold variant's forearm and the prop, one rigid piece)
    for (const [sd, sg, n] of [["L", 1, 0], ["R", -1, 1]] as const) {
      const [sx, sy, sz] = RIG.sh, ps = at3(sx, sg * sy, sz + dz); put(id[w + "ua" + sd], trs(ps[0], ps[1], ps[2], face, P.ua[n], k));
      const pe = at3(sx - RIG.ua * Math.sin(P.ua[n]), sg * sy, sz + dz - RIG.ua * Math.cos(P.ua[n])), fm = trs(pe[0], pe[1], pe[2], face - (P.tw ? sg * P.tw[n] : 0), P.fa[n], k);   // tw: the forearm turned in at the elbow
      if (sd === "R" && held) { put(id[w + "faRh"], fm); put(id[w + "prop"], fm); } else put(id[w + "fa" + sd], fm);
      const [hx, hy, hz] = RIG.hip, ph = at3(hx, sg * hy, hz + dz); put(id[w + "th" + sd], trs(ph[0], ph[1], ph[2], face, P.th[n], k));
      const pk = at3(hx - RIG.th * Math.sin(P.th[n]), sg * hy, hz + dz - RIG.th * Math.cos(P.th[n])); put(id[w + "sh" + sd], trs(pk[0], pk[1], pk[2], face, P.sh[n], k));
    }
  };
  /** the house's floor cut open: its lower storeys, its walls (the two nearest the camera cut low), the office inside */
  const SIDE: [string, number, number][] = [["S", 0, -1], ["E", 1, 0], ["N", 0, 1], ["W", -1, 0]];
  const drawCut = (h: { t: TownTower; x: number; y: number; style: string }, t: number, e: V3) => {
    const c = cut!, st = c.man.floor[h.style] !== undefined ? h.style : "core", M = c.man, O = openOf(h), { zf, k } = O;
    cutSt = st;
    const ox = h.x + O.rx, oy = h.y + O.ry;
    const rv = `${st}-${roomPick[st] ?? 0}|`, rb = `${st}-bots|`;
    if (O.top) {
      // the whole house as the town draws it, its roof off and its top floor open (cut_floor.py): below the floor, then the
      // top floor's own walls; the office set on the floor at the scale (k) that fits inside those walls and under the roof
      if (id["cutbase:" + st] !== undefined) put(id["cutbase:" + st], trs(h.x, h.y, 0, 0, 0, HK)); // a house whose top floor is its ground floor has none
      const ex = e[0] - ox, ey = e[1] - oy, el = Math.hypot(ex, ey) || 1;
      for (const [sd, nx, ny] of SIDE) put(id[`cutwall:${st}:${sd}:${(nx * ex + ny * ey) / el > 0.3 ? "low" : "full"}`], trs(h.x, h.y, 0, 0, 0, HK));
      if (id[rv + "plate"] !== undefined) put(id[rv + "plate"], trs(h.x, h.y, 0, 0, 0, HK)); // the floor in the house's own shape and theme
    } else {
      // a lower floor: the town's own house, all above the band cut off, the near walls low; the plate on the band's floor
      // in the house's shape, the charging corner in grass under the docks
      put(id["house:" + h.style], trs(h.x, h.y, 0, 0, 0, HK), 0, 0, 1, 1, 1, O.z1!, O.low!);
      put(O.round ? woodRd : woodSq, trsS(h.x, h.y, Math.max(O.z0!, LOTZ), 0, O.hx!, O.hy!, 0.015));
    }
    if (id[rv + "cutin"] !== undefined) put(id[rv + "cutin"], trs(ox, oy, zf - 0.03 * k, 0, 0, k)); // this visit's inside (its house's own, interiors.py)
    c.floor.useNav(navOf[`${st}-${roomPick[st] ?? 0}`], spotsOf[`${st}-${roomPick[st] ?? 0}`]); // this visit's walk map and spots (no route lines, the owner 2026-12-19)
    const f = c.floor.tick(t);
    const at: { role: string; x: number; y: number; z: number }[] = []; peopleNow = [];
    // PREVIEW check knob (branch mh-people): sessionStorage aad.office.lineup = "state,x,face,t" stands the five people in a row
    // across the room at x (room units), all facing face (rad), posed in state at time t: the same view on every run (eyes, hair, holds)
    let LU: string[] | null = null; try { const q = sessionStorage.getItem("aad.office.lineup"); if (q) LU = q.split(","); } catch { /* no storage */ }
    const LD = LU && LU[1] === "desk" ? spotsOf[`${st}-${roomPick[st] ?? 0}`]?.desks : undefined;   // "work,desk,0,t": each person at desk spot i (the typing check)
    f.bots.forEach((b0, bi) => { const b = LU ? (LD ? { ...b0, x: LD[bi % LD.length][0], y: LD[bi % LD.length][1], face: LD[bi % LD.length][2], desk: bi % LD.length, state: LU[0], walked: 0, lift: 0, moving: false } : { ...b0, x: +(LU[1] ?? 0.95), y: -0.6 + 0.3 * bi, face: +(LU[2] ?? 0), state: LU[0], walked: +(LU[3] ?? 0) * 0.3, lift: 0, moving: false }) : b0, tq = LU ? +(LU[3] ?? 0) : t;
      const x = ox + k * b.x, y = oy + k * b.y, z = zf + k * b.lift;
      const wb = id[rb + "w:" + b.role + ":body"];
      if (wb !== undefined) {
        // a person: body, then each limb at its joint; a joint's place follows its parent part's swing
        const R = rigOf(rb, b.role), P = poseOf(b.state, tq, b.walked, bi, R, (b as { desk?: number }).desk), dz = P.dz;
        if ((b.state === "worksit" || (b.state === "work" && !R.fit?.deskKind)) && id[rb + "w:" + b.role + ":propd"] !== undefined) put(id[rb + "w:" + b.role + ":propd"], trs(x, y, zf, b.face, 0, k));   // round 2: the prop set down on the desk while typing (2027-01-01: at a seated desk too, props.json desk_top is its top; a house with room kinds shows it only at seated desks: its props.json desk_top is one height, a standing table of another kind would show it floating or inside)
        person(rb, b.role, x, y, zf, k, b.face, P); peopleNow.push({ role: b.role, x, y, z: zf, face: b.face, k, h: R.height, state: b.state + (b.moving ? ":moving" : ""), dz: +P.dz.toFixed(4), th: +P.th[0].toFixed(3) });
        let top = R.height + 0.04 + dz;
        if (b.failed) {
          // face the camera: up axis tilted away from it by the view pitch; a slow pulse in size
          const rz = view.yaw + Math.PI, ry = view.pitch, u: V3 = [Math.cos(rz) * Math.sin(ry), Math.sin(rz) * Math.sin(ry), Math.cos(ry)], bk: V3 = [Math.cos(rz) * Math.cos(ry), Math.sin(rz) * Math.cos(ry), -Math.sin(ry)];
          const sc = k * (1 + 0.1 * Math.sin(t * 4 + bi)), base = top + MARK.gap + 0.01 * Math.sin(t * 3 + bi), hz = zf + k * base;
          const at4 = (along: number, back: number): V3 => [x + u[0] * along * sc + bk[0] * back * k, y + u[1] * along * sc + bk[1] * back * k, hz + u[2] * along * sc + bk[2] * back * k];
          const dc = at4(MARK.dot / 2, 0), bc = at4(MARK.dot + MARK.space + MARK.bar / 2, 0), dr = at4(MARK.dot / 2, 0.008), br = at4(MARK.dot + MARK.space + MARK.bar / 2, 0.008);
          put(failDot, trs(dc[0], dc[1], dc[2], rz, ry, sc)); put(failBar, trs(bc[0], bc[1], bc[2], rz, ry, sc));
          put(rimDot, trs(dr[0], dr[1], dr[2], rz, ry, sc)); put(rimBar, trs(br[0], br[1], br[2], rz, ry, sc));
          const tp = at4(MARK.dot + MARK.space + MARK.bar + MARK.tag + 0.012, 0); at.push({ role: b.role, x: tp[0], y: tp[1], z: tp[2] }); return; }   // the tag stands on the mark's top, along its face
        at.push({ role: b.role, x, y, z: zf + k * top }); return;
      }
      const [r, g, bl] = c.floor.eye(b.role, b.failed);
      if (id[rb + "bot:" + b.role] !== undefined) { put(id[rb + "bot:" + b.role], trs(x, y, z, b.rz, 0, k)); put(id[rb + "boteye:" + b.role], trs(x, y, z, b.rz, 0, k), 0, 0, r * 1.6, g * 1.6, bl * 1.6); }
      at.push({ role: b.role, x, y, z: z + 0.42 * k }); });
    return at;
  };
  raf = requestAnimationFrame(frame);

  /** the street view of a house: all of it in the frame, right of the middle; the floor rows take the left */
  const streetCam = (h: { x: number; y: number; style: string }, yaw: number): Cam => {
    // the house stands right of the rows (desktop: rows take 40% of the width, phone 62%), framed as below
    const b = BODY[h.style] ?? BODY.core, c = st.canvas, asp = c.clientWidth && c.clientHeight ? c.clientWidth / c.clientHeight : VW / VH, phone = asp < 1;
    const th = Math.tan(FOV / 2), rx = -Math.sin(yaw), ry = Math.cos(yaw), rr = b.round ? b.hx * 1.15 : Math.abs(rx) * b.hx + Math.abs(ry) * b.hy; // half its width on screen
    // the body is as tall on screen as its rows need (about 36 px a floor, 35% to 80% of the height), and the house with
    // its roof stays in the frame. Desktop: the whole house fits the right half. Phone (narrow): a house of up to 8 floors
    // shows whole across 90% of the width, its right part beside the rows; a tower fills the height, centred right of
    // the rows, its sides may run off
    const hpx = c.clientHeight || VH, n = (H.find((x) => x.x === h.x && x.y === h.y)?.t.floors.length ?? 1), tall = phone && n > 8;
    const fill = Math.max(0.35, Math.min(phone ? 0.6 : 0.8, n * 36 / hpx)), top = mesh["house:" + h.style] ? mesh["house:" + h.style].hi[2] * HK : b.z1;
    const dist = Math.max(3.2, (b.z1 - b.z0) / (2 * th * fill), (top + 0.2) / (2 * th * 0.95), tall ? 0 : 2 * rr / (2 * th * asp * (phone ? 0.9 : 0.42)));
    // the house's left edge as the camera will see it (its near corner looks bigger): project its corners, move the
    // target sideways until that edge sits where it should (NDC: desktop -0.08, phone 0.3); 4 passes settle it
    const want = -0.08, span = 0.45, cam: Cam = { tx: h.x, ty: h.y, tz: (b.z0 + b.z1) / 2, yaw, pitch: phone && !tall ? 0.34 : 0.16, dist }; // a little from above: trees and lamps in front drop below the house
    // one ring of points per block (core: the main block and the setback above it)
    const ring = (ins: number, z: number): V3[] => b.round ? Array.from({ length: 16 }, (_, i) => [h.x + b.hx * Math.cos(i * Math.PI / 8), h.y + b.hx * Math.sin(i * Math.PI / 8), z] as V3)
      : [[-1, -1], [1, -1], [1, 1], [-1, 1]].map(([sx, sy]) => [h.x + sx * (b.hx - ins), h.y + sy * (b.hy - ins), z] as V3);
    const blocks = b.set ? [ring(0, (b.z0 + b.set[0]) / 2), ring(b.set[1], (b.set[0] + b.z1) / 2)] : [ring(0, cam.tz)];
    let k = want + rr / (cam.dist * th * asp);
    if (phone) { const kk = tall ? 0.62 : 0.1, hw2 = cam.dist * th * asp; cam.tx = h.x - rx * kk * hw2; cam.ty = h.y - ry * kk * hw2; return cam; } // centre at 81% or 55% of the width
    for (let it = 0; it < 12; it++) {
      const hw2 = cam.dist * th * asp; cam.tx = h.x - rx * k * hw2; cam.ty = h.y - ry * k * hw2;
      const o = offOf(cam), M = mul(persp(FOV, asp, 0.3, 400), look([cam.tx + o[0], cam.ty + o[1], cam.tz + o[2]], [cam.tx, cam.ty, cam.tz]));
      const lefts = blocks.map((ps) => Math.min(...ps.map((q) => { const c4 = xf(M, [...q, 1]); return c4[0] / c4[3]; })));
      const lo = Math.min(...lefts), hiL = Math.max(...lefts);
      // every block's left edge on screen, between the rows and the right side: if they spread too far, step back
      if (hiL - lo > span) cam.dist *= 1.08;
      k += (want - lo) * 0.9;
    }
    { const hw2 = cam.dist * th * asp; cam.tx = h.x - rx * k * hw2; cam.ty = h.y - ry * k * hw2; }
    return cam;
  };
  /** floor n of N (1 = ground) on the house's face toward the camera: the point a leader ends on (the face's end nearest the
   * rows, the screen left) and the band of that storey on the face, in view units (1280 x 720) */
  const floorAnchors = (tid: string, N: number, minX = 0) => {
    const h = H.find((x) => x.t.id === tid); if (!h || !N) return null;
    const b = BODY[h.style] ?? BODY.core, e = eyeOf(), dx = e[0] - h.x, dy = e[1] - h.y, l = Math.hypot(dx, dy) || 1, ux = dx / l, uy = dy / l;
    const out: { p: number[]; band: number[][] }[] = [];
    for (let i = 0; i < N; i++) {
      const z0 = b.z0 + (b.z1 - b.z0) * i / N, z1 = b.z0 + (b.z1 - b.z0) * (i + 1) / N, zm = (z0 + z1) / 2, ins = b.set && zm > b.set[0] ? b.set[1] : 0;
      const hx = b.hx - ins, hy = b.hy - ins;
      // the face: a round wall's chord square to the view, or a box side the camera sees (it sees one or two); the one
      // that looks most at the camera, unless that one ends under the rows (a phone): then the other seen side
      type Face = { cx: number; cy: number; tx: number; ty: number; w: number };
      let faces: Face[];
      if (b.round) faces = [{ cx: h.x + ux * hx * 0.92, cy: h.y + uy * hx * 0.92, tx: -uy, ty: ux, w: hx * 0.8 }];
      else faces = ([[1, 0, Math.abs(ux)], [0, 1, Math.abs(uy)]] as number[][]).filter((q) => q[2] > 0.08).sort((p2, q) => q[2] - p2[2])
        .map(([ax]) => ax ? { cx: h.x + Math.sign(ux) * hx, cy: h.y, tx: 0, ty: 1, w: hy } : { cx: h.x, cy: h.y + Math.sign(uy) * hy, tx: 1, ty: 0, w: hx });
      let pick: { f: Face; L: number[]; Rt: number[] } | null = null;
      for (const f of faces) {
        const A = proj([f.cx - f.tx * f.w, f.cy - f.ty * f.w, zm]), B = proj([f.cx + f.tx * f.w, f.cy + f.ty * f.w, zm]); if (!A || !B) continue;
        const [L, Rt] = A[0] <= B[0] ? [A, B] : [B, A], c = { f, L, Rt };
        if (!pick || (pick.Rt[0] < minX + 20 && Rt[0] > pick.Rt[0])) pick = c;
      }
      if (!pick) return null;
      const { f: F, L, Rt } = pick, q = (u: number, z: number) => proj([F.cx + F.tx * F.w * u, F.cy + F.ty * F.w * u, z]) ?? [0, 0];
      // 14% in from the face's left end, or (a face that starts under the rows) the first point right of the rows
      const u = Math.min(0.9, Math.max(0.14, Rt[0] > L[0] ? (minX - L[0]) / (Rt[0] - L[0]) : 0.14)), p = [L[0] + (Rt[0] - L[0]) * u, L[1] + (Rt[1] - L[1]) * u];
      // the band's corners follow the face's own direction: u = -1 at one end, 1 at the other
      out.push({ p, band: [q(-1, z0 + 0.004), q(1, z0 + 0.004), q(1, z1 - 0.004), q(-1, z1 - 0.004)] });
    }
    return out;
  };
  /** the camera over a house's top floor: aimed at its floor, as far as its size needs */
  const cutCam = (h: { t: TownTower; x: number; y: number; style: string }, yaw: number): Cam => {
    const b = BODY[h.style] ?? BODY.core, tp = cut?.man.top?.[cut.man.top[h.style] ? h.style : "core"], rm = cut?.man.room?.[h.style], O = openOf(h);
    const zf = O.top ? (tp ? tp[0] * HK : b.z1 * 0.9) : O.zf, office = 1.13 * (O.top ? (rm?.[0] ?? 1) * HK : O.k);
    // as near as the office needs: a small office gets a close camera so it shows full size (the owner, 2026-12-18: "if
    // the office is small then zoom bigger to display the office with full size")
    return { tx: h.x + (O.top ? (rm?.[1] ?? 0) * HK : 0), ty: h.y + (O.top ? (rm?.[2] ?? 0) * HK : 0), tz: zf + 0.05, yaw, pitch: 0.8, dist: (0.8 + 4.4 * office) * wide() };
  };
  /** the camera over the ship's hall: aimed at its floor, as far as the hall needs to show whole. On a wide screen the
   *  heading stays the one you look from (no turn); on an upright one (a phone) the view turns to the nearer end of the
   *  hall, so its length runs up the screen and the people keep their size */
  const shipCam = (yaw: number): Cam => {
    // both halls in one view: from the stern end of hall 2 to the head of hall 1
    const A1 = hallMan?.at ?? HALL_AT, h1 = hallMan?.hx ?? HALL_HX, two = !hallMan || !!hallMan.hall2, A2 = hallMan?.hall2?.at ?? HALL2_AT, h2 = hallMan?.hall2?.hx ?? HALL2_HX, y2 = hallMan?.hall2?.hy ?? HALL2_HY;
    const xa = two ? Math.min(A1[0] - h1, A2[0] - h2) : A1[0] - h1, xb = two ? Math.max(A1[0] + h1, A2[0] + h2) : A1[0] + h1;
    const A = [(xa + xb) / 2, A1[1], A1[2]], hx = (xb - xa) / 2 + 0.5, hy = Math.max(hallMan?.hy ?? HALL_HY, two ? y2 : 0) + 0.5, c = Math.cos(SHIP.yaw), sn = Math.sin(SHIP.yaw);
    const cv = st.canvas, asp = cv.clientWidth && cv.clientHeight ? cv.clientWidth / cv.clientHeight : VW / VH, th = Math.tan(FOV / 2), pitch = 0.82;
    if (asp < 1) { const d0 = ((SHIP.yaw - yaw + Math.PI) % (2 * Math.PI) + 2 * Math.PI) % (2 * Math.PI) - Math.PI; yaw = Math.abs(d0) <= Math.PI / 2 ? SHIP.yaw : SHIP.yaw + Math.PI; }
    // the hall's half size across the screen and into it, at this heading
    const rx = -Math.sin(yaw), ry = Math.cos(yaw), across = Math.abs(rx * c + ry * sn) * hx + Math.abs(-rx * sn + ry * c) * hy, into = Math.abs(ry * c - rx * sn) * hx + Math.abs(ry * sn + rx * c) * hy;
    // room round the hall: the walls and the plinth, the nearer parts drawn bigger, the names' rows above and below
    // the near end of two halls in a row comes far toward the camera: it is drawn bigger and lower, so the camera backs off
    // by that reach (into * cos pitch) as well, or the near hall runs out of the screen's bottom (seen on the phone)
    const dist = Math.max(across / (th * asp * 0.72), (into * Math.sin(pitch) + 2.2) / (th * (asp < 1 ? 0.6 : 0.56))) + into * Math.cos(pitch);
    return { tx: SHIP.x + (c * A[0] - sn * A[1]) * SHIPK, ty: SHIP.y + (sn * A[0] + c * A[1]) * SHIPK, tz: SHIP.z + (A[2] + (asp < 1 ? 0.5 : 1.2)) * SHIPK, yaw, pitch, dist: dist * SHIPK };
  };
  /** the camera over the UI/UX gate hall: aimed just above its floor, far enough for the whole round hall; on a wide
   *  screen it leaves room at both sides for the stands' name columns. The heading stays the one you look from. */
  const uxHallCam = (yaw: number): Cam => { const R = (uxMan?.out ?? 3.62) * UXHK + 0.25, cv = st.canvas, asp = cv.clientWidth && cv.clientHeight ? cv.clientWidth / cv.clientHeight : VW / VH, th = Math.tan(FOV / 2), pitch = 0.85;
    const dist = R / (th * Math.min(asp, 2.1) * (asp < 1 ? 0.86 : 0.46));   // the hall takes 46% of a wide screen's width, 86% of an upright one's
    // on an upright screen the dock takes the bottom rows: the view aims under the hall, so the hall stands above the dock
    return { tx: TW.x, ty: TW.y, tz: UXHZ + (asp < 1 ? 0.3 - 0.045 * dist : 0.55), yaw, pitch, dist }; };
  let wideAt = wide();
  const go = (to: { tx: number; ty: number; tz: number; pitch: number; dist: number }) => { Object.assign(view, to); clampView(); syncGoal(); };
  const api = {
    /** go to a level: the town, the street before a house (its front is on the page), or the house's floor cut open */
    focus: (kind: "town" | "street" | "cut" | "ship" | "ux", tid = "", n?: number, N?: number) => {
      const h = H.find((x) => x.t.id === tid);
      const was = focus.kind;
      // where Back goes: the view you left, or the one a flight was still on its way to
      if (was === "town" && kind !== "town") townCam = fly ? fly.to : camNow();
      // out of the ship: it flies on from where it stopped
      if (focus.kind === "ship" && kind !== "ship") { SHIP.off = (SHIP.hold ?? SHIP.a) - performance.now() / 1000 * 0.07; SHIP.hold = null; }
      // into the ship: it stops where it is; the camera flies to its hall (the file is read on the way)
      // into the UI/UX tower: the camera flies to its gate hall (its file and the avatars' file are read on the way)
      if (kind === "ux") { if (!tower) return; focus = { kind: "ux", id: "" }; lampKey = ""; void loadUxHall(); void loadShipHall(); flyTo(uxHallCam(fly ? fly.to.yaw : view.yaw), 1500); return; }
      if (kind === "ship") { if (!ship) return; if (focus.kind !== "ship") SHIP.hold = SHIP.a; focus = { kind: "ship", id: "" }; lampKey = ""; void loadShipHall(); flyTo(shipCam(fly ? fly.to.yaw : view.yaw), 1500); return; }
      focus = { kind, id: tid, n, N }; lampKey = "";
      if (kind === "town" || !h) { focus = { kind: "town", id: "" }; flyTo(townCam ?? { ...HOME, yaw: view.yaw, dist: HOME.dist * wide() }, 900, was === "street"); return; }
      // straight in at the heading you look from now: no turn to another side first
      if (kind === "street") flyTo(streetCam(h, fly ? fly.to.yaw : view.yaw), 900, true);
      else { // down onto the picked floor (the top floor: under the roof; its height and size come with the cut)
        const yaw = fly ? fly.to.yaw : view.yaw; flyTo(cutCam(h, yaw)); pickRoom(h.style);
        if (!cut) void loadCut().then(() => { if (fly && focus.kind === "cut" && focus.id === tid) fly.to = { ...cutCam(h, fly.to.yaw) }; }); }
    },
    /** the floors' points and bands on a house (the street view's leaders) */
    anchors: floorAnchors,
    /** a new box size (a resize, Split, fullscreen, a turned phone): a view you moved yourself is kept, only its distance
     *  follows the new shape; else the level is framed again */
    resized: (keep: boolean) => { const k = wide() / wideAt; wideAt = wide();
      if (keep) { view.dist *= k; goal.dist *= k; clampGoal(); return; }
      if (focus.kind === "town") { api.home(); return; } if (fly) return; const h = H.find((x) => x.t.id === focus.id);
      const to = focus.kind === "ship" ? shipCam(view.yaw) : focus.kind === "ux" ? uxHallCam(view.yaw) : !h ? null : focus.kind === "street" ? streetCam(h, view.yaw) : cutCam(h, view.yaw); if (to) { Object.assign(view, to); syncGoal(); } },
    /** called once each time the camera lands (its level and house) */
    land: (cb: ((kind: string, id: string) => void) | null) => { landCb = cb; },
    /** the floor's roles (one robot each) and their tags */
    roles: (r: RoleNow[], els: Record<string, HTMLElement | null>) => {
      // check builds only (VITE_OFFICE_FAIL=Dev,QA): those roles get a failed run and no run going; empty in the shipped build
      // PREVIEW check knob (branch mh-people): sessionStorage aad.office.rolesnow = "all" puts every role at work, "none" none
      let rn = ""; try { rn = sessionStorage.getItem("aad.office.rolesnow") ?? ""; } catch { /* no storage */ }
      if (rn === "all" || rn === "none") r = (["PO", "Leader", "Dev", "DBA", "QA"] as const).map((role) => ({ ...(r.find((x) => x.role === role) ?? { role, failed: 0, runs: 0 }), role, now: rn === "all" ? 1 : 0, failed: 0, wait: 0 }));
      const ff = (import.meta.env.VITE_OFFICE_FAIL ?? "").split(",").filter(Boolean); if (ff.length) r = r.map((x) => (ff.includes(x.role) ? { ...x, failed: 1, now: 0, wait: 0 } : x));
      roles = r; botTags = els; cut?.floor.set(r); },
    /** sessions with no plan (last 24 h): live ones walk, an ended one walks into the hall; their tags and the hall's */
    free: (list: FreeSess[], tags: Record<string, HTMLElement | null>, hall: HTMLElement | null) => { walk?.set(list); freeTags = tags; hallTag = hall; freeLive = list.filter((x) => x.live).length; },
    set: (next: TownTower[]) => { const same = next.length === T.length && next.every((x, i) => x.id === T[i].id), in0 = H.find((h) => h.t.id === focus.id);
      T = next; H = place(); if (same) return; homeI = homesI(); lampKey = ""; TW.dirty = true;
      // the house you are in moved to another place (a project before it was deleted): the camera goes with it
      const in1 = in0 && H.find((h) => h.t.id === focus.id); if (in1 && (in1.x !== in0.x || in1.y !== in0.y)) api.focus(focus.kind, focus.id, focus.n, focus.N); },
    /** the camera on a point of the town (the Office checks: a walker or the hall up close) */
    /** PREVIEW (branch mh-people): the people on the open floor now, for the HQ check's close-ups */
    people: () => peopleNow.map((p) => ({ ...p })),
    lookAt: (x: number, y: number, dist: number, pitch = 0.6) => { goal.tx = x; goal.ty = y; goal.dist = dist; goal.pitch = pitch; },
    /** the walkers now (the Office checks): where each is, on its block or on its way into the hall */
    walkers: () => (walk?.walkers() ?? []).map((w) => ({ id: w.id, x: +w.x.toFixed(2), y: +w.y.toFixed(2), exit: !!w.exit })),
    /** lamps lit now, cells that had more than 8 lamps (0 expected), instances last frame: for the frame-cost check */
    stats: () => ({ lamps: lampN, lampDrop, inst: iN }),
    /** the camera now (the checks replay a view) */
    cam: () => camNow(),
    /** the town's layout now (the Office checks): houses drawn, those on grown streets, streets, how far the land moved out */
    camAt: (x: number, y: number, z: number, yaw: number, pitch: number, dist: number) => { Object.assign(view, { tx: x, ty: y, tz: z, yaw, pitch, dist }); view.to = yaw; syncGoal(); }, islSpots: () => SPOTS,
    island: () => ({ on: ISL, widest: +(2 * ISLR).toFixed(1), narrowest: +(2 * Math.min(...coast)).toFixed(1), things: propN, moving: DYN.length }),
    layout: () => ({ houses: H.length, projects: T.length, grown: grownN, streets: L.segs.length, d: +D.toFixed(2), half: +HALF.toFixed(2), green: greenN, segs: L.segs.map((s) => [s.x0, s.y0, s.x1, s.y1]), at: H.map((h) => [h.t.id, +h.x.toFixed(3), +h.y.toFixed(3)]) }),
    /** the house under a point of the view (1280 x 720 units): the nearest box the ray enters */
    hit: (vx: number, vy: number) => {
      if (focus.kind !== "town" || rf.active()) return null;
      const { o, d } = ray(vx, vy); let best: string | null = null, bt = 1e9;
      // the Free work hall answers as "__hall" (its own box, the lot's half size round it)
      const boxes: [string, number[], number[]][] = hall && mesh.hall ? [["__hall", [hall.x - hall.lot, hall.y - hall.lot, 0], [hall.x + hall.lot, hall.y + hall.lot, mesh.hall.hi[2] + 0.4]]] : [];
      // the UI/UX Hall tower answers as "__ux": its rock and its shaft up to the spire
      if (tower) boxes.push(["__ux", [TW.x - 1.6 * UXK, TW.y - 1.6 * UXK, 0], [TW.x + 1.6 * UXK, TW.y + 1.6 * UXK, tower.top * UXK]]);
      // the mothership answers as "__ship": the ray turned into the ship's own space, against its hull and upper works
      if (ship && mesh.ship) { const c = Math.cos(SHIP.yaw), sn = Math.sin(SHIP.yaw), tl = (v: number[], w: number): V3 => { const dx = v[0] - SHIP.x * w, dy = v[1] - SHIP.y * w; return [(c * dx + sn * dy) / SHIPK, (-sn * dx + c * dy) / SHIPK, (v[2] - SHIP.zn * w) / SHIPK]; };
        const lo = [mesh.ship.lo[0], -5, -3.2], hi = [mesh.ship.hi[0], 5, 8], o2 = tl(o, 1), d2 = tl(d, 0); let t0 = 0, t1 = 1e9, ok = true;
        for (let a = 0; a < 3 && ok; a++) { if (Math.abs(d2[a]) < 1e-6) { if (o2[a] < lo[a] || o2[a] > hi[a]) ok = false; continue; }
          let u = (lo[a] - o2[a]) / d2[a], w = (hi[a] - o2[a]) / d2[a]; if (u > w) [u, w] = [w, u]; t0 = Math.max(t0, u); t1 = Math.min(t1, w); if (t0 > t1) ok = false; }
        if (ok && t0 < bt) { bt = t0; best = "__ship"; } }
      for (const [bid, lo, hi] of boxes) { let t0 = 0, t1 = 1e9, ok = true;
        for (let a = 0; a < 3 && ok; a++) { if (Math.abs(d[a]) < 1e-6) { if (o[a] < lo[a] || o[a] > hi[a]) ok = false; continue; }
          let u = (lo[a] - o[a]) / d[a], w = (hi[a] - o[a]) / d[a]; if (u > w) [u, w] = [w, u]; t0 = Math.max(t0, u); t1 = Math.min(t1, w); if (t0 > t1) ok = false; }
        if (ok && t0 < bt) { bt = t0; best = bid; } }
      for (const h of H) { const m = mesh["house:" + h.style]; if (!m) continue;
        const lo = [m.lo[0] * HK + h.x - 0.3, m.lo[1] * HK + h.y - 0.3, 0], hi = [m.hi[0] * HK + h.x + 0.3, m.hi[1] * HK + h.y + 0.3, m.hi[2] * HK + 0.4]; let t0 = 0, t1 = 1e9, ok = true;
        for (let a = 0; a < 3 && ok; a++) { if (Math.abs(d[a]) < 1e-6) { if (o[a] < lo[a] || o[a] > hi[a]) ok = false; continue; }
          let u = (lo[a] - o[a]) / d[a], w = (hi[a] - o[a]) / d[a]; if (u > w) [u, w] = [w, u]; t0 = Math.max(t0, u); t1 = Math.min(t1, w); if (t0 > t1) ok = false; }
        if (ok && t0 < bt) { bt = t0; best = h.t.id; } }
      return best; },
    /** the door you can see, in view units: the house's foot on the side that faces the camera */
    door: (tid: string) => { const h = H.find((x) => x.t.id === tid); if (!h) return null; const e = eyeOf(), dx = e[0] - h.x, dy = e[1] - h.y, l = Math.hypot(dx, dy) || 1;
      const p = proj([h.x + dx / l * 1.25, h.y + dy / l * 1.25, 0.3]), q = proj([h.x + dx / l * 1.25, h.y + dy / l * 1.25, 0.8]); if (!p || !q) return null;
      const hgt = Math.max(8, Math.abs(p[1] - q[1])); return { x: p[0] - hgt * 0.45, y: p[1] - hgt, w: hgt * 0.9, h: hgt }; },
    /** a quarter turn, d = 1 right or -1 left (Q / E and the chips); returns the side the view now faces */
    turn: (d: number) => { if (view.spin) return null; const from = view.yaw; view.to = from + d * Math.PI / 2; view.spin = { from, to: view.to, t0: performance.now() };
      return ["North", "East", "South", "West"][((Math.round((view.to + Math.PI / 4) / (Math.PI / 2)) % 4) + 4) % 4]; },
    time: (tod: Tod) => { view.tod = tod; },
    weather: (w: Wx) => { view.wx = w; },
    state: () => ({ tod: view.tod, wx: view.wx }),
    /** drag: move the target over the ground (view units) */
    pan: (dx: number, dy: number) => { if (focus.kind !== "town" || fly || rf.active()) return; const a = ground(VW / 2, VH / 2), b = ground(VW / 2 - dx, VH / 2 - dy); if (a && b) { goal.tx += b[0] - a[0]; goal.ty += b[1] - a[1]; clampGoal(); } },
    /** drag: turn and tilt round the target (the owner: "drag to change the angle view like the galaxy style") */
    orbit: (dx: number, dy: number) => { if (focus.kind === "street" || fly || rf.active()) return; if (view.spin) { view.yaw = view.spin.to; view.spin = null; syncGoal(); } goal.yaw -= dx * 0.006; goal.pitch += dy * 0.005; clampGoal(); },
    zoomAt: (f: number, vx: number, vy: number) => { if (fly || rf.active()) return; if (focus.kind === "cut" || focus.kind === "ship" || focus.kind === "ux") { goal.dist /= f; clampGoal(); return; } if (focus.kind !== "town") return; const g0 = ground(vx, vy); goal.dist /= f; if (g0) { const k = 1 - 1 / f; goal.tx += (g0[0] - goal.tx) * k; goal.ty += (g0[1] - goal.ty) * k; } clampGoal(); },
    fit: () => go({ ...WHOLE, dist: WHOLE.dist * wide() }),
    home: () => go({ ...HOME, dist: HOME.dist * wide() }),
    /** PREVIEW: the camera on the mothership (turn, tilt, distance), free of the town's limits; hold the ship at a point of its circle (null = fly) */
    shipView: (yaw: number, pitch: number, dist: number, off = 0) => { Object.assign(view, { tx: SHIP.x + Math.cos(SHIP.yaw) * off, ty: SHIP.y + Math.sin(SHIP.yaw) * off, tz: SHIP.z, yaw, pitch, dist }); view.to = yaw; syncGoal(); },
    /** the ship's tag in the town ("Report") and the leader's in the hall */
    shipTags: (tag: HTMLElement | null, leader: HTMLElement | null) => { shipTag = tag; leaderTag = leader; },
    /** the hall now (the Office checks): its file read, the avatars standing, the walls whole, projects with no bay */
    /** the house tags' near rule now: each house's height on screen (px), near, shown; mode near or all */
    tagNow: () => ({ mode: tagsAll() ? "all" : "near", near: nearPx(), houses: tagNear, hover: hoverId }),
    /** the mouse over the town (view units), null when it leaves or presses: the house under or near it shows its name */
    hover: (vx: number | null, vy = 0) => { if (vx === null || focus.kind !== "town") { hoverAt = null; hoverHit = null; return; } hoverAt = [vx, vy]; const h = api.hit(vx, vy); hoverHit = h && !h.startsWith("__") ? h : null; },
    hallNow: () => ({ file: !!hallMan, level: +SHIP.lv.toFixed(3), avatars: Object.keys(hallAt).length, leader: !!leaderAt, walls: hallWalls, over: hallOver, onFloor: hallOnFloor, per: hallPer, bays: (hallMan?.slots.length ?? 0) + (hallMan?.hall2?.slots.length ?? 0), focus: focus.kind, flying: !!fly }),
    shipHold: (a: number | null) => { SHIP.hold = a; }, shieldHold: (p: number | null) => { SHIELD.hold = p; }, shieldNow: () => ({ on: SHIELD.on, bands: shieldIds.length, look: SLOOK, fx: !!fxAdd }), shipNow: () => ({ ...SHIP }), hasShip: () => !!ship,
    /** the ship's box on screen in view units (the Office checks: no label lies on the ship) */
    shipBox: () => { const m = mesh.ship; if (!ship || !shipM || !m) return null; const xs: number[] = [], ys: number[] = [];
      for (let k = 0; k < 8; k++) { const q = xf(shipM, [k & 1 ? m.hi[0] : m.lo[0], k & 2 ? m.hi[1] : m.lo[1], k & 4 ? m.hi[2] : m.lo[2], 1]), p = proj([q[0], q[1], q[2]]); if (!p) return null; xs.push(p[0]); ys.push(p[1]); }
      return [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)]; },
    /** the UI/UX Hall tower: the apps of each project (project id -> its app and wall fails; null = not measured) */
    ux: (apps: Record<string, { app: string; fails: number | null }>) => { if (UXF) return; UXA = apps; TW.dirty = true; },
    /** for the checks: hold the beam on stop k (null = it scans); the camera free on a point; what the tower shows now */
    uxHold: (k: number | null) => { TW.hold = k; },
    uxCam: (x: number, y: number, z: number, yaw: number, pitch: number, dist: number) => { Object.assign(view, { tx: x, ty: y, tz: z, yaw, pitch, dist }); view.to = yaw; syncGoal(); },
    /** the gate hall's apps (every app of every project: its project, name, wall fails or null, the count per wall when
     *  the check gave it, small tap targets); a tap on the tower's tag; the hall now (the Office checks) */
    uxHall: (list: UxHallApp[]) => { if (UXLF) return; UXL = list; uxS = uxState(); uxDirty = true; lampKey = ""; },
    uxTap: (cb: (() => void) | null, ask: (() => void) | null = null, app: ((pid: string) => void) | null = null) => { uxTapCb = cb; uxAskCb = ask; uxAppCb = app; },
    uxHallNow: () => ({ file: !!uxMan, live: uxLive, apps: UXL.length, standing: uxHead.filter(Boolean).length, leader: !!uxLead, over: uxOver, rule: Object.fromEntries(Object.entries(uxS.rule).map(([k, v]) => [k, v.st + ":" + v.n])), at: uxS.at,
      cols: UXT.cols, shown: UXT.shown, hidden: UXT.hidden, cross: UXT.cross, k: UXHK, r: (uxMan?.out ?? 0) * UXHK, floor: UXHZ }),
    uxNow: () => ({ tower: !!tower, kind: UTK, k: UXK, x: TW.x, y: TW.y, top: tower ? tower.top * UXK : 0, lamp: tower ? tower.lamp[2] * UXK : 0, fx: !!uxFx, on: TW.on, state: TW.state, yaw: TW.yaw, apps: Object.keys(UXA).length, stops: uxStops().map((h) => h.t.id), tallest: Math.max(...H.map((h) => mesh["house:" + h.style]?.hi[2] ?? 0)) * HK, half: HALF, islr: ISLR, at: UXAT, tags: [TW.tag, TW.mark].map((e) => (e ? e.style.visibility + "|" + e.innerText : null)) }),
    /** the report flight (the owner, 2026-12-31): start it from the Report hall (or the town, for the checks); ret()
     *  when the report card came (fast for Skip); end(cb) is called when the camera starts its way back into the hall */
    reportFlight: {
      start: () => { if (!ship) return false;
        const failed = new Set([...UXL.filter((x) => (x.walls ?? 0) > 0).map((x) => x.pid), ...Object.entries(UXA).filter(([, v]) => (v.fails ?? 0) > 0).map(([k]) => k)]);
        const hs: RfHouse[] = H.map((h) => { const m = mesh["house:" + h.style]; return { id: h.t.id, x: h.x, y: h.y, top: (m?.hi[2] ?? 2) * HK, r: Math.max(m?.hi[0] ?? 1.3, m?.hi[1] ?? 1.3) * HK,
          work: h.t.floors.some((f) => f.working > 0), waits: h.t.floors.some((f) => f.waits > 0), fail: failed.has(h.t.id) }; });
        if (SHIP.hold === null) SHIP.hold = SHIP.a;
        // the overview is the town's own home view (the owner: "zoom out to the town view"); the first try framed every house from a low angle
        // (pitch 0.62, tz 1, dist about 130) and read 54.8 fps at night on a 1920 desk, the home view reads 60
        const over = { ...HOME, yaw: view.yaw, dist: HOME.dist * wide() };
        rf.onEnd(() => { focus = { kind: "town", id: "" }; api.focus("ship"); rfEnd?.(); });
        rf.start(hs, { x: SHIP.x, y: SHIP.y, z: SHIP.z, yaw: SHIP.yaw, k: SHIPK }, camNow(), over, performance.now() / 1000, wide());
        fly = null; focus = { kind: "town", id: "" }; lampKey = ""; return true; },
      ret: (fast = false) => rf.ret(fast),
      now: () => rf.now(),
      end: (cb: (() => void) | null) => { rfEnd = cb; },
    },
    stop: () => { alive = false; cancelAnimationFrame(raf); },
  };
  return api;
}
