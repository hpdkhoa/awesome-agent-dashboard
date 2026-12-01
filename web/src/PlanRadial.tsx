// The graph's two layouts: Tree opens first; Radial shows a family of plans, on when the plan has a fork or is one (plan
// 765e20f1 s7; the owner, 2026-11-30: "radial use for multiple plan branching out"; "tree first"; 2026-12-01: "The whole
// family."). The boxes and lines are radial.ts.
import { useCallback, useEffect, useMemo, useState } from "react";
import { Section } from "./Section";
import { Md } from "./Markdown";
import { dt } from "./fmt";
import { needsOf } from "./needs";
import { Box, Drawing, fileMark, Legend, Picked, PlanGraph, runName, SAID, Stats } from "./PlanGraph";
import { above as upOf, family, goalLines, radial, type RadialNode } from "./radial";
import { GOAL, runTree, type Tree } from "./runTree";
import { notRead, usePlan, usePlanCommands, usePlanCopies, usePlanForks, usePlanMoves, usePlanPicks, usePlanResults, usePlanSteps, usePlanVersions, type InboxItem, type Plan, type PlanCopy, type PlanResult, type PlanStep, type PlanVersion } from "./data";

type Read = { plan: Plan; forks: string[] | null; v?: PlanVersion; rows: { id: string }[]; needs: Record<string, string[] | null>; steps: PlanStep[] | null; results: PlanResult[]; copies: PlanCopy[]; tree: Tree };

// reads one plan of the family and, through its forks, theirs; above: the plans it came through (a circle ends there)
function Reader({ plan, above, onRead }: { plan: Plan; above: string[]; onRead: (r: Read) => void }) {
  const forks = usePlanForks(plan), versions = usePlanVersions(plan.id), steps = usePlanSteps(plan.id), results = usePlanResults(plan.id);
  const copies = usePlanCopies(plan.id), moves = usePlanMoves(plan.id), commands = usePlanCommands(plan.id), picks = usePlanPicks(plan.id);
  const v = versions?.find((x) => x.n === plan.current);
  const read = useMemo((): Read => {
    const rows = v?.parts?.steps ?? [], needs = needsOf(rows, picks?.steps);
    const ready = versions !== null && notRead({ steps, commands, results, copies, moves, picks, forks }).length === 0;
    return { plan, forks: ready ? forks.map((f) => f.id) : null, v, rows, needs, steps, results, copies, tree: runTree(plan, rows, needs, steps ?? [], results, moves, commands ?? []) };
  }, [plan, forks, versions, v, steps, results, copies, moves, commands, picks]);
  useEffect(() => onRead(read), [read, onRead]);
  return <>{forks.filter((f) => !above.includes(f.id)).map((f) => <Reader key={f.id} plan={f} above={[...above, f.id]} onRead={onRead} />)}</>;
}

// the plan the family starts from, its fork's fork's plan and so on up; undefined: not read yet
function useFirst(plan: Plan): Plan | undefined {
  const [ups, setUps] = useState<Plan[]>([]);
  const line = [plan, ...ups], up = upOf(line), got = usePlan(up);
  useEffect(() => {
    if (got) setUps((u) => [...u, got]);
  }, [got]);
  const last = line[line.length - 1], live = usePlan(ups.length ? last.id : null); // its title and version may change
  return up && got !== null ? undefined : live ?? last;
}

export function PlanGraphs({ plan, versions, items }: { plan: Plan; versions: PlanVersion[]; items: InboxItem[] }) {
  const forks = usePlanForks(plan), first = useFirst(plan);
  const many = !!first && (forks.length > 0 || first.id !== plan.id);
  const [picked, setRadial] = useState(false); // opens on Tree
  const on = picked && many;
  const asked = useMemo(() => items.filter((i) => i.planId === plan.id).sort((a, b) => a.createdAt.localeCompare(b.createdAt)), [items, plan.id]);
  return (
    <>
      <div className="chips" data-layouts>
        <button data-layout="tree" className={on ? "chip" : "chip on"} onClick={() => setRadial(false)}>Tree</button>
        <button data-layout="radial" className={on ? "chip on" : "chip"} disabled={!many} onClick={() => setRadial(true)}>Radial</button>
        {first && !many && <span className="muted small">Radial opens when the plan has a fork or is one</span>}
      </div>
      {on ? <PlanRadial plan={plan} first={first} items={items} /> : <PlanGraph plan={plan} versions={versions} asked={asked} />}
    </>
  );
}

function PlanRadial({ plan, first, items }: { plan: Plan; first: Plan; items: InboxItem[] }) {
  const [reads, setReads] = useState<Map<string, Read>>(new Map());
  const onRead = useCallback((r: Read) => setReads((m) => new Map(m).set(r.plan.id, r)), []);
  const all = useMemo(() => [...reads.values()].map((r) => ({ id: r.plan.id, createdAt: r.plan.createdAt, forkOf: r.plan.forkOf, tree: r.tree })), [reads]);
  const ready = useMemo(() => {
    const todo = [first.id], seen = new Set<string>();
    while (todo.length) {
      const id = todo.pop()!, r = reads.get(id);
      if (seen.has(id)) continue;
      if (!r?.forks) return false;
      seen.add(id);
      todo.push(...r.forks);
    }
    return true;
  }, [reads, first.id]);
  return (
    <>
      <Reader plan={first} above={[first.id]} onRead={onRead} />
      {ready ? <Drawn plan={plan} first={first.id} reads={reads} all={all} items={items} /> : <p className="muted">Loading</p>}
    </>
  );
}

function Drawn({ plan, first, reads, all, items }: { plan: Plan; first: string; reads: Map<string, Read>; all: Parameters<typeof family>[1]; items: InboxItem[] }) {
  const fam = useMemo(() => family(first, all), [first, all]);
  const lay = useMemo(() => radial(fam), [fam]);
  const [pick, setPick] = useState<string | null>(null);
  const start = [...fam.here].find((id) => id.startsWith(`${plan.id}/`)) ?? `${plan.id}/${GOAL}`;
  const n = fam.nodes.find((x) => x.id === pick) ?? fam.nodes.find((x) => x.id === start) ?? fam.nodes[0];
  const of = (x: RadialNode) => reads.get(x.planId)!;
  const goals = fam.nodes.filter((x) => x.kind === "goal"), runs = fam.nodes.filter((x) => x.kind !== "goal").sort((a, b) => Date.parse(a.at) - Date.parse(b.at));
  const same = n.kind === "goal" ? [] : runs.filter((x) => x.p === n.p && x.stepId === n.stepId && x.planId === n.planId);
  const mark = (x: RadialNode) => fileMark({ ...x, id: x.own }, of(x).copies);
  const goal = (x: RadialNode) => of(x).plan.forkOf?.goal ?? of(x).v?.parts?.goal ?? of(x).v?.text ?? ""; // a fork's is your words when you forked
  const r = of(n), own = (x: RadialNode) => ({ ...x, id: x.own });
  const asked = useMemo(() => items.filter((i) => i.planId === n.planId).sort((a, b) => a.createdAt.localeCompare(b.createdAt)), [items, n.planId]);
  return (
    <>
      <Section id="plan.graph.legend" title="Legend" extra="what each mark means"><Legend forks /></Section>
      <Section id="plan.graph.radial" title="Radial" extra={`${goals.length} plans · ${runs.length} runs`}>
        <Drawing lay={lay} nodes={fam.nodes} start={start} picked={pick !== null} ready first="fit" whole="Whole family" label="the runs of this plan and its family"
          box={(x) => <Box n={x} on={fam.on.has(x.id)} here={fam.here.has(x.id)} mark={mark(x)} picked={n.id === x.id} open={x.planId === plan.id} title={`Plan ${x.letter}: ${of(x).plan.title}\n${goal(x)}`}
            head={[`Plan ${x.letter}${x.planId === plan.id ? " · open" : ""}`, ...(goalLines(goal(x)) ?? ["goal in the list"])]} onPick={() => setPick(x.id)} />} />
      </Section>
      <Section id="plan.graph.goals" title="Goals" extra={goals.length}>
        <ul className="rt-goals" data-goals={goals.length}>
          {goals.map((x) => {
            const f = of(x).plan.forkOf, up = f && fam.letters.get(f.planId);
            return (
              <li key={x.id} data-goal={x.planId}>
                <Section id={`plan.graph.goal.${x.planId}`} title={`Plan ${x.letter}`} extra={`${up ? `from ${up} ${f!.stepId} run ${f!.run}${x.sure ? "" : " (not in that plan any more)"}` : "the first plan"}${x.planId === plan.id ? " · open" : ""}`}>
                  <p className="small">{x.planId === plan.id ? of(x).plan.title : <a href={`/?plan=${x.planId}`}>{of(x).plan.title}</a>} <button className="link" onClick={() => setPick(x.id)}>show its box</button></p>
                  <Md text={goal(x)} cwd={of(x).plan.cwd} />
                </Section>
              </li>
            );
          })}
        </ul>
      </Section>
      <Picked key={n.planId} plan={r.plan} v={r.v} n={own(n)} name={runName(n)} same={same.map(own)} steps={r.steps ?? []} results={r.results} copies={r.copies} rows={r.rows} needs={r.needs} asked={asked} />
      <Section id="plan.graph.stats" title="Stats" extra="what is drawn">
        <Stats tree={fam} lay={lay} first={[["Plans", goals.length, "the first plan, its forks and their forks"], ["Forks", lay.lines.filter((l) => l.kind === "fork").length, "plans that grew from a result"]]} />
      </Section>
      <Section id="plan.graph.list" title="Runs list" extra={runs.length} open={false}>
        <table className="small">
          <thead><tr><th>Plan</th><th>Run</th><th>State</th><th>Files</th><th>Min</th><th>Started</th><th>From</th></tr></thead>
          <tbody>
            {runs.map((x) => {
              const from = [x.p, ...x.extra].map((e) => fam.nodes.find((y) => y.id === e)).filter((y): y is RadialNode => !!y);
              return (
                <tr key={x.id} data-row={x.id}>
                  <td>{x.letter}</td><td><button className="link" onClick={() => setPick(x.id)}>{runName(x)}</button></td><td>{SAID[x.state]}</td><td>{mark(x)}</td><td>{x.minutes ?? ""}</td><td>{dt(x.at)}</td>
                  <td>{from.map(runName).join(", ")}{!x.sure && from[0]?.kind !== "goal" ? " (by time, not recorded)" : ""}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </Section>
    </>
  );
}
