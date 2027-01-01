import { Fragment, useCallback, useEffect, useState } from "react";
import { postTo, type Box } from "./bridge";
import { dt, tm } from "./fmt";
import { Section } from "./Section";

// Temp clean-up (bridge cleanup.py). The owner, 2026-12-04: "current storage is a problem, add a tool to do the clean
// up storage in temp files with manual trigger on dashboar so I can start it"; "I want dashboard tool will work on where
// the dashboard or bridge config temp folder located, not single provide temp or os temp folder"; age "a and d" (older
// than 24 h, an age box here); "Delete for good". Scan lists the bridge's TEMP_DIR; Clean deletes the ticked items after
// one confirm tap. An item changed within the age, or with a running process inside it, is kept and can't be ticked.
// Fix 5 (2027-01-01, the clean that deleted assetlab and the aad-* worktrees): an item holding git work saved nowhere
// else is kept with its reason; an item holding scripts and notes in no git warns, is not ticked, and goes only on the
// owner's own tick (sent as "force"). Every row says why in words.

type Item = { name: string; bytes: number; files: number; newest: string; keep: string; warn?: string; skipped?: number;
  partial?: boolean };
type Scan = { at: string; root: string; hours: number; count: number; bytes: number; oldCount: number; oldBytes: number;
  warnCount?: number; items: Item[]; listed: number; stale?: boolean; error?: string };
type Clean = { at: string; hours: number; deleted: { name: string; bytes: number; forced?: string }[]; kept: { name: string; why: string }[];
  deletedBytes: number; freedBytes: number; error?: string };
type State = { root: string; refused: string; doing: string; progress: string; freeBytes: number; totalBytes: number;
  scan: Scan | null; clean: Clean | null };

const size = (n: number) =>
  n >= 1024 ** 3 ? `${(n / 1024 ** 3).toFixed(2)} GB` : n >= 1024 ** 2 ? `${(n / 1024 ** 2).toFixed(1)} MB` : `${Math.round(n / 1024)} KB`;

export function TempClean({ box }: { box: Box }) {
  const [st, setSt] = useState<State | null>(null);
  const [hours, setHours] = useState(24);
  const [pick, setPick] = useState<Set<string>>(new Set());
  const [ask, setAsk] = useState(false);
  const [error, setError] = useState("");
  const get = useCallback(
    () => postTo<State>(box.url, "/cleanup", { action: "state" }).then(setSt, (e) => setError(String((e as Error).message ?? e))),
    [box.url],
  );
  useEffect(() => {
    get();
  }, [get]);
  useEffect(() => {
    if (!st?.doing) return;
    const t = setTimeout(get, 2000); // scan or clean going: ask again until it is done
    return () => clearTimeout(t);
  }, [st, get]);
  const scanAt = st?.scan?.at;
  useEffect(() => {
    // a new scan ticks every item that may go; a warned item waits for the owner's own tick
    setPick(new Set((st?.scan?.items ?? []).filter((x) => !x.keep && !x.warn).map((x) => x.name)));
  }, [scanAt]); // eslint-disable-line react-hooks/exhaustive-deps
  const send = (body: object) => {
    setError("");
    postTo<State>(box.url, "/cleanup", body).then(setSt, (e) => setError(String((e as Error).message ?? e)));
  };
  const scan = st?.scan;
  const picked = (scan?.items ?? []).filter((x) => !x.keep && pick.has(x.name));
  const pickedBytes = picked.reduce((a, x) => a + x.bytes, 0);
  const forced = picked.filter((x) => x.warn);
  const busy = !!st?.doing;
  const flip = (n: string) =>
    setPick((s) => {
      const t = new Set(s);
      if (t.has(n)) t.delete(n);
      else t.add(n);
      return t;
    });
  return (
    <Section id={`tempclean-${box.name}`} open={false} title={<>Temp clean-up on {box.name}</>}
      extra={<span>{scan && !scan.error ? `${scan.oldCount} of ${scan.count} items can go · ${size(scan.oldBytes)}${scan.warnCount ? ` · ${scan.warnCount} hold work in no git` : ""}` : "not scanned"}</span>}>
      <div className="small" data-tempclean={box.name}>
        {st && (
          <p>
            Folder {st.root || "not set"}
            {st.totalBytes ? ` · free ${size(st.freeBytes)} of ${size(st.totalBytes)}` : ""}
          </p>
        )}
        {st?.refused && <p className="bad-text">{st.refused}</p>}
        <p>
          Older than{" "}
          <input type="number" min={1} step={1} value={hours} style={{ width: "5em" }} disabled={busy}
            onChange={(e) => setHours(Math.max(1, Number(e.target.value) || 24))} />{" "}
          h{" "}
          <button disabled={busy || !st || !!st.refused} onClick={() => send({ action: "scan", hours })}>
            {st?.doing === "scanning" ? "Scanning" : "Scan"}
          </button>{" "}
          {!ask ? (
            <button disabled={busy || !picked.length || !scan || scan.hours !== hours} onClick={() => setAsk(true)}>
              Clean {picked.length} ({size(pickedBytes)})
            </button>
          ) : (
            <>
              <span className="bad-text">
                Delete {picked.length} item(s), {size(pickedBytes)}, for good?
                {forced.length > 0 && ` ${forced.length} ${forced.length === 1 ? "item holds" : "items hold"} work in no git.`}
              </span>{" "}
              <button onClick={() => { setAsk(false); send({ action: "clean", hours, confirm: true, names: picked.map((x) => x.name), force: forced.map((x) => x.name) }); }}>
                Yes, delete
              </button>{" "}
              <button className="link" onClick={() => setAsk(false)}>Cancel</button>
            </>
          )}
        </p>
        {scan && scan.hours !== hours && !busy && <p className="muted">The age changed since the scan: scan again to clean.</p>}
        {busy && <p className="warn-text">{st!.doing} · {st!.progress || "starting"}</p>}
        {error && <p className="bad-text">{error}</p>}
        {st?.clean && (
          <Section id={`tempclean-${box.name}-last`} open title={<>Last clean · {tm(st.clean.at)}</>}
            extra={<span>{st.clean.error ? "failed" : `${st.clean.deleted.length} deleted · ${st.clean.kept.length} kept`}</span>}>
            {st.clean.error ? (
              <p className="bad-text">{st.clean.error}</p>
            ) : (
              <>
                <p>Deleted {size(st.clean.deletedBytes)} · free space up {size(Math.max(0, st.clean.freedBytes))}</p>
                {st.clean.kept.length > 0 && (
                  <ul>
                    {st.clean.kept.map((k) => (
                      <li key={k.name}>
                        {k.name}
                        <ul><li className="muted">{k.why}</li></ul>
                      </li>
                    ))}
                  </ul>
                )}
              </>
            )}
          </Section>
        )}
        {scan?.error && <p className="bad-text">Scan failed: {scan.error}</p>}
        {scan && !scan.error && (
          <Section id={`tempclean-${box.name}-items`} open={false}
            title={<>Items · scanned {tm(scan.at)}{scan.stale ? " (cleaned since)" : ""}</>}
            extra={<span>{scan.items.length}{scan.listed < scan.count ? ` of ${scan.count}` : ""} · {size(scan.bytes)}</span>}>
            <table className="small">
              <tbody>
                {scan.items.map((x) => (
                  <Fragment key={x.name}>
                    <tr data-temp-item={x.name}>
                      <td>
                        <input type="checkbox" disabled={!!x.keep || busy} checked={!x.keep && pick.has(x.name)} onChange={() => flip(x.name)}
                          aria-label={`${x.name}: ${x.keep ? "kept" : x.warn ? "warn" : "can go"}`} />
                      </td>
                      <td>{x.name}</td>
                      <td className="num" title={x.partial ? "not all measured: it changed within the age, so it is kept and the walk stopped"
                        : x.skipped ? `${x.skipped} junk folders (node_modules, .git ...) not measured` : undefined}>
                        {x.skipped || x.partial ? "over " : ""}{size(x.bytes)}</td>
                      <td className="num">{x.files} files</td>
                      <td className="num">{dt(x.newest)}</td>
                      <td className={x.keep ? "muted" : x.warn ? "warn-text" : ""}>{x.keep ? "kept" : x.warn ? "warn: tick it yourself" : "can go"}</td>
                    </tr>
                    {(x.keep || x.warn) && (
                      <tr data-temp-why={x.name}>
                        {/* the table scrolls sideways on a phone: the reason sticks to the left edge and keeps to the
                            visible width, so it reads without a sideways scroll */}
                        <td colSpan={6} className={x.keep ? "muted" : "warn-text"}>
                          <div style={{ position: "sticky", left: 0, maxWidth: "calc(100vw - 5rem)", overflowWrap: "anywhere" }}>
                            {x.keep ? `kept: ${x.keep}` : `warn: ${x.warn}`}
                          </div>
                        </td>
                      </tr>
                    )}
                  </Fragment>
                ))}
              </tbody>
            </table>
          </Section>
        )}
      </div>
    </Section>
  );
}
