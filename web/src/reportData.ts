// The Report tab's rows, asked from every plugged bridge (POST /usage {what: "report"}; bridge otel.py report_rows):
// one slim list per bridge with each run's own numbers and no prompt. A list read through the data API stops at 500
// rows (found 2026-12-23: 469 of about 1,300 runs reached the page). Read when it opens and again every minute.
import { useEffect, useState } from "react";
import { bridgePostEach } from "./bridge";
import type { TelRun } from "./telemetry";

export const OLD_BRIDGE = "This bridge is older than the Report tab: restart it with Update in the Resource manager, then open Report again.";
const AGAIN_MS = 60_000;

export function mergeReport(answers: { box: string; got?: { runs?: TelRun[] }; error?: string }[]): { runs: TelRun[] | null; error: string } {
  const good = answers.filter((a) => a.got && Array.isArray(a.got.runs));
  if (!good.length) {
    const why = answers.map((a) => a.error ?? "no rows").join("; ");
    return { runs: null, error: /ask for claude or firestore/.test(why) ? OLD_BRIDGE : why || "No bridge answered." };
  }
  const seen = new Map<string, TelRun>();
  for (const a of good) for (const r of a.got!.runs!) if (!seen.has(r.id)) seen.set(r.id, r);
  return { runs: [...seen.values()], error: "" };
}

export function useReport(on: boolean, days = 14): { runs: TelRun[] | null; error: string } {
  const [state, setState] = useState<{ runs: TelRun[] | null; error: string }>({ runs: null, error: "" });
  useEffect(() => {
    if (!on) return;
    let live = true;
    const read = () => bridgePostEach<{ runs?: TelRun[] }>("/usage", { what: "report", days }).then(
      (a) => { if (live) setState((old) => { const next = mergeReport(a); return next.runs || !old.runs ? next : old; }); },
      (e) => { if (live) setState((old) => (old.runs ? old : { runs: null, error: String((e as Error).message ?? e) })); },
    );
    void read();
    const t = setInterval(read, AGAIN_MS);
    return () => { live = false; clearInterval(t); };
  }, [on, days]);
  return state;
}
