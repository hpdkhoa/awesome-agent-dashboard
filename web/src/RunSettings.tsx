// The settings of a run. The owner (2026-12-26): "the run setting need to move to setting page": drawn in the Settings tab,
// group "Runs" (it was under the lists of the Runs tab). Its own file, so Settings does not pull in the Runs tab code.
import { FRESH_OVER, STUCK_MINUTES, setRunMode, setRunPrefs, useRunMode, useRunPrefs } from "./data";
import { BridgeSettings } from "./runTarget";

// One switch for every run the dashboard sends: starts, plans, messages and late answers.
export function ModeSwitch() {
  const mode = useRunMode();
  const prefs = useRunPrefs();
  if (!mode) return null;
  return (
    <div className="mode-switch">
      <span className="label">Approvals</span>
      <button className={mode === "manual" ? "tab on" : "tab"} onClick={() => setRunMode("manual")}>Manual</button>
      <button className={mode === "auto" ? "tab on" : "tab"} onClick={() => setRunMode("auto")}>Auto</button>
      <span className="label">Auto delete</span>
      <button className={prefs?.autoDelete ? "tab on" : "tab"} onClick={() => setRunPrefs({ autoDelete: true })}
        title="On: in Auto, a delete runs without asking you; Claude's own auto check decides it. Money still asks.">On</button>
      <button className={prefs?.autoDelete ? "tab" : "tab on"} onClick={() => setRunPrefs({ autoDelete: false })}
        title="Off: every delete asks you in the inbox, Auto or Manual">Off</button>
      <span className="label">Fresh with a handoff over</span>
      <select value={prefs?.freshOver ?? 300000} onChange={(e) => setRunPrefs({ freshOver: Number(e.target.value) })} aria-label="fresh session over"
        title="A message to a session whose context is over this size goes to a fresh session with a handoff: faster turns, less of your 5-hour window">
        {FRESH_OVER.map(([k, n]) => <option key={k} value={k}>{n}</option>)}
      </select>
      <span className="label">Stuck call after</span>
      <select value={prefs?.stuckMinutes ?? 5} onChange={(e) => setRunPrefs({ stuckMinutes: Number(e.target.value) })} aria-label="stuck call limit"
        title="A tool call open longer than this is flagged on its run and pushed to your phone">
        {STUCK_MINUTES.map((m) => <option key={m} value={m}>{m} min</option>)}
      </select>
      <span className="label">Each bridge</span>
      <BridgeSettings />
      <span className="muted small">Each bridge's picks apply to its runs unless a message picks its own. Over the size, a message starts fresh with a handoff.</span>
      <span className="muted small">
        {mode === "auto"
          ? "Auto: Claude Code approves most steps, the inbox gets the rest."
          : "Manual: every approval comes to the inbox."}
      </span>
    </div>
  );
}
