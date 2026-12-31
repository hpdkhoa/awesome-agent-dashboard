// The bar at the bottom of a wide page and the two panels over it; they took the place of the right column.
// Resource manager: each box, its bridge and its runs: what they use now, Stop, Restart, Update, and the rest of a bridge
// in its Details (Health.tsx). The numbers come with the page's own ping of each bridge (useBridges: every 20 s, every 5 s
// while the panel is open; bridge resources.py usage). Usage: the page's spend and usage sections (children).
// 900 px and narrower there is no bar: the ⋯ menu opens the panels.
import { useEffect, useRef, useState, type ReactNode } from "react";
import type { Job, Run } from "./data";
import { stopRun } from "./data";
import type { Box } from "./bridge";
import { BridgeDetail, LookEditor, workOn, type Bridges, type HealthState } from "./Health";
import { loadOf, loadTone, otherName, pinged, size, summary, wordOf } from "./bridgeHealth";
import { useLooks } from "./boxLook";
import { lookFor, type Look } from "./look";
import { Popup } from "./Popup";
import { Section } from "./Section";
import { TwoPress } from "./OfficeSession";
import { runTime } from "./OfficeOrch";
import { tm } from "./fmt";
import "./status-bar.css";

export type FootPanel = "resources" | "usage" | null;
type RunRows = { runs: Run[]; nameOf: (r: Run) => string; onRun: (r: Run) => void };
const err = (e: unknown) => String((e as Error)?.message ?? e);

const ICON = {
  spend: "M4 20V10M10 20V4M16 20v-7M22 20H2",
  bridge: "M3 4h18v6H3zM3 14h18v6H3zM7 7h.01M7 17h.01",
  cpu: "M7 7h10v10H7zM10 3v4M14 3v4M10 17v4M14 17v4M3 10h4M3 14h4M17 10h4M17 14h4",
  ram: "M2 7h20v9H2zM6 16v3M10 16v3M14 16v3M18 16v3M7 10v3M12 10v3M17 10v3",
  runs: "M2 12h4l3-8 5 16 3-8h5",
  update: "M12 3v12M7 10l5 5 5-5M4 20h16",
};
/** an icon and its number; the word is for a screen reader and the tooltip */
const Num = ({ icon, word, tone, children }: { icon: keyof typeof ICON; word: string; tone?: string; children: ReactNode }) => (
  <span className="fb-num" title={word} data-tone={tone} data-fb={icon}>
    <svg viewBox="0 0 24 24" aria-hidden="true"><path d={ICON[icon]} /></svg><span className="sr-only">{word}: </span>{children}
  </span>
);
const Meter = ({ pct }: { pct: number }) => <i className="res-meter" data-tone={loadTone(pct)} aria-hidden="true"><i style={{ width: `${Math.min(100, pct)}%` }} /></i>;

export function StatusBar({ b, bar, open, onOpen, spend, children, jobs, ...rows }: { b: Bridges; bar: boolean; open: FootPanel; onOpen: (p: FootPanel) => void; spend: ReactNode; children: ReactNode; jobs: Job[] } & RunRows) {
  const resBtn = useRef<HTMLButtonElement>(null), useBtn = useRef<HTMLButtonElement>(null);
  const looks = useLooks();
  const { watch } = b, watching = open === "resources";
  useEffect(() => { watch(watching); return () => watch(false); }, [watching, watch]);
  const list = pinged(b.list ?? []), m = summary(list, b.states), one = list.length === 1;
  const on = list.flatMap((x) => { const s = b.states[x.name]; return s?.kind === "ok" ? [{ x, h: s.h }] : []; });
  const going = on.reduce((n, { h }) => n + h.runsGoing, 0);
  const back = (btn: typeof resBtn) => ({ get current() { return btn.current ?? document.querySelector<HTMLElement>(".top-more-btn"); } }); // no bar: the ⋯ menu opened it
  const lookOf = (x: Box) => lookFor(looks, x.name);
  const panel = (name: "resources" | "usage", title: string, btn: typeof resBtn, body: ReactNode) => open === name && (
    // Escape is heard on the page: a run that ends takes its row, and the focus on its Stop, with it
    <Popup key={name} className="res-pop" labelledBy="res-title" focus="box" escape="capture" outside="press" within={btn} returnTo={back(btn)} onClose={() => onOpen(null)} data-foot={name}>
      <div className="res-head"><h2 id="res-title">{title}</h2><button className="oo-b" aria-label="Close" onClick={() => onOpen(null)}>✕</button></div>
      {body}
    </Popup>
  );
  return (
    <>
      {bar && (
        <div className="foot-bar" role="group" aria-label="Status">
          <button ref={useBtn} data-open="usage" aria-haspopup="dialog" aria-expanded={open === "usage"} title="Usage and spend" onClick={() => onOpen(open === "usage" ? null : "usage")}>
            <Num icon="spend" word="Spend today">{spend}</Num>
          </button>
          <button ref={resBtn} data-open="resources" aria-haspopup="dialog" aria-expanded={watching} title="Resource manager" onClick={() => onOpen(watching ? null : "resources")}>
            <Num icon="bridge" word={m.down.length ? "Bridges down" : "Bridges on"} tone={m.down.length ? "bad" : m.on.length ? "ok" : undefined}>
              {m.down.length ? `${list.filter((x) => m.down.includes(x.name)).map((x) => lookOf(x).label).join(", ")} down` : !b.list || m.checking.length ? "…" : m.total ? m.on.length : "none plugged in"}
            </Num>
            {m.newCode.length > 0 && <Num icon="update" word="Bridges with new code to load" tone="warn">{m.newCode.length}</Num>}
            <Num icon="runs" word="Runs going">{going}</Num>
            {/* the last ones: with many boxes the bar has no room for all, and the panel has them */}
            {on.map(({ x, h }) => {
              const { cpu, ram } = loadOf(h), who = one ? "" : ` of ${lookOf(x).label}`;
              return (
                <span key={x.name} className="fb-box" data-fb-box={x.name}>
                  {!one && <i className="box-dot" style={{ background: lookOf(x).colour }} />}
                  {cpu !== undefined && <Num icon="cpu" word={`CPU${who}`} tone={loadTone(cpu)}>{Math.round(cpu)}%</Num>}
                  {ram !== undefined && <Num icon="ram" word={`Memory${who}`} tone={h.resources?.low?.length ? "bad" : loadTone(ram)}>{Math.round(ram)}%</Num>}
                </span>
              );
            })}
          </button>
        </div>
      )}
      {panel("usage", "Usage and spend", useBtn, children)}
      {panel("resources", "Resource manager", resBtn, <>
        {!b.list && <p className="muted small">Loading the bridges</p>}
        {b.list?.length === 0 && <p className="muted small">No box has registered yet. A bridge registers itself when it starts.</p>}
        {(b.list ?? []).map((x) => <BoxPart key={x.name} b={b} box={x} look={lookOf(x)} st={x.plugged === false ? undefined : b.states[x.name]} jobs={jobs} {...rows} />)}
        <Refresh b={b} />
      </>)}
    </>
  );
}

function Refresh({ b }: { b: Bridges }) {
  const [busy, setBusy] = useState(false), [error, setError] = useState("");
  return (
    <p className="small muted res-foot">
      <button className="link" disabled={busy} onClick={() => { setBusy(true); setError(""); b.refresh().catch((e) => setError(err(e))).finally(() => setBusy(false)); }}>Refresh the list</button>
      {error && <span className="bad"> {error}</span>}
      <span className="guide"> Add a box: install the bridge there, sign in, set its FILES_URL (its own tunnel address), run <code>python -m agent_bridge init-local</code>, start it. It shows here by itself.</span>
    </p>
  );
}

function BoxPart({ b, box, look, st, jobs, runs, nameOf, onRun }: { b: Bridges; box: Box; look: Look; st?: HealthState; jobs: Job[] } & RunRows) {
  const [busy, setBusy] = useState(false), [note, setNote] = useState("");
  const h = st?.kind === "ok" ? st.h : undefined, last = st?.kind === "down" ? st.last : undefined, r = (h ?? last)?.resources, u = h?.usage;
  const { cpu, ram } = loadOf(h ?? { resources: r }); // down: the memory and disks it last had, never its CPU
  const other = otherName(box, st), off = box.plugged === false;
  const act = (p: Promise<void>) => { setBusy(true); setNote(""); p.catch((e) => setNote(err(e))).finally(() => setBusy(false)); };
  const restart = (why: "restart" | "update") => b.restart(box, why).then((x) => setNote(`${why} asked ${tm(x.at)}; ${x.pull ?? "no pull answer"}`));
  const again = "its runs keep going. It pulls origin/main first when it is ahead";
  return (
    <section className="res-box" data-res-box={box.name} data-state={wordOf(box, st)}>
      <div className="res-head">
        <h3><i className="box-dot" style={{ background: look.colour }} />{look.label} <span className={st?.kind === "down" ? "bad" : "muted"}>{wordOf(box, st)}</span></h3>
        {off && <button className="oo-b oo-go2" disabled={busy} onClick={() => act(b.plug(box, true))}>Plug in</button>}
        {h?.newCode && !other && <TwoPress key={h.startedAt} label={`Update to ${h.repoCommit}`} act="update" cls="oo-go" run={() => restart("update")} title={`Restart ${box.name} on the new code; ${again}`} />}
      </div>
      {st?.kind === "down" && <p className="bad small">Down since {tm(st.since)}: {st.why}. Its watchdog or service starts it within 1 min while the box is on.</p>}
      {other && <p className="bad small">The bridge at this address calls itself {other}, not {box.name}: Restart and Update are off here until the names agree.</p>}
      {r && (
        <div className="res-loads small">
          {last && <span className="muted">Before it went down:</span>}
          {cpu !== undefined && <span><Meter pct={cpu} />CPU {Math.round(cpu)}% of {u!.cores} cores</span>}
          {ram !== undefined && <span><Meter pct={ram} />RAM {size(r.ramTotalGB - r.ramGB)} of {size(r.ramTotalGB)}</span>}
          {r.disks?.map((d) => <span key={d.drive}><Meter pct={100 - (100 * d.freeGB) / d.totalGB} />Disk {d.drive} {size(d.freeGB)} free</span>)}
        </div>
      )}
      {r?.low?.length ? <p className="bad small">New runs wait: {r.low.join("; ")}</p> : null}
      {(r?.error || u?.error) && <p className="bad small">Not read: {r?.error || u?.error}</p>}
      {h && !u && <p className="muted small">Update this bridge to see what each run uses.</p>}
      {h && (
        <ul className="res-rows small">
          {/* a bridge that does not say what it uses still has its row, for Restart */}
          {(u?.procs ?? [{ runs: [], cpuPct: 0, ramGB: 0, count: 0 }]).map((p) => {
            const own = p.runs.map((id) => runs.find((x) => x.id === id)), run = own.find((x) => x?.status === "running") ?? own.find(Boolean);
            return (
              <li key={p.runs[0] ?? "bridge"} data-res-row={p.runs[0] ?? "bridge"}>
                <div className="res-name">
                  {!p.runs.length ? <b>Bridge</b> : run ? <button className="link" onClick={() => onRun(run)}>{nameOf(run)}</button> : <b>Run {p.runs[0].slice(0, 8)}</b>}
                  {p.count > 0 && <span className="muted">{p.runs.length > 1 ? `and ${p.runs.length - 1} more in the same process · ` : ""}{run ? runTime(run) + " · " : ""}{p.count} {p.count === 1 ? "process" : "processes"}</span>}
                </div>
                <span className="res-num">{p.count > 0 && <><span className="muted">CPU</span> {p.cpuPct < 10 ? p.cpuPct : Math.round(p.cpuPct)}%</>}</span>
                <span className="res-num">{p.count > 0 && <><span className="muted">RAM</span> {size(p.ramGB)}</>}</span>
                <span className="res-act">
                  {p.runs.length ? run?.status === "running" && <TwoPress label="Stop" act="stop" run={() => stopRun(run.machine, run.id)} title="Stop this run" />
                    : !other && <TwoPress key={h.startedAt} label="Restart" act="restart" run={() => restart("restart")} title={`Restart ${box.name}; ${again}`} />}
                </span>
              </li>
            );
          })}
        </ul>
      )}
      {note && <p className="small muted" role="status">{note}</p>}
      <Section id={`bridge.details.${box.name}`} title="Details" extra={h?.errors.count ? `${h.errors.count} log ${h.errors.count === 1 ? "error" : "errors"}` : undefined} open={false}>
        <BridgeDetail box={box} list={b.list ?? []} st={st} busy={busy} plug={(on) => act(b.plug(box, on))} work={workOn(box.name, jobs)} />
        <LookEditor key={(box.label ?? "") + "." + (box.color ?? "")} box={box} look={look} busy={busy} save={(l, c) => act(b.look(box, l, c))} />
      </Section>
    </section>
  );
}
