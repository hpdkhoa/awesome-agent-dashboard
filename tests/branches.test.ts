// Branches and each branch's own files (plan 765e20f1 s4; the owner, 2026-11-30: "Latest per branch.").
import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { branch, branchName, chosen, others } from "../web/src/branches";
import { boardMaterials, branchMaterials, gathered } from "../web/src/materials";
import type { InboxItem, Material, PlanCopy, PlanResult, PlanStep, StepEvidence } from "../web/src/data";

type Case = { name: string; steps: { stepId: string; resultId?: string | null }[]; rows: PlanResult[]; listed?: string[]; chosen: string[]; others: string[];
  branch: Record<string, string[]>; names?: Record<string, string> };
const CASES = JSON.parse(readFileSync(new URL("./fixtures/branches.json", import.meta.url), "utf8")) as Case[];

describe("branches, the same as the bridge", () => {
  it.each(CASES)("$name", (c) => {
    expect([...chosen(c.steps, c.rows)].sort()).toEqual([...c.chosen].sort());
    expect(others(c.steps, c.rows, c.listed)).toEqual(c.others);
    for (const [x, want] of Object.entries(c.branch)) expect([...branch(x, c.steps, c.rows)].sort()).toEqual([...want].sort());
    for (const [x, want] of Object.entries(c.names ?? {})) expect(branchName(x, c.steps, c.rows)).toBe(want);
  });
});

const CWD = "K:\\work";
const said = (f: string, resultId?: string) => ({ n: 1, state: "done", reply: `wrote \`${f}\``, at: "1", planVersion: 1, ...(resultId ? { resultId } : {}) });
const step = (stepId: string, resultId: string | null, ...v: ReturnType<typeof said>[]) => ({ id: stepId, planId: "p", stepId, state: "done", updatedAt: "", resultId, versions: v }) as PlanStep;
const run = (id: string, stepId: string, n: number, from: string[], f: string) =>
  ({ id, planId: "p", stepId, run: n, runId: id, machine: "", sessionId: "", from, state: "done", reply: "", startedAt: `${n}${stepId}`, versions: [said(f)] }) as PlanResult;
const names = (l: { path?: string; name: string }[]) => l.map((m) => (m.path ?? m.name).replace(CWD + "\\", "")).sort();
const none = { ev: [] as StepEvidence[], asked: [] as InboxItem[] };

describe("latest per branch", () => {
  const rows = [run("a", "s1", 1, [], "story-v1.md"), run("b1", "s2", 1, ["a"], "story-v2.md"), run("b2", "s2", 2, ["a"], "story-v3.md")];
  const steps = [step("s1", "a", said("story-v1.md", "a")), step("s2", "b2", said("story-v2.md", "b1"), said("story-v3.md", "b2"))];

  it("two branches with the same file family list each its own newest", () => {
    const l = branchMaterials({ cwd: CWD }, [], steps, none.ev, none.asked, rows, []);
    expect(l.map((x) => [x.name, x.chosen, names(x.mats)])).toEqual([["", true, ["story-v3.md"]], ["s2 run 1", false, ["story-v2.md"]]]);
  });

  it("a run the step never showed has its words on its own result", () => {
    const only = [steps[0], step("s2", "b2", said("story-v3.md", "b2"))];
    const l = branchMaterials({ cwd: CWD }, [], only, none.ev, none.asked, rows, []);
    expect(l.map((x) => names(x.mats))).toEqual([["story-v3.md"], ["story-v2.md"]]);
  });

  it("listed materials, pictures and results are each branch's own too", () => {
    const listed: Material[] = [{ name: "Map", kind: "file", path: `${CWD}\\map-v1.png` }, { name: "Map", kind: "file", path: `${CWD}\\map-v4.png`, from: "b1" },
      { name: "Plan", kind: "material", path: `${CWD}\\plan.md`, out: ["b2"] }];
    const ev = [{ id: "e", planId: "p", stepId: "s2", sets: [{ at: "2", by: "report", trigger: "done", pictures: [`${CWD}\\two.png`], resultId: "b2" },
      { at: "1", by: "report", trigger: "done", pictures: [`${CWD}\\one.png`], resultId: "b1" }] }] as StepEvidence[];
    const asked = [{ kind: "result", cwd: CWD, files: ["r1.csv"], text: "", createdAt: "1", resultId: "b1" }, { kind: "result", cwd: CWD, files: ["all.csv"], text: "", createdAt: "1" }] as unknown as InboxItem[];
    const l = branchMaterials({ cwd: CWD }, listed, steps, ev, asked, rows, []);
    expect(names(l[0].mats)).toEqual(["all.csv", "map-v1.png", "story-v3.md", "two.png"]);
    expect(names(l[1].mats)).toEqual(["all.csv", "map-v4.png", "one.png", "plan.md", "r1.csv", "story-v2.md"]);
  });

  it("a file in a run's copy is of the real file's family, the later run's copy is the newer", () => {
    const copy = (id: string) => ({ id, cwd: `K:\\plan-copies\\${id}\\work`, folders: [{ real: CWD, copy: `K:\\plan-copies\\${id}\\work` }] }) as unknown as PlanCopy;
    const l = branchMaterials({ cwd: CWD }, [{ name: "Notes", kind: "story", path: `${CWD}\\notes.md`, note: "n" }],
      [step("s1", "a", said("notes.md", "a")), step("s2", "b2", said("notes.md", "b1"), said("notes.md", "b2"))],
      none.ev, none.asked, rows.map((r) => ({ ...r, versions: [said("notes.md")] })), [copy("b2"), copy("b1"), copy("a")]);
    expect(l.map((x) => x.mats.map((m) => [m.path, m.kind, m.note]))).toEqual([[["K:\\plan-copies\\b2\\work\\notes.md", "story", "n"]], [["K:\\plan-copies\\b1\\work\\notes.md", "story", "n"]]]);
  });

  it("a plan with no branch lists what it listed before", () => {
    const one = [step("s1", "a", said("story-v1.md"), said("story-v1.md", "a")), step("s2", "b2", said("map-v3.png", "gone"), said("story-v3.md", "b2"))];
    const listed: Material[] = [{ name: "Story", kind: "story", path: `${CWD}\\story-v2.md`, note: "n" }, { name: "#19", kind: "material" }];
    const ev = [{ id: "e", planId: "p", stepId: "s2", sets: [{ at: "2", by: "report", trigger: "done", pictures: [`${CWD}\\two.png`], resultId: "x" }] }] as StepEvidence[];
    const l = branchMaterials({ cwd: CWD }, listed, one, ev, none.asked, [rows[0], rows[2]], []);
    expect(l).toHaveLength(1);
    expect(l[0].mats).toEqual(boardMaterials(listed, gathered(CWD, one, ev, none.asked)));
  });
});
