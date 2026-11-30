// The lines of a step's check, who proves each, and where each stands; and how often the owner overruled the LLM check
// (the owner, 2026-12-01: "implement all as suggested order").
import { Md } from "./Markdown";
import { Section } from "./Section";
import { dt } from "./fmt";
import { linesOf, share, WHO, type CheckScore, type PlanProof, type ProofLine } from "./proof";

export function ProofLines({ proof, round, planId, stepId }: { proof?: ProofLine[] | null; round?: PlanProof; planId: string; stepId: string }) {
  const lines = linesOf(proof, round);
  if (!lines.length) return null;
  const ok = lines.filter((x) => x.state === "pass").length;
  return (
    <Section id={`plan.proof.${planId}.${stepId}`} open={false} title="Proof lines"
      extra={`${ok} of ${lines.length} proven${round?.fix ? ` · back with the run, try ${round.tries} of 2` : ""}`}>
      <ul className="small" data-proof={stepId}>
        {lines.map((x) => (
          <li key={x.id}>
            <span className={"check-chip " + (x.state === "open" ? "" : x.state)} data-line={x.state}>{x.state}</span>{" "}
            <b>{WHO[x.by]}</b> · <Md line text={x.line} />
            {x.command && <> · <code>{x.command}</code></>}
            {x.why && <span className="muted"> · {x.why}</span>}
          </li>
        ))}
      </ul>
    </Section>
  );
}

// 7: the score. Overruled: the check did not pass a step and you made it done, or it passed one and you failed it.
export function ScoreSection({ s, planId }: { s?: CheckScore | null; planId: string }) {
  const rows = s?.rows ?? [];
  if (!s || !rows.length) return null;
  return (
    <Section id={`plan.score.${planId}`} open={false} title="LLM check, how often you overrule it"
      extra={`${s.overruled} of ${s.answered} answered · ${share(s.overruled, s.answered)}`}>
      <ul className="small" data-score={planId}>
        <li>Verdicts: {rows.length}, {dt(rows[0].at)} to {dt(rows[rows.length - 1].at)}</li>
        <li>You answered: {s.answered}</li>
        <li>You overruled: {s.overruled} ({share(s.overruled, s.answered)}), lower is better</li>
        <li>Passes: {s.passes}, you failed {s.passesFailed} of them (too lenient when this grows)</li>
      </ul>
      <table className="small">
        <thead><tr><th>When</th><th>Step</th><th>LLM check</th><th>You</th><th>Overruled</th></tr></thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={i}><td>{dt(r.at)}</td><td>{r.stepId}</td><td>{r.llm}</td><td>{r.owner || "no answer"}</td><td>{r.overruled ? "yes" : "no"}</td></tr>
          ))}
        </tbody>
      </table>
    </Section>
  );
}
