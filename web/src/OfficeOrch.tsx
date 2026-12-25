// The Office as the orchestration layer (the owner, 2026-12-20: "make the office can do like agent orchestration layer my
// dashboard currently have, can start session plan run and check status with least steps as possible and see the status
// direcly"; picked "A. All 4 parts", note "has a button to hide the HUD ... all the run new menu and list need to have hide
// button, the two + button remove the word "here""; "Keep Rerun only"). Four parts over the live town, each with its own
// hide: the order dock (+ Session, + Plan, live counts, Now), the Now panel (every live run and every plan with steps
// left, each with its own button), the Start sheet (a house fills in its folder and project) and the floor's run strip
// (Run the next step, Run all, Rerun failed, Stop, a live line). Each button sends the same order as the Plan page.
import { useEffect, useMemo, useRef, useState } from "react";
import { Popup } from "./Popup";
import { runAllSteps, runSelected, runStep, startRun, stopChain, stopRun, useHarness, usePlanChain, usePlanPicks, usePlanRuns, usePlanSteps,
  usePlanVersions, useRunById, useRunPrefs, useVersionSteps, type InboxItem, type Plan, type PlanStep, type Project, type Run, type UiApp } from "./data";
import { PlanSetupHints, RunTargetPicker, folderShort, useRunTarget } from "./runTarget";
import { planPrompt } from "./Runs";
import { onSendKey, sendKeyHint } from "./sendKey";
import { buildNote } from "./harness";
import { needsOf } from "./needs";
import { pickOf } from "./PlanParts";
import { phaseName, phaseOf } from "./phases";
import { announce } from "./announce";
import type { Tower } from "./office3d/model";
import { STATUS_ASK, askedAdd, askedList, leaderPrompt, uxAskedAdd, uxAskedList, type Asked } from "./reportLeader";
import { appState, checkPrompt } from "./ProjectApps";
import "./office-orch.css";

const LIVE = new Set(["new", "waiting", "running", "paused", "stopping"]);
/** a folded part stays folded on the next visit */
export function useFold(key: string): [boolean, (v: boolean) => void] {
  const k = "aad.office.fold." + key;
  const [v, setV] = useState(() => { try { return localStorage.getItem(k) === "1"; } catch { return false; } });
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
const err = (e: unknown) => String((e as { code?: string })?.code ?? e);
// a run is named by its plan and step, else by its session's title (which follows the last work), never by a notice's text
const runTitle = (r: Run, plans: Plan[], names: Map<string, string>) => {
  const p = r.planId ? plans.find((x) => x.id === r.planId) : undefined;
  if (p) return `${p.title}${r.stepId ? ` · ${r.stepId}` : ""}`;
  return (r.sessionId && names.get(r.sessionId)) || (r.ownerText || r.prompt || "Session").split(/\s+/).slice(0, 8).join(" ");
};

export type Panel = { kind: "now"; show: "live" | "held" | "failed" | "all" } | { kind: "start"; plan: boolean } | { kind: "ask" } | { kind: "uxask" } | null;

/** The order dock: + Session, + Plan, the live counts, Now; "–" folds it to one chip of counts. */
export function OrderDock({ live, held, waits, failed, panel, setPanel, onWaits }: { live: number; held: number; waits: number; failed: number; panel: Panel;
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
      <button className="oo-b oo-st" title="Show the order dock" onClick={() => setFold(false)}>▴ {live} live · {held} held · {waits} wait · {failed} fail</button>
    </div>
  );
  const tog = (p: Exclude<Panel, null>) => setPanel(panel && panel.kind === p.kind && JSON.stringify(panel) === JSON.stringify(p) ? null : p);
  return (
    <div ref={ref} className="oo-dock" role="toolbar" aria-label="Orders">
      <button className="oo-b oo-go" onClick={() => tog({ kind: "start", plan: false })}>+ Session</button>
      <button className="oo-b oo-go2" onClick={() => tog({ kind: "start", plan: true })}>+ Plan</button>
      <span className="oo-sep" aria-hidden="true" />
      <button className="oo-b oo-st oo-wide" title="At work now: running runs and live free sessions" onClick={() => tog({ kind: "now", show: "live" })}><i style={{ background: "#2e7d4f" }} />{live} live</button>
      <button className="oo-b oo-st oo-wide" title="Runs on hold: paused or waiting" onClick={() => tog({ kind: "now", show: "held" })}><i style={{ background: "#5a6677" }} />{held} held</button>
      <button className="oo-b oo-st oo-wide" title="What waits for you" onClick={onWaits}><i style={{ background: "#c77d0a" }} />{waits} wait you</button>
      <button className="oo-b oo-st oo-wide" title="Runs that failed in the last 24 hours" onClick={() => tog({ kind: "now", show: "failed" })}><i style={{ background: "#b3261e" }} />{failed} failed 24 h</button>
      <button className="oo-b oo-st oo-narrow" title="Live, held (paused or waiting), wait you, failed" onClick={() => tog({ kind: "now", show: "live" })}>{live} live · {held} held · {waits} wait · {failed} fail</button>
      <button className="oo-b oo-st" aria-expanded={panel?.kind === "now" && panel.show === "all"} onClick={() => tog({ kind: "now", show: "all" })}>Now ▴</button>
      <button className="oo-b oo-st oo-hide" title="Hide the order dock" aria-label="Hide the order dock" onClick={() => { setPanel(null); setFold(true); }}>–</button>
    </div>
  );
}

/** Now: every live run, the failed runs of the last 24 h and every open plan with steps left, one row each with its button. */
export function NowPanel({ names, show, live, free, held, failed, plans, steps, towers, waits, onClose, onFloor, onOpenSession }: { names: Map<string, string>; show: "live" | "held" | "failed" | "all"; live: Run[]; free: FreeLive[]; held: Run[]; failed: Run[];
  plans: Plan[]; steps: PlanStep[]; towers: Tower[]; waits: number; onClose: () => void; onFloor: (project: string, plan: string) => void; onOpenSession?: (id: string) => void }) {
  const open = plans.filter((p) => p.status === "open" && phaseOf(p) !== "done").sort((a, b) => (b.updatedAt ?? "").localeCompare(a.updatedAt ?? ""));
  const where = (planId?: string) => towers.find((t) => t.plans.some((p) => p.id === planId));
  const runRow = (r: Run, bad: boolean) => {
    const t = where(r.planId), hold = RUN_HELD.has(r.status);
    return (
      <div key={r.id} className="oo-row" data-run={r.id}>
        <div><span className={"oo-ph " + (bad ? "failed" : hold ? "held" : "live")}>{bad ? "failed" : hold ? "⏸ " + r.status : "● " + (r.status === "running" ? "live" : r.status)}</span><b>{runTitle(r, plans, names)}</b>
          <br /><em>{r.machine}{r.headline?.now ? ` · ${r.headline.now}` : ""}</em></div>
        <div className="oo-acts">
          {t && r.planId ? <button className="oo-b oo-st" onClick={() => onFloor(t.id, r.planId!)}>Open</button>
            : r.sessionId && onOpenSession ? <button className="oo-b oo-st" onClick={() => onOpenSession(r.sessionId!)}>Open</button> : null}
          {!bad && <StopRun run={r} />}
        </div>
      </div>
    );
  };
  return (
    <Popup className="oo-panel oo-now" label="Now" onClose={onClose}>
      <h3>Now · {live.length + free.length} live · {held.length} held · {waits} wait · {failed.length} failed 24 h <button className="oo-b oo-st" onClick={onClose}>Hide</button></h3>
      <div className="oo-scroll">
        {(show === "live" || show === "all") && live.map((r) => runRow(r, false))}
        {(show === "live" || show === "all") && free.map((f) => (
          <div key={f.id} className="oo-row" data-free={f.id}>
            <div><span className="oo-ph live">● free</span><b>{names.get(f.id) || f.t}</b><br /><em>Free session, no plan</em></div>
            <div className="oo-acts">{onOpenSession && <button className="oo-b oo-st" onClick={() => onOpenSession(f.id)}>Open</button>}</div>
          </div>))}
        {(show === "held" || show === "all") && held.length > 0 && show === "all" && <p className="oo-sub">On hold · paused or waiting</p>}
        {(show === "held" || show === "all") && held.map((r) => runRow(r, false))}
        {(show === "failed" || show === "all") && failed.map((r) => runRow(r, true))}
        {show === "all" && open.map((p) => <PlanRow key={p.id} plan={p} steps={steps} tower={where(p.id)} onFloor={onFloor} />)}
        {show === "live" && !live.length && !free.length && <p className="oo-none">Nothing runs now.</p>}
        {show === "held" && !held.length && <p className="oo-none">No run is paused or waiting.</p>}
        {show === "failed" && !failed.length && <p className="oo-none">No run failed in the last 24 hours.</p>}
      </div>
    </Popup>
  );
}

function StopRun({ run }: { run: Run }) {
  const [armed, setArmed] = useState(false), [note, setNote] = useState("");
  if (note) return <span className="oo-note">{note}</span>;
  return <button className="oo-b oo-stop" onClick={() => (armed ? stopRun(run.machine, run.id).then(() => setNote("Stop sent"), (e) => setNote(err(e))) : setArmed(true))}>{armed ? "Press again" : "Stop"}</button>;
}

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
    <div className="oo-row" data-plan={plan.id}>
      <div><span className={"oo-ph " + ph}>{phaseName(ph)}</span><b>{plan.title}</b>
        <br /><em>{explore ? "Explore · runs off" : `${done} of ${list.length} done${bad ? ` · ${bad} failed` : ""}${on ? " · running" : ""}`}{note ? ` · ${note}` : ""}</em></div>
      {!explore && list.length > 0 && <div className="oo-bar" title={`${done} done, ${bad} failed, ${list.length} steps`}><s style={{ width: `${(done / list.length) * 100}%` }} /><u style={{ width: `${(bad / list.length) * 100}%` }} /></div>}
      <div className="oo-acts">
        {!explore && (on ? <button className="oo-b oo-stop" onClick={() => stopChain(plan.id).then(() => setNote("stop sent"), (e) => setNote(err(e)))}>Stop all</button>
          : <button className="oo-b oo-go2" onClick={() => runAllSteps(plan).then(() => { setNote("Run all sent"); announce(`Run all sent: ${plan.title}`); }, (e) => setNote(err(e)))}>Run all ({left})</button>)}
        {tower && <button className="oo-b oo-st" onClick={() => onFloor(tower.id, plan.id)}>Open</button>}
      </div>
    </div>
  );
}

/** Start a session or a plan; in a house its folder (the one its plans use most) and its project come filled in. */
export function StartSheet({ plan, tower, onClose }: { plan: boolean; tower?: Tower; onClose: () => void }) {
  const { t, setRaw, bridges } = useRunTarget("", plan);
  const [text, setText] = useDraft(`start.${plan ? "plan" : "session"}.${tower?.id ?? "town"}`);
  const [change, setChange] = useState(false), [busy, setBusy] = useState(false), [error, setError] = useState(""), [folder, setFolder] = useState("");
  const folders = t.bridge?.folders ?? [];
  const local = t.provider === "local";
  const home = useMemo(() => {
    const n = new Map<string, number>(); for (const p of tower?.plans ?? []) if (p.cwd) n.set(p.cwd.replace(/\\/g, "/").toLowerCase(), (n.get(p.cwd.replace(/\\/g, "/").toLowerCase()) ?? 0) + 1);
    const best = [...n.entries()].sort((a, b) => b[1] - a[1])[0]?.[0];
    return folders.find((f) => f.path.replace(/\\/g, "/").toLowerCase() === best)?.path ?? "";
  }, [tower?.id, folders.map((f) => f.path).join("|")]);
  const path = folders.some((f) => f.path === folder) ? folder : home || folders[0]?.path || "";
  const go = async () => {
    if (t.why) return setError(t.why);
    if (local) return setError("A local model run starts from + Start in the header.");
    if (!text.trim()) return setError(plan ? "Write what the plan should be about first." : "Write what the session should do first.");
    if (!path) return setError(`No work folder on ${t.box}. Add one in its bridge settings.`);
    setBusy(true);
    try {
      await startRun(t.box, path, plan ? planPrompt(text.trim()) : text.trim(), { model: t.model, effort: t.effort }, true, false, tower ? { project: tower.id } : undefined);
      announce(plan ? "Plan started" : "Session started"); setText(""); onClose();
    } catch (e) { setError(err(e)); }
    setBusy(false);
  };
  return (
    <Popup className="oo-panel oo-start" label={`Start a ${plan ? "plan" : "session"}`} focus={false} onClose={onClose}>
      <h3>Start a {plan ? "plan" : "session"}{tower ? ` in ${tower.name}` : ""} <button className="oo-b oo-st" onClick={onClose}>Hide</button></h3>
      <div className="oo-field"><label>Runs on</label><span className="oo-pill">{[t.box, t.provider === "claude" ? "Claude" : t.provider, t.model, t.effort].filter(Boolean).join(" · ") || "no bridge online"}</span>
        <button className="oo-b oo-st oo-small" aria-expanded={change} onClick={() => setChange(!change)}>{change ? "Done" : "Change"}</button></div>
      {change && <div className="oo-change"><RunTargetPicker t={t} bridges={bridges} set={(r) => (setRaw(r), setError(""))} claudeOnly={plan ? "a plan is a Claude session" : ""} compact />
        <select value={path} onChange={(e) => setFolder(e.target.value)} aria-label="work folder">
          {!folders.length && <option value="">no work folder on {t.box || "this bridge"}</option>}
          {folders.map((f) => <option key={f.path} value={f.path}>{folderShort(f)}</option>)}
        </select></div>}
      <div className="oo-field"><label>Folder</label><span className="oo-pill" title={path}>{path || "none"}</span>{home && path === home && <em>from this house's plans</em>}</div>
      {plan && <PlanSetupHints t={t} hasFolder={!!path} />}
      {plan && t.why && <p className="oo-bad">{t.why}</p>}
      <textarea className="oo-ta" rows={3} autoFocus value={text} placeholder={`${plan ? "What should the plan be about?" : "What should the session do?"} (${sendKeyHint()})`}
        onKeyDown={onSendKey(go, busy)} onChange={(e) => { setText(e.target.value); setError(""); }} />
      {error && <p className="oo-bad">{error}</p>}
      <div className="oo-field oo-end"><em>{plan ? "A new floor goes up in Explore" : "A new worker walks in"}</em><button className="oo-b oo-go" disabled={busy} onClick={go}>{busy ? "Starting" : "Start ⏎"}</button></div>
    </Popup>
  );
}

/** The ask box of the Report leader, in the mothership's hall (the owner, 2026-12-24: "the leader will be the main interact
 * agent which user can ask this leader to get the report from other projects"; 2026-12-25: "build the ask box"). One ask
 * starts one free session that reads the projects' records, read-only, and posts its report as a result card; the asks
 * sent from this browser stand under the box, each with its state and its answer. The same look and fields as Start. */
export function AskSheet({ items, onClose, onOpenItem, onOpenSession }: { items: InboxItem[]; onClose: () => void; onOpenItem?: (id: string) => void; onOpenSession?: (id: string) => void }) {
  const { t, setRaw, bridges } = useRunTarget("", true);
  const [text, setText] = useDraft("ask.report");
  const [change, setChange] = useState(false), [busy, setBusy] = useState(false), [error, setError] = useState(""), [folder, setFolder] = useState("");
  const [asked, setAsked] = useState<Asked[]>(askedList);
  const folders = t.bridge?.folders ?? [];
  const path = folders.some((f) => f.path === folder) ? folder : folders[0]?.path || "";
  // fixed: the one-press status report (the owner, 2026-12-25: "box and report dialog to report the status or ask the leader to report")
  const go = async (fixed?: string) => {
    if (t.why) return setError(t.why);
    if (!(fixed ?? text).trim()) return setError("Write what you want to know first.");
    if (!path) return setError(`No work folder on ${t.box}. Add one in its bridge settings.`);
    setBusy(true);
    try {
      const q = (fixed ?? text).trim(), id = await startRun(t.box, path, leaderPrompt(q), { model: t.model, effort: t.effort }, true, false, { ownerText: q });
      setAsked(askedAdd({ id, q, at: new Date().toISOString() })); announce("Asked the Report leader"); if (!fixed) setText("");
    } catch (e) { setError(err(e)); }
    setBusy(false);
  };
  return (
    <Popup className="oo-panel oo-start oo-ask" label="Ask the Report leader" focus={false} onClose={onClose}>
      <h3>Ask the Report leader <button className="oo-b oo-st" onClick={onClose}>Hide</button></h3>
      <div className="oo-field"><label>Runs on</label><span className="oo-pill">{[t.box, t.provider === "claude" ? "Claude" : t.provider, t.model, t.effort].filter(Boolean).join(" · ") || "no bridge online"}</span>
        <button className="oo-b oo-st oo-small" aria-expanded={change} onClick={() => setChange(!change)}>{change ? "Done" : "Change"}</button></div>
      {change && <div className="oo-change"><RunTargetPicker t={t} bridges={bridges} set={(r) => (setRaw(r), setError(""))} claudeOnly="the leader is a Claude session" compact />
        <select value={path} onChange={(e) => setFolder(e.target.value)} aria-label="work folder">
          {!folders.length && <option value="">no work folder on {t.box || "this bridge"}</option>}
          {folders.map((f) => <option key={f.path} value={f.path}>{folderShort(f)}</option>)}
        </select></div>}
      <textarea className="oo-ta" rows={3} autoFocus value={text} placeholder={`What do you want to know from your projects? (${sendKeyHint()})`}
        onKeyDown={onSendKey(() => go(), busy)} onChange={(e) => { setText(e.target.value); setError(""); }} />
      {error && <p className="oo-bad">{error}</p>}
      <div className="oo-field oo-end"><em>One run reads the projects' records, read-only; the report comes as a card</em>
        <span className="oo-acts"><button className="oo-b oo-go2" disabled={busy} title={STATUS_ASK} onClick={() => go(STATUS_ASK)}>Status report</button>
          <button className="oo-b oo-go" disabled={busy} onClick={() => go()}>{busy ? "Asking" : "Ask ⏎"}</button></span></div>
      {asked.length > 0 && <p className="oo-sub">Asked · {asked.length}</p>}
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
  const [change, setChange] = useState(false), [busy, setBusy] = useState(""), [error, setError] = useState(""), [folder, setFolder] = useState("");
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
      <h3>Ask the UI/UX leader <button className="oo-b oo-st" onClick={onClose}>Hide</button></h3>
      <div className="oo-field"><label>Runs on</label><span className="oo-pill">{[t.box, t.provider === "claude" ? "Claude" : t.provider, t.model, t.effort].filter(Boolean).join(" · ") || "no bridge online"}</span>
        <button className="oo-b oo-st oo-small" aria-expanded={change} onClick={() => setChange(!change)}>{change ? "Done" : "Change"}</button></div>
      {change && <div className="oo-change"><RunTargetPicker t={t} bridges={bridges} set={(r) => (setRaw(r), setError(""))} claudeOnly="the checker is a Claude session" compact />
        <select value={path} onChange={(e) => setFolder(e.target.value)} aria-label="work folder">
          {!folders.length && <option value="">no work folder on {t.box || "this bridge"}</option>}
          {folders.map((f) => <option key={f.path} value={f.path}>{folderShort(f)}</option>)}
        </select></div>}
      <p className="oo-sub oo-uxsub">Apps with UI · {rows.length}</p>
      {!rows.length && <p className="oo-sub oo-uxsub">No apps yet. Mark a project's apps on the Projects page, fold "Apps with UI".</p>}
      {rows.map(({ p, a }) => { const [txt, cls] = appState(a); return (
        <div className="oo-row" key={p.id + ":" + a.name} data-uxapp={a.name}>
          <div><span className={"oo-ph " + (cls === "ux-fail" ? "failed" : cls === "ux-clear" ? "live" : "held")}>{txt}</span><b>{a.name}</b><br /><em>{p.name}</em></div>
          <div className="oo-acts">{a.kind === "build" ? <em>a build has no measure yet</em>
            : <button className="oo-b oo-go" disabled={!!busy} title={`Start one check of ${a.name} inside ${p.name}`} onClick={() => go(p, a)}>{busy === p.id + ":" + a.name ? "Asking" : "Check"}</button>}</div>
        </div>); })}
      {error && <p className="oo-bad">{error}</p>}
      <div className="oo-field oo-end"><em>One run checks the app inside its project; the measure lands on the app's row</em></div>
      {asked.length > 0 && <p className="oo-sub">Asked · {asked.length}</p>}
      {asked.slice(0, 5).map((a) => <AskRow key={a.id} a={a} items={items} onOpenItem={onOpenItem} onOpenSession={onOpenSession} />)}
    </Popup>
  );
}
/** One ask: its run read by id (however old), its state now, and the leader's result card when it is there. */
function AskRow({ a, items, onOpenItem, onOpenSession }: { a: Asked; items: InboxItem[]; onOpenItem?: (id: string) => void; onOpenSession?: (id: string) => void }) {
  const r = useRunById(a.id), sid = r?.sessionId;
  const card = sid ? items.filter((x) => x.kind === "result" && x.sessionId === sid && (x.createdAt ?? "") >= a.at.slice(0, 19)).sort((x, y) => (y.createdAt ?? "").localeCompare(x.createdAt ?? ""))[0] : undefined;
  const live = !!r && LIVE.has(r.status), bad = !!r && (r.status === "failed" || r.status === "lost" || r.status === "stopped" || r.status === "cancelled");
  const state = card ? "answered" : r === undefined ? "reading" : !r ? "sent" : live ? (r.status === "paused" || r.status === "waiting" ? r.status : "at work") : bad ? r.status : "no report";
  const more = card ? card.title : r === undefined ? "" : !r ? "the bridge has not taken it yet" : live ? r.headline?.now ?? "" : bad ? r.error ?? "" : "the run ended with no result card";
  return (
    <div className="oo-row" data-ask={a.id} data-state={state}>
      <div><span className={"oo-ph " + (card ? "live" : bad ? "failed" : live ? "build" : "held")}>{state}</span><b>{a.q}</b>
        <br /><em>{agoShort(a.at)}{more ? ` · ${more}` : ""}</em></div>
      <div className="oo-acts">
        {card && onOpenItem ? <button className="oo-b oo-go" onClick={() => onOpenItem(card.id)}>Read</button>
          : sid && onOpenSession ? <button className="oo-b oo-st" onClick={() => onOpenSession(sid)}>Open</button> : null}
        {live && r && <StopRun run={r} />}
      </div>
    </div>
  );
}
const agoShort = (iso: string) => { const m = Math.max(0, Math.round((Date.now() - Date.parse(iso)) / 60000)); return m < 1 ? "now" : m < 60 ? `${m} min ago` : m < 1440 ? `${Math.round(m / 60)} h ago` : `${Math.round(m / 1440)} d ago`; };

/** The floor's run strip: the plan's phase and steps, Run the next step, Run all, Rerun failed, Stop; a live line. "–" folds it. */
export function RunStrip({ plan, inline = false }: { plan: Plan; inline?: boolean }) {
  const [fold, setFold] = useFold("strip");
  const versions = usePlanVersions(plan.id), stepRows = usePlanSteps(plan.id), ticks = useHarness(plan.id), picks = usePlanPicks(plan.id), prefs = useRunPrefs();
  const chain = usePlanChain(plan.id), runs = usePlanRuns(plan.id);
  const [note, setNote] = useState(""), [starting, setStarting] = useState("");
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
    <div className={"oo-strip oo-folded" + (inline ? " oo-inline" : "")}><button className="oo-b oo-st" title="Show the run strip" onClick={() => setFold(false)}>▾ {phaseName(ph)} · {head}{on || going.length ? " · running" : ""}</button></div>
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
      <span className={"oo-ph " + ph}>{phaseName(ph)}</span><b>{head}</b>
      {!runsOn ? <em>Run is off in {phaseName(ph)}: move the plan on its page</em> : on ? (
        <button className="oo-b oo-stop" onClick={() => stopChain(plan.id).catch(fail)}>■ {chain?.only ? "Stop run selected" : "Stop run all"}</button>
      ) : (<>
        {next && <button className="oo-b oo-go" disabled={starting === next.id} onClick={runNext}>{starting === next.id ? `Starting ${next.id}` : `▶ Run ${next.id}`}</button>}
        <button className="oo-b oo-go2" disabled={!left} onClick={() => runAllSteps(plan).then(() => announce("Run all sent"), fail)}>⏩ Run all ({left} left)</button>
        {failed.length > 0 && <button className="oo-b oo-st" title={"Run selected on the failed steps: " + failed.map((r) => r.id).join(", ")}
          onClick={() => runSelected(plan, failed.map((r) => r.id)).then(() => announce("Rerun of the failed steps sent"), fail)}>↻ Rerun {failed.length} failed</button>}
      </>)}
      <button className="oo-b oo-st oo-hide" title="Hide the run strip" aria-label="Hide the run strip" onClick={() => setFold(true)}>–</button>
      <div className="oo-live">
        {ids.length ? <><span className="dot" /><b>Running {ids.join(", ")}</b>{chain?.left ? ` · ${chain.left} left` : ""}{lead ? ` · ${lead.stepId}: "${lead.headline!.now}"` : ""}</>
          : <em>{[chain && chain.state !== "on" && chain.reason ? `last run all: ${chain.state}, ${chain.reason}` : "", next ? `${next.id} next` : left ? "no step can start now" : "every step done", "nothing running"].filter(Boolean).join(" · ")}</em>}
        {note && <span className="oo-bad"> {note}</span>}
      </div>
    </div>
  );
}

/** waits for you, counted as the ≡ menu counts them */
export const waitCount = (open: InboxItem[]) => open.length;
