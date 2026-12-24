import { describe, expect, it } from "vitest";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { ProjectsBody } from "../web/src/Projects";
import { ProjectsAndJobsBody } from "../web/src/ProjectSettings";
import { BigJobsBody } from "../web/src/BigJobs";
import { groupProjects, type BigJob } from "../web/src/projectData";
import { rowsFor, viewOf } from "../web/src/views";
import { TAB_NAME } from "../web/src/Settings";
import type { Plan, Project } from "../web/src/data";

// Plan 54825b10 s4, the approved preview (the owner, 2026-12-16: "Build as shown", "I also want a search and filter box
// so add it on top"): the Projects tab, the Settings group "Projects and jobs", the big job card on Runs.
const projects: Project[] = [{ id: "kai", name: "kai" }, { id: "choinao", name: "ChoiNao" }];
const plans = [
  { id: "0fc31c73aaaa", title: "Office warm theme for senior viewers", project: "kai", machine: "PC", updatedAt: "2026-12-16" },
  { id: "54825b100d79", title: "Project layer + manager session", project: "kai", phase: "build", machine: "PC", updatedAt: "2026-12-15" },
] as Plan[];
const groups = groupProjects(projects, plans, [{ project: "kai", plan: "0fc31c73aaaa" }], "kai");
const page = (recsLoaded = true) => renderToStaticMarkup(createElement(ProjectsBody, { groups, projects, recsLoaded, picked: "", onPick: () => undefined, press: () => undefined }));

describe("the Projects tab", () => {
  const html = page();
  it("has the search and filter box on top, before the first project", () => {
    expect(html).toContain('placeholder="Search plans by title or id"');
    expect(html).toContain('aria-label="Filter by project"');
    expect(html).toContain('aria-label="Filter by phase"');
    expect(html.indexOf('role="search"')).toBeLessThan(html.indexOf("data-project="));
    expect(html).toContain("2 of 2 plans");
  });
  it("has New project", () => {
    expect(html).toContain('placeholder="New project name"');
    expect(html).toContain("+ New project");
  });
  it("draws one fold per project with its counts on the header; the default open, the rest folded", () => {
    expect(html).toContain("kai (default)");
    expect(html).toContain("2 plans · 1 records");
    expect(html).toContain("0 plans · 0 records");
    // the open default project also draws its own fold "Apps with UI", folded (the owner, 2026-12-24)
    expect([...html.matchAll(/aria-expanded="(true|false)"/g)].map((m) => m[1])).toEqual(["true", "false", "false"]);
  });
  it("lists each plan as a line: phase, short id, title, its KB count, Move", () => {
    const row = html.split("<li ").find((x) => x.startsWith('data-plan="54825b100d79"')) ?? "";
    for (const word of ["build", "54825b10", "Project layer + manager session", "0 records", "Move"]) expect(row).toContain(word);
  });
  it("refuses Delete on the default and says why; Rename is there; the default has no Set default", () => {
    const kai = html.split('data-project="kai"')[1].split("<ul")[0];
    expect(kai).toMatch(/<button[^>]*disabled=""[^>]*>Delete \(refused: the default\)/);
    expect(kai).toContain("Rename");
    expect(kai).not.toContain("Set default");
  });
  it("never cuts a title with dots", () => {
    expect(html).not.toMatch(/…|\.\.\./);
  });
  it("says the counts are still loading instead of 0", () => {
    expect(page(false)).toContain("records loading");
    expect(page(false)).not.toContain("0 records");
  });
});

describe("Settings, group Projects and jobs", () => {
  const draw = (settings: { defaultProject?: string; costCap?: number } | null) =>
    renderToStaticMarkup(createElement(ProjectsAndJobsBody, { projects, settings, press: () => undefined }));
  it("shows the default project and the cost cap, $5 first", () => {
    const html = draw(null);
    expect(html).toContain("Default project");
    expect(html).toContain("Cost cap per big job");
    expect(html).toContain('value="5.00"');
    expect(html).toContain("now $5.00");
    expect(html).toMatch(/<option value="kai" selected="">kai<\/option>/);
  });
  it("shows the bridge's saved values", () => {
    const html = draw({ defaultProject: "choinao", costCap: 12.5 });
    expect(html).toContain('value="12.50"');
    expect(html).toMatch(/<option value="choinao" selected="">ChoiNao<\/option>/);
  });
});

describe("the tab list", () => {
  it("lists Projects in Agent governor, before Records, and finds it by search in Personal", () => {
    const agent = rowsFor("agent", "").map((r) => r.label);
    expect(agent.indexOf("Projects")).toBe(agent.indexOf("Records") - 1);
    expect(rowsFor("personal", "").some((r) => r.id === "projects")).toBe(false);
    expect(rowsFor("personal", "proj")).toEqual([{ id: "projects", label: "Projects", mark: "Agent governor" }]);
    expect(viewOf("projects", "personal")).toBe("agent");
    expect(TAB_NAME.projects).toBe("Projects");
  });
});

describe("the big job card on Runs", () => {
  const job: BigJob = {
    id: "j1", title: "Build s4", planId: "54825b100d7940bd8d2f", machine: "PC", cap: 5, state: "on", costUsd: 1.24, createdAt: "2026-12-16T03:00:00Z", updatedAt: "2026-12-16T03:10:00Z",
    order: ["a", "b", "c"],
    parts: {
      a: { id: "a", title: "bridge model", mode: "fresh", state: "done", files: ["bridge/agent_bridge/projects.py"], estimatePct: 30, needs: [], handoff: "K:/data/bigjobs/j1/a.md", costUsd: 0.84 },
      b: { id: "b", title: "tests", mode: "fresh", state: "running", files: ["bridge/tests/test_projects.py"], estimatePct: 20, needs: [], costUsd: 0.4 },
      c: { id: "c", title: "report", mode: "self", state: "waiting", files: ["report.md"], estimatePct: 20, needs: ["a", "b"], peakContext: 180000 },
    },
  };
  const draw = (jobs: BigJob[] | null) => renderToStaticMarkup(createElement(BigJobsBody, { jobs, press: () => undefined }));
  it("draws a row per part: mode, files, state, cost", () => {
    const html = draw([job]);
    expect([...html.matchAll(/data-part="([a-z])"/g)].map((m) => m[1])).toEqual(["a", "b", "c"]);
    for (const word of ["a: bridge model", "fresh", "bridge/agent_bridge/projects.py", "done · handoff a.md", "$0.84", "self (est. 20%, peak 18%)", "waits for b", "running"]) expect(html).toContain(word);
  });
  it("shows the job's cost of its cap and Stop while it goes on", () => {
    const html = draw([job]);
    expect(html).toContain("$1.24 of $5.00");
    expect(html).toContain(">Stop<");
    expect(html).not.toContain(">Go on<");
  });
  it("at the cap shows why it asks, with Go on (new cap) and Stop", () => {
    const html = draw([{ ...job, state: "asks", asks: "cost cap: $5.02 of $5.00 spent", costUsd: 5.02 }]);
    expect(html).toContain("cost cap: $5.02 of $5.00 spent");
    expect(html).toContain(">Go on<");
    expect(html).toContain('value="10.00"');
    expect(html).toContain(">Stop<");
  });
  it("a job that is done or stopped has no buttons and starts folded", () => {
    const html = draw([{ ...job, state: "done" }]);
    expect(html).not.toContain(">Stop<");
    expect(html.split('aria-expanded="')[2].startsWith("false")).toBe(true);
  });
  it("says loading before the jobs are read, and none when there are none", () => {
    expect(draw(null)).toContain("loading");
    expect(draw(null)).not.toContain("None yet");
    expect(draw([])).toContain("None yet");
  });
});

// The flow rating's fix B (the owner, 2026-12-22: "do B C F fixes"): each project shows its sessions, live runs and
// cost, with Start here; the sessions with no project have their own group.
import { statLine, sessionState, type ProjectStats } from "../web/src/projectData";

describe("what runs in each project", () => {
  const stats: ProjectStats = {
    at: "2026-12-22T03:00:00+00:00", days: 30,
    projects: {
      kai: { sessions: 12, runs: 85, costUsd: 123.456, running: 2, held: 1, lastAt: "2026-12-22T02:59:00",
        top: [{ id: "aaaaaaaa-1111", title: "Office town: grown streets", runs: 9, costUsd: 14.2, running: 1, held: 0, lastAt: "2026-12-22T02:59:00" },
          { id: "bbbbbbbb-2222", title: "", runs: 1, costUsd: 0.5, running: 0, held: 1, lastAt: "2026-12-21T10:00:00" }] },
      choinao: { sessions: 0, runs: 0, costUsd: 0, running: 0, held: 0, lastAt: "", top: [] },
    },
    free: { sessions: 3, runs: 7, costUsd: 9.5, running: 0, held: 0, lastAt: "2026-12-21T00:00:00", top: [{ id: "cccccccc-3333", title: "what is the progress of my slash?", runs: 7, costUsd: 9.5, running: 0, held: 0, lastAt: "2026-12-21T00:00:00" }] },
  };
  const draw = (s: ProjectStats | null | undefined, on = true) => renderToStaticMarkup(createElement(ProjectsBody, { groups, projects, recsLoaded: true, picked: "", onPick: () => undefined, press: () => undefined,
    stats: s, ...(on ? { onStart: () => undefined, onOpenSession: () => undefined } : {}) }));
  const html = draw(stats);
  it("says a project's numbers in words", () => {
    expect(statLine(stats.projects.kai, 30)).toBe("12 sessions · 85 runs · $123.46 in 30 days · 2 running now · 1 held");
    expect(statLine(stats.projects.choinao, 30)).toBe("0 sessions · 0 runs · $0.00 in 30 days · 0 running now");
    expect(html).toContain("12 sessions · 85 runs · $123.46 in 30 days · 2 running now · 1 held · last run");
  });
  it("puts what is at work and the cost on the fold's header", () => {
    expect(html).toContain("2 plans · 1 records · 2 running · 1 held · $123.46");
    expect(html).toContain("0 plans · 0 records · $0.00");
  });
  it("lists the sessions as lines: state, short id, title as a button, runs, cost", () => {
    const row = html.split("<li ").find((x) => x.startsWith('data-session="aaaaaaaa-1111"')) ?? "";
    for (const word of ["running", "aaaaaaaa", "<button", "Office town: grown streets", "9 runs", "$14.20"]) expect(row).toContain(word);
    const held = html.split("<li ").find((x) => x.startsWith('data-session="bbbbbbbb-2222"')) ?? "";
    for (const word of ["held", "(no title yet)", "1 run ", "$0.50"]) expect(held).toContain(word);
    expect(sessionState({ running: 0, held: 0 })).toBe("");
    expect(html).toContain("Sessions (2 of 12: at work first, then newest)");
  });
  it("has Start here on a project's card (a folded project draws none)", () => {
    expect([...html.matchAll(/data-start-here/g)].length).toBe(1);
    expect(html.split('data-project="kai"')[1]).toContain("Start here");
    expect(draw(stats, false)).not.toContain("data-start-here");
  });
  it("shows the sessions with no project in their own group, after the projects", () => {
    expect(html.indexOf("data-project-free")).toBeGreaterThan(html.lastIndexOf('data-project="'));
    const free = html.split("data-project-free")[1];
    for (const word of ["no plan and no project", "3 sessions · 7 runs · $9.50 in 30 days · 0 running now", "what is the progress of my slash?"]) expect(free).toContain(word);
    expect(draw({ ...stats, free: { ...stats.free, runs: 0, sessions: 0, top: [] } })).not.toContain("data-project-free");
  });
  it("says loading before the counts are read, and says so when the bridge has counted none", () => {
    expect(draw(undefined)).toContain("Sessions and runs loading");
    expect(draw(undefined)).not.toContain("0 sessions");
    expect(draw(null)).toContain("not counted yet");
  });
});

// The owner, 2026-12-22: "A. Keep the group, add a link on each free session".
import { isFree, FREE_SECTION } from "../web/src/projectData";
import { NoProjectChip } from "../web/src/Projects";

describe("the no project chip on a free session", () => {
  const stats = { at: "", days: 30, projects: {}, free: { sessions: 1, runs: 1, costUsd: 0, running: 0, held: 0, lastAt: "", top: [] }, linked: { s7: "kai" } } as ProjectStats;
  it("marks only a session with no project, and nothing before the counts are read or from an old bridge", () => {
    expect(isFree(stats, "s6")).toBe(true);
    expect(isFree(stats, "s7")).toBe(false);
    expect(isFree(undefined, "s6")).toBe(false);
    expect(isFree(null, "s6")).toBe(false);
    expect(isFree({ ...stats, linked: undefined }, "s6")).toBe(false);
  });
  it("is a button that says no project and names where it leads", () => {
    const html = renderToStaticMarkup(createElement(NoProjectChip, {}));
    expect(html).toMatch(/^<button[^>]*data-no-project[^>]*>no project<\/button>$/);
    expect(html).toContain("Projects page");
    expect(FREE_SECTION).toBe("projects.free");
  });
});

// The UI/UX Hall (the owner, 2026-12-24: "3 created project at begin: core (default), report, UI/UX Hall"; picks
// "A. Build as shown, Check included", "A. Locked"): a built-in project is marked and stands under the default one;
// a project's apps with a UI are a fold with the count and the names on its header; a check is written for the Start box.
describe("the UI/UX Hall on the Projects tab", async () => {
  const { appState, checkPrompt } = await import("../web/src/ProjectApps");
  const app = { name: "Dashboard", kind: "url" as const, target: "https://agent.500kv.co", walls: 6, taps: 80, checkedAt: "2026-12-24T10:00:00+00:00" };
  const ps: Project[] = [{ id: "kai", name: "kai", apps: [app] }, { id: "zeta", name: "Zeta" }, { id: "ui-ux-hall", name: "UI/UX Hall", builtIn: true }];
  const gs = groupProjects(ps, [], [], "kai").sort((a, b) => Number(b.isDefault) - Number(a.isDefault) || Number(!!b.project.builtIn) - Number(!!a.project.builtIn));
  const html = renderToStaticMarkup(createElement(ProjectsBody, { groups: gs, projects: ps, recsLoaded: true, picked: "", onPick: () => undefined, press: () => undefined }));
  it("marks the built-in project and lists it before the other projects", () => {
    expect(html).toContain("UI/UX Hall (built in)");
    expect(html.indexOf("UI/UX Hall (built in)")).toBeLessThan(html.lastIndexOf("Zeta"));
  });
  it("shows a project's apps as a fold with the count and the names", () => {
    expect(html).toContain("Apps with UI");
    expect(html).toContain("1 · Dashboard");
  });
  it("names an app's state from its measure", () => {
    expect(appState(app)[0]).toBe("6 wall fails");
    expect(appState({ ...app, walls: 1 })[0]).toBe("1 wall fail");
    expect(appState({ ...app, walls: 0 })[0]).toBe("clear");
    expect(appState({ name: "x", kind: "file", target: "K:/x.html" })[0]).toBe("not measured");
  });
  it("writes a check that names the app, where it opens and the result call", () => {
    const text = checkPrompt(ps[0], app);
    for (const part of ['"Dashboard"', '"kai"', "https://agent.500kv.co", 'ux_app_result(app="Dashboard"', "no fix before the owner's OK"]) expect(text).toContain(part);
  });
});
