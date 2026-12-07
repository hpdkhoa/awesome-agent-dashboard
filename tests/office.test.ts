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
