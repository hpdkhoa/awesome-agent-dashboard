import { useEffect, useState } from "react";
import { sendLedger, sendPlanMessage, useCommand, useLedger, type Plan, type PlanVersion } from "./data";
import { dt as when } from "./fmt";
import { buildLocked, closed, counts, featureRows, ledgerExtra, OP_NAME, resumeLedger, roundLine, slotOps, slotRow, type Ledger, type LedgerOp } from "./ledger";
import { Section } from "./Section";

// The Ledger section of a plan (ledger.ts; plan 744e27b6 s7). The step: "A folded Ledger section on the plan: one row
// per slot with its state, the owner's words and the round that closed it; the count per round ("open 6 -> 2"); a Waive
// tick, owner only. [...] a Tick on an assumed slot, an Ask again on a closed slot, and one row per feature with its spec
// line and an Approve button, all owner only, each sending the bridge's ledger command; the section shows what still
// locks Build (ledger.view buildLocked)."
// Owner only: the page is the owner's (owner.ts), and each press is a command the bridge runs as the owner's move
// (runs.py _ledger); a session has no such call. The page never writes the ledger itself.
export type Press = { op: LedgerOp; slot?: string; feature?: string };
const isDate = (v?: string) => !!v && !Number.isNaN(Date.parse(v)); // an answer with no readable time shows none
const pressKey = (p: Press) => `${p.op}:${p.slot ?? ""}:${p.feature ?? ""}`;

// The section's body, drawn from the record alone (tested without a store: tests/ledger.card.test.ts).
export function LedgerBody({ led, features, press, sent, error, resume, resumed }: {
  led: Ledger; features: string[]; press?: (p: Press) => void; sent?: string; error?: string;
  resume?: (text: string) => void; resumed?: boolean;
}) {
  const [ask, setAsk] = useState(""); // the slot whose Ask again waits for a second press: it empties the slot
  const c = counts(led);
  const locks = buildLocked(led, features);
  const specs = featureRows(led, features);
  const busy = !!sent || !press;
  const names = new Map(led.slots.map((s) => [s.id, s.name]));
  const next = resumeLedger(led, features);
  return (
    <div className="ledger">
      <div className={locks.length ? "ledger-lock locked" : "ledger-lock"} data-ledger="lock">
        <b>{locks.length ? "Build is locked" : "Nothing in the ledger locks Build"}</b>
        {locks.length > 0 && <ul>{locks.map((l) => <li key={l}>{l}</li>)}</ul>}
      </div>
      <div className="ledger-resume" data-ledger="resume">
        <button className="chip" disabled={!next.todo.length || !resume || resumed} data-press="resume"
          onClick={() => resume?.(next.text)}>Resume ledger</button>{" "}
        {resumed ? <span className="small muted">Sent to the plan's session</span>
          : next.todo.length ? <span className="small muted">The session will {next.todo.join("; ")}</span>
          : <span className="small muted">Nothing for the session to do</span>}
        {next.owner.length > 0 && <div className="small muted" data-ledger="owner-waits">Waits for you: {next.owner.join("; ")}</div>}
      </div>
      <p className="small muted" data-ledger="counts">
        Slots: open {c.open} · answered {c.answered} · assumed, to tick {c.assumed} · ticked {c.ticked} · waived {c.waived}
      </p>

      <h4>Slots ({led.slots.length})</h4>
      <ul className="ledger-rows">
        {led.slots.map((s) => {
          const r = slotRow(s);
          return (
            <li key={s.id} data-slot={s.id} className={closed(s) ? "done" : ""}>
              <div className="ledger-head">
                <b>{s.name}</b> <span className={"pill " + (closed(s) ? "closed" : s.state === "assumed" ? "wait" : "open")} data-state={s.state}>{r.state}</span>
                {r.closedBy && <span className="small muted"> closed by {r.closedBy}{s.state === "answered" && isDate(s.at) ? `, ${when(s.at!)}` : ""}</span>}
              </div>
              <div className="small muted">{s.asks}</div>
              {r.words && (
                <div className="ledger-words">
                  <span className="small muted">{r.whose === "owner" ? "Your words: " : "The session assumes: "}</span>“{r.words}”
                </div>
              )}
              {s.state === "assumed" && s.ticked?.words && <div className="small muted">Your tick: “{s.ticked.words}”</div>}
              {s.recordError && <div className="small bad">Not saved in the KB: {s.recordError}</div>}
              {s.record && <div className="small muted">KB decision {s.record}</div>}
              <div className="chips">
                {slotOps(s).map((op) =>
                  op === "waive" ? (
                    <label key={op} className="ledger-tick">
                      <input type="checkbox" checked={false} disabled={busy} data-press={`waive:${s.id}`}
                        onChange={() => press?.({ op, slot: s.id })} /> Waive
                    </label>
                  ) : op === "tick" ? (
                    <button key={op} className="chip" disabled={busy} data-press={`tick:${s.id}`} onClick={() => press?.({ op, slot: s.id })}>Tick: agree</button>
                  ) : ask === s.id ? (
                    <span key={op} className="small">
                      The slot is emptied and asked again; what it held stays in its history.{" "}
                      <button className="chip" disabled={busy} data-press={`reopen:${s.id}`} onClick={() => (setAsk(""), press?.({ op, slot: s.id }))}>Yes, ask again</button>{" "}
                      <button className="chip second" onClick={() => setAsk("")}>Cancel</button>
                    </span>
                  ) : (
                    <button key={op} className="chip second" disabled={busy} data-ask={s.id} onClick={() => setAsk(s.id)}>Ask again</button>
                  ),
                )}
                {sent && sent.endsWith(`:${s.id}:`) && <span className="small muted">Sent</span>}
              </div>
            </li>
          );
        })}
      </ul>

      <h4>Rounds ({led.rounds.length})</h4>
      {led.rounds.length === 0 && <p className="small muted">No round asked yet.</p>}
      <ul className="ledger-rounds">
        {led.rounds.map((r) => (
          <li key={r.n} data-round={r.n}>
            <b>Round {r.n}</b>: {roundLine(r)} <span className="small muted">· asked: {r.asked.map((a) => names.get(a) ?? a).join(", ")} · {when(r.at)}</span>
          </li>
        ))}
      </ul>

      <h4>Features and spec lines ({specs.length})</h4>
      {specs.length === 0 && <p className="small muted">The plan's board has no feature yet.</p>}
      <ul className="ledger-rows">
        {specs.map((f) => (
          <li key={f.feature} data-feature={f.feature} className={f.approved ? "done" : ""}>
            <div className="ledger-head">
              <b>{f.feature}</b>{" "}
              <span className={"pill " + (f.approved ? "closed" : f.line ? "wait" : "open")}>
                {f.approved ? "approved" : f.line ? "waits for your approval" : "no spec line yet"}
              </span>
              {f.approved && f.at && <span className="small muted"> {when(f.at)}</span>}
            </div>
            {f.line ? <div className="ledger-words">{f.line}</div> : <div className="small muted">The session writes what this feature must do; then you approve it here.</div>}
            {f.line && !f.approved && (
              <div className="chips">
                <button className="chip" disabled={busy} data-press={`approve_spec:${f.feature}`} onClick={() => press?.({ op: "approve_spec", feature: f.feature })}>Approve</button>
                {sent === pressKey({ op: "approve_spec", feature: f.feature }) && <span className="small muted">Sent</span>}
              </div>
            )}
          </li>
        ))}
      </ul>
      {error && <p className="bad small" data-ledger="error">{error}</p>}
    </div>
  );
}

export function LedgerSection({ plan, v }: { plan: Plan; v?: PlanVersion }) {
  const led = useLedger(plan.id);
  const [sent, setSent] = useState<{ id: string; key: string; at: string } | null>(null);
  const [error, setError] = useState("");
  const [resumed, setResumed] = useState(""); // the ledger's updatedAt when Resume was pressed; a change frees the button
  const cmd = useCommand(sent?.id ?? "");
  const features = (v?.parts?.board?.product ?? []).map((f) => f.feature);
  // the press is over when the bridge changed the ledger, or refused the command
  useEffect(() => {
    if (!sent) return;
    if (cmd?.status === "failed") {
      setError(`Refused: ${cmd.error ?? "no reason given"}`);
      setSent(null);
    } else if (led && (led.updatedAt ?? "") !== sent.at) setSent(null);
  }, [cmd, led, sent]);
  useEffect(() => { if (resumed && led && (led.updatedAt ?? "") !== resumed) setResumed(""); }, [led, resumed]);
  // Resume ledger: an Action message to the plan's session (data.ts sendPlanMessage), its text from resumeLedger
  const resume = (text: string) => {
    setError("");
    setResumed(led?.updatedAt || "sent");
    sendPlanMessage(plan, "action", text).catch((e) => (setResumed(""), setError(String((e as { code?: string })?.code ?? e))));
  };
  const press = (p: Press) => {
    setError("");
    const key = pressKey(p);
    setSent({ id: "", key, at: led?.updatedAt ?? "" });
    sendLedger(plan, p.op, p, OP_NAME[p.op]).then(
      (id) => setSent((s) => (s && s.key === key ? { ...s, id } : s)),
      (e) => (setSent(null), setError(String((e as { code?: string })?.code ?? e))),
    );
  };
  return (
    <Section id="plan.ledger" title="Ledger" open={false}
      extra={led === undefined ? "reading" : led === null ? "none: this plan is not locked by it" : ledgerExtra(led, features)}>
      {led === null && <p className="muted small">This plan was opened before the idea ledger: it has no slots, and nothing of the ledger locks Build.</p>}
      {led && <LedgerBody led={led} features={features} press={press} sent={sent?.key} error={error}
        resume={plan.sessionId ? resume : undefined} resumed={!!resumed} />}
    </Section>
  );
}
