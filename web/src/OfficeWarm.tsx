// The Office (plan 0fc31c73, the owner 2026-12-16: "ok great, start working on this look and all the building and office
// plan, I want to have the final working result"). A 2.5D town drawn by our engine (picked "A. Our engine (Phế Thổ wgpu)")
// on a warm cream base ("Warm light, cream"); pixel is gone ("I don't want pixel anymore").
// 3 levels ("Keep this 3-level flow"): 1 Town, a tower per project -> 2 Building, a floor per plan -> 3 Floor with a
// List / Office switch ("put it in another switch for the floor view"). List: "the roles goes in a horizontal line at the
// top, then click in each role will display the list of runs, then click in a run will show a sub rectangle window of
// detailed results and use pagination as current run to show multiple rounds of run's result". Office: the approved v5
// floor (office3d/floorSim.ts). What waits for you opens with big Answer / Approve on every level ("least complex on
// the screen"). XP only from results you approved (office.ts).
import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { ListFilter, typedInto, useListFilter } from "./ListFilter";
import { passes, wordsOf } from "./filter";
import { freeFields } from "./filterFields";
import { closeLast, Popup } from "./Popup";
import { flushSync } from "react-dom";
import { sendAsk, sendMessage, setLead, setOfficeRole, stopRun, useCommand, useLeads, useAllPlans, useAllSteps, useCheckRuns, useInbox, useOfficeRoles, usePlanCopies, usePlanInbox, usePlanMoves, usePlanPicks,
  usePlanResults, usePlanRuns, usePlanSteps, usePlanVersions, useProjects, useResultItems, useRuns, useAgentsAtWork, withAtWork, type InboxItem, type Plan, type PlanStep, type Run, type RunWith, useProjectSettings } from "./data";
import { RunWithPicker } from "./Runs";
import { onSendKey, sendKeyHint } from "./sendKey";
import { plainKeyFor } from "./keyNav";
import { ACTS, TurnRow } from "./TurnRow";
import { StepChain } from "./StepChain";
import { needsOf } from "./needs";
import { defaultOf, inUse } from "./projectData";
import { PcText } from "./FileView";
import type { OAsk } from "./office";
import { ago } from "./fmt";
import { isStaleChunk, reloadForNewDeploy } from "./reload";
import { FREE_HOURS, freeOf, freeSign, keyWords, shortName } from "./office3d/model";
import type { FreeSess } from "./office3d/freeWalk";
import { useBeatsSince, useRunsSince, useSessions } from "./data";
import { ROLE_COLOUR, ROLE_LIST, ROLE_NAME, XP_LEVEL, floorRoles, isOpen, level, runKind, runName, streak, tapsOf, towersOf, xpOfPlans, type Role, type Tower } from "./office3d/model";
import type { Stage } from "./office3d/stage";
import { onSky, onTod, onWx, setTod, setWx, skyPlace, startSky, todMode, todNow, wxMode, wxNow, type Tod, type Wx } from "./office3d/styles";
import { onTags, setTagsAll, tagsAll } from "./office3d/tagMode";
import type { RoleNow } from "./office3d/floorSim";
import { FloorRows, WarmFloors, type Anchors } from "./OfficeFloorRows";
import { GalaxyView } from "./OfficeGalaxy";
import { AskSheet, UxAskSheet, NowPanel, OrderDock, PanelHead, RUN_AT_WORK, RUN_HELD, Row, RunStrip, runTime, useDraft, type Panel } from "./OfficeOrch";
import { ProjectReport } from "./ProjectReport";
import { FlightBar, type Flight, type FlightCtl } from "./ReportFlightUI";
import { TotalReport, onTotalReport, openTotalReport } from "./TotalReport";
import { officeBack, type OfficeWhere } from "./officeNav";
import { OfficeNavProvider, useOfficeNav, type OfficeNav, type Pane } from "./OfficePane";
import { ItemPane } from "./OfficeItem";
import { RunPane, SessionPane, SessionSearch } from "./OfficeSession";
import { PlanPane } from "./OfficePlan";
import { ProjectsPane } from "./OfficeProjects";
import { RecordsPane } from "./OfficeRecords";
import { CostPane, useCostLine } from "./OfficeCost";
import { BridgeChip, BridgePane } from "./OfficeBridge";
import type { Bridges } from "./Health";
const VIEW_W = 1280, VIEW_H = 720;
const ZOOM_MS = 750;
/** the least height the Office takes: a pane shorter than this (Present on a phone, 380 px) scrolls the rest */
const MIN_FIT = 340; // one camera move between two levels
type Box = { x: number; y: number; w: number; h: number };
type Entry = { box: Box; above: number; list: number };
type Trans = { dir: "in" | "out"; from: { key: string; node: React.ReactNode }; R: Box; W: number; H: number; shiftOld: number; shiftNew: number; sc: HTMLElement | null; list: number };
/** The box that scrolls the Office: the Split pane, or the page itself (null). */
const scrollerOf = (el: HTMLElement): HTMLElement | null => {
  for (let p = el.parentElement; p && p !== document.body; p = p.parentElement) { const y = getComputedStyle(p).overflowY; if ((y === "auto" || y === "scroll") && p.scrollHeight > p.clientHeight) return p; }
  return null;
};
const viewOf = (sc: HTMLElement | null) => (sc ? sc.getBoundingClientRect() : { top: 0, bottom: window.innerHeight });
const scrollBy = (sc: HTMLElement | null, dy: number) => { if (!dy) return; if (sc) sc.scrollTop += dy; else window.scrollBy(0, dy); };
import { maskPlans, maskProjects, maskSessions, maskSteps, setDemoData, useDemoData, useDemoSample } from "./demoMask";
import { officeDemo as demoRun, onDemo, setDemoCtx, type DemoCtx, type DemoState } from "./officeDemo";
import "./office-warm.css";
import "./office-neo.css";
import { STYLES, saveStyle, savedStyle } from "./officeStyle";

// "ship": the hall inside the Report mothership (the owner, 2026-12-25: "The hall inside the ship, the Report tag, tap and fly-in on the ship" / "do it")
// "ux": the gate hall inside the UI/UX Hall watchtower (the owner, 2026-12-25: "the UI/UX tower and hall is not here, apply it", "B. Build and push straight")
type Where = OfficeWhere;
/** The live town under every level (the owner, 2026-12-18: "zoom in will match the style and no glitch for user to see"):
 * the floor hands its robots to it through this link. */
type Bots = { roles: RoleNow[]; onRole: (r: Role) => void } | null;
type WorldLink = { setBots?: (b: Bots) => void; setLanded?: (at: string) => void; anchors?: Anchors; canvas?: () => HTMLCanvasElement | null; flight?: FlightCtl };
type Level = { kind: "town" | "street" | "cut" | "ship" | "ux"; id: string; n?: number; N?: number };
const KEY = "aad.office.where";
// the Office theme (the owner, 2026-12-17: "create this theme into my office to use as galaxy theme"): town or galaxy
const THEME = "aad.office.theme";
const nowSec = () => Date.now() / 1000;
const oask = (x: InboxItem): OAsk => ({ id: x.id, kind: x.kind === "result" ? "result" : "question", s: (x.sessionId ?? "").slice(0, 6), step: x.stepId || undefined,
  a: Date.parse(x.createdAt) / 1000, b: null, title: x.title, ok: false });
const STATE_WORD: Record<string, string> = { new: "starting", waiting: "waiting", running: "running", paused: "paused", stopping: "stopping", done: "done", stopped: "stopped", failed: "failed", lost: "lost", cancelled: "cancelled" };

/** + Session and + Plan of the dock open the page's one Start form; in a house its project and its folder come filled in */
export type OfficeStart = (kind: "session" | "plan", project: string, folder: string) => void;
/** the folder most of a house's plans run in */
const folderOf = (t?: Tower) => { const n = new Map<string, number>(); for (const p of t?.plans ?? []) if (p.cwd) n.set(p.cwd, (n.get(p.cwd) ?? 0) + 1); return [...n].sort((a, b) => b[1] - a[1])[0]?.[0] ?? ""; };

/** A canvas with our engine on it; the scene runs while it is shown. */
function EngineView({ run, label, children, onTap, fill = false }: { run: (st: Stage) => Promise<{ stop: () => void } | void>; label: string; children?: React.ReactNode; onTap?: (vx: number, vy: number) => void; fill?: boolean }) {
  const cv = useRef<HTMLCanvasElement>(null);
  const [err, setErr] = useState("");
  const [backend, setBackend] = useState("");
  useEffect(() => {
    let st: Stage | null = null, scene: { stop: () => void } | void, gone = false;
    (async () => {
      try {
        const { openStage } = await import("./office3d/stage");
        st = await openStage(cv.current!);
        if (gone) { st.stop(); return; }
        setBackend(st.backend);
        scene = await run(st);
        if (gone) scene?.stop();
      } catch (e) {
        // a page from before a deploy cannot load the new drawing parts: load the new page once (main.tsx)
        if (isStaleChunk(e) && reloadForNewDeploy()) return;
        setErr(String(e));
      }
    })();
    return () => { gone = true; scene?.stop(); st?.stop(); };
  }, [run]);
  // the drawing fits the room the view leaves on the screen, 16 : 9 kept (the owner, 2026-12-16: "all the view must fit
  // the screen high"); a box with no height takes the full width.
  // Office fullscreen (the owner, 2026-12-17: "in the full office view I want the full background apply to the full screen"):
  // a drawing that can grow (fill: the town) covers the whole screen, 16 : 9 kept, centred: a 16 : 9 screen shows all of
  // it, a 16 : 10 laptop loses 5 % at each side. Our engine draws a fixed 1280 x 720 view (engine lib.rs VIEW), so a tall
  // phone screen (narrower than 1.2 : 1) keeps the whole town across its width instead of losing most of it
  const box = useRef<HTMLDivElement>(null);
  const [size, setSize] = useState<{ w: number; h: number; cover?: boolean } | null>(null);
  useLayoutEffect(() => {
    const b = box.current; if (!b) return;
    const inZoom = !!b.closest(".ow-zoom");
    const fit = () => {
      const W = b.clientWidth, H = b.clientHeight;
      // the town fills its whole box at any shape, like the galaxy (the owner, 2026-12-18: "fullscreen town view like galaxy
      // theme"); the 3D camera draws at the box's own aspect, so nothing is cropped or left as a strip
      if (fill && W > 0 && H > 0) { setSize({ w: W, h: H, cover: true }); return; }
      const w = inZoom ? Math.min(W, Math.max(80, H) * VIEW_W / VIEW_H) : W; setSize({ w: Math.floor(w), h: Math.floor(w * VIEW_H / VIEW_W) });
    };
    fit(); const ro = new ResizeObserver(fit); ro.observe(b); return () => ro.disconnect();
  }, [fill]);
  return (
    <div className="ow-stagebox" ref={box} data-fit={size?.cover ? "fill" : "contain"}>
    <div className="ow-stage" data-backend={backend} aria-label={label} style={size ? { width: size.w, height: size.h } : undefined}
      onClick={(e) => { if (!onTap) return; const r = cv.current!.getBoundingClientRect(); onTap((e.clientX - r.left) * VIEW_W / r.width, (e.clientY - r.top) * VIEW_H / r.height); }}>
      <canvas ref={cv} width={VIEW_W} height={VIEW_H} />
      {children}
      {err && <p className="bad small ow-err">The drawing could not start: {err}</p>}
    </div>
    </div>
  );
}

/** Wait for you: every open item, with big Answer / Approve. */
// onOpen: Open in Inbox at the end of each card, in every place the list opens (the owner, 2026-12-27: "do all and push",
// on "the ≡ menu panel has no Open in Inbox")
// one panel, whatever opens it: the dock's "waiting" or Answer in ≡ (office-orch.css sets its place)
function WaitsPanel({ items, plans, onClose, onOpen }: { items: InboxItem[]; plans: Plan[]; onClose: () => void; onOpen?: (id: string) => void }) {
  const names = useProjects();
  return (
    <Popup className="oo-panel oo-now" label="Waiting for you" onClose={onClose}>
      <PanelHead title="Waiting for you" n={items.length} onClose={onClose} />
      <div className="oo-scroll">
        {items.map((x) => { const plan = plans.find((p) => p.id === x.planId), where = [names?.find((p) => p.id === plan?.project)?.name, plan?.title ?? "no plan"].filter(Boolean).join(" · ");
          return <TurnRow key={x.id} x={oask(x)} turn={{ items, plan, where, onOpen, acts: ACTS }} />; })}
        {!items.length && <p className="oo-none">Nothing waits for you.</p>}
      </div>
    </Popup>
  );
}

/** The bare corner (the owner's pick C, 2026-12-17: "Bare: title + ≡ menu", note "do the same with building screen"): only ≡
 * and the title show; ≡ opens a two-tab menu (Menu: counts, waits and Office panes; Display: theme, style, sky and tags);
 * a dot on ≡ counts what waits. */
export function OfficeMenu({ items, stats, theme, onTheme, sky = true, tags, onWaits }: { items: InboxItem[]; stats: ([string, string] | [string, string, string])[]; onWaits: () => void;
  theme?: "town" | "galaxy"; onTheme?: (t: "town" | "galaxy") => void; sky?: boolean; tags?: boolean }) {
  const [open, setOpen] = useState(false);
  const [tab, setTab] = useState<"menu" | "display">("menu"); const demoData = useDemoData();
  // time and weather sit in ≡ (the owner, 2026-12-20: "move weather and time button to top left hamburger button"); T and W still work
  // each row has Auto (the owner, 2026-12-27: "still keep the manual to override it", "A. Until you press Auto"): Auto shows what it reads now
  const [, redraw] = useState(0);
  useEffect(() => onSky(() => redraw((x) => x + 1)), []);
  useEffect(() => onTags(() => redraw((x) => x + 1)), []);
  const tagAll = tagsAll();
  const [style, setStyle] = useState(savedStyle), galaxy = theme === "galaxy";
  useLayoutEffect(() => { document.documentElement.dataset.owStyle = galaxy ? "soft" : style; }, [style, galaxy]);
  const tod = todNow(), wx = wxNow(), tm = todMode(), wm = wxMode(), pl = skyPlace();
  const wxWord = (x: Wx) => (x === "clear" ? "Clear" : x === "rain" ? "Rain" : "Snow");
  const box = useRef<HTMLDivElement>(null), menuBtn = useRef<HTMLButtonElement>(null);
  const n = items.length;
  const nav = useOfficeNav(), cost = useCostLine();
  const showSky = sky && !galaxy;
  const showTags = showSky && (tags ?? theme === "town");
  const hasDisplay = !!onTheme || !galaxy;
  const activeTab = hasDisplay ? tab : "menu";
  const toggleOpen = () => { if (!open) setTab("menu"); setOpen(!open); };
  const tabKey = (e: React.KeyboardEvent<HTMLButtonElement>) => {
    if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return;
    e.preventDefault();
    const next = activeTab === "menu" ? "display" : "menu";
    setTab(next);
    e.currentTarget.parentElement?.querySelector<HTMLElement>(`[data-tab="${next}"]`)?.focus();
  };
  return (
    <div className="ow-cm" ref={box} data-waits={n}>
      <button ref={menuBtn} className="ow-cm-b" aria-expanded={open} aria-haspopup="dialog" aria-label={n ? `Office menu, ${n} waiting for you` : "Office menu"} title="Office menu and display settings"
        onClick={toggleOpen}>≡{n > 0 && <i>{n}</i>}</button>
      {open && (
        <Popup className="ow-cm-p" role="dialog" label="Office menu" leave outside="pointer" within={box} returnTo={menuBtn} escape="capture" onClose={() => setOpen(false)}>
          {hasDisplay && (
            <div className="ow-cm-tabs" role="tablist" aria-label="Office menu sections">
              <button type="button" role="tab" data-tab="menu" aria-selected={activeTab === "menu"} onClick={() => setTab("menu")} onKeyDown={tabKey}>Menu</button>
              <button type="button" role="tab" data-tab="display" aria-selected={activeTab === "display"} onClick={() => setTab("display")} onKeyDown={tabKey}>Display</button>
            </div>
          )}
          {activeTab === "menu" ? (
            <div className="ow-cm-body" role="tabpanel" aria-label="Menu">
              {stats.length > 0 && (
                <div className="ow-cm-stats">
                  {stats.map(([k, v, tip], i) => (
                    <span key={k} className="ow-cm-stat" title={tip}>
                      {i > 0 && <span className="ow-cm-dot" aria-hidden="true">·</span>}
                      <span>{k}</span> <b>{v}</b>
                    </span>
                  ))}
                </div>
              )}
              {n > 0 && (
                <button type="button" className="ow-cm-wait" data-menu="waits" onClick={() => { setOpen(false); onWaits(); }}>
                  <span className="ow-cm-wait-l"><span className="ow-cm-hold">{n}</span><span>waiting for you</span></span>
                  <span className="ow-cm-chev" aria-hidden="true">›</span>
                </button>
              )}
              {/* the frontoffice panes the backoffice tabs had (the owner, 2026-12-30: G11 to G14 "A. Build in the Office") */}
              {nav ? (
                <div className="ow-cm-nav">
                  {/* the Total report (the owner, 2026-12-31: "C. Both": this row and the chip in the Report hall corner) */}
                  {/* the Office demo (the owner, 2026-12-31: "C. Both": the chip, and on a phone this row too) */}
                  <button type="button" className="ow-cm-item ow-cm-phone" data-menu="demo" onClick={() => { setOpen(false); demoRun.start(); }}>
                    <span>▶ Demo</span><span className="ow-cm-chev" aria-hidden="true">›</span>
                  </button>
                  <button type="button" className="ow-cm-item" data-menu="total" onClick={() => { setOpen(false); nav.open({ kind: "total" }); }}>
                    <span>▣ Total report</span><span className="ow-cm-chev" aria-hidden="true">›</span>
                  </button>
                  <button type="button" className="ow-cm-item" data-menu="projects" onClick={() => { setOpen(false); nav.open({ kind: "projects" }); }}>
                    <span>Projects</span><span className="ow-cm-chev" aria-hidden="true">›</span>
                  </button>
                  <button type="button" className="ow-cm-item" data-menu="records" onClick={() => { setOpen(false); nav.open({ kind: "records" }); }}>
                    <span>Records</span><span className="ow-cm-chev" aria-hidden="true">›</span>
                  </button>
                  <button type="button" className="ow-cm-item" data-menu="cost" onClick={() => { setOpen(false); nav.open({ kind: "cost" }); }}>
                    <span>Cost</span>
                    <span className="ow-cm-end">{cost ? <b className="ow-cm-val">{cost}</b> : null}<span className="ow-cm-chev" aria-hidden="true">›</span></span>
                  </button>
                  <button type="button" className="ow-cm-item" data-menu="bridge" onClick={() => { setOpen(false); nav.open({ kind: "bridge" }); }}>
                    <span>Bridges</span><span className="ow-cm-chev" aria-hidden="true">›</span>
                  </button>
                </div>
              ) : n === 0 ? <p className="ow-cm-note">Nothing waits</p> : null}
            </div>
          ) : (
            <div className="ow-cm-body" role="tabpanel" aria-label="Display">
              {/* what the demo shows (the owner, 2026-12-31: "C. Switch for both"; Sample first) */}
              <div className="ow-cm-r"><span>Demo data</span><span className="ow-cm-seg">{(["sample", "live"] as const).map((d) =>
                <button type="button" key={d} data-demodata={d} aria-pressed={demoData === d} title={d === "sample" ? "The demo shows made-up project and plan names" : "The demo shows your real projects and plans"} onClick={() => setDemoData(d)}>{d === "sample" ? "Sample" : "Live"}</button>)}</span></div>
              {onTheme && <div className="ow-cm-r"><span>Theme</span><span className="ow-cm-seg">{(["town", "galaxy"] as const).map((t) =>
                <button type="button" key={t} aria-pressed={theme === t} onClick={() => { setOpen(false); onTheme(t); }}>{t === "town" ? "Town" : "Galaxy"}</button>)}</span></div>}
              {!galaxy && <div className="ow-cm-r"><span>Style</span><span className="ow-cm-seg">{STYLES.map(([k, name]) =>
                <button type="button" key={k} data-style={k} aria-pressed={style === k} onClick={() => { setStyle(k); saveStyle(k); }}>{name}</button>)}</span></div>}
              {showSky && <div className="ow-cm-r"><span>Time</span><span className="ow-cm-seg">
                <button type="button" aria-pressed={tm === "auto"} title={pl === "ok" ? "By the sun where you are" : "By the clock (6 to 18 is noon)"} onClick={() => setTod("auto")}>Auto{tm === "auto" ? (tod === "noon" ? " ☀" : " ☾") : ""}</button>
                {(["noon", "night"] as const).map((t) =>
                <button type="button" key={t} aria-pressed={tm === t} title="T" onClick={() => setTod(t)}>{t === "noon" ? "☀ Noon" : "☾ Night"}</button>)}</span></div>}
              {showSky && <div className="ow-cm-r"><span>Weather</span><span className="ow-cm-seg">
                <button type="button" aria-pressed={wm === "auto"} title={pl === "ok" ? "The real weather where you are, read each 30 min" : pl === "no" ? "No place: the browser did not give it, so Clear" : pl === "err" ? "The weather service did not answer, so Clear" : "Asks the browser for your place"}
                  onClick={() => setWx("auto")}>Auto{wm === "auto" ? " · " + (pl === "ok" ? wxWord(wx) : "no place") : ""}</button>
                {(["clear", "rain", "snow"] as const).map((x) =>
                <button type="button" key={x} aria-pressed={wm === x} title="W" onClick={() => setWx(x)}>{wxWord(x)}</button>)}</span></div>}
              {/* house tags hidden until the camera comes close, All shows every one (the owner, 2026-12-29); town only (town3d.ts) */}
              {showTags && <div className="ow-cm-r"><span>Tags</span><span className="ow-cm-seg">
                <button type="button" aria-pressed={!tagAll} title="A house's tag shows when you come close to it" onClick={() => setTagsAll(false)}>Near</button>
                <button type="button" aria-pressed={tagAll} title="Show every house's tag" onClick={() => setTagsAll(true)}>All</button></span></div>}
              {showSky && <p className="ow-cm-hint">Shortcuts: T time · W weather</p>}
            </div>
          )}
        </Popup>
      )}
    </div>
  );
}

function Path({ w, towers, plans, go }: { w: Where; towers: Tower[]; plans: Plan[]; go: (w: Where) => void }) {
  const t = w.at !== "town" && w.at !== "ship" && w.at !== "ux" ? towers.find((x) => x.id === w.project) : undefined;
  const p = w.at === "floor" ? plans.find((x) => x.id === w.plan) : undefined;
  return (
    <nav className="ow-path" aria-label="Where you are">
      {w.at !== "town" && <button className="ow-back" onClick={() => go(w.at === "floor" ? { at: "building", project: w.project } : { at: "town" })}>‹ Back (Esc)</button>}
      <button className="ow-crumb" onClick={() => go({ at: "town" })}>Town</button>
      {t && <>› <button className="ow-crumb" onClick={() => go({ at: "building", project: t.id })}>{t.name}</button></>}
      {p && <>› <span className="ow-crumb on">{p.title}</span></>}
    </nav>
  );
}


export function OfficeWarm({ plans: _shown, onOpenItem: outItem, onOpenSession: outSession, full = false, bridges, onStart }: { plans: Plan[]; onStart?: OfficeStart; onOpenItem?: (id: string) => void; onOpenSession?: (id: string) => void; full?: boolean; bridges?: Bridges }) {
  const projects0 = useProjects(), all0 = useAllPlans(), live = useRuns(), inbox = useInbox(), results = useResultItems(), steps0 = useAllSteps(), checks = useCheckRuns(), settings = useProjectSettings();
  // the demo with Sample data reads made-up names (demoMask.ts; the owner, 2026-12-31: "C. Switch for both")
  const sample = useDemoSample();
  const projects = useMemo(() => (sample && projects0 ? maskProjects(projects0) : projects0), [projects0, sample]);
  const all = useMemo(() => (sample && all0 ? maskPlans(all0) : all0), [all0, sample]);
  const steps = useMemo(() => (sample && steps0 ? maskSteps(steps0) : steps0), [steps0, sample]);
  // the real names while Sample plays, for the demo check's leak count (cc/dashboard/demo/demo.mjs)
  useEffect(() => { (window as unknown as { __demoPrivate?: string[] }).__demoPrivate = sample ? [...(projects0 ?? []).filter((x) => !x.builtIn).flatMap((x) => [x.name, ...(x.apps ?? []).map((a) => a.name)]), ...(all0 ?? []).map((x) => x.title)] : undefined; }, [sample, projects0, all0]);
  const [w, setW] = useState<Where>(() => { try { return JSON.parse(sessionStorage.getItem(KEY) ?? "") as Where; } catch { return { at: "town" }; } });
  const went = useRef(false); // you moved since the page opened
  const goNow = (x: Where) => { went.current = true; setW(x); try { sessionStorage.setItem(KEY, JSON.stringify(x)); } catch { /* no storage */ } };
  // the frontoffice panes (OfficePane.tsx; the owner, 2026-12-30: G1 to G14 "A. Build in the Office", "B. Office-made
  // controls per gap"): one pane at a time, Back walks the panes opened before it. In Office fullscreen every Open in the
  // Office opens its pane here (G1: the work tabs are hidden there); beside the work side (Split, Present, the Office tab
  // with a work tab) Open in Inbox and Open session still go to the backoffice tab, which is on screen.
  const [panes, setPanes] = useState<Pane[]>([]);
  const pane = panes.at(-1);
  const openPane = (p: Pane) => { setPanel(null); setWaitsOpen(false); setPanes((s) => [...s.filter((x) => JSON.stringify(x) !== JSON.stringify(p)), p].slice(-8)); };
  const nav: OfficeNav = {
    open: openPane,
    openItem: (id) => openPane({ kind: "item", id }),
    openSession: (id) => openPane({ kind: "session", id }),
    openRun: (id) => openPane({ kind: "run", id }),
    openPlan: (id, tab) => openPane({ kind: "plan", id, tab }),
    toFloor: (project, plan) => { setPanes([]); go({ at: "floor", project, plan, view: "office" }); },
    toHouse: (project) => { setPanes([]); go({ at: "building", project }); },
  };
  useEffect(() => onTotalReport(() => openPane({ kind: "total" })), []); // openTotalReport() from anywhere in the page
  const onOpenItem = full || !outItem ? nav.openItem : outItem;
  const onOpenSession = full || !outSession ? nav.openSession : outSession;
  const paneOf = (p: Pane) => {
    const close = () => setPanes([]), back = panes.length > 1 ? () => setPanes((s) => s.slice(0, -1)) : undefined;
    const k = JSON.stringify(p);
    switch (p.kind) {
      case "item": return <ItemPane key={k} id={p.id} onClose={close} onBack={back} />;
      case "session": return <SessionPane key={k} id={p.id} onClose={close} onBack={back} />;
      case "run": return <RunPane key={k} id={p.id} onClose={close} onBack={back} />;
      case "plan": return <PlanPane key={k} id={p.id} tab={p.tab} onClose={close} onBack={back} />;
      case "projects": return <ProjectsPane key={k} id={p.id} onClose={close} onBack={back} />;
      case "records": return <RecordsPane key={k} q={p.q} onClose={close} onBack={back} />;
      case "cost": return <CostPane key={k} onClose={close} onBack={back} />;
      case "bridge": return bridges ? <BridgePane key={k} onClose={close} onBack={back} b={bridges} /> : null;
      case "total": return <TotalReport key={k} projects={projects} onClose={close} />;
    }
  };
  const plans = all ?? [];
  const [theme, setThemeNow] = useState<"town" | "galaxy">(() => { try { return localStorage.getItem(THEME) === "galaxy" ? "galaxy" : "town"; } catch { return "town"; } });
  const setTheme = (t: "town" | "galaxy") => { setThemeNow(t); try { localStorage.setItem(THEME, t); } catch { /* no storage */ } };
  // zoom (the owner, 2026-12-16: "I want the zoom in animation goes from building view to floor view then to office view, and
  // the zoom out animation in each transition"; "I'll need the animation from town to inside building to inside floor"; then
  // "the animation will be zoom in when goes inside and zoom out when goes outside, so a click will zoom inside not reload
  // animation like current"): one camera move, never a fade to blank and a new start. In: the level you are on stays and
  // grows around the tapped tower or floor while the inside grows out of that same spot to fill the view. Out: the inside
  // shrinks back into the spot it came from while the outside comes back around it. Both levels are on screen the whole move.
  const depthOf = (x: Where) => (x.at === "town" ? 0 : x.at === "building" || x.at === "ship" || x.at === "ux" ? 1 : 2);
  const inWorld = (x: Where) => !(x.at === "town" && theme === "galaxy");
  const link = useRef<WorldLink>({});
  // where the camera has landed ("street:<project>"): the building's front and floor list show only then
  const [landed, setLanded] = useState("");
  link.current.setLanded = setLanded;
  // the report flight (the owner, 2026-12-31; his go: "done then push"): from the press of Report on every project until the Total report opens
  const [flight, setFlight] = useState<Flight | null>(null);
  const onStatus = (k: "start" | "run" | "fail", id?: string) => {
    if (k === "start") { const f = link.current.flight; if (!f?.start()) return false; f.end(() => setFlight((x) => x && { ...x, done: true })); setPanel(null); setPanes([]); setWaitsOpen(false);
      setFlight({ run: "", at: new Date().toISOString(), back: false, done: false }); return true; }
    else if (k === "run") setFlight((x) => x && { ...x, run: id ?? "" });
    else { link.current.flight?.ret(true); setFlight((x) => x && { ...x, back: true }); } };
  // the flight's end, back in the hall: the real Total report opens (TotalReport.tsx, its page-wide open call)
  useEffect(() => { if (flight?.done && landed === "ship:" && w.at === "ship") { openTotalReport(); setFlight(null); } }, [flight?.done, landed, w.at]); // eslint-disable-line react-hooks/exhaustive-deps
  const depth = depthOf(w);
  const wrapRef = useRef<HTMLDivElement>(null), oldRef = useRef<HTMLDivElement>(null), newRef = useRef<HTMLDivElement>(null);
  const tap = useRef<Box | null>(null); // the tapped thing, in the level's own coordinates
  const entry = useRef<(Entry | null)[]>([null, null, null]); // where each level was entered from (in the level above)
  const last = useRef<{ key: string; node: React.ReactNode } | null>(null);
  const [trans, setTrans] = useState<Trans | null>(null);
  const still = () => typeof matchMedia === "function" && matchMedia("(prefers-reduced-motion: reduce)").matches;
  const go = (x: Where, target?: DOMRect) => {
    const d = depthOf(x), wrap = wrapRef.current;
    if (trans) return; // one move at a time
    if (inWorld(w) && inWorld(x)) { if (d > depth) entry.current[d] = null; goNow(x); return; } // the live town flies its camera
    if (target && wrap) { const wr = wrap.getBoundingClientRect(); tap.current = { x: target.left - wr.left, y: target.top - wr.top, w: target.width, h: target.height }; } // the exact spot to go through (the tower door)
    if (d === depth || still() || !wrap || !last.current) { if (d > depth) entry.current[d] = null; goNow(x); return; }
    const sc = scrollerOf(wrap), wr = wrap.getBoundingClientRect(), vr = viewOf(sc);
    const above = Math.max(0, vr.top - wr.top); // how far the level is scrolled past the top of the view
    const W = wr.width, H = Math.max(160, Math.min(vr.bottom, wr.bottom) - Math.max(vr.top, wr.top));
    let R: Box, shiftNew = 0;
    if (d > depth) {
      R = tap.current ?? { x: W * 0.35, y: above + H * 0.35, w: W * 0.3, h: H * 0.3 };
      entry.current[d] = { box: R, above, list: wrap.querySelector<HTMLElement>(".ow-zoom .ow-body")?.scrollTop ?? 0 };
      R = { ...R, y: R.y - above };
    } else {
      const e = entry.current[d + 1];
      R = e ? { ...e.box, y: e.box.y - e.above } : { x: W * 0.35, y: H * 0.35, w: W * 0.3, h: H * 0.3 };
      shiftNew = e?.above ?? 0;
    }
    setTrans({ dir: d > depth ? "in" : "out", from: last.current, R, W, H, shiftOld: above, shiftNew, sc, list: d < depth ? entry.current[d + 1]?.list ?? 0 : 0 });
    goNow(x);
  };
  useLayoutEffect(() => {
    if (!trans) return;
    const o = oldRef.current, n = newRef.current;
    if (!o || !n) { setTrans(null); return; }
    if (trans.list) { const b = n.querySelector<HTMLElement>(".ow-body"); if (b) b.scrollTop = trans.list; } // back out: the floor list is where you left it
    scrollBy(trans.sc, -trans.shiftOld); // the level top now sits at the view top; the old level is shifted up the same, so nothing jumps
    const { R, W, H } = trans;
    // one camera: the scale grows by the same factor every moment (k ** p), and the tapped spot slides to the middle of the
    // view; the inside is the same camera seen one level down (scale / k), so it stays inside the spot the whole move
    const k = Math.min(60, Math.max(1.6, Math.max(W / R.w, H / R.h)));
    const rx = R.x + R.w / 2, ry = R.y + R.h / 2, vx = W / 2, vy = H / 2;
    // a layer drawn shifted up by sh (its scroll place) is moved in its own coordinates: a view point y is its point y + sh
    const shO = trans.dir === "in" ? trans.shiftOld : trans.shiftNew, shI = trans.dir === "in" ? trans.shiftNew : trans.shiftOld;
    const cam = (p: number) => { const s = k ** p, cx = rx + (vx - rx) * p, cy = ry + (vy - ry) * p;
      return { outer: `translate(${cx - s * rx}px, ${cy + shO - s * (ry + shO)}px) scale(${s})`, inner: `translate(${cx - (s / k) * vx}px, ${cy + shI - (s / k) * (vy + shI)}px) scale(${s / k})` }; };
    const N = 12, ps = Array.from({ length: N + 1 }, (_, i) => i / N);
    const fade = (p: number, a: number, b: number) => Math.min(1, Math.max(0, (p - a) / (b - a)));
    // inside shows once the spot has grown big (from 45 % of the move), the outside goes when the inside fills the view
    const innerK = ps.map((p) => ({ offset: p, transform: cam(p).inner, opacity: fade(p, 0.45, 0.75) }));
    const outerK = ps.map((p) => ({ offset: p, transform: cam(p).outer, opacity: 1 - fade(p, 0.7, 0.95) }));
    const back = (f: Keyframe[]) => f.map((x) => ({ ...x, offset: 1 - (x.offset as number) })).reverse();
    const opt: KeyframeAnimationOptions = { duration: ZOOM_MS, easing: "cubic-bezier(0.45, 0, 0.25, 1)", fill: "both" };
    const inner = trans.dir === "in" ? n : o, outer = trans.dir === "in" ? o : n;
    const ia = inner.animate(trans.dir === "in" ? innerK : back(innerK), opt), oa = outer.animate(trans.dir === "in" ? outerK : back(outerK), opt);
    let gone = false;
    oa.finished.then(() => {
      if (gone) return;
      flushSync(() => setTrans(null));
      ia.cancel(); oa.cancel();
      scrollBy(trans.sc, trans.shiftNew); // back out: the level above comes back where you left it
    }, () => undefined);
    return () => { gone = true; };
  }, [trans]);
  // one screen high (the owner, 2026-12-16: "fit and do scroll." / "all the view must fit the screen high"): the Office
  // reaches from its top to the bottom of the pane or window it sits in; inside, a long list scrolls in its own box
  const [fitH, setFitH] = useState(0);
  useLayoutEffect(() => {
    const wrap = wrapRef.current; if (!wrap) return;
    // looked up again at every fit: past 900 px the pane scrolls, under it the page does (a pane kept from the other side made
    // the Office shrink a pixel a frame, or stand taller than its pane)
    const paneOf = () => { for (let p = wrap.parentElement; p && p !== document.body; p = p.parentElement) { const y = getComputedStyle(p).overflowY; if (y === "auto" || y === "scroll") return p; } return null; };
    let seen: HTMLElement | null = null;
    const fit = () => {
      const pane = paneOf(); if (pane !== seen) { if (seen) ro.unobserve(seen); if (pane) ro.observe(pane); seen = pane; }
      const r = wrap.getBoundingClientRect(), full = !!wrap.closest(".app.split.full");
      const h = pane
        ? pane.clientHeight - (r.top - pane.getBoundingClientRect().top - pane.clientTop + pane.scrollTop) - parseFloat(getComputedStyle(pane).paddingBottom || "0")
        : window.innerHeight - (full ? 0 : 8); // the page scrolls (a phone): the Office is one screen high, under what sits above it; Office fullscreen: to the very bottom
      setFitH(Math.max(full ? 1 : MIN_FIT, Math.floor(h))); // fullscreen has nothing to scroll, so what is taller than the screen is out of reach (iPhone Safari on its side leaves 292 px)
    };
    const ro = new ResizeObserver(fit); fit(); ro.observe(document.documentElement); window.addEventListener("resize", fit);
    return () => { ro.disconnect(); window.removeEventListener("resize", fit); };
  }, [!!projects && !!all]);
  const zoom = (node: React.ReactNode) => {
    const key = depth + ":" + (w.at !== "town" && w.at !== "ship" && w.at !== "ux" ? w.project : w.at) + ":" + (w.at === "floor" ? w.plan : "");
    if (!trans) last.current = { key, node };
    return (
      <div ref={wrapRef} className="ow-zoomwrap" data-zoom={trans?.dir ?? "none"} style={fitH ? { height: fitH } : undefined} onClickCapture={(e) => {
        if (trans) { e.stopPropagation(); e.preventDefault(); return; }
        const wr = e.currentTarget.getBoundingClientRect(), t = e.target as HTMLElement;
        const hit = t.closest("button, a, [role=button]");
        const b = hit && !(hit instanceof HTMLCanvasElement) ? hit.getBoundingClientRect() : new DOMRect(e.clientX - 60, e.clientY - 60, 120, 120);
        const cw = Math.max(120, b.width), ch = Math.max(120, b.height); // a small label still zooms around its own spot
        tap.current = { x: b.left + b.width / 2 - cw / 2 - wr.left, y: b.top + b.height / 2 - ch / 2 - wr.top, w: cw, h: ch };
      }}>
        {trans && trans.from.key !== key && <div key={trans.from.key} ref={oldRef} className="ow-zoom old" aria-hidden="true" style={{ top: -trans.shiftOld, zIndex: trans.dir === "in" ? 1 : 2 }}>{trans.from.node}</div>}
        <div key={key} ref={newRef} className="ow-zoom" style={trans ? { top: -trans.shiftNew, zIndex: trans.dir === "in" ? 2 : 1 } : undefined}>{node}</div>
      </div>
    );
  };
  const open = useMemo(() => (inbox ?? []).filter(isOpen), [inbox]);
  const [tick, setTick] = useState(0);
  useEffect(() => { const i = setInterval(() => setTick((n) => n + 1), 30000); return () => clearInterval(i); }, []);
  const now = useMemo(nowSec, [tick, live]);
  const towers = useMemo(() => { const t = towersOf(projects ?? [], plans, live ?? [], open, now, defaultOf(settings, projects ?? [])), want = Number(import.meta.env.VITE_OFFICE_COUNT ?? 0);
    // check builds only (VITE_OFFICE_COUNT=30): the town with exactly that many projects, the ones past the real list invented
    // and empty ("Sample 12"), to check the grown town at any size; not set in the shipped build
    if (!want || !projects) return t;
    return [...t.slice(0, want), ...Array.from({ length: Math.max(0, want - t.length) }, (_, k) => ({ id: "sample-" + (t.length + k + 1), name: "Sample " + (t.length + k + 1), colour: "#8a8f98", slot: projects.length + k, plans: [], floors: [] }))];
  }, [projects, plans, live, open, now, settings]);
  // the house you stand in is gone (archived or deleted): back to the town
  const shut = "project" in w && !!projects && !!all && !!live && !towers.some((t) => t.id === w.project);
  if (shut) goNow({ at: "town" }); // said while drawing, so the town stays on the page and the camera flies out of the house
  // sessions with no plan, the last 24 hours (the owner, 2026-12-19: "B. Last 24 hours"): walkers in the town, ships in the
  // galaxy; the reads start at the top of the hour 24 h back, so their key changes once an hour, not every tick
  const since = useMemo(() => new Date(Math.floor((Date.now() - FREE_HOURS * 3600e3) / 3600e3) * 3600e3).toISOString(), [Math.floor(now / 3600)]);
  const sessions0 = useSessions(false), sessions = useMemo(() => (sample && sessions0 ? maskSessions(sessions0) : sessions0), [sessions0, sample]), beats = useBeatsSince(since), runs24 = useRunsSince(since);
  const free = useMemo(() => { const f = freeOf(sessions ?? [], plans, runs24 ?? [], beats ?? [], now), n = Number(import.meta.env.VITE_OFFICE_WALK ?? 0);
    // check builds only (VITE_OFFICE_WALK=24): that many invented live sessions with no plan, to see walkers on every street
    return n ? [...f, ...Array.from({ length: n }, (_, k) => ({ id: "walk-" + k, t: "Sample walk " + (k + 1), live: true, lastAt: new Date(now * 1000).toISOString() }))] : f;
  }, [sessions, plans, runs24, beats, now]);
  const xp = useMemo(() => (results && steps && checks ? xpOfPlans(plans, steps, checks, results, now) : null), [plans, steps, checks, results, now]);
  // the orchestration parts (OfficeOrch.tsx) and the HUD switch (the owner, 2026-12-20: "has a button to hide the HUD"; H)
  const [panel, setPanel] = useState<Panel>(null), [waitsOpen, setWaitsOpen] = useState<boolean | string[]>(false); // true: all that waits; a list: these plans only (≡ in a house or on a floor)
  const showWaits = (of: true | string[]) => { setPanel(null); setPanes([]); setWaitsOpen(of); };
  const [hud, setHudNow] = useState(() => { try { return localStorage.getItem("aad.office.hud") !== "off"; } catch { return true; } });
  const setHud = (on: boolean) => { setHudNow(on); try { localStorage.setItem("aad.office.hud", on ? "on" : "off"); } catch { /* no storage */ } };
  // the Office demo (officeDemo.ts; the owner, 2026-12-31: "I need a plan to run demo with rerunnable feature and one button
  // click to start the demo feature in fullscreen office view", then "I need the report flight and the demo now")
  const [demo, setDemo] = useState<DemoState>({ on: false, scene: 0, name: "", ended: false });
  const live$ = useRef({ w, go, onStatus, flight, towers }); live$.current = { w, go, onStatus, flight, towers };
  useEffect(() => { const ctx: DemoCtx = {
    where: () => live$.current.w,
    go: (x) => live$.current.go(x),
    pick: () => { const t = [...live$.current.towers].filter((x) => x.plans.length > 0).sort((a, b) => b.plans.length - a.plans.length || a.id.localeCompare(b.id))[0];
      return t ? { project: t.id, plan: t.plans[0].id } : null; },
    flight: () => !!live$.current.onStatus("start"),
    totalOpen: () => !!document.querySelector(".tr-top"),
    clear: () => { setPanel(null); setPanes([]); setWaitsOpen(false); if (live$.current.flight) { link.current.flight?.ret(true); setFlight(null); } },
  }; setDemoCtx(ctx); const off = onDemo(setDemo); return () => { off(); setDemoCtx(null, ctx); }; }, []); // eslint-disable-line react-hooks/exhaustive-deps
  // leaving fullscreen (Esc, Leave) ends the demo and puts the Office back
  useEffect(() => { if (!full && demo.on) demoRun.stop(); }, [full]); // eslint-disable-line react-hooks/exhaustive-deps
  // on a phone the dock fills the bottom: the demo bar stands just above it (its height changes with its rows)
  const demoRef = useRef<HTMLDivElement>(null);
  // the dock is the bar's sibling (both come from orch())
  useLayoutEffect(() => { const el = demoRef.current, box = el?.parentElement; if (!el || !box) return;
    const place = () => { const d = box.querySelector<HTMLElement>(".oo-dock"), narrow = box.getBoundingClientRect().width <= 600;
      if (!d || !narrow) { el.style.bottom = ""; return; } const b = box.getBoundingClientRect(), r = d.getBoundingClientRect(); el.style.bottom = Math.round(b.bottom - r.top + 8) + "px"; };
    place(); const ro = new ResizeObserver(place); const d = box.querySelector(".oo-dock"); if (d) ro.observe(d); ro.observe(box); return () => ro.disconnect(); });
  const demoBar = (
    <div ref={demoRef} className="oo-demo" data-demo={demo.on ? (demo.ended ? "end" : "on") : "off"}>
      {demo.on && <span className="oo-demo-st" role="status">{demo.ended ? "Demo done" : <>Demo {demo.scene + 1}/{demoRun.scenes().length}<span className="oo-wide"> · {demo.name}</span></>}</span>}
      <button className="oo-b oo-st" title={demo.on ? "Play the demo again from the start" : "Play the Office demo in fullscreen"} onClick={() => demoRun.start()}>{demo.on ? "▶ Replay" : "▶ Demo"}</button>
      {demo.on && <button className="oo-b oo-st" title="End the demo and go back (Esc)" onClick={() => demoRun.stop()}>Stop</button>}
    </div>
  );
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      if (!plainKeyFor(e, wrapRef.current)) return;
      if (e.key.toLowerCase() === "h") { e.preventDefault(); setHudNow((on) => { const v = !on; try { localStorage.setItem("aad.office.hud", v ? "on" : "off"); } catch { /* no storage */ } return v; }); }
      // Escape goes one step out: the open panel, then the level (a popup that has the focus took the key already); in the
      // town the next one leaves Present or Fullscreen (Split.tsx)
      else if (e.key === "Escape" && !e.defaultPrevented) outRef.current(e);
    };
    document.addEventListener("keydown", key); return () => document.removeEventListener("keydown", key);
  }, []);
  const outRef = useRef<(e: KeyboardEvent) => void>(() => undefined);
  outRef.current = (e) => {
    const up = officeBack(w);
    if (closeLast()) { /* the top popup over the Office is closed */ }
    else if (pane) setPanes([]);
    else if (panel || waitsOpen) { setPanel(null); setWaitsOpen(false); }
    else if (up) go(up);
    else return;
    e.preventDefault();
  };
  // the focus follows the camera: the tag or row you pressed is gone on the next level, and the focus went to nothing; it
  // goes to Back there, and in the town to the house you came from
  const from = useRef("");
  useEffect(() => {
    const box = wrapRef.current, a = document.activeElement;
    if (box && went.current && (!a || a === document.body)) box.querySelector<HTMLElement>(w.at === "town" ? `[data-tower="${CSS.escape(from.current)}"]` : "button.ow-cm-t")?.focus({ preventScroll: true });
    if ("project" in w) from.current = w.project;
  }, [landed]); // eslint-disable-line react-hooks/exhaustive-deps -- once per landing
  // the Report leader's ask box lives in the mothership's hall only: leaving the hall closes it
  useEffect(() => { if (w.at !== "ship") setPanel((p) => (p?.kind === "ask" || p?.kind === "report" ? null : p)); if (w.at !== "ux") setPanel((p) => (p?.kind === "uxask" ? null : p)); setWaitsOpen((v) => v === true); }, [w.at]);
  // check builds only: sessionStorage aad.office.uxprojects = the projects forced as JSON (the ask box's rows)
  const uxAskReal = projects, uxAskProjects = useMemo(() => { try { const f = sessionStorage.getItem("aad.office.uxprojects"); if (f) return JSON.parse(f) as typeof uxAskReal; } catch { /* no storage */ } return uxAskReal; }, [uxAskReal]);
  const sessionNames = useMemo(() => new Map((sessions ?? []).map((x) => [x.id, x.title])), [sessions]);
  const liveRuns = useMemo(() => (live ?? []).filter((r) => r.action !== "stop" && r.action !== "job_stop"), [live]);
  // live = at work now; paused and waiting runs go to their own "held" list (the owner, 2026-12-20)
  // a run whose turn ended while its agents still work counts as live, "agents at work (n)" (the owner's pick, 2026-12-30: "A. All 3 fixes")
  const atWork = useAgentsAtWork();
  const workRuns = useMemo(() => withAtWork(liveRuns.filter((r) => RUN_AT_WORK.has(r.status)), atWork.filter((r) => !liveRuns.some((x) => x.id === r.id))), [liveRuns, atWork]);
  const heldRuns = useMemo(() => liveRuns.filter((r) => RUN_HELD.has(r.status)), [liveRuns]);
  // a free session at work (heartbeat under 3 min) counts as live once; one the dashboard started already has its run row
  const freeLive = useMemo(() => free.filter((f) => f.live && !workRuns.some((r) => r.sessionId === f.id)).map((f) => ({ id: f.id, t: f.t })), [free, workRuns]);
  const failed24 = useMemo(() => (runs24 ?? []).filter((r) => r.status === "failed").sort((a, b) => (b.createdAt ?? "").localeCompare(a.createdAt ?? "")), [runs24]);
  if (!projects || !all) return <p className="muted">Loading the town</p>;
  // a short read gap (the plan list refreshing) never moves you: the place waits, with a way back
  const gap = (what: string) => <div ref={wrapRef} className="ow"><Path w={{ at: "town" }} towers={towers} plans={plans} go={go} /><p className="muted">Reading {what}</p><button className="ow-back" onClick={() => go({ at: "town" })}>‹ Back (Esc)</button></div>;
  if (w.at !== "town" && w.at !== "ship" && w.at !== "ux" && !towers.some((t) => t.id === w.project)) return gap("the project");
  const sumXp = (ps: Plan[]) => ps.reduce((a, p) => a + (xp?.[p.id]?.xp ?? 0), 0);
  const daysOf = (ps: Plan[]) => ps.flatMap((p) => xp?.[p.id]?.days ?? []);
  // the orchestration parts, the same in the town and the galaxy (the owner, 2026-12-20: "yes the dock in galaxy theme")
  const orch = (tower?: Tower) => (
    <>
      <OrderDock live={workRuns.length + freeLive.length} held={heldRuns.length} waits={open.length} failed={failed24.length} panel={panel} setPanel={(p) => { setPanel(p); setWaitsOpen(false); setPanes([]); }}
        waitsOpen={!!waitsOpen} onStart={onStart && !projects.find((p) => p.id === tower?.id)?.archivedAt ? ((plan) => { setPanes([]); onStart(plan ? "plan" : "session", tower?.id ?? "", folderOf(tower)); }) : undefined}
        onWaits={() => { setPanel(null); setPanes([]); setWaitsOpen(!waitsOpen); }} />
      {pane && paneOf(pane)}
      <BridgeChip b={bridges} onOpen={() => nav.open({ kind: "bridge" })} />
      {panel?.kind === "now" && <NowPanel names={sessionNames} show={panel.show} live={workRuns} free={freeLive} held={heldRuns} failed={failed24} plans={plans} steps={steps ?? []} towers={towers}
        onClose={() => setPanel(null)} onFloor={(project, id) => { setPanel(null); go({ at: "floor", project, plan: id, view: "office" }); }} onOpenSession={onOpenSession} />}
      {panel?.kind === "ask" && w.at === "ship" && <AskSheet items={results ?? []} onClose={() => setPanel(null)} onOpenItem={onOpenItem} onOpenSession={onOpenSession} onStatus={onStatus} />}
      {flight && !flight.done && <FlightBar f={flight} ctl={link.current.flight} items={results ?? []} onBack={() => setFlight((x) => x && { ...x, back: true })} />}
      {panel?.kind === "report" && w.at === "ship" && <ProjectReport project={panel.project} onClose={() => setPanel(null)} onOpenItem={onOpenItem}
        onWalk={(id) => { setPanel(null); go({ at: "building", project: id }); }} />}
      {panel?.kind === "uxask" && w.at === "ux" && <UxAskSheet projects={inUse(uxAskProjects ?? [])} items={results ?? []} onClose={() => setPanel(null)} onOpenItem={onOpenItem} onOpenSession={onOpenSession} />}
      {waitsOpen && <WaitsPanel items={waitsOpen === true ? open : open.filter((x) => waitsOpen.includes(x.planId ?? ""))} plans={plans} onOpen={onOpenItem} onClose={() => setWaitsOpen(false)} />}
      {demoBar}
      <button className={"oo-b oo-st oo-hud" + (hud ? "" : " off")} aria-pressed={!hud} title={hud ? "Hide the HUD: only the town shows (H)" : "Show the HUD (H)"}
        onClick={() => setHud(!hud)}><span className="oo-wide">{hud ? "Hide HUD" : "Show HUD"}</span><span className="oo-narrow">{hud ? "HUD ▾" : "HUD ▴"}</span></button>
    </>
  );
  if (w.at === "town" && theme === "galaxy") {
    return <OfficeNavProvider value={nav}>{zoom(
      <div className="ow" data-office="town" data-theme="galaxy" data-hud={hud ? "on" : "off"}>
        <GalaxyView towers={towers} plans={plans} live={live ?? []} inbox={inbox ?? []} free={free} onOpenSession={onOpenSession}
          menu={<OfficeMenu onWaits={() => showWaits(true)} items={open} stats={[["Projects", String(towers.length)], ["Plans", String(plans.length)]]} theme="galaxy" onTheme={setTheme} />}
          onFloor={(project, plan) => go({ at: "floor", project, plan, view: "office" })} onBuilding={(project) => go({ at: "building", project })} />
        {orch()}
      </div>
    )}</OfficeNavProvider>;
  }
  // town, building and floor are one live 3D town (the owner, 2026-12-18): the camera flies between them; the building's
  // approved front stands over the street ("B. Approved front, live town behind"), the floor is the house cut open
  // ("B. Near walls low"), so nothing on screen swaps
  const tower = w.at !== "town" && w.at !== "ship" && w.at !== "ux" ? towers.find((t) => t.id === w.project)! : undefined;
  const plan = w.at === "floor" ? plans.find((p) => p.id === w.plan) : undefined;
  if (w.at === "floor" && !plan) return gap("the plan");
  // the floor opens at its own storey: floor n of N, as the floor rows number it (1 = ground, the newest plan on top)
  const fi = tower && plan ? tower.plans.findIndex((p) => p.id === plan.id) : -1;
  const lv: Level = w.at === "town" ? { kind: "town", id: "" } : w.at === "ship" ? { kind: "ship", id: "" } : w.at === "ux" ? { kind: "ux", id: "" } : w.at === "building" ? { kind: "street", id: w.project }
    : { kind: "cut", id: w.project, ...(tower && fi >= 0 ? { n: tower.plans.length - fi, N: tower.plans.length } : {}) };
  const total = sumXp(plans);
  const best = xp ? [...plans].sort((a, b) => (xp[b.id]?.week ?? 0) - (xp[a.id]?.week ?? 0))[0] : undefined;
  const pxp = tower ? sumXp(tower.plans) : 0;
  return (
    <OfficeNavProvider value={nav}>
    <div ref={wrapRef} className="ow-zoomwrap ow-world" data-zoom="none" data-pane={pane ? "on" : "off"} data-hud={hud ? "on" : "off"} style={fitH ? { height: fitH } : undefined}>
      <div className="ow" data-office={w.at} data-project={tower?.id} data-plan={plan?.id}>
        {/* the corner: ≡ and the place's title only, like the galaxy (the owner, 2026-12-18: "the building town need the top left
            corner reduce work, and fullscreen town view like galaxy theme"); the level, the theme and what waits sit in the ≡ menu */}
        <Town towers={towers} level={lv} link={link} onPick={(id) => go({ at: "building", project: id })} onShip={() => go({ at: "ship" })} onUx={() => go({ at: "ux" })} onUxAsk={() => { setWaitsOpen(false); setPanes([]); setPanel(panel?.kind === "uxask" ? null : { kind: "uxask" }); }} free={free} onOpenSession={onOpenSession} direct={full}
          onAsk={() => { setWaitsOpen(false); setPanes([]); setPanel(panel?.kind === "ask" ? null : { kind: "ask" }); }}
          onReport={(id) => { setWaitsOpen(false); setPanes([]); setPanel(panel?.kind === "report" && panel.project === id ? null : { kind: "report", project: id }); }}
          menu={<OfficeMenu onWaits={() => showWaits(true)} items={open} theme="town" onTheme={setTheme}
            stats={xp ? [["Level", `${level(total)} · ${total} XP · streak ${streak(daysOf(plans), now)} d`,
              `Company level ${level(total)}, next level at ${level(total) * XP_LEVEL} XP. Team of the week: ${best && (xp[best.id]?.week ?? 0) > 0 ? `${best.title} (+${xp[best.id].week} XP)` : "no approved work this week"}`]] : [["Level", "reading"]]} />} />
        {w.at === "building" && tower && <WarmFloors key={"w:" + tower.id} plans={tower.plans} />}
        {w.at === "building" && tower && landed === "street:" + tower.id && (
          <div className="ow-over ow-over-b" key={"b:" + tower.id}>
            <div className="ow-head ow-head-c">
              <OfficeMenu onWaits={() => showWaits(tower.plans.map((p) => p.id))} items={open.filter((x) => tower.plans.some((p) => p.id === x.planId))}
                stats={[["Level", `${level(pxp)} · ${tower.plans.length} floor${tower.plans.length === 1 ? "" : "s"}`]]} />
              {/* G11: this house's project (rename, default, apps, its plans and sessions) */}
              <button className="ow-cm-t" data-act="project" title={"The project " + tower.name + ": rename, default, apps, move"} onClick={() => nav.open({ kind: "projects", id: tower.id })}>Project</button>
              <button className="ow-cm-t" title={"Back to the town from " + tower.name + " (Esc)"} onClick={() => go({ at: "town" })}><span aria-hidden="true">‹{" "}</span>Back (Esc)</button>
            </div>
            <FloorRows id={tower.id} steps={steps ?? []} anchors={(id, n, mx) => link.current.anchors?.(id, n, mx) ?? null} canvasOf={() => link.current.canvas?.() ?? null}
              floors={tower.plans.map((p, i) => { const f = tower.floors.find((x) => x.id === p.id)!; return { plan: p, n: tower.plans.length - i, xp: xp?.[p.id]?.xp ?? 0, working: f.working, waits: f.waits }; })}
              onPick={(f) => go({ at: "floor", project: tower.id, plan: f.plan.id, view: "office" })} />
          </div>
        )}
        {/* the hall inside the mothership: the corner only (≡, Back, the place), once the camera has landed */}
        {w.at === "ship" && landed === "ship:" && !(flight && !flight.done) && (
          <div className="ow-over ow-over-b ow-over-s" key="ship">
            <div className="ow-head ow-head-c">
              <OfficeMenu onWaits={() => showWaits(true)} items={open} stats={[["Projects", String(towers.length)]]} />
              <button className="ow-cm-t" title="Back to the town from the mothership (Esc)" onClick={() => go({ at: "town" })}><span aria-hidden="true">‹{" "}</span>Back (Esc)</button>
              <span className="ow-cm-t ow-tc-t" title="The hall of the Report mothership: one avatar per project, the Report leader on the dais. Tap a project's name to go to its house.">Report · hall</span>
              {/* the Total report chip (the owner, 2026-12-31: "C. Both"; on a phone it takes a second line under the corner) */}
              <i className="ow-tr-br" aria-hidden="true" />
              <button className="ow-cm-t ow-tr-chip" data-act="total" title="The Total report: every project and plan on the machine screen" onClick={() => nav.open({ kind: "total" })}>▣ Total report</button>
            </div>
          </div>
        )}
        {/* the gate hall inside the UI/UX Hall tower: the corner only (≡, Back, the place), once the camera has landed */}
        {w.at === "ux" && landed === "ux:" && (
          <div className="ow-over ow-over-b ow-over-s" key="ux">
            <div className="ow-head ow-head-c">
              <OfficeMenu onWaits={() => showWaits(true)} items={open} stats={[["Projects", String(towers.length)]]} />
              <button className="ow-cm-t" title="Back to the town from the UI/UX Hall (Esc)" onClick={() => go({ at: "town" })}><span aria-hidden="true">‹{" "}</span>Back (Esc)</button>
              <span className="ow-cm-t ow-tc-t" title="The gate hall of the UI/UX Hall: one gate per wall, one stand per scored rule. Each app with a UI stands at the gate of its worst wall, in the clear court with 0 wall fails, or on a waiting mat by the door when it has no measure yet.">UI/UX · hall</span>
            </div>
          </div>
        )}
        {w.at === "floor" && plan && <Floor key={"f:" + plan.id} plan={plan} w={w} go={go} xp={xp?.[plan.id]} now={now} onOpenItem={onOpenItem} onWaits={() => showWaits([plan.id])} link={link} />}
      </div>
      {w.at === "floor" && plan && w.view === "office" && <RunStrip key={"s:" + plan.id} plan={plan} />}
      {orch(tower)}
    </div>
    </OfficeNavProvider>
  );
}

function Town({ towers, onPick, onShip, onUx, onUxAsk, onAsk, onReport, menu, level: lv = { kind: "town", id: "" }, link, free = [], onOpenSession, direct = false }: { direct?: boolean; towers: Tower[]; onPick: (id: string, door?: DOMRect) => void; onShip?: () => void; onUx?: () => void; onUxAsk?: () => void; onAsk?: () => void; onReport?: (id: string) => void;
  menu?: React.ReactNode; level?: Level; link?: React.MutableRefObject<WorldLink>; free?: FreeSess[]; onOpenSession?: (id: string) => void }) {
  const lvRef = useRef(lv); lvRef.current = lv;
  const atTown = lv.kind === "town";
  // the floor's robots: their role tags sit over the live town
  const [bots, setBots] = useState<Bots>(null);
  const botTags = useRef<Record<string, HTMLElement | null>>({});
  useEffect(() => { if (link) link.current.setBots = setBots; return () => { if (link) link.current.setBots = undefined; }; }, [link]);
  useEffect(() => { scene.current?.roles(bots?.roles ?? [], botTags.current); }, [bots]);
  useEffect(() => { scene.current?.focus(lv.kind, lv.id, lv.n, lv.N); }, [lv.kind, lv.id, lv.n, lv.N]);
  const box = useRef<HTMLDivElement>(null);
  // the door on screen (the owner, 2026-12-16: "zoom inside the door of the building to get into the list of floors")
  const doorOf = (id: string) => { const d = scene.current?.door(id), cv = box.current?.querySelector("canvas"); if (!d || !cv) return undefined; const r = cv.getBoundingClientRect(), kx = r.width / VIEW_W, ky = r.height / VIEW_H; return new DOMRect(r.left + d.x * kx, r.top + d.y * ky, d.w * kx, d.h * ky); };
  const pick = (id: string) => { if (!dragged.current) onPick(id, doorOf(id)); };
  const pickRef = useRef(pick); pickRef.current = pick; const towersRef = useRef(towers); towersRef.current = towers;
  const tags = useRef<Record<string, HTMLElement | null>>({});
  // on a phone a house tag is a state dot (town3d.ts marks it data-dot); a tap on the dot shows the name, a tap on the
  // name walks in, a tap on the open ground closes it (the owner, 2026-12-25: "C. Dots on the phone, names on tap")
  const [openTag, setOpenTag] = useState("");
  useEffect(() => { if (!atTown) setOpenTag(""); }, [atTown]);
  // sessions with no plan: a tag per walker (live), one on the hall; a tap opens the session's card or the hall's list
  const freeTags = useRef<Record<string, HTMLElement | null>>({}), hallTag = useRef<HTMLButtonElement | null>(null);
  const [freeCard, setFreeCard] = useState<{ kind: "walker"; id: string } | { kind: "hall" } | null>(null);
  // the mothership: its "Report" tag in the town (a tap on it or on the ship flies into its hall), the leader's tag in the hall
  const shipTag = useRef<HTMLButtonElement | null>(null), leaderTag = useRef<HTMLButtonElement | null>(null);
  const freeRef = useRef(free); freeRef.current = free;
  const freeKey = free.map((x) => x.id + (x.live ? 1 : 0)).join(",");
  useEffect(() => { scene.current?.free(free, freeTags.current, hallTag.current); }, [freeKey]);
  // the UI/UX Hall tower's beam stops on the house of every project that has an app with a UI (the owner, 2026-12-24: "the
  // UI/UX Hall working unit is the individual app/project which has UI UX"): the project's first app by name (+ how many
  // more), its wall fails added up over the measured apps; no measure yet = null (shown grey, "not measured")
  const sampleUx = useDemoSample(), every0 = useProjects(), every = useMemo(() => (sampleUx && every0 ? maskProjects(every0) : every0), [every0, sampleUx]), uxProjects = useMemo(() => inUse(every ?? []), [every]);
  const uxApps = useMemo(() => { const m: Record<string, { app: string; fails: number | null }> = {};
    for (const p of uxProjects) { const a = p.apps ?? []; if (!a.length) continue; const got = a.filter((x) => x.walls !== undefined);
      m[p.id] = { app: a[0].name + (a.length > 1 ? " +" + (a.length - 1) : ""), fails: got.length ? got.reduce((n, x) => n + (x.walls ?? 0), 0) : null }; }
    return m; }, [uxProjects]);
  const uxRef = useRef(uxApps); uxRef.current = uxApps; const uxKey = JSON.stringify(uxApps);
  useEffect(() => { scene.current?.ux(uxApps); }, [uxKey]);
  // the gate hall inside the tower: every app of every project (its wall fails, the count per wall when the check gave
  // it, its small tap targets); null = no measure yet, it waits on a mat by the door ("A. Waiting mats by the door")
  const uxList = useMemo(() => uxProjects.flatMap((p) => (p.apps ?? []).map((a) => ({ pid: p.id, app: a.name, walls: a.walls ?? null, by: a.by, taps: a.taps ?? null }))), [uxProjects]);
  const uxListRef = useRef(uxList); uxListRef.current = uxList; const uxListKey = JSON.stringify(uxList);
  useEffect(() => { scene.current?.uxHall(uxList); }, [uxListKey]);
  const onUxRef = useRef(onUx); onUxRef.current = onUx; const onUxAskRef = useRef(onUxAsk); onUxAskRef.current = onUxAsk;
  const scene = useRef<Awaited<ReturnType<typeof import("./office3d/town3d").runTown3d>> | null>(null);
  // the scene starts over only when the land has to grow for a new house (40 places are laid out at the start,
  // town3d.ts); any other project that comes or goes changes its own house in the running scene (scene.set)
  const shape = Math.max(40, ...towers.map((t) => t.slot + 1));
  const [side, setSide] = useState("North");
  const [tod, setTodHere] = useState<Tod>(todNow); // the same hour in the town and in the houses (office3d/styles.ts)
  useEffect(() => onTod((t) => { setTodHere(t); scene.current?.time(t); }), []);
  const [wx, setWxHere] = useState<Wx>(wxNow);
  useEffect(() => onWx((x) => { setWxHere(x); scene.current?.weather(x); }), []);
  useEffect(() => startSky(), []);   // auto time and weather while the town is open (office3d/styles.ts)
  const run = useMemo(() => async (st: Stage) => {
    // the town in real 3D (the owner, 2026-12-17: "B: Full 3D town in our engine"; city v3 "Build as shown")
    const { runTown3d } = await import("./office3d/town3d");
    scene.current = await runTown3d(st, towersRef.current, tags.current);
    scene.current.set(towersRef.current); // a project may have come while the scene was read
    scene.current.time(todNow()); scene.current.weather(wxNow());
    place();
    if (lvRef.current.kind !== "town") scene.current.focus(lvRef.current.kind, lvRef.current.id, lvRef.current.n, lvRef.current.N);
    scene.current.roles(botsRef.current?.roles ?? [], botTags.current);
    scene.current.free(freeRef.current, freeTags.current, hallTag.current);
    scene.current.ux(uxRef.current);
    scene.current.uxHall(uxListRef.current);
    // the leader's tag opens her ask box; an app's name walks to its project's house when the town has one
    scene.current.uxTap(() => { if (!dragged.current) onUxRef.current?.(); }, () => { if (!dragged.current) onUxAskRef.current?.(); }, (pid) => { if (!dragged.current && towersRef.current.some((x) => x.id === pid)) pickRef.current(pid); });
    scene.current.shipTags(shipTag.current, leaderTag.current);
    (window as unknown as { __town?: unknown }).__town = scene.current; // read by the Office checks, as the galaxy's __galaxy
    if (link) link.current.flight = scene.current.reportFlight;
    scene.current.land((k, id) => link?.current.setLanded?.(k + ":" + id));
    if (link) { link.current.anchors = (id, n, mx) => scene.current?.anchors(id, n, mx) ?? null; link.current.canvas = () => box.current?.querySelector("canvas") ?? null; }
    return scene.current;
  }, [shape]);
  useEffect(() => { scene.current?.set(towers); }, [towers]);
  const botsRef = useRef<Bots>(null); botsRef.current = bots;
  // a resize frames the level again only while you have not moved the camera yourself: in the town, or in the house or hall you are in
  const moved = useRef({ town: false, inside: false });
  const here = () => (lvRef.current.kind === "town" ? "town" : "inside");
  useEffect(() => { moved.current.inside = false; }, [lv.kind, lv.id, lv.n]);
  const place = () => scene.current?.resized(moved.current[here()]);
  useLayoutEffect(() => {
    const b = box.current; if (!b) return;
    let last = "";
    const ro = new ResizeObserver(() => { const key = [innerWidth, innerHeight, !!b.closest(".app.split.full"), b.clientWidth, b.clientHeight].join(); if (key !== last) { last = key; requestAnimationFrame(place); } });
    ro.observe(b);
    return () => ro.disconnect();
  }, []);
  // the moves (the owner, 2026-12-17: "how about drag to change the angle view like the galaxy style?", picked "B: Full 3D
  // town in our engine"): drag turns and tilts, Shift or right drag pans, wheel or pinch zooms, two fingers pan;
  // Q / E or the chips still turn a quarter, T noon or night, W clear, rain or snow
  const turn = (d: number) => { moved.current[here()] = true; const s = scene.current?.turn(d); if (s) setSide(s); };
  const nextTod = () => setTod(todNow() === "noon" ? "night" : "noon");
  const nextWx = () => { const v = wxNow(); setWx(v === "clear" ? "rain" : v === "rain" ? "snow" : "clear"); };
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      if (!plainKeyFor(e, box.current)) return;
      const k = e.key.toLowerCase(); if (k === "q") turn(-1); else if (k === "e") turn(1); else if (k === "t") nextTod(); else if (k === "w") nextWx(); else return;
      e.preventDefault();
    };
    document.addEventListener("keydown", key); return () => document.removeEventListener("keydown", key);
  }, []);
  const dragged = useRef(false), pts = useRef(new Map<number, [number, number]>()), pinch = useRef(0);
  const unit = () => { const r = box.current?.querySelector("canvas")?.getBoundingClientRect(); return r ? { r, k: VIEW_W / r.width, ky: VIEW_H / r.height } : null; };
  const panMode = useRef(false);
  const onPanel = (t: EventTarget) => !!(t as Element).closest(".oo-panel");
  const down = (e: React.PointerEvent) => { if (onPanel(e.target)) return; pts.current.set(e.pointerId, [e.clientX, e.clientY]); dragged.current = false; panMode.current = e.shiftKey || e.button === 2; if (pts.current.size === 2) { const [a, b] = [...pts.current.values()]; pinch.current = Math.hypot(a[0] - b[0], a[1] - b[1]); } };
  const move = (e: React.PointerEvent) => {
    const was = pts.current.get(e.pointerId), u = unit();
    // a mouse with no button down: the house under or near it shows its name (the owner, 2026-12-30: "when mouse close to building then the building name show up like hover")
    if (!was && u && e.pointerType === "mouse" && !pts.current.size) { if (onPanel(e.target)) scene.current?.hover(null); else scene.current?.hover((e.clientX - u.r.left) * u.k, (e.clientY - u.r.top) * u.ky); return; }
    if (!was || !u) return;
    if (dragged.current) scene.current?.hover(null);
    if (dragged.current) moved.current[here()] = true;
    if (pts.current.size >= 2) { const [a0, b0] = [...pts.current.values()]; pts.current.set(e.pointerId, [e.clientX, e.clientY]); const [a, b] = [...pts.current.values()], d = Math.hypot(a[0] - b[0], a[1] - b[1]);
      if (pinch.current) scene.current?.zoomAt(d / pinch.current, ((a[0] + b[0]) / 2 - u.r.left) * u.k, ((a[1] + b[1]) / 2 - u.r.top) * u.ky); pinch.current = d; dragged.current = true;
      scene.current?.pan(((a[0] + b[0]) - (a0[0] + b0[0])) / 2 * u.k, ((a[1] + b[1]) - (a0[1] + b0[1])) / 2 * u.ky); return; }
    const dx = e.clientX - was[0], dy = e.clientY - was[1]; if (!dragged.current && Math.abs(dx) + Math.abs(dy) < 6) return;
    if (!dragged.current) { dragged.current = true; (e.currentTarget as HTMLElement).setPointerCapture(e.pointerId); }
    if (panMode.current || e.shiftKey) scene.current?.pan(dx * u.k, dy * u.ky); else scene.current?.orbit(dx, dy);
    pts.current.set(e.pointerId, [e.clientX, e.clientY]);
  };
  const up = (e: React.PointerEvent) => { pts.current.delete(e.pointerId); if (pts.current.size < 2) pinch.current = 0; setTimeout(() => { if (!pts.current.size) dragged.current = false; }, 0); };
  useEffect(() => {
    const el = box.current; if (!el) return;
    const wheel = (e: WheelEvent) => { const u = unit(); if (!u || onPanel(e.target!)) return; e.preventDefault(); moved.current[here()] = true; scene.current?.zoomAt(Math.exp(-e.deltaY * 0.0015), (e.clientX - u.r.left) * u.k, (e.clientY - u.r.top) * u.ky); };
    el.addEventListener("wheel", wheel, { passive: false }); return () => el.removeEventListener("wheel", wheel);
  }, []);
  return (
    <div ref={box} className="ow-fill ow-town" data-tod={tod} data-wx={wx} onContextMenu={(e) => e.preventDefault()} onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerCancel={up} onPointerLeave={() => scene.current?.hover(null)}>
      {menu && atTown && (
        <div className="ow-head-c ow-tc">
          {menu}
          <span className="ow-cm-t ow-tc-t" title="A house is a project, a floor is a plan (newest on top), a warm glow is a session at work now. Tap a house to walk in.">Town · {side}</span>
        </div>
      )}
      {/* the turn chips, Whole town, time and weather left the scene (the owner, 2026-12-20: "remove the turn button and the whole town button, move weather and time button to top left hamburger button"); Q / E turn, T time, W weather */}
      <EngineView run={run} fill label="Town: one house per project" onTap={(x, y) => { if (dragged.current) return; const id = scene.current?.hit(x, y); if (id === "__hall") setFreeCard({ kind: "hall" }); else if (id === "__ship") onShip?.(); else if (id === "__ux") onUx?.(); else if (id) pick(id); else setOpenTag(""); }}>
      {towers.map((t) => {
        const waits = t.floors.reduce((a, f) => a + f.waits, 0), at = t.floors.reduce((a, f) => a + f.working, 0);
        return (
          <button key={t.id} ref={(e) => { tags.current[t.id] = e; }} className="ow-label ow-tower-tag" data-tower={t.id} data-state={waits > 0 ? "wait" : at > 0 ? "work" : "idle"} data-open={openTag === t.id ? "1" : undefined}
            aria-label={t.name + (waits > 0 ? ", needs you" : at > 0 ? ", at work" : "")}
            onClick={(e) => { e.stopPropagation(); if (e.currentTarget.dataset.dot === "1" && openTag !== t.id) { if (!dragged.current) setOpenTag(t.id); }
              // in the Report hall a project's name opens its report, no ask (the owner, 2026-12-27: "I want the project avatar has
              // their report with latest status display without need to ask"); Go to its house on the report goes to the house
              else if (lv.kind === "ship" && onReport) { if (!dragged.current) onReport(t.id); } else pick(t.id); }}>
            {/* a ! when the house needs the owner (a question or a result to review), no floor count (the owner, 2026-12-20: "The town view will need to have the ! mark when need review or need user attention, no need the floor count in the tags") */}
            {waits > 0 && <b className="ow-alert" title="Needs you: a question or a result to review">!</b>}<i style={{ background: t.colour }} /><span title={t.name}>{shortName(t.name)}</span>
            {at > 0 && <u className="n" title={`${at} at work`}>▶ {at}</u>}{waits > 0 && <u className="w" title={`${waits} wait${waits === 1 ? "s" : ""} for you`}>{waits} wait</u>}
          </button>
        );
      })}
      {free.filter((x) => x.live).map((x) => (
        <button key={x.id} ref={(e) => { freeTags.current[x.id] = e; }} className="ow-label ow-tower-tag ow-free-tag" data-free={x.id} style={{ visibility: "hidden" }}
          onClick={(e) => { e.stopPropagation(); if (direct && onOpenSession) onOpenSession(x.id); else setFreeCard({ kind: "walker", id: x.id }); }} title={x.t}>
          <i className="ow-free-dot" /><span>{keyWords(x.t)}</span>
        </button>
      ))}
      {<button ref={hallTag} className="ow-label ow-tower-tag ow-free-tag" data-free="hall" style={{ visibility: "hidden" }} onClick={(e) => { e.stopPropagation(); setFreeCard({ kind: "hall" }); }}
        title="Sessions with no plan that ended in the last 24 hours">
        <i className="ow-hall-dot" />Free work hall{free.filter((x) => !x.live).length > 0 && <u className="h">{free.filter((x) => !x.live).length} ended</u>}
      </button>}
      <button ref={shipTag} className="ow-label ow-tower-tag ow-free-tag" data-ship="tag" style={{ visibility: "hidden" }} onClick={(e) => { e.stopPropagation(); if (!dragged.current) onShip?.(); }}
        title="The Report mothership: tap to fly into its hall">
        <i className="ow-ship-dot" />Report
      </button>
      {/* the leader's tag opens his ask box (the owner, 2026-12-25: "build the ask box") */}
      <button ref={leaderTag} className="ow-label ow-tower-tag ow-free-tag ow-leader-tag" data-ship="leader" style={{ visibility: "hidden" }} onClick={(e) => { e.stopPropagation(); if (!dragged.current) onAsk?.(); }}
        title="The Report leader: tap to ask him for a report from your projects">
        <i className="ow-ship-dot" />Report · Leader<b className="ow-ask">Ask</b>
      </button>
      {bots && bots.roles.map((r) => (
        <button key={r.role} ref={(e) => { botTags.current[r.role] = e; }} className="ow-label ow-robot-tag" data-robot={r.role} style={{ visibility: "hidden" }}
          onClick={(e) => { e.stopPropagation(); bots.onRole(r.role); }} title={`${ROLE_NAME[r.role]}: open its runs`}>
          <i style={{ background: ROLE_COLOUR[r.role] }} />{r.role}
          {r.role === "PO" ? (r.wait ? <u className="w">{r.wait} wait</u> : null) : <>{r.now > 0 && <u className="n">▶{r.now}</u>}{r.failed > 0 && <u className="f">✕{r.failed}</u>}</>}
        </button>
      ))}
    </EngineView>
    {freeCard && <FreeCard card={freeCard} free={free} onOpenSession={onOpenSession} onClose={() => setFreeCard(null)} />}
    </div>
  );
}

const freeText = (f: { t: string }) => f.t;
/** a free session's card (a walker), or the hall's list of the free sessions that ended in the last 24 hours */
export function FreeCard({ card, free, onOpenSession, onClose }: { card: { kind: "walker"; id: string } | { kind: "hall" }; free: FreeSess[]; onOpenSession?: (id: string) => void; onClose: () => void }) {
  const [q, setQ] = useState("");
  const lf = useListFilter("freehall"); // the list filter (the owner, 2026-12-28) on the hall's ended sessions
  const fields = useMemo(freeFields, []);
  // the sign in front is the one on the session's walker and on its page
  const row = (f: FreeSess) => (
    <Row key={f.id} data-free={f.id} dot={f.live ? "live" : ""} title={f.t} facts={[freeSign(f.id), f.live ? `running, last active ${ago(f.lastAt)}` : `ended ${ago(f.lastAt)}`]}>
      {onOpenSession && <button className="oo-b oo-st" onClick={() => { onOpenSession(f.id); onClose(); }}>Open session ↗</button>}
    </Row>);
  if (card.kind === "walker") {
    const x = free.find((f) => f.id === card.id);
    return (
      <Popup key={card.id} className="oo-panel oo-now" label="Session with no plan" focus="box" onClose={onClose} data-card="walker">
        <PanelHead title="Session with no plan" onClose={onClose} />
        {x ? row(x) : <p className="oo-none">This session is gone from the last 24 hours.</p>}
      </Popup>
    );
  }
  const all = free.filter((f) => !f.live), words = wordsOf(q, fields);
  const ended = all.filter((f) => passes(f, fields, lf.picks) && words.every((w) => f.t.toLowerCase().includes(w)));
  const n = all.length;
  return (
    <Popup key="hall" className="oo-panel oo-now" label="Free work hall" focus="box" onClose={onClose} data-card="hall">
      <PanelHead title="Free work hall" n={n} onClose={onClose} />
      <em className="guide">Sessions with no plan that ended in the last 24 hours, newest first</em>
      {/* G6 (the owner, 2026-12-30: "A. Build in the Office"): the Sessions tab's search over every session of every box, not only the last 24 h; a hit opens its session */}
      {onOpenSession && <SessionSearch onOpen={(id) => { onOpenSession(id); onClose(); }} />}
      {n > 0 && <div className="oo-find"><input className="ow-free-q" type="search" placeholder="Search the ended sessions" value={q} onChange={(e) => setQ(typedInto(lf, fields, all)(e.target.value))} aria-label="Search the ended sessions" />
        <ListFilter f={lf} fields={fields} rows={all} what="ended sessions" q={q} onQ={setQ} text={freeText} /></div>}
      <div className="oo-scroll">{ended.map(row)}{ended.length === 0 && <p className="oo-none">{n ? "No match." : "None ended in the last 24 hours."}</p>}</div>
    </Popup>
  );
}

function Floor({ plan, w, go, xp, now, onOpenItem, onWaits, link }: { plan: Plan; w: Extract<Where, { at: "floor" }>; go: (w: Where) => void;
  xp?: { xp: number; days: string[] }; now: number; onOpenItem?: (id: string) => void; onWaits: () => void; link?: React.MutableRefObject<WorldLink> }) {
  const runs = usePlanRuns(plan.id), items = usePlanInbox(plan.id), taps = tapsOf(useOfficeRoles()), stepRows = usePlanSteps(plan.id);
  const versions = usePlanVersions(plan.id);
  const cur = versions?.find((v) => v.n === plan.current) ?? versions?.[0];
  const stepList = cur?.parts?.steps ?? [];
  const waits = (items ?? []).filter(isOpen);
  const roles = useMemo(() => floorRoles(plan, runs ?? [], waits.length, taps, now), [plan, runs, waits.length, JSON.stringify(taps), now]);
  const [role, setRole] = useState<Role>(() => (roles.find((r) => r.now > 0)?.role ?? "Leader"));
  const [pick, setPick] = useState<Run | null>(null);
  const done = stepList.filter((s) => stepRows?.find((r) => r.stepId === s.id)?.state === "done").length;
  const x = xp?.xp ?? 0;
  const game: [string, string][] = [["Level", `${level(x)} · ${x} XP`], ["Steps", `${done} of ${stepList.length}`]];
  const view = w.view;
  const sw = (v: "list" | "office") => go({ ...w, view: v });
  const row = roles.find((r) => r.role === role)!;
  // in the live town the robots walk the house's own floor; tags open the role's runs
  const nav = useOfficeNav();
  const botData = roles.map((r) => ({ role: r.role, now: r.now, failed: r.failed, runs: r.runs.length, wait: r.wait }));
  useEffect(() => { link?.current.setBots?.({ roles: botData, onRole: (r) => { setRole(r); sw("list"); } }); }, [JSON.stringify(botData), link]);
  useEffect(() => () => link?.current.setBots?.(null), [link]);
  return (
    <>
    <div className={link ? "ow-over ow-over-f" : "ow"} data-office={link ? undefined : "floor"} data-plan={plan.id} data-view={view}>
      {/* the corner: ≡ and ‹ Back to its building; every back button says only "Back" (the owner, 2026-12-18: "the back button using the plan name is too long, just keep the text back is enough with all of this button in all the screens") */}
      <div className="ow-head ow-head-c">
        <OfficeMenu onWaits={onWaits} items={waits} stats={game} />
        <button className="ow-cm-t" title={"Back to the building from " + plan.title + " (Esc)"} onClick={() => go({ at: "building", project: w.project })}><span aria-hidden="true">‹{" "}</span>Back (Esc)</button>
        {/* G8 to G10: the plan's own pane (phase, status, rename, steps, board, files, harness, ledger, messages, versions) */}
        {nav && <button className="ow-cm-t" data-act="plan" title={"The plan " + plan.title + ": phase, steps, board, files"} onClick={() => nav.openPlan(plan.id)}>Plan</button>}
      </div>
      <div className="ow-switch" role="tablist" aria-label="Floor view">
        <button role="tab" aria-selected={view === "list"} className={view === "list" ? "on" : ""} onClick={() => sw("list")}>List</button>
        <button role="tab" aria-selected={view === "office"} className={view === "office" ? "on" : ""} onClick={() => sw("office")}>Office</button>
      </div>
      {view === "office"
        ? (link ? null // no legend shown by default (the owner, 2026-12-17: "no legend show as default")
          : <FloorOffice plan={plan} roles={roles} steps={stepList.length} done={done} onRole={(r) => { setRole(r); sw("list"); }} />)
        : (
          <>
            {/* in List the run strip sits in the flow above the roles, never over them */}
            {link && <RunStrip key={"s:" + plan.id} plan={plan} inline />}
            <div className="ow-roles" role="tablist" aria-label="Roles">
              {roles.map((r) => (
                <button key={r.role} role="tab" title={ROLE_NAME[r.role]} aria-selected={r.role === role} className={"ow-role" + (r.role === role ? " on" : "")} data-role={r.role} onClick={() => { setRole(r.role); setPick(null); }}>
                  <span><i style={{ background: ROLE_COLOUR[r.role] }} /><b>{r.role}</b> {r.role === "PO" ? r.wait : r.runs.length}</span>
                  <span className="ow-role-marks">{r.now > 0 && <u className="n">▶{r.now}</u>}{r.failed > 0 && <u className="f">✕{r.failed}</u>}</span>
                </button>
              ))}
            </div>
            {role === "Leader" && <LeadSwitch plan={plan} />}
            <div className="ow-body" data-scroll="runs">
            {role === "PO"
              ? (waits.length ? waits.map((q) => <TurnRow key={q.id} x={oask(q)} turn={{ items: items ?? [], plan, onOpen: onOpenItem, acts: ACTS }} />) : <p className="oo-none">Nothing waits for you on this plan.</p>)
              : row.runs.length === 0 ? <p className="muted">No runs yet.</p>
              : (
                <ul className="ow-runs" data-runs={row.runs.length}>
                  {row.runs.map((r) => (
                    <li key={r.id}>
                      <button className={"ow-run " + r.status} data-run={r.id} data-kind={runKind(r)} onClick={() => setPick(r)}>
                        <b>{runName(r)}</b> <span className={"status " + r.status}>{runTime(r, STATE_WORD[r.status])}</span>
                        <span className="ow-run-head">{r.headline?.now || (r.ownerText || r.prompt || "").split("\n")[0] || r.action}</span>
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </>
        )}
    </div>
    {/* beside the List, not in it: the List scrolls, its window must not */}
    {view === "list" && pick && <RunWindow plan={plan} run={pick} steps={stepList} runs={runs ?? []} role={role} sv={stepRows?.find((r) => r.stepId === (pick.stepId || pick.answerStep))} onClose={() => setPick(null)} />}
    </>
  );
}

/** The run's window: a step shows its chain of replies, one page per round (StepChain, as the plan page pages them);
 * an attempt shows its own reply. The role can be changed here by a tap. */
function RunWindow({ plan, run, steps, runs, role, sv, onClose }: { plan: Plan; run: Run; steps: { id: string; title: string; needs?: string[] | null }[]; runs: Run[]; role: Role; sv?: PlanStep; onClose: () => void }) {
  const stepId = run.stepId || run.answerStep || "";
  const results = usePlanResults(stepId ? plan.id : undefined), copies = usePlanCopies(stepId ? plan.id : undefined), moves = usePlanMoves(stepId ? plan.id : undefined), picks = usePlanPicks(stepId ? plan.id : undefined);
  const title = steps.find((s) => s.id === stepId)?.title;
  return (
    <Popup key={run.id} className="oo-panel ow-window" label="Run details" focus="box" onClose={onClose} data-window={run.id}>
      <PanelHead title={runName(run) + (title ? ": " + title : "")} onClose={onClose} />
      <div className="oo-scroll">
      <p className="oo-facts"><span className={"status " + run.status}>{runTime(run, STATE_WORD[run.status])}</span>
        {run.sessionId && <span className="muted">session {run.sessionId.slice(0, 8)}</span>}
        <label className="muted">Role <select aria-label="Role of this session" value={role} onChange={(e) => run.sessionId && setOfficeRole(run.sessionId, e.target.value as Role)}>
          {ROLE_LIST.map((r) => <option key={r} value={r}>{ROLE_NAME[r]}</option>)}
        </select></label>
      </p>
      {stepId
        ? <StepChain plan={plan} stepId={stepId} steps={steps} needs={needsOf(steps as never, picks?.steps)} sv={sv} results={results} copies={copies} moves={moves} runs={runs} />
        : run.status === "done" || run.status === "lost" ? <PcText run={run.id} cwd={plan.cwd} /> : <p className="muted">{run.error || STATE_WORD[run.status] || run.status}</p>}
      {run.sessionId && <SessionActs plan={plan} run={run} />}
      </div>
    </Popup>
  );
}

/** What acts on the run's session (kept from the old Office cards): Ask (a copy answers, the run goes on), Send a
 * message, Stop (two presses). */
function SessionActs({ plan, run }: { plan: Plan; run: Run }) {
  const [askId, setAskId] = useState("");
  const [text, setText] = useDraft(`msg.${run.sessionId}`);
  const [armed, setArmed] = useState(false);
  const [note, setNote] = useState("");
  const [rw, setRw] = useState<RunWith>({});
  const ask = useCommand(askId) as null | { answer?: { text?: string; error?: string }; status?: string; error?: string };
  const live = LIVE_STATES.has(run.status), cwd = run.cwd ?? plan.cwd, sid = run.sessionId!;
  const act = async (f: () => Promise<unknown>, ok: string) => { try { await f(); setNote(ok); } catch (e) { setNote(String((e as { code?: string }).code ?? e)); } };
  const msg = () => act(() => sendMessage(run.machine, sid, cwd, text.trim(), rw), "Message sent: it reaches the session after its current turn.").then(() => setText(""));
  return (
    <div className="ow-acts-box">
      <h4 className="oo-sub">Talk to this session</h4>
      <textarea rows={2} value={text} aria-label="A message to this session" placeholder={`What should it do next? (${sendKeyHint()})`} onChange={(e) => setText(e.target.value)} onKeyDown={onSendKey(msg, !text.trim())} />
      <RunWithPicker box={run.machine} value={rw} onChange={setRw} compact session={run.sessionId} />
      <div className="ask-end">
        <button className="oo-b oo-go" data-act="msg" disabled={!text.trim()} title={text.trim() ? sendKeyHint() : "Write a message first"} onClick={msg}>Send message</button>
        <button className="oo-b oo-st" title="A copy of the session answers here; the run goes on" data-act="ask" disabled={!!askId} onClick={() => act(async () => setAskId(await sendAsk({ machine: run.machine, sessionId: sid, cwd, planId: plan.id, step: run.stepId ?? "", runId: live ? run.id : "" }, "", rw)), "")}>Ask what it is doing</button>
        {live && <button className="oo-b oo-stop" data-act="stop" onBlur={() => setArmed(false)} onClick={() => (armed ? act(() => stopRun(run.machine, run.id), "Stop sent.") : setArmed(true))}>{armed ? "Yes, stop it" : "Stop this run"}</button>}
      </div>
      {askId && <p className="small" data-ask={ask?.answer ? "answered" : "waiting"}>{ask?.answer ? (ask.answer.text || ask.answer.error) : "Asking. A copy of the session reads the question and answers here; the run goes on."}</p>}
      {note && <p className="muted small">{note}</p>}
    </div>
  );
}
const LIVE_STATES = new Set(["new", "waiting", "running", "paused", "stopping"]);

/** Who picks the next step (kept from the old room lead card): the rules, or the plan's own session. */
function LeadSwitch({ plan }: { plan: Plan }) {
  const on = !!useLeads()[plan.id];
  return (
    <div className="ow-lead" data-lead={String(on)} title="Off: steps start in the plan's order. On: when two or more steps may start, the plan's own session picks one and says why.">
      <span className="muted">Next step</span>
      <div className="ow-switch" role="radiogroup" aria-label="Who picks the next step">{([[false, "In plan order"], [true, "The Leader picks"]] as const).map(([v, label]) => (
        <button key={label} role="radio" data-act="lead" aria-checked={on === v} className={on === v ? "on" : ""} onClick={() => on !== v && setLead(plan.id, v)}>{label}</button>))}</div>
    </div>
  );
}

function FloorOffice({ plan, roles, steps, done, onRole }: { plan: Plan; roles: ReturnType<typeof floorRoles>; steps: number; done: number; onRole: (r: Role) => void }) {
  const tags = useRef<Record<string, HTMLElement | null>>({});
  const sim = useRef<Awaited<ReturnType<typeof import("./office3d/floorSim").runFloor>> | null>(null);
  const data = roles.map((r) => ({ role: r.role, now: r.now, failed: r.failed, runs: r.runs.length, wait: r.wait }));
  const at = roles.reduce((a, r) => a + r.now, 0), failed = roles.reduce((a, r) => a + r.failed, 0), waits = roles[0].wait;
  const board = { title: plan.title, l1: `${done} of ${steps} steps done · ${at} at work`, l2: `${failed} failed · ${waits} wait for you`, done: steps ? done / steps : 0 };
  const run = useMemo(() => async (st: Stage) => {
    const { runFloor } = await import("./office3d/floorSim");
    sim.current = await runFloor(st, board, data, tags.current);
    return sim.current;
  }, [plan.id, board.l1, board.l2]);
  useEffect(() => { sim.current?.set(data); }, [JSON.stringify(data)]);
  return (
    <EngineView run={run} label="Office view of this floor">
      {roles.map((r) => (
        <button key={r.role} ref={(e) => { tags.current[r.role] = e; }} className="ow-label ow-robot-tag" data-robot={r.role} onClick={() => onRole(r.role)} title={`${ROLE_NAME[r.role]}: open its runs`}>
          <i style={{ background: ROLE_COLOUR[r.role] }} />{r.role}
          {r.role === "PO" ? (r.wait ? <u className="w">{r.wait} wait</u> : null) : <>{r.now > 0 && <u className="n">▶{r.now}</u>}{r.failed > 0 && <u className="f">✕{r.failed}</u>}</>}
        </button>
      ))}
      <p className="ow-legend">White: a robot moving · grey: free</p>
    </EngineView>
  );
}

