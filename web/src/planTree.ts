// The versions of a plan (the owner's words, 2026-11-01: "the best is can show the tree or graph of each choice, not only
// linear show version"): each version's parent and the chosen line. The graph is the Tree of runs (runTree.ts).
import type { Plan, PlanVersion } from "./data";

// A version's parent: the stored one, else the version before it (versions saved before branching).
export const parentOf = (v: PlanVersion) => (v.parent !== undefined ? v.parent : v.n - 1);

// The chosen line: the chosen version (else the newest) and its parents back to v1.
export function chosenLine(plan: Plan, versions: PlanVersion[]): Set<number> {
  const byN = new Map(versions.map((v) => [v.n, v]));
  const line = new Set<number>();
  for (let n = plan.chosen ?? plan.current; n > 0 && byN.has(n) && !line.has(n); n = parentOf(byN.get(n)!)) line.add(n);
  return line;
}
