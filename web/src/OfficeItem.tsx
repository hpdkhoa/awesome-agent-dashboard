// G1 to G4 (builder 1): one inbox card in the Office, whole, with every answer control of the Inbox, drawn in the Office's
// own look (the owner, 2026-12-30: "Check the current fullscreen office (I called frontoffice) functionals compare to my
// main dashboard (I called backoffice)", then "A. Build in the Office" and "B. Office-made controls per gap").
// - G1: every "Open in Inbox" of the Office opens this pane; the card is read by its id, live, so an item older than any
//   list opens too; a question asked on a review opens its review, as the Inbox does (shownItem).
// - G2: one pick, several picks, a written answer, Ask back, the option drawings, Temp, Hold for a phase.
// - G3: approvals Allow / Deny (the call with its copy buttons), suggestions Accept / Decline.
// - G4: results Approve (Approve this file on a Generated result), Reject, note / Mark reviewed, the Missed line, the held
//   note's Send now / Cancel, the delivery Cancel / Send anyway.
// Every press writes what the Inbox writes: the same data.ts functions and the same small helpers of Inbox.tsx.
import { SendNow, turnWords } from "./TurnWait";
import { useEffect, useState, type ReactNode } from "react";
import { OfficePane, useOfficeNav } from "./OfficePane";
import { collection, doc, onSnapshot, query, where } from "./fs";
import { db } from "./firebase";
import { useActive } from "./pageReads";
import {
  answerItem, askBack, batchOf, cancelAnswer, cancelHeld, forceAnswer, sendNowAnswer, holdQuestions, saveDraft, sendApproveGenerated, sendHeld, sendMissed, setTemp,
  tempGroup, usePlan, sendBatch, useVersionLog, readVersionBody, VERSION_PAGE, type InboxItem, type Plan, type VersionBody, type VersionHead,
} from "./data";
import { approvesNote, cancelPending, generatedApproval, heldFor, isTemp, quoteRows, reportStatus, reviewQuestions, runTime, statusText, toHold } from "./Inbox";
import { callTitle, fieldName, readCall } from "./readCall";
import { Example } from "./Example";
import { Md } from "./Markdown";
import { PcText, fileName, openFile } from "./FileView";
import { MISSED_KINDS, type MissedKind } from "./Missed";
import { PHASES, phaseName, phaseOf, type Phase } from "./phases";
import { ago, dd, tm } from "./fmt";
import { dotState, isSaved, nextTodo, step, swipeDir, usePhone } from "./phone";
import { GrowText, Part, TwoPress, errWords, useBoxDraft } from "./OfficeB1Bits";

const KIND = { question: "Question", suggestion: "Suggestion", result: "Review", approval: "Approval" } as const;
const letter = (n: number) => String.fromCharCode(97 + n);

/** one inbox record by its id, live: undefined while it is read, null when no box has it */
function useItem(id: string | undefined): InboxItem | null | undefined {
  const [got, setGot] = useState<{ id: string; item: InboxItem | null } | null>(null);
  const active = useActive();
  useEffect(() => {
    if (!id || !active) return;
    return onSnapshot(doc(db, "inbox", id), (s) => setGot({ id, item: (s.data() as InboxItem | undefined) ?? null }));
  }, [id, active]);
  return id && got && got.id === id ? got.item : undefined;
}
/** the records that share one field value (its batch, the questions of its review), live */
function useAlong(field: "batchId" | "reviewId", value: string | undefined): InboxItem[] {
  const [got, setGot] = useState<{ v: string; rows: InboxItem[] } | null>(null);
  const active = useActive();
  useEffect(() => {
    if (!value || !active) return;
    return onSnapshot(query(collection(db, "inbox"), where(field, "==", value)), (s) => setGot({ v: value, rows: s.docs.map((d) => d.data() as InboxItem) }));
  }, [field, value, active]);
  return value && got && got.v === value ? got.rows : [];
}

export function ItemPane({ id, onClose, onBack }: { id: string; onClose: () => void; onBack?: () => void }) {
  const first = useItem(id);
  // a question asked on a review is answered inside its review card (Inbox.tsx shownItem)
  const parentId = first?.kind === "question" && first.reviewId ? first.reviewId : undefined;
  const parent = useItem(parentId);
  const item = parentId && parent ? parent : first;
  const title = item ? <>{KIND[item.kind]}: {item.title}</> : "Card";
  return (
    <OfficePane kind="item" label="Card" title={title} onClose={onClose} onBack={onBack} wide={item?.kind === "result"}>
      {item === undefined ? <p className="ob1-muted" aria-busy="true">Loading the card</p>
        : item === null ? <p className="ob1-muted" data-item-missing>No bridge that answers has this card ({id.slice(0, 8)}).</p>
        : <ItemBody key={item.id} item={item} />}
    </OfficePane>
  );
}

function ItemBody({ item }: { item: InboxItem }) {
  const nav = useOfficeNav();
  const batch = useAlong("batchId", item.batchId);
  const asked = useAlong("reviewId", item.kind === "result" ? item.id : undefined);
  const plan = usePlan(item.planId ?? null) ?? undefined;
  // every record the helpers look at: the card, its batch and the questions of its review
  const items = [item, ...batch.filter((x) => x.id !== item.id), ...asked.filter((x) => x.id !== item.id && !batch.some((b) => b.id === x.id))];
  const open = item.status === "open";
  return (
    <div className="ob1-card" data-item={item.id} data-kind={item.kind}>
      <div className="oo-tiles ob1-tiles">
        <div className="oo-tile"><b>{KIND[item.kind]}</b><span>kind</span></div>
        <div className="oo-tile"><b>{item.withdrawn ? "withdrawn" : statusText(item)}</b><span>state</span></div>
        <div className="oo-tile"><b>{ago(item.createdAt)}</b><span>{open ? "waits" : "asked"}</span></div>
        {item.stepId && <div className="oo-tile"><b>{item.stepId}{item.run ? " run " + item.run : ""}</b><span>step</span></div>}
      </div>
      {(plan || (item.sessionId && item.sessionId !== "unknown")) && nav && (
        <div className="ob1-acts">
          {plan && <button className="oo-b oo-st ob1-wrap" data-open="plan" title={plan.title} onClick={() => nav.openPlan(plan.id)}>Plan: {plan.title}</button>}
          {item.sessionId && item.sessionId !== "unknown" && <button className="oo-b oo-st" data-open="session" onClick={() => nav.openSession(item.sessionId)}>Session</button>}
        </div>
      )}
      {item.withdrawn && <p className="ob1-note" data-withdrawn><b>Withdrawn</b> by the session {ago(item.withdrawn.at)}: {item.withdrawn.reason}</p>}
      {item.kind === "question" && <Questions batch={batchOf(item, items)} />}
      {item.kind === "suggestion" && item.text.trim() && <Part title="Idea" band="info"><Md lines text={item.text} cwd={item.cwd} /></Part>}
      {item.kind === "approval" && <CallPart item={item} />}
      {item.kind === "result" && <ResultBody item={item} items={items} />}
      {item.kind !== "question" && item.files.length > 0 && <Files item={item} />}
      {item.kind !== "question" && open && <AnswerPart item={item} plan={plan} />}
      {item.kind !== "question" && !open && <Answered item={item} />}
      <HeldPart item={item} items={items} />
      {item.kind === "result" && !open && <MissedPart item={item} />}
      <Delivery item={item} />
      <LaterPart item={item} items={items} plan={plan} />
      {item.error && <p className="ob1-bad">Delivery problem: {item.error}</p>}
    </div>
  );
}

// ---- G2: the questions ------------------------------------------------------------------------------------------

function Questions({ batch }: { batch: InboxItem[] }) {
  const phone = usePhone();
  const left = batch.filter((q) => q.status === "open" && !q.draft).length;
  if (phone && batch.length > 1) return <PhoneBatch batch={batch} />;
  return (
    <>
      {batch.length > 1 && <p className="ob1-note" data-batch={batch.length}>{batch.length} questions, sent together when each has an answer{left ? ` (${left} without one)` : ""}.</p>}
      {batch.map((q, k) => <QCard key={q.id} q={q} batch={batch} k={k} titled={batch.length > 1} />)}
    </>
  );
}

/** the phone (the Inbox's PhoneBatch, step i7, the owner's pick "One card per screen, swipe + dots", "Tap = save, go to
 *  next; Send at the end"): one question per screen, swipe or Prev / Next, a dot per question; a tap on a pick saves it
 *  and goes to the next one; the batch goes only by Send, once every question is saved */
function PhoneBatch({ batch }: { batch: InboxItem[] }) {
  const first = batch.findIndex((q) => !isSaved(q));
  const [k, setK] = useState(first < 0 ? 0 : first);
  const [saved, setSaved] = useState<Set<string>>(new Set());
  const [busy, setBusy] = useState(false), [error, setError] = useState(""), [said, setSaid] = useState("");
  const [start, setStart] = useState<{ x: number; y: number } | null>(null);
  const open = batch.filter((q) => q.status === "open");
  const ready = open.length > 0 && open.every((q) => q.draft || saved.has(q.id));
  const go = (by: number) => setK((x) => step(x, batch.length, by));
  const onSaved = (id: string) => { const s = new Set(saved).add(id); setSaved(s); const j = nextTodo(batch, k, s); if (j >= 0) setK(j); };
  const send = async () => { setBusy(true); setError(""); try { await sendBatch(batch); setSaid("Answers sent"); } catch (e) { setError(errWords(e)); } setBusy(false); };
  const dots = dotState(batch, k);
  return (
    <div className="ob1-pbatch" data-pbatch={batch.length}
      onTouchStart={(e) => setStart({ x: e.touches[0].clientX, y: e.touches[0].clientY })}
      onTouchEnd={(e) => { if (!start) return; const d = swipeDir(e.changedTouches[0].clientX - start.x, e.changedTouches[0].clientY - start.y); setStart(null); if (d) go(-d); }}>
      <div className="ob1-pbar">
        <button className="oo-b oo-st" data-act="prev" disabled={k === 0} onClick={() => go(-1)} aria-label="Previous question">‹</button>
        <span className="ob1-dots" aria-label={`question ${k + 1} of ${batch.length}`}>
          {dots.map((d, n) => <button key={n} className={"ob1-dot " + d} aria-label={`question ${n + 1}, ${d}`} onClick={() => go(n - k)} />)}
        </span>
        <span className="ob1-muted">{k + 1} of {batch.length}</span>
        {ready ? <button className="oo-b oo-go" data-act="sendbatch" disabled={busy} onClick={send}>{open.length === 1 ? "Send answer" : `Send ${open.length} answers`}</button>
          : <button className="oo-b oo-st" data-act="next" disabled={k === batch.length - 1} onClick={() => go(1)} aria-label="Next question">›</button>}
      </div>
      <QCard key={batch[k].id} q={batch[k]} batch={batch} k={k} titled onSaved={onSaved} />
      {said && <p className="ob1-ok" role="status">{said}</p>}
      {error && <p className="ob1-bad" role="alert">{error}</p>}
    </div>
  );
}

/** the lists a question asks the owner to approve, each folded with its row count (the owner, 2026-12-07) */
function Lists({ q }: { q: InboxItem }) {
  const lists = q.lists ?? [];
  if (!lists.length) return null;
  return (
    <div className="ob1-lists" data-lists={lists.length}>
      {lists.map((x, n) => (
        <details key={n} className="ob1-fold">
          <summary>{x.title} ({x.rows.length} rows)</summary>
          {x.file && <p className="ob1-muted" title={x.file}>From {fileName(x.file)}</p>}
          {x.columns.length > 0 ? (
            <div className="ob1-table"><table>
              <thead><tr><th>#</th>{x.columns.map((c, k) => <th key={k}>{c}</th>)}</tr></thead>
              <tbody>{x.rows.map((r, k) => <tr key={k}><td>{k + 1}</td>{r.c.map((c, j) => <td key={j}>{c}</td>)}</tr>)}</tbody>
            </table></div>
          ) : <ol>{x.rows.map((r, k) => <li key={k}>{r.c.join("; ")}</li>)}</ol>}
        </details>
      ))}
    </div>
  );
}

const Said = ({ choice, text, cwd }: { choice?: string | null; text?: string | null; cwd: string }) => (
  <>{choice && <b>{choice}</b>}{choice && text?.trim() ? " · " : ""}{text?.trim() && <Md lines text={text} cwd={cwd} />}</>
);

/** one question: its options (one pick, or several), the drawings, a written answer, Ask back, the thread */
function QCard({ q, batch, k, titled, onSaved }: { q: InboxItem; batch: InboxItem[]; k: number; titled: boolean; onSaved?: (id: string) => void }) {
  const open = q.status === "open";
  const [choice, setChoice] = useState(q.draft?.choice ?? "");
  const [text, setText] = useBoxDraft(`item.${q.id}`);
  const [busy, setBusy] = useState(false), [error, setError] = useState(""), [said, setSaid] = useState("");
  useEffect(() => { if (!open && text) setText(""); }, [open]); // eslint-disable-line react-hooks/exhaustive-deps
  const shown = open ? choice : q.answer?.choice ?? "";
  const picked = shown ? shown.split(", ") : [];
  const left = batch.filter((x) => x.status === "open" && !x.draft && x.id !== q.id).length;
  const run = async (f: () => Promise<unknown>, done: string) => {
    setBusy(true); setError(""); setSaid("");
    try { await f(); setSaid(done); } catch (e) { setError(errWords(e)); }
    setBusy(false);
  };
  const pick = (label: string, on: boolean) => {
    setError("");
    if (q.multi) {
      const next = on ? picked.filter((l) => l !== label) : [...picked, label];
      setChoice(q.options.map((x) => x.label).filter((l) => next.includes(l)).join(", "));
    } else setChoice(on ? "" : label);
  };
  const thread = [...(q.thread ?? [])].map((t, n) => ({ t, n })).reverse(); // newest first
  return (
    <Part title={<>{titled ? `${k + 1}. ${q.title}` : "The question"}</>} band={open ? "info" : "go"} data={"q-" + q.id}
      extra={q.multi ? "several picks" : q.options.length ? "one pick" : "written answer"}>
      {q.text && q.text !== q.title && <Md lines text={q.text} cwd={q.cwd} />}
      <Lists q={q} />
      {q.options.length > 0 && (
        <div className="ob1-opts" data-opts={q.options.length}>
          {q.options.map((o, n) => {
            const on = q.multi ? picked.includes(o.label) : shown === o.label;
            return (
              <div key={n} className="ob1-opt-wrap">
                <button className={"ob1-opt" + (on ? " on" : "")} aria-pressed={on} disabled={!open || busy} data-act="pick" onClick={() => {
                  // phone batch: a tap on a single pick saves it and goes to the next question (the Inbox's PhoneBatch)
                  if (onSaved && !q.multi && open) { setChoice(o.label); void run(() => saveDraft(q, batch, o.label, text.trim(), false), "Saved").then(() => onSaved(q.id)); return; }
                  pick(o.label, on);
                }}>
                  <span className="ob1-opt-head">{q.multi ? (on ? "☑ " : "☐ ") : ""}({letter(n)}) {o.label}{q.recommended === n && <em className="ob1-tag">Recommended</em>}</span>
                  {o.detail && <Md line className="ob1-opt-sub" text={o.detail} />}
                  {o.differs && <span className="ob1-opt-sub">≠ <Md line text={o.differs} /></span>}
                </button>
                {o.example && <div className="ob1-draw" data-drawing={letter(n)}><Example e={o.example} cwd={q.cwd} /></div>}
              </div>
            );
          })}
        </div>
      )}
      {open && (
        <>
          <GrowText draft={`item.${q.id}`} value={text} onText={(t) => { setText(t); setError(""); }} label="Your own answer, or a question back"
            placeholder={q.via === "hook" ? "Your own answer, instead of a pick" : "Your own answer, or a question back"} />
          <div className="ob1-acts">
            <button className="oo-b oo-go" disabled={busy} data-act="save"
              onClick={() => (!choice && !text.trim() ? setError("Pick an option or write something first.")
                : onSaved ? run(() => saveDraft(q, batch, choice, text.trim(), false), "Saved").then(() => onSaved(q.id))
                : run(() => saveDraft(q, batch, choice, text.trim()), left ? "Saved; it goes with the others" : "Sent"))}>
              {onSaved ? "Save, next" : left ? (q.draft ? "Change answer" : "Save answer") : "Send answer"}
            </button>
            {q.via !== "hook" && (
              <button className="oo-b oo-st" disabled={busy} data-act="askback" title="Sends the text in the box to the session as a question; it replies in the thread"
                onClick={() => (!text.trim() ? setError("Write your question in the box first.") : run(async () => { await askBack(q, text.trim()); setText(""); }, "Asked"))}>Ask back</button>
            )}
          </div>
          <p className="ob1-muted" data-saved>{q.draft ? <>Saved: <Said choice={q.draft.choice} text={q.draft.text} cwd={q.cwd} /></> : "Not saved yet"}{left ? ` · ${left} more to answer in this batch` : ""}</p>
        </>
      )}
      {!open && q.status === "closed" && q.closedWhy && <p className="ob1-muted">Closed: {q.closedWhy}</p>}
      {isTemp(q) && <p className="ob1-note">Temp: kept for later; Bring back to answer.</p>}
      {!open && !isTemp(q) && !(q.status === "closed" && q.closedWhy) && <div className="ob1-ok" data-sent>Sent: <Said choice={q.answer?.choice} text={q.answer?.text} cwd={q.cwd} /></div>}
      {said && <p className="ob1-ok" role="status">{said}</p>}
      {error && <p className="ob1-bad" role="alert">{error}</p>}
      {thread.length > 0 && (
        <details className="ob1-fold" open={open}>
          <summary>Thread ({thread.length})</summary>
          <ul className="ob1-thread">
            {thread.map(({ t, n }) => (
              <li key={n} data-who={t.who}>
                <span className="ob1-muted">{t.who === "owner" ? (t.kind === "ask" ? "You asked" : "You saved") : t.kind === "redraw" ? "Session redrew" : "Session"} · {ago(t.at)}</span>{" "}
                {t.kind === "answer" ? <Said choice={t.choice} text={t.text} cwd={q.cwd} />
                  : t.who === "session" && t.text == null && q.sessionId
                    ? <PcText reply={{ session: q.sessionId, item: q.id, k: (q.thread ?? []).slice(0, n).filter((x) => x.who === "session" && x.kind !== "redraw").length }} cwd={q.cwd} />
                    : <Md lines text={t.text ?? ""} cwd={q.cwd} />}
              </li>
            ))}
          </ul>
        </details>
      )}
    </Part>
  );
}

// ---- G3: the call an approval asks for, field by field (ApprovalCall.tsx), each long text with its copy button ----------

function Copy({ text, what }: { text: string; what: string }) {
  const [said, setSaid] = useState("");
  const copy = async () => { try { await navigator.clipboard.writeText(text); setSaid("Copied"); } catch { setSaid("Could not copy"); } setTimeout(() => setSaid(""), 1500); };
  return <button className="oo-b oo-st ob1-copy" data-act="copy" title={`Copy ${what}`} onClick={copy}>{said || `Copy ${what}`}</button>;
}
function CallValue({ k, v, cwd }: { k: string; v: unknown; cwd: string }): ReactNode {
  if (v === null || v === "" || (typeof v === "object" && !Object.keys(v as object).length)) return <span className="ob1-muted">empty</span>;
  if (typeof v === "boolean") return v ? "yes" : "no";
  if ((k === "file_path" || k === "notebook_path") && typeof v === "string") return <button className="ob1-file" title={v} onClick={() => openFile(v, cwd)}>{v}</button>;
  if (typeof v === "string" && (k === "command" || k === "content" || k === "old_string" || k === "new_string"))
    return <><pre className="ob1-pre">{v}</pre><Copy text={v} what={fieldName(k).toLowerCase()} /></>;
  if (typeof v === "string") return <span className="ob1-keep">{v}</span>;
  if (Array.isArray(v)) return <ol>{v.map((x, n) => <li key={n}><CallValue k="" v={x} cwd={cwd} /></li>)}</ol>;
  if (typeof v === "object") return <CallFields input={v as Record<string, unknown>} cwd={cwd} />;
  return String(v);
}
function CallFields({ input, cwd }: { input: Record<string, unknown>; cwd: string }) {
  return <dl className="ob1-dl">{Object.entries(input).map(([k, v]) => <div key={k}><dt>{fieldName(k)}</dt><dd><CallValue k={k} v={v} cwd={cwd} /></dd></div>)}</dl>;
}
function CallPart({ item }: { item: InboxItem }) {
  const call = readCall(item.text);
  return (
    <Part title={callTitle(item.tool)} band="info" extra={item.tool} data="call">
      {call?.cut && <p className="ob1-note">This call is long: the card holds only its first {item.text.length.toLocaleString("en")} characters.</p>}
      {call ? <CallFields input={call.input} cwd={item.cwd} /> : <pre className="ob1-pre">{item.text}</pre>}
      <div className="ob1-acts"><Copy text={item.text} what="the exact call" /></div>
    </Part>
  );
}

// ---- G4: a result's work -----------------------------------------------------------------------------------------

const Rows = ({ rows }: { rows: string[] }) => (rows.length ? <ul>{rows.map((x, n) => <li key={n}>{x}</li>)}</ul> : <p className="ob1-muted">None</p>);

function ResultBody({ item, items }: { item: InboxItem; items: InboxItem[] }) {
  const r = item.report;
  const qs = reviewQuestions(item, items);
  const waiting = cancelPending(item) ? 0 : qs.filter((q) => q.status === "open").length;
  const batches: InboxItem[][] = [];
  for (const q of [...qs].sort((a, b) => a.createdAt.localeCompare(b.createdAt) || (a.batchIndex ?? 0) - (b.batchIndex ?? 0))) {
    const b = batches.find((x) => q.batchId && x[0].batchId === q.batchId);
    if (b) b.push(q); else batches.push([q]);
  }
  const status = r ? reportStatus(r, waiting) : "";
  const changes = r ? r.created.length + r.updated.length + r.sent.length : 0;
  return (
    <>
      {r && (
        <>
          <div className="oo-tiles" data-report={status}>
            <div className="oo-tile"><b className={r.status === "Failed" ? "ob1-bad-fg" : undefined}>{status}</b><span>result</span></div>
            <div className="oo-tile"><b>{runTime(r.seconds)}</b><span>time</span></div>
            <div className="oo-tile"><b>{changes}</b><span>changes</span></div>
            <div className="oo-tile"><b>{qs.length + r.skipped.length}</b><span>for you</span></div>
          </div>
          <Part title="Bottom line" band="info" data="bottom"><p>{r.bottom_line}</p></Part>
        </>
      )}
      {item.text.trim() && <Part title="Done" band="go" extra={(item.version ?? 1) > 1 ? `v${item.version}` : undefined} data="done"><Md lines text={item.text} cwd={item.cwd} /></Part>}
      {(item.version ?? 1) > 1 && <History item={item} version={item.version!} />}
      {r && changes > 0 && (
        <Part title="Changes" band="info" extra={changes} data="changes">
          {r.created.length > 0 && <><p className="ob1-sub">Created</p><Rows rows={r.created} /></>}
          {r.updated.length > 0 && <><p className="ob1-sub">Updated</p><Rows rows={r.updated} /></>}
          {r.sent.length > 0 && <><p className="ob1-sub">Sent or run</p><Rows rows={r.sent} /></>}
        </Part>
      )}
      {r && r.decisions.length > 0 && <Part title="Decisions the agent made" band="info" extra={r.decisions.length} data="decisions"><Rows rows={r.decisions} /></Part>}
      {(qs.length > 0 || (r && r.skipped.length > 0)) && (
        <Part title="For you" band="bad" extra={qs.length ? `${waiting} of ${qs.length} questions waiting` : undefined} data="exceptions">
          {batches.map((b) => <Questions key={b[0].id} batch={b} />)}
          {r && r.skipped.length > 0 && (
            <>
              <p className="ob1-sub">Skipped or flagged</p>
              <ul>{r.skipped.map((s, n) => <li key={n}>{s.item} · <b>Fix</b> {s.fix}</li>)}</ul>
            </>
          )}
        </Part>
      )}
      {r && r.next && <Part title="Next" band="hold" data="next"><p>{r.next}</p></Part>}
      {(item.written ?? []).length > 0 && (
        <Part title="Written" band="info" extra={item.written!.length} data="written">
          {item.written!.map((w, n) => (
            <details key={n} className="ob1-fold"><summary>{w.title} · lines {w.from} to {w.to}</summary>
              <button className="ob1-file" title={w.file} onClick={() => openFile(w.file, item.cwd)}>{fileName(w.file)}</button>
              <Md lines text={w.text} cwd={item.cwd} />
            </details>
          ))}
        </Part>
      )}
      {quoteRows(item).length > 0 && (
        <Part title="Quote" band="info" extra={quoteRows(item).length} data="quote">
          {quoteRows(item).map((c) => (
            <details key={c.file} className="ob1-fold"><summary title={c.file}>{fileName(c.file)}</summary><pre className="ob1-pre">{c.quote}</pre></details>
          ))}
        </Part>
      )}
    </>
  );
}

/** the card's earlier versions (the Inbox's VersionLog; the owner, 2026-12-19: "Log list, 5 per page", "use the list but
 *  only load title, the body will load only when clicked"): newest first, 5 a page by a button, a row's work read when opened */
function History({ item, version }: { item: InboxItem; version: number }) {
  const log = useVersionLog(item.id, version);
  const oldest = log.rows[log.rows.length - 1]?.n ?? version;
  return (
    <Part title="History" band="hold" extra={`${version - 1} earlier`} data="history">
      <ul className="ob1-rows" data-result-versions>{log.rows.map((r) => <VersionRow key={r.id} r={r} cwd={item.cwd} />)}</ul>
      {log.done
        ? <p className="ob1-muted" data-log-end>{log.rows.length === 0 ? (log.loading ? "loading" : "no earlier version kept") : oldest > 1 ? `v1 to v${oldest - 1} not kept (cards kept 20 before 2026-12-19)` : "v1 is the first"}</p>
        : <button className="oo-b oo-st" data-act="history-more" disabled={log.loading} onClick={log.more}>{log.loading ? "Loading" : `Load ${VERSION_PAGE} older`}</button>}
    </Part>
  );
}
function VersionRow({ r, cwd }: { r: VersionHead; cwd: string }) {
  const [body, setBody] = useState<VersionBody | null | undefined>(undefined);
  const [asked, setAsked] = useState(false);
  return (
    <li data-version={r.n}>
      <details className="ob1-fold" onToggle={(e) => { if (!(e.currentTarget as HTMLDetailsElement).open || asked) return; setAsked(true); readVersionBody(r.id).then(setBody, () => setBody(null)); }}>
        <summary>v{r.n} · {dd(r.at)} {tm(r.at)} · {r.title}{r.answer && <> · your review: {r.answer.choice || "Reviewed"}</>}</summary>
        {asked && r.answer?.text && <p><b>Your note:</b> {r.answer.text}</p>}
        {!asked ? null : body === undefined ? <p className="ob1-muted">loading</p> : body === null ? <p className="ob1-muted">this version's work is not found</p> : (
          <>
            {body.text?.trim() ? <Md lines text={body.text} cwd={cwd} /> : <p className="ob1-muted">no text</p>}
            {(body.files ?? []).map((f) => <div key={f}><button className="ob1-file" title={f} onClick={() => openFile(f, cwd)}>{fileName(f)}</button></div>)}
          </>
        )}
      </details>
    </li>
  );
}

function Files({ item }: { item: InboxItem }) {
  return (
    <Part title={item.kind === "result" ? "Files to review" : "Files"} band="info" extra={item.files.length} data="files">
      <ul className="ob1-files">
        {item.files.map((f) => {
          const c = (item.changes ?? []).find((x) => x.file === f);
          return (
            <li key={f}>
              <button className="ob1-file" title={f} onClick={() => openFile(f, item.cwd)}>{fileName(f)}</button>
              {c && <div className="ob1-muted"><b>Changed:</b> {c.changed} · <b>Check:</b> {c.check}</div>}
            </li>
          );
        })}
      </ul>
    </Part>
  );
}

// ---- G3 and G4: the answer of a card that is not a question --------------------------------------------------------

function AnswerPart({ item, plan }: { item: InboxItem; plan?: Plan }) {
  const [text, setText] = useBoxDraft(`item.${item.id}`);
  const [busy, setBusy] = useState(false), [error, setError] = useState("");
  const gen = generatedApproval(item, plan);
  // what the Inbox's send writes (Inbox.tsx InboxView send): the answer, then on an approved Generated result its files
  async function send(c: string, said?: string) {
    setBusy(true); setError("");
    try {
      await answerItem(item.id, c, said ?? text.trim());
      const g = approvesNote(c, text.trim()) ? generatedApproval(item, plan) : null;
      if (g && plan) await sendApproveGenerated(plan, g);
      setText("");
    } catch (e) { setError(errWords(e)); }
    setBusy(false);
  }
  return (
    <Part title={item.kind === "result" ? "Your review" : item.kind === "approval" ? "Allow this call?" : "Your answer"} band="go" data="answer">
      <GrowText draft={`item.${item.id}`} value={text} onText={setText} label={item.kind === "result" ? "Optional note" : "Note"}
        placeholder={item.kind === "result" ? "Optional note: sent with Reject or Send note" : "Optional note"} />
      <div className="ob1-acts">
        {item.kind === "suggestion" && (
          <>
            <button className="oo-b oo-go2" disabled={busy} data-act="accept" onClick={() => send("Accept")}>Accept</button>
            <button className="oo-b oo-st" disabled={busy} data-act="decline" onClick={() => send("Decline")}>Decline</button>
          </>
        )}
        {item.kind === "approval" && (
          <>
            <TwoPress label="Allow" again="Press again to allow" cls="oo-go2" busy={busy} data="allow" act={() => send("Allow")} />
            <button className="oo-b oo-stop" disabled={busy} data-act="deny" onClick={() => send("Deny")}>Deny</button>
          </>
        )}
        {item.kind === "result" && (
          <>
            <TwoPress label={gen ? "Approve this file" : "Approve"} again="Press again to approve" cls="oo-go2" busy={busy} data="approve"
              title={gen ? `Approves the files of ${gen.folder} onto the plan's Generated section` : undefined} act={() => send("Approve")} />
            <TwoPress label="Reject" again="Press again to reject" cls="oo-stop" busy={busy} data="reject"
              title={text.trim() ? "Sends your note to the session as Rejected" : "Closes the review as failed; no run starts"}
              act={() => send("Reviewed, see note", text.trim() ? "Rejected: " + text.trim() : "cancel")} />
            <button className="oo-b oo-st" disabled={busy} data-act="reviewed" onClick={() => send(text.trim() ? "Reviewed, see note" : "")}>{text.trim() ? "Send note" : "Mark reviewed"}</button>
          </>
        )}
      </div>
      {error && <p className="ob1-bad" role="alert">{error}</p>}
    </Part>
  );
}

function Answered({ item }: { item: InboxItem }) {
  const a = item.answer;
  return (
    <Part title="Your answer" band="go" extra={item.deliveredVia ? (item.deliveredVia === "live" ? "delivered live" : "delivered by resume") : statusText(item)} data="answered">
      {a?.choice || a?.text?.trim() ? <div><Said choice={a?.choice} text={a?.text} cwd={item.cwd} /></div> : <p className="ob1-muted">Reviewed, no note</p>}
      {a?.note && <p className="ob1-muted">Note before Cancel, not sent: {a.note}</p>}
      {item.deliveredVia === "resume" && item.commandId && <details className="ob1-fold"><summary>The session's reply</summary><PcText run={item.commandId} cwd={item.cwd} /></details>}
    </Part>
  );
}

/** a sent review note held for its open questions: Send now, or Cancel (rejects the review) (Inbox.tsx HeldNote) */
function HeldPart({ item, items }: { item: InboxItem; items: InboxItem[] }) {
  const [busy, setBusy] = useState(false), [error, setError] = useState("");
  if (cancelPending(item)) return <p className="ob1-note" data-cancel-pending>Cancelled: nothing is sent. Its questions close when the bridge is on.</p>;
  const qs = heldFor(item, items);
  if (!qs.length) return null;
  const act = async (f: (i: InboxItem) => Promise<void>) => { setBusy(true); try { await f(item); } catch (e) { setError(errWords(e)); } setBusy(false); };
  return (
    <Part title="Note held" band="hold" extra={`${qs.length} waiting`} data="held">
      <p className="ob1-muted">Not sent yet: it waits for your answer to</p>
      <ul>{qs.map((q) => <li key={q.id}>{q.title}</li>)}</ul>
      <div className="ob1-acts">
        <button className="oo-b oo-go" disabled={busy} data-act="sendnow" onClick={() => act(sendHeld)}>Send now</button>
        <TwoPress label="Cancel" again="Press again to cancel" cls="oo-stop" busy={busy} data="cancelheld" title="Rejects this review: failed, its questions close, nothing goes to the session" act={() => act(cancelHeld)} />
      </div>
      {error && <p className="ob1-bad" role="alert">{error}</p>}
    </Part>
  );
}

/** s8: one line on what a reviewed result missed (Missed.tsx MissedLine, sendMissed) */
function MissedPart({ item }: { item: InboxItem }) {
  const [kind, setKind] = useState<MissedKind>("edge case");
  const [text, setText] = useBoxDraft(`missed.${item.id}`);
  const [state, setState] = useState("");
  if (item.missed) return <Part title="What was missing" band="hold" extra={`saved as ${item.missed.record}`} data="missed"><p><b>{item.missed.kind}</b>: {item.missed.text}</p></Part>;
  return (
    <Part title="What was missing?" band="hold" extra="one line" data="missed">
      <div className="ob1-acts" role="group" aria-label="Kind of miss">
        {MISSED_KINDS.map((k) => <button key={k} className={"oo-b " + (kind === k ? "oo-go" : "oo-st")} aria-pressed={kind === k} onClick={() => setKind(k)}>{k}</button>)}
      </div>
      <GrowText draft={`missed.${item.id}`} value={text} onText={(t) => { setText(t); setState(""); }} rows={1} label="What was missing" placeholder="e.g. step titles were hidden on my phone" />
      <div className="ob1-acts">
        <button className="oo-b oo-go" data-act="missed" disabled={!text.trim() || state === "sending"} onClick={() => {
          setState("sending");
          sendMissed(item, kind, text).then(() => { setState("sent; the bridge saves it"); setText(""); }, (e) => setState(errWords(e)));
        }}>Save</button>
        {state && <span className="ob1-muted">{state}</span>}
      </div>
    </Part>
  );
}

const WAIT: Record<string, string> = {
  turn: "The session is in a turn: your answer goes when it ends.",
  resources: "This PC is low on free disk, RAM or GPU: your answer goes when there is room again.",
  copy: "The run's folder copy is being made: your answer goes when it is ready.",
  server: "This PC is slow to start the inbox server: your answer goes when it starts fast again (at most 10 minutes).",
  upgrade: "The plan is being moved to the latest format first: your answer goes to the new plan's session.",
};
/** an answer that waits on its way to the session: Cancel, or Send anyway when the session may be open in the app */
function Delivery({ item }: { item: InboxItem }) {
  const [error, setError] = useState("");
  if (!((item.status === "answered" || item.status === "delivering") && item.waitReason)) return null;
  return (
    <Part title="On its way" band="hold" data="delivery">
      <p>{item.waitReason === "turn" ? `${turnWords(item.waitTurn)} Your answer goes when it ends, or press Send now.` : WAIT[item.waitReason] ?? "The session was last used in the app or a terminal and may still be open there: tell it through Remote Control, or send it anyway."}</p>
      <div className="ob1-acts">
        <TwoPress label="Cancel" again="Press again to cancel" cls="oo-stop" data="cancelanswer" act={() => cancelAnswer(item).catch((e) => setError(errWords(e)))} />
        {item.waitReason === "turn" && item.commandId && <SendNow cls="oo-b oo-go2" send={() => sendNowAnswer(item)} />}
        {item.waitReason === "app" && (
          <button className="oo-b oo-st" data-act="force" disabled={item.force} title="A second process: the open window won't see it"
            onClick={() => forceAnswer(item).catch((e) => setError(errWords(e)))}>{item.force ? "Sending anyway" : "Send anyway"}</button>
        )}
      </div>
      {error && <p className="ob1-bad" role="alert">{error}</p>}
    </Part>
  );
}

/** Temp (keep for later, out of every count) and Hold for a phase (Inbox.tsx TempBox, HoldBox) */
function LaterPart({ item, items, plan }: { item: InboxItem; items: InboxItem[]; plan?: Plan }) {
  const [busy, setBusy] = useState(false), [error, setError] = useState(""), [said, setSaid] = useState("");
  const group = tempGroup(item, items);
  const canTemp = group.some((q) => q.status === "open" && !q.withdrawn) && !cancelPending(item);
  const temp = group.some(isTemp);
  const qs = plan && item.planId === plan.id && !isTemp(item) ? toHold(item, items) : [];
  if (!canTemp && !temp && !qs.length) return null;
  const now = plan ? phaseOf(plan) : "explore";
  const run = async (f: () => Promise<unknown>, done: string) => { setBusy(true); setError(""); try { await f(); setSaid(done); } catch (e) { setError(errWords(e)); } setBusy(false); };
  return (
    <Part title="Later" band="hold" data="later" extra={temp ? "temp" : undefined}>
      <div className="ob1-acts">
        {temp ? <button className="oo-b oo-st" disabled={busy} data-act="bringback" onClick={() => run(() => setTemp(item, items, true), "Waits for you again")}>Bring back</button>
          : canTemp && <button className="oo-b oo-st" disabled={busy} data-act="temp" title="Keep this message for later: it stays, out of every count, nothing sent" onClick={() => run(() => setTemp(item, items), "Kept as temp")}>Temp</button>}
      </div>
      {temp && <p className="ob1-muted">Kept for later {ago(group.find(isTemp)?.temp?.at ?? item.createdAt)}, not counted, nothing sent.</p>}
      {qs.length > 0 && (
        <>
          <p className="ob1-sub">Close and hold {qs.length} question{qs.length === 1 ? "" : "s"} until the plan moves to (now {phaseName(now)})</p>
          <div className="ob1-acts" data-hold>
            {PHASES.filter((p) => p.id !== now).map((p) => (
              <TwoPress key={p.id} label={p.name} again={`Press again: hold for ${p.name}`} busy={busy} data={"hold-" + p.id} title={p.means}
                act={() => run(() => holdQuestions(item, qs, p.id), `On hold until ${phaseName(p.id as Phase)}`)} />
            ))}
          </div>
        </>
      )}
      {said && <p className="ob1-ok" role="status">{said}</p>}
      {error && <p className="ob1-bad" role="alert">{error}</p>}
    </Part>
  );
}
