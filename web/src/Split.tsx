// s7, two screens side by side (the owner, 2026-12-14: "I need the personal or agent has a side by side two screens view
// mode, one is the office view, one is the working view to do demo and presentation first, then can do the tracking
// progress later"; pick dec:741: "Split 50/50 + Present mode").
// Split: the Office field on the left, the open tab's body as a sheet on the right (SheetBar: its name and close; the
// same handle resizes it), the top and the bar at the bottom kept.
// Present: the top hidden too, Office 70% + work 30% with a handle between (PresentHandle; the owner, 2026-12-16);
// the work side is Start a session (Present.tsx); Escape goes back to Split.
// Full (the owner, 2026-12-15: "add the office fullscreen"): the Office field alone on the whole screen, the browser in
// fullscreen too; Escape or the corner button goes back to the mode it came from.
// The mode is kept in this browser (localStorage "aad.split"), like the folded top and the panels; Full is not kept,
// since a browser opens fullscreen only on a click or a key.
import { useEffect, useRef, useState, type ReactNode } from "react";
import type { TabId } from "./prefs";
import { plainKeyFor } from "./keyNav";
import { closeLast, usePanelOpen } from "./Popup";
import "./split.css";

export type SplitMode = "off" | "split" | "present" | "full";
export const SPLIT_KEY = "aad.split";
const KEPT: SplitMode[] = ["off", "split", "present"];

export const readMode = (v: string | null): SplitMode => (KEPT.includes(v as SplitMode) ? (v as SplitMode) : "off");

/** The Split chip and the "Split: Office + work" row: Split on, or off from Split, Present and Full alike. */
export const toggleSplit = (m: SplitMode): SplitMode => (m === "off" ? "split" : "off");
/** The "Present" row: Present on, or back to Split. */
export const togglePresent = (m: SplitMode): SplitMode => (m === "present" ? "split" : "present");
/** Escape: Present goes back to Split; Full goes back to the mode it came from; Split and off stay. */
export const escapeMode = (m: SplitMode, before: SplitMode = "off"): SplitMode =>
  m === "present" ? "split" : m === "full" ? (before === "full" ? "off" : before) : m;
/** The mode kept in this browser: Full keeps the mode it came from. */
export const keptMode = (m: SplitMode, before: SplitMode): SplitMode => (m === "full" ? (before === "full" ? "off" : before) : m);

/** The tab the work pane shows: the open tab, or, when the open tab is Office (the left pane has it already), the last
 *  tab opened that is not Office (Inbox when there is none yet). */
export const workTab = (open: TabId, lastWork: TabId | undefined): TabId => (open === "office" ? (lastWork ?? "inbox") : open);

const enterBrowserFull = () => {
  // Chrome and Edge then hand Escape to the page, so it can close a panel and stay in fullscreen (held down, it still leaves);
  // elsewhere the browser's fullscreen ends on the first Escape and the page goes one step out with it (gone, below)
  const keys = (navigator as Navigator & { keyboard?: { lock?: (keys: string[]) => Promise<void> } }).keyboard;
  try { if (!document.fullscreenElement) void document.documentElement.requestFullscreen?.().then(() => keys?.lock?.(["Escape"])).catch(() => undefined); } catch { /* no fullscreen: the page alone fills the window */ }
};
const leaveBrowserFull = () => {
  try { if (document.fullscreenElement) void document.exitFullscreen?.().catch(() => undefined); } catch { /* already out */ }
};

/** The mode, kept in this browser, and the tab the body shows for the open tab. */
export function useSplit(open: TabId): { mode: SplitMode; setMode: (m: SplitMode) => void; tab: TabId; toggleFull: () => void; leaveFull: () => void } {
  const [mode, setRaw] = useState<SplitMode>(() => {
    try { return readMode(localStorage.getItem(SPLIT_KEY)); } catch { return "off"; }
  });
  const before = useRef<SplitMode>(mode === "full" ? "off" : mode);
  // the browser fullscreen starts inside the click or key itself (browsers allow it only there)
  const setMode = (m: SplitMode) => {
    if (m === "full" && mode !== "full") { before.current = mode; enterBrowserFull(); }
    if (m !== "full" && mode === "full") leaveBrowserFull();
    setRaw(m);
  };
  // one step out (the owner, 2026-12-29: Escape closes the panel in the Office, the next one leaves the Office): the last
  // thing open over the Office, then Present or Full itself; the corner button of Full does the same
  const stepOut = () => { if (!closeLast()) setMode(escapeMode(mode, before.current)); };
  const toggleFull = () => (mode === "full" ? stepOut() : setMode("full"));
  // Full shows no tab, so a tab that opens (a menu row, a question, a session) ends it; safe in a handler of an older render
  const leaveFull = () => { leaveBrowserFull(); setRaw((m) => keptMode(m, before.current)); };
  useEffect(() => {
    try { localStorage.setItem(SPLIT_KEY, keptMode(mode, before.current)); } catch { /* blocked storage: this page view only */ }
  }, [mode]);
  const last = useRef<TabId | undefined>(open === "office" ? undefined : open);
  if (open !== "office") last.current = open;
  // Escape leaves Present and Full, unless a popup took the key first (it marks it handled) or a dialog is open: the browser
  // closes that one after this
  useEffect(() => {
    if (mode !== "present" && mode !== "full") return;
    const key = (e: KeyboardEvent) => {
      if (e.key !== "Escape" || e.defaultPrevented || document.querySelector("dialog[open]")) return;
      // in a house, a hall or on a floor the Office takes the key itself and goes one level out (OfficeWarm.tsx); asked with
      // the same guard, so a key it does not take (pressed in the work pane) still leaves Present
      const level = [...document.querySelectorAll<HTMLElement>(".ow[data-office]")].find((el) => el.dataset.office !== "town" && el.getClientRects().length > 0);
      if (plainKeyFor(e, level ?? null)) return;
      e.preventDefault();
      stepOut();
    };
    document.addEventListener("keydown", key);
    // a browser that keeps Escape to itself only ends its fullscreen: that is one step out too
    const gone = () => { if (mode === "full" && !document.fullscreenElement) stepOut(); };
    document.addEventListener("fullscreenchange", gone);
    return () => { document.removeEventListener("keydown", key); document.removeEventListener("fullscreenchange", gone); };
  }, [mode]);
  return { mode, setMode, tab: mode === "off" ? open : workTab(open, last.current), toggleFull, leaveFull };
}

/** The class the app gets: "split", "present" or "full" lay the grid out (split.css). */
export const splitClass = (m: SplitMode) => (m === "off" ? "" : m === "split" ? " split" : m === "present" ? " split present" : " split full");

/** The left pane: the Office field, live as the Office tab shows it. Present and Full add a way out for a mouse. */
export function SplitOffice({ mode, onMode, onFull, children }: { mode: SplitMode; onMode: (m: SplitMode) => void; onFull: () => void; children: ReactNode }) {
  const panel = usePanelOpen();
  if (mode === "off") return null;
  return (
    <>
    {mode === "present" && <PresentHandle key="present" />}
    {mode === "split" && <PresentHandle key="split" store={SPLIT_SHARE_KEY} wide={SPLIT_WIDE} />}
    <section className="split-office" aria-label="Office" data-split={mode}>
      <div className="split-acts">
        {mode === "full" ? (
          <button className="chip split-leave" aria-label={panel ? "Close the panel" : "Leave fullscreen"} title={panel ? "Close the panel (Escape); once more leaves fullscreen" : "Back to the screen before (Escape)"} onClick={onFull}><span aria-hidden="true">✕ </span><span className="w">{panel ? "Close panel (Esc)" : "Leave fullscreen (Esc)"}</span></button>
        ) : (
          <button className="chip split-leave" aria-label="Fullscreen" title="The Office alone on the whole screen (Escape leaves)" onClick={onFull}><span aria-hidden="true">⛶ </span><span className="w">Fullscreen</span></button>
        )}
        {mode === "present" && (
          <button className="chip split-leave" aria-label="Leave Present" title="Back to Split (Escape)" onClick={() => onMode("split")}><span aria-hidden="true">✕ </span><span className="w">Leave Present (Esc)</span></button>
        )}
      </div>
      {children}
    </section>
    </>
  );
}

// Present 70/30 (the owner, 2026-12-16: "office at 70% view port, work area at 30% view port. the two window can resize
// and has responsive to the window"): the Office share of the width (or, 900 px and narrower, of the height), kept in
// this browser. Wide: 40 to 85 %, the work side never under 320 px. Narrow: 20 to 70 % of the height.
export const PRESENT_KEY = "aad.present.office";
export const PRESENT_WIDE = 70;
export const PRESENT_NARROW = 45;
const NARROW = "(max-width: 900px) and (min-height: 501px)"; // as in split.css
/** Where narrow starts: 45 %, more on a low phone, so the Office has the 340 px it needs (MIN_FIT) and its dock shows. */
export const narrowStart = (height: number) => Math.round(Math.min(70, Math.max(PRESENT_NARROW, (366 / Math.max(height, 1)) * 100)));
// Split keeps its own share (62 to start: the owner, 2026-12-17); narrow it has no handle, the page scrolls as one
export const SPLIT_SHARE_KEY = "aad.split.office";
export const SPLIT_WIDE = 62;
const HANDLE_PX = 12;
export function clampShare(p: number, narrow: boolean, width: number): number {
  if (narrow) return Math.round(Math.min(Math.max(p, 20), 70));
  return Math.round(Math.min(Math.max(p, 40), 85, Math.max(40, 100 - ((320 + HANDLE_PX) / Math.max(width, 1)) * 100)));
}
const readShare = (narrow: boolean, store: string, wide: number) => {
  try { const v = Number(localStorage.getItem(store + (narrow ? ".v" : ""))); return v > 0 ? v : narrow ? narrowStart(window.innerHeight) : wide; }
  catch { return narrow ? narrowStart(window.innerHeight) : wide; }
};

/** The handle between the Office and the work side: drag, double click for 70/30 (narrowStart when narrow), arrow keys
 *  2 %, Home back to the start. Window resizes keep the share and the 320 px floor. */
export function PresentHandle({ store = PRESENT_KEY, wide = PRESENT_WIDE }: { store?: string; wide?: number }) {
  const narrowNow = () => window.matchMedia(NARROW).matches;
  const [narrow, setNarrow] = useState(narrowNow);
  const [share, setShare] = useState(() => clampShare(readShare(narrowNow(), store, wide), narrowNow(), window.innerWidth));
  const [tip, setTip] = useState(false);
  const tipT = useRef<ReturnType<typeof setTimeout>>();
  const put = (p: number, show = false) => {
    const n = narrowNow(), v = clampShare(p, n, window.innerWidth);
    setNarrow(n); setShare(v);
    try { localStorage.setItem(store + (n ? ".v" : ""), String(v)); } catch { /* blocked storage: this page view only */ }
    if (show) { setTip(true); clearTimeout(tipT.current); tipT.current = setTimeout(() => setTip(false), 900); }
  };
  useEffect(() => {
    const root = document.documentElement.style;
    root.setProperty(narrow ? "--present-office-v" : "--present-office", String(share));
  }, [share, narrow]);
  useEffect(() => {
    const re = () => { const n = narrowNow(); setNarrow(n); setShare(clampShare(readShare(n, store, wide), n, window.innerWidth)); };
    window.addEventListener("resize", re);
    return () => { window.removeEventListener("resize", re); document.documentElement.style.removeProperty("--present-office"); document.documentElement.style.removeProperty("--present-office-v"); };
  }, []);
  const start = narrow ? narrowStart(window.innerHeight) : wide;
  return (
    <>
      <div className="present-handle" role="separator" tabIndex={0} aria-orientation={narrow ? "horizontal" : "vertical"}
        aria-label="Resize the Office and the work side" aria-valuemin={narrow ? 20 : 40} aria-valuemax={narrow ? 70 : 85} aria-valuenow={share}
        title={`Drag to resize · double click: back to ${start}% · arrow keys: 2%`}
        onPointerDown={(e) => {
          const h = e.currentTarget; h.setPointerCapture(e.pointerId); h.classList.add("drag");
          const move = (ev: PointerEvent) => put(narrowNow() ? (ev.clientY / window.innerHeight) * 100 : (ev.clientX / window.innerWidth) * 100, true);
          const up = () => { h.classList.remove("drag"); h.removeEventListener("pointermove", move); h.removeEventListener("pointerup", up); };
          h.addEventListener("pointermove", move); h.addEventListener("pointerup", up);
        }}
        onDoubleClick={() => put(start, true)}
        onKeyDown={(e) => {
          const d = e.key === "ArrowLeft" || e.key === "ArrowUp" ? -2 : e.key === "ArrowRight" || e.key === "ArrowDown" ? 2 : 0;
          if (d) put(share + d, true); else if (e.key === "Home") put(start, true); else return;
          e.preventDefault();
        }} />
      {tip && <div className="present-ratio" role="status">{narrow ? `Office ${share}% of the height` : `Office ${share}% · work ${100 - share}%`}</div>}
    </>
  );
}

/** The bar of the Split sheet: what it shows, and close (the Office alone; the ⋯ menu or "waiting for you" opens it). */
export function SheetBar({ title, onClose }: { title: ReactNode; onClose: () => void }) {
  return (
    <div className="sheet-bar">
      <b>{title}</b>
      <button aria-label="Close this panel" title="Close this panel" onClick={onClose}>✕</button>
    </div>
  );
}
