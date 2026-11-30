// Proof lines (the owner, 2026-12-01: "how to make the check be more useful?", "implement all as suggested order"): who
// proves each line of a step's check. The bridge's twin is proof.py.
export type ProofBy = "command" | "picture" | "owner";
export type ProofLine = { id: string; line: string; by: ProofBy; command?: string };
export type ProofState = ProofLine & { state: "open" | "pass" | "unclear" | "fail"; why?: string; owner?: boolean };
// planProofs/<plan>_<step>: the round of the step's last done report.
export type PlanProof = { id: string; planId: string; stepId: string; rid?: string; at: string; lines?: ProofState[];
  tries?: number; fix?: { commandId: string; at: string } | null; llm?: string | null };
// planScores/<plan>: how often the owner overruled the LLM check (bridge checkscore.py).
export type ScoreRow = { at: string; stepId: string; llm: "pass" | "not passed"; owner: "done" | "failed" | ""; overruled: boolean };
export type CheckScore = { id: string; planId: string; rows?: ScoreRow[]; answered: number; overruled: number; passes: number; passesFailed: number };

const SAID: Record<ProofBy, string> = { command: "the bridge runs its command", picture: "attach a picture that shows it", owner: "the owner's word, never yours" };
export const WHO: Record<ProofBy, string> = { command: "command", picture: "LLM on pictures", owner: "you" };

// The same words as proof.py needed().
export function proofNote(step: { id: string; check?: string; proof?: ProofLine[] | null }): string {
  if (step.proof?.length)
    return ` Proof needed: ${step.proof.map((p) => `${p.id} ${p.line.replace(/\.+$/, "")} (${SAID[p.by]})`).join("; ")}.`;
  if ((step.check ?? "").trim())
    return ` This step has no proof lines: first split its check with plan_version patch steps.${step.id}.proof = [line, by (command, picture or owner), command] in the check's own words, then make that proof while you work.`;
  return "";
}
export const proofLabel = (proof?: ProofLine[] | null) =>
  proof?.length ? proof.map((p) => `${p.id} ${p.line} (${p.by}${p.command ? `: ${p.command}` : ""})`).join("; ") : "";

// The step's lines as they stand: the round's when there is one, else the plan's, all open.
export function linesOf(proof: ProofLine[] | null | undefined, round?: PlanProof): ProofState[] {
  if (round?.lines?.length) return round.lines;
  return (proof ?? []).map((p) => ({ ...p, state: "open" as const }));
}
export const share = (n: number, of: number) => (of ? `${Math.round((100 * n) / of)}%` : "none yet");
