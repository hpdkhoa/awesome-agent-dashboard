import { doc, setDoc } from "./fs";
import { db } from "./firebase";

// s9 (the owner's pick, round 2: "Usage counter + walkthrough"; "no content stored, only names and times"): the page
// counts tab opens and presses of buttons, links, fold heads and menu rows. A use is a name made only of fixed parts,
// never of text on the screen: tab | section id | what was pressed (a fold head, a data-act or data-action name, the
// button's first two classes, or its tag). Long ids inside a section id (plan, step or run ids) are written as *.
// Counts are kept in memory and written once a minute, and when the page is hidden, as one record in "uses":
// { day, from, to, counts } with from and to the times of the first and last use in it. Nothing is written when
// nothing was used. A headless browser (the UX gate, the flow checks) is never counted.
const counts = new Map<string, number>();
let from = "";
let to = "";
let tab = "";
let started = false;
const PRESSED = "button, a[href], [role=button], [role=option], summary, select, input[type=checkbox], input[type=radio]";

export const idless = (s: string) => s.replace(/[0-9a-f]{12,}/gi, "*").replace(/[^A-Za-z0-9._:*|/-]/g, "").slice(0, 120);

export function nameOf(el: Element, area: string, tabNow: string): string {
  const sec = (el.closest("[data-sec]") as HTMLElement | null)?.dataset.sec ?? area;
  const h = el as HTMLElement;
  const what = el.classList.contains("sec-head") ? "fold"
    : h.dataset.act || h.dataset.action || h.dataset.use || [...el.classList].slice(0, 2).join(".") || el.tagName.toLowerCase();
  return idless(`${tabNow}|${sec}|${what}`);
}

export function countUse(name: string, at = new Date().toISOString()): void {
  counts.set(name, (counts.get(name) ?? 0) + 1);
  if (!from) from = at;
  to = at;
}

export function countTab(t: string): void {
  if (t === tab) return;
  tab = t;
  countUse(idless(`tab|${t}`));
}

// the counts taken out for one write; on a failed write they are put back, so a use is never lost or counted twice
export function take(): { from: string; to: string; counts: Record<string, number> } | null {
  if (!counts.size) return null;
  const out = { from, to, counts: Object.fromEntries(counts) };
  counts.clear();
  from = to = "";
  return out;
}
function putBack(t: { from: string; to: string; counts: Record<string, number> }) {
  for (const [k, n] of Object.entries(t.counts)) counts.set(k, (counts.get(k) ?? 0) + n);
  if (!from || t.from < from) from = t.from;
  if (t.to > to) to = t.to;
}

async function flush(): Promise<void> {
  const t = take();
  if (!t) return;
  const day = new Date(t.from).toLocaleDateString("en-CA"); // the owner's own day, as the spend days
  try {
    await setDoc(doc(db, "uses", `${day}_${Date.now().toString(36)}${Math.random().toString(36).slice(2, 6)}`), { day, ...t });
  } catch {
    putBack(t); // the bridge is off: kept for the next write
  }
}

// "uses.headless" = "1" in this browser's storage counts a headless browser too: the end-to-end check of the counter
export const headless = () => (navigator.webdriver || /HeadlessChrome/.test(navigator.userAgent)) && localStorage.getItem("uses.headless") !== "1";

export function startCounting(): void {
  if (started || headless()) return;
  started = true;
  document.addEventListener("click", (e) => {
    const el = (e.target as Element | null)?.closest?.(PRESSED);
    if (!el) return;
    const area = el.closest("aside.side") ? "left" : el.closest(".res-pop, .foot-bar") ? "bottom" : el.closest("header") ? "top" : el.closest("dialog") ? "popup" : "middle";
    countUse(nameOf(el, area, tab));
  }, true);
  setInterval(() => void flush(), 60_000);
  document.addEventListener("visibilitychange", () => document.visibilityState === "hidden" && void flush());
}
