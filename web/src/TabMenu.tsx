import { useEffect, useRef, useState, type ReactNode } from "react";
import type { TabId } from "./prefs";

// The tab picker of the list panel: one hamburger button that shows the open tab, and the list of tabs under it when
// pressed (the owner's words, 2026-12-08: "the tabs selection in right panel is too long now, I need a hamburger
// button so shrink it back to portable size"). The row of ten tabs set the panel's smallest width; one button does not.
export type TabEntry = { id: TabId; label: string; title?: string; badge?: ReactNode };

export function TabMenu({ tabs, tab, onPick }: { tabs: TabEntry[]; tab: TabId; onPick: (t: TabId) => void }) {
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent) => box.current && !box.current.contains(e.target as Node) && setOpen(false);
    const esc = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", esc);
    return () => (document.removeEventListener("mousedown", close), document.removeEventListener("keydown", esc));
  }, [open]);
  const now = tabs.find((t) => t.id === tab);
  // a count or a live dot of a tab that is not the open one still shows on the closed button
  const others = tabs.filter((t) => t.id !== tab && t.badge);
  return (
    <div className="tab-menu" ref={box}>
      <button className="tab-menu-btn" aria-label="Tabs" aria-haspopup="menu" aria-expanded={open} onClick={() => setOpen(!open)}>
        <span className="tab-menu-icon" aria-hidden="true">☰</span>
        <span className="tab-menu-now">{now?.label ?? tab}{now?.badge}</span>
        {!open && others.map((t) => <span key={t.id} className="tab-menu-other muted small">{t.label}{t.badge}</span>)}
      </button>
      {open && (
        <div className="tab-menu-list" role="menu">
          {tabs.map((t) => (
            <button key={t.id} role="menuitem" title={t.title} className={t.id === tab ? "tab-menu-item on" : "tab-menu-item"}
              onClick={() => (setOpen(false), onPick(t.id))}>
              {t.label}{t.badge}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
