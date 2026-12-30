// The project's report in the Report hall: a tap on a project's name opens it, no ask needed (the owner, 2026-12-27:
// "I want the project avatar has their report with latest status display without need to ask, leader is used as another
// automation case"; "C. Both"; "I need simplicity and clean view, also the highlight for each part is not clear and I'll
// need the background fit with the office style and color"; "if in a project I use multi agent and work on multi plan
// with multi steps then how this report will show?"; on the full flow preview avatar-report/preview-v3.html: "ok good
// build and push it now").
// Levels: Project (Now, Plans, Newest card, Report) -> Plan (Now, Waits for you, Steps) -> Step (Does, its card). Each
// part has its own head and colour band. The live part is the bridge's projectStatus (projects.status), read on open and
// every 30 s while open; the written Report comes in the same answer, written by the bridge from the data and the run log
// with no run (projects.direct_report; the owner, 2026-12-29: "no run sub agent for all plans ... the rest read from log,
// data and then report directly"; before, a reporter run per project per hour). Cards are the Inbox card itself, office mode, with its buttons.
import { useEffect, useState } from "react";
import { Popup } from "./Popup";
import { doc, onSnapshot, projectStatus } from "./fs";
import { InboxView } from "./Inbox";
import { Md } from "./Markdown";
import { ago } from "./fmt";
import type { InboxItem } from "./data";

type Step = { id: string; title: string; does: string; state: string; runs: number; card: string | null };
type PlanS = { id: string; title: string; phase: string; updated: string; steps: Step[]; agents: Record<string, number>; runs: number;
  live: { id: string; step: string; now: string }[]; waits: { id: string; kind: string; title: string; step: string }[] };
type Report = { cid?: string; at?: string; text?: string; costUsd?: number; model?: string; auto?: boolean };
export type ProjectStatus = { project: string; name: string; at: string; plans: PlanS[]; runs24: Record<string, number>;
  live: { id: string; plan: string; now: string }[]; waits: { id: string; kind: string; title: string; plan: string }[];
  newest: { id: string; title: string; at: string; status: string } | null; report: Report | null };

const REFRESH_MS = 30_000;
const cnt = (steps: Step[], st: string) => steps.filter((s) => s.state === st).length;
const agentsText = (a: Record<string, number>) => Object.entries(a).sort().map(([k, v]) => `${v} ${k}`).join(" · ");
const stateWord = (s: string) => (s === "now" ? "current" : s);

/** The reporter's lines, sorted by the word each starts with ("Waits for you:", "Open:", "Done:", "Note:"); no line is dropped. */
export function reportGroups(text: string): [string, string[]][] {
  const g: Record<string, string[]> = { "Waits for you": [], Open: [], Done: [], Notes: [] };
  for (const raw of text.split("\n")) {
    const s = raw.trim().replace(/^[-*]\s+/, "");
    if (!s) continue;
    const m = s.match(/^(Waits for you|Waits for the owner|Open|Done|Note|Notes)\s*:\s*(.*)$/i);
    if (m) { const k = /^wait/i.test(m[1]) ? "Waits for you" : /^open/i.test(m[1]) ? "Open" : /^done/i.test(m[1]) ? "Done" : "Notes"; g[k].push(m[2]); }
    else if (/^[0-9a-f]{7}\b/.test(s)) g.Done.push(s);
    else g.Notes.push(s);
  }
  return Object.entries(g).filter(([, v]) => v.length);
}

function useCard(id: string | null | undefined): InboxItem | null | undefined {
  const [it, setIt] = useState<InboxItem | null | undefined>(undefined);
  useEffect(() => { setIt(undefined); if (!id) return; return onSnapshot(doc(null, "inbox", id), (s) => setIt((s.data() as InboxItem | undefined) ? { ...(s.data() as InboxItem), id } : null)); }, [id]);
  return it;
}
function Card({ id, onOpen }: { id: string; onOpen?: (id: string) => void }) {
  const it = useCard(id);
  if (it === undefined) return <p className="pr-none">Reading the card</p>;
  if (!it) return <p className="pr-none">The card is gone</p>;
  return <div className="ow-panel pr-card"><InboxView item={it} items={[it]} office={{ onOpen: onOpen ? () => onOpen(id) : undefined }} /></div>;
}
const Tile = ({ n, label, cls = "" }: { n: number | string; label: string; cls?: string }) => <div className={"pr-tile " + cls}><b>{n}</b><span>{label}</span></div>;
const Bar = ({ steps }: { steps: Step[] }) => { const n = steps.length || 1;
  return <span className="pr-bar">{([["d", "done"], ["f", "failed"], ["n", "now"]] as const).map(([c, s]) => <i key={c} className={c} style={{ width: `${(cnt(steps, s) / n) * 100}%` }} />)}</span>; };

/** Every project's numbers added up, and the projects in the order to read them: at work, then waiting for you, then the newest work. */
export function overallOf(all: ProjectStatus[]) {
  const steps = all.flatMap((p) => p.plans.flatMap((x) => x.steps)), at = (p: ProjectStatus) => p.plans.reduce((m, x) => (x.updated > m ? x.updated : m), p.newest?.at ?? "");
  return { plans: all.reduce((n, p) => n + p.plans.length, 0), steps: steps.length, done: cnt(steps, "done"),
    rows: [...all].sort((a, b) => (b.live.length - a.live.length) || (b.waits.length - a.waits.length) || at(b).localeCompare(at(a))) };
}
// each project's last answer, and whether the whole list is open: kept while a project's report is open over the overall one, and when one read fails
const seen: Record<string, ProjectStatus> = {};
let listOpen = false;
/** The Report leader's own numbers: all projects together, then a row per project that opens its report. The same read as a
 *  project's report, one per project; running, failed and waiting are the dock's counts, so work outside a project is in them. */
export function OverallReport({ projects, running, failed, waits, onReport }: { projects: string[]; running: number; failed: number; waits: number; onReport: (id: string) => void }) {
  const [lost, setLost] = useState<number>(), [all, setAll] = useState(listOpen), key = projects.join();
  useEffect(() => {
    let live = true, t: ReturnType<typeof setTimeout>;
    const read = async () => { // the next pass starts after this one ended, so a slow bridge never gets two at once
      const r = await Promise.all(key.split(",").filter(Boolean).map((id) => projectStatus<ProjectStatus>(id).then((s) => { if (s) seen[id] = s; return !!s; }, () => false)));
      if (live) { setLost(r.filter((ok) => !ok).length); t = setTimeout(read, REFRESH_MS); } };
    read(); return () => { live = false; clearTimeout(t); };
  }, [key]);
  const ok = projects.flatMap((id) => seen[id] ?? []), o = ok.length && (lost !== undefined || ok.length === projects.length) ? overallOf(ok) : null;
  return <>
    <div className="pr-part pr-now"><h4>All projects <em>{projects.length}</em></h4><div className="pr-tiles">
      <Tile n={o ? o.plans : "–"} label="plans" /><Tile n={o?.steps ? `${o.done}/${o.steps}` : "–"} label="steps done" />
      <Tile n={running} label="running" cls={running ? "now" : ""} /><Tile n={failed} label="failed 24 h" cls={failed ? "bad" : ""} />
      <Tile n={waits} label="waiting for you" cls={waits ? "wait" : ""} /></div>
      {!o && lost === undefined && <p className="pr-none">Reading the projects</p>}
      {!!lost && <p className="pr-none">{o ? `${lost} of ${projects.length} projects did not answer now; plans and steps show their last numbers, if any.` : "No bridge answered. The report needs the bridge on."}</p>}</div>
    {o && <div className="pr-part pr-plan"><h4>Projects <em>at work first, then waiting, then newest</em></h4>
      {(all ? o.rows : o.rows.slice(0, 3)).map((p) => { const steps = p.plans.flatMap((x) => x.steps), bad = p.runs24.failed ?? 0; return (
        <button key={p.project} className="pr-prow" data-project={p.project} onClick={() => onReport(p.project)}>
          <span className="pr-pt"><b>{p.name}</b></span><span className="pr-num">{steps.length ? `${cnt(steps, "done")}/${steps.length}` : "no steps"}</span>
          <span className="pr-m">{steps.length > 0 && <Bar steps={steps} />}<span>{p.plans.length} plan{p.plans.length === 1 ? "" : "s"}</span>{p.live.length > 0 && <span className="pr-at">● {p.live.length} running</span>}
            {bad > 0 && <span className="bad">{bad} failed</span>}{p.waits.length > 0 && <span className="pr-wb">{p.waits.length} waiting for you</span>}</span></button>); })}
      {o.rows.length > 3 && <button className="pr-more" onClick={() => setAll(listOpen = !all)}>{all ? "Fewer" : `All ${o.rows.length} projects`}</button>}</div>}
  </>;
}

export function ProjectReport({ project, onClose, onWalk, onOpenItem }: { project: string; onClose: () => void; onWalk?: (id: string) => void; onOpenItem?: (id: string) => void }) {
  const [st, setSt] = useState<ProjectStatus | null | undefined>(undefined);
  const [nav, setNav] = useState<{ plan?: string; step?: string }>({});
  const [all, setAll] = useState(false), [open, setOpen] = useState(false);
  useEffect(() => {
    let live = true; setSt(undefined); setNav({}); setAll(false); setOpen(false);
    const read = () => projectStatus<ProjectStatus>(project).then((r) => live && setSt(r), () => live && setSt((x) => x ?? null));
    read(); const t = setInterval(read, REFRESH_MS); return () => { live = false; clearInterval(t); };
  }, [project]);
  const head = (title: string, sub: React.ReactNode, back?: () => void) => (
    <div className="pr-head">{back && <button className="oo-b oo-st" onClick={back}>‹ Back</button>}
      <div className="pr-t"><b>{title}</b><small>{sub}</small></div>
      {!back && onWalk && <button className="oo-b oo-st" title="Walk into the project's house" onClick={() => onWalk(project)}>Go to its house</button>}
      <button className="oo-x" aria-label="Close" title="Close (Esc)" onClick={onClose}>✕</button></div>);
  let body: React.ReactNode;
  if (st === undefined) body = <>{head("Report", "reading")}<p className="pr-none">Reading the project</p></>;
  else if (!st) body = <>{head("Report", "")}<p className="pr-none">No bridge answered. The report needs the bridge on.</p></>;
  else {
    const plan = st.plans.find((p) => p.id === nav.plan), step = plan?.steps.find((s) => s.id === nav.step);
    if (plan && step) body = <>
      {head(`${step.id} · ${step.title}`, <><span className={"pr-chip " + step.state}>{stateWord(step.state)}</span>{plan.title}</>, () => setNav({ plan: plan.id }))}
      <div className="pr-part pr-plan"><h4>Does</h4><p className="pr-p">{step.does || "–"}</p></div>
      <div className="pr-part pr-cardp"><h4>Its card</h4>{step.card ? <Card id={step.card} onOpen={onOpenItem} /> : <p className="pr-none">no result card yet</p>}</div></>;
    else if (plan) {
      const ord: Record<string, number> = { now: 0, failed: 1, todo: 2, done: 3 };
      const n = Object.values(plan.agents).reduce((a, b) => a + b, 0), f = cnt(plan.steps, "failed");
      body = <>
        {head(plan.title, <><span className={"pr-chip " + plan.phase}>{plan.phase}</span>plan of {st.name}</>, () => setNav({}))}
        <div className="pr-part pr-now"><h4>Now</h4><div className="pr-tiles">
          <Tile n={`${cnt(plan.steps, "done")}/${plan.steps.length}`} label="steps done" /><Tile n={plan.live.length} label="running" cls={plan.live.length ? "now" : ""} />
          <Tile n={f} label="failed" cls={f ? "bad" : ""} /><Tile n={n} label="agents" /><Tile n={plan.waits.length} label="waiting for you" cls={plan.waits.length ? "wait" : ""} /></div>
          <p className="pr-none">{agentsText(plan.agents) || "no agent yet"} · {plan.runs} runs</p>
          {plan.live.length > 0 && <ul>{plan.live.map((l) => <li key={l.id}><b>{l.step}</b> {l.now || "at work"}</li>)}</ul>}</div>
        {plan.waits.length > 0 && <div className="pr-part pr-wait"><h4>Waits for you</h4>{plan.waits.map((w) => <Card key={w.id} id={w.id} onOpen={onOpenItem} />)}</div>}
        <div className="pr-part pr-plan"><h4>Steps <em>{plan.steps.length} · current, failed, to do, done</em></h4>
          {[...plan.steps].sort((a, b) => (ord[a.state] ?? 2) - (ord[b.state] ?? 2)).map((s) => (
            <button key={s.id} className="pr-srow" data-step={s.id} onClick={() => setNav({ plan: plan.id, step: s.id })}><span className={"pr-dot " + s.state} />
              <span className="pr-sid">{s.id}</span><span className="pr-st">{s.title}</span><span className="pr-r">{stateWord(s.state)}{s.runs ? ` · ${s.runs} runs` : ""}</span></button>))}</div></>;
    } else {
      const steps = st.plans.flatMap((p) => p.steps), failed = st.runs24.failed ?? 0;
      const order = [...st.plans].sort((a, b) => (b.live.length - a.live.length) || (b.waits.length - a.waits.length) || b.updated.localeCompare(a.updated));
      const shown = all ? order : order.slice(0, 5), rep = st.report;
      body = <>
        {head(st.name, "project report")}
        <div className="pr-part pr-now"><h4>Now</h4><div className="pr-tiles">
          <Tile n={st.plans.length} label="plans" /><Tile n={steps.length ? `${cnt(steps, "done")}/${steps.length}` : "–"} label="steps done" />
          <Tile n={st.live.length} label="running" cls={st.live.length ? "now" : ""} /><Tile n={failed} label="failed 24 h" cls={failed ? "bad" : ""} />
          <Tile n={st.waits.length} label="waiting for you" cls={st.waits.length ? "wait" : ""} /></div>
          {st.waits.length > 0 && <ul>{st.waits.map((w) => <li key={w.id}>{w.title}</li>)}</ul>}</div>
        {st.plans.length > 0 && <div className="pr-part pr-plan"><h4>Plans <em>{st.plans.length} · at work first, then waiting, then newest</em></h4>
          {shown.map((p) => (
            <button key={p.id} className="pr-prow" data-plan={p.id} onClick={() => setNav({ plan: p.id })}>
              <span className="pr-pt"><span className={"pr-chip " + p.phase}>{p.phase}</span><b>{p.title}</b></span><span className="pr-num">{cnt(p.steps, "done")}/{p.steps.length}</span>
              <span className="pr-m"><Bar steps={p.steps} /><span>{agentsText(p.agents)}</span>{p.live.length > 0 && <span className="pr-at">● {p.live.length} running</span>}
                {p.waits.length > 0 && <span className="pr-wb">{p.waits.length} waiting for you</span>}</span></button>))}
          {st.plans.length > 5 && <button className="pr-more" onClick={() => setAll(!all)}>{all ? "Fewer" : `All ${st.plans.length} plans`}</button>}</div>}
        <div className="pr-part pr-cardp"><h4>Newest card</h4>{st.newest ? <>
          <div className="pr-line"><div><b>{st.newest.title}</b><em>{ago(st.newest.at)} · {st.newest.status}</em></div>
            <button className="oo-b oo-st" aria-expanded={open} onClick={() => setOpen(!open)}>{open ? "Hide the card" : "Read the card"}</button></div>
          {open && <Card id={st.newest.id} onOpen={onOpenItem} />}</> : <p className="pr-none">none yet</p>}</div>
        <div className="pr-part pr-rep"><h4>Report{rep?.at && <em>{ago(rep.at)}{rep.costUsd ? ` · $${rep.costUsd.toFixed(2)}` : ""}</em>}</h4>
          {rep?.text ? reportGroups(rep.text).map(([k, v]) => (
            <details key={k} open={k === "Waits for you"}><summary>{k} <i>{v.length}</i></summary><Md text={v.map((x) => "- " + x).join("\n")} /></details>))
            : <p className="pr-none">none yet: made when this project's next run ends</p>}</div></>;
    }
  }
  return <Popup className="oo-panel oo-start oo-ask pr-panel" label={`Report of ${st?.name ?? "the project"}`} focus="box" onClose={onClose}>{body}</Popup>;
}
