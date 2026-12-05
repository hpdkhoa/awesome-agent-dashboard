// s8 missed-expectation log (plan 6ac2e964; the owner's pick 2026-12-05 "Build now"): after a review, one line on what
// the result missed; the bridge (runsowner.py _missed) keeps it as a KB find that the edge-case round reads. Open by itself
// when the review failed or carries a note (how a miss is usually flagged); folded on a plain ok.
import { useState } from "react";
import { Section } from "./Section";

export type MissedKind = "edge case" | "limit" | "unstated goal";
export const MISSED_KINDS: MissedKind[] = ["edge case", "limit", "unstated goal"];
type Card = { verdict?: "done" | "failed" | null; answer?: { text?: string } | null;
  missed?: { kind: MissedKind; text: string; record: string } };

export function MissedLine<T extends Card>({ item, save }: { item: T; save: (item: T, kind: MissedKind, text: string) => Promise<unknown> }) {
  const [kind, setKind] = useState<MissedKind>("edge case");
  const [text, setText] = useState("");
  const [state, setState] = useState("");
  const flagged = item.verdict === "failed" || !!(item.answer?.text ?? "").trim();
  if (item.missed) {
    return (
      <Section id="inbox.missed" title="What was missing" extra={`saved as ${item.missed.record}`} open={false}>
        <p className="small"><b>{item.missed.kind}</b>: {item.missed.text}</p>
      </Section>
    );
  }
  return (
    <Section id="inbox.missed" title="What was missing?" extra="optional, one line" open={flagged}>
      <div className="part-kinds">
        {MISSED_KINDS.map((k) => (
          <button key={k} className={kind === k ? "chip on" : "chip"} onClick={() => setKind(k)}>{k}</button>
        ))}
      </div>
      <input className="missed-line" value={text} placeholder="e.g. step titles were hidden on my phone"
        onChange={(e) => (setText(e.target.value), setState(""))} />
      <div className="actions">
        <button disabled={!text.trim() || state === "sending"} onClick={() => {
          setState("sending");
          save(item, kind, text).then(() => setState("sent")).catch((e) => setState(String(e?.code ?? e)));
        }}>Save</button>
        {state && <span className="small muted">{state === "sent" ? "sent; the bridge saves it" : state}</span>}
      </div>
    </Section>
  );
}
