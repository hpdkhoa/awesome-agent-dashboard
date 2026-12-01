// Continue on the box you pick (plan 765e20f1 s9, bridge sends.py; the owner, 2026-11-30: "Any box, send the copy.";
// 2026-12-01: "One ticket per copy and box, kept in no record."; "Boxes on the same database."). A copy that is on another
// box is sent to the picked one first: this press gets a ticket from the box that has it and hands it to the picked box.
// The ticket is never written anywhere.
import { useEffect, useState } from "react";
import { BridgeDown, postTo, registry, type Box } from "./bridge";
import { sendMove, sendMoveOn, type Plan, type PlanCopy, type PlanResult } from "./data";

export type Up = "on" | "off" | "old"; // old: its bridge has no send yet
export type Place = { name: string; url: string; why: string }; // why: it cannot be picked

const dbOf = (b: Box) => (b.dbHost || b.url).replace(/\/+$/, "");
// The boxes Continue can go to, the one that has the copy first; none when there is one box only (as before).
export function places(all: Box[], up: Map<string, Up>, plan: { machine: string }, copy?: Pick<PlanCopy, "machine" | "state">): Place[] {
  const plugged = all.filter((b) => b.plugged !== false);
  const home = plugged.find((b) => b.name === plan.machine);
  if (!home || plugged.length < 2) return [];
  const holder = copy?.machine ?? plan.machine, has = plugged.find((b) => b.name === holder);
  const why = (b: Box): string =>
    dbOf(b) !== dbOf(home) ? "it has its own database: it does not see this plan"
    : up.get(b.url) === "off" ? "its bridge is off"
    : up.get(b.url) === "old" ? "update its bridge first"
    : b.name === holder ? ""
    : !copy ? "this run has no copy to send"
    : copy.state !== "ready" ? "the run's copy is not there any more"
    : !has ? `box ${holder}, which has the copy, is not plugged in`
    : up.get(has.url) === "off" ? `box ${holder}, which has the copy, is off`
    : up.get(has.url) === "old" ? `update the bridge of box ${holder} first, it has the copy`
    : "";
  return plugged.map((b) => ({ name: b.name, url: b.url, why: why(b) })).sort((a, b) => Number(b.name === holder) - Number(a.name === holder) || a.name.localeCompare(b.name));
}

const ASK_MS = 30000;
const state = new Map<string, Up>();
let list: Box[] = [];
let at = 0;
let asking: Promise<void> | null = null;
const seen = new Set<() => void>();
async function ask(): Promise<void> {
  list = await registry();
  const plugged = list.filter((b) => b.plugged !== false);
  if (plugged.length > 1) {
    await Promise.all(plugged.map(async (b) => {
      try {
        await postTo(b.url, "/send", { op: "hello" }, AbortSignal.timeout(8000));
        state.set(b.url, "on");
      } catch (e) {
        state.set(b.url, e instanceof BridgeDown ? "off" : "old");
      }
    }));
  }
  at = Date.now();
  seen.forEach((f) => f());
}
// The registered boxes and whether each answers, asked again every 30 s while a run's card is shown.
export function useBoxesUp(): { boxes: Box[]; up: Map<string, Up> } {
  const [, set] = useState(0);
  useEffect(() => {
    const f = () => set((n) => n + 1);
    const go = () => void (Date.now() - at < ASK_MS - 1000 ? f() : (asking ??= ask().catch(() => {}).finally(() => (asking = null))));
    seen.add(f);
    go();
    const t = setInterval(go, ASK_MS);
    return () => {
      seen.delete(f);
      clearInterval(t);
    };
  }, []);
  return { boxes: list, up: state };
}

type Need = { copies: { id: string; machine: string; stepId: string; run: number }[] };
// The press: what the run needs, a ticket from each box that has some of it, the picked box takes it; then the move, which
// waits there for every send. Returns the move's command.
export async function continueOn(plan: Plan, r: PlanResult, next: string, box: Place, boxes: Box[], post: typeof postTo = postTo): Promise<string> {
  const { copies } = await post<Need>(box.url, "/send", { op: "need", planId: plan.id, resultId: r.id, next });
  const sends: Record<string, string> = {};
  const from = copies.map((c) => {
    const b = boxes.find((x) => x.name === c.machine && x.plugged !== false);
    if (!b) throw new Error(`The copy of ${c.stepId} run ${c.run} is on box ${c.machine}, which is not plugged in.`);
    return { c, b };
  });
  const tickets: { id: string; url: string; ticket: string }[] = [];
  for (const { c, b } of from) {
    try {
      tickets.push({ id: c.id, url: b.url, ticket: (await post<{ ticket: string }>(b.url, "/send", { op: "ticket", copyId: c.id, box: box.name })).ticket });
    } catch (e) {
      throw e instanceof BridgeDown ? new Error(`Box ${b.name}, which has the copy of ${c.stepId} run ${c.run}, is off: nothing was sent.`) : e;
    }
  }
  for (const t of tickets) sends[t.id] = (await post<{ sendId: string }>(box.url, "/send", { op: "take", copyId: t.id, url: t.url, ticket: t.ticket })).sendId;
  return box.name === plan.machine && !copies.length ? sendMove(plan, r, "continue", next) : sendMoveOn(plan, r, next, box.name, sends);
}
