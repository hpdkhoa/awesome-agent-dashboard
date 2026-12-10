// Office tab (the owner, 2026-12-07, review 9474945f): "I want the room to have flexible number of agent avatars so
// which active will show up on the screen"; "just do the preview with task that is long steps or has parallel steps
// working"; "the speed when move to table is not fast enough ... nothing I can see clearly".
import { describe, expect, it } from "vitest";
import { MAX_GAP, MIN_GAP, WALK, buildPlan, scenesOf, shortestSit, stateAt, timeAt, timeline } from "../web/src/office";
import type { InboxItem, Plan, PlanStep, PlanVersion, Run } from "../web/src/data";

const T0 = Date.parse("2026-12-01T10:00:00Z") / 1000;
const iso = (sec: number) => new Date((T0 + sec) * 1000).toISOString();
const plan = { id: "p1", title: "Plan one", current: 2, phase: "build" } as Plan;
const versions = [
  { planId: "p1", n: 1, parts: { steps: [{ id: "s1", title: "old" }] } },
  { planId: "p1", n: 2, parts: { steps: [{ id: "s1", title: "First" }, { id: "s2", title: "Second" }] } },
] as unknown as PlanVersion[];
const run = (id: string, sessionId: string, a: number, b: number | null, more: Partial<Run> = {}) =>
  ({ id, planId: "p1", sessionId, startedAt: iso(a), endedAt: b === null ? undefined : iso(b), status: b === null ? "running" : "done", action: "message", costUsd: 1, ...more }) as Run;
const steps = [
  { planId: "p1", stepId: "s1", versions: [{ state: "now", at: iso(10) }, { state: "failed", at: iso(300) }, { state: "done", at: iso(900) }] },
  { planId: "p1", stepId: "s9", versions: [{ state: "done", at: iso(50) }] },
] as unknown as PlanStep[];
const runs = [
  run("a", "aaaaaa11", 0, 600, { stepId: "s1", headline: { now: "Builds the first step", at: iso(1) } }),
  run("b", "bbbbbb22", 100, 500, { stepId: "s2", action: "check" }),
  run("c", "cccccc33", 200, 210, { stepId: "s2" }), // 10 s: no avatar
  run("d", "dddddd44", 5000, 5100), // alone and short: no scene
  run("e", "eeeeee55", 9000, 9000 + 1500), // alone and long: a scene
  run("f", "ffffff66", -30 * 3600, null), // marked running for 30 hours: stale
  run("g", "gggggg77", 20000, null), // running now
  run("x", "zzzzzz99", 0, 600, { planId: "other" }),
];
const inbox = [
  { id: "q1", planId: "p1", kind: "question", sessionId: "aaaaaa11", stepId: "s1", title: "Which way?", createdAt: iso(600), answer: { at: iso(700) }, status: "delivered" },
  { id: "r1", planId: "p1", kind: "result", sessionId: "aaaaaa11", stepId: "s1", title: "First built", createdAt: iso(650), answer: null, status: "open" },
] as unknown as InboxItem[];
const p = buildPlan(plan, versions, steps, runs, inbox, T0 + 20100);

describe("office: the plan's records to the room", () => {
  it("steps come from the plan's current version; a step only an older version had is still listed", () => {
    expect(p.steps.map((s) => s.id)).toEqual(["s1", "s2", "s9"]);
    expect(p.steps[0].title).toBe("First");
  });
  it("only this plan's runs; a run marked running for over 6 hours is left out and counted", () => {
    expect(p.cmds.map((c) => c.id)).toEqual(["a", "b", "c", "d", "e", "g"]);
    expect(p.stale).toBe(1);
    expect(p.cmds.find((c) => c.id === "b")!.role).toBe("check");
  });
});

describe("office: scenes are only parallel or long work", () => {
  const scenes = scenesOf(p);
  it("keeps the parallel moment and the long run, drops the short lone run and the run still going", () => {
    expect(scenes.map((s) => [s.a - T0, s.b - T0, s.most])).toEqual([[0, 600, 2], [9000, 10500, 1]]);
  });
  it("a run under 30 s does not count as a parallel session", () => {
    const only = buildPlan(plan, versions, [], [run("a", "aaaaaa11", 0, 600), run("c", "cccccc33", 200, 210)], [], T0 + 9999);
    expect(scenesOf(only)).toEqual([]);
  });
});

describe("office: only an active session shows", () => {
  const names = (t: number) => stateAt(p, T0 + t).agents.map((a) => a.s + ":" + a.st);
  it("a session is in the room while its run goes, and gone when it ends", () => {
    expect(names(50)).toEqual(["aaaaaa:working"]);
    expect(names(150)).toEqual(["aaaaaa:working", "bbbbbb:working"]);
    expect(names(205)).toEqual(["aaaaaa:working", "bbbbbb:working"]); // the 10 s run has no avatar
    expect(names(550)).toEqual(["aaaaaa:working"]);
    expect(names(800)).toEqual([]);
  });
  it("a session whose question waits for the owner stays, with the question as its text", () => {
    expect(names(650)).toEqual(["aaaaaa:needs"]);
    expect(stateAt(p, T0 + 650).agents[0].text).toBe("Which way?");
  });
  it("a result waits on the shelf until the owner answers; the run's headline is the avatar's text", () => {
    expect(stateAt(p, T0 + 640).review).toHaveLength(0);
    expect(stateAt(p, T0 + 5000).review.map((x) => x.id)).toEqual(["r1"]);
    expect(stateAt(p, T0 + 50).agents[0].text).toBe("Builds the first step");
  });
  it("counts done steps, first pass and the cost of finished runs", () => {
    const s = stateAt(p, T0 + 1000);
    expect([s.done, s.firstPass, s.cost]).toEqual([2, 1, 3]); // s1 failed once before done; runs a, b, c ended
    expect(stateAt(p, T0 + 20050).agents.map((a) => a.s)).toEqual(["gggggg"]); // the run going now
  });
});

describe("office: the pace of a scene", () => {
  const sc = scenesOf(p)[0], tl = timeline(p, sc);
  it("every event stays at least 3.5 s and a quiet gap plays at most 8 s", () => {
    for (let k = 1; k < tl.pt.length; k++) {
      expect(tl.pt[k] - tl.pt[k - 1]).toBeGreaterThanOrEqual(MIN_GAP);
      expect(tl.pt[k] - tl.pt[k - 1]).toBeLessThanOrEqual(MAX_GAP);
    }
    expect(timeAt(tl, 0)).toBe(tl.lo);
    expect(timeAt(tl, tl.length)).toBe(tl.hi);
  });
  it("an avatar sits at least 2 s after its walk before it leaves", () => {
    expect(WALK).toBe(1.2);
    expect(shortestSit(p, tl)).toBeGreaterThanOrEqual(2);
  });
  it("the event list names the start and the end of each run with its real cost", () => {
    expect(tl.ev.some((e) => e.text.startsWith("s1: session aaaaaa starts work · Builds the first step"))).toBe(true);
    expect(tl.ev.some((e) => e.text === "s2: session bbbbbb ends its run (done, 7 min, $1.00)")).toBe(true);
  });
});

// XP (the owner, 2026-12-08: "Answer and Approve buttons, and XP ... I'll need this next"; preview v2's rule: "XP comes
// only from work you approved. First pass work earns more. Busy time earns nothing.")
import { XP_BUILD, XP_CHECK, XP_FIRST, approved, level, xpAt } from "../web/src/office";
describe("office: XP", () => {
  const res = (id: string, sessionId: string, stepId: string | undefined, a: number, b: number | null, more: Record<string, unknown> = {}) =>
    ({ id, planId: "p1", kind: "result", sessionId, stepId, title: id, createdAt: iso(a), answer: b === null ? null : { choice: "Approve", text: "", at: iso(b) }, status: b === null ? "open" : "closed", ...more });
  const stepsX = [
    { planId: "p1", stepId: "s1", versions: [{ state: "failed", at: iso(300) }, { state: "done", at: iso(900) }] },
    { planId: "p1", stepId: "s2", versions: [{ state: "done", at: iso(900) }] },
  ] as unknown as PlanStep[];
  const runsX = [
    run("a", "aaaaaa11", 0, 600, { stepId: "s1" }),
    run("b", "bbbbbb22", 100, 500, { stepId: "s2", action: "check" }), // a check of s2 by another session
    run("b2", "aaaaaa11", 100, 500, { stepId: "s2", action: "check" }), // a check by the builder itself: nothing
    run("b3", "cccccc33", 2100, 2200, { stepId: "s2", action: "check" }), // ended after the approval: nothing yet
    run("long", "dddddd44", 0, 90000), // 25 hours of busy time, nothing approved
  ];
  const inboxX = [
    res("r1", "aaaaaa11", "s1", 950, 1000), // approved, the step had failed: no first pass
    res("r2", "aaaaaa11", "s2", 950, 2000), // approved, first pass, checked by bbbbbb
    res("r3", "aaaaaa11", "s2", 950, 3000, { answer: { choice: "Reviewed, see note", text: "do it again", at: iso(3000) } }), // sent back
    res("r4", "eeeeee55", undefined, 950, 4000, { answer: { choice: "", text: "ok", at: iso(4000) }, verdict: "done" }), // a bare ok, no step
    res("r5", "eeeeee55", "s2", 950, 5000, { answer: { choice: "", text: "cancel", at: iso(5000) }, verdict: "failed" }),
    res("r6", "eeeeee55", "s2", 950, null), // still waits
    { id: "q", planId: "p1", kind: "question", sessionId: "dddddd44", title: "q", createdAt: iso(10), answer: { choice: "Approve", text: "", at: iso(20) }, status: "delivered" },
  ] as unknown as InboxItem[];
  const px = buildPlan(plan, versions, stepsX, runsX, inboxX, T0 + 100000);

  it("approved is the Approve button, a bare ok (verdict done) or a note that starts with approved; never a question", () => {
    expect(inboxX.map((i) => approved(i))).toEqual([true, true, false, true, false, false, false]);
    expect(approved({ kind: "result", verdict: null, answer: { choice: "Reviewed, see note", text: "Approved, and add a test", at: "" } })).toBe(true);
  });
  it("nothing approved yet: no XP, whatever the run time", () => {
    expect(xpAt(px, T0 + 999)).toEqual({});
    expect(stateAt(px, T0 + 999).teamXp).toBe(0);
  });
  it("an approved result gives its session XP_BUILD; first pass gives XP_FIRST more; a failed step has no first pass", () => {
    expect(xpAt(px, T0 + 1000).aaaaaa).toEqual({ xp: XP_BUILD, approved: 1, first: 0, checks: 0 });
    expect(xpAt(px, T0 + 2000).aaaaaa).toEqual({ xp: XP_BUILD + XP_BUILD + XP_FIRST, approved: 2, first: 1, checks: 0 });
  });
  it("a check run of the step by another session, ended before the approval, gives XP_CHECK plus first pass", () => {
    const x = xpAt(px, T0 + 100000);
    expect(x.bbbbbb).toEqual({ xp: XP_CHECK + XP_FIRST, approved: 0, first: 0, checks: 1 });
    expect(x.cccccc).toBeUndefined(); // its check ended after the only approval of s2
  });
  it("a result sent back, cancelled or still waiting gives nothing; a bare ok with no step gives the base only; busy time gives nothing", () => {
    const x = xpAt(px, T0 + 100000);
    expect(x.eeeeee).toEqual({ xp: XP_BUILD, approved: 1, first: 0, checks: 0 });
    expect(x.dddddd).toBeUndefined();
    expect(stateAt(px, T0 + 100000).teamXp).toBe(25 + 10 + 10);
  });
  it("XP never goes down as time goes on, and a level is 30 XP", () => {
    let last = 0;
    for (let t = 0; t <= 6000; t += 250) { const n = stateAt(px, T0 + t).teamXp; expect(n).toBeGreaterThanOrEqual(last); last = n; }
    expect([0, 29, 30, 65].map(level)).toEqual([1, 1, 2, 3]);
  });
});

describe("office: kept fast-track lines in the replay (the owner, 2026-12-09: \"Keep the last 8 lines\")", () => {
  const kept = run("k", "kkkkkk11", 0, 1500, { stepId: "s1", headline: { now: "Builds", at: iso(1) },
    track: { n: 20, files: 3, last: [{ text: "Edits office.ts", kind: "edit", at: iso(400) }, { text: "Reads field.ts", kind: "read", at: iso(100) }] } });
  const q = buildPlan(plan, versions, steps, [kept], [], T0 + 20100);
  it("the lines come oldest first and the avatar shows the newest line before the time", () => {
    expect(q.cmds[0].tail!.map((l) => l.text)).toEqual(["Reads field.ts", "Edits office.ts"]);
    expect(stateAt(q, T0 + 50).agents[0].text).toBe("Builds");
    expect(stateAt(q, T0 + 200).agents[0].text).toBe("Reads field.ts");
    expect(stateAt(q, T0 + 500).agents[0].text).toBe("Edits office.ts");
  });
  it("each kept line is an event on the timeline", () => {
    const tl = timeline(q, scenesOf(q)[0]);
    expect(tl.ev.filter((e) => e.cls === "track").map((e) => e.text)).toEqual(["s1: session kkkkkk: Reads field.ts", "s1: session kkkkkk: Edits office.ts"]);
  });
  it("a run with no kept lines has no tail", () => expect(p.cmds[0].tail).toBeUndefined());
});
