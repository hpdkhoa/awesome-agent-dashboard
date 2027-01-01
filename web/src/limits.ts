// The Claude plan limits as the bridge answers them (POST /usage {what: "claude"}, bridge/agent_bridge/usage.py), and
// their rows for the code /u in the Ctrl + Space box. The owner, 2026-12-21: "for the / commands I need another /
// command to check the usage"; the picks: "Plan limits", "Agent dashboard", "A. Rows in the box". Pure: UsageCheck.tsx
// (the Spend panel) and CodePane.tsx draw from here, so both say the same.
import type { FromBox } from "./eachBox";

export type Window = { key: string; label: string; percent: number; resetsAt?: string | null; locked?: string | null };
export type ClaudeUsage = { windows: Window[]; plan?: string; tier?: string; extraUsage: boolean; checkedAt: string;
  source?: "live" | "cache" | "runs" | "last good"; note?: string; from?: string };
// where the answer came from (bridge usage.py shared_usage; the owner, 2027-01-01: "A. Shared read + stream fallback")
export const sourceWords = (u: ClaudeUsage) =>
  u.source === "runs" ? `from run ${String(u.from ?? "").slice(0, 8)}'s own stream (the usage address: ${u.note ?? "not read"})`
  : u.source === "last good" ? `last good read (the usage address: ${u.note ?? "not read"})`
  : u.source === "cache" ? "read in the last 2 min" : "read now";
export type Tone = "ok" | "warm" | "hot";

export const tone = (pct: number): Tone => (pct >= 80 ? "hot" : pct >= 50 ? "warm" : "ok");
// the time to the reset, in words ("" when the account gives no reset)
export const left = (iso?: string | null, now = Date.now()) => {
  if (!iso) return "";
  const ms = new Date(iso).getTime() - now;
  if (ms <= 0) return "reset passed";
  const h = Math.floor(ms / 3600000), m = Math.floor((ms % 3600000) / 60000);
  return h >= 24 ? `${Math.floor(h / 24)} d ${h % 24} h left` : `${h} h ${m} min left`;
};

export type LimitRow = { id: string; label: string; tag?: string; value?: string; pct?: number; tone?: Tone; sub?: string };
// One row per limit window of every plugged box, under the box's name; a box that did not answer keeps its row and says
// why (never left out in silence).
export function limitRows(answers: FromBox<ClaudeUsage>[], when: (iso: string) => string, now = Date.now()): LimitRow[] {
  return answers.flatMap(({ box, got, error }): LimitRow[] => {
    if (!got) return [{ id: `u-${box}-off`, label: "no answer", tag: box, sub: error ?? "its bridge does not answer" }];
    if (!got.windows.length) return [{ id: `u-${box}-none`, label: "no limit window", tag: box, sub: "The account reports no limit window." }];
    return got.windows.map((w) => {
      const p = Math.max(0, Math.min(100, w.percent));
      return {
        id: `u-${box}-${w.key}`, label: w.label, tag: box, value: `${p.toFixed(0)}% used`, pct: p, tone: tone(p),
        sub: [left(w.resetsAt, now), w.resetsAt ? `resets ${when(w.resetsAt)}` : "", w.locked ? `locked: ${w.locked}` : ""].filter(Boolean).join(" · "),
      };
    });
  });
}
// The facts under the rows, one line per box that answered, then what the bar colours mean (the charts rule: a legend).
export function limitFacts(answers: FromBox<ClaudeUsage>[], when: (iso: string) => string): string {
  const lines = answers.filter((a) => a.got).map(({ box, got }) =>
    `- ${box}: plan ${got!.plan ?? "unknown"} · extra usage ${got!.extraUsage ? "on" : "off"} · checked ${when(got!.checkedAt)} · ${sourceWords(got!)} · read from the Claude account signed in there, nothing stored`);
  if (!lines.length) return "";
  return [...lines, "- Bar: green under 50% used · amber 50 to 80% · red 80% and over · at 100% runs pause until the reset"].join("\n");
}
