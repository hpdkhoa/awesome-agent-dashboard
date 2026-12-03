// Needs per step (the owner's words, 2026-11-30: "the step run need a way to specify the steps can run without prior need
// of previous steps done. the use case is I want to run multiple steps and those step no need previous receipts"; picks
// "A: Needs list per step", "Tick steps, Run selected"). The same rules as the bridge's needs.py: a list of step ids
// (empty: any time), or null when not set (as today: every step before it). The session proposes step.needs; the owner's
// row in Per-step picks wins: a list, "earlier" for as today, null to follow the session's.
export type OwnNeeds = string[] | "earlier" | null;
type Step = { id: string; needs?: string[] | null; optional?: boolean };
type Rows = Record<string, { needs?: OwnNeeds; optional?: boolean }>;

// Optional steps (the owner, 2026-12-03, plan b903c5db: "thêm optional tick cho steps để ghi nhớ và tôi duyệt step nào
// optional step nào không"; pick "Tick trên thẻ bước, chủ duyệt"): the session proposes step.optional, only the owner's
// tick (Per-step picks optional: true) makes it optional; an optional step is never waited for and holds no step.
export const optionalOf = (steps: Step[], rows?: Rows): string[] => steps.filter((s) => rows?.[s.id]?.optional === true).map((s) => s.id);
// The step's tick state: "yes" ticked by the owner, "no" unticked by the owner, "proposed" by the session and not yet ticked.
export const optionalState = (step: Step, rows?: Rows): "yes" | "no" | "proposed" | "" => {
  const own = rows?.[step.id]?.optional;
  return own === true ? "yes" : own === false ? "no" : step.optional ? "proposed" : "";
};

export function needsOf(steps: Step[], rows?: Rows): Record<string, string[] | null> {
  const ids = steps.map((s) => s.id), opt = optionalOf(steps, rows);
  return Object.fromEntries(steps.map((s) => {
    const own = rows?.[s.id]?.needs;
    const n = Array.isArray(own) ? own : own === "earlier" ? null : s.needs;
    return [s.id, Array.isArray(n) ? n.filter((x) => ids.includes(x) && x !== s.id && !opt.includes(x)) : null];
  }));
}

// Not set: every step before it, the owner's optional steps left out (as the bridge's needs.py direct).
export const directNeeds = (steps: Step[], needs: Record<string, string[] | null>, id: string, optional: string[] = []): string[] =>
  needs[id] ?? steps.map((s) => s.id).slice(0, steps.findIndex((s) => s.id === id)).filter((x) => !optional.includes(x));

// The steps whose results a run of a step starts from (bridge moves.py starts_from): its list, else the step before it.
export const startsFrom = (steps: Step[], needs: Record<string, string[] | null>, id: string): string[] => {
  const ids = steps.map((s) => s.id), i = ids.indexOf(id);
  return i < 0 ? [] : needs[id] ?? ids.slice(Math.max(0, i - 1), i);
};

// The words the Run step message carries, the same as chain.py needs_note.
export const needsNote = (n: string[] | null | undefined) => (!n ? "" : n.length ? ` It needs: ${n.join(", ")}.` : " It needs no earlier step done.");

export const needsLabel = (n: string[] | null | undefined) => (!n ? "all earlier" : n.length ? n.join(", ") : "none");

// What a ticked step does on Run selected: starts now, waits for ticked steps (or a receipt), or cannot start because a
// step it needs is neither done, waiting for its receipt, nor able to run in this selection.
export function selectedState(steps: Step[], needs: Record<string, string[] | null>, ticked: string[], state: (id: string) => string | undefined, optional: string[] = []) {
  const out: Record<string, { can: boolean; wait: string[]; miss: string[] }> = {};
  const look = (id: string, path: string[]): { can: boolean; wait: string[]; miss: string[] } => {
    if (out[id]) return out[id];
    const open = directNeeds(steps, needs, id, optional).filter((x) => state(x) !== "done");
    const ok = (x: string) => state(x) === "checking" || (ticked.includes(x) && !path.includes(x) && x !== id && look(x, [...path, id]).can);
    const miss = open.filter((x) => !ok(x));
    return (out[id] = { can: !miss.length, wait: open.filter((x) => !miss.includes(x)), miss });
  };
  for (const id of ticked) look(id, []);
  return out;
}
