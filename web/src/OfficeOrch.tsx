// The Office as the orchestration layer (the owner, 2026-12-20: "make the office can do like agent orchestration layer my
// dashboard currently have, can start session plan run and check status with least steps as possible and see the status
// direcly"; picked "A. All 4 parts", note "has a button to hide the HUD ... all the run new menu and list need to have hide
// button, the two + button remove the word "here""; "Keep Rerun only"). Four parts over the live town, each with its own
// hide: the order dock (+ Session, + Plan: the page's own Start form, live counts, Now), the Now panel (every live run and
// every plan with steps left, each with its own button), the ask boxes of the two halls and the floor's run strip
// (Run the next step, Run all, Rerun failed, Stop, a live line). Each button sends the same order as the Plan page.
import { useEffect, useRef, useState } from "react";
import { Popup } from "./Popup";
import { runAllSteps, runSelected, runStep, startRun, stopChain, stopRun, useHarness, usePlanChain, usePlanPicks, usePlanRuns, usePlanSteps,
  usePlanVersions, useRunById, useRunPrefs, useVersionSteps, type InboxItem, type Plan, type PlanStep, type Project, type Run, type UiApp } from "./data";
import { useRunTarget } from "./runTarget";
import { RunsOn } from "./RunsOn";
import { onSendKey, sendKeyHint } from "./sendKey";
import { buildNote } from "./harness";
import { needsOf } from "./needs";
import { pickOf } from "./PlanParts";
import { phaseName, phaseOf } from "./phases";
import { announce } from "./announce";
import { ago, cutAt } from "./fmt";
import type { Tower } from "./office3d/model";
import { STATUS_ASK, askedAdd, askedList, leaderPrompt, uxAskedAdd, uxAskedList, type Asked } from "./reportLeader";
import { appState, checkPrompt } from "./ProjectApps";
import { InboxView } from "./Inbox";
import { RunAgents } from "./RunAgents";
import { useOfficeNav } from "./OfficePane";
import { RunActs } from "./OfficeSession";
import "./office-orch.css";

const LIVE = new Set(["new", "waiting", "running", "paused", "stopping"]);
/** a folded part stays folded on the next visit */
export function useFold(key: string, first = false): [boolean, (v: boolean) => void] {
  const k = "aad.office.fold." + key;
  const [v, setV] = useState(() => { try { return (localStorage.getItem(k) ?? (first ? "1" : "0")) === "1"; } catch { return first; } });
  return [v, (x) => { setV(x); try { localStorage.setItem(k, x ? "1" : "0"); } catch { /* no storage */ } }];
}
/** a text box keeps its draft in this browser until it is sent (the owner, 2026-12-20: "This textbox in the office view need
 * to save a cache version so user won't need to retype again") */
export function useDraft(key: string): [string, (v: string) => void] {
  const k = "aad.office.draft." + key;
  const [v, setV] = useState(() => { try { return localStorage.getItem(k) ?? ""; } catch { return ""; } });
  return [v, (x) => { setV(x); try { if (x) localStorage.setItem(k, x); else localStorage.removeItem(k); } catch { /* no storage */ } }];
}
// Live means at work now (the owner, 2026-12-20: "the 7 live only show running and live task, run, plan ... the run free will
// need to list in there too, not paused not waiting ... the paused and waiting need another place to show")
export const RUN_AT_WORK = new Set(["new", "running", "stopping"]), RUN_HELD = new Set(["paused", "waiting"]);
export type FreeLive = { id: string; t: string };
/** a run's state and its time: "failed 3h ago", "running, started 5m ago" */
export const runTime = (r: Run, word: string = r.status) => (r.endedAt ? `${word} ${ago(r.endedAt)}` : `${word}, started ${ago(r.startedAt ?? r.createdAt)}`);
const err = (e: unknown) => String((e as { code?: string })?.code ?? e);
// a run is named by its plan and step, else by its session's title (which follows the last work), never by a notice's text
const runTitle = (r: Run, plans: Plan[], names: Map<string, string>) => {
  const p = r.planId ? plans.find((x) => x.id === r.planId) : undefined;
  if (p) return p.title;
  return (r.sessionId && names.get(r.sessionId)) || (r.ownerText || r.prompt || "Session").split(/\s+/).slice(0, 8).join(" ");
};

export type Panel = { kind: "now"; show: "live" | "held" | "failed" | "all" } | { kind: "ask" } | { kind: "uxask" } | { kind: "report"; project: string } | null;

/** The order dock: + Session, + Plan, the live counts, Now; "–" folds it to one chip of counts. */
export function OrderDock({ live, held, waits, failed, panel, setPanel, onWaits, waitsOpen, onStart }: { waitsOpen: boolean; onStart?: (plan: boolean) => void; live: number; held: number; waits: number; failed: number; panel: Panel;
  setPanel: (p: Panel) => void; onWaits: () => void }) {
  const [fold, setFold] = useFold("dock");
  // the dock's height goes to its parent as --oo-dock-h, so an open panel stands above the dock and never covers it (phone)
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const el = ref.current, host = el?.parentElement; if (!el || !host) return;
    const put = () => host.style.setProperty("--oo-dock-h", `${Math.ceil(el.getBoundingClientRect().height)}px`);
    put(); const ro = new ResizeObserver(put); ro.observe(el); return () => ro.disconnect();
  }, [fold]);
  if (fold) return (
    <div ref={ref} className="oo-dock oo-folded" role="toolbar" aria-label="Orders">
      <button className="oo-b oo-st" title="Show the buttons" onClick={() => setFold(false)}>▴ {counts([live, "running"], [held, "on hold"], [waits, "waiting"], [failed, "failed"])}</button>
    </div>
  );
  const showing = (show: string) => panel?.kind === "now" && panel.show === show;
  const tog = (p: Exclude<Panel, null>) => setPanel(panel && panel.kind === p.kind && JSON.stringify(panel) === JSON.stringify(p) ? null : p);
  return (
    <div ref={ref} className="oo-dock" role="toolbar" aria-label="Orders">
      {onStart && <><button className="oo-b oo-go" title="Start a session" onClick={() => { setPanel(null); onStart(false); }}>+ Session</button>
        <button className="oo-b oo-go2" title="Start a plan" onClick={() => { setPanel(null); onStart(true); }}>+ Plan</button>
        <span className="oo-sep" aria-hidden="true" /></>}
      <button className={"oo-b oo-st oo-wide" + (live ? "" : " zero")} aria-expanded={showing("live")} title="At work now: running runs and live free sessions" onClick={() => tog({ kind: "now", show: "live" })}><i className="live" /><b>{live}</b> running</button>
      {(held > 0 || showing("held")) && <button className="oo-b oo-st oo-wide" aria-expanded={showing("held")} title="Runs on hold: paused or waiting" onClick={() => tog({ kind: "now", show: "held" })}><i /><b>{held}</b> on hold</button>}
      <button className={"oo-b oo-st" + (waits ? "" : " zero")} aria-expanded={waitsOpen} title="Questions and results that wait for you" onClick={onWaits}><i className="wait" /><b>{waits}</b> waiting</button>
      {(failed > 0 || showing("failed")) && <button className="oo-b oo-st oo-wide" aria-expanded={showing("failed")} title="Runs that failed in the last 24 hours" onClick={() => tog({ kind: "now", show: "failed" })}><i className="bad" /><b>{failed}</b> failed</button>}
      <button className="oo-b oo-st oo-narrow" aria-expanded={showing("all")} title="Every run, and every plan with steps left" onClick={() => tog({ kind: "now", show: "all" })}>{counts([live, "running"], [held, "on hold"], [failed, "failed"])}</button>
      <button className="oo-b oo-st oo-wide" aria-expanded={showing("all")} title="Every run, and every plan with steps left" onClick={() => tog({ kind: "now", show: "all" })}>All work</button>
      <button className="oo-b oo-st" title="Fold this bar" aria-label="Fold this bar" onClick={() => { setPanel(null); setFold(true); }}>▾</button>
    </div>
  );
}

/** "1 running · 4 failed": the counts that are not zero, the first one always */
const counts = (...n: [number, string][]) => n.filter(([k], i) => k || !i).map(([k, w]) => `${k} ${w}`).join(" · ");
const TITLE = { all: "All work", live: "Running now", held: "On hold", failed: "Failed in the last 24 hours" };
/** The head of every Office panel: its title, a count, and the way out */
export const PanelHead = ({ title, n, onClose }: { title: React.ReactNode; n?: number; onClose: () => void }) => (
  <h3><span>{title}{!!n && <i className="oo-n">{n}</i>}</span><button className="oo-x" aria-label="Close" title="Close (Esc)" onClick={onClose}>✕</button></h3>
);
/** One run, session or plan in an Office panel, the same everywhere: a state dot, its title, one line of facts, why it failed, its buttons */
export function Row({ dot, title, facts, why, bar, children, ...data }: { dot: "live" | "wait" | "bad" | "done" | ""; title: string; facts: (string | false | undefined | null)[]; why?: string; bar?: React.ReactNode; children?: React.ReactNode } & Record<`data-${string}`, string | undefined>) {
  return (
    <div className="oo-row" {...data}>
      <i className={"oo-dot " + dot} aria-hidden="true" />
      <div className="oo-what"><b>{title}</b><em>{facts.filter(Boolean).join(" · ")}</em>{why && <span className="oo-bad">{why}</span>}</div>
      {bar}
      <div className="oo-acts">{children}</div>
    </div>
  );
}

/** Every live run, the failed runs of the last 24 h and every open plan with steps left, in groups, one row each with its button. */
export function NowPanel({ names, show, live, free, held, failed, plans, steps, towers, onClose, onFloor, onOpenSession }: { names: Map<string, string>; show: "live" | "held" | "failed" | "all"; live: Run[]; free: FreeLive[]; held: Run[]; failed: Run[];
  plans: Plan[]; steps: PlanStep[]; towers: Tower[]; onClose: () => void; onFloor: (project: string, plan: string) => void; onOpenSession?: (id: string) => void }) {
  const where = (planId?: string) => towers.find((t) => t.plans.some((p) => p.id === planId));
  // a plan of an archived project has no house, so it is not offered here
  const open = plans.filter((p) => p.status === "open" && phaseOf(p) !== "done" && where(p.id)).sort((a, b) => (b.updatedAt ?? "").localeCompare(a.updatedAt ?? ""));
  const boxes = new Set([...live, ...held, ...failed].map((r) => r.machine)).size > 1; // the box is a fact only when there is more than one
  // G7 (the owner, 2026-12-30: "A. Build in the Office"): Open goes to the run's own pane (its live text, jobs, agents,
  // Continue, Stop); a paused run has Continue on its row, a waiting one Cancel and Send anyway (Runs.tsx RunList)
  const nav = useOfficeNav();
  const runRow = (r: Run) => {
    const t = where(r.planId), bad = r.status === "failed", hold = RUN_HELD.has(r.status);
    const subOnly = !!r.agentsAtWork && !RUN_AT_WORK.has(r.status);
    const state = subOnly ? `agents at work (${r.agentsAtWork})` : runTime(r);
    return (
      <Row key={r.id} data-run={r.id} dot={bad ? "bad" : hold ? "wait" : "live"} title={runTitle(r, plans, names)}
        facts={[t?.name ?? (r.planId ? "" : "No plan"), r.stepId && `step ${r.stepId}`, state, boxes && r.machine, r.headline?.now]} why={bad && r.error ? cutAt(r.error, 160) : ""}>
        {nav ? <button className="oo-b oo-st" data-act="open" onClick={() => nav.openRun(r.id)}>Open run</button>
          : t && r.planId ? <button className="oo-b oo-st" data-act="open" onClick={() => onFloor(t.id, r.planId!)}>Open plan</button>
          : r.sessionId && onOpenSession ? <button className="oo-b oo-st" data-act="open" onClick={() => onOpenSession(r.sessionId!)}>Open session ↗</button> : null}
        {hold && <RunActs r={r} stop={false} />}
        {!bad && !subOnly && <StopRun run={r} />}
      </Row>
    );
  };
  const all = show === "all";
  const group = (kind: "live" | "held" | "failed", n: number, none: string, rows: React.ReactNode) => (all ? n > 0 : show === kind) && (
    <section key={kind}>{all && <h4 className="oo-sub">{TITLE[kind]}<i className="oo-n">{n}</i></h4>}{rows}{!n && <p className="oo-none">{none}</p>}</section>);
  const count = { live: live.length + free.length, held: held.length, failed: failed.length, all: 0 };
  return (
    <Popup className="oo-panel oo-now" label={TITLE[show]} onClose={onClose}>
      <PanelHead title={TITLE[show]} n={count[show]} onClose={onClose} />
      <div className="oo-scroll">
        {group("live", count.live, "Nothing runs now.", <>{live.map(runRow)}{free.map((f) => (
          <Row key={f.id} data-free={f.id} dot="live" title={names.get(f.id) || f.t} facts={["No plan", "running"]}>
            {onOpenSession && <button className="oo-b oo-st" data-act="open" onClick={() => onOpenSession(f.id)}>Open session ↗</button>}
          </Row>))}</>)}
        {group("held", held.length, "No run is paused or waiting.", held.map(runRow))}
        {group("failed", failed.length, "No run failed in the last 24 hours.", failed.map(runRow))}
        {all && open.length > 0 && <section><h4 className="oo-sub">Plans with steps left</h4>{open.map((p) => <PlanRow key={p.id} plan={p} steps={steps} tower={where(p.id)} onFloor={onFloor} />)}</section>}
        {all && !count.live && !held.length && !failed.length && !open.length && <p className="oo-none">No work yet. Start a session or a plan below.</p>}
      </div>
    </Popup>
  );
}

/** Stop asks once more on the same button; leaving the button takes the question back */
function StopRun({ run }: { run: Run }) {
  const [armed, setArmed] = useState(false), [note, setNote] = useState("");
  if (note) return <span className="oo-note">{note}</span>;
  return <button className="oo-b oo-stop" onBlur={() => setArmed(false)} onClick={() => (armed ? stopRun(run.machine, run.id).then(() => setNote("Stop sent"), (e) => setNote(err(e))) : setArmed(true))}>{armed ? "Yes, stop it" : "Stop"}</button>;
}

const stepsText = (n: number) => `${n} step${n === 1 ? "" : "s"}`;
function PlanRow({ plan, steps, tower, onFloor }: { plan: Plan; steps: PlanStep[]; tower?: Tower; onFloor: (project: string, plan: string) => void }) {
  const list = useVersionSteps(plan.id, plan.current);
  const chain = usePlanChain(plan.id);
  const [note, setNote] = useState("");
  if (!list) return null;
  const st = (id: string) => steps.find((s) => s.planId === plan.id && s.stepId === id)?.state;
  const done = list.filter((s) => st(s.id) === "done").length, bad = list.filter((s) => st(s.id) === "failed").length, left = list.length - done;
  const ph = phaseOf(plan), explore = ph === "explore";
  if (!explore && (!list.length || !left)) return null;
  const on = chain?.state === "on";
  return (
    <Row data-plan={plan.id} dot={on ? "live" : bad ? "bad" : ""} title={plan.title}
      facts={[tower?.name, phaseName(ph), explore ? "runs start in Build" : `${done} of ${list.length} done`, !explore && bad > 0 && `${bad} failed`, on && "running", note]}
      bar={!explore && <div className="oo-bar" title={`${done} done, ${bad} failed, ${stepsText(list.length)}`}><s style={{ width: `${(done / list.length) * 100}%` }} /><u style={{ width: `${(bad / list.length) * 100}%` }} /></div>}>
      {!explore && (on ? <button className="oo-b oo-stop" onClick={() => stopChain(plan.id).then(() => setNote("stop sent"), (e) => setNote(err(e)))}>Stop all</button>
        : <button className="oo-b oo-st" title="Run every step that is left, one after the other" onClick={() => runAllSteps(plan).then(() => { setNote("Run all sent"); announce(`Run all sent: ${plan.title}`); }, (e) => setNote(err(e)))}>▶ Run {stepsText(left)}</button>)}
      {tower && <button className="oo-b oo-st" onClick={() => onFloor(tower.id, plan.id)}>Open plan</button>}
    </Row>
  );
}

/** The ask box of the Report leader, in the mothership's hall (the owner, 2026-12-24: "the leader will be the main interact
 * agent which user can ask this leader to get the report from other projects"; 2026-12-25: "build the ask box"). One ask
 * starts one free session that reads the projects' records, read-only, and posts its report as a result card; the asks
 * sent from this browser stand under the box, each with its state and its answer. The same look and fields as Start. */
export function AskSheet({ items, onClose, onOpenItem, onOpenSession, onStatus }: { items: InboxItem[]; onClose: () => void; onOpenItem?: (id: string) => void; onOpenSession?: (id: string) => void;
  /** PREVIEW the report flight: "start" on the press of Report on every project, "run" with its run id, "fail" */ onStatus?: (k: "start" | "run" | "fail", id?: string) => void }) {
  const { t, setRaw, bridges } = useRunTarget("", true);
  const [text, setText] = useDraft("ask.report");
  const [busy, setBusy] = useState(false), [error, setError] = useState(""), [folder, setFolder] = useState("");
  const [asked, setAsked] = useState<Asked[]>(askedList);
  const folders = t.bridge?.folders ?? [];
  const path = folders.some((f) => f.path === folder) ? folder : folders[0]?.path || "";
  // fixed: the one-press status report (the owner, 2026-12-25: "box and report dialog to report the status or ask the leader to report")
  const go = async (fixed?: string) => {
    // PREVIEW the report flight (the owner, 2026-12-31): the press of Report on every project starts it; check builds only:
    // sessionStorage aad.office.rf.dry = 1 starts the flight with no run (the checks hold every write)
    const flight = fixed === STATUS_ASK ? onStatus : undefined; let dry = false; try { dry = sessionStorage.getItem("aad.office.rf.dry") === "1"; } catch { /* no storage */ }
    if (flight && dry) { flight("start"); flight("run", ""); return; }
    if (t.why) return setError(t.why);
    if (!(fixed ?? text).trim()) return setError("Write what you want to know first.");
    if (!path) return setError(`No work folder on ${t.box}. Add one in its bridge settings.`);
    setBusy(true); flight?.("start");
    try {
      const q = (fixed ?? text).trim(), id = await startRun(t.box, path, leaderPrompt(q), { model: t.model, effort: t.effort }, true, false, { ownerText: q }); flight?.("run", id);
      setAsked(askedAdd({ id, q, at: new Date().toISOString() })); announce("Asked the Report leader"); if (!fixed) setText("");
    } catch (e) { setError(err(e)); flight?.("fail"); }
    setBusy(false);
  };
  return (
    <Popup className="oo-panel oo-start oo-ask" label="Ask the Report leader" focus={false} onClose={onClose}>
      <PanelHead title="Ask the Report leader" onClose={onClose} />
      <div className="oo-box">
        <textarea rows={3} autoFocus value={text} placeholder={`What do you want to know from your projects? (${sendKeyHint()})`}
          onKeyDown={onSendKey(() => go(), busy)} onChange={(e) => { setText(e.target.value); setError(""); }} />
        <div className="oo-tools">
          <RunsOn t={t} bridges={bridges} set={(r) => (setRaw(r), setError(""))} claudeOnly folders={folders} path={path} onFolder={setFolder} />
          <button className="primary" disabled={busy || !text.trim()} title={text.trim() ? undefined : "Write what you want to know first"} onClick={() => go()}>{busy ? "Asking" : "Ask"}</button>
        </div>
      </div>
      {error && <p className="oo-bad">{error}</p>}
      <div className="ask-end"><button className="oo-b oo-st" disabled={busy} title={STATUS_ASK} onClick={() => go(STATUS_ASK)}>Report on every project</button></div>
      <em className="guide">One run reads the projects' records, read-only; the report comes as a card</em>
      {asked.length > 0 && <h4 className="oo-sub">Asked before<i className="oo-n">{asked.length}</i></h4>}
      {asked.slice(0, 5).map((a) => <AskRow key={a.id} a={a} items={items} onOpenItem={onOpenItem} onOpenSession={onOpenSession} />)}
    </Popup>
  );
}
/** The ask box of the UI/UX leader, in the gate hall of the UI/UX Hall tower (the owner, 2026-12-25: "I want 'check <app>'
 * from her, like the Report leader's Ask"). Every app with a UI is a row with its state and a Check button; one press
 * starts one run of the ui-ux checker inside the app's project (the same run as Check on the Projects page), which
 * writes its measure on the app's row. The checks asked from this browser stand under the list, each with its state. */
export function UxAskSheet({ projects, items, onClose, onOpenItem, onOpenSession }: { projects: Project[]; items: InboxItem[]; onClose: () => void; onOpenItem?: (id: string) => void; onOpenSession?: (id: string) => void }) {
  const { t, setRaw, bridges } = useRunTarget("", true);
  const [busy, setBusy] = useState(""), [error, setError] = useState(""), [folder, setFolder] = useState("");
  const [asked, setAsked] = useState<Asked[]>(uxAskedList);
  const folders = t.bridge?.folders ?? [];
  const path = folders.some((f) => f.path === folder) ? folder : folders[0]?.path || "";
  const rows = projects.flatMap((p) => (p.apps ?? []).map((a) => ({ p, a })));
  const go = async (p: Project, a: UiApp) => {
    if (t.why) return setError(t.why);
    if (!path) return setError(`No work folder on ${t.box}. Add one in its bridge settings.`);
    setBusy(p.id + ":" + a.name); setError("");
    try {
      const q = `check ${a.name}`, id = await startRun(t.box, path, checkPrompt(p, a), { model: t.model, effort: t.effort }, true, false, { project: p.id, ownerText: q });
      setAsked(uxAskedAdd({ id, q: `${q} · ${p.name}`, at: new Date().toISOString() })); announce(`Asked the UI/UX leader to check ${a.name}`);
    } catch (e) { setError(err(e)); }
    setBusy("");
  };
  return (
    <Popup className="oo-panel oo-start oo-ask oo-uxask" label="Ask the UI/UX leader" focus={false} onClose={onClose}>
      <PanelHead title="Ask the UI/UX leader" onClose={onClose} />
      {!rows.length && <p className="oo-none">No apps yet. Mark a project's apps on the Projects page, fold "Apps with UI".</p>}
      {rows.map(({ p, a }) => { const [txt, cls] = appState(a); return (
        <Row key={p.id + ":" + a.name} data-uxapp={a.name} dot={cls === "ux-fail" ? "bad" : cls === "ux-clear" ? "done" : ""} title={a.name} facts={[p.name, txt, a.kind === "build" && "a build has no measure yet"]}>
          {a.kind !== "build" && <button className="oo-b oo-st" disabled={!!busy} title={`Start one check of ${a.name} inside ${p.name}`} onClick={() => go(p, a)}>{busy === p.id + ":" + a.name ? "Asking" : "Check it"}</button>}
        </Row>); })}
      {error && <p className="oo-bad">{error}</p>}
      <div className="oo-tools"><span className="muted">A check runs with</span>
        <RunsOn t={t} bridges={bridges} set={(r) => (setRaw(r), setError(""))} claudeOnly folders={folders} path={path} onFolder={setFolder} /></div>
      <em className="guide">One run checks the app inside its project; the measure lands on the app's row</em>
      {asked.length > 0 && <h4 className="oo-sub">Asked before<i className="oo-n">{asked.length}</i></h4>}
      {asked.slice(0, 5).map((a) => <AskRow key={a.id} a={a} items={items} onOpenItem={onOpenItem} onOpenSession={onOpenSession} />)}
    </Popup>
  );
}
/** One ask: its run read by id (however old), its state now, and the leader's result card when it is there. The card's
 * whole body opens inside the leader's panel with Approve, Reject, the note and Open in Inbox at its end, open by itself
 * while it waits for review (the owner, 2026-12-27, on the Office review body: "apply the report and the check so that
 * each avatar can have their panel to show the details and push it"). */
function AskRow({ a, items, onOpenItem, onOpenSession }: { a: Asked; items: InboxItem[]; onOpenItem?: (id: string) => void; onOpenSession?: (id: string) => void }) {
  const r = useRunById(a.id), sid = r?.sessionId;
  const card = sid ? items.filter((x) => x.kind === "result" && x.sessionId === sid && (x.createdAt ?? "") >= a.at.slice(0, 19)).sort((x, y) => (y.createdAt ?? "").localeCompare(x.createdAt ?? ""))[0] : undefined;
  const live = !!r && LIVE.has(r.status), bad = !!r && (r.status === "failed" || r.status === "lost" || r.status === "stopped" || r.status === "cancelled");
  const state = card ? "answered" : r === undefined ? "reading" : !r ? "sent" : live ? (r.status === "paused" || r.status === "waiting" ? r.status : "running") : bad ? r.status : "no report";
  const more = card ? card.title : r === undefined ? "" : !r ? "the bridge has not taken it yet" : live ? r.headline?.now ?? "" : bad ? r.error ?? "" : "the run ended with no result card";
  const waiting = !!card && card.status === "open";
  const [shut, setShut] = useState<boolean | null>(null), open = !!card && (shut === null ? !waiting : shut) === false;
  return (<>
    <Row data-ask={a.id} data-state={state} dot={card ? (waiting ? "wait" : "done") : bad ? "bad" : live ? (r.status === "paused" || r.status === "waiting" ? "wait" : "live") : ""} title={a.q} facts={[`${state} · asked ${ago(a.at)}`, !bad && more]} why={bad ? more : ""}>
      {card ? <button className="oo-b oo-st" aria-expanded={open} data-act="details" onClick={() => setShut(open)}>{open ? "Hide the report" : "Read the report"}</button>
        : sid && onOpenSession ? <button className="oo-b oo-st" onClick={() => onOpenSession(sid)}>Open session ↗</button> : null}
      {live && r && <StopRun run={r} />}
    </Row>
    {/* the agents the leader's run sent (reporters, subagents), the rows of the run view (the owner, 2026-12-27: "I doubt
        leader in office view won't have it too", his pick "A. All 4 parts") */}
    {r && <div className="oo-agents"><RunAgents run={r.id} cwd={r.cwd ?? r.folder ?? ""} live={live} id="leader.agents" title="Agents it sent"
      owner={{ machine: r.machine, sessionId: r.noSession ? undefined : r.sessionId, cwd: r.cwd ?? r.folder ?? "" }} /></div>}
    {card && open && <div className="ow-panel oo-askcard" data-askcard={card.id}>
      <InboxView item={card} items={items} office={{ onOpen: onOpenItem ? () => onOpenItem(card.id) : undefined }} /></div>}
  </>);
}

/** The floor's run strip: the plan's phase and steps, Run the next step, Run all, Rerun failed, Stop; a live line. "–" folds it. */
export function RunStrip({ plan, inline = false }: { plan: Plan; inline?: boolean }) {
  const [fold, setFold] = useFold("strip", (document.querySelector(".split-office")?.clientHeight ?? window.innerHeight) < 500); // a low Office (a phone on its side, Present on a phone): folded at first, open it hides the floor
  const versions = usePlanVersions(plan.id), stepRows = usePlanSteps(plan.id), ticks = useHarness(plan.id), picks = usePlanPicks(plan.id), prefs = useRunPrefs();
  const chain = usePlanChain(plan.id), runs = usePlanRuns(plan.id);
  const [note, setNote] = useState(""), [starting, setStarting] = useState("");
  const nav = useOfficeNav();
  const v = versions?.filter((x) => x.parts).sort((a, b) => b.n - a.n)[0];
  const rows = v?.parts?.steps ?? [];
  const st = (id: string) => stepRows?.find((s) => s.stepId === id)?.state as string | undefined;
  const going = (runs ?? []).filter((r) => r.stepId && LIVE.has(r.status));
  useEffect(() => { if (starting && going.some((r) => r.stepId === starting)) setStarting(""); }, [starting, going.length]);
  useEffect(() => { if (!starting) return; const t = setTimeout(() => setStarting(""), 15000); return () => clearTimeout(t); }, [starting]);
  const done = rows.filter((r) => st(r.id) === "done").length, failed = rows.filter((r) => st(r.id) === "failed"), checking = rows.filter((r) => st(r.id) === "checking");
  const left = rows.length - done;
  const next = rows.find((r) => st(r.id) !== "done" && st(r.id) !== "checking" && st(r.id) !== "failed" && !going.some((g) => g.stepId === r.id));
  const ph = phaseOf(plan), runsOn = ph === "build" || ph === "verify" || ph === "optimize";
  const on = chain?.state === "on";
  const fail = (e: unknown) => setNote(err(e));
  const head = `${done} of ${rows.length} done${failed.length ? ` · ${failed.length} failed` : ""}${checking.length ? ` · ${checking.map((r) => r.id).join(", ")} checking` : ""}`;
  if (fold) return (
    <div className={"oo-strip oo-folded" + (inline ? " oo-inline" : "")}><button className="oo-b oo-st" title="Show the run bar" onClick={() => setFold(false)}>▾ {phaseName(ph)} · {head}{on || going.length ? " · running" : ""}</button></div>
  );
  if (!versions || !stepRows) return <div className={"oo-strip oo-panel" + (inline ? " oo-inline" : "")}><em>Reading the plan</em></div>;
  const runNext = () => {
    if (!next) return;
    const needs = needsOf(rows, picks?.steps);
    setStarting(next.id);
    runStep(plan, next, buildNote(v?.harness, ticks), pickOf(picks, next.id, prefs, plan.machine), needs[next.id]).then(() => announce(`Step ${next.id} started`), (e) => { setStarting(""); fail(e); });
  };
  const running = on ? Object.keys(chain?.running ?? {}).concat(chain?.stepId && !chain?.running ? [chain.stepId] : []) : [];
  const ids = [...new Set([...running, ...going.map((g) => g.stepId!)])];
  const lead = going.find((g) => g.headline?.now);
  return (
    <div className={"oo-strip oo-panel" + (inline ? " oo-inline" : "")} role="toolbar" aria-label="Run this plan">
      <span className="pill phase">{phaseName(ph)}</span><b>{head}</b>
      <span className="oo-steps" aria-hidden="true">{rows.map((r) => <i key={r.id} data-st={going.some((g) => g.stepId === r.id) ? "now" : st(r.id)} title={`${r.id}: ${r.title}`} />)}</span>
      {!runsOn ? <><em>{ph === "explore" ? "Runs start in Build" : `No runs in ${phaseName(ph)}`}{nav ? "" : ": move the phase on the Plans tab"}</em>{nav && <button className="oo-b oo-st" data-act="phase" onClick={() => nav.openPlan(plan.id, "phase")}>Move the phase</button>}</> : on ? (
        <button className="oo-b oo-stop" onClick={() => stopChain(plan.id).catch(fail)}>■ {chain?.only ? "Stop run selected" : "Stop run all"}</button>
      ) : (<>
        {next && <button className="oo-b oo-go" disabled={starting === next.id} title={`Run step ${next.id}: ${next.title}`} onClick={runNext}>{starting === next.id ? `Starting ${next.id}` : <>▶ Run {next.id}<span className="oo-long">: {cutAt(next.title, 28)}</span></>}</button>}
        {left > 0 && <button className="oo-b oo-st" title="Run every step that is left, one after the other" onClick={() => runAllSteps(plan).then(() => announce("Run all sent"), fail)}>Run all {stepsText(left)} left</button>}
        {failed.length > 0 && <button className="oo-b oo-st" title={"Run selected on the failed steps: " + failed.map((r) => r.id).join(", ")}
          onClick={() => runSelected(plan, failed.map((r) => r.id)).then(() => announce("Rerun of the failed steps sent"), fail)}>Rerun {failed.length} failed</button>}
      </>)}
      <button className="oo-b oo-st" title="Fold the run bar" aria-label="Fold the run bar" onClick={() => setFold(true)}>▴</button>
      <div className="oo-live">
        {ids.length ? <><span className="dot" /><b>Running {ids.join(", ")}</b>{chain?.left ? ` · ${chain.left} left` : ""}{lead ? ` · ${lead.stepId}: "${lead.headline!.now}"` : ""}</>
          : <em>{["Nothing running", next ? "" : left ? "no step can start now" : "every step done", chain && chain.state !== "on" && chain.reason ? `last Run all: ${chain.state}, ${chain.reason}` : ""].filter(Boolean).join(" · ")}</em>}
        {note && <span className="oo-bad"> {note}</span>}
      </div>
    </div>
  );
}

/** waits for you, counted as the ≡ menu counts them */
export const waitCount = (open: InboxItem[]) => open.length;
