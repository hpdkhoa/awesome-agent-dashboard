import { useSource } from "./fs";
import { PlanReading } from "./PlanReading";
import { useState } from "react";
import { CopyPlanLink, RenamePlan } from "./RenamePlan";
import { useKept } from "./kept";
import { chooseVersion, isClosed, reopenItem, setPlanStatus, sendApproveGenerated, sendGenerate, usePlanGenerated, sendPhaseOrder, sendPlanCheck, useLedger, usePlanVersions, type InboxItem, type Plan, type PlanVersion, type Run, type Session } from "./data";
import { approvals, approvedFiles, checkGenerate, compareBase, FORMATS, generateFolder, generatePrompt, relPath, versionFolderOf, kindName, lastOrder, ownKind, PICK, resumePrompt, type Base, type Format, type GenerateCheck, type Kind } from "./planCheck";
import { openFile } from "./FileView";
import { HarnessSection } from "./HarnessView";
import { LedgerSection } from "./LedgerView";
import { refusalNow } from "./ledger";
import { GeneratedSection } from "./GeneratedView";
import { PHASES, phaseName, phaseOf, phaseOrder, phaseStarts } from "./phases";
import { MoreMenu } from "./MoreMenu";
import { PartsView } from "./PlanParts";
import { RunWithPicker } from "./Runs";
import type { RunWith } from "./data";
import { isWaiting } from "./Inbox";
import { Md } from "./Markdown";
import { PlanGraphs } from "./PlanRadial";
import { chosenLine } from "./planTree";
import { Section } from "./Section";
import { dt } from "./fmt";
import { useSettings } from "./prefs";
import { usePhone } from "./phone";

// Plans with rounds of questions (the owner's choice, 2026-11-01, "do 2"): each version, then the questions asked on it
// and your answers, in order (List), or the tree of versions and choices with a summary of each step (Graph).

const when = (iso: string) => dt(iso);
const roundName = (n: number) => (n === 0 ? "Questions before v1" : `Questions on v${n}`);

export function PlanList({ plans, items, picked, onPick }: { plans: Plan[]; items: InboxItem[]; picked?: string; onPick: (id: string) => void }) {
  const [renaming, setRenaming] = useState<string | null>(null);
  return (
    <ul className="list">
      {plans.map((p) => {
        const waiting = items.filter((i) => i.planId === p.id && isWaiting(i)).length;
        return (
          <li key={p.id} className={p.id === picked ? "row on" : "row"} onClick={() => onPick(p.id)}>
            <span className={waiting ? "dot wait" : isClosed(p) ? "dot" : "dot live"} />
            <div className="grow">
              <div className="title">{p.title}</div>
              <div className="muted small">
                <StatusChips plan={p} />v{p.current} · {p.workType}
                {waiting > 0 && ` · ${waiting} waiting for you`}
              </div>
            </div>
            <MoreMenu path={`plans/${p.id}`} items={[{ label: "Rename", onClick: () => setRenaming(p.id) }]} />
            {renaming === p.id && <RenamePlan plan={p} onClose={() => setRenaming(null)} />}
          </li>
        );
      })}
      {plans.length === 0 && (
        <li className="muted row">No plans yet. A session opens one with plan_start; its questions then group here by round.</li>
      )}
    </ul>
  );
}

// Generate and check, on every plan (planCheck.ts): the owner ticks kinds and writes a note; Generate sends the order.
// Check shows what came back for the last order; Make the missing sends the missing kinds again; else Resume.
// What it shows x format, Compare's base and the owner's own kinds: the owner's picks 2026-11-16, S1 to S4 (planCheck.ts).
function GenerateBox({ plan, items, runs, versions }: { plan: Plan; items: InboxItem[]; runs: Run[]; versions: PlanVersion[] | null }) {
  const [kinds, setKinds] = useState<Kind[]>([]);
  const [formats, setFormats] = useState<Format[]>([]);
  const [base, setBase] = useState<Base>("last");
  const [own, setOwn] = useState<Kind[]>([]); // the owner's own kinds, typed in this box
  const [typing, setTyping] = useState("");
  const addOwn = () => {
    const k = ownKind(typing);
    if (k && !PICK.some((x) => x.id === k || x.name.toLowerCase() === k)) (setOwn((o) => (o.includes(k) ? o : [...o, k])), setKinds((ks) => (ks.includes(k) ? ks : [...ks, k])));
    else if (k) { const p = PICK.find((x) => x.id === k || x.name.toLowerCase() === k)!; setKinds((ks) => (ks.includes(p.id) ? ks : [...ks, p.id])); }
    setTyping("");
  };
  const tick = (k: Kind, on: boolean) => setKinds(on ? [...kinds, k] : kinds.filter((x) => x !== k));
  const [note, setNote, sent] = useKept(`generate.${plan.id}`);
  const [c, setC] = useState<GenerateCheck | null>(null);
  const [error, setError] = useState("");
  const going = runs.some((r) => r.planId === plan.id && (r.generate || r.planCheck) && (r.status === "new" || r.status === "running"));
  const order = lastOrder(plan, runs);
  const fail = (e: unknown) => setError(String((e as { code?: string })?.code ?? e));
  const [w, setW] = useState<RunWith>({});
  const generate = (ks: Kind[], n: string, fs: Format[], b: Base) => {
    const cb = compareBase(b, plan.current, versions);
    const text = generatePrompt(ks, n, generateFolder(plan), { formats: fs, current: plan.current, base: b, baseSays: cb.says, baseDiff: cb.diff });
    return sendGenerate(plan, ks, n, text, w, fs, b).then(() => (setC(null), sent())).catch(fail);
  };
  const bases: Base[] = ["last", "product", ...Array.from({ length: Math.max(0, plan.current - 1) }, (_, i) => `v${i}` as Base)];
  const [ticked, setTicked] = useState<string[]>([]);
  const done = approvedFiles(usePlanGenerated(plan.id));
  const pending = c ? approvals(c, ticked, plan.id, plan.cwd, done) : [];
  const open = c ? c.results.flatMap((r) => r.files).filter((f) => !done.has(relPath(f, plan.cwd)) && versionFolderOf(f, plan.id, plan.cwd)) : [];
  const approving = runs.some((r) => r.planId === plan.id && r.action === "approve_generated" && (r.status === "new" || r.status === "running"));
  const approved = runs.filter((r) => r.planId === plan.id && r.action === "approve_generated" && r.status === "done").flatMap((r) => (r.moved ?? []).map((m) => m.to));
  const approve = () =>
    Promise.all(pending.map((a) => sendApproveGenerated(plan, a))).then(() => (setC(null), setTicked([]))).catch(fail);
  return (
    <Section id="plan.generate" title="Generate and check" extra={order ? `last: ${order.kinds.map(kindName).join(", ")}` : ""} open>
      <p className="small"><b>What it shows</b></p>
      <div className="chips">
        {PICK.map((k) => (
          <label key={k.id} className="chip" title={k.makes}>
            <input type="checkbox" checked={kinds.includes(k.id)} onChange={(e) => tick(k.id, e.target.checked)} /> {k.name}
          </label>
        ))}
        {own.map((k) => (
          <label key={k} className="chip" title="your own kind">
            <input type="checkbox" checked={kinds.includes(k)} onChange={(e) => tick(k, e.target.checked)} /> {k}
          </label>
        ))}
        <input className="chip" value={typing} placeholder="+ add your own…" size={16} onChange={(e) => setTyping(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && (e.preventDefault(), addOwn())} onBlur={addOwn} />
      </div>
      {kinds.includes("compare") && (
        <div className="chips">
          <span className="small">Compare with</span>
          <select value={base} onChange={(e) => setBase(e.target.value as Base)}>
            {bases.map((b) => (
              <option key={b} value={b}>{b === "last" ? `the version before (v${Math.max(0, plan.current - 1)})` : b === "product" ? "the product as it is now" : b}</option>
            ))}
          </select>
        </div>
      )}
      <p className="small"><b>Format</b> <span className="muted">(none ticked: the format that shows it best)</span></p>
      <div className="chips">
        {FORMATS.map((f) => (
          <label key={f.id} className="chip" title={f.makes}>
            <input type="checkbox" checked={formats.includes(f.id)}
              onChange={(e) => setFormats(e.target.checked ? [...formats, f.id] : formats.filter((x) => x !== f.id))} /> {f.name}
          </label>
        ))}
      </div>
      <textarea rows={2} value={note} placeholder="What it is for (optional), e.g. the delete flow, phone width" onChange={(e) => setNote(e.target.value)} />
      <div className="chips">
        <RunWithPicker box={plan.machine} value={w} onChange={setW} fresh />{" "}
        <button className="primary" disabled={going || kinds.length === 0} onClick={() => generate(kinds, note, formats, base)}>{going ? "Sent" : "Generate"}</button>
        <button className="chip" disabled={!order} onClick={() => order && setC(checkGenerate(plan, order, items))}>Check</button>
      </div>
      {c && (
        <>
          {c.order.kinds.map((k) => {
            const files = c.got[k] ?? [];
            return (
              <details key={k} className="gen-kind" open={files.length === 0}>
                <summary>
                  <b>{kindName(k)}</b>{" "}
                  <span className={files.length ? "small ok-fg" : "small bad"}>
                    {files.length ? `${files.length} file${files.length > 1 ? "s" : ""}` : "missing"}
                  </span>
                </summary>
                <ul className="gen-files">
                  {files.map((f) => {
                    const isDone = done.has(relPath(f, plan.cwd));
                    const mine = versionFolderOf(f, plan.id, plan.cwd) !== null;
                    return (
                      <li key={f}>
                        <label>
                          <input type="checkbox" disabled={isDone || !mine || approving} checked={isDone || ticked.includes(f)}
                            onChange={(e) => setTicked(e.target.checked ? [...ticked, f] : ticked.filter((x) => x !== f))} />{" "}
                          <code className="file-link" role="button" onClick={(e) => (e.preventDefault(), openFile(f, plan.cwd))}>{f}</code>
                          <span className="small muted">{isDone ? " · approved" : mine ? " · waiting for approval" : " · outside this plan's folder: cannot be approved here"}</span>
                        </label>
                      </li>
                    );
                  })}
                </ul>
              </details>
            );
          })}
          <div className="chips">
            {c.missing.length > 0 ? (
              <button className="primary" disabled={going} onClick={() => generate(c.missing, c.order.note, c.order.formats, c.order.base)}>{going ? "Sent" : "Make the missing"}</button>
            ) : (
              <button className="chip" disabled={going} onClick={() => sendPlanCheck(plan, resumePrompt).catch(fail)}>{going ? "Sent" : "Resume the plan"}</button>
            )}
            {open.length > 0 && (
              <button className="primary" disabled={approving || pending.length === 0} onClick={approve}>
                {approving ? "Approving" : `Approve the final result (${pending.reduce((n, a) => n + a.keep.length, 0)} of ${open.length} ticked)`}
              </button>
            )}
          </div>
          {open.length > 0 && <p className="muted small">Tick the files to keep, then Approve. Ticked files go to the plan's Generated section (from tmp/ they move up). Unticked files in tmp/ are removed with it; unticked files outside tmp/ stay where they are, not approved.</p>}
        </>
      )}
      {approved.length > 0 && <p className="muted small">{approved.length} approved file(s): see the plan's Generated section.</p>}
      {error && <p className="bad small">{error}</p>}
    </Section>
  );
}

// The plan's status and phase as two small chips (list rows).
export function StatusChips({ plan }: { plan: Plan }) {
  return (
    <>
      <span className={isClosed(plan) ? "pill closed" : "pill open"}>{isClosed(plan) ? "Closed" : "Open"}</span>{" "}
      <span className="pill phase">{phaseName(phaseOf(plan))}</span>{" "}
    </>
  );
}

// The status bar on each plan (the owner's choice, 2026-11-09, "Both"): Status Open or Closed, set only by the owner;
// Phase as five steps, the current one lit, any other one a Move or Back order (phases.ts). Closed is a label only:
// every button works on a closed plan ("phase can be move back and forth by me so no blocking my action").
function StatusBar({ plan, runs, versions }: { plan: Plan; runs: Run[]; versions?: PlanVersion[] | null }) {
  const [error, setError] = useState("");
  const now = phaseOf(plan);
  const at = PHASES.findIndex((p) => p.id === now);
  const mine = runs.filter((r) => r.planId === plan.id && r.phaseOrder);
  const going = mine.some((r) => r.status === "new" || r.status === "running");
  const refused = mine.filter((r) => r.status === "failed" && r.action === "phase").sort((a, b) => (b.createdAt ?? "").localeCompare(a.createdAt ?? ""))[0];
  // the refusal as it stands now, never the old reason (ledger.ts refusalNow)
  const led = useLedger(plan.id);
  const features = (versions?.find((x) => x.n === plan.current)?.parts?.board?.product ?? []).map((f) => f.feature);
  const why = refused ? refusalNow(refused.error ?? "", refused.phase, now, led, features) : "";
  const fail = (e: unknown) => setError(String((e as { code?: string })?.code ?? e));
  const closed = isClosed(plan);
  return (
    <div className="phase-bar status-bar">
      <div className="chips">
        <b className="small">Status</b>
        <button className={!closed ? "chip on" : "chip"} disabled={!closed} onClick={() => setPlanStatus(plan.id, "open").catch(fail)}>Open</button>
        <button className={closed ? "chip on" : "chip"} disabled={closed} onClick={() => setPlanStatus(plan.id, "closed").catch(fail)}>Closed</button>
        <span className="small muted">a label only: nothing on the plan stops</span>
      </div>
      <div className="chips">
        <b className="small">Phase</b>
        {PHASES.map((p, i) => (
          <button key={p.id} className={p.id === now ? "chip on" : "chip"} disabled={going || p.id === now} title={p.means}
            onClick={() => sendPhaseOrder(plan, p.id, phaseOrder(p.id)).catch(fail)}>
            {p.id === now ? p.name : i < at ? `Back to ${p.name}` : `Move to ${p.name}`}
          </button>
        ))}
        {going && <span className="small muted">Order sent</span>}
        {!going && why && <span className="small bad" data-refused={refused?.id}>Phase move refused: {why}</span>}
      </div>
      <p className="small muted">{phaseName(now)}: {PHASES[at]?.means}</p>
      {error && <p className="bad small">{error}</p>}
    </div>
  );
}

// Reopen an answered question with another choice: the session branches the plan from there (on the List tab, the owner,
// 2026-12-01: "Move to the List.").
function Reopen({ q }: { q: InboxItem }) {
  const [open, setOpen] = useState(false);
  const [choice, setChoice] = useState("");
  const [text, setText, sent] = useKept(`reopen.${q.id}`);
  const [msg, setMsg] = useState("");
  if (!open) return <button className="link" data-reopen={q.id} onClick={() => setOpen(true)}>Reopen with another choice</button>;
  return (
    <div className="reopen">
      <div className="chips">
        {q.options.map((o) => (
          <button key={o.label} className={choice === o.label ? "chip on" : "chip"} onClick={() => setChoice(o.label)}>
            {o.label}
          </button>
        ))}
      </div>
      <textarea rows={2} value={text} placeholder="Note (optional)" onChange={(e) => setText(e.target.value)} />
      <button className="primary" disabled={!choice && !text.trim()}
        onClick={() => reopenItem(q, choice, text.trim()).then(() => (sent(), setMsg("Sent. The session branches the plan from here.")), (e) => setMsg(String(e)))}>
        Send new answer
      </button>{" "}
      <button onClick={() => setOpen(false)}>Cancel</button>
      {msg && <p className="small muted">{msg}</p>}
    </div>
  );
}

// The board of every plan by phase (the owner's choice, 2026-11-09, "Both"): one column per phase (six, Done last), one card per plan with its
// status; Close or Reopen on the card, a click on the card opens the plan.
export function PlanBoard({ plans, items, picked, onPick }: { plans: Plan[]; items: InboxItem[]; picked?: string; onPick: (id: string) => void }) {
  const [error, setError] = useState("");
  const fail = (e: unknown) => setError(String((e as { code?: string })?.code ?? e));
  const open = plans.filter((p) => !isClosed(p)).length;
  return (
    <Section id="plans.board" title={`Board: ${plans.length} plans, ${open} open, ${plans.length - open} closed`}>
      <div className="board">
        {PHASES.map((ph) => {
          const col = plans.filter((p) => phaseOf(p) === ph.id);
          return (
            <div key={ph.id} className="board-col">
              <div className="board-head" title={ph.means}>{ph.name} <span className="muted">{col.length}</span></div>
              {col.map((p) => {
                const waiting = items.filter((i) => i.planId === p.id && isWaiting(i)).length;
                return (
                  <div key={p.id} className={(p.id === picked ? "board-card on" : "board-card") + (isClosed(p) ? " closed" : "")} onClick={() => onPick(p.id)}>
                    <div className="small">{p.title}</div>
                    <div className="small muted">
                      <span className={isClosed(p) ? "pill closed" : "pill open"}>{isClosed(p) ? "Closed" : "Open"}</span> v{p.current}
                      {waiting > 0 && <span className="wait-fg"> · {waiting} waiting</span>}
                    </div>
                    <button className="chip" onClick={(e) => (e.stopPropagation(), setPlanStatus(p.id, isClosed(p) ? "open" : "closed").catch(fail))}>
                      {isClosed(p) ? "Reopen" : "Close"}
                    </button>
                  </div>
                );
              })}
            </div>
          );
        })}
      </div>
      {error && <p className="bad small">{error}</p>}
    </Section>
  );
}

export function PlanView({ plan, items, session, runs = [], runsRead = true, itemsRead = true, onOpenItem }: {
  plan: Plan; items: InboxItem[]; session?: Session; runs?: Run[]; runsRead?: boolean; itemsRead?: boolean; onOpenItem: (id: string) => void;
}) {
  const [renaming, setRenaming] = useState(false);
  const versions = usePlanVersions(plan.id);
  const source = useSource();
  // Settings tab, Phone: "Plan graph Off" draws no graph on a phone; plans open as the plan or the list there
  const [settings] = useSettings();
  const noGraph = usePhone() && !settings.phoneGraph;
  const [picked, setView] = useState<"parts" | "graph" | "list">(plan.kind === "parts" ? "parts" : "graph");
  const view = noGraph && picked === "graph" ? (plan.kind === "parts" ? "parts" : "list") : picked;
  const asked = items.filter((i) => i.planId === plan.id).sort((a, b) => a.createdAt.localeCompare(b.createdAt));
  const rounds = Array.from({ length: plan.current + 1 }, (_, n) => n);
  return (
    <article>
      <h1 className="plan-name">
        {plan.title}
        <button className="chip" onClick={() => setRenaming(true)}>Rename</button>
        <CopyPlanLink id={plan.id} />
      </h1>
      {renaming && <RenamePlan plan={plan} onClose={() => setRenaming(false)} />}
      <p className="meta">
        Plan · v{plan.current} · {isClosed(plan) ? "closed" : "open"} · {plan.workType} · updated {when(plan.updatedAt)}
        <br />
        from session: {session?.title ?? plan.sessionId}
        {/* the close note is shown only while the plan is closed: a reopened plan keeps it stored, unshown (i1) */}
        {isClosed(plan) && plan.closeNote && (
          <>
            <br />
            closed: {plan.closeNote}
          </>
        )}
        {plan.upgradedTo && (
          <>
            <br />
            <a href={`/?plan=${plan.upgradedTo}`}>Open the plan in the latest format</a>
          </>
        )}
      </p>
      <div className="chips">
        {(plan.kind === "parts" ? (["parts", "graph", "list"] as const) : (["graph", "list"] as const)).filter((x) => !(noGraph && x === "graph")).map((x) => (
          <button key={x} className={view === x ? "chip on" : "chip"} onClick={() => setView(x)}>
            {x === "parts" ? "Plan" : x === "graph" ? "Graph" : "List"}
          </button>
        ))}
      </div>
      <StatusBar plan={plan} runs={runs} versions={versions} />
      <GenerateBox plan={plan} items={items} runs={runs} versions={versions} />
      {versions && plan.kind !== "parts" && (() => {
        const cur = versions.find((x) => x.n === plan.current);
        return cur ? <><LedgerSection plan={plan} v={cur} /><HarnessSection plan={plan} v={cur} parent={versions.find((x) => x.n === (cur.parent ?? cur.n - 1))} /></> : null;
      })()}
      {versions === null && <PlanReading what={["versions"]} stuck={source.stuck} />}
      {versions && view === "parts" && <PartsView plan={plan} versions={versions} items={items} runs={runs} runsRead={runsRead} itemsRead={itemsRead} onOpenItem={onOpenItem} />}
      {versions && view === "graph" && <PlanGraphs key={plan.id} plan={plan} versions={versions} items={items} />}
      {view === "list" && rounds.map((n) => {
        const v = versions?.find((x) => x.n === n);
        const qs = asked.filter((i) => (i.round ?? 0) === n);
        const starts = v && versions ? phaseStarts(versions).get(v.n) : undefined;
        return (
          <div key={n}>
            {starts && <h3 className="phase-div">Phase: {phaseName(starts)}</h3>}
            {v && (
              <Section id={`plan.v.${n === plan.current ? "latest" : "old"}`} title={`v${n} · ${v.note || "no note"}`} extra={when(v.createdAt)}
                open={n === plan.current} tools={<MoreMenu path={`planVersions/${plan.id}_v${n}`} />}>
                {versions && !(chosenLine(plan, versions).has(v.n) && v.n === (plan.chosen ?? plan.current)) && (
                  <div className="actions"><button data-choose={v.n} onClick={() => chooseVersion(plan.id, v.n)}>Choose this branch</button></div>
                )}
                <Md text={v.text} cwd={plan.cwd} />
              </Section>
            )}
            {qs.length > 0 && (
              <Section id="plan.round" title={roundName(n)} extra={`${qs.filter(isWaiting).length} waiting · ${qs.length} asked`}>
                <table>
                  <tbody>
                    {qs.map((q) => (
                      <tr key={q.id}>
                        <td>
                          <button className="link" onClick={() => onOpenItem(q.id)}>
                            {q.title}
                          </button>
                        </td>
                        <td className={isWaiting(q) ? "small wait-fg" : "small"}>
                          {isWaiting(q)
                            ? "waiting for you"
                            : q.answer
                              ? [q.answer.choice, q.answer.text && `note: ${q.answer.text}`].filter(Boolean).join(" · ")
                              : q.status}
                          {q.answer && q.kind === "question" && !isWaiting(q) && <><br /><Reopen q={q} /></>}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </Section>
            )}
          </div>
        );
      })}
      {versions && plan.kind !== "parts" && (() => {
        const cur = versions.find((x) => x.n === plan.current);
        return cur ? <GeneratedSection plan={plan} v={cur} /> : null;
      })()}
    </article>
  );
}
