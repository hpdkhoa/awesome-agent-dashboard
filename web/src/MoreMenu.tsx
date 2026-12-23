import { useRef, useState } from "react";
import { deleteRecords, inTrash, linkedRecords, stopRunning, type Linked } from "./links";
import { planFolder } from "./storeData";
import { isPlainTab } from "./keyNav";
import { Popup } from "./Popup";

// The "..." button on every record the page stores in Firestore (the owner's words, 2026-11-03: "every item that store
// in firestore will have a "..." button, inside it will have the first button is delete record from firestore").
// items: a record's own actions. Delete record stays the first button (the owner's words above).
export function MoreMenu({ path, onDeleted, items = [] }: { path: string; onDeleted?: () => void; items?: { label: string; onClick: () => void }[] }) {
  const [open, setOpen] = useState(false);
  const [list, setList] = useState<Linked[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [forever, setForever] = useState(false); // the owner's "có option xóa vĩnh viễn" (2026-12-15)
  const box = useRef<HTMLSpanElement>(null);
  const btn = useRef<HTMLButtonElement>(null);
  // keyboard only (the owner, 2026-12-15): the menu and the delete popup take the focus when they open, Escape closes
  // them and gives the focus back to the … button, focus that leaves closes them
  // (Popup.tsx does all three, for every popup of the page)
  // the owner, 2026-12-16: "undo it and do "Tab = pick"" (2026-12-15: "in all menu popup kind, tab hotkey mean select
  // (like enter)"): in the … menu Tab presses the focused item as Enter does; Down and Up move between the items, Shift +
  // Tab moves up; Escape closes and gives the focus back to the … button
  function menuKeys(e: import("react").KeyboardEvent<HTMLElement>) {
    const items = [...e.currentTarget.querySelectorAll<HTMLButtonElement>("[role=menuitem]")];
    const i = items.indexOf(document.activeElement as HTMLButtonElement);
    const go = (by: number) => { e.preventDefault(); items[i < 0 ? 0 : Math.max(0, Math.min(items.length - 1, i + by))]?.focus(); };
    if (isPlainTab(e) && !e.shiftKey) { e.preventDefault(); e.stopPropagation(); (items[i] ?? items[0])?.click(); }
    else if (e.key === "ArrowDown") go(1);
    else if (e.key === "ArrowUp" || (isPlainTab(e) && e.shiftKey)) go(-1);
  }

  async function ask() {
    setOpen(false);
    setBusy(true);
    setError("");
    setForever(false);
    try {
      setList(await linkedRecords(path));
    } catch (e) {
      setError(String((e as { code?: string }).code ?? e));
    }
    setBusy(false);
  }
  async function remove() {
    setBusy(true);
    try {
      await stopRunning(list!);
      await deleteRecords(list!.map((x) => x.path), { forever: forever || !soft, label: list![0]?.label || list![0]?.path });
      setList(null);
      onDeleted?.();
    } catch (e) {
      setError(String((e as { code?: string }).code ?? e));
    }
    setBusy(false);
  }

  const running = list?.filter((x) => x.running !== undefined).length ?? 0;
  const inApp = list?.filter((x) => x.openInApp).length ?? 0;
  const plansIn = (list ?? []).filter((x) => x.path.startsWith("plans/")).map((x) => x.path.split("/")[1]);
  const soft = inTrash((list ?? []).map((x) => x.path));
  return (
    <span className="more" ref={box} onClick={(e) => e.stopPropagation()}>
      <button ref={btn} className="more-btn" aria-label="More" aria-haspopup="menu" aria-expanded={open} disabled={busy} onClick={() => setOpen(!open)}>…</button>
      {open && (
        <Popup as="span" role="menu" className="more-menu" label="More" leave outside="press" within={box} returnTo={btn} onClose={() => setOpen(false)}
          onKeyDown={(e) => menuKeys(e)}>
          <button role="menuitem" className="bad" onClick={ask}>Delete record</button>
          {items.map((x) => <button key={x.label} role="menuitem" onClick={() => (setOpen(false), x.onClick())}>{x.label}</button>)}
        </Popup>
      )}
      {error && !list && <span className="bad small"> {error}</span>}
      {list && (
        <Popup className="modal" back="modal-back" quiet modal label="Delete records" busy={busy} leave returnTo={btn} onClose={() => setList(null)}>
            <h3>Delete {list.length === 1 ? "this record" : `${list.length} records`}?</h3>
            {running > 0 && <p className="wait-fg">{running} running, will be stopped.</p>}
            {plansIn.length > 0 && (!soft || forever) && (
              <p className="wait-fg">On your PC: {plansIn.map((p) => `${planFolder(p)}/`).join(", ")} in the plan's project folder will be deleted too.</p>
            )}
            {inApp > 0 && (
              <p className="bad small">
                {inApp === 1 ? "1 session is" : `${inApp} sessions are`} open in the Claude app. The dashboard can't stop
                it: it keeps working and can still post new questions. Close it in the app.
              </p>
            )}
            {list.length > 1 && <p className="small muted">The record and the records linked to it:</p>}
            <ul className="del-list">
              {list.map((x) => (
                <li key={x.path}>
                  <code>{x.path}</code> {x.label && <span className="small muted">{x.label}</span>}
                  {x.running !== undefined && <span className="wait-fg small"> · running, will be stopped</span>}
                  {x.openInApp && <span className="bad small"> · open in the Claude app</span>}
                </li>
              ))}
            </ul>
            {soft && (
              <label className="small">
                <input type="checkbox" checked={forever} disabled={busy} onChange={(e) => setForever(e.target.checked)} /> Delete
                forever (skip the Trash)
              </label>
            )}
            <p className="small muted">
              {soft && !forever
                ? "They go to the Trash (Storage > Trash) for 7 days: restore them there, or delete them forever. After 7 days they are deleted for good."
                : "Files on your PC and Claude Code's logs stay. This cannot be undone."}
            </p>
            {error && <p className="bad small">{error}</p>}
            <div className="row-btns">
              <button disabled={busy} onClick={() => setList(null)}>Cancel</button>
              <button className="danger" disabled={busy} onClick={remove}>{busy ? "Deleting" : soft && !forever ? `Move ${list.length} to Trash` : `Delete ${list.length} forever`}</button>
            </div>
        </Popup>
      )}
    </span>
  );
}
