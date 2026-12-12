// The UX check button (plan 5061060a s4b; the owner's pick, 2026-12-12: "Add to Settings tab"). It starts one Claude
// session on the picked bridge that runs the ui-ux agent: the uxlab gate measures every tab at desktop and phone size
// against the readability walls, and the session posts one review card with the fails and its fix proposals. It
// builds nothing (dec:704, the owner: "Agent proposes, you approve").
import { useState } from "react";
import { startRun } from "./data";
import { RunTargetPicker, folderShort, useRunTarget } from "./runTarget";

export const UX_PROMPT = [
  "UX check, started from the dashboard's Settings tab.",
  "Use the ui-ux agent and the uxlab MCP tools: measure_tabs on https://agent.500kv.co with the signed-in profile K:\\tmp\\uxlab-profile, every tab, desktop 1920 x 1080 and phone 390 x 844.",
  "Report every wall fail (contrast, cut text, font floor, fits 390 px) per tab with its numbers and marked pictures, and rank them.",
  "For the top fails propose a fix as css, measured in pair mode (before and after on the same load), with new fails listed.",
  "Post one result card with inbox_result. Build nothing and change no product file: every fix waits for the owner's OK.",
].join("\n");

export function UxCheck() {
  const { t, setRaw, bridges } = useRunTarget("", true);
  const folders = t.bridge?.folders ?? [];
  const [folder, setFolder] = useState("");
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);
  const path = folders.some((f) => f.path === folder) ? folder : folders[0]?.path ?? "";

  async function start() {
    if (t.why) return setMsg(t.why);
    if (!path) return setMsg(`No work folder on ${t.box}.`);
    setBusy(true);
    try {
      await startRun(t.box, path, UX_PROMPT, { model: t.model, effort: t.effort }, true);
      setMsg("UX check started: it shows on the Runs tab, and its review card comes to the inbox.");
    } catch (e) {
      setMsg(String((e as { code?: string }).code ?? e));
    }
    setBusy(false);
  }

  return (
    <div className="ux-check">
      <RunTargetPicker t={t} bridges={bridges} set={(r) => (setRaw(r), setMsg(""))} claudeOnly="the UX check is a Claude session" />
      <select value={path} onChange={(e) => setFolder(e.target.value)} aria-label="work folder">
        {!folders.length && <option value="">no work folder on {t.box || "this bridge"}</option>}
        {folders.map((f) => <option key={f.path} value={f.path}>{folderShort(f)}</option>)}
      </select>
      {path && <p className="muted small pick-full">{path}</p>}
      <p className="small muted">Measures all 10 tabs, desktop and phone, against the 4 readability walls. Posts one review card; builds no fix. Pick the bridge that holds the signed-in profile (K:\tmp\uxlab-profile).</p>
      <button className="primary" disabled={busy || !!t.why} title={t.why} onClick={start}>Run UX check</button>
      {msg && <p className="small">{msg}</p>}
    </div>
  );
}
