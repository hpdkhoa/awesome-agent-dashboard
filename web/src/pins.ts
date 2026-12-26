// Pinned sessions (the owner, 2026-12-27: "In the session view I need the pin feature", picked "B. Session on top, this
// browser"): the ids of the sessions this browser pinned, newest pin first, in one localStorage key. Nothing goes to the
// bridge or Firestore, so the phone and the PC keep their own pins. Every open tab of this browser follows a change.
import { useEffect, useState } from "react";

export const PINS_KEY = "aad.pins.sessions";
const PINS_EVENT = "aad-pins";

export function readPins(): string[] {
  try {
    const v = JSON.parse(localStorage.getItem(PINS_KEY) ?? "[]") as unknown;
    return Array.isArray(v) ? v.filter((x): x is string => typeof x === "string" && x.length > 0) : [];
  } catch { return []; }
}

function writePins(ids: string[]) {
  try {
    if (ids.length) localStorage.setItem(PINS_KEY, JSON.stringify(ids));
    else localStorage.removeItem(PINS_KEY);
  } catch { /* blocked storage: the pin lasts this page view only */ }
  window.dispatchEvent(new Event(PINS_EVENT));
}

/** Pin when not pinned, unpin when pinned; a new pin goes first. */
export function togglePin(id: string, now: string[] = readPins()) {
  writePins(now.includes(id) ? now.filter((x) => x !== id) : [id, ...now]);
}

export function usePins(): [string[], (id: string) => void] {
  const [pins, setPins] = useState<string[]>(readPins);
  useEffect(() => {
    const again = () => setPins(readPins());
    const other = (e: StorageEvent) => { if (e.key === PINS_KEY || e.key === null) again(); };
    window.addEventListener(PINS_EVENT, again);
    window.addEventListener("storage", other);
    return () => { window.removeEventListener(PINS_EVENT, again); window.removeEventListener("storage", other); };
  }, []);
  return [pins, (id: string) => togglePin(id)];
}

/** Pinned rows first in pin order, then the rest in their own order. */
export function pinnedFirst<T extends { id: string }>(rows: T[], pins: string[]): { pinned: T[]; rest: T[] } {
  const byId = new Map(rows.map((r) => [r.id, r] as const));
  const pinned = pins.map((id) => byId.get(id)).filter((r): r is T => !!r);
  const set = new Set(pins);
  return { pinned, rest: rows.filter((r) => !set.has(r.id)) };
}
