// One view (the owner, 2026-12-26: "B. Remove the Personal view"). The page had two views, Personal and Agent governor
// (plan 320158045dcd43998eaf part V); Personal left with Money and Rates, so every tab is listed in the one view and
// personal work (the mark the bridge wrote: "work started from Personal is personal", dec:736) is listed with the rest,
// tagged green. No stored record is changed: the mark stays on the rows that hold it.
import type { TabId } from "./prefs";

// the one reader of the personal mark: a row without the field is agent work
// (typed as any object, so the data types need no field)
export const isPersonal = (x: object | null | undefined) => (x as { personal?: unknown } | null | undefined)?.personal === true;

export type RowId = TabId | "start";
// the rows of the Ctrl + Space menu, in their order; the start action is drawn by the page as its two rows
export const TABLE: [RowId, string][] = [
  ["inbox", "Inbox"],
  ["plans", "Plans"],
  ["sessions", "Sessions"],
  ["runs", "Runs"],
  ["report", "Report"], // the owner, 2026-12-23: "I want a report page for this"
  ["projects", "Projects"],
  ["records", "Records"],
  ["office", "Office"],
  ["storage", "Storage"],
  ["settings", "Settings"],
  ["start", "+ Start"],
];

export type ViewRow = { id: RowId; label: string };

// The popup rows for what is typed. hidden: tabs this browser hides (Settings) never show. Words match as the popup
// did: the label holds what is typed.
export function rowsFor(query: string, hidden: readonly string[] = []): ViewRow[] {
  const q = query.trim().toLowerCase();
  return TABLE.filter(([id, label]) => !hidden.includes(id) && (!q || label.toLowerCase().includes(q))).map(([id, label]) => ({ id, label }));
}
