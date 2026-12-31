// Demo data: Sample or Live (the owner, 2026-12-31, question "Demo data": "C. Switch for both"; Sample first). While the
// Office demo plays with Sample on, the Office reads its records with made-up names, so a guest or a recording sees no
// project, plan, step, session or card name of the owner. The names are swapped in the records themselves (not on the
// screen), so every short form the Office makes from a name (the 3 key words of a tag) comes from the sample name too.
// Outside the demo, or with Live, nothing changes.
import { useEffect, useState } from "react";
import { onDemo } from "./officeDemo";
import type { Plan, PlanStep, Project, Session } from "./data";
import type { ProjectStatus } from "./ProjectReport";

export type DemoData = "sample" | "live";
const KEY = "aad.office.demodata";
const EVENT = "aad:demo-data";
export function demoData(): DemoData { try { return localStorage.getItem(KEY) === "live" ? "live" : "sample"; } catch { return "sample"; } }
export function setDemoData(d: DemoData) { try { localStorage.setItem(KEY, d); } catch { /* no storage */ } window.dispatchEvent(new Event(EVENT)); }
export function useDemoData(): DemoData {
  const [d, setD] = useState(demoData);
  useEffect(() => { const on = () => setD(demoData()); window.addEventListener(EVENT, on); return () => window.removeEventListener(EVENT, on); }, []);
  return d;
}

let sampleNow = false;
/** true while the demo plays with Sample data */
export const demoSample = () => sampleNow;
/** the hook the Office reads: true while the demo plays (or waits on its end card) with Sample data */
export function useDemoSample(): boolean {
  const d = useDemoData(), [on, setOn] = useState(false);
  useEffect(() => onDemo((s) => setOn(s.on)), []);
  sampleNow = on && d === "sample";
  return sampleNow;
}

const PROJECTS = ["Harbor Shop", "Orbit Game", "Atlas Docs", "Nimbus App", "Cedar Bank", "Pixel Arcade", "Summit Tower", "Delta Rail", "Lumen Lab", "Ember Fort",
  "Coral Chat", "Maple Maps", "Quartz Pay", "Willow School", "Falcon Fleet", "Juniper Health"];
const PLANS = ["Checkout page", "Login flow", "Search box", "Price table", "Map view", "Chat panel", "Report export", "Night theme", "Phone layout", "Speed pass",
  "Order history", "Help center", "Sign up form", "Photo upload", "Team roles", "Weekly email"];
const name = (list: string[], i: number) => list[i % list.length] + (i >= list.length ? " " + (Math.floor(i / list.length) + 1) : "");
/** one fixed sample name per id: by the id's place in the sorted list, so every run and every view gives the same name */
function namer(ids: string[], list: string[]) { const m = new Map([...new Set(ids)].sort().map((id, i) => [id, name(list, i)])); return (id: string) => m.get(id) ?? name(list, 0); }

/** built-in projects (the UI/UX Hall) keep their names: they are the dashboard's own parts, not the owner's work */
export function maskProjects(p: Project[]): Project[] { const own = p.filter((x) => !x.builtIn), n = namer(own.map((x) => x.id), PROJECTS);
  return p.map((x) => (x.builtIn ? x : { ...x, name: n(x.id), apps: x.apps?.map((a, i) => ({ ...a, name: n(x.id) + (i ? " " + (i + 1) : "") + " app" })) })); }
export function maskPlans(p: Plan[]): Plan[] { const n = namer(p.map((x) => x.id), PLANS); return p.map((x) => ({ ...x, title: n(x.id), firstTitle: undefined })); }
export function maskSteps(s: PlanStep[]): PlanStep[] { return s.map((x, i) => ({ ...x, title: "Step " + (i % 12 + 1) })); }
export function maskSessions(s: Session[]): Session[] { const ids = [...s.map((x) => x.id)].sort(); return s.map((x) => ({ ...x, title: "Task " + (ids.indexOf(x.id) + 1) })); }
/** the Total report's records (TotalReport.tsx), each text a sample */
export function maskStatuses(list: ProjectStatus[]): ProjectStatus[] {
  const pn = namer(list.map((x) => x.project), PROJECTS), pl = namer(list.flatMap((x) => x.plans.map((y) => y.id)), PLANS);
  return list.map((x) => ({ ...x, name: pn(x.project),
    plans: x.plans.map((y) => ({ ...y, title: pl(y.id), steps: y.steps.map((s, i) => ({ ...s, title: "Step " + (i + 1), does: "" })),
      live: y.live.map((l) => ({ ...l, now: "working on a step" })), waits: y.waits.map((w, i) => ({ ...w, title: "Card " + (i + 1) })) })),
    live: x.live.map((l) => ({ ...l, now: "working on a step" })), waits: x.waits.map((w, i) => ({ ...w, title: "Card " + (i + 1) })),
    newest: x.newest ? { ...x.newest, title: "The newest result card" } : null,
    report: x.report ? { ...x.report, text: "Done: the sample steps of this project.\nOpen: the next sample step." } : null }));
}
