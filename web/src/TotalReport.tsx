// The Total report: every project and plan on one machine screen over the Office (the owner, 2026-12-31: "This total
// report view is missing so I want to add a new report view button, which will show up a screen like in warhammer 40k
// serect level when first scence receive mission, have the word appear on the screen and the progress bar running on
// screen, make me wow with this total report page and this page can select plan/project report details as change channel
// in the machine screen"; on the preview cc/dashboard/total-report/preview.html: "done then push", "D. Keep all 3 as a
// setting", "C. Both").
// Opening: the words type on, the bars fill per project, then the channel screen. Channels: 00 the total, 01.. the
// projects, 01.1.. a project's plans; a change is a static burst, a roll and the new number. Keys: Up/Down change channel,
// Right or Enter go in, Left or Esc go out (Esc on the total closes), numbers tune (5, 05, 5.2). Three looks, kept as a
// setting (localStorage aad.office.totallook): green phosphor (first), amber, red alert gothic.
// Data: the bridge's projectStatus of every project, read in one "many" per box (fs.ts projectStatuses), once on open and
// on Read again. Open it with the Office pane { kind: "total" } or openTotalReport() from anywhere in the page.
import { useEffect, useRef, useState } from "react";
import { projectStatuses } from "./fs";
import { demoSample, maskStatuses } from "./demoMask";
import { Popup } from "./Popup";
import { holdScenes } from "./office3d/hold";
import type { Project } from "./data";
import type { ProjectStatus } from "./ProjectReport";
import "./total-report.css";

/** the page-wide way in: anything (the report flight, a button) calls openTotalReport(); the Office opens its pane */
export const TOTAL_REPORT_EVENT = "aad:total-report";
export function openTotalReport() { window.dispatchEvent(new Event(TOTAL_REPORT_EVENT)); }
export function onTotalReport(cb: () => void): () => void { window.addEventListener(TOTAL_REPORT_EVENT, cb); return () => window.removeEventListener(TOTAL_REPORT_EVENT, cb); }

// the 4th look, Plain panel: the report part of fork PR #17 by thinhdangst (its OverallReport: number tiles, then a row per
// project that opens that project), in the dashboard's own dark panel colours, with no machine screen (the owner,
// 2026-12-31, on the preview: "push it and create PR to target hpdkhoast")
export type Look = "green" | "amber" | "red" | "plain";
export const LOOKS: [Look, string][] = [["green", "Green phosphor"], ["amber", "Amber"], ["red", "Red alert gothic"], ["plain", "Plain panel"]];
const LOOK_KEY = "aad.office.totallook";
export function savedLook(): Look { try { const v = localStorage.getItem(LOOK_KEY); return v === "amber" || v === "red" || v === "plain" ? v : "green"; } catch { return "green"; } }

type Step = ProjectStatus["plans"][number]["steps"][number];
/** one project on the screen: its status, every step of its open plans, its latest work */
export type TrProject = ProjectStatus & { steps: Step[]; lastWork: string };
const sum = (a: number[]) => a.reduce((x, y) => x + y, 0);
const cnt = (steps: Step[], st: string) => steps.filter((s) => s.state === st).length;

/** the projects in the report's order: a run at work first, then waiting cards, then the latest work */
export function trOrder(list: ProjectStatus[]): TrProject[] {
  const out = list.map((p) => {
    const lastWork = [p.newest?.at ?? "", ...p.plans.map((x) => x.updated ?? "")].reduce((a, b) => (b > a ? b : a), "");
    return { ...p, steps: p.plans.flatMap((x) => x.steps), lastWork };
  });
  return out.sort((a, b) => Number(b.live.length > 0) - Number(a.live.length > 0) || b.waits.length - a.waits.length || b.lastWork.localeCompare(a.lastWork));
}
export function trTotals(P: TrProject[]) {
  return { projects: P.length, plans: sum(P.map((p) => p.plans.length)), steps: sum(P.map((p) => p.steps.length)), done: sum(P.map((p) => cnt(p.steps, "done"))),
    sfail: sum(P.map((p) => cnt(p.steps, "failed"))), live: sum(P.map((p) => p.live.length)), waits: sum(P.map((p) => p.waits.length)),
    f24: sum(P.map((p) => p.runs24.failed ?? 0)), r24: sum(P.map((p) => sum(Object.values(p.runs24)))) };
}
/** the written report's lines by their first word, as the project report panel folds them */
export function trGroups(text: string | undefined): [string, string[]][] {
  const g: Record<string, string[]> = { "Waits for you": [], Open: [], Done: [], Notes: [] };
  for (const raw of String(text ?? "").split("\n")) {
    const s = raw.trim().replace(/^[-*]\s+/, "");
    if (!s) continue;
    const m = s.match(/^(Waits for you|Waits for the owner|Open|Done|Note|Notes)\s*:\s*(.*)$/i);
    if (m) g[/^wait/i.test(m[1]) ? "Waits for you" : /^open/i.test(m[1]) ? "Open" : /^done/i.test(m[1]) ? "Done" : "Notes"].push(m[2]);
    else g.Notes.push(s);
  }
  return Object.entries(g).filter(([, v]) => v.length);
}
/** "05" "05.2" "00" for a place; null: no such channel */
export type Ch = { p: number | null; pl: number | null };
export function trParse(typed: string, P: TrProject[]): Ch | null {
  const m = typed.match(/^(\d+)(?:\.(\d+))?$/);
  if (!m) return null;
  const p = +m[1], k = m[2] ? +m[2] : null;
  if (p === 0 && k === null) return { p: null, pl: null };
  if (p < 1 || p > P.length) return null;
  if (k === null) return { p: p - 1, pl: null };
  return k >= 1 && k <= P[p - 1].plans.length ? { p: p - 1, pl: k - 1 } : null;
}

type Data = TrProject[] | "loading" | null;

export function TotalReport({ projects, onClose }: { projects: Project[] | null | undefined; onClose: () => void }) {
  const root = useRef<HTMLElement | null>(null);
  const engine = useRef<Machine | null>(null);
  const [look, setLook] = useState<Look>(savedLook);
  const [data, setData] = useState<Data>("loading");
  const [readN, setReadN] = useState(0);
  const ids = (projects ?? []).filter((p) => !p.archivedAt).map((p) => p.id).join(",");
  useEffect(() => {
    if (!projects) return;
    let live = true; setData("loading");
    const list = ids ? ids.split(",") : [];
    projectStatuses<ProjectStatus>(list).then((r) => { if (live) { const got = list.flatMap((id) => (r?.[id] ? [r[id]] : [])); setData(r ? trOrder(demoSample() ? maskStatuses(got) : got) : null); } }, () => live && setData(null));
    return () => { live = false; };
  }, [ids, readN, projects]);
  const closeRef = useRef(onClose); closeRef.current = onClose;
  useEffect(() => {
    const m = new Machine(root.current!, () => closeRef.current());
    engine.current = m; m.brief();
    return () => { m.destroy(); engine.current = null; };
  }, []);
  useEffect(() => { engine.current?.setData(data); }, [data]);
  useEffect(() => { engine.current?.rest(look === "plain"); }, [look]); // the machine sleeps (no opening, no keys) under the Plain panel
  useEffect(() => { holdScenes(true); return () => holdScenes(false); }, []); // the 3D scene under the view rests while it is open
  const pick = (l: Look) => { setLook(l); try { localStorage.setItem(LOOK_KEY, l); } catch { /* no storage */ } engine.current?.burst(200); };
  return (
    // full screen over the Office, out of its stacking (portal); Escape is the engine's (one channel level out, close on 00)
    <Popup className="tr" data-look={look} boxRef={root} label="Total report" modal portal focus="box" onClose={onClose} data-total-report="">
      <header className="tr-top">
        <button className="tr-btn" data-act="close" onClick={onClose} title="Back to the Office (Esc on channel 00)">‹ Back</button>
        <h1>Total report</h1>
        <span className="tr-seg" role="group" aria-label="Look">
          {LOOKS.map(([k, name]) => <button key={k} data-look={k} aria-pressed={look === k} onClick={() => pick(k)}>{name}</button>)}
        </span>
        {look !== "plain" && <button className="tr-btn" data-act="replay" onClick={() => engine.current?.brief()}>Replay the opening</button>}
        <button className="tr-btn" data-act="read" onClick={() => setReadN((n) => n + 1)} title="Read every project's status again">Read again</button>
      </header>
      <div className="tr-machine">
        <div className="tr-case">
          <span className="tr-rivet" style={{ left: 8, top: 8 }} /><span className="tr-rivet" style={{ right: 8, top: 8 }} />
          <span className="tr-rivet" style={{ left: 8, bottom: 8 }} /><span className="tr-rivet" style={{ right: 8, bottom: 8 }} />
          <div className="tr-crest" aria-hidden="true"><Cog /><span><span className="tr-desk-only">Machine screen · </span>Total report</span><Cog /></div>
          <div className="tr-screen" data-screen="">
            <div className="tr-content" data-content="" aria-live="polite" />
            <div className="tr-lines" /><div className="tr-band" /><div className="tr-flick" /><div className="tr-vig" />
            <canvas data-noise="" width={128} height={72} aria-hidden="true" /><div className="tr-pflash" />
            <button className="tr-btn tr-skip" data-act="skip">Skip ▸ (any key or tap)</button>
          </div>
        </div>
        <aside className="tr-side">
          <div className="tr-remote">
            <svg className="tr-dial" data-dial="" viewBox="0 0 160 160" role="img" aria-label="Channel dial: the top half goes up, the bottom half down">
              <circle cx="80" cy="80" r="76" fill="var(--m2)" stroke="var(--m3)" strokeWidth="4" />
              <g>{Array.from({ length: 15 }, (_, k) => { const a = ((-140 + (280 * k) / 14) * Math.PI) / 180;
                return <line key={k} x1={80 + 62 * Math.sin(a)} y1={80 - 62 * Math.cos(a)} x2={80 + 72 * Math.sin(a)} y2={80 - 72 * Math.cos(a)} stroke="var(--dim)" strokeWidth="3" />; })}</g>
              <g className="tr-knob" data-knob=""><circle cx="80" cy="80" r="50" fill="var(--m1)" stroke="var(--edge)" strokeWidth="3" />
                <circle cx="80" cy="80" r="40" fill="none" stroke="var(--m3)" strokeWidth="2" strokeDasharray="4 5" />
                <rect x="76" y="32" width="8" height="30" rx="3" fill="var(--hot)" /></g>
            </svg>
            <div className="tr-keys">
              <button className="tr-btn" data-act="up" aria-label="Channel up">▲ CH</button><button className="tr-btn" data-act="down" aria-label="Channel down">▼ CH</button>
              <button className="tr-btn" data-act="out">‹ Back</button><button className="tr-btn" data-act="in">In ›</button>
            </div>
          </div>
          <nav className="tr-guide" data-guide="" aria-label="Channel guide" />
          <p className="tr-help tr-desk-only">Keys: ▲▼ change channel · → or Enter go in · ← or Esc go back · type a number (5, 05, 5.2) to tune · wheel on the dial</p>
        </aside>
      </div>
      {look === "plain" && <PlainReport data={data} />}
    </Popup>
  );
}
/** The Plain panel look (fork PR #17 by thinhdangst, OverallReport): all projects in five tiles, then the projects (at
 *  work first, then waiting, then newest; three, then All), a row opens that project's tiles, its cards waiting for you and
 *  its plans; ‹ Overall, ✕ or Esc goes back. The same read as the machine looks. */
function PlainReport({ data }: { data: Data }) {
  const [open, setOpen] = useState<string | null>(null), [all, setAll] = useState(false);
  const P = Array.isArray(data) ? data : [], p = open ? P.find((x) => x.project === open) : undefined;
  useEffect(() => { // Esc in a project goes back to all projects, before the view's own Esc closes it
    if (!p) return;
    const k = (e: KeyboardEvent) => { if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); setOpen(null); } };
    window.addEventListener("keydown", k, true); return () => window.removeEventListener("keydown", k, true);
  }, [p]);
  const Tiles = ({ plans, steps, live, f24, waits }: { plans: number; steps: Step[]; live: number; f24: number; waits: number }) => (
    <div className="tr-p-tiles"><PTile n={plans} label="plans" /><PTile n={steps.length ? `${cnt(steps, "done")}/${steps.length}` : "–"} label="steps done" />
      <PTile n={live} label="running" cls={live ? "now" : ""} /><PTile n={f24} label="failed 24 h" cls={f24 ? "bad" : ""} /><PTile n={waits} label="waiting for you" cls={waits ? "wait" : ""} /></div>);
  let body: React.ReactNode;
  if (data === "loading") body = <p className="tr-p-none">Reading the projects</p>;
  else if (!Array.isArray(data)) body = <p className="tr-p-none">No bridge answered. The report needs the bridge on.</p>;
  else if (p) { const f = p.runs24.failed ?? 0;
    body = <>
      <h2 className="tr-p-h"><span>Report of {p.name}<small>one project · from all projects</small></span>
        <span className="tr-p-hb"><button className="tr-p-back" onClick={() => setOpen(null)}>‹ Overall</button><button className="tr-p-x" aria-label="Back to all projects" onClick={() => setOpen(null)}>✕</button></span></h2>
      <div className="tr-p-part"><h4>Now</h4><Tiles plans={p.plans.length} steps={p.steps} live={p.live.length} f24={f} waits={p.waits.length} /></div>
      {p.waits.length > 0 && <div className="tr-p-part tr-p-wait"><h4>Waiting for you <em>{p.waits.length}</em></h4>
        {p.waits.map((w, i) => <div key={w.id ?? i} className="tr-p-line"><i className="tr-p-dot" /><span>{w.title || w.kind || "card"}</span></div>)}</div>}
      <div className="tr-p-part"><h4>Plans <em>{p.plans.length}</em></h4>
        {p.plans.length ? p.plans.map((x) => <div key={x.id} className="tr-p-line tr-p-plan"><span><b>{x.title || x.id}</b><span className="tr-p-m"><PBar steps={x.steps} /><span>{cnt(x.steps, "done")}/{x.steps.length} steps</span></span></span>
          <span className="tr-p-num">{(x.updated ?? "").slice(0, 10)}</span></div>) : <p className="tr-p-none">no plans</p>}</div>
    </>; }
  else { const T = trTotals(P);
    body = <>
      <h2 className="tr-p-h"><span>All projects <em>{P.length}</em></span></h2>
      <div className="tr-p-part"><h4>Now</h4><Tiles plans={T.plans} steps={P.flatMap((x) => x.steps)} live={T.live} f24={T.f24} waits={T.waits} /></div>
      <div className="tr-p-part"><h4>Projects <em>at work first, then waiting, then newest</em></h4>
        {(all ? P : P.slice(0, 3)).map((x) => { const f = x.runs24.failed ?? 0; return (
          <button key={x.project} className="tr-p-row" data-project={x.project} onClick={() => setOpen(x.project)}>
            <span className="tr-p-pt"><b>{x.name}</b></span><span className="tr-p-num">{x.steps.length ? `${cnt(x.steps, "done")}/${x.steps.length}` : "no steps"}</span>
            <span className="tr-p-m">{x.steps.length > 0 && <PBar steps={x.steps} />}<span>{x.plans.length} plan{x.plans.length === 1 ? "" : "s"}</span>
              {x.live.length > 0 && <span className="tr-p-at">● {x.live.length} running</span>}{f > 0 && <span className="tr-p-bad">{f} failed</span>}
              {x.waits.length > 0 && <span className="tr-p-wb">{x.waits.length} waiting for you</span>}</span></button>); })}
        {P.length > 3 && <button className="tr-p-more" onClick={() => setAll(!all)}>{all ? "Fewer" : `All ${P.length} projects`}</button>}</div>
    </>; }
  return <div className="tr-plain" data-plain={p ? "project" : "all"}><div className="tr-p-panel">{body}</div></div>;
}
const PTile = ({ n, label, cls = "" }: { n: number | string; label: string; cls?: string }) => <div className={"tr-p-tile" + (cls ? " tr-p-" + cls : "")}><b>{n}</b><span>{label}</span></div>;
const PBar = ({ steps }: { steps: Step[] }) => { const n = steps.length || 1;
  return <span className="tr-p-bar">{([["d", "done"], ["f", "failed"], ["n", "now"]] as const).map(([c, s]) => <i key={c} className={"tr-p-" + c} style={{ width: `${(cnt(steps, s) / n) * 100}%` }} />)}</span>; };

const Cog = () => (
  <svg viewBox="0 0 40 40"><path fill="var(--head)" d="M20 3l3 5 6-2 0 6 6 1-3 5 4 4-5 3 2 6-6 0-1 6-5-3-5 3-1-6-6 0 2-6-5-3 4-4-3-5 6-1 0-6 6 2z" />
    <circle cx="20" cy="20" r="6" fill="var(--m2)" /><circle cx="20" cy="20" r="2.5" fill="var(--head)" /></svg>
);

// ---------- the screen's engine: typing, bars, channels, static; it writes only inside its own root ----------
const esc = (s: unknown) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c] as string);
const pad = (n: number) => String(n).padStart(2, "0");
const label = (c: Ch) => (c.p === null ? "00" : c.pl === null ? pad(c.p + 1) : pad(c.p + 1) + "." + (c.pl + 1));
const goOf = (c: Ch) => (c.p === null ? "t" : c.pl === null ? "p" + c.p : "q" + c.p + "." + c.pl);
const parseGo = (s: string): Ch => { if (s === "t") return { p: null, pl: null }; if (s[0] === "p") return { p: +s.slice(1), pl: null }; const [a, b] = s.slice(1).split("."); return { p: +a, pl: +b }; };
function bar(steps: Step[], big = false) {
  const n = steps.length || 1, d = cnt(steps, "done") / n, nw = cnt(steps, "now") / n, f = cnt(steps, "failed") / n;
  return `<span class="tr-bar${big ? " tr-big" : ""}"><i class="tr-f" data-x="${d + nw + f}"></i><i class="tr-n" data-x="${d + nw}"></i><i class="tr-d" data-x="${d}"></i></span>`;
}
const tile = (n: number | string, lbl: string, cls = "") => `<div class="tr-tile${cls ? " tr-" + cls : ""}"><b>${esc(n)}</b><span>${lbl}</span></div>`;
const fold = (title: string, n: number | string, body: string, open = true) => `<details class="tr-f"${open ? " open" : ""}><summary>${title}<em>${esc(n)}</em></summary>${body}</details>`;
const agentsText = (a: Record<string, number>) => Object.entries(a).sort().map(([k, n]) => n + " " + k).join(" · ");

class Machine {
  private P: TrProject[] = [];
  private data: Data = "loading";
  private cur: Ch = { p: null, pl: null };
  private briefing = false;
  private timers: number[] = [];
  private gotData: (() => void)[] = [];
  private burstUntil = 0; private burstOn = false;
  private img: ImageData | null = null; private u32: Uint32Array | null = null;
  private typed = ""; private typedT = 0; private wheelT = 0;
  private nz: HTMLCanvasElement; private nctx: CanvasRenderingContext2D | null;
  private off: (() => void)[] = [];
  private alive = true;
  constructor(private root: HTMLElement, private close: () => void) {
    this.nz = this.q<HTMLCanvasElement>("[data-noise]"); this.nctx = this.nz.getContext("2d");
    const key = (e: KeyboardEvent) => this.key(e);
    window.addEventListener("keydown", key, true); this.off.push(() => window.removeEventListener("keydown", key, true));
    const click = (e: MouseEvent) => this.click(e);
    root.addEventListener("click", click); this.off.push(() => root.removeEventListener("click", click));
    const dial = this.q<SVGElement>("[data-dial]");
    const wheel = (e: WheelEvent) => { e.preventDefault(); if (this.briefing || performance.now() - this.wheelT < 250) return; this.wheelT = performance.now(); this.step(e.deltaY > 0 ? 1 : -1); };
    dial.addEventListener("wheel", wheel, { passive: false }); this.off.push(() => dial.removeEventListener("wheel", wheel));
    root.focus({ preventScroll: true });
  }
  private q<T extends Element>(s: string) { return this.root.querySelector(s) as T; }
  private get content() { return this.q<HTMLElement>("[data-content]"); }
  destroy() { this.alive = false; this.timers.forEach(clearTimeout); this.off.forEach((f) => f()); }
  setData(d: Data) {
    this.data = d; this.P = Array.isArray(d) ? d : [];
    if (d !== "loading") { const w = this.gotData; this.gotData = []; w.forEach((f) => f()); }
    if (this.briefing) { this.guide(); this.dial(); } // the channel guide fills while the opening plays
    if (!this.briefing && d !== "loading") { const ok = this.cur.p === null || (this.cur.p < this.P.length && (this.cur.pl === null || this.cur.pl < this.P[this.cur.p].plans.length));
      if (!ok) this.cur = { p: null, pl: null }; this.render(); }
  }
  private later(ms: number, f: () => void) { this.timers.push(window.setTimeout(f, ms)); }
  private wait(ms: number) { return new Promise<void>((r) => this.later(ms, r)); }
  private ready() { return this.data !== "loading" ? Promise.resolve() : new Promise<void>((r) => this.gotData.push(r)); }
  // the static burst of a channel change: a small canvas of noise, its grains kept square to the screen
  private sizeNoise() {
    if (!this.nctx) return;
    const r = this.q<HTMLElement>("[data-screen]").getBoundingClientRect();
    const h = Math.max(24, Math.min(720, Math.round((128 * r.height) / Math.max(1, r.width))));
    if (!this.img || this.img.height !== h) { this.nz.width = 128; this.nz.height = h; this.img = this.nctx.createImageData(128, h); this.u32 = new Uint32Array(this.img.data.buffer); }
  }
  private noiseFrame = (t: number) => {
    const left = this.burstUntil - t;
    if (!this.alive || left <= 0 || !this.img || !this.u32 || !this.nctx) { this.nz.style.opacity = "0"; this.burstOn = false; return; }
    const [r, g, b] = getComputedStyle(this.root).getPropertyValue("--noise").split(",").map(Number);
    const u = this.u32, w = 128;
    for (let i = 0; i < u.length; i++) { const v = Math.random(), k = v * v; u[i] = (255 << 24) | ((b * k) << 16) | ((g * k) << 8) | (r * k); }
    for (let y = 0; y < this.img.height; y += 9 + ((Math.random() * 14) | 0)) for (let x = 0; x < w; x++) u[y * w + x] = (255 << 24) | (b << 16) | (g << 8) | r;
    this.nctx.putImageData(this.img, 0, 0); this.nz.style.opacity = String(Math.min(1, left / 140)); requestAnimationFrame(this.noiseFrame);
  };
  burst(ms: number) { this.sizeNoise(); this.burstUntil = performance.now() + ms; if (!this.burstOn) { this.burstOn = true; requestAnimationFrame(this.noiseFrame); } }
  private fill(el: HTMLElement, delay = 0) {
    el.querySelectorAll<HTMLElement>(".tr-bar i").forEach((i) => { i.style.transitionDelay = delay + "ms"; const x = +(i.dataset.x ?? 0);
      requestAnimationFrame(() => requestAnimationFrame(() => { i.style.transform = `scaleX(${x})`; })); });
  }
  private count(el: HTMLElement, to: number, tail: string) {
    const t0 = performance.now();
    const f = (t: number) => { const k = Math.min(1, (t - t0) / 1000); el.textContent = Math.round(to * (1 - (1 - k) ** 3)) + tail; if (k < 1 && this.briefing && this.alive) requestAnimationFrame(f); else el.textContent = to + tail; };
    requestAnimationFrame(f);
  }
  private typeLine(box: HTMLElement, text: string, cls = "", speed = 22) {
    return new Promise<void>((res) => {
      const d = document.createElement("div"); d.className = "tr-tr-l" + (cls ? " tr-" + cls : ""); const c = document.createElement("span"); c.className = "tr-cur";
      const tx = document.createTextNode(""); d.append(tx, c); box.append(d); let i = 0;
      const tick = () => { if (!this.briefing) return res(); i = Math.min(text.length, i + 2); tx.data = text.slice(0, i); if (i < text.length) this.later(speed, tick); else { c.remove(); res(); } };
      tick();
    });
  }
  /** the opening: the words type on, the bars fill per project, then channel 00 */
  async brief() {
    this.timers.forEach(clearTimeout); this.timers = [];
    this.briefing = true; this.root.dataset.phase = "brief"; this.cur = { p: null, pl: null }; this.q<HTMLElement>("[data-act=skip]").hidden = false; this.guide(); this.dial();
    const scr = this.q<HTMLElement>("[data-screen]"); scr.classList.remove("tr-on"); void scr.offsetWidth; scr.classList.add("tr-on"); this.burst(450);
    const box = document.createElement("div"); box.className = "tr-brief"; this.content.replaceChildren(box);
    await this.wait(750);
    await this.typeLine(box, "+++ INCOMING TRANSMISSION +++", "sys");
    await this.typeLine(box, "+++ SOURCE: THE DASHBOARD BRIDGE +++", "sys");
    await this.typeLine(box, "+++ CLEARANCE: OWNER · LEVEL: TOTAL +++", "sys");
    if (!this.briefing) return;
    if (this.data === "loading") {
      const wait = document.createElement("div"); wait.className = "tr-l"; wait.innerHTML = `READING EVERY PROJECT<span class="tr-cur"></span>`; box.append(wait);
      await this.ready(); wait.remove(); if (!this.briefing) return;
    }
    if (!Array.isArray(this.data)) { await this.typeLine(box, "+++ NO BRIDGE ANSWERED · THE REPORT NEEDS THE BRIDGE ON · READ AGAIN WHEN IT IS +++", "sys"); this.end(); return; }
    const P = this.P, T = trTotals(P);
    const t = document.createElement("div"); t.className = "tr-title";
    t.innerHTML = `<span class="tr-g">${[..."Total Report"].map((ch, k) => `<i style="animation-delay:${k * 70}ms">${ch === " " ? "&nbsp;" : esc(ch)}</i>`).join("")}</span><div class="tr-rule" style="animation-delay:.6s"></div><span class="tr-c" style="animation-delay:.9s">of every project and plan</span>`;
    box.append(t); this.burst(160); await this.wait(1500);
    await this.typeLine(box, `${T.projects} PROJECTS · ${T.plans} OPEN PLANS · ${T.steps} STEPS`);
    await this.typeLine(box, `${T.live} AT WORK NOW · ${T.waits} WAIT FOR YOU · ${T.f24} RUNS FAILED IN 24 H`);
    if (!this.briefing) return;
    const all = document.createElement("div"); all.className = "tr-brow"; all.style.margin = "calc(var(--u) * .4) 0 calc(var(--u) * .5)";
    all.innerHTML = `<span class="tr-no">∑</span><span class="tr-nm">ALL STEPS</span>${bar(P.flatMap((p) => p.steps), true)}<span class="tr-num">0/${T.steps}</span>`;
    box.append(all); this.fill(all); this.count(all.querySelector(".tr-num") as HTMLElement, T.done, "/" + T.steps); await this.wait(500);
    const rows = document.createElement("div"); rows.className = "tr-brows"; box.append(rows);
    for (let i = 0; i < P.length && this.briefing; i++) {
      const p = P[i], r = document.createElement("div"); r.className = "tr-brow";
      r.innerHTML = `<span class="tr-no">${pad(i + 1)}</span><span class="tr-nm">${esc(p.name.toUpperCase())}</span>${p.steps.length ? bar(p.steps) : `<span class="tr-no">NO OPEN PLAN</span>`}<span class="tr-num">${p.steps.length ? "0/" + p.steps.length : "–"}</span>`;
      rows.append(r); this.fill(r); if (p.steps.length) this.count(r.querySelector(".tr-num") as HTMLElement, cnt(p.steps, "done"), "/" + p.steps.length); await this.wait(170);
    }
    await this.wait(900);
    await this.typeLine(box, "+++ BRIEFING ENDS · TUNING CHANNEL 00 +++", "sys");
    await this.wait(500);
    if (this.briefing) this.end();
  }
  private end() { if (!this.alive) return; this.briefing = false; this.root.dataset.phase = "channels"; this.timers.forEach(clearTimeout); this.timers = []; this.q<HTMLElement>("[data-act=skip]").hidden = true;
    if (this.data === "loading") { this.content.innerHTML = `<p class="tr-none">Reading every project<span class="tr-cur"></span></p>`; return; }
    this.tune({ p: null, pl: null }, true); }
  skip() { if (this.briefing) this.end(); }
  // ---- channels ----
  private crumbs() {
    const c = this.cur, a = [`<button data-go="t">CH 00 Total</button>`];
    if (c.p !== null) a.push(`<button data-go="p${c.p}">CH ${pad(c.p + 1)} ${esc(this.P[c.p].name)}</button>`);
    if (c.pl !== null) a.push(`<span>CH ${label(c)} plan</span>`);
    return `<div class="tr-crumbs">${a.join("<span>›</span>")}</div>`;
  }
  private viewTotal() {
    const P = this.P, T = trTotals(P), ago = this.ago;
    const rows = P.map((p, i) => { const f = p.runs24.failed ?? 0;
      return `<button class="tr-row" data-go="p${i}"><span class="tr-ch">CH ${pad(i + 1)}</span><span class="tr-t">${esc(p.name)}</span><span class="tr-num">${p.steps.length ? cnt(p.steps, "done") + "/" + p.steps.length : "–"}</span>
        <span class="tr-m">${p.steps.length ? bar(p.steps) : `<span>no open plan</span>`}<span>${p.plans.length} plans</span>${p.live.length ? `<span class="tr-at">● ${p.live.length} at work</span>` : ""}${p.waits.length ? `<span class="tr-wt">${p.waits.length} wait for you</span>` : ""}${f ? `<span class="tr-bd">${f} failed 24 h</span>` : ""}<span>last work ${ago(p.lastWork)}</span></span></button>`; }).join("");
    const where = (i: number, plan: string) => { const k = this.P[i].plans.findIndex((x) => x.id === plan); return k >= 0 ? { go: `q${i}.${k}`, ch: `${pad(i + 1)}.${k + 1}`, name: " › " + esc(this.P[i].plans[k].title) } : { go: `p${i}`, ch: pad(i + 1), name: "" }; };
    const waits = P.flatMap((p, i) => p.waits.map((w) => { const x = where(i, w.plan);
      return `<button class="tr-row" data-go="${x.go}"><span class="tr-ch">CH ${x.ch}</span><span class="tr-t tr-wt">${esc(w.title)}</span><span></span><span class="tr-m"><span>${esc(p.name)}${x.name} · ${esc(w.kind)}</span></span></button>`; })).join("");
    const live = P.flatMap((p, i) => p.live.map((l) => { const x = where(i, l.plan);
      return `<button class="tr-row" data-go="${x.go}"><span class="tr-ch">CH ${x.ch}</span><span class="tr-t tr-at">● ${esc(l.now || "at work, no headline yet")}</span><span></span><span class="tr-m"><span>${esc(p.name)}${x.name || " · work outside a plan"}</span></span></button>`; })).join("");
    return `<h2 class="tr-ch-title">Total Report</h2><p class="tr-sub">every project and plan · read ${esc(this.readAt())}</p>
      <div class="tr-tiles">${tile(T.projects, "projects")}${tile(T.plans, "open plans")}${tile(T.done + "/" + T.steps, "steps done")}${tile(T.live, "at work now", T.live ? "n" : "")}
      ${tile(T.waits, "wait for you", T.waits ? "w" : "")}${tile(T.f24, "runs failed 24 h", T.f24 ? "x" : "")}${tile(T.sfail, "steps failed", T.sfail ? "x" : "")}${tile(T.r24, "runs 24 h")}</div>
      ${bar(P.flatMap((p) => p.steps), true)}
      ${fold("Wait for you", T.waits, waits || `<p class="tr-none">nothing waits</p>`)}
      ${fold("At work now", T.live, live || `<p class="tr-none">no run at work</p>`)}
      ${fold("Projects", P.length + " · at work first, then waiting, then latest work", rows || `<p class="tr-none">no project yet</p>`)}`;
  }
  private viewProject(i: number) {
    const p = this.P[i], f = p.runs24.failed ?? 0, ago = this.ago, sf = cnt(p.steps, "failed");
    const planOf = (id: string) => p.plans.find((x) => x.id === id);
    const plans = p.plans.map((pl, k) => `<button class="tr-row" data-go="q${i}.${k}"><span class="tr-ch">CH ${pad(i + 1)}.${k + 1}</span><span class="tr-t"><span class="tr-chip tr-${esc(pl.phase)}">${esc(pl.phase)}</span> ${esc(pl.title)}</span><span class="tr-num">${pl.steps.length ? cnt(pl.steps, "done") + "/" + pl.steps.length : "–"}</span>
      <span class="tr-m">${pl.steps.length ? bar(pl.steps) : "<span>no steps yet</span>"}<span>${esc(agentsText(pl.agents) || "no agent yet")} · ${pl.runs} runs</span>${pl.live.length ? `<span class="tr-at">● ${pl.live.length} at work</span>` : ""}${pl.waits.length ? `<span class="tr-wt">${pl.waits.length} wait for you</span>` : ""}<span>updated ${ago(pl.updated)}</span></span></button>`).join("");
    const waits = p.waits.map((w) => `<div class="tr-li tr-wt">${esc(w.title)} <small>· ${esc(w.kind)}${planOf(w.plan) ? " · " + esc(planOf(w.plan)!.title) : ""}</small></div>`).join("");
    const live = p.live.map((l) => `<div class="tr-li tr-at">● ${esc(l.now || "at work, no headline yet")} <small>· ${planOf(l.plan) ? esc(planOf(l.plan)!.title) : "work outside a plan"}</small></div>`).join("");
    const rep = trGroups(p.report?.text);
    return `${this.crumbs()}<h2 class="tr-ch-title">${esc(p.name)}</h2><p class="tr-sub">CH ${pad(i + 1)} · project report · last work ${ago(p.lastWork)}</p>
      <div class="tr-tiles">${tile(p.plans.length, "open plans")}${tile(p.steps.length ? cnt(p.steps, "done") + "/" + p.steps.length : "–", "steps done")}${tile(p.live.length, "at work now", p.live.length ? "n" : "")}
      ${tile(p.waits.length, "wait for you", p.waits.length ? "w" : "")}${tile(f, "runs failed 24 h", f ? "x" : "")}${tile(sf, "steps failed", sf ? "x" : "")}${tile(sum(Object.values(p.runs24)), "runs 24 h")}</div>
      ${p.steps.length ? bar(p.steps, true) : ""}
      ${fold("Plans", p.plans.length + " · tune in for its steps", plans || `<p class="tr-none">no open plan</p>`)}
      ${p.waits.length ? fold("Wait for you", p.waits.length, waits) : ""}
      ${p.live.length ? fold("At work now", p.live.length, live) : ""}
      ${fold("Newest card", p.newest ? 1 : 0, p.newest ? `<p class="tr-p">${esc(p.newest.title)} <small>· ${ago(p.newest.at)} · ${esc(p.newest.status)}</small></p>` : `<p class="tr-none">none yet</p>`)}
      ${fold("Report", rep.reduce((a, [, v]) => a + v.length, 0) + " lines · written by the bridge from the data and the run log", rep.map(([k, v]) => `<details class="tr-g"${k === "Waits for you" || k === "Open" ? " open" : ""}><summary>${k} · ${v.length}</summary><ul>${v.map((x) => `<li>${esc(x)}</li>`).join("")}</ul></details>`).join("") || `<p class="tr-none">none yet</p>`, false)}`;
  }
  private viewPlan(i: number, k: number) {
    const p = this.P[i], pl = p.plans[k], ord: Record<string, number> = { now: 0, failed: 1, todo: 2, done: 3 };
    const steps = [...pl.steps].sort((a, b) => (ord[a.state] ?? 2) - (ord[b.state] ?? 2)).map((s) => `<details class="tr-s"><summary><span class="tr-dot tr-${esc(s.state)}"></span><span class="tr-ch">${esc(s.id)}</span><span class="tr-t">${esc(s.title)}</span><span class="tr-r">${s.state === "now" ? "current" : esc(s.state)}${s.runs ? " · " + s.runs + " runs" : ""}</span></summary><p class="tr-does">${esc(s.does || "no text")}</p></details>`).join("");
    const n = sum(Object.values(pl.agents)), sf = cnt(pl.steps, "failed");
    return `${this.crumbs()}<h2 class="tr-ch-title">${esc(pl.title)}</h2><p class="tr-sub">CH ${pad(i + 1)}.${k + 1} · <span class="tr-chip tr-${esc(pl.phase)}">${esc(pl.phase)}</span> plan of ${esc(p.name)} · updated ${this.ago(pl.updated)}</p>
      <div class="tr-tiles">${tile(pl.steps.length ? cnt(pl.steps, "done") + "/" + pl.steps.length : "–", "steps done")}${tile(pl.live.length, "at work now", pl.live.length ? "n" : "")}${tile(sf, "steps failed", sf ? "x" : "")}
      ${tile(pl.waits.length, "wait for you", pl.waits.length ? "w" : "")}${tile(n, "agents")}${tile(pl.runs, "runs")}</div>
      ${pl.steps.length ? bar(pl.steps, true) : ""}
      <p class="tr-p"><small>${esc(agentsText(pl.agents) || "no agent yet")}</small></p>
      ${pl.live.length ? fold("At work now", pl.live.length, pl.live.map((l) => `<div class="tr-li tr-at">● ${esc(l.step)} ${esc(l.now || "at work")}</div>`).join("")) : ""}
      ${pl.waits.length ? fold("Wait for you", pl.waits.length, pl.waits.map((w) => `<div class="tr-li tr-wt">${esc(w.title)} <small>· ${esc(w.kind)}${w.step ? " · step " + esc(w.step) : ""}</small></div>`).join("")) : ""}
      ${fold("Steps", pl.steps.length + " · current, failed, to do, done · tap a step for what it does", steps || `<p class="tr-none">no steps yet</p>`)}`;
  }
  private readAt() { const at = this.P.map((p) => p.at).sort().at(-1); return at ? at.slice(0, 16).replace("T", " ") + " UTC" : "now"; }
  private ago = (iso: string | undefined) => { const t = Date.parse(iso ?? ""); if (!iso || isNaN(t)) return "never"; const m = Math.max(0, (Date.now() - t) / 60000);
    return m < 60 ? Math.round(m) + " min ago" : m < 1440 ? Math.round(m / 60) + " h ago" : Math.round(m / 1440) + " days ago"; };
  private render() {
    if (!this.alive) return;
    const c = this.cur;
    const html = this.data === null ? `<h2 class="tr-ch-title">No signal</h2><p class="tr-sub">No bridge answered. The report needs the bridge on: press Read again when it is.</p>`
      : this.data === "loading" ? `<p class="tr-none">Reading every project<span class="tr-cur"></span></p>`
      : c.p === null ? this.viewTotal() : c.pl === null ? this.viewProject(c.p) : this.viewPlan(c.p, c.pl);
    this.content.innerHTML = `<div class="tr-osd"><b data-osd="">CH ${label(c)}</b></div>` + html; this.root.dataset.ch = label(c); this.fill(this.content);
    this.guide(); this.dial();
  }
  private tune(c: Ch, quiet = false) {
    if (c.p === this.cur.p && c.pl === this.cur.pl && !quiet) return;
    this.cur = c; this.burst(300);
    this.later(110, () => { this.render(); const el = this.content; el.classList.remove("tr-roll"); void el.offsetWidth; el.classList.add("tr-roll"); this.q<HTMLElement>("[data-osd]")?.classList.add("tr-flash");
      const s = this.q<HTMLElement>("[data-screen]"); if (this.root.scrollTop > s.offsetTop) this.root.scrollTo({ top: s.offsetTop }); });
  }
  private list(): Ch[] { return this.cur.pl !== null && this.cur.p !== null ? this.P[this.cur.p].plans.map((_, k) => ({ p: this.cur.p, pl: k })) : [{ p: null, pl: null }, ...this.P.map((_, i) => ({ p: i, pl: null }))]; }
  private idx(L: Ch[]) { return L.findIndex((x) => x.p === this.cur.p && x.pl === this.cur.pl); }
  private step(d: number) { if (!Array.isArray(this.data)) return; const L = this.list(), i = this.idx(L); this.tune(L[(i + d + L.length) % L.length]); }
  private goIn() { if (!this.P.length) return; if (this.cur.p === null) this.tune({ p: 0, pl: null }); else if (this.cur.pl === null && this.P[this.cur.p].plans.length) this.tune({ p: this.cur.p, pl: 0 }); }
  /** one level out; false on the total (then Esc closes the view) */
  private goOut() { if (this.cur.pl !== null) { this.tune({ p: this.cur.p, pl: null }); return true; } if (this.cur.p !== null) { this.tune({ p: null, pl: null }); return true; } return false; }
  private guide() {
    const P = this.P, cur = this.cur, T = trTotals(P);
    const b = (c: Ch, txt: string, sub = false) => `<button data-go="${goOf(c)}" class="${sub ? "tr-sub" : ""}" aria-current="${c.p === cur.p && c.pl === cur.pl}"><span>${label(c)}</span><span>${esc(txt)}</span></button>`;
    let h = `<h3>Channels · ${1 + P.length + T.plans}</h3>` + b({ p: null, pl: null }, "Total");
    P.forEach((p, i) => { h += b({ p: i, pl: null }, p.name + (p.live.length ? " ●" : "") + (p.waits.length ? " !" : ""));
      if (cur.p === i) p.plans.forEach((pl, k) => { h += b({ p: i, pl: k }, pl.title, true); }); });
    const g = this.q<HTMLElement>("[data-guide]"); g.innerHTML = h;
    const on = g.querySelector<HTMLElement>("[aria-current=true]"); if (on && g.scrollHeight > g.clientHeight) g.scrollTop = on.offsetTop - g.clientHeight / 2;
  }
  private dial() { const L = this.list(), i = Math.max(0, this.idx(L)); const a = L.length > 1 ? -140 + (280 * i) / (L.length - 1) : 0; this.q<SVGGElement>("[data-knob]").style.transform = `rotate(${a}deg)`; }
  private typeKey(ch: string) {
    this.typed += ch; const o = this.q<HTMLElement>("[data-osd]"); if (o) o.textContent = "CH " + this.typed + "_"; clearTimeout(this.typedT);
    this.typedT = window.setTimeout(() => { const c = trParse(this.typed, this.P); this.typed = "";
      if (c) return this.tune(c);
      const el = this.q<HTMLElement>("[data-osd]"); if (el) el.textContent = "NO SIGNAL"; this.burst(220); this.later(900, () => { const x = this.q<HTMLElement>("[data-osd]"); if (x) x.textContent = "CH " + label(this.cur); }); }, 900);
  }
  private resting = false;
  /** the Plain panel look is up: the opening stops and the machine hears no key (the panel's buttons and the view's Esc work) */
  rest(on: boolean) { this.resting = on; if (on && this.briefing) this.end(); }
  private key(e: KeyboardEvent) {
    if (e.ctrlKey || e.metaKey || e.altKey || !this.alive || this.resting) return;
    const k = e.key, stop = () => { e.preventDefault(); e.stopPropagation(); };
    if (this.briefing) { if (k === "Escape") { stop(); this.close(); } else if (k !== "Shift" && k !== "Tab") { stop(); this.end(); } return; }
    if (k === "ArrowUp" || k === "PageUp") { stop(); this.step(-1); }
    else if (k === "ArrowDown" || k === "PageDown") { stop(); this.step(1); }
    else if (k === "ArrowRight") { stop(); this.goIn(); }
    else if (k === "Enter" && !(e.target as HTMLElement)?.closest?.("button, summary, a")) { stop(); this.goIn(); }
    else if (k === "ArrowLeft" || k === "Escape" || (k === "Backspace" && !(e.target as HTMLElement)?.closest?.("input, textarea"))) { stop(); if (!this.goOut() && k === "Escape") this.close(); }
    else if (/^[0-9.]$/.test(k) && Array.isArray(this.data)) { stop(); this.typeKey(k); }
  }
  private click(e: MouseEvent) {
    const t = e.target as Element, act = t.closest<HTMLElement>("[data-act]")?.dataset.act;
    if (act === "skip") { e.stopPropagation(); this.end(); return; }
    if (this.briefing) { if (t.closest("[data-screen], [data-dial]")) this.end(); return; }
    if (act === "up") return this.step(-1);
    if (act === "down") return this.step(1);
    if (act === "in") return this.goIn();
    if (act === "out") { this.goOut(); return; }
    const dial = t.closest("[data-dial]");
    if (dial) { const r = dial.getBoundingClientRect(); this.step(e.clientY < r.top + r.height / 2 ? -1 : 1); return; }
    const g = t.closest<HTMLElement>("[data-go]");
    if (g && Array.isArray(this.data)) this.tune(parseGo(g.dataset.go ?? "t"));
  }
}
