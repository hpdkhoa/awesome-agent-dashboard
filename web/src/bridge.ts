// The boxes that run a bridge, and signed calls to them (the owner's words, 2026-11-13: "use firestore as control plane,
// the bridge and data on dashboard will select directly from each bridge"; "make it in the way I can plug and play
// another box in this dashboard, same with unplug").
//
// Firestore holds only the registry: one small document per box, bridges/<name> {name, url, db, seenAt, plugged, label, color}. A
// bridge writes its own (bridge/agent_bridge/registry.py); `plugged` belongs to the owner, set here on the page. The
// registry is read at most every 10 minutes per browser and kept in localStorage, so a load costs no Firestore read.
import { collection, doc, getDocs, setDoc } from "firebase/firestore";
import type { FromBox } from "./eachBox";
import { db } from "./firebase";
import { idToken, isLocal, localMachine, localRefused } from "./local";

export type Box = { name: string; url: string; plugged: boolean; db?: string; dbHost?: string; seenAt?: string; label?: string; color?: string }; // db "host": it works on the database of the box at dbHost

const KEY = "aad.boxes";
const FRESH_MS = 10 * 60 * 1000;

function kept<T>(key: string): T | null {
  try {
    return JSON.parse(localStorage.getItem(key) ?? "null") as T | null;
  } catch {
    return null;
  }
}
function keep(key: string, v: unknown): void {
  try {
    localStorage.setItem(key, JSON.stringify(v));
  } catch {
    // private window: asked again next load
  }
}

let reading: Promise<Box[]> | null = null;
// Every registered box, plugged or not. force: read Firestore now (the Resource manager's Refresh, or after a plug).
export function registry(force = false): Promise<Box[]> {
  // local mode: the one box is the bridge that serves this page; no registry is read from Firestore
  if (isLocal()) return Promise.resolve([{ name: localMachine(), url: location.origin, plugged: true, db: "local" }]);
  const c = kept<{ at: number; boxes: Box[] }>(KEY);
  if (!force && c && Date.now() - c.at < FRESH_MS) return Promise.resolve(c.boxes);
  if (!force && c) {
    void registry(true); // older than 10 minutes: use it now, refresh behind
    return Promise.resolve(c.boxes);
  }
  return (reading ??= getDocs(collection(db, "bridges"))
    .then((s) => {
      const boxes = s.docs.map((d) => ({ plugged: true, ...(d.data() as Omit<Box, "plugged">), name: d.id }) as Box).filter((b) => b.url);
      keep(KEY, { at: Date.now(), boxes });
      return boxes;
    }, () => c?.boxes ?? [])
    .finally(() => {
      reading = null;
    }));
}

// The boxes the page talks to: the plugged ones that keep their data locally.
export async function boxes(): Promise<Box[]> {
  return (await registry()).filter((b) => b.plugged !== false && b.db === "local");
}
export const filesUrl = async (): Promise<string | null> => (await boxes())[0]?.url ?? null;

// Plug or unplug a box: its registry document's `plugged`, written by the owner; the page then leaves that box out, or
// takes it in again. Works while the box is off. The box's own data and bridge are not touched.
export async function setPlugged(name: string, plugged: boolean): Promise<Box[]> {
  if (isLocal()) throw new Error("Local mode has one box, this machine: nothing to plug or unplug.");
  await setDoc(doc(db, "bridges", name), { plugged }, { merge: true });
  return registry(true);
}

// A bridge's shown name and colour (the owner, 2026-12-08: "the bridge need a name and each bridge need a color"): the
// owner's, like `plugged`; the bridge never writes them. An empty value takes the default back (the registered name, the
// next free colour). See look.ts.
export async function setLook(name: string, label: string, color: string): Promise<Box[]> {
  if (isLocal()) throw new Error("Local mode keeps no bridge list: the name and colour are not saved.");
  await setDoc(doc(db, "bridges", name), { label, color }, { merge: true });
  return registry(true);
}

export class BridgeDown extends Error {}
const DOWN = "The PC does not answer: is the bridge running and the tunnel up?";

// One signed POST to one box. Throws BridgeDown when it does not answer at all (off, no tunnel), Error on a refusal.
export async function postTo<T>(url: string, path: string, body: unknown, signal?: AbortSignal): Promise<T> {
  const token = await idToken();
  let r: Response;
  try {
    r = await fetch(url + path, {
      method: "POST",
      headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" },
      body: JSON.stringify(body),
      signal,
    });
  } catch {
    throw new BridgeDown(DOWN);
  }
  if (r.status === 502 || r.status === 503 || r.status === 504 || r.status === 530) throw new BridgeDown(DOWN);
  const j = await r.json().catch(() => ({}));
  if (r.status === 401) localRefused(); // local mode: the session is over, back to the login card
  if (r.status === 404 && path === "/data") throw new BridgeDown("This bridge has no data API: update it.");
  if (!r.ok) throw Object.assign(new Error(j.error ?? `The bridge answered ${r.status}.`), { status: r.status });
  return j as T;
}

// The first box: only this tab's read count goes there (pageReads.ts), so it is counted once.
export async function bridgePost<T>(path: string, body: unknown, signal?: AbortSignal): Promise<T> {
  const url = await filesUrl();
  if (!url) throw new BridgeDown("The file viewer is off: set FILES_URL on the bridge.");
  return postTo<T>(url, path, body, signal);
}

// The same question to several bridges at once: every answer or its reason, named, in the order of the list. One bridge
// that is off holds no other (the owner, 2026-12-01, the panels that asked only the first bridge: "build them all").
export async function bridgePostEach<T>(path: string, body: unknown, list?: Box[]): Promise<FromBox<T>[]> {
  const ask = list ?? (await registry()).filter((b) => b.plugged !== false);
  if (!ask.length) throw new BridgeDown("No bridge is plugged in: plug one in in the Resource manager.");
  return Promise.all(
    ask.map((b) =>
      postTo<T>(b.url, path, body).then(
        (got) => ({ box: b.name, got }),
        (e) => ({ box: b.name, error: e instanceof BridgeDown ? "its bridge does not answer" : String((e as Error).message ?? e) }),
      ),
    ),
  );
}

// Something that lives on one box only (a file, a run's text, a session's log): each box is asked until one has it.
export async function bridgePostAny<T>(path: string, body: unknown): Promise<{ answer: T; url: string }> {
  const list = await boxes();
  if (!list.length) throw new BridgeDown("The file viewer is off: set FILES_URL on the bridge.");
  let last: unknown = new BridgeDown(DOWN);
  for (const b of list) {
    try {
      return { answer: await postTo<T>(b.url, path, body), url: b.url };
    } catch (e) {
      last = e; // not on this box, or this box is off: the next one
    }
  }
  throw last;
}
