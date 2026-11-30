// The work pulse of the running runs (bridge pulse.py; the owner, 2026-12-01: "I want the status update correct and on time
// when I look at it, also I don't want the stale or idle, if it running then make a hash or something to see if the work is
// still on and nothing stuck"). Asked from the PC every 2 s while a running run is on the page, never stored.
import { useEffect, useState } from "react";
import { boxes, postTo } from "./bridge";

export type PulseRow = {
  run: string; state: "thinking" | "command" | "you" | "still" | "gone" | "ending" | "unread";
  hash?: string; quiet?: number; events?: number; procs?: number; error?: string;
  tool?: { name: string; what: string; since: string; open: number; atLeast?: boolean };
};
export type PulseAnswer = { now: string; readAt: string; age: number; still: number; rows: PulseRow[]; error: string };
export type Got = { row?: PulseRow; answer?: PulseAnswer; at: number; error?: string };

export const PULSE_MS = 2000;
export const OLD_READ = 10; // seconds: the bridge looks every 2 s, so an older look means it is not looking any more

export const span = (s: number) => (s < 90 ? `${Math.max(0, Math.round(s))} s` : `${Math.round(s / 60)} min`);

// What one run's row says now: the mark, the words, and whether it needs the owner's eye. `now`: this device's clock; only
// time since the answer came is taken from it, so a phone with another clock still shows the right age.
export function pulseSay(got: Got | undefined, now: number): { tone: "work" | "you" | "warn" | "ask"; text: string } {
  if (!got) return { tone: "ask", text: "asking the PC" };
  const since = (now - got.at) / 1000;
  const a = got.answer;
  if (!a) return { tone: "warn", text: `⚠ not seen: ${got.error ?? "the PC does not answer"}` };
  const look = a.age + since;
  if (got.error || a.error || look > OLD_READ)
    return { tone: "warn", text: `⚠ not seen for ${span(look)}: ${got.error || a.error || "the bridge stopped looking"}` };
  const r = got.row;
  if (!r) return { tone: "ask", text: "the PC sees no such run going yet" };
  const age = r.tool ? (Date.parse(a.now) - Date.parse(r.tool.since)) / 1000 + since : 0;
  const tool = r.tool
    ? ` · ${r.tool.name.replace(/^mcp__/, "").replace(/__/g, " ")}${r.tool.what ? ": " + r.tool.what : ""} · sent ${r.tool.atLeast ? "over " : ""}${span(age)} ago${r.tool.open > 1 ? ` · ${r.tool.open - 1} more waiting or running` : ""}`
    : "";
  const moved = `${r.hash} · moved ${span((r.quiet ?? 0) + since)} ago`;
  switch (r.state) {
    case "command": return { tone: "work", text: `● command running ${moved}${tool}` };
    case "thinking": return { tone: "work", text: `● working ${moved}` };
    case "ending": return { tone: "work", text: `● ending ${moved}` };
    case "you": return { tone: "you", text: "● waits for your answer" };
    case "still": return { tone: "warn", text: `⚠ no movement for ${span((r.quiet ?? 0) + since)} · ${r.hash}${tool}` };
    case "gone": return { tone: "warn", text: "⚠ its process is gone" };
    default: return { tone: "warn", text: `⚠ not read: ${r.error ?? "unknown"}` };
  }
}

// One poll for the whole page, whatever the number of running rows; it stops when none is shown or the tab is hidden.
const subs = new Set<() => void>();
let last = new Map<string, Got>();
let down: Got | undefined;
let timer: ReturnType<typeof setTimeout> | undefined;
let asking = false;

async function ask() {
  if (asking || document.hidden || !subs.size) return;
  asking = true;
  clearTimeout(timer);
  try {
    const all = await Promise.allSettled((await boxes()).map((b) => postTo<PulseAnswer>(b.url, "/text", { pulse: true }, AbortSignal.timeout(8000))));
    const ok = all.flatMap((x) => (x.status === "fulfilled" ? [x.value] : []));
    const bad = all.flatMap((x) => (x.status === "rejected" ? [String(x.reason?.message ?? x.reason)] : []));
    if (!ok.length) throw new Error(bad[0] ?? "no PC is plugged");
    const at = Date.now();
    const next = new Map<string, Got>();
    for (const a of ok) for (const row of a.rows) next.set(row.run, { row, answer: a, at });
    last = next;
    down = { answer: ok[0], at, ...(bad.length ? { error: bad[0] } : {}) };
  } catch (e) {
    const error = String((e as Error).message ?? e);
    for (const [k, g] of last) last.set(k, { ...g, error });
    down = { ...(down ?? { at: Date.now() }), error };
  } finally {
    asking = false;
    subs.forEach((f) => f());
    if (subs.size && !document.hidden) timer = setTimeout(ask, PULSE_MS);
  }
}

export function usePulse(run: string, on: boolean): { got: Got | undefined; now: number } {
  const [now, setNow] = useState(Date.now());
  useEffect(() => {
    if (!on) return;
    const f = () => setNow(Date.now());
    const seen = () => { if (!document.hidden) { f(); void ask(); } };
    subs.add(f);
    const i = setInterval(f, 1000);
    document.addEventListener("visibilitychange", seen);
    void ask();
    return () => {
      subs.delete(f);
      clearInterval(i);
      document.removeEventListener("visibilitychange", seen);
    };
  }, [run, on]);
  return { got: last.get(run) ?? down, now };
}
