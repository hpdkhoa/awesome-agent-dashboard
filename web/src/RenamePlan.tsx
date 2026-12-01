// Rename a plan and copy its link (planName.ts)
import { useState } from "react";
import { renamePlan, type Plan } from "./data";
import { nameLength, NAME_LIMIT, planLink, renameFields, tooLong } from "./planName";

export function RenamePlan({ plan, onClose }: { plan: Plan; onClose: () => void }) {
  const [text, setText] = useState(plan.title);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const first = plan.firstTitle ?? plan.title;
  const over = tooLong(text);
  async function save() {
    if (busy || over) return;
    const fields = renameFields(plan, text);
    if (!fields) return onClose();
    setBusy(true);
    try {
      await renamePlan(plan.id, fields);
      onClose();
    } catch (e) {
      setError(String((e as { code?: string }).code ?? e));
      setBusy(false);
    }
  }
  return (
    <div className="modal-back" onClick={(e) => (e.stopPropagation(), !busy && onClose())}>
      <form className="modal" role="dialog" aria-label="Rename plan" data-rename={plan.id} onClick={(e) => e.stopPropagation()}
        onSubmit={(e) => (e.preventDefault(), void save())} onKeyDown={(e) => e.key === "Escape" && !busy && onClose()}>
        <h3>Rename plan</h3>
        <input className="plan-name-input" autoFocus aria-label="Plan name" value={text} placeholder={first} disabled={busy} onChange={(e) => setText(e.target.value)} />
        <ul className="small muted">
          <li>Blank puts the first name back
            <ul><li>{first}</li></ul>
          </li>
          <li className={over ? "bad" : ""}>{nameLength(text)} of {NAME_LIMIT} characters{over ? ", too long to save" : ""}</li>
        </ul>
        {error && <p className="bad small">{error}</p>}
        <div className="row-btns">
          <button type="button" disabled={busy} onClick={onClose}>Cancel</button>
          <button type="submit" disabled={busy || over}>{busy ? "Saving" : "Save"}</button>
        </div>
      </form>
    </div>
  );
}

export function CopyPlanLink({ id }: { id: string }) {
  const [said, setSaid] = useState("");
  const link = window.location.origin + planLink(id);
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(link);
      setSaid("Copied");
      setTimeout(() => setSaid(""), 2000);
    } catch {
      setSaid(link); // the browser refused: the link itself, to select
    }
  };
  return said === link
    ? <code className="small" style={{ userSelect: "all" }}>{link}</code>
    : <button className="chip" title={link} onClick={copy}>{said || "Copy link"}</button>;
}
