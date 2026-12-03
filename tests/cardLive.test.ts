// A step card follows its step (the owner, 2026-12-01: "a plan got 2 same steps, 1 done and 1 not").
import { describe, expect, it } from "vitest";
import { liveResult, onceEach, runningNow } from "../web/src/cardLive";
import type { PlanStep, Run } from "../web/src/data";

const step = (state: PlanStep["state"], versions: PlanStep["versions"]): PlanStep =>
  ({ id: "p_s7", planId: "p", stepId: "s7", state, updatedAt: "", versions });
const v = (at: string, reply: string, report?: PlanStep["versions"][number]["report"]) => ({ n: 1, state: "done", reply, at, planVersion: 3, report });

describe("liveResult", () => {
  // the owner's pick, 2026-12-03: "One place, from the report"
  it("a done step shows its newest report, not the card", () => {
    const sv = step("done", [v("2026-12-01T20:00:00Z", "- vLLM 11/12, 29.65 tok/s", { built: ["vLLM runner on branch vllm-runner"], not_done: [{ item: "merge", fix: "ask" }] })]);
    const r = liveResult({ done: "vLLM compare: not started", missed: "" }, sv);
    expect(r).toEqual({ done: "vLLM runner on branch vllm-runner", missed: "merge", from: "step" });
  });
  it("a card written after the report never wins (0637ccc0 s7 said Not started)", () => {
    const sv = step("done", [v("2026-11-30T10:00:00Z", "built it")]);
    expect(liveResult({ done: "Not started", missed: "All of it" }, sv)).toEqual({ done: "built it", missed: "nothing", from: "step" });
  });
  it("a running step shows its last round's report; a progress note is not a report", () => {
    const sv = step("now", [v("2026-12-01T00:00:00Z", "", { built: ["round 1 built"] }), { ...v("2026-12-02T00:00:00Z", "started"), state: "now" }]);
    expect(liveResult({ done: "half" }, sv).done).toBe("round 1 built");
    const only = step("now", [{ ...v("2026-12-02T00:00:00Z", "started"), state: "now" }]);
    expect(liveResult({ done: "half", missed: "tests" }, only)).toEqual({ done: "no report yet", missed: "tests", from: "card" });
  });
  it("no record: nothing yet; the card's Missed says what is still to do", () => {
    expect(liveResult(undefined, undefined)).toEqual({ done: "nothing yet", missed: "nothing", from: "card" });
    expect(liveResult({ done: "Draft path", missed: "Step not run" }, undefined)).toEqual({ done: "nothing yet", missed: "Step not run", from: "card" });
  });
  it("the receipt line is skipped; a reply without report fields gives its first line", () => {
    const sv = step("done", [v("2026-12-02T00:00:00Z", "\n- Agent tools moved to the bridge\n- more"), v("2026-12-02T01:00:00Z", "- Receipt: pictures passed")]);
    expect(liveResult({ done: "Agent tools: not started" }, sv).done).toMatch(/Agent tools moved to the bridge/);
  });
});

describe("onceEach", () => {
  it("shows a step id once", () => {
    expect(onceEach([{ id: "s1", t: 1 }, { id: "s2", t: 2 }, { id: "s1", t: 3 }])).toEqual([{ id: "s1", t: 1 }, { id: "s2", t: 2 }]);
  });
});

describe("runningNow", () => {
  const run = (id: string, status: Run["status"], extra: Partial<Run> = {}): Run =>
    ({ id, status, machine: "Republic-Gamer", action: "message", createdAt: "2026-12-03T01:00:00Z", planId: "p", ...extra }) as Run;
  it("lists live runs of this plan with step, box and session, oldest first", () => {
    const rows = runningNow([
      run("r1", "running", { stepId: "s2", sessionId: "abcdef1234", startedAt: "2026-12-03T02:00:00Z" }),
      run("r2", "done", { stepId: "s1" }),
      run("r3", "waiting", { stepId: "s3", machine: "linux" }),
      run("r4", "running", { planId: "other" }),
    ], "p");
    expect(rows.map((r) => [r.runId, r.stepId, r.box, r.session])).toEqual([["r3", "s3", "linux", ""], ["r1", "s2", "Republic-Gamer", "abcdef12"]]);
  });
});
