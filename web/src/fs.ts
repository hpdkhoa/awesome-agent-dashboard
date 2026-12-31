// The page's database calls, with the names the Firestore SDK has, served by the bridges' local databases (the owner's
// words, 2026-11-13: "each bridge give out their data and dashboard will render all data after filter in dashboard
// side"; 2026-11-29: "I want the dashboard connect to bridges and show the data from these multiple bridge, when bridge
// off then just state it out, no more back up"). No agent data is read from or written to Firestore.
//
// - Every plugged box (bridge.ts) is asked; the answers are merged by id, sorted and cut here. A record belongs to the
//   box that gave it: its updates and deletes go back there. A new record goes to the box its `machine` names, or to
//   the box that holds its plan; settings (meta, pushSubs) go to every box.
// - Live updates: one open "changes" call per box; a listener asks again only when its collection changed there.
// - A box is off: none of its records are shown until it is back; the header names it. Every box is off: the page says
//   so and shows no data. An off box is tried again after 2, 5, 10 and then every 30 s. One missed call is asked once
//   more before a box counts as off, so a short drop does not empty the page.
// Money (moneyData.ts), the bridge list (bridge.ts), claims (ClaimChip.tsx) and the sign-in check (owner.ts) are the
// only things on Firestore.
import { useEffect, useState } from "react";
import { BridgeDown, boxes, postTo, type Box } from "./bridge";
import { mergeRows, targetOf, type Row, type Write } from "./fanout";

type Filter = [string, string, unknown];
export type QueryConstraint =
  | { t: "where"; f: Filter }
  | { t: "orderBy"; field: string; desc: boolean }
  | { t: "limit"; n: number }
  | { t: "startAfter"; snap: QueryDocumentSnapshot };
type CollRef = { kind: "coll"; name: string };
type DocRef = { kind: "doc"; coll: string; id: string; path: string; pick?: string[] };
type Query = { kind: "query"; name: string; cons: QueryConstraint[]; pick?: string[] };
type Data = Record<string, unknown>;

export type QueryDocumentSnapshot = { id: string; data: () => Data; exists: () => true; ref: DocRef };
export type DocumentSnapshot = { id: string; data: () => Data | undefined; exists: () => boolean; ref: DocRef };
export type QuerySnapshot = {
  docs: QueryDocumentSnapshot[]; size: number; empty: boolean;
  forEach: (fn: (d: QueryDocumentSnapshot) => void) => void; docChanges: () => { doc: QueryDocumentSnapshot }[];
};

export const collection = (_db: unknown, name: string): CollRef => ({ kind: "coll", name });
export function doc(_db: unknown, a: string, b?: string): DocRef {
  const [coll, id] = b === undefined ? a.split("/") : [a, b];
  return { kind: "doc", coll, id, path: `${coll}/${id}` };
}
// A record read with only the named fields (the bridge's "pick": a slim answer). A name that crosses a list takes the
// field from every item: "parts.steps.title". The owner, 2026-12-24: "Fix all" on "The answer still carries whole plan
// versions (142 KB sent, about 10 KB needed)". A bridge that does not know pick answers the whole record, which reads the same.
// On a search every found record comes with only the named fields (a one-shot read, getDocs).
export function picked(ref: DocRef, fields: string[]): DocRef;
export function picked(ref: Query, fields: string[]): Query;
export function picked(ref: DocRef | Query, fields: string[]): DocRef | Query { return { ...ref, pick: fields }; }
export const where = (field: string, op: string, value: unknown): QueryConstraint => ({ t: "where", f: [field, op, value] });
export const orderBy = (field: string, dir: "asc" | "desc" = "asc"): QueryConstraint => ({ t: "orderBy", field, desc: dir === "desc" });
export const limit = (n: number): QueryConstraint => ({ t: "limit", n });
export const startAfter = (snap: QueryDocumentSnapshot): QueryConstraint => ({ t: "startAfter", snap });
export const query = (c: CollRef | Query, ...cons: QueryConstraint[]): Query =>
  c.kind === "coll" ? { kind: "query", name: c.name, cons } : { kind: "query", name: c.name, cons: [...c.cons, ...cons] };

// the boxes ---------------------------------------------------------------------------------------------------------
// loading: the bridge list is not read yet; none: no box is plugged in; off: every plugged box is off; on: one answers
export type Source = "loading" | "none" | "off" | "on";
export type BoxState = { name: string; url: string; up: boolean };
type Live = Box & { up: boolean; seq: number; pumping: boolean };
let live: Live[] | null = null;
const owners = new Map<string, string>(); // record path -> the url of the box that gave it
const seen = new Set<() => void>();
const tell = () => seen.forEach((f) => f());
const sourceNow = (): Source => (live === null ? "loading" : !live.length ? "none" : live.some((b) => b.up) ? "on" : "off");

/** The list of boxes was read and holds none ("no bridge plugged in") The Resource manager checks it against the registry. */
export const noBoxes = (): boolean => live !== null && !live.length;
export const boxStates = (): BoxState[] => (live ?? []).map((b) => ({ name: b.name, url: b.url, up: b.up }));
export function useSource(): { source: Source; boxes: BoxState[]; stuck: string[] } {
  const snap = () => ({ source: sourceNow(), boxes: boxStates(), stuck: stuckBoxes() });
  const [s, setS] = useState(snap);
  useEffect(() => {
    const f = () => setS(snap());
    seen.add(f);
    f();
    return () => {
      seen.delete(f);
    };
  }, []);
  return s;
}
// The boxes that answer now, as one text: something read once (no listener) is read again when it changes.
export const useUpKey = (): string => useSource().boxes.filter((b) => b.up).map((b) => b.url).join(" ");
// The address of the box that gave this record: two boxes may hold different records under one id.
export const ownerOf = (coll: string, id: string): string | undefined => owners.get(`${coll}/${id}`);
// The box that gave this record is off, unplugged or gone: a list read earlier leaves the record out.
export const isGone = (coll: string, id: string): boolean => {
  const url = owners.get(`${coll}/${id}`);
  return !!url && live !== null && !live.some((b) => b.url === url && b.up);
};

let reading: Promise<void> | null = null;
async function all(): Promise<Live[]> {
  if (!live) {
    reading ??= boxes().then((list) => {
      live ??= list.map((b) => ({ ...b, up: true, seq: -1, pumping: false }));
      tell();
    }).finally(() => {
      reading = null;
    });
    await reading;
  }
  return live ?? [];
}
// The registry changed (a box plugged or unplugged): take the new list, keep what is known about the old boxes.
export async function reloadBoxes(): Promise<void> {
  const old = live ?? [];
  live = (await boxes()).map((b) => old.find((o) => o.url === b.url) ?? { ...b, up: true, seq: -1, pumping: false });
  tell();
  for (const l of listeners) void refresh(l);
  for (const b of live) void pump(b);
  if (live.some((b) => !b.up)) retryLater();
}

const RETRY_MS = [2000, 5000, 10000, 30000];
const CONFIRM_MS = 1500;
let retry: ReturnType<typeof setTimeout> | null = null;
let tries = 0;
function retryLater() {
  if (retry) return;
  retry = setTimeout(async () => {
    retry = null;
    tries += 1;
    await Promise.all((live ?? []).filter((x) => !x.up).map(async (b) => {
      try {
        await postTo(b.url, "/data", { op: "seq" });
        mark(b, true);
      } catch {
        // still off
      }
    }));
    if ((live ?? []).some((x) => !x.up)) retryLater();
    else tries = 0;
  }, RETRY_MS[Math.min(tries, RETRY_MS.length - 1)]);
}
function mark(b: Live, up: boolean) {
  if (b.up === up) return;
  b.up = up;
  if (!up) {
    b.seq = -1;
    retryLater();
  }
  tell();
  for (const l of listeners) void refresh(l); // one box came or went: every list is asked again
  if (up) void pump(b);
}
const OFF = "Every bridge is off: nothing was read or saved. Try again when a bridge is back.";
const NONE = "No bridge is plugged in: plug one in in the Resource manager.";
const offText = () => (sourceNow() === "none" ? NONE : OFF);

const ASKS = new Set(["get", "find", "count", "seq", "changes", "many", "projectStatus"]); // safe to ask again; a write never is (many: gets only)
const ASK_TRIES = 4;
const pause = (ms: number) => new Promise((r) => setTimeout(r, ms));
// One probe at a time decides whether a box is off, however many calls failed together: after a bridge comes back, every
// list asks it at once, and a few refused calls in that burst must not turn it off again.
const probes = new Map<Live, Promise<boolean>>();
function probe(b: Live): Promise<boolean> {
  let p = probes.get(b);
  if (!p) {
    p = pause(CONFIRM_MS).then(() => postTo(b.url, "/data", { op: "seq" })).then(() => true, (e) => !(e instanceof BridgeDown))
      .then((up) => {
        mark(b, up);
        return up;
      }).finally(() => probes.delete(b));
    probes.set(b, p);
  }
  return p;
}
async function callBox<T>(b: Live, body: { op: string; [k: string]: unknown }, signal?: AbortSignal): Promise<T> {
  for (let n = 1; ; n++) {
    try {
      const r = await postTo<T>(b.url, "/data", body, signal);
      mark(b, true);
      return r;
    } catch (e) {
      if (!(e instanceof BridgeDown) || signal?.aborted || !b.up) throw e;
      if (!(await probe(b)) || !ASKS.has(body.op) || n >= ASK_TRIES) throw e;
      await pause(Math.random() * 300 * n); // the calls of one burst spread out
    }
  }
}
// The boxes that answer now.
async function ups(): Promise<Live[]> {
  return (await all()).filter((b) => b.up);
}

// snapshots ---------------------------------------------------------------------------------------------------------
const docSnap = (ref: DocRef, data: Data | null | undefined): DocumentSnapshot =>
  ({ id: ref.id, data: () => data ?? undefined, exists: () => data != null, ref });
function querySnap(name: string, rows: Row[], before?: Map<string, string>): QuerySnapshot {
  const docs = rows.map((r) => ({ id: r.id, data: () => r.data, exists: () => true as const, ref: doc(null, name, r.id) }));
  const changed = before ? docs.filter((d) => before.get(d.id) !== JSON.stringify(d.data())) : docs;
  const gone = before ? [...before.keys()].filter((id) => !rows.some((r) => r.id === id)).length : 0;
  return {
    docs, size: docs.length, empty: docs.length === 0, forEach: (fn) => docs.forEach(fn),
    docChanges: () => [...changed.map((d) => ({ doc: d })), ...Array.from({ length: gone }, () => ({ doc: docs[0] }))],
  };
}
const fieldOf = (d: Data, path: string) => path.split(".").reduce<unknown>((cur, k) => (cur as Data | undefined)?.[k], d);
function shape(q: Query) {
  const order = q.cons.find((c) => c.t === "orderBy") as Extract<QueryConstraint, { t: "orderBy" }> | undefined;
  const after = q.cons.find((c) => c.t === "startAfter") as Extract<QueryConstraint, { t: "startAfter" }> | undefined;
  const lim = q.cons.find((c) => c.t === "limit") as Extract<QueryConstraint, { t: "limit" }> | undefined;
  return { order, after, limit: lim?.n ?? 0 };
}
function findBody(q: Query) {
  const { order, after, limit: n } = shape(q);
  return {
    op: "find", coll: q.name, filters: q.cons.filter((c) => c.t === "where").map((c) => (c as { f: Filter }).f),
    order: order?.field ?? "", desc: order?.desc ?? false, limit: n,
    ...(after && order ? { after: [fieldOf(after.snap.data(), order.field), after.snap.id] } : {}),
    ...(q.pick ? { pick: q.pick } : {}),
  };
}

// A box that is on but gave no answer to this read, or refused it (401, 500).
const stuckError = (b: Live, e: unknown): Error =>
  Object.assign(e instanceof BridgeDown ? new BridgeDown("A bridge that is on did not answer: asked again.") : (e as Error), { box: b.name });
// A list of one plan's records: a part of it missing would show the plan as empty (the owner, 2026-12-01: "the plan
// loaded but without the step status and the run data, loaded as empty and new plan").
const ofOnePlan = (q: Query) => q.cons.some((c) => c.t === "where" && c.f[0] === "planId");
type Kept = { last: Map<string, Row[]>; stuck: Error | null }; // a listener's last good rows per box; its read to ask again

// Every box that answers is asked; null: none answered. kept: a listener's. A box that is on but does not answer this
// read gives the listener's last good rows from it, and the read is asked again (kept.stuck).
async function findAll(q: Query, kept?: Kept): Promise<Row[] | null> {
  const list = await ups();
  if (!list.length) return null;
  const got = await Promise.allSettled(list.map((b) => callBox<{ docs: Row[] }>(b, findBody(q))));
  if (kept) kept.stuck = null;
  const parts: Row[][] = [];
  got.forEach((g, i) => {
    const b = list[i];
    if (g.status === "fulfilled") {
      for (const r of g.value.docs) owners.set(`${q.name}/${r.id}`, b.url);
      kept?.last.set(b.url, g.value.docs);
      parts.push(g.value.docs);
      return;
    }
    if (!b.up) return; // off: none of its records are shown
    const e = stuckError(b, g.reason);
    const had = kept?.last.get(b.url);
    if (kept && had) {
      kept.stuck = e;
      parts.push(had);
      return;
    }
    // never read: a list without its part would look complete, so nothing is shown and it is asked again. A refusal on
    // a list of no one plan still shows the other boxes, so one box that keeps refusing never blocks the whole page.
    if (g.reason instanceof BridgeDown || (kept && ofOnePlan(q))) throw e;
    if (kept) kept.stuck = e;
  });
  if (!parts.length) {
    const hard = got.find((g) => g.status === "rejected" && !(g.reason instanceof BridgeDown)) as PromiseRejectedResult | undefined;
    if (hard) throw hard.reason;
    return null;
  }
  const { order, limit: n } = shape(q);
  return mergeRows(parts, order?.field ?? "", order?.desc ?? false, n, q.name);
}
// Records asked by id at the same moment go to a box as one call (the bridge's "many": several reads in one round trip).
// The owner, 2026-12-24: "in the office view, current reading floor is too long, check how it is running now and optimize
// loading phase": a house asked one call per floor; now its floors' plan versions are one call, each read by its id.
// One record asked alone is a plain "get", as before.
type Wait = { path: string; pick?: string[]; ok: (d: Data | null) => void; no: (e: unknown) => void };
const waits = new Map<Live, Wait[]>();
const MANY = 40; // the bridge answers at most 40 reads in one "many"
function getFrom(b: Live, path: string, pick?: string[]): Promise<Data | null> {
  return new Promise((ok, no) => {
    let q = waits.get(b);
    if (!q) {
      waits.set(b, (q = []));
      queueMicrotask(() => sendGets(b));
    }
    q.push({ path, pick, ok, no });
  });
}
const getCall = (w: Wait) => (w.pick ? { op: "get", path: w.path, pick: w.pick } : { op: "get", path: w.path });
function sendGets(b: Live) {
  const q = waits.get(b) ?? [];
  waits.delete(b);
  for (let i = 0; i < q.length; i += MANY) {
    const part = q.slice(i, i + MANY);
    if (part.length === 1) {
      callBox<{ doc: Data | null }>(b, getCall(part[0])).then((r) => part[0].ok(r.doc), part[0].no);
      continue;
    }
    callBox<{ results: { doc: Data | null }[] }>(b, { op: "many", calls: part.map(getCall) }).then((r) => {
      // an answer with fewer results than asked is no answer: never read as "no such record"
      if (!Array.isArray(r.results) || r.results.length !== part.length) return part.forEach((w) => w.no(new Error("The bridge answered a part of the reads only.")));
      part.forEach((w, k) => w.ok(r.results[k].doc ?? null));
    }, (e) => part.forEach((w) => w.no(e)));
  }
}
async function getAll(ref: DocRef): Promise<{ doc: Data | null } | null> {
  const list = await ups();
  if (!list.length) return null;
  const own = owners.get(ref.path);
  const ordered = [...list.filter((b) => b.url === own), ...list.filter((b) => b.url !== own)];
  let answered = false;
  let stuck: Error | null = null;
  for (const b of ordered) {
    try {
      const d = await getFrom(b, ref.path, ref.pick);
      answered = true;
      if (d) {
        owners.set(ref.path, b.url);
        return { doc: d };
      }
    } catch (e) {
      if (b.up) stuck ??= stuckError(b, e); // it is on and may hold the record: no answer is not "no such record"
    }
  }
  if (stuck) throw stuck;
  return answered ? { doc: null } : null;
}

// one-shot reads: with no box that answers they fail, saying so ------------------------------------------------------
export async function getDoc(ref: DocRef): Promise<DocumentSnapshot> {
  const got = await getAll(ref);
  if (!got) throw new BridgeDown(offText());
  return docSnap(ref, got.doc);
}
export async function getDocs(q: Query | CollRef): Promise<QuerySnapshot> {
  const qq = q.kind === "coll" ? query(q) : q;
  const rows = await findAll(qq);
  if (!rows) throw new BridgeDown(offText());
  return querySnap(qq.name, rows);
}
// Every record of one project, counted by collection, summed over the boxes that answer (the bridge's project key,
// lookup.py; the owner, 2026-12-24: "the project key display page is project page"). null: no box could count it.
export async function projectCounts(project: string): Promise<Record<string, number> | null> {
  const list = await ups();
  const got = await Promise.allSettled(list.map((b) => callBox<{ by?: Record<string, number> | null }>(b, { op: "count", project })));
  const ok = got.flatMap((g) => (g.status === "fulfilled" && g.value.by ? [g.value.by] : []));
  if (!ok.length) return null;
  const out: Record<string, number> = {};
  for (const by of ok) for (const [k, n] of Object.entries(by)) out[k] = (out[k] ?? 0) + n;
  return out;
}
// A project's report panel, its live part in one slim answer (the bridge's projects.status; the owner, 2026-12-27:
// "I want the project avatar has their report with latest status display without need to ask"). The box that knows the
// project answers; with several, the answer with the most plans wins. null: no box could answer.
export async function projectStatus<T extends { plans: unknown[] }>(project: string): Promise<T | null> {
  const list = await ups();
  const got = await Promise.allSettled(list.map((b) => callBox<{ status?: T }>(b, { op: "projectStatus", project })));
  const ok = got.flatMap((g) => (g.status === "fulfilled" && g.value.status ? [g.value.status] : []));
  return ok.sort((a, b) => b.plans.length - a.plans.length)[0] ?? null;
}
// Every project's status for the Total report (the owner, 2026-12-31: "make me wow with this total report page and this
// page can select plan/project report details as change channel in the machine screen"): one "many" per box with every
// project in it (40 a call). A bridge older than projectStatus-in-many answers fewer results: then each project is asked
// alone. Per project the answer with the most plans wins, as in projectStatus. null: no box could answer.
export async function projectStatuses<T extends { plans: unknown[] }>(projects: string[]): Promise<Record<string, T> | null> {
  const list = await ups();
  if (!list.length || !projects.length) return list.length ? {} : null;
  const one = (b: Live, project: string) => callBox<{ status?: T }>(b, { op: "projectStatus", project }).then((r) => r.status ?? null, () => null);
  const fromBox = async (b: Live): Promise<(T | null)[]> => {
    const out: (T | null)[] = [];
    for (let i = 0; i < projects.length; i += MANY) {
      const part = projects.slice(i, i + MANY);
      // a box that does not answer is out (its error goes up); a short answer is an older bridge: ask one by one
      const r = await callBox<{ results?: { status?: T; error?: string }[] }>(b, { op: "many", calls: part.map((project) => ({ op: "projectStatus", project })) });
      if (Array.isArray(r.results) && r.results.length === part.length) out.push(...r.results.map((x) => x.status ?? null));
      else out.push(...(await Promise.all(part.map((p) => one(b, p)))));
    }
    return out;
  };
  const got = await Promise.allSettled(list.map(fromBox));
  const boxes = got.flatMap((g) => (g.status === "fulfilled" ? [g.value] : []));
  if (!boxes.length) return null;
  const res: Record<string, T> = {};
  projects.forEach((p, k) => { const best = boxes.map((x) => x[k]).filter((x): x is T => !!x).sort((a, b) => b.plans.length - a.plans.length)[0]; if (best) res[p] = best; });
  return res;
}
export async function getCountFromServer(c: CollRef) {
  const list = await ups();
  const got = await Promise.allSettled(list.map((b) => callBox<{ count: number }>(b, { op: "count", coll: c.name })));
  const ok = got.filter((g) => g.status === "fulfilled") as PromiseFulfilledResult<{ count: number }>[];
  if (!ok.length) throw new BridgeDown(offText());
  const n = ok.reduce((a, g) => a + g.value.count, 0);
  return { data: () => ({ count: n }) };
}

// writes: to the box that owns the record ----------------------------------------------------------------------------
async function write(ws: Write[]): Promise<void> {
  const everyone = await all();
  const list = everyone.filter((b) => b.up);
  if (!list.length) throw new Error(offText());
  const per = new Map<Live, Write[]>();
  const anywhere: Write[] = []; // an update or delete of a record no box has shown yet: every box is asked
  for (const w of ws) {
    const t = targetOf(w, owners, everyone.map((b) => ({ name: b.name, url: b.url })));
    if (t === "all") for (const b of list) per.set(b, [...(per.get(b) ?? []), w]);
    else if (t === "any") anywhere.push(w);
    else {
      const b = everyone.find((x) => x.url === t) ?? list[0];
      if (!b.up) throw new Error(`The box ${b.name || "that holds this record"} is off: try again when its bridge is back.`);
      per.set(b, [...(per.get(b) ?? []), w]);
    }
  }
  try {
    for (const [b, mine] of per) {
      const r = await callBox<{ ok?: boolean }>(b, mine.length === 1 ? mine[0] : { op: "batch", writes: mine });
      if (mine.length === 1 && mine[0].op === "update" && r.ok === false) throw Object.assign(new Error("No such record: it was deleted."), { code: "not-found" });
      for (const w of mine) if (w.op === "set") owners.set(w.path, b.url);
    }
    for (const w of anywhere) {
      const got = await Promise.allSettled(list.map((b) => callBox<{ ok?: boolean }>(b, w)));
      const hit = got.findIndex((g) => g.status === "fulfilled" && g.value.ok !== false);
      if (w.op === "update" && hit < 0) throw Object.assign(new Error("No such record: it was deleted."), { code: "not-found" });
      if (hit >= 0 && w.op === "update") owners.set(w.path, list[hit].url);
    }
  } catch (e) {
    throw e instanceof BridgeDown ? new Error("The bridge did not answer: not saved. Try again when it is back.") : e;
  }
}
export const setDoc = (ref: DocRef, data: Data, opts?: { merge?: boolean }) => write([{ op: "set", path: ref.path, data, merge: !!opts?.merge }]);
export const updateDoc = (ref: DocRef, fields: Data) => write([{ op: "update", path: ref.path, fields }]);
export const deleteDoc = (ref: DocRef) => write([{ op: "delete", path: ref.path }]);
// The trash (the owner, 2026-12-15: "Xoá mềm có thùng rác 7 ngày cho các bảng moneyEntries, plans, records, inbox";
// "có option xóa vĩnh viễn"). A delete of those goes to the box's trash; forever deletes at once; trash puts a record's
// linked records in the same entry, so a restore brings it back whole.
export type DeleteOpts = { forever?: boolean; trash?: string; label?: string };
// restore and purge go to every box that is up: only the box that holds the entry answers ok
export async function askEveryBox(body: { op: string; [k: string]: unknown }): Promise<boolean> {
  const got = await Promise.allSettled((await ups()).map((b) => callBox<{ ok?: boolean }>(b, body)));
  if (!got.some((g) => g.status === "fulfilled")) throw new Error(offText());
  return got.some((g) => g.status === "fulfilled" && g.value.ok);
}
export function writeBatch(_db: unknown) {
  const writes: Write[] = [];
  return {
    set: (ref: DocRef, data: Data, opts?: { merge?: boolean }) => void writes.push({ op: "set", path: ref.path, data, merge: !!opts?.merge }),
    update: (ref: DocRef, fields: Data) => void writes.push({ op: "update", path: ref.path, fields }),
    delete: (ref: DocRef, o: DeleteOpts = {}) => void writes.push({ op: "delete", path: ref.path,
      ...(o.forever ? { forever: true } : {}), ...(o.trash ? { trash: o.trash } : {}), ...(o.label ? { label: o.label } : {}) }),
    commit: () => write(writes),
  };
}

// listeners ----------------------------------------------------------------------------------------------------------
type Listener = {
  target: Query | DocRef; cb: (s: never) => void; before?: Map<string, string>; gone?: boolean; again?: ReturnType<typeof setTimeout>;
  kept: Kept;
};
const listeners = new Set<Listener>();
const collOf = (l: Listener) => (l.target.kind === "doc" ? l.target.coll : l.target.name);

// The boxes that are on but have a read not answered yet: named in the header and where a plan waits for them.
export const stuckBoxes = (): string[] =>
  [...new Set([...listeners].filter((l) => l.kept.stuck).map((l) => (l.kept.stuck as { box?: string }).box || "the bridge"))].sort();
let stuckSaid = "";
function sayStuck() {
  const now = stuckBoxes().join(" ");
  if (now === stuckSaid) return;
  stuckSaid = now;
  tell();
}
function askAgain(l: Listener) {
  l.again ??= setTimeout(() => {
    l.again = undefined;
    void refresh(l);
  }, 5000);
}
async function refresh(l: Listener): Promise<void> {
  await ask(l);
  sayStuck();
}
async function ask(l: Listener): Promise<void> {
  if (l.gone) return;
  try {
    if (l.target.kind === "doc") {
      const got = await getAll(l.target);
      l.kept.stuck = null;
      if (!got && sourceNow() === "on") return; // a box went away meanwhile: mark() asks again
      const data = got ? got.doc : null; // no box answers: nothing is shown
      const key = JSON.stringify(data);
      if (l.before?.get("doc") === key) return;
      l.before = new Map([["doc", key]]);
      if (!l.gone) (l.cb as (s: DocumentSnapshot) => void)(docSnap(l.target, data));
    } else {
      const found = await findAll(l.target, l.kept);
      if (l.kept.stuck && !l.gone) askAgain(l);
      if (!found && sourceNow() === "on") return;
      const rows = found ?? []; // no box answers: nothing is shown
      const snap = querySnap(l.target.name, rows, l.before);
      if (l.before && snap.docChanges().length === 0) return;
      l.before = new Map(rows.map((r) => [r.id, JSON.stringify(r.data)]));
      if (!l.gone) (l.cb as (s: QuerySnapshot) => void)(snap);
    }
  } catch (e) {
    // a box went away: mark() asked every listener again. A read not answered by a box that is on: asked again
    l.kept.stuck = (e as { box?: string }).box !== undefined ? (e as Error) : null;
    if (!l.gone && sourceNow() === "on") askAgain(l);
  }
}
// one open call per box for every listener: the box answers when something changed there, or after 25 s
async function pump(b: Live): Promise<void> {
  if (b.pumping) return;
  b.pumping = true;
  try {
    while (listeners.size > 0 && b.up && (live ?? []).includes(b)) {
      if (typeof document !== "undefined" && document.visibilityState === "hidden") {
        await new Promise((r) => setTimeout(r, 5000)); // a hidden tab asks nothing; its listeners refresh when it shows
        continue;
      }
      try {
        if (b.seq < 0) b.seq = (await callBox<{ seq: number }>(b, { op: "seq" })).seq;
        const r = await callBox<{ seq: number; changes: { path: string; coll: string }[]; reset?: boolean }>(b, { op: "changes", since: b.seq, wait: 25 });
        b.seq = r.seq;
        const colls = new Set(r.changes.map((c) => c.coll));
        const paths = new Set(r.changes.map((c) => c.path));
        for (const l of [...listeners]) {
          if (r.reset || (l.target.kind === "doc" ? paths.has(l.target.path) : colls.has(collOf(l)))) void refresh(l);
        }
      } catch (e) {
        if (!(e instanceof BridgeDown)) await new Promise((r) => setTimeout(r, 3000));
      }
    }
  } finally {
    b.pumping = false;
  }
}
async function pumpAll(): Promise<void> {
  for (const b of await all()) void pump(b);
}
if (typeof document !== "undefined") {
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "visible") {
      for (const b of live ?? []) b.seq = -1; // changes while hidden were not followed: ask every listener once
      for (const l of listeners) void refresh(l);
      void pumpAll();
    }
  });
}

export function onSnapshot(target: DocRef, cb: (s: DocumentSnapshot) => void, onError?: (e: unknown) => void): () => void;
export function onSnapshot(target: Query | CollRef, cb: (s: QuerySnapshot) => void, onError?: (e: unknown) => void): () => void;
export function onSnapshot(target: DocRef | Query | CollRef, cb: ((s: DocumentSnapshot) => void) | ((s: QuerySnapshot) => void)): () => void {
  const l: Listener = { target: target.kind === "coll" ? query(target) : target, cb: cb as (s: never) => void, kept: { last: new Map(), stuck: null } };
  listeners.add(l);
  void refresh(l);
  void pumpAll();
  return () => {
    l.gone = true;
    if (l.again) clearTimeout(l.again);
    listeners.delete(l);
    sayStuck();
  };
}
