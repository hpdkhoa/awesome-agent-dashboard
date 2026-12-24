// Projects above plans, on the page (plan 54825b10 s4; the owner, 2026-12-15: "thêm trang quản lý project"; on the
// preview, 2026-12-16: "Build as shown", "I also want a search and filter box so add it on top"). The bridge owns the
// data (projects.py, bigjob.py): the page reads projects/<id>, settings/projects and bigJobs/<id>, and every press is
// an owner command the bridge runs itself, no Claude run. Done, the command goes; refused, it stays failed with why.
import { useEffect, useState } from "react";
import { collection, doc, onSnapshot, query, setDoc } from "./fs";
import { db } from "./firebase";
import { useActive } from "./pageReads";
import { phaseOf, type Phase } from "./phases";
import type { Plan, Project, ProjectSettings } from "./data";

export const KAI = "kai"; // where every plan and record made before projects lives (projects.py KAI)
export const COST_CAP = 5; // the owner, 2026-12-16: "make 5$ as first cost cap"
export const CONTEXT_LIMIT = 1_000_000; // tokens (bigjob.py CONTEXT_LIMIT); settings/projects.contextLimit overrides

export type { ProjectSettings };
export type ProjectOp = "create" | "rename" | "set_default" | "delete" | "move_plan" | "set_cost_cap" | "move_session" | "add_app" | "remove_app";

const newId = () => crypto.randomUUID().replace(/-/g, "").slice(0, 20);
const send = async (f: Record<string, unknown>) => {
  const id = newId();
  await setDoc(doc(db, "commands", id), { id, status: "new", createdAt: new Date().toISOString(), ...f });
  return id;
};
// The owner's press on the Projects page or the Settings group "Projects and jobs" (runs.py _projects)
export const sendProjects = (machine: string, op: ProjectOp, on: { project?: string; name?: string; planId?: string; value?: number | { kind: string; target: string }; session?: string }, words: string) =>
  send({ action: "projects", machine, op, project: on.project ?? "", name: on.name ?? "", planId: on.planId ?? "", ...(on.session ? { session: on.session } : {}), ...(on.value != null ? { value: on.value } : {}), ownerText: words });
// The owner's Go on (with a new cost cap) or Stop on a big job (runs.py _bigjob_owner)
export const sendBigJob = (machine: string, op: "go_on" | "stop", jobId: string, cap: number | null, words: string) =>
  send({ action: "bigjob", machine, op, jobId, ...(cap != null ? { cap } : {}), ownerText: words });

// A big job (bigjob.py): parts given to fresh sessions or done by the manager itself, under a cost cap
export type PartState = "waiting" | "running" | "done" | "failed" | "asks";
export type BigPart = { id: string; title: string; mode: "self" | "fresh"; state: PartState; files: string[]; estimatePct: number; heavy?: boolean;
  needs: string[]; tries?: number; handoff?: string; costUsd?: number; peakContext?: number | null; why?: string; by?: string };
export type BigJob = { id: string; title: string; planId?: string; project?: string; machine: string; folder?: string; cap: number;
  state: "on" | "asks" | "done" | "stopped"; parts: Record<string, BigPart>; order: string[]; costUsd: number; asks?: string; createdAt: string; updatedAt: string };

export function useBigJobs(on = true): BigJob[] | null {
  const [rows, setRows] = useState<BigJob[] | null>(null);
  const active = useActive();
  useEffect(() => {
    if (!active || !on) return;
    return onSnapshot(query(collection(db, "bigJobs")), (s) => setRows(s.docs.map((d) => d.data() as BigJob)));
  }, [active, on]);
  return rows;
}

// ---- pure parts (tests/projectData.test.ts) ----

export const usd2 = (n: number | null | undefined) => `$${(Number(n) || 0).toFixed(2)}`;
// the project a plan belongs to: its own when that project exists, else the Settings default (projects.py of_plan)
export const projectOf = (p: Pick<Plan, "project">, ids: readonly string[], fallback: string) =>
  p.project && ids.includes(p.project) ? p.project : fallback;
export const defaultOf = (s: ProjectSettings | null | undefined, projects: readonly Project[]) => {
  const d = s?.defaultProject;
  return d && projects.some((p) => p.id === d) ? d : projects.some((p) => p.id === KAI) ? KAI : projects[0]?.id ?? KAI;
};

export type PlanRow = { plan: Plan; phase: Phase; records: number };
export type ProjectGroup = { project: Project; isDefault: boolean; plans: PlanRow[]; records: number };
const timeOf = (v: string | undefined) => (v ? Date.parse(v) || 0 : 0);

// Every project with its plans (newest first) and its KB count. recs: each record's project and plan. A record with no
// project counts for kai, where every old record goes (projects.py of_record); a plan counts once, in one project (wall 1).
export function groupProjects(projects: readonly Project[], plans: readonly Plan[], recs: readonly { project?: string; plan?: string }[], fallback: string): ProjectGroup[] {
  const ids = projects.map((p) => p.id);
  const byPlan = new Map<string, number>(), byProject = new Map<string, number>();
  for (const r of recs) {
    if (r.plan) byPlan.set(r.plan, (byPlan.get(r.plan) ?? 0) + 1);
    const k = r.project || KAI;
    byProject.set(k, (byProject.get(k) ?? 0) + 1);
  }
  return projects.map((project) => ({
    project, isDefault: project.id === fallback, records: byProject.get(project.id) ?? 0,
    plans: plans.filter((p) => projectOf(p, ids, fallback) === project.id)
      .sort((a, b) => timeOf(b.updatedAt) - timeOf(a.updatedAt) || (a.id < b.id ? 1 : -1))
      .map((plan) => ({ plan, phase: phaseOf(plan), records: byPlan.get(plan.id) ?? 0 })),
  }));
}

// The search and filter box (the owner, 2026-12-16: "I also want a search and filter box so add it on top"): the words
// are looked for in a plan's title and id; project and phase narrow the list ("" = every one). A project with no plan
// left stays listed only when nothing is typed and no phase is picked, so an empty project is still there to manage.
export type Filter = { q: string; project: string; phase: Phase | "" };
export function filterGroups(groups: readonly ProjectGroup[], f: Filter): ProjectGroup[] {
  const words = f.q.trim().toLowerCase().split(/\s+/).filter(Boolean);
  const narrowed = words.length > 0 || f.phase !== "";
  return groups.filter((g) => !f.project || g.project.id === f.project).map((g) => ({
    ...g,
    plans: g.plans.filter((r) => (!f.phase || r.phase === f.phase)
      && words.every((w) => r.plan.title.toLowerCase().includes(w) || r.plan.id.toLowerCase().includes(w))),
  })).filter((g) => !narrowed || g.plans.length > 0);
}
export const shownPlans = (groups: readonly ProjectGroup[]) => groups.reduce((n, g) => n + g.plans.length, 0);

// why Delete is refused, as the bridge refuses it (projects.py delete); "" = allowed
export const deleteWhy = (g: ProjectGroup) => (g.isDefault ? "refused: the default" : g.plans.length ? `refused: ${g.plans.length} ${g.plans.length === 1 ? "plan" : "plans"}, move them first` : "");
// a project name as the bridge takes it (projects.py _name, create); "" = fine
export function nameWhy(name: string, projects: readonly Project[], self = ""): string {
  const n = name.split(/\s+/).filter(Boolean).join(" ");
  if (!n) return "A project needs a name.";
  if (n.length > 80) return "A project name is at most 80 characters.";
  if (projects.some((p) => p.id !== self && p.name.toLowerCase() === n.toLowerCase())) return `A project named ${n} exists already.`;
  return "";
}
// the cost cap as the bridge takes it (projects.py set_cost_cap); null = not a cap
export function capOf(text: string): number | null {
  const v = Number(String(text).trim().replace(/^\$/, ""));
  return String(text).trim() && Number.isFinite(v) && v > 0 && v <= 1000 ? Math.round(v * 100) / 100 : null;
}

// One part's lines on the big job card, as the approved preview words them
export const partMode = (p: BigPart, limit = CONTEXT_LIMIT) =>
  p.mode === "self" ? `self (est. ${Math.round(p.estimatePct)}%${p.peakContext != null ? `, peak ${Math.round((p.peakContext / limit) * 100)}%` : ""})` : "fresh";
export function partState(p: BigPart, job: BigJob): string {
  const file = (p.handoff ?? "").split(/[\\/]/).pop();
  if (p.state === "done") return file ? `done · handoff ${file}` : "done";
  if (p.state === "running") {
    const beside = job.order.filter((i) => i !== p.id && job.parts[i]?.state === "running");
    return beside.length ? `running beside ${beside.join(", ")} (no shared file)` : "running";
  }
  if (p.state === "waiting") {
    const open = p.needs.filter((n) => job.parts[n]?.state !== "done");
    return open.length ? `waits for ${open.join(", ")}` : "waits";
  }
  return `${p.state}${p.why ? `: ${p.why}` : ""}${p.tries ? ` (${p.tries} ${p.tries === 1 ? "try" : "tries"})` : ""}`;
}
export const jobParts = (j: BigJob): BigPart[] => (j.order ?? Object.keys(j.parts ?? {})).map((i) => j.parts[i]).filter(Boolean);
// newest first; the jobs that go on or ask stay on top
export const sortJobs = (jobs: readonly BigJob[]) => [...jobs].sort((a, b) =>
  Number(b.state === "on" || b.state === "asks") - Number(a.state === "on" || a.state === "asks") || timeOf(b.createdAt) - timeOf(a.createdAt));

// What runs in each project (the owner, 2026-12-22, on the flow rating's fix B: "do B C F fixes"): the bridge counts
// each project's sessions, runs and cost once (projects.py stats, record projectStats/now); the page reads that one
// record while the Projects tab is open. free: the runs of sessions with no plan and no project.
export type SessionStat = { id: string; title: string; runs: number; costUsd: number; running: number; held: number; lastAt: string };
// all: every session of the project, of any age (a bridge older than 2026-12-24 sends none)
export type ProjectStat = { sessions: number; runs: number; costUsd: number; running: number; held: number; lastAt: string; top: SessionStat[]; all?: number };
// One session's link (projects.py sessionLinks): its project ("" = none), its numbers of every age, its state now.
// sort: at work first, then held, then newest. movable: no plan decides its project. byHand: the owner moved it.
export type SessionLink = SessionStat & { project: string; sort: string; movable: boolean; byHand: boolean };
export type ProjectStats = { at: string; days: number; projects: Record<string, ProjectStat>; free: ProjectStat; linked?: Record<string, string> };
// a session with no plan and no project (the owner, 2026-12-22: "A. Keep the group, add a link on each free session").
// false while the counts are not read, or come from a bridge too old to list the linked sessions: never a wrong chip
export const isFree = (stats: ProjectStats | null | undefined, sessionId: string) => !!stats?.linked && !(sessionId in stats.linked);
export const FREE_SECTION = "projects.free"; // the fold of the group "No project" on the Projects page
// undefined: not read yet; null: the bridge has written none (its code is older than this page)
export function useProjectStats(on = true): ProjectStats | null | undefined {
  const [got, setGot] = useState<ProjectStats | null | undefined>(undefined);
  const active = useActive();
  useEffect(() => {
    if (!active || !on) return;
    return onSnapshot(doc(db, "projectStats", "now"), (s) => setGot((s.data() as ProjectStats) ?? null));
  }, [active, on]);
  return got;
}
const many = (n: number, one: string) => `${n.toLocaleString("en-US")} ${one}${n === 1 ? "" : "s"}`;
// one project's numbers as words: "12 sessions · 85 runs · $123.45 in 30 days · 2 running now · 1 held"
export const statLine = (s: ProjectStat, days: number) =>
  [many(s.sessions, "session"), many(s.runs, "run"), `${usd2(s.costUsd)} in ${days} days`, `${s.running} running now`, ...(s.held ? [`${s.held} held`] : [])].join(" · ");
// a session's state word: at work now, held (waiting or paused), or "" when it rests
export const sessionState = (s: Pick<SessionStat, "running" | "held">) => (s.running ? "running" : s.held ? "held" : "");
