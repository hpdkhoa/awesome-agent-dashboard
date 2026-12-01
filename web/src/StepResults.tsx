// The runs of one step, their reports side by side, and the owner's buttons on each (plan 765e20f1 s3, bridge moves.py and
// puts.py; the owner, 2026-11-30: "so I can choose which branch with the report I think good and continue the run, also
// work with backward move too"; "A button, only yours."; "You pick per file."; "Keep the old files.").
import { useState } from "react";
import { FoldAll, Section } from "./Section";
import { Md } from "./Markdown";
import { dt } from "./fmt";
import { startsFrom } from "./needs";
import { ForkBox } from "./Forks";
import { ExactFields } from "./PlanParts";
import { continueOn, places, useBoxesUp } from "./sends";
import { sizeText } from "./PlanFolders";
import { sendMove, sendPut, useCommand, usePlanCopies, usePlanPuts, type Plan, type PlanCopy, type PlanMove, type PlanPut, type PlanResult, type PlanStep } from "./data";

export const REPORTED = ["checking", "done", "failed"];
// the steps a run can go on to from a result: those that start from its step
export const nextSteps = (steps: { id: string }[], needs: Record<string, string[] | null>, id: string) =>
  steps.map((s) => s.id).filter((s) => startsFrom(steps, needs, s).includes(id));
export const fileKey = (f: { real: string; rel: string }) => `${f.real}|${f.rel}`;

type Props = { plan: Plan; stepId: string; steps: { id: string; title: string }[]; needs: Record<string, string[] | null>; sv?: PlanStep;
  results: PlanResult[]; copies: PlanCopy[]; moves: PlanMove[] };

export function StepResults({ plan, stepId, steps, needs, sv, results, copies, moves }: Props) {
  const mine = results.filter((r) => r.stepId === stepId);
  const puts = usePlanPuts(mine.length ? plan.id : undefined);
  if (!mine.length) return null;
  const back = moves.filter((m) => m.stepId === stepId);
  return (
    <Section id={`plan.results.${plan.id}.${stepId}`} title="Runs of this step" extra={`${mine.length} ${mine.length === 1 ? "run" : "runs"}`}>
      <div className="run-cards">
        {mine.map((r) => (
          <RunCard key={r.id} plan={plan} r={r} shown={sv?.resultId === r.id} byOwner={sv?.chosenBy === "owner"} next={nextSteps(steps, needs, stepId)}
            all={results} copy={copies.find((c) => c.id === r.id)} puts={puts} />
        ))}
      </div>
      {back.length > 0 && (
        <Section id={`plan.moves.${plan.id}.${stepId}`} title="Your moves on this step" extra={back.length} open={false}>
          <ul className="small">
            {back.map((m) => (
              <li key={m.id} data-move={m.kind}>
                {dt(m.at)} · {m.kind === "back" ? "went back to" : m.kind === "again" ? "ran again from the start of" : "continued from"} run {m.run}
                {m.kind === "continue" && m.next ? `, to ${m.next}` : ""}
                {m.cleared.length ? ` · waiting for a run from here: ${m.cleared.join(", ")}; their runs are kept` : ""}
              </li>
            ))}
          </ul>
        </Section>
      )}
    </Section>
  );
}

export function RunCard({ plan, r, shown, byOwner, next, all, copy, puts }: {
  plan: Plan; r: PlanResult; shown: boolean; byOwner: boolean; next: string[]; all: PlanResult[]; copy?: PlanCopy; puts: PlanPut[];
}) {
  const [to, setTo] = useState("");
  const [cmd, setCmd] = useState("");
  const [boxName, setBox] = useState("");
  const [press, setPress] = useState<"" | "going" | string>(""); // the press itself: the tickets, before the move's command
  const { boxes, up } = useBoxesUp();
  const c = useCommand(cmd);
  const busy = press === "going" || (!!cmd && (!c || c.status === "new" || c.status === "running"));
  const at = places(boxes, up, plan, copy);
  const box = at.find((b) => b.name === boxName) ?? at.find((b) => !b.why) ?? at[0];
  const off = box?.why ?? "";
  const said = REPORTED.includes(r.state) || (r.versions ?? []).some((v) => REPORTED.includes(v.state));
  const target = next.includes(to) ? to : next[0] ?? "";
  const go = (kind: "continue" | "again" | "back") => {
    setPress("going");
    (kind === "continue" && box ? continueOn(plan, r, target, box, boxes) : sendMove(plan, r, kind, kind === "continue" ? target : "")).then(
      (id) => (setCmd(id), setPress("")), (e) => (setCmd(""), setPress(String((e as Error).message ?? e))));
  };
  const from = (r.from ?? []).map((x) => all.find((y) => y.id === x)).filter((x): x is PlanResult => !!x);
  return (
    <div className={shown ? "run-card on" : "run-card"} data-result={r.id} data-shown={shown ? "1" : "0"}>
      <p className="run-head">
        <b>run {r.run}</b> <span className={"step-state " + (r.state || "now")}>{r.state || "started"}</span>
        {shown && <span className="tag" data-chosen={byOwner ? "owner" : "newest"}>{byOwner ? "chosen by you" : "shown: newest run"}</span>}
      </p>
      <p className="small muted">
        {r.machine} · {dt(r.startedAt)}{r.minutes != null ? ` · ${r.minutes} min` : ""} · from {from.length ? from.map((x) => `${x.stepId} run ${x.run}`).join(", ") : "the plan's own files"}
        {copy ? copy.state === "ready" ? ` · its copy: ${copy.files} files` : copy.state === "removed" ? " · its copy was removed" : "" : " · no copy"}
        {copy?.merge?.length ? " · joined" : ""}
      </p>
      <div className="run-report" data-report>{r.reply ? (r.report ? (
          <FoldAll.Provider value={false}>{/* side by side to compare: the fields start open */}
            <ExactFields r={r.report} plan={plan} />
            <Section id={`plan.results.reply.${r.id}`} title="Full reply, as written" extra={`${r.reply.length.toLocaleString()} chars`} open={false}><Md text={r.reply} cwd={copy?.cwd ?? plan.cwd} /></Section>
          </FoldAll.Provider>
        ) : <Md text={r.reply} cwd={copy?.cwd ?? plan.cwd} />) : <span className="muted small">no report yet</span>}</div>
      <div className="actions">
        <button className="primary" data-continue disabled={busy || !said || !next.length || !!off} title={off ? `On box ${box!.name}: ${off}` : next.length ? "This run is chosen, and the next step runs from its files" : "No step starts from this one"}
          onClick={() => go("continue")}>Continue from this{next.length === 1 ? ` to ${next[0]}` : ""}</button>
        {next.length > 1 && (
          <select value={target} aria-label="next step" onChange={(e) => setTo(e.target.value)}>{next.map((s) => <option key={s} value={s}>{s}</option>)}</select>
        )}
        {at.length > 0 && (
          <select data-box value={box!.name} aria-label="on which box" onChange={(e) => setBox(e.target.value)}>
            {at.map((b) => <option key={b.name} value={b.name} data-why={b.why}>on {b.name}{b.why ? `: ${b.why}` : copy && b.name !== copy.machine ? ", its copy is sent there first" : ""}</option>)}
          </select>
        )}
        <button data-again disabled={busy} title="One more run of this step, from what this run started from; nothing is chosen" onClick={() => go("again")}>Run this step again</button>
        <button data-back disabled={busy || !said} title="This run is chosen; the steps after it wait for a run from here. Nothing runs, nothing is deleted" onClick={() => go("back")}>Go back to here</button>
      </div>
      {off && <p className="small wait-fg" data-box-off>Continue on box {box!.name} is off: {off}</p>}
      {press && press !== "going" && <p className="small bad" data-press-error>{press}</p>}
      {at.length > 0 && <Sent plan={plan} r={r} />}
      {cmd && <p className="small" data-said>{busy ? "sent…" : c?.status === "failed" ? <span className="bad">{c.error}</span> : c?.said ?? "done"}</p>}
      <ForkBox plan={plan} r={r} copy={copy} can={said} />
      {copy && <PutBox plan={plan} r={r} copy={copy} puts={puts} />}
    </div>
  );
}

// where this run's copy was sent, and how far a send is
function Sent({ plan, r }: { plan: Plan; r: PlanResult }) {
  const mine = usePlanCopies(plan.id).filter((x) => x.sentOf === r.id);
  if (!mine.length) return null;
  return (
    <ul className="small muted" data-sent={mine.length}>
      {mine.map((x) => (
        <li key={x.id} data-sent-to={x.machine} data-state={x.state}>
          {x.state === "sending" ? `being sent to ${x.machine}: ${x.total ? `${sizeText(x.got ?? 0)} of ${sizeText(x.total)}` : "its files are being hashed"}`
            : x.state === "ready" ? `sent to ${x.machine}: ${x.files} files, ${sizeText(x.bytes ?? 0)} with git, ${x.seconds} s, every hash equal`
            : x.state === "removed" ? `sent to ${x.machine}, removed there` : `not sent to ${x.machine}: ${x.error}`}
        </li>
      ))}
    </ul>
  );
}

// Put in real folder: the first press lists what would be written, the second writes it. Undo works the same way.
function PutBox({ plan, r, copy, puts }: { plan: Plan; r: PlanResult; copy: PlanCopy; puts: PlanPut[] }) {
  const [cmd, setCmd] = useState("");
  const [open, setOpen] = useState(""); // the look on screen: the result's own, or a put's undo
  const c = useCommand(cmd);
  const busy = !!cmd && (!c || c.status === "new" || c.status === "running");
  const done = puts.filter((p) => p.resultId === r.id && p.state === "done" && p.kind === "put").sort((a, b) => (b.writtenAt ?? "").localeCompare(a.writtenAt ?? ""));
  const look = puts.find((p) => p.id === open);
  const ask = (undo = "") => (setOpen(undo ? `${undo}_undo` : `${r.id}_look`), sendPut(plan, r.id, { stage: "look", undo }).then(setCmd));
  return (
    <div className="put-box" data-put-box={r.id}>
      <div className="actions">
        <button data-put disabled={busy || copy.state !== "ready" || !REPORTED.includes(r.state)} title="Lists the files first; nothing is written before your second press" onClick={() => ask()}>Put in real folder</button>
        {done.map((p) => (
          <span key={p.id} className="small" data-put-done={p.id}>
            put {dt(p.writtenAt ?? p.at)}, {p.files.filter((f) => f.wrote).length} files{p.undoneBy ? " · undone" : <> <button data-undo disabled={busy} onClick={() => ask(p.id)}>Undo this put</button></>}
          </span>
        ))}
      </div>
      {open && busy && !look && <p className="small muted">looking…</p>}
      {look && !busy && look.state === "failed" && <p className="bad small" data-put-error>{look.error}</p>}
      {look && look.state === "look" && <LookList key={look.digest} look={look} busy={busy} onClose={() => setOpen("")}
        onWrite={(picks) => sendPut(plan, r.id, { stage: "write", undo: look.of ?? "", digest: look.digest, picks }).then(setCmd)} />}
      {cmd && !busy && c?.status === "failed" && <p className="bad small" data-put-error>{c.error}</p>}
      {cmd && !busy && c?.status === "done" && c.stage === "write" && <p className="small" data-put-said>{c.said}</p>}
    </div>
  );
}

function LookList({ look, busy, onWrite, onClose }: { look: PlanPut; busy: boolean; onWrite: (picks: Record<string, "run" | "real">) => void; onClose: () => void }) {
  const [picks, setPicks] = useState<Record<string, "run" | "real">>({});
  const clashes = look.files.filter((f) => f.clash);
  const plain = look.files.filter((f) => !f.clash);
  const open = clashes.filter((f) => !picks[fileKey(f)]).length;
  const undo = look.kind === "undo";
  const n = plain.length + clashes.filter((f) => picks[fileKey(f)] === "run").length;
  if (!look.files.length) return <p className="small" data-look="0">The real folder holds this already: nothing to write. <button onClick={onClose}>Close</button></p>;
  return (
    <div className="put-look small" data-look={look.files.length}>
      {clashes.length > 0 && (
        <>
          <p className="wait-fg">{clashes.length} changed in the real folder too: pick each</p>
          <ul>
            {clashes.map((f) => (
              <li key={fileKey(f)} data-clash={f.rel}>
                <code>{f.real}\{f.rel}</code>
                <div className="actions">
                  {(["real", "run"] as const).map((k) => (
                    <label key={k}><input type="radio" name={`${look.id}.${fileKey(f)}`} checked={picks[fileKey(f)] === k} disabled={k === "run" && f.before === "link"}
                      onChange={() => setPicks({ ...picks, [fileKey(f)]: k })} /> {k === "real" ? "keep the real one" : undo ? (f.do === "remove" ? "remove it" : "the old one") : f.do === "remove" ? "the run's: remove it" : "the run's"}</label>
                  ))}
                </div>
              </li>
            ))}
          </ul>
        </>
      )}
      {plain.length > 0 && (
        <Section id="plan.put.files" title={undo ? "Files put back" : "Files written"} extra={plain.length}>
          <ul>{plain.map((f) => <li key={fileKey(f)}>{f.do === "remove" ? "remove" : f.before ? "change" : "add"} <code>{f.real}\{f.rel}</code></li>)}</ul>
        </Section>
      )}
      <div className="actions">
        <button className="danger" data-write disabled={busy || open > 0} onClick={() => onWrite(picks)}>{undo ? `Undo: write ${n} files` : `Write ${n} files to the real folder`}</button>
        <button onClick={onClose}>Close, write nothing</button>
        {open > 0 && <span className="muted">{open} not picked yet</span>}
      </div>
    </div>
  );
}
