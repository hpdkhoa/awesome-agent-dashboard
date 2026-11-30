// Text typed in a box of a bridge's record and not sent or saved yet stays in this browser (the owner, 2026-11-30,
// "Keep text you typed but did not save when its bridge goes off?": "Keep it in the browser."): the box goes away with
// its bridge's data and gets its text back when the bridge is back, also after a reload. Nothing goes to the bridge or
// Firestore. Sent or saved text is dropped; text not touched for 30 days is dropped too.
import { useEffect, useRef, useState } from "react";

const KEY = "aad.kept";
const DAYS = 30;
type Kept = Record<string, { text: string; at: number }>;

function all(now = Date.now()): Kept {
  try {
    const k = JSON.parse(localStorage.getItem(KEY) ?? "{}") as Kept;
    return Object.fromEntries(Object.entries(k).filter(([, v]) => typeof v?.text === "string" && now - v.at < DAYS * 86400000));
  } catch {
    return {};
  }
}
function write(k: Kept) {
  try {
    if (Object.keys(k).length) localStorage.setItem(KEY, JSON.stringify(k));
    else localStorage.removeItem(KEY);
  } catch {
    /* blocked or full storage: the box still works, its text is not kept */
  }
}
export const keptText = (id: string, now = Date.now()): string | null => all(now)[id]?.text ?? null;
export function forgetText(id: string) {
  const k = all();
  if (!(id in k)) return;
  delete k[id];
  write(k);
}
/** saved: what the bridge already holds for this box; an empty text or the saved one is not kept. */
export function keepText(id: string, text: string, saved = "", now = Date.now()) {
  if (!text.trim() || text.trim() === saved.trim()) return forgetText(id);
  write({ ...all(now), [id]: { text, at: now } });
}

/** useState for a text box, kept in this browser under id. The third value drops the kept text (it was sent or saved). */
export function useKept(id: string, saved = ""): [string, (v: string | ((t: string) => string)) => void, () => void] {
  const [own, setOwn] = useState<{ id: string; text: string | null }>(() => ({ id, text: keptText(id) }));
  // the same box now shows another record: its own text, never the one typed for the record before
  const mine = own.id === id ? own : { id, text: keptText(id) };
  if (mine !== own) setOwn(mine);
  const text = mine.text ?? saved;
  const now = useRef(text);
  now.current = text;
  const before = useRef({ id, saved });
  useEffect(() => {
    if (keptText(id)?.trim() === saved.trim()) forgetText(id);
    const was = before.current;
    before.current = { id, saved };
    // the saved text changed from outside while this box held the earlier saved one: show the new one
    if (was.id === id && was.saved !== saved && now.current.trim() === was.saved.trim()) setOwn({ id, text: null });
  }, [id, saved]);
  const set = (v: string | ((t: string) => string)) => {
    const next = typeof v === "function" ? v(now.current) : v;
    now.current = next;
    keepText(id, next, saved);
    setOwn({ id, text: next });
  };
  return [text, set, () => forgetText(id)];
}
