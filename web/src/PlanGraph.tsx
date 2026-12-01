// The graph of a plan: the Tree of its runs (plan 765e20f1 s6; preview round 3; the owner, 2026-11-30: "tree first"; "Replace
// graph, keep list."; "Every old run, marked."; 2026-12-01: "File mark."). The boxes and lines are runTree.ts. A click on a
// box shows its run beside the others from the same place, with the same buttons as on the step.
import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { Section } from "./Section";
import { Md } from "./Markdown";
import { dt } from "./fmt";
import { needsOf } from "./needs";
import { nextSteps, RunCard } from "./StepResults";
import { ForkSection } from "./Forks";
import { branchMaterials } from "./materials";
import { chosen } from "./branches";
import { BH, BW, GOAL, layout, runTree, type Layout, type State, type Tree, type TreeNode } from "./runTree";
import { usePlanCommands, usePlanCopies, usePlanMoves, usePlanPicks, usePlanPuts, usePlanResults, usePlanSteps, useStepEvidence, type InboxItem, type Plan, type PlanCopy, type PlanVersion } from "./data";

const STATES: State[] = ["done", "run", "review", "failed", "none"];
const SAID: Record<State, string> = { done: "done", run: "running", review: "to review", failed: "failed", none: "no report" };
const CUE: Record<State, string> = { done: "done", run: "doing", review: "need", failed: "failed", none: "next" }; // the board's colours (ui.css [data-state])
const LINE: Record<string, string> = { on: "chosen path", off: "other branch, kept", time: "order in time; what it started from was not recorded", "time on": "chosen path, order in time", join: "also uses this result", back: "backward move" };

export const runName = (n: TreeNode) => (n.kind === "goal" ? "the plan" : `${n.stepId} ${n.kind === "old" ? "old run" : "run"} ${n.run}`);
export function fileMark(n: TreeNode, copies: PlanCopy[]): string {
  if (n.kind === "old") return "no files";
  const c = copies.find((x) => x.id === n.id);
  return !c ? "no copy" : c.state === "ready" ? "own copy" : c.state === "removed" ? "copy removed" : c.state === "making" ? "copy being made" : "copy not made";
}
const hex = (w: number, h: number) => `${-w},0 ${-w + w / 5},${-h} ${w - w / 5},${-h} ${w},0 ${w - w / 5},${h} ${-w + w / 5},${h}`;

function Box({ n, tree, mark, picked, title, onPick }: { n: TreeNode; tree: Tree; mark: string; picked: boolean; title: string; onPick: () => void }) {
  const join = n.extra.length > 0;
  return (
    <g className={`rt-box${tree.on.has(n.id) ? " on" : ""}${n.kind === "goal" ? " goal" : ""}`} data-state={n.kind === "goal" ? "doing" : CUE[n.state]} data-node={n.id} data-kind={n.kind}
      role="button" tabIndex={0} onClick={onPick} onKeyDown={(e) => e.key === "Enter" && onPick()}>
      <title>{n.kind === "goal" ? title : [`${runName(n)}: ${SAID[n.state]}${n.minutes != null ? `, ${n.minutes} min` : ""}`, dt(n.at), mark].join("\n")}</title>
      {picked && <rect className="rt-pick" x={-BW - 7} y={-BH - 7} width={2 * BW + 14} height={2 * BH + 14} rx={14} />}
      {n.kind === "goal" || join ? <polygon className="rt-shape" points={hex(BW, BH)} /> : (
        <rect className={`rt-shape${n.state === "run" ? " going" : ""}${n.kind === "old" ? " old" : ""}`} x={-BW} y={-BH} width={2 * BW} height={2 * BH} rx={n.state === "failed" ? 0 : 16} />
      )}
      {n.kind === "goal" ? <><text y={-4} className="rt-1">Plan</text><text y={17} className="rt-2">{tree.nodes.length - 1} runs</text></> : (
        <>
          <text y={-12} className="rt-1">{runName(n)}{tree.here === n.id ? " ◀ here" : ""}</text>
          <text y={6} className="rt-2">{SAID[n.state]}{n.minutes != null ? ` · ${n.minutes} min` : ""}</text>
          <text y={24} className="rt-2 rt-mark">{mark}</text>
        </>
      )}
    </g>
  );
}

const Swatch = ({ children }: { children: ReactNode }) => <svg className="rt rt-sw" width={54} height={26} viewBox="-27 -13 54 26" aria-hidden="true">{children}</svg>;

function Legend() {
  const box = (s: State, cls = "") => <g className="rt-box" data-state={CUE[s]}><rect className={`rt-shape ${cls}`} x={-24} y={-10} width={48} height={20} rx={s === "failed" ? 0 : 8} /></g>;
  const rows: [ReactNode, string][] = [
    [<g className="rt-box goal" data-state="doing"><polygon className="rt-shape" points={hex(25, 11)} /></g>, "the plan"],
    ...STATES.map((s): [ReactNode, string] => [box(s, s === "run" ? "going" : ""), `run: ${SAID[s]}`]),
    [box("done", "old"), "old run: no files, cannot be continued from"],
    [<g className="rt-box" data-state="next"><polygon className="rt-shape" points={hex(25, 11)} /></g>, "run that joins two results"],
    ...Object.entries(LINE).map(([k, t]): [ReactNode, string] => [<path className={`rt-line ${k}`} d="M-25,0H25" />, t]),
    [<rect className="rt-pick" x={-24} y={-10} width={48} height={20} rx={6} />, "box you picked"],
    [<text className="rt-1" y={6}>◀</text>, "where the plan stands now"],
  ];
  return <div className="rt-legend small" data-legend>{rows.map(([s, t]) => <span key={t}><Swatch>{s}</Swatch>{t}</span>)}</div>;
}

function Stats({ tree, lay }: { tree: Tree; lay: Layout }) {
  const runs = tree.nodes.filter((n) => n.kind !== "goal").sort((a, b) => Date.parse(a.at) - Date.parse(b.at));
  const m = runs.map((n) => n.minutes).filter((x): x is number => x != null);
  const sum = m.reduce((a, b) => a + b, 0);
  const kids = (id: string) => tree.nodes.filter((n) => n.p === id).length;
  const count = (f: (n: TreeNode) => boolean) => runs.filter(f).length;
  const rows: [string, ReactNode, string][] = [
    ["Runs drawn", runs.length, "one box per run of a step"],
    ["Results, old runs", `${count((n) => n.kind === "result")}, ${count((n) => n.kind === "old")}`, "an old run is from before results were kept: no files"],
    ...STATES.map((s): [string, ReactNode, string] => [`Runs: ${SAID[s]}`, count((n) => n.state === s), s === "none" ? "ended or stopped with no done or failed report" : "the run's state now"]),
    ["Splits", tree.nodes.filter((n) => kids(n.id) > 1).length, "boxes where the path divides"],
    ["Joins", count((n) => n.extra.length > 0), "runs that use two results or more"],
    ["Backward moves", tree.moves.length, "times you went back to an earlier result"],
    ["Not recorded", count((n) => !n.sure && n.p !== GOAL), "runs placed by time: what they started from was not recorded"],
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

export function PlanGraph({ plan, versions, asked }: { plan: Plan; versions: PlanVersion[]; asked: InboxItem[] }) {
  const steps = usePlanSteps(plan.id), results = usePlanResults(plan.id), copies = usePlanCopies(plan.id), moves = usePlanMoves(plan.id);
  const commands = usePlanCommands(plan.id), picks = usePlanPicks(plan.id), evidence = useStepEvidence(plan.id), puts = usePlanPuts(plan.id);
  const v = versions.find((x) => x.n === plan.current);
  const rows = useMemo(() => v?.parts?.steps ?? [], [v]);
  const needs = useMemo(() => needsOf(rows, picks?.steps), [rows, picks]);
  const tree = useMemo(() => runTree(plan, rows, needs, steps ?? [], results, moves, commands ?? []), [plan, rows, needs, steps, results, moves, commands]);
  const lay = useMemo(() => layout(tree), [tree]);
  const [pick, setPick] = useState<string | null>(null);
  const [whole, setWhole] = useState(false);
  const wrap = useRef<HTMLDivElement>(null);
  const ready = steps !== null && commands !== null;
  // opens where the plan stands
  useEffect(() => {
    const at = lay.at.get(tree.here ?? GOAL), w = wrap.current;
    if (ready && w && at && pick === null) (w.scrollLeft = at.x - w.clientWidth / 2), (w.scrollTop = at.y - w.clientHeight / 2);
  }, [ready, lay, tree.here, pick, whole]);
  if (!ready) return <p className="muted">Loading</p>;
  const n = tree.nodes.find((x) => x.id === pick) ?? tree.nodes.find((x) => x.id === tree.here) ?? tree.nodes[0];
  const same = n.kind === "goal" ? [] : tree.nodes.filter((x) => x.p === n.p && x.stepId === n.stepId && x.kind !== "goal").sort((a, b) => Date.parse(a.at) - Date.parse(b.at));
  const runs = tree.nodes.filter((x) => x.kind !== "goal").sort((a, b) => Date.parse(a.at) - Date.parse(b.at));
  const mats = branchMaterials(plan, v?.parts?.board?.materials ?? [], steps, evidence, asked, results, copies, n.kind === "result" && !chosen(steps, results).has(n.id) ? n.id : "")[0]?.mats ?? [];
  const sv = (id: string) => steps.find((s) => s.stepId === id);
  return (
    <>
      <Section id="plan.graph.legend" title="Legend" extra="what each mark means"><Legend /></Section>
      <Section id="plan.graph.tree" title="Tree" extra={`${runs.length} runs`}>
        <div className="chips">
          {[false, true].map((x) => <button key={String(x)} data-whole={x ? "1" : "0"} className={whole === x ? "chip on" : "chip"} onClick={() => setWhole(x)}>{x ? "Whole tree" : "Reading size"}</button>)}
        </div>
        <div className="tree-wrap rt-wrap" ref={wrap}>
          <svg className="rt" data-tree viewBox={`0 0 ${lay.w} ${lay.h}`} width={whole ? "100%" : lay.w} height={whole ? undefined : lay.h} style={whole ? { maxWidth: lay.w, maxHeight: "70vh" } : undefined} role="img" aria-label="the runs of this plan">
            <defs><marker id="rt-ar" markerWidth="5" markerHeight="5" refX="4" refY="2.5" orient="auto"><path className="rt-head" d="M0,0L5,2.5L0,5z" /></marker></defs>
            {lay.lines.map((l) => <path key={l.key} className={`rt-line ${l.kind}`} data-line={l.key} data-from={l.from} data-to={l.to} d={l.d} markerEnd={l.kind === "back" ? "url(#rt-ar)" : undefined} />)}
            {tree.nodes.map((x) => {
              const at = lay.at.get(x.id)!;
              return <g key={x.id} transform={`translate(${at.x},${at.y})`}><Box n={x} tree={tree} mark={fileMark(x, copies)} picked={n.id === x.id} title={plan.title} onPick={() => setPick(x.id)} /></g>;
            })}
          </svg>
        </div>
      </Section>
      <Section id="plan.graph.pick" title={`Picked: ${runName(n)}`} extra={same.length > 1 ? `${same.length} to compare` : ""}>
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
