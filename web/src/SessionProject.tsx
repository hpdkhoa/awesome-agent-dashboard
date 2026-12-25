// A session belongs to a project (the owner, 2026-12-24: "in session list does not have the project display ... I'll
// need it so session belong to a project and in project view I can see which session is running or ran belong to
// it"; the pick "A. Stays "no project", you move it by hand", note "with the option C where no project is default";
// on the preview: "A. Build all 3 screens"). The session list shows each session's project as a chip; a session with
// none carries "no project" and a move list. The Projects page lists every session of a project, 10 a page, the ones
// at work first, with Move on every session no plan decides for, also one started with a project picked (the owner,
// 2026-12-25: "Why I cannot move this run to another project", "fix and push it"). The bridge keeps the link (projects.py: sessionPicks, sessionLinks); the page only reads and asks.
import { useEffect, useLayoutEffect, useRef, useState, type KeyboardEvent } from "react";
import { Popup } from "./Popup";
import { isPlainTab } from "./keyNav";
import { where } from "./fs";
import { usePager, useCommand, type Project } from "./data";
import { useBridges } from "./runTarget";
import { ago } from "./fmt";
import { sendProjects, sessionState, usd2, type ProjectStats, type SessionLink } from "./projectData";

export type MoveTo = (sessionId: string, project: string, title: string) => void;

// The owner's move of a session: one command to the bridge that hosts the database; refused is said in words
export function useMoveSession(projects: readonly Project[] | null | undefined): { move: MoveTo; error: string; moved: Record<string, string> } {
  const bridges = useBridges();
  const [sent, setSent] = useState<{ id: string; what: string } | null>(null);
  const [error, setError] = useState("");
  const [moved, setMoved] = useState<Record<string, string>>({}); // shown at once, before the bridge's count is read
  const cmd = useCommand(sent?.id ?? "");
  const host = (bridges.find((b) => b.online) ?? bridges[0])?.name ?? "";
  const move: MoveTo = (sessionId, project, title) => {
    if (!host) return setError("No bridge is on: the move cannot be sent now.");
    const name = project ? projects?.find((p) => p.id === project)?.name ?? project : "no project";
    const words = `Move session ${title.slice(0, 80) || sessionId.slice(0, 8)} to ${name}`;
    setError("");
    sendProjects(host, "move_session", { project, session: sessionId }, words)
      .then((id) => { setSent({ id, what: words }); setMoved((m) => ({ ...m, [sessionId]: project })); },
        (e) => setError(String((e as { code?: string }).code ?? e)));
  };
  const refused = cmd?.status === "failed" ? `${sent?.what}: refused. ${cmd.error ?? ""}` : "";
  return { move, error: error || refused, moved: refused ? {} : moved };
}

// Tab = pick, Up and Down move and stop at the ends (the owner's key rules for every menu, 2026-12-15 to 2026-12-17)
function menuKeys(e: KeyboardEvent<HTMLElement>) {
  const items = [...e.currentTarget.querySelectorAll<HTMLButtonElement>("[role=menuitem]")];
  const i = items.indexOf(document.activeElement as HTMLButtonElement);
  const go = (by: number) => { e.preventDefault(); items[i < 0 ? 0 : Math.max(0, Math.min(items.length - 1, i + by))]?.focus(); };
  if (isPlainTab(e) && !e.shiftKey) { e.preventDefault(); e.stopPropagation(); (items[i] ?? items[0])?.click(); }
  else if (e.key === "ArrowDown") go(1);
  else if (e.key === "ArrowUp" || (isPlainTab(e) && e.shiftKey)) go(-1);
}

// The move list: every project but the one the session is in, then "No project" for a session that has one.
// label: what the button says; chip: drawn as the "no project" chip of a session row. extra: one more row at the end.
// toNone: the row "No project" is offered (only a move made by hand can be taken back: a session started with a
// project picked keeps that project on the bridge when its hand move is dropped).
export function MoveSession({ projects, current, onMove, label, chip = false, toNone = true, extra }: { projects: readonly Project[]; current: string; onMove: (project: string) => void;
  label: string; chip?: boolean; toNone?: boolean; extra?: { label: string; onClick: () => void } }) {
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLSpanElement>(null), btn = useRef<HTMLButtonElement>(null);
  const menu = useRef<HTMLElement | null>(null);
  // the list is placed from its button's place and kept inside what shows it: the screen, cut down to the nearest
  // box that scrolls (the session list of a wide screen is a popup that scrolls; a Move button sits at the right end
  // of a line on a phone). It stays inside that box in the page, so focus in it never counts as leaving the popup.
  useLayoutEffect(() => {
    const m = menu.current, b = btn.current, o = box.current;
    if (!open || !m || !b || !o) return;
    const pad = 8, see = { left: 0, top: 0, right: window.innerWidth, bottom: window.innerHeight };
    // inside a moved box (the centred popup) a fixed list would be placed and cut by that box: there it is placed in
    // the box that scrolls; anywhere else it is fixed on the screen and uses the whole screen
    let moved = false;
    for (let p = o.parentElement; p && p !== document.documentElement; p = p.parentElement) if (getComputedStyle(p).transform !== "none") moved = true;
    for (let p = moved ? o.parentElement : null; p && p !== document.documentElement; p = p.parentElement) {
      const c = getComputedStyle(p);
      if (!/(auto|scroll)/.test(c.overflowY + c.overflowX)) continue;
      const q = p.getBoundingClientRect();
      see.left = Math.max(see.left, q.left); see.top = Math.max(see.top, q.top);
      see.right = Math.min(see.right, q.right); see.bottom = Math.min(see.bottom, q.bottom);
      break;
    }
    m.style.position = moved ? "absolute" : "fixed";
    m.style.maxWidth = `${Math.max(120, see.right - see.left - 2 * pad)}px`;
    m.style.maxHeight = `${Math.max(120, see.bottom - see.top - 2 * pad)}px`;
    const r = b.getBoundingClientRect(), from = o.getBoundingClientRect(), w = m.offsetWidth, h = m.offsetHeight;
    const left = Math.max(see.left + pad, Math.min(r.left, see.right - w - pad));
    const top = r.bottom + 2 + h <= see.bottom - pad ? r.bottom + 2 : Math.max(see.top + pad, see.bottom - pad - h);
    m.style.left = `${left - (moved ? from.left : 0)}px`;
    m.style.top = `${top - (moved ? from.top : 0)}px`;
    m.style.visibility = "visible";
    // a fixed list no longer sits under its button once the page scrolls: it closes
    const close = (e: Event) => { if (!(e.target instanceof Node && m.contains(e.target))) setOpen(false); };
    window.addEventListener("resize", close);
    if (!moved) window.addEventListener("scroll", close, true);
    return () => { window.removeEventListener("resize", close); window.removeEventListener("scroll", close, true); };
  }, [open]);
  const pick = (go: () => void) => (e: { stopPropagation: () => void }) => { e.stopPropagation(); setOpen(false); go(); };
  return (
    <span className="sp-move" ref={box} onClick={(e) => e.stopPropagation()}>
      <button ref={btn} type="button" className={chip ? "pj-tag pj-none" : "chip"} data-move-session aria-haspopup="menu" aria-expanded={open}
        title="Move this session to a project" onClick={() => setOpen(!open)}>{label}{chip ? " ▾" : ""}</button>
      {open && (
        <Popup as="span" role="menu" className="more-menu sp-menu" label="Move this session to" leave outside="press" within={box} returnTo={btn} quiet boxRef={menu} onClose={() => setOpen(false)}
          onKeyDown={menuKeys}>
          <span className="muted small sp-head">Move this session to</span>
          {projects.filter((p) => p.id !== current).map((p) => <button key={p.id} role="menuitem" data-to={p.id} onClick={pick(() => onMove(p.id))}>{p.name}</button>)}
          {current !== "" && toNone && <button role="menuitem" data-to="" onClick={pick(() => onMove(""))}>No project</button>}
          {extra && <button role="menuitem" className="sp-extra" onClick={pick(extra.onClick)}>{extra.label}</button>}
        </Popup>
      )}
    </span>
  );
}

// The chip on a session row: its project's name (a press opens that project), or "no project" with the move list.
// Nothing while the bridge's count is not read, or comes from a bridge too old to list the links: never a wrong chip.
export function SessionChip({ stats, projects, sessionId, title, moved, onMove, onOpenProject, onOpenFree }: { stats: ProjectStats | null | undefined; projects: readonly Project[] | null | undefined;
  sessionId: string; title: string; moved: Record<string, string>; onMove: MoveTo; onOpenProject: (id: string) => void; onOpenFree: () => void }) {
  if (!stats?.linked || !projects) return null;
  const pj = sessionId in moved ? moved[sessionId] : stats.linked[sessionId] ?? "";
  const project = projects.find((p) => p.id === pj);
  if (project) {
    return (
      <button type="button" className="pj-tag sp-in" data-session-project={project.id} title={`This session belongs to project ${project.name}. Press to open the project.`}
        onClick={(e) => { e.stopPropagation(); onOpenProject(project.id); }}>{project.name}</button>
    );
  }
  return <MoveSession projects={projects} current="" chip label="no project" onMove={(to) => onMove(sessionId, to, title)}
    extra={{ label: "See every session with no project", onClick: onOpenFree }} />;
}

// Every session of one project (project "" = the group "No project"), read 10 at a time when its fold is open:
// at work first, then held, then the newest. total: the bridge's count of them.
export function ProjectSessions({ project, total, projects, onOpenSession, onMove, moved }: { project: string; total: number; projects: readonly Project[];
  onOpenSession?: (id: string) => void; onMove: MoveTo; moved: Record<string, string> }) {
  const pager = usePager<SessionLink>("sessionLinks", "sort", null, true, where("project", "==", project));
  const first = useRef(false);
  useEffect(() => {
    if (first.current) return;
    first.current = true;
    pager.more();
  });
  const rows = pager.rows.filter((s) => !(s.id in moved) || moved[s.id] === project);
  const left = Math.max(0, total - pager.rows.length);
  if (!pager.pages) return <p className="muted small" aria-busy="true" data-sessions={project}>Sessions loading</p>;
  if (!rows.length && pager.done) return <p className="muted small" data-sessions={project}>No session here yet.</p>;
  return (
    <>
      <p className="muted small pj-sub" data-sessions={project}>Sessions ({rows.length} of {total}: at work first, then held, then newest)</p>
      <ul className="pj-tree pj-sessions">
        {rows.map((s) => (
          <li key={s.id} data-session={s.id}>
            <span className={"pj-ph" + (sessionState(s) ? " pj-" + sessionState(s) : " pj-rest")}>{sessionState(s) || "ran"}</span>
            <span className="muted sp-when">{s.lastAt ? ago(s.lastAt + "Z") : ""}</span>
            <span className="pj-id">{s.id.slice(0, 8)}</span>
            {onOpenSession
              ? <button className="link pj-title" title="Open this session on the Sessions tab" onClick={() => onOpenSession(s.id)}>{s.title || "(no title yet)"}</button>
              : <span className="pj-title">{s.title || "(no title yet)"}</span>}
            <span className="muted">· {s.runs} {s.runs === 1 ? "run" : "runs"}{s.runs ? ` · ${usd2(s.costUsd)}` : ""}</span>
            {s.movable && <MoveSession projects={projects} current={project} toNone={s.byHand} label="Move" onMove={(to) => onMove(s.id, to, s.title)} />}
          </li>
        ))}
      </ul>
      {pager.done
        ? <p className="muted small">no older session</p>
        : <button type="button" className="chip sp-more" disabled={pager.loading} onClick={pager.more}>{pager.loading ? "Loading" : `Show 10 more (${left} left)`}</button>}
    </>
  );
}
