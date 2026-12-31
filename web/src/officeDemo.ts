// The Office demo (the owner, 2026-12-31: "I need a plan to run demo with rerunnable feature and one button click to start
// the demo feature in fullscreen office view"; plan 3d7ea82066d344b79660; then "I need the report flight and the demo now").
// One press: the Office goes fullscreen and plays a fixed tour of its own views; it plays the same each time, Esc or Stop
// ends it, and the Office goes back to where it was. The demo only reads: the report flight runs dry (no report run is
// started, no card is written) and returns by itself after a fixed time.
// The scene list is my draft (question 8d549e75f1974028b8ea asks the owner which tour; each answer is one list below).
import type { OfficeWhere } from "./officeNav";

export const DEMO_FULL_EVENT = "aad:office-full";   // Dashboard.tsx enters Office fullscreen on it
export type DemoTour = "full" | "short" | "flight";
export type DemoScene = { id: string; name: string };
/** what the runner needs from the Office (OfficeWarm.tsx) */
export type DemoCtx = {
  where: () => OfficeWhere;
  go: (x: OfficeWhere) => void;
  /** the busiest house and its newest plan (fixed pick: most plans, then the id), or null when there is no project */
  pick: () => { project: string; plan: string } | null;
  /** start the report flight with no run; it returns by itself after len seconds; false when the town has no ship */
  flight: (len: number) => boolean;
  /** the flight ended and the Total report is open */
  totalOpen: () => boolean;
  /** close every pane and panel the demo opened, stop a flight */
  clear: () => void;
};

const SCENES: Record<DemoTour, DemoScene[]> = {
  full: [{ id: "town", name: "The town" }, { id: "house", name: "A project's house" }, { id: "floor", name: "A plan's floor" }, { id: "hall", name: "The Report hall" },
    { id: "flight", name: "The report flight" }, { id: "total", name: "The Total report" }, { id: "end", name: "Back to the town" }],
  short: [{ id: "town", name: "The town" }, { id: "house", name: "A project's house" }, { id: "floor", name: "A plan's floor" },
    { id: "flight", name: "The report flight" }, { id: "total", name: "The Total report" }, { id: "end", name: "Back to the town" }],
  flight: [{ id: "flight", name: "The report flight" }, { id: "total", name: "The Total report" }, { id: "end", name: "Back to the town" }],
};
export const demoScenes = (t: DemoTour) => SCENES[t];
/** seconds each scene holds after its camera lands (fixed, so every run is the same) */
const HOLD: Record<string, number> = { town: 6, house: 6, floor: 8, hall: 4, flight: 30, total: 16, end: 3 };
const KEEP = ["aad.office.rf.dry", "aad.office.rf.len"];   // session keys the demo sets and puts back

export type DemoState = { on: boolean; scene: number; name: string; ended: boolean };

// One runner for the page, outside React: going fullscreen mounts the Office again, so the runner must outlive it. The
// Office that is on screen now gives the runner its hands (setDemoCtx) and listens to its state (onDemo).
let liveCtx: DemoCtx | null = null, state: DemoState = { on: false, scene: 0, name: "", ended: false };
const fans = new Set<(s: DemoState) => void>();
export function setDemoCtx(c: DemoCtx | null, was?: DemoCtx) { if (c || liveCtx === was) liveCtx = c; }
export function onDemo(cb: (s: DemoState) => void): () => void { fans.add(cb); cb(state); return () => { fans.delete(cb); }; }
const ctxNow: DemoCtx = {
  where: () => liveCtx?.where() ?? { at: "town" }, go: (x) => liveCtx?.go(x), pick: () => liveCtx?.pick() ?? null,
  flight: (n) => liveCtx?.flight(n) ?? false, totalOpen: () => liveCtx?.totalOpen() ?? false, clear: () => liveCtx?.clear(),
};
export const officeDemo = makeDemo(ctxNow, "full", (s) => { state = s; fans.forEach((f) => f(s)); });

function makeDemo(ctx: DemoCtx, tour: DemoTour, onState: (s: DemoState) => void) {
  let run = 0;   // a new start or a stop ends the old run (each await checks it)
  let back: OfficeWhere | null = null, kept: Record<string, string | null> = {};
  const sleep = (ms: number, id: number) => new Promise<boolean>((r) => setTimeout(() => r(id === run), ms));
  const until = async (ok: () => boolean, ms: number, id: number) => { const t0 = Date.now(); while (Date.now() - t0 < ms) { if (id !== run) return false; if (ok()) return true; await sleep(250, id); } return id === run; };
  const restore = () => { ctx.clear(); for (const k of KEEP) { try { const v = kept[k]; if (v === null || v === undefined) sessionStorage.removeItem(k); else sessionStorage.setItem(k, v); } catch { /* no storage */ } }
    if (back) ctx.go(back); back = null; };
  const play = async (id: number) => {
    const list = SCENES[tour];
    // the Office that went fullscreen is a new mount: its houses come a moment later; wait for them (15 s at most)
    let pick = ctx.pick(); if (!pick && !(await until(() => (pick = ctx.pick()) !== null, 15000, id))) return;
    for (let i = 0; i < list.length; i++) {
      const s = list[i]; onState({ on: true, scene: i, name: s.name, ended: false });
      if (s.id === "town" || s.id === "end") ctx.go({ at: "town" });
      else if (s.id === "house") { if (!pick) continue; ctx.go({ at: "building", project: pick.project }); }
      else if (s.id === "floor") { if (!pick) continue; ctx.go({ at: "floor", project: pick.project, plan: pick.plan, view: "office" }); }
      else if (s.id === "hall") ctx.go({ at: "ship" });
      else if (s.id === "flight") {
        if (ctx.where().at !== "ship") { ctx.go({ at: "ship" }); if (!(await sleep(2600, id))) return; }
        if (!ctx.flight(HOLD.flight)) continue;
        // the flight ends in the hall and opens the Total report by itself
        if (!(await until(ctx.totalOpen, (HOLD.flight + 40) * 1000, id))) return; continue; }
      else if (s.id === "total") {
        if (!ctx.totalOpen()) continue;
        // the opening plays to its end (TotalReport.tsx marks it data-phase="brief"; a key would skip it)
        if (!(await until(() => !document.querySelector('[data-phase="brief"]'), 30000, id))) return;
        // three channel changes, as the owner does with the keys (TotalReport.tsx: Down changes the channel)
        for (let k = 0; k < 3; k++) { if (!(await sleep(4000, id))) return; document.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowDown", bubbles: true })); }
        if (!(await sleep(4000, id))) return; ctx.clear(); continue; }
      if (!(await sleep((2 + (HOLD[s.id] ?? 4)) * 1000, id))) return;   // 2 s for the camera flight, then the hold
    }
    if (id !== run) return;
    onState({ on: true, scene: list.length - 1, name: "Done", ended: true });
  };
  return {
    scenes: () => SCENES[tour],
    /** start from the first scene (a press during the demo starts it again) */
    start: () => {
      const again = back !== null; run++; const id = run;
      if (!again) { back = ctx.where(); kept = {}; for (const k of KEEP) { try { kept[k] = sessionStorage.getItem(k); } catch { kept[k] = null; } } }
      ctx.clear(); onState({ on: true, scene: 0, name: SCENES[tour][0].name, ended: false });
      try { sessionStorage.setItem("aad.office.rf.dry", "1"); sessionStorage.setItem("aad.office.rf.len", String(HOLD.flight)); } catch { /* no storage */ }
      window.dispatchEvent(new Event(DEMO_FULL_EVENT));
      void sleep(1200, id).then((ok) => { if (ok) void play(id); });
    },
    /** end now: the Office goes back to where it was */
    stop: () => { if (back === null) return; run++; restore(); onState({ on: false, scene: 0, name: "", ended: false }); },
  };
}
