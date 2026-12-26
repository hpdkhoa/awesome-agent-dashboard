import { keyName } from "./keyMap";
// Two views (plan 320158045dcd43998eaf, part V). The owner's pick "A: header switch" (dec:732): a Personal | Agent
// governor switch in the header; this browser keeps the last view. The owner's approved table (dec:740) says which tabs
// each view lists; "Found and marked; Enter switches" (dec:738): a tab of the other view is not listed until the owner
// types, then it shows with a chip naming its view, and Enter switches view and opens it. "work started from Personal
// is personal" (dec:736): the mark is a field the bridge writes; this page reads it through isPersonal only.
import type { TabId } from "./prefs";

export type View = "personal" | "agent";
export const VIEW_KEY = "aad.view";
export const VIEW_LABEL: Record<View, string> = { personal: "Personal", agent: "Agent governor" };
export const otherView = (v: View): View => (v === "personal" ? "agent" : "personal");
// the switch key's name as the shortcut map shows it (keyMap.ts); "Ctrl + Shift + Space" by default
export const SWITCH_CHORD = "Ctrl + Shift + Space";
export const switchChord = () => keyName("view");

// a new browser opens on Agent governor (today's page); a saved view wins
export function loadView(): View {
  try { return localStorage.getItem(VIEW_KEY) === "personal" ? "personal" : "agent"; } catch { return "agent"; }
}
export function saveView(v: View) {
  try { localStorage.setItem(VIEW_KEY, v); } catch { /* blocked storage: the view still shows on this page view */ }
}

// the one reader of the personal mark: a row without the field is agent work
// (typed as any object, so the data types need no field until the bridge writes it)
export const isPersonal = (x: object | null | undefined) => (x as { personal?: unknown } | null | undefined)?.personal === true;
// the rows a view lists: Personal only its own work; Agent governor only the agent work. Q13 (the owner, 2026-12-15,
// "Personal runs in Agent": "Hide them in Agent"): personal runs, sessions and plans no longer show in Agent governor
export const inView = <T extends object>(v: View, rows: T[]) => rows.filter((r) => isPersonal(r) === (v === "personal"));

// where a row of the table sits in each view: listed, found by search and marked, or not there
type Where = "yes" | "search" | "no";
export type RowId = TabId | "switch" | "new-task" | "start";
// the owner's 13-row table (dec:740), in its order; Plans, Sessions and Runs are listed in both (their content is
// filtered by inView); the switch row and the start action are drawn by rowsFor
export const TABLE: [RowId, string, Where, Where][] = [
  ["switch", "", "yes", "yes"],
  ["home", "Home", "yes", "no"],
  ["inbox", "Inbox", "search", "yes"],
  ["plans", "Plans", "yes", "yes"],
  ["sessions", "Sessions", "yes", "yes"],
  ["runs", "Runs", "yes", "yes"],
  ["report", "Report", "search", "yes"], // the owner, 2026-12-23: "I want a report page for this"
  ["projects", "Projects", "search", "yes"],
  ["records", "Records", "search", "yes"],
  ["office", "Office", "search", "yes"],
  ["storage", "Storage", "yes", "search"],
  ["settings", "Settings", "yes", "yes"],
  ["new-task", "+ New task", "yes", "no"],
  ["start", "+ Start", "no", "yes"],
];

const where = (v: View, r: (typeof TABLE)[number]) => (v === "personal" ? r[2] : r[3]);

// the view a tab belongs to: a tab listed in this view stays; else the view that lists it
export function viewOf(tab: RowId, now: View): View {
  const r = TABLE.find((x) => x[0] === tab);
  return !r || where(now, r) === "yes" ? now : otherView(now);
}

export type ViewRow = { id: RowId; label: string; mark?: string; chord?: string };

// The popup rows of a view for what is typed: the switch row on top with its chord, the view's own rows, and (only
// when something is typed) the other view's rows that match, marked with that view's name. hidden: tabs this browser
// hides (Settings) never show. Words match as the popup did: the label holds what is typed.
export function rowsFor(view: View, query: string, hidden: readonly string[] = []): ViewRow[] {
  const q = query.trim().toLowerCase();
  const out: ViewRow[] = [];
  for (const r of TABLE) {
    const [id, name] = r;
    if (hidden.includes(id)) continue;
    const w = where(view, r);
    const label = id === "switch" ? `Switch to ${VIEW_LABEL[otherView(view)]}` : name;
    if (q && !label.toLowerCase().includes(q)) continue;
    if (w === "yes") out.push(id === "switch" ? { id, label, chord: switchChord() } : { id, label });
    else if (w === "search" && q) out.push({ id, label, mark: VIEW_LABEL[otherView(view)] });
  }
  return out;
}

// the tab a view opens on: this browser's start tab when the view lists it, else Home (Personal) or Inbox (Agent governor)
export const firstTab = (v: View, startTab: TabId): TabId => (viewOf(startTab, v) === v ? startTab : v === "personal" ? "home" : "inbox");
