// The Office's own panes: the frame every frontoffice control is drawn in (the owner, 2026-12-30: "Check the current
// fullscreen office (I called frontoffice) functionals compare to my main dashboard (I called backoffice)", then on the 16
// gaps G1 to G14 "A. Build in the Office", and on how: "B. Office-made controls per gap"). One pane at a time stands over
// the scene, in the Office's warm colours (galaxy: its blue glass), above the order dock, with Back (to the pane it came
// from), its title and Hide. Panes open each other through the Office nav (useOfficeNav): an Open in a card opens the
// session pane, a run's plan opens the plan pane, and so on, so nothing in the Office leads to a tab hidden by fullscreen.
import { createContext, useContext, useLayoutEffect, useRef, type ReactNode } from "react";
import { Popup } from "./Popup";
import "./office-pane.css";

/** a pane of the Office, by what it shows */
export type Pane =
  | { kind: "item"; id: string } // G1 to G4: one inbox card, whole, with every answer control
  | { kind: "session"; id: string } // G1, G6, G7: a session (free or in a plan) and its runs
  | { kind: "run"; id: string } // G7: one run, with its live text, jobs and agents
  | { kind: "plan"; id: string; tab?: string } // G8 to G10: a plan's phase, status, steps, board, files, harness, ledger, messages, versions
  | { kind: "projects"; id?: string } // G11: the projects, or one project
  | { kind: "records"; q?: string } // G12: the KB records
  | { kind: "cost" } // G13: today's cost and the Report numbers
  | { kind: "bridge" } // G14: bridge health
  | { kind: "total" }; // the Total report: every project and plan on the machine screen (TotalReport.tsx)

/** opens a pane; inside the Office every Open goes here (G1), so nothing lands on a hidden tab */
export type OfficeNav = {
  open: (p: Pane) => void;
  openItem: (id: string) => void;
  openSession: (id: string) => void;
  openRun: (id: string) => void;
  openPlan: (id: string, tab?: string) => void;
  /** go to a plan's floor in the town (the camera flies there) */
  toFloor?: (project: string, plan: string) => void;
  /** go to a project's house */
  toHouse?: (project: string) => void;
};
const Nav = createContext<OfficeNav | null>(null);
export const OfficeNavProvider = Nav.Provider;
/** the Office nav, or null outside the Office */
export const useOfficeNav = () => useContext(Nav);

/** the frame of one pane: Back, the title, Hide; the body scrolls inside; the pane stops above the dock and inside the scene */
export function OfficePane({ title, label, onClose, onBack, wide = false, children, extra, kind }: { title: ReactNode; label: string; onClose: () => void; onBack?: () => void;
  wide?: boolean; children: ReactNode; extra?: ReactNode; kind: string }) {
  const box = useRef<HTMLElement | null>(null);
  useLayoutEffect(() => {
    const p = box.current, world = p?.closest(".ow-world, .gx-wrap, .ow") as HTMLElement | null;
    if (!p || !world) return;
    const fit = () => {
      const w = world.getBoundingClientRect(), r = p.getBoundingClientRect(), d = world.querySelector(".oo-dock")?.getBoundingClientRect();
      const under = d && d.height > 0 && d.left < r.right && d.right > r.left ? d.top : w.bottom;
      p.style.maxHeight = Math.max(200, Math.floor(under - 8 - Math.max(w.top + 8, r.top))) + "px";
    };
    fit(); const ro = new ResizeObserver(fit); ro.observe(world); return () => ro.disconnect();
  }, []);
  return (
    <Popup className={"oo-panel oo-pane" + (wide ? " oo-pane-wide" : "")} label={label} focus="box" onClose={onClose} boxRef={box} data-pane={kind}>
      <div className="oo-pane-head">
        {onBack && <button className="oo-b oo-st" onClick={onBack} title="Back to the pane before">‹ Back</button>}
        <h3>{title}</h3>
        {extra}
        <button className="oo-b oo-st" onClick={onClose}>Hide</button>
      </div>
      <div className="oo-pane-body">{children}</div>
    </Popup>
  );
}
