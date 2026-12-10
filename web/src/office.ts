// The Office tab's model (the owner, 2026-12-07, review 9474945f: "start do this and add it to another tab on mu
// dashboard"; before it: "I want the room to have flexible number of agent avatars so which active will show up on the
// screen", "just do the preview with task that is long steps or has parallel steps working"). Pure functions over the
// plan's own records: no page, no canvas, no clock of its own. OfficeView.tsx draws what this file says.
//
// How a record maps to the room (preview v3, kept in v4):
//   a step of the plan's current version = a paper on the board, coloured by its state
//   a Claude Code session                = an avatar, present while its run goes or its question waits for the owner
//   a check run                          = a purple paper on the desk
//   an inbox question                    = the "!" bubble, from post time to the owner's answer
//   an inbox result                      = a paper on the review shelf, from post time to the owner's answer
//
// XP (the owner, 2026-12-08: "Answer and Approve buttons, and XP ... I'll need this next"; the rule of preview v2: "XP
// comes only from work you approved. First pass work earns more. Busy time earns nothing."), with v2's numbers:
//   a result the owner approved = XP_BUILD to the session that posted it; nothing for a result reviewed with a note
//   a check run of that step by another session, ended before the approval = XP_CHECK to that session
//   first pass (the step never failed before the approval) = XP_FIRST more to each; a result with no step has no first pass
//   level = 1 + whole part of XP / XP_LEVEL
import type { InboxItem, Plan, PlanStep, PlanVersion, Run } from "./data";

export const MIN_RUN = 30; // seconds: a shorter run (a step check) shows no avatar; its cost still counts
export const LONG_RUN = 1200; // seconds: one run this long makes a scene by itself
export const MIN_GAP = 3.5; // play seconds every event stays on screen at least
export const MAX_GAP = 8; // play seconds a long real gap gets at most
export const WALK = 1.2; // play seconds from the door to the desk, whatever the distance
export const STALE_HOURS = 6; // a run still marked running after this long is not shown as work
export const XP_BUILD = 10, XP_CHECK = 5, XP_FIRST = 5, XP_LEVEL = 30;
export const level = (xp: number) => 1 + Math.floor(xp / XP_LEVEL);
// Approved, as the bridge reads a review answer (inbox.py verdict): the Approve button with no note, a bare "ok" or
// "approved" (verdict done), or a note that starts with "approve" / "approved" (Inbox.tsx approvesNote)
export const approved = (x: Pick<InboxItem, "kind" | "verdict" | "answer">) =>
  x.kind === "result" && (x.verdict === "done" || (!!x.answer && x.verdict !== "failed" && (x.answer.choice === "Approve" || /^\s*approved?\b/i.test(x.answer.text ?? ""))));
const CHECK_ACTIONS = new Set(["evidence", "step_check", "check"]);

export type OStep = { id: string; title: string };
export type OEv = { step: string; state: string; at: number };
export type OLine = { t: number; text: string };
export type OCmd = { id: string; s: string; step?: string; role: "work" | "check"; a: number; b: number | null; status: string; now: string; cost: number; tail?: OLine[] };
export type OAsk = { id: string; kind: "result" | "question"; s: string; step?: string; a: number; b: number | null; title: string; ok: boolean };
export type OfficePlan = { id: string; title: string; phase: string; steps: OStep[]; ev: OEv[]; cmds: OCmd[]; asks: OAsk[]; stale: number };

const ts = (v: unknown): number | null => {
  if (typeof v !== "string" || !v) return null;
  const n = Date.parse(v);
  return Number.isFinite(n) ? n / 1000 : null;
};
const short = (id: string | undefined) => (id ?? "").slice(0, 6);

/** One plan's records to the room's data. nowSec: the time a run with no end is measured against. */
export function buildPlan(plan: Plan, versions: PlanVersion[], steps: PlanStep[], runs: Run[], inbox: InboxItem[], nowSec: number): OfficePlan {
  const cur = versions.find((v) => v.n === plan.current) ?? [...versions].sort((a, b) => b.n - a.n)[0];
  const list: OStep[] = (cur?.parts?.steps ?? []).map((s) => ({ id: s.id, title: s.title }));
  const known = new Set(list.map((s) => s.id));
  const ev: OEv[] = [];
  for (const sd of steps) {
    if (sd.planId !== plan.id) continue;
    if (!known.has(sd.stepId)) (known.add(sd.stepId), list.push({ id: sd.stepId, title: "(step of an older version)" }));
    for (const v of sd.versions ?? []) {
      const at = ts(v.at);
      if (at !== null && v.state) ev.push({ step: sd.stepId, state: v.state, at });
    }
  }
  ev.sort((x, y) => x.at - y.at);

  const cmds: OCmd[] = [];
  let stale = 0;
  for (const c of runs) {
    if (c.planId !== plan.id || !c.sessionId) continue;
    const a = ts(c.startedAt);
    let b = ts(c.endedAt);
    if (a === null) continue;
    if (b === null) {
      // really running now, or marked running for days with no session behind it: the second is not work
      if ((c.status === "running" || c.status === "paused") && nowSec - a < STALE_HOURS * 3600) b = null;
      else { stale++; continue; }
    }
    cmds.push({ id: c.id, s: short(c.sessionId), step: c.stepId || c.answerStep || undefined, role: CHECK_ACTIONS.has(c.action) ? "check" : "work",
      a, b, status: c.status, now: c.headline?.now ?? "", cost: c.costUsd ?? 0, tail: tailOf(c) });
  }
  cmds.sort((x, y) => x.a - y.a);

  const asks: OAsk[] = [];
  for (const x of inbox) {
    const a = ts(x.createdAt);
    if (x.planId !== plan.id || a === null) continue;
    let b = ts(x.answer?.at);
    if (b === null && (x.status === "closed" || x.withdrawn)) b = ts(x.withdrawn?.at) ?? ts(x.deliveredAt) ?? a;
    asks.push({ id: x.id, kind: x.kind === "result" ? "result" : "question", s: short(x.sessionId), step: x.stepId || undefined, a, b, title: x.title, ok: approved(x) });
  }
  asks.sort((x, y) => x.a - y.a);
  return { id: plan.id, title: plan.title, phase: plan.phase ?? "", steps: list, ev, cmds, asks, stale };
}

/** The run's kept fast-track lines (newest first on the bridge), oldest first here. */
function tailOf(c: Run): OLine[] | undefined {
  const out: OLine[] = [];
  for (const l of c.track?.last ?? []) { const t = ts(l.at); if (t !== null && l.text) out.push({ t, text: l.text }); }
  return out.length ? out.sort((x, y) => x.t - y.t) : undefined;
}

/** A run that gets an avatar: still going, or at least MIN_RUN long. */
export const shown = (c: OCmd) => c.b === null || c.b - c.a >= MIN_RUN;

// A scene = finished runs of the plan that overlap in time. Kept only when two or more sessions worked at once, or one
// run lasted LONG_RUN or more (the owner: "task that is long steps or has parallel steps working").
export type Scene = { a: number; b: number; most: number; longest: number; runs: number; sess: number };
export function scenesOf(p: OfficePlan): Scene[] {
  const groups: { a: number; b: number; runs: OCmd[] }[] = [];
  for (const c of p.cmds) {
    if (c.b === null || c.b - c.a < MIN_RUN) continue;
    const k = groups[groups.length - 1];
    if (k && c.a <= k.b) (k.b = Math.max(k.b, c.b), k.runs.push(c));
    else groups.push({ a: c.a, b: c.b, runs: [c] });
  }
  const out: Scene[] = [];
  for (const k of groups) {
    let most = 0, longest = 0;
    for (const c of k.runs) {
      longest = Math.max(longest, c.b! - c.a);
      most = Math.max(most, new Set(k.runs.filter((d) => d.a <= c.a && c.a < d.b!).map((d) => d.s)).size);
    }
    if (most >= 2 || longest >= LONG_RUN) out.push({ a: k.a, b: k.b, most, longest, runs: k.runs.length, sess: new Set(k.runs.map((c) => c.s)).size });
  }
  // parallel first, the most sessions at once on top, then the longest span
  return out.sort((x, y) => Number(y.most >= 2) - Number(x.most >= 2) || y.most - x.most || (y.b - y.a) - (x.b - x.a));
}

export const dur = (sec: number) => (sec < 3600 ? Math.round(sec / 60) + " min" : sec < 172800 ? (sec / 3600).toFixed(1) + " h" : Math.round(sec / 86400) + " days");
export const word = (st: string) =>
  st === "done" ? "Done" : st === "failed" ? "Failed" : st === "checking" ? "In check" : st === "now" ? "In work" : st === "next" ? "Next" : "To do";

// The scene's events and its clock: real seconds to play seconds, so a quiet real gap never plays longer than MAX_GAP
// and no event leaves the screen before MIN_GAP (the owner: "nothing I can see clearly").
export type OEvent = { t: number; cls: string; text: string };
export type Timeline = { lo: number; hi: number; ev: OEvent[]; times: number[]; pt: number[]; length: number };
export function timeline(p: OfficePlan, sc: Scene): Timeline {
  const lo = sc.a - 20, hi = sc.b + 20, set = new Set<number>(), ev: OEvent[] = [];
  const add = (t: number | null, cls: string, text: string) => {
    if (t === null || t < lo || t > hi) return;
    set.add(t);
    ev.push({ t, cls, text });
  };
  for (const c of p.cmds) {
    if (!shown(c)) continue;
    const w = (c.step || "plan") + ": session " + c.s;
    add(c.a, c.role === "check" ? "checking" : "working", w + (c.role === "check" ? " starts a check" : " starts work") + (c.now ? " · " + c.now : ""));
    for (const l of c.tail ?? []) add(l.t, "track", `${w}: ${l.text}`);
    if (c.b !== null) add(c.b, c.status === "failed" ? "failed" : "", `${w} ends its run (${c.status}, ${dur(c.b - c.a)}, $${c.cost.toFixed(2)})`);
  }
  for (const x of p.asks) {
    const on = x.step ? " on " + x.step : "";
    if (x.kind === "result") (add(x.a, "review", `Result posted for your review${on}: ${x.title}`), add(x.b, "done", `You reviewed${on}: ${x.title}`));
    else (add(x.a, "needs", `Question for you${on}: ${x.title}`), add(x.b, "done", `You answered${on}: ${x.title}`));
  }
  for (const e of p.ev) add(e.at, e.state === "now" ? "todo" : e.state, `Step ${e.step} is now: ${word(e.state)}`);
  ev.sort((x, y) => x.t - y.t);
  const times = [lo, ...[...set].sort((x, y) => x - y), hi];
  const pt = [0];
  for (let k = 1; k < times.length; k++) pt.push(pt[k - 1] + Math.max(MIN_GAP, Math.min(MAX_GAP, (times[k] - times[k - 1]) / 120)));
  return { lo, hi, ev, times, pt, length: pt[pt.length - 1] };
}

/** The real time at play second pp. */
export function timeAt(tl: Timeline, pp: number): number {
  let lo = 0, hi = tl.pt.length - 1;
  if (pp >= tl.pt[hi]) return tl.times[hi];
  if (pp <= 0) return tl.times[0];
  while (hi - lo > 1) {
    const m = (lo + hi) >> 1;
    if (tl.pt[m] <= pp) lo = m;
    else hi = m;
  }
  return tl.times[lo] + ((tl.times[hi] - tl.times[lo]) * (pp - tl.pt[lo])) / (tl.pt[hi] - tl.pt[lo]);
}

// The plan at time t, from the records only. Only an active session is in agents (the owner's rule: "which active will
// show up on the screen"): its run goes at t, or its question waits for the owner at t.
export type Agent = { s: string; st: "working" | "needs"; step?: string; role: "work" | "check"; text: string; since: number; asks: number };
export type XpRow = { xp: number; approved: number; first: number; checks: number };
export type OfficeState = { st: Record<string, string>; agents: Agent[]; review: OAsk[]; asks: OAsk[]; cost: number; minutes: number;
  done: number; firstPass: number; failedOnce: Record<string, true>; xp: Record<string, XpRow>; teamXp: number };

/** XP per session at time t: only from results the owner approved by then (see the rule on top). */
export function xpAt(p: OfficePlan, t: number): Record<string, XpRow> {
  const xp: Record<string, XpRow> = {}, last: Record<string, number> = {};
  const row = (s: string) => (xp[s] ??= { xp: 0, approved: 0, first: 0, checks: 0 });
  const oks = p.asks.filter((x) => x.kind === "result" && x.ok && x.b !== null && x.b <= t).sort((x, y) => x.b! - y.b!);
  for (const x of oks) {
    const first = !!x.step && !p.ev.some((e) => e.step === x.step && e.state === "failed" && e.at <= x.b!);
    const r = row(x.s);
    r.xp += XP_BUILD + (first ? XP_FIRST : 0); r.approved++; if (first) r.first++;
    if (!x.step) continue;
    // each check run counts once: for the first approval of its step after it ended
    const from = last[x.step] ?? -Infinity;
    const checkers = new Set(p.cmds.filter((c) => c.role === "check" && c.step === x.step && c.s !== x.s && c.b !== null && c.b > from && c.b <= x.b!).map((c) => c.s));
    for (const s of checkers) { const k = row(s); k.xp += XP_CHECK + (first ? XP_FIRST : 0); k.checks++; }
    last[x.step] = x.b!;
  }
  return xp;
}
export function stateAt(p: OfficePlan, t: number): OfficeState {
  const st: Record<string, string> = {}, failedOnce: Record<string, true> = {}, ag: Record<string, Agent> = {};
  const review: OAsk[] = [], asks: OAsk[] = [];
  let cost = 0, minutes = 0;
  for (const e of p.ev) if (e.at <= t) { st[e.step] = e.state; if (e.state === "failed") failedOnce[e.step] = true; }
  for (const c of p.cmds) {
    if (c.a > t) continue;
    if (c.b !== null && c.b <= t) { cost += c.cost; minutes += (c.b - c.a) / 60; continue; }
    if (!shown(c)) continue;
    const line = (c.tail ?? []).filter((l) => l.t <= t).pop()?.text; // a kept fast-track line beats the headline
    ag[c.s] = { s: c.s, st: "working", step: c.step, role: c.role, text: line || c.now || (c.role === "check" ? "Checks the step" : "Works"), since: c.a, asks: 0 };
  }
  for (const x of p.asks) {
    if (x.a > t || (x.b !== null && x.b <= t)) continue;
    if (x.kind === "result") { review.push(x); continue; }
    asks.push(x);
    const a = (ag[x.s] ??= { s: x.s, st: "needs", step: x.step, role: "work", text: "", since: x.a, asks: 0 });
    a.st = "needs"; a.text = x.title; a.asks++;
  }
  const done = p.steps.filter((s) => st[s.id] === "done"), xp = xpAt(p, t);
  return { st, agents: Object.keys(ag).sort().map((k) => ag[k]), review, asks, cost, minutes, done: done.length,
    firstPass: done.filter((s) => !failedOnce[s.id]).length, failedOnce, xp, teamXp: Object.values(xp).reduce((n, r) => n + r.xp, 0) };
}

/** How long each avatar of a scene sits at its desk, in play seconds at 1x: the pace check (no avatar under 2 s). */
export function shortestSit(p: OfficePlan, tl: Timeline, stepSec = 0.05): number {
  const since: Record<string, number> = {};
  let least = Infinity;
  for (let pp = 0; pp <= tl.length + stepSec; pp += stepSec) {
    const here = new Set(stateAt(p, timeAt(tl, pp)).agents.map((a) => a.s));
    for (const s of here) since[s] ??= pp;
    for (const s of Object.keys(since)) if (!here.has(s)) { least = Math.min(least, pp - since[s] - WALK); delete since[s]; }
  }
  return least;
}
