import { Section } from "./Section";
import { useCoordinator, type CoordItem } from "./data";
import { ago } from "./fmt";

// F7 Coordinator list (plan bf73af63; the owner, 2026-12-04, on F7's open item "No Coordinator list on the page":
// "build it"). Questions a run routed to "coordinator" never reach the inbox; the plan's own session answers them. This
// list shows each one with the session's answer, so the owner can see what was decided without being asked.
function Row({ c }: { c: CoordItem }) {
  const a = c.answer;
  const state = a ? "answered" : c.error ? "failed" : "waiting";
  return (
    <Section id={"coord." + c.id} title={c.title} extra={`${state} · ${ago(c.createdAt)}`} open={false}>
      <div className="small" data-coord={state}>
        <p className="muted">{c.planId ? `plan ${c.planId.slice(0, 8)}` : "no plan"}{c.stepId ? ` · step ${c.stepId}` : ""}</p>
        <p style={{ whiteSpace: "pre-wrap" }}>{c.text}</p>
        {(c.options ?? []).length > 0 && (
          <ul>
            {c.options!.map((o, i) => (
              <li key={i} className={a?.choice === o.label ? "coord-picked" : ""}>
                {o.label}{i === c.recommended ? " (recommended)" : ""}{a?.choice === o.label ? " ✓ picked" : ""}
              </li>
            ))}
          </ul>
        )}
        {a ? <p data-coord-answer><b>Answer by {a.by ?? "plan session"}{a.at ? ` · ${ago(a.at)}` : ""}:</b> {a.choice}{a.text ? `: ${a.text}` : ""}</p>
          : c.error ? <p className="end-guard">⚠ {c.error}</p> : <p className="muted">The plan session has not answered yet.</p>}
      </div>
    </Section>
  );
}

export function CoordinatorList() {
  const rows = useCoordinator();
  if (!rows) return null;
  const answered = rows.filter((c) => c.answer).length;
  return (
    <Section id="inbox.coordinator" title="Coordinator questions" extra={`${rows.length} · ${answered} answered by the plan session`} open={false}>
      <p className="muted small">Asked by runs and answered by the plan's own session; they never reach your inbox.</p>
      {rows.length === 0 ? <p className="muted small">None yet.</p> : rows.map((c) => <Row key={c.id} c={c} />)}
    </Section>
  );
}
