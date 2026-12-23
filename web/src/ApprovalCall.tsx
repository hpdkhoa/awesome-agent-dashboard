// The work of an approval card: what the run asks to do, field by field instead of raw JSON. Every field of the call is
// drawn, known or not, and the exact text stays one click away, so nothing is allowed unseen.
import { useRef, useState, type ReactNode, type SyntheticEvent } from "react";
import { callTitle, fieldName, readCall } from "./readCall";
import { Clamp } from "./Clamp";
import { colourCode } from "./codeColour";
import type { InboxItem } from "./data";
import { openFile } from "./FileView";
import { PHONE_QUERY } from "./phone";
import { handHeight } from "./phoneBox";
import { diffLines } from "./planDiff";
import { Section } from "./Section";
import "./approvalCall.css";

const isFile = (k: string) => k === "file_path" || k === "notebook_path";
const isObject = (v: unknown): v is Record<string, unknown> => !!v && typeof v === "object" && !Array.isArray(v);

const ICONS = { "": "M9 9h11v11H9zM5 15H4V4h11v1", Copied: "M5 13l4 4L19 7", "Could not copy": "M6 6l12 12M18 6L6 18" };

/** The icon in a code block's top right corner: copies the block's whole text, the folded part too. */
function CopyButton({ text, what }: { text: string; what: string }) {
  const [said, setSaid] = useState<keyof typeof ICONS>("");
  const copy = async () => {
    try { await navigator.clipboard.writeText(text); setSaid("Copied"); } catch { setSaid("Could not copy"); } // blocked, or a page without https
    setTimeout(() => setSaid(""), 1500);
  };
  const label = said || `Copy ${what}`;
  return (
    <button className="call-copy" data-said={said} aria-label={label} title={label} onClick={copy}>
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={ICONS[said]} /></svg>
    </button>
  );
}

function Code({ text, file, what }: { text: string; file: string; what: string }) {
  return <pre className="quote-text"><CopyButton text={text} what={what} /><code>{colourCode(text, file).map((t, n) => (t.k ? <span key={n} className={`ck-${t.k}`}>{t.t}</span> : t.t))}</code></pre>;
}

function Value({ v }: { v: unknown }) {
  if (v === null || v === "" || (typeof v === "object" && !Object.keys(v).length)) return <span className="muted">empty</span>;
  if (typeof v === "boolean") return <>{v ? "yes" : "no"}</>;
  if (Array.isArray(v)) return <ol>{v.map((x, n) => <li key={n}><Value v={x} /></li>)}</ol>;
  if (isObject(v)) return <Fields input={v} />;
  return <span className="call-text">{String(v)}</span>;
}

// cwd: given for the call itself, whose long fields fold; the fields inside a field have none
function Fields({ input, cwd }: { input: Record<string, unknown>; cwd?: string }) {
  const file = String(input.file_path ?? input.notebook_path ?? "");
  const { old_string: was, new_string: now } = input;
  const isEdit = typeof was === "string" && typeof now === "string";
  const row = (k: string, v: unknown): ReactNode => {
    if (isFile(k) && typeof v === "string") return <code className="file-link" role="button" tabIndex={0} onClick={() => openFile(v, cwd ?? "")} onKeyDown={(e) => e.key === "Enter" && openFile(v, cwd ?? "")}>{v}</code>;
    // a command is never folded: all of it is what runs
    if (k === "command" && typeof v === "string") return <Code text={v} file="x.sh" what="the command" />;
    if (k === "content" && file && typeof v === "string" && v) return <Clamp lines={16}><Code text={v} file={file} what="the content" /></Clamp>;
    return cwd === undefined ? <Value v={v} /> : <Clamp lines={12}><Value v={v} /></Clamp>;
  };
  return (
    <dl className="call">
      {Object.entries(input).filter(([k]) => !isEdit || (k !== "old_string" && k !== "new_string")).map(([k, v]) => (
        <div key={k} className={typeof v !== "object" && String(v).length < 25 && k !== "command" ? "call-short" : undefined}><dt>{fieldName(k)}</dt><dd>{row(k, v)}</dd></div>
      ))}
      {isEdit && (
        <div><dt>Change</dt><dd><Clamp lines={20}><pre className="ex-diff call-text">
          <CopyButton text={now} what="the new text" />
          {diffLines(was.split("\n"), now.split("\n")).map((l, n) => (
            <div key={n} className={l.op}>{l.op === "add" ? "+ " : l.op === "del" ? "- " : "  "}{l.text}</div>
          ))}
        </pre></Clamp></dd></div>
      )}
    </dl>
  );
}

export function ApprovalWork({ item }: { item: InboxItem }) {
  const call = readCall(item.text);
  const exact = <pre className="quote-text"><CopyButton text={item.text} what="the exact call" />{item.text}</pre>;
  return (
    <Section id="inbox.approval.call" title={callTitle(item.tool)}>
      {call ? (
        <>
          {call.cut && <p className="small wait-fg">This call is long: the card holds only its first {item.text.length.toLocaleString("en")} characters, and what comes after is not shown.</p>}
          <Fields input={call.input} cwd={item.cwd} />
          <details className="small"><summary>Exact call{item.tool && ` (${item.tool})`}</summary>{exact}</details>
        </>
      ) : exact}
    </Section>
  );
}

/** The answer: the note with Allow and Deny in one panel. It sits on the screen's bottom, where a resize corner has no
 *  room to go down, so its top edge drags the note taller; a double click fits the note to its text again. */
export function ApproveBar({ children }: { children: ReactNode }) {
  const from = useRef<{ y: number; h: number } | null>(null);
  const note = (e: SyntheticEvent) => e.currentTarget.parentElement!.querySelector("textarea")!;
  const end = () => { from.current = null; };
  return (
    <div className="approve-bar">
      <div className="approve-grip" aria-hidden="true" title="Drag to resize the note, double-click to fit its text"
        onMouseDown={(e) => e.preventDefault() /* the note keeps the cursor */}
        onPointerDown={(e) => { e.currentTarget.setPointerCapture(e.pointerId); from.current = { y: e.clientY, h: note(e).offsetHeight }; }}
        onPointerMove={(e) => {
          if (!from.current) return;
          const t = note(e);
          t.dataset.tall = "";
          if (matchMedia(PHONE_QUERY).matches) t.dataset.fit = "hand"; // phoneBox.ts leaves a dragged box alone
          t.style.height = handHeight(from.current.h, from.current.y - e.clientY, 0, Math.min(innerHeight, t.closest(".main")?.clientHeight ?? innerHeight)) + "px";
        }}
        onPointerUp={end} onPointerCancel={end}
        onDoubleClick={(e) => { const t = note(e); t.style.height = ""; delete t.dataset.tall; delete t.dataset.fit; }} />
      {children}
    </div>
  );
}
