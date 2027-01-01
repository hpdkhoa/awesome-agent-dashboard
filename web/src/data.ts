import { needsNote, type OwnNeeds } from "./needs";
import type { Tel } from "./telemetry";
import type { Phase } from "./phases";
import { checkHash, itemHash, type HarnessItem, type HarnessTicks } from "./harness";
import type { Ledger, LedgerOp } from "./ledger";
import { byClock, type Order, type Track } from "./field";
import type { Base, Format, Kind } from "./planCheck";
import type { Intent } from "./IntentBox";
import type { MissedKind } from "./Missed";
import { useEffect, useMemo, useRef, useState } from "react";
import type { StepCommand } from "./runTree";
import { collection, doc, getDoc, getDocs, limit, onSnapshot, orderBy, picked, query, setDoc, startAfter, updateDoc, where, type QueryConstraint, type QueryDocumentSnapshot, isGone, useUpKey } from "./fs";
import { db } from "./firebase";
import { useActive } from "./pageReads";

// The shapes the bridge writes (bridge/agent_bridge/aggregate.py).
export type Tokens = {
  input: number;
  output: number;
  cacheWrite5m: number;
  cacheWrite1h: number;
  cacheRead: number;
  total: number;
  costUsd: number;
  unpricedTokens: number;
};

export type Session = {
  id: string;
  machine: string;
  workType: string;
  cwd: string;
  title: string;
  firstPrompt: string;
  lastPrompt: string;
  lastReply: string;
  startedAt: string;
  lastAt: string;
  prompts: number;
  subagents: number;
  messages: number;
  remoteId?: string; // the Remote Control session id ("cse_..."), when the session was ever linked
  models: Record<string, number>;
  tokens: Tokens;
  days: Record<string, Tokens>;
  syncedAt: string;
};

export type Usage = Tokens & { day: string; byWorkType: Record<string, Tokens>; byModel: Record<string, Tokens>; sessionCount: number };
export type WorkType = Tokens & { id: string; sessions: number; lastAt: string };
export type ResultReport = {
  status: "Completed" | "Needs Your Input" | "Failed";
  bottom_line: string;
  created: string[]; updated: string[]; sent: string[]; decisions: string[];
  skipped: { item: string; fix: string }[];
  next: string;
  runId: string; startedAt: string; seconds: number | null; at: string;
};

export type InboxItem = {
  id: string;
  kind: "question" | "suggestion" | "result" | "approval";
  // F7, question routing (plan bf73af63; the owner, 2026-11-19: "Plan session answers"): every inbox item is the
  // owner's; topic: a question's owner topic (scope, policy, approval, spend), "hook" for the question box, else the
  // item's kind. Items from before F7 have none. Coordinator questions live in coordinator/, never here.
  route?: "owner";
  topic?: string;
  sessionId: string;
  machine: string;
  cwd: string;
  workType: string;
  tool?: string; // an approval: the tool the run asks to use
  title: string;
  text: string;
  options: { label: string; detail: string; differs?: string; example?: Example }[]; // differs: what is different
  recommended: number | null;
  files: string[];
  // the lists a question asks the owner to approve, quoted by the session (bridge inbox.py clean_lists; the owner,
  // 2026-12-07: "show cái list cho tôi duyệt trong collapsed section"); no columns: a plain list, one cell per row
  lists?: { title: string; columns: string[]; rows: { c: string[] }[]; file?: string }[];
  // a result's per file lines (bridge inbox.py clean_changes; the owner's pick 2026-11-27 "A: per file lines")
  // quote: the exact changed text of the file, checked by the bridge to be in it (the owner, 2026-11-28)
  changes?: { file: string; changed: string; check: string; quote?: string }[];
  // the parts the session wrote, text read from the file by the bridge (inbox.py clean_written; the owner, 2026-11-29)
  written?: { title: string; file: string; from: number; to: number; text: string }[];
  sendNow?: boolean; // the owner's Send now: this answer goes without waiting for its review's other questions
  // a result's Result section (bridge inbox.py clean_result_report; the owner's report layout, 2026-11-28): the session's
  // parts, and the header the bridge measured from the run (runId, startedAt, seconds, at)
  report?: ResultReport;
  reviewId?: string; // a question asked on this result: listed inside the review card, answered and sent once
  status: "open" | "answered" | "delivering" | "delivered" | "closed" | "held" | "temp";
  temp?: { at: string } | null; // kept for later by the owner: stays in the inbox, never counted as waiting (setTemp)
  held?: { phase: string; at: string; from: string } | null; // on hold until the plan moves to phase (holdQuestions)
  unheld?: { phase: string; at: string; from: string; back: string }; // the bridge opened it again on that phase move
  closedWhy?: string; // why the bridge closed it, as shown on the card (a cancelled review closes its questions)
  verdict?: "done" | "failed" | null; // the owner's bare ok / approved / cancel on a review: status only, no run (2026-11-29)
  // s8 missed-expectation log (plan 6ac2e964): the owner's one line on what this result missed; record = its KB find
  missed?: { kind: MissedKind; text: string; at: string; record: string };
  createdAt: string;
  answer: { choice: string; text: string; at: string; note?: string } | null; // note: what the owner had written before Cancel
  deliveredAt?: string;
  deliveredVia?: "live" | "resume";
  waitReason?: "turn" | "app" | "upgrade" | "resources" | "round" | "copy" | "steps" | "heavy" | "server" | null; // why an answer has not reached the session yet (bridge runs.py)
  waitTurn?: WaitTurn | null; // the turn it waits for (bridge runs.py _wait_turn)
  commandId?: string; // the message run that carries the answer to the session
  force?: boolean;
  error?: string | null;
  via?: "hook"; // posted by the question hook from Claude Code's own question box
  multi?: boolean; // more than one option may be picked
  planId?: string; // the plan this question belongs to
  round?: number; // asked on this version of the plan (0: before v1)
  reopened?: boolean; // the owner changed an earlier answer: the session branches the plan
  history?: { choice: string; text: string; at: string }[]; // earlier answers, oldest first
  stepId?: string; // asked while this step of the plan was running
  resultId?: string; run?: number; // a result card's run of its step: one card per run (the owner, 2026-11-30; bridge inbox.py result)
  // the decision's pictures copied into the plan folder at the answer (bridge snapshot.py): option label -> copies;
  // changed: source files written after the answer; missing: source files not found
  snapshot?: { at: string; takenAt: string; files: Record<string, { before?: string; after?: string }>; changed: string[]; missing: string[];
    pointed?: { to: string; at: string; by: string } }; // the owner pointed the decision to another file
  // one batch: questions asked together show as one entry and are answered together (2026-11-07)
  batchId?: string; batchIndex?: number; batchSize?: number;
  draft?: { choice: string; text: string; at: string }; // your latest saved answer, used when the batch is sent
  // the session changed this one question in place after an ask back (bridge inbox.py redraw, 2026-11-13); old forms kept
  redrawn?: string; revisions?: { text: string; options: unknown[]; recommended: number | null; at: string }[];
  thread?: ThreadEntry[]; // your saved answers, your questions back and the session's replies, in order
  switch?: { to: PlanKind; commandId: string }; // a Q&A message asks to change the plan (bridge inbox.py ask_switch)
  // F12 (bridge inbox.py result / withdraw): one result per plan step, later ones edit it (earlier ones kept here, oldest
  // first); a session withdrew its moot question, with the reason
  version?: number; editedAt?: string;
  // cards written before 2026-12-19 carried their earlier versions here; the bridge moves them to their own records
  versions?: null;
  withdrawn?: { at: string; reason: string; by: string };
};

// A result card's earlier versions, each in its own records (bridge resultversions.py; the owner, 2026-12-19: "Log
// list, 5 per page", note "use the list but only load title, the body will load only when clicked"): the log row is
// read 5 at a time, newest first; its work only when the row is opened.
export type VersionHead = { id: string; itemId: string; n: number; at: string; title: string; status: string;
  verdict?: string | null; answer: { choice: string; text: string; at: string } | null };
export type VersionBody = { id: string; itemId: string; n: number; text: string; files?: string[] | null;
  changes?: { file: string; changed: string; check: string }[] | null };
export const VERSION_PAGE = 5;
export function useVersionLog(itemId: string, version: number) {
  const [rows, setRows] = useState<VersionHead[]>([]);
  const [last, setLast] = useState<QueryDocumentSnapshot | null>(null);
  const [loading, setLoading] = useState(false);
  const [done, setDone] = useState(version <= 1);
  const asked = useRef(0);
  const read = (from: QueryDocumentSnapshot | null, keep: VersionHead[]) => {
    const ask = ++asked.current;
    setLoading(true);
    const q = query(collection(db, "inboxVersions"), where("itemId", "==", itemId), orderBy("n", "desc"),
      ...(from ? [startAfter(from)] : []), limit(VERSION_PAGE));
    getDocs(q).then((s) => {
      if (ask !== asked.current) return; // a newer edit of the card started over
      setRows([...keep, ...s.docs.map((d) => d.data() as VersionHead)]);
      setLast(s.docs[s.docs.length - 1] ?? from);
      setDone(s.docs.length < VERSION_PAGE);
      setLoading(false);
    }, () => ask === asked.current && setLoading(false));
  };
  // a new version of the card: the log starts again from its newest page
  useEffect(() => {
    setRows([]); setLast(null); setDone(version <= 1);
    if (version > 1) read(null, []);
  }, [itemId, version]);
  const more = () => { if (!loading && !done) read(last, rows); };
  return { rows, more, loading, done };
}
export const readVersionBody = (id: string) =>
  getDoc(doc(db, "inboxVersionBodies", id)).then((s) => (s.exists() ? (s.data() as VersionBody) : null));

// Every option of a plan question carries one (the owner's words, 2026-11-03: "every choose will have an example").
export type Bench = { name: string; before: string; after: string; measured: boolean; source?: string };
// a session reply made after 2026-11-08 keeps only chars: its words are read from the session log on the PC (PcText)
export type ThreadEntry = { who: "owner" | "session"; kind: "answer" | "ask" | "reply" | "redraw"; choice?: string; text?: string; chars?: number; at: string };
export type Example =
  | { type: "visual"; svg: string; note?: string } // a drawing of the option
  | { type: "image"; before: string; after: string; note?: string }
  | { type: "code"; diff: string; bench: Bench[]; note?: string }
  | { type: "text"; draft: string; note?: string };

// A plan with rounds of questions (the owner's choice, 2026-11-01, "do 2"): versions in planVersions, questions in the
// inbox with planId and round.
export type Plan = {
  id: string; title: string; sessionId: string; machine: string; cwd: string; workType: string;
  firstTitle?: string; // the name the session gave, kept once the owner renames the plan (planName.ts)
  project?: string; // its project (bridge projects.py); none: the Settings default
  status: "open" | "done" | "closed" | "archived"; current: number; createdAt: string; updatedAt: string; closeNote?: string; // "done": the old word for closed; "archived": kept, in no report (bridge projects.py PLAN_ARCHIVED; the owner, 2026-12-29: "I'll have archive status from plan later so make the status")
  format?: number; // plan format number (bridge inbox.py PLAN_FORMAT); none: 1 with parts, else 0
  upgradedTo?: string; // the plan in the latest format this older plan moved to (bridge runs.py _upgrade_first)
  chosen?: number; // the version on the chosen line (default: the newest)
  kind?: "parts"; // a plan with six parts (plan from a session, 2026-11-03)
  source?: { sessionId: string; commandId: string; pagesDir: string; pages: { file: string; first: number; last: number }[] };
  forkOf?: { planId: string; title: string; version: number; resultId: string; stepId: string; run: number; copyId: string; goal: string; at: string }; // bridge forks.py
  activeStep?: string | null;
  phase?: Phase; // where the plan is (phases.ts); none = Explore
  reviseDue?: Record<string, { round: number; stepV: number; at: string }>; // B: steps whose revise is not posted yet
};
// The six parts, in the owner's order (2026-11-03): goal, summary, rules, lessons and how each was applied, leftover, steps.
export type Parts = {
  goal: string; summary: string;
  rules: { rule: string; source: string }[];
  lessons: { lesson: string; taughtBy: string; appliedIn: string }[];
  leftover: string[];
  // new: work the record does not hold. v, vSince (A, the owner 2026-11-25: "each step has a version and when any work
  // not change the step then the version is kept"): the bridge counts the changes of the step's text; vSince is the plan
  // version where this text began. None on versions made before A: v1.
  // needs (2026-11-30): the step ids that must be done first, proposed by the session (needs.ts).
  steps: { id: string; title: string; does: string; check: string; needs?: string[] | null; new?: boolean; optional?: boolean; v?: number; vSince?: number }[];
  cite?: string; // the owner's words the plan reads, in log order (2026-11-05); part 1 says what the plan is for
  board?: Board; // the plan's main look (bridge inbox.py clean_board; the owner's pick, 2026-11-16, "Product board, new fields")
};
// materials (the owner's words, 2026-11-17: "Add material section in report board, in this section only keep the latest
// version of each file/material and stories"; pick: the session writes the list; the bridge keeps the newest vN).
// from, out: the run that listed it and the runs that left it out (bridge branches.py; plan 765e20f1 s4).
export type Material = { name: string; kind: "story" | "material" | "file"; path?: string; note?: string; from?: string; out?: string[] };
// src (plan 44fc4979 s3, the owner's pick "Source field per line"): the source ids of What for and of each Idea line
export type Board = { whatFor: string; idea: string[]; product: { feature: string; steps: string[] }[]; materials?: Material[];
  src?: { whatFor?: string[]; idea?: string[][] };
  // s7 (plan 44fc4979), the owner's pick "By meaning" (rule B2): Idea over 4 lines in named sub-groups, in order
  ideaGroups?: { head: string; count: number }[];
  // s8 (plan 44fc4979), the owner's pick "A: step cards For / How / Result": per step what it is for and how it works,
  // written by the session with sources; the Result is read from the step's newest report on the page
  stepCards?: { step: string; for: string; action?: string; how: string; done?: string; missed?: string; src?: string[] }[];
  // s8 glossary (the owner's pick "C: Both (section + hover)"): every term the plan uses or makes, in its meaning here
  glossary?: { group?: string; term: string; means: string }[];
  // s6 restate check (plan 6ac2e964): the goal said back; gaps = the owner's quoted words it never covers (bridge restate.py)
  restate?: { text: string; quote: string; gaps: string[] } };
// The message kinds on a plan: four change it (a new plan version), Q&A never does; Action does the work asked and makes
// no version (step i11, the owner's words, 2026-11-16: "need action type to cover this case when I ask you to perform an action").
export type PlanKind = "qa" | "goal" | "step" | "rule" | "lesson" | "action";
export const PLAN_KINDS: [PlanKind, string][] = [
  ["qa", "Q&A"], ["goal", "Shift goal"], ["step", "Add step"], ["rule", "Change rule"], ["lesson", "Audit lesson"], ["action", "Action"],
];
// A step version: each report on a step, its state and the session's reply (no plan version).
export type PlanStep = {
  id: string; planId: string; stepId: string; state: "next" | "now" | "checking" | "done" | "failed"; updatedAt: string;
  resultId?: string | null; // the run's result the step shows (planResults, bridge results.py)
  chosenBy?: "owner" | null; // the owner chose that result (moves.py)
  versions: { n: number; state: string; reply: string; at: string; planVersion: number; report?: StepReport;
    by?: string; receiptBy?: "check" | "pictures" | "owner"; receipt?: Receipt; stepV?: number; resultId?: string }[]; // stepV: the step's v this round ran on
};
// F4, done needs a receipt (bridge stepcheck.py settle; the owner's picks 2026-11-13 "Check or checked pictures",
// 2026-11-19 "Done waits for its receipt"): what made a step done.
export type Receipt = { kind: "check" | "pictures" | "owner"; commit: string; at: string; runId: string;
  exit?: number; seconds?: number; command?: string; output?: string;
  overall?: string; set?: string; pictures?: string[]; marks?: { path: string; verdict: string; why: string }[]; note?: string;
  findings?: EvidenceFinding[] };
// The run report's fields (bridge inbox.py clean_result_report; the owner's pick, 2026-11-15: "A + exact report fields").
export type StepReport = {
  built?: string[];
  numbers?: { metric: string; before: string; after: string; how: string }[];
  tests?: { method: string; result: string }[];
  not_done?: { item: string; fix: string }[];
};
// madeBy: the answers that made this version, as they were then; parent: the version it grew from (a branch when older).
export type Decision = { id: string; title: string; choice: string; text: string };
export type PlanVersion = {
  id: string; planId: string; n: number; text: string; note: string; createdAt: string; parent?: number; madeBy?: Decision[];
  slim?: true; // only its display row is read so far (usePlanVersions first): number, note, date, phase, step ids and titles
  parts?: Parts; change?: { kind: PlanKind | "board"; message: string };
  phase?: Phase; phaseMove?: { from: Phase; to: Phase; order: string }; // phases.ts
  harness?: HarnessItem[]; // harness.ts: the list as it is in this version
  boardCheck?: BoardCheck; // s5: the auto rule check B1 to B10 the bridge ran on this version (boardrules.py)
  revise?: { after: string; round: number; stepV: number; why: string; result: string; changed: { id: string; from: number | null; to: number }[] };
};
// B, the revise after each step's result (the owner, 2026-11-25: "any work will change the plan and show it out, so the
// step in future will have the flexible the adjust due to previous step result"): one record per step round
// (planRevises/<plan>_<step>_r<round>, bridge inbox.py plan_revise); change "none" keeps every step's version.
export type PlanRevise = { id: string; planId: string; after: string; round: number; stepV: number; why: string; result: string;
  at: string; change: "none" | "steps"; planVersion: number; changed: { id: string; from: number | null; to: number }[] };
export function usePlanRevises(planId: string | undefined): PlanRevise[] {
  const [r, setR] = useState<PlanRevise[]>(NOT_READ);
  const active = useActive();
  useEffect(() => {
    if (!planId || !active) return;
    return onSnapshot(query(collection(db, "planRevises"), where("planId", "==", planId)), (s) =>
      (setR(s.docs.map((d) => d.data() as PlanRevise).sort((a, b) => a.at.localeCompare(b.at)))));
  }, [planId, active]);
  return r;
}
// s5 (plan 44fc4979): the owner's picks "Check all 10, B2/B4/B7 'waits s7'", "Save + red flag"
export type BoardRule = { id: string; name: string; kb: string; state: "pass" | "fail" | "waits for s7"; n: number; lines: string[]; note: string };
export type BoardCheck = { at: string; rules: BoardRule[]; pass: number; fail: number; wait: number };

// s7 (plan 44fc4979), rule B7 "Changes are marked", the owner's pick "Bridge, all devices": the board lines the owner
// saw at the last look, one record per plan (boardSeen/<plan id>), so phone and PC share it. A line is a key
// "part|text|state"; a line whose key the last look did not hold carries "changed".
export type BoardSeen = { id: string; planId: string; lines: string[]; version: number; at: string };
export function useBoardSeen(planId: string): { loaded: boolean; prev: BoardSeen | null } {
  const [got, setGot] = useState<{ id: string; prev: BoardSeen | null } | null>(null);
  const upKey = useUpKey();
  useEffect(() => {
    let live = true;
    getDocs(query(collection(db, "boardSeen"), where("planId", "==", planId))).then((s) => {
      if (live) setGot({ id: planId, prev: (s.docs[0]?.data() as BoardSeen) ?? null });
    }, () => live && setGot({ id: planId, prev: null }));
    return () => { live = false; };
  }, [planId, upKey]);
  return got?.id === planId ? { loaded: true, prev: got.prev } : { loaded: false, prev: null };
}
export const saveBoardSeen = (planId: string, version: number, lines: string[]) =>
  setDoc(doc(db, "boardSeen", planId), { id: planId, planId, lines, version, at: new Date().toISOString() });

export type Machine = {
  name: string;
  windowDays: number;
  sessions: number;
  syncedAt: string;
  folders?: { workType: string; path: string }[];
  // what the machine's bridge publishes (status.py publish_state); localModels: its Ollama models (plan 1c08f4c2 s3);
  // a model's score comes from the gate task set (s6) when it has one
  avatar?: { localModels?: { server: string; error: string | null; models: LocalModel[] }; providers?: Providers };
  seenAt?: string; // the bridge's heartbeat (status.py publish): online while under BRIDGE_LIVE_S old
};
// What a bridge says it can run (status.py providers): each provider on or off with why, and its own models (the owner,
// 2026-12-09: "I want the bridge and the list will be auto discovery as each bridge available work"; "A: each bridge
// publishes its list"). No list is kept on the page.
export type ProviderName = "local" | "claude" | "cloud";
export type ProvModel = LocalModel & { efforts?: string[] | null; server?: "ollama" | "vllm"; contextLength?: number };
export type Provider = { ok: boolean; why: string; models?: ProvModel[] };
export type Providers = Partial<Record<ProviderName, Provider>>;
export const BRIDGE_LIVE_S = 420; // status.py MACHINE_LIVE_SECONDS: keepalive + 2 rounds
export type LocalModel = { name: string; sizeBytes?: number; params?: string; quant?: string; score?: { pass: number; runs: number; tokensPerSec?: number; at?: string } };

export type Run = {
  id: string;
  machine: string;
  folder?: string;
  prompt?: string;
  target?: string;
  cwd?: string;
  status: "new" | "waiting" | "running" | "stopping" | "done" | "stopped" | "failed" | "lost" | "cancelled" | "paused";
  action: "start" | "stop" | "ask_run" | "coordinator" | "job_clear" | "job_stop" | "message" | "check" | "plan" | "approve_generated" | "continue" | "auto_continue" | "add_root" | "search" | "local" | "phase" | "personal";
  // plan 1c08f4c2 s3/s4 local run (bridge localrun.py): this machine's Ollama; tokens, never dollars (s5: "$0")
  files?: string[]; promptTokens?: number | null; outputTokens?: number | null; tokensPerSec?: number | null; loadMs?: number | null;
  numCtx?: number | null; stoppedOnRepeat?: boolean; context?: { name: string; chars: number; sent: number; chunks: string | null }[];
  // s9 search (bridge search.py): Gemini Flash + Google Search; the time to the first streamed text, the source links
  engine?: string; firstTokenMs?: number | null; totalMs?: number | null; sources?: { title: string; url: string }[];
  pausedUntilAt?: string | null; // a run paused by the usage limit: the reset time the bridge read from claude's message
  autoContinue?: boolean; // continues by itself at the reset (bridge runs.py _pause, _auto_continue)
  autoBy?: "default" | "last" | "owner" | null; // every paused run by default ("last": a run paused before 2026-12-26), or the owner's pick
  continuedBy?: string; // the run that does this one's leftover work
  continueOf?: string; // the paused run this one continues
  moved?: { from: string; to: string }[]; // approve_generated: the approved files, where they went
  kind?: PlanKind; // a message on a plan
  planId?: string;
  role?: "PO" | "Leader" | "Dev" | "DBA" | "QA"; // a big job part's run: the role its manager gave (bridge bigjob.py)
  bigJob?: string;
  inboxId?: string; // an answer delivered as a message (bridge deliver.py)
  answerStep?: string; // that answer's question was on this step (2026-11-15: "v7 data + code fix")
  sourceSessionId?: string; // plan from a session: the session it reads
  stage?: string; // plan from a session: where the reading is
  pausedUntil?: string | null; // plan from a session stopped by the usage limit: when it resets
  reused?: number; // plan from a session: pages whose notes came from an earlier run
  ownerText?: string;
  stepId?: string; // a Run step message, or a message asked on one step (Ask, Change, Quote on the step)
  part?: string; // a message asked on one part of the plan (Ask or Quote on its header, or selected words in it)
  planCheck?: boolean; // sent by the plan's Check button (planCheck.ts)
  generate?: { kinds: Kind[]; formats?: Format[]; base?: Base; note?: string }; // the owner's Generate order (planCheck.ts)
  phaseOrder?: boolean; // the owner's order to move the plan's phase (phases.ts)
  phase?: string; // a phase order: the phase it asks for
  quotes?: { checked: number; marked: number }; // plan from a session: quotes in the notes not found on their page
  waitReason?: "turn" | "app" | "upgrade" | "resources" | "round" | "copy" | "steps" | "heavy" | "server";
  waitTurn?: WaitTurn | null; sendNow?: boolean; sendNowAt?: string; // the turn it waits for; the owner's Send now (bridge runs.py)
  // beside steps (bridge beside.py): the tick, the steps it ran beside, the files both wrote, its BESIDE-WAIT and send again
  beside?: boolean; besideSteps?: string[]; besideOverlap?: { file: string; stepId?: string }[]; besideWrote?: number;
  besideWait?: string; besideAgain?: string; besideOf?: string; besideAfter?: string[];
  // F10: the readings under their limits when the run waits (bridge runs.py _resources_wait), each with its number
  resources?: { low?: string[]; at?: string; startedAfter?: string; error?: string };
  upgradeId?: string; upgradedFrom?: string; // a message on an older plan waits while the plan moves to the latest format
  // the archiver (bridge archiver.py, 2026-11-06): asked, archived, unarchiving, done, refused, unarchive failed
  archive?: string; archiveNote?: string | null;
  force?: boolean;
  permissionMode?: RunMode; // the setting the bridge read when this run went
  tel?: Tel; // the run's own numbers, written by the bridge when it ends (telemetry.ts; bridge runs.py run_tel)
  model?: string; effort?: string; // what the run went with: its own choice, else the setting in meta/runs (RunWith)
  family?: Family; familyAsked?: { model?: string; effort?: string }; // the thread it keeps (bridge family.py)
  noSession?: boolean; // a one-off start: its session is never saved, so no messages can follow
  freshFrom?: string; contextTokens?: number; // the message went to a fresh session with a handoff from this one (handoff.py)
  // KB first (plan bf73af63 F1, bridge records.py gate_for_run): the records the run was given and the ones its report cited
  kb?: { given: string[]; cited?: string[]; how?: string; error?: string };
  // F2: the session's headline (inbox tool headline): now, next; done/total and pct, eta for heavy work; at = when set
  // by "bridge": set by the bridge itself (autohead.py): the task at the start, then each step's line with the step and file counts
  headline?: { now: string; next?: string; done?: number; total?: number; pct?: number; eta?: string; at: string; by?: string; task?: string; step?: number; files?: number };
  // bridge stuck.py: the last 8 fast-track lines kept when the run ends (the owner, 2026-12-09: "Keep the last 8 lines")
  track?: { n: number; files: number; last: { text: string; kind: string; at: string }[] };
  // F11 run end guard (bridge endguard.py): the last reply's promise lines ("I will ..."), or a Run step with no step
  // report this run (the owner's pick 2026-11-19 "No report this run")
  endGuard?: { promise?: string[]; openStep?: string; error?: string; at: string };
  // F13: a tool call open over the limit (meta/runs stuckMinutes, default 5); returnedAt once it came back
  stuckCall?: { tool: string; input: string; since: string; minutes: number; limit: number; at: string; pushed?: number; returnedAt?: string };
  rulesAt?: Record<string, number>; rulesChanged?: string[]; // F3: each rule record's version this run ran under
  // "Check now": what the bridge's wait rule saw for the session (bridge runs.py session_status)
  check?: { turn: boolean; lastFrom: string; open: boolean | null; openSince: string | null; openIn: "app" | "terminal" | null };
  // s5 Personal (plan 320158045dcd43998eaf; bridge personal.py): started or sent from Personal, or a continue of a personal
  // session; forkSession: the thread's Fork (a new session from a copy of this one), forkOf: the session it came from
  personal?: boolean; forkSession?: boolean; forkOf?: string;
  createdAt: string;
  sessionId?: string;
  workType?: string;
  startedAt?: string;
  endedAt?: string;
  result?: string;
  costUsd?: number;
  subagents?: number; // the agents the run started (subagents, the leader's reporters), counted at its end (bridge subagents.py)
  agentsAtWork?: number; // its turn ended while this many of its agents still work (bridge agentswork.py, agentsAtWork/<box>)
  error?: string;
};

// A list not read yet. It looks empty, so anything that says "none" checks isRead first (the owner, 2026-12-01: a plan
// "loaded as empty and new plan").
export const NOT_READ: never[] = [];
export const isRead = (rows: unknown[] | null | undefined) => !!rows && rows !== NOT_READ;
// The names of what is not read yet, in order; empty: all read.
export const notRead = (what: Record<string, unknown>): string[] =>
  Object.keys(what).filter((k) => what[k] == null || what[k] === false || what[k] === NOT_READ);

// Every listener counts the documents it receives by name (pageReads.ts sends them to the bridge's counter) and runs
// only while the tab is active (the owner's words, 2026-11-12: "Page listeners only while their tab is open").
function useCollection<T>(key: string, ...constraints: QueryConstraint[]): T[] | null {
  const [rows, setRows] = useState<T[] | null>(null);
  const active = useActive();
  const name = key.split("@")[0]; // "usage@14": the collection, then a tag that makes the query re-open when it changes
  useEffect(() => {
    if (!active) return;
    return onSnapshot(query(collection(db, name), ...constraints), (s) => (setRows(s.docs.map((d) => d.data() as T))));
  }, [key, active]);
  return rows;
}

// Sessions active in the last 5 days only, unless the owner asks for older ones: older threads cost no reads until then
// (the owner's words, 2026-11-01: "the thread with no active message more than 5 days need a collapse or hide state so
// no read consume in there").
export const RECENT_DAYS = 1; // the owner's words, 2026-11-13: "session is 1 day display and the rest is hidden inside show more"
export const PAGE = 10; // the first display and every Show more: 10 documents at most

// Every list shows the newest first (the owner's words, 2026-11-14: "I want ordering from latest to older from every
// where listing session or messages"). By time, not by text, so "...Z" and "...+00:00" dates compare right.
const timeOf = (v: unknown) => (typeof v === "string" ? Date.parse(v) || 0 : typeof v === "number" ? v : 0);
export const newestFirst = <T extends { id: string }>(rows: T[], field: keyof T & string): T[] =>
  [...rows].sort((a, b) => timeOf(b[field]) - timeOf(a[field]) || (a.id < b.id ? 1 : a.id > b.id ? -1 : 0));
const rowSnap = (name: string, row: { id: string }): QueryDocumentSnapshot =>
  ({ id: row.id, data: () => row as unknown as Record<string, unknown>, exists: () => true, ref: doc(null, name, row.id) });

// Older rows behind Show more: one-shot reads, PAGE at a time, never a listener (the owner's words, 2026-11-13).
export type Pager<T> = { rows: T[]; patch: (row: T) => void; more: () => void; loading: boolean; done: boolean; pages: number };
// seed: the rows the live list shows now, when it has the same order (sessions by lastAt, plans by updatedAt). The first
// Show more keeps them and reads after the last one, so it never repeats the newest rows and a row that later drops out
// of the live list stays shown (the owner's pick, 2026-11-14: "All lists newest first").
export function usePager<T extends { id: string }>(name: string, orderField: string, seed?: T[] | null, on = true, ...constraints: QueryConstraint[]): Pager<T> {
  const seedNow = useRef(seed);
  seedNow.current = seed;
  const [rows, setRows] = useState<T[]>([]);
  const [last, setLast] = useState<QueryDocumentSnapshot | null>(null);
  const [loading, setLoading] = useState(false);
  const [done, setDone] = useState(false);
  const [pages, setPages] = useState(0);
  const more = () => {
    if (loading || done || !on) return;
    setLoading(true);
    const seeded = !last && pages === 0 ? newestFirst(seedNow.current ?? [], orderField as keyof T & string) : [];
    const from = last ?? (seeded.length ? rowSnap(name, seeded[seeded.length - 1]) : null);
    const q = query(collection(db, name), ...constraints, orderBy(orderField, "desc"), ...(from ? [startAfter(from)] : []), limit(PAGE));
    getDocs(q).then((s) => {
      setRows((r) => [...r, ...seeded, ...s.docs.map((d) => d.data() as T)]);
      setLast(s.docs[s.docs.length - 1] ?? from);
      setDone(s.docs.length < PAGE);
      setPages((p) => p + 1);
      setLoading(false);
    }, () => setLoading(false));
  };
  const patch = (row: T) => setRows((r) => r.map((x) => (x.id === row.id ? row : x)));
  useUpKey(); // drawn again when a bridge goes off or comes back
  return { rows: rows.filter((r) => !isGone(name, r.id)), patch, more, loading, done, pages };
}
// A row that leaves the live list (a cancelled review that closed) is read once more, so the copy Show more read earlier
// never shows its old state again (the owner, 2026-11-29: "the status is not changed and the message is not became old").
export const leftLive = (before: string[], live: { id: string }[], rows: { id: string }[]) =>
  before.filter((id) => !live.some((r) => r.id === id) && rows.some((r) => r.id === id));
export function useLeft<T extends { id: string }>(pager: Pager<T>, live: T[] | null, name: string) {
  const before = useRef<string[]>([]);
  useEffect(() => {
    if (!live) return;
    for (const id of leftLive(before.current, live, pager.rows))
      getDoc(doc(db, name, id)).then((s) => {
        if (s.exists()) pager.patch(s.data() as T);
      }, () => undefined);
    before.current = live.map((r) => r.id);
  }, [live]);
}
export function useSessions(older: boolean): Session[] | null {
  const [rows, setRows] = useState<Session[] | null>(null);
  const active = useActive();
  useEffect(() => {
    if (!active) return;
    const since = new Date(Date.now() - RECENT_DAYS * 86400000).toISOString();
    const q = older
      ? query(collection(db, "sessions"), orderBy("lastAt", "desc"), limit(PAGE))
      : query(collection(db, "sessions"), where("lastAt", ">=", since), orderBy("lastAt", "desc"), limit(PAGE));
    return onSnapshot(q, (s) => (setRows(s.docs.map((d) => d.data() as Session))));
  }, [older, active]);
  return rows;
}
// every synced day, oldest to newest on the chart (the owner's words, 2026-11-08: "all spend type with full history")
// days: 1 = today only (one read), N = the last N days, 0 = every synced day (the owner's words, 2026-11-13:
// "spend default is today"; 2026-11-08: "all spend type with full history" stays as the "all" choice)
export const useUsage = (days = 1) => {
  const since = days > 0 ? new Date(Date.now() - (days - 1) * 86400000).toLocaleDateString("en-CA") : "";
  return useCollection<Usage>(`usage@${days}`, ...(since ? [where("day", ">=", since)] : []), orderBy("day", "desc"));
};
export const useWorkTypes = () => useCollection<WorkType>("workTypes");
export const useMachines = () => useCollection<Machine>("machines");
export const usePlans = () => useCollection<Plan>("plans", orderBy("updatedAt", "desc"), limit(PAGE));
// The Office (plan 0fc31c73): projects are the town's buildings, every plan a floor (the owner, 2026-12-16: "each building
// is a project, each floor is a plan"); the town reads all plans, the approved results, every step's states and the check
// runs once, so its XP follows the Office XP rules (office.ts xpAt) on every floor.
export const useAllPlans = () => useCollection<Plan>("plans@all");
export const useResultItems = () => useCollection<InboxItem>("inbox@results", where("kind", "==", "result"));
export const useAllSteps = () => useCollection<PlanStep>("planSteps@all");
export const useCheckRuns = () => useCollection<Run>("commands@checks", where("action", "in", ["evidence", "step_check", "check"]));
// A role given by a tap on the Office floor (s9: "changeable by a tap"): one row per session, it wins over the role the
// lead gave and over the role read from the job
export type OfficeRole = { id: string; role: NonNullable<Run["role"]>; at: string };
export const useOfficeRoles = () => useCollection<OfficeRole>("officeRoles");
export const setOfficeRole = (sessionId: string, role: OfficeRole["role"]) =>
  setDoc(doc(db, "officeRoles", sessionId), { id: sessionId, role, at: new Date().toISOString() });
// The plan a link or a click names, read by its id: it may be behind Show more plans, or drop out of the newest ten while
// it is open (the owner, 2026-12-01: "fix now"). undefined: not read yet; null: no bridge that answers has it.
export function usePlan(id: string | null): Plan | null | undefined {
  const [got, setGot] = useState<{ id: string; plan: Plan | null } | null>(null);
  const active = useActive();
  useEffect(() => {
    if (!id || !active) return;
    return onSnapshot(doc(db, "plans", id), (s) => setGot({ id, plan: (s.data() as Plan) ?? null }));
  }, [id, active]);
  return got && got.id === id ? got.plan : undefined;
}
// the plan the Plans tab shows: the one picked, never another one in its place; none picked, or hidden by the work type: the first
export function planToShow(shown: Plan[], picked: string | null, read: Plan | null | undefined): Plan | "reading" | "missing" | undefined {
  const p = shown.find((x) => x.id === picked);
  if (p || !picked) return p ?? shown[0];
  return read === undefined ? "reading" : read === null ? "missing" : shown[0];
}
// the plan page's own questions and runs, scoped to that plan (bounded by the plan, read only while it is open)
export const usePlanInbox = (planId: string | undefined) => useScoped<InboxItem>("inbox", "planId", planId);
export const usePlanRuns = (planId: string | undefined) => useScoped<Run>("commands", "planId", planId);
function useScoped<T>(name: string, field: string, value: string | undefined): T[] {
  const [got, setGot] = useState<{ value: string; rows: T[] } | null>(null);
  const active = useActive();
  useEffect(() => {
    if (!value || !active) return;
    return onSnapshot(query(collection(db, name), where(field, "==", value)), (s) => setGot({ value, rows: s.docs.map((d) => d.data() as T) }));
  }, [name, field, value, active]);
  return got && got.value === value ? got.rows : NOT_READ;
}

// One plan's versions, read only while its page is open. Sorted here, so the query needs no composite index.
// first (the plan page; the owner, 2026-12-24: "make it read the display rows first"): the version numbers the page shows
// at once. Then the display rows of every version (the bridge's look_show: number, parent, note, date, phase, step ids
// and titles; measured 6 ms and 130 KB for 63 versions against 12 MB whole) and the whole record of the first ones,
// of the newest and of their parents are read at once, and the page opens on them; every other version is marked slim
// until the whole read below arrives and replaces them all. A view that shows the body of a slim version shows
// "Loading" for it, never an empty version. A bridge that does not know pick answers whole: the same page, no gain.
const VERSION_ROW = ["id", "planId", "n", "parent", "note", "createdAt", "phase", "parts.steps.id", "parts.steps.title"];
export async function versionsFirst(planId: string, first: number[]): Promise<PlanVersion[]> {
  const got = await getDocs(picked(query(collection(db, "planVersions"), where("planId", "==", planId)), VERSION_ROW));
  const rows = got.docs.map((d) => d.data() as PlanVersion);
  if (rows.some((r) => typeof r.text === "string")) return rows.map(withFullParts).sort((a, b) => a.n - b.n); // whole already
  const newest = rows.filter((r) => r.parts).sort((a, b) => b.n - a.n)[0]?.n;
  const want = new Set<number>();
  for (const n of [...first, newest]) {
    const r = rows.find((x) => x.n === n);
    if (!r) continue;
    want.add(r.n);
    const parent = r.parent ?? r.n - 1;
    if (rows.some((x) => x.n === parent)) want.add(parent);
  }
  const whole = new Map<number, PlanVersion>();
  await Promise.all([...want].map(async (n) => {
    const s = await getDoc(doc(db, "planVersions", `${planId}_v${n}`));
    if (s.exists()) whole.set(n, s.data() as PlanVersion);
  }));
  if ([...want].some((n) => !whole.has(n))) throw new Error("a version the page needs was not read"); // wait for the whole read
  return rows.map((r) => withFullParts(whole.get(r.n) ?? { ...r, text: "", slim: true as const })).sort((a, b) => a.n - b.n);
}
export function usePlanVersions(planId: string | undefined, first?: (number | undefined)[]): PlanVersion[] | null {
  const [rows, setRows] = useState<PlanVersion[] | null>(null);
  const [early, setEarly] = useState<{ plan: string; rows: PlanVersion[] } | null>(null);
  const active = useActive();
  const firstKey = first ? first.filter((n) => n !== undefined).join(",") : null;
  useEffect(() => {
    if (!planId || !active || firstKey === null) return;
    let gone = false;
    versionsFirst(planId, firstKey.split(",").filter(Boolean).map(Number)).then((r) => { if (!gone) setEarly({ plan: planId, rows: r }); }, () => undefined);
    return () => { gone = true; };
  }, [planId, active, firstKey]);
  useEffect(() => {
    if (!planId) return setRows(null);
    if (!active) return;
    return onSnapshot(query(collection(db, "planVersions"), where("planId", "==", planId)), (s) =>
      (setRows(s.docs.map((d) => withFullParts(d.data() as PlanVersion)).sort((a, b) => a.n - b.n))),
    );
  }, [planId, active]);
  return rows ?? (early && early.plan === planId ? early.rows : null);
}
// The steps of a plan's current version only (the building view: one row per floor, its step titles), not every version.
// Read by the version's own id (planVersions/<plan>_v<n>, the id the bridge writes): the bridge finds one record by its
// key, where a search by planId and n read every version of every plan (measured 2026-12-24: 402 versions, 27 MB,
// 0.21 s a search, 4.2 s for the 22 floors of one house; by id the 22 take 0.08 s). Reads asked at the same moment go
// as one call (fs.ts getFrom). What was read stays for the page's life, so a house opened again shows its floors at
// once while the listener reads it again. The owner, 2026-12-24: "current reading floor is too long, check how it is
// running now and optimize loading phase".
// One listener per version however many parts of the screen show it (the floor's row, its group count, the Start sheet).
type VersionSteps = { id: string; title: string }[];
const STEP_PICK = ["parts.steps.id", "parts.steps.title"];
const stepsRead = new Map<string, VersionSteps>();
const stepsLive = new Map<string, { fns: Set<(rows: VersionSteps) => void>; off: () => void }>();
function watchSteps(key: string, planId: string, n: number, fn: (rows: VersionSteps) => void): () => void {
  let w = stepsLive.get(key);
  if (!w) {
    const fns = new Set<(rows: VersionSteps) => void>();
    // only the step ids and titles are asked for (STEP_PICK): the rows need no more, a whole version is up to 289 KB
    const off = onSnapshot(picked(doc(db, "planVersions", `${planId}_v${n}`), STEP_PICK), (s) => {
      const v = s.data() as PlanVersion | undefined;
      const rows = (v?.parts?.steps ?? []).map((x) => ({ id: x.id, title: x.title }));
      stepsRead.set(key, rows);
      fns.forEach((f) => f(rows));
    });
    stepsLive.set(key, (w = { fns, off }));
  }
  const mine = w;
  mine.fns.add(fn);
  return () => {
    mine.fns.delete(fn);
    if (!mine.fns.size && stepsLive.get(key) === mine) {
      stepsLive.delete(key);
      mine.off();
    }
  };
}
export function useVersionSteps(planId: string | undefined, n: number | undefined): VersionSteps | null {
  const key = `${planId}:${n}`;
  const [got, setGot] = useState<{ key: string; rows: VersionSteps } | null>(null);
  const active = useActive();
  useEffect(() => {
    if (!planId || n === undefined || !active) return;
    return watchSteps(key, planId, n, (rows) => setGot({ key, rows }));
  }, [planId, n, active]);
  return got && got.key === key ? got.rows : stepsRead.get(key) ?? null;
}
// A version written with only some parts (the SIM office plans hold only steps, 2026-12-10) gets the missing lists and
// texts as empty, so no part view reads an undefined list.
export function withFullParts(v: PlanVersion): PlanVersion {
  if (!v.parts) return v;
  const p = v.parts;
  return { ...v, parts: { ...p, goal: p.goal ?? "", summary: p.summary ?? "", rules: p.rules ?? [], lessons: p.lessons ?? [],
    leftover: p.leftover ?? [], steps: p.steps ?? [] } };
}
// only the items still open, answered or being delivered; the rest behind Show more (usePager)
export const INBOX_LIVE = ["open", "answered", "delivering", "temp"];
// The owner, 2026-12-01: "question để trong review cha đi chứ tại sao lại hide luôn cả review chưa done vậy?": the
// newest PAGE, plus every open item, every review not done and the review of every question shown, however old. A
// question whose review is not loaded would be listed as its own message (Inbox.tsx inReview).
export function inboxShown(live: InboxItem[]): InboxItem[] {
  const top = new Set(newestFirst(live, "createdAt").slice(0, PAGE).map((i) => i.id));
  return live.filter((i) => top.has(i.id) || i.status === "open" || i.status === "temp" || i.kind === "result");
}
// the reviews of the questions shown that are not in rows (already delivered or closed): read by id
export const missingParents = (rows: InboxItem[]): string[] =>
  [...new Set(rows.map((i) => i.reviewId ?? "").filter((id) => id && !rows.some((r) => r.id === id)))].sort();
export function useInbox(): InboxItem[] | null {
  const live = useCollection<InboxItem>("inbox", where("status", "in", INBOX_LIVE), orderBy("createdAt", "desc"));
  const rows = useMemo(() => live && inboxShown(live), [live]);
  const need = missingParents(rows ?? []);
  const parents = useCollection<InboxItem>(`inbox@${need.join(",")}`, where("id", "in", need));
  return useMemo(() => rows && [...rows, ...(parents ?? []).filter((p) => !rows.some((r) => r.id === p.id))], [rows, parents]);
}

// The owner's answer. The session picks it up live, or the bridge resumes the session if it has closed.
export const answerItem = (id: string, choice: string, text: string) =>
  updateDoc(doc(db, "inbox", id), { status: "answered", answer: { choice, text, at: new Date().toISOString() }, error: null });
// A batch (the owner's words, 2026-11-07: "I want to see the stored answers that I answered and can change them before
// the last question is answered and the choices will only use my latest choice without drift and I can review them
// back as the thread in inbox"). Saving keeps your latest answer as the draft and adds it to the thread; when every
// question of the batch has a draft, all are sent at once, each with its latest draft.
// send = false (the phone, step i7, the owner's pick "Send at the end"): the answer is saved and the batch waits for
// sendBatch, so a wrong last tap never sends.
export async function saveDraft(item: InboxItem, batch: InboxItem[], choice: string, text: string, send = true) {
  const at = new Date().toISOString();
  const draft = { choice, text, at };
  await updateDoc(doc(db, "inbox", item.id), {
    draft, thread: [...(item.thread ?? []), { who: "owner", kind: "answer", choice, text, at }],
  });
  if (!send) return;
  const drafts = new Map(batch.map((q) => [q.id, q.id === item.id ? draft : q.draft]));
  if (batch.every((q) => q.status !== "open" || drafts.get(q.id)))
    for (const q of batch.filter((x) => x.status === "open"))
      await answerItem(q.id, drafts.get(q.id)!.choice, drafts.get(q.id)!.text);
}
// The phone's Send: every open question of the batch goes with its latest saved answer; refused while one has none.
export async function sendBatch(batch: InboxItem[]) {
  const open = batch.filter((q) => q.status === "open");
  if (open.some((q) => !q.draft)) throw new Error("Save an answer for every question first.");
  for (const q of open) await answerItem(q.id, q.draft!.choice, q.draft!.text);
}
// Ask back before answering: the session replies in the thread; it never answers for you.
export const askBack = (item: InboxItem, text: string) =>
  updateDoc(doc(db, "inbox", item.id), {
    thread: [...(item.thread ?? []), { who: "owner", kind: "ask", text, at: new Date().toISOString() }],
  });
// The questions of a batch, in the order asked (a single question is a batch of one).
export const batchOf = (item: InboxItem, items: InboxItem[]) =>
  item.batchId ? items.filter((i) => i.batchId === item.batchId).sort((a, b) => (a.batchIndex ?? 0) - (b.batchIndex ?? 0)) : [item];
// Reopen an answer in a plan: the old answer goes to history, and the session gets the new one with the round to
// branch from (live, or by resume).
export const reopenItem = (item: InboxItem, choice: string, text: string) =>
  updateDoc(doc(db, "inbox", item.id), {
    status: "answered", reopened: true, error: null,
    history: [...(item.history ?? []), ...(item.answer ? [item.answer] : [])],
    answer: { choice, text, at: new Date().toISOString() },
  });
// The owner, 2026-12-13: "close the inbox message and the question along with it will be on hold" (for later phases,
// shown back when the plan goes on). The message closes; its open questions wait as "held" for the phase picked, not
// waiting and never delivered; the bridge opens them again when the plan moves to that phase (inbox.py release_held).
// A review already answered keeps its answer and is not closed here: with no open question left it goes to the session.
export async function holdQuestions(item: InboxItem, qs: InboxItem[], phase: string) {
  const at = new Date().toISOString();
  for (const q of qs.filter((x) => x.status === "open"))
    await updateDoc(doc(db, "inbox", q.id), { status: "held", held: { phase, at, from: item.id }, waitReason: null });
  if (item.kind !== "question" && item.status === "open")
    await updateDoc(doc(db, "inbox", item.id), { status: "closed", closedWhy: `its questions are held for the ${phase} phase`, waitReason: null });
}
// The owner's "Bring back now" (2026-12-14): one held question waits for the owner again at once, without the phase move.
export const unholdQuestion = (q: InboxItem) =>
  updateDoc(doc(db, "inbox", q.id), { status: "open", held: null, unheld: { ...q.held!, back: new Date().toISOString() } });
// The owner, 2026-12-15: "the inbox need a status change as temp, so the inbox message still there and no count for
// them, the purpose is I want to keep the inbox message for later process". Temp moves the message, its batch and the
// open questions of its review from open to "temp": still listed, never waiting, so no count, no delivery, and the bridge
// tells a waiting session to stop (inbox.py TEMP). back = true returns them to open, waiting for the owner again.
export const tempGroup = (item: InboxItem, items: InboxItem[]) => {
  const ids = new Set([item.id, ...batchOf(item, items).map((q) => q.id),
    ...items.filter((q) => q.kind === "question" && q.reviewId === item.id).map((q) => q.id)]);
  return items.some((i) => i.id === item.id) ? items.filter((i) => ids.has(i.id)) : [item];
};
export async function setTemp(item: InboxItem, items: InboxItem[], back = false) {
  const at = new Date().toISOString();
  for (const q of tempGroup(item, items).filter((x) => x.status === (back ? "temp" : "open") && !x.withdrawn))
    await updateDoc(doc(db, "inbox", q.id), back ? { status: "open", temp: null } : { status: "temp", temp: { at }, waitReason: null });
}
// every held question (few): the plan board counts them per plan
export const useHeld = () => useCollection<InboxItem>("inbox@held", where("status", "==", "held"));
// Close or reopen a plan: only the owner, on the page (2026-11-09, choice "Only you"). Closed is a label; nothing on
// the plan stops ("make the close plan is just a status ... no blocking my action").
// Archived (the owner, 2026-12-29: "make a button for plan page"): also a label, set here; an archived plan is in no
// report and gets no reporter (bridge projects.py PLAN_ARCHIVED). Open takes it out of the archive.
export const setPlanStatus = (planId: string, status: "open" | "closed" | "archived") =>
  updateDoc(doc(db, "plans", planId), { status, updatedAt: new Date().toISOString() });
export const isArchived = (p: Pick<Plan, "status">) => p.status === "archived";
export const statusWord = (p: Pick<Plan, "status">) => (isArchived(p) ? "Archived" : p.status !== "open" ? "Closed" : "Open");
// Rename a plan: only the owner, on the page (planName.ts renameFields)
export const renamePlan = (planId: string, fields: { title: string; firstTitle: string }) => updateDoc(doc(db, "plans", planId), fields);
export const isClosed = (p: Pick<Plan, "status">) => p.status !== "open";
export const chooseVersion = (planId: string, n: number) => updateDoc(doc(db, "plans", planId), { chosen: n });
// only the runs going now; the rest behind Show more (usePager)
// F13 limit choices, minutes (the owner's pick 2026-11-23: "Settable, default 5")
export const STUCK_MINUTES = [2, 3, 5, 10, 15, 30];
export const RUN_LIVE = ["new", "waiting", "running", "stopping", "paused"];
// newest first, so the 10 kept are the newest (before: no order, the oldest 10 came back)
export const useRuns = () => useCollection<Run>("commands", where("status", "in", RUN_LIVE), orderBy("createdAt", "desc"), limit(PAGE));
// Runs whose turn ended while their agents still work (the owner, 2026-12-30: "the run is out of running list so how
// can I know what is going on if I'm not read the results?"; his pick "A. All 3 fixes"). Each box's bridge keeps
// agentsAtWork/<box> (agentswork.py): every such run with the fields of its row and agentsAtWork, the count at work now.
// A run leaves it once its last agent ended (done, or stopped when its session's process ended).
type AtWorkDoc = { id: string; machine?: string; runs?: Record<string, Run> };
export function useAgentsAtWork(): Run[] {
  const docs = useCollection<AtWorkDoc>("agentsAtWork");
  return useMemo(() => (docs ?? []).flatMap((d) => Object.values(d.runs ?? {}).map((r) => ({ ...r, machine: r.machine ?? d.machine ?? d.id })))
    .filter((r) => (r.agentsAtWork ?? 0) > 0).sort((a, b) => (b.createdAt ?? "").localeCompare(a.createdAt ?? "")), [docs]);
}
/** A run counts as going: in its turn, or its turn ended while its agents still work. */
export const runGoing = (r: Run) => RUN_LIVE.includes(r.status) || (r.agentsAtWork ?? 0) > 0;
/** The runs going now: the live runs, then each ended run whose agents still work (its row marked agentsAtWork). */
export const withAtWork = (live: Run[] | null | undefined, atWork: Run[]): Run[] => {
  const have = new Set((live ?? []).map((r) => r.id));
  return [...(live ?? []), ...atWork.filter((r) => !have.has(r.id))];
};
// F9 detached long jobs (bridge jobs.py): started by a session with job_start, they run outside it; the bridge keeps
// jobs/<id> from each job's folder (progress.json beat, done.json marker). Newest first.
export type Job = {
  id: string; name: string; command: string; cwd: string; startedAt: string; expectMinutes?: number;
  state: "starting" | "running" | "done" | "failed" | "lost" | "stopped"; beatAt?: string; seenAt?: string; endedAt?: string;
  exit?: number | null; seconds?: number; lines?: number; lastLine?: string;
  report?: { done?: number; total?: number; pct?: number; note?: string } | null;
  out?: string; progress?: string; doneMarker?: string; sessionId?: string; runId?: string | null;
  planId?: string | null; stepId?: string | null; machine?: string; runnerPid?: number;
  // the box the job's work really runs on, when another (job_start target_box; the owner, 2026-12-03, "A + C")
  targetBox?: string; targetWhat?: string;
};
export const useJobs = () => useCollection<Job>("jobs", orderBy("startedAt", "desc"), limit(PAGE));

// s123 (plan b903c5db; the owner, 2026-12-03: "gọi qua dashboard/hayaku và tôi cần thấy cách control lần gọi cũng như
// session các thứ"; picks "B: Anh mở một phiên chơi có trần", "Phiên theo user, Claude chỉ cho anh"): a game's Claude
// calls run inside a session the owner opens here, with a calls cap, a minutes cap and Stop; the bridge (playcalls.py)
// takes a slot before each call, refuses every other player, and writes one playCalls line per call (local ones too).
export type PlaySession = {
  id: string; player: string; state: "open" | "stopped" | "ended"; capCalls: number; capMinutes: number; model: string;
  openedAt: string; endsAt?: string; endedAt?: string; endReason?: string; used?: number; local?: number; running?: number;
  usd?: number; game?: string;
};
export type PlayCall = {
  id: string; session: string; player: string; task: string; model: string; route: "claude" | "local";
  seconds: number | null; result: string; usd?: number | null; note?: string; at: string; ts: number;
};
// F7 Coordinator list (plan bf73af63; the owner, 2026-12-04, on F7's "No Coordinator list on the page": "build it"):
// coordinator questions live in coordinator/, never the inbox; the plan's own session answers them (bridge coordinator.py)
export type CoordItem = {
  id: string; title: string; text: string; planId?: string; stepId?: string; status: string; createdAt: string; updatedAt?: string;
  options?: { label: string; detail?: string }[]; recommended?: number | null; error?: string | null;
  answer?: { choice?: string; text?: string; by?: string; at?: string } | null;
};
export const useCoordinator = () => useCollection<CoordItem>("coordinator", orderBy("createdAt", "desc"), limit(PAGE));
export const usePlaySessions = () => useCollection<PlaySession>("playSessions", orderBy("openedAt", "desc"), limit(PAGE));
export const usePlayCalls = (session: string) =>
  useCollection<PlayCall>("playCalls@" + session, where("session", "==", session), orderBy("ts", "desc"), limit(200));
export type PlayGuard = { refused?: number; lastPlayer?: string; lastTask?: string; lastWhy?: string; lastAt?: string };
export function usePlayGuard(): PlayGuard | null {
  const [g, setG] = useState<PlayGuard | null>(null);
  useEffect(() => onSnapshot(doc(db, "meta", "playGuard"), (d) => setG((d.data() ?? {}) as PlayGuard)), []);
  return g;
}
export const openPlaySession = (player: string, capCalls: number, capMinutes: number, model: string, game = "ChoiNao") => {
  const id = newId();
  return setDoc(doc(db, "playSessions", id), {
    id, player, state: "open", capCalls, capMinutes, model, game, used: 0, local: 0, running: 0, usd: 0,
    openedAt: new Date().toISOString(),
  });
};
export const stopPlaySession = (id: string) =>
  updateDoc(doc(db, "playSessions", id), { state: "stopped", endReason: "stopped by the owner", endedAt: new Date().toISOString() });

const newId = () => crypto.randomUUID().replace(/-/g, "").slice(0, 20);

// Commands the bridge on that machine carries out: start claude in a registered folder, or stop a run it started.
// keep=false: a one-off job, its session never saved (the owner's words, 2026-11-10: "A "don't keep the session" tick").
// personal: started from Personal (s5, the owner's pick dec:736: work "Started from Personal" is personal)
// on: Present's Start a session (Present.tsx): the plan the session works on (the bridge's KB gate pins that plan's
// records), its project, and the owner's own words when the prompt carries a plan line first. Resolves to the run's id.
// askProjects: the projects the owner picked for a free session to ask (the Start box's Ask projects, /r #project; the
// owner, 2026-12-22: "A. Chips in the Start box + #project in /r"): the bridge names them first in the project map and
// gives their best matching KB records with the first message; the session stays free (no project of its own)
export type StartOn = { planId?: string; project?: string; ownerText?: string; askProjects?: string[] };
export const startRun = (machine: string, folder: string, prompt: string, w?: RunWith, keep = true, personal = false, on?: StartOn) => {
  const id = newId();
  return setDoc(doc(db, "commands", id), {
    id, action: "start", machine, folder, prompt, status: "new", createdAt: new Date().toISOString(), ...withRun(w), ...(keep ? {} : { noSession: true }),
    ...(personal ? { personal: true } : {}),
    ...(on?.planId ? { planId: on.planId } : {}), ...(on?.project ? { project: on.project } : {}), ...(on?.ownerText ? { ownerText: on.ownerText } : {}),
    ...(on?.askProjects?.length && !on.project && !on.planId ? { askProjects: on.askProjects } : {}),
  }).then(() => id);
};
// Projects above plans (bridge projects.py, plan 54825b10): every project and the Settings default (settings/projects).
// An app with a UI of a project: the unit of the UI/UX Hall (projects.py apps); walls is missing until its first measure
export type UiApp = { name: string; kind: "url" | "file" | "build"; target: string; walls?: number; by?: Record<string, number>; taps?: number; checkedAt?: string; note?: string };
// builtIn: made by the bridge at start and locked (never renamed, deleted or the default)
export type Project = { id: string; name: string; archivedAt?: string; builtIn?: boolean; apps?: UiApp[] };
export const useProjects = () => useCollection<Project>("projects");
export type ProjectSettings = { defaultProject?: string; costCap?: number; contextLimit?: number };
export function useProjectSettings(): ProjectSettings | null | undefined {
  const [got, setGot] = useState<ProjectSettings | null | undefined>(undefined);
  const active = useActive();
  useEffect(() => {
    if (!active) return;
    return onSnapshot(doc(db, "settings", "projects"), (s) => setGot((s.data() as ProjectSettings) ?? null));
  }, [active]);
  return got;
}
// The open plans, all of them (Present's plan pick names any open plan, not only the newest ten)
// Codes in the Ctrl + Space box (codes.ts): the commands the owner ran, one record per command text, newest first, kept
// on the bridge so phone and PC share them (the owner's pick, 2026-12-21: "the dashboard database, shared by phone and
// PC"). Each list below is read only while its code is being typed (CodePane.tsx is drawn only then; on: this code needs it).
function useWhen<T>(on: boolean, key: string, ...constraints: QueryConstraint[]): T[] | null {
  const [rows, setRows] = useState<T[] | null>(null);
  const active = useActive();
  const name = key.split("@")[0];
  useEffect(() => {
    if (!active || !on) return;
    return onSnapshot(query(collection(db, name), ...constraints), (s) => (setRows(s.docs.map((d) => d.data() as T))));
  }, [key, active, on]);
  return rows;
}
export type CodePast = { id: string; text: string; target: string; at: string };
export const useCodePast = (max: number) => useWhen<CodePast>(true, "codeHistory", orderBy("at", "desc"), limit(max));
export const saveCodePast = (id: string, text: string, target: string) =>
  setDoc(doc(db, "codeHistory", id), { id, text, target, at: new Date().toISOString() });
// the newest sessions for /s and /o, also the ones older than the Sessions tab's one day; every plan and project for /o
export const useCodeSessions = (on: boolean, max: number) => useWhen<Session>(on, "sessions@codes", orderBy("lastAt", "desc"), limit(max));
export const useCodePlans = (on: boolean) => useWhen<Plan>(on, "plans@codes");
export const useCodeProjects = (on: boolean) => useWhen<Project>(on, "projects@codes");
export const useOpenPlans = () => useCollection<Plan>("plans@open", where("status", "==", "open"));
// One run, live (Present's replies follow each message it sent)
export function useRunDoc(id: string): Run | null | undefined {
  const [got, setGot] = useState<{ id: string; run: Run | null } | null>(null);
  const active = useActive();
  useEffect(() => {
    if (!id || !active) return;
    return onSnapshot(doc(db, "commands", id), (s) => setGot({ id, run: (s.data() as Run) ?? null }));
  }, [id, active]);
  return got && got.id === id ? got.run : undefined;
}
// s9 (plan c5cb9485; the owner's words, 2026-11-14: "Search box go to both send box and dashboard and count as a run"):
// a question to Gemini Flash with Google Search, run by that machine's bridge with the key in its .env; a run like the
// others. Returns the run's id so the box can show it.
export const searchRun = async (machine: string, prompt: string) => {
  const id = newId();
  await setDoc(doc(db, "commands", id), { id, action: "search", machine, prompt, status: "new", createdAt: new Date().toISOString() });
  return id;
};
// plan 1c08f4c2 s5 (step: "Runs tab picker (Claude or machine / local model with its score); file picker"): a prompt to
// a local model on that machine's Ollama, with the picked files as context (bridge localrun.py; files only from its
// WORK_ROOTS). Not Claude Code. Returns the run's id.
// server: "vllm" for a model the bridge lists from its vLLM (the owner, 2026-12-09, "vLLM in the list": "A: list it")
// personal: Q11 (the owner, 2026-12-15, "Mark local-model runs started from Personal as personal too?": "yes"): the run
// doc carries personal: true from the start; the bridge only merges its fields in, so the mark stays
export const localRun = async (machine: string, model: string, prompt: string, files: string[], server = "ollama", effort = "", personal = false) => {
  const id = newId();
  await setDoc(doc(db, "commands", id), { id, action: "local", machine, model, prompt, files, ...(server === "vllm" ? { server } : {}),
    ...(effort ? { effort } : {}), ...(personal ? { personal: true } : {}), status: "new", createdAt: new Date().toISOString() });
  return id;
};
/** One run by its id, live: undefined while it is read, null when the bridge has no such command yet. The hall's ask box
 * reads the runs it started this way, however old they are (the run lists of the Office end at 24 hours). */
export function useRunById(id: string): Run | null | undefined {
  const [r, setR] = useState<Run | null | undefined>(undefined);
  const active = useActive();
  useEffect(() => { if (!id || !active) return; return onSnapshot(doc(db, "commands", id), (s) => setR((s.data() as Run | undefined) ?? null)); }, [id, active]);
  return r;
}
// A work folder added on the page (step i4, the owner's choice, 2026-11-12: "Bridge checks"): the bridge on that
// machine checks it (exists; not a drive root, the user folder, AppData or .ssh), then adds it with no restart.
// onEnd gets the bridge's answer: done, or failed with why.
export const addRoot = (machine: string, name: string, folder: string, onEnd: (ok: boolean, why: string) => void) => {
  const id = newId();
  const ref = doc(db, "commands", id);
  return setDoc(ref, { id, action: "add_root", machine, name, folder, status: "new", createdAt: new Date().toISOString() }).then(() => {
    const stop = onSnapshot(ref, (s) => {
      const c = s.data() as { status?: string; error?: string; folder?: string } | undefined;
      if (c?.status === "done" || c?.status === "failed") {
        stop();
        onEnd(c.status === "done", c.status === "done" ? c.folder ?? folder : c.error ?? "refused");
      }
    });
  });
};
// A thread's family (bridge family.py; the owner, 2026-12-27: "the child session/run inherit from the parent so no
// change model effort for a thread of work"): the box, runner, model, effort and folder of its first run. Every run of
// the thread after it (messages, inbox answers, steps, forks, fresh sessions) runs with it, never the Runs tab setting.
export type Family = { box: string; runner: string; model: string; effort: string; cwd: string; root: string };
const EXACT = (m?: string) => !!m && /^claude-/.test(m);
export const familyOf = (rows: Run[]): Family | null => {
  const own = rows.filter((r) => r.action !== "local").sort((a, b) => String(a.startedAt ?? a.createdAt ?? "").localeCompare(String(b.startedAt ?? b.createdAt ?? "")));
  const f = own.find((r) => r.family?.model)?.family;
  if (f) return f;
  const r = own.find((x) => EXACT(x.model) && x.effort);
  return r ? { box: r.machine ?? "", runner: "claude", model: r.model!, effort: r.effort!, cwd: r.cwd ?? r.folder ?? "", root: r.id } : null;
};
// read once when the place opens (no live read): undefined while loading, null for a thread with no run yet
export function useFamily(sessionId?: string): Family | null | undefined {
  const [got, setGot] = useState<{ sid: string; f: Family | null } | null>(null);
  useEffect(() => {
    if (!sessionId) return;
    let on = true;
    getDocs(query(collection(db, "commands"), where("sessionId", "==", sessionId))).then((s) => {
      if (on) setGot({ sid: sessionId, f: familyOf(s.docs.map((d) => d.data() as Run)) });
    }).catch(() => on && setGot({ sid: sessionId, f: null }));
    return () => { on = false; };
  }, [sessionId]);
  return !sessionId ? null : got?.sid === sessionId ? got.f : undefined;
}
// A message to an existing session: the bridge resumes it with the message once it is closed.
// mark: s5 Personal's continue box ({personal: true}) and its Fork ({personal: true, forkSession: true}, bridge runs.py
// _fork_session)
export const sendMessage = (machine: string, sessionId: string, cwd: string, prompt: string, w?: RunWith,
  mark?: { personal?: true; forkSession?: true }) => {
  const id = newId();
  return setDoc(doc(db, "commands", id), {
    id, action: "message", machine, sessionId, cwd, prompt, status: "new", createdAt: new Date().toISOString(), ...withRun(w), ...(mark ?? {}),
  }).then(() => id);
};
// A message or an answer that waits on a session last used in the app or a terminal: cancel it, or send it anyway
// (the bridge resumes the session in a second process; the conversation splits). A running turn always waits.
export const cancelMessage = (id: string) => updateDoc(doc(db, "commands", id), { status: "cancelled", endedAt: new Date().toISOString() });
export const forceMessage = (id: string) => updateDoc(doc(db, "commands", id), { force: true });
// Send now (the owner, 2027-01-01, "Long turn wait": "A. Show it + Send now"): a message that waits for a session's turn
// runs at once in a fresh session with a handoff and the write guard on the turn's files (bridge runs.py _send_now).
export type WaitTurn = { run: string; startedAt?: string | null; text?: string };
export const sendNowMessage = (id: string) => updateDoc(doc(db, "commands", id), { sendNow: true });
export const sendNowAnswer = async (item: InboxItem) => {
  if (item.commandId) await sendNowMessage(item.commandId);
};
// An answer the session did not take live travels as a message command (bridge deliver.py): act on both.
export const cancelAnswer = async (item: InboxItem) => {
  if (item.commandId) await cancelMessage(item.commandId);
  await updateDoc(doc(db, "inbox", item.id), { status: "closed", waitReason: null, cancelledAt: new Date().toISOString() });
};
export const forceAnswer = async (item: InboxItem) => {
  if (item.commandId) await forceMessage(item.commandId);
  await updateDoc(doc(db, "inbox", item.id), { force: true });
};

// Send now on a held review note (the owner, 2026-11-29: "Vẫn giữ, hiện rõ là đang giữ"): the bridge stops holding it.
// s8 missed-expectation log (plan 6ac2e964; the owner's pick 2026-12-05 "Build now"): one line on what a result missed;
// the bridge (runs.py _missed) saves it as a KB find that the edge-case round reads.
export const sendMissed = (item: InboxItem, kind: MissedKind, text: string) => {
  const id = newId();
  return setDoc(doc(db, "commands", id), { id, action: "missed", machine: item.machine, inboxId: item.id, kind, text: text.trim(),
    status: "new", createdAt: new Date().toISOString() });
};
export const sendHeld = (item: InboxItem) => updateDoc(doc(db, "inbox", item.id), { sendNow: true });
// Cancel beside Send now (the owner, 2026-11-29: "which does as reject the review message"): the same bare cancel the
// bridge settles (inbox.py review_verdict): review failed, its questions closed, no run. The written note stays as note.
export const cancelHeld = (item: InboxItem) => {
  const a = item.answer;
  const note = [a?.choice !== "Reviewed, see note" && a?.choice, a?.text].filter(Boolean).join("\n\n");
  return updateDoc(doc(db, "inbox", item.id), {
    status: "answered", answer: { choice: "", text: "cancel", at: new Date().toISOString(), note }, sendNow: false, error: null,
  });
};

// "Check now" on a session page: one command, one write back from the bridge. Nothing is written until a tap.
export const checkSession = (machine: string, sessionId: string) => {
  const id = newId();
  return setDoc(doc(db, "commands", id), { id, action: "check", machine, sessionId, status: "new", createdAt: new Date().toISOString() });
};

// The owner's one setting for every run, meta/runs (the owner's choice, 2026-11-02: "do 1 but it is one setting use for
// all kinds not set every run"). Manual: every approval comes to the inbox. Auto: Claude Code's safety check decides
// most, the inbox is the fallback. The bridge reads it when a run goes (bridge runs.py mode()).
export type RunMode = "manual" | "auto";
// Model and effort for a run (the owner's words, 2026-11-10: "select model and effort"; the pick: "Setting plus a
// choice on each message"): "" means the setting on the Runs tab, which itself may be "" for the CLI's own default.
export type Fresh = "auto" | "always" | "never";
export type RunWith = { model?: string; effort?: string; fresh?: Fresh }; // fresh: a fresh session with a handoff (handoff.py)
export const FRESH_OVER: [number, string][] = [[0, "off"], [100000, "100k tokens"], [200000, "200k tokens"], [300000, "300k tokens"], [500000, "500k tokens"], [800000, "800k tokens"]];
// Exact models and efforts, no "default" (the owner's words, 2026-11-10: "I don't want default option I want exact
// option"; picks claude-opus-5-5 and medium). The names come from each bridge (Providers above); these two are only the
// owner's picks, used when the bridge lists them and nothing else is set (runs.py run_with does the same).
export const DEFAULT_MODEL = "claude-opus-5-5";
export const DEFAULT_EFFORT = "medium";
// The run setting per bridge (the owner, 2026-12-09, "Run setting: one or per bridge": "A: per bridge"): the provider a new
// run takes on that bridge, and per provider the model and effort. The bridge reads boxes.<its name>.claude (run_with).
export type BoxPick = { model?: string; effort?: string; server?: string };
export type BoxPrefs = { provider?: ProviderName } & Partial<Record<ProviderName, BoxPick>>;
// The sub agent cap's numbers and models (bridge agentcap.py limits_of reads meta/runs subAgents on every call). The owner,
// 2026-12-30: "I can config the numbers with the runs and models like I type in prompt previously so next time I can
// change manually". The rule as he typed it (2026-12-29) is the start value: 3 on Opus for the hand work, 1 on Fable to think.
export type SubKind = { max: number; model: string };
// main: the models the main agent may run on ("1 main agent as Fable of Opus"); helpers: the agent types that count as a
// get-data helper and may run on any model (the owner, 2026-12-30: "build and push both")
export type SubAgents = { hand: SubKind; think: SubKind; main: string[]; helpers: string[] };
export const MAIN_ORDER = ["fable", "opus", "sonnet", "haiku"]; // the main agent's models, read in the order of the rule
export const HELPER_NAME = /^[A-Za-z0-9_.:-]{1,60}$/;
// the helper list as typed in its field: names split by commas or spaces; the names the hook would drop are told apart
export function helperList(text: string): { ok: string[]; bad: string[] } {
  const all = [...new Set(text.split(/[\s,]+/).filter(Boolean))];
  return { ok: all.filter((h) => HELPER_NAME.test(h)).slice(0, 20), bad: all.filter((h) => !HELPER_NAME.test(h)) };
}
export const SUB_MODELS: [string, string][] = [["opus", "Opus"], ["fable", "Fable"], ["sonnet", "Sonnet"], ["haiku", "Haiku"]];
export const SUB_MAX = 9;
export const SUB_RULE: SubAgents = { hand: { max: 3, model: "opus" }, think: { max: 1, model: "fable" }, main: ["fable", "opus"], helpers: ["Explore", "web-fetch"] };
// the saved value as the hook reads it: a missing or unknown part falls back to the rule (the same checks as limits_of)
export function subAgentsOf(x: unknown): SubAgents {
  const sub = (x && typeof x === "object" ? x : {}) as Record<string, { max?: unknown; model?: unknown } | undefined>;
  const raw = sub as Record<string, unknown>;
  const picked = Array.isArray(raw.main) ? raw.main.map((m) => String(m).toLowerCase()) : [];
  const main = MAIN_ORDER.filter((m) => picked.includes(m));
  const helpers = Array.isArray(raw.helpers) ? helperList(raw.helpers.map(String).join(",")).ok : SUB_RULE.helpers;
  const one = (k: "hand" | "think"): SubKind => {
    const mx = sub[k]?.max, md = String(sub[k]?.model ?? "").toLowerCase();
    return { max: typeof mx === "number" && Number.isInteger(mx) && mx >= 0 && mx <= SUB_MAX ? mx : SUB_RULE[k].max,
      model: SUB_MODELS.some(([m]) => m === md) ? md : SUB_RULE[k].model };
  };
  return { hand: one("hand"), think: one("think"), main: main.length ? main : SUB_RULE.main, helpers };
}
export type RunPrefs = { mode: RunMode; model: string; effort: string; freshOver: number; stuckMinutes: number; autoDelete: boolean; subAgentCap: boolean; subAgents: SubAgents; boxes: Record<string, BoxPrefs> };
export function useRunPrefs(): RunPrefs | null {
  const [p, setP] = useState<RunPrefs | null>(null);
  useEffect(() => onSnapshot(doc(db, "meta", "runs"), (d) => {
    const x = d.data() ?? {};
    setP({ mode: x.permissionMode === "auto" ? "auto" : "manual", model: String(x.model ?? ""), effort: String(x.effort ?? ""), freshOver: x.freshOver == null ? 300000 : Number(x.freshOver), stuckMinutes: x.stuckMinutes == null ? 5 : Number(x.stuckMinutes), autoDelete: x.autoDelete === true, subAgentCap: x.subAgentCap !== false, subAgents: subAgentsOf(x.subAgents), boxes: (x.boxes ?? {}) as Record<string, BoxPrefs> });
  }), []);
  return p;
}
// autoDelete: the owner, 2026-12-18, "B. Auto mode skips the delete gate", "the auto delete is a toggle I can switch on
// and off"; the delete gate hook (bridge dangerhook.py) reads it on every call, so a switch applies to running runs too
// subAgentCap: the owner, 2026-12-30, "Implement turn on/off toggle in setting page"; the sub agent cap hook (bridge
// agentcap.py) reads meta/runs subAgentCap on every call, so a switch applies to running sessions too; on unless false
export const setRunPrefs = (p: Partial<{ model: string; effort: string; freshOver: number; stuckMinutes: number; autoDelete: boolean; subAgentCap: boolean; subAgents: SubAgents }>) =>
  setDoc(doc(db, "meta", "runs"), { ...p, changedAt: new Date().toISOString() }, { merge: true });
// one bridge's run setting: maps merge deep on the bridge (localdb deep_merge), so the other bridges' settings stay
export const setBoxPrefs = (box: string, p: BoxPrefs) =>
  setDoc(doc(db, "meta", "runs"), { boxes: { [box]: p }, changedAt: new Date().toISOString() }, { merge: true });
const withRun = (w?: RunWith) => ({ ...(w?.model ? { model: w.model } : {}), ...(w?.effort ? { effort: w.effort } : {}), ...(w?.fresh && w.fresh !== "auto" ? { fresh: w.fresh } : {}) });
export function useRunMode(): RunMode | null {
  const [mode, setMode] = useState<RunMode | null>(null);
  useEffect(() => onSnapshot(doc(db, "meta", "runs"), (d) => setMode(d.data()?.permissionMode === "auto" ? "auto" : "manual")), []);
  return mode;
}
export const setRunMode = (mode: RunMode) =>
  setDoc(doc(db, "meta", "runs"), { permissionMode: mode, changedAt: new Date().toISOString() }, { merge: true });

export function usePlanSteps(planId: string | undefined): PlanStep[] | null {
  const [rows, setRows] = useState<PlanStep[] | null>(null);
  const active = useActive();
  useEffect(() => {
    if (!planId || !active) return;
    return onSnapshot(query(collection(db, "planSteps"), where("planId", "==", planId)), (s) =>
      (setRows(s.docs.map((d) => d.data() as PlanStep))));
  }, [planId, active]);
  return rows;
}

// The plan's Generated section (GeneratedView.tsx): the approved files per version folder, written by the bridge.
export type PlanGenerated = { planId: string; versions: Record<string, { file: string; kind: string; at: string }[]> };
export function usePlanGenerated(planId: string | undefined): PlanGenerated | null {
  const [g, setG] = useState<PlanGenerated | null>(null);
  const active = useActive();
  useEffect(() => {
    if (!planId || !active) return;
    return onSnapshot(doc(db, "planGenerated", planId), (s) => (setG((s.data() as PlanGenerated) ?? { planId, versions: {} })));
  }, [planId, active]);
  return g;
}

// The owner's ticks on the harness (harness.ts): one small record per plan, never a plan version.
export function useHarness(planId: string | undefined): HarnessTicks | null {
  const [t, setT] = useState<HarnessTicks | null>(null);
  const active = useActive();
  useEffect(() => {
    if (!planId || !active) return;
    return onSnapshot(doc(db, "planHarness", planId), (s) => (setT((s.data() as HarnessTicks) ?? { planId, items: {} })));
  }, [planId, active]);
  return t;
}
export const tickHarness = (planId: string, h: HarnessItem, ok: boolean, v: number) =>
  setDoc(doc(db, "planHarness", planId),
    { planId, items: { [h.id]: { ok, at: new Date().toISOString(), hash: itemHash(h), v } } }, { merge: true });

// The plan's idea ledger (ledger.ts; bridge ledger.py): planLedgers/<plan id>, written by the bridge only. undefined: not
// read yet; null: the plan has none (opened before the ledger), so nothing of it locks Build.
export function useLedger(planId: string | undefined): Ledger | null | undefined {
  const [l, setL] = useState<{ id: string; led: Ledger | null } | null>(null);
  const active = useActive();
  useEffect(() => {
    if (!planId || !active) return;
    return onSnapshot(doc(db, "planLedgers", planId), (s) => setL({ id: planId, led: (s.data() as Ledger | undefined) ?? null }));
  }, [planId, active]);
  return l && l.id === planId ? l.led : undefined;
}
// The owner's press on the ledger (Waive, Tick, Ask again, Approve): a command the plan's bridge runs itself (runs.py
// _ledger), no Claude run; it goes when done, or stays failed with why. The page never writes the ledger. words: the
// owner's words kept with the move. Returns the command's id.
export const sendLedger = async (plan: Pick<Plan, "id" | "machine">, op: LedgerOp, on: { slot?: string; feature?: string }, words: string) => {
  const id = newId();
  await setDoc(doc(db, "commands", id), {
    id, action: "ledger", machine: plan.machine, planId: plan.id, op, slot: on.slot ?? "", feature: on.feature ?? "",
    ownerText: words, status: "new", createdAt: new Date().toISOString(),
  });
  return id;
};

// Per-step picks (the owner's pick, 2026-11-16: "Bar + per-step picks table"; the owner's words: "choosing what runner
// and model and effort for each step when run"): one small record per plan, planPicks/<plan id>, never a plan version.
// Run step and Run all (bridge chain.py) use each step's own pick; a step with no pick takes the Runs tab setting.
// Runner: Claude only for now (the owner's pick, 2026-11-16: "Claude only now, local later"): a local run has no tools,
// so it can't send a step's done report.
// Async (the owner's picks, 2026-11-16: "Marked steps run together, max N", "Heavy tick: runs alone"): together lets the
// step run beside other ticked steps, each in its own fresh session; heavy makes it run alone. maxTogether: N (default 2).
// optional (needs.ts optionalOf): the owner's tick; true makes the step optional, false keeps it required.
export type StepPick = RunWith & { runner?: "claude"; together?: boolean; heavy?: boolean; needs?: OwnNeeds; optional?: boolean };
// autoTick (C): the bridge ticks the check a session proposes, after one dry run in the plan's folder; missing = on
// (the owner's pick 2026-12-28 "On by default + dry run first", replacing 2026-11-25 "for c default is off").
export type PlanPicks = { planId: string; steps: Record<string, StepPick>; maxTogether?: number; autoTick?: boolean; lead?: boolean };
// B, the room lead decides (the owner, 2026-12-08: "then B is an option to trigger on or off for which room"; bridge
// chain.py): with it on, Run all steps asks the plan's own session which ready step starts
export const setLead = (planId: string, on: boolean) =>
  setDoc(doc(db, "planPicks", planId), { planId, lead: on, updatedAt: new Date().toISOString() }, { merge: true });
export function useLeads(): Record<string, boolean> {
  const rows = useCollection<PlanPicks>("planPicks@lead", where("lead", "==", true));
  return useMemo(() => Object.fromEntries((rows ?? []).map((r) => [r.planId, true])), [rows]);
}
// The Office field (field.ts): each going run's fast track (bridge track.py) and the orders log (bridge orders.py)
export const useTracks = () => useCollection<Track>("runTracks");
export const useRoomOrders = (planId: string | undefined) =>
  useByClock(useCollection<Order>(`orders@room:${planId ?? "-"}`, where("planId", "==", planId ?? "-"), orderBy("at", "desc"), limit(40)));
export const useFieldOrders = () => useByClock(useCollection<Order>("orders@field", where("level", "==", "field"), orderBy("at", "desc"), limit(40)));
// the same rows keep the same array, so a reader's memo or effect does not run again for nothing
function useByClock(rows: Order[] | null): Order[] | null {
  return useMemo(() => byClock(rows), [rows]);
}
// "Ask: what are you doing?" (bridge askrun.py): a fork of the session answers on the command row; the run is not touched
export const sendAsk = async (w: { machine: string; sessionId: string; cwd: string; planId: string; step: string; runId: string }, question: string, rw?: RunWith) => {
  const id = newId();
  await setDoc(doc(db, "commands", id), { id, action: "ask_run", machine: w.machine, sessionId: w.sessionId, cwd: w.cwd, question, ...withRun(rw),
    planId: w.planId, stepId: w.step, runId: w.runId, status: "new", createdAt: new Date().toISOString() });
  return id;
};
// The records of a time window over every plan
export const useRunsSince = (iso: string) => useCollection<Run>(`commands@since:${iso}`, where("startedAt", ">=", iso));
// session heartbeats since a time (the Office's free sessions: live = a beat in the last 3 minutes, the bridge's rule)
export type Beat = { id: string; sessionId?: string; machine?: string; cwd?: string; beatAt?: string };
export const useBeatsSince = (iso: string) => useCollection<Beat>(`liveSessions@since:${iso}`, where("beatAt", ">=", iso));
/** The galaxy theme's runs (OfficeGalaxy.tsx): one read of the runs since a time, no listener; the caller reads again
 * every few minutes, so a busy run list does not ask for 1 MB on every change. */
export async function readRunsSince(iso: string): Promise<Run[]> {
  const s = await getDocs(query(collection(db, "commands"), where("startedAt", ">=", iso)));
  return s.docs.map((d) => d.data() as Run);
}
export const useInboxSince = (iso: string) => useCollection<InboxItem>(`inbox@since:${iso}`, where("createdAt", ">=", iso));
export const setAutoTick = (planId: string, on: boolean) =>
  setDoc(doc(db, "planPicks", planId), { planId, autoTick: on, updatedAt: new Date().toISOString() }, { merge: true });
export const setMaxTogether = (planId: string, n: number) =>
  setDoc(doc(db, "planPicks", planId), { planId, maxTogether: n, updatedAt: new Date().toISOString() }, { merge: true });
export function usePlanPicks(planId: string | undefined): PlanPicks | null {
  const [p, setP] = useState<PlanPicks | null>(null);
  const active = useActive();
  useEffect(() => {
    if (!planId || !active) return;
    return onSnapshot(doc(db, "planPicks", planId), (s) => (setP((s.data() as PlanPicks) ?? { planId, steps: {} })));
  }, [planId, active]);
  return p;
}
export const setStepPick = (planId: string, stepId: string, pick: StepPick) =>
  setDoc(doc(db, "planPicks", planId), { planId, steps: { [stepId]: { ...pick, runner: "claude" } }, updatedAt: new Date().toISOString() }, { merge: true });

// Step check runner (step i8; the owner's picks 2026-11-12: "Session proposes, you edit + tick", "On done + a Run check
// button", "Step turns failed, chain stops", "PowerShell, plan folder, 10 min"): one record per step (bridge stepcheck.py).
export type CheckRun = { at: string; endedAt: string; exit: number | null; seconds: number; trigger: "done" | "button";
  command: string; tail: string; timedOut: boolean; runId: string };
export type StepCheck = { id: string; planId: string; stepId: string; command: string; proposedBy?: "session" | "owner";
  tick?: { ok: boolean; hash: string; at: string; by?: "auto" | "owner-inbox" }; state?: "idle" | "queued" | "running"; last?: CheckRun; runs?: CheckRun[] };
export function useStepChecks(planId: string | undefined): StepCheck[] {
  const [c, setC] = useState<StepCheck[]>(NOT_READ);
  const active = useActive();
  useEffect(() => {
    if (!planId || !active) return;
    return onSnapshot(query(collection(db, "planChecks"), where("planId", "==", planId)), (s) =>
      (setC(s.docs.map((d) => d.data() as StepCheck))));
  }, [planId, active]);
  return c;
}
// F6 round budget per plan (bridge rounds.py; the owner's picks 2026-11-23: "6 h + 30% window", "At once, resumable").
export type RoundReport = { round: number; startedAt: string; endedAt: string; why: string; hoursUsed: number; windowPct: number;
  budgetHours: number; budgetWindowPct: number; usd: number; runs: { id: string; step: string; minutes: number; status: string }[];
  paused: string[]; stepsOpen: string[] };
export type PlanRound = { planId: string; on: boolean; round: number; state: "open" | "over"; startedAt: string; hoursUsed: number;
  windowPct: number; budgetHours: number; budgetWindowPct: number; reports?: RoundReport[] };
export function usePlanRound(planId: string | undefined): PlanRound | null {
  const [r, setR] = useState<PlanRound | null>(null);
  const active = useActive();
  useEffect(() => {
    if (!planId || !active) return;
    return onSnapshot(doc(db, "planRounds", planId), (s) => (setR((s.data() as PlanRound) ?? null)));
  }, [planId, active]);
  return r;
}
export const setPlanRound = (machine: string, planId: string, op: "on" | "off" | "next") => {
  const id = crypto.randomUUID().replace(/-/g, "").slice(0, 20);
  return setDoc(doc(db, "commands", id), { id, action: "round", op, machine, planId, status: "new", createdAt: new Date().toISOString() });
};
// F8, claims across boxes (plan bf73af63, "a session claims a step or folder; shown on the page; a second box is
// refused"): each box's copy of the claims it holds (bridge claims.py), read from the boxes, never from Firestore.
export type Claim = { key: string; kind: "step" | "folder"; planId: string; stepId: string; folder: string; machine: string;
  sessionId: string; runId: string; by: "run" | "session"; at: string };
export function useClaims(planId: string | undefined): Claim[] {
  const [c, setC] = useState<Claim[]>(NOT_READ);
  const active = useActive();
  useEffect(() => {
    if (!planId || !active) return;
    return onSnapshot(query(collection(db, "boxClaims"), where("planId", "==", planId)), (s) =>
      (setC(s.docs.map((d) => d.data() as Claim))));
  }, [planId, active]);
  return c;
}
// The plan's folders and its runs' copies (plan 765e20f1 s2, bridge copies.py).
export type PlanFolders = { planId: string; folders: string[]; skip: string; live: string[]; updatedAt: string };
export const LIVE_DEFAULT = ["OWNER_FEEDBACK.md"]; // "Always the real log."
// sentOf, from, got: sent here from another box (bridge sends.py); home: a run's copy on another box than the plan's folders
export type PlanCopy = { id: string; planId: string; stepId: string; run: number; machine: string; path: string; cwd?: string;
  state: "making" | "sending" | "ready" | "failed" | "removed"; createdAt: string; removedAt?: string;
  sentOf?: string; from?: string; got?: number; home?: string; files?: number; bytes?: number; total?: number;
  seconds?: number; error?: string | null; keptFiles?: number; start?: string[];
  fork?: boolean; reported?: { from: string; copy: string; bytes: number }[]; left?: string[]; // a fork's starting files (forks.py)
  merge?: { with: string; taken: string[]; removed: string[]; merged: string[]; clashes: { file: string; clashes: number }[]; beside: { file: string; other: string; why: string }[] }[];
  folders?: { real: string; copy: string; git: boolean; branch: string; files: number; bytes: number; links?: string[] }[];
  checks?: { commandId: string; endedAt: string; files?: number; changed?: string[]; put?: string[]; others?: string[]; error?: string }[] };
// One result per run of a step (bridge results.py), the owner's moves (moves.py) and puts in the real folder (puts.py).
export type PlanResult = { id: string; planId: string; stepId: string; run: number; runId: string; machine: string; sessionId: string; from?: string[];
  state: string; reply: string; report?: StepReport | null; startedAt: string; endedAt?: string | null; minutes?: number | null; runStatus?: string; versions?: { state: string; reply?: string; report?: StepReport }[] };
export type PlanMove = { id: string; planId: string; kind: "continue" | "again" | "back"; resultId: string; stepId: string; run: number; next?: string | null;
  shown: Record<string, string | null>; cleared: string[]; backward?: boolean; runId?: string | null; at: string };
export type PlanPut = { id: string; planId: string; resultId: string; kind: "put" | "undo"; of?: string | null; state: "look" | "writing" | "done" | "failed";
  files: { real: string; rel: string; do: "write" | "remove"; clash: boolean; before: string | null; after: string | null; wrote?: boolean; pick?: string | null }[];
  clashes: number; digest: string; at: string; writtenAt?: string; undoneBy?: string; error?: string | null };
function usePlanRows<T>(name: string, planId: string | undefined, sort: (a: T, b: T) => number): T[] {
  const [c, setC] = useState<T[]>(NOT_READ);
  const active = useActive();
  useEffect(() => {
    if (!planId || !active) return;
    return onSnapshot(query(collection(db, name), where("planId", "==", planId)), (s) => (setC(s.docs.map((d) => d.data() as T).sort(sort))));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [name, planId, active]);
  return c;
}
export const usePlanResults = (planId?: string) => usePlanRows<PlanResult>("planResults", planId, (a, b) => a.run - b.run || a.startedAt.localeCompare(b.startedAt));
// every message on the plan, for the Tree's old runs (runTree.ts); null until read
export function usePlanCommands(planId: string): StepCommand[] | null {
  const [c, setC] = useState<{ id: string; rows: StepCommand[] } | null>(null);
  const active = useActive();
  useEffect(() => {
    if (!active) return;
    return onSnapshot(query(collection(db, "commands"), where("planId", "==", planId)), (s) => setC({ id: planId, rows: s.docs.map((d) => d.data() as StepCommand) }));
  }, [planId, active]);
  return c?.id === planId ? c.rows : null;
}
export const usePlanMoves = (planId?: string) => usePlanRows<PlanMove>("planMoves", planId, (a, b) => b.at.localeCompare(a.at));
export const usePlanPuts = (planId?: string) => usePlanRows<PlanPut>("planPuts", planId, (a, b) => b.at.localeCompare(a.at));
export type ActCommand = { status: string; error?: string; said?: string; stage?: string; newPlanId?: string; answer?: { text: string; at: string; error?: string }; costUsd?: number };
export function useCommand(id: string): ActCommand | null {
  const [c, setC] = useState<{ id: string; c: ActCommand | null }>({ id: "", c: null });
  useEffect(() => {
    if (!id) return;
    return onSnapshot(doc(db, "commands", id), (s) => setC({ id, c: (s.data() as ActCommand) ?? null }));
  }, [id]);
  return c.id === id ? c.c : null;
}
const sendAct = async (plan: Plan, machine: string, f: Record<string, unknown>) => {
  const id = newId();
  await setDoc(doc(db, "commands", id), { id, machine, planId: plan.id, status: "new", createdAt: new Date().toISOString(), ...f });
  return id;
};
export const sendMove = (plan: Plan, r: PlanResult, move: "continue" | "again" | "back", next: string) =>
  sendAct(plan, plan.machine, { action: "move", move, resultId: r.id, next, prompt: `${move === "back" ? "Go back to" : move === "again" ? "Run again, as" : "Continue from"} ${r.stepId} run ${r.run}` });
// Continue on the box you picked: that box's bridge makes the move once every copy sent to it is there (sends.ts)
export const sendMoveOn = (plan: Plan, r: PlanResult, next: string, box: string, sends: Record<string, string>) =>
  sendAct(plan, box, { action: "move", move: "continue", box, sends, resultId: r.id, next, prompt: `Continue from ${r.stepId} run ${r.run} on ${box}` });
export const sendPut = (plan: Plan, resultId: string, f: { stage: "look" | "write"; undo?: string; digest?: string; picks?: Record<string, "run" | "real"> }) =>
  sendAct(plan, plan.machine, { action: "put", resultId, ...f, prompt: `${f.undo ? "Undo a put" : "Put in real folder"}: ${f.stage === "look" ? "list the files" : "write"}` });
// the command names the old plan as forkFrom, never planId: the old plan's records stay as they are
export const sendFork = async (plan: Plan, r: PlanResult, goal: string, w: RunWith) => {
  const id = newId();
  await setDoc(doc(db, "commands", id), { id, machine: plan.machine, action: "fork", forkFrom: plan.id, resultId: r.id, goal, status: "new",
    createdAt: new Date().toISOString(), prompt: `Fork from ${r.stepId} run ${r.run}`, ...withRun(w) });
  return id;
};
export function usePlanForks(plan: Plan): Plan[] {
  const [c, setC] = useState<Plan[]>(NOT_READ);
  const active = useActive();
  useEffect(() => {
    if (!active) return;
    return onSnapshot(query(collection(db, "plans"), where("forkOf.planId", "==", plan.id)), (s) => setC(s.docs.map((d) => d.data() as Plan).sort((a, b) => a.createdAt.localeCompare(b.createdAt))));
  }, [plan.id, active]);
  return c;
}
export function usePlanFolders(planId: string | undefined): PlanFolders | null {
  const [f, setF] = useState<PlanFolders | null>(null);
  const active = useActive();
  useEffect(() => {
    if (!planId || !active) return;
    return onSnapshot(doc(db, "planFolders", planId), (s) => (setF((s.data() as PlanFolders) ?? null)));
  }, [planId, active]);
  return f;
}
export const savePlanFolders = (plan: Plan, folders: string[], skip: string, live: string[]) =>
  setDoc(doc(db, "planFolders", plan.id), { id: plan.id, planId: plan.id, machine: plan.machine, folders, skip, live, updatedAt: new Date().toISOString() });
export function usePlanCopies(planId: string | undefined): PlanCopy[] {
  const [c, setC] = useState<PlanCopy[]>(NOT_READ);
  const active = useActive();
  useEffect(() => {
    if (!planId || !active) return;
    return onSnapshot(query(collection(db, "planCopies"), where("planId", "==", planId)), (s) =>
      (setC(s.docs.map((d) => d.data() as PlanCopy).sort((a, b) => b.createdAt.localeCompare(a.createdAt)))));
  }, [planId, active]);
  return c;
}
export const checkTicked = (c?: StepCheck | null) =>
  !!c?.command?.trim() && !!c.tick?.ok && c.tick.hash === checkHash(c.command.trim());
// Your edit: a new command is unticked until you tick it (its hash no longer matches the tick).
export const saveCheckCommand = (planId: string, stepId: string, command: string) =>
  setDoc(doc(db, "planChecks", `${planId}_${stepId}`), { id: `${planId}_${stepId}`, planId, stepId, command: command.trim(),
    proposedBy: "owner", updatedAt: new Date().toISOString() }, { merge: true });
export const tickCheck = (c: StepCheck, ok: boolean) =>
  updateDoc(doc(db, "planChecks", c.id), { tick: { ok, hash: checkHash(c.command.trim()), at: new Date().toISOString() } });
// Run check: the bridge runs the ticked command now (it refuses an unticked one, or a folder outside WORK_ROOTS).
export const runCheck = async (plan: Plan, c: StepCheck) => {
  const id = newId();
  await setDoc(doc(db, "commands", id), { id, action: "step_check", machine: plan.machine, planId: plan.id, stepId: c.stepId,
    trigger: "button", status: "new", createdAt: new Date().toISOString() });
  await updateDoc(doc(db, "planChecks", c.id), { state: "queued" });
};

// 8. Evidence (the owner's words, 2026-11-12: "an evidence section after result section, which capture the evidence of
// done for each step"; "I want to have the image evidences, not text"; picks "Attach, else picture run", "Fresh one-off
// run", "Mark only"): one record per step (bridge evidence.py). sets: picture sets, newest first; check: the last LLM marks.
export type EvidenceSet = { at: string; by: "report" | "run"; trigger: "done" | "button"; runId?: string; stepVersion?: number; pictures: string[]; resultId?: string };
export type EvidenceMark = { path: string; verdict: "pass" | "fail" | "unclear"; why: string };
// F5 (plan bf73af63, "extend the evidence LLM check: findings list, each confirmed / rejected / fixed with a reason"):
// each finding the LLM check lists, validated first (confirmed real / rejected not real); a later check marks it fixed.
export type EvidenceFinding = { id: string; text: string; picture?: string; disposition: "confirmed" | "rejected" | "fixed";
  why: string; raised: string; at: string };
export type StepEvidence = { id: string; planId: string; stepId: string; sets?: EvidenceSet[]; state?: "idle" | "queued" | "running";
  what?: "pictures" | "check" | null; error?: string | null;
  check?: { at: string; runId: string; set?: string; overall: "pass" | "fail" | "unclear"; pictures: EvidenceMark[]; note: string;
    findings?: EvidenceFinding[] } };
// s5 glance test (the owner's pick "Button on the board"): the board shows 10 s, hides, the owner answers 4 questions;
// a fresh run scores them against the plan (bridge glance.py), 0 to 4, per version.
export type GlanceMark = { q: "whatFor" | "done" | "next" | "blocked"; verdict: "right" | "partly" | "wrong"; why: string };
export type GlanceTest = { at: string; version: number; answers: Record<string, string>; score: number | null; marks: GlanceMark[]; runId: string; error?: string };
export type PlanGlance = { id: string; planId: string; tests?: GlanceTest[]; state?: "idle" | "queued" | "running" };
export function usePlanGlance(planId: string | undefined): PlanGlance | null {
  const [g, setG] = useState<PlanGlance | null>(null);
  const active = useActive();
  useEffect(() => {
    if (!planId || !active) return;
    return onSnapshot(query(collection(db, "planGlance"), where("planId", "==", planId)), (s) =>
      (setG((s.docs[0]?.data() as PlanGlance) ?? null)));
  }, [planId, active]);
  return g;
}
export const askGlance = async (plan: Plan, version: number, answers: Record<string, string>) => {
  const id = newId();
  await setDoc(doc(db, "commands", id), { id, action: "glance", machine: plan.machine, planId: plan.id, version, answers,
    folder: plan.cwd, trigger: "button", status: "new", createdAt: new Date().toISOString() });
  await setDoc(doc(db, "planGlance", plan.id), { id: plan.id, planId: plan.id, state: "queued" }, { merge: true });
};
export function useStepEvidence(planId: string | undefined): StepEvidence[] {
  const [e, setE] = useState<StepEvidence[]>(NOT_READ);
  const active = useActive();
  useEffect(() => {
    if (!planId || !active) return;
    return onSnapshot(query(collection(db, "planEvidence"), where("planId", "==", planId)), (s) =>
      (setE(s.docs.map((d) => d.data() as StepEvidence))));
  }, [planId, active]);
  return e;
}
// Generate evidence ("pictures") and LLM check ("check"): a fresh one-off run on the plan's machine.
export const askEvidence = async (plan: Plan, stepId: string, what: "pictures" | "check", w?: RunWith) => {
  const id = newId();
  await setDoc(doc(db, "commands", id), { id, action: "evidence", what, machine: plan.machine, planId: plan.id, stepId,
    folder: plan.cwd, trigger: "button", status: "new", createdAt: new Date().toISOString(), ...withRun(w) });
  await setDoc(doc(db, "planEvidence", `${plan.id}_${stepId}`), { id: `${plan.id}_${stepId}`, planId: plan.id, stepId,
    state: "queued", what, error: null }, { merge: true });
};

// Plan from a session: the bridge reads its real record and a new session writes the plan (bridge planfrom.py).
// goal: the goal box (the owner's words, 2026-11-04: "a text box to input what is the goal for the new plan"); blank = as before.
export const planFromSession = (s: Session, goal = "", intent: Intent | null = null, w?: RunWith) => {
  const id = newId();
  return setDoc(doc(db, "commands", id), {
    id, action: "plan", machine: s.machine, sourceSessionId: s.id, cwd: s.cwd, prompt: `Plan from session: ${s.title}`,
    ...(goal.trim() ? { goal: goal.trim() } : {}), ...(intent ? { intent } : {}), ...withRun(w),
    status: "new", createdAt: new Date().toISOString(),
  });
};
// A message on a plan, with its kind; the owner's text is the prompt, the kind goes as a system prompt.
// on: the step or part the message was asked on (quote.ts); its reply shows there (the owner's pick, 2026-11-09: "Both").
// beside: Action and Q&A run beside running steps (the owner, 2026-12-02: "On by default, untick waits"; bridge beside.py)
export const BESIDE_KINDS: PlanKind[] = ["action", "qa"];
export const sendPlanMessage = (plan: Plan, kind: PlanKind, text: string, on?: { stepId?: string; part?: string }, w?: RunWith, beside = true,
  intent: Intent | null = null) => {
  const id = newId();
  return setDoc(doc(db, "commands", id), {
    id, action: "message", machine: plan.machine, sessionId: plan.sessionId, cwd: plan.cwd, prompt: text, ownerText: text,
    kind, planId: plan.id, status: "new", createdAt: new Date().toISOString(), ...withRun(w),
    ...(beside && BESIDE_KINDS.includes(kind) ? { beside: true } : {}),
    ...(on?.stepId ? { stepId: on.stepId } : {}), ...(on?.part ? { part: on.part } : {}), ...(intent ? { intent } : {}),
  });
};

// s6 Update board (the owner, 2026-11-21: "I want the update button so I can do manual update for the roll out"): an
// Action message to the plan's session; the bridge (boardformat.update_block) puts the board-update order in the run.
export const updateBoard = (plan: Plan) => {
  const id = newId();
  const text = "Update board: bring this plan's board up to the latest format.";
  return setDoc(doc(db, "commands", id), {
    id, action: "message", machine: plan.machine, sessionId: plan.sessionId, cwd: plan.cwd, prompt: text, ownerText: text,
    kind: "action", boardUpdate: true, planId: plan.id, status: "new", createdAt: new Date().toISOString(),
  });
};

// Run step (the owner's words, 2026-11-03: "Add Ren step button"): a plain message to the plan's session.
// G1 (the owner, 2026-11-18: "all 5 gap, fix one by one"): the step's text and its check go in the message; the same
// words as the bridge's chain.py step_text.
const sentence = (label: string, text?: string) => {
  const t = (text ?? "").split(/\s+/).filter(Boolean).join(" ");
  return t ? ` ${label}: ${t}${/[.!?]$/.test(t) ? "" : "."}` : "";
};
export const stepText = (step: Parts["steps"][number], harness = "", needs: string[] | null = null) =>
  `Work on step ${step.id}: ${step.title}.${sentence("The step", step.does)}${sentence("Its check", step.check)}${needsNote(needs)} Report it with step_update.${harness}`;
export const runStep = (plan: Plan, step: Parts["steps"][number], harness = "", w?: RunWith, needs: string[] | null = null) => {
  const id = newId();
  const text = stepText(step, harness, needs);
  return setDoc(doc(db, "commands", id), {
    id, action: "message", machine: plan.machine, sessionId: plan.sessionId, cwd: plan.cwd, prompt: text, ownerText: text,
    planId: plan.id, stepId: step.id, status: "new", createdAt: new Date().toISOString(), ...withRun(w),
  });
};

// Run all steps (the owner's words, 2026-11-10: "an automatic job or way to start all the steps without need me to press
// every single one"; picks "Chain, stop on fail", "Button only"): the bridge runs the steps not done, one after another
// (bridge chain.py); it stops on a fail and pushes. Stop ends the chain after the run going now.
export type PlanChain = { planId: string; state: "on" | "stopped" | "done"; stepId?: string | null; runId?: string | null;
  running?: Record<string, string>; failing?: string | null; only?: string[] | null; held?: string[];
  left?: number; reason?: string | null; startedAt?: string; endedAt?: string | null };
export function usePlanChain(planId: string | undefined): PlanChain | null {
  const [c, setC] = useState<PlanChain | null>(null);
  const active = useActive();
  useEffect(() => {
    if (!planId || !active) return;
    return onSnapshot(doc(db, "planChains", planId), (s) => (setC((s.data() as PlanChain) ?? null)));
  }, [planId, active]);
  return c;
}
// The harness note is made by the bridge as each step starts, from the ticks then (chain.py harness_note).
export const runAllSteps = (plan: Plan, w?: RunWith) => {
  const id = newId();
  return setDoc(doc(db, "commands", id), {
    id, action: "chain", machine: plan.machine, planId: plan.id, prompt: "Run all steps",
    status: "new", createdAt: new Date().toISOString(), ...withRun(w),
  });
};
// Run selected (the owner's pick, 2026-11-30, "Tick steps, Run selected"): each ticked step runs in its own fresh session
// as soon as the steps it needs are done, up to max at once; no other step starts (chain.py, action run_selected: a bridge
// without it refuses the command).
export const runSelected = (plan: Plan, only: string[]) => {
  const id = newId();
  return setDoc(doc(db, "commands", id), {
    id, action: "run_selected", machine: plan.machine, planId: plan.id, only, prompt: `Run selected: ${only.join(", ")}`,
    status: "new", createdAt: new Date().toISOString(),
  });
};
export const stopChain = (planId: string) =>
  setDoc(doc(db, "planChains", planId), { state: "stopped", reason: "stopped by the owner", endedAt: new Date().toISOString() }, { merge: true });

// The owner's order to move the plan's phase (phases.ts): the bridge writes the plain version itself (runs.py _phase), no
// Claude run; the command goes when done, or stays failed with its error.
export const sendPhaseOrder = (plan: Plan, to: string, order: string) => {
  const id = newId();
  return setDoc(doc(db, "commands", id), {
    id, action: "phase", machine: plan.machine, planId: plan.id, phase: to, ownerText: order,
    phaseOrder: true, status: "new", createdAt: new Date().toISOString(),
  });
};

// The owner's "I checked it" receipt (the owner, 2026-11-22, plan 41188c93: "option C"): for a check only a person can
// run, the owner's word is the receipt; the bridge marks the step done itself (runs.py _owner_receipt), no Claude run.
export const sendOwnerReceipt = (plan: Plan, stepId: string, note: string) => {
  const id = newId();
  return setDoc(doc(db, "commands", id), {
    id, action: "owner_receipt", machine: plan.machine, planId: plan.id, stepId, note: note.trim(),
    status: "new", createdAt: new Date().toISOString(),
  });
};

// The owner's Generate order (planCheck.ts): a plain message to the plan's session, with the kinds asked.
export const sendGenerate = (plan: Plan, kinds: string[], note: string, text: string, w?: RunWith,
  formats: Format[] = [], base: Base = "last") => {
  const id = newId();
  const order = `Generate: ${kinds.join(", ")}${formats.length ? ` as ${formats.join(", ")}` : ""}${kinds.includes("compare") ? ` (compare with ${base})` : ""}${note.trim() ? `. Note: ${note.trim()}` : ""}`;
  return setDoc(doc(db, "commands", id), {
    id, action: "message", machine: plan.machine, sessionId: plan.sessionId, cwd: plan.cwd, prompt: text, ownerText: order,
    planId: plan.id, generate: { kinds, formats, base, note: note.trim() }, status: "new", createdAt: new Date().toISOString(), ...withRun(w),
  });
};

// The owner's approval of a Generate result (planCheck.ts approvals): the bridge moves the ticked files out of tmp/,
// removes tmp/ and deletes the "Generated" results that pointed into it.
export const sendApproveGenerated = (plan: Plan, a: { folder: string; keep: string[]; drop: string[]; kinds?: Record<string, string>; keepTmp?: boolean }) => {
  const id = newId();
  return setDoc(doc(db, "commands", id), {
    id, action: "approve_generated", machine: plan.machine, cwd: plan.cwd, planId: plan.id, ...a,
    status: "new", createdAt: new Date().toISOString(),
  });
};

// The plan's Resume (planCheck.ts): makes what is missing, or resumes the plan, as a plain message to its session.
export const sendPlanCheck = (plan: Plan, text: string) => {
  const id = newId();
  return setDoc(doc(db, "commands", id), {
    id, action: "message", machine: plan.machine, sessionId: plan.sessionId, cwd: plan.cwd, prompt: text, ownerText: text,
    planId: plan.id, planCheck: true, status: "new", createdAt: new Date().toISOString(),
  });
};

// A run paused by the usage limit (the owner's words, 2026-11-09: "I need the continue button inside run tab and session
// tab to do the leftover work manually"; note "auto only the last or the message I choose to auto restart when limit
// lifted"): Continue now, or pick it to continue by itself at the reset.
export const continueRun = (machine: string, target: string) => {
  const id = newId();
  return setDoc(doc(db, "commands", id), { id, action: "continue", machine, target, status: "new", createdAt: new Date().toISOString() });
};
export const setAutoContinue = (machine: string, target: string, on: boolean) => {
  const id = newId();
  return setDoc(doc(db, "commands", id), { id, action: "auto_continue", machine, target, on, status: "new", createdAt: new Date().toISOString() });
};

// The owner's Clear on a finished detached job (2026-12-02: "Add a "Clear" button on done jobs. do this."): the job's
// bridge marks its folder cleared and drops its row; the files stay on that PC.
// F9 extra (the owner, 2026-12-04: "do the extra for F9"): Stop on a running detached job; its bridge ends the command
// with its process tree and the row shows "stopped"
export const stopJob = (machine: string, target: string) => {
  const id = newId();
  return setDoc(doc(db, "commands", id), { id, action: "job_stop", machine, target, status: "new", createdAt: new Date().toISOString() });
};
export const clearJob = (machine: string, target: string) => {
  const id = newId();
  return setDoc(doc(db, "commands", id), { id, action: "job_clear", machine, target, status: "new", createdAt: new Date().toISOString() });
};

export const stopRun = (machine: string, target: string) => {
  const id = newId();
  return setDoc(doc(db, "commands", id), { id, action: "stop", machine, target, status: "new", createdAt: new Date().toISOString() });
};
