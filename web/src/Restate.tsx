// s6 restate check (plan 6ac2e964; the owner's words 2026-12-04: "how to prevent the missing in my prompt with edge
// cases"): the owner's quoted goal beside the plan's restate; each owner word the restate never covers is marked
// (bridge restate.py gives the gaps, compared by the same light stem).
import { Section } from "./Section";

export type RestateData = { text: string; quote: string; gaps: string[] };

export const stemOf = (w: string) => {
  const x = w.toLowerCase();
  for (const end of ["ing", "ies", "ed", "es", "s"]) {
    if (x.length > end.length + 3 && x.endsWith(end)) return x.slice(0, -end.length) + (end === "ies" ? "y" : "");
  }
  return x;
};

export function RestateQuote({ quote, gaps }: { quote: string; gaps: string[] }) {
  const miss = new Set(gaps.map(stemOf));
  return <>{quote.split(/([A-Za-z][A-Za-z'-]{3,})/).map((part, i) =>
    i % 2 === 1 && miss.has(stemOf(part)) ? <mark key={i} className="gap" data-gap={part}>{part}</mark> : <span key={i}>{part}</span>)}</>;
}

export function RestateBox({ r }: { r: RestateData }) {
  return (
    <div className="board-box" data-restate={r.gaps.length}>
      <Section id="plan.board.restate" title="Restate check"
        extra={r.gaps.length ? `${r.gaps.length} of your words not covered` : "every word covered"}>
        <div className="restate">
          <div><p className="board-lab">Your words</p><p className="restate-quote"><RestateQuote quote={r.quote} gaps={r.gaps} /></p></div>
          <div><p className="board-lab">The plan says back</p><p>{r.text}</p></div>
        </div>
        {r.gaps.length > 0 && <p className="small need">Not covered: {r.gaps.join(", ")}</p>}
      </Section>
    </div>
  );
}
