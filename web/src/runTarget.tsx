// Where a run goes, picked the same way on every place that starts one (the owner, 2026-12-09: "I'll need to config where
// will run the message, which bridge and which provider which model"; "I want the bridge and the list will be auto
// discovery as each bridge available work"; picker shape "A: hayaku order everywhere"): Bridge, then Provider, then
// Model, then Effort. Every list comes from what the bridges publish (status.py providers); the page keeps none.
// Places tied to a Claude session ("A: Claude only there") fix the bridge to the session's and the provider to Claude.
import { useEffect, useState } from "react";
import { BoxTag, useLooks } from "./boxLook";
import { lookFor } from "./look";
import { registry, type Box } from "./bridge";
import {
  BRIDGE_LIVE_S, DEFAULT_EFFORT, DEFAULT_MODEL, setBoxPrefs, useMachines, useRunPrefs,
  type BoxPrefs, type ProviderName, type Providers, type ProvModel, type RunWith,
} from "./data";

export const PROVIDERS: [ProviderName, string][] = [["local", "LOCAL"], ["claude", "CLAUDE"], ["cloud", "CLOUD"]];

export type Bridge = { name: string; online: boolean; providers: Providers | null; folders: { workType: string; path: string }[] };

// Every bridge the page knows: the plugged ones in the registry and every one that publishes a machines record, each
// with whether it is online now and what it says it can run. A bridge too old to publish providers says null.
export function useBridges(): Bridge[] {
  const machines = useMachines();
  const [reg, setReg] = useState<Box[]>([]);
  const [now, setNow] = useState(Date.now());
  useEffect(() => {
    let live = true;
    registry().then((b) => live && setReg(b));
    const t = setInterval(() => setNow(Date.now()), 60000);
    return () => ((live = false), clearInterval(t));
  }, []);
  const names = [...new Set([...reg.filter((b) => b.plugged !== false).map((b) => b.name), ...(machines ?? []).map((m) => m.name)])];
  return names.sort().map((name) => {
    const m = (machines ?? []).find((x) => x.name === name);
    const age = m?.seenAt ? (now - Date.parse(m.seenAt)) / 1000 : null;
    // or its registry entry, written every 15 minutes (registry.py KEEPALIVE_SECONDS), when its own record is not read
    const r = reg.find((b) => b.name === name)?.seenAt;
    const regAge = r ? (now - Date.parse(r)) / 1000 : null;
    return { name, online: (age != null && age < BRIDGE_LIVE_S) || (regAge != null && regAge < 900 + BRIDGE_LIVE_S), providers: m?.avatar?.providers ?? null, folders: m?.folders ?? [] };
  });
}

const OLD = "old bridge code, press Update in the Resource manager";
// a provider with no models list comes from a bridge on older code (before c0ca370): it says on, but lists nothing to pick
export const provOf = (b: Bridge | undefined, p: ProviderName) => {
  const x = b?.providers?.[p];
  return !b ? { ok: false, why: "pick a bridge", models: [] as ProvModel[] }
    : !x || !Array.isArray(x.models) ? { ok: false, why: OLD, models: [] as ProvModel[] }
    : { ok: !!x.ok, why: x.why || "", models: x.models };
};

export type Target = { box: string; provider: ProviderName | ""; model: string; effort: string; server: string;
  models: ProvModel[]; efforts: string[] | null; bridge?: Bridge; why: string };
export type Raw = { box?: string; provider?: ProviderName; model?: string; effort?: string };

// The picks as they stand: the owner's own pick, else this bridge's run setting, else the owner's first picks when the
// bridge lists them (Claude only). why: what still keeps it from sending ("" = ready).
export function resolve(bridges: Bridge[], prefs: Record<string, BoxPrefs>, raw: Raw, fixedBox = "", claudeOnly = false): Target {
  const box = fixedBox || raw.box || (bridges.find((b) => b.online) ?? bridges[0])?.name || "";
  const bridge = bridges.find((b) => b.name === box);
  const mine = prefs[box] ?? {};
  const allowed = (p?: ProviderName) => !!p && (!claudeOnly || p === "claude") && provOf(bridge, p).ok;
  const provider: ProviderName | "" = claudeOnly ? "claude"
    : allowed(raw.provider) ? raw.provider! : allowed(mine.provider) ? mine.provider!
    : allowed("claude") ? "claude" : allowed("local") ? "local" : "";
  const models = provider ? provOf(bridge, provider).models : [];
  const kept = provider ? mine[provider] ?? {} : {};
  const has = (n?: string) => !!n && models.some((m) => m.name === n);
  const model = has(raw.model) ? raw.model! : has(kept.model) ? kept.model! : provider === "claude" && has(DEFAULT_MODEL) ? DEFAULT_MODEL : "";
  const m = models.find((x) => x.name === model);
  const efforts = m ? m.efforts ?? null : null;
  const okEffort = (e?: string) => !!e && !!efforts?.includes(e);
  const effort = okEffort(raw.effort) ? raw.effort! : okEffort(kept.effort) ? kept.effort!
    : provider === "claude" && okEffort(DEFAULT_EFFORT) ? DEFAULT_EFFORT : "";
  const why = !box ? "no bridge yet: start a bridge first"
    : claudeOnly && !provOf(bridge, "claude").ok ? `no Claude on ${box}: ${provOf(bridge, "claude").why}`
    : !provider ? `nothing to run on ${box}`
    : !model ? "pick a model"
    : efforts === null && provider === "local" ? "the bridge did not say this model's efforts"
    : efforts && efforts.length && !effort ? "pick an effort" : "";
  return { box, provider, model, effort, server: m?.server ?? "", models, efforts, bridge, why };
}

export function useRunTarget(fixedBox = "", claudeOnly = false) {
  const bridges = useBridges();
  const prefs = useRunPrefs();
  const [raw, setRaw] = useState<Raw>({});
  const t = resolve(bridges, prefs?.boxes ?? {}, raw, fixedBox, claudeOnly);
  return { t, raw, setRaw, bridges };
}

// P1 dropdowns (the owner, 2026-12-12: "Short text in the box"): the box shows the short name; the long part (online,
// the full model id, its server and size) shows as a line of text under the picks, so nothing is cut in the box.
export const shortModel = (n: string) => { const m = n.match(/^claude-([a-z]+)-(\d+)-(\d+)$/); return m ? `${m[1]} ${m[2]}.${m[3]}` : n; };
export const folderShort = (f: { workType?: string; path: string }) => f.workType || f.path.split(/[\/]/).filter(Boolean).pop() || f.path;

export function PlanSetupHints({ t, hasFolder }: { t: Target; hasFolder: boolean }) {
  const claude = provOf(t.bridge, "claude");
  return (
    <>
      {t.bridge && !claude.ok && claude.why === "no Claude CLI on this box" && (
        <p className="small">On {t.box}, <a href="https://code.claude.com/docs/en/setup" target="_blank" rel="noreferrer">install Claude Code</a>,
          run <code>claude</code> to sign in, then restart the bridge so it can find the CLI.</p>
      )}
      {t.bridge && !hasFolder && (
        <p className="small">No work folder is reported by {t.box}. On that machine, add a project folder to
          <code> WORK_ROOTS</code> in the repository&apos;s <code>.env</code>, for example <code>WORK_ROOTS=project=C:\Projects\my-project</code> on Windows
          or <code>WORK_ROOTS=project=/path/to/project</code> on Linux or macOS.
          Keep any existing entries separated by semicolons, then restart the bridge.</p>
      )}
    </>
  );
}

// Off providers with the same reason share one line (the owner, 2026-12-15: "this note is too long, need to simplicity it").
const whyGroups = (b: Bridge | undefined, off: typeof PROVIDERS) => {
  const g = new Map<string, string[]>();
  for (const [p, l] of off) { const w = provOf(b, p).why; g.set(w, [...(g.get(w) ?? []), l]); }
  return [...g].map(([w, ls]) => `${ls.join(", ")} off: ${w}`).join(" · ");
};

// The four picks in the owner's order. Off providers stay visible, greyed, with why.
export function RunTargetPicker({ t, bridges, set, fixedBox = false, claudeOnly = "", compact = false }: {
  t: Target; bridges: Bridge[]; set: (r: Raw) => void; fixedBox?: boolean; claudeOnly?: string; compact?: boolean;
}) {
  const off = PROVIDERS.filter(([p]) => !provOf(t.bridge, p).ok);
  const looks = useLooks(); // the box shows the bridge's shown name (the owner's look); its own name and state go below
  const pm = t.models.find((x) => x.name === t.model);
  const full = [t.bridge && !fixedBox ? `${t.box} ${t.bridge.online ? "online" : "offline"}` : "",
    pm ? [pm.name, pm.server && pm.server !== "ollama" ? pm.server : "", pm.params ?? ""].filter(Boolean).join(" · ") : ""].filter(Boolean).join(" · ");
  return (
    <div className={"run-target" + (compact ? " compact" : "")} data-mark="run-target">
      <span className="label">Run on</span>
      {fixedBox ? <BoxTag name={t.box} /> : (
        <select value={t.box} aria-label="bridge" onChange={(e) => set({ box: e.target.value })}>
          {!bridges.length && <option value="">no bridge yet</option>}
          {bridges.map((b) => <option key={b.name} value={b.name}>{lookFor(looks, b.name).label}</option>)}
        </select>
      )}
      <span className="prov-pick" role="group" aria-label="provider">
        {PROVIDERS.map(([p, l]) => {
          const ok = provOf(t.bridge, p).ok && (!claudeOnly || p === "claude");
          return (
            <button key={p} type="button" className={"chip" + (t.provider === p ? " on" : "")} disabled={!ok}
              title={ok ? "" : claudeOnly && p !== "claude" ? claudeOnly : provOf(t.bridge, p).why}
              onClick={() => set({ box: t.box, provider: p })}>{l}</button>
          );
        })}
      </span>
      <select value={t.model} aria-label="model" disabled={!t.provider} onChange={(e) => set({ box: t.box, provider: t.provider || undefined, model: e.target.value })}>
        <option value="">{t.provider ? "pick a model" : "pick a provider first"}</option>
        {t.models.map((m) => (
          <option key={m.name} value={m.name}>{shortModel(m.name)}</option>
        ))}
      </select>
      <select value={t.effort} aria-label="effort" disabled={!t.efforts?.length}
        onChange={(e) => set({ box: t.box, provider: t.provider || undefined, model: t.model, effort: e.target.value })}>
        {!t.model ? <option value="">pick a model first</option>
          : t.efforts === null ? <option value="">efforts not known</option>
          : !t.efforts.length ? <option value="">no effort</option>
          : <>{!t.effort && <option value="">pick an effort</option>}{t.efforts.map((x) => <option key={x} value={x}>{x}</option>)}</>}
      </select>
      {full && <span className="muted small pick-full" data-mark="pick-full">{full}</span>}
      {!compact && !claudeOnly && off.length > 0 && (
        <span className="muted small prov-why">{whyGroups(t.bridge, off)}</span>
      )}
      {claudeOnly && !compact && <span className="muted small"> {claudeOnly}</span>}
    </div>
  );
}

// A place tied to a Claude session or plan: bridge and provider fixed, model and effort from that bridge's own list.
// value stays the RunWith the place sends; untouched, it shows what the bridge will use (its run setting).
export function ClaudePicker({ box, value, onChange, compact = false }: { box: string; value: RunWith; onChange: (w: RunWith) => void; compact?: boolean }) {
  const bridges = useBridges();
  const prefs = useRunPrefs();
  const t = resolve(bridges, prefs?.boxes ?? {}, { provider: "claude", model: value.model, effort: value.effort }, box, true);
  return (
    <RunTargetPicker t={t} bridges={bridges} fixedBox compact={compact} claudeOnly="a session keeps Claude"
      set={(r) => onChange({ ...value, model: r.model ?? t.model, effort: r.effort ?? (r.model && r.model !== t.model ? "" : t.effort) })} />
  );
}

// The run setting, one row per bridge (the owner, 2026-12-09: "A: per bridge"): what a new run on that bridge takes when
// its place picks nothing, and what the bridge itself uses for runs with no pick (runs.py run_with).
export function BridgeSettings() {
  const bridges = useBridges();
  const prefs = useRunPrefs();
  const [error, setError] = useState("");
  const save = (box: string, p: BoxPrefs) => setBoxPrefs(box, p).catch((e) => setError(String((e as { code?: string }).code ?? e)));
  return (
    <div className="bridge-settings" data-mark="bridge-settings">
      {bridges.map((b) => {
        const t = resolve(bridges, prefs?.boxes ?? {}, {}, b.name);
        return (
          <RunTargetPicker key={b.name} t={t} bridges={bridges} fixedBox
            set={(r) => {
              const provider = r.provider ?? (t.provider || undefined);
              if (!provider) return;
              if (provider !== t.provider) return void save(b.name, { provider }); // that provider's own picks stay
              const model = r.model ?? (provider === t.provider ? t.model : "");
              const effort = r.effort ?? (model === t.model ? t.effort : "");
              void save(b.name, { provider, [provider]: { model, effort } });
            }} />
        );
      })}
      {!bridges.length && <p className="muted small">no bridge yet</p>}
      {error && <p className="bad small">{error}</p>}
    </div>
  );
}

