// The Office tab's Now: the field (the owner, 2026-12-08, review 9474945f: "Now first"; "each plan is a small room
// inside the big field, and the small room expand when more agent work in it, the orchestrator will have sub level
// inside each room"; fast track "yes"; the card buttons "Do as your preview first"; "Pick the orders log (A) and build
// it with the two levels. then B is an option to trigger on or off for which room."; "hide the why in the review board
// items details popup when open it"). The model is field.ts, the drawing FieldCanvas.tsx.
// What acts here: Ask (a fork answers, the run goes on), Send a message, Stop (two presses), the room lead switch,
// Answer and Approve on Your turn, Publish for guests. Everything else only shows.
import { useEffect, useMemo, useState } from "react";
import { sendAsk, sendMessage, setLead, stopRun, useCommand, useFieldOrders, useInbox, useInboxSince, useLeads, useRoomOrders, useRuns, useRunsSince, useTracks, type InboxItem, type Plan, type Run } from "./data";
import { FieldCanvas, colourOf, type CRoom, type Hit } from "./FieldCanvas";
import { GuestView } from "./Guest";
import { ACTS, TurnRow } from "./OfficeView";
import { NO_PLAN, fieldOf, guestCopy, guestNumbers, type GuestCopy, type Order, type Room, type Worker } from "./field";
import { guestError, publishGuest, readGuest, unpublishGuest } from "./guestStore";
import { approved, dur, type OAsk, type OCmd, type OfficePlan } from "./office";
import { Section } from "./Section";

const hm = (iso: string) => { const d = new Date(iso); return Number.isNaN(+d) ? "" : d.toTimeString().slice(0, 8); };
const ago = (iso: string, now: number) => { const t = Date.parse(iso); return Number.isFinite(t) ? dur(Math.max(0, now - t / 1000)) + " ago" : "never"; };
const oask = (x: InboxItem): OAsk => ({ id: x.id, kind: x.kind === "result" ? "result" : "question", s: (x.sessionId ?? "").slice(0, 6), step: x.stepId || undefined,
  a: Date.parse(x.createdAt) / 1000, b: null, title: x.title, ok: false });

function Orders({ rows, empty }: { rows: Order[] | null; empty: string }) {
  if (!rows) return <p className="muted small">Loading</p>;
  if (rows.length === 0) return <p className="muted small">{empty}</p>;
  return <>{rows.map((o) => (
    <div key={o.id} className="of-row small" data-order={o.who}>
      <b>{hm(o.at)} · {o.who}{o.stepId ? " · " + o.stepId : ""}</b> · {o.what}
      {o.why && <div className="muted">Why: {o.why}</div>}
    </div>
  ))}</>;
}

function AskAnswer({ id }: { id: string }) {
  const c = useCommand(id);
  if (!c || !c.answer) return <p className="muted small" data-ask="waiting">Asking. A copy of the session reads the question and answers here; the run goes on. {c?.status === "failed" ? "The ask failed: " + (c.error ?? "") : ""}</p>;
  return <div className="of-pick" data-ask="answered">{c.answer.text || <span className="bad">{c.answer.error}</span>}{typeof c.costUsd === "number" && <div className="muted small">This answer cost ${c.costUsd.toFixed(2)}.</div>}</div>;
}

function WorkerCard({ w, room, now }: { w: Worker; room: Room; now: number }) {
  const [askId, setAskId] = useState("");
  const [text, setText] = useState("");
  const [armed, setArmed] = useState(false);
  const [note, setNote] = useState("");
  const run = async (f: () => Promise<unknown>, ok: string) => { try { await f(); setNote(ok); } catch (e) { setNote(String((e as { code?: string }).code ?? e)); } };
  return (
    <>
      <h3>Session {w.s} · {room.title}{w.step ? " · " + w.step : ""}</h3>
      <div className="of-kv">
        <b>Headline</b><span>{w.head || "none set"}{w.headAt && <span className="muted small"> (set by the session, {ago(w.headAt, now)})</span>}</span>
        <b>Next</b><span>{w.next || "not said"}</span>
        <b>Fast track</b><span className="of-fast">{w.line}</span>
        <b>So far</b><span>{w.runId ? `${w.n} actions · ${w.files} files touched · at work for ${dur(now - w.since)}` : `asks you, for ${dur(now - w.since)}`}</span>
      </div>
      <Section id="office.card.last" title="Last actions" extra={String(w.last.length)}>
        {w.last.length === 0 && <p className="muted small">No action read yet. The bridge reads a run's actions every 5 seconds.</p>}
        {w.last.map((x, i) => <div key={i} className="of-row small">{hm(x.at)} · {x.text}</div>)}
      </Section>
      <div className="of-acts">
        <button data-act="ask" disabled={!!askId} onClick={() => run(async () => setAskId(await sendAsk({ machine: w.machine, sessionId: w.sessionId, cwd: w.cwd, planId: w.planId, step: w.step, runId: w.runId }, "")), "")}>Ask: what are you doing?</button>
        {w.runId && <button data-act="stop" onClick={() => (armed ? run(() => stopRun(w.machine, w.runId), "Stop sent.") : setArmed(true))}>{armed ? "Press again to stop this run" : "Stop this run"}</button>}
      </div>
      {askId && <AskAnswer id={askId} />}
      <textarea rows={2} value={text} placeholder="A message to this session" onChange={(e) => setText(e.target.value)} />
      <div className="of-acts"><button data-act="msg" disabled={!text.trim()} onClick={() => run(() => sendMessage(w.machine, w.sessionId, w.cwd, text.trim()), "Message sent: it reaches the session after its current turn.").then(() => setText(""))}>Send a message</button></div>
      {note && <p className="muted small">{note}</p>}
    </>
  );
}

function LeadCard({ room, onReplay, given }: { room: Room; onReplay?: (planId: string) => void; given?: Order[] }) {
  const read = useRoomOrders(room.planId || undefined), orders = given ? given.filter((o) => o.planId === room.planId) : read;
  const mine = (orders ?? []).filter((o) => o.level === "room");
  return (
    <>
      <h3>Room lead · {room.title}</h3>
      <div className="of-kv"><b>Who</b><span>{room.planId ? `The plan's own session (plan ${room.planId.slice(0, 8)})` : "Nobody: these sessions work outside any plan"}</span><b>Workers</b><span>{room.workers.length} in the room now</span></div>
      {room.planId !== NO_PLAN && (
        <div className="of-pick" data-lead={String(room.lead)}>
          <b>Who picks the next step: {room.lead ? "the room lead" : "the rules"}</b>
          <div className="muted small">Off: Run all steps starts the steps in the plan's order. On: when two or more steps may start, the plan's own session picks one of them and says why; it never picks a step the rules do not allow. Each pick is one short run of that session.</div>
          <div className="of-acts"><button data-act="lead" onClick={() => setLead(room.planId, !room.lead)}>{room.lead ? "Switch off: the rules decide" : "Switch on: the room lead decides"}</button></div>
        </div>
      )}
      <Section id="office.card.roomorders" title="Orders of this room" extra={orders ? String(mine.length) : ""}>
        <Orders rows={orders && mine} empty="No order yet. The log starts when the bridge runs this version; earlier decisions are not in it." />
      </Section>
      {room.planId !== NO_PLAN && onReplay && <div className="of-acts"><button onClick={() => onReplay(room.planId)}>Replays of this plan</button></div>}
    </>
  );
}

function MainCard({ rooms, workers, turn, given }: { rooms: number; workers: number; turn: number; given?: Order[] }) {
  const read = useFieldOrders(), orders = given ? given.filter((o) => o.level === "field") : read;
  return (
    <>
      <h3>Field lead · the bridge</h3>
      <div className="of-kv"><b>Rooms</b><span>{rooms} open, {workers} workers</span><b>Your turn</b><span>{turn} waiting</span></div>
      <p className="muted small">It decides over every room: which box runs a step, a pause before the usage limit, a tool call that hangs, and which questions reach your inbox. Each room's own lead decides inside its room.</p>
      <Section id="office.card.fieldorders" title="Orders of the field" extra={orders ? String(orders.length) : ""}>
        <Orders rows={orders} empty="No order yet. The log starts when the bridge runs this version." />
      </Section>
    </>
  );
}

function PaperCard({ item, plan, items, now, onOpen, given }: { item: InboxItem; plan?: Plan; items: InboxItem[]; now: number; onOpen?: (id: string) => void; given?: Order[] }) {
  const read = useRoomOrders(item.planId || undefined), orders = given ? given.filter((o) => o.planId === item.planId) : read;
  const why = (orders ?? []).filter((o) => item.stepId && o.stepId === item.stepId);
  return (
    <>
      <h3>Result for your review</h3>
      <TurnRow x={oask(item)} T={now} turn={{ items, plan, onOpen, acts: ACTS }} />
      <div className="of-kv"><b>Plan</b><span>{plan?.title ?? "none"}</span><b>Step</b><span>{item.stepId || "none"}</span><b>Session</b><span>{(item.sessionId ?? "").slice(0, 6)}</span></div>
      <Section id="office.card.why" title="Why it is here" extra={orders ? String(why.length) : ""} open={false}>
        <Orders rows={orders && why} empty={item.stepId ? "No order on this step in the log. The log starts when the bridge runs this version." : "This result names no step, so no order can be matched to it."} />
      </Section>
    </>
  );
}

// Publish for guests: a replay of the last days over every plan, in plain words (field.ts guestCopy)
const WINDOWS: [string, number][] = [["Last 24 hours", 1], ["Last 3 days", 3], ["Last 7 days", 7]];
export function windowPlans(plans: Plan[], runs: Run[], inbox: InboxItem[], now: number): OfficePlan[] {
  const sec = (v?: string | null) => (v ? Date.parse(v) / 1000 : NaN);
  // the sessions that work outside any plan are one more room, as on the field
  const known = new Set(plans.map((p) => p.id)), of = (id?: string) => (id && known.has(id) ? id : "");
  return [...plans, { id: "", title: "Other work" } as Plan].map((p) => {
    const cmds: OCmd[] = runs.filter((c) => of(c.planId) === p.id && ["start", "message", "check", "step_check", "evidence", "continue", "auto_continue", "plan"].includes(c.action) && c.sessionId && Number.isFinite(sec(c.startedAt)) && (c.endedAt || now - sec(c.startedAt) < 6 * 3600))
      .map((c) => ({ id: c.id, s: c.sessionId!.slice(0, 6), step: c.stepId, role: ["evidence", "step_check", "check"].includes(c.action) ? "check" as const : "work" as const,
        a: sec(c.startedAt), b: c.endedAt ? sec(c.endedAt) : null, status: c.status, now: "", cost: 0 }));
    const asks: OAsk[] = inbox.filter((x) => of(x.planId) === p.id && (x.kind === "result" || x.kind === "question"))
      .map((x) => ({ id: x.id, kind: x.kind === "result" ? "result" as const : "question" as const, s: (x.sessionId ?? "").slice(0, 6), step: x.stepId || undefined,
        a: sec(x.createdAt), b: x.answer?.at ? sec(x.answer.at) : null, title: "", ok: approved(x) }));
    return { id: p.id, title: p.title, phase: "", steps: [], ev: [], cmds, asks, stale: 0 };
  });
}
function GuestBox({ plans }: { plans: Plan[] }) {
  const [days, setDays] = useState(1);
  const [names, setNames] = useState(false);
  const [note, setNote] = useState("");
  const [live, setLive] = useState<GuestCopy | null | undefined>(undefined);
  const [show, setShow] = useState(false);
  const since = useMemo(() => new Date(Math.floor(Date.now() / 3600_000) * 3600_000 - days * 86400_000).toISOString(), [days]);
  const runs = useRunsSince(since), inbox = useInboxSince(since);
  useEffect(() => { readGuest().then(setLive, () => setLive(null)); }, []);
  const copy = useMemo(() => {
    if (!runs || !inbox) return null;
    const now = Date.now() / 1000, lo = Date.parse(since) / 1000, wp = windowPlans(plans, runs, inbox, now);
    return guestCopy(wp, lo, now, names, guestNumbers(wp, lo, now), new Date().toISOString());
  }, [plans, runs, inbox, names, since]);
  const act = async (f: () => Promise<unknown>, ok: string) => { try { await f(); setNote(ok); setLive(await readGuest()); } catch (e) { setNote(guestError(e)); } };
  return (
    <Section id="office.guest" title="Guest page" extra={live === undefined ? "" : live ? `published ${live.publishedAt.slice(0, 10)}` : "nothing published"} open={false}>
      <p className="muted small">The guest page is <b>/guest</b>: no sign-in, view only, a replay in plain words. A guest sees only the copy you publish here: rooms, workers and what kind of thing each does. It holds no id, no file, step or tool name, no cost and no question or result text.</p>
      <div className="of-acts">
        {WINDOWS.map(([label, d]) => <button key={d} className={d === days ? "of-opt on" : "of-opt"} onClick={() => setDays(d)}>{label}</button>)}
        <label className="small"><input type="checkbox" checked={names} onChange={(e) => setNames(e.target.checked)} /> Show the real plan names (off: Project A, Project B)</label>
      </div>
      {!copy ? <p className="muted small">Reading the records</p> : (
        <p className="small" data-guest-copy={copy.events.length}>This copy: {copy.rooms.length} room{copy.rooms.length === 1 ? "" : "s"} ({copy.rooms.map((r) => `${r.name}: ${r.workers}`).join(", ") || "none"}), {copy.events.length} events, {Math.round(copy.length / 60)} min of replay at 1x.</p>
      )}
      <div className="of-acts">
        <button disabled={!copy || copy.events.length === 0} onClick={() => setShow(!show)}>{show ? "Hide the preview" : "Preview what a guest sees"}</button>
        <button className="primary" data-act="publish" disabled={!copy || copy.events.length === 0} onClick={() => copy && act(() => publishGuest(copy), "Published. Anyone with the /guest link sees this copy.")}>Publish this copy</button>
        <button data-act="unpublish" disabled={!live} onClick={() => act(() => unpublishGuest(), "Unpublished. The guest page shows nothing.")}>Unpublish</button>
        <a href="/guest" target="_blank" rel="noreferrer">Open /guest</a>
      </div>
      {note && <p className="small" data-guest-note>{note}</p>}
      {show && copy && <div className="guest-preview"><GuestView copy={copy} /></div>}
    </Section>
  );
}

export type Open = { t: "worker"; room: string; worker: string } | { t: "lead"; room: string } | { t: "main" } | { t: "paper"; id: string } | null;

export function OfficeField({ plans, onOpenItem, onReplay, data }: {
  plans: Plan[]; onOpenItem?: (id: string) => void; onReplay?: (planId: string) => void;
  data?: { runs: Run[]; inbox: InboxItem[]; tracks: import("./field").Track[]; leads: Record<string, boolean>; orders?: Order[]; open?: Open }; // a check gives its own records
}) {
  const liveRuns = useRuns(), liveInbox = useInbox(), liveTracks = useTracks(), liveLeads = useLeads();
  const runs = data?.runs ?? liveRuns, inbox = data?.inbox ?? liveInbox, tracks = data?.tracks ?? liveTracks, leads = data?.leads ?? liveLeads;
  const [now, setNow] = useState(() => Date.now() / 1000);
  useEffect(() => { const h = setInterval(() => setNow(Date.now() / 1000), 5000); return () => clearInterval(h); }, []);
  const [open, setOpen] = useState<Open>(data?.open ?? null);
  const F = useMemo(() => fieldOf(plans, runs ?? [], inbox ?? [], tracks ?? [], leads, now), [plans, runs, inbox, tracks, leads, now]);
  useEffect(() => { const k = (e: KeyboardEvent) => e.key === "Escape" && setOpen(null); window.addEventListener("keydown", k); return () => window.removeEventListener("keydown", k); }, []);
  if (!runs || !inbox) return <p className="muted">Loading</p>;

  const rooms: CRoom[] = F.rooms.map((r) => ({ key: r.planId, name: r.title, lead: r.lead,
    workers: r.workers.map((w) => ({ key: w.key, top: (w.step || "plan") + " · " + w.s + (w.asks > 1 ? ` · ${w.asks} asks` : ""), line: w.line, needs: w.st === "needs", kind: w.kind })) }));
  const onHit = (h: Hit) => setOpen(h.t === "review" ? (F.review[h.i] ? { t: "paper", id: F.review[h.i].id } : null) : h);
  const room = open && (open.t === "worker" || open.t === "lead") ? F.rooms.find((r) => r.planId === open.room) : undefined;
  const worker = open?.t === "worker" ? room?.workers.find((w) => w.key === open.worker) : undefined;
  const paper = open?.t === "paper" ? F.review.find((x) => x.id === open.id) : undefined;
  const feed = F.rooms.flatMap((r) => r.workers.flatMap((w) => w.last.map((x) => ({ ...x, room: r, w })))).sort((a, b) => b.at.localeCompare(a.at)).slice(0, 14);
  const turn = [...F.asks, ...F.review];
  const planOf = (id?: string) => plans.find((p) => p.id === id);
  const shown = (open?.t === "worker" && worker && room) || (open?.t === "lead" && room) || open?.t === "main" || (open?.t === "paper" && paper);

  return (
    <div className="office" data-office-field data-rooms={F.rooms.length} data-workers={F.workers}>
      <Section id="office.field" title="Office" extra={`${F.workers} working in ${F.rooms.length} room${F.rooms.length === 1 ? "" : "s"}`} main>
        <div className="of-hud">
          <div className="of-chip"><b>Working now</b>{F.workers}</div>
          <div className="of-chip"><b>Rooms open</b>{F.rooms.length}</div>
          <div className="of-chip"><b>Biggest room</b>{Math.max(0, ...F.rooms.map((r) => r.workers.length))}</div>
          <div className={turn.length ? "of-chip hot" : "of-chip"}><b>Your turn</b>{turn.length}</div>
          <div className="of-chip"><b>Open plans with nobody (no room)</b>{F.quiet}</div>
        </div>
        <FieldCanvas rooms={rooms} review={F.review.length} leadName="Field lead" tag="Now" onHit={onHit} />
        {F.rooms.length === 0 && <p className="muted">Nobody works at this moment. A room opens when a session starts on a plan and closes when its last worker leaves.</p>}
        <ul className="of-legend">
          <li><span className="of-dot" style={{ background: "#fff" }} />white cap = the field lead (the bridge)</li>
          <li><span className="of-dot" style={{ background: colourOf(F.rooms[0]?.planId ?? "x") }} />coloured cap = a room's lead (the plan's session); a star = it picks the next step</li>
          <li><span className="of-dot working" />green = step and session</li>
          <li><span className="of-dot" style={{ background: "#9fd0ff" }} />blue line = what it does now (fast track)</li>
          <li><span className="of-dot needs" />"!" = it asks you</li>
          <li><span className="of-dot review" />amber paper = a result waits for your review</li>
        </ul>
        <p className="muted small">Tap a worker, a room lead, the field lead or an amber paper.</p>
      </Section>

      <Section id="office.track" title="Live track" extra={`${feed.length} latest actions`}>
        {feed.length === 0 && <p className="muted">No action read yet. The bridge reads each going run's actions every 5 seconds.</p>}
        {feed.map((x, i) => <div key={i} className={i ? "of-row muted" : "of-row"}><span className={"of-dot " + (x.kind === "ask" || x.kind === "result" ? "needs" : x.kind === "write" ? "todo" : x.kind === "run" ? "checking" : "working")} />{hm(x.at)} · {x.room.title}{x.w.step ? " " + x.w.step : ""} · {x.text}</div>)}
      </Section>

      <Section id="office.fieldturn" title="Your turn" extra={String(turn.length)}>
        {turn.map((x) => <TurnRow key={x.id} x={oask(x)} T={now} turn={{ items: inbox, plan: planOf(x.planId), onOpen: onOpenItem, acts: ACTS }} />)}
        {turn.length === 0 && <p className="muted">Nothing waits for you.</p>}
      </Section>

      <GuestBox plans={plans} />

      {shown && (
        <div className="of-pop" data-pop={open!.t} onClick={(e) => e.target === e.currentTarget && setOpen(null)}>
          <div className="of-card">
            {open!.t === "worker" && worker && room && <WorkerCard key={worker.key} w={worker} room={room} now={now} />}
            {open!.t === "lead" && room && <LeadCard room={room} onReplay={onReplay} given={data?.orders} />}
            {open!.t === "main" && <MainCard rooms={F.rooms.length} workers={F.workers} turn={turn.length} given={data?.orders} />}
            {open!.t === "paper" && paper && <PaperCard item={paper} plan={planOf(paper.planId)} items={inbox} now={now} onOpen={onOpenItem} given={data?.orders} />}
            <div className="of-acts"><button onClick={() => setOpen(null)}>Close</button></div>
          </div>
        </div>
      )}
    </div>
  );
}
