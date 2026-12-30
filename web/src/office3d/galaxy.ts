// The Office galaxy theme (the owner, 2026-12-17: "look good, now create this theme into my office to use as galaxy theme,
// and I want the free movement camera"). The approved preview mission-control-v6.html, as a scene the Office opens in
// place of the town. The owner's map of the Office (2026-12-17): "Project -> Building -> the control unit", "Plan -> Floor
// -> the groups of sub item that need to work on", "Session -> Agent -> the working unit", "Run -> Agent attempts -> the
// step of working unit"; "two ways to display: first is by status ... second is by project". Here: a plan is a planet, an
// agent (session) a moon of its planet, a run a spark round its planet; By status: one star system per status; By project:
// one system per project. v2 (the owner, 2026-12-17: "I want the galaxy has more milky ways like a supercluster and the place
// must has up and down as a 3D space", "the phenomenon is the center of a system, and each system is separate from the
// blackhole, not blackhole at the center"; picked "Keep my 7 picks", "I want to see all phenomenon in the vast far galaxy",
// "Keep two views", "Build into the Office"): no hub at the centre; each system sits alone in the disk, above or below it,
// round its own centre phenomenon (phenomena.ts); far galaxies along filaments hold all 31 phenomena, one each. Far space is
// made of stars (farStars.ts, the owner, 2026-12-18): galaxies of four kinds, superclusters and star streams.
// Drawn with plain WebGL: our engine (stage.ts) draws sprites only and has no shader of its own for the ray-traced hole.
// Movement (the owner's picks B and D, 2026-12-17): Drone, the arrows rise, fall and turn, W A S D fly level, R F tilt, the
// horizon stays level, a held key speeds up; the Navigator panel (map, compass, Prev Next In Out) hides at the side until asked. Tags follow the owner's tag rule (lessons/CORE.md): at most
// 6 words, in two columns outside the scene with leader lines, each a button; all, alerts or off; search, hide, pin.
import { scenesHeld } from "./hold";
import { plainKeyFor } from "../keyNav";
import { BGFS, PFS, QVS } from "./galaxyShaders";
import { PH as PHS, PHI, PICKS, PICK_WHY, phenomenaGL } from "./phenomena";
import { farStarsGL } from "./farStars";
import { keyWords } from "./model";

export type GAgent = { t: string; runs: number; live: boolean; m: number };
export type GPlan = { id: string; t: string; proj: string; projId: string; state: string; open: boolean; v: string; m: number; n: number;
  agents: GAgent[]; nAgents: number; runs: number; r1h: number; r24: number; sdone: number; held: { t: string; ago: string }[] };
// a session with no plan, the last 24 hours (the owner, 2026-12-19: "C. Walkers in the street, ships in space", "when done it
// come to option A", read as "1. A session that ends goes to the hall"): a live one is a ship flying between the systems, an
// ended one a comet in the Free work cloud
export type GFree = { id: string; t: string; live: boolean; m: number };
export type GData = { plans: GPlan[]; projects: { id: string; name: string }[]; window: string; free?: GFree[] };
export type GHooks = { openFloor: (projectId: string, planId: string) => void; openBuilding: (projectId: string) => void; openSession?: (id: string) => void };

const STATES = ["explore", "build", "verify", "remove", "optimize", "done", "closed"];
const STC: Record<string, string> = { explore: "#9fd4ff", remove: "#ff8a7a", build: "#ffa14a", verify: "#6dffa6", optimize: "#d7b8ff", done: "#ffe08a", closed: "#9aa6b6" };
const SK: Record<string, number> = { explore: 0, build: 1, verify: 2, remove: 9, optimize: 3, done: 4, closed: 5 };
// By project: the centre shows the project now (the approved v6 rule): pulsar waits on you, white star agents at work, white dwarf all closed, yellow star quiet
const PROJ_WHY: Record<string, string> = { pulsar: "it waits on you", whitestar: "agents ran in the last hour", ringwd: "all closed", sun: "quiet" };
// short centre names for the tags (a tag keeps at most 6 words, lessons/CORE.md)
const SHORT: Record<string, string> = { ringwd: "White dwarf ring", supernova: "Supernova", pillars: "Pillars", bluesg: "Blue supergiant", wr: "Wolf-Rayet", blackhole: "Black hole", pulsar: "Pulsar", whitestar: "Blue-white star", sun: "Yellow star" };
const sn = (id: string) => SHORT[id] ?? PHI[id].n;
const pnum = (id: string) => "P" + String(PHS.findIndex((p) => p.id === id) + 1).padStart(2, "0");
const KINDS = [2, 1, 0, 8, 4, 5, 7, 9, 10, 6, 3]; // a world kind per project, in project order (11 kinds)
const STOP = new Set("the a an and or for of to in on with then from by is its as at into each every this that".split(" "));
const short = (t: string) => t.replace(/\([^)]*\)|["“”]/g, " ").replace(/[:,+.;/]/g, " ").split(/\s+/).filter((w) => w && !STOP.has(w.toLowerCase())).slice(0, 4).join(" ");
const PC = (i: number) => `hsl(${(i * 53 + 190) % 360} 90% 66%)`;
const esc = (s: unknown) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]!);
const plu = (n: number, w: string) => `${n} ${w}${n === 1 ? "" : "s"}`;
type V3 = [number, number, number];
const sub = (a: V3, b: V3): V3 => [a[0] - b[0], a[1] - b[1], a[2] - b[2]], add = (a: V3, b: V3): V3 => [a[0] + b[0], a[1] + b[1], a[2] + b[2]];
const mul = (a: V3, k: number): V3 => [a[0] * k, a[1] * k, a[2] * k], dot = (a: V3, b: V3) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
const nrm = (a: V3): V3 => { const l = Math.hypot(...a) || 1; return [a[0] / l, a[1] / l, a[2] / l]; };
const crs = (a: V3, b: V3): V3 => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
const shortest = (a: number, b: number) => { let d = (b - a) % (Math.PI * 2); if (d > Math.PI) d -= Math.PI * 2; if (d < -Math.PI) d += Math.PI * 2; return a + d; };

type GL = WebGLRenderingContext;
function prog(gl: GL, vs: string, fs: string) {
  const sh = (t: number, s: string) => { const o = gl.createShader(t)!; gl.shaderSource(o, s); gl.compileShader(o); if (!gl.getShaderParameter(o, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(o) ?? "shader"); return o; };
  const p = gl.createProgram()!; gl.attachShader(p, sh(gl.VERTEX_SHADER, vs)); gl.attachShader(p, sh(gl.FRAGMENT_SHADER, fs)); gl.linkProgram(p);
  if (!gl.getProgramParameter(p, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(p) ?? "link");
  const b = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, b); gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1]), gl.STATIC_DRAW);
  const loc = gl.getAttribLocation(p, "a"); gl.enableVertexAttribArray(loc); gl.vertexAttribPointer(loc, 2, gl.FLOAT, false, 0, 0); gl.useProgram(p);
  const U: Record<string, WebGLUniformLocation | null> = {};
  return { p, b, u: (n: string) => (n in U ? U[n] : (U[n] = gl.getUniformLocation(p, n))) };
}
type Body = { sx: number; sy: number; sr: number; z: number; kind: number; seed: number; L: V3; glow: number; fade: number; x?: number; y?: number; moon?: GAgent };
function planetGL(cv: HTMLCanvasElement) {
  const gl = cv.getContext("webgl", { premultipliedAlpha: true, alpha: true, antialias: false })!; const P = prog(gl, QVS, PFS);
  gl.enable(gl.BLEND); gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
  return { gl, draw(list: Body[], t: number) {
    gl.viewport(0, 0, cv.width, cv.height); gl.clearColor(0, 0, 0, 0); gl.clear(gl.COLOR_BUFFER_BIT); gl.uniform2f(P.u("R"), cv.width, cv.height); gl.uniform1f(P.u("T"), t);
    for (const p of list) { const Q = p.kind === 3 ? 2.2 : 1.35; gl.uniform2f(P.u("P"), p.sx, cv.height - p.sy); gl.uniform1f(P.u("S"), p.sr * Q); gl.uniform1f(P.u("Q"), Q); gl.uniform3f(P.u("L"), p.L[0], p.L[1], p.L[2]);
      gl.uniform1f(P.u("K"), p.kind); gl.uniform1f(P.u("SEED"), p.seed); gl.uniform1f(P.u("GLOW"), p.glow); gl.uniform1f(P.u("FADE"), p.fade); gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4); }
  } };
}

type Sys = { key: string; label: string; ph: string; base: V3; pos: V3; size: number; list: P[]; rings: { k: string; r: number; n: number }[]; col: string; R: number; r0: number;
  agents: number; liveN: number; held: number; runs1h: number; projId?: string; x: number; y: number; z: number; k: number; pr: number };
type P = GPlan & { pi: number; cs: string; sh: string; seed: number; rad: number; live: boolean; kind: number; sys: Sys | null; orb: number; a0: number;
  wp: V3; x: number; y: number; z: number; r: number; sx: number; sy: number; sr: number; L: V3; glow: number; fade: number };
type Fr = { kind: "ship" | "cloud"; id: string; x: number; y: number; z: number; k: number };
type Tag = { el: HTMLButtonElement; sys?: Sys; plan?: P; fr?: Fr; far?: { x: number; y: number; z: number; r: number; ph?: string; k: number }; side: number; ly: number | null; ty?: number; lx?: number; x: number; y: number; rr: number; vis: boolean; want: boolean; lv: number; h: number; hf: number; hc: number };

const HTML = `
<canvas class="gx-c" data-l="bg"></canvas><canvas class="gx-c" data-l="orb"></canvas><canvas class="gx-c" data-l="ph"></canvas>
<canvas class="gx-c gx-pl" data-l="pl" aria-label="The galaxy of your work: drag to look round, W A S D to fly, tap a system to fly to it, tap a planet to read it"></canvas>
<canvas class="gx-c" data-l="fx" style="pointer-events:none"></canvas>
<div class="gx-labels"></div>
<div class="gx-where"></div>
<div class="gx-card" hidden></div>
<div class="gx-readout" aria-live="polite" hidden></div>
<div class="gx-hint">↑ ↓ rise, fall · ← → turn · W A S D fly · R F tilt · hold to speed up · Shift fast · drag look · M navigator · tap a system to fly there</div>
<div class="gx-ctl" role="toolbar" aria-label="Galaxy view">
 <button data-b="status">By status</button><button data-b="project">By project</button><button data-b="galaxy">Galaxy</button>
 <button data-b="top">Top</button><button data-b="side">Side</button><button data-b="bottom">Bottom</button><button data-b="far">Far galaxies</button><button data-b="pause">Pause</button><button data-b="tags">Tags: all</button><button data-b="panels">Panels</button>
</div>
<div class="gx-chips" aria-label="Every item in view"></div>
<div class="gx-mvhud"></div>
<div class="gx-stick" data-s="l"><i></i><span>RISE · TURN</span></div><div class="gx-stick" data-s="r"><i></i><span>FLY</span></div>
<div class="gx-navw">
 <aside class="gx-nav" id="gx-nav" aria-label="Navigator">
  <div class="gx-nav-h"><b>NAVIGATOR</b><span class="gx-nav-lv"></span><button data-a="close" aria-label="Close the navigator">Close</button></div>
  <div class="gx-mini-h"><span>TOP VIEW · HEIGHT</span><button data-a="scale">Map: home</button></div>
  <canvas class="gx-mapc" aria-label="Map: tap a dot to fly there"></canvas>
  <div class="gx-nav-row"><canvas class="gx-giz" aria-label="Compass: tap an end to look from that side"></canvas>
   <div class="gx-navb"><button data-a="prev">◀ Prev</button><button data-a="next">Next ▶</button><button data-a="in">In</button><button data-a="out">Out</button></div></div>
  <p class="gx-nav-k">Q E prev, next · Enter in · Backspace out · 1 to 9 a system · M close</p>
 </aside>
 <button class="gx-navtab" aria-controls="gx-nav" title="Navigator (M)"><b>▸</b>NAV</button>
</div>
<div class="gx-hud gx-l" hidden>
 <details open class="gx-pan gx-grow"><summary><h3>Tag manager<span class="gx-tcount"></span></h3></summary>
  <div class="gx-seg"><button data-m="all">All</button><button data-m="alerts">Alerts</button><button data-m="off">Off</button></div>
  <input class="gx-q" type="search" placeholder="Search plans, agents, projects" aria-label="Search the galaxy"><div class="gx-filter"></div><div class="gx-mlist"></div></details>
 <details class="gx-pan"><summary><h3>Far phenomena<span>31</span></h3></summary><div class="gx-far"></div></details>
 <details class="gx-pan"><summary><h3>Your office in space<span>open</span></h3></summary><table class="gx-map"></table></details>
</div>
<div class="gx-hud gx-r" hidden>
 <details open class="gx-pan gx-grow"><summary><h3>Go or no-go, waiting on you<span class="gx-hc"></span></h3></summary><ul class="gx-poll"></ul></details>
 <details class="gx-pan"><summary><h3>Star key<span>open</span></h3></summary><div class="gx-skey gx-note"></div></details>
</div>`;

export function runGalaxy(root: HTMLElement, data0: GData, hooks: GHooks) {
  root.innerHTML = HTML;
  const q = <T extends Element>(s: string) => root.querySelector(s) as T;
  const cvs = (l: string) => q<HTMLCanvasElement>(`canvas[data-l="${l}"]`);
  const bg = cvs("bg"), orb = cvs("orb"), phc = cvs("ph"), pl = cvs("pl"), fx = cvs("fx");
  const ox = orb.getContext("2d")!, fxc = fx.getContext("2d")!;
  const bgl = bg.getContext("webgl", { antialias: false })!; const B = prog(bgl, "attribute vec2 a;void main(){gl_Position=vec4(a,0.,1.);}", BGFS);
  const pgl = phc.getContext("webgl", { premultipliedAlpha: true, alpha: true, antialias: false })!; const PX = phenomenaGL(pgl);
  const PG = planetGL(pl);
  const RM = typeof matchMedia === "function" && matchMedia("(prefers-reduced-motion: reduce)").matches;
  const FOV = 0.42, BS = 3.2, LW = 250, HR = 300; // HR: the home galaxy's radius in the background shader
  let W = 0, H = 0, DPR = 1, wide = true, panels = false;
  // ---------- free camera: a position and a look direction (yaw, pitch), turning all the way round ----------
  const C = { p: [260, 210, 380] as V3, yaw: 0, pitch: 0, goal: null as null | { p: V3; yaw: number; pitch: number } };
  { const d = nrm(sub([0, 0, 0], C.p)); C.yaw = Math.atan2(d[0], d[2]); C.pitch = Math.asin(d[1]); }
  let fw: V3 = [0, 0, -1], rt: V3 = [1, 0, 0], up: V3 = [0, 1, 0];
  const setCam = () => {
    const cp = Math.cos(C.pitch), sp = Math.sin(C.pitch);
    fw = [cp * Math.sin(C.yaw), sp, cp * Math.cos(C.yaw)];
    const u0: V3 = [-sp * Math.sin(C.yaw), cp, -sp * Math.cos(C.yaw)];
    rt = nrm(crs(fw, u0)); up = crs(rt, fw);
    bgl.uniform3f(B.u("C"), ...C.p); bgl.uniform3f(B.u("F"), ...fw); bgl.uniform3f(B.u("RT"), ...rt); bgl.uniform3f(B.u("UP"), ...up);
  };
  const freeL = () => (wide && panels ? 404 : 0), tabL = () => freeL() + (wide && !panels ? 50 : 10), freeR = () => (wide && (panels || cardOpen()) ? W - 372 : W);
  const cardOpen = () => !root.querySelector<HTMLElement>(".gx-card")?.hidden;
  const cx = () => (freeL() + freeR()) / 2;
  const proj = (P0: V3): [number, number, number, number] => { const v = sub(P0, C.p); const z = dot(v, fw); const k = H / 2 / (Math.max(z, 0.01) * FOV); return [cx() + dot(v, rt) * k, H / 2 - dot(v, up) * k, z, k]; };
  const resize = () => {
    const r = root.getBoundingClientRect(); W = Math.max(1, r.width); H = Math.max(1, r.height); DPR = Math.min(devicePixelRatio || 1, 2); wide = W > 1100;
    const qd = DPR > 1 ? 0.55 : 0.8; bg.width = Math.round(W * DPR * qd); bg.height = Math.round(H * DPR * qd);
    for (const c of [orb, phc, pl, fx]) { c.width = Math.round(W * DPR); c.height = Math.round(H * DPR); }
    bgl.viewport(0, 0, bg.width, bg.height); bgl.uniform2f(B.u("R"), bg.width, bg.height); bgl.uniform1f(B.u("FOV"), FOV); bgl.uniform1f(B.u("BS"), BS);
    root.dataset.wide = String(wide); root.dataset.touch = String(!wide || (typeof matchMedia === "function" && matchMedia("(pointer: coarse)").matches)); measure(); if (navOpen) navH = navP.offsetHeight;
  };
  // ---------- far galaxies: all 31 phenomena, one in each, plus plain ones, along three filaments in 3D ----------
  type Far = { c: V3; r: number; n: V3; seed: number; ell: boolean; ph?: string; pp: V3; x: number; y: number; z: number; k: number };
  const far: Far[] = []; let farOn = true, farTurn = 0;
  let FIL: V3[][] = [];
  { let sd = 20261217; const rnd = () => { sd = (sd * 1664525 + 1013904223) >>> 0; return sd / 4294967296; }; const gs = () => Math.sqrt(-2 * Math.log(rnd() || 1e-9)) * Math.cos(6.2832 * rnd());
    FIL = [[[-1000, -260, -300], [-350, 300, 120], [300, -200, -220], [1000, 240, 320]], [[-650, 360, 560], [-120, -140, 220], [220, 260, -420], [760, -300, -640]], [[-220, -420, -760], [40, 40, 0], [120, 460, 420], [-320, 200, 950]]].map((F) => F.map((p) => mul(p as V3, 9)));
    const bz = (P: V3[], t: number): V3 => { const m = 1 - t; return [0, 1, 2].map((i) => m * m * m * P[0][i] + 3 * m * m * t * P[1][i] + 3 * m * t * t * P[2][i] + t * t * t * P[3][i]) as V3; };
    const place = (r: number): V3 => { for (let k = 0; k < 800; k++) { const c = add(bz(FIL[Math.floor(rnd() * 3)], rnd()), [gs() * 600, gs() * 600, gs() * 600]); if (Math.hypot(...c) > HR + r + 900 && far.every((g) => Math.hypot(...sub(g.c, c)) > g.r + r + 500)) return c; } return [rnd() * 16000 - 8000, rnd() * 6000 - 3000, rnd() * 16000 - 8000]; };
    const one = (ph?: string) => { const r = 240 + rnd() * 380, n = nrm([gs(), gs(), gs()]), c = place(r); const e1 = nrm(crs(Math.abs(n[1]) < 0.9 ? [0, 1, 0] : [1, 0, 0], n)), e2 = crs(n, e1); const a = rnd() * 6.28, rr = r * (0.3 + 0.25 * rnd());
      far.push({ c, r, n, seed: rnd() * 9, ell: rnd() < 0.22, ph, pp: ph ? add(c, add(mul(e1, Math.cos(a) * rr), mul(e2, Math.sin(a) * rr))) : c, x: 0, y: 0, z: 0, k: 0 }); };
    PHS.forEach((p) => one(p.id)); for (let i = 0; i < 24; i++) one(); }
  const FST = farStarsGL(pgl, far, FIL, HR);
  // ---------- data ----------
  let data = data0, plans: P[] = [], projNames: string[] = [], view: "status" | "project" = (localStorage.getItem("aad.galaxy.view") as "project") || "status";
  let systems: Sys[] = [], focus: Sys | null = null, sel: P | null = null, simT = 40, GA = 0;
  const SPD = (r: number, r0: number) => 0.35 * Math.pow(r0 / r, 2.5);
  const CODE = (name: string) => name.replace(/\(.*?\)/g, "").trim().split(/\s+/).map((w) => w[0]).join("").toUpperCase().slice(0, 4).padEnd(2, "X");
  const codeOf: Record<string, string> = {};
  // ---------- free sessions: ships and the comet cloud ----------
  type Ship = { f: GFree; hops: number[]; u: number; sp: number; P: V3; trail: V3[]; leave: null | { from: V3; t: number }; fr: Fr };
  const ships = new Map<string, Ship>(); let comets: { f: GFree; r: number; inc: number; ph: number; sp: number }[] = [];
  const cloud = { base: [0, 0, 0] as V3, pos: [0, 0, 0] as V3, fr: { kind: "cloud", id: "cloud", x: 0, y: 0, z: 0, k: 0 } as Fr };
  const hashS = (s: string) => { let h = 2166136261; for (let i = 0; i < s.length; i++) { h ^= s.charCodeAt(i); h = Math.imul(h, 16777619); } return h >>> 0; };
  const DUST = Array.from({ length: 140 }, (_, i) => { const a = i * 2.399, r = 4 + 14 * Math.sqrt(((i * 0.618) % 1)), h = Math.sin(i * 12.9898) * 2.2; return [Math.cos(a) * r, h, Math.sin(a) * r] as V3; });
  let freeFirst = true;
  function freeSet(list: GFree[]) {
    const live = new Set(list.filter((x) => x.live).map((x) => x.id));
    for (const f of list) if (f.live) { const sh = ships.get(f.id); if (sh) { sh.f = f; continue; }
      const h = hashS(f.id); ships.set(f.id, { f, hops: [h % 97, (h >>> 7) % 89, (h >>> 13) % 83], u: ((h >>> 17) % 100) / 100 * 3, sp: 0.045 + ((h >>> 21) % 20) / 1000, P: [0, 0, 0], trail: [], leave: null, fr: { kind: "ship", id: f.id, x: 0, y: 0, z: 0, k: 0 } }); }
    // an ended one flies into the cloud (on the first read the ended are there already)
    for (const sh of ships.values()) if (!live.has(sh.f.id) && !sh.leave) { if (freeFirst) ships.delete(sh.f.id); else sh.leave = { from: [...sh.P] as V3, t: 0 }; }
    freeFirst = false;
    comets = list.filter((x) => !x.live).map((f) => { const h = hashS(f.id); return { f, r: 5 + (h % 1000) / 1000 * 11, inc: ((h >>> 10) % 100) / 100 * 0.9 - 0.45, ph: ((h >>> 3) % 628) / 100, sp: 0.05 + ((h >>> 20) % 30) / 1000 }; });
  }
  /** a place for the cloud in the home disk, as far from every system as it gets (no hub at the centre, the owner's v2 rule) */
  function placeCloud() { let best: V3 = [HR * 0.55, -HR * 0.06, 0], bd = -1;
    for (let i = 0; i < 48; i++) { const a = i / 48 * Math.PI * 2, c: V3 = [Math.cos(a) * HR * 0.55, -HR * 0.06, Math.sin(a) * HR * 0.55]; const d = Math.min(...systems.map((x) => Math.hypot(...sub(x.base, c)) - x.R), 1e9); if (d > bd) { bd = d; best = c; } }
    cloud.base = best; }
  /** a ship's place on its way: three systems in turn, each leg an arc lifted above the disk */
  function shipAt(sh: Ship, u: number): V3 { const n = systems.length; if (!n) return cloud.pos; const k = Math.floor(u) % 3, f = u - Math.floor(u);
    const a = systems[sh.hops[k] % n].pos, b = systems[sh.hops[(k + 1) % 3] % n].pos, lift = 18 + (sh.hops[k] % 5) * 4, m: V3 = [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2 + lift, (a[2] + b[2]) / 2];
    const w = f * f * (3 - 2 * f), q = 1 - w; return [q * q * a[0] + 2 * q * w * m[0] + w * w * b[0], q * q * a[1] + 2 * q * w * m[1] + w * w * b[1], q * q * a[2] + 2 * q * w * m[2] + w * w * b[2]]; }
  const freeSign = (id: string) => id.replace(/[^a-z0-9]/gi, "").slice(0, 4).toUpperCase();
  const agoM = (m: number) => (m < 60 ? `${m} min ago` : `${Math.floor(m / 60)} h ago`);
  function freeCard(fr: Fr) {
    focus = null; sel = null; held = false; card.hidden = false;
    if (fr.kind === "ship") { const sh = ships.get(fr.id); const f = sh?.f; if (!f) { card.hidden = true; return; }
      card.innerHTML = `<button class="x">Close</button><p style="color:#6dffa6;letter-spacing:.06em">SHIP · NO PLAN</p><b class="t">${esc(f.t)}</b><p>${freeSign(f.id)} · at work now · last active <span>${agoM(f.m)}</span></p>${hooks.openSession ? '<p><button class="go">Open session</button></p>' : ""}`;
      card.querySelector<HTMLElement>(".go")?.addEventListener("click", () => hooks.openSession?.(f.id)); }
    else { const n = comets.length;
      card.innerHTML = `<button class="x">Close</button><p style="color:#ffd34d;letter-spacing:.06em">FREE WORK CLOUD</p><b class="t">${n} ended in the last 24 hours</b><p>Sessions with no plan. A ship that ends flies in and stays as a comet. ${ships.size} ships fly now.</p>` +
        comets.slice().sort((a, b) => a.f.m - b.f.m).map((c) => `<button class="pl" data-id="${esc(c.f.id)}" style="--pc:#ffd34d" title="${esc(c.f.t)}">${freeSign(c.f.id)} ${esc(c.f.t)} · ${agoM(c.f.m)}</button>`).join("");
      card.querySelectorAll<HTMLElement>(".pl").forEach((b) => (b.onclick = () => hooks.openSession?.(b.dataset.id!))); flyTo(cloud.pos, 60); }
    (card.querySelector(".x") as HTMLElement).onclick = () => { card.hidden = true; }; refresh();
  }
  function load(d: GData) {
    data = d;
    projNames = [...new Set(d.plans.map((p) => p.proj))].sort((a, b) => d.plans.filter((p) => p.proj === b).length - d.plans.filter((p) => p.proj === a).length);
    const used = new Set<string>();
    for (const n of projNames) { let c = n.length <= 5 && !/\s/.test(n) ? n.toUpperCase() : CODE(n); while (used.has(c)) c += "X"; used.add(c); codeOf[n] = c; }
    const old = new Map(plans.map((p) => [p.id, p]));
    plans = d.plans.map((g) => { const pi = projNames.indexOf(g.proj); const o = old.get(g.id);
      return { ...g, pi, cs: codeOf[g.proj] + "-" + String(g.n).padStart(2, "0"), sh: short(g.t), seed: (g.n * 7.13 + pi * 1.71) % 10, rad: Math.min(1.7, 0.55 + 0.16 * Math.sqrt(+g.v || 1)),
        live: g.agents.some((a) => a.live), kind: 0, sys: null, orb: 0, a0: o?.a0 ?? 0, wp: [0, 0, 0], x: 0, y: 0, z: 0, r: 0, sx: 0, sy: 0, sr: 0, L: [0, 0, 1], glow: 0, fade: 1 } as P; });
    if (sel) sel = plans.find((p) => p.id === sel!.id) ?? null;
    freeSet(d.free ?? []);
    panelsFill(); build();
  }
  function build() {
    const fk = focus?.key; systems = []; plans.forEach((p) => (p.sys = null));
    const mk = (key: string, label: string, ph: string, pos: V3, size: number, list: P[], ringKey: (p: P) => string, order: string[], col: string, projId?: string) => {
      const keys = order.filter((k) => list.some((p) => ringKey(p) === k)); const r0 = size * 2.4 + 5;
      const rings = keys.map((k, i) => ({ k, r: r0 + i * 5.2, n: list.filter((p) => ringKey(p) === k).length }));
      const s: Sys = { key, label, ph, base: pos, pos, size, list, rings, col, R: (rings.length ? rings[rings.length - 1].r : r0) + 4, r0: rings.length ? rings[0].r : r0,
        agents: list.reduce((a, p) => a + p.nAgents, 0), liveN: list.filter((p) => p.live).length, held: list.reduce((a, p) => a + p.held.length, 0), runs1h: list.reduce((a, p) => a + p.r1h, 0), projId, x: 0, y: 0, z: 0, k: 0, pr: 0 };
      rings.forEach((rg) => { const on = list.filter((p) => ringKey(p) === rg.k); on.forEach((p, i) => { p.sys = s; p.orb = rg.r; p.a0 = i / on.length * Math.PI * 2 + rg.r * 0.37; }); });
      systems.push(s);
    };
    // each system alone in the home disk, every other one above or below it (no hub at the centre)
    let sd = view === "status" ? 71 : 93; const rnd = () => { sd = (sd * 1664525 + 1013904223) >>> 0; return sd / 4294967296; };
    const at = (i: number, n: number): V3 => { const ang = 0.4 + Math.PI * 2 * i / n + (rnd() - 0.5) * 0.4, rr = HR * (0.32 + 0.42 * rnd()), h = (i % 2 ? 1 : -1) * HR * (0.08 + 0.22 * rnd()); return [Math.cos(ang) * rr, h, Math.sin(ang) * rr]; };
    if (view === "status") {
      STATES.forEach((st, k) => { const list = plans.filter((p) => p.state === st);
        mk(st, st, PICKS[st], at(k, STATES.length), 2.4 + Math.sqrt(list.length) * 0.6, list, (p) => p.proj, projNames, STC[st]); });
      plans.forEach((p) => (p.kind = KINDS[p.pi % KINDS.length]));
    } else {
      projNames.forEach((pn, i) => { const list = plans.filter((p) => p.proj === pn);
        const ph = list.some((p) => p.held.length) ? "pulsar" : list.some((p) => p.live || p.r1h) ? "whitestar" : list.every((p) => !p.open) ? "ringwd" : "sun";
        mk(pn, codeOf[pn], ph, at(i, projNames.length), 2 + Math.sqrt(list.length) * 0.55, list, (p) => p.state, ["done", "optimize", "remove", "verify", "build", "explore", "closed"], PC(i), list[0]?.projId); });
      plans.forEach((p) => (p.kind = SK[p.state] ?? 0));
    }
    focus = systems.find((s) => s.key === fk) ?? null;
    placeCloud(); buildTags(); refresh();
  }
  // ---------- panels ----------
  function panelsFill() {
    const held = plans.flatMap((p) => p.held.map((h) => ({ p, h })));
    q<HTMLElement>(".gx-hc").textContent = String(held.length);
    q<HTMLElement>(".gx-poll").innerHTML = held.map(({ p, h }) => `<li data-id="${p.id}"><span>${esc(h.t)}</span><span class="gx-st">HOLD</span><em>asked ${esc(h.ago)}, on ${p.cs} ${esc(p.t)}</em></li>`).join("") || "<li><em>Nothing waits.</em></li>";
    q<HTMLElement>(".gx-map").innerHTML = [["Office", "Space"], ["Project, the building", "a star system in By project"], ["Plan, the floor", "a planet"], ["Session, the agent", "a moon of its planet; green ring: at work now"],
      ["Run, an agent attempt", "a spark round its planet; bright: the last hour"], ["Plan status", "a star system in By status"]].map((r, i) => `<tr>${r.map((c) => (i ? `<td>${c}</td>` : `<td><b>${c}</b></td>`)).join("")}</tr>`).join("") + `<tr><td colspan="2">Moons and sparks count the ${esc(data.window)}.</td></tr>`;
    q<HTMLElement>(".gx-skey").innerHTML = STATES.map((s) => `<p><b style="color:${STC[s]}">${s.toUpperCase()}</b>: ${PHI[PICKS[s]].n}, ${PICK_WHY[s]}</p>`).join("") +
      "<p><b>By project</b>: the centre shows the project now: pulsar, it waits on you; blue-white star, agents ran in the last hour; yellow star, quiet; white dwarf, all closed.</p><p><b>Far galaxies</b>: each holds one of the 31 phenomena.</p>";
    q<HTMLElement>(".gx-far").innerHTML = far.filter((g) => g.ph).map((g) => `<button class="pl" data-ph="${g.ph}" style="--pc:#c9d3e6">${pnum(g.ph!)} ${esc(PHI[g.ph!].n)}</button>`).join("");
  }
  q<HTMLElement>(".gx-far").onclick = (e) => { const b = (e.target as HTMLElement).closest<HTMLElement>("[data-ph]"); const g = b && far.find((x) => x.ph === b.dataset.ph); if (g) flyFar(g); };
  q<HTMLElement>(".gx-poll").onclick = (e) => { const li = (e.target as HTMLElement).closest("li"); const p = li && plans.find((x) => x.id === li.dataset.id); if (p) goPlan(p); };
  // ---------- tags ----------
  const labels = q<HTMLElement>(".gx-labels"), chips = q<HTMLElement>(".gx-chips");
  let tags: Tag[] = [], hl: P | Sys | null = null, hover = false;
  let mode: "all" | "alerts" | "off" = "all", query = "";
  const hiddenT = new Set<string>(), pinned = new Set<string>();
  const readout = (o: { plan?: P; sys?: Sys } | null) => {
    const r = q<HTMLElement>(".gx-readout"); if (!o) { r.hidden = true; return; }
    if (o.plan) { const p = o.plan; r.style.setProperty("--pc", PC(p.pi)); r.innerHTML = `<small>${p.cs} · ${p.state} · v${esc(p.v)} · ${plu(p.nAgents, "agent")} · ${plu(p.runs, "run")}${p.held.length ? " · hold " + p.held.length : ""}</small>${esc(p.t)}`; }
    else { const s = o.sys!; r.style.setProperty("--pc", s.col); r.innerHTML = `<small>${esc(s.label)} · ${PHI[s.ph].n} · ${plu(s.list.length, "plan")} · ${plu(s.agents, "agent")} · ${s.liveN} at work${s.held ? " · hold " + s.held : ""}</small>${view === "status" ? esc(PICK_WHY[s.key]) : "Tap to fly to this project"}`; }
    r.hidden = false;
  };
  const hook = (b: HTMLElement, o: { plan?: P; sys?: Sys }) => {
    b.onmouseenter = b.onfocus = () => { hl = o.plan ?? o.sys ?? null; hover = true; readout(o); };
    b.onmouseleave = b.onblur = () => { hl = null; hover = false; readout(null); };
  };
  function buildTags() {
    labels.innerHTML = ""; chips.innerHTML = ""; tags = [];
    const tag = (): Tag => ({ el: document.createElement("button"), side: 0, ly: null, x: 0, y: 0, rr: 0, vis: false, want: false, lv: 0, h: 0, hf: 0, hc: 0 });
    for (const s of systems) {
      const t = tag(); t.sys = s; const b = t.el; b.className = "gx-tag"; b.style.setProperty("--pc", s.col); const k = sn(s.ph);
      b.innerHTML = `<span class="h"><span class="cs" style="color:${s.col}">${esc(s.label)}</span><span class="ps">${k}</span>${s.held ? `<span class="al">HOLD ${s.held}</span>` : s.liveN ? '<span class="lv">LIVE</span>' : ""}<span class="vv">${s.list.length}</span></span><span class="tt">${plu(s.list.length, "plan")}, ${plu(s.agents, "agent")}</span>`;
      b.setAttribute("aria-label", `${s.label} system, ${PHI[s.ph].n}, ${plu(s.list.length, "plan")}`); b.onclick = () => fly(s); hook(b, { sys: s }); labels.appendChild(b); tags.push(t);
      const c = document.createElement("button"); c.style.setProperty("--pc", s.col); c.dataset.sys = s.key;
      c.innerHTML = `<b>${esc(s.label.toUpperCase())}</b> ${k}${s.held ? ' <span class="al">HOLD ' + s.held + "</span>" : ""}<br>${plu(s.list.length, "plan")}, ${plu(s.agents, "agent")}`; c.onclick = () => fly(s); chips.appendChild(c);
    }
    for (const p of plans) {
      if (!p.sys) continue; const t = tag(); t.plan = p; const b = t.el; b.className = "gx-tag"; b.style.setProperty("--pc", PC(p.pi));
      b.innerHTML = `<span class="h"><span class="cs">${p.cs}</span><span class="ps" style="color:${STC[p.state]}">${p.state}</span>${p.held.length ? `<span class="al">HOLD ${p.held.length}</span>` : p.live ? '<span class="lv">LIVE</span>' : ""}<span class="vv">v${esc(p.v)}</span></span><span class="tt">${esc(p.sh)}</span>`;
      b.setAttribute("aria-label", `${p.cs}, ${p.state}, ${p.t}`); b.onclick = () => select(p); hook(b, { plan: p }); labels.appendChild(b); tags.push(t);
      const c = document.createElement("button"); c.style.setProperty("--pc", PC(p.pi)); c.dataset.id = p.id;
      c.innerHTML = `<b>${p.cs}</b> ${p.state.toUpperCase()}${p.held.length ? ' <span class="al">HOLD ' + p.held.length + "</span>" : ""}<br>${esc(p.sh)}`; c.onclick = () => select(p); chips.appendChild(c);
    }
    // Ship tags take the town walkers' 3 key words (the owner, 2026-12-27: "A. 3 key words of the title", then "do the galaxy change and push it"); the full title stays in the aria label and the card.
    for (const sh of ships.values()) { const t = tag(); t.fr = sh.fr; const b = t.el; b.className = "gx-tag"; b.style.setProperty("--pc", "#6dffa6");
      b.innerHTML = `<span class="h"><span class="cs">${freeSign(sh.f.id)}</span><span class="ps">no plan</span><span class="lv">LIVE</span></span><span class="tt">${esc(keyWords(sh.f.t))}</span>`;
      b.setAttribute("aria-label", `Ship ${freeSign(sh.f.id)}, a session with no plan at work: ${sh.f.t}`); b.onclick = () => freeCard(sh.fr); labels.appendChild(b); tags.push(t);
      const c = document.createElement("button"); c.style.setProperty("--pc", "#6dffa6"); c.dataset.free = sh.f.id; c.innerHTML = `<b>${freeSign(sh.f.id)}</b> SHIP <span class="lv">LIVE</span><br>${esc(keyWords(sh.f.t))}`; c.onclick = () => freeCard(sh.fr); chips.appendChild(c); }
    { const t = tag(); t.fr = cloud.fr; const b = t.el; b.className = "gx-tag"; b.style.setProperty("--pc", "#ffd34d");
      b.innerHTML = `<span class="h"><span class="cs" style="color:#ffd34d">FREE WORK</span><span class="ps">comet cloud</span><span class="vv">${comets.length}</span></span><span class="tt">${comets.length} ended in 24 h</span>`;
      b.setAttribute("aria-label", `Free work cloud, ${comets.length} sessions with no plan ended in the last 24 hours`); b.onclick = () => freeCard(cloud.fr); labels.appendChild(b); tags.push(t);
      const c = document.createElement("button"); c.style.setProperty("--pc", "#ffd34d"); c.dataset.free = "cloud"; c.innerHTML = `<b>FREE WORK</b> COMET CLOUD<br>${comets.length} ended in 24 h`; c.onclick = () => freeCard(cloud.fr); chips.appendChild(c); }
    for (const g of far) { if (!g.ph) continue; const t = tag(); t.far = g; const b = t.el; b.className = "gx-tag"; b.style.setProperty("--pc", "#c9d3e6");
      b.innerHTML = `<span class="h"><span class="cs">${pnum(g.ph)}</span><span class="ps">far galaxy</span></span><span class="tt">${esc(PHI[g.ph].n)}</span>`;
      b.setAttribute("aria-label", `${pnum(g.ph)} ${PHI[g.ph].n}, in a far galaxy`); b.onclick = () => flyFar(g as Far); labels.appendChild(b); tags.push(t); }
    measure();
  }
  function measure() { for (const t of tags) { t.el.classList.remove("s", "off"); t.hf = t.el.offsetHeight; t.el.classList.add("s"); t.hc = t.el.offsetHeight; t.el.classList.remove("s"); } }
  // the list filter (ListFilter.tsx, drawn into .gx-filter by OfficeGalaxy.tsx; the owner, 2026-12-28): a plan the
  // filter leaves out has no row and no tag, as one the search leaves out
  let passes: (p: GPlan) => boolean = () => true, typed: ((text: string) => string) | null = null;
  const match = (p: P) => passes(p) && (!query || (p.t + " " + p.cs + " " + p.proj + " " + p.state + " " + p.agents.map((a) => a.t).join(" ")).toLowerCase().includes(query));
  const prio = (t: { plan?: P; sys?: Sys; far?: unknown; fr?: Fr }) => { if (t.far) return 10; if (t.fr) return t.fr.kind === "cloud" ? 9e6 : 5e6; const p = t.plan; if (!p) return 1e7 + (t.sys!.held ? 1e4 : 0) + t.sys!.list.length;
    return (p === sel ? 1e6 : 0) + (pinned.has(p.id) ? 1e5 : 0) + (p.held.length ? 1e4 : 0) + (p.live ? 1e3 : 0) + (p.open ? 100 : 0) - Math.min(99, p.m / 1440); };
  const wanted = (t: Tag) => { if (t.far) return farOn && !focus && !sel && mode === "all" && !query; if (t.fr) return !sel && mode !== "off" && (!query || (t.fr.kind === "ship" ? (ships.get(t.fr.id)?.f.t ?? "") : "free work cloud").toLowerCase().includes(query)); if (t.sys) return !focus && mode !== "off"; const p = t.plan!; if (!focus) return p === sel || pinned.has(p.id); if (p.sys !== focus) return p === sel;
    return p === sel || pinned.has(p.id) || (mode !== "off" && match(p) && !hiddenT.has(p.id) && (mode === "all" || p.held.length > 0 || p.live)); };
  const MODES = { all: "Tags: all", alerts: "Tags: alerts", off: "Tags: off" };
  const btn = (k: string) => q<HTMLButtonElement>(`.gx-ctl [data-b="${k}"]`);
  function setMode(m: typeof mode) { mode = m; btn("tags").textContent = MODES[m]; btn("tags").setAttribute("aria-pressed", String(m !== "all")); root.querySelectorAll<HTMLButtonElement>(".gx-seg button").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.m === m))); refresh(); }
  function refresh() {
    const ml = q<HTMLElement>(".gx-mlist"); ml.innerHTML = "";
    for (const p of (focus ? focus.list : plans).filter((p) => match(p) || p === sel || pinned.has(p.id)).sort((a, b) => prio({ plan: b }) - prio({ plan: a }))) {
      const r = document.createElement("div"); r.className = "gx-mrow" + (hiddenT.has(p.id) ? " hid" : "");
      r.innerHTML = `<button class="ey" aria-pressed="${!hiddenT.has(p.id)}">${hiddenT.has(p.id) ? "Show" : "Hide"}</button><span class="nm"><small>${p.cs} ${p.state}${p.held.length ? " · hold " + p.held.length : ""} · ${plu(p.nAgents, "agent")}</small>${esc(p.t)}</span><button class="pn" aria-pressed="${pinned.has(p.id)}">${pinned.has(p.id) ? "Pinned" : "Pin"}</button>`;
      (r.querySelector(".ey") as HTMLElement).onclick = () => { hiddenT.has(p.id) ? hiddenT.delete(p.id) : hiddenT.add(p.id); refresh(); };
      (r.querySelector(".pn") as HTMLElement).onclick = () => { pinned.has(p.id) ? pinned.delete(p.id) : pinned.add(p.id); refresh(); };
      (r.querySelector(".nm") as HTMLElement).onclick = () => goPlan(p); ml.appendChild(r);
    }
    for (const t of tags) t.want = wanted(t);
    for (const c of Array.from(chips.children) as HTMLElement[]) { let on: boolean; if (c.dataset.sys || c.dataset.free) on = !focus; else { const p = plans.find((x) => x.id === c.dataset.id)!; on = !!focus && p.sys === focus && match(p); } c.style.display = on && mode !== "off" ? "" : "none"; }
    q<HTMLElement>(".gx-where").innerHTML = focus ? `${esc(focus.label.toUpperCase())} <span>· ${PHI[focus.ph].n}</span>` : farF ? `${pnum(farF.ph!)} <span>· ${PHI[farF.ph!].n}</span>` : over ? `SUPERCLUSTER <span>· 31 far phenomena</span>` : `GALAXY <span>· by ${view}</span>`;
    btn("status").setAttribute("aria-pressed", String(view === "status")); btn("project").setAttribute("aria-pressed", String(view === "project"));
  }
  root.querySelectorAll<HTMLButtonElement>(".gx-seg button").forEach((b) => (b.onclick = () => setMode(b.dataset.m as typeof mode)));
  q<HTMLInputElement>(".gx-q").oninput = (e) => {
    const box = e.target as HTMLInputElement, rest = typed ? typed(box.value) : box.value; // a finished field word (project:name ) becomes a pick
    if (rest !== box.value) box.value = rest;
    query = rest.trim().toLowerCase(); refresh();
  };
  let shown = 0, shortN = 0;
  function placeColumn(list: Tag[], x0: number, top: number, bot: number) {
    list.sort((a, b) => a.y - b.y); const gap = 6; const need = list.reduce((s, t) => s + t.h + gap, 0);
    let y = Math.max(top, Math.min((top + bot) / 2 - need / 2, bot - need)); for (const t of list) { t.ty = y; y += t.h + gap; }
    let prev: Tag | null = null;
    for (const t of list) { t.ly = t.ly == null ? t.ty! : t.ly + (t.ty! - t.ly) * 0.25; if (prev && t.ly < prev.ly! + prev.h + gap) t.ly = prev.ly! + prev.h + gap; prev = t; t.lx = x0; t.el.style.transform = `translate(${x0}px,${t.ly}px)`; }
  }
  function layoutTags(cen: number, sysL: number, sysR: number) {
    if (!wide) { for (const t of tags) t.el.classList.add("off"); return; }
    const top = 56, bot = H - 96, botL = bot - (navOpen ? navH + 12 : 0); const L: Tag[] = [], R: Tag[] = [];
    for (const t of tags) { t.lv = t.want && t.vis ? 2 : 0; if (!t.lv) continue; const dx = t.x - cen; if (t.side === 0 || Math.abs(dx) > 24) t.side = dx < 0 ? -1 : 1; (t.side < 0 ? L : R).push(t); }
    const room = (l: Tag[]) => (l === L ? botL : bot) - top, hgt = (t: Tag) => (t.lv === 2 ? t.hf : t.hc), hs = (l: Tag[]) => l.reduce((s, t) => s + hgt(t) + 6, 0);
    const keep = (t: Tag) => !!t.plan && (pinned.has(t.plan.id) || t.plan === sel);
    for (const [a, b] of [[L, R], [R, L]]) { a.sort((x, y) => Math.abs(x.x - cen) - Math.abs(y.x - cen)); let g = 0; while (a.length && hs(a) > room(a) && hs(b) + hgt(a[0]) + 6 <= room(b) && g++ < 99) { const m = a.shift()!; m.side = -m.side; b.push(m); } }
    for (const a of [L, R]) { a.sort((x, y) => prio(x) - prio(y)); for (const t of a) { if (hs(a) <= room(a)) break; if (!keep(t)) t.lv = 1; }
      while (hs(a) > room(a)) { const i = a.findIndex((t) => !keep(t)); if (i < 0) break; a[i].lv = 0; a.splice(i, 1); } }
    for (const t of tags) { t.el.classList.toggle("off", !t.lv); t.el.classList.toggle("s", t.lv === 1); t.h = hgt(t); }
    shown = L.length + R.length; shortN = tags.filter((t) => t.lv === 1).length;
    let lx = Math.max(tabL(), sysL - LW - 26), rx = Math.min(freeR() - LW - 10, sysR + 26); if (rx < lx + LW + 12) { lx = tabL(); rx = freeR() - LW - 10; }
    placeColumn(L, lx, top, botL); placeColumn(R, rx, top, bot);
    for (const t of tags) { if (!t.lv) continue; const ex = t.side < 0 ? t.lx! + LW : t.lx!, ey = t.ly! + Math.min(t.h / 2, 14), bend = ex + (t.side < 0 ? 14 : -14); const o = t.plan ?? t.sys ?? t.fr ?? t.far!;
      const on = o === sel || o === hl; ox.strokeStyle = on ? "#6fe7ff" : t.plan ? PC(t.plan.pi) : t.sys ? t.sys.col : t.fr ? (t.fr.kind === "ship" ? "#6dffa6" : "#ffd34d") : "#c9d3e6"; ox.globalAlpha = on ? 1 : 0.42; ox.lineWidth = on ? 1.6 : 1;
      const dd = Math.hypot(bend - t.x, ey - t.y) || 1, rr = t.rr + 4; ox.beginPath(); ox.moveTo(t.x + (bend - t.x) / dd * rr, t.y + (ey - t.y) / dd * rr); ox.lineTo(bend, ey); ox.lineTo(ex, ey); ox.stroke();
      ox.globalAlpha *= 0.6; ox.beginPath(); ox.arc(t.x, t.y, rr, 0, 7); ox.stroke(); t.el.classList.toggle("hl", on); }
    ox.globalAlpha = 1;
  }
  // ---------- flight ----------
  let paused = RM;
  const setPause = (v: boolean) => { paused = v; btn("pause").setAttribute("aria-pressed", String(v)); btn("pause").textContent = v ? "Play" : "Pause"; }; setPause(paused);
  /** fly to look at a point from a distance; keep the way you look as far as it fits */
  let held = false; // a fly or a pick holds its system in focus until you move yourself
  const flyTo = (target: V3, dist: number, pitch?: number, from?: V3) => {
    const d = from ? mul(nrm(from), -1) : nrm(sub(target, C.p)); let yaw = Math.atan2(d[0], d[2]), pt = pitch ?? Math.max(-1.2, Math.min(-0.25, Math.asin(d[1])));
    yaw = shortest(C.yaw, yaw); pt = shortest(C.pitch, pt);
    const back: V3 = [-Math.cos(pt) * Math.sin(yaw), -Math.sin(pt), -Math.cos(pt) * Math.cos(yaw)];
    C.goal = { p: add(target, mul(back, dist)), yaw, pitch: pt };
  };
  const card = q<HTMLElement>(".gx-card");
  function fly(s: Sys) { focus = s; sel = null; farF = null; held = true; over = false; const out: V3 = Math.hypot(s.pos[0], s.pos[2]) > 1 ? [s.pos[0], Math.hypot(s.pos[0], s.pos[2]) * 0.55, s.pos[2]] : sub(C.p, s.pos); flyTo(s.pos, Math.max(70, s.R * 3.4), undefined, out); refresh(); sysCard(s); }
  function galaxy() { focus = null; sel = null; farF = null; held = false; over = false; card.hidden = true; flyTo([0, 0, 0], 470); refresh(); }
  let farF: Far | null = null;
  function flyFar(g: Far) { focus = null; sel = null; farF = g; held = true; over = false; flyTo(g.pp, g.r * 1.6); const p = PHI[g.ph!];
    card.hidden = false; card.innerHTML = `<button class="x">Close</button><p style="letter-spacing:.06em">FAR GALAXY</p><b class="t">${pnum(p.id)} ${esc(p.n)}</b><p>${esc(p.f)}</p><p>Real example: <span>${esc(p.ex)}</span>${p.k === "hypo" ? " (not yet seen in space)" : ""}</p><p><button class="go">Back to your galaxy</button></p>`;
    (card.querySelector(".x") as HTMLElement).onclick = () => { card.hidden = true; }; (card.querySelector(".go") as HTMLElement).onclick = galaxy; refresh(); }
  function goPlan(p: P) { if (!p.sys) return; select(p); }
  const look = (pt: number) => { const t = focus ? focus.pos : [0, 0, 0] as V3; flyTo(t, focus ? Math.max(70, focus.R * 3.4) : 470, pt); };
  btn("top").onclick = () => look(-Math.PI / 2 + 0.001); btn("side").onclick = () => look(-0.08); btn("bottom").onclick = () => look(Math.PI / 2 - 0.001);
  btn("pause").onclick = () => setPause(!paused); btn("galaxy").onclick = galaxy;
  btn("far").setAttribute("aria-pressed", "true"); btn("far").onclick = () => { farOn = !farOn; btn("far").setAttribute("aria-pressed", String(farOn)); };
  const setView = (v: "status" | "project") => { view = v; try { localStorage.setItem("aad.galaxy.view", v); } catch { /* none */ } focus = null; sel = null; card.hidden = true; build(); flyTo([0, 0, 0], 470); };
  btn("status").onclick = () => setView("status"); btn("project").onclick = () => setView("project");
  btn("tags").onclick = () => setMode(mode === "all" ? "alerts" : mode === "alerts" ? "off" : "all");
  btn("panels").onclick = () => { panels = !panels; btn("panels").setAttribute("aria-pressed", String(panels)); root.querySelectorAll<HTMLElement>(".gx-hud").forEach((h) => (h.hidden = !panels)); };
  function sysCard(s: Sys) {
    sel = null; card.hidden = false;
    card.innerHTML = `<button class="x">Close</button><p style="color:${s.col};letter-spacing:.06em">${esc(s.label.toUpperCase())} SYSTEM</p><b class="t">${PHI[s.ph].n}</b>
     <p>${view === "status" ? esc(PICK_WHY[s.key]) : "Its centre shows the project now: " + esc(PROJ_WHY[s.ph] ?? "")}</p><p>Plans <span>${s.list.length}</span>, agents <span>${s.agents}</span>, at work now <span>${s.liveN}</span>, runs in the last hour <span>${s.runs1h}</span>${s.held ? `, <span class="gx-st">HOLD ${s.held}</span>` : ""}</p>
     ${s.projId ? `<p><button class="go" data-b="${esc(s.projId)}">Walk into the building</button></p>` : ""}
     <h4>Planets, inner orbit first</h4>${s.rings.map((rg) => `<p>${esc(view === "status" ? codeOf[rg.k] ?? rg.k : rg.k.toUpperCase())} orbit, ${rg.n}</p>` + s.list.filter((p) => p.orb === rg.r).map((p) => `<button class="pl" data-id="${p.id}" style="--pc:${PC(p.pi)}">${p.cs} ${esc(p.sh)}</button>`).join("")).join("")}`;
    (card.querySelector(".x") as HTMLElement).onclick = () => { card.hidden = true; };
    card.querySelectorAll<HTMLElement>(".pl").forEach((b) => (b.onclick = () => select(plans.find((p) => p.id === b.dataset.id)!)));
    card.querySelector<HTMLElement>(".go")?.addEventListener("click", () => hooks.openBuilding(s.projId!));
  }
  let cardGL: ReturnType<typeof planetGL> | null = null;
  function select(p: P) {
    if (!p.sys) return; focus = p.sys; sel = p; held = true; over = false;
    const ag = p.agents.slice(0, 8), live = p.agents.filter((a) => a.live).length;
    card.innerHTML = `<button class="x">Close</button><canvas width="280" height="280"></canvas><p>${p.cs} · ${esc(p.proj)}</p><b class="t">${esc(p.t)}</b>
     <p>Status <span style="color:${STC[p.state]}">${p.state}</span>, version <span>v${esc(p.v)}</span>, steps done <span>${p.sdone}</span></p>
     <p><button class="go">Open the floor</button></p>
     <h4>Agents (moons): ${p.nAgents}, at work now ${live}</h4>${ag.map((a) => `<div class="ag"><span>${a.live ? '<b class="lv">● </b>' : ""}${esc(a.t)}</span><span>${plu(a.runs, "run")}, ${a.m < 60 ? a.m + " min" : a.m < 2880 ? Math.floor(a.m / 60) + " h" : Math.floor(a.m / 1440) + " d"}</span></div>`).join("")}${p.nAgents > ag.length ? `<p>and ${p.nAgents - ag.length} more</p>` : ""}
     <h4>Runs (sparks): ${p.runs}, last 24 h ${p.r24}, last hour ${p.r1h}</h4>
     ${p.held.map((w) => `<p><span class="gx-st">HOLD</span> ${esc(w.t)}</p>`).join("")}
     <p><button class="pin">${pinned.has(p.id) ? "Unpin tag" : "Pin tag"}</button> <button class="hide">${hiddenT.has(p.id) ? "Show tag" : "Hide tag"}</button></p>`;
    card.hidden = false;
    (card.querySelector(".x") as HTMLElement).onclick = () => { sel = null; card.hidden = true; refresh(); };
    (card.querySelector(".go") as HTMLElement).onclick = () => hooks.openFloor(p.projId, p.id);
    (card.querySelector(".pin") as HTMLElement).onclick = (e) => { pinned.has(p.id) ? pinned.delete(p.id) : pinned.add(p.id); (e.target as HTMLElement).textContent = pinned.has(p.id) ? "Unpin tag" : "Pin tag"; refresh(); };
    (card.querySelector(".hide") as HTMLElement).onclick = (e) => { hiddenT.has(p.id) ? hiddenT.delete(p.id) : hiddenT.add(p.id); (e.target as HTMLElement).textContent = hiddenT.has(p.id) ? "Show tag" : "Hide tag"; refresh(); };
    if (cardGL) cardGL.gl.getExtension("WEBGL_lose_context")?.loseContext(); cardGL = planetGL(card.querySelector("canvas")!);
    const me = cardGL; const dl = () => { if (sel !== p || cardGL !== me || gone) return; me.draw([{ sx: 140, sy: 140, sr: p.kind === 3 ? 56 : 92, z: 0, kind: p.kind, seed: p.seed, L: [0.7, 0.35, 0.6], glow: 0.4, fade: 1 }], performance.now() / 1000); setTimeout(dl, 60); }; dl();
    flyTo(p.wp, Math.max(28, p.sys.R * 1.6)); refresh();
  }
  // ---------- input: Drone movement and the Navigator panel (the owner's picks B and D, 2026-12-17: "I want B and D with option D is
  // default hide and if wanted then click the button and the panel will shoot out at the side like the  control panel in a space ship")
  // Drone: arrows rise, fall and turn; W A S D fly level with the disk; R F tilt; the horizon stays level. No collision: nothing slows
  // you near a planet ("we don't need the collision here"); holding a move key speeds up, Shift 4 times.
  const keys = new Set<string>();
  const ax = { lx: 0, ly: 0, rx: 0, ry: 0 }; // the two touch sticks, -1 to 1
  let V: V3 = [0, 0, 0], holdT = 0, mapFar = false, over = false, navOpen = false;
  const mine = () => { C.goal = null; held = false; };
  const FLY = ["w", "a", "s", "d", "r", "f", "arrowup", "arrowdown", "arrowleft", "arrowright", "shift"];
  const onScene = (e: KeyboardEvent) => { const el = e.target as HTMLElement | null; return !e.defaultPrevented && (!el || el === document.body || (root.contains(el) && !/^(BUTTON|A)$/.test(el.tagName))); };
  const planetsOf = (s: Sys) => [...s.list].sort((a, b) => a.orb - b.orb || a.a0 - b.a0);
  const farList = () => far.filter((g) => g.ph);
  const inSys = () => !!focus && held && !sel;
  function overview() { focus = null; sel = null; farF = null; held = false; mapFar = true; card.hidden = true; flyTo([0, 0, 0], 16000, -0.6); over = true; refresh(); }
  function navStep(d: number) {
    if (sel && focus) { const L = planetsOf(focus), i = L.indexOf(sel); select(L[(i + d + L.length) % L.length]); }
    else if (farF || over) { const L = farList(), i = farF ? L.indexOf(farF) : d > 0 ? -1 : 0; flyFar(L[(i + d + L.length) % L.length]); }
    else { const i = focus ? systems.indexOf(focus) : d > 0 ? -1 : 0; fly(systems[(i + d + systems.length) % systems.length]); }
  }
  function navIn() {
    if (sel) return; if (over || farF) { mapFar = false; galaxy(); return; } if (inSys()) { const L = planetsOf(focus!); if (L[0]) select(L[0]); return; }
    let b: Sys | undefined = systems[0], bd = 1e9; for (const s of systems) { if (s.z <= 0) continue; const d = Math.hypot(s.x - cx(), s.y - H / 2); if (d < bd) { bd = d; b = s; } } if (b) fly(b);
  }
  function navOut() { if (sel && focus) fly(focus); else if (inSys()) galaxy(); else overview(); }
  const navW = q<HTMLElement>(".gx-navw"), navP = q<HTMLElement>(".gx-nav"), navTab = q<HTMLButtonElement>(".gx-navtab");
  let navH = 0;
  function setNav(v: boolean) {
    navOpen = v; root.dataset.nav = v ? "open" : "closed"; navTab.setAttribute("aria-expanded", String(v)); navTab.querySelector("b")!.textContent = v ? "◂" : "▸";
    navP.inert = !v; navH = v ? navP.offsetHeight : 0;
  }
  navTab.onclick = () => setNav(!navOpen); q<HTMLElement>('.gx-nav [data-a="close"]').onclick = () => setNav(false); setNav(false);
  const kd = (e: KeyboardEvent) => {
    if (!plainKeyFor(e, root)) return; const k = e.key.toLowerCase();
    if (FLY.includes(k)) { keys.add(k); if (k !== "shift") { mine(); e.preventDefault(); } return; }
    if (k === "m") setNav(!navOpen); else if (k === "q") navStep(-1); else if (k === "e") navStep(1);
    else if (k === "enter" && onScene(e)) navIn(); else if (k === "backspace" && onScene(e)) navOut();
    else if (/^[1-9]$/.test(k) && systems[+k - 1]) fly(systems[+k - 1]); else if (k === "pageup") btn("top").click(); else if (k === "pagedown") btn("bottom").click(); else if (k === "home") { mapFar = false; galaxy(); }
    else if (k === "escape") { if (sel) { sel = null; card.hidden = true; refresh(); } else galaxy(); } else if (k === "t") btn("tags").click(); else if (k === "v") setView(view === "status" ? "project" : "status"); else if (k === " " && e.target === document.body) setPause(!paused); else return;
    e.preventDefault();
  };
  const ku = (e: KeyboardEvent) => keys.delete(e.key.toLowerCase());
  const blur = () => keys.clear();
  document.addEventListener("keydown", kd); document.addEventListener("keyup", ku); window.addEventListener("blur", blur);
  const pts = new Map<number, [number, number]>(); let drag: { moved: number; d0: number; mid: [number, number] } | null = null;
  const two = () => { const a = [...pts.values()]; return { d: Math.hypot(a[0][0] - a[1][0], a[0][1] - a[1][1]), m: [(a[0][0] + a[1][0]) / 2, (a[0][1] + a[1][1]) / 2] as [number, number] }; };
  // speed: by the distance to the nearest system centre or far galaxy, or the home disk's edge when outside it; never under 30 a second
  // (it was 8 anywhere inside the disk: the disk's edge counted as a negative distance)
  const speed = () => { let d = 1e9; for (const s of systems) d = Math.min(d, Math.hypot(...sub(s.pos, C.p))); for (const g of far) d = Math.min(d, Math.hypot(...sub(g.c, C.p)) - g.r);
    const hd = Math.hypot(...C.p) - HR; if (hd > 0) d = Math.min(d, hd); return Math.max(30, Math.min(4000, d * 0.9)); };
  pl.addEventListener("pointerdown", (e) => { pl.setPointerCapture(e.pointerId); pts.set(e.pointerId, [e.clientX, e.clientY]); const t = pts.size === 2 ? two() : null; drag = { moved: 0, d0: t?.d ?? 0, mid: t?.m ?? [0, 0] }; });
  pl.addEventListener("pointermove", (e) => {
    if (!drag || !pts.has(e.pointerId)) return; const was = pts.get(e.pointerId)!; const dx = e.clientX - was[0], dy = e.clientY - was[1]; pts.set(e.pointerId, [e.clientX, e.clientY]);
    if (pts.size === 2) { const t = two(); mine(); const s = speed();
      if (drag.d0) C.p = add(C.p, mul(fw, (t.d - drag.d0) * s * 0.012)); // pinch: fly forward and back
      C.p = add(add(C.p, mul(rt, -(t.m[0] - drag.mid[0]) * s * 0.006)), [0, (t.m[1] - drag.mid[1]) * s * 0.006, 0]); // two fingers: slide, up and down straight off the disk
      drag.d0 = t.d; drag.mid = t.m; drag.moved = 99; return; }
    drag.moved += Math.abs(dx) + Math.abs(dy); if (drag.moved < 6) return; mine();
    C.yaw -= dx * 0.004; C.pitch = Math.max(-1.48, Math.min(1.48, C.pitch - dy * 0.004)); // look round; the horizon stays level
  });
  const upE = (e: PointerEvent) => { pts.delete(e.pointerId); if (drag && drag.moved < 6 && pts.size === 0) pick(e); if (pts.size === 0) drag = null; };
  pl.addEventListener("pointerup", upE); pl.addEventListener("pointercancel", (e) => { pts.delete(e.pointerId); drag = null; });
  const wheel = (e: WheelEvent) => { e.preventDefault(); mine(); C.p = add(C.p, mul(fw, -e.deltaY * speed() * 0.004)); };
  pl.addEventListener("wheel", wheel, { passive: false });
  // touch sticks: left rises, falls and turns; right flies
  root.querySelectorAll<HTMLElement>(".gx-stick").forEach((st) => { const knob = st.querySelector("i") as HTMLElement, left = st.dataset.s === "l"; let id = -1;
    const setV = (x: number, y: number) => { if (left) { ax.lx = x; ax.ly = y; } else { ax.rx = x; ax.ry = y; } knob.style.transform = `translate(${x * 30}px,${y * 30}px)`; };
    const mv = (e: PointerEvent) => { const r = st.getBoundingClientRect(); let x = (e.clientX - r.left - r.width / 2) / 40, y = (e.clientY - r.top - r.height / 2) / 40; const l = Math.hypot(x, y); if (l > 1) { x /= l; y /= l; } setV(x, y); };
    st.addEventListener("pointerdown", (e) => { id = e.pointerId; st.setPointerCapture(id); mv(e); e.preventDefault(); });
    st.addEventListener("pointermove", (e) => { if (e.pointerId === id) mv(e); });
    const end = (e: PointerEvent) => { if (e.pointerId === id) { id = -1; setV(0, 0); } }; st.addEventListener("pointerup", end); st.addEventListener("pointercancel", end); });
  // the Navigator panel: map (top view and height strip), compass, Prev Next In Out
  const mapc = q<HTMLCanvasElement>(".gx-mapc"), mc = mapc.getContext("2d")!, giz = q<HTMLCanvasElement>(".gx-giz"), gz = giz.getContext("2d")!, hud = q<HTMLElement>(".gx-mvhud"), lvEl = q<HTMLElement>(".gx-nav-lv");
  let dots: { x: number; y: number; go: () => void }[] = [], ends: { x: number; y: number; a: V3; n: string }[] = [], hudT = "", lvT = "";
  const nearest = <T extends { x: number; y: number }>(L: T[], e: PointerEvent, el: HTMLElement, lim: number): T | null => { const r = el.getBoundingClientRect(), x = e.clientX - r.left, y = e.clientY - r.top; let b: T | null = null, bd = lim; for (const d of L) { const dd = Math.hypot(d.x - x, d.y - y); if (dd < bd) { bd = dd; b = d; } } return b; };
  mapc.addEventListener("pointerdown", (e) => { nearest(dots, e, mapc, 16)?.go(); });
  giz.addEventListener("pointerdown", (e) => { const p = nearest(ends, e, giz, 18); if (!p) return; // look at what is in focus from that side
    const t: V3 = sel ? sel.wp : focus ? focus.pos : farF ? farF.pp : add(C.p, mul(fw, 120)), dist = sel ? Math.max(28, sel.sys!.R * 1.6) : focus ? Math.max(70, focus.R * 3.4) : farF ? farF.r * 1.6 : 120;
    held = !!(focus || farF); if (sel) { sel = null; card.hidden = true; refresh(); }
    if (p.a[1]) flyTo(t, dist, p.a[1] > 0 ? -1.48 : 1.48); else flyTo(t, dist, -0.08, p.a); });
  const nb = (a: string) => q<HTMLButtonElement>(`.gx-nav [data-a="${a}"]`);
  nb("prev").onclick = () => navStep(-1); nb("next").onclick = () => navStep(1); nb("in").onclick = navIn; nb("out").onclick = navOut; nb("scale").onclick = () => { mapFar = !mapFar; };
  const fit = (c: HTMLCanvasElement, x: CanvasRenderingContext2D) => { const w = c.clientWidth, h = c.clientHeight; if (!w) return null; if (c.width !== Math.round(w * DPR) || c.height !== Math.round(h * DPR)) { c.width = Math.round(w * DPR); c.height = Math.round(h * DPR); } x.setTransform(DPR, 0, 0, DPR, 0, 0); x.clearRect(0, 0, w, h); return [w, h]; };
  const deg = (r: number) => Math.round(r * 180 / Math.PI), sgn = (n: number) => (n > 0 ? "+" : "") + Math.round(n);
  function drawMove() {
    const hdg = (deg(Math.atan2(fw[0], fw[2])) + 360) % 360;
    const tx = `HEIGHT <b>${sgn(C.p[1])}</b> <span class="w">${C.p[1] >= 0 ? "above" : "below"} the disk </span>· HEADING <b>${hdg}°</b> · TILT <b>${sgn(deg(Math.asin(fw[1])))}°</b><span class="s"> · SPEED <b>${Math.round(Math.hypot(...V))}</b></span>`;
    if (tx !== hudT) { hudT = tx; hud.innerHTML = tx; }
    if (!navOpen) return;
    const L = sel && focus ? planetsOf(focus) : [];
    const lv = sel ? `PLANET <b>${sel.cs}</b> · ${L.indexOf(sel) + 1} of ${L.length}` : inSys() ? `SYSTEM <b>${esc(focus!.label.toUpperCase())}</b> · ${systems.indexOf(focus!) + 1} of ${systems.length}` : farF ? `FAR GALAXY <b>${pnum(farF.ph!)}</b> · ${farList().indexOf(farF) + 1} of 31` : over ? "<b>SUPERCLUSTER</b>" : `<b>GALAXY</b> · ${systems.length} systems`;
    if (lv !== lvT) { lvT = lv; lvEl.innerHTML = lv; }
    const sz = fit(mapc, mc); if (sz) { const [w, h] = sz, c = mc, sw = 26, S = Math.min(w - sw - 6, h), R = mapFar ? 11000 : 400, RY = mapFar ? 5200 : 150, mid = S / 2, sx = S + 6 + sw / 2;
      const cl = (v: number) => Math.max(-1, Math.min(1, v)), X = (v: number) => mid + cl(v / R) * (mid - 7), Y = (v: number) => mid + cl(v / R) * (mid - 7), HY = (v: number) => h / 2 - cl(v / RY) * (h / 2 - 8);
      dots = []; nb("scale").textContent = mapFar ? "Map: far" : "Map: home";
      c.fillStyle = "rgba(0,4,12,.6)"; c.fillRect(0, 0, S, S); c.fillRect(S + 6, 0, sw, h); c.strokeStyle = "rgba(111,231,255,.4)"; c.lineWidth = 1; c.strokeRect(0.5, 0.5, S - 1, S - 1); c.strokeRect(S + 6.5, 0.5, sw - 1, h - 1);
      c.strokeStyle = "rgba(111,231,255,.12)"; c.beginPath(); for (let i = 1; i < 4; i++) { c.moveTo(S * i / 4, 0); c.lineTo(S * i / 4, S); c.moveTo(0, S * i / 4); c.lineTo(S, S * i / 4); } c.stroke();
      c.strokeStyle = "rgba(111,231,255,.4)"; c.beginPath(); c.arc(mid, mid, Math.max(2, HR / R * (mid - 7)), 0, 7); c.moveTo(S + 6, h / 2); c.lineTo(S + 6 + sw, h / 2); c.stroke();
      if (mapFar) { for (const g of far) { const x = X(g.c[0]), y = Y(g.c[2]); c.fillStyle = g === farF ? "#6fe7ff" : g.ph ? "#e8f4ff" : "rgba(147,174,203,.55)"; const z = g === farF ? 6 : g.ph ? 4 : 3; c.fillRect(x - z / 2, y - z / 2, z, z);
          if (g.ph) { dots.push({ x, y, go: () => flyFar(g) }); c.fillRect(sx - 5, HY(g.pp[1]) - 1, 10, 2); } }
        dots.push({ x: mid, y: mid, go: () => { mapFar = false; galaxy(); } }); }
      else systems.forEach((s, i) => { const x = X(s.pos[0]), y = Y(s.pos[2]), hy2 = HY(s.pos[1]); c.fillStyle = s.col; c.beginPath(); c.arc(x, y, 5, 0, 7); c.fill(); c.fillRect(sx - 8, hy2 - 1.5, 16, 3);
        if (s === focus) { c.strokeStyle = "#fff"; c.beginPath(); c.arc(x, y, 8.5, 0, 7); c.stroke(); c.strokeRect(sx - 10.5, hy2 - 4, 21, 8); }
        c.fillStyle = "#fff"; c.font = "600 13px Bahnschrift, Tahoma, sans-serif"; c.fillText(String(i + 1), x + 8, y + 5); dots.push({ x, y, go: () => fly(s) }, { x: sx, y: hy2, go: () => fly(s) }); });
      const a = Math.atan2(fw[2], fw[0]); c.save(); c.translate(X(C.p[0]), Y(C.p[2])); c.rotate(a); c.fillStyle = "#6fe7ff"; c.beginPath(); c.moveTo(10, 0); c.lineTo(-5, -5.5); c.lineTo(-5, 5.5); c.closePath(); c.fill(); c.restore();
      const hy3 = HY(C.p[1]); c.fillStyle = "#6fe7ff"; c.beginPath(); c.moveTo(S + 6, hy3 - 5); c.lineTo(S + 13, hy3); c.lineTo(S + 6, hy3 + 5); c.closePath(); c.fill(); }
    const gs = fit(giz, gz); if (gs) { const w = gs[0], m = w / 2, Lg = m - 15, c = gz;
      const AX: [V3, string, string][] = [[[0, 1, 0], "U", "#6dffa6"], [[0, -1, 0], "D", "#2f9f67"], [[1, 0, 0], "E", "#ff8a7a"], [[-1, 0, 0], "W", "#c8685b"], [[0, 0, 1], "S", "#9fd4ff"], [[0, 0, -1], "N", "#5f9fd0"]];
      const e = AX.map(([a, n, col]) => ({ a, n, col, x: m + dot(a, rt) * Lg, y: m - dot(a, up) * Lg, z: dot(a, fw) })).sort((p, r) => r.z - p.z);
      c.fillStyle = "rgba(6,14,32,.7)"; c.beginPath(); c.arc(m, m, m - 1, 0, 7); c.fill(); c.strokeStyle = "rgba(111,231,255,.35)"; c.stroke(); c.font = "700 13px Bahnschrift, Tahoma, sans-serif"; c.textAlign = "center"; c.textBaseline = "middle";
      for (const p of e) { c.globalAlpha = p.z > 0.2 ? 0.6 : 1; c.strokeStyle = p.col; c.lineWidth = 2; c.beginPath(); c.moveTo(m, m); c.lineTo(p.x, p.y); c.stroke(); c.fillStyle = p.col; c.beginPath(); c.arc(p.x, p.y, 10.5, 0, 7); c.fill(); c.fillStyle = "#03101f"; c.fillText(p.n, p.x, p.y + 1); }
      c.globalAlpha = 1; c.textAlign = "left"; c.textBaseline = "alphabetic"; ends = e; }
  }
  function pick(e: PointerEvent) {
    const r = pl.getBoundingClientRect(), x = e.clientX - r.left, y = e.clientY - r.top; let b: { s?: Sys; p?: P } | null = null, bd = 1e9;
    // a ship or the Free work cloud under the tap opens its card
    { let fb: Fr | null = null, fd = 1e9; for (const f of [...[...ships.values()].map((sh) => sh.fr), cloud.fr]) { if (f.z <= 0.5) continue; const d = Math.hypot(f.x - x, f.y - y) - (f.kind === "cloud" ? Math.max(14, 16 * f.k) : 10); if (d < fd) { fd = d; fb = f; } } if (fb && fd < 12) { freeCard(fb); return; } }
    for (const s of systems) { if (s.z <= 0) continue; const d = Math.hypot(s.x - x, s.y - y) - Math.max(14, s.pr * 1.5); if (d < bd) { bd = d; b = { s }; } }
    for (const p of plans) { if (!p.sys || p.z <= 0 || p.r < 2) continue; const d = Math.hypot(p.x - x, p.y - y) - Math.max(6, p.r); if (d < bd + 8) { bd = d; b = { p }; } }
    if (b && bd < 18) { if (b.p) select(b.p); else if (b.s !== focus) fly(b.s!); else sysCard(b.s!); return; }
    if (farOn) { let fb: Far | null = null, fd = 1e9; for (const g of far) { if (!g.ph || g.z <= 0) continue; const d = Math.hypot(g.x - x, g.y - y); if (d < fd) { fd = d; fb = g; } } if (fb && fd < 24) flyFar(fb); }
  }
  // ---------- frame ----------
  let gone = false, raf = 0, lastNow = performance.now(), frames = 0, last = lastNow;
  const beamAxis = (s: Sys, t: number): V3 => { const sp = nrm([Math.sin(0.4), Math.cos(0.4), 0]); const m0 = nrm(crs(sp, [0, 0, 1])); const m1 = crs(sp, m0); const a = t * 2.6 + s.size;
    const bv = add(mul(sp, Math.cos(0.9)), mul(add(mul(m0, Math.cos(a)), mul(m1, Math.sin(a))), Math.sin(0.9))); return [dot(bv, rt), dot(bv, up), -dot(bv, fw)]; };
  const ringPath = (s: Sys, r: number, fn: (w: [number, number, number, number], i: number) => void) => { for (let i = 0; i <= 72; i++) { const a = i / 72 * Math.PI * 2; fn(proj(add(s.pos, [Math.cos(a) * r, 0, Math.sin(a) * r])), i); } };
  /** the Free work cloud (dust and comets, tails away from its centre) and the ships with their trails */
  function drawFree(t: number, dt: number) {
    const cp = proj(cloud.pos); cloud.fr.x = cp[0]; cloud.fr.y = cp[1]; cloud.fr.z = cp[2]; cloud.fr.k = cp[3];
    if (cp[2] > 0.5) {
      fxc.fillStyle = "rgba(255,211,77,.22)"; for (const d of DUST) { const q2 = proj(add(cloud.pos, d)); if (q2[2] > 0.5) fxc.fillRect(q2[0], q2[1], 1.4, 1.4); }
      const g = fxc.createRadialGradient(cp[0], cp[1], 0, cp[0], cp[1], Math.max(10, 14 * cp[3])); g.addColorStop(0, "rgba(255,226,140,.35)"); g.addColorStop(1, "rgba(255,226,140,0)"); fxc.fillStyle = g; fxc.beginPath(); fxc.arc(cp[0], cp[1], Math.max(10, 14 * cp[3]), 0, 7); fxc.fill();
      for (const c of comets) { const a = c.ph + (paused ? 0 : t * c.sp), P0 = add(cloud.pos, [Math.cos(a) * c.r, Math.sin(a) * c.r * c.inc, Math.sin(a) * c.r]); const hq = proj(P0); if (hq[2] <= 0.5) continue;
        const tl = proj(add(P0, mul(nrm(sub(P0, cloud.pos)), 3.2))); const gr = fxc.createLinearGradient(hq[0], hq[1], tl[0], tl[1]); gr.addColorStop(0, "rgba(220,240,255,.85)"); gr.addColorStop(1, "rgba(160,200,255,0)");
        fxc.strokeStyle = gr; fxc.lineWidth = Math.max(1.2, 0.5 * hq[3]); fxc.beginPath(); fxc.moveTo(hq[0], hq[1]); fxc.lineTo(tl[0], tl[1]); fxc.stroke();
        fxc.fillStyle = "#f4fbff"; fxc.shadowColor = "#bfe6ff"; fxc.shadowBlur = 6; fxc.beginPath(); fxc.arc(hq[0], hq[1], Math.max(1.6, 0.35 * hq[3]), 0, 7); fxc.fill(); fxc.shadowBlur = 0; }
    }
    for (const sh of [...ships.values()]) {
      let P0: V3, ahead: V3;
      if (sh.leave) { sh.leave.t += dt / 5; const w = Math.min(1, sh.leave.t), e = w * w * (3 - 2 * w); P0 = add(mul(sh.leave.from, 1 - e), mul(cloud.pos, e)); ahead = cloud.pos;
        if (w >= 1) { ships.delete(sh.f.id); buildTags(); refresh(); continue; } }
      else { if (!paused) sh.u += dt * sh.sp; P0 = shipAt(sh, sh.u); ahead = shipAt(sh, sh.u + 0.01); }
      sh.P = P0; sh.trail.push(P0); if (sh.trail.length > 28) sh.trail.shift();
      const pq = proj(P0); sh.fr.x = pq[0]; sh.fr.y = pq[1]; sh.fr.z = pq[2]; sh.fr.k = pq[3]; if (pq[2] <= 0.5) continue;
      fxc.lineWidth = 1.4; for (let i = 1; i < sh.trail.length; i++) { const a = proj(sh.trail[i - 1]), b = proj(sh.trail[i]); if (a[2] <= 0.5 || b[2] <= 0.5) continue; fxc.strokeStyle = `rgba(109,255,166,${0.5 * i / sh.trail.length})`; fxc.beginPath(); fxc.moveTo(a[0], a[1]); fxc.lineTo(b[0], b[1]); fxc.stroke(); }
      const aq = proj(ahead), ang = Math.atan2(aq[1] - pq[1], aq[0] - pq[0]), sz = Math.max(8, Math.min(18, 1.6 * pq[3]));
      fxc.save(); fxc.translate(pq[0], pq[1]); fxc.rotate(ang); fxc.shadowColor = "#6dffa6"; fxc.shadowBlur = 10;
      fxc.fillStyle = "#e9fff2"; fxc.beginPath(); fxc.moveTo(sz, 0); fxc.lineTo(-sz * 0.7, -sz * 0.55); fxc.lineTo(-sz * 0.35, 0); fxc.lineTo(-sz * 0.7, sz * 0.55); fxc.closePath(); fxc.fill();
      fxc.fillStyle = "#6dffa6"; fxc.beginPath(); fxc.arc(-sz * 0.45, 0, sz * 0.22 * (1 + 0.25 * Math.sin(t * 18)), 0, 7); fxc.fill(); fxc.restore();
    }
  }
  function frame(now: number) {
    if (gone) return;
    if (scenesHeld()) { lastNow = now; raf = requestAnimationFrame(frame); return; } // a full-screen view (the Total report) lies on top
    const dt = Math.min(0.05, (now - lastNow) / 1000); lastNow = now; if (!paused && !hover && !sel) simT += dt; const t = RM ? 20 : now / 1000; if (!paused && !sel) GA += dt * 0.004;
    for (const s of systems) { const c = Math.cos(GA), sn = Math.sin(GA); s.pos = [s.base[0] * c - s.base[2] * sn, s.base[1], s.base[0] * sn + s.base[2] * c]; }
    { const c = Math.cos(GA), sn = Math.sin(GA), b = cloud.base; cloud.pos = [b[0] * c - b[2] * sn, b[1], b[0] * sn + b[2] * c]; }
    // move (Drone): arrows rise, fall and turn; W A S D fly level with the disk; R F tilt; holding a move key speeds up (x3 after 1.4 s), Shift x4
    const K = (p: string, n: string) => (keys.has(p) ? 1 : 0) - (keys.has(n) ? 1 : 0);
    const tr = K("arrowleft", "arrowright") - ax.lx, tl = K("r", "f");
    if (tr) C.yaw += tr * 1.3 * dt; if (tl) C.pitch = Math.max(-1.48, Math.min(1.48, C.pitch + tl * 0.9 * dt));
    const fh: V3 = [Math.sin(C.yaw), 0, Math.cos(C.yaw)], rh: V3 = [-Math.cos(C.yaw), 0, Math.sin(C.yaw)];
    const mvv: V3 = add(add(mul(fh, K("w", "s") - ax.ry), mul(rh, K("d", "a") + ax.rx)), [0, K("arrowup", "arrowdown") - ax.ly, 0]);
    const going = Math.hypot(...mvv) > 0.02; if (going || tr || tl) mine();
    holdT = going ? holdT + dt : 0; const ramp = 1 + Math.min(2, holdT * holdT);
    if (C.goal) V = [0, 0, 0]; else { V = add(V, mul(sub(mul(mvv, speed() * ramp * (keys.has("shift") ? 4 : 1)), V), Math.min(1, dt * 8))); if (Math.hypot(...V) > 1e-3) C.p = add(C.p, mul(V, dt)); }
    if (C.goal) { const k = RM ? 1 : 0.06; C.p = add(C.p, mul(sub(C.goal.p, C.p), k)); C.yaw += (C.goal.yaw - C.yaw) * k; C.pitch += (C.goal.pitch - C.pitch) * k;
      if (Math.hypot(...sub(C.goal.p, C.p)) < 0.05 && Math.abs(C.goal.yaw - C.yaw) < 1e-3) C.goal = null; }
    // a picked planet: the camera keeps it in the middle as it moves on its orbit, until you move yourself
    if (sel && held && sel.wp) { const d = nrm(sub(sel.wp, C.p)), want = Math.max(28, sel.sys!.R * 1.6); const k = RM ? 1 : 0.08;
      C.p = add(C.p, mul(sub(add(sel.wp, mul(d, -want)), C.p), k)); C.yaw += (shortest(C.yaw, Math.atan2(d[0], d[2])) - C.yaw) * 0.15; C.pitch += (shortest(C.pitch, Math.asin(d[1])) - C.pitch) * 0.15; C.goal = null; }
    // the system you are near is the one in focus: its planets get the tags
    if (!sel && !held && !C.goal) { let best: Sys | null = null, bd = 1e9; for (const s of systems) { const d = Math.hypot(...sub(s.pos, C.p)) / s.R; if (d < 5 && d < bd) { bd = d; best = s; } } if (best !== focus) { focus = best; refresh(); } }
    setCam();
    bgl.uniform1f(B.u("T"), t); bgl.uniform1f(B.u("GA"), GA); bgl.drawArrays(bgl.TRIANGLE_STRIP, 0, 4);
    ox.setTransform(DPR, 0, 0, DPR, 0, 0); ox.clearRect(0, 0, W, H); fxc.setTransform(DPR, 0, 0, DPR, 0, 0); fxc.clearRect(0, 0, W, H);
    if (view === "status") { ox.setLineDash([3, 9]); ox.lineWidth = 1.2; ox.strokeStyle = "rgba(255,224,138,.4)"; ox.beginPath(); let st = false;
      for (const k of ["explore", "build", "verify", "remove", "optimize", "done"]) { const s = systems.find((x) => x.key === k); if (!s) continue; const p = proj(s.pos); if (p[2] <= 0) { st = false; continue; } if (st) ox.lineTo(p[0], p[1]); else ox.moveTo(p[0], p[1]); st = true; }
      ox.stroke(); ox.setLineDash([]); }
    let sysL = 1e9, sysR = -1e9; const phList: Sys[] = [];
    for (const s of systems) { const p = proj(s.pos); s.x = p[0]; s.y = p[1]; s.z = p[2]; s.k = p[3]; s.pr = s.size * p[3]; const near = s === focus; const fa = focus && !near ? 0.45 : 1;
      for (const rg of s.rings) { ox.beginPath(); let on = false;
        ringPath(s, rg.r, (w) => { if (w[2] <= 0) { on = false; return; } if (near) { sysL = Math.min(sysL, w[0]); sysR = Math.max(sysR, w[0]); } if (on) ox.lineTo(w[0], w[1]); else ox.moveTo(w[0], w[1]); on = true; });
        ox.strokeStyle = view === "status" ? PC(projNames.indexOf(rg.k)) : STC[rg.k]; ox.globalAlpha = (near ? 0.55 : 0.3) * fa; ox.setLineDash(near ? [6, 5] : [2, 6]); ox.lineWidth = near ? 1.3 : 1; ox.stroke(); }
      ox.setLineDash([]); ox.globalAlpha = 1; if (s.z > 0) phList.push(s); }
    if (!focus) { const vis = systems.filter((s) => s.z > 0); if (vis.length) { sysL = Math.min(...vis.map((s) => s.x)) - 30; sysR = Math.max(...vis.map((s) => s.x)) + 30; } }
    // far galaxies and their phenomena, then each system's centre: phenomenon pictures drawn into textures (phenomena.ts)
    pgl.bindFramebuffer(pgl.FRAMEBUFFER, null); pgl.viewport(0, 0, phc.width, phc.height); pgl.clearColor(0, 0, 0, 0); pgl.clear(pgl.COLOR_BUFFER_BIT);
    for (const id of new Set(phList.map((s) => s.ph))) PX.render("s:" + id, id, 256, t);
    if (farOn) { const t0 = performance.now(); for (let n = 0; n < 4 && performance.now() - t0 < 8; n++) { const g = far[farTurn++ % far.length]; if (g.ph) PX.render("f:" + g.ph, g.ph, 128, t); } }
    pgl.bindFramebuffer(pgl.FRAMEBUFFER, null); pgl.viewport(0, 0, phc.width, phc.height);
    if (farOn) { for (const g of far) { const p = proj(g.c); g.x = p[0]; g.y = p[1]; g.z = p[2]; g.k = p[3]; }
      FST.draw(C.p, fw, rt, up, W, H, cx(), H / 2 / FOV, DPR); pgl.blendFuncSeparate(pgl.ONE, pgl.ONE, pgl.ONE, pgl.ONE);
      for (const g of far) { if (!g.ph) continue; const p = proj(g.pp); g.x = p[0]; g.y = p[1]; g.z = p[2]; g.k = p[3]; if (g.z <= 1) continue; const sz = Math.max(10, g.r * 0.3 * p[3]) * DPR; PX.blit("f:" + g.ph, phc.width, phc.height, g.x * DPR, phc.height - g.y * DPR, sz, farF === g ? 1.2 : 1); } }
    for (const s of phList.sort((a, b) => b.z - a.z)) { const sz = Math.max(focus ? 26 : 30, s.size * 6 * s.k) * DPR; PX.blit("s:" + s.ph, phc.width, phc.height, s.x * DPR, phc.height - s.y * DPR, sz, focus && s !== focus ? 0.7 : 1); }
    const draw: Body[] = [];
    for (const p of plans) { const s = p.sys; if (!s) continue; const a = p.a0 + simT * SPD(p.orb, s.r0); const P0 = add(s.pos, [Math.cos(a) * p.orb, 0, Math.sin(a) * p.orb]); p.wp = P0; const pr = proj(P0);
      p.sx = pr[0] * DPR; p.sy = pr[1] * DPR; p.r = p.rad * pr[3]; p.sr = Math.max(0.8, p.r) * DPR; p.z = pr[2]; p.x = pr[0]; p.y = pr[1];
      if (p.z <= 0.5) continue;
      const Lw = nrm(sub(s.pos, P0)); p.L = [dot(Lw, rt), dot(Lw, up), -dot(Lw, fw)]; p.glow = p.live || p.r1h ? 0.9 + 0.3 * Math.sin(t * 2) : 0.2;
      p.fade = focus && s !== focus ? 0.55 : query && !match(p) ? 0.35 : 1;
      draw.push(p as unknown as Body);
      if (p.r > 5) p.agents.slice(0, 6).forEach((ag, i) => { const ma = t * (0.9 - i * 0.08) + i * 2.1 + p.seed, mr = p.rad * (1.9 + i * 0.42); const mq = proj(add(P0, [Math.cos(ma) * mr, Math.sin(ma) * mr * 0.35, Math.sin(ma) * mr]));
        if (mq[2] > 0.5) draw.push({ sx: mq[0] * DPR, sy: mq[1] * DPR, sr: Math.max(1.2, p.rad * 0.2 * mq[3]) * DPR, z: mq[2], kind: ag.live ? 2 : 5, seed: p.seed + i, L: p.L, glow: ag.live ? 1 : 0.1, fade: p.fade, moon: ag, x: mq[0], y: mq[1] }); }); }
    PG.draw(draw.sort((a, b) => b.z - a.z), t);
    for (const m2 of draw) if (m2.moon?.live) { fxc.strokeStyle = "#6dffa6"; fxc.lineWidth = 1.4; fxc.beginPath(); fxc.arc(m2.x!, m2.y!, m2.sr / DPR + 4, 0, 7); fxc.stroke(); }
    for (const p of plans) { if (!p.sys || p.r < 3 || p.z <= 0.5) continue; const n = Math.min(40, Math.ceil(p.runs / 5)); fxc.fillStyle = `rgba(160,220,255,${0.3 * p.fade})`;
      for (let i = 0; i < n; i++) { const ra = i * 2.399 + t * (0.25 + (i % 5) * 0.05), rr = p.r * (1.5 + (i % 7) * 0.13); fxc.fillRect(p.x + Math.cos(ra) * rr, p.y + Math.sin(ra) * rr * 0.45, 1.6, 1.6); }
      if (p.r1h) { fxc.fillStyle = "#bff6ff"; fxc.shadowColor = "#6fe7ff"; fxc.shadowBlur = 8; for (let i = 0; i < Math.min(12, p.r1h * 2); i++) { const ra = i * 1.7 + t * 2.2, rr = p.r * (1.35 + (i % 3) * 0.2); fxc.fillRect(p.x + Math.cos(ra) * rr - 1.5, p.y + Math.sin(ra) * rr * 0.45 - 1.5, 3, 3); } fxc.shadowBlur = 0; } }
    drawFree(t, dt);
    (window as unknown as { __gxRing: number }).__gxRing = 0;
    if (focus && focus.z > 0) { fxc.font = "600 13px Bahnschrift, Tahoma, sans-serif"; fxc.textAlign = "center"; const box: number[][] = [];
      focus.rings.forEach((rg, i) => { let lo: number[] | null = null; ringPath(focus!, rg.r, (w) => { if (w[2] > 0 && (!lo || (i % 2 ? w[0] < lo[0] : w[0] > lo[0]))) lo = w; }); if (!lo) return; const L0 = lo as number[];
        const tx = (view === "status" ? codeOf[rg.k] ?? rg.k : rg.k.toUpperCase()) + " " + rg.n, wd = fxc.measureText(tx).width + 10; const x = L0[0] - wd / 2; let y = L0[1] - 8, k2 = 0; const col = view === "status" ? PC(projNames.indexOf(rg.k)) : STC[rg.k];
        const hit = () => box.some((b) => x < b[0] + b[2] + 2 && b[0] < x + wd + 2 && y < b[1] + 19 && b[1] < y + 19); while (hit() && k2 < 40) { k2++; y = L0[1] - 8 + (k2 % 2 ? 1 : -1) * Math.ceil(k2 / 2) * 20; } box.push([x, y, wd]);
        fxc.fillStyle = "rgba(2,8,20,.85)"; fxc.fillRect(x, y, wd, 17); fxc.fillStyle = col; fxc.fillText(tx, x + wd / 2, y + 13); }); fxc.textAlign = "left"; }
    for (const tg of tags) { if (tg.sys) { tg.x = tg.sys.x; tg.y = tg.sys.y; tg.rr = Math.max(10, tg.sys.pr * 1.3); tg.vis = tg.sys.z > 0 && tg.sys.x > -50 && tg.sys.x < W + 50 && tg.sys.y > -50 && tg.sys.y < H + 50; }
      else if (tg.fr) { const f = tg.fr; tg.x = f.x; tg.y = f.y; tg.rr = f.kind === "cloud" ? Math.max(14, 16 * f.k) : 8; tg.vis = f.z > 0.5 && f.x > -50 && f.x < W + 50 && f.y > -50 && f.y < H + 50; }
      else if (tg.far) { const g = tg.far; tg.x = g.x; tg.y = g.y; tg.rr = Math.max(8, g.r * 0.3 * g.k); tg.vis = farOn && g.z > 1 && g.x > 0 && g.x < W && g.y > 0 && g.y < H; }
      else { const p = tg.plan!; tg.x = p.x; tg.y = p.y; tg.rr = p.r * (p.kind === 3 ? 1.5 : 1.1); tg.vis = !!p.sys && p.z > 0.5 && p.x > -50 && p.x < W + 50 && p.y > -50 && p.y < H + 50; } }
    layoutTags(cx(), sysL, sysR);
    if (sel && sel.z > 0) { ox.strokeStyle = "#6fe7ff"; ox.lineWidth = 1.5; ox.beginPath(); ox.arc(sel.x, sel.y, sel.r * (sel.kind === 3 ? 2.25 : 1.45) + 6, 0, 7); ox.stroke(); }
    drawMove();
    frames++; if (now - last > 1000) { const fps = Math.round(frames * 1000 / (now - last)); frames = 0; last = now; root.dataset.fps = String(fps); q<HTMLElement>(".gx-tcount").textContent = wide ? `${shown} shown, ${shortN} short` : ""; }
    raf = requestAnimationFrame(frame);
  }
  const ro = new ResizeObserver(() => { resize(); setCam(); }); ro.observe(root);
  // narrow: the cards stand on the view buttons and the sticks on the cards, however many rows each takes (office-galaxy.css)
  const foot = new ResizeObserver(() => { root.style.setProperty("--gx-ctl-h", q<HTMLElement>(".gx-ctl").offsetHeight + "px"); root.style.setProperty("--gx-chips-h", chips.offsetHeight + "px"); }); foot.observe(q(".gx-ctl")); foot.observe(chips);
  resize(); setCam(); load(data0); flyTo([0, 0, 0], 470); setMode("all");
  raf = requestAnimationFrame(frame);
  return {
    filterBox: () => q<HTMLElement>(".gx-filter"),
    setFilter: (pass: (p: GPlan) => boolean, take: ((text: string) => string) | null) => { passes = pass; typed = take; refresh(); },
    set: (d: GData) => load(d),
    stop: () => { gone = true; cancelAnimationFrame(raf); ro.disconnect(); foot.disconnect(); document.removeEventListener("keydown", kd); document.removeEventListener("keyup", ku); window.removeEventListener("blur", blur);
      for (const g of [bgl, pgl, PG.gl, cardGL?.gl]) g?.getExtension("WEBGL_lose_context")?.loseContext(); root.innerHTML = ""; },
    nav: (v?: boolean) => { if (v !== undefined) setNav(v); return navOpen; },
    cam: () => ({ p: [...C.p], f: [...fw], u: [...up], speed: Math.hypot(...V), base: speed(), over }), dots: () => dots.map((d) => [d.x, d.y]), ends: () => ends.map((e) => [e.n, e.x, e.y]),
    sys: () => systems.map((s) => ({ key: s.key, x: s.x, y: s.y, z: s.z, pos: s.pos, R: s.R })),
    state: () => ({ view, focus: focus?.key ?? null, sel: sel?.id ?? null, cam: C.p.map((v) => Math.round(v)), systems: systems.map((s) => [s.key, s.ph, s.list.length]), far: farF?.ph ?? null }),
    fly: (k: string) => { const s = systems.find((x) => x.key === k); if (s) fly(s); },
    select: (id: string) => { const p = plans.find((x) => x.id === id); if (p) select(p); },
    farStats: () => FST.stats,
    free: () => ({ ships: [...ships.values()].map((s) => ({ id: s.f.id, x: Math.round(s.fr.x), y: Math.round(s.fr.y), leaving: !!s.leave })), comets: comets.length, cloud: [Math.round(cloud.fr.x), Math.round(cloud.fr.y), Math.round(cloud.fr.z)] }),
    setView, galaxy, flyFar: (id: string) => { const g = far.find((x) => x.ph === id); if (g) flyFar(g); },
  };
}
export type Galaxy = ReturnType<typeof runGalaxy>;
