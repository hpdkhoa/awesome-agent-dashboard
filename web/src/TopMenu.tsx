import { useEffect, useRef, useState, type KeyboardEvent, type ReactNode } from "react";
import { closeOnLeave, focusInto } from "./keyNav";

// The slim top bar: what is needed all the time stays on the bar; everything else is in this one "⋯" menu.
// lines: facts to read (active, spend, sync, bridges). items: things to press. alert: a dot on the button when a line
// inside asks for attention, so nothing important is hidden without a sign.
export type TopItem = { id: string; label: ReactNode; keys?: string; title?: string; disabled?: boolean; run: () => void };

export function TopMenu({ lines, items, alert = false }: { lines: ReactNode[]; items: TopItem[]; alert?: boolean }) {
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  const btn = useRef<HTMLButtonElement>(null);
  const menu = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    focusInto(menu.current);
    const close = (e: MouseEvent) => box.current && !box.current.contains(e.target as Node) && setOpen(false);
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, [open]);
  function keys(e: KeyboardEvent<HTMLElement>) {
    const all = [...e.currentTarget.querySelectorAll<HTMLButtonElement>("[role=menuitem]:not(:disabled)")];
    const i = all.indexOf(document.activeElement as HTMLButtonElement);
    if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); setOpen(false); btn.current?.focus({ preventScroll: true }); }
    else if (e.key === "ArrowDown" || e.key === "ArrowUp") {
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
        <div ref={menu} className="top-more-menu" onKeyDown={keys} onBlur={closeOnLeave(() => setOpen(false))}>
          <div className="top-more-lines">{lines.map((l, i) => <div key={i}>{l}</div>)}</div>
          <div role="menu" aria-label="More">
            {items.map((x) => (
              <button key={x.id} role="menuitem" data-top-item={x.id} title={x.title} disabled={x.disabled} onClick={() => { setOpen(false); x.run(); }}>
                <span>{x.label}</span>{x.keys && <kbd>{x.keys}</kbd>}
              </button>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
