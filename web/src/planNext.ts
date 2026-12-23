// What a plan with no step left says and offers (PlanParts.tsx). Pure: tests/planNext.test.ts.
import { PHASES, type Phase } from "./phases";

export const RULES_EVENT = "aad-rules"; // sent on window: the plan page opens Details at the failing rules (Plans.tsx)

/** The phase after this one, in the board's order; none after Done. */
export function nextPhase(p: Phase): Phase | null {
  const i = PHASES.findIndex((x) => x.id === p);
  return i < 0 ? null : (PHASES[i + 1]?.id ?? null);
}

type Chain = { state: "on" | "stopped" | "done"; reason?: string | null };
/** The line of the last Run all once it is no longer going. A stop is old news when every step is done since: it is not
 *  shown as a failure any more. left: the steps not done now. */
export function endedChain(c: Chain, left: number): { bad: boolean; text: string } | null {
  if (c.state === "on") return null;
  if (c.state === "done") return { bad: false, text: `all done · ${c.reason ?? ""}` };
  return left > 0 ? { bad: true, text: `stopped · ${c.reason ?? ""}` } : null;
}
