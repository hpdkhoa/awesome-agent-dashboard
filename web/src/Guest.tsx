// The guest page, /guest (the owner, 2026-12-08: "another sub url which no need to login ... So guest is a view only
// with the replay"; "when a senior high level (old guys) come to see, they not technically strong enough to do the
// coding or the work but I need to make impress with them"). No sign-in, no bridge, no button that acts: it plays the
// one copy the owner published (guestStore.ts), in plain words, on the same field as the Office tab.
import { useEffect, useMemo, useState } from "react";
import { FieldCanvas, type CRoom } from "./FieldCanvas";
import { PLAIN, guestAt, type GuestCopy } from "./field";
import { readGuest } from "./guestStore";

const STEPS: [string, string][] = [["1 · The leads hand out", "each room has a lead that gives tasks to its workers"], ["2 · Workers build", "several workers build at the same time"],
  ["3 · Another checks", "a second worker checks the first one's work"], ["4 · The owner approves", "nothing counts until a person says yes"]];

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
  const rooms: CRoom[] = S.rooms.map((r, i) => ({ key: "g" + i, name: r.name, lead: false,
    workers: r.workers.map((w) => ({ key: i + ":" + w.n, top: "Worker " + (w.n + 1), line: PLAIN[w.kind] ?? "works", needs: w.kind === "ask", kind: w.kind })) })).filter((r) => r.workers.length > 0);
  const last = S.story[S.story.length - 1];
  const hot = !last ? 0 : last.kind === "approved" || last.kind === "back" || last.kind === "answered" ? 3 : last.kind === "check" ? 2 : last.kind === "in" ? 0 : 1;
  const done = S.story.filter((e) => e.kind === "approved").length, atEnd = pp >= copy.length;
  return (
    <div className="guest" data-guest data-pp={pp.toFixed(1)} data-workers={workers}>
      <h1>{workers === 0 ? "The floor is quiet at this moment of the replay." : `${workers} AI worker${workers === 1 ? "" : "s"} build${workers === 1 ? "s" : ""} ${open.length} project${open.length === 1 ? "" : "s"}, each project in its own room.`} A person approves every result.</h1>
      <div className="g-tiles">
        <div className="g-tile"><b>{workers}</b><span>AI workers at their desks at this moment</span></div>
        <div className="g-tile"><b>{copy.numbers.results}</b><span>pieces of work handed in during this replay, on {copy.numbers.plans} project{copy.numbers.plans === 1 ? "" : "s"}</span></div>
        <div className="g-tile"><b>{done}</b><span>approved by the owner so far in the replay, of {copy.numbers.approved} in all</span></div>
        <div className="g-tile wait"><b>{S.waiting}</b><span>waiting for the owner at this moment</span></div>
      </div>
      <div className="g-pipe">{STEPS.map((s, i) => <div key={i} className={i === hot ? "hot" : ""}><b>{s[0]}</b><span>{s[1]}</span></div>)}</div>
      <FieldCanvas rooms={rooms} review={S.waiting} leadName="Head of the floor" tag={`Replay · ${copy.from}${copy.to !== copy.from ? " to " + copy.to : ""}`} />
      <div className="of-bar">
        <button className="primary" onClick={() => { if (atEnd) setPp(0); setPlaying(atEnd ? true : !playing); }}>{atEnd ? "Play again" : playing ? "Pause" : "Play"}</button>
        <select value={speed} onChange={(e) => setSpeed(+e.target.value)} aria-label="Speed"><option value={1}>1x</option><option value={2}>2x</option><option value={4}>4x</option></select>
        <input type="range" min={0} max={1000} value={copy.length ? Math.round((pp / copy.length) * 1000) : 0} onChange={(e) => { setPlaying(false); setPp((copy.length * +e.target.value) / 1000); }} aria-label="Time" />
      </div>
      <details className="g-fold" open>
        <summary>What is happening, in plain words <span>{Math.min(7, S.story.length)} latest of {copy.events.length}</span></summary>
        {S.story.length === 0 && <p className="muted">The replay starts.</p>}
        {S.story.slice(-7).reverse().map((e, n) => (
          <div key={S.story.length - n} className={n ? "g-line muted" : "g-line"}>Worker {e.worker + 1} in “{copy.rooms[e.room].name}” {PLAIN[e.kind] ?? "works"}.</div>
        ))}
      </details>
      <p className="muted small">A replay of real work from {copy.from}{copy.to !== copy.from ? " to " + copy.to : ""}, published {copy.publishedAt.slice(0, 10)}. View only: this page cannot change anything. It shows no names of files, steps or tools, and no cost.</p>
    </div>
  );
}

export function Guest() {
  const [state, setState] = useState<{ copy: GuestCopy | null; loaded: boolean }>({ copy: null, loaded: false });
  useEffect(() => { readGuest().then((copy) => setState({ copy, loaded: true }), () => setState({ copy: null, loaded: true })); }, []);
  if (!state.loaded) return <main className="card">Loading</main>;
  if (!state.copy) return <main className="card"><h1>Agent office</h1><p>Nothing is published for guests at the moment.</p></main>;
  return <main className="guest-page"><GuestView copy={state.copy} /></main>;
}
