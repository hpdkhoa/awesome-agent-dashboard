// Fork a plan to a new goal (plan 765e20f1 s5, bridge forks.py; the owner, 2026-11-30: "fork the plan and do the new fork
// branch with another goal just use the old data"; "Fork takes its own copy."; 2026-12-01: "A session, at once."; "All
// carried."; "Its reported files.").
import { useState } from "react";
import { Section } from "./Section";
import { useKept } from "./kept";
import { dt } from "./fmt";
import { RunWithPicker } from "./Runs";
import { sizeText } from "./PlanFolders";
import { sendFork, useCommand, usePlan, usePlanCopies, usePlanForks, type Plan, type PlanCopy, type PlanResult, type RunWith } from "./data";

export const GOAL_LIMIT = 4000;

// on a result: the goal, then one press
export function ForkBox({ plan, r, copy, can }: { plan: Plan; r: PlanResult; copy?: PlanCopy; can: boolean }) {
  const [open, setOpen] = useState(false);
  const [goal, setGoal, sent] = useKept(`fork.${r.id}`);
  const [w, setW] = useState<RunWith>({});
  const [cmd, setCmd] = useState("");
  const c = useCommand(cmd);
  const busy = !!cmd && (!c || c.status === "new" || c.status === "running");
  const long = goal.trim().length > GOAL_LIMIT;
  const takes = copy?.state === "ready" ? "its own copy of this run's files" : "copies of the files this run's reports name; its runs start from the real folder";
  const go = () => sendFork(plan, r, goal.trim(), w).then((id) => (setCmd(id), setOpen(false)));
  return (
    <div className="fork-box" data-fork-box={r.id}>
      <div className="actions">
        <button data-fork disabled={busy || !can} title="A new plan with your goal, from this run; this plan is not changed" onClick={() => setOpen(!open)}>Fork to a new goal</button>
      </div>
      {open && (
        <div className="fork-goal">
          <textarea data-fork-goal rows={3} value={goal} placeholder="The fork's goal, in your words" onChange={(e) => setGoal(e.target.value)} />
          <ul className="small muted">
            <li>Opens in Explore; no step runs</li>
            <li>Takes {takes}</li>
            <li>Every rule and lesson of this plan goes with it</li>
            <li>A session starts at once and drafts its six parts</li>
          </ul>
          <div className="actions">
            <RunWithPicker box={plan.machine} value={w} onChange={setW} session={plan.sessionId} />
            <button className="primary" data-fork-open disabled={!goal.trim() || long} onClick={() => go().then(sent)}>Open the fork</button>
            <button onClick={() => setOpen(false)}>Close</button>
            {long && <span className="bad small">{goal.trim().length} characters, {GOAL_LIMIT} at most</span>}
          </div>
        </div>
      )}
      {cmd && (
        <p className="small" data-fork-said>
          {busy ? "opening the fork" : c?.status === "failed" ? <span className="bad">{c.error}</span> : <>{c?.said} · <a href={`/?plan=${c?.newPlanId}`}>Open it</a></>}
        </p>
      )}
    </div>
  );
}

// on a plan: where it was forked from, what it took, and its own forks
export function ForkSection({ plan }: { plan: Plan }) {
  const forks = usePlanForks(plan);
  const copies = usePlanCopies(plan.forkOf ? plan.id : undefined);
  const f = plan.forkOf;
  const parent = usePlan(f?.planId ?? null); // its name now; gone: the name it had at the fork
  const start = f && copies.find((c) => c.id === f.copyId);
  if (!f && !forks.length) return null;
  return (
    <Section id={`plan.fork.${plan.id}`} title="Forks" extra={[f ? `from ${f.stepId} run ${f.run}` : "", forks.length ? `${forks.length} of this plan` : ""].filter(Boolean).join(" · ")}>
      {f && (
        <ul className="small" data-fork-of={f.planId}>
          <li>Goal
            <ul><li data-fork-goal-text style={{ whiteSpace: "pre-wrap" }}>{f.goal}</li></ul>
          </li>
          <li>Forked {dt(f.at)} from <a href={`/?plan=${f.planId}`}>{parent?.title ?? f.title}</a> v{f.version}, {f.stepId} run {f.run}; that plan is read, never changed</li>
          {start && (
            <li data-fork-start={start.state}>
              {start.reported ? "Its own copies of the reported files" : "Its own starting files"}: {start.files} files, {sizeText(start.bytes ?? 0)}, {start.seconds} s{start.state === "removed" ? " · removed" : ""}
              <ul>
                <li><code>{start.path}</code></li>
                {(start.reported ?? []).map((x) => <li key={x.copy}>{x.from} → {x.copy}</li>)}
                {(start.left ?? []).map((x) => <li key={x} className="muted">{x}: not copied (gone, a link, or outside the work folders)</li>)}
              </ul>
            </li>
          )}
        </ul>
      )}
      {forks.length > 0 && (
        <ul className="small" data-forks={forks.length}>
          {forks.map((p) => (
            <li key={p.id}>
              <a href={`/?plan=${p.id}`}>{p.title}</a> · {dt(p.createdAt)} · from {p.forkOf!.stepId} run {p.forkOf!.run}
              <ul><li style={{ whiteSpace: "pre-wrap" }}>{p.forkOf!.goal}</li></ul>
            </li>
          ))}
        </ul>
      )}
    </Section>
  );
}
