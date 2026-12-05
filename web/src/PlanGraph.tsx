// The graph of a plan: the Tree of its runs (plan 765e20f1 s6; preview round 3; the owner, 2026-11-30: "tree first"; "Replace
// graph, keep list."; "Every old run, marked."; 2026-12-01: "File mark."). The boxes and lines are runTree.ts. A click on a
// box shows its run beside the others from the same place, with the same buttons as on the step.
import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { flushSync } from "react-dom";
import { Section } from "./Section";
import { Md } from "./Markdown";
import { dt } from "./fmt";
import { needsOf } from "./needs";
import { nextSteps, RunCard } from "./StepResults";
import { ForkSection } from "./Forks";
import { branchMaterials } from "./materials";
import { chosen } from "./branches";
import { BH, BW, GOAL, clampZoom, fitZoom, layout, runTree, stepZoom, type Layout, type State, type Tree, type TreeNode } from "./runTree";
import { useSource } from "./fs";
import { PlanReading } from "./PlanReading";
import { notRead, usePlanCommands, usePlanCopies, usePlanMoves, usePlanPicks, usePlanPuts, usePlanResults, usePlanSteps, useStepEvidence, type InboxItem, type Plan, type PlanCopy, type PlanResult, type PlanStep, type PlanVersion } from "./data";

export const STATES: State[] = ["done", "run", "review", "failed", "none"];
export const SAID: Record<State, string> = { done: "done", run: "running", review: "to review", failed: "failed", none: "no report" };
const CUE: Record<State, string> = { done: "done", run: "doing", review: "need", failed: "failed", none: "next" }; // the board's colours (ui.css [data-state])
const LINE: Record<string, string> = { on: "chosen path", off: "other branch, kept", time: "order in time; what it started from was not recorded", "time on": "chosen path, order in time", join: "also uses this result", back: "backward move" };

export const runName = (n: TreeNode & { letter?: string }) => (n.kind === "goal" ? (n.letter ? `plan ${n.letter}` : "the plan") : `${n.letter ? `${n.letter} ` : ""}${n.stepId} ${n.kind === "old" ? "old run" : "run"} ${n.run}`);
export function fileMark(n: TreeNode, copies: PlanCopy[]): string {
  if (n.kind === "old") return "no files";
  const c = copies.find((x) => x.id === n.id);
  return !c ? "no copy" : c.state === "ready" ? "own copy" : c.state === "removed" ? "copy removed" : c.state === "making" ? "copy being made" : "copy not made";
}
const hex = (w: number, h: number) => `${-w},0 ${-w + w / 5},${-h} ${w - w / 5},${-h} ${w},0 ${w - w / 5},${h} ${-w + w / 5},${h}`;

export function Box({ n, on, here, mark, picked, open, title, head, onPick }: { n: TreeNode; on: boolean; here: boolean; mark: string; picked: boolean; open?: boolean; title: string; head: string[]; onPick: () => void }) {
  const join = n.extra.length > 0;
  return (
    <g className={`rt-box${on ? " on" : ""}${n.kind === "goal" ? (open ? " goal open" : " goal") : ""}`} data-state={n.kind === "goal" ? "doing" : CUE[n.state]} data-node={n.id} data-kind={n.kind}
      role="button" tabIndex={0} onClick={onPick} onKeyDown={(e) => e.key === "Enter" && onPick()}>
      <title>{n.kind === "goal" ? title : [`${runName(n)}: ${SAID[n.state]}${n.minutes != null ? `, ${n.minutes} min` : ""}`, dt(n.at), mark].join("\n")}</title>
      {picked && <rect className="rt-pick" x={-BW - 7} y={-BH - 7} width={2 * BW + 14} height={2 * BH + 14} rx={14} />}
      {n.kind === "goal" || join ? <polygon className="rt-shape" points={hex(BW, BH)} /> : (
        <rect className={`rt-shape${n.state === "run" ? " going" : ""}${n.kind === "old" ? " old" : ""}`} x={-BW} y={-BH} width={2 * BW} height={2 * BH} rx={n.state === "failed" ? 0 : 16} />
      )}
      {n.kind === "goal" ? <>{head.map((t, i) => <text key={i} y={(i - (head.length - 1) / 2) * 20 + 6} className={i ? "rt-2" : "rt-1"}>{t}</text>)}</> : (
        <>
          <text y={-12} className="rt-1">{runName(n)}{here ? " ◀ here" : ""}</text>
          <text y={6} className="rt-2">{SAID[n.state]}{n.minutes != null ? ` · ${n.minutes} min` : ""}</text>
          <text y={24} className="rt-2 rt-mark">{mark}</text>
        </>
      )}
    </g>
  );
}

const Swatch = ({ children }: { children: ReactNode }) => <svg className="rt rt-sw" width={54} height={26} viewBox="-27 -13 54 26" aria-hidden="true">{children}</svg>;

export function Legend({ forks }: { forks?: boolean }) {
  const box = (s: State, cls = "") => <g className="rt-box" data-state={CUE[s]}><rect className={`rt-shape ${cls}`} x={-24} y={-10} width={48} height={20} rx={s === "failed" ? 0 : 8} /></g>;
  const rows: [ReactNode, string][] = [
    [<g className="rt-box goal" data-state="doing"><polygon className="rt-shape" points={hex(25, 11)} /></g>, forks ? "a plan and its goal" : "the plan"],
    ...(forks ? [[<g className="rt-box goal open" data-state="doing"><polygon className="rt-shape" points={hex(25, 11)} /></g>, "open: the plan you opened"] as [ReactNode, string]] : []),
    ...STATES.map((s): [ReactNode, string] => [box(s, s === "run" ? "going" : ""), `run: ${SAID[s]}`]),
    [box("done", "old"), "old run: no files, cannot be continued from"],
    [<g className="rt-box" data-state="next"><polygon className="rt-shape" points={hex(25, 11)} /></g>, "run that joins two results"],
    [<rect className="rt-pick" x={-24} y={-10} width={48} height={20} rx={6} />, "box you picked"],
    [<text className="rt-1" y={6}>◀</text>, forks ? "where each plan stands now" : "where the plan stands now"],
  ];
  // lines (the owner, 2026-12-04, B2): one per row, drawn between two small boxes as on the graph, the back line with its
  // arrowhead, the name in the line's colour
  const lines = Object.entries(forks ? { ...LINE, fork: "fork to a new goal" } : LINE);
  return (
    <div className="small" data-legend>
      <div className="rt-legend">{rows.map(([s, t]) => <span key={t}><Swatch>{s}</Swatch>{t}</span>)}</div>
      <div className="rt-legend rt-lines">
        {lines.map(([k, t]) => (
          <span key={k} data-line-kind={k}>
            <svg className="rt rt-sw" width={146} height={26} viewBox="0 -13 146 26" aria-hidden="true">
              {k === "back" && <defs><marker id="rt-ar-legend" markerWidth="5" markerHeight="5" refX="4" refY="2.5" orient="auto"><path className="rt-head" d="M0,0L5,2.5L0,5z" /></marker></defs>}
              <rect className="rt-stub" x={1} y={-10} width={24} height={20} rx={5} /><rect className="rt-stub" x={121} y={-10} width={24} height={20} rx={5} />
              <path className={`rt-line ${k}`} d={k === "back" ? "M27,0H112" : "M27,0H119"} markerEnd={k === "back" ? "url(#rt-ar-legend)" : undefined} />
            </svg>
            <b className={k}>{k}</b>{t}
          </span>
        ))}
      </div>
    </div>
  );
}

export function Stats({ tree, lay, first = [] }: { tree: Pick<Tree, "nodes" | "moves">; lay: Layout; first?: [string, ReactNode, string][] }) {
  const runs = tree.nodes.filter((n) => n.kind !== "goal").sort((a, b) => Date.parse(a.at) - Date.parse(b.at));
  const m = runs.map((n) => n.minutes).filter((x): x is number => x != null);
  const sum = m.reduce((a, b) => a + b, 0);
  const kids = (id: string) => tree.nodes.filter((n) => n.p === id).length;
  const count = (f: (n: TreeNode) => boolean) => runs.filter(f).length;
  const goals = new Set(tree.nodes.filter((n) => n.kind === "goal").map((n) => n.id));
  const rows: [string, ReactNode, string][] = [
    ...first,
    ["Runs drawn", runs.length, "one box per run of a step"],
    ["Results, old runs", `${count((n) => n.kind === "result")}, ${count((n) => n.kind === "old")}`, "an old run is from before results were kept: no files"],
    ...STATES.map((s): [string, ReactNode, string] => [`Runs: ${SAID[s]}`, count((n) => n.state === s), s === "none" ? "ended or stopped with no done or failed report" : "the run's state now"]),
    ["Splits", tree.nodes.filter((n) => kids(n.id) > 1).length, "boxes where the path divides"],
    ["Joins", count((n) => n.extra.length > 0), "runs that use two results or more"],
    ["Backward moves", tree.moves.length, "times you went back to an earlier result"],
    ["Not recorded", count((n) => !n.sure && !goals.has(n.p!)), "runs placed by time: what they started from was not recorded"],
    ["First, last", runs.length ? `${runName(runs[0])}, ${runName(runs[runs.length - 1])}` : "none", "by start time"],
    ["Period", runs.length ? `${dt(runs[0].at)} to ${dt(runs[runs.length - 1].at)}` : "none", "first start to last start"],
    ["Minutes min, mean, max, total", m.length ? `${Math.min(...m)}, ${(sum / m.length).toFixed(1)}, ${Math.max(...m)}, ${sum.toFixed(1)}` : "none", `run time of the ${m.length} runs that have one`],
    ["Lines over a box", lay.over, "lines that pass a box they do not belong to"],
    ["Overlapping boxes", lay.overlap, "pairs of boxes that cover each other"],
  ];
  return (
    <table className="small" data-stats data-over={lay.over} data-overlap={lay.overlap} data-runs={runs.length}>
      <thead><tr><th>Stat</th><th>Value</th><th>Meaning</th></tr></thead>
      <tbody>{rows.map(([a, b, c]) => <tr key={a}><td>{a}</td><td>{b}</td><td>{c}</td></tr>)}</tbody>
    </table>
  );
}

// The tree's drag (the owner, 2026-12-01: "drag to view too") and its zoom: buttons, Ctrl + wheel and two fingers; what is under the pointer stays under it
function useZoom(lay: Layout, first: 1 | "fit") {
  const [wrap, setWrap] = useState<HTMLDivElement | null>(null);
  const [box, setBox] = useState({ w: 0, h: 0 });
  const [zoom, setZoom] = useState<number | "fit">(first);
  useEffect(() => {
    if (!wrap) return;
    const see = () => setBox({ w: wrap.clientWidth, h: window.innerHeight * 0.7 });
    const ro = new ResizeObserver(see);
    see(), ro.observe(wrap), window.addEventListener("resize", see);
    return () => (ro.disconnect(), window.removeEventListener("resize", see));
  }, [wrap]);
  const fit = fitZoom(lay.w, lay.h, box.w, box.h), z = zoom === "fit" ? fit : zoom;
  const now = useRef({ z, fit });
  now.current = { z, fit };
  const touched = useRef(false); // you zoomed or dragged: new data does not move the view
  const place = () => wrap!.querySelector("svg[data-tree]")!.getBoundingClientRect();
  const at = (x: number, y: number) => ({ x: (x - place().left) / now.current.z, y: (y - place().top) / now.current.z });
  // pt: the place in the tree that is to be at x, y on the screen
  const to = (want: number, x: number, y: number, pt = at(x, y)) => {
    touched.current = true;
    const v = clampZoom(want, now.current.fit);
    flushSync(() => setZoom(v));
    const r = place();
    wrap!.scrollLeft += r.left + pt.x * v - x;
    wrap!.scrollTop += r.top + pt.y * v - y;
  };
  useEffect(() => {
    if (!wrap) return;
    let held: { x: number; y: number; t: number; pt: { x: number; y: number } } | null = null;
    const wheel = (e: WheelEvent) => {
      if (!e.ctrlKey && !e.metaKey) return; // a plain wheel scrolls
      e.preventDefault();
      if (drag?.on) return;
      // one go of the wheel holds one place, also while the tree is too small to scroll
      if (!held || e.timeStamp - held.t > 600 || Math.hypot(e.clientX - held.x, e.clientY - held.y) > 3) held = { x: e.clientX, y: e.clientY, t: 0, pt: at(e.clientX, e.clientY) };
      held.t = e.timeStamp;
      to(now.current.z * Math.exp(-Math.max(-100, Math.min(100, e.deltaY * (e.deltaMode ? 33 : 1))) * 0.0025), held.x, held.y, held.pt);
    };
    let two: { d: number; z: number; pt: { x: number; y: number } } | null = null;
    const read = (t: TouchList) => ({ d: Math.hypot(t[0].clientX - t[1].clientX, t[0].clientY - t[1].clientY) || 1, x: (t[0].clientX + t[1].clientX) / 2, y: (t[0].clientY + t[1].clientY) / 2 });
    const start = (e: TouchEvent) => {
      if (e.touches.length !== 2) return void (two = null);
      const f = read(e.touches);
      two = { d: f.d, z: now.current.z, pt: at(f.x, f.y) };
    };
    const move = (e: TouchEvent) => {
      if (!two || e.touches.length !== 2) return;
      e.preventDefault();
      const f = read(e.touches);
      to((two.z * f.d) / two.d, f.x, f.y, two.pt);
    };
    // the mouse drags the view, also from a box; a press that moves under 4 px is a click (a finger scrolls by itself)
    let drag: { x: number; y: number; left: number; top: number; on: boolean } | null = null, dragged = false;
    const pull = (e: PointerEvent) => {
      if (!drag || e.pointerType !== "mouse") return;
      if (!(e.buttons & 1)) return drop(); // let go outside the window
      const dx = e.clientX - drag.x, dy = e.clientY - drag.y;
      if (!drag.on && Math.hypot(dx, dy) < 4) return;
      if (!drag.on) (drag.on = touched.current = true), wrap.classList.add("dragging");
      wrap.scrollLeft = drag.left - dx;
      wrap.scrollTop = drag.top - dy;
    };
    const drop = () => {
      if (drag?.on) (dragged = true), setTimeout(() => (dragged = false)); // the click that ends a drag picks no box
      drag = null;
      wrap.classList.remove("dragging");
      for (const t of ["pointerup", "pointercancel", "blur"]) window.removeEventListener(t, drop);
      window.removeEventListener("pointermove", pull);
    };
    const onBar = (e: MouseEvent) => {
      const r = wrap.getBoundingClientRect();
      return e.clientX - r.left - wrap.clientLeft >= wrap.clientWidth || e.clientY - r.top - wrap.clientTop >= wrap.clientHeight;
    };
    const press = (e: PointerEvent) => {
      if (e.pointerType !== "mouse" || e.button !== 0 || onBar(e)) return;
      drag = { x: e.clientX, y: e.clientY, left: wrap.scrollLeft, top: wrap.scrollTop, on: false };
      for (const t of ["pointerup", "pointercancel", "blur"]) window.addEventListener(t, drop);
      window.addEventListener("pointermove", pull);
    };
    // Safari takes the press as the start of a text selection and scrolls the view by itself while the mouse is outside it
    const hold = (e: MouseEvent) => {
      if (e.button !== 0 || onBar(e)) return;
      e.preventDefault();
      const box = (e.target as Element).closest<SVGElement>("[tabindex]"); // the focus goes where the press would put it
      if (box && wrap.contains(box)) box.focus({ preventScroll: true });
      else (document.activeElement as HTMLElement | null)?.blur();
    };
    const click = (e: MouseEvent) => dragged && (e.stopPropagation(), e.preventDefault());
    wrap.addEventListener("pointerdown", press);
    wrap.addEventListener("mousedown", hold);
    wrap.addEventListener("click", click, true);
    wrap.addEventListener("wheel", wheel, { passive: false });
    wrap.addEventListener("touchstart", start, { passive: true });
    wrap.addEventListener("touchmove", move, { passive: false });
    wrap.addEventListener("touchend", start, { passive: true });
    return () => (drop(), wrap.removeEventListener("pointerdown", press), wrap.removeEventListener("mousedown", hold), wrap.removeEventListener("click", click, true), wrap.removeEventListener("wheel", wheel), wrap.removeEventListener("touchstart", start), wrap.removeEventListener("touchmove", move), wrap.removeEventListener("touchend", start));
  }, [wrap]);
  const step = (dir: 1 | -1) => {
    const r = wrap!.getBoundingClientRect();
    to(stepZoom(now.current.z, dir, now.current.fit), r.left + wrap!.clientWidth / 2, r.top + wrap!.clientHeight / 2);
  };
  const set = (v: 1 | "fit") => ((touched.current = false), setZoom(v));
  return { wrap, setWrap, zoom, z, fit, touched, step, set };
}

// The boxes and lines with their zoom; start: the box it opens at, until you pick one
export function Drawing<N extends TreeNode>({ lay, nodes, start, picked, ready, first, whole, label, box }: {
  lay: Layout; nodes: N[]; start: string; picked: boolean; ready: boolean; first: 1 | "fit"; whole: string; label: string; box: (n: N) => ReactNode;
}) {
  const { wrap, setWrap, zoom, z, fit, touched, step, set } = useZoom(lay, first);
  // opens where the plan stands
  useEffect(() => {
    const at = lay.at.get(start);
    if (ready && wrap && at && !picked && !touched.current) (wrap.scrollLeft = at.x * z - wrap.clientWidth / 2), (wrap.scrollTop = at.y * z - wrap.clientHeight / 2);
  }, [ready, wrap, lay, start, picked, zoom]);
  return (
    <>
      <div className="chips">
        <button data-whole="0" className={zoom === 1 ? "chip on" : "chip"} onClick={() => set(1)}>Reading size</button>
        <button data-whole="1" className={zoom === "fit" ? "chip on" : "chip"} onClick={() => set("fit")}>{whole}</button>
        <button data-zoom="out" className="chip" aria-label="Zoom out" disabled={clampZoom(z * 0.99, fit) >= z} onClick={() => step(-1)}>−</button>
        <span data-zoom-now className="small" aria-live="polite">{Math.round(z * 100)}%</span>
        <button data-zoom="in" className="chip" aria-label="Zoom in" disabled={clampZoom(z * 1.01, fit) <= z} onClick={() => step(1)}>+</button>
        <span className="muted small">Drag to move. Zoom: Ctrl + wheel, or two fingers</span>
      </div>
      <div className="tree-wrap rt-wrap" ref={setWrap} style={{ height: `min(75vh, ${Math.ceil(lay.h) + 20}px)` }}>
        <svg className="rt" data-tree viewBox={`0 0 ${lay.w} ${lay.h}`} width={lay.w * z} height={lay.h * z} role="img" aria-label={label}>
          <defs><marker id="rt-ar" markerWidth="5" markerHeight="5" refX="4" refY="2.5" orient="auto"><path className="rt-head" d="M0,0L5,2.5L0,5z" /></marker></defs>
          {lay.lines.map((l) => <path key={l.key} className={`rt-line ${l.kind}`} data-line={l.key} data-from={l.from} data-to={l.to} d={l.d} markerEnd={l.kind === "back" ? "url(#rt-ar)" : undefined} />)}
          {nodes.map((x) => {
            const at = lay.at.get(x.id)!;
            return <g key={x.id} transform={`translate(${at.x},${at.y})`}>{box(x)}</g>;
          })}
        </svg>
      </div>
    </>
  );
}

// the picked run beside the others from the same place, with the buttons of its step; a plan shows its goal
export function Picked({ plan, v, n, name, same, steps, results, copies, rows, needs, asked }: {
  plan: Plan; v?: PlanVersion; n: TreeNode; name: string; same: TreeNode[]; steps: PlanStep[]; results: PlanResult[]; copies: PlanCopy[];
  rows: { id: string }[]; needs: Record<string, string[] | null>; asked: InboxItem[];
}) {
  const evidence = useStepEvidence(plan.id), puts = usePlanPuts(plan.id);
  const mats = branchMaterials(plan, v?.parts?.board?.materials ?? [], steps, evidence, asked, results, copies, n.kind === "result" && !chosen(steps, results).has(n.id) ? n.id : "")[0]?.mats ?? [];
  const sv = (id: string) => steps.find((s) => s.stepId === id);
  return (
    <Section id="plan.graph.pick" title={`Picked: ${name}`} extra={same.length > 1 ? `${same.length} to compare` : ""}>
      {n.kind === "goal" ? <><Md text={v?.parts?.goal ?? v?.text ?? ""} cwd={plan.cwd} /><ForkSection plan={plan} /></> : (
        <div className="run-cards" data-picked={n.id}>
          {same.map((x) => {
            const r = results.find((y) => y.id === x.id);
            return r ? (
              <RunCard key={x.id} plan={plan} r={r} shown={sv(x.stepId)?.resultId === r.id} byOwner={sv(x.stepId)?.chosenBy === "owner"} next={nextSteps(rows, needs, x.stepId)}
                all={results} copy={copies.find((c) => c.id === r.id)} puts={puts} />
            ) : (
              <div key={x.id} className={x.id === n.id ? "run-card on" : "run-card"} data-old={x.id}>
                <p className="run-head"><b>{runName(x)}</b> <span className="tag" data-state={CUE[x.state]}>{SAID[x.state]}</span> <span className="tag">no files</span></p>
                <p className="small muted">{dt(x.at)}{x.minutes != null ? ` · ${x.minutes} min` : ""}</p>
                <div className="run-report">{x.reply ? <Md text={x.reply} cwd={plan.cwd} /> : <span className="muted small">no report kept</span>}</div>
                <div className="actions">
                  {["Continue from this", "Run this step again", "Go back to here", "Fork to a new goal"].map((t) => <button key={t} disabled title="An old run: its files were not kept">{t}</button>)}
                </div>
                <p className="small muted">Cannot be continued from: its files were not kept</p>
              </div>
            );
          })}
        </div>
      )}
      {n.kind !== "old" && (
        <Section id="plan.graph.files" title="Latest files of this branch" extra={mats.length} open={false}>
          {mats.length === 0 && <p className="muted small">none</p>}
          <ul className="small">{mats.map((m, i) => <li key={i}><Md text={m.path ? `[${m.name}](<${m.path}>)` : m.name} cwd={plan.cwd} /></li>)}</ul>
        </Section>
      )}
    </Section>
  );
}

export function PlanGraph({ plan, versions, asked }: { plan: Plan; versions: PlanVersion[]; asked: InboxItem[] }) {
  const steps = usePlanSteps(plan.id), results = usePlanResults(plan.id), copies = usePlanCopies(plan.id), moves = usePlanMoves(plan.id);
  const commands = usePlanCommands(plan.id), picks = usePlanPicks(plan.id);
  const v = versions.find((x) => x.n === plan.current);
  const rows = useMemo(() => v?.parts?.steps ?? [], [v]);
  const needs = useMemo(() => needsOf(rows, picks?.steps), [rows, picks]);
  const tree = useMemo(() => runTree(plan, rows, needs, steps ?? [], results, moves, commands ?? []), [plan, rows, needs, steps, results, moves, commands]);
  const lay = useMemo(() => layout(tree), [tree]);
  const [pick, setPick] = useState<string | null>(null);
  const source = useSource();
  const reading = notRead({ "step status": steps, runs: commands, results, "folder copies": copies, moves, "step picks": picks });
  if (reading.length || !steps || !commands) return <PlanReading what={reading} stuck={source.stuck} />;
  const n = tree.nodes.find((x) => x.id === pick) ?? tree.nodes.find((x) => x.id === tree.here) ?? tree.nodes[0];
  const same = n.kind === "goal" ? [] : tree.nodes.filter((x) => x.p === n.p && x.stepId === n.stepId && x.kind !== "goal").sort((a, b) => Date.parse(a.at) - Date.parse(b.at));
  const runs = tree.nodes.filter((x) => x.kind !== "goal").sort((a, b) => Date.parse(a.at) - Date.parse(b.at));
  return (
    <>
      <Section id="plan.graph.legend" title="Legend" extra="what each mark means"><Legend /></Section>
      <Section id="plan.graph.tree" title="Tree" extra={`${runs.length} runs`}>
        <Drawing lay={lay} nodes={tree.nodes} start={tree.here ?? GOAL} picked={pick !== null} ready first={1} whole="Whole tree" label="the runs of this plan"
          box={(x) => <Box n={x} on={tree.on.has(x.id)} here={tree.here === x.id} mark={fileMark(x, copies)} picked={n.id === x.id} title={plan.title} head={["Plan", `${runs.length} runs`]} onPick={() => setPick(x.id)} />} />
      </Section>
      <Picked plan={plan} v={v} n={n} name={runName(n)} same={same} steps={steps} results={results} copies={copies} rows={rows} needs={needs} asked={asked} />
      <Section id="plan.graph.stats" title="Stats" extra="what is drawn"><Stats tree={tree} lay={lay} /></Section>
      <Section id="plan.graph.list" title="Runs list" extra={runs.length} open={false}>
        <table className="small">
          <thead><tr><th>Run</th><th>State</th><th>Files</th><th>Min</th><th>Started</th><th>From</th></tr></thead>
          <tbody>
            {runs.map((x) => {
              const from = [x.p, ...x.extra].map((e) => tree.nodes.find((y) => y.id === e)).filter((y): y is TreeNode => !!y);
              return (
                <tr key={x.id} data-row={x.id}>
                  <td><button className="link" onClick={() => setPick(x.id)}>{runName(x)}</button></td><td>{SAID[x.state]}</td><td>{fileMark(x, copies)}</td><td>{x.minutes ?? ""}</td><td>{dt(x.at)}</td>
                  <td>{from.map(runName).join(", ")}{!x.sure && x.p !== GOAL ? " (by time, not recorded)" : ""}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </Section>
    </>
  );
}
