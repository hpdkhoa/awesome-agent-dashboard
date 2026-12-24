// The building view on the live 3D town: the house itself carries its floors (the owner's pick 2026-12-18: "A. The 3D
// house carries the floor rows", note "but the lines need to have a better effect and clear for eyes to read them").
// One row per floor (plan, newest on top) in a column on the left, each joined to its own band on the house by a leader:
// rows keep the floors' order and sit as level with their band as room allows, so leaders run near flat and never
// cross; each leader has a dark halo under a bright line in the floor's state colour and ends on a ringed dot; a row
// under the pointer or the keyboard lights its band on the house and dims the other leaders.
// Tag text (the owner's tag rule, 2026-12-17): the floor number, at most 4 title words, one status word, and the waits
// alert only when the owner is needed; the full title and status in the row's title.
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { onTod, todNow, type Tod } from "./office3d/styles";
import { useVersionSteps, type Plan, type PlanStep } from "./data";

/** one floor of a house: its plan, its number (1 = ground), XP, sessions at work, waits for the owner */
export type HouseFloor = { plan: Plan; n: number; xp: number; working: number; waits: number };
export type Anchors = (id: string, n: number, minX?: number) => { p: number[]; band: number[][] }[] | null;
type Row = { f: HouseFloor | null; g?: { g: { key: GroupKey; name: string; col: string }; n: number }; y: number; a: number[]; band: number[][] };
type Lay = { rows: Row[]; x: number; w: number; h: number; W: number; H: number; fs: number; phone: boolean };
const VW = 1280, VH = 720;
const COL: Record<string, string> = { work: "#ffc94d", wait: "#ff8a3d", idle: "#f4f1ea", done: "#7fe0a8", closed: "#a3abb5" };

// the title, short (the owner, 2026-12-18: "no 2 line keep the title short so check if anything can be shorter then
// shorten it"): one line; the words that carry meaning first (no text in brackets, no filler words such as "the", "and",
// "for", no trailing ":" or ","), at most 4 of them, and only as many as fit the row's room, measured in its own font
let ctx: CanvasRenderingContext2D | null = null;
const FILL = new Set(["a", "an", "the", "and", "or", "for", "with", "from", "of", "to", "in", "on", "by", "via", "at", "into", "as", "is", "are", "be", "then", "so", "but", "that", "this", "+", "&", "-", "–", "—"]);
const shortTitle = (t: string) => t.replace(/\([^)]*\)?|\[[^\]]*\]?/g, " ").split(/\s+/).map((w) => w.replace(/[:,;.!?]+$/, "")).filter((w, i) => w && !(i > 0 && FILL.has(w.toLowerCase())));
const measure = (text: string, font: string) => { ctx ??= document.createElement("canvas").getContext("2d"); if (!ctx) return text.length * 8; ctx.font = font; return ctx.measureText(text).width; };
const words = (t: string, n: number, px: number, font: string) => {
  const w = shortTitle(t).slice(0, n);
  while (w.length > 1 && measure(w.join(" "), font) > px) w.pop();
  return w.join(" ");
};

// Groups by state (the owner, 2026-12-20: "the floor list UI need to enhance due to listing the floor too long is hard to
// read and keep up like current core building"; picked "C. Groups by state"): one row per state with its count (At work,
// Waits for you, Open with steps left, Open idle, Closed); a tap opens that group's floors under it (one group open at a
// time, kept for the house), and only the open floors get leaders to their bands.
type GroupKey = "work" | "wait" | "left" | "idle" | "closed";
const GROUPS: { key: GroupKey; name: string; col: string }[] = [
  { key: "work", name: "At work", col: COL.work }, { key: "wait", name: "Waits for you", col: COL.wait }, { key: "left", name: "Open, steps left", col: "#5aa0ff" },
  { key: "idle", name: "Open, idle", col: COL.idle }, { key: "closed", name: "Closed", col: COL.closed },
];
type Item = { kind: "group"; g: (typeof GROUPS)[number]; n: number } | { kind: "floor"; f: HouseFloor };
type Counts = Record<string, { done: number; total: number }>;

/** reads one floor's steps of its current version and reports done and total (the group "steps left" needs them) */
function Probe({ f, steps, on }: { f: HouseFloor; steps: PlanStep[]; on: (id: string, c: { done: number; total: number }) => void }) {
  const list = useVersionSteps(f.plan.id, f.plan.current);
  const done = list ? list.filter((x) => steps.some((s) => s.planId === f.plan.id && s.stepId === x.id && s.state === "done")).length : -1;
  useEffect(() => { if (list) on(f.plan.id, { done, total: list.length }); }, [list?.length, done]);
  return null;
}

/** Starts the read of a house's floors while the camera still flies to it, so the rows are there when it lands (the
 *  owner, 2026-12-24: "current reading floor is too long ... optimize loading phase"). Draws nothing. */
export function WarmFloors({ plans }: { plans: Plan[] }) { return <>{plans.map((p) => <Warm key={p.id} p={p} />)}</>; }
function Warm({ p }: { p: Plan }) { useVersionSteps(p.id, p.current); return null; }

export function FloorRows({ id, floors, steps, anchors, canvasOf, onPick }: { id: string; floors: HouseFloor[]; steps: PlanStep[];
  anchors: Anchors; canvasOf: () => HTMLCanvasElement | null; onPick: (f: HouseFloor) => void }) {
  const box = useRef<HTMLDivElement>(null);
  const [lay, setLay] = useState<Lay | null>(null);
  const [hl, setHl] = useState("");
  const [tod, setT] = useState<Tod>(todNow); useEffect(() => onTod(setT), []);
  const [counts, setCounts] = useState<Counts>({});
  const report = (pid: string, c: { done: number; total: number }) => setCounts((m) => (m[pid]?.done === c.done && m[pid]?.total === c.total ? m : { ...m, [pid]: c }));
  const groupOf = (f: HouseFloor): GroupKey => {
    if (f.working > 0) return "work"; if (f.waits > 0) return "wait"; if (f.plan.status !== "open") return "closed";
    const c = counts[f.plan.id]; return c && c.total > c.done ? "left" : "idle";
  };
  const d = [...floors].sort((a, b) => b.n - a.n); // newest (top) first
  const by = (k: GroupKey) => d.filter((f) => groupOf(f) === k);
  const KEYG = "aad.office.group." + id;
  const [pick, setPick] = useState<GroupKey | "" | null>(() => { try { return (sessionStorage.getItem(KEYG) as GroupKey | "" | null); } catch { return null; } });
  // the open group: the owner's last pick for this house, else the first that holds floors among work, waits, steps left
  const openG: GroupKey | "" = pick ?? ((["work", "wait", "left"] as GroupKey[]).find((k) => by(k).length) ?? "");
  const setOpen = (k: GroupKey | "") => { setPick(k); try { sessionStorage.setItem(KEYG, k); } catch { /* no storage */ } };
  // the groups show once every open floor's steps are read, so no floor jumps from one group to another as they arrive
  const ready = d.every((f) => f.working > 0 || f.waits > 0 || f.plan.status !== "open" || counts[f.plan.id]);
  const items: Item[] = !ready ? [] : GROUPS.flatMap((g) => { const fs = by(g.key); if (!fs.length) return [];
    return [{ kind: "group", g, n: fs.length } as Item, ...(openG === g.key ? fs.map((f) => ({ kind: "floor", f }) as Item) : [])]; });
  const shape = items.map((x) => (x.kind === "group" ? "g" + x.g.key + x.n : x.f.plan.id)).join(",");
  useLayoutEffect(() => {
    const el = box.current; if (!el) return;
    let raf = 0;
    const place = () => {
      const cv = canvasOf(); if (!cv) return;
      const r = el.getBoundingClientRect(), c = cv.getBoundingClientRect(), kx = c.width / VW, ky = c.height / VH, ox = c.left - r.left, oy = c.top - r.top;
      const W = r.width, H = r.height, phone = W < 700, colEnd = 12 + Math.min(phone ? W * 0.62 - 12 : W * 0.4, 560);
      const A = anchors(id, floors.length, (colEnd + 28 - ox) / kx); if (!A) return;
      // the column: left, under the corner (≡ and Back), above the dock at the bottom; rows stack top down
      const top = 64, bot = H - (phone ? 64 : 84), n = Math.max(1, items.length);
      const h = Math.max(26, Math.min(phone ? 34 : 42, (bot - top) / n - 4)), gap = h + 4;
      const x = 12, w = Math.min(phone ? W * 0.62 - 12 : W * 0.4, 560), fs = Math.max(14, Math.min(20, h * 0.5));
      const rows: Row[] = items.map((it, i) => {
        const y = top + i * gap;
        if (it.kind === "group") return { f: null, g: it, y, a: [0, 0], band: [] };
        const a = A[it.f.n - 1] ?? A[A.length - 1];
        return { f: it.f, y, a: [ox + a.p[0] * kx, oy + a.p[1] * ky], band: a.band.map((q) => [ox + q[0] * kx, oy + q[1] * ky]) };
      });
      setLay({ rows, x, w, h, W, H, fs, phone });
    };
    // the camera has landed; the street frame follows the box (Split, fullscreen, a phone turned)
    const again = () => { cancelAnimationFrame(raf); raf = requestAnimationFrame(() => requestAnimationFrame(place)); };
    again(); const ro = new ResizeObserver(again); ro.observe(el);
    return () => { ro.disconnect(); cancelAnimationFrame(raf); };
  }, [id, floors.length, shape]);
  const fl = lay ? lay.rows.filter((r): r is Row & { f: HouseFloor } => !!r.f) : [];
  return (
    <div ref={box} className="ow-fr" data-floors={floors.length} data-tod={tod} data-group={openG}>
      {d.map((f) => <Probe key={f.plan.id} f={f} steps={steps} on={report} />)}
      {lay && (
        <svg className="ow-fr-svg" width={lay.W} height={lay.H} aria-hidden="true">
          {fl.map(({ f, band }) => f.plan.id === hl &&
            <polygon key={"b" + f.plan.id} className="ow-fr-band" points={band.map((q) => q.join(",")).join(" ")} style={{ ["--c" as string]: COL[stateOf(f)] }} />)}
          {fl.map(({ f, y, a }) => {
            // a smooth S from the row's edge to its band: flat where it leaves the row and where it meets the house
            const sx = lay.x + lay.w, sy = y + lay.h / 2, m = Math.max(10, (a[0] - sx) / 2), dim = hl && hl !== f.plan.id;
            const path = `M${sx},${sy} C${sx + m},${sy} ${a[0] - m},${a[1]} ${a[0]},${a[1]}`, c = COL[stateOf(f)];
            return (
              <g key={f.plan.id} className={"ow-fr-lead" + (dim ? " dim" : "") + (hl === f.plan.id ? " on" : "")} data-plan={f.plan.id} style={{ ["--c" as string]: c }}>
                <path className="halo" d={path} /><path className="line" d={path} />
                <circle className="end" cx={a[0]} cy={a[1]} r={hl === f.plan.id ? 6.5 : 4.5} />
                {f.working > 0 && <circle className="pulse" cx={a[0]} cy={a[1]} r={5} />}
              </g>
            );
          })}
        </svg>
      )}
      {lay && !ready && <div className="ow-fr-row ow-fr-group" role="status" style={{ left: lay.x, top: 64, width: lay.w, height: 42, fontSize: 20, ["--c" as string]: COL.idle }}>
        <span className="t">Reading {floors.length} floors</span></div>}
      {lay && lay.rows.map((r) => { const G = r.g; return G ? (
        <button key={"g" + G.g.key} className={"ow-fr-row ow-fr-group" + (openG === G.g.key ? " open" : "")} data-group={G.g.key} aria-expanded={openG === G.g.key}
          title={`${G.g.name}: ${G.n} floor${G.n === 1 ? "" : "s"}`}
          style={{ left: lay.x, top: r.y, width: lay.w, height: lay.h, fontSize: lay.fs, ["--c" as string]: G.g.col }}
          onClick={(e) => { e.stopPropagation(); setOpen(openG === G.g.key ? "" : G.g.key); }}>
          <span className="t">{G.g.name}</span><span className="s">{G.n} {openG === G.g.key ? "▾" : "▸"}</span>
        </button>
      ) : (
        <FloorRow key={r.f!.plan.id} f={r.f!} steps={steps} lay={{ ...lay, w: lay.w - (lay.phone ? 8 : 16) }} style={{ left: lay.x + (lay.phone ? 8 : 16), top: r.y, width: lay.w - (lay.phone ? 8 : 16), height: lay.h, fontSize: lay.fs }} on={hl === r.f!.plan.id}
          onHover={(on) => setHl(on ? r.f!.plan.id : "")} onPick={onPick} />
      ); })}
    </div>
  );
}

function stateOf(f: HouseFloor) { return f.working > 0 ? "work" : f.waits > 0 ? "wait" : f.plan.status !== "open" ? "closed" : "idle"; }

function FloorRow({ f, steps, lay, style, on, onHover, onPick }: { f: HouseFloor; steps: PlanStep[]; lay: Lay; style: React.CSSProperties; on: boolean;
  onHover: (on: boolean) => void; onPick: (f: HouseFloor) => void }) {
  const p = f.plan, list = useVersionSteps(p.id, p.current) ?? [];
  const mine = steps.filter((s) => s.planId === p.id), state = (sid: string) => mine.find((s) => s.stepId === sid)?.state;
  const done = list.filter((s) => state(s.id) === "done").length, total = list.length;
  const st = stateOf(f), word = st === "work" ? "Work" : st === "closed" ? "Closed" : total && done === total ? "Done" : "Idle";
  const k = st === "idle" && total && done === total ? "done" : st;
  // the room left for the title: the row less its padding (2 x 0.5em), edge (5 px), gaps (0.4em each), number, status
  // word and waits chip, each measured in its own font
  const em = lay.fs, fam = `${em}px Tahoma, sans-serif`, wt = f.waits ? `${f.waits} wait${f.waits === 1 ? "" : "s"}` : "";
  const room = lay.w - em - 5 - (wt ? 3 : 2) * 0.4 * em - measure(String(f.n), "bold " + fam) - measure(word, fam) - (wt ? measure(wt, "bold " + fam) + 0.8 * em : 0) - 2;
  const title = words(p.title, 4, room, `bold ${em}px Tahoma, sans-serif`);
  return (
    <button className={"ow-fr-row " + k + (on ? " on" : "")} data-plan={p.id} data-n={f.n} style={{ ...style, ["--c" as string]: COL[k] }}
      title={`Floor ${f.n}: ${p.title} · ${word}${total ? ` · ${done} of ${total} steps` : ""}${f.waits ? ` · ${f.waits} wait for you` : ""}`}
      onPointerEnter={() => onHover(true)} onPointerLeave={() => onHover(false)} onFocus={() => onHover(true)} onBlur={() => onHover(false)}
      onClick={(e) => { e.stopPropagation(); onPick(f); }}>
      <span className="n">{f.n}</span><span className="t">{title}</span>
      <span className="s">{word}</span>{f.waits > 0 && <u className="w">{f.waits} wait{f.waits === 1 ? "s" : ""}</u>}
    </button>
  );
}
