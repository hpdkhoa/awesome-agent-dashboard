import { useRef, useState, type KeyboardEvent, type ReactNode } from "react";
import { Popup } from "./Popup";

// The slim top bar: what is needed all the time stays on the bar; everything else is in this one "⋯" menu.
// lines: facts to read (active, spend, sync, bridges). items: things to press. alert: a dot on the button when a line
// inside asks for attention, so nothing important is hidden without a sign.
export type TopItem = { id: string; label: ReactNode; keys?: string; title?: string; disabled?: boolean; run: () => void };

export function TopMenu({ lines, items, alert = false }: { lines: ReactNode[]; items: TopItem[]; alert?: boolean }) {
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  const btn = useRef<HTMLButtonElement>(null);
  // focus on open, Escape, a press outside and the way back to the button: Popup.tsx, as every popup of the page
  function keys(e: KeyboardEvent<HTMLElement>) {
    const all = [...e.currentTarget.querySelectorAll<HTMLButtonElement>("[role=menuitem]:not(:disabled)")];
    const i = all.indexOf(document.activeElement as HTMLButtonElement);
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      all[Math.max(0, Math.min(all.length - 1, i + (e.key === "ArrowDown" ? 1 : -1)))]?.focus();
    }
  }
  return (
    <div className="top-more" ref={box}>
      <button ref={btn} className="chip top-more-btn" aria-label={alert ? "More, something needs a look" : "More"} title="More: status, Office views, shortcuts, sign out"
        aria-haspopup="menu" aria-expanded={open} onClick={() => setOpen((v) => !v)}>
        ⋯{alert && <span className="top-alert" aria-hidden="true" />}
      </button>
      {open && (
        <Popup role="menu" className="top-more-menu" label="More" leave outside="press" within={box} returnTo={btn} onClose={() => setOpen(false)} onKeyDown={keys}>
          <div className="top-more-lines">{lines.map((l, i) => <div key={i}>{l}</div>)}</div>
          <div>
            {items.map((x) => (
              <button key={x.id} role="menuitem" data-top-item={x.id} title={x.title} disabled={x.disabled} onClick={() => { setOpen(false); x.run(); }}>
                <span>{x.label}</span>{x.keys && <kbd>{x.keys}</kbd>}
              </button>
            ))}
          </div>
        </Popup>
      )}
    </div>
  );
}
