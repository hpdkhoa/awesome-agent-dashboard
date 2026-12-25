// A project's apps with a UI, and the UI/UX Hall project's list of every such app. The owner, 2026-12-24: "the UI/UX
// Hall working unit is the individual app/project which has UI UX, even the dashboard still count as one"; accepted:
// he marks the apps (name plus how to open it); an app with no measure shows "not measured" ("A. Waiting mats by the
// door"); on the preview: "A. Build as shown, Check included". The bridge keeps the list on the project
// (projects.py add_app, remove_app) and a check run writes its measure on the row (inbox tool ux_app_result).
import { useState } from "react";
import { Section } from "./Section";
import type { Project, UiApp } from "./data";

export const HALL = "ui-ux-hall";
const KIND = { url: "URL", file: "File", build: "Build" } as const;
export const appState = (a: UiApp): [string, string] =>
  a.walls == null ? ["not measured", "ux-none"] : a.walls > 0 ? [`${a.walls} wall ${a.walls === 1 ? "fail" : "fails"}`, "ux-fail"] : ["clear", "ux-clear"];
const rank = (a: UiApp) => (a.walls == null ? 1 : a.walls > 0 ? 0 : 2);

// What a check run is told. It works inside the app's project; a Build app has no measure yet, so it has no Check.
export const checkPrompt = (project: Project, a: UiApp) =>
  `UI/UX Hall check of the app "${a.name}" of project "${project.name}".\n` +
  `It opens as a ${KIND[a.kind]}: ${a.target}\n\n` +
  `1. Use the ui-ux checker (the ui-ux skill and the uxlab tools). Call rules first.\n` +
  `2. Measure it at desktop and at 390 px: ${a.kind === "url" ? "measure_page on the address (measure_tabs when it is the dashboard)" : "measure_file on the file"}.\n` +
  `3. Count the wall fails over every page and both sizes, and the tap targets under 24 px.\n` +
  `4. Write the result on the app's row: ux_app_result(app="${a.name}", walls=<count>, taps=<count>, note=<the worst fail in one line>, by="W1=<count> W2=<count> W3=<count> W4=<count>").\n` +
  `5. Report the fails ranked, each with its picture and numbers. Propose fixes as before and after pictures; build no fix before the owner's OK.`;

export type AppPress = (op: "add_app" | "remove_app", project: Project, name: string, app?: { kind: UiApp["kind"]; target: string }) => void;
export type AppCheck = (project: Project, app: UiApp) => void;

function AppRow({ a, project, shown, onRemove, onCheck }: { a: UiApp; project: Project; shown?: boolean; onRemove?: () => void; onCheck?: AppCheck }) {
  const [label, cls] = appState(a);
  return (
    <li data-ux-app={a.name} title={a.note || undefined}>
      <span className={"pj-ph ux-state " + cls}>{label}</span>
      <span className="pj-title">{shown ? project.name + " / " : ""}{a.name}</span>
      <span className="muted">· {KIND[a.kind]} {a.target}</span>
      {a.taps != null && <span className="muted">· {a.taps} small tap {a.taps === 1 ? "target" : "targets"}</span>}
      <span className="muted">· {a.checkedAt ? "checked " + a.checkedAt.slice(0, 10) : "never checked"}</span>
      {onCheck && a.kind !== "build" && (
        <button className="chip primary" data-ux-check title={`Opens the Start box on project ${project.name} with the check of ${a.name} written; you pick the box and the model, then Start`}
          onClick={() => onCheck(project, a)}>Check</button>
      )}
      {a.kind === "build" && <span className="muted">· no measure of a build yet</span>}
      {onRemove && <button className="chip" onClick={onRemove}>Remove</button>}
    </li>
  );
}

// On every project card: its apps, folded, with the count and the names on the header
export function ProjectApps({ project, press, onCheck }: { project: Project; press: AppPress; onCheck?: AppCheck }) {
  const apps = project.apps ?? [];
  const [name, setName] = useState("");
  const [kind, setKind] = useState<UiApp["kind"]>("url");
  const [target, setTarget] = useState("");
  const [why, setWhy] = useState("");
  const add = () => {
    const n = name.trim(), t = target.trim();
    if (!n) return setWhy("Write the app's name.");
    if (!t) return setWhy("Write where it opens.");
    if (kind === "url" && !/^https?:\/\//.test(t)) return setWhy("A URL starts with http:// or https://.");
    if (apps.some((a) => a.name.toLowerCase() === n.toLowerCase())) return setWhy(`This project has an app named ${n} already.`);
    setWhy("");
    press("add_app", project, n, { kind, target: t });
    setName("");
    setTarget("");
  };
  return (
    <Section id={"projects.apps." + project.id} title="Apps with UI" extra={apps.length ? `${apps.length} · ${apps.map((a) => a.name).join(", ")}` : "0"} open={false}>
      <div data-ux-apps={apps.length}>
        <p className="muted small">An app listed here gets an avatar in the UI/UX Hall, and the tower's beam stops on this project's house.</p>
        {apps.length === 0 && <p className="muted small">No app marked. This project has no avatar in the hall.</p>}
        <ul className="pj-tree">{apps.map((a) => <AppRow key={a.name} a={a} project={project} onCheck={onCheck} onRemove={() => press("remove_app", project, a.name)} />)}</ul>
        <div className="pj-bar">
          <input type="text" value={name} onChange={(e) => { setName(e.target.value); setWhy(""); }} placeholder="App name" aria-label="App name" />
          <select value={kind} onChange={(e) => setKind(e.target.value as UiApp["kind"])} aria-label="How to open it">
            <option value="url">URL</option>
            <option value="file">File</option>
            <option value="build">Build</option>
          </select>
          <input type="text" value={target} onChange={(e) => { setTarget(e.target.value); setWhy(""); }} onKeyDown={(e) => { if (e.key === "Enter") add(); }}
            placeholder={kind === "url" ? "https://" : kind === "file" ? "Full path of the page file" : "Folder and build command"} aria-label="Where it opens" />
          <button className="chip primary" onClick={add}>+ Add app</button>
          {why && <span className="bad small" role="alert">{why}</span>}
        </div>
      </div>
    </Section>
  );
}

// On the UI/UX Hall project card: every marked app of every project, wall fails first
export function HallApps({ projects, onCheck }: { projects: Project[]; onCheck?: AppCheck }) {
  const rows = projects.flatMap((p) => (p.apps ?? []).map((a) => ({ a, p }))).sort((x, y) => rank(x.a) - rank(y.a) || x.a.name.localeCompare(y.a.name));
  const none = projects.filter((p) => !p.builtIn && !(p.apps ?? []).length);
  const fails = rows.filter((r) => (r.a.walls ?? 0) > 0).length, waiting = rows.filter((r) => r.a.walls == null).length;
  return (
    <div data-ux-hall={rows.length}>
      <p className="small pj-stat">
        In the hall: {rows.length} {rows.length === 1 ? "app" : "apps"} · {fails} with wall fails · {waiting} not measured · {rows.length - fails - waiting} clear
      </p>
      <p className="muted small">A check works on 1 app, inside that app's own project. It proposes fixes with before and after pictures; no fix is built before your OK.</p>
      <ul className="pj-tree">{rows.map((r) => <AppRow key={r.p.id + ":" + r.a.name} a={r.a} project={r.p} shown onCheck={onCheck} />)}</ul>
      {none.length > 0 && <p className="muted small" data-ux-none={none.length}>No app marked yet ({none.length}): {none.map((p) => p.name).join(", ")}</p>}
    </div>
  );
}
