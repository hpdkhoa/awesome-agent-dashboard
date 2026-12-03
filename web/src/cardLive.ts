// A step card's Done and Missed follow the step, never an older card (the owner, 2026-12-01: "the data in two box is
// duplicated and wrong. example a plan got 2 same steps, 1 done and 1 not"; 2026-12-03: "implement it directly").
// The card text is written in a plan version; step_update makes no plan version (dec:157). So a card written before
// the step's newest report says what the step was then ("not started") while the step says done. Pure: tested apart.
import { RUN_LIVE, type PlanStep, type Run, type StepReport } from "./data";
import { openItems, sortReply } from "./reportSort";

export type Card = { done?: string; missed?: string };
export type LiveResult = { done: string; missed: string; from: "card" | "step" }; // from: where Missed came from

const lineText = (it: { kind: string; text?: string }) => (it.kind === "line" ? it.text ?? "" : "");

// What the step's own newest report says was done: its built list, else the built lines of its reply, else the
// reply's first line.
export function doneOfStep(reply: string, report?: StepReport | null): string {
  if (report?.built?.length) return report.built.join(" · ");
  const built = sortReply(reply).fields.built.map(lineText).filter(Boolean);
  if (built.length) return built.join(" · ");
  return reply.split("\n").map((l) => l.replace(/^[-*\s]+/, "").trim()).find(Boolean) ?? "";
}

// Done and Missed come from the step's own newest report, never from the card the plan version wrote (the owner's pick,
// 2026-12-03: "One place, from the report": each done step prints its text once, in its Steps card, from its newest
// report; At a glance names only the done ids and titles). A report: the newest version with report fields, else the
// newest done or failed reply that is not the receipt line the bridge writes when done settles (stepcheck.py).
// No report yet: Done says so, Missed keeps the card's words (what the step still has to do).
export function liveResult(card: Card | undefined, sv: PlanStep | undefined): LiveResult {
  const open = (r?: { reply: string; report?: StepReport | null }) => (r ? openItems(r.reply, r.report).map((t) => t.split(" → ")[0]) : []);
  const back = [...(sv?.versions ?? [])].reverse();
  const rep = back.find((x) => x.report) ??
    back.find((x) => (x.state === "done" || x.state === "failed") && x.reply?.trim() && !/^\s*-?\s*Receipt:/.test(x.reply));
  if (rep) return { done: doneOfStep(rep.reply, rep.report) || "not written yet", missed: open(rep).join(" · ") || "nothing", from: "step" };
  const done = !sv || sv.state === "next" ? "nothing yet" : "no report yet";
  return { done, missed: card?.missed || "nothing", from: "card" };
}

// Each step once, the first time its id comes (a plan whose steps part names one id twice shows it once).
export function onceEach<T extends { id: string }>(rows: T[]): T[] {
  const seen = new Set<string>();
  return rows.filter((r) => !seen.has(r.id) && !!seen.add(r.id));
}

// Who runs what on this plan right now: one line per live run, with its step, box and session.
export type Running = { runId: string; stepId: string; box: string; session: string; since: string; status: string };
export function runningNow(runs: Run[], planId: string): Running[] {
  return runs
    .filter((r) => r.planId === planId && RUN_LIVE.includes(r.status))
    .map((r) => ({ runId: r.id, stepId: r.stepId ?? "", box: r.machine || "?", session: (r.sessionId ?? "").slice(0, 8),
      since: r.startedAt ?? r.createdAt ?? "", status: r.status }))
    .sort((a, b) => a.since.localeCompare(b.since));
}
