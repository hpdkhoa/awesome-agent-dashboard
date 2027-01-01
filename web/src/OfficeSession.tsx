// G1, G6, G7 (builder 2; the owner, 2026-12-30: "Check the current fullscreen office (I called frontoffice) functionals
// compare to my main dashboard (I called backoffice)", then G1 to G14 "A. Build in the Office" and "B. Office-made controls
// per gap"). The session pane: any session by its id (free or in a plan) with its title, project, state, last reply or
// live text, its runs (newest first, each opens the run pane) and the Sessions tab's controls: the message box (model,
// effort, handoff), Check now, Plan from this session, move to another project, Stop while a run of it is live. The run
// pane: one run by its id with its live text, result, agents board, detached jobs, big jobs (cap, Go on), Continue,
// Auto at reset, a waiting run's Cancel and Send anyway, Stop. Every button sends the same order as the backoffice
// (Runs.tsx MessageBox, PlanFromSession, ContinueBar, RunList, JobList, BigJobs.tsx; SessionProject.tsx useMoveSession).
import { SendNow, turnWords } from "./TurnWait";
import { useEffect, useMemo, useState, type ReactNode } from "react";
import { OfficePane, useOfficeNav } from "./OfficePane";
import { cancelMessage, checkSession, clearJob, continueRun, forceMessage, sendNowMessage, newestFirst, PAGE, planFromSession, sendMessage, setAutoContinue, stopJob,
  stopRun, usePlan, useProjects, useProjectSettings, useRunById, type Job, type Run, type RunWith, type Session } from "./data";
import { collection, doc, onSnapshot, query, where } from "./fs";
import { db } from "./firebase";
import { useActive } from "./pageReads";
import { RunWithPicker } from "./Runs";
import { RunAgents } from "./RunAgents";
import { LiveText, PcText } from "./FileView";
import { Md } from "./Markdown";
import { useDraft } from "./OfficeOrch";
import { useMoveSession } from "./SessionProject";
import { CONTEXT_LIMIT, capOf, inUse, jobParts, partMode, partState, sendBigJob, useBigJobs, useProjectStats, usd2, type BigJob } from "./projectData";
import { INTENT_FIELDS, filledIntent, useIntent } from "./IntentBox";
import { shortModel } from "./runTarget";
import { onSendKey, sendKeyHint } from "./sendKey";
import { bridgePostEach } from "./bridge";
import { byId, fuse, silent } from "./eachBox";
import { announce } from "./announce";
import { ago, cutAt, dt } from "./fmt";
import "./office-b2.css";

const AT_WORK = new Set(["new", "running", "stopping"]), HELD = new Set(["paused", "waiting"]);
const OVER = new Set(["done", "stopped", "cancelled"]); // the backoffice shows Stop on every other state (Runs.tsx, the owner 2026-11-18)
const err = (e: unknown) => String((e as { code?: string; message?: string })?.code ?? (e as Error)?.message ?? e);
const usd = (n?: number) => (n == null ? "-" : "$" + n.toLocaleString("en-US", { maximumFractionDigits: n < 10 ? 2 : 0 }));
const tokens = (n: number) => (n >= 1e6 ? (n / 1e6).toFixed(1) + "M" : n >= 1e3 ? Math.round(n / 1e3) + "k" : String(n));
// why a run waits, in short words (the same reasons as Runs.tsx WAIT_LABEL)
const WAIT: Record<string, string> = { turn: "waits for the turn to end", app: "open in the app or a terminal", upgrade: "plan moves to the latest format",
  round: "plan round is over", resources: "waits for disk, RAM or GPU", copy: "folder copy is made", steps: "waits for a running step",
  heavy: "a heavy step runs alone", server: "inbox server slow to start" };
export const runWord = (r: Run) => (r.status === "running" ? "live" : r.status);
export const runTone = (r: Run) => (AT_WORK.has(r.status) ? "live" : HELD.has(r.status) ? "held" : r.status === "failed" || r.status === "lost" ? "failed" : "done");
const kindOf = (r: Run) => (r.action === "message" ? "message" : r.action === "plan" ? "plan from session" : r.action === "local" ? "local model" : r.action === "search" ? "web search" : r.action === "start" ? "new session" : r.action);
const firstLine = (r: Run) => cutAt(((r.ownerText || r.prompt || "").split("\n").find((l) => l.trim()) ?? "").replace(/^#+\s*/, ""), 90) || kindOf(r);

/** one session record, live: undefined while read, null when the dashboard has no such session (not synced) */
export function useSessionDoc(id: string): Session | null | undefined {
  const [got, setGot] = useState<{ id: string; s: Session | null } | null>(null);
  const active = useActive();
  useEffect(() => {
    if (!id || !active) return;
    return onSnapshot(doc(db, "sessions", id), (s) => setGot({ id, s: (s.data() as Session | undefined) ?? null }));
  }, [id, active]);
  return got?.id === id ? got.s : undefined;
}
/** the runs whose field equals the value, live (a session's runs by sessionId, the plans made from it by sourceSessionId, a run's jobs by runId) */
function useRowsWhere<T>(coll: string, field: string, value: string): T[] | null {
  const [got, setGot] = useState<{ v: string; rows: T[] } | null>(null);
  const active = useActive();
  useEffect(() => {
    if (!value || !active) return;
    return onSnapshot(query(collection(db, coll), where(field, "==", value)), (s) => setGot({ v: value, rows: s.docs.map((d) => d.data() as T) }));
  }, [coll, field, value, active]);
  return got?.v === value ? got.rows : null;
}

/** a press that asks first: the first press arms it ("Press again"), the second sends (StopRun in OfficeOrch.tsx) */
export function TwoPress({ label, run, cls = "oo-stop", act, title }: { label: string; run: () => Promise<unknown>; cls?: string; act: string; title?: string }) {
  const [armed, setArmed] = useState(false), [note, setNote] = useState(""), [error, setError] = useState(""), [busy, setBusy] = useState(false);
  const go = () => { setBusy(true); setError(""); run().then(() => setNote(label + " sent"), (e) => setError(err(e))).finally(() => { setBusy(false); setArmed(false); }); };
  useEffect(() => { if (!armed) return; const t = setTimeout(() => setArmed(false), 6000); return () => clearTimeout(t); }, [armed]);
  if (note) return <span className="oo-note" data-note={act}>{note}</span>;
  // an error keeps its button, to try again
  return <>{error && <span className="oo-note bad" data-note={act} role="alert">{error} </span>}<button className={"oo-b " + cls} data-act={act} title={title} disabled={busy} onClick={() => (armed ? go() : setArmed(true))}>{busy ? "Sending" : armed ? "Press again" : label}</button></>;
}

/** a run's own buttons by its state: Continue, Auto at reset, Cancel, Send anyway, Stop (Runs.tsx RunList and ContinueBar) */
export function RunActs({ r, stop = true }: { r: Run; stop?: boolean }) {
  const [sent, setSent] = useState(""), [error, setError] = useState("");
  const fail = (e: unknown) => (setSent(""), setError(err(e)));
  const paused = r.status === "paused" && !r.continuedBy;
  const canGo = paused || (r.action === "plan" && r.status === "failed" && !r.continuedBy);
  const at = r.pausedUntilAt ? dt(r.pausedUntilAt) : "";
  return (
    <span className="oo-acts ob2-acts">
      {canGo && <button className="oo-b oo-go" data-act="continue" disabled={sent === "continue"} title={paused ? (at ? `The limit resets ${at}` : "Reset time unknown: Continue after the limit lifts") : "Go on with the leftover work"}
        onClick={() => (setSent("continue"), continueRun(r.machine, r.id).then(() => announce("Continue sent"), fail))}>{sent === "continue" ? "Continuing" : "Continue"}</button>}
      {paused && at && <button className="oo-b oo-st" data-act="auto" aria-pressed={!!r.autoContinue} disabled={sent === "auto"}
        title={r.autoContinue ? `Continues by itself at ${at}` : `Waits for Continue (resets ${at})`}
        onClick={() => (setSent("auto"), setAutoContinue(r.machine, r.id, !r.autoContinue).then(() => setSent(""), fail))}>Auto at reset · {r.autoContinue ? "on" : "off"}</button>}
      {r.status === "waiting" && <TwoPress label="Cancel" act="cancel" run={() => cancelMessage(r.id)} title="Cancel this message: it is never sent" />}
      {r.status === "waiting" && (r.waitReason ?? "turn") === "turn" && <SendNow cls="oo-b oo-go2" sent={r.sendNow} send={() => sendNowMessage(r.id)} />}
      {r.status === "waiting" && r.waitReason === "app" && <button className="oo-b oo-go2" data-act="force" disabled={r.force}
        title="A second process: the open window won't see it" onClick={() => forceMessage(r.id).catch(fail)}>{r.force ? "Sending anyway" : "Send anyway"}</button>}
      {stop && !OVER.has(r.status) && <TwoPress label="Stop" act="stop" run={() => stopRun(r.machine, r.id)} />}
      {error && <span className="oo-bad">{error}</span>}
    </span>
  );
}

function Tile({ k, v, tip }: { k: string; v: ReactNode; tip?: string }) {
  return <div className="oo-tile" title={tip}><b>{v}</b><span>{k}</span></div>;
}

/** one row of a run list: its state, first line, box, model, time, cost; Open goes to the run pane */
function RunRow({ r }: { r: Run }) {
  const nav = useOfficeNav();
  return (
    <div className="oo-row ob2-row" data-run={r.id}>
      <div><span className={"oo-ph " + runTone(r)}>{runWord(r)}</span><b>{firstLine(r)}</b>
        <br /><em>{kindOf(r)} · {r.machine}{r.model ? ` · ${shortModel(r.model)}` : ""} · {ago(r.startedAt ?? r.createdAt)}{r.costUsd != null ? ` · ${usd(r.costUsd)}` : ""}</em></div>
      <div className="oo-acts">{nav && <button className="oo-b oo-st" data-act="open-run" onClick={() => nav.openRun(r.id)}>Open</button>}</div>
    </div>
  );
}

/** a list newest first, 10 a page, a button for the next 10 */
function Paged<T>({ rows, draw, what }: { rows: T[]; draw: (r: T) => ReactNode; what: string }) {
  const [n, setN] = useState(PAGE);
  return (<>
    {rows.slice(0, n).map(draw)}
    {rows.length > n && <button className="oo-b oo-st ob2-more" data-act="more" onClick={() => setN(n + PAGE)}>Show 10 more {what} · {rows.length - n} left</button>}
  </>);
}

/** G1, G6: one session, free or in a plan */
export function SessionPane({ id, onClose, onBack }: { id: string; onClose: () => void; onBack?: () => void }) {
  const s = useSessionDoc(id), runs = useRowsWhere<Run>("commands", "sessionId", id), from = useRowsWhere<Run>("commands", "sourceSessionId", id);
  const all = useMemo(() => newestFirst([...new Map([...(runs ?? []), ...(from ?? [])].map((r) => [r.id, r] as const)).values()], "createdAt"), [runs, from]);
  const shown = all.filter((r) => r.action !== "check");
  const live = shown.find((r) => AT_WORK.has(r.status) && r.action !== "plan"), held = shown.filter((r) => HELD.has(r.status) && !r.continuedBy);
  const state = live ? "at work" : held.length ? `${held.length} held` : "rests";
  return (
    <OfficePane kind="session" label="Session" title={s ? <span title={s.title}>{cutAt(s.title || "Session", 70)}</span> : "Session"} onClose={onClose} onBack={onBack} wide>
      {s === undefined ? <p className="oo-note">Reading the session</p> : s === null ? (
        <div className="oo-part" data-band="bad"><h4>Not synced</h4><p>The dashboard has no record of session {id} yet: the bridge syncs it after its next turn.</p>
          {shown.length > 0 && <Paged rows={shown} draw={(r) => <RunRow key={r.id} r={r} />} what="runs" />}</div>
      ) : (<>
        <SessionHead s={s} state={state} live={live} />
        <div className="oo-part" data-band={live ? "go" : "info"} data-part="reply">
          <h4>{live ? "Live" : "Last reply"}</h4>
          <div className="ob2-text oo-agents">{live ? <LiveText key={live.id} run={live.id} cwd={live.cwd ?? s.cwd} /> : <PcText session={s.id} cwd={s.cwd} />}</div>
        </div>
        <MessagePart s={s} runs={all} />
        <PlanFromPart s={s} runs={all} />
        <div className="oo-part" data-band="hold" data-part="runs">
          <h4>Runs · {shown.length}</h4>
          {runs === null ? <p className="oo-note">Reading its runs</p> : shown.length === 0 ? <p className="oo-note">No run from the dashboard yet.</p>
            : <Paged rows={shown} draw={(r) => <RunRow key={r.id} r={r} />} what="runs" />}
        </div>
        {s.firstPrompt && <details className="oo-part ob2-fold" data-band="hold"><summary>First prompt</summary><div className="ob2-text oo-agents"><Md text={s.firstPrompt} cwd={s.cwd} /></div></details>}
      </>)}
    </OfficePane>
  );
}

function SessionHead({ s, state, live }: { s: Session; state: string; live?: Run }) {
  const projects = useProjects(), stats = useProjectStats();
  const mover = useMoveSession(projects);
  const linked = s.id in mover.moved ? mover.moved[s.id] : stats?.linked?.[s.id] ?? "";
  const pj = (projects ?? []).find((p) => p.id === linked);
  const [to, setTo] = useState("");
  const nav = useOfficeNav();
  const models = Object.keys(s.models ?? {}).map(shortModel).join(", ");
  return (
    <div className="oo-part" data-band={live ? "go" : "info"} data-part="head">
      <h4><span><span className={"oo-ph " + (live ? "live" : state === "rests" ? "done" : "held")}>{state}</span>{s.machine} · {s.workType}</span>
        {live && <TwoPress label="Stop" act="stop" run={() => stopRun(live.machine, live.id)} title="Stop the run that works now" />}</h4>
      <div className="oo-tiles">
        <Tile k="project" v={stats === undefined ? "reading" : pj ? pj.name : "none"} />
        <Tile k="last active" v={ago(s.lastAt)} tip={dt(s.lastAt)} />
        <Tile k="replies" v={s.messages} />
        <Tile k="tokens" v={tokens(s.tokens?.total ?? 0)} />
        <Tile k="est. cost" v={usd(s.tokens?.costUsd)} tip="list-price estimate" />
        {models && <Tile k="model" v={models} />}
      </div>
      {projects && projects.length > 0 && stats?.linked && (
        <div className="oo-field ob2-move" data-part="move">
          <label htmlFor={"ob2-move-" + s.id}>Move to</label>
          <select id={"ob2-move-" + s.id} value={to} onChange={(e) => setTo(e.target.value)}>
            <option value="">pick a project</option>
            {inUse(projects).filter((p) => p.id !== linked).map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
            {linked && <option value="-">No project</option>}
          </select>
          <button className="oo-b oo-go2 oo-small" data-act="move" disabled={!to} onClick={() => { mover.move(s.id, to === "-" ? "" : to, s.title); setTo(""); }}>Move</button>
          {pj && nav && <button className="oo-b oo-st oo-small" data-act="project" onClick={() => nav.open({ kind: "projects", id: pj.id })}>Open {pj.name}</button>}
        </div>
      )}
      {mover.error && <p className="oo-bad">{mover.error}</p>}
      <p className="ob2-path" title="Work folder">{s.cwd}</p>
    </div>
  );
}

/** the message box of the Sessions tab: text, model, effort, handoff; Check now with what the wait rule saw */
function MessagePart({ s, runs }: { s: Session; runs: Run[] }) {
  const [text, setText] = useDraft(`session.${s.id}`);
  const [w, setW] = useState<RunWith>({});
  const [busy, setBusy] = useState(false), [error, setError] = useState(""), [note, setNote] = useState("");
  const mine = runs.filter((r) => r.action === "message");
  const check = runs.find((r) => r.action === "check");
  const send = async () => {
    if (!text.trim()) return setError("Write a message first.");
    setBusy(true);
    try { await sendMessage(s.machine, s.id, s.cwd, text.trim(), w); setText(""); setNote("Sent"); announce("Message sent"); } catch (e) { setError(err(e)); }
    setBusy(false);
  };
  const c = check?.check;
  const status = !check ? "not checked yet" : !c ? "asking the PC" : c.open === null ? "the PC could not read its processes"
    : `${c.open ? `open in ${c.openIn === "app" ? "the app" : "a terminal"}: messages wait` : "closed: messages go now"} · ${c.turn ? "a turn runs" : "no turn"} · ${ago(check.endedAt)}`;
  return (
    <div className="oo-part" data-band="info" data-part="message">
      <h4>Message{mine.length ? ` · ${mine.length} sent` : ""}</h4>
      <textarea className="oo-ta ob2-ta" rows={Math.min(12, Math.max(3, text.split("\n").length + 1))} value={text} aria-label="Message to this session"
        placeholder={`What should the session do next? (${sendKeyHint()})`} onKeyDown={onSendKey(send, busy)} onChange={(e) => { setText(e.target.value); setError(""); setNote(""); }} />
      <div className="ob2-pick"><RunWithPicker box={s.machine} value={w} onChange={setW} fresh session={s.id} /></div>
      {error && <p className="oo-bad">{error}</p>}
      <div className="oo-field oo-end">
        <span className="ob2-status" data-status>Status · {status}</span>
        <span className="oo-acts">
          <button className="oo-b oo-st" data-act="check" disabled={check?.status === "new"} title="Ask the PC: is the session open somewhere, is a turn running"
            onClick={() => checkSession(s.machine, s.id).catch((e) => setError(err(e)))}>{check?.status === "new" ? "Checking" : "Check now"}</button>
          <button className="oo-b oo-go" data-act="send" disabled={busy} onClick={send}>{busy ? "Sending" : "Send ⏎"}</button>
        </span>
      </div>
      {note && <p className="oo-note">{note}</p>}
    </div>
  );
}

/** Plan from this session (Runs.tsx PlanFromSession): goal, the intent fields, model and effort */
function PlanFromPart({ s, runs }: { s: Session; runs: Run[] }) {
  const [open, setOpen] = useState(false);
  const [goal, setGoal] = useDraft(`planfrom.${s.id}`);
  const [intent, setIntent, clearIntent] = useIntent(`planfrom.${s.id}`);
  const [w, setW] = useState<RunWith>({});
  const [error, setError] = useState(""), [note, setNote] = useState("");
  const mine = runs.filter((r) => r.action === "plan" && r.sourceSessionId === s.id);
  const going = mine.some((r) => r.status === "new" || r.status === "running");
  const filled = INTENT_FIELDS.filter(([k]) => k !== "goal" && (intent[k] ?? "").trim()).length;
  return (
    <div className="oo-part" data-band="go" data-part="planfrom">
      <h4><span>Plan from this session{mine.length ? ` · ${mine.length} made` : ""}</span>
        <button className="oo-b oo-st oo-small" aria-expanded={open} data-act="planfrom-open" onClick={() => setOpen(!open)}>{open ? "Fold" : "Open"}</button></h4>
      {open && (<>
        <textarea className="oo-ta ob2-ta" rows={Math.min(10, Math.max(2, goal.split("\n").length + 1))} value={goal} aria-label="Goal for the new plan"
          title="The session's whole record is read as data; the plan focuses on this goal" placeholder="Goal for the new plan (optional)" onChange={(e) => (setGoal(e.target.value), setError(""))} />
        <details className="ob2-intent"><summary>Intent · {filled} of {INTENT_FIELDS.length - 1}</summary>
          {INTENT_FIELDS.filter(([k]) => k !== "goal").map(([k, name, hint]) => (
            <label key={k} className="ob2-int"><span>{name}</span>
              <textarea rows={Math.max(1, (intent[k] ?? "").split("\n").length)} value={intent[k] ?? ""} placeholder={hint} onChange={(e) => setIntent(k, e.target.value)} /></label>))}
        </details>
        <div className="ob2-pick"><RunWithPicker box={s.machine} value={w} onChange={setW} session={s.id} /></div>
        {error && <p className="oo-bad">{error}</p>}
        <div className="oo-field oo-end"><span />
          <button className="oo-b oo-go2" data-act="planfrom" disabled={going} onClick={() => planFromSession(s, goal, filledIntent(intent), w)
            .then(() => { setGoal(""); clearIntent(); setNote("Plan from session sent"); announce("Plan from session sent"); }, (e) => setError(err(e)))}>{going ? "Reading" : "Plan from this session"}</button></div>
        {note && <p className="oo-note">{note}</p>}
      </>)}
    </div>
  );
}

/** G7: one run */
export function RunPane({ id, onClose, onBack }: { id: string; onClose: () => void; onBack?: () => void }) {
  const r = useRunById(id);
  const plan = usePlan(r?.planId ?? null);
  const nav = useOfficeNav();
  const title = r ? cutAt(plan ? `${plan.title}${r.stepId ? ` · ${r.stepId}` : ""}` : firstLine(r), 70) : "Run";
  const tone = r ? runTone(r) : "info";
  return (
    <OfficePane kind="run" label="Run" title={title} onClose={onClose} onBack={onBack} wide>
      {r === undefined ? <p className="oo-note">Reading the run</p> : r === null ? <div className="oo-part" data-band="bad"><h4>No such run</h4><p>The bridge has no run {id}.</p></div> : (<>
        <div className="oo-part" data-band={tone === "live" ? "go" : tone === "failed" ? "bad" : tone === "held" ? "hold" : "info"} data-part="head">
          <h4><span><span className={"oo-ph " + tone}>{runWord(r)}</span>{kindOf(r)}</span><RunActs r={r} /></h4>
          {r.status === "waiting" && <p className="ob2-line" data-wait>{(r.waitReason ?? "turn") === "turn" ? turnWords(r.waitTurn) : WAIT[r.waitReason ?? "turn"] ?? r.waitReason}{r.resources?.low?.length ? ` · ${r.resources.low.join("; ")}` : ""}</p>}
          {r.status === "paused" && <p className="ob2-line" data-paused>{r.continuedBy ? `Continued as run ${r.continuedBy.slice(0, 8)}` : r.pausedUntilAt ? (r.autoContinue ? `Continues by itself at ${dt(r.pausedUntilAt)}` : `Waits for Continue · resets ${dt(r.pausedUntilAt)}`) : "Reset time unknown"}</p>}
          <div className="oo-tiles">
            <Tile k="box" v={r.machine} />
            {r.model && <Tile k="model" v={shortModel(r.model)} tip={r.model} />}
            {r.effort && <Tile k="effort" v={r.effort} />}
            <Tile k="started" v={ago(r.startedAt ?? r.createdAt)} tip={dt(r.startedAt ?? r.createdAt)} />
            {r.costUsd != null && <Tile k="cost" v={usd(r.costUsd)} />}
            {r.subagents != null && <Tile k="agents" v={r.subagents} />}
          </div>
          {r.headline && <p className="ob2-line" data-headline><b>Now</b> {r.headline.now}{r.headline.next ? <> · <b>Next</b> {r.headline.next}</> : null}{r.headline.total != null ? ` · ${r.headline.done}/${r.headline.total}` : ""} · {ago(r.headline.at)}</p>}
          {r.error && <p className="oo-bad">{r.error}</p>}
          {nav && <div className="oo-acts ob2-links">
            {r.sessionId && !r.noSession && <button className="oo-b oo-st oo-small" data-act="open-session" onClick={() => nav.openSession(r.sessionId!)}>Session</button>}
            {r.sourceSessionId && <button className="oo-b oo-st oo-small" data-act="open-source" onClick={() => nav.openSession(r.sourceSessionId!)}>Its session</button>}
            {r.planId && <button className="oo-b oo-st oo-small" data-act="open-plan" onClick={() => nav.openPlan(r.planId!)}>Plan</button>}
            {r.planId && plan?.project && nav.toFloor && <button className="oo-b oo-st oo-small" data-act="floor" onClick={() => nav.toFloor!(plan.project!, r.planId!)}>Floor</button>}
          </div>}
        </div>
        {r.action !== "search" && r.action !== "local" && r.status !== "waiting" && r.status !== "new" && (
          <div className="oo-agents ob2-board" data-part="agents"><RunAgents run={r.id} cwd={r.cwd ?? r.folder ?? ""} live={r.status === "running"}
            owner={{ machine: r.machine, sessionId: r.noSession ? undefined : r.sessionId, cwd: r.cwd ?? r.folder ?? "" }} /></div>
        )}
        {r.status === "running" && r.action !== "plan" && <div className="oo-part" data-band="go" data-part="live"><h4>Live</h4><div className="ob2-text oo-agents"><LiveText run={r.id} cwd={r.cwd ?? r.folder ?? ""} /></div></div>}
        {(r.status === "done" || r.status === "lost") && <div className="oo-part" data-band="info" data-part="result"><h4>Result</h4><div className="ob2-text oo-agents"><PcText run={r.id} cwd={r.cwd ?? r.folder ?? ""} /></div></div>}
        <JobsPart r={r} />
        <BigJobsPart r={r} />
        <details className="oo-part ob2-fold" data-band="hold" data-part="prompt"><summary>Prompt</summary><div className="ob2-text oo-agents"><Md text={r.prompt ?? ""} cwd={r.cwd ?? r.folder ?? ""} /></div></details>
      </>)}
    </OfficePane>
  );
}

/** the detached jobs the run started (Runs.tsx JobList): state, progress, last line; Stop asks again; Clear on an ended one */
function JobsPart({ r }: { r: Run }) {
  const jobs = useRowsWhere<Job>("jobs", "runId", r.id);
  if (!jobs || !jobs.length) return null;
  const rows = [...jobs].sort((a, b) => (b.startedAt ?? "").localeCompare(a.startedAt ?? ""));
  return (
    <div className="oo-part" data-band="info" data-part="jobs">
      <h4>Jobs · {rows.length}</h4>
      <Paged rows={rows} what="jobs" draw={(j) => {
        const going = j.state === "running" || j.state === "starting", pct = j.report?.pct;
        return (
          <div key={j.id} className="oo-row" data-job={j.id}>
            <div><span className={"oo-ph " + (going ? "live" : j.state === "failed" || j.state === "lost" ? "failed" : "held")}>{j.state}</span><b>{j.name}</b>
              <br /><em>{pct != null ? `${j.report?.done != null ? `${j.report.done}/${j.report.total} · ` : ""}${pct}% · ` : ""}{j.lastLine || "no output yet"}</em></div>
            <div className="oo-acts">{j.machine && (going ? <TwoPress label="Stop" act="job-stop" run={() => stopJob(j.machine!, j.id)} />
              : <button className="oo-b oo-st" data-act="job-clear" title="Take it off the board; its files stay on the PC" onClick={() => clearJob(j.machine!, j.id)}>Clear</button>)}</div>
          </div>
        );
      }} />
    </div>
  );
}

/** the big job this run is a part of, or the big jobs of its plan (BigJobs.tsx): parts, cost of the cap, Go on with a new cap, Stop */
function BigJobsPart({ r }: { r: Run }) {
  const all = useBigJobs(true), limit = useProjectSettings()?.contextLimit || CONTEXT_LIMIT;
  const mine = (all ?? []).filter((j) => j.id === r.bigJob || (!!r.planId && j.planId === r.planId));
  if (!mine.length) return null;
  return (
    <div className="oo-part" data-band="info" data-part="bigjobs">
      <h4>Big jobs · {mine.length}</h4>
      {mine.map((j) => <BigJobRow key={j.id} j={j} limit={limit} />)}
    </div>
  );
}
function BigJobRow({ j, limit }: { j: BigJob; limit: number }) {
  const [cap, setCap] = useState((j.cap * 2).toFixed(2)), [note, setNote] = useState("");
  const next = capOf(cap);
  const press = (op: "go_on" | "stop", c: number | null) => {
    const what = op === "stop" ? `Stop big job ${j.title}` : `Go on with big job ${j.title}, cap ${usd2(c ?? j.cap)}`;
    return sendBigJob(j.machine, op, j.id, c, what).then(() => setNote(what + ": sent"), (e) => setNote(err(e)));
  };
  return (
    <div className="ob2-bj" data-bigjob={j.id}>
      <p><span className={"oo-ph " + (j.state === "on" ? "live" : j.state === "asks" ? "held" : "done")}>{j.state === "asks" ? "asks you" : j.state}</span><b>{j.title}</b> · {usd2(j.costUsd)} of {usd2(j.cap)}</p>
      {jobParts(j).map((p) => <p key={p.id} className="ob2-part" data-part-id={p.id}><b>{p.id}</b> {p.title} · {partMode(p, limit)} · {partState(p, j)}{p.costUsd ? ` · ${usd2(p.costUsd)}` : ""}</p>)}
      {j.state === "asks" && <p className="oo-bad">{j.asks || "The job asks you."}</p>}
      {(j.state === "asks" || j.state === "on") && (
        <div className="oo-field">
          {j.state === "asks" && <><label htmlFor={"ob2-cap-" + j.id}>New cap $</label>
            <input id={"ob2-cap-" + j.id} type="text" inputMode="decimal" size={7} value={cap} onChange={(e) => setCap(e.target.value)} />
            <button className="oo-b oo-go oo-small" data-act="bigjob-go" disabled={next == null} title={next == null ? "More than $0 and at most $1000" : undefined} onClick={() => press("go_on", next)}>Go on</button></>}
          <TwoPress label="Stop" act="bigjob-stop" run={() => press("stop", null)} />
        </div>
      )}
      {note && <p className="oo-note">{note}</p>}
    </div>
  );
}

// the Sessions tab's search (LocalSearch.tsx): every plugged bridge searches every prompt and reply of every session log;
// the hits are ranked together, each opens its session pane
type Hit = { session: string; score: number; meaning: number; words: number; exact: boolean; turn: number; turns: number; at: string; prompt: string; who?: "owner" | "claude"; project: string; box?: string };
export function SessionSearch({ onOpen, draft = "hall.search" }: { onOpen: (id: string) => void; draft?: string }) {
  const [q, setQ] = useDraft(draft);
  const [hits, setHits] = useState<Hit[] | string | null>(null), [off, setOff] = useState<string[]>([]), [busy, setBusy] = useState(false);
  const go = async () => {
    if (!q.trim()) return;
    setBusy(true); setOff([]);
    try {
      const all = await bridgePostEach<{ results: Hit[] }>("/text", { search: q.trim() });
      setOff(silent(all));
      const got = all.flatMap((a) => (a.got?.results ?? []).map((h) => ({ ...h, box: a.box })));
      setHits(all.some((a) => a.got) ? fuse(byId(got, (h) => h.session)) : "No bridge answered.");
    } catch (e) { setHits(err(e)); }
    setBusy(false);
  };
  return (
    <div className="ob2-search" data-part="search">
      <div className="ob2-search-row">
        <input type="search" value={q} placeholder="Search all sessions" aria-label="Search all sessions, every plugged box" onChange={(e) => setQ(e.target.value)} onKeyDown={(e) => e.key === "Enter" && go()} />
        <button className="oo-b oo-go oo-small" data-act="search" disabled={busy} onClick={go}>{busy ? "Searching" : "Search"}</button>
      </div>
      {typeof hits === "string" && <p className="oo-bad">{hits}</p>}
      {off.length > 0 && <p className="oo-bad">Not searched · {off.join(" · ")}</p>}
      {Array.isArray(hits) && <ul className="ob2-hits" data-hits={hits.length}>
        {hits.length === 0 && <li className="oo-note">No match.</li>}
        {hits.slice(0, 20).map((h) => <li key={h.session}><button onClick={() => onOpen(h.session)} title={h.prompt}>
          <b>{h.who === "claude" ? "Claude: " : ""}{cutAt(h.prompt.split("\n")[0], 100)}</b><em>{[h.box, h.project, `turn ${h.turn} of ${h.turns}`, h.at ? ago(h.at) : "", h.exact ? "word for word" : `meaning ${h.meaning.toFixed(2)}`].filter(Boolean).join(" · ")}</em></button></li>)}
      </ul>}
    </div>
  );
}
