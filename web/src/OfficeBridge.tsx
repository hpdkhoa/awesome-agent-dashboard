// G14 (builder 2; the owner, 2026-12-30: G14 "A. Build in the Office", "B. Office-made controls per gap"): a chip over
// the scene that shows only when a bridge needs the owner (down, or new code to load), and the bridge pane: each bridge
// with its name and target, its state, Restart, Update, Plug in or Unplug, the boxes it reaches over SSH (Look, Sleep,
// Wake) and the usage check (Claude plan windows, Firestore against the free tier). Every press sends the same order as
// the Resource manager and Usage in the backoffice (StatusBar.tsx, Health.tsx; UsageCheck.tsx /usage).
import { useCallback, useState } from "react";
import { OfficePane } from "./OfficePane";
import { wifiWakeOn, type Bridges, type HealthState, type HostLook } from "./Health";
import { dataOf, otherName, summary, wordOf } from "./bridgeHealth";
import { bridgePostEach, postTo, type Box } from "./bridge";
import { useLooks } from "./boxLook";
import { lookFor } from "./look";
import { silent, sumOf, type FromBox } from "./eachBox";
import { left, sourceWords, tone, type ClaudeUsage } from "./limits";
import { pageReads } from "./pageReads";
import { countAll } from "./storeData";
import { useSource } from "./fs";
import { dt, nf, tm } from "./fmt";
import { TwoPress } from "./OfficeSession";
import "./office-b2.css";

const err = (e: unknown) => String((e as Error)?.message ?? e);
const ago = (iso?: string) => {
  if (!iso) return "never";
  const s = Math.max(0, Math.round((Date.now() - new Date(iso).getTime()) / 1000));
  return s < 90 ? `${s} s ago` : s < 5400 ? `${Math.round(s / 60)} min ago` : `${Math.round(s / 3600)} h ago`;
};
const span = (sec: number) => (sec < 3600 ? `${Math.round(sec / 60)} min` : sec < 86400 ? `${(sec / 3600).toFixed(1)} h` : `${(sec / 86400).toFixed(1)} d`);

/** a chip over the scene, shown only when a bridge needs the owner (down, new code); a press opens the bridge pane */
export function BridgeChip({ onOpen, b }: { onOpen: () => void; b?: Bridges }) {
  if (!b?.list) return null;
  const m = summary(b.list, b.states);
  if (!m.down.length && !m.newCode.length) return null;
  const words = [m.down.length ? `down: ${m.down.join(", ")}` : "", m.newCode.length ? `new code: ${m.newCode.join(", ")}` : ""].filter(Boolean).join(" · ");
  return (
    <button className={"oo-b ob2-chip " + (m.down.length ? "oo-stop" : "oo-go")} data-bridge-chip={m.down.length ? "down" : "new-code"} onClick={onOpen}
      title={`${m.on.length} of ${m.total} bridges on · open the bridges`}>⚠ {words}</button>
  );
}

// b: the Dashboard's own bridges object (one pinger for the page, never a second one in the Office)
export function BridgePane({ onClose, onBack, b }: { onClose: () => void; onBack?: () => void; b: Bridges }) {
  const { source } = useSource();
  const looks = useLooks();
  const [busy, setBusy] = useState(false), [error, setError] = useState("");
  const m = b.list ? summary(b.list, b.states) : null;
  const act = (p: Promise<unknown>) => { setBusy(true); setError(""); return p.catch((e) => setError(err(e))).finally(() => setBusy(false)); };
  return (
    <OfficePane kind="bridge" label="Bridges" title={m ? `Bridges · ${m.on.length} of ${m.total} on` : "Bridges"} onClose={onClose} onBack={onBack} wide>
      {source === "off" && <p className="oo-bad">Every bridge is off: the Office shows no data.</p>}
      {source === "none" && <p className="oo-bad">No bridge is plugged in: the Office shows no data.</p>}
      {b.list === null && <p className="oo-note">Reading the bridges</p>}
      {b.list?.length === 0 && <p className="oo-note">No box has registered yet.</p>}
      {(b.list ?? []).map((box) => (
        <BridgePart key={box.name} box={box} list={b.list ?? []} label={lookFor(looks, box.name).label} colour={lookFor(looks, box.name).colour}
          st={box.plugged === false ? undefined : b.states[box.name]} busy={busy}
          restart={(why) => b.restart(box, why)} plug={(on) => act(b.plug(box, on))} />
      ))}
      {error && <p className="oo-bad">{error}</p>}
      {b.list && <div className="oo-field"><span /><button className="oo-b oo-st oo-small" data-act="refresh" disabled={busy} onClick={() => act(b.refresh())}>Refresh the list</button></div>}
      <UsagePart />
    </OfficePane>
  );
}

function BridgePart({ box, list, label, colour, st, busy, restart, plug }: { box: Box; list: Box[]; label: string; colour: string; st?: HealthState; busy: boolean;
  restart: (why: "restart" | "update") => Promise<{ at: string; pull?: string }>; plug: (on: boolean) => Promise<unknown> }) {
  const [msg, setMsg] = useState("");
  const w = wordOf(box, st);
  const h = st?.kind === "ok" ? st.h : st?.kind === "down" ? st.last : undefined;
  const other = otherName(box, st);
  const go = (why: "restart" | "update") => restart(why).then((r) => setMsg(`${why} asked ${tm(r.at)} · ${r.pull ?? "no pull answer"} · waiting for it to answer again`), (e) => setMsg(err(e)));
  return (
    <div className="oo-part" data-band={w === "down" ? "bad" : w === "on" ? (h?.newCode ? "info" : "go") : "hold"} data-bridge={box.name} data-state={w}>
      <h4><span><i className="ob2-swatch" style={{ background: colour }} />{label}{label !== box.name ? ` (${box.name})` : ""} · <span className={"oo-ph " + (w === "on" ? "live" : w === "down" ? "failed" : "held")}>{w}</span></span>
        <span className="oo-acts">
          {st?.kind === "ok" && !other && <TwoPress label="Restart" act="restart" run={() => go("restart")} title={`Restart ${box.name}; it pulls origin/main first when it is ahead`} />}
          {st?.kind === "ok" && !other && st.h.newCode && <TwoPress label="Update" act="update" cls="oo-go" run={() => go("update")} title={`Restart ${box.name} to load ${st.h.repoCommit}`} />}
          {box.plugged === false ? <button className="oo-b oo-go2" data-act="plug" disabled={busy} onClick={() => plug(true)}>Plug in</button>
            : <TwoPress label="Unplug" act="unplug" cls="oo-st" run={() => plug(false)} title="The page leaves this box out; its data stays on the box" />}
        </span></h4>
      <p className="ob2-path" title="Its address">{box.url.replace(/^https?:\/\//, "")}</p>
      {st?.kind === "down" && <p className="oo-bad">Down since {tm(st.since)} · {st.why}</p>}
      {other && <p className="oo-bad">This address calls itself {other}, not {box.name}: Restart and Update wait until the names agree.</p>}
      <div className="oo-tiles">
        <div className="oo-tile"><b>{dataOf(box, list).replace(/^on another box's database: /, "on ")}</b><span>data</span></div>
        {h && <div className="oo-tile" title={`repo ${h.repoCommit}`}><b>{h.runningCommit || "unknown"}</b><span>{h.newCode ? `code · new ${h.repoCommit}` : "code"}</span></div>}
        {h && <div className="oo-tile"><b>{span(h.uptimeSeconds)}</b><span>up for</span></div>}
        {h && <div className="oo-tile"><b>{h.runsGoing}</b><span>runs going</span></div>}
        {h && <div className="oo-tile"><b>{ago(h.lastSync)}</b><span>last sync</span></div>}
        {h && <div className="oo-tile"><b>{h.errors.count}</b><span>errors {h.errors.hours} h</span></div>}
        {h?.resources?.disks?.map((d) => <div key={d.drive} className="oo-tile"><b>{Math.round(d.freeGB)} GB</b><span>free {d.drive}</span></div>)}
        {h?.resources && !h.resources.error && <div className="oo-tile"><b>{Math.round(h.resources.ramGB * 10) / 10} GB</b><span>free RAM</span></div>}
      </div>
      {h?.resources?.low?.length ? <p className="oo-bad">New runs wait · {h.resources.low.join("; ")}</p> : null}
      {h?.lastRestart && <p className="ob2-line">Last restart · {h.lastRestart}</p>}
      {msg && <p className="oo-note">{msg}</p>}
      {st?.kind === "ok" && h?.hostBoxes?.map((x) => <HostRow key={x.name} bridge={box} name={x.name} host={x.host} />)}
    </div>
  );
}

type HostSleep = { name: string; at: string; ok: boolean; error?: string; setup?: string; mac?: string; to?: string[] };
/** a box with no bridge of its own, reached by this bridge over SSH (Health.tsx HostBox): Look, Sleep (asks again), Wake */
function HostRow({ bridge, name, host }: { bridge: Box; name: string; host: string }) {
  const [look, setLook] = useState<HostLook | null>(null), [busy, setBusy] = useState(false), [note, setNote] = useState("");
  const get = useCallback(() => { setBusy(true); setNote(""); postTo<HostLook>(bridge.url, "/host", { name, action: "look" }).then(setLook, (e) => setNote(err(e))).finally(() => setBusy(false)); }, [bridge, name]);
  const sleep = () => postTo<HostSleep>(bridge.url, "/host", { name, action: "sleep", confirm: true })
    .then((r) => setNote(r.ok ? `sleep asked ${tm(r.at)}` : `${r.error ?? "refused"}${r.setup ? ` · run once on ${name}: ${r.setup}` : ""}`), (e) => setNote(err(e)));
  const wake = () => { setBusy(true); postTo<HostSleep>(bridge.url, "/host", { name, action: "wake" })
    .then((r) => { setNote(r.ok ? `magic packet sent ${tm(r.at)} to ${r.mac}` : r.error ?? "refused"); if (r.ok) setTimeout(get, 30_000); }, (e) => setNote(err(e))).finally(() => setBusy(false)); };
  return (
    <div className="ob2-host" data-host={name}>
      <div className="oo-field"><b>{name}</b><em>{host}{look ? ` · ${look.ok ? `up ${span(look.uptimeS ?? 0)}` : "no answer"} · ${tm(look.at)}` : ""}</em>
        <span className="oo-acts">
          <button className="oo-b oo-st oo-small" data-act="host-look" disabled={busy} onClick={get}>{busy ? "Asking" : "Look"}</button>
          <TwoPress label="Sleep" act="host-sleep" run={sleep} title={`Everything on ${name} stops until it wakes`} />
          <button className="oo-b oo-go2 oo-small" data-act="host-wake" disabled={busy} onClick={wake}>Wake</button>
        </span></div>
      {look?.ok && <p className="ob2-line">Load {look.load?.join(" · ")} on {look.cores} cores · free RAM {Math.round((look.ramGB ?? 0) * 10) / 10} of {Math.round((look.ramTotalGB ?? 0) * 10) / 10} GB
        {look.gpus?.map((g) => ` · ${g.name} ${g.usePct}% · ${g.tempC} °C`).join("")}{look.wake?.mac ? ` · wake on Wi-Fi ${wifiWakeOn(look.wake.wifiWake) ? "on" : "off"}` : ""}</p>}
      {note && <p className="oo-note">{note}</p>}
    </div>
  );
}

type FirestoreUsage = { today: { reads?: number; writes?: number; deletes?: number }; freeTier: Record<string, number>; checkedAt: string; counted: boolean };
/** the usage check (UsageCheck.tsx): the Claude plan windows on every plugged box, Firestore against the free tier; nothing is stored */
function UsagePart() {
  const [claude, setClaude] = useState<FromBox<ClaudeUsage>[] | string | null>(null);
  const [fire, setFire] = useState<FromBox<FirestoreUsage>[] | string | null>(null);
  const [docs, setDocs] = useState<number | null>(null), [reads, setReads] = useState(0), [busy, setBusy] = useState("");
  const checkClaude = () => { setBusy("claude"); bridgePostEach<ClaudeUsage>("/usage", { what: "claude" }).then(setClaude, (e) => setClaude(err(e))).finally(() => setBusy("")); };
  const checkFire = () => { setBusy("fire"); setReads(pageReads());
    Promise.all([bridgePostEach<FirestoreUsage>("/usage", { what: "firestore" }).then(setFire, (e) => setFire(err(e))),
      countAll().then((c) => setDocs(Object.values(c).reduce((a, b) => a + b, 0)), () => setDocs(null))]).finally(() => setBusy("")); };
  const list = Array.isArray(fire) ? fire : [];
  const tier = list.find((a) => a.got)?.got?.freeTier ?? null;
  return (
    <div className="oo-part" data-band="info" data-part="usage">
      <h4><span>Usage check</span><span className="oo-acts">
        <button className="oo-b oo-go oo-small" data-act="usage-claude" disabled={!!busy} onClick={checkClaude}>{busy === "claude" ? "Checking" : "Check Claude"}</button>
        <button className="oo-b oo-go oo-small" data-act="usage-firestore" disabled={!!busy} onClick={checkFire}>{busy === "fire" ? "Checking" : "Check Firestore"}</button></span></h4>
      {typeof claude === "string" && <p className="oo-bad">{claude}</p>}
      {Array.isArray(claude) && claude.map(({ box, got, error }) => (
        <div key={box} className="ob2-usage" data-usage-box={box}>
          <p><b>{box}</b>{got ? ` · plan ${got.plan ?? "unknown"} · checked ${dt(got.checkedAt)} · ${sourceWords(got)}` : ""}</p>
          {!got ? <p className="oo-bad">{error}</p> : got.windows.length === 0 ? <p className="oo-note">No limit window.</p>
            : got.windows.map((w) => <Bar key={w.key} label={w.label} pct={w.percent} value={`${w.percent.toFixed(0)}% used`} sub={[left(w.resetsAt), w.resetsAt ? `resets ${dt(w.resetsAt)}` : "", w.locked ? `locked: ${w.locked}` : ""].filter(Boolean).join(" · ")} />)}
        </div>
      ))}
      {typeof fire === "string" && <p className="oo-bad">{fire}</p>}
      {silent(list).length > 0 && <p className="oo-bad">Not counted · {silent(list).join(" · ")}</p>}
      {tier && <div className="ob2-usage" data-usage-firestore>
        {(["reads", "writes", "deletes"] as const).map((k) => { const s = sumOf(list, k), n = s.total + (k === "reads" ? reads : 0);
          return <Bar key={k} label={`${k} today`} pct={(n / tier[k]) * 100} value={`${nf(n)} of ${nf(tier[k])}`} sub={s.parts.map((p) => `${p.box} ${nf(p.n)}`).join(" + ") + (k === "reads" ? ` + this tab ${nf(reads)}` : "")} />; })}
        {docs != null && <p className="ob2-line">stored · {nf(docs)} documents</p>}
      </div>}
      {(Array.isArray(claude) || tier) && <ul className="ob2-legend"><li><i className="ob2-ok" />under 50% used</li><li><i className="ob2-warm" />50 to 80%</li><li><i className="ob2-hot" />80% and over</li></ul>}
    </div>
  );
}
function Bar({ label, pct, value, sub }: { label: string; pct: number; value: string; sub: string }) {
  const p = Math.max(0, Math.min(100, pct));
  return (
    <div className="ob2-bar">
      <div className="ob2-bar-head"><span>{label}</span><b>{value}</b></div>
      <div className="ob2-track"><div className={"ob2-fill ob2-" + tone(p)} style={{ width: `${p}%` }} /></div>
      {sub && <p className="ob2-line">{sub}</p>}
    </div>
  );
}
