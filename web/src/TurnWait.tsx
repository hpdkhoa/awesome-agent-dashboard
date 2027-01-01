// The turn a message waits for, and Send now (the owner, 2027-01-01, "Long turn wait": "A. Show it + Send now"): the
// line names the session's working run and how long it has run; Send now starts the message at once in a fresh session
// with a handoff, the write guard on the files that turn wrote, the plan left with the working session (bridge runs.py).
import { useState } from "react";
import type { WaitTurn } from "./data";

export function turnWords(t: WaitTurn | null | undefined, now = Date.now()): string {
  if (!t?.run) return "Waits for the session's turn (outside this bridge) to end.";
  const since = t.startedAt ? new Date(t.startedAt).getTime() : NaN;
  const min = Number.isFinite(since) ? Math.max(0, Math.round((now - since) / 60000)) : null;
  const h = min !== null && min >= 60 ? `${Math.floor(min / 60)} h ${min % 60} min` : min !== null ? `${min} min` : "";
  return `Waits for turn ${t.run.slice(0, 8)}${h ? `, running ${h}` : ""}${t.text ? `: "${t.text}"` : ""}.`;
}

export function SendNow({ sent, send, cls = "" }: { sent?: boolean; send: () => Promise<unknown>; cls?: string }) {
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  return (
    <>
      <button className={cls} data-act="sendnow" disabled={sent || busy}
        title="Runs now in a fresh session with a handoff; files that turn wrote stay locked"
        onClick={() => { setBusy(true); send().catch((e) => setError(String((e as Error).message ?? e))).finally(() => setBusy(false)); }}>
        {sent ? "Sending now" : "Send now"}
      </button>
      {error && <span className="bad small" role="alert">{error}</span>}
    </>
  );
}
