// The shortcut map (the owner, 2026-12-15: "I want the shortcut mapping section, create it"; picks "List + remap" and
// "Settings + ? popup"). One table, shown in the Settings tab (a folded section) and as a popup on the "keys" key (? by
// default, outside text boxes). Each key can be changed: Change, then press the new keys; a key that clashes with another
// one, types in a text box or is the browser's own is refused with the reason. Kept in this browser (keyMap.ts).
import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import {
  FIXED, KEYS, KEYS_EVENT, changed, changedCount, chordOf, def, hit, keyName, parse, resetAll, show, resetKey, setKey, whereName, type KeyId,
} from "./keyMap";
import { otherPopupOpen } from "./keyNav";

export const SHORTCUTS_EVENT = "aad-shortcuts"; // sent on window: opens the popup, as its key does
export const SHORTCUT_COUNT = KEYS.length + FIXED.length;

// draws again when a key changes (here, in another popup or in another tab of this browser)
export function useKeys() {
  const [, set] = useState(0);
  useEffect(() => {
    const again = () => set((n) => n + 1);
    window.addEventListener(KEYS_EVENT, again);
    const other = (e: StorageEvent) => e.key === "aad.keys" && again();
    window.addEventListener("storage", other);
    return () => { window.removeEventListener(KEYS_EVENT, again); window.removeEventListener("storage", other); };
  }, []);
}

function KeyRow({ id, rec, onRec }: { id: KeyId; rec: KeyId | null; onRec: (id: KeyId | null) => void }) {
  const d = def(id);
  const [why, setWhy] = useState("");
  const waiting = rec === id;
  // while waiting, the next press is the new key: it reaches no other handler (capture, stopped); Esc cancels
  useEffect(() => {
    if (!waiting) return;
    const take = (e: KeyboardEvent) => {
      e.preventDefault();
      e.stopImmediatePropagation();
      if (e.key === "Escape" && !e.ctrlKey && !e.altKey && !e.shiftKey) { onRec(null); return; }
      const c = chordOf(e);
      if (!c) return; // a modifier alone: keep waiting for the key
      const no = setKey(id, c);
      setWhy(no);
      if (!no) onRec(null);
    };
    window.addEventListener("keydown", take, true);
    return () => window.removeEventListener("keydown", take, true);
  }, [waiting]);
  return (
    <div className="set-row keys-row" data-key={id}>
      <div className="set-what">
        <b>{d.does}</b>
        <span className="small muted">{whereName(d.where)}{changed(id) ? ` · default ${showDefault(id)}` : ""}</span>
        {why && <span className="small keys-why" role="alert">{why}</span>}
      </div>
      <div className="set-ctl">
        <kbd className={waiting ? "keys-kbd wait" : "keys-kbd"} aria-live="polite">{waiting ? "Press the new keys · Esc cancels" : keyName(id)}</kbd>
        {!waiting && <button className="chip" onClick={() => (setWhy(""), onRec(id))}>Change</button>}
        {waiting && <button className="chip" onClick={() => onRec(null)}>Cancel</button>}
        {!waiting && changed(id) && <button className="chip" onClick={() => (setWhy(""), resetKey(id))}>Default</button>}
      </div>
    </div>
  );
}

// the default's name (keyName reads the saved key, so the default is drawn from its own chord)
const showDefault = (id: KeyId) => show(parse(def(id).chord));

export function ShortcutTable() {
  useKeys();
  const [rec, setRec] = useState<KeyId | null>(null);
  const n = changedCount();
  return (
    <div className="keys-map">
      {KEYS.map((k) => <KeyRow key={k.id} id={k.id} rec={rec} onRec={setRec} />)}
      <p className="small muted keys-fixed-head">Fixed keys (not one press, or a popup's own) · {FIXED.length}</p>
      {FIXED.map((f) => (
        <div className="set-row keys-row fixed" key={f.keys}>
          <div className="set-what"><b>{f.does}</b></div>
          <div className="set-ctl"><kbd className="keys-kbd">{f.keys}</kbd></div>
        </div>
      ))}
      <p className="small muted">
        This browser only · {n} changed{" "}
        {n > 0 && <button className="chip" onClick={() => (setRec(null), resetAll())}>Reset all to default</button>}
      </p>
    </div>
  );
}

// the popup: the "keys" key (? by default) outside a text box opens it; Esc or a click outside closes it
export function ShortcutPopup() {
  useKeys();
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    // one popup at a time (the owner, 2026-12-15: "no Menu popup show up" over another popup): not over Start or any other
    const key = (e: KeyboardEvent) => { if (!open && hit(e, "keys")) { e.preventDefault(); if (!otherPopupOpen(document)) setOpen(true); } };
    const press = () => setOpen(true);
    document.addEventListener("keydown", key);
    window.addEventListener(SHORTCUTS_EVENT, press); // the ⋯ menu of the top bar
    return () => { document.removeEventListener("keydown", key); window.removeEventListener(SHORTCUTS_EVENT, press); };
  }, [open]);
  useEffect(() => { if (open) box.current?.focus(); }, [open]);
  if (!open) return null;
  return createPortal(
    <>
      <div className="key-pop-back" aria-hidden="true" onMouseDown={() => setOpen(false)} />
      <div ref={box} className="key-pop keys-pop" role="dialog" aria-label="Shortcuts" tabIndex={-1}
        onKeyDown={(e) => { if (e.key === "Escape") { e.preventDefault(); setOpen(false); } }}>
        <div className="keys-pop-head muted small">Shortcuts · {SHORTCUT_COUNT} · {keyName("keys")} opens this · Esc closes · also in Settings</div>
        <ShortcutTable />
      </div>
    </>,
    document.body,
  );
}
