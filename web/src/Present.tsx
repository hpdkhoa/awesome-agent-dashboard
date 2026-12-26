// Present 70/30 (the owner, 2026-12-16: "I need the present mode to view office at 70% view port, work area at 30% view
// port. the two window can resize and has responsive to the window. the work area will be a start a session tab, can
// choose project, plan, bridge, model, effort; have input message and send action. keep this view simplicity, with all
// the setting will open a popup, on the default screen only has setting button (gear icon), input textbox, send
// button"; preview approved, review 44c33a0a: "ok complete the functionals so this present view can send the message
// and office is wired with the real office").
// The work side: replies on top, the box at the bottom, the gear and Send under it. The gear opens Session settings
// (Project, Plan, Bridge, Model, Effort) over the work side only, so the Office stays in view. The first message starts
// a session on the picked bridge; the next ones go to that session; a new bridge, project or plan starts a new one.
import { useEffect, useRef, useState } from "react";
import { sendMessage, startRun, useOpenPlans, useProjects, useProjectSettings, useFamily, useRunDoc, type Plan } from "./data";
import { LiveText, PcText } from "./FileView";
import { otherPopupOpen } from "./keyNav";
import { Popup } from "./Popup";
import { folderShort, shortModel, useRunTarget, type Bridge } from "./runTarget";
import { onSendKey, sendKeyHint } from "./sendKey";
import "./present.css";

export type Picks = { project?: string; plan?: string; box?: string; model?: string; effort?: string };
export type Thread = { box: string; folder: string; project: string; plan: string; sessionId?: string; runs: { id: string; text: string }[] };
export const PICKS_KEY = "aad.present.picks";
export const THREAD_KEY = "aad.present.thread";

const read = <T,>(k: string, none: T): T => { try { return (JSON.parse(localStorage.getItem(k) || "null") as T) ?? none; } catch { return none; } };
const keep = (k: string, v: unknown) => { try { if (v == null) localStorage.removeItem(k); else localStorage.setItem(k, JSON.stringify(v)); } catch { /* blocked storage: this page view only */ } };

/** The work folder a session starts in: the plan's own folder when the plan lives on that bridge, else the bridge's
 *  folder of the plan's work type, else the bridge's first folder ("" = none: the bridge has no work folder). */
export function pickFolder(bridge: Pick<Bridge, "name" | "folders"> | undefined, plan?: Pick<Plan, "machine" | "cwd" | "workType">): string {
  const folders = bridge?.folders ?? [];
  if (plan?.cwd && plan.machine === bridge?.name) return plan.cwd;
  return (plan?.workType ? folders.find((f) => f.workType === plan.workType)?.path : undefined) ?? folders[0]?.path ?? "";
}

/** The next message goes to the thread's session only while the bridge, project and plan are the ones it started on. */
export const sameThread = (t: Thread | null, box: string, project: string, plan: string) =>
  !!t && !!t.sessionId && t.box === box && t.project === project && t.plan === plan;

/** The first message on a plan names the plan on one line first; the owner's own words stay as ownerText. */
export const withPlanLine = (text: string, plan?: Pick<Plan, "id" | "title">) =>
  plan ? `This session works on plan ${plan.id} "${plan.title}".\n\n${text}` : text;

export function PresentWork() {
  const [picks, setPicks] = useState<Picks>(() => read<Picks>(PICKS_KEY, {}));
  const [thread, setThread] = useState<Thread | null>(() => read<Thread | null>(THREAD_KEY, null));
  const { t, setRaw, bridges } = useRunTarget("", true);
  useEffect(() => setRaw({ box: picks.box, provider: "claude", model: picks.model, effort: picks.effort }), [picks.box, picks.model, picks.effort]);
  useEffect(() => keep(PICKS_KEY, picks), [picks]);
  useEffect(() => keep(THREAD_KEY, thread), [thread]);

  const projects = useProjects();
  const settings = useProjectSettings();
  const openPlans = useOpenPlans();
  const fallback = settings?.defaultProject || projects?.[0]?.id || "";
  const project = projects?.some((p) => p.id === picks.project) ? picks.project! : fallback;
  const plans = (openPlans ?? []).filter((p) => (p.project || fallback) === project)
    .sort((a, b) => (Date.parse(b.updatedAt) || 0) - (Date.parse(a.updatedAt) || 0));
  const plan = plans.find((p) => p.id === picks.plan);
  const folder = pickFolder(t.bridge, plan);

  const [open, setOpen] = useState(false);
  const [text, setText] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const gear = useRef<HTMLButtonElement>(null);
  const box = useRef<HTMLTextAreaElement>(null);
  const sheet = useRef<HTMLDivElement>(null);
  const end = useRef<HTMLDivElement>(null);

  const why = t.why || (!folder ? `no work folder on ${t.box}: add one under Runs, or set WORK_ROOTS in its bridge's .env` : "");
  // a message to the thread runs with the thread's family (bridge family.py, the owner, 2026-12-27): shown as it runs
  const going = thread && sameThread(thread, t.box, project, plan?.id ?? "") ? thread.sessionId : undefined;
  const fam = useFamily(going);
  const shown = [projects?.find((p) => p.id === project)?.name ?? project, plan ? plan.title : "no plan", t.box,
    fam ? `${shortModel(fam.model)} · ${fam.effort} (kept from the first run)` : shortModel(t.model), fam ? "" : t.effort, folder]
    .filter(Boolean).join(" · ");

  const openSheet = () => { if (!otherPopupOpen(document, sheet.current)) setOpen(true); };
  // the focus goes back to the gear by Popup.tsx, only when the sheet closes with the focus inside it
  const closeSheet = () => setOpen(false);

  async function send() {
    const said = text.trim();
    if (!said || busy) return;
    if (why) return setError(why);
    setBusy(true);
    setError("");
    try {
      const w = { model: t.model, effort: t.effort };
      if (thread && sameThread(thread, t.box, project, plan?.id ?? "")) {
        const id = await sendMessage(t.box, thread.sessionId!, thread.folder, said, w);
        setThread({ ...thread, runs: [...thread.runs, { id, text: said }] });
      } else {
        const id = await startRun(t.box, folder, withPlanLine(said, plan), w, true, false,
          { planId: plan?.id, project, ownerText: plan ? said : undefined });
        setThread({ box: t.box, folder, project, plan: plan?.id ?? "", runs: [{ id, text: said }] });
      }
      setText("");
    } catch (e) {
      setError(String((e as { code?: string; message?: string }).code ?? (e as Error).message ?? e));
    }
    setBusy(false);
    requestAnimationFrame(() => { end.current?.scrollIntoView({ block: "end" }); box.current?.focus(); });
  }
  // the box grows with its text, up to 40% of the height
  useEffect(() => { const b = box.current; if (b) { b.style.height = "auto"; b.style.height = b.scrollHeight + 2 + "px"; } }, [text]);

  const set = (p: Partial<Picks>) => { setPicks((x) => ({ ...x, ...p })); setError(""); };
  const sessionOf = (sid: string) => setThread((x) => (x && !x.sessionId ? { ...x, sessionId: sid } : x));

  return (
    <section className="present-work" aria-label="Start a session" data-present-work>
      <h2 className="pw-head">Start a session{thread?.runs.length ? ` (${thread.runs.length})` : ""}</h2>
      <div className="pw-replies" aria-live="polite">
        {!thread?.runs.length && <p className="pw-empty">Replies show here after you send.</p>}
        {thread?.runs.map((r, i) => <Turn key={r.id} id={r.id} text={r.text} cwd={thread.folder} first={i === 0} onSession={sessionOf} />)}
        <div ref={end} />
      </div>
      <div className="pw-composer">
        <textarea ref={box} rows={2} value={text} aria-label="Message" placeholder="What should the session do?"
          title={sendKeyHint()}
          onKeyDown={onSendKey(send, busy)} onChange={(e) => { setText(e.target.value); setError(""); }} />
        {error && <p className="bad small" role="alert">{error}</p>}
        <div className="pw-row">
          <button ref={gear} className="pw-ic" aria-haspopup="dialog" aria-expanded={open} aria-label="Session settings"
            title={`Session settings: ${shown}`} onClick={() => (open ? closeSheet() : openSheet())}>
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="3" /><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3 1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8 1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z" /></svg>
          </button>
          <button className="pw-ic pw-send" aria-label="Send" title={why || sendKeyHint()} disabled={busy || !text.trim()} onClick={send}>
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M12 19V5M5 12l7-7 7 7" /></svg>
          </button>
        </div>
      </div>

      {open && (
        <Popup boxRef={sheet} className="pw-sheet" back="pw-pop" modal labelledBy="pw-sheet-title" leave outside="press" within={gear} returnTo={gear} onClose={closeSheet}>
            <div className="pw-sheet-head">
              <h3 id="pw-sheet-title">Session settings</h3>
              <button className="pw-x" aria-label="Close (Escape)" onClick={closeSheet}>✕</button>
            </div>
            <label>Project
              <select value={project} onChange={(e) => set({ project: e.target.value, plan: "" })}>
                {!projects?.length && <option value="">{projects ? "no project yet" : "loading"}</option>}
                {(projects ?? []).map((p) => <option key={p.id} value={p.id}>{p.name}{p.id === settings?.defaultProject ? " (default)" : ""}</option>)}
              </select>
            </label>
            <label>Plan
              <select value={plan?.id ?? ""} onChange={(e) => set({ plan: e.target.value })}>
                <option value="">{openPlans ? `No plan (a free session) · ${plans.length} open` : "loading"}</option>
                {plans.map((p) => <option key={p.id} value={p.id}>{p.title}</option>)}
              </select>
            </label>
            <label>Bridge
              <select value={t.box} onChange={(e) => set({ box: e.target.value })}>
                {!bridges.length && <option value="">no bridge yet</option>}
                {bridges.map((b) => <option key={b.name} value={b.name}>{b.name} · {b.online ? "online" : "offline"}</option>)}
              </select>
            </label>
            <label>Model
              <select value={t.model} disabled={!t.models.length} onChange={(e) => set({ box: t.box, model: e.target.value })}>
                {!t.models.length && <option value="">{t.why || "no model"}</option>}
                {t.models.map((m) => <option key={m.name} value={m.name}>{shortModel(m.name)}</option>)}
              </select>
            </label>
            <label>Effort
              <select value={t.effort} disabled={!t.efforts?.length} onChange={(e) => set({ box: t.box, model: t.model, effort: e.target.value })}>
                {!t.efforts?.length && <option value="">no effort</option>}
                {(t.efforts ?? []).map((x) => <option key={x} value={x}>{x}</option>)}
              </select>
            </label>
            <p className="pw-hint">Folder: {folder ? folderShort({ path: folder }) : "none"} · {folder || why}</p>
            <div className="pw-sheet-acts">
              <button className="pw-done" onClick={closeSheet}>Done</button>
              <button className="pw-new" disabled={!thread} title="The next message starts a new session"
                onClick={() => { setThread(null); setText(""); closeSheet(); }}>New session</button>
            </div>
            <p className="pw-hint">Kept for the next time. A new bridge, project or plan starts a new session. Escape or a click outside closes.</p>
        </Popup>
      )}
    </section>
  );
}

// One message and its reply: the words sent, then the run's state; running: the live text from the PC; done: the reply.
function Turn({ id, text, cwd, first, onSession }: { id: string; text: string; cwd: string; first: boolean; onSession: (sid: string) => void }) {
  const r = useRunDoc(id);
  useEffect(() => { if (first && r?.sessionId) onSession(r.sessionId); }, [first, r?.sessionId]);
  const st = r?.status;
  return (
    <div className="pw-turn" data-run={id} data-status={st ?? "reading"}>
      <div className="pw-msg pw-me">{text}</div>
      <div className="pw-msg">
        {r === undefined ? <p className="muted small">reading</p>
          : r === null ? <p className="muted small">this run is gone</p>
          : st === "new" ? <p className="muted small">sent; the bridge on {r.machine} picks it up</p>
          : st === "waiting" ? <p className="muted small">waiting{r.waitReason ? `: ${r.waitReason}` : ""}</p>
          : st === "running" || st === "stopping" ? <LiveText run={id} cwd={cwd} />
          : st === "done" ? <PcText run={id} cwd={cwd} />
          : <p className="bad small">{st}{r.error ? `: ${r.error}` : ""}</p>}
      </div>
    </div>
  );
}

