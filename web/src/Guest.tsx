// The guest page, /guest (the owner, 2026-12-08: "another sub url which no need to login ... So guest is a view only
// with the replay"; "when a senior high level (old guys) come to see, they not technically strong enough to do the
// coding or the work but I need to make impress with them"). View only, no button that acts: it plays a replay in plain
// words on the same field as the Office tab.
import { useEffect, useMemo, useState } from "react";
import { FieldCanvas, type CRoom } from "./FieldCanvas";
import { onAuthStateChanged, signInWithPopup } from "firebase/auth";
import { useInboxSince, usePlans, useRunsSince } from "./data";
import { PLAIN, guestAt, guestCopy, guestDays, guestNumbers, guestSince, sampleCopy, simCopy, ticketCopy, windowPlans, type GuestCopy } from "./field";
import { auth, google } from "./firebase";
import { checkOwner } from "./owner";

const STEPS: [string, string][] = [["1 · The leads hand out", "each room has a lead that gives tasks to its workers"], ["2 · Workers build", "several workers build at the same time"],
  ["3 · Another checks", "a second worker checks the first one's work"], ["4 · The owner approves", "nothing counts until a person says yes"]];
// the ticket team's four steps (ticketCopy in field.ts)
const TICKET_STEPS: [string, string][] = [["1 · A ticket comes in", "the right people pick it up"], ["2 · The team builds", "Frontend, Backend and DBA work at the same time"],
  ["3 · The tester tests", "a failed test goes back to the builder"], ["4 · The owner reviews", "nothing ships until a person says yes"]];

export function GuestView({ copy, startAt = 0, still = false }: { copy: GuestCopy; startAt?: number; still?: boolean }) {
  const [pp, setPp] = useState(startAt);
  const [playing, setPlaying] = useState(!still);
  const [speed, setSpeed] = useState(1);
  useEffect(() => {
    if (!playing) return;
    const h = setInterval(() => setPp((p) => (p >= copy.length ? p : Math.min(copy.length, p + 0.25 * speed))), 250);
    return () => clearInterval(h);
  }, [playing, speed, copy.length]);
  const S = useMemo(() => guestAt(copy, pp), [copy, pp]);
  const workers = S.rooms.reduce((n, r) => n + r.workers.length, 0), open = S.rooms.filter((r) => r.workers.length > 0);
  const ticket = copy.kind === "ticket", who = (room: number, n: number) => copy.rooms[room]?.roles?.[n] ?? "Worker " + (n + 1);
  const rooms: CRoom[] = S.rooms.map((r, i) => ({ key: "g" + i, name: r.name, lead: false,
    workers: r.workers.map((w) => ({ key: i + ":" + w.n, top: who(i, w.n), line: w.say ?? PLAIN[w.kind] ?? "works", needs: w.kind === "ask", kind: w.kind })) })).filter((r) => r.workers.length > 0);
  const last = S.story[S.story.length - 1];
  const hot = !last ? 0 : ["approved", "back", "answered", "result"].includes(last.kind) && (ticket || last.kind !== "result") ? 3 : last.kind === "check" || last.kind === "test" ? 2 : last.kind === "in" ? 0 : 1;
  const done = S.story.filter((e) => e.kind === "approved").length, atEnd = pp >= copy.length;
  return (
    <div className="guest" data-guest data-pp={pp.toFixed(1)} data-workers={workers}>
      <h1>{workers === 0 ? "The floor is quiet at this moment of the replay." : ticket ? `${workers} AI teammate${workers === 1 ? "" : "s"} work${workers === 1 ? "s" : ""} on ${open.length} ticket${open.length === 1 ? "" : "s"}, each ticket in its own room.` : `${workers} AI worker${workers === 1 ? "" : "s"} build${workers === 1 ? "s" : ""} ${open.length} project${open.length === 1 ? "" : "s"}, each project in its own room.`} {ticket ? "A person reviews every ticket." : "A person approves every result."}</h1>
      <div className="g-tiles">
        <div className="g-tile"><b>{workers}</b><span>{ticket ? "AI teammates" : "AI workers"} at their desks at this moment</span></div>
        <div className="g-tile"><b>{copy.numbers.results}</b><span>{ticket ? "hand-ins for review" : "pieces of work handed in"} during this replay, on {copy.numbers.plans} {ticket ? "ticket" : "project"}{copy.numbers.plans === 1 ? "" : "s"}</span></div>
        <div className="g-tile"><b>{done}</b><span>approved by the owner so far in the replay, of {copy.numbers.approved} in all</span></div>
        <div className="g-tile wait"><b>{S.waiting}</b><span>waiting for the owner at this moment</span></div>
      </div>
      <div className="g-pipe">{(ticket ? TICKET_STEPS : STEPS).map((s, i) => <div key={i} className={i === hot ? "hot" : ""}><b>{s[0]}</b><span>{s[1]}</span></div>)}</div>
      <FieldCanvas rooms={rooms} review={S.waiting} leadName={ticket ? "Team lead" : "Head of the floor"} tag={ticket ? "Ticket team · sample" : copy.from === "sample" ? "Sample replay" : `Replay · ${copy.from}${copy.to !== copy.from ? " to " + copy.to : ""}`} />
      <div className="of-bar">
        <button className="primary" onClick={() => { if (atEnd) setPp(0); setPlaying(atEnd ? true : !playing); }}>{atEnd ? "Play again" : playing ? "Pause" : "Play"}</button>
        <select value={speed} onChange={(e) => setSpeed(+e.target.value)} aria-label="Speed"><option value={1}>1x</option><option value={2}>2x</option><option value={4}>4x</option></select>
        <input type="range" min={0} max={1000} value={copy.length ? Math.round((pp / copy.length) * 1000) : 0} onChange={(e) => { setPlaying(false); setPp((copy.length * +e.target.value) / 1000); }} aria-label="Time" />
      </div>
      <details className="g-fold" open>
        <summary>What is happening, in plain words <span>{Math.min(7, S.story.length)} latest of {copy.events.length}</span></summary>
        {S.story.length === 0 && <p className="muted">The replay starts.</p>}
        {S.story.slice(-7).reverse().map((e, n) => (
          <div key={S.story.length - n} className={n ? "g-line muted" : "g-line"}>{who(e.room, e.worker)} {ticket ? "on" : "in"} “{copy.rooms[e.room].name}” {e.say ?? PLAIN[e.kind] ?? "works"}.</div>
        ))}
      </details>
      <p className="muted small">{ticket ? "A sample: invented tickets, played by code." : copy.from === "sample" ? "A sample replay." : `A replay of real work from ${copy.from}${copy.to !== copy.from ? " to " + copy.to : ""}.`} View only: this page cannot change anything. It shows no names of files, steps or tools, and no cost.</p>
    </div>
  );
}

// The owner's replays, read from the bridges, as the Office tab's Guest page box builds them: the real one, or the
// last sim office with its No plan room (simCopy in field.ts).
function RealGuest({ sim }: { sim: boolean }) {
  const q = new URLSearchParams(location.search), days = sim ? 7 : guestDays(q.get("days")), names = q.get("names") === "1";
  const since = useMemo(() => guestSince(days), [days]);
  const plans = usePlans(), runs = useRunsSince(since), inbox = useInboxSince(since);
  const copy = useMemo(() => {
    if (!plans || !runs || !inbox) return null;
    const now = Date.now() / 1000, lo = Date.parse(since) / 1000;
    if (sim) return simCopy(plans, runs, inbox, now);
    const wp = windowPlans(plans, runs, inbox, now);
    return guestCopy(wp, lo, now, names, guestNumbers(wp, lo, now), new Date().toISOString());
  }, [plans, runs, inbox, names, since, sim]);
  if (!plans || !runs || !inbox) return <div className="card">Reading the records</div>;
  if (!copy || copy.events.length === 0) return <div className="card"><p>{sim ? "No SIM office plan ran in the last 7 days." : `No work in the last ${days === 1 ? "24 hours" : days + " days"}.`}</p></div>;
  return <div data-guest-kind={sim ? "sim" : "real"}><GuestView copy={copy} /></div>;
}

// /guest checks the sign-in (the owner, 2026-12-08, question 4ed4e8a1: "guest page check for credential, if logged in
// then go for real guest page, if not then use a stub as preview page"). Preview sessions (the owner, 2026-12-10): the
// owner's account gets the real replay and the last sim office ("Option B, live for you only"); every visitor gets the
// ticket team and the sample, both invented by code. Nothing is stored for guests, so nothing of the owner's is public.
type Show = "real" | "sim" | "ticket" | "sample";
const SHOWS: { id: Show; label: string; owner: boolean }[] = [
  { id: "real", label: "Real replay", owner: true }, { id: "sim", label: "Last sim office", owner: true },
  { id: "ticket", label: "Ticket team", owner: false }, { id: "sample", label: "Sample", owner: false }];

export function Guest() {
  const [who, setWho] = useState<"loading" | "owner" | "guest">("loading");
  const [error, setError] = useState("");
  const [pick, setPick] = useState<Show | null>(() => (SHOWS.some((x) => x.id === new URLSearchParams(location.search).get("show")) ? new URLSearchParams(location.search).get("show") as Show : null));
  useEffect(() => onAuthStateChanged(auth, async (user) => setWho(user && (await checkOwner(user)) === "owner" ? "owner" : "guest")), []);
  const sample = useMemo(() => sampleCopy(), []), ticket = useMemo(() => ticketCopy(), []);
  if (who === "loading") return <main className="card">Loading</main>;
  const tabs = SHOWS.filter((x) => who === "owner" || !x.owner);
  const show: Show = pick && tabs.some((x) => x.id === pick) ? pick : who === "owner" ? "real" : "ticket";
  const choose = (id: Show) => { setPick(id); const u = new URL(location.href); u.searchParams.set("show", id); history.replaceState(null, "", u); };
  return (
    <main className="guest-page" data-guest-kind={show}>
      <nav className="g-tabs" role="tablist">{tabs.map((x) => <button key={x.id} role="tab" aria-selected={show === x.id} className={show === x.id ? "on" : ""} onClick={() => choose(x.id)}>{x.label}</button>)}</nav>
      {(show === "sample" || show === "ticket") && <p className="g-sample">{show === "ticket" ? "Sample: invented tickets, not real work. It shows how a team of AI agents takes a ticket from start to review." : "Sample replay: invented, not real work. It shows how the office looks; the real replay shows only on the owner's signed-in device."}</p>}
      {show === "real" || show === "sim" ? <RealGuest key={show} sim={show === "sim"} /> : <GuestView key={show} copy={show === "ticket" ? ticket : sample} />}
      {who !== "owner" && <p className="muted small">
        <button onClick={() => signInWithPopup(auth, google).catch((e: { code?: string; message?: string }) => setError(e.code ?? e.message ?? "unknown error"))}>Owner: sign in for the real replay</button>
        {error && <span className="bad"> Sign-in failed: {error}</span>}
      </p>}
    </main>
  );
}
