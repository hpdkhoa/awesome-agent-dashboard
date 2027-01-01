import { useCallback, useEffect, useRef, useState } from "react";
import { idToken } from "./local";
import { registry, setLook, setPlugged, type Box } from "./bridge";
import { BoxTag, looksChanged, useLooks } from "./boxLook";
import { BRIDGE_COLOURS, LABEL_MAX, cleanLabel, isColour, lookFor, type Look } from "./look";
import { dataOf, otherName, pinged, summary, wordOf, type States, missedBoxes } from "./bridgeHealth";
import { noBoxes, reloadBoxes, useSource } from "./fs";
import { dt, tm } from "./fmt";
import type { Job } from "./data";
import { Section } from "./Section";
import { SubAgentHook } from "./SubAgentHook";
import { TempClean } from "./TempClean";

// The health panel (plan 4672cf3d step i10). The owner's choices, 2026-11-12: "Ping through the tunnel" (this page asks
// the bridge's signed POST /health every 20 s while it is open: no answer is red, 0 Firestore writes); "Task watchdog"
// (the Windows task starts a stopped bridge within 1 min); "Load new code" (Update shows when the repo's commit is not
// the one the bridge runs, and restarts to load it). Restart and Update: "Confirm tap, owner only" (round 2); the
// bridge writes who and when to its restarts.log (bridge/agent_bridge/health.py).
// Several bridges (the owner, 2026-12-01: "the bridge health now is only 1 bridge and don't know which target is, improve
// it for now is multiple bridge phase"; "C: Pick one bridge"; "Join into Bridge health"): every plugged bridge is pinged
// on its own; a row of names with their state, the picked one's details below; Restart and Update name their bridge and
// go to its own address; Plug in and Unplug sit there too (the Boxes section before; the owner, 2026-11-13: "make it in
// the way I can plug and play another box in this dashboard, same with unplug").
// Now each box has its own part in the Resource manager (StatusBar.tsx); BridgeDetail below is that part's Details.

export type HealthAnswer = {
  alive: boolean; machine: string; pid: number; startedAt: string; uptimeSeconds: number; runningCommit: string;
  repoCommit: string; newCode: boolean; lastSync: string; runsGoing: number; lastRestart: string; at: string;
  errors: { count: number; hours: number; last: { at: string; line: string }[] };
  // F10 (bridge resources.py): free disk per drive, RAM, GPU, the limits a run needs, and what is under them now
  resources?: { disks: { drive: string; freeGB: number; totalGB: number }[]; ramGB: number; ramTotalGB: number;
    gpus: { name: string; freeGB: number; totalGB: number }[]; limits: { diskGB: number; ramGB: number; gpuGB: number };
    low: string[]; error?: string };
  // bridge resources.py usage: CPU as a share of the whole box; procs: the bridge itself (runs []), then one row per run process
  usage?: { cpuPct?: number; cores?: number; procs?: { runs: string[]; cpuPct: number; ramGB: number; count: number }[]; error?: string };
  // bridge temps.py (the owner, 2026-12-02: "for the bridge health, I want to see the temperature too"): shown only
  temps?: { platform: string; sensors: { name: string; kind: string; c: number; highC?: number }[]; missing: string[]; error?: string };
  // bridge ollamaload.py (the owner, 2026-12-03, "A + C"): this box's Ollama, its loaded models and its model calls
  ollama?: { url: string; error?: string; models: { name: string; sizeGB: number; gpuPct: number; until: string }[];
    requests?: { minutes: number; count: number; byPath: Record<string, number>; failed: number; lastAt: string; error?: string } };
  // bridge hostbox.py: the STATUS_HOSTS boxes (no bridge of their own) this bridge reaches over SSH
  hostBoxes?: { name: string; host: string }[];
  // bridge diskwatch.py (the owner, 2027-01-01: "do alert when there is 20% capacity left and start the scan then wait
  // for me to come in and manual start the clean job"): the drives at 20% free or less, alerted once, scan started
  diskWatch?: { freePct: number; checkedAt?: string; alerts: Record<string, { at: string; freePct: number; freeGB: number; totalGB: number; scan: string }> };
};
export type HostLook = {
  name: string; host: string; at: string; ok: boolean; error?: string; uptimeS?: number; load?: number[]; cores?: number;
  ramGB?: number; ramTotalGB?: number; complete?: boolean;
  procs?: { pid: number; cpu: number; mem: number; upS: number; user: string; cmd: string }[];
  gpus?: { name: string; usePct: number; usedMB: number; totalMB: number; tempC: number }[];
  gpuProcs?: { pid: number; name: string; usedMB: number }[];
  ollama?: { name: string; sizeGB: number; gpuPct: number; until: string }[];
  docker?: { name: string; image: string; status: string }[];
  wake?: { iface: string; mac: string; broadcast: string; wifiWake: string };
};
// NetworkManager's 802-11-wireless.wake-on-wlan: a word list or a hex mask; 0x8 = magic packet, 0x1 = default (off on this
// driver unless set), 0x8000 = ignore
export const wifiWakeOn = (v: string) => /magic/.test(v) || (/^0x[0-9a-f]+$/i.test(v) && (parseInt(v, 16) & 0x8) !== 0);
type HostSleep = { name: string; at: string; ok: boolean; error?: string; setup?: string; mac?: string; to?: string[] };
const goingJob = (j: Job) => j.state === "running" || j.state === "starting";
// the jobs of other boxes whose work runs on this box (job_start target_box), going now
export const workOn = (box: string, jobs: Job[]) => jobs.filter((j) => goingJob(j) && j.targetBox === box);
const gb = (x: number) => `${Math.round(x * 10) / 10} GB`;
const lim = (x: number) => (x ? ` (runs need ${x} GB)` : " (not gated)");
export type HealthState =
  | { kind: "wait" }
  | { kind: "ok"; h: HealthAnswer; at: number }
  | { kind: "down"; why: string; since: number; last?: HealthAnswer };

const EVERY_MS = 20_000;
const WATCH_MS = 5_000; // while the Resource manager is open (StatusBar.tsx)
const FAST_MS = 3_000; // after a restart tap, until the bridge answers with a new start time
const TIMEOUT_MS = 8_000;

async function call<T>(b: Box, path: string, body: unknown): Promise<T> {
  const token = await idToken();
  const stop = new AbortController();
  const timer = setTimeout(() => stop.abort(), TIMEOUT_MS);
  let r: Response;
  try {
    r = await fetch(b.url + path, {
      method: "POST",
      signal: stop.signal,
      headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
  } catch {
    throw new Error(`no answer from ${b.name}`);
  } finally {
    clearTimeout(timer);
  }
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(j.error ?? `the bridge answered ${r.status}`);
  return j as T;
}

export type Bridges = {
  list: Box[] | null; // every registered bridge, plugged or not
  states: States;
  restart: (b: Box, why: "restart" | "update") => Promise<{ at: string; pull?: string }>;
  plug: (b: Box, plugged: boolean) => Promise<void>;
  look: (b: Box, label: string, color: string) => Promise<void>; // its shown name and colour, the owner's
  refresh: () => Promise<void>;
  watch: (on: boolean) => void; // on: every bridge now, then every WATCH_MS
};

export function useBridges(): Bridges {
  const [list, setList] = useState<Box[] | null>(null);
  const [states, setStates] = useState<States>({});
  const last = useRef<Record<string, HealthAnswer | undefined>>({});
  const from = useRef<Record<string, string>>({}); // restarting: the start time it had; gone once it answers a new one
  const asking = useRef<Set<string>>(new Set());
  const due = useRef<Record<string, number>>({});
  const gone = useRef(false);
  const kick = useRef<() => void>(() => {});
  const watched = useRef(false);

  const ping = useCallback(async (b: Box) => {
    if (asking.current.has(b.name)) return; // its last ping is still out
    asking.current.add(b.name);
    let next: (s?: HealthState) => HealthState;
    try {
      const h = await call<HealthAnswer>(b, "/health", {});
      if (b.name in from.current && h.startedAt !== from.current[b.name]) delete from.current[b.name];
      last.current[b.name] = h;
      next = () => ({ kind: "ok", h, at: Date.now() });
    } catch (e) {
      const why = String((e as Error).message ?? e);
      next = (s) => ({ kind: "down", why, since: s?.kind === "down" ? s.since : Date.now(), last: last.current[b.name] });
    }
    asking.current.delete(b.name);
    due.current[b.name] = Date.now() + (b.name in from.current ? FAST_MS : watched.current ? WATCH_MS : EVERY_MS);
    if (!gone.current) setStates((all) => ({ ...all, [b.name]: next(all[b.name]) }));
  }, []);

  useEffect(() => {
    gone.current = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const tick = async () => {
      clearTimeout(timer);
      if (document.visibilityState === "visible") {
        const got = await registry().catch(() => null);
        if (gone.current) return;
        if (got) setList((was) => (JSON.stringify(was) === JSON.stringify(got) ? was : got));
        else setList((was) => was ?? []);
        // the page read its boxes too early and found none, while the registry has one: read them again, or the header
        // would say "no bridge plugged in" next to "1 of 1 bridges on" until a reload
        if (got && missedBoxes(noBoxes(), got)) await reloadBoxes().catch(() => undefined);
        if (gone.current) return;
        for (const b of pinged(got ?? [])) if ((due.current[b.name] ?? 0) <= Date.now()) void ping(b); // one slow bridge holds no other
      }
      clearTimeout(timer); // a second tick may have started while the list was read
      timer = setTimeout(tick, 1000);
    };
    const wake = () => {
      if (document.visibilityState !== "visible") return;
      due.current = {}; // the owner looks: every bridge now
      void tick();
    };
    kick.current = () => void tick();
    void tick();
    document.addEventListener("visibilitychange", wake);
    return () => {
      gone.current = true;
      clearTimeout(timer);
      document.removeEventListener("visibilitychange", wake);
    };
  }, [ping]);

  const watch = useCallback((on: boolean) => {
    watched.current = on;
    if (on) { due.current = {}; kick.current(); }
  }, []);
  const restart = async (b: Box, why: "restart" | "update") => {
    const r = await call<{ at: string; pull?: string }>(b, "/restart", { confirm: true, why });
    from.current[b.name] = last.current[b.name]?.startedAt ?? "";
    due.current[b.name] = Date.now() + FAST_MS;
    return r;
  };
  const take = async (boxes: Box[]) => {
    setList(boxes);
    looksChanged(boxes);
    await reloadBoxes();
    kick.current();
  };
  const plug = async (b: Box, plugged: boolean) => {
    const boxes = await setPlugged(b.name, plugged);
    delete due.current[b.name];
    setStates(({ [b.name]: _, ...rest }) => rest); // plugged in again: checking, never an old answer
    await take(boxes);
  };
  const look = async (b: Box, label: string, color: string) => take(await setLook(b.name, label, color));
  return { list, states, restart, plug, look, watch, refresh: async () => take(await registry(true)) };
}

const ago = (iso?: string) => {
  if (!iso) return "never";
  const s = Math.max(0, Math.round((Date.now() - new Date(iso).getTime()) / 1000));
  return s < 90 ? `${s} s ago` : s < 5400 ? `${Math.round(s / 60)} min ago` : `${Math.round(s / 3600)} h ago`;
};
const span = (sec: number) =>
  sec < 3600 ? `${Math.round(sec / 60)} min` : sec < 86400 ? `${(sec / 3600).toFixed(1)} h` : `${(sec / 86400).toFixed(1)} d`;

export function HealthPill({ b }: { b: Bridges }) {
  if (!b.list) return <span className="stat muted">bridges: checking</span>;
  const m = summary(b.list, b.states);
  if (!m.total) return <span className="stat muted">no bridge plugged in</span>;
  if (m.down.length)
    return (
      <span className="pill bad" data-bridges="down" title={`on: ${m.on.join(", ") || "none"}`}>
        <span className="dot bad inline" /> down: {m.down.join(", ")} · {m.on.length} of {m.total} bridges on
      </span>
    );
  if (!m.on.length) return <span className="stat muted">bridges: checking</span>;
  return (
    <span className={m.newCode.length ? "pill wait" : "stat"} data-bridges="on" title={`on: ${m.on.join(", ")}`}>
      <span className="dot live inline" /> {m.on.length} of {m.total} bridges on{m.checking.length ? ` · checking ${m.checking.join(", ")}` : ""}
      {m.newCode.length ? ` · new code: ${m.newCode.join(", ")}` : ""}
    </span>
  );
}

// The bridge's shown name and colour (the owner, 2026-12-08: "the bridge need a name and each bridge need a color, via
// that color then which agent run on which bridge will need to have that bridge color"). Saved in its registry entry;
// the registered name stays its id. Auto: the next free colour of the palette.
export function LookEditor({ box, look, busy, save }: { box: Box; look: Look; busy: boolean; save: (label: string, color: string) => void }) {
  const [label, setLabel] = useState(box.label ?? "");
  const [color, setColor] = useState(isColour(box.color) ? box.color.toLowerCase() : "");
  const same = cleanLabel(label) === cleanLabel(box.label ?? "") && color === (isColour(box.color) ? box.color.toLowerCase() : "");
  return (
    <Section id="health.look" title="Name and colour" extra={look.label}>
      <div className="look-edit" data-look={box.name}>
        <label className="small">Shown name{" "}
          <input value={label} maxLength={LABEL_MAX} placeholder={box.name} onChange={(e) => setLabel(e.target.value)} data-look-name />
        </label>
        <div className="look-swatches" role="group" aria-label="Colour">
          <button className={color ? "chip second" : "chip on"} aria-pressed={!color} onClick={() => setColor("")} title="The next free colour of the palette">Auto</button>
          {BRIDGE_COLOURS.map((c) => (
            <button key={c} className={"swatch" + (color === c ? " on" : "")} aria-pressed={color === c} aria-label={"Colour " + c} data-swatch={c} style={{ background: c }} onClick={() => setColor(c)} />
          ))}
        </div>
        <p className="small">Shows as <BoxTag name={box.name} looks={{ [box.name]: { name: box.name, label: cleanLabel(label) || box.name, colour: color || look.colour, own: !!color } }} /> on its runs, its sessions and its workers in the Office.{" "}
          <button className="primary" disabled={busy || same} data-look-save onClick={() => save(cleanLabel(label), color)}>Save</button>
        </p>
        <p className="small muted guide">The registered name {box.name} stays its id in the data; only the shown name changes.</p>
      </div>
    </Section>
  );
}

/** What a bridge says about itself and what the owner does with it now and then: the Details fold of the Resource manager (StatusBar.tsx) */
export function BridgeDetail({ box, list, st, busy, plug, work = [] }: { box: Box; list: Box[]; st?: HealthState; busy: boolean; plug: (on: boolean) => void; work?: Job[] }) {
  const h = st?.kind === "ok" ? st.h : st?.kind === "down" ? st.last : undefined;
  return (
    <div data-bridge-detail={box.name}>
      <table className="small">
        <tbody>
          <tr><td>Address</td><td className="num">{box.url.replace(/^https?:\/\//, "")}</td></tr>
          <tr><td>Data</td><td className="num">{dataOf(box, list)}</td></tr>
          <tr><td>In the registry</td><td className="num">seen {ago(box.seenAt)}</td></tr>
          {h && (
            <>
            <tr><td>Code it runs</td><td className="num">{h.runningCommit || "unknown"}</td></tr>
            <tr><td>Code in the repo</td><td className={"num" + (h.newCode ? " warn-text" : "")}>{h.repoCommit || "unknown"}</td></tr>
            <tr><td>Up for</td><td className="num">{span(h.uptimeSeconds)}</td></tr>
            <tr><td>Runs going</td><td className="num">{h.runsGoing}</td></tr>
            <tr><td>Last sync</td><td className={"num" + (h.lastSync ? "" : " warn-text")}>{ago(h.lastSync)}</td></tr>
            <tr>
              <td>Log errors, last {h.errors.hours} h</td>
              <td className={"num" + (h.errors.count ? " warn-text" : "")}>{h.errors.count}</td>
            </tr>
            {h.resources?.gpus?.map((g) => (
              <tr key={g.name} data-resource="gpu">
                <td>Free GPU {g.name}{lim(h.resources!.limits.gpuGB)}</td>
                <td className={"num" + (h.resources!.limits.gpuGB && g.freeGB < h.resources!.limits.gpuGB ? " bad-text" : "")}>{gb(g.freeGB)} of {gb(g.totalGB)}</td>
              </tr>
            ))}
            {h.temps?.sensors?.map((t) => (
              <tr key={t.name} data-temp={t.kind}>
                <td>Temp {t.kind.toUpperCase()} {t.name}{t.highC ? ` (high ${t.highC} °C)` : ""}</td>
                <td className={"num" + (t.highC && t.c >= t.highC ? " bad-text" : t.highC && t.c >= t.highC - 10 ? " warn-text" : "")}>{t.c} °C</td>
              </tr>
            ))}
            </>
          )}
        </tbody>
      </table>
      <OllamaWork box={box.name} o={h?.ollama} work={work} />
      {Object.entries(h?.diskWatch?.alerts ?? {}).map(([d, a]) => (
        <p key={d} className="bad-text small" data-disk-alert={d}>
          Disk {d} low: {a.freePct}% free ({a.freeGB} GB of {a.totalGB} GB), alert since {new Date(a.at).toLocaleString()}. {a.scan} Press Clean in Temp clean-up to free room.
        </p>
      ))}
      {st?.kind === "ok" && <TempClean box={box} />}
      {st?.kind === "ok" && <SubAgentHook box={box} />}
      {st?.kind === "ok" && h?.hostBoxes?.map((x) => <HostBox key={x.name} bridge={box} name={x.name} host={x.host} />)}
      {h?.temps && (h.temps.missing?.length || h.temps.error) ? (
        <p className="small muted" data-temps-missing>
          Temps not read: {h.temps.error ? `check failed: ${h.temps.error}` : h.temps.missing.join("; ")}
        </p>
      ) : null}
      {h && h.errors.last.length > 0 && (
        <ul className="small muted">
          {h.errors.last.map((e, i) => (
            <li key={i}>
              {dt(e.at)}: {e.line}
            </li>
          ))}
        </ul>
      )}
      {h?.lastRestart && <p className="small muted">Last restart: {h.lastRestart}</p>}
      {box.plugged !== false && <p><button disabled={busy} onClick={() => plug(false)} title="The page leaves this box out; its data stays on the box">Unplug {box.name}</button></p>}
    </div>
  );
}

// Work in progress on a box (the owner, 2026-12-03: "can we log a call ref like in window call to linux box to do what and
// show it as linux box work in progress?"; picked "A + C"). A: the jobs of other boxes tagged with this box (job_start
// target_box): who calls, for what, how far. C: this box's own Ollama (bridge ollamaload.py): loaded models and the model
// calls of the last minutes. Calls while no tagged job runs are "not tagged": the log cannot name the caller.
function OllamaWork({ box, o, work }: { box: string; o?: HealthAnswer["ollama"]; work: Job[] }) {
  const req = o?.requests;
  const calls = req?.count ?? 0;
  const untagged = calls > 0 && work.length === 0;
  if (!o && work.length === 0) return null;
  return (
    <div className="small" data-box-work={box}>
      <p><b>Work in progress on {box}</b>{work.length ? ` · ${work.length} tagged` : ""}{untagged ? " · not tagged" : ""}</p>
      {work.length > 0 && (
        <ul className="list">
          {work.map((j) => (
            <li key={j.id} data-work-job={j.id}>
              <span className="status running">from {j.machine ?? "?"}</span> {j.targetWhat || j.name}
              {j.report?.done != null ? ` · ${j.report.done}/${j.report.total}` : j.report?.pct != null ? ` · ${j.report.pct}%` : ""}
              {j.stepId ? ` · step ${j.stepId}` : ""}{j.runId ? ` · run ${j.runId.slice(0, 8)}` : ""}
              {j.beatAt ? ` · beat ${tm(j.beatAt)}` : ""}
            </li>
          ))}
        </ul>
      )}
      {o && (
        <table className="small">
          <tbody>
            {o.error && <tr><td>Ollama</td><td className="num muted">{o.error}</td></tr>}
            {!o.error && o.models.length === 0 && <tr><td>Ollama models loaded</td><td className="num">none</td></tr>}
            {o.models.map((m) => (
              <tr key={m.name} data-ollama-model={m.name}>
                <td>Ollama {m.name}</td>
                <td className="num">{m.sizeGB} GB · {m.gpuPct}% on GPU{m.until ? ` · unloads ${tm(m.until)}` : ""}</td>
              </tr>
            ))}
            {req && (
              <tr data-ollama-calls>
                <td>Model calls, last {req.minutes} min</td>
                <td className={"num" + (untagged ? " warn-text" : "")}>
                  {req.error ? `not read: ${req.error}` : `${calls}${calls ? ` (${Object.entries(req.byPath).map(([p, n]) => `${p} ${n}`).join(", ")})` : ""}${req.failed ? ` · ${req.failed} failed` : ""}${req.lastAt ? ` · last ${tm(req.lastAt)}` : ""}`}
                </td>
              </tr>
            )}
          </tbody>
        </table>
      )}
      {untagged && <p className="warn-text" data-untagged>Calls with no tagged job: started outside job_start, so the caller is not known.</p>}
    </div>
  );
}

// A box with no bridge of its own (STATUS_HOSTS, e.g. the Linux box), reached by this bridge over SSH (bridge hostbox.py).
// The owner, 2026-12-03: "how to check what running in Linux box and put it to sleep manually?"; "I mean on the
// dashboard not via cli or ssh". Look: what runs there now, asked when the section opens and on Refresh. Sleep: one
// confirm tap, then the box suspends (systemctl suspend through sudo -n).
function HostBox({ bridge, name, host }: { bridge: Box; name: string; host: string }) {
  const [look, setLook] = useState<HostLook | null>(null);
  const [busy, setBusy] = useState(false);
  const [ask, setAsk] = useState(false);
  const [slept, setSlept] = useState<HostSleep | null>(null);
  const [error, setError] = useState("");
  const get = useCallback(() => {
    setBusy(true);
    setError("");
    call<HostLook>(bridge, "/host", { name, action: "look" })
      .then(setLook, (e) => setError(String((e as Error).message ?? e)))
      .finally(() => setBusy(false));
  }, [bridge, name]);
  const sleep = () => {
    setAsk(false);
    setBusy(true);
    setError("");
    call<HostSleep>(bridge, "/host", { name, action: "sleep", confirm: true })
      .then(setSlept, (e) => setError(String((e as Error).message ?? e)))
      .finally(() => setBusy(false));
  };
  const [woke, setWoke] = useState<HostSleep | null>(null);
  const wake = () => {
    setBusy(true);
    setError("");
    call<HostSleep>(bridge, "/host", { name, action: "wake" })
      .then((r) => {
        setWoke(r);
        if (r.ok) setTimeout(get, 30_000); // a woken box answers SSH in about 10 to 30 s
      }, (e) => setError(String((e as Error).message ?? e)))
      .finally(() => setBusy(false));
  };
  const down = look && !look.ok;
  const word = !look ? (busy ? "asking" : "open to look") : look.ok ? `up ${span(look.uptimeS ?? 0)}` : "no answer";
  return (
    <Section id={`hostbox-${bridge.name}-${name}`} open={false} title={<>Box {name} via {bridge.name}</>}
      extra={<span className={down ? "bad-text" : ""}>{word}{look?.procs ? ` · ${look.procs.length} top processes` : ""}</span>}>
      <Opened run={get} />
      <div className="small" data-hostbox={name}>
        <p>
          {host}{look ? ` · checked ${tm(look.at)}` : ""}{" "}
          <button className="link" disabled={busy} onClick={get}>{busy ? "asking" : "Refresh"}</button>
        </p>
        {down && <p className="bad-text">{name} does not answer over SSH: {look.error}. Asleep or off shows the same.</p>}
        {look?.ok && (
          <>
            <table className="small">
              <tbody>
                <tr><td>Load (1, 5, 15 min)</td><td className="num">{look.load?.join(" · ")} on {look.cores} cores</td></tr>
                <tr><td>Free RAM</td><td className="num">{gb(look.ramGB ?? 0)} of {gb(look.ramTotalGB ?? 0)}</td></tr>
                {look.gpus?.map((g) => (
                  <tr key={g.name} data-host-gpu={g.name}>
                    <td>GPU {g.name}</td>
                    <td className="num">{g.usePct}% busy · {g.usedMB} of {g.totalMB} MB · {g.tempC} °C</td>
                  </tr>
                ))}
                {look.gpuProcs?.map((p) => (
                  <tr key={p.pid}><td>On the GPU: pid {p.pid}</td><td className="num">{p.name} · {p.usedMB} MB</td></tr>
                ))}
                <tr><td>Ollama models loaded</td><td className="num">{look.ollama?.length ? "" : "none"}</td></tr>
                {look.ollama?.map((m) => (
                  <tr key={m.name} data-host-model={m.name}>
                    <td>Ollama {m.name}</td>
                    <td className="num">{m.sizeGB} GB · {m.gpuPct}% on GPU{m.until ? ` · unloads ${tm(m.until)}` : ""}</td>
                  </tr>
                ))}
                {look.wake?.mac && (
                  <tr data-host-wake>
                    <td>Wake on Wi-Fi ({look.wake.iface}, {look.wake.mac})</td>
                    <td className={"num" + (wifiWakeOn(look.wake.wifiWake) ? "" : " warn-text")}>
                      {wifiWakeOn(look.wake.wifiWake) ? "on: magic packet" : `off (${look.wake.wifiWake || "not set"}): Wake will not reach it`}
                    </td>
                  </tr>
                )}
                {look.docker?.map((d) => (
                  <tr key={d.name}><td>Docker {d.name}</td><td className="num">{d.image} · {d.status}</td></tr>
                ))}
              </tbody>
            </table>
            <table className="small" data-host-procs>
              <thead><tr><th>pid</th><th>CPU %</th><th>RAM %</th><th>up</th><th>user</th><th>command</th></tr></thead>
              <tbody>
                {look.procs?.map((p) => (
                  <tr key={p.pid}>
                    <td className="num">{p.pid}</td><td className="num">{p.cpu}</td><td className="num">{p.mem}</td>
                    <td className="num">{span(p.upS)}</td><td>{p.user}</td><td><code>{p.cmd}</code></td>
                  </tr>
                ))}
              </tbody>
            </table>
            {!look.complete && <p className="warn-text">The answer was cut short: some parts may be missing.</p>}
          </>
        )}
        {look && !ask && (
          <p>
            {look.ok && <button className="danger" disabled={busy} onClick={() => setAsk(true)}>Sleep {name}</button>}{" "}
            <button className={look.ok ? "" : "primary"} disabled={busy} onClick={wake}>Wake {name}</button>
          </p>
        )}
        {woke?.ok && <p className="muted">{name}: magic packet sent at {tm(woke.at)} to {woke.mac} via {woke.to?.join(", ")}; checks again in 30 s.</p>}
        {woke && !woke.ok && <p className="bad-text">{woke.error}</p>}
        {ask && (
          <p>
            Put {name} to sleep? Everything on it stops until it wakes (Wake here, or the power button).{" "}
            {look?.ollama?.length ? `${look.ollama.length} Ollama model(s) are loaded. ` : ""}
            <button className="danger" onClick={sleep}>Yes, sleep {name}</button>{" "}
            <button onClick={() => setAsk(false)}>Cancel</button>
          </p>
        )}
        {slept?.ok && <p className="muted">{name}: sleep asked at {tm(slept.at)}; it suspends in about 2 s.</p>}
        {slept && !slept.ok && (
          <p className="bad-text">
            {slept.error}
            {slept.setup && <><br />Run once on {name}: <code>{slept.setup}</code></>}
          </p>
        )}
        {error && <p className="bad-text">{error}</p>}
      </div>
    </Section>
  );
}

// runs once when a folded section opens (its body mounts only while open)
function Opened({ run }: { run: () => void }) {
  useEffect(() => run(), [run]);
  return null;
}
