import { ModalPopup } from "./Popup";
import { StartForm } from "./Runs";

// D1 (the owner, 2026-12-14, s10: "One + Start button"): one Start form for the whole page. The header's "+ Start"
// button and Ctrl+K open it as a popup on any tab; session or plan is a pick inside. It replaces the five copies that
// sat in the left panels of Inbox, Office, Runs, Sessions and Plans (s8 duplicates D1 and D2).
export type StartKind = "session" | "plan";

// personal: opened from Personal (s5): the start is marked personal (the owner's pick: work "Started from Personal" is personal)
// project: opened by Start here on the Projects page: the form starts on that project
export function StartDialog({ kind, onKind, onClose, personal = false, project = "", text = "" }: { kind: StartKind | null; onKind: (k: StartKind) => void; onClose: () => void; personal?: boolean; project?: string; text?: string }) {
  return (
    // a native modal dialog: focus stays inside, Escape closes it, focus goes back to the button that opened it; a press on
    // the dim backdrop (the dialog itself, outside its padded body) closes it too
    <ModalPopup open={!!kind} className="start-dialog" labelledBy="start-dialog-title" onClose={onClose}>
      {kind && (
        <div className="start-dialog-body">
          <div className="start-dialog-head">
            <h2 id="start-dialog-title">Start a {kind}</h2>
            <div className="start-kind" role="radiogroup" aria-label="What to start">
              {(["session", "plan"] as const).map((k) => (
                <button key={k} role="radio" aria-checked={kind === k} className={kind === k ? "chip on" : "chip"} onClick={() => onKind(k)}>
                  {k === "session" ? "Session" : "Plan"}
                </button>
              ))}
            </div>
            <button className="start-dialog-close" onClick={onClose}>Close</button>
          </div>
          <StartForm key={kind + project + text} plan={kind === "plan"} personal={personal} project={project} text={kind === "session" ? text : ""} />
        </div>
      )}
    </ModalPopup>
  );
}
