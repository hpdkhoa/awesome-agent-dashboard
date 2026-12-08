// The Office tab (the owner, 2026-12-07, review 9474945f: "start do this and add it to another tab on mu dashboard"):
// preview v4 of the pixel art office, on the plan's own records as the page reads them. The room is drawn by code on a
// canvas (small filled rectangles, no art file); the text sits over it as plain HTML so it stays sharp. The model is
// office.ts.
// Answer and Approve (the owner, 2026-12-08: "Answer and Approve buttons, and XP ... I'll need this next"): on Now, each
// line of Your turn carries its buttons. They write what the Inbox tab writes (saveDraft for a question, so a batch
// still goes together; answerItem "Approve" for a result, which the bridge reads as verdict done). A replay is the
// past: it has no button. Nothing here starts a run.
import { useEffect, useMemo, useRef, useState } from "react";
import { answerItem, batchOf, isRead, saveDraft, usePlanInbox, usePlanRuns, usePlanSteps, usePlanVersions, type InboxItem, type Plan } from "./data";
import { ApproveLists, generatedApproval } from "./Inbox";
import { Md } from "./Markdown";
import { WALK, XP_BUILD, XP_CHECK, XP_FIRST, XP_LEVEL, buildPlan, dur, level, scenesOf, stateAt, timeAt, timeline, word, type Agent, type OAsk, type OfficePlan, type OfficeState, type Scene, type Timeline } from "./office";
import { getSettings } from "./prefs";
import { Section } from "./Section";

const CELLW = 76, CELLH = 62, WALL = 50, PAD = 8;
const SHIRTS = ["#4c9be8", "#2fbf9b", "#e0a33a", "#d4708f", "#8f84e8", "#e8744c", "#6cc24a", "#c9c9d6"];
const HAIRS = ["#2b1d14", "#5a3a1e", "#111118", "#8a5a2a", "#c9a15a", "#40304e"];
const COL: Record<string, string> = { todo: "#4c9be8", next: "#4c9be8", now: "#4c9be8", checking: "#8f84e8", failed: "#e0605a", done: "#2fbf9b", review: "#e0a33a", work: "#4c9be8", check: "#8f84e8" };
const NOW = -1; // the scene list's last entry: the plan as it is now

const z = (n: number) => (n < 10 ? "0" : "") + n;
const fmt = (t: number) => {
  const d = new Date(t * 1000);
  return `${d.getFullYear()}-${z(d.getMonth() + 1)}-${z(d.getDate())} ${z(d.getHours())}:${z(d.getMinutes())}`;
};
const hash = (s: string) => { let h = 0; for (let i = 0; i < s.length; i++) h = (h * 31 + s.charCodeAt(i)) >>> 0; return h; };

/** The tab's main view for one plan: reads that plan's versions, steps, runs and inbox items, only while it is open. */
export function OfficeView({ plan, onOpenItem, replay }: { plan: Plan; onOpenItem?: (id: string) => void; replay?: boolean }) {
  const versions = usePlanVersions(plan.id), steps = usePlanSteps(plan.id), runs = usePlanRuns(plan.id), inbox = usePlanInbox(plan.id);
  const ready = !!versions && !!steps && isRead(runs) && isRead(inbox);
  const p = useMemo(() => (ready ? buildPlan(plan, versions!, steps!, runs, inbox, Date.now() / 1000) : null), [ready, plan, versions, steps, runs, inbox]);
  if (!p) return <p className="muted">Loading</p>;
  return <OfficeRoom p={p} turn={{ items: inbox, plan, onOpen: onOpenItem, acts: ACTS }} replay={replay} />;
}

// What the buttons of Your turn do, and what they need. The tab passes the real writes; a check passes its own.
export type TurnActs = { answer: (q: InboxItem, batch: InboxItem[], choice: string) => Promise<unknown>; approve: (r: InboxItem) => Promise<unknown> };
export type Turn = { items: InboxItem[]; plan?: Plan; onOpen?: (id: string) => void; onDetails?: (id: string) => void; acts: TurnActs };
export const ACTS: TurnActs = { answer: (q, batch, choice) => saveDraft(q, batch, choice, ""), approve: (r) => answerItem(r.id, "Approve", "") };

/** One line of Your turn on Now, with its buttons. A pick is sent only by its own Send press; Approve takes two presses. */
export function TurnRow({ x, T, turn }: { x: OAsk; T: number; turn: Turn }) {
  const item = turn.items.find((i) => i.id === x.id);
  const [pick, setPick] = useState("");
  const [armed, setArmed] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const head = x.kind === "result" ? <><span className="of-dot review" />Review{x.step ? " of " + x.step : ""}: {x.title} · waits {dur(T - x.a)}</>
    : <><span className="of-dot needs" />Question{x.step ? " on " + x.step : ""}: {x.title} · waits {dur(T - x.a)}</>;
  if (!item || item.status !== "open") return <div className="of-row" data-turn={x.id}>{head}{item && item.status !== "open" && <span className="muted small"> · answered, on its way to the session</span>}</div>;
  const run = async (f: () => Promise<unknown>) => {
    setBusy(true); setError("");
    try { await f(); } catch (e) { setError(String((e as { code?: string }).code ?? e)); }
    setBusy(false);
  };
  // Details (the owner, 2026-12-08: "make a \"Details\" button which clicked will show a popup with full details of the inbox
  // like in the inbox screen"): the popup holds the Inbox screen's own card of this item.
  const open = <>
    {turn.onDetails && <button disabled={busy} data-act="details" onClick={() => turn.onDetails!(item.id)}>Details</button>}
    {turn.onOpen && <button disabled={busy} onClick={() => turn.onOpen!(item.id)}>Open in Inbox</button>}
  </>;
  if (x.kind === "result") {
    const inInbox = !!generatedApproval(item, turn.plan); // that approval also keeps the generated files: the Inbox card does it
    return (
      <div className="of-row" data-turn={x.id}>
        {head}
        <div className="of-acts">
          {!inInbox && <button className="primary" disabled={busy} data-act="approve" onClick={() => (armed ? run(() => turn.acts.approve(item)) : setArmed(true))}>{armed ? "Press again to approve" : "Approve"}</button>}
          {armed && <button disabled={busy} onClick={() => setArmed(false)}>Not yet</button>}
          {open}
        </div>
        {inInbox && <p className="muted small">This result holds generated files: approve it in the Inbox, where the files to keep are listed.</p>}
        {error && <p className="bad small">{error}</p>}
      </div>
    );
  }
  const batch = batchOf(item, turn.items), saved = item.draft?.choice ?? "";
  const left = batch.filter((q) => q.status === "open" && !q.draft && q.id !== item.id).length;
  const plain = item.options.length > 0 && !item.multi; // several picks or a written answer: in the Inbox
  return (
    <div className="of-row" data-turn={x.id}>
      {head}
      <details className="of-more">
        <summary>Details ({item.options.length} option{item.options.length === 1 ? "" : "s"})</summary>
        {item.text && item.text !== item.title && <Md text={item.text} cwd={item.cwd} />}
        <ApproveLists q={item} />
        {item.options.map((o, n) => (
          <div key={n} className="small"><b>({String.fromCharCode(97 + n)}) {o.label}</b>{o.detail ? " · " + o.detail : ""}{o.differs ? " · ≠ " + o.differs : ""}{o.example ? " · drawing in the Inbox" : ""}</div>
        ))}
      </details>
      <div className="of-acts">
        {plain && item.options.map((o, n) => (
          <button key={n} className={(pick || saved) === o.label ? "of-opt on" : "of-opt"} disabled={busy} data-act="pick" onClick={() => setPick(pick === o.label ? "" : o.label)}>
            ({String.fromCharCode(97 + n)}) {o.label}{item.recommended === n && <span className="tag">Recommended</span>}
          </button>
        ))}
        {plain && pick && <button className="primary" disabled={busy} data-act="send" onClick={() => run(() => turn.acts.answer(item, batch, pick)).then(() => setPick(""))}>{left ? "Save answer" : "Send answer"}: {pick}</button>}
        {open}
      </div>
      {!plain && <p className="muted small">{item.multi ? "This question takes several picks" : "This question takes a written answer"}: answer it in the Inbox.</p>}
      {saved && <p className="muted small">Saved: {saved}.{left ? ` ${left} more question${left > 1 ? "s" : ""} of this batch wait${left > 1 ? "" : "s"} for an answer; all go together.` : ""}</p>}
      {plain && pick && left > 0 && <p className="muted small">This question is 1 of {batch.length} asked together: the answers go when every one has an answer ({left} left after this).</p>}
      {error && <p className="bad small">{error}</p>}
    </div>
  );
}

type Anim = { s: string; slot: number; t: number; dir: number; shirt: string; hair: string; d: Agent; gone?: boolean; wantPaper?: string };
type Paper = { a: { x: number; y: number }; b: { x: number; y: number }; t: number; c: string; done?: () => void };
type View = { T: number; S: OfficeState; pp: number; playing: boolean; walkers: number };
// what the frame loop reads; the component keeps it current
type Live = { p: OfficePlan; sc: Scene | null; tl: Timeline | null; speed: number; playing: boolean; pp: number; selected: string | null; snap: boolean };

export function OfficeRoom({ p, turn, replay }: { p: OfficePlan; turn?: Turn; replay?: boolean }) {
  const scenes = useMemo(() => scenesOf(p), [p]);
  // the scene picked, by its start time: the list is rebuilt when a record changes, the pick stays
  const [pick, setPick] = useState<number | null>(null);
  // Now first (the owner's pick, 2026-12-08, question "Office tab: what does it open on?": "Now first"): the tab opens on
  // the plan as it is, with the buttons; a replay is picked from the list
  // (inside the tab's Replays, OfficeTab.tsx, the first scene comes up: Now is the field there)
  const at = pick ?? (replay ? scenes[0]?.a ?? NOW : NOW);
  const sc = at === NOW ? null : scenes.find((s) => s.a === at) ?? null;
  const tl = useMemo(() => (sc ? timeline(p, sc) : null), [p, sc?.a, sc?.b]);
  const [speed, setSpeed] = useState(1);
  const [view, setView] = useState<View>(() => ({ T: Date.now() / 1000, S: stateAt(p, Date.now() / 1000), pp: 0, playing: false, walkers: 0 }));
  const [selected, setSelected] = useState<string | null>(null);

  const roomRef = useRef<HTMLDivElement>(null), cvRef = useRef<HTMLCanvasElement>(null), labsRef = useRef<HTMLDivElement>(null);
  const capQ = useRef<HTMLDivElement>(null), capR = useRef<HTMLDivElement>(null);
  const live = useRef<Live>({ p, sc, tl, speed, playing: false, pp: 0, selected: null, snap: true });
  const hit = useRef<(x: number, y: number) => string | null>(() => null);
  live.current.p = p; live.current.tl = tl; live.current.sc = sc; live.current.speed = speed; live.current.selected = selected;

  // a new scene starts from its first second and plays (preview v4); Settings "Reduce motion" keeps it still
  const sceneKey = sc ? sc.a : NOW;
  useEffect(() => {
    const L = live.current;
    L.pp = 0; L.snap = true; L.playing = !!sc && !getSettings().reduceMotion;
    setSelected(null);
  }, [sceneKey]);

  useEffect(() => {
    const cv = cvRef.current!, room = roomRef.current!, labs = labsRef.current!, g = cv.getContext("2d")!;
    const L = live.current;
    let cols = 4, W = 320, H = 140, board = { x: 40, w: 100 }, shelf = { x: 254, w: 56 };
    const anim: Record<string, Anim> = {}, labels: Record<string, HTMLDivElement> = {};
    let papers: Paper[] = [], S = stateAt(L.p, Date.now() / 1000), T = Date.now() / 1000, sig = "", uiAcc = 1, last = 0, raf = 0;

    const seated = (an: Anim) => an.t >= 3 && an.dir === 0;
    const freeSlot = () => { const u = new Set(Object.values(anim).map((a) => a.slot)); let i = 0; while (u.has(i)) i++; return i; };
    const drop = (k: string) => { labels[k]?.remove(); delete labels[k]; delete anim[k]; };
    const deskPos = (slot: number) => { const left = PAD + (slot % cols) * CELLW; return { left, cx: left + CELLW / 2 + 6, y: WALL + 18 + Math.floor(slot / cols) * CELLH }; };
    const waypoints = (slot: number) => { const d = deskPos(slot), y = d.y + 12; return [{ x: 22, y: WALL - 10 }, { x: d.left + 7, y: WALL - 6 }, { x: d.left + 7, y }, { x: d.cx, y }]; };
    const posOf = (an: Anim) => { const wp = waypoints(an.slot), i = Math.min(2, Math.floor(an.t)), f = an.t - i; return { x: wp[i].x + (wp[i + 1].x - wp[i].x) * f, y: wp[i].y + (wp[i + 1].y - wp[i].y) * f }; };
    const boardPt = () => ({ x: board.x + board.w / 2, y: 26 }), shelfPt = () => ({ x: shelf.x + shelf.w / 2, y: 28 });
    const place = (el: HTMLElement, x: number, y: number) => { el.style.left = (x / W) * 100 + "%"; el.style.top = (y / H) * 100 + "%"; };
    function layout() {
      cols = room.clientWidth > 0 && room.clientWidth < 520 ? 2 : 4; W = PAD * 2 + cols * CELLW;
      board = cols > 2 ? { x: 40, w: 100 } : { x: 38, w: 62 }; shelf = cols > 2 ? { x: W - 66, w: 56 } : { x: 104, w: 56 };
      const maxSlot = Math.max(-1, ...Object.values(anim).map((a) => a.slot));
      // the room has as many desk rows as the highest desk in use needs, at least one (the owner's rule)
      H = WALL + 18 + Math.max(1, Math.ceil((maxSlot + 1) / cols)) * CELLH;
      if (cv.width !== W || cv.height !== H) { cv.width = W; cv.height = H; }
      if (capQ.current) place(capQ.current, board.x + board.w / 2, 11.5);
      if (capR.current) place(capR.current, shelf.x + shelf.w / 2, 11.5);
    }
    // avatars follow the state: an active session walks in and takes the lowest free desk, a session no longer active walks out
    function sync(snap: boolean) {
      const here = new Set<string>();
      for (const a of S.agents) {
        here.add(a.s);
        let an = anim[a.s];
        if (!an) {
          an = anim[a.s] = { s: a.s, slot: freeSlot(), t: snap ? 3 : 0, dir: snap ? 0 : 1, shirt: SHIRTS[hash(a.s) % SHIRTS.length], hair: HAIRS[(hash(a.s) >> 4) % HAIRS.length], d: a };
          if (!snap && a.step) an.wantPaper = a.role;
        } else if (an.dir < 0) an.dir = 1;
        if (snap) { an.t = 3; an.dir = 0; }
        an.d = a; an.gone = false;
      }
      for (const k of Object.keys(anim)) if (!here.has(k)) { if (snap) drop(k); else if (anim[k].dir >= 0) { anim[k].dir = -1; anim[k].gone = true; } }
      layout();
    }

    const R = (x: number, y: number, w: number, h: number, c: string) => { g.fillStyle = c; g.fillRect(Math.round(x), Math.round(y), w, h); };
    function drawRoom() {
      const P = L.p, onDesk = new Set(S.agents.map((a) => a.step).filter(Boolean));
      for (let y = WALL; y < H; y += 16) for (let x = 0; x < W; x += 16) R(x, y, 16, 16, ((x + y - WALL) / 16) % 2 ? "#3b3348" : "#423a52");
      R(0, 0, W, WALL, "#2a2438"); R(0, WALL - 3, W, 3, "#1b1726");
      R(12, 16, 20, WALL - 16, "#3a2616"); R(14, 18, 16, WALL - 18, "#7a4f2c"); R(26, 33, 2, 2, "#e0c060");
      // the board: every step of the plan, coloured by its state; a step on a desk is an outline
      R(board.x, 5, board.w, 39, "#5a4630"); R(board.x + 2, 7, board.w - 4, 9, "#2f6f8f"); R(board.x + 2, 17, board.w - 4, 25, "#b89468");
      const n = Math.floor((board.w - 6) / 8);
      for (let i = 0; i < P.steps.length && i < n * 3; i++) {
        const s = P.steps[i], px = board.x + 4 + (i % n) * 8, py = 18 + Math.floor(i / n) * 8, st = S.st[s.id];
        if (onDesk.has(s.id) && st !== "done") { R(px, py, 6, 7, "#8a6f4c"); R(px + 1, py + 1, 4, 5, "#b89468"); }
        else { R(px, py, 6, 7, COL[st || "todo"] ?? COL.todo); if (st === "done") { R(px + 1, py + 3, 1, 2, "#06130f"); R(px + 2, py + 4, 1, 1, "#06130f"); R(px + 3, py + 2, 1, 3, "#06130f"); } }
      }
      // the review shelf: results that wait for the owner
      R(shelf.x, 5, shelf.w, 37, "#3a2c44"); R(shelf.x + 2, 7, shelf.w - 4, 9, "#8f5a1a"); R(shelf.x, 38, shelf.w, 4, "#7a4f2c");
      for (let i = 0; i < S.review.length && i < 6; i++) { R(shelf.x + 5 + i * 8, 27, 6, 11, COL.review); R(shelf.x + 6 + i * 8, 29, 4, 1, "#7a5510"); }
      if (cols > 2) {
        R(162, 12, 30, 20, "#1b1726"); R(164, 14, 26, 16, "#6fb7e8"); R(176, 14, 2, 16, "#1b1726"); R(164, 21, 26, 2, "#1b1726");
        R(212, 14, 12, 12, "#1b1726"); R(213, 15, 10, 10, "#f0f0f0"); R(218, 17, 1, 4, "#222"); R(218, 20, 3, 1, "#c33");
      }
    }
    function drawWalker(x: number, y: number, hair: string, shirt: string, step: number, cap: boolean) {
      R(x, y, 8, 3, hair); R(x, y + 3, 8, 4, "#e9b98f"); R(x, y + 3, 1, 2, hair);
      if (cap) { R(x - 1, y - 1, 10, 3, "#d43c3c"); R(x + 4, y + 2, 6, 1, "#a82a2a"); }
      R(x + 2, y + 4, 1, 1, "#1a1a1a"); R(x + 5, y + 4, 1, 1, "#1a1a1a"); R(x - 1, y + 7, 10, 5, shirt);
      R(x + (step ? 0 : 1), y + 12, 3, 2, "#20202a"); R(x + (step ? 5 : 4), y + 12, 3, 2, "#20202a");
    }
    function drawDesk(slot: number, an: Anim | undefined, now: number) {
      const d = deskPos(slot), x = d.cx - 20, y = d.y, a = an && seated(an) && !an.gone ? an.d : null;
      R(x, y, 40, 9, "#9a6a44"); R(x, y + 9, 40, 7, "#6b4429"); R(x + 2, y + 16, 3, 6, "#4a2f1c"); R(x + 35, y + 16, 3, 6, "#4a2f1c");
      R(x + 13, y - 10, 14, 10, "#15151c"); R(x + 18, y, 4, 2, "#15151c");
      if (a && a.st === "needs") { R(x + 14, y - 9, 12, 8, "#e0a33a"); R(x + 19, y - 8, 2, 4, "#1a1a1a"); R(x + 19, y - 3, 2, 1, "#1a1a1a"); }
      else if (a) { R(x + 14, y - 9, 12, 8, "#0d2a24"); for (let i = 0; i < 3; i++) R(x + 15, y - 8 + ((i * 3 + Math.floor(now / 180)) % 8), 4 + ((i * 5 + slot) % 6), 1, "#2fbf9b"); }
      else R(x + 14, y - 9, 12, 8, "#22222c");
      R(x + 31, y + 2, 5, 4, "#e8e8ee");
      if (a && a.step && !an!.wantPaper) R(x + 3, y + 1, 6, 7, COL[a.role]);
    }
    function drawAgent(an: Anim, p: { x: number; y: number }, now: number) {
      const x = Math.round(p.x) - 4, y = Math.round(p.y), a = an.d;
      if (seated(an)) {
        const bob = a.st === "working" && Math.floor(now / 420 + an.slot) % 2 ? 1 : 0;
        R(x - 1, y + 7, 10, 8, "#2a2a36"); R(x, y + bob, 8, 6, an.hair); R(x + 2, y + 6 + bob, 4, 1, "#e9b98f");
        R(x - 1, y + 7 + bob, 10, 5 - bob, an.shirt); R(x, y + 12, 8, 3, "#2a2a36");
        if (a.st === "needs") { const by = y - 5 + (Math.floor(now / 300) % 2);
          R(x + 11, by, 9, 10, "#e0a33a"); R(x + 10, by + 7, 2, 2, "#e0a33a"); R(x + 15, by + 2, 2, 4, "#1a1a1a"); R(x + 15, by + 7, 2, 1, "#1a1a1a"); }
      } else drawWalker(x, y, an.hair, an.shirt, Math.floor(now / 140) % 2, false);
      if (L.selected === an.s) R(x - 2, y + 16, 12, 1, "#f8f8f8");
    }
    function label(id: string, cls: string, name: string, text: string, x: number, y: number, hidden: boolean) {
      let el = labels[id];
      if (!el) {
        el = labels[id] = document.createElement("div");
        el.append(document.createElement("b"), document.createElement("span"));
        if (id !== "lead") el.onclick = () => setSelected(id);
        labs.appendChild(el);
      }
      el.className = "of-lab " + cls; el.hidden = hidden;
      if (el.firstChild!.textContent !== name) el.firstChild!.textContent = name;
      if (el.lastChild!.textContent !== text) el.lastChild!.textContent = text;
      el.style.width = ((CELLW - 4) / W) * 100 + "%"; place(el, x, y);
    }
    function draw(now: number) {
      type Item = { key: number; an?: Anim; p?: { x: number; y: number }; slot?: number; lead?: boolean };
      const items: Item[] = [], used: Record<number, Anim> = {}, lp = boardPt();
      let maxSlot = -1;
      drawRoom();
      for (const k of Object.keys(anim)) {
        const an = anim[k], a = an.d, p = posOf(an);
        used[an.slot] = an; maxSlot = Math.max(maxSlot, an.slot); items.push({ key: p.y + 15, an, p });
        label(k, a.st + (L.selected === k ? " sel" : ""), (a.step || "plan") + (a.role === "check" ? " · check" : "") + (a.asks > 1 ? ` · ${a.asks} asks` : ""), a.text, p.x, p.y + 17, !seated(an));
      }
      for (let s = 0; s <= maxSlot; s++) items.push({ key: deskPos(s).y + 10, slot: s });
      items.push({ key: WALL + 3, lead: true });
      items.sort((m, n) => m.key - n.key);
      for (const it of items) {
        // the Lead stands for the bridge, which starts the runs
        if (it.lead) drawWalker(lp.x - 4, WALL - 11, "#2b1d14", "#f0f0f0", L.playing ? Math.floor(now / 300) % 2 : 0, true);
        else if (it.an) drawAgent(it.an, it.p!, now);
        else drawDesk(it.slot!, used[it.slot!], now);
      }
      label("lead", "lead", "Lead", "", lp.x + 16, WALL - 12, false);
      for (const p of papers) { const f = p.t, x = p.a.x + (p.b.x - p.a.x) * f, y = p.a.y + (p.b.y - p.a.y) * f - Math.sin(f * Math.PI) * 10; R(x - 1, y - 1, 8, 10, "#1a1a1a"); R(x, y, 6, 8, p.c); }
    }

    // one step of the room: dt seconds of play, now = the animation clock in ms
    function step(dt: number, now: number) {
      const tl = L.tl, before = S;
      if (L.snap) { for (const k of Object.keys(anim)) drop(k); papers = []; }
      if (tl) {
        if (L.playing) { L.pp += dt * L.speed; if (L.pp >= tl.length) { L.pp = tl.length; L.playing = false; } }
        L.pp = Math.max(0, Math.min(tl.length, L.pp));
        T = timeAt(tl, L.pp);
      } else T = Date.now() / 1000; // Now: the plan as it is, moving as the records change
      S = stateAt(L.p, T);
      sync(L.snap);
      if (!L.snap && S.review.length > before.review.length) { // a result was posted: its paper flies to the shelf
        const x = S.review[S.review.length - 1], an = anim[x.s];
        papers.push({ a: an && seated(an) ? { x: deskPos(an.slot).cx - 14, y: deskPos(an.slot).y + 3 } : boardPt(), b: shelfPt(), t: 0, c: COL.review });
      }
      L.snap = false;
      let moved = false;
      for (const k of Object.keys(anim)) {
        const an = anim[k];
        if (an.dir) {
          const wp = waypoints(an.slot), i = Math.min(2, Math.floor(an.dir > 0 ? an.t : Math.max(0, an.t - 1e-6)));
          const len = Math.max(1, Math.abs(wp[i + 1].x - wp[i].x) + Math.abs(wp[i + 1].y - wp[i].y));
          let tot = 0;
          for (let j = 0; j < 3; j++) tot += Math.abs(wp[j + 1].x - wp[j].x) + Math.abs(wp[j + 1].y - wp[j].y);
          an.t += (an.dir * (tot / (WALK / Math.max(1, L.speed))) * dt) / len; // the whole walk takes WALK seconds
          if (an.t >= 3) { an.t = 3; an.dir = 0; }
          if (an.t <= 0) { drop(k); moved = true; continue; }
        }
        if (seated(an) && an.wantPaper) { // the Lead hands the step over
          const d = deskPos(an.slot), role = an.wantPaper;
          an.wantPaper = undefined;
          papers.push({ a: boardPt(), b: { x: d.cx - 14, y: d.y + 3 }, t: 0, c: COL[role] });
        }
      }
      if (moved) layout();
      papers = papers.filter((p) => (p.t += dt) < 1);
      draw(now);
      const walkers = Object.values(anim).filter((a) => !seated(a)).length;
      const ns = [L.playing, Math.round(L.pp * 4), Math.round(T / 30), walkers, S.agents.map((a) => a.s + a.st + a.step + a.text).join(), S.done, S.review.length, S.asks.length, S.teamXp, Object.values(S.st).join("")].join("|");
      uiAcc += dt;
      if (ns !== sig && (uiAcc > 0.2 || !L.playing)) { sig = ns; uiAcc = 0; setView({ T, S, pp: L.pp, playing: L.playing, walkers }); }
    }
    const frame = (now: number) => { const dt = Math.max(0, Math.min(0.05, (now - last) / 1000)); last = now; step(dt, now); raf = requestAnimationFrame(frame); };
    hit.current = (mx, my) => {
      const r = cv.getBoundingClientRect(), x = ((mx - r.left) / r.width) * W, y = ((my - r.top) / r.height) * H;
      let best: string | null = null, bd = 30;
      for (const k of Object.keys(anim)) { const p = posOf(anim[k]), d = Math.abs(p.x - x) + Math.abs(p.y + 4 - y); if (d < bd) { bd = d; best = k; } }
      return best;
    };
    // a hook for checks without a moving screen (a headless browser draws no frames): step the room by code
    (room as HTMLDivElement & { officeStep?: (seconds: number) => void }).officeStep = (seconds) => { for (let t = 0; t < seconds; t += 1 / 60) step(1 / 60, (last += 1000 / 60)); };
    const onResize = () => layout();
    window.addEventListener("resize", onResize);
    raf = requestAnimationFrame(frame);
    return () => { cancelAnimationFrame(raf); window.removeEventListener("resize", onResize); for (const k of Object.keys(labels)) labels[k].remove(); };
  }, []);

  const L = live.current, { T, S } = view, total = p.steps.length, turnN = S.asks.length + S.review.length;
  const end = tl ? tl.length : 0, atEnd = !!tl && view.pp >= end;
  const jump = (pp: number) => { L.playing = false; L.pp = pp; L.snap = true; };
  const seen = tl ? tl.ev.filter((e) => e.t <= T) : [];
  const sel = selected ? S.agents.find((a) => a.s === selected) : undefined;
  const isNow = !sc; // Now: the buttons act on what waits today
  const xpRows = Object.entries(S.xp).sort((a, b) => b[1].xp - a[1].xp || a[0].localeCompare(b[0]));
  const bySession = useMemo(() => {
    const by: Record<string, { n: number; sec: number; cost: number; steps: Set<string> }> = {};
    for (const c of p.cmds) {
      if (c.a > T) continue;
      const o = (by[c.s] ??= { n: 0, sec: 0, cost: 0, steps: new Set() });
      o.n++; o.sec += (c.b === null ? T : Math.min(c.b, T)) - c.a;
      if (c.b !== null && c.b <= T) o.cost += c.cost;
      if (c.step) o.steps.add(c.step);
    }
    return Object.entries(by).sort((a, b) => b[1].sec - a[1].sec);
  }, [p, T]);

  return (
    <div className="office" data-office data-scenes={scenes.length} data-active={S.agents.length} data-walkers={view.walkers} data-at={fmt(T)} data-end={String(atEnd)}>
      <Section id="office.room" title="Office" extra={`${S.agents.length} active`} main>
        <select value={at} onChange={(e) => setPick(+e.target.value)} aria-label="Scene">
          <option value={NOW}>Now: the plan as it is</option>
          {scenes.map((c) => (
            <option key={c.a} value={c.a}>
              {(c.most >= 2 ? `Parallel, ${c.most} at once` : `Long run, ${dur(c.longest)}`)} · {fmt(c.a)} · spans {dur(c.b - c.a)}, {c.runs} runs
            </option>
          ))}
        </select>
        {scenes.length === 0 && <p className="muted small">This plan has no parallel work and no run of 20 minutes or more yet, so there is no scene to replay.</p>}
        <div className="of-hud">
          <div className="of-chip plan">
            <b>Plan {p.id.slice(0, 8)}</b>{p.title} · phase {p.phase || "none"} · {S.done} of {total} steps done
            <span className="of-pbar"><i style={{ width: `${total ? (S.done / total) * 100 : 0}%` }} /></span>
          </div>
          <div className="of-chip"><b>At once</b>{S.agents.length}{sc ? ` (most in this scene ${sc.most})` : ""}</div>
          <div className="of-chip"><b>Not done</b>{total - S.done}</div>
          <div className="of-chip"><b>Working</b>{S.agents.filter((a) => a.st === "working").length}</div>
          <div className={turnN ? "of-chip hot" : "of-chip"}><b>Your turn</b>{turnN}</div>
          <div className="of-chip"><b>First pass</b>{S.done ? `${S.firstPass} of ${S.done}` : "none yet"}</div>
          <div className="of-chip"><b>Run time</b>{dur(S.minutes * 60)}</div>
          <div className="of-chip"><b>Cost</b>${S.cost.toFixed(2)}</div>
          <div className="of-chip" data-team-xp={S.teamXp}><b>Team XP</b>{S.teamXp}</div>
        </div>
        <div className="of-room" ref={roomRef}>
          <canvas ref={cvRef} width={320} height={140} onClick={(e) => setSelected(hit.current(e.clientX, e.clientY))} />
          <div className="of-labs" ref={labsRef} />
          <div className="of-cap" ref={capQ}>STEPS {S.done}/{total}</div>
          <div className="of-cap" ref={capR}>REVIEW {S.review.length}</div>
          <div className="of-tag">{sc ? "Replay of a real scene" : "Now"}</div>
          {S.agents.length === 0 && view.walkers === 0 && <div className="of-empty">Nobody works on this plan at this time</div>}
        </div>
        {tl && (
          <div className="of-bar">
            <button className="primary" onClick={() => { if (L.playing) L.playing = false; else { if (L.pp >= end) { L.pp = 0; L.snap = true; } L.playing = true; } }}>
              {view.playing ? "Pause" : atEnd ? "Play again" : "Play"}
            </button>
            <button onClick={() => jump(end)}>End of scene</button>
            <select value={speed} onChange={(e) => setSpeed(+e.target.value)} aria-label="Speed">
              <option value={0.5}>0.5x</option><option value={1}>1x</option><option value={2}>2x</option>
            </select>
            <input type="range" min={0} max={1000} value={end ? Math.round((view.pp / end) * 1000) : 0} onChange={(e) => jump((end * +e.target.value) / 1000)} aria-label="Time" />
          </div>
        )}
        <div className="of-when">{fmt(T)}</div>
        <ul className="of-legend">
          <li><span className="of-dot todo" />blue = step to do</li>
          <li><span className="of-dot checking" />purple = step in check</li>
          <li><span className="of-dot failed" />red = step failed</li>
          <li><span className="of-dot done" />green = step done</li>
          <li><span className="of-dot review" />amber paper = result waits for your review</li>
          <li><span className="of-dot needs" />"!" = a question waits for you</li>
        </ul>
        <div className="of-pick">
          {sel ? (
            <>
              <span className={"of-dot " + sel.st} />
              <b>Session {sel.s} · {sel.step ? "step " + sel.step : "plan talk"} · {sel.st === "needs" ? "asks you" : sel.role === "check" ? "checks" : "works"} · for {dur(T - sel.since)} · level {level(S.xp[sel.s]?.xp ?? 0)} · {S.xp[sel.s]?.xp ?? 0} XP</b>
              <br />{sel.text}
            </>
          ) : "Tap an avatar to see its work."}
        </div>
      </Section>

      {tl && (
        <Section id="office.events" title="What happened in this scene" extra={`${seen.length} of ${tl.ev.length}`}>
          {seen.length === 0 && <p className="muted">The scene starts.</p>}
          {[...seen].reverse().map((e, n) => (
            <div key={seen.length - n} className={n ? "of-row muted" : "of-row"}><span className={"of-dot " + e.cls} />{fmt(e.t).slice(11)} · {e.text}</div>
          ))}
        </Section>
      )}

      <Section id="office.turn" title="Your turn at this time" extra={String(turnN)}>
        {isNow && turn
          ? [...S.asks, ...S.review].map((x) => <TurnRow key={x.id} x={x} T={T} turn={turn} />)
          : <>
              {S.asks.map((x) => <div key={x.id} className="of-row"><span className="of-dot needs" />Question{x.step ? " on " + x.step : ""}: {x.title} · waits {dur(T - x.a)}</div>)}
              {S.review.map((x) => <div key={x.id} className="of-row"><span className="of-dot review" />Review{x.step ? " of " + x.step : ""}: {x.title} · waits {dur(T - x.a)}</div>)}
            </>}
        {turnN === 0 && <p className="muted">Nothing waits for you on this plan at this time.</p>}
        {!isNow && turnN > 0 && <p className="muted small">A replay shows the past, so it has no button. Pick "Now" in the scene list to answer what waits today.</p>}
      </Section>

      <Section id="office.xp" title="XP" extra={`${S.teamXp} team XP`} open={false}>
        <p className="muted small">
          XP comes only from work you approved. A result you approve gives its session {XP_BUILD} XP. A check run of that step by another session gives that session {XP_CHECK} XP.
          First pass (the step never failed before you approved) gives {XP_FIRST} more to each. A result you review with a note gives nothing, and busy time gives nothing. A level is {XP_LEVEL} XP.
        </p>
        {xpRows.length === 0 ? <p className="muted">No approved result on this plan at this time.</p> : (
          <div className="of-scroll">
            <table>
              <thead><tr><td>Session</td><td>Level</td><td>XP</td><td>Approved results</td><td>First pass</td><td>Checks that counted</td></tr></thead>
              <tbody>
                {xpRows.map(([k, r]) => <tr key={k} data-xp={k}><td>{k}</td><td>{level(r.xp)}</td><td>{r.xp}</td><td>{r.approved || ""}</td><td>{r.first || ""}</td><td>{r.checks || ""}</td></tr>)}
              </tbody>
            </table>
          </div>
        )}
      </Section>

      <Section id="office.steps" title="Steps" extra={String(total)} open={false}>
        <div className="of-scroll">
          <table>
            <thead><tr><td>Step</td><td>Title</td><td>State at this time</td><td>Runs</td><td>Failed</td></tr></thead>
            <tbody>
              {p.steps.map((s) => {
                const st = S.st[s.id] || "todo";
                return (
                  <tr key={s.id}>
                    <td><span className={"of-dot " + st} />{s.id}</td><td>{s.title}</td><td>{word(st)}</td>
                    <td>{p.cmds.filter((c) => c.step === s.id && c.a <= T).length || ""}</td>
                    <td>{p.ev.filter((e) => e.step === s.id && e.state === "failed" && e.at <= T).length || ""}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </Section>

      <Section id="office.sessions" title="Sessions that worked on this plan" extra={String(bySession.length)} open={false}>
        <div className="of-scroll">
          <table>
            <thead><tr><td>Session</td><td>Runs</td><td>Minutes</td><td>Cost</td><td>Steps</td></tr></thead>
            <tbody>
              {bySession.map(([k, o]) => <tr key={k}><td>{k}</td><td>{o.n}</td><td>{Math.round(o.sec / 60)}</td><td>${o.cost.toFixed(2)}</td><td>{[...o.steps].join(", ")}</td></tr>)}
            </tbody>
          </table>
        </div>
        {p.stale > 0 && <p className="muted small">{p.stale} run{p.stale > 1 ? "s" : ""} still marked running for over 6 hours with no end: left out, not counted as work.</p>}
      </Section>
    </div>
  );
}
