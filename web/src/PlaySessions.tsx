import { useEffect, useState } from "react";
import { Section } from "./Section";
import { shortModel, useBridges } from "./runTarget";
import { DEFAULT_MODEL, openPlaySession, stopPlaySession, usePlayCalls, usePlayGuard, usePlaySessions, type PlayCall, type PlaySession } from "./data";

// s123 (plan b903c5db; the owner, 2026-12-03: "gọi qua dashboard/hayaku và tôi cần thấy cách control lần gọi cũng như
// session các thứ"; picks "B: Anh mở một phiên chơi có trần", "Phiên theo user, Claude chỉ cho anh"; note "phiên của tôi
// có thể dùng local nữa"). The owner opens a play session with a calls cap and a minutes cap, stops it, and sees every
// call in it (task, model, seconds, result); a game's Claude calls run only inside it (bridge playcalls.py).

const STATE: Record<string, string> = { open: "running", stopped: "cancelled", ended: "done" };

function useNow(on: boolean) {
  const [t, setT] = useState(Date.now());
  useEffect(() => {
    if (!on) return;
    const h = setInterval(() => setT(Date.now()), 5000);
    return () => clearInterval(h);
  }, [on]);
  return t;
}

function CallRows({ s }: { s: PlaySession }) {
  const calls = usePlayCalls(s.id) ?? [];
  const cloud = calls.filter((c) => c.route === "claude");
  const local = calls.filter((c) => c.route === "local");
  const secs = (xs: PlayCall[]) => xs.reduce((a, c) => a + (c.seconds ?? 0), 0);
  return (
    <Section id={"play.calls." + s.id} title="Calls" extra={`${calls.length}: ${cloud.length} Claude, ${local.length} local`} open>
      <p className="small muted" data-play-stats>
        Claude {cloud.length} calls, {secs(cloud).toFixed(1)} s, {(s.usd ?? 0).toFixed(4)} USD · local {local.length} calls,
        {" "}{secs(local).toFixed(1)} s · results: {["ok", "error", "timeout", "stopped", "running"].map((r) => `${r} ${calls.filter((c) => c.result === r).length}`).join(", ")}
      </p>
      {calls.length === 0 ? <p className="muted small">No call yet.</p> : (
        <div className="table-wrap">
          <table className="small" data-play-calls>
            <thead><tr><th>Time</th><th>Task</th><th>Route</th><th>Model</th><th>Seconds</th><th>Result</th><th>USD</th></tr></thead>
            <tbody>
              {calls.map((c) => (
                <tr key={c.id} data-route={c.route}>
                  <td>{new Date(c.at).toLocaleTimeString()}</td>
                  <td>{c.task}</td>
                  <td><span className={"chip " + (c.route === "claude" ? "second" : "")}>{c.route}</span></td>
                  <td><code>{c.model}</code></td>
                  <td>{c.seconds == null ? "…" : c.seconds.toFixed(2)}</td>
                  <td title={c.note || ""}>{c.result}</td>
                  <td>{c.usd == null ? "" : c.usd.toFixed(4)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Section>
  );
}

function OpenForm() {
  const [player, setPlayer] = useState("Khoa");
  const [calls, setCalls] = useState(20);
  const [minutes, setMinutes] = useState(30);
  // the Claude models the bridges publish (the owner, 2026-12-09: "A: each bridge publishes its list"); no copy here
  const bridges = useBridges();
  const models = [...new Set(bridges.flatMap((b) => (b.providers?.claude?.ok ? b.providers.claude.models ?? [] : []).map((m) => m.name)))];
  const [picked, setModel] = useState("");
  const model = models.includes(picked) ? picked : models.includes(DEFAULT_MODEL) ? DEFAULT_MODEL : models[0] ?? "";
  const [busy, setBusy] = useState(false);
  return (
    <form className="row wrap" data-play-open onSubmit={(e) => {
      e.preventDefault();
      setBusy(true);
      openPlaySession(player.trim(), Math.max(1, calls), Math.max(1, minutes), model).finally(() => setBusy(false));
    }}>
      <label>Player <input value={player} onChange={(e) => setPlayer(e.target.value)} required maxLength={40} size={10} /></label>
      <label>Claude calls cap <input type="number" min={1} max={1000} value={calls} onChange={(e) => setCalls(Number(e.target.value))} style={{ width: "5em" }} /></label>
      <label>Minutes cap <input type="number" min={1} max={720} value={minutes} onChange={(e) => setMinutes(Number(e.target.value))} style={{ width: "5em" }} /></label>
      <label>Model <select value={model} onChange={(e) => setModel(e.target.value)}>{!models.length && <option value="">no bridge lists Claude</option>}{models.map((m) => <option key={m} value={m}>{shortModel(m)}</option>)}</select>{model && <span className="muted small pick-full"> {model}</span>}</label>
      <button type="submit" disabled={busy || !player.trim() || !model}>Open session</button>
    </form>
  );
}

export function PlaySessions() {
  const sessions = usePlaySessions() ?? [];
  const guard = usePlayGuard();
  const open = sessions.filter((s) => s.state === "open");
  const now = useNow(open.length > 0);
  return (
    <Section id="runs.play" title="Play sessions (game Claude calls)" extra={open.length ? `${open.length} open, ${sessions.length} shown` : sessions.length}>
      <p className="small muted">A game's Claude call runs only inside an open session of its player, under both caps. Every other player runs local (rule T4).
        {" "}Refused calls from players with no open session: <b data-play-refused>{guard?.refused ?? 0}</b>{guard?.lastPlayer ? ` (last: ${guard.lastPlayer}, ${guard.lastTask}, ${guard.lastAt ? new Date(guard.lastAt).toLocaleTimeString() : ""})` : ""}</p>
      <OpenForm />
      {sessions.map((s) => {
        const left = s.endsAt ? Math.max(0, (Date.parse(s.endsAt) - now) / 60000) : s.capMinutes;
        return (
          <Section key={s.id} id={"play." + s.id} open={s.state === "open"}
            title={
              <span className="run-head">
                <span className={"status " + (STATE[s.state] ?? s.state)}>{s.state}</span>
                <span>{s.player}</span>
                <span className="chip">{s.used ?? 0}/{s.capCalls} Claude calls</span>
                <span className="chip">{s.state === "open" ? `${left.toFixed(1)} of ${s.capMinutes} min left` : `${s.capMinutes} min cap`}</span>
              </span>
            }
            extra={<>{s.model} · {s.local ?? 0} local · {(s.usd ?? 0).toFixed(4)} USD</>}>
            <ul className="list small">
              <li>Opened {new Date(s.openedAt).toLocaleString()}{s.endsAt ? `, ends by ${new Date(s.endsAt).toLocaleTimeString()}` : ""}{s.endedAt ? `, ended ${new Date(s.endedAt).toLocaleString()}` : ""}{s.endReason ? ` (${s.endReason})` : ""}</li>
            </ul>
            {s.state === "open" && <button data-play-stop onClick={() => stopPlaySession(s.id)} title="Refuse every later call; a running call is killed">Stop</button>}
            <CallRows s={s} />
          </Section>
        );
      })}
    </Section>
  );
}
