// Which bridge is which in the Resource manager (StatusBar.tsx): pure, no page, no Firestore (the owner, 2026-12-01: "the bridge
// health now is only 1 bridge and don't know which target is, improve it for now is multiple bridge phase").
import type { Box } from "./bridge";

/** Bridges are plugged in, but the page reads its data from none of them. missed: one of them does keep data here, so the
 *  page's list is out of date and must be read again. */
export const missedBoxes = (none: boolean, boxes: Pick<Box, "plugged" | "db">[]): boolean =>
  none && boxes.some((b) => b.plugged !== false && b.db === "local");
/** What the page says when it reads no box: never "no bridge" while the Resource manager shows one. */
export const noDataText = (boxes: Pick<Box, "plugged">[] | null): string =>
  boxes?.some((b) => b.plugged !== false) ? "bridge on, but it shares no data with this page" : "no bridge plugged in · no data";
import type { HealthAnswer, HealthState } from "./Health";
import { lookFor, type Looks } from "./look";

// on: answers; down: pinged, no answer; checking: not answered yet; unplugged: the owner left it out, never pinged
export type Word = "on" | "down" | "checking" | "unplugged";
export type States = Record<string, HealthState>; // by the box's name in the registry

export const wordOf = (b: Box, s?: HealthState): Word =>
  b.plugged === false ? "unplugged" : !s || s.kind === "wait" ? "checking" : s.kind === "ok" ? "on" : "down";

// The bridges the page pings: every plugged one, also one that works on another box's database.
export const pinged = (list: Box[]): Box[] => list.filter((b) => b.plugged !== false);

export function summary(list: Box[], st: States) {
  const p = pinged(list);
  const of = (w: Word) => p.filter((b) => wordOf(b, st[b.name]) === w).map((b) => b.name);
  return {
    total: p.length,
    on: of("on"),
    down: of("down"),
    checking: of("checking"),
    newCode: p.filter((b) => { const s = st[b.name]; return s?.kind === "ok" && s.h.newCode; }).map((b) => b.name),
  };
}

// The field leads of the Office: every pinged bridge with its shown name, its colour and its state, in name order (the
// owner, 2026-12-09: "the field lead icon in office not showing how many bridge currently online with each color and
// name from each bridge"). The field draws one lead per bridge that is on.
export type FieldLead = { name: string; label: string; colour: string; word: Word };
export const fieldLeads = (list: Box[], st: States, looks: Looks): FieldLead[] =>
  pinged(list).map((b) => { const l = lookFor(looks, b.name); return { name: b.name, label: l.label, colour: l.colour, word: wordOf(b, st[b.name]) }; })
    .sort((a, b) => a.name.localeCompare(b.name));

// What a box uses now, in percent (the status bar, StatusBar.tsx); undefined: its bridge does not say (old, or not read).
export const loadOf = (h: Pick<HealthAnswer, "resources" | "usage">): { cpu?: number; ram?: number } => {
  const r = h.resources;
  return { cpu: h.usage?.cpuPct, ram: r?.ramTotalGB ? 100 * (1 - r.ramGB / r.ramTotalGB) : undefined };
};
export const loadTone = (pct: number) => (pct >= 90 ? "bad" : pct >= 75 ? "warn" : "ok");
/** a size given in GB: 53 MB, 1.4 GB, 460 GB */
export const size = (gb: number) => (gb < 1 ? `${Math.round(gb * 1024)} MB` : `${gb < 100 ? Math.round(gb * 10) / 10 : Math.round(gb)} GB`);

// The bridge at this address names itself otherwise than the registry does: a restart would reach another bridge than
// the name on the button. "" when they agree or it has not answered.
export const otherName = (b: Box, s?: HealthState): string => {
  const said = s?.kind === "ok" ? s.h.machine : s?.kind === "down" ? s.last?.machine : "";
  return said && said !== b.name ? said : "";
};

// How its data reaches the page (the Boxes section had this line).
export const dataOf = (b: Box, list: Box[]): string =>
  b.db === "host"
    ? `on another box's database: ${list.find((x) => x.url === b.dbHost)?.name ?? b.dbHost}`
    : b.db === "local"
      ? "its own database"
      : "old bridge, update it";
