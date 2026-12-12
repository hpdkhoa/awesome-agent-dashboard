// The Office field (the owner, 2026-12-08, review 9474945f): "each plan is a small room inside the big field, and the
// small room expand when more agent work in it, the orchestrator will have sub level inside each room"; guests: "another
// sub url which no need to login ... So guest is a view only with the replay".
import { describe, expect, it } from "vitest";
import { CELLW, PAD, PER, deskAt, fieldOf, guestAt, guestCopy, guestNumbers, layoutRooms, roomSize, type Track } from "../web/src/field";
import type { InboxItem, Plan, Run } from "../web/src/data";
import type { OfficePlan } from "../web/src/office";

const NOW = Date.parse("2026-12-08T10:00:00Z") / 1000;
const iso = (sec: number) => new Date((NOW + sec) * 1000).toISOString();
const plans = [{ id: "pA", title: "Alpha", status: "open", phase: "build" }, { id: "pB", title: "Beta", status: "open" }, { id: "pC", title: "Gamma", status: "open" }, { id: "pD", title: "Old", status: "closed" }] as Plan[];
const run = (id: string, sessionId: string, planId: string | undefined, a: number, more: Partial<Run> = {}) =>
  ({ id, sessionId, planId, machine: "PC", cwd: "K:/w", action: "message", status: "running", startedAt: iso(a), ...more }) as Run;
const track = (id: string, text: string, kind = "read"): Track => ({ id, planId: "", stepId: "", sessionId: "", machine: "PC", n: 3, files: 2, text, kind, at: iso(-5), last: [{ text, kind, at: iso(-5) }] });

describe("field: the records to the rooms", () => {
  const runs = [
    run("r1", "sess-aaaa", "pA", -600, { stepId: "s1", headline: { now: "Builds s1", next: "Tests", at: iso(-500) } }),
    run("r2", "sess-bbbb", "pA", -300, { stepId: "s2" }),
    run("r3", "sess-cccc", "pB", -100),
    run("r4", "sess-dddd", undefined, -50), // works outside any plan
    run("r5", "sess-eeee", "pA", -40, { status: "done" }), // ended: not in the room
    run("r6", "sess-ffff", "pA", -30 * 3600), // marked running for 30 hours: stale
    run("r7", "sess-aaaa", "pA", -20, { action: "coordinator" }), // a lead's own run: no avatar
    run("r8", "sess-gggg", "pB", -10, { action: "ask_run" }), // an Ask fork: no avatar
  ];
  const inbox = [
    { id: "q1", kind: "question", status: "open", sessionId: "sess-hhhh", planId: "pC", title: "Which way?", createdAt: iso(-900), machine: "PC", cwd: "K:/w" },
    { id: "q2", kind: "question", status: "open", sessionId: "sess-aaaa", planId: "pA", title: "Keep it?", createdAt: iso(-60), machine: "PC", cwd: "K:/w" },
    { id: "x1", kind: "result", status: "open", sessionId: "sess-bbbb", planId: "pA", stepId: "s2", title: "s2 built", createdAt: iso(-30) },
    { id: "x2", kind: "result", status: "closed", sessionId: "sess-bbbb", planId: "pA", title: "old", createdAt: iso(-3000) },
  ] as unknown as InboxItem[];
  const F = fieldOf(plans, runs, inbox, [track("r1", "Reads office.ts")], { pA: true }, NOW);

  it("a room per plan with work, and one for the sessions outside any plan, last", () => {
    expect(F.rooms.map((r) => [r.title, r.workers.length])).toEqual([["Alpha", 2], ["Beta", 1], ["Gamma", 1], ["No plan", 1]]);
    expect(F.workers).toBe(5);
  });
  it("a plan with nobody has no room, and the open ones are counted", () => {
    expect(F.rooms.some((r) => r.title === "Old")).toBe(false);
    expect(F.quiet).toBe(0);
    expect(fieldOf(plans, [], [], [], {}, NOW)).toMatchObject({ rooms: [], quiet: 3, workers: 0 });
  });
  it("ended, stale, lead and ask runs put nobody in a room", () => {
    expect(F.rooms[0].workers.map((w) => w.s)).toEqual(["sess-a", "sess-b"]);
    expect(F.rooms[1].workers.map((w) => w.s)).toEqual(["sess-c"]);
  });
  it("the fast track line is the run's track, else its headline, else Works", () => {
    const [a, b] = F.rooms[0].workers;
    expect([a.head, a.next, a.n, a.files]).toEqual(["Builds s1", "Tests", 3, 2]);
    expect(b.line).toBe("Works");
    expect(fieldOf(plans, runs, [], [track("r1", "Reads office.ts")], {}, NOW).rooms[0].workers[0].line).toBe("Reads office.ts");
  });
  it("a session whose question waits is in its room and asks, working or not", () => {
    expect(F.rooms[0].workers[0]).toMatchObject({ st: "needs", line: "Keep it?", asks: 1 });
    expect(F.rooms[2].workers[0]).toMatchObject({ st: "needs", runId: "", line: "Which way?" });
    expect(F.asks.map((x) => x.id)).toEqual(["q1", "q2"]);
    expect(F.review.map((x) => x.id)).toEqual(["x1"]);
  });
  it("the room lead switch is the plan's own", () => {
    expect(F.rooms.map((r) => r.lead)).toEqual([true, false, false, false]);
  });
});

describe("field: a room grows with its workers", () => {
  it("one desk per worker up to three a row, then a new row", () => {
    expect([1, 2, 3, 4, 7].map((n) => { const s = roomSize(n); return [s.cols, s.rows]; })).toEqual([[1, 1], [2, 1], [3, 1], [3, 2], [3, 3]]);
    expect(roomSize(3).w).toBeGreaterThan(roomSize(2).w);
    expect(roomSize(2).w).toBeGreaterThan(roomSize(1).w);
    expect(roomSize(4).h).toBeGreaterThan(roomSize(3).h);
    expect(roomSize(0)).toEqual(roomSize(1));
  });
  it("P4: a room grows its head and desk rows to fit its labels, and rooms still never overlap", () => {
    // the owner, 2026-12-12: "Layout makes room (code)"
    const plain = layoutRooms([1, 2, 4], 3), fit = layoutRooms([1, 2, 4], 3, undefined, { top: 90, heads: [60, 32, 32], cellHs: [100, 66, 80] });
    expect(fit.rects[0].y).toBe(90);
    expect(fit.rects[0].h).toBe(60 + 100);
    expect(fit.rects[2].h).toBe(32 + 2 * 80);
    expect(fit.H).toBeGreaterThan(plain.H);
    const d0 = deskAt(fit.rects[0], 0), d4 = deskAt(fit.rects[2], 3);
    expect(d0.y).toBe(90 + 60 + 12);
    expect(d4.y).toBe(fit.rects[2].y + 32 + 12 + 80);
    fit.rects.forEach((r, i) => { for (const o of fit.rects.slice(i + 1)) expect(r.x + r.w <= o.x || o.x + o.w <= r.x || r.y + r.h <= o.y || o.y + o.h <= r.y).toBe(true); });
    expect(deskAt(plain.rects[0], 0).y).toBe(plain.rects[0].y + 44); // with no fit the desks stand where they always stood
  });
  it("rooms never overlap and never leave the field, at 6 and at 3 cells wide", () => {
    for (const cols of [6, 3]) for (const counts of [[1, 1, 1, 1], [3, 1, 5, 1], [9, 2, 2, 4, 1, 1, 3], [1]]) {
      const { W, H, rects } = layoutRooms(counts, cols);
      expect(W).toBe(PAD * 2 + cols * CELLW);
      rects.forEach((r, i) => {
        expect(r.x).toBeGreaterThanOrEqual(PAD);
        expect(r.x + r.w).toBeLessThanOrEqual(W - PAD + 8.5); // a room of PER desks is 8 wider than PER cells; it starts its own line
        expect(r.y + r.h).toBeLessThanOrEqual(H);
        expect(r.cols).toBeLessThanOrEqual(PER);
        for (const o of rects.slice(i + 1)) expect(r.x + r.w <= o.x || o.x + o.w <= r.x || r.y + r.h <= o.y || o.y + o.h <= r.y).toBe(true);
      });
    }
  });
});

describe("field: the guest's copy", () => {
  const T0 = NOW - 10000;
  const cmd = (s: string, a: number, b: number | null, role: "work" | "check" = "work") => ({ id: s + a, s, step: "s1", role, a: T0 + a, b: b === null ? null : T0 + b, status: "done", now: "SECRET headline", cost: 9.99 });
  const ask = (s: string, kind: "result" | "question", a: number, b: number | null, ok = false) => ({ id: "i" + a, kind, s, step: "s-secret", a: T0 + a, b: b === null ? null : T0 + b, title: "SECRET title", ok });
  const pl = (id: string, title: string, cmds: ReturnType<typeof cmd>[], asks: ReturnType<typeof ask>[]): OfficePlan => ({ id, title, phase: "", steps: [], ev: [], cmds, asks, stale: 0 });
  const A = pl("plan-id-A", "Secret plan Alpha", [cmd("aaaaaa", 0, 600), cmd("bbbbbb", 100, 500, "check"), cmd("cccccc", 200, 210)], [ask("aaaaaa", "result", 600, 900, true), ask("aaaaaa", "question", 300, 350)]);
  const B = pl("plan-id-B", "Secret plan Beta", [cmd("dddddd", 50, 700)], [ask("dddddd", "result", 700, 800, false)]);
  const C = pl("plan-id-C", "Quiet", [], []);
  const copy = guestCopy([A, B, C], T0 - 10, T0 + 2000, false, guestNumbers([A, B, C], T0 - 10, T0 + 2000), "2026-12-08T10:00:00.000Z");

  it("holds no id, no title, no step, no headline and no cost when names are off", () => {
    const text = JSON.stringify(copy);
    for (const secret of ["SECRET", "Secret", "plan-id", "aaaaaa", "dddddd", "s-secret", "9.99", "s1"]) expect(text).not.toContain(secret);
    expect(copy.rooms).toEqual([{ name: "Project A", workers: 2 }, { name: "Project B", workers: 1 }]);
  });
  it("names are the plans' titles only when the owner ticks it; a plan with nothing in the time has no room", () => {
    const named = guestCopy([A, B, C], T0 - 10, T0 + 2000, true, copy.numbers, "x");
    expect(named.rooms.map((r) => r.name)).toEqual(["Secret plan Alpha", "Secret plan Beta"]);
  });
  it("counts the results handed in and approved inside the time", () => {
    expect(copy.numbers).toEqual({ plans: 2, results: 2, approved: 1 });
  });
  it("events are in time order, 2.5 to 6 play seconds apart, and a run under 30 s is left out", () => {
    const ts = copy.events.map((e) => e.t);
    for (let i = 1; i < ts.length; i++) { expect(ts[i] - ts[i - 1]).toBeGreaterThanOrEqual(2.5 - 0.11); expect(ts[i] - ts[i - 1]).toBeLessThanOrEqual(6 + 0.11); }
    expect(copy.events.filter((e) => e.kind === "in" || e.kind === "check").length).toBe(3);
    expect(copy.length).toBeGreaterThan(ts[ts.length - 1]);
  });
  it("a guest sees who is in each room at a moment, what waits, and nobody after the end", () => {
    const start = guestAt(copy, 0), mid = guestAt(copy, copy.events[3].t), end = guestAt(copy, copy.length);
    expect(start.rooms.every((r) => r.workers.length === 0)).toBe(true);
    expect(mid.rooms.reduce((n, r) => n + r.workers.length, 0)).toBeGreaterThanOrEqual(2);
    expect(end.story.length).toBe(copy.events.length);
    expect(end.waiting).toBe(0);
    expect(end.rooms[0].workers.every((w) => w.kind !== "in")).toBe(true);
  });
});

// The owner, 2026-12-08 (question 4ed4e8a1): "guest page check for credential, if logged in then go for real guest page,
// if not then use a stub as preview page"; plan names "Hidden by default".
import { GUEST_DAYS, guestDays, guestSince, sampleCopy, windowPlans } from "../web/src/field";
describe("field: the guest page without a store", () => {
  it("the sample is invented, the same every time, and plays with workers in every room", () => {
    const a = sampleCopy(), b = sampleCopy();
    expect(a).toEqual(b);
    expect(a.from).toBe("sample");
    expect(a.rooms.map((r) => r.name)).toEqual(["Project A", "Project B", "Project C"]);
    const most = a.rooms.map(() => 0);
    let top = 0;
    for (let pp = 0; pp <= a.length; pp += 1) { const S = guestAt(a, pp); S.rooms.forEach((r, i) => (most[i] = Math.max(most[i], r.workers.length))); top = Math.max(top, S.rooms.reduce((n, r) => n + r.workers.length, 0)); }
    expect(most.every((n) => n >= 2)).toBe(true);
    expect(top).toBeGreaterThanOrEqual(4);
    expect(guestAt(a, a.length).rooms.every((r) => r.workers.length === 0)).toBe(true);
    expect(a.numbers.approved).toBeLessThanOrEqual(a.numbers.results);
  });
  it("the time is 1, 3 or 7 days, 3 when the link says anything else, and starts on the hour", () => {
    expect([null, "1", "3", "7", "30", "x"].map(guestDays)).toEqual([3, 1, 3, 7, 3, 3]);
    expect(GUEST_DAYS).toEqual([1, 3, 7]);
    expect(guestSince(1, Date.parse("2026-12-08T10:41:07Z"))).toBe("2026-12-07T10:00:00.000Z");
  });
  it("the window's rooms are the plans plus one for work outside any plan; lead and ask runs are left out", () => {
    const runs = [run("r1", "sess-aaaa", "pA", -600, { endedAt: iso(-100), status: "done" }), run("r2", "sess-bbbb", undefined, -500, { endedAt: iso(-50), status: "done" }),
      run("r3", "sess-cccc", "gone", -400, { endedAt: iso(-40), status: "done" }), run("r4", "sess-dddd", "pA", -300, { endedAt: iso(-30), status: "done", action: "coordinator" })];
    const wp = windowPlans(plans, runs, [], NOW);
    expect(wp.map((p) => [p.title, p.cmds.length])).toEqual([["Alpha", 1], ["Beta", 0], ["Gamma", 0], ["Old", 0], ["Other work", 2]]);
    expect(JSON.stringify(wp)).not.toContain("K:/w");
  });
});

// The owner, 2026-12-10: the last sim office as a guest preview with the no plan room, "Option B, live for you only";
// a ticket team preview with rooms as tickets and Frontend, Backend, Tester, DBA headlines, "Option A, scripted".
import { simCopy, ticketCopy } from "../web/src/field";
describe("field: the guest preview sessions", () => {
  it("the ticket team is invented, the same every time, each room a ticket with its roles, and empty at the end", () => {
    const a = ticketCopy();
    expect(a).toEqual(ticketCopy());
    expect(a.kind).toBe("ticket");
    expect(a.rooms.map((r) => r.name.split(" ")[0])).toEqual(["PAY-214", "AUTH-88", "SHOP-301"]);
    for (const r of a.rooms) expect(r.roles!.length).toBe(r.workers);
    expect(new Set(a.rooms.flatMap((r) => r.roles))).toEqual(new Set(["Frontend", "Backend", "DBA", "Tester"]));
    for (let i = 1; i < a.events.length; i++) expect(a.events[i].t).toBeGreaterThanOrEqual(a.events[i - 1].t);
    // every worker uses its own role index; every ticket ends with a hand-in approved and nobody left
    a.events.forEach((e) => expect(e.worker).toBeLessThan(a.rooms[e.room].workers));
    a.rooms.forEach((_, i) => expect(a.events.filter((e) => e.room === i && e.kind === "approved").length).toBe(1));
    const end = guestAt(a, a.length);
    expect(end.rooms.every((r) => r.workers.length === 0)).toBe(true);
    expect(end.waiting).toBe(0);
    expect(a.numbers).toEqual({ plans: 3, results: 4, approved: 3 });
    // a worker on the floor carries its scripted words
    const mid = guestAt(a, a.events[5].t);
    expect(mid.rooms.flatMap((r) => r.workers).some((w) => !!w.say)).toBe(true);
  });
  it("the last sim office is the newest SIM office plan over its runs' time, with the No plan room beside it", () => {
    const ps = [...plans, { id: "simOld", title: "SIM office: round 1" }, { id: "simNew", title: "SIM office round 3" }] as typeof plans;
    const runs = [run("o1", "sess-old1", "simOld", -5000, { endedAt: iso(-4800), status: "done" }),
      run("s1", "aaa111", "simNew", -900, { endedAt: iso(-800), status: "done" }), run("s2", "bbb222", "simNew", -890, { endedAt: iso(-780), status: "done" }),
      run("n1", "sess-free", undefined, -950, { endedAt: iso(-760), status: "done" }), run("a1", "sess-alpha", "pA", -850, { endedAt: iso(-750), status: "done" })];
    const c = simCopy(ps, runs, [], NOW)!;
    expect(c.rooms.map((r) => [r.name, r.workers])).toEqual([["SIM office round 3", 2], ["No plan", 1]]);
    expect(guestAt(c, c.length).rooms.every((r) => r.workers.length === 0)).toBe(true);
    expect(simCopy(plans, runs.filter((r) => r.planId !== "simNew" && r.planId !== "simOld"), [], NOW)).toBeNull();
  });
});
