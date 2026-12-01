// The chosen line of a plan's versions.
import { describe, expect, it } from "vitest";
import type { Plan, PlanVersion } from "../web/src/data";
import { chosenLine } from "../web/src/planTree";
import { planToShow } from "../web/src/data";

const v = (n: number, parent: number | undefined, text: string, madeBy?: PlanVersion["madeBy"]): PlanVersion =>
  ({ id: `p_v${n}`, planId: "p", n, parent, text, note: `note ${n}`, createdAt: `2026-11-01T00:0${n}:00Z`, madeBy });
const plan = (chosen?: number) => ({ id: "p", current: 4, chosen } as Plan);

// v1 -> v2 -> v3, and a branch v1 -> v4 after the owner reopened Q a
const versions = [v(1, 0, "a\nb"), v(2, 1, "a\nb\nlist", [{ id: "a", title: "Q a", choice: "List", text: "" }]), v(3, 2, "a\nb\nlist\nmore"),
  v(4, 1, "a\ngraph", [{ id: "a", title: "Q a", choice: "Graph", text: "tree only please, no extra library at all" }])];

describe("plan versions", () => {
  it("follows the chosen version back to v1", () => {
    expect([...chosenLine(plan(), versions)].sort()).toEqual([1, 4]);
    expect([...chosenLine(plan(3), versions)].sort()).toEqual([1, 2, 3]);
  });
});

// the owner, 2026-12-01: "fix now" (a link to a plan behind Show more plans opened another plan)
describe("the plan the Plans tab shows", () => {
  const P = (id: string) => ({ id }) as Plan;
  const list = [P("a"), P("b")];
  it("the one picked; none picked: the first", () => {
    expect(planToShow(list, "b", undefined)).toBe(list[1]);
    expect(planToShow(list, null, undefined)).toBe(list[0]);
    expect(planToShow([], null, undefined)).toBeUndefined();
  });
  it("picked and not read yet, or gone: never another plan", () => {
    expect(planToShow(list, "z", undefined)).toBe("reading");
    expect(planToShow(list, "z", null)).toBe("missing");
  });
  it("picked, read and hidden by the work type: the first of that type", () => {
    expect(planToShow(list, "z", P("z"))).toBe(list[0]);
  });
});
