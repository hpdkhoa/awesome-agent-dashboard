// The Projects tab (plan 54825b10 s4; the owner, 2026-12-15: "thêm trang quản lý project"; on the preview, 2026-12-16:
// "Build as shown", "I also want a search and filter box so add it on top"): every project folds open to its plans and
// its KB count; make, rename, set the default, delete, move a plan (its KB records follow it). The bridge does every
// change (projects.py through an owner command); the page only reads. Lists are plain text lines, as Linux `ls`.
import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { ListFilter, typedInto, useListFilter } from "./ListFilter";
import { passes, wordsOf } from "./filter";
import { namesOf, planRowFields } from "./filterFields";
import { ProjectSessions, useMoveSession } from "./SessionProject";
import { Section } from "./Section";
import { collection, onSnapshot, projectCounts, query } from "./fs";
import { db } from "./firebase";
import { useActive } from "./pageReads";
import { useCommand, useProjectSettings, type Plan, type Project } from "./data";
import { useKept } from "./kept";
import { useBridges } from "./runTarget";
import { FREE_SECTION, defaultOf, deleteWhy, groupProjects, inUse, nameWhy, sendProjects, sessionState, shownPlans, statLine, usd2, useProjectStats, type ProjectGroup, type ProjectOp, type ProjectStat, type ProjectStats } from "./projectData";
import { ago, cutAt, nf } from "./fmt";
import { HALL, HallApps, ProjectApps, type AppCheck, type AppPress } from "./ProjectApps";

export type ProjectsData = { projects: Project[] | null; plans: Plan[] | null };
// read only while the Projects tab is open: every project and every plan (a project lists all its plans, not the newest ten)
export function useProjectsData(on: boolean): ProjectsData {
  const [projects, setProjects] = useState<Project[] | null>(null);
  const [plans, setPlans] = useState<Plan[] | null>(null);
  const active = useActive();
  useEffect(() => {
    if (!active || !on) return;
    const a = onSnapshot(query(collection(db, "projects")), (s) => setProjects(s.docs.map((d) => d.data() as Project)));
    const b = onSnapshot(query(collection(db, "plans")), (s) => setPlans(s.docs.map((d) => d.data() as Plan)));
    return () => { a(); b(); };
  }, [active, on]);
  return { projects, plans };
}

type Recs = readonly { project?: string; plan?: string }[] | null;
function useGroups(d: ProjectsData, recs: Recs) {
  const settings = useProjectSettings();
  return useMemo(() => {
    if (!d.projects || !d.plans) return null;
    const projects = [...d.projects].sort((a, b) => a.name.localeCompare(b.name));
    const fallback = defaultOf(settings, projects);
    return { projects, fallback, groups: groupProjects(projects, d.plans, recs ?? [], fallback)// the default first, then the built-in projects (the owner, 2026-12-24: "3 created project at begin"), then the rest by name, the archived ones last
      .sort((a, b) => Number(!!a.project.archivedAt) - Number(!!b.project.archivedAt) || Number(b.isDefault) - Number(a.isDefault) || Number(!!b.project.builtIn) - Number(!!a.project.builtIn)) };
  }, [d.projects, d.plans, recs, settings]);
}

// The left panel: the projects as rows; a press shows that project alone (the same pick as the filter box)
export function ProjectsSide({ data, recs, picked, onPick }: { data: ProjectsData; recs: Recs; picked: string; onPick: (id: string) => void }) {
  const g = useGroups(data, recs);
  if (!g) return <ul className="list"><li className="muted row" aria-busy="true">Loading projects</li></ul>;
  return (
    <ul className="list">
      <li className={picked === "" ? "row on" : "row"} onClick={() => onPick("")}>
        <div className="grow"><div className="title">All projects</div><div className="muted small">{countWords(g.projects)} · {shownPlans(g.groups)} plans</div></div>
      </li>
      {g.groups.map((x) => (
        <li key={x.project.id} className={picked === x.project.id ? "row on" : "row"} onClick={() => onPick(x.project.id)}>
          <div className="grow">
            <div className="title">{x.project.name}{x.isDefault && <span className="pj-def"> (default)</span>}{x.project.builtIn && <span className="muted"> (built in)</span>}{x.project.archivedAt && <span className="muted"> (archived)</span>}</div>
            <div className="muted small">{x.plans.length} plans{recs ? ` · ${nf(x.records)} records` : ""}</div>
          </div>
        </li>
      ))}
    </ul>
  );
}

const countWords = (projects: readonly Project[]) => {
  const n = inUse(projects).length, put = projects.length - n;
  return `${n} ${n === 1 ? "project" : "projects"}${put ? ` · ${put} archived` : ""}`;
};

type Press = (op: ProjectOp, on: { project?: string; name?: string; plan?: Plan; value?: { kind: string; target: string } }, words: string) => void;

export function ProjectsView({ data, recs, picked, onPick, onStart, onOpenSession, onCheck }: { data: ProjectsData; recs: Recs; picked: string; onPick: (id: string) => void;
  onStart?: (project: string) => void; onOpenSession?: (id: string) => void; onCheck?: AppCheck }) {
  const g = useGroups(data, recs);
  const stats = useProjectStats(true);
  const bridges = useBridges();
  const [sent, setSent] = useState<{ id: string; what: string } | null>(null);
  const [error, setError] = useState("");
  const cmd = useCommand(sent?.id ?? "");
  const host = (bridges.find((b) => b.online) ?? bridges[0])?.name ?? "";
  const press: Press = (op, on, words) => {
    const machine = on.plan?.machine || host;
    if (!machine) return setError("No bridge is on: the change cannot be sent now.");
    setError("");
    sendProjects(machine, op, { project: on.project, name: on.name, planId: on.plan?.id, value: on.value }, words)
      .then((id) => setSent({ id, what: words }), (e) => setError(String((e as { code?: string }).code ?? e)));
  };
  const mover = useMoveSession(g?.projects);
  if (!g) return <div><h1>Projects</h1><p className="muted" aria-busy="true">Loading projects</p></div>;
  const refused = cmd?.status === "failed" ? `${sent?.what}: refused. ${cmd.error ?? ""}` : "";
  // every session of a project, 10 a page (the owner, 2026-12-24): drawn only by a bridge that counts them all
  const sessions = (project: string, total: number) =>
    <ProjectSessions key={project + ":" + total} project={project} total={total} projects={g.projects} onOpenSession={onOpenSession} onMove={mover.move} moved={mover.moved} />;
  return <ProjectsBody groups={g.groups} projects={g.projects} recsLoaded={!!recs} picked={picked} onPick={onPick} press={press} error={error || refused || mover.error}
    stats={stats} onStart={onStart} onOpenSession={onOpenSession} sessions={sessions} onCheck={onCheck} />;
}

// The drawn page, from plain values (tests/projectCards.test.ts)
// stats: what runs in each project (the owner, 2026-12-22, fix B): undefined while it is read, null when the bridge
// has counted none yet. onStart: Start here. onOpenSession: a press on a session line opens it on the Sessions tab.
export function ProjectsBody({ groups, projects, recsLoaded, picked, onPick, press, error, stats, onStart, onOpenSession, sessions, onCheck }: {
  groups: ProjectGroup[]; projects: Project[]; recsLoaded: boolean; picked: string; onPick: (id: string) => void; press: Press; error?: string;
  stats?: ProjectStats | null; onStart?: (project: string) => void; onOpenSession?: (id: string) => void; sessions?: SessionList; onCheck?: AppCheck;
}) {
  const [name, setName, nameSent] = useKept("projects.new");
  const [q, setQ] = useState("");
  const [nameError, setNameError] = useState("");
  // The list filter (the owner, 2026-12-28; it takes the place of the two one-value selects): many projects, phases and
  // states at once. One project ticked alone is the page's picked project, as a press on a project row or chip was.
  const lf = useListFilter("projects");
  const fields = useMemo(() => planRowFields(namesOf(projects, []), (p) => groups.find((g) => g.plans.some((r) => r.plan.id === p.id))?.project.id ?? ""), [projects, groups]);
  const rows = useMemo(() => groups.flatMap((g) => g.plans), [groups]);
  const pj = lf.picks.project, single = pj && pj.inc.length === 1 && !pj.exc.length ? pj.inc[0] : "";
  const was = useRef(picked);
  useEffect(() => { // a project picked outside (a row of the side list, a session's chip) is the filter's one project
    const before = was.current;
    was.current = picked;
    if (picked && picked !== single) lf.setPicks({ ...lf.picks, project: { inc: [picked], exc: [] } });
    else if (!picked && before && single === before) { const { project: _gone, ...rest } = lf.picks; lf.setPicks(rest); }
  }, [picked]); // eslint-disable-line react-hooks/exhaustive-deps
  const mounted = useRef(false);
  useEffect(() => { // the filter's project picks decide the page's picked project: one ticked alone is it, else none
    const first = !mounted.current;
    mounted.current = true;
    if (first && picked) return; // the page opened on a project picked outside: the effect above gives it to the filter
    const target = single && projects.some((p) => p.id === single) ? single : "";
    if (target !== picked) onPick(target);
  }, [JSON.stringify(pj ?? null)]); // eslint-disable-line react-hooks/exhaustive-deps
  const words = wordsOf(q, fields);
  const narrowed = words.length > 0 || Object.keys(lf.picks).some((k) => k !== "project");
  const inProject = (id: string) => !pj || ((!pj.inc.length || pj.inc.includes(id)) && !pj.exc.includes(id));
  const shown = groups.filter((g) => inProject(g.project.id)).map((g) => ({
    ...g, plans: g.plans.filter((r) => passes(r, fields, lf.picks) && words.every((w) => r.plan.title.toLowerCase().includes(w) || r.plan.id.toLowerCase().includes(w))),
  })).filter((g) => !narrowed || g.plans.length > 0);
  const total = shownPlans(groups), left = shownPlans(shown);
  const make = () => {
    const why = nameWhy(name, projects);
    if (why) return setNameError(why);
    setNameError("");
    press("create", { name: name.trim() }, `New project ${name.trim()}`);
    nameSent();
    setName("");
  };
  const fold = (g: ProjectGroup) => (
    <Section key={g.project.id + (narrowed ? ":found" : "")} id={"projects." + g.project.id} open={g.isDefault} main={narrowed}
      title={<span className={g.isDefault ? "pj-def" : undefined}>{g.project.name}{g.isDefault ? " (default)" : ""}{g.project.builtIn ? " (built in)" : ""}</span>}
      extra={`${g.plans.length} ${narrowed ? "found" : g.plans.length === 1 ? "plan" : "plans"}${allOf(stats?.projects[g.project.id])} · ${recsLoaded ? `${nf(g.records)} records` : "records loading"}${headStat(stats?.projects[g.project.id])}`}>
      <ProjectCard g={g} projects={projects} recsLoaded={recsLoaded} press={press} stat={stats === undefined ? undefined : stats?.projects[g.project.id] ?? null} days={stats?.days ?? 30}
        onStart={g.project.archivedAt ? undefined : onStart} onOpenSession={onOpenSession} sessions={sessions} onCheck={g.project.archivedAt ? undefined : onCheck} />
    </Section>
  );
  const put = shown.filter((g) => g.project.archivedAt);
  return (
    <div className="pj" data-projects>
      <h1>Projects</h1>
      <p className="muted small">{countWords(projects)} · {total} plans.<span className="guide"> A plan belongs to one project; a project has its own KB records.</span></p>
      <div className="pj-bar" role="search">
        <input type="search" className="pj-find" value={q} onChange={(e) => setQ(typedInto(lf, fields, rows)(e.target.value))} placeholder="Search plans by title or id" aria-label="Search plans by title or id" />
        <span className="stat" data-shown>{left} of {total} plans</span>
        {(narrowed || lf.active) && <button className="chip" onClick={() => { setQ(""); lf.setPicks({}); onPick(""); }}>Clear</button>}
      </div>
      <ListFilter f={lf} fields={fields} rows={rows} what="plans" q={q} onQ={setQ} count={false} />
      <div className="pj-bar">
        <input type="text" value={name} onChange={(e) => { setName(e.target.value); setNameError(""); }} placeholder="New project name" aria-label="New project name"
          onKeyDown={(e) => { if (e.key === "Enter") make(); }} />
        <button className="chip primary" onClick={make}>+ New project</button>
        {nameError && <span className="bad small" role="alert">{nameError}</span>}
      </div>
      {error && <p className="bad small" role="alert" data-refused>{error}</p>}
      {shown.length === 0 && <p className="muted">No plan matches. Clear the search to see every project.</p>}
      {shown.filter((g) => !g.project.archivedAt).map(fold)}
      {/* the sessions with no plan and no project, under the last project; hidden while a search or a project pick narrows the page */}
      {stats && !narrowed && !pj && (stats.free.runs > 0 || (stats.free.all ?? 0) > 0) && (
        <Section id={FREE_SECTION} title="No project" extra={`${nf(stats.free.all ?? stats.free.sessions)} ${(stats.free.all ?? stats.free.sessions) === 1 ? "session" : "sessions"}${headStat(stats.free)}`}>
          <div data-project-free>
            <p className="muted small guide">Sessions started with no plan and no project. Their runs read the default project's KB. Move puts a session into a project.</p>
            <StatBlock stat={stats.free} days={stats.days} onOpenSession={onOpenSession} list={sessions && stats.free.all != null ? sessions("", stats.free.all) : undefined} />
          </div>
        </Section>
      )}
      {put.length > 0 && (
        <Section key={"archived" + (narrowed || pj ? ":found" : "")} id="projects.archived" title="Archived" extra={`${put.length} ${put.length === 1 ? "project" : "projects"}`} open={false} main={narrowed || !!pj}>
          <p className="muted small guide">Put away: no house in the Office and not in any list you pick a project from. Plans, sessions and records stay as they are; Unarchive brings the project back.</p>
          {put.map(fold)}
        </Section>
      )}
    </div>
  );
}

// The chip on a free session: "no project"; a press opens the group "No project" on the Projects page
export function NoProjectChip({ onOpen }: { onOpen?: () => void }) {
  return (
    <button type="button" className="pj-tag pj-none" data-no-project title="This session has no plan and no project. Press to see every such session on the Projects page."
      onClick={(e) => { e.stopPropagation(); onOpen?.(); }}>no project</button>
  );
}

// on a fold's header: only what is at work now and the cost, so the header stays one short line
// every session of one project, drawn by the page that holds the data (ProjectsView); total: the bridge's count
type SessionList = (project: string, total: number) => ReactNode;
const allOf = (s?: ProjectStat) => (s?.all != null ? ` · ${nf(s.all)} ${s.all === 1 ? "session" : "sessions"}` : "");
const headStat = (s?: ProjectStat) => (s ? `${s.running ? ` · ${s.running} running` : ""}${s.held ? ` · ${s.held} held` : ""} · ${usd2(s.costUsd)}` : "");

// Everything of one project, by the bridge's project key (lookup.py: a record's own project, else its plan's, else its
// session's). The owner, 2026-12-24: "the project key display page is project page". One line of the kinds he works
// with, then every kind folded, as plain lines. Counted when the card opens; nothing is shown while no box can count.
const KINDS: [string, string, string][] = [["plans", "plan", "plans"], ["planVersions", "plan version", "plan versions"], ["planSteps", "step report", "step reports"],
  ["inbox", "inbox item", "inbox items"], ["commands", "run", "runs"], ["sessions", "session", "sessions"], ["records", "KB record", "KB records"]];
function EverythingLine({ project }: { project: string }) {
  const [by, setBy] = useState<Record<string, number> | null | undefined>(undefined);
  const active = useActive();
  useEffect(() => {
    if (!active) return;
    let gone = false;
    projectCounts(project).then((r) => { if (!gone) setBy(r); }, () => { if (!gone) setBy(null); });
    return () => { gone = true; };
  }, [project, active]);
  if (!by) return null;
  const all = Object.entries(by).sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]));
  const total = all.reduce((a, [, n]) => a + n, 0);
  const named = new Set(KINDS.map((k) => k[0]));
  const other = all.filter(([k]) => !named.has(k));
  const otherN = other.reduce((a, [, n]) => a + n, 0);
  const main = KINDS.filter(([k]) => by[k]).map(([k, one, many]) => `${nf(by[k])} ${by[k] === 1 ? one : many}`);
  // the line Everything here is the first line of the fold Every kind (the owner, 2026-12-28: "the text in all area I see mostly no need display so first is optimize it"; his pick on the preview: "A. Build all as shown")
  const line = (
    <p className="small pj-stat" data-project-all={total}>
      Everything here: {nf(total)} {total === 1 ? "record" : "records"}{main.length ? " · " + main.join(" · ") : ""}{otherN ? ` · ${nf(otherN)} other` : ""}
    </p>
  );
  return (
    <>
      {all.length === 0 && line}
      {all.length > 0 && (
        <Section id={`projects.kinds.${project}`} title="Every kind" extra={`${all.length}`} open={false}>
          {line}
          <ul className="pj-tree" data-project-kinds={all.length}>
            {all.map(([k, n]) => <li key={k}><span className="pj-id">{nf(n)}</span><span className="pj-title">{k}</span></li>)}
          </ul>
        </Section>
      )}
    </>
  );
}

// One project's runs: the line of numbers, then its sessions as plain lines (state, when, title, runs, cost)
// list: every session of the project, 10 a page (it replaces the short list of the newest ones)
function StatBlock({ stat, days, onOpenSession, list }: { stat: ProjectStat | null | undefined; days: number; onOpenSession?: (id: string) => void; list?: ReactNode }) {
  if (stat === undefined) return <p className="muted small" aria-busy="true" data-stat>Sessions and runs loading</p>;
  if (stat === null) return <p className="muted small" data-stat>Sessions and runs are not counted yet: press Update on the bridge in the Resource manager.</p>;
  return (
    <>
      <p className="small pj-stat" data-stat>{statLine(stat, days)}{stat.lastAt ? ` · last run ${ago(stat.lastAt + "Z")}` : ""}</p>
      {list}
      {!list && stat.top.length > 0 && (
        <>
          <p className="muted small pj-sub">Sessions{stat.sessions > stat.top.length ? ` (${stat.top.length} of ${stat.sessions})` : ""}</p>
          <ul className="pj-tree pj-sessions">
            {stat.top.map((s) => (
              <li key={s.id} data-session={s.id}>
                <span className={"pj-ph" + (sessionState(s) ? " pj-" + sessionState(s) : " pj-rest")}>{sessionState(s) || ago(s.lastAt + "Z")}</span>
                {onOpenSession
                  ? <button className="link pj-title" title={`${s.title || "(no title yet)"} · ${s.id.slice(0, 8)} · press to open this session on the Sessions tab`} onClick={() => onOpenSession(s.id)}>{cutAt(s.title || "(no title yet)", 60)}</button>
                  : <span className="pj-title" title={`${s.title} · ${s.id.slice(0, 8)}`}>{cutAt(s.title || "(no title yet)", 60)}</span>}
                <span className="muted">· {s.runs} {s.runs === 1 ? "run" : "runs"} · {usd2(s.costUsd)}</span>
              </li>
            ))}
          </ul>
        </>
      )}
    </>
  );
}

function ProjectCard({ g, projects, recsLoaded, press, stat, days = 30, onStart, onOpenSession, sessions, onCheck }: { g: ProjectGroup; projects: Project[]; recsLoaded: boolean; press: Press;
  stat?: ProjectStat | null; days?: number; onStart?: (project: string) => void; onOpenSession?: (id: string) => void; sessions?: SessionList; onCheck?: AppCheck }) {
  const [renaming, setRenaming] = useState(false);
  const [name, setName] = useState(g.project.name);
  const [moving, setMoving] = useState("");
  const others = inUse(projects).filter((p) => p.id !== g.project.id);
  const [to, setTo] = useState("");
  const target = others.some((p) => p.id === to) ? to : others[0]?.id ?? "";
  // a built-in project is locked (the owner, 2026-12-24: "A. Locked"): no Rename, no Set default, Delete off
  const builtIn = !!g.project.builtIn, archived = !!g.project.archivedAt;
  const why = builtIn ? "built in: never deleted" : deleteWhy(g);
  const appPress: AppPress = (op, p, app, value) => press(op, { project: p.id, name: app, value }, op === "add_app" ? `Add app ${app} to project ${p.name}` : `Remove app ${app} from project ${p.name}`);
  const renameWhy = renaming ? nameWhy(name, projects, g.project.id) : "";
  const rename = () => {
    if (renameWhy) return;
    if (name.trim() !== g.project.name) press("rename", { project: g.project.id, name: name.trim() }, `Rename project ${g.project.name} to ${name.trim()}`);
    setRenaming(false);
  };
  return (
    <div data-project={g.project.id}>
      <div className="pj-bar">
        {onStart && <button className="chip primary" data-start-here title={`Start a session or a plan in project ${g.project.name}`} onClick={() => onStart(g.project.id)}>Start here</button>}
        {archived && <button className="chip primary" onClick={() => press("unarchive", { project: g.project.id }, `Unarchive project ${g.project.name}`)}>Unarchive</button>}
        {!g.isDefault && !builtIn && !archived && <button className="chip" onClick={() => press("set_default", { project: g.project.id }, `Set default project ${g.project.name}`)}>Set default</button>}
        {renaming ? (
          <>
            <input type="text" value={name} autoFocus aria-label={`New name for ${g.project.name}`} onChange={(e) => setName(e.target.value)}
              onKeyDown={(e) => { if (e.key === "Enter") rename(); if (e.key === "Escape") setRenaming(false); }} />
            <button className="chip primary" disabled={!!renameWhy} onClick={rename}>Save name</button>
            <button className="chip" onClick={() => setRenaming(false)}>Cancel</button>
            {renameWhy && <span className="bad small" role="alert">{renameWhy}</span>}
          </>
        ) : !builtIn && <button className="chip" onClick={() => { setName(g.project.name); setRenaming(true); }}>Rename</button>}
        {!g.isDefault && !builtIn && !archived && (
          <button className="chip" title="Take it out of the Office and out of every project list. Nothing is deleted; Unarchive brings it back."
            onClick={() => press("archive", { project: g.project.id }, `Archive project ${g.project.name}`)}>Archive</button>
        )}
        <button className="chip pj-del" disabled={!!why} onClick={() => press("delete", { project: g.project.id }, `Delete project ${g.project.name}`)}>
          Delete{why ? ` (${why})` : " (empty: allowed)"}
        </button>
        {g.isDefault && <span className="muted small guide">a new plan with no project goes here</span>}
      </div>
      {g.project.id === HALL ? <HallApps projects={inUse(projects)} onCheck={onCheck} /> : !builtIn && <ProjectApps project={g.project} press={appPress} onCheck={onCheck} />}
      <EverythingLine project={g.project.id} />
      <StatBlock stat={stat} days={days} onOpenSession={onOpenSession} list={sessions && stat?.all != null ? sessions(g.project.id, stat.all) : undefined} />
      {g.plans.length === 0 && <p className="muted small">No plans here.<span className="guide"> Move on a plan moves it here, and its KB records follow it.</span></p>}
      {g.plans.length > 0 && <p className="muted small pj-sub">Plans</p>}
      <ul className="pj-tree">
        {g.plans.map((r) => (
          <li key={r.plan.id} data-plan={r.plan.id}>
            <span className="pj-ph">{r.phase}</span>
            <span className="pj-id">{r.plan.id.slice(0, 8)}</span>
            <span className="pj-title" title={r.plan.title}>{cutAt(r.plan.title, 60)}</span>
            <span className="muted">· {recsLoaded ? `${nf(r.records)} records` : "records loading"}</span>
            {moving === r.plan.id ? (
              <span className="pj-move">
                <select value={target} onChange={(e) => setTo(e.target.value)} aria-label={`Move ${r.plan.title} to`}>
                  {others.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
                </select>
                <button className="chip primary" onClick={() => {
                  press("move_plan", { project: target, plan: r.plan }, `Move plan ${r.plan.id.slice(0, 8)} to project ${others.find((p) => p.id === target)?.name ?? target}`);
                  setMoving("");
                }}>Move here</button>
                <button className="chip" onClick={() => setMoving("")}>Cancel</button>
                <span className="muted small">its KB records follow it</span>
              </span>
            ) : (
              <button className="chip" disabled={!others.length} title={others.length ? "Move this plan to another project; its KB records follow it" : "Make another project first"}
                onClick={() => setMoving(r.plan.id)}>Move</button>
            )}
          </li>
        ))}
      </ul>
    </div>
  );
}
