// The Office field (the owner, 2026-12-08, review 9474945f): "each plan is a small room inside the big field, and the
// small room expand when more agent work in it, the orchestrator will have sub level inside each room"; "Now first";
// fast track "yes"; "Pick the orders log (A) and build it with the two levels"; guests: "another sub url which no need
// to login ... So guest is a view only with the replay".
// Pure functions: the records to the rooms, the rooms to their places, and the copy a guest may see. FieldCanvas.tsx
// draws; OfficeField.tsx and Guest.tsx show.
import type { InboxItem, Plan, Run } from "./data";
import { STALE_HOURS, approved, type OAsk, type OCmd, type OfficePlan } from "./office";

// bridge track.py: what a going run does now, from its own tool calls
export type TrackLine = { text: string; kind: string; at: string };
export type Track = { id: string; planId: string; stepId: string; sessionId: string; machine: string; n: number; files: number; text: string; kind: string; at: string; last: TrackLine[] };
// bridge orders.py: one line per decision
// bridge orders.py v2 (the owner, 2026-12-09): hlc = the hybrid logical clock "<ms>.<counter>.<machine>"; rebuilt = made from
// older records ("Rebuild from records, marked")
export type Order = { id: string; at: string; hlc?: string; rebuilt?: boolean; level: "room" | "field"; who: string; what: string; why: string; planId: string; stepId: string; sessionId: string; runId: string; machine: string };

/** The sort key of an order: its hlc; an older line with none sorts by its wall time, the same way the bridge does. */
export const stampOf = (o: Pick<Order, "hlc" | "at" | "machine">) =>
  o.hlc || `${String(Math.max(0, Date.parse(o.at) || 0)).padStart(13, "0")}.0000.${o.machine ?? ""}`;
/** Newest first by the clock, not by each box's wall time: close events from two boxes keep their cause order. */
export const byClock = <T extends Pick<Order, "hlc" | "at" | "machine">>(rows: T[] | null): T[] | null =>
  rows && [...rows].sort((a, b) => stampOf(b).localeCompare(stampOf(a)));

export const NO_PLAN = ""; // the room of the sessions that work outside any plan
export type Worker = {
  key: string; runId: string; sessionId: string; s: string; machine: string; cwd: string; planId: string; step: string;
  st: "working" | "needs"; head: string; next: string; headAt: string; line: string; kind: string; since: number;
  n: number; files: number; last: TrackLine[]; asks: number;
};
export type Room = { planId: string; title: string; phase: string; lead: boolean; workers: Worker[]; asks: InboxItem[]; review: InboxItem[] };
export type Field = { rooms: Room[]; quiet: number; asks: InboxItem[]; review: InboxItem[]; workers: number };

const WORK = new Set(["start", "message", "check", "step_check", "evidence", "continue", "auto_continue", "plan"]);
const short = (id: string | undefined) => (id ?? "").slice(0, 6);
const sec = (v: unknown) => (typeof v === "string" && v ? Date.parse(v) / 1000 : NaN);

/** The field now. A room exists while a session works on its plan, or one of its questions waits for the owner; a plan
 *  with neither has no room (the owner's earlier rule: "which active will show up on the screen"). */
export function fieldOf(plans: Plan[], runs: Run[], inbox: InboxItem[], tracks: Track[], leads: Record<string, boolean>, nowSec: number): Field {
  const byPlan = new Map(plans.map((p) => [p.id, p]));
  const track = new Map(tracks.map((t) => [t.id, t]));
  const rooms = new Map<string, Room>();
  const room = (pid: string) => {
    const id = byPlan.has(pid) ? pid : NO_PLAN, p = byPlan.get(id);
    let r = rooms.get(id);
    if (!r) rooms.set(id, (r = { planId: id, title: p ? p.title : "No plan", phase: p?.phase ?? "", lead: !!leads[id], workers: [], asks: [], review: [] }));
    return r;
  };
  const bySession = new Map<string, Worker>();
  for (const c of [...runs].sort((a, b) => sec(a.startedAt) - sec(b.startedAt))) {
    const a = sec(c.startedAt);
    if (!c.sessionId || !WORK.has(c.action) || !(c.status === "running" || c.status === "stopping") || !Number.isFinite(a) || nowSec - a > STALE_HOURS * 3600) continue;
    const t = track.get(c.id), r = room(c.planId ?? "");
    const w: Worker = {
      key: c.sessionId, runId: c.id, sessionId: c.sessionId, s: short(c.sessionId), machine: c.machine, cwd: c.cwd ?? c.folder ?? "", planId: r.planId,
      step: c.stepId || c.answerStep || "", st: "working", head: c.headline?.now ?? "", next: c.headline?.next ?? "", headAt: c.headline?.at ?? "",
      line: t?.text || c.headline?.now || "Works", kind: t?.kind ?? "other", since: a, n: t?.n ?? 0, files: t?.files ?? 0, last: t?.last ?? [], asks: 0,
    };
    const old = bySession.get(c.sessionId); // one avatar per session: its newest run
    if (old) { const from = rooms.get(old.planId)!; from.workers = from.workers.filter((x) => x !== old); }
    bySession.set(c.sessionId, w);
    r.workers.push(w);
  }
  const asks: InboxItem[] = [], review: InboxItem[] = [];
  for (const x of inbox) {
    if (x.status !== "open" || (x as { withdrawn?: unknown }).withdrawn) continue;
    if (x.kind === "result") { review.push(x); if (x.planId && rooms.has(x.planId)) rooms.get(x.planId)!.review.push(x); continue; }
    if (x.kind !== "question") continue;
    asks.push(x);
    if (!x.planId && !bySession.has(x.sessionId)) continue; // a question outside any plan, from a session not at work: Your turn only
    const r = room(x.planId ?? "");
    r.asks.push(x);
    let w = bySession.get(x.sessionId);
    if (!w) {
      w = { key: x.sessionId, runId: "", sessionId: x.sessionId, s: short(x.sessionId), machine: x.machine, cwd: x.cwd, planId: r.planId, step: x.stepId ?? "",
        st: "needs", head: "", next: "", headAt: "", line: x.title, kind: "ask", since: sec(x.createdAt), n: 0, files: 0, last: [], asks: 0 };
      bySession.set(x.sessionId, w);
      r.workers.push(w);
    }
    w.st = "needs"; w.asks++; w.line = x.title; w.kind = "ask";
  }
  const out = [...rooms.values()].filter((r) => r.workers.length > 0)
    .sort((a, b) => Number(a.planId === NO_PLAN) - Number(b.planId === NO_PLAN) || a.title.localeCompare(b.title) || a.planId.localeCompare(b.planId));
  for (const r of out) r.workers.sort((a, b) => a.since - b.since || a.key.localeCompare(b.key));
  const open = plans.filter((p) => p.status === "open").length;
  return { rooms: out, quiet: Math.max(0, open - out.filter((r) => r.planId !== NO_PLAN).length), asks, review, workers: out.reduce((n, r) => n + r.workers.length, 0) };
}

// The rooms' places. A room is as wide as its workers need, up to PER desks a row, then a new row; rooms fill the
// field left to right and wrap (the owner: "the small room expand when more agent work in it").
export const CELLW = 76, CELLH = 66, PAD = 8, WALL = 50, PER = 3, ROOM_HEAD = 32, GAP = 8;
// head and cellH grow past ROOM_HEAD and CELLH when a room's name or a worker's label needs more lines (P4, the owner,
// 2026-12-12: "Layout makes room (code)"): the room makes room for its text, so no text is cut or drawn over other text.
export type Rect = { x: number; y: number; w: number; h: number; cols: number; rows: number; head: number; cellH: number };
export const roomSize = (workers: number, head = ROOM_HEAD, cellH = CELLH) => {
  const n = Math.max(1, workers), cols = Math.min(n, PER), rows = Math.ceil(n / PER);
  return { w: cols * CELLW + 8, h: head + rows * cellH, cols, rows, head, cellH };
};
/** fit: where the rooms start (top) and each room's head and desk-row height, from its measured labels. */
export type Fit = { top?: number; heads?: number[]; cellHs?: number[] };
/** counts: workers per room, in order; widths: each room's width now (it eases to its size), else its size. */
export function layoutRooms(counts: number[], fieldCols: number, widths?: number[], fit: Fit = {}): { W: number; H: number; rects: Rect[] } {
  const W = PAD * 2 + fieldCols * CELLW, rects: Rect[] = [], top = fit.top ?? WALL + 12;
  let x = PAD, y = top, line = 0;
  counts.forEach((n, i) => {
    const s = roomSize(n, fit.heads?.[i], fit.cellHs?.[i]), w = widths?.[i] ?? s.w;
    if (x + w > W - PAD + 0.5 && x > PAD) { x = PAD; y += line + GAP + 2; line = 0; }
    rects.push({ x, y, w, h: s.h, cols: s.cols, rows: s.rows, head: s.head, cellH: s.cellH });
    x += w + GAP; line = Math.max(line, s.h);
  });
  return { W, H: Math.max(top + 78, y + line + GAP), rects };
}
/** Where desk j of a room stands (its top left), and the middle its worker sits at. */
export const deskAt = (r: Rect, j: number) => {
  const left = r.x + 4 + (j % PER) * CELLW, cx = left + CELLW / 2 + 6, y = r.y + r.head + 12 + Math.floor(j / PER) * r.cellH;
  return { x: cx - 20, y, cx };
};

// Plain words for a guest: what a kind of action is, with no name of a file, a step or a tool.
export const PLAIN: Record<string, string> = {
  read: "studies the existing work", write: "writes a new part", run: "works with its tools", search: "looks for the right place",
  ask: "asks the owner to decide", result: "hands in finished work for approval", head: "reports its progress", step: "reports a finished step",
  kb: "checks past decisions, so nothing is done twice", helper: "calls in a helper", other: "uses a tool",
  in: "comes in and takes a desk", out: "finishes and leaves", check: "checks another worker's work", approved: "gets its work approved by the owner",
  back: "gets its work sent back by the owner", answered: "gets the owner's answer", done: "finishes a step", failed: "hits a failed step and tries again",
  test: "runs the tests on the change", fix: "fixes what the tests found",
};

// The guest's copy (Guest.tsx): one replay, made only when the owner presses Publish. It holds no id, no file or step
// name, no cost, no question or result text; a room's name is the plan's title only when the owner ticks it.
// say: the scripted ticket team's own words for an event, in place of PLAIN; roles: a room's worker headlines
export type GuestEvent = { t: number; room: number; worker: number; kind: string; say?: string };
export type GuestCopy = {
  v: 1; publishedAt: string; from: string; to: string; names: boolean; kind?: "replay" | "ticket";
  rooms: { name: string; workers: number; roles?: string[] }[]; events: GuestEvent[]; length: number;
  numbers: { plans: number; results: number; approved: number };
};
export const GUEST_MAX_EVENTS = 400;
const GAP_MIN = 2.5, GAP_MAX = 6; // play seconds between two events

/** The replay of the time lo..hi over every plan given, for a guest. names: rooms carry the plans' titles. */
export function guestCopy(plans: OfficePlan[], lo: number, hi: number, names: boolean, numbers: GuestCopy["numbers"], publishedAt: string): GuestCopy {
  type Raw = { at: number; room: number; who: string; kind: string };
  const raw: Raw[] = [], rooms: { name: string; ids: string[] }[] = [];
  for (const p of plans) {
    const mine: Raw[] = [], k = rooms.length;
    const add = (at: number | null, who: string, kind: string) => { if (at !== null && at >= lo && at <= hi) mine.push({ at, room: k, who, kind }); };
    for (const c of p.cmds) {
      if (c.b !== null && c.b - c.a < 30) continue;
      if (c.a <= hi && (c.b ?? hi) >= lo) add(Math.max(c.a, lo), c.s, c.role === "check" ? "check" : "in");
      if (c.b !== null) add(c.b, c.s, "out");
    }
    for (const x of p.asks) {
      add(x.a, x.s, x.kind === "result" ? "result" : "ask");
      if (x.b !== null) add(x.b, x.s, x.kind === "result" ? (x.ok ? "approved" : "back") : "answered");
    }
    if (!mine.length) continue;
    rooms.push({ name: names ? p.title : "", ids: [] });
    raw.push(...mine);
  }
  raw.sort((a, b) => a.at - b.at || a.room - b.room);
  const cut = raw.slice(-GUEST_MAX_EVENTS), events: GuestEvent[] = []; // over the limit: the latest ones
  let t = 0, last = cut.length ? cut[0].at : lo;
  for (const e of cut) {
    t += Math.max(GAP_MIN, Math.min(GAP_MAX, (e.at - last) / 120)); last = e.at;
    const ids = rooms[e.room].ids;
    let w = ids.indexOf(e.who);
    if (w < 0) w = ids.push(e.who) - 1;
    events.push({ t: Math.round(t * 10) / 10, room: e.room, worker: w, kind: e.kind });
  }
  const iso = (s: number) => new Date(s * 1000).toISOString().slice(0, 10);
  return { v: 1, publishedAt, from: iso(lo), to: iso(hi), names, numbers,
    rooms: rooms.map((r, i) => ({ name: r.name || "Project " + String.fromCharCode(65 + (i % 26)) + (i >= 26 ? Math.floor(i / 26) : ""), workers: r.ids.length })),
    events, length: Math.round((t + 4) * 10) / 10 };
}

/** Who is in each room of a guest replay at play second pp, and what each does: from the copy alone. */
export function guestAt(copy: GuestCopy, pp: number): { rooms: { name: string; workers: { n: number; kind: string; say?: string }[] }[]; story: GuestEvent[]; waiting: number } {
  const here: Map<number, GuestEvent>[] = copy.rooms.map(() => new Map()), atWork: Set<number>[] = copy.rooms.map(() => new Set());
  let waiting = 0;
  const story: GuestEvent[] = [];
  for (const e of copy.events) {
    if (e.t > pp) break;
    story.push(e);
    const closes = e.kind === "approved" || e.kind === "back" || e.kind === "answered";
    if (e.kind === "in" || e.kind === "check") atWork[e.room].add(e.worker);
    if (e.kind === "out") atWork[e.room].delete(e.worker);
    // a worker leaves when its run ends; one that only waited for the owner leaves when the owner has answered
    if (e.kind === "out" || (closes && !atWork[e.room].has(e.worker))) here[e.room].delete(e.worker);
    else here[e.room].set(e.worker, e);
    if (e.kind === "result" || e.kind === "ask") waiting++;
    if (e.kind === "approved" || e.kind === "back" || e.kind === "answered") waiting = Math.max(0, waiting - 1);
  }
  return { rooms: copy.rooms.map((r, i) => ({ name: r.name, workers: [...here[i]].sort((a, b) => a[0] - b[0]).map(([n, e]) => ({ n, kind: e.kind, say: e.say })) })), story, waiting };
}

/** The numbers a guest sees: the results handed in and approved inside the replayed time, over the plans given. */
export function guestNumbers(plans: OfficePlan[], lo: number, hi: number): GuestCopy["numbers"] {
  let results = 0, ok = 0, rooms = 0;
  for (const p of plans) {
    let any = p.cmds.some((c) => c.a <= hi && (c.b ?? hi) >= lo);
    for (const x of p.asks) {
      if (x.kind !== "result" || x.a < lo || x.a > hi) continue;
      any = true; results++;
      if (x.ok && x.b !== null && x.b <= hi) ok++;
    }
    if (any) rooms++;
  }
  return { plans: rooms, results, approved: ok };
}

// The guest page's time: the last 1, 3 or 7 days, from the hour (so the query does not change every second)
export const GUEST_DAYS = [1, 3, 7];
export const guestSince = (days: number, nowMs = Date.now()) => new Date(Math.floor(nowMs / 3600_000) * 3600_000 - days * 86400_000).toISOString();
export const guestDays = (v: string | null) => (GUEST_DAYS.includes(Number(v)) ? Number(v) : 3);

/** The records of a time window as the plans' rooms, for the guest copy: runs and inbox items only, no step and no title. */
export function windowPlans(plans: Plan[], runs: Run[], inbox: InboxItem[], now: number): OfficePlan[] {
  const sec = (v?: string | null) => (v ? Date.parse(v) / 1000 : NaN);
  // the sessions that work outside any plan are one more room, as on the field
  const known = new Set(plans.map((p) => p.id)), of = (id?: string) => (id && known.has(id) ? id : "");
  return [...plans, { id: "", title: "Other work" } as Plan].map((p) => {
    const cmds: OCmd[] = runs.filter((c) => of(c.planId) === p.id && ["start", "message", "check", "step_check", "evidence", "continue", "auto_continue", "plan"].includes(c.action) && c.sessionId && Number.isFinite(sec(c.startedAt)) && (c.endedAt || now - sec(c.startedAt) < 6 * 3600))
      .map((c) => ({ id: c.id, s: c.sessionId!.slice(0, 6), step: c.stepId, role: ["evidence", "step_check", "check"].includes(c.action) ? "check" as const : "work" as const,
        a: sec(c.startedAt), b: c.endedAt ? sec(c.endedAt) : null, status: c.status, now: "", cost: 0 }));
    const asks: OAsk[] = inbox.filter((x) => of(x.planId) === p.id && (x.kind === "result" || x.kind === "question"))
      .map((x) => ({ id: x.id, kind: x.kind === "result" ? "result" as const : "question" as const, s: (x.sessionId ?? "").slice(0, 6), step: x.stepId || undefined,
        a: sec(x.createdAt), b: x.answer?.at ? sec(x.answer.at) : null, title: "", ok: approved(x) }));
    return { id: p.id, title: p.title, phase: "", steps: [], ev: [], cmds, asks, stale: 0 };
  });
}

/** The sample a visitor who is not signed in sees (the owner, 2026-12-08: "if not then use a stub as preview page"):
 *  invented by this code, the same every time, none of the owner's work in it. */
export function sampleCopy(): GuestCopy {
  type Raw = { at: number; room: number; worker: number; kind: string };
  const raw: Raw[] = [];
  let seed = 7;
  const rnd = () => (seed = (seed * 1103515245 + 12345) % 2147483648) / 2147483648;
  // three rooms; in each, workers come in one after another, build, are checked, hand in and are approved
  [[0, 3, 0], [1, 2, 40], [2, 4, 90]].forEach(([room, workers, start]) => {
    for (let w = 0; w < workers; w++) {
      let t = start + w * 35 + rnd() * 20;
      const add = (kind: string, gap: number) => { raw.push({ at: t, room, worker: w, kind }); t += gap * (0.7 + rnd() * 0.6); };
      for (let round = 0; round < 2; round++) {
        add(w === workers - 1 && workers > 2 ? "check" : "in", 60);
        if (rnd() < 0.5) { add("ask", 25); add("answered", 30); }
        add("result", 40);
        add(rnd() < 0.75 ? "approved" : "back", 15);
        add("out", 50);
      }
    }
  });
  raw.sort((a, b) => a.at - b.at);
  let t = 0, last = raw[0].at;
  const events = raw.map((e) => { t += Math.max(GAP_MIN, Math.min(GAP_MAX, (e.at - last) / 6)); last = e.at; return { t: Math.round(t * 10) / 10, room: e.room, worker: e.worker, kind: e.kind }; });
  return { v: 1, publishedAt: "", from: "sample", to: "sample", names: false, rooms: [{ name: "Project A", workers: 3 }, { name: "Project B", workers: 2 }, { name: "Project C", workers: 4 }],
    events, length: Math.round((t + 4) * 10) / 10, numbers: { plans: 3, results: raw.filter((e) => e.kind === "result").length, approved: raw.filter((e) => e.kind === "approved").length } };
}

/** The last sim office, for the signed-in owner only (the owner, 2026-12-10: "I want to have the last sim office as the
 *  guest preview session, it will include the no plan room"; where it comes from: "Option B, live for you only: built
 *  from the bridges like the real replay"). The newest plan titled "SIM office", over the time its runs ran, with the
 *  No plan room of that time beside it. null: no sim plan with runs in the records read. */
export function simCopy(plans: Plan[], runs: Run[], inbox: InboxItem[], now: number): GuestCopy | null {
  const at = (c: Run) => Date.parse(c.startedAt ?? (c as { createdAt?: string }).createdAt ?? "") / 1000;
  const sims = plans.filter((p) => /^SIM office/i.test(p.title ?? "") && runs.some((c) => c.planId === p.id))
    .sort((a, b) => Math.max(...runs.filter((c) => c.planId === b.id).map(at)) - Math.max(...runs.filter((c) => c.planId === a.id).map(at)));
  const sim = sims[0];
  if (!sim) return null;
  const mine = runs.filter((c) => c.planId === sim.id);
  const lo = Math.min(...mine.map(at)) - 30, hi = Math.max(...mine.map((c) => (c.endedAt ? Date.parse(c.endedAt) / 1000 : at(c)))) + 30;
  const wp = windowPlans(plans, runs, inbox, now).filter((p) => p.id === sim.id || p.id === NO_PLAN).map((p) => (p.id === NO_PLAN ? { ...p, title: "No plan" } : p));
  return guestCopy(wp, lo, hi, true, guestNumbers(wp, lo, hi), new Date(now * 1000).toISOString());
}

/** The ticket team (the owner, 2026-12-10: "another preview session with the name of the room will be change into a
 *  Jira or git ticket, the headline will become Frontend, Backend, Tester, DBA,... to stimulate a team pf agents come to
 *  implement or fix a ticket then test and give the result back for review"; data: "Option A, scripted ... invented
 *  tickets played by code, like the current sample"). Invented, the same every time; any visitor may see it. */
export function ticketCopy(): GuestCopy {
  type Line = [worker: number, kind: string, say?: string];
  const tickets: { name: string; roles: string[]; start: number; lines: Line[] }[] = [
    { name: "PAY-214 · Fix double charge on retry", roles: ["Backend", "DBA", "Frontend", "Tester"], start: 0, lines: [
      [0, "in", "picks up the ticket and reads the payment code"], [1, "in", "looks for orders that were charged twice"],
      [0, "write", "makes a retry reuse the first payment's key"], [1, "write", "adds a unique key so one order is charged once"],
      [2, "in", "reads the checkout page"], [2, "write", "greys out the Pay button while a payment runs"],
      [3, "check", "comes in to test the change"], [3, "test", "runs 14 checkout tests: 13 pass, 1 fails"],
      [0, "fix", "fixes the failing retry case"], [3, "test", "runs the 14 tests again: all pass"],
      [3, "result", "hands the ticket in for the owner's review"], [3, "approved", "gets the ticket approved: it can ship"],
      [1, "out"], [2, "out"], [0, "out"], [3, "out"]] },
    { name: "AUTH-88 · Login page times out", roles: ["Frontend", "Backend", "Tester"], start: 9, lines: [
      [0, "in", "makes the slow login happen again"], [1, "in", "traces the login call on the server"],
      [1, "write", "adds the missing index to the session lookup"], [0, "write", "shows a clear message instead of an endless spinner"],
      [2, "check", "comes in to test the change"], [2, "test", "runs the login tests: all pass"],
      [2, "result", "hands the ticket in for the owner's review"], [2, "back", "gets it sent back: the owner wants a slow network test"],
      [2, "write", "adds a test for a slow network"], [2, "test", "runs the login tests again: all pass"],
      [2, "result", "hands the ticket in again"], [2, "approved", "gets the ticket approved: it can ship"],
      [0, "out"], [1, "out"], [2, "out"]] },
    { name: "SHOP-301 · Add order history page", roles: ["DBA", "Backend", "Frontend", "Tester"], start: 18, lines: [
      [0, "in", "plans the order history query"], [1, "in", "reads the orders service"],
      [0, "write", "adds an index on orders by customer and date"], [1, "ask", "asks the owner how many orders to show per page"],
      [1, "answered", "gets the owner's answer: 20 per page"], [1, "write", "adds the order history endpoint"],
      [2, "in", "reads the account pages"], [2, "write", "builds the order history page"],
      [3, "check", "comes in to test the change"], [3, "test", "runs 9 new tests: all pass"],
      [3, "result", "hands the ticket in for the owner's review"], [3, "approved", "gets the ticket approved: it can ship"],
      [0, "out"], [1, "out"], [2, "out"], [3, "out"]] },
  ];
  const STEP = 4.5, events: GuestEvent[] = [];
  tickets.forEach((tk, room) => tk.lines.forEach(([worker, kind, say], i) => events.push({ t: tk.start + 2 + i * STEP, room, worker, kind, ...(say ? { say } : {}) })));
  events.sort((a, b) => a.t - b.t || a.room - b.room);
  const length = events[events.length - 1].t + 4;
  return { v: 1, publishedAt: "", from: "sample", to: "sample", names: true, kind: "ticket",
    rooms: tickets.map((tk) => ({ name: tk.name, workers: tk.roles.length, roles: tk.roles })), events, length,
    numbers: { plans: tickets.length, results: events.filter((e) => e.kind === "result").length, approved: events.filter((e) => e.kind === "approved").length } };
}
