// s4 intent box (plan 6ac2e964; the owner's words 2026-12-04: "how to prevent the missing in my prompt with edge cases
// because I worked with claude and even my dashboard plan mode but the result is not up with my expectation"). The s3
// eval scored the idea-shaper form best (goal, why, limits, done means: 2.08 of 5 against expert 1.75 and kid 0.79),
// so these fields ask for exactly that. The bridge (planfrom.intent_text) puts the filled ones into the prompt.
import { Section } from "./Section";
import { useKept } from "./kept";

export type Intent = Partial<Record<IntentKey, string>>;
export type IntentKey = "goal" | "why" | "limits" | "done" | "good" | "bad";
export const INTENT_FIELDS: [IntentKey, string, string][] = [
  ["goal", "Goal", "What you want, in one line"],
  ["why", "Why", "What it is for; who uses it and where"],
  ["limits", "Limits", "What it must not do or break; phone 390 px, cost, time"],
  ["done", "Done means", "How you will check it: what you will see when it works"],
  ["good", "Good result", "An example of a result you would accept"],
  ["bad", "Bad result", "An example of a result you would send back"],
];

/** The filled fields only; null when every field is empty (nothing goes to the bridge). */
export const filledIntent = (i: Intent): Intent | null => {
  const out: Intent = {};
  for (const [k] of INTENT_FIELDS) if ((i[k] ?? "").trim()) out[k] = i[k]!.trim();
  return Object.keys(out).length ? out : null;
};

/** One kept text box per field (kept.ts), so a reload never loses what was typed. */
export function useIntent(id: string): [Intent, (k: IntentKey, v: string) => void, () => void] {
  // one hook call per field, written out: React wants the same hooks in the same order on every draw, never in a loop
  const boxes: Record<IntentKey, ReturnType<typeof useKept>> = {
    goal: useKept(`${id}.intent.goal`), why: useKept(`${id}.intent.why`), limits: useKept(`${id}.intent.limits`),
    done: useKept(`${id}.intent.done`), good: useKept(`${id}.intent.good`), bad: useKept(`${id}.intent.bad`),
  };
  const value = Object.fromEntries(INTENT_FIELDS.map(([k]) => [k, boxes[k][0]])) as Intent;
  const set = (k: IntentKey, v: string) => boxes[k][1](v);
  const clear = () => INTENT_FIELDS.forEach(([k]) => boxes[k][2]());
  return [value, set, clear];
}

export default function IntentBox({ id, value, set, skip = [] }: {
  id: string; value: Intent; set: (k: IntentKey, v: string) => void; skip?: IntentKey[] }) {
  const fields = INTENT_FIELDS.filter(([k]) => !skip.includes(k));
  const filled = fields.filter(([k]) => (value[k] ?? "").trim()).length;
  return (
    <Section id={`${id}.intent`} title="Intent (optional)" extra={`${filled} of ${fields.length} filled`} open={false}>
      <p className="muted small">Goal, why, limits and what done means: the form that scored best in the prompt test. Empty fields are left out.</p>
      <div className="intent-box" data-intent={filled}>
        {fields.map(([k, label, hint]) => (
          <label key={k} className="intent-field">
            <span className="small">{label}</span>
            <textarea rows={2} value={value[k] ?? ""} placeholder={hint} data-intent-field={k}
              onChange={(e) => set(k, e.target.value)} />
          </label>
        ))}
      </div>
    </Section>
  );
}
