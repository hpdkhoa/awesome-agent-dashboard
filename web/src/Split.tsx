// s7, two screens side by side (the owner, 2026-12-14: "I need the personal or agent has a side by side two screens view
// mode, one is the office view, one is the working view to do demo and presentation first, then can do the tracking
// progress later"; pick dec:741: "Split 50/50 + Present mode").
// Split: the Office field on the left, the open tab's body as a sheet on the right (SheetBar: its name and close; the
// same handle resizes it), the top kept, the right panel hidden.
// Present: the top hidden too, Office 70% + work 30% with a handle between (PresentHandle; the owner, 2026-12-16);
// the work side is Start a session (Present.tsx); Escape goes back to Split.
// Full (the owner, 2026-12-15: "add the office fullscreen"): the Office field alone on the whole screen, the browser in
// fullscreen too; Escape or the corner button goes back to the mode it came from.
// The mode is kept in this browser (localStorage "aad.split"), like the folded top and the panels; Full is not kept,
// since a browser opens fullscreen only on a click or a key.
import { keyName } from "./keyMap";
import { useEffect, useRef, useState, type ReactNode } from "react";
import type { TabId } from "./prefs";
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
  try { if (!document.fullscreenElement) void document.documentElement.requestFullscreen?.().catch(() => undefined); } catch { /* no fullscreen: the page alone fills the window */ }
};
const leaveBrowserFull = () => {
  try { if (document.fullscreenElement) void document.exitFullscreen?.().catch(() => undefined); } catch { /* already out */ }
};

/** The mode, kept in this browser, and the tab the body shows for the open tab. */
export function useSplit(open: TabId): { mode: SplitMode; setMode: (m: SplitMode) => void; tab: TabId; toggleFull: () => void } {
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
  const toggleFull = () => setMode(mode === "full" ? escapeMode("full", before.current) : "full");
  useEffect(() => {
    try { localStorage.setItem(SPLIT_KEY, keptMode(mode, before.current)); } catch { /* blocked storage: this page view only */ }
  }, [mode]);
  const last = useRef<TabId | undefined>(open === "office" ? undefined : open);
  if (open !== "office") last.current = open;
  // Escape leaves Present and Full, unless a popup or a dialog took the key first (they mark it handled)
  useEffect(() => {
    if (mode !== "present" && mode !== "full") return;
    const key = (e: KeyboardEvent) => { if (e.key === "Escape" && !e.defaultPrevented) { e.preventDefault(); setMode(escapeMode(mode, before.current)); } };
    document.addEventListener("keydown", key);
    // in browser fullscreen the browser takes Escape itself and only ends the fullscreen: Full ends with it
    const gone = () => { if (mode === "full" && !document.fullscreenElement) setMode(escapeMode("full", before.current)); };
    document.addEventListener("fullscreenchange", gone);
    return () => { document.removeEventListener("keydown", key); document.removeEventListener("fullscreenchange", gone); };
  }, [mode]);
  return { mode, setMode, tab: mode === "off" ? open : workTab(open, last.current), toggleFull };
}

/** The class the app gets: "split", "present" or "full" lay the grid out (split.css). */
export const splitClass = (m: SplitMode) => (m === "off" ? "" : m === "split" ? " split" : m === "present" ? " split present" : " split full");

/** The left pane: the Office field, live as the Office tab shows it. Present and Full add a way out for a mouse. */
export function SplitOffice({ mode, onMode, onFull, children }: { mode: SplitMode; onMode: (m: SplitMode) => void; onFull: () => void; children: ReactNode }) {
  if (mode === "off") return null;
  return (
    <>
    {mode === "present" && <PresentHandle key="present" />}
    {mode === "split" && <PresentHandle key="split" store={SPLIT_SHARE_KEY} wide={SPLIT_WIDE} />}
    <section className="split-office" aria-label="Office" data-split={mode}>
      {mode === "present" && (
        <button className="chip split-leave" title="Back to Split (Escape)" onClick={() => onMode("split")}>Leave Present (Esc)</button>
      )}
      {mode === "full" ? (
        <button className="chip split-leave" title="Back to the screen before (Escape)" onClick={onFull}>Leave fullscreen (Esc)</button>
      ) : (
        <button className="chip split-leave" title="The Office alone on the whole screen (Escape leaves)" onClick={onFull}><span aria-hidden="true">⛶ </span>Fullscreen</button>
      )}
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
export const NARROW_PX = 900;
// Split keeps its own share (62 to start: the owner, 2026-12-17); narrow it has no handle, the page scrolls as one
export const SPLIT_SHARE_KEY = "aad.split.office";
export const SPLIT_WIDE = 62;
const HANDLE_PX = 12;
export function clampShare(p: number, narrow: boolean, width: number): number {
  if (narrow) return Math.round(Math.min(Math.max(p, 20), 70));
  return Math.round(Math.min(Math.max(p, 40), 85, Math.max(40, 100 - ((320 + HANDLE_PX) / Math.max(width, 1)) * 100)));
}
const readShare = (narrow: boolean, store: string, wide: number) => {
  try { const v = Number(localStorage.getItem(store + (narrow ? ".v" : ""))); return v > 0 ? v : narrow ? PRESENT_NARROW : wide; }
  catch { return narrow ? PRESENT_NARROW : wide; }
};

/** The handle between the Office and the work side: drag, double click for 70/30 (45 % high when narrow), arrow keys
 *  2 %, Home back to the start. Window resizes keep the share and the 320 px floor. */
export function PresentHandle({ store = PRESENT_KEY, wide = PRESENT_WIDE }: { store?: string; wide?: number }) {
  const narrowNow = () => window.matchMedia(`(max-width: ${NARROW_PX}px)`).matches;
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
  const start = narrow ? PRESENT_NARROW : wide;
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

/** The bar of the Split sheet: what it shows, and close (the Office alone; the Split chip or "waiting for you" opens it). */
export function SheetBar({ title, onClose }: { title: ReactNode; onClose: () => void }) {
  return (
    <div className="sheet-bar">
      <b>{title}</b>
      <button aria-label="Close this panel" title="Close this panel" onClick={onClose}>✕</button>
    </div>
  );
}

/** The header chips; they work the same in the Personal and the Agent governor view. */
export function SplitChip({ mode, onMode, onFull }: { mode: SplitMode; onMode: (m: SplitMode) => void; onFull: () => void }) {
  return (
    <>
      <button className={mode === "off" ? "chip split-chip" : "chip split-chip on"} aria-pressed={mode !== "off"}
        title={mode === "off" ? `Office on the left, this tab on the right (also ${keyName("search")}, then type split)` : "Back to one screen"}
        onClick={() => onMode(toggleSplit(mode))}>
        <span aria-hidden="true">◫ </span>Split: Office + work
      </button>
      <button className="chip split-chip" title={`The Office alone on the whole screen; Escape leaves (also ${keyName("search")}, then type fullscreen)`}
        onClick={onFull}>
        <span aria-hidden="true">⛶ </span>Office fullscreen
      </button>
    </>
  );
}
