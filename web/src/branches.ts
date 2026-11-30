// Branches of a plan, the same rules as the bridge's branches.py (plan 765e20f1 s4; the owner, 2026-11-30: "Latest per
// branch."; tests/fixtures/branches.json holds cases both must answer alike). A branch is the results you would see when you
// chose one run: the results it grew from, and what the other steps show when that did not grow from another run. Another
// branch is there only when a step has a run it does not show. Pure: no React, no store.
type Step = { stepId: string; resultId?: string | null };
type Run = { id: string; stepId: string; run?: number; from?: string[]; startedAt?: string; versions?: { state: string }[] | null };

const REPORTED = ["checking", "done", "failed"];
const reported = (r: Run) => (r.versions ?? []).some((v) => REPORTED.includes(v.state));
const byId = <T extends Run>(rows: T[]) => new Map(rows.map((r) => [r.id, r] as const));

// the result and every one it grew from, the nearest first
export function line(rows: Run[], id: string): string[] {
  const by = byId(rows), out: string[] = [], todo = [id];
  while (todo.length) {
    const x = todo.shift()!;
    if (!by.has(x) || out.includes(x)) continue;
    out.push(x);
    todo.push(...(by.get(x)!.from ?? []));
  }
  return out;
}

// what the steps show, and a first run that has not reported yet
export function chosen(steps: Step[], rows: Run[]): Set<string> {
  const by = byId(rows);
  const shown = new Map(steps.filter((s) => s.resultId && by.has(s.resultId)).map((s) => [s.stepId, s.resultId!] as const));
  const out = new Set(shown.values());
  for (const r of rows) if (!shown.has(r.stepId) && !reported(r) && (r.from ?? []).every((x) => out.has(x))) out.add(r.id);
  return out;
}

export function branch(id: string, steps: Step[], rows: Run[]): Set<string> {
  const by = byId(rows), top = chosen(steps, rows);
  if (top.has(id)) return top;
  const mine = line(rows, id), at = new Map<string, string>();
  for (const x of mine) if (!at.has(by.get(x)!.stepId)) at.set(by.get(x)!.stepId, x);
  const fits = (x: string) => line(rows, x).every((a) => (at.get(by.get(a)!.stepId) ?? a) === a);
  return new Set([...mine, ...[...top].filter(fits)]);
}

// the last run of each branch that is not the chosen one, the newest first
export function others(steps: Step[], rows: Run[], listed: string[] = []): string[] {
  const top = chosen(steps, rows);
  const left = rows.filter((r) => !top.has(r.id) && (reported(r) || listed.includes(r.id)));
  const grown = new Set(left.flatMap((r) => r.from ?? []));
  const key = (r: Run) => [r.startedAt ?? "", r.id] as const;
  const desc = (a: string, b: string) => (a < b ? 1 : a > b ? -1 : 0);
  return left.sort((a, b) => desc(key(a)[0], key(b)[0]) || desc(key(a)[1], key(b)[1])).map((r) => r.id).filter((x) => !grown.has(x));
}

// a branch's own runs, the first one first: "s1 run 1 → s2 run 1"
export function branchName(id: string, steps: Step[], rows: Run[]): string {
  const by = byId(rows), top = chosen(steps, rows);
  return line(rows, id).filter((x) => !top.has(x)).reverse().map((x) => `${by.get(x)!.stepId} run ${by.get(x)!.run}`).join(" → ");
}
