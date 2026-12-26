import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { useEndLoad } from "./endLoad";
import { useKept } from "./kept";
import { Popup } from "./Popup";
import { useSource } from "./fs";
import { announce } from "./announce";
import { PlanReading } from "./PlanReading";
import { notRead } from "./data";
import {
  PLAN_KINDS, runAllSteps, runStep, sendPlanMessage, updateBoard, setMaxTogether, setStepPick, stopChain, useHarness, usePlanChain, usePlanPicks, usePlanSteps,
  DEFAULT_EFFORT, DEFAULT_MODEL, useRunPrefs, type BoxPrefs, type Fresh, type PlanPicks, type StepPick,
  checkTicked, runCheck, saveCheckCommand, setPlanRound, tickCheck, useClaims, usePlanRound, useStepChecks, type StepCheck,
  setAutoTick, usePlanRevises, type PlanRevise,
  type InboxItem, type Parts, type Plan, type PlanGenerated, type PlanKind, type PlanStep, type PlanVersion, type Run,
} from "./data";
import { isWaiting } from "./Inbox";
import { boardGaps } from "./boardFormat";
import { LocalImg, openFile, PcText } from "./FileView";
import { askAbout, forPlan, QUOTE_EVENT, quotePart, quoteStep, takeQuote } from "./quote";
import { staleMark, staleness, versionAt } from "./planStale";
import { newestFirst, PAGE, usePlanGenerated } from "./data";
import { Md } from "./Markdown";
import { Example } from "./Example";
import { MoreMenu } from "./MoreMenu";
import { diffLines, linkEntries, PART_NAMES, partLines } from "./planDiff";
import { PHASES, phaseName, phaseOf, phaseOrder, phaseStarts } from "./phases";
import { RULES_EVENT, endedChain, nextPhase } from "./planNext";
import { PlanFoldersSection } from "./PlanFolders";
import IntentBox, { filledIntent, useIntent } from "./IntentBox";
import { RestateBox } from "./Restate";
import { StepChain } from "./StepChain";
import { ForkSection } from "./Forks";
import { usePlanCopies, usePlanMoves, usePlanResults, type PlanCopy, type PlanResult } from "./data";
import { HarnessSection } from "./HarnessView";
import { LedgerSection } from "./LedgerView";
import { GeneratedSection } from "./GeneratedView";
import { buildNote } from "./harness";
import { directNeeds, needsLabel, needsOf, optionalOf, optionalState, selectedState, type OwnNeeds } from "./needs";
import { BESIDE_KINDS, runSelected, sendPhaseOrder } from "./data";
import { RunList, RunWithPicker } from "./Runs";
import { provOf, useBridges } from "./runTarget";
import type { RunWith } from "./data";
import { FoldAll, Section } from "./Section";
import { Clamp } from "./Clamp";
import { OwnerReceipt, ReceiptBox, ReceiptChip } from "./Receipt";
import { ClaimChip, ClaimLine } from "./ClaimChip";
import { usePhone } from "./phone";
import { fitBox } from "./phoneBox";
import { ResizeBox } from "./ResizeBox";
import { StepEvidenceCard } from "./EvidenceView";
import { keyNumber, openItems, sortCheck, sortReply, type Item, type Sorted } from "./reportSort";
import { useStepEvidence, type Material, type StepEvidence, type StepReport } from "./data";
import { dt, tm } from "./fmt";
import { branchMaterials, type BoardMaterial } from "./materials";
import { gloss, SrcLine, type SrcCtx } from "./SourceChip";
import { CoverageBar } from "./Coverage";
import { Chunks, GlanceTest, RulesBox } from "./BoardRules";
import { saveBoardSeen, useBoardSeen } from "./data";
import { liveResult, onceEach, runningNow } from "./cardLive";
import { onSendKey, sendKeyHint } from "./sendKey";

// A plan with six parts (plan from a session; the owner's words, 2026-11-03, in cc/dashboard/SESSION_PLAN.md).
// Plan versions change only with the plan's data; each step shows its own versions, the last reply like a message.

const KIND_NAME = Object.fromEntries(PLAN_KINDS) as Record<PlanKind, string>;
// a version posted by the owner's Update board button (bridge inbox.py refuse_not_board_only): a board-only change
const CHANGE_NAME: Record<string, string> = { ...KIND_NAME, board: "Update board" };
const HINT: Record<PlanKind, string> = {
  qa: "Ask about the plan. Nothing changes; if a change is needed, the session asks you to switch first.",
  goal: "The new goal. Steps that no longer fit change with it. A new plan version.",
  step: "A step, more work or more tests. A new plan version.",
  rule: "Add, edit or remove a rule. Steps that break it are marked. A new plan version.",
  lesson: "Which lesson to check, and what you doubt. The session answers with proof.",
  action: "The work to do: files, commands, fixes. The session does it, asks first for anything outside the plan, reports what it did. No plan version.",
};
const when = (iso: string) => dt(iso);
const PART_LABEL: Record<string, string> = { ...Object.fromEntries(PART_NAMES), cite: "Cite" };
type On = { stepId?: string; part?: string };

function PlanMessage({ plan }: { plan: Plan }) {
  const [kind, setKind] = useState<PlanKind>("qa");
  const [text, setText] = useKept(`plan.${plan.id}`);
  const [intent, setIntent, clearIntent] = useIntent(`plan.${plan.id}`);
  const [w, setW] = useState<RunWith>({});
  const [on, setOn] = useState<On | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [beside, setBeside] = useState(true); // the owner, 2026-12-02: "On by default, untick waits"
  const box = useRef<HTMLTextAreaElement>(null);
  useEffect(() => {
    // Ask, Change or Quote on a step or a part, or "Ask about this" on selected words (quote.ts): the quote lands here
    const fill = () => {
      const q = takeQuote(forPlan(plan.id));
      if (!q) return;
      if (q.kind) setKind(q.kind);
      setOn(q.stepId || q.part ? { stepId: q.stepId, part: q.part } : null);
      setText((t) => (t.trim() ? t.trimEnd() + "\n\n" : "") + q.text + "\n\n");
      setError("");
      setTimeout(() => {
        const el = box.current;
        if (!el) return;
        el.scrollIntoView({ block: "center", behavior: "smooth" });
        el.focus();
        el.setSelectionRange(el.value.length, el.value.length);
      }, 0);
    };
    fill(); // a quote made on another tab, waiting for this plan's box
    window.addEventListener(QUOTE_EVENT, fill);
    return () => window.removeEventListener(QUOTE_EVENT, fill);
  }, [plan.id]);
  async function send() {
    if (!text.trim()) return setError("Write a message first.");
    setBusy(true);
    try {
      await sendPlanMessage(plan, kind, text.trim(), on ?? undefined, w, beside, filledIntent(intent));
      setText("");
      clearIntent();
      setOn(null);
    } catch (e) {
      setError(String((e as { code?: string }).code ?? e));
    }
    setBusy(false);
  }
  return (
    <Section id="plan.message" title="Send a message on this plan" shut>
      <div className="part-kinds">
        {PLAN_KINDS.map(([k, name]) => (
          <button key={k} className={kind === k ? "chip on" : "chip"} onClick={() => setKind(k)}>{name}</button>
        ))}
      </div>
      <textarea ref={box} rows={3} value={text} placeholder={HINT[kind]} onChange={(e) => (setText(e.target.value), setError(""))}
        onKeyDown={onSendKey(send, busy)} />
      <IntentBox id={`plan.${plan.id}.message`} value={intent} set={setIntent} />
      {on && (
        <p className="small muted">
          on {on.stepId ? `step ${on.stepId}` : `part ${PART_LABEL[on.part ?? ""] ?? on.part}`}: the reply shows there{" "}
          <button className="link" onClick={() => setOn(null)}>clear</button>
        </p>
      )}
      {error && <p className="bad small">{error}</p>}
      {BESIDE_KINDS.includes(kind) ? (
        <label className="small" data-beside-tick>
          <input type="checkbox" checked={beside} onChange={(e) => setBeside(e.target.checked)} /> Run beside the steps{" "}
          <span className="muted">{beside
            ? "while a step runs: its own session; waits only if it touches a running step's work or files"
            : "waits for the plan's session, as any message"}</span>
        </label>
      ) : (
        <p className="muted small">It goes to the plan's session with the same wait rule as any message.</p>
      )}
      <RunWithPicker box={plan.machine} value={w} onChange={setW} fresh session={plan.sessionId} />{" "}
      <button className="primary" disabled={busy} onClick={send} title={sendKeyHint()}>Send as {KIND_NAME[kind]}</button>
    </Section>
  );
}

// Ask (Q&A), Change (a step message) or Quote on one step: the step goes quoted into the message box (quote.ts).
// Run on the step's own row (plan page C preview, approved 2026-12-14): the same run as Run step in the step bar, with
// the step's own picks; off in Explore, as the bar.
function RowRun({ plan, st, sv, runs, harness, w, needs }: {
  plan: Plan; st: StepRow; sv?: PlanStep; runs: Run[]; harness: string; w: ReturnType<typeof pickOf>; needs?: string[] | null;
}) {
  const [starting, setStarting] = useState(false);
  const [error, setError] = useState("");
  const going = runs.some((r) => r.planId === plan.id && r.stepId === st.id && (r.status === "new" || r.status === "running"));
  useEffect(() => { if (going) setStarting(false); }, [going]);
  useEffect(() => { if (!starting) return; const t = setTimeout(() => setStarting(false), 15000); return () => clearTimeout(t); }, [starting]);
  return (
    <>
      <button className="chip primary" data-row-run={st.id} disabled={going || starting} aria-busy={starting}
        onClick={() => { setStarting(true); setError(""); runStep(plan, st, harness, w, needs).then(() => announce(`Step ${st.id} started`), (e) => { setStarting(false); setError(String(e?.code ?? e)); }); }}>
        {going ? "Running" : starting ? "Starting" : sv?.state === "done" ? "Run again" : "Run"}
      </button>{" "}
      {error && <span className="bad small">{error} </span>}
    </>
  );
}

function StepActions({ step }: { step: Parts["steps"][number] }) {
  const q = quoteStep(step);
  return (
    <span className="step-actions">
      <button className="chip second" title="Ask about this step: Q&A, nothing changes" onClick={() => askAbout({ text: q, kind: "qa", stepId: step.id })}>Ask</button>
      <button className="chip second" title="Change this step: a new plan version" onClick={() => askAbout({ text: q, kind: "step", stepId: step.id })}>Change</button>
      <button className="chip second" title="Put this step, quoted, in the message box" onClick={() => askAbout({ text: q, stepId: step.id })}>Quote</button>
    </span>
  );
}

// Ask or Quote on a part's header.
function PartActions({ k, name, lines }: { k: string; name: string; lines: string[] }) {
  const q = quotePart(name, lines);
  return (
    <span className="step-actions">
      <button className="chip second" title="Ask about this part: Q&A, nothing changes" onClick={() => askAbout({ text: q, kind: "qa", part: k })}>Ask</button>
      <button className="chip second" title="Put this part, quoted, in the message box" onClick={() => askAbout({ text: q, part: k })}>Quote</button>
    </span>
  );
}

// The messages asked on one step or part, with the session's reply read whole from the PC.
function OnMessages({ runs, plan, where }: { runs: Run[]; plan: Plan; where: On }) {
  // newest first, the newest open (the owner's words, 2026-11-14: "ordering from latest to older")
  const all = newestFirst(runs.filter((r) => r.planId === plan.id && r.kind && (where.stepId ? r.stepId === where.stepId : r.part === where.part)), "createdAt");
  // the newest 10, the rest behind Show more (the owner's words, 2026-11-14: "newest and top 10, the rest show in show more")
  const [count, setCount] = useState(PAGE);
  const list = all.slice(0, count);
  const end = useEndLoad<HTMLButtonElement>(() => setCount((c) => c + PAGE), list.length < all.length, count);
  if (all.length === 0) return null;
  return (
    <div className="on-msgs">
      {/* the owner's pick, 2026-11-12, "Both": each message folds to its header, the newest starts open, and its
          text and reply show 4 lines, then Show more */}
      {list.map((r, i) => (
        <Section key={r.id} id={`plan.msg.${r.id}`} open={i === 0}
          title={<>{KIND_NAME[r.kind!]} · {when(r.createdAt)} · <span className={"status " + r.status}>{r.status}</span></>}>
          <Clamp><Md text={r.ownerText ?? r.prompt ?? ""} cwd={plan.cwd} /></Clamp>
          {(r.status === "done" || r.status === "lost") && (
            <Section id="plan.msg.reply" title="Reply">
              <Clamp><PcText run={r.id} cwd={plan.cwd} /></Clamp>
            </Section>
          )}
        </Section>
      ))}
      {list.length < all.length && (
        <button ref={end} className="link small" onClick={() => setCount(count + PAGE)}>
          Show more ({Math.min(PAGE, all.length - list.length)} older of {all.length - list.length} left)
        </button>
      )}
    </div>
  );
}

const lastOf = (sv?: PlanStep) => sv?.versions[sv.versions.length - 1];
const md = (t: string, plan: Plan) => <Md text={linkEntries(t, plan)} cwd={plan.cwd} />;

// The board, the plan's main look (the owner's words, 2026-11-16: "Make this report become the main look where I can
// see what this plan used for (the meaning), the idea, what is the progress (means what is currently build and progress
// compare with the final product of the plan). Not redunant what I can look at the steps section"; "what is done what
// is important not read papers"; pick "Product board, new fields"). What for and Idea come from parts.board, written by
// the session; each product feature is colored live from its steps' states and open items, so it never goes stale.
type FeatureState = "built" | "open" | "doing" | "failed" | "next";
const FEATURE: Record<FeatureState, string> = {
  built: "built, no open item", open: "built, open item", doing: "being built", failed: "failed", next: "not built",
};
// s7 (plan 44fc4979), rule B4 "One cue per meaning", the owner's pick "Amber = needs you only": one colour per state,
// the same on every board part (ui.css [data-state]): done green, doing blue, next grey, failed red, need amber.
// A feature built with an open item waits for the owner, so it takes the needs-you colour.
const STATE_OF: Record<FeatureState, string> = { built: "done", open: "need", doing: "doing", failed: "failed", next: "next" };
// rule B2, the owner's pick "By meaning": features grouped by state, each group headed by what it holds
const FEATURE_HEAD: Record<FeatureState, string> = {
  built: "Features built", open: "Features with open items", doing: "Features being built", failed: "Features failed", next: "Features not built",
};

// The board's materials, grouped (the owner's pick: the recommended three groups); the session sends only the latest
// version of each, and the bridge drops older vN of the same file.
const MATERIAL_GROUPS: [Material["kind"], string][] = [["story", "Stories"], ["material", "Materials"], ["file", "Other files"]];

function featureOf(ids: string[], steps: PlanStep[]) {
  const svs = ids.map((id) => steps.find((x) => x.stepId === id));
  const lasts = svs.map((sv) => lastOf(sv)).filter((x): x is NonNullable<typeof x> => !!x);
  const open = svs.reduce((n, sv) => { const l = lastOf(sv); return n + (l ? openItems(l.reply, l.report).length : 0); }, 0);
  const st = svs.map((sv) => sv?.state ?? "next");
  const state: FeatureState = !ids.length ? "next" : st.includes("failed") ? "failed"
    : st.every((x) => x === "done") ? (open ? "open" : "built") : st.some((x) => x === "done" || x === "now" || x === "checking") ? "doing" : "next";
  const newest = [...lasts].sort((a, b) => b.at.localeCompare(a.at))[0];
  return { state, open, key: newest ? keyNumber(newest.reply, newest.report) : "" };
}

// s8 glossary hover (the owner's pick "C: Both (section + hover)"): a board label with its meaning on hover or tap
function Term({ parts, name, children }: { parts?: Parts; name: string; children: ReactNode }) {
  const tip = gloss(parts, name);
  return tip ? <span className="term" tabIndex={0} data-tip={tip} data-term={name}>{children}</span> : <>{children}</>;
}

// s6 (the owner, 2026-11-21: "I don't want auto update on all plans, I want the update button so I can do manual update
// for the roll out, the next run steps on a plan will auto generate to selfupdate the work to keep up with latest work"):
// the board's gaps against the latest format and the button that sends this plan's update run; a Run step on a board
// with gaps updates it first (bridge boardformat.py).
function UpdateBoardBar({ plan, gaps }: { plan: Plan; gaps: string[] }) {
  const [sent, setSent] = useState<string | null>(null);
  const [err, setErr] = useState("");
  return (
    <div className="board-update small" data-board-update data-gaps={gaps.length}>
      <button className="chip primary" disabled={!!sent}
        title="Sends one run to this plan's session that brings the board up to the latest format; nothing else changes"
        onClick={() => updateBoard(plan).then(() => setSent(new Date().toLocaleTimeString()), (e) => setErr(String(e)))}>
        Update board
      </button>{" "}
      {sent ? <span>sent {sent}; the run shows in Runs</span>
        : gaps.length ? <span className="muted">{gaps.length} behind the latest format: {gaps.join(" · ")}. The next Run step updates it first.</span>
        : <span className="muted">up to date with the latest format</span>}
      {err && <span className="error"> {err}</span>}
    </div>
  );
}

// Plan page C (the owner, 2026-12-14: Work and Details tabs; "Approve all" on the 36 verdicts via the preview, "look
// good now"): only="now" draws At a glance + Needs you (+ the progress bar in Verify and Done) as the Work tab's Now;
// only="materials" draws the Materials list for the Files section; only="details" draws the rest for the Details tab.
// The step cards move into each step row (StepCardBox), the latest result into the step's Replies (StepChain).
export function ReportBoard({ plan, v, steps, evidence, asked, results, copies, runs = [], onOpenItem, stale, only, bar }: {
  plan: Plan; v: PlanVersion; steps: PlanStep[]; evidence: StepEvidence[]; asked: InboxItem[]; results: PlanResult[]; copies: PlanCopy[]; runs?: Run[]; onOpenItem: (id: string) => void; stale?: string;
  only: "now" | "materials" | "details"; bar?: boolean;
}) {
  const b = v.parts?.board;
  const rows = onceEach(v.parts?.steps ?? []); // each step once (cardLive.ts)
  const running = runningNow(runs, plan.id);
  const feats = (b?.product ?? []).map((f) => ({ ...f, ...featureOf(f.steps, steps) }));
  const count = (s: FeatureState) => feats.filter((f) => f.state === s).length;
  const order: FeatureState[] = ["built", "open", "doing", "failed", "next"];
  const pct = (n: number) => (feats.length ? Math.round((100 * n) / feats.length) : 0);
  const failed = rows.filter((st) => steps.find((x) => x.stepId === st.id)?.state === "failed");
  const waiting = asked.filter(isWaiting);
  const openTotal = rows.reduce((n, st) => { const l = lastOf(steps.find((x) => x.stepId === st.id)); return n + (l ? openItems(l.reply, l.report).length : 0); }, 0);
  const latest = steps.filter((x) => x.state === "done" || x.state === "failed")
    .map((x) => ({ sv: x, last: lastOf(x)! })).filter((x) => x.last).sort((a, b) => b.last.at.localeCompare(a.last.at))[0];
  const latestPic = latest && evidence.find((e) => e.stepId === latest.sv.stepId)?.sets?.[0]?.pictures[0];
  const title = (id: string) => rows.find((st) => st.id === id)?.title ?? id;
  // the session's list plus the files the reports point to (the owner's pick "Cả hai", 2026-11-17), newest of each
  // each branch its own list (plan 765e20f1 s4; the owner, 2026-11-30: "Latest per branch."), the chosen one first
  const lists = b ? branchMaterials(plan, b.materials ?? [], steps, evidence, asked, results, copies) : [];
  const mats = lists[0]?.mats ?? [];
  const perKind = (l: BoardMaterial[]) => MATERIAL_GROUPS.map(([kind, label]) => [label, l.filter((m) => m.kind === kind).length] as const).filter(([, n]) => n).map(([x, n]) => `${x} ${n}`).join(" · ");
  const matGroups = (l: BoardMaterial[]) => MATERIAL_GROUPS.map(([kind, label]) => {
    const list = l.filter((m) => m.kind === kind);
    return list.length > 0 && (
      <div key={kind} className="board-mats">
        <Chunks head={label} items={list.map((m, i) => (
          <SrcLine key={i} ids={m.path ? [m.path] : null} ctx={ctx} className="src-bullet">
            {md(`${m.path ? `[${m.name}](<${m.path}>)` : m.name}${m.note ? ` · ${m.note}` : ""}${m.auto ? " · *tự gom*" : ""}`, plan)}
          </SrcLine>
        ))} />
      </div>
    );
  });
  // source chips (plan 44fc4979 s3): What for and Idea name their sources; the other lines take theirs from the data
  const ctx: SrcCtx = { parts: v.parts, steps, cwd: plan.cwd };
  const ideaSrc = b?.src?.idea ?? [];
  const noSrc = b ? (b.src?.whatFor?.length ? 0 : 1) + b.idea.filter((_, i) => !ideaSrc[i]?.length).length : 0;
  // every chip id the board shows (s4 coverage counts what these chips open): What for, Idea, features, materials,
  // Needs you and Latest result
  const boardIds = b ? [...(b.src?.whatFor ?? []), ...ideaSrc.flat(), ...feats.flatMap((f) => f.steps), ...mats.map((m) => m.path ?? "").filter(Boolean),
    ...failed.map((st) => st.id), ...waiting.map((q) => q.stepId ?? "").filter(Boolean), ...(openTotal > 0 ? ["leftover"] : []),
    ...(latest ? [latest.sv.stepId] : []), ...(b.stepCards ?? []).flatMap((c) => [c.step, ...(c.src ?? [])])] : [];
  const reports = rows.filter((st) => (steps.find((x) => x.stepId === st.id)?.versions ?? []).length > 0).map((st) => ({ id: st.id, title: st.title }));
  const stOf = (id: string) => steps.find((x) => x.stepId === id)?.state ?? "next";
  // s8 step cards (the owner's pick "A: step cards For / How / Result"; the owner's words 2026-11-21: "what the step
  // for, how it will do, what is the result or outcome or benefit"): one card per step, For and How from board data,
  // Result from the step's newest report (its first 2 numbers, else its key number), grouped by state in chunks of 4
  const CARD_STATE: Record<string, string> = { done: "done", now: "doing", checking: "doing", failed: "failed", next: "next" };
  const CARD_GROUPS: [string, string][] = [["doing", "Steps running"], ["failed", "Steps failed"], ["next", "Steps not run yet"], ["done", "Steps done"]];
  const cardOf = (id: string) => b?.stepCards?.find((c) => c.step === id);
  // the owner's words 2026-11-21: "the result must do as i read it i know what has been done and what missed, not
  // number with meaningless": Result = Done (what was done, in words) + Missed; both from the step's
  // newest report since 2026-12-03 (cardLive.ts); the numbers stay behind the step chip
  const openOf = (id: string) => { const l = lastOf(steps.find((x) => x.stepId === id)); return l ? openItems(l.reply, l.report).map((t) => t.split(" → ")[0]) : []; };
  // Done and Missed from the step's newest report, never the card's old words (cardLive.ts; "One place, from the report")
  const resultOf = (id: string, c?: { done?: string; missed?: string }) => liveResult(c, steps.find((x) => x.stepId === id));
  const cards = rows.map((st) => { const c = cardOf(st.id); return { st, c, state: CARD_STATE[stOf(st.id)] ?? "next", result: resultOf(st.id, c) }; });
  const cardKey = (x: (typeof cards)[number]) => `card|${x.st.id}|${x.state}|${x.c?.for ?? ""}|${x.c?.action ?? ""}|${x.c?.how ?? ""}|${x.result.done}|${x.result.missed}`;
  // s7 rule B7, the owner's pick "Bridge, all devices": each line as a key; a key the last look did not hold is changed.
  // The last look is read once when the board opens; the lines shown are saved after they stay the same for 3 s.
  const keys = {
    what: b ? `what|${b.whatFor}` : "", idea: (b?.idea ?? []).map((x) => `idea|${x}`),
    open: `open|${openTotal}`, latest: latest ? `latest|${latest.sv.stepId}|${latest.sv.state}|${latest.last.at}` : "",
  };
  const featKey = (f: { feature: string; state: FeatureState }) => `feat|${f.feature}|${f.state}`;
  const allKeys = [keys.what, ...keys.idea, ...feats.map(featKey), ...failed.map((st) => `failed|${st.id}`),
    ...waiting.map((q) => `wait|${q.id}`), ...(openTotal ? [keys.open] : []), keys.latest, ...cards.map(cardKey)].filter(Boolean);
  const seen = useBoardSeen(plan.id);
  const isCurrent = v.n === plan.current;
  const prev = useMemo(() => (seen.prev ? new Set(seen.prev.lines) : null), [seen.prev]);
  const changed = (k: string) => !!(isCurrent && prev && k && !prev.has(k));
  const nChanged = allKeys.filter(changed).length;
  const keyStr = allKeys.join("\n");
  useEffect(() => {
    if (!seen.loaded || !isCurrent || !b) return;
    if (seen.prev && seen.prev.lines.join("\n") === keyStr) return;
    const t = setTimeout(() => saveBoardSeen(plan.id, v.n, keyStr.split("\n")), 3000);
    return () => clearTimeout(t);
  }, [seen.loaded, keyStr, isCurrent, plan.id, v.n]);
  // s8 (plan 44fc4979), the owner's pick "4-line answer strip": the glance test's 4 questions answered on top, one
  // line each: For (What for), Done (steps done of all), Next (the step running now, else the first not done in plan
  // order), Waits for you (failed steps, questions waiting, open items). The owner's words: "I don't see it yet".
  const doneIds = rows.filter((st) => stOf(st.id) === "done").map((st) => st.id);
  const nowRows = rows.filter((st) => ["now", "checking"].includes(stOf(st.id)));
  const nextRows = nowRows.length ? nowRows : rows.filter((st) => !["done", "failed"].includes(stOf(st.id))).slice(0, 1);
  // the owner's words 2026-11-21: "i don't need what done answer me the count, i want the summarized what has been done":
  // Done lists what each done step did (its card's Done), Next names the running step and the one after, Waits names
  // each item (failed steps, questions, open items by step)
  // the owner's pick 2026-12-03 "One place, from the report": what each done step did is printed once, in its Steps card;
  // At a glance names only the done ids and titles
  const doneLines = cards.filter((x) => x.state === "done").map((x) => ({ id: x.st.id, text: x.st.title }));
  const afterRows = rows.filter((st) => stOf(st.id) === "next" && !nextRows.some((n) => n.id === st.id)).slice(0, 1);
  const waitLines = [...failed.map((st) => ({ id: st.id, text: `${st.title} failed` })),
    ...waiting.map((q) => ({ id: q.stepId ?? "", text: `question: ${q.title}` })),
    ...rows.flatMap((st) => openOf(st.id).map((t) => ({ id: st.id, text: t })))];
  const waitN = failed.length + waiting.length + (openTotal ? 1 : 0);
  const waitText = [failed.length ? `${failed.length} failed` : "", waiting.length ? `${waiting.length} question${waiting.length > 1 ? "s" : ""}` : "",
    openTotal ? `${openTotal} open item${openTotal > 1 ? "s" : ""}` : ""].filter(Boolean).join(" · ");
  // the newest version of the latest step that carries a report (a receipt version after a done report has none)
  const latestReport = latest ? [...latest.sv.versions].reverse().find((x) => x.report)?.report ?? null : null;
  const latestNums = (latestReport?.numbers ?? []).slice(0, 4);
  // Idea in its named sub-groups (ideaGroups, rule B2); a board that names none shows one list and the rule check flags it
  const ideaLine = (x: string, i: number) => (
    <SrcLine key={i} ids={ideaSrc[i] ?? null} ctx={ctx} className="src-bullet" changed={changed(keys.idea[i])}>{md(x, plan)}</SrcLine>);
  const ig = b?.ideaGroups ?? [];
  const igOk = !!b && ig.length > 0 && ig.reduce((n, g) => n + g.count, 0) === b.idea.length;
  let at = 0;
  const ideaGroups = igOk ? ig.map((g) => { const from = at; at += g.count; return { head: g.head, idx: b!.idea.map((_, i) => i).slice(from, at) }; }) : [];
  if (only === "now") return (
    <Section id="plan.now" main stale={stale} title="Now" extra={b ? `${count("built") + count("open")} of ${feats.length} features built${noSrc ? ` · ${noSrc} lines without source` : ""}${v.boardCheck?.fail ? ` · rules: ${v.boardCheck.fail} fail` : ""}${nChanged ? ` · ${nChanged} changed since your last look` : ""}` : "no board yet"}>
      {!b && <p className="small muted">This plan has no board yet: its session adds What for, Idea and the product list with the next plan version.</p>}
      {b && (
        <>
          <div className="board-box glance-strip" data-strip>
            <p className="board-lab"><Term parts={v.parts} name="At a glance">At a glance</Term></p>
            <SrcLine ids={b.src?.whatFor ?? null} ctx={ctx} changed={changed(keys.what)}>
              <p data-strip-line="for"><b><Term parts={v.parts} name="For">For</Term></b> {b.whatFor}</p>
            </SrcLine>
            {/* plan page C (the approved preview: "Done 31 of 32 steps (s101 to s131)"): one line, the list folded under it */}
            <div data-strip-line="done">
              {doneLines.length
                ? <>
                    <p><b data-state="done">Done</b> {doneLines.length} of {rows.length} steps ({doneLines[0].id}{doneLines.length > 1 ? ` to ${doneLines[doneLines.length - 1].id}` : ""})</p>
                    <Section id={`plan.now.done.${plan.id}`} title="Done steps" extra={doneLines.length} open={false}>
                      <Chunks head="Done" state="done" items={doneLines.map((d) => (
                        <SrcLine key={d.id} ids={[d.id]} ctx={ctx} className="src-bullet"><span><b>{d.id}</b> {d.text}</span></SrcLine>))} />
                    </Section>
                  </>
                : <p><b data-state="done">Done</b> nothing yet</p>}
            </div>
            <SrcLine ids={nextRows.length ? nextRows.map((st) => st.id) : ["steps"]} ctx={ctx}>
              <p data-strip-line="next">{nextRows.length
                ? <><b data-state={nowRows.length ? "doing" : "next"}><Term parts={v.parts} name="Next">Next</Term></b> {[...nextRows.map((st) => `${st.id} ${st.title}${nowRows.length ? " (running)" : ""}`),
                    ...afterRows.map((st) => `then ${st.id} ${st.title}`)].join(" · ")}</>
                : failed.length ? <><b data-state="need">Next</b> run the failed {failed.length > 1 ? "steps" : "step"} again: {failed.map((st) => st.id).join(", ")}</>
                : rows.length ? <><b data-state="done">Next</b> every step is done{nextPhase(phaseOf(plan)) ? `: move the plan on to ${phaseName(nextPhase(phaseOf(plan))!)}` : ""}</>
                : <><b data-state="next">Next</b> no steps yet</>}</p>
            </SrcLine>
            {!nextRows.length && !failed.length && rows.length > 0 && isCurrent && <MoveOn plan={plan} runs={runs} fails={v.boardCheck?.fail ?? 0} />}
            {/* who runs what now (the owner, 2026-12-03: "nothing now check what session or thread running what?") */}
            <div data-strip-line="running">{running.length
              ? <Chunks head="Running now" state="doing" items={running.map((r) => (
                  <p key={r.runId} className="src-bullet" data-running={r.runId}><b>{r.stepId || "message"}</b> {r.status} on {r.box} · session {r.session || "not started"} · run {r.runId.slice(0, 8)}{r.since ? ` · since ${when(r.since)}` : ""}</p>))} />
              : <p><b data-state="next">Running now</b> nothing</p>}</div>
            <SrcLine ids={waitN ? [...failed.map((st) => st.id), ...(openTotal ? ["leftover"] : [])] : ["leftover"]} ctx={ctx}
              own={waiting[0] ? { label: "inbox", open: () => onOpenItem(waiting[0].id) } : undefined}>
              <div data-strip-line="waits">{waitLines.length
                ? <Chunks head="Waits for you" state="need" items={waitLines.map((w, i) => (
                    <p key={i} className="src-bullet" data-state="need">{w.id ? <b>{w.id}</b> : null} {w.text}</p>))} />
                : <p><b data-state="done">Waits for you</b> nothing</p>}</div>
            </SrcLine>
          </div>
          {bar && <>
          <div className="board-box" data-now-bar>
            <div className="board-bar" role="img" aria-label={order.map((s) => `${FEATURE[s]} ${count(s)}`).join(", ")}>
              {order.map((s) => count(s) > 0 && <i key={s} className={"f-" + s} data-state={STATE_OF[s]} style={{ width: `${pct(count(s))}%` }} title={`${FEATURE[s]}: ${count(s)} of ${feats.length}`} />)}
            </div>
            <p className="board-legend small">
              {order.filter((s) => count(s)).map((s) => <span key={s}><i className={"sw f-" + s} data-state={STATE_OF[s]} />{FEATURE[s]}: {count(s)} of {feats.length} ({pct(count(s))}%)</span>)}
            </p>
          </div>
          </>}
        </>
      )}
      <div className="board-row">
        <div className="board-box">
          <p className="board-lab">Needs you ({failed.length + waiting.length + (openTotal ? 1 : 0)})</p>
          {failed.length + waiting.length + openTotal === 0 && <p className="small muted">Nothing waits for you.</p>}
          <div className="board-need">
            <Chunks head="Steps failed" state="need" items={failed.map((st) => (
              <SrcLine key={st.id} ids={[st.id]} ctx={ctx} changed={changed(`failed|${st.id}`)}><span className="need" data-state="need">✖ {st.id} {st.title} failed</span></SrcLine>))} />
            <Chunks head="Questions waiting" state="need" items={waiting.map((q) => (
              <SrcLine key={q.id} ids={q.stepId ? [q.stepId] : null} ctx={ctx} own={{ label: "inbox", open: () => onOpenItem(q.id) }} changed={changed(`wait|${q.id}`)}>
                <span className="need" data-state="need">? <button className="link need" onClick={() => onOpenItem(q.id)}>{q.title}</button></span>
              </SrcLine>
            ))} />
            <Chunks head="Open items" state="need" items={openTotal > 0 ? [
              <SrcLine key="o" ids={["leftover"]} ctx={ctx} changed={changed(keys.open)}><span className="need" data-state="need">○ {openTotal} open items</span></SrcLine>] : []} />
          </div>
        </div>
      </div>
    </Section>
  );
  if (only === "materials") return b && lists.some((l) => l.mats.length > 0) ? (
    <>
            <div className="board-box">
              {/* folds like Coverage (the owner, 2026-11-20: "material section got the same problem") */}
              <Section id="plan.board.materials" title={`Materials · latest version of each${lists.length > 1 ? " on the chosen branch" : ""} (${mats.length})`}
                extra={perKind(mats)}>
              <div data-branch="chosen">{matGroups(mats)}</div>
              {lists.slice(1).map((l) => (
                <Section key={l.id} id={`plan.board.materials.${l.id}`} title={`Branch ${l.name} (${l.mats.length})`} extra={perKind(l.mats)} open={false}>
                  <div data-branch={l.id}>{l.mats.length ? matGroups(l.mats) : <p className="small muted">No files on this branch.</p>}</div>
                </Section>
              ))}
              </Section>
            </div>
    </>
  ) : null;
  if (only === "details") return (
    <Section id="plan.board" stale={stale} title="Board details" extra="update, coverage, idea, progress, rules, glossary">
      {v.n === plan.current && <UpdateBoardBar plan={plan} gaps={boardGaps(v.parts)} />}
      {b && (
        <>
          <CoverageBar planId={plan.id} ctx={ctx} base={{ boardIds, goal: v.parts?.goal ?? "", rules: v.parts ? partLines(v.parts, "rules") : [],
            lessons: v.parts ? partLines(v.parts, "lessons") : [], leftover: v.parts?.leftover ?? [], reports }} />
          {b.idea.length > 0 && (
            <div className="board-box">
              <Section id="plan.board.idea" title={`Idea (${b.idea.length})`} extra={igOk ? ideaGroups.map((g) => g.head).join(" · ") : ""}>
              {igOk
                ? ideaGroups.map((g) => <Chunks key={g.head} head={g.head} items={g.idx.map((i) => ideaLine(b.idea[i], i))} />)
                : b.idea.map(ideaLine)}
              </Section>
            </div>
          )}
          <div className="board-box">
            <p className="board-lab"><Term parts={v.parts} name="Progress vs the final product">Progress vs the final product</Term></p>
            <div className="board-bar" role="img" aria-label={order.map((s) => `${FEATURE[s]} ${count(s)}`).join(", ")}>
              {order.map((s) => count(s) > 0 && <i key={s} className={"f-" + s} data-state={STATE_OF[s]} style={{ width: `${pct(count(s))}%` }} title={`${FEATURE[s]}: ${count(s)} of ${feats.length}`} />)}
            </div>
            <p className="board-legend small">
              {order.filter((s) => count(s)).map((s) => <span key={s}><i className={"sw f-" + s} data-state={STATE_OF[s]} />{FEATURE[s]}: {count(s)} of {feats.length} ({pct(count(s))}%)</span>)}
            </p>
            <p className="small muted">each feature takes its color from its steps: all done and nothing open = built; done with open items = open item; any failed = failed</p>
            {order.map((s) => (
              <Chunks key={s} head={FEATURE_HEAD[s]} state={STATE_OF[s]} wrap="board-feats" items={feats.filter((f) => f.state === s).map((f) => (
                <div key={f.feature} className={"board-feat f-" + f.state} data-state={STATE_OF[f.state]} title={f.steps.map(title).join(" · ")}>
                  <SrcLine ids={f.steps.length ? f.steps : null} ctx={ctx} changed={changed(featKey(f))}>
                    <b>{f.feature}</b>
                    <span className="board-key">{f.state === "next" ? FEATURE.next : f.key || FEATURE[f.state]}</span>
                    {f.open > 0 && <span className="small muted">{f.open} open</span>}
                  </SrcLine>
                </div>
              ))} />
            ))}
          </div>
        </>
      )}
      {b && (  // s5: after the board's content, so What for stays near the top (rule B1)
        <div className="board-box"><p className="board-lab"><Term parts={v.parts} name="Rules and glance">Rules and glance</Term></p>
          <RulesBox check={v.boardCheck} ctx={ctx} />
          {/* s8, the owner's pick "Fold it under the board": the board shows the answers; the test sits folded here */}
          <Section id="plan.board.glance" title="Glance test" open={false} extra="folded: the board above shows the answers">
            <GlanceTest plan={plan} version={v.n} />
          </Section>
        </div>
      )}
      {b?.restate && <RestateBox r={b.restate} />}
      {b && (b.glossary?.length ?? 0) > 0 && (
        <div className="board-box" data-glossary={b.glossary!.length}>
          {/* s8, the owner's pick "C: Both (section + hover)": every term of this plan, in groups of 4 */}
          <Section id="plan.board.glossary" title={`Glossary (${b.glossary!.length})`} open={false}
            extra={[...new Set(b.glossary!.map((g) => g.group || "Terms"))].join(" · ")}>
            {[...new Set(b.glossary!.map((g) => g.group || "Terms"))].map((grp) => (
              <Chunks key={grp} head={grp} items={b.glossary!.filter((g) => (g.group || "Terms") === grp).map((g) => (
                <p key={g.term} className="gloss-line" data-gloss={g.term}><b>{g.term}</b> {g.means}</p>))} />
            ))}
          </Section>
        </div>
      )}
    </Section>
  );
  return null;
}

// The board's step card inside its step row (plan page C: "Step cards on the board ... join into each step row"):
// For, Action, How from the board, Done and Missed from the step's newest report (cardLive.ts), as on the board.
export function StepCardBox({ v, stepId, sv }: { v: PlanVersion; stepId: string; sv?: PlanStep }) {
  const c = v.parts?.board?.stepCards?.find((x) => x.step === stepId);
  const r = liveResult(c, sv);
  const line = (name: string, text: ReactNode, k: string) => (
    <p data-card-line={k}><b><Term parts={v.parts} name={name}>{name === "Done (list)" ? "Done" : name}</Term></b> {text}</p>);
  return (
    <div className="step-card in-row" data-step-card={stepId} data-from={r.from}>
      {line("For", c?.for || <span className="muted">not written yet</span>, "for")}
      {line("Action", c?.action || <span className="muted">not written yet</span>, "action")}
      {line("How", c?.how || <span className="muted">not written yet</span>, "how")}
      {line("Done (list)", r.done, "result")}
      {line("Missed", <span data-state={r.missed === "nothing" ? undefined : "need"}>{r.missed}</span>, "missed")}
    </div>
  );
}

function ItemList({ items, plan }: { items: Item[]; plan: Plan }) {
  return (
    <>
      {items.map((it, i) => it.kind === "table"
        ? <div key={i}>{md(it.rows.join("\n"), plan)}</div>
        : <div key={i} className={it.sub ? "report-line sub" : "report-line"}>{md("- " + it.text, plan)}</div>)}
    </>
  );
}

const SORTED_NAMES: [keyof Sorted, string][] = [
  ["built", "Built"], ["numbers", "Numbers"], ["tests", "Tested by"], ["notDone", "Not done → what to do"],
  ["pictures", "Pictures named in the reply"], ["notes", "Notes"],
];

export function ExactFields({ r, plan }: { r: StepReport; plan: Plan }) {
  return (
    <>
      {r.built?.length ? <Section id="step.report.built" title="Built" extra={r.built.length}>{md(r.built.map((b) => `- ${b}`).join("\n"), plan)}</Section> : null}
      {r.numbers?.length ? (
        <Section id="step.report.numbers" title="Numbers" extra={r.numbers.length}>
          <table>
            <thead><tr><th>Metric</th><th>Before</th><th>After</th><th>Measured by</th></tr></thead>
            <tbody>{r.numbers.map((n, i) => <tr key={i}><td>{md(n.metric, plan)}</td><td>{md(n.before || "-", plan)}</td><td><b>{md(n.after, plan)}</b></td><td className="small">{md(n.how, plan)}</td></tr>)}</tbody>
          </table>
        </Section>
      ) : null}
      {r.tests?.length ? (
        <Section id="step.report.tests" title="Tested by" extra={r.tests.length}>
          <table>
            <thead><tr><th>Method</th><th>Result</th></tr></thead>
            <tbody>{r.tests.map((t, i) => <tr key={i}><td>{md(t.method, plan)}</td><td>{md(t.result, plan)}</td></tr>)}</tbody>
          </table>
        </Section>
      ) : null}
      {r.not_done?.length ? <Section id="step.report.notdone" title="Not done → what to do" extra={r.not_done.length}>{md(r.not_done.map((x) => `- ${x.item}${x.fix ? ` → ${x.fix}` : ""}`).join("\n"), plan)}</Section> : null}
    </>
  );
}

// Leftover, open items: every report's "Not done" lines (they cannot go stale), then the plan text's own Leftover.
function LeftoverSection({ plan, v, steps, main }: { plan: Plan; v: PlanVersion; steps: PlanStep[]; main?: boolean }) {
  const fromReports = (v.parts?.steps ?? []).flatMap((st) => {
    const last = lastOf(steps.find((x) => x.stepId === st.id));
    return last ? openItems(last.reply, last.report).map((t) => ({ step: st.id, t })) : [];
  });
  const written = v.parts?.leftover ?? [];
  return (
    <Section id="plan.part.open" main={main} title="Leftover · open items" extra={`${fromReports.length} from the reports · ${written.length} in the plan text`}>
      {fromReports.length === 0 && written.length === 0 && <p className="muted small">Nothing open.</p>}
      {md([...fromReports.map((x) => `- **${x.step}:** ${x.t}`), ...written.map((t) => `- **plan text:** ${t}`)].join("\n"), plan)}
    </Section>
  );
}

// 9. Decisions (the owner's words, 2026-11-10: "I see the missing in images and artifacts after I approved, no where to
// found them so make approved section so something similar so I can see what decisions have been made"): every answered
// question of the plan by round, the option picked with its drawing, image or draft, the owner's note, the version it
// made, and the other options folded.
function DecisionsSection({ plan, versions, asked, onOpenItem, main }: {
  plan: Plan; versions: PlanVersion[]; asked: InboxItem[]; onOpenItem: (id: string) => void; main?: boolean;
}) {
  const qs = asked.filter((q) => q.kind === "question" || q.kind === "suggestion" || q.kind === "result")
    .sort((a, b) => (a.round ?? 0) - (b.round ?? 0) || a.createdAt.localeCompare(b.createdAt));
  const answered = qs.filter((q) => q.answer);
  const rounds = [...new Set(qs.map((q) => q.round ?? 0))];
  const madeIn = (q: InboxItem) => versions.find((v) => v.madeBy?.some((d) => d.id === q.id || (d.title === q.title && d.choice === q.answer?.choice)))?.n;
  return (
    <Section id="plan.part.decisions" main={main} title="9. Decisions" extra={`${answered.length} decided · ${qs.length - answered.length} waiting`}>
      {qs.length === 0 && <p className="muted small">No question asked on this plan yet.</p>}
      {rounds.map((r) => (
        <Section key={r} id={`plan.decisions.round.${r}`} title={r ? `Round on v${r}` : "Before v1"} extra={qs.filter((q) => (q.round ?? 0) === r).length}>
          {qs.filter((q) => (q.round ?? 0) === r).map((q) => {
            const picked = q.answer ? (q.multi ? q.answer.choice.split(", ") : [q.answer.choice]) : [];
            const chosen = q.options.filter((o) => picked.includes(o.label));
            const others = q.options.filter((o) => !picked.includes(o.label));
            const made = q.answer ? madeIn(q) : undefined;
            // one line each, the rest folded (the owner's pick, 2026-11-15: "A")
            return (
              <Section key={q.id} id={`plan.decision.${q.id}`}
                title={<span>{q.title} → {q.answer
                  ? <b>{q.answer.choice || "your own answer"}</b>
                  : <span className="status waiting">waiting for you</span>}
                  <span className="small muted">{made ? ` · made v${made}` : ""}{q.answer ? ` · ${dt(q.answer.at)}` : ""} · {q.kind}</span></span>}>
              <div className="decision">
                <p><button className="link" onClick={() => onOpenItem(q.id)}>Open in the inbox</button></p>
                {q.answer?.text && <p className="small">Your note: <Md line text={q.answer.text} /></p>}
                {q.history?.length ? <p className="small muted">Earlier: {q.history.map((h) => h.choice).join(" → ")}</p> : null}
                {chosen.map((o) => (
                  <div key={o.label} className="decision-pick">
                    {o.detail && <Md className="small muted" text={o.detail} cwd={q.cwd || plan.cwd} />}
                    <KeptExample q={q} o={o} cwd={q.cwd || plan.cwd} />
                  </div>
                ))}
                {q.answer && !chosen.length && <p className="small muted">Your own answer: no option of the list.</p>}
                {q.answer && others.length > 0 && (
                  <Section id="plan.decision.others" title={`Not picked (${others.length})`} open={false}>
                    {others.map((o) => (
                      <div key={o.label} className="decision-pick">
                        <p className="small"><b>{o.label}</b>{o.detail ? <> · <Md line text={o.detail} cwd={q.cwd || plan.cwd} /></> : ""}</p>
                        <KeptExample q={q} o={o} cwd={q.cwd || plan.cwd} />
                      </div>
                    ))}
                  </Section>
                )}
              </div>
              </Section>
            );
          })}
        </Section>
      ))}
    </Section>
  );
}

// An option's example as kept at the answer: image files from the snapshot copy in the plan folder (bridge
// snapshot.py), so a later file with the same name never replaces the picture decided on. A source written after the
// answer, or missing, is marked on the card.
function KeptExample({ q, o, cwd }: { q: InboxItem; o: InboxItem["options"][number]; cwd: string }) {
  const e = o.example;
  if (!e) return null;
  if (e.type !== "image") return <Example e={e} cwd={cwd} />;
  const kept = q.snapshot?.files?.[o.label];
  const shown = kept ? { ...e, before: kept.before ?? e.before, after: kept.after ?? e.after } : e;
  const changed = [e.before, e.after].filter((f) => q.snapshot?.changed?.includes(f));
  const missing = [e.before, e.after].filter((f) => q.snapshot?.missing?.includes(f));
  return (
    <>
      <Example e={shown} cwd={cwd} />
      {!q.snapshot && q.answer && <p className="small wait-fg">Not kept yet: shows the file as it is now (the bridge keeps a copy when it sees the answer).</p>}
      {changed.length > 0 && <p className="small bad">⚠ Written after your answer, so this copy may not be the picture you decided on: {changed.join(", ")}</p>}
      {missing.length > 0 && <p className="small bad">⚠ Missing on the PC at the answer: {missing.join(", ")}</p>}
      {q.snapshot?.pointed && <p className="small muted">✓ Pointed to {q.snapshot.pointed.to.split(/[\\/]/).pop()} on your word ({dt(q.snapshot.pointed.at)})</p>}
      {kept && !q.snapshot?.pointed && !changed.length && !missing.length && <p className="small muted">✓ Kept as at your answer ({dt(q.snapshot!.at)})</p>}
    </>
  );
}

// The Steps bar and the per-step picks (the owner's pick, 2026-11-16: "Bar + per-step picks table"; the owner's words:
// "which can provide me the feature of choosing what runner and model and effort for each step when run?"). One bar on
// top: the step, Run step, Run all (the bridge runs the steps not done in order and stops on a fail, chain.py). Each
// step's runner, model, effort and handoff live in the folded table below, saved per plan (planPicks); Run step and
// Run all both use the step's own row. Runner: Claude only now (the owner's pick: "Claude only now, local later").
type StepRow = Parts["steps"][number];
// untouched, a step shows its plan bridge's Claude setting (the owner, 2026-12-09: "A: per bridge"), else the older one
// setting, else the owner's first picks
export const pickOf = (picks: PlanPicks | null, id: string, prefs: { model?: string; effort?: string; boxes?: Record<string, BoxPrefs> } | null, box = "") => {
  const p = picks?.steps?.[id] ?? {};
  const mine = prefs?.boxes?.[box]?.claude ?? {};
  return { model: p.model || mine.model || prefs?.model || DEFAULT_MODEL, effort: p.effort || mine.effort || prefs?.effort || DEFAULT_EFFORT, fresh: (p.fresh ?? "auto") as Fresh,
    together: !!p.together, heavy: !!p.heavy, needs: p.needs ?? null, ...(typeof p.optional === "boolean" ? { optional: p.optional } : {}) };
};

// Every step is done: the next move is the owner's phase move, offered here with the failing board rules beside it.
function MoveOn({ plan, runs, fails }: { plan: Plan; runs: Run[]; fails: number }) {
  const [error, setError] = useState("");
  const [sent, setSent] = useState(false);
  const [sentAt, setSentAt] = useState(""); // only a refusal of the move pressed here is shown: an old one may not hold any more
  const to = nextPhase(phaseOf(plan));
  const mine = runs.filter((r) => r.planId === plan.id && r.phaseOrder);
  const going = mine.some((r) => r.status === "new" || r.status === "running");
  useEffect(() => { if (!sent) return; const t = setTimeout(() => setSent(false), 15000); return () => clearTimeout(t); }, [sent]);
  useEffect(() => setSent(false), [plan.phase]);
  const refused = mine.filter((r) => r.status === "failed" && r.phase === to && !!sentAt && r.createdAt >= sentAt)[0];
  if (!to && !fails) return null;
  return (
    <div className="actions move-on" data-move-on={to ?? "none"}>
      {to && <button className="primary" disabled={going || (sent && !refused)} title={PHASES.find((p) => p.id === to)?.means}
        onClick={() => { setSent(true); setSentAt(new Date().toISOString()); setError(""); sendPhaseOrder(plan, to, phaseOrder(to)).catch((e) => { setSent(false); setError(String(e?.code ?? e)); }); }}>
        {going || (sent && !refused) ? "Order sent" : `Move to ${phaseName(to)}`}</button>}
      {fails > 0 && <button onClick={() => window.dispatchEvent(new Event(RULES_EVENT))}>See the {fails === 1 ? "failing rule" : `${fails} failing rules`}</button>}
      {refused && !going && <span className="small bad">Last move refused: {refused.error}</span>}
      {error && <span className="small bad">{error}</span>}
    </div>
  );
}

function StepBar({ plan, rows, steps, runs, harness, picks }: {
  plan: Plan; rows: StepRow[]; steps: PlanStep[]; runs: Run[]; harness: string; picks: PlanPicks | null;
}) {
  const chain = usePlanChain(plan.id);
  const prefs = useRunPrefs();
  const [error, setError] = useState("");
  const [pick, setPick] = useState("");
  const [ticked, setTicked] = useState<string[]>([]);
  const done = (id: string) => steps.find((x) => x.stepId === id)?.state === "done";
  const first = rows.find((r) => !done(r.id))?.id ?? rows[0]?.id ?? "";
  const id = rows.some((r) => r.id === pick) ? pick : first;
  const step = rows.find((r) => r.id === id);
  const on = chain?.state === "on";
  const going = runs.some((r) => r.planId === plan.id && r.stepId === id && (r.status === "new" || r.status === "running"));
  // T7 (the owner, 2026-12-12: "All five"): the click shows at once; "Starting" until the run shows as going (15 s at most)
  const [starting, setStarting] = useState("");
  useEffect(() => { if (going || !starting) return; const t = setTimeout(() => setStarting(""), 15000); return () => clearTimeout(t); }, [going, starting]);
  useEffect(() => { if (going) setStarting(""); }, [going]);
  // after every hook above: a plan that moves from Explore to Build on this page keeps the same hooks in the same order
  if (phaseOf(plan) === "explore") return <p className="small muted">Run step, Run selected and Run all are off in Explore: move the plan to Build first.</p>;
  const left = rows.filter((r) => !done(r.id)).length;
  const ended = chain ? endedChain(chain, left) : null; // an old stop is not shown once every step is done (planNext.ts)
  const w = step ? pickOf(picks, step.id, prefs, plan.machine) : null;
  const fail = (e: { code?: string }) => setError(String(e?.code ?? e));
  const max = picks?.maxTogether ?? 2;
  const together = rows.filter((r) => picks?.steps?.[r.id]?.together).length;
  // Run selected: a step done, or waiting for its receipt, is not ticked here (a rerun is Run step)
  const state = (x: string) => steps.find((s) => s.stepId === x)?.state as string | undefined;
  const free = rows.filter((r) => state(r.id) !== "done" && state(r.id) !== "checking");
  const needs = needsOf(rows, picks?.steps);
  const chosen = ticked.filter((x) => free.some((r) => r.id === x));
  const opt = optionalOf(rows, picks?.steps);
  const sel = selectedState(rows, needs, chosen, state, opt);
  const canRun = chosen.filter((x) => sel[x].can);
  return (
    <>
    <div className="run-all step-bar">
      <select value={id} onChange={(e) => setPick(e.target.value)} aria-label="step">
        {rows.map((r) => <option key={r.id} value={r.id}>{r.id} · {done(r.id) ? "done" : "not done"}</option>)}
      </select>
      {/* P9 (the owner's pick for dropdowns, 2026-12-12: "Short text in the box"): the step's title whole beside the box, not cut at 40 inside it */}
      {step && <span className="step-pick-title">{step.title}</span>}
      <button className={left ? "primary" : ""} disabled={!step || going || starting === id}
        aria-busy={starting === id} onClick={() => { if (!step || !w) return; setStarting(id); runStep(plan, step, harness, w, needs[step.id]).then(() => announce(`Step ${id} started`), (e) => { setStarting(""); fail(e); }); }}>{going ? `${id} running` : starting === id ? `Starting ${id}` : step && done(id) ? `Run ${id} again` : `Run step ${id}`}</button>
      {on ? (
        <button className="danger" onClick={() => stopChain(plan.id).catch(fail)}>{chain?.only ? "Stop run selected" : "Stop run all"}</button>
      ) : (
        <button disabled={!left} title={left ? "Each step runs with its own row in Per-step picks" : "Every step is done; rerun one by hand"}
          onClick={() => runAllSteps(plan).catch(fail)}>Run all steps ({left} not done)</button>
      )}
      <label className="small" title="How many steps may run at once, in Run selected and for steps ticked Together (each in its own fresh session)">
        max at once{" "}
        <select value={max} onChange={(e) => setMaxTogether(plan.id, Number(e.target.value)).catch(fail)} aria-label="max at once">
          {[1, 2, 3, 4].map((k) => <option key={k} value={k}>{k}</option>)}
        </select>
      </label>
      {together > 0 && <span className="small muted">{together} ticked Together</span>}
      <label className="small" title="On: the bridge ticks the check command each session proposes, so a done report runs it with no question. Off (default): you tick each one, or answer the inbox question">
        <input type="checkbox" checked={!!picks?.autoTick} onChange={(e) => setAutoTick(plan.id, e.target.checked).catch(fail)} /> Auto-tick checks
      </label>
      {w && <span className="small muted">{id}: Claude · {w.model} · {w.effort} · handoff {w.fresh}</span>}
      {chain && (on || ended) && (
        <span className={"status " + (on ? "running" : ended!.bad ? "failed" : "done")}>
          {on ? `${chain.failing ? `a step failed${chain.held?.length ? `, held: ${chain.held.join(", ")}` : ""}; running` : "running"} ${Object.keys(chain.running ?? {}).join(", ") || chain.stepId || ""}${chain.left ? ` · ${chain.left} left` : ""}` : ended!.text}
        </span>
      )}
      {error && <span className="bad small"> {error}</span>}
    </div>
    <Section id="plan.steps.selected" title="Run selected" extra={`${chosen.length} of ${free.length} ticked`} open={false}>
      {!free.length && <p className="small muted">Every step is done or waits for its receipt.</p>}
      <ul className="sel-list">
        {free.map((r) => {
          const on = chosen.includes(r.id), s = sel[r.id];
          const open = directNeeds(rows, needs, r.id, opt).filter((x) => state(x) !== "done");
          return (
            <li key={r.id} data-sel={r.id}>
              <label><input type="checkbox" checked={on} aria-label={`select ${r.id}`}
                onChange={(e) => setTicked(e.target.checked ? [...chosen, r.id] : chosen.filter((x) => x !== r.id))} /> <b>{r.id}</b> {r.title}</label>{" "}
              <span className={"small " + (on && !s.can ? "bad" : "muted")}>
                needs {needsLabel(needs[r.id])}
                {on ? (s.miss.length ? ` · cannot start: ${s.miss.join(", ")} not done` : s.wait.length ? ` · starts after ${s.wait.join(", ")}` : " · starts now")
                  : open.length ? ` · not done: ${open.join(", ")}` : " · can start"}
              </span>
            </li>
          );
        })}
      </ul>
      <div className="run-all">
        <button className="primary" disabled={!chosen.length || canRun.length < chosen.length || chain?.state === "on"}
          title="Each ticked step runs in its own fresh session, up to max at once; heavy steps run alone; no other step starts"
          onClick={() => runSelected(plan, rows.map((r) => r.id).filter((x) => chosen.includes(x))).then(() => setTicked([])).catch(fail)}>Run selected ({chosen.length})</button>
        {chosen.length > canRun.length && <span className="small bad">Untick the steps that cannot start, tick what they need, or change Needs in Per-step picks.</span>}
      </div>
    </Section>
    </>
  );
}

// One step's needs (the owner's pick, 2026-11-30, "A: Needs list per step": "the session proposes, you edit in Per-step
// picks; not set = as today"): folded to its value; open, the three plain choices and a tick per other step.
function NeedsCell({ id, rows, step, own, now, set }: {
  id: string; rows: StepRow[]; step: StepRow; own: OwnNeeds; now: string[] | null; set: (n: OwnNeeds) => void;
}) {
  const kind = Array.isArray(own) ? (own.length ? "list" : "none") : own === "earlier" ? "earlier" : "session";
  const names = `needs.${id}`;
  const choice = (k: string, label: string, n: OwnNeeds) => (
    <label key={k} className="small"><input type="radio" name={names} checked={kind === k} onChange={() => set(n)} /> {label}</label>
  );
  return (
    <details className="needs-cell" data-needs={id}>
      <summary className="small">{needsLabel(now)}{kind === "session" && Array.isArray(step.needs) ? " · session" : ""}</summary>
      {choice("session", `session's: ${Array.isArray(step.needs) ? needsLabel(step.needs) : "not set"}`, null)}
      {choice("earlier", "all earlier (as today)", "earlier")}
      {choice("none", "none: any time", [])}
      {rows.filter((r) => r.id !== id).map((r) => (
        <label key={r.id} className="small" title={r.title}><input type="checkbox" aria-label={`${id} needs ${r.id}`} checked={!!now?.includes(r.id)}
          onChange={(e) => set(e.target.checked ? [...(now ?? []), r.id] : (now ?? []).filter((x) => x !== r.id))} /> {r.id}</label>
      ))}
    </details>
  );
}

// The optional tick (the owner, 2026-12-03, plan b903c5db: "thêm optional tick cho steps để ghi nhớ và tôi duyệt step
// nào optional step nào không"; pick "Tick trên thẻ bước, chủ duyệt"): the session proposes, the owner ticks. A proposal
// not yet ticked shows amber (needs you); the owner's tick or untick is kept in Per-step picks.
export function OptionalTick({ step, rows, set }: { step: StepRow; rows?: PlanPicks["steps"]; set: (on: boolean) => void }) {
  const s = optionalState(step, rows);
  return (
    <label className={"optional-tick" + (s === "proposed" ? " needs-you" : "")} data-optional={s || "none"}
      title={s === "proposed" ? "The session proposes this step optional: tick to approve, or leave it required"
        : "Optional: never waited for, its fail holds no step"}
      onClick={(e) => e.stopPropagation()}>
      <input type="checkbox" checked={s === "yes"} aria-label={`${step.id} optional`} onChange={(e) => set(e.target.checked)} />
      {" "}Optional{s === "proposed" ? " (proposed)" : ""}
    </label>
  );
}

function PicksTable({ plan, rows, picks }: { plan: Plan; rows: StepRow[]; picks: PlanPicks | null }) {
  const prefs = useRunPrefs();
  // the plan's bridge's own Claude list (the owner, 2026-12-09: "A: each bridge publishes its list"); steps run there
  const claude = provOf(useBridges().find((b) => b.name === plan.machine), "claude").models;
  const [error, setError] = useState("");
  const [open, setOpen] = useState(""); // the step whose picks popup is open
  // a change saves the step's whole row as shown, so the row always names exactly what runs
  const set = (id: string, change: Partial<StepPick>) =>
    setStepPick(plan.id, id, { ...pickOf(picks, id, prefs, plan.machine), ...change }).catch((e) => setError(String(e?.code ?? e)));
  const saved = rows.filter((r) => picks?.steps?.[r.id]).length;
  const needs = needsOf(rows, picks?.steps);
  return (
    <Section id="plan.steps.picks" title="Per-step picks" extra={`runner, model, effort, handoff, together, heavy, needs, optional · ${saved} of ${rows.length} set, the rest follow the Runs tab`} open={false}>
      {/* P10 C (the owner, 2026-12-13: "I want to see only the title, the rest move to a "..." button when clicked then show
          a popup to config"): each step shows its whole title; its picks open in a popup from the … button */}
      <ul className="picks-list">
        {rows.map((r) => {
          const w = pickOf(picks, r.id, prefs, plan.machine);
          const own = !!picks?.steps?.[r.id];
          return (
            <li key={r.id} data-step={r.id}>
              <span className="picks-title"><b>{r.id}</b> {r.title}{own ? "" : <span className="small muted"> · Runs tab</span>}</span>
              <button type="button" className="picks-more" aria-label={`${r.id} picks`} title="Runner, model, effort, handoff, together, heavy, needs, optional"
                onClick={() => setOpen(r.id)}>…</button>
              {open === r.id && (
                <Popup className="modal picks-pop" back="modal-back" quiet label={`${r.id} picks`} leave onClose={() => setOpen("")}>
                    <h3><b>{r.id}</b> {r.title}</h3>
                    <div className="picks-grid">
                      <label>Runner
                        <select autoFocus value="claude" aria-label={`${r.id} runner`} onChange={() => undefined}>
                          <option value="claude">Claude</option>
                          <option value="local" disabled>local model (needs agent stage)</option>
                        </select>
                      </label>
                      <label>Model
                        <select value={w.model} aria-label={`${r.id} model`} onChange={(e) => set(r.id, { model: e.target.value })}>
                          {!claude.some((m) => m.name === w.model) && <option value={w.model}>{w.model} (not on {plan.machine})</option>}
                          {claude.map((m) => <option key={m.name} value={m.name}>{m.name}</option>)}
                        </select>
                      </label>
                      <label>Effort
                        <select value={w.effort} aria-label={`${r.id} effort`} onChange={(e) => set(r.id, { effort: e.target.value })}>
                          {(claude.find((m) => m.name === w.model)?.efforts ?? [w.effort]).map((k) => <option key={k} value={k}>{k}</option>)}
                        </select>
                      </label>
                      <label>Handoff
                        <select value={w.fresh} aria-label={`${r.id} handoff`} onChange={(e) => set(r.id, { fresh: e.target.value as Fresh })}>
                          <option value="auto">auto</option>
                          <option value="always">fresh with a handoff</option>
                          <option value="never">resume as is</option>
                        </select>
                      </label>
                      <label title="May run beside other ticked steps, each in its own fresh session">
                        <input type="checkbox" checked={w.together} aria-label={`${r.id} together`} onChange={(e) => set(r.id, { together: e.target.checked })} /> Together</label>
                      <label title="Blender, Unreal, GPU: runs alone, even when ticked Together">
                        <input type="checkbox" checked={w.heavy} aria-label={`${r.id} heavy`} onChange={(e) => set(r.id, { heavy: e.target.checked })} /> Heavy</label>
                      <div title="The steps that must be done first. None: it can start any time. Not set: every step before it">Needs
                        <NeedsCell id={r.id} rows={rows} step={r} own={w.needs} now={needs[r.id]} set={(n) => set(r.id, { needs: n })} /></div>
                      <div title="Your tick: an optional step is never waited for and its fail holds no step">Optional
                        <OptionalTick step={r} rows={picks?.steps} set={(on) => set(r.id, { optional: on })} /></div>
                    </div>
                    {error && <p className="bad small">{error}</p>}
                    <div className="row-btns"><button type="button" onClick={() => setOpen("")}>Close</button></div>
                </Popup>
              )}
            </li>
          );
        })}
      </ul>
      {error && <p className="bad small">{error}</p>}
    </Section>
  );
}

function DiffBlock({ a, b }: { a: string[]; b: string[] }) {
  const d = diffLines(a, b);
  if (!d.some((x) => x.op !== "same")) return <p className="muted small">No change.</p>;
  return (
    <pre className="ex-diff diff">
      {d.map((x, i) => (
        <div key={i} className={x.op === "same" ? "" : x.op}>{(x.op === "add" ? "+ " : x.op === "del" ? "- " : "  ") + x.text}</div>
      ))}
    </pre>
  );
}

function Part({ k, parts, before, plan }: { k: keyof Parts; parts: Parts; before?: Parts; plan: Plan }) {
  if (before) return <DiffBlock a={partLines(before, k)} b={partLines(parts, k)} />;
  const md = (t: string) => <Md text={linkEntries(t, plan)} cwd={plan.cwd} />;
  switch (k) {
    case "board":
      return md(partLines(parts, "board").map((x) => `- ${x}`).join("\n") || "none yet");
    case "goal":
    case "summary":
    case "cite":
      return md(parts[k] ?? "");
    case "rules":
      return (
        <table>
          <thead><tr><th>Rule</th><th>Source</th></tr></thead>
          <tbody>{parts.rules.map((r, i) => <tr key={i}><td>{md(r.rule)}</td><td className="small">{md(r.source)}</td></tr>)}</tbody>
        </table>
      );
    case "lessons":
      return (
        <table>
          <thead><tr><th>Lesson</th><th>Taught by</th><th>Applied in</th></tr></thead>
          <tbody>
            {parts.lessons.map((l, i) => (
              <tr key={i}><td>{md(l.lesson)}</td><td className="small">{md(l.taughtBy)}</td><td className="small">{md(l.appliedIn)}</td></tr>
            ))}
          </tbody>
        </table>
      );
    case "leftover":
      return md(parts.leftover.map((x) => `- ${x}`).join("\n") || "none");
    case "steps":
      // the raw step text, as the session reads it (the Steps section shows them with their states and runs)
      return (
        <table>
          <thead><tr><th>Step</th><th>Does</th><th>Check</th><th>Needs</th></tr></thead>
          <tbody>{parts.steps.map((s) => <tr key={s.id}><td>{s.id} · {s.title}</td><td>{md(s.does)}</td><td className="small">{md(s.check)}</td><td className="small">{needsLabel(s.needs)}</td></tr>)}</tbody>
        </table>
      );
  }
}

// F6: this plan's round: hours and window share against the budget, the report when it is over, and the owner's button
function RoundBudget({ plan }: { plan: Plan }) {
  const r = usePlanRound(plan.id);
  const [busy, setBusy] = useState(false);
  const act = (op: "on" | "off" | "next") => { setBusy(true); setPlanRound(plan.machine, plan.id, op).finally(() => setTimeout(() => setBusy(false), 3000)); };
  const on = !!r?.on;
  const last = r?.reports?.[r.reports.length - 1];
  return (
    <Section id="plan.round" title="Round budget" extra={on ? `round ${r!.round} · ${r!.state === "over" ? "over" : "open"} · ${r!.hoursUsed.toFixed(2)} of ${r!.budgetHours} h · ${r!.windowPct.toFixed(1)} of ${r!.budgetWindowPct}%` : "off"}>
      {!on && <p className="muted small">Off for this plan. On: one round is 6 agent-hours and 30% of the 5-hour window.</p>}
      {on && (
        <div data-round={r!.state}>
          <p className="small">Hours <progress max={r!.budgetHours} value={Math.min(r!.hoursUsed, r!.budgetHours)} /> {r!.hoursUsed.toFixed(2)} of {r!.budgetHours} h</p>
          <p className="small">Window <progress max={r!.budgetWindowPct} value={Math.min(r!.windowPct, r!.budgetWindowPct)} /> {r!.windowPct.toFixed(1)} of {r!.budgetWindowPct}%</p>
          {r!.state === "over" && last && (
            <ul className="list small" data-round-report>
              <li><b>Round {last.round} over:</b> {last.why}</li>
              <li>Spent {last.hoursUsed.toFixed(2)} h, {last.windowPct.toFixed(1)}% window, ${last.usd.toFixed(2)}, {last.runs.length} runs</li>
              <li>Paused runs: {last.paused.length}</li>
              <li>Steps not done: {last.stepsOpen.join(", ") || "none"}</li>
            </ul>
          )}
        </div>
      )}
      <p>
        {!on && <button disabled={busy} onClick={() => act("on")}>Turn on rounds</button>}
        {on && r!.state === "over" && <button disabled={busy} data-round-next onClick={() => act("next")}>Open round {r!.round + 1}</button>}
        {on && <> <button disabled={busy} onClick={() => act("off")}>Turn off</button></>}
      </p>
    </Section>
  );
}

// Plan page C (the owner, 2026-12-14): "I like the option C" (Work and Details tabs); keys "Alt + 1 / Alt + 2"; Work
// "By phase (Recommended)"; the 36 verdicts approved on the preview ("look good now"). Work shows what the phase needs;
// Details holds every other section, folded. Nothing is removed: each section sits on Work or on Details.
export function PartsView({ plan, versions, items, runs, runsRead, itemsRead, onOpenItem, tab = "work", generate, held, graph }: {
  plan: Plan; versions: PlanVersion[]; items: InboxItem[]; runs: Run[]; runsRead: boolean; itemsRead: boolean; onOpenItem: (id: string) => void;
  tab?: "work" | "details"; generate?: ReactNode; held?: ReactNode; graph?: ReactNode;
}) {
  const source = useSource();
  const root = useRef<HTMLDivElement>(null);
  const stepRows = usePlanSteps(plan.id);
  const steps = stepRows ?? [];
  const checks = useStepChecks(plan.id);
  const claims = useClaims(plan.id);
  const evidence = useStepEvidence(plan.id);
  const ticks = useHarness(plan.id);
  const generated = usePlanGenerated(plan.id);
  const [checked, setChecked] = useState<string | null>(null); // when Check plan was pressed
  const picks = usePlanPicks(plan.id);
  const revises = usePlanRevises(plan.id);
  const runResults = usePlanResults(plan.id);
  const copies = usePlanCopies(plan.id);
  const moves = usePlanMoves(plan.id);
  const prefs = useRunPrefs(); // the step rows' Run (RowRun)
  const harnessNote = buildNote(versions.find((x) => x.n === plan.current)?.harness, ticks);
  const withParts = versions.filter((v) => v.parts).sort((a, b) => a.n - b.n);
  const [picked, setPicked] = useState<number | null>(null);
  const [diff, setDiff] = useState(false);
  const v = withParts.find((x) => x.n === picked) ?? withParts[withParts.length - 1];
  const reading = notRead({ "step status": stepRows, runs: runsRead, results: runResults, "folder copies": copies, moves, checks, evidence,
    "harness ticks": ticks, generated, "step picks": picks, revises, claims, questions: itemsRead });
  if (reading.length) return <PlanReading what={reading} stuck={source.stuck} />;
  if (!v?.parts) return <p className="muted">The plan's first version is still being written.</p>;
  const parent = withParts.find((x) => x.n === (v.parent ?? v.n - 1));
  // a version whose whole record is not read yet (usePlanVersions reads display rows first) is never shown as empty
  if (v.slim || (diff && parent?.slim)) return <PlanReading what={[`version v${v.slim ? v.n : parent!.n}`]} stuck={source.stuck} />;
  const before = diff ? parent?.parts : undefined;
  const asked = items.filter((i) => i.planId === plan.id);
  const msgs = runs.filter((r) => r.planId === plan.id || (r.action === "plan" && r.id === plan.source?.commandId));
  const stale = staleness(plan, versions, ticks, generated, steps, runs);
  const behind = stale.filter((r) => !r.ok).length;
  const phase = phaseOf(plan);
  const needs = needsOf(v.parts.steps, picks?.steps);
  const runsOn = phase === "build" || phase === "verify" || phase === "optimize";
  // what the Work tab shows in each phase (the owner's pick 2026-12-14, "By phase"); those sections open on every load
  // there, as the Now block (the owner's pick 2026-11-16 "Board open, rest folded" kept for every other section)
  const PHASE_WORK: Record<string, string[]> = { explore: ["harness", "ledger"], build: ["steps"], verify: ["steps", "leftover"], remove: ["leftover", "files"], optimize: ["steps"], done: ["decisions", "files"] };
  const workIds = PHASE_WORK[phase] ?? PHASE_WORK.build;
  const on = Object.fromEntries(["steps", "files", "harness", "ledger", "leftover", "decisions"].map((k) => [k, tab === "work" && workIds.includes(k)])) as Record<string, boolean>;
  const board = (only: "now" | "materials" | "details") => (
    <ReportBoard plan={plan} v={v} steps={steps} evidence={evidence} asked={asked} results={runResults} copies={copies} runs={msgs} onOpenItem={onOpenItem}
      stale={v.n === plan.current ? staleMark(stale, "board") : undefined} only={only} bar={phase === "verify" || phase === "done"} />
  );
  const stepsSec = (
      <Section key="steps" id="plan.part.steps" main={on.steps} title="Steps" extra={`${v.parts.steps.length} steps · ${steps.filter((x) => x.state === "done").length} done · ${revises.length} revises`} stale={staleMark(stale, "results")}>
        {before && <DiffBlock a={partLines(before, "steps")} b={partLines(v.parts, "steps")} />}
        {!before && v.n === plan.current && (
          <>
            <StepBar plan={plan} rows={v.parts.steps} runs={runs} harness={harnessNote} picks={picks}
              steps={steps.filter((x) => v.parts!.steps.some((st) => st.id === x.stepId))} />
            {phase !== "explore" && <PicksTable plan={plan} rows={v.parts.steps} picks={picks} />}
            <RevisesSection plan={plan} revises={revises} due={Object.keys(plan.reviseDue ?? {})} />
          </>
        )}
        {v.parts.steps.map((st) => {
          const sv = steps.find((x) => x.stepId === st.id);
          const qs = asked.filter((i) => i.stepId === st.id);
          return (
            // the owner's pick, 2026-11-12, "All folded": every step starts folded to its header line
            <Section key={st.id} id={`plan.step.${plan.id}.${st.id}`} open={false}
              title={<span data-step={st.id}>
                <span className={"step-state " + (sv?.state ?? "next")}>{sv?.state ?? "next"}</span>
                <b>{st.id} · {st.title}</b>{st.new && <span className="tag" title="Work the session's record does not hold">new</span>}
                {" "}<span className="tag" data-step-v={st.v ?? 1} title={`The step's own version: its text (title, does, check) changed ${(st.v ?? 1) - 1} times${st.vSince ? `; this text since plan v${st.vSince}` : ""}`}>v{st.v ?? 1}</span>
                {" "}{phase !== "explore" && v.n === plan.current && <OptionalTick step={st} rows={picks?.steps}
                  set={(on) => setStepPick(plan.id, st.id, { ...(picks?.steps?.[st.id] ?? {}), optional: on }).catch(() => undefined)} />}
                {" "}<ReceiptChip sv={sv} c={checks.find((x) => x.stepId === st.id)} />
                {claims.filter((x) => x.kind === "step" && x.stepId === st.id).map((x) => <span key={x.key}>{" "}<ClaimChip c={x} /></span>)}
              </span>}
              tools={sv ? <MoreMenu path={`planSteps/${plan.id}_${st.id}`} /> : undefined}>
              <div className="step-row" data-step={st.id}>
              <StepCardBox v={v} stepId={st.id} sv={sv} />
              <p className="step-tools">
                {runsOn && v.n === plan.current && <RowRun plan={plan} st={st} sv={sv} runs={runs} harness={harnessNote} w={pickOf(picks, st.id, prefs, plan.machine)} needs={needs[st.id]} />}
                <StepActions step={st} />
              </p>
              {claims.filter((x) => x.kind === "step" && x.stepId === st.id).map((x) => <ClaimLine key={x.key} c={x} />)}
              <StepChain plan={plan} stepId={st.id} steps={v.parts!.steps} needs={needsOf(v.parts!.steps, picks?.steps)} sv={sv}
                results={runResults} copies={copies} moves={moves} runs={runs} />
              <StepEvidenceCard plan={plan} id={st.id} title={`Pictures · ${st.title}`} done={sv?.state === "done"} e={evidence.find((e) => e.stepId === st.id)} />
              <StepRevises id={st.id} revises={revises} />
              <ReceiptBox sv={sv} c={checks.find((x) => x.stepId === st.id)} />
              <OwnerReceipt plan={plan} sv={sv} />
              <StepCheckBox plan={plan} stepId={st.id} c={checks.find((x) => x.stepId === st.id)} done={sv?.state === "done" || sv?.state === "failed" || sv?.state === "checking"} />
              {qs.map((q) => (
                <p key={q.id} className="small">
                  <button className="link" onClick={() => onOpenItem(q.id)}>{q.title}</button>{" "}
                  <span className={isWaiting(q) ? "wait-fg" : "muted"}>{isWaiting(q) ? "waiting for you" : q.answer?.choice ?? q.status}</span>
                </p>
              ))}
              <Section id={`plan.steptext.${plan.id}.${st.id}`} title="Step text and check" extra="as the session reads it" open={false}>
                <Md text={linkEntries(`${st.does}\n\n**Check:** ${st.check}`, plan)} cwd={plan.cwd} />
              </Section>
              </div>
            </Section>
          );
        })}
      </Section>
  );
  // messages on the plan, not on a step: a message on a step shows in that step's Replies (StepChain)
  const planMsgs = msgs.filter((r) => !r.stepId && !r.answerStep);
  const messageSec = (
    <div key="message">
      <PlanMessage plan={plan} />
      {planMsgs.length > 0 && <RunList runs={planMsgs} title="Messages on this plan" paged />}
    </div>
  );
  const harnessSec = <HarnessSection key="harness" plan={plan} v={v} parent={parent} stale={staleMark(stale, "harness")} main={on.harness} />;
  const ledgerSec = <LedgerSection key="ledger" plan={plan} v={v} main={on.ledger} />;
  const leftoverSec = <LeftoverSection key="leftover" plan={plan} v={v} steps={steps} main={on.leftover} />;
  // which version a decision was made in is in the whole versions only: while some are still display rows (usePlanVersions
  // reads those first) the list waits with a loading line, never a list with part of its lines (the owner, 2026-12-24: "fix it")
  const decisionsSec = versions.some((x) => x.slim)
    ? <Section key="decisions" id="plan.part.decisions" main={on.decisions} title="9. Decisions" extra="loading the older versions"><p className="muted" aria-busy="true" data-older-reading>Loading the older versions</p></Section>
    : <DecisionsSection key="decisions" plan={plan} versions={versions} asked={asked} onOpenItem={onOpenItem} main={on.decisions} />;
  // Files (the owner's pick: "join into Files"): Generate and check, the approved Generated files and the board's Materials
  const filesSec = (
    <Section key="files" id="plan.files" main={on.files} title="Files" extra="generate, generated, materials" stale={staleMark(stale, "generated")}>
      {generate}
      <GeneratedSection plan={plan} v={v} stale={staleMark(stale, "generated")} />
      {board("materials")}
    </Section>
  );
  const SEC: Record<string, ReactNode> = { steps: stepsSec, files: filesSec, harness: harnessSec, ledger: ledgerSec, leftover: leftoverSec, decisions: decisionsSec };
  const work = workIds.map((k) => SEC[k]);
  const onWork = (x: ReactNode) => work.includes(x);
  return (
    <FoldAll.Provider value={true}>
    <div ref={root} data-quote-plan={plan.id} data-plan-tab={tab}>
      {tab === "work" ? (
        <>
          {board("now")}
          {held}
          {work}
          {messageSec}
        </>
      ) : (
        <>
          <Section id="plan.versions" title="Versions" extra={`v${v.n}${v.n === plan.current ? " · current" : ""} of v${plan.current}${behind ? ` · ${behind} behind` : ""}`}>
      <div className="chips">
        {withParts.map((x) => {
          const starts = phaseStarts(withParts).get(x.n);
          return (
            <span key={x.n} className="chip-group">
              {starts && <span className="phase-div small">{phaseName(starts)}</span>}
              <button className={x.n === v.n ? "chip on" : "chip"} onClick={() => setPicked(x.n)}>
                v{x.n}{x.n === plan.current ? " · current" : ""}
              </button>
            </span>
          );
        })}
        {parent?.parts && (
          <button className={diff ? "chip on" : "chip"} onClick={() => setDiff(!diff)}>Changes from v{parent.n}</button>
        )}
        <button className="chip primary" onClick={() => setChecked(tm(Date.now()))} title="Does every section follow the current version?">
          Check plan{behind ? ` · ${behind} behind` : ""}
        </button>
      </div>
      {checked && (
        // the owner's pick, 2026-11-10: "Both": the list with the fix per line, and a mark on each section header
        <ul className="check-list">
          {stale.map((r) => (
            <li key={r.section}>
              <span className={"dot " + (r.ok ? "ok" : "stale")} />
              <span className="small"><b>{r.section}</b>: {r.note}{r.fix ? <> → {r.fix}</> : null}</span>
            </li>
          ))}
          <li><span className="small muted">checked {checked} against v{v.n}; the marks on the section headers show the same live</span></li>
        </ul>
      )}
      <p className="change-note small">
        v{v.n} · {when(v.createdAt)} · {v.change ? <b>{CHANGE_NAME[v.change.kind]}</b> : null}
        {v.change ? `: ${v.change.message}` : v.note} <MoreMenu path={`planVersions/${plan.id}_v${v.n}`} />
      </p>
          </Section>
          {[stepsSec, decisionsSec, filesSec, leftoverSec, harnessSec, ledgerSec].filter((x) => !onWork(x))}
          {board("details")}
          <RoundBudget plan={plan} />
          <ForkSection plan={plan} />
          <PlanFoldersSection plan={plan} />
          {graph}
      {plan.source && (
        <Section id="plan.source" title="Read from" extra={`session ${plan.source.sessionId.slice(0, 8)} · ${plan.source.pages.length} pages`} open={false}>
          <ul>
            {plan.source.pages.map((p) => (
              <li key={p.file}>
                <code className="file-link" role="button" onClick={() => openFile(p.file, plan.source!.pagesDir)}>{p.file}</code>{" "}
                <span className="muted small">entries #{p.first} to #{p.last}</span>
              </li>
            ))}
          </ul>
        </Section>
      )}

      {/* the plan text as the session reads it, at the end (the owner's words, 2026-11-15: "the 'Plan text folded,
          unchanged' should be show in the end so I still can see the raw data which LLM can see as its database") */}
      <Section id="plan.part.raw" title="Plan text · raw, as the session reads it" extra={`v${v.n} · board, goal, summary, rules, lessons, leftover, steps`}>

      {PART_NAMES.map(([k, name]) => (
        <Section key={k} id={`plan.part.${k}`} title={name} stale={v.n === plan.current ? staleMark(stale, k) : undefined}
          tools={<PartActions k={k} name={name} lines={partLines(v.parts!, k)} />}>
          <div data-part={k}>
            <Part k={k} parts={v.parts!} before={before} plan={plan} />
          </div>
          <OnMessages runs={runs} plan={plan} where={{ part: k }} />
        </Section>
      ))}

      {(v.parts.cite || before?.cite) && (
        // the owner's words, 2026-11-05: "move what the plan read ... out into the cite section like generated section"
        <Section id="plan.part.cite" title="Cite" extra="your words this plan reads" open={false}
          tools={<PartActions k="cite" name="Cite" lines={partLines(v.parts!, "cite")} />}>
          <div data-part="cite">
            <Part k="cite" parts={v.parts} before={before} plan={plan} />
          </div>
          <OnMessages runs={runs} plan={plan} where={{ part: "cite" }} />
        </Section>
      )}

      </Section>
        </>
      )}
    </div>
    </FoldAll.Provider>
  );
}

// Step check runner (step i8; the owner's picks 2026-11-12: "Session proposes, you edit + tick", "On done + a Run check
// button", "Step turns failed, chain stops", "PowerShell, plan folder, 10 min"). The bridge runs only a ticked command;
// an edit unticks it. Its last run shows the exit code, the time and the last lines of output.
function StepCheckBox({ plan, stepId, c, done }: { plan: Plan; stepId: string; c?: StepCheck; done: boolean }) {
  const [text, setText] = useKept(`check.${plan.id}.${stepId}`, c?.command ?? "");
  const phone = usePhone();
  // the box grows to its whole wrapped text (measured, not guessed from the length)
  const grow = useRef<HTMLTextAreaElement>(null);
  useEffect(() => {
    const t = grow.current;
    if (!t) return;
    if (phone) fitBox(t); // phones: the shared fit, up to a share of the screen (phoneBox.ts)
    else (t.style.height = "auto", t.style.height = t.scrollHeight + 2 + "px");
  }, [text, phone]);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const ok = checkTicked(c);
  const changed = text.trim() !== (c?.command ?? "").trim();
  const going = c?.state === "queued" || c?.state === "running";
  const r = c?.last;
  async function act(f: () => Promise<unknown>) {
    setBusy(true);
    setErr("");
    try {
      await f();
    } catch (e) {
      setErr(String((e as { code?: string; message?: string }).message ?? e));
    }
    setBusy(false);
  }
  return (
    <div className="stepcheck" data-check={stepId}>
      <div className="stepcheck-row">
        <span className="small muted">Check command{c?.proposedBy ? ` (${c.proposedBy === "session" ? "proposed by the session" : "edited by you"})` : ""}</span>
        {/* the owner's pick, 2026-11-16: "2-line box on phones", note "make it become text wrap so can display multiple
            lines"; the owner, 2026-12-04: "give me a resizable box in this place": on every screen the command wraps, the
            box grows to show all of it and its corner drags it taller */}
        <textarea ref={grow} className="mono stepcheck-cmd" value={text} rows={phone ? 2 : 1}
          placeholder="none yet: the session proposes one, or type it" onChange={(e) => setText(e.target.value.replace(/\n/g, " "))} />
        {changed && <button disabled={busy || !text.trim()} onClick={() => act(() => saveCheckCommand(plan.id, stepId, text))}>Save</button>}
        {c?.command && !changed && (
          <label className="small stepcheck-tick">
            <input type="checkbox" checked={ok} disabled={busy} onChange={(e) => act(() => tickCheck(c, e.target.checked))} />
            {ok ? "ticked: the bridge runs it" : "tick to let the bridge run it"}
          </label>
        )}
        {c && ok && !changed && (
          <button className="primary" disabled={busy || going} onClick={() => act(() => runCheck(plan, c))}>
            {c.state === "running" ? "Running" : c.state === "queued" ? "Queued" : "Run check"}
          </button>
        )}
      </div>
      {err && <p className="bad small">{err}</p>}
      {done && c?.command && !ok && !r && <p className="small muted">not ticked: not run on the done report</p>}
      {r && (
        <div className="stepcheck-last">
          <span className={r.exit === 0 ? "check-chip pass" : "check-chip fail"}>
            {r.timedOut ? "stopped at 10 min" : `exit ${r.exit}`}
          </span>{" "}
          <span className="small muted">{r.seconds} s · on {r.trigger === "done" ? "the done report" : "Run check"} · {dt(r.endedAt)}</span>
          {r.command !== c?.command && <span className="small muted"> · ran: <code>{r.command}</code></span>}
          <ResizeBox watch={r.tail ?? ""}><pre className="mono check-out">{r.tail || "(no output)"}</pre></ResizeBox>
        </div>
      )}
    </div>
  );
}

// B, the revise after each step's result (the owner, 2026-11-25: "any work will change the plan and show it out, so the
// step in future will have the flexible the adjust due to previous step result"): every revise, newest first, and the
// steps whose revise is still due (the next step waits for it).
const reviseLine = (r: PlanRevise) =>
  r.change === "none" ? "no change · every step keeps its version"
    : `plan v${r.planVersion} · ${r.changed.map((c) => `${c.id} ${c.from ? `v${c.from}` : "new"}→v${c.to}`).join(", ") || "no step text changed"}`;

function RevisesSection({ plan, revises, due }: { plan: Plan; revises: PlanRevise[]; due: string[] }) {
  return (
    <Section id={`plan.steps.revises.${plan.id}`} title="Revises after each step"
      extra={`${revises.length} posted · ${revises.filter((r) => r.change === "steps").length} changed steps${due.length ? ` · due: ${due.join(", ")}` : ""}`} open={false}>
      {due.length > 0 && <p className="small wait-fg">Revise due after {due.join(", ")}: the next step starts after the session posts it.</p>}
      {!revises.length && <p className="small muted">No revise yet. Each done or failed step gets one.</p>}
      <ul className="small">
        {[...revises].reverse().map((r) => (
          <li key={r.id}><b>after {r.after}</b> round {r.round} ({r.result}, step v{r.stepV}) · {reviseLine(r)} · {r.why} <span className="muted">{dt(r.at)}</span></li>
        ))}
      </ul>
    </Section>
  );
}

function StepRevises({ id, revises }: { id: string; revises: PlanRevise[] }) {
  const after = revises.filter((r) => r.after === id);
  const changed = revises.filter((r) => r.changed.some((c) => c.id === id));
  if (!after.length && !changed.length) return null;
  return (
    <ul className="small">
      {after.map((r) => <li key={r.id}>Revise after round {r.round}: {reviseLine(r)} · {r.why}</li>)}
      {changed.map((r) => {
        const c = r.changed.find((x) => x.id === id)!;
        return <li key={`c${r.id}`}>Changed by the revise after {r.after}: {c.from ? `v${c.from}` : "new"}→v{c.to} · {r.why}</li>;
      })}
    </ul>
  );
}
