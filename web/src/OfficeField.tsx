// The Office tab's Now: the field (the owner, 2026-12-08, review 9474945f: "Now first"; "each plan is a small room
// inside the big field, and the small room expand when more agent work in it, the orchestrator will have sub level
// inside each room"; fast track "yes"; the card buttons "Do as your preview first"; "Pick the orders log (A) and build
// it with the two levels. then B is an option to trigger on or off for which room."; "hide the why in the review board
// items details popup when open it"). The model is field.ts, the drawing FieldCanvas.tsx.
// What acts here: Ask (a fork answers, the run goes on), Send a message, Stop (two presses), the room lead switch,
// Answer and Approve on Your turn. Everything else only shows.
// Details (the owner, 2026-12-08: "make a \"Details\" button which clicked will show a popup with full details of the inbox
// like in the inbox screen"): each Your turn line and each review paper has it; the popup holds the Inbox screen's own
// card (InboxView), so it shows and does what the Inbox does.
import { useEffect, useMemo, useState } from "react";
import { RunWithPicker } from "./Runs";
import { sendAsk, sendMessage, setLead, stopRun, useCommand, useFieldOrders, useInbox, useInboxSince, useLeads, useRoomOrders, useRuns, useRunsSince, useTracks, type InboxItem, type Plan, type Run, type RunWith } from "./data";
import { FieldCanvas, colourOf, type CRoom, type Hit } from "./FieldCanvas";
import { BoxTag, useLooks } from "./boxLook";
import type { Box } from "./bridge";
import { fieldLeads, type FieldLead, type States } from "./bridgeHealth";
import { lookFor, looksOf, type Looks } from "./look";
import { GuestView } from "./Guest";
import { InboxView } from "./Inbox";
import { ACTS, TurnRow } from "./OfficeView";
import { GUEST_DAYS, NO_PLAN, fieldOf, guestCopy, guestNumbers, guestSince, windowPlans, type Order, type Room, type Worker } from "./field";
import { dur, type OAsk } from "./office";
import { Section } from "./Section";
import { SEND_KEY_HINT, onSendKey } from "./sendKey";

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
  const [rw, setRw] = useState<RunWith>({}); // model and effort from this bridge's own list (2026-12-09, "A: Claude only there")
  const sendMsg = () => run(() => sendMessage(w.machine, w.sessionId, w.cwd, text.trim(), rw), "Message sent: it reaches the session after its current turn.").then(() => setText(""));
  return (
    <>
      <h3>Session {w.s} · {room.title}{w.step ? " · " + w.step : ""}</h3>
      <div className="of-kv">
        <b>Bridge</b><span><BoxTag name={w.machine} /></span>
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
        <button data-act="ask" disabled={!!askId} onClick={() => run(async () => setAskId(await sendAsk({ machine: w.machine, sessionId: w.sessionId, cwd: w.cwd, planId: w.planId, step: w.step, runId: w.runId }, "", rw)), "")}>Ask: what are you doing?</button>
        {w.runId && <button data-act="stop" onClick={() => (armed ? run(() => stopRun(w.machine, w.runId), "Stop sent.") : setArmed(true))}>{armed ? "Press again to stop this run" : "Stop this run"}</button>}
      </div>
      {askId && <AskAnswer id={askId} />}
      <textarea rows={2} value={text} placeholder={`A message to this session (${SEND_KEY_HINT})`} onChange={(e) => setText(e.target.value)} onKeyDown={onSendKey(sendMsg, !text.trim())} />
      <RunWithPicker box={w.machine} value={rw} onChange={setRw} compact />
      <div className="of-acts"><button data-act="msg" disabled={!text.trim()} onClick={sendMsg} title={SEND_KEY_HINT}>Send a message</button></div>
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

const WORD_DOT = { on: "working", down: "failed", checking: "", unplugged: "" };

function MainCard({ rooms, workers, turn, given, leads, looks }: { rooms: number; workers: number; turn: number; given?: Order[]; leads?: FieldLead[]; looks: Looks }) {
  const read = useFieldOrders(), orders = given ? given.filter((o) => o.level === "field") : read;
  const on = (leads ?? []).filter((l) => l.word === "on").length;
  return (
    <>
      <h3>Field lead · {leads ? `${on} of ${leads.length} bridge${leads.length === 1 ? "" : "s"} on` : "the bridges: checking"}</h3>
      {leads && (
        <ul className="of-bridges" data-lead-bridges={on}>
          {leads.map((l) => <li key={l.name} data-lead={l.name} data-word={l.word}><BoxTag name={l.name} looks={looks} /> <span className={"of-dot " + WORD_DOT[l.word]} />{l.word}</li>)}
          {leads.length === 0 && <li className="muted">No bridge is plugged in.</li>}
        </ul>
      )}
      <div className="of-kv"><b>Rooms</b><span>{rooms} open, {workers} workers</span><b>Your turn</b><span>{turn} waiting</span></div>
      <p className="muted small">It decides over every room: which box runs a step, a pause before the usage limit, a tool call that hangs, and which questions reach your inbox. Each room's own lead decides inside its room.</p>
      <Section id="office.card.fieldorders" title="Orders of the field" extra={orders ? String(orders.length) : ""}>
        <Orders rows={orders} empty="No order yet. The log starts when the bridge runs this version." />
      </Section>
    </>
  );
}

function PaperCard({ item, plan, items, now, onOpen, onDetails, given }: { item: InboxItem; plan?: Plan; items: InboxItem[]; now: number; onOpen?: (id: string) => void; onDetails?: (id: string) => void; given?: Order[] }) {
  const read = useRoomOrders(item.planId || undefined), orders = given ? given.filter((o) => o.planId === item.planId) : read;
  const why = (orders ?? []).filter((o) => item.stepId && o.stepId === item.stepId);
  return (
    <>
      <h3>Result for your review</h3>
      <TurnRow x={oask(item)} T={now} turn={{ items, plan, onOpen, onDetails, acts: ACTS }} />
      <div className="of-kv"><b>Plan</b><span>{plan?.title ?? "none"}</span><b>Step</b><span>{item.stepId || "none"}</span><b>Session</b><span>{(item.sessionId ?? "").slice(0, 6)}</span></div>
      <Section id="office.card.why" title="Why it is here" extra={orders ? String(why.length) : ""} open={false}>
        <Orders rows={orders && why} empty={item.stepId ? "No order on this step in the log. The log starts when the bridge runs this version." : "This result names no step, so no order can be matched to it."} />
      </Section>
    </>
  );
}

// The guest page's replay, picked here: the time it covers and whether rooms carry the real plan names (the owner,
// 2026-12-08, question 4ed4e8a1: "guest page check for credential, if logged in then go for real guest page, if not then
// use a stub as preview page"; plan names "Hidden by default"). Nothing is stored for guests: /guest, signed in, builds
// this replay from the bridges as this box does; not signed in, it plays a sample.
function GuestBox({ plans }: { plans: Plan[] }) {
  const [days, setDays] = useState(3);
  const [names, setNames] = useState(false);
  const [show, setShow] = useState(false);
  const since = useMemo(() => guestSince(days), [days]);
  const runs = useRunsSince(since), inbox = useInboxSince(since);
  const copy = useMemo(() => {
    if (!runs || !inbox) return null;
    const now = Date.now() / 1000, lo = Date.parse(since) / 1000, wp = windowPlans(plans, runs, inbox, now);
    return guestCopy(wp, lo, now, names, guestNumbers(wp, lo, now), new Date().toISOString());
  }, [plans, runs, inbox, names, since]);
  const link = `/guest?days=${days}${names ? "&names=1" : ""}`;
  return (
    <Section id="office.guest" title="Guest page" extra="/guest" open={false}>
      <p className="muted small">The guest page is <b>/guest</b>: view only, a replay in plain words, with no id, no file, step or tool name, no cost and no question or result text. On a device where you are signed in it plays the real replay picked here, read from your bridges. On any other device it plays a sample that holds none of your work. Nothing is stored anywhere for guests.</p>
      <div className="of-acts">
        {GUEST_DAYS.map((d) => <button key={d} className={d === days ? "of-opt on" : "of-opt"} onClick={() => setDays(d)}>{d === 1 ? "Last 24 hours" : `Last ${d} days`}</button>)}
        <label className="small"><input type="checkbox" checked={names} onChange={(e) => setNames(e.target.checked)} /> Show the real plan names (off: Project A, Project B)</label>
      </div>
      {!copy ? <p className="muted small">Reading the records</p> : (
        <p className="small" data-guest-copy={copy.events.length}>This replay: {copy.rooms.length} room{copy.rooms.length === 1 ? "" : "s"} ({copy.rooms.map((r) => `${r.name}: ${r.workers}`).join(", ") || "none"}), {copy.events.length} events, {Math.round(copy.length / 60)} min at 1x.</p>
      )}
      <div className="of-acts">
        <button disabled={!copy || copy.events.length === 0} onClick={() => setShow(!show)}>{show ? "Hide the preview" : "Preview it here"}</button>
        <a href={link} target="_blank" rel="noreferrer" data-guest-link={link}>Open {link}</a>
      </div>
      {show && copy && <div className="guest-preview"><GuestView copy={copy} /></div>}
    </Section>
  );
}

export type Open = { t: "worker"; room: string; worker: string } | { t: "lead"; room: string } | { t: "main" } | { t: "paper"; id: string } | { t: "details"; id: string } | null;

export function OfficeField({ plans, onOpenItem, onReplay, data, bridges }: {
  plans: Plan[]; onOpenItem?: (id: string) => void; onReplay?: (planId: string) => void;
  bridges?: { list: Box[] | null; states: States }; // the page's one bridge check (Health.tsx useBridges): which bridges are on
  data?: { runs: Run[]; inbox: InboxItem[]; tracks: import("./field").Track[]; leads: Record<string, boolean>; orders?: Order[]; open?: Open }; // a check gives its own records
}) {
  // one look per bridge for the leads, the workers and the legend: the page's bridge list when given, else the registry read
  const readLooks = useLooks(), looks = useMemo(() => (bridges?.list ? looksOf(bridges.list) : readLooks), [bridges?.list, readLooks]);
  const liveRuns = useRuns(), liveInbox = useInbox(), liveTracks = useTracks(), liveLeads = useLeads();
  const runs = data?.runs ?? liveRuns, inbox = data?.inbox ?? liveInbox, tracks = data?.tracks ?? liveTracks, leads = data?.leads ?? liveLeads;
  const [now, setNow] = useState(() => Date.now() / 1000);
  useEffect(() => { const h = setInterval(() => setNow(Date.now() / 1000), 5000); return () => clearInterval(h); }, []);
  const [open, setOpen] = useState<Open>(data?.open ?? null);
  const F = useMemo(() => fieldOf(plans, runs ?? [], inbox ?? [], tracks ?? [], leads, now), [plans, runs, inbox, tracks, leads, now]);
  useEffect(() => { const k = (e: KeyboardEvent) => e.key === "Escape" && setOpen(null); window.addEventListener("keydown", k); return () => window.removeEventListener("keydown", k); }, []);
  if (!runs || !inbox) return <p className="muted">Loading</p>;

  const rooms: CRoom[] = F.rooms.map((r) => ({ key: r.planId, name: r.title, lead: r.lead,
    workers: r.workers.map((w) => ({ key: w.key, top: (w.step || "plan") + " · " + w.s + (w.asks > 1 ? ` · ${w.asks} asks` : ""), line: w.line, needs: w.st === "needs", kind: w.kind, colour: lookFor(looks, w.machine).colour })) }));
  // the field leads: one per bridge that is on (the owner, 2026-12-09: "the field lead icon in office not showing how
  // many bridge currently online with each color and name from each bridge")
  const leadLooks = looks;
  const bridgeLeads = bridges?.list ? fieldLeads(bridges.list, bridges.states, leadLooks) : undefined;
  const leadsOn = bridgeLeads?.filter((l) => l.word === "on"), leadsOff = bridgeLeads?.filter((l) => l.word !== "on") ?? [];
  const onHit = (h: Hit) => setOpen(h.t === "review" ? (F.review[h.i] ? { t: "paper", id: F.review[h.i].id } : null) : h);
  const room = open && (open.t === "worker" || open.t === "lead") ? F.rooms.find((r) => r.planId === open.room) : undefined;
  const worker = open?.t === "worker" ? room?.workers.find((w) => w.key === open.worker) : undefined;
  const paper = open?.t === "paper" ? F.review.find((x) => x.id === open.id) : undefined;
  const feed = F.rooms.flatMap((r) => r.workers.flatMap((w) => w.last.map((x) => ({ ...x, room: r, w })))).sort((a, b) => b.at.localeCompare(a.at)).slice(0, 14);
  const turn = [...F.asks, ...F.review];
  const planOf = (id?: string) => plans.find((p) => p.id === id);
  const onDetails = (id: string) => setOpen({ t: "details", id });
  const detail = open?.t === "details" ? inbox.find((x) => x.id === open.id) : undefined;
  const shown = (open?.t === "worker" && worker && room) || (open?.t === "lead" && room) || open?.t === "main" || (open?.t === "paper" && paper) || (open?.t === "details" && detail);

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
        <FieldCanvas rooms={rooms} review={F.review.length} leadName="Field lead" tag="Now" onHit={onHit}
          leads={leadsOn?.map((l) => ({ key: l.name, name: l.label, colour: l.colour }))} leadTotal={bridgeLeads?.length} />
        {F.rooms.length === 0 && <p className="muted">Nobody works at this moment. A room opens when a session starts on a plan and closes when its last worker leaves.</p>}
        <ul className="of-legend">
          <li data-legend-leads={leadsOn?.length ?? ""}><span className="of-dot" style={{ background: "#fff" }} />white cap = a field lead, one per bridge that is on
            {bridgeLeads ? <> ({leadsOn!.length} of {bridgeLeads.length}):{" "}{leadsOn!.map((l) => <BoxTag key={l.name} name={l.name} looks={leadLooks} />)}{leadsOn!.length === 0 && "none "}
              {leadsOff.length > 0 && <span className="muted">not on: {leadsOff.map((l) => <BoxTag key={l.name} name={l.name} looks={leadLooks} />)}</span>}</> : " (checking)"}</li>
          <li><span className="of-dot" style={{ background: colourOf(F.rooms[0]?.planId ?? "x") }} />coloured cap = a room's lead (the plan's session); a star = it picks the next step</li>
          <li><span className="of-dot working" />green = step and session</li>
          <li data-legend-bridges>shirt and desk edge = the bridge it runs on:{" "}{[...new Set(F.rooms.flatMap((r) => r.workers.map((w) => w.machine)))].sort().map((m) => <BoxTag key={m} name={m} looks={looks} />)}{F.workers === 0 && "none at work"}</li>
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
        {turn.map((x) => <TurnRow key={x.id} x={oask(x)} T={now} turn={{ items: inbox, plan: planOf(x.planId), onOpen: onOpenItem, onDetails, acts: ACTS }} />)}
        {turn.length === 0 && <p className="muted">Nothing waits for you.</p>}
      </Section>

      <GuestBox plans={plans} />

      {shown && (
        <div className="of-pop" data-pop={open!.t} onClick={(e) => e.target === e.currentTarget && setOpen(null)}>
          <div className={open!.t === "details" ? "of-card wide" : "of-card"}>
            {open!.t === "details" && detail && (
              <div data-details={detail.id}>
                <div className="of-acts of-top"><button onClick={() => setOpen(null)}>Close</button>{onOpenItem && <button onClick={() => onOpenItem(detail.id)}>Open in Inbox</button>}</div>
                <InboxView key={detail.id} item={detail} plan={planOf(detail.planId)} items={inbox} />
              </div>
            )}
            {open!.t === "worker" && worker && room && <WorkerCard key={worker.key} w={worker} room={room} now={now} />}
            {open!.t === "lead" && room && <LeadCard room={room} onReplay={onReplay} given={data?.orders} />}
            {open!.t === "main" && <MainCard rooms={F.rooms.length} workers={F.workers} turn={turn.length} given={data?.orders} leads={bridgeLeads} looks={leadLooks} />}
            {open!.t === "paper" && paper && <PaperCard item={paper} plan={planOf(paper.planId)} items={inbox} now={now} onOpen={onOpenItem} onDetails={onDetails} given={data?.orders} />}
            <div className="of-acts"><button onClick={() => setOpen(null)}>Close</button></div>
          </div>
        </div>
      )}
    </div>
  );
}
