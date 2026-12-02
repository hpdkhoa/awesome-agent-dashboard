// A step card follows its step (the owner, 2026-12-01: "a plan got 2 same steps, 1 done and 1 not").
import { describe, expect, it } from "vitest";
import { liveResult, onceEach, runningNow } from "../web/src/cardLive";
import type { PlanStep, Run } from "../web/src/data";

const step = (state: PlanStep["state"], versions: PlanStep["versions"]): PlanStep =>
  ({ id: "p_s7", planId: "p", stepId: "s7", state, updatedAt: "", versions });
const v = (at: string, reply: string, report?: PlanStep["versions"][number]["report"]) => ({ n: 1, state: "done", reply, at, planVersion: 3, report });

describe("liveResult", () => {
  it("a step done after its card shows the step report, not the old card", () => {
    const sv = step("done", [v("2026-12-01T20:00:00Z", "- vLLM 11/12, 29.65 tok/s", { built: ["vLLM runner on branch vllm-runner"], not_done: [{ item: "merge", fix: "ask" }] })]);
    const r = liveResult({ done: "vLLM compare: not started", missed: "" }, sv, "2026-11-30T10:00:00Z");
    expect(r).toEqual({ done: "vLLM runner on branch vllm-runner", missed: "merge", from: "step" });
  });
  it("a card written after the step's last report keeps its words", () => {
    const sv = step("done", [v("2026-11-30T10:00:00Z", "built it")]);
    expect(liveResult({ done: "Runner built", missed: "nothing" }, sv, "2026-12-01T00:00:00Z")).toEqual({ done: "Runner built", missed: "nothing", from: "card" });
  });
  it("a running step keeps the card; a step with no record says nothing yet", () => {
    const sv = step("now", [v("2026-12-02T00:00:00Z", "started")]);
    expect(liveResult({ done: "half" }, sv, "2026-12-01T00:00:00Z").from).toBe("card");
    expect(liveResult(undefined, undefined, "2026-12-01T00:00:00Z")).toEqual({ done: "nothing yet", missed: "nothing", from: "card" });
  });
  it("a done step with no report fields takes the reply's first line", () => {
    const sv = step("done", [v("2026-12-02T00:00:00Z", "\n- Agent tools moved to the bridge\n- more")]);
    expect(liveResult({ done: "Agent tools: not started" }, sv, "2026-12-01T00:00:00Z").done).toMatch(/Agent tools moved to the bridge/);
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
