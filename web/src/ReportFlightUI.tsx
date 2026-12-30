// The page side of the report flight (office3d/reportFlight.ts). The owner,
// 2026-12-31: "This is an animation script to see the progress of the report status, then after all done, everything fly
// back to the mothership and show the report in report hall with a report view show up." His pick "A": the flight plays
// until the report run ends; the return starts when the report card arrives. Skip sends everything back at once.
// FlightBar: the flight's state in a few words, Skip, and the watch on the leader's run and its card.
// TotalReport: a placeholder of the report view ("Total report"); another builder makes the real view (branch total-report).
// The owner's go, 2026-12-31: "done then push".
// openTotalReport is the ONE call the hall makes at the flight's end: wire it to the real view's open helper there.
import { useEffect, useRef, useState } from "react";
import { Popup } from "./Popup";
import { useRunById, type InboxItem } from "./data";
import { PanelHead } from "./OfficeOrch";

export type FlightCtl = { start: () => boolean; ret: (fast?: boolean) => void; now: () => Record<string, unknown>; end: (cb: (() => void) | null) => void };
export type Flight = { run: string; at: string; back: boolean; done: boolean };
const ENDED = new Set(["done", "failed", "lost", "stopped", "cancelled"]);

/** the leader's result card for a run: the newest result of its session since the ask (AskRow's rule, OfficeOrch.tsx) */
export function useFlightCard(run: string, at: string, items: InboxItem[]) {
  const r = useRunById(run), sid = run ? r?.sessionId : undefined;
  const card = sid ? items.filter((x) => x.kind === "result" && x.sessionId === sid && (x.createdAt ?? "") >= at.slice(0, 19)).sort((x, y) => (y.createdAt ?? "").localeCompare(x.createdAt ?? ""))[0] : undefined;
  return { card, run: r, ended: !!r && ENDED.has(r.status) };
}

const PHASE: Record<string, string> = { out: "Out to the town", jets: "Jets checking the houses", ship: "Mothership to a UI/UX fail", pods: "Pods down", wait: "Waiting for the report", back: "Back to the mothership", off: "Into the hall" };

export function FlightBar({ f, ctl, items, onBack }: { f: Flight; ctl?: FlightCtl; items: InboxItem[]; onBack: () => void }) {
  const [now, setNow] = useState<Record<string, unknown>>({});
  useEffect(() => { const k = setInterval(() => setNow(ctl?.now() ?? {}), 400); return () => clearInterval(k); }, [ctl]);
  const { card, ended } = useFlightCard(f.run, f.at, items);
  // the return starts when the report card arrives, or when the run ends without one
  useEffect(() => { if (!f.back && f.run && (card || ended)) { ctl?.ret(false); onBack(); } }, [!!card, ended, f.run, f.back]); // eslint-disable-line react-hooks/exhaustive-deps
  const ph = String(now.phase ?? "out"), n = (k: string) => Number(now[k] ?? 0), best = useRef(0); best.current = Math.max(best.current, n("landed"));
  const facts = [n("jets") ? `${best.current} of ${n("jets")} houses checked` : "", n("fails") ? `pods on ${n("fails")} UI/UX fail${n("fails") === 1 ? "" : "s"}` : "", card ? "report card in" : f.run ? "report running" : "starting the report"].filter(Boolean);
  return (
    <div className="rf-bar" role="status" data-rf={ph}>
      <b>{PHASE[ph] ?? ph}</b>
      <span>{facts.join(" · ")}</span>
      {!f.back && ph !== "back" && <button className="oo-b oo-st" title="Send every jet and pod back to the mothership now" onClick={() => { ctl?.ret(true); onBack(); }}>Skip</button>}
    </div>
  );
}

/** the one call that opens the report view at the flight's end (today the placeholder below) */
export function openTotalReport(p: { f: Flight; items: InboxItem[]; onClose: () => void; onOpenItem?: (id: string) => void }) { return <TotalReport {...p} />; }
/** PLACEHOLDER of the report view: the card when it is in, else the wait with a running bar */
export function TotalReport({ f, items, onClose, onOpenItem }: { f: Flight; items: InboxItem[]; onClose: () => void; onOpenItem?: (id: string) => void }) {
  const { card, run, ended } = useFlightCard(f.run, f.at, items);
  return (
    <Popup className="oo-panel oo-start rf-total" label="Total report" focus={false} onClose={onClose}>
      <PanelHead title="Total report" onClose={onClose} />
      {card ? <div className="rf-card"><b>{card.title}</b>{onOpenItem && <button className="oo-b oo-st" onClick={() => onOpenItem(card.id)}>Open the report</button>}</div>
        : <div className="rf-wait"><span>{!f.run ? "The report was not started" : ended ? "The run ended with no report card" : "Waiting for the report card"}</span>{f.run && !ended && <i className="rf-prog" aria-label="running" />}
          {run?.headline?.now && <em>{run.headline.now}</em>}</div>}
      <em className="guide">Placeholder of the report view</em>
    </Popup>
  );
}
