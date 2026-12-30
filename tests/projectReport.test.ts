// The project report's written part: the reporter's lines sorted by their first word, no line dropped (the owner,
// 2026-12-27: "the highlight for each part is not clear"; ProjectReport.tsx reportGroups).
import { describe, expect, it } from "vitest";
import { overallOf, reportGroups, type ProjectStatus } from "../web/src/ProjectReport";

describe("reportGroups", () => {
  it("sorts every line into Waits for you, Open, Done, Notes and keeps all of them", () => {
    const text = ["- Done: s1 pushed (abc1234)", "- Open: plan X in build (dec:12)", "- Waits for you: answer q1", "- Waits for the owner: push", "- b4e325b (2026-12-27): pin key",
      "- Local checkout is behind", "", "Note: nothing else"].join("\n");
    const g = Object.fromEntries(reportGroups(text));
    expect(g["Waits for you"]).toEqual(["answer q1", "push"]);
    expect(g.Open).toEqual(["plan X in build (dec:12)"]);
    expect(g.Done).toEqual(["s1 pushed (abc1234)", "b4e325b (2026-12-27): pin key"]);
    expect(g.Notes).toEqual(["Local checkout is behind", "nothing else"]);
    expect(reportGroups(text).map(([k]) => k)).toEqual(["Waits for you", "Open", "Done", "Notes"]);
    expect(reportGroups("")).toEqual([]);
  });
});

describe("overallOf", () => {
  const p = (project: string, states: string[], updated: string, live = 0, waits = 0) => ({ project, name: project, newest: null, runs24: {}, live: Array(live).fill({}), waits: Array(waits).fill({}),
    plans: states.length ? [{ id: project + "-p", updated, steps: states.map((state, i) => ({ id: "s" + i, state })) }] : [] }) as unknown as ProjectStatus;
  it("adds every project up; at work first, then waiting, then the newest work, idle last", () => {
    const o = overallOf([p("idle", [], ""), p("old", ["done", "todo"], "2026-12-01"), p("new", ["done"], "2026-12-29"), p("waits", ["failed"], "2026-11-01", 0, 2), p("works", ["now", "done"], "2026-10-01", 1)]);
    expect([o.plans, o.done, o.steps]).toEqual([4, 3, 6]);
    expect(o.rows.map((x) => x.project)).toEqual(["works", "waits", "new", "old", "idle"]);
    expect(overallOf([])).toEqual({ plans: 0, steps: 0, done: 0, rows: [] });
  });
});
