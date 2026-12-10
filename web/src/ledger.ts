// The idea ledger on the page (plan 744e27b6 s7; bridge ledger.py, s6). The owner's idea, 2026-12-07: "I see that the
// deterministic when agent get my idea and start ping pong back and forth with me is missing, suggest me a better
// improvement with this idea". The step: "A folded Ledger section on the plan: one row per slot with its state, the
// owner's words and the round that closed it; the count per round ("open 6 -> 2"); a Waive tick, owner only." Added
// after s6: "a Tick on an assumed slot, an Ask again on a closed slot, and one row per feature with its spec line and an
// Approve button, all owner only, each sending the bridge's ledger command; the section shows what still locks Build
// (ledger.view buildLocked)".
//
// The record is planLedgers/<plan id>, written by the bridge only. The page reads it and sends the owner's presses as
// commands (data.ts sendLedger; bridge runs.py _ledger): it never writes the record itself. Pure, so the counts and the
// lock lines are tested without a browser, against the bridge's own words (tests/ledger.test.ts).
export type Stamp = { at: string; words: string };
export type SlotState = "open" | "answered" | "assumed" | "waived";
export type LedgerSlot = {
  id: string; name: string; asks: string; state: SlotState;
  words?: string; round?: number; at?: string; record?: string; recordError?: string; // answered: the owner's words
  assumed?: string; ticked?: Stamp; // assumed: the session's text; ticked: the owner agreed
  waived?: Stamp;
  itemId?: string; askedRound?: number; // asked, the answer not here yet
  history?: Record<string, unknown>[];
};
export type LedgerRound = { n: number; batch: string; asked: string[]; openBefore: number; openAfter: number; at: string };
export type SpecRow = { feature: string; line: string; approved?: (Stamp & { line: string }) | null; at?: string };
export type Ledger = { planId: string; idea: string; slots: LedgerSlot[]; rounds: LedgerRound[]; spec: Record<string, SpecRow>; updatedAt?: string };
export type LedgerOp = "waive" | "tick" | "reopen" | "approve_spec";

// Closed: answered by the owner, waived by the owner, or assumed and ticked by the owner (ledger.py closed).
export const closed = (s: LedgerSlot) => s.state === "answered" || s.state === "waived" || (s.state === "assumed" && !!s.ticked);

// The same five numbers as the bridge (ledger.py counts).
export function counts(led: Ledger) {
  const n = (f: (s: LedgerSlot) => boolean) => led.slots.filter(f).length;
  return {
    open: n((s) => s.state === "open"),
    answered: n((s) => s.state === "answered"),
    assumed: n((s) => s.state === "assumed" && !s.ticked),
    ticked: n((s) => s.state === "assumed" && !!s.ticked),
    waived: n((s) => s.state === "waived"),
  };
}

// The step's words: the count per round ("open 6 -> 2").
export const roundLine = (r: LedgerRound) => `open ${r.openBefore} -> ${r.openAfter}`;

// What a slot's row says: its state, the words it holds and whose they are, and what closed it.
export function slotRow(s: LedgerSlot): { state: string; words: string; whose: "owner" | "session" | ""; closedBy: string } {
  if (s.state === "answered") return { state: "answered", words: s.words ?? "", whose: "owner", closedBy: `round ${s.round ?? "?"}` };
  if (s.state === "waived") return { state: "waived", words: s.waived?.words ?? "", whose: "owner", closedBy: "your Waive" };
  if (s.state === "assumed") {
    return s.ticked
      ? { state: "assumed, ticked", words: s.assumed ?? "", whose: "session", closedBy: "your Tick" }
      : { state: "assumed, waits for your tick", words: s.assumed ?? "", whose: "session", closedBy: "" };
  }
  return { state: s.askedRound ? `open, asked in round ${s.askedRound}` : "open", words: "", whose: "", closedBy: "" };
}

// The buttons a slot offers (the bridge refuses any other: ledger.py owner). An assumption that waits may also be
// asked again (the owner, 2026-12-07, review adc1607a: "add ask again"): the assumption goes into the slot's history.
export function slotOps(s: LedgerSlot): LedgerOp[] {
  if (s.state === "open") return ["waive"];
  if (s.state === "assumed" && !s.ticked) return ["tick", "waive", "reopen"];
  return ["reopen"];
}

const key = (feature: string) => feature.split(/\s+/).filter(Boolean).join(" ").toLowerCase(); // ledger.py _key
export type FeatureRow = { feature: string; line: string; approved: boolean; at: string };
// One row per feature of the plan's board, with its spec line and whether the owner approved that very line.
export function featureRows(led: Ledger, features: string[]): FeatureRow[] {
  return features.map((f) => f.trim()).filter(Boolean).map((feature) => {
    const r = led.spec?.[key(feature)];
    const ok = !!r?.line && r.approved?.line === r.line;
    return { feature, line: r?.line ?? "", approved: ok, at: ok ? r!.approved!.at : "" };
  });
}

// What still locks the Build move, one line each, in the bridge's own words (ledger.py build_blocks; the page shows
// what ledger.view gives as buildLocked). [] when both gates pass.
export function buildLocked(led: Ledger, features: string[]): string[] {
  const out: string[] = [];
  const left = led.slots.filter((s) => !closed(s));
  if (left.length) {
    out.push("gate 1, slots not closed or waived by the owner: "
      + left.map((s) => `${s.id} (${s.state === "assumed" ? "assumed, not ticked" : "open"})`).join(", "));
  }
  const rows = featureRows(led, features);
  const none = rows.filter((r) => !r.line).map((r) => r.feature);
  const wait = rows.filter((r) => r.line && !r.approved).map((r) => r.feature);
  if (none.length) out.push("gate 2, features with no spec line: " + none.join(", "));
  if (wait.length) out.push("gate 2, spec lines the owner has not approved: " + wait.join(", "));
  return out;
}

// The section's header: the numbers of the store, and whether Build is locked.
export function ledgerExtra(led: Ledger, features: string[]): string {
  const c = counts(led), done = led.slots.filter(closed).length, specs = featureRows(led, features);
  return [
    `${done} of ${led.slots.length} slots closed`,
    `open ${c.open}`,
    c.assumed ? `to tick ${c.assumed}` : "",
    specs.length ? `${specs.filter((r) => r.approved).length} of ${specs.length} spec lines approved` : "",
    buildLocked(led, features).length ? "Build locked" : "Build not locked",
  ].filter(Boolean).join(" · ");
}

export const OP_NAME: Record<LedgerOp, string> = { waive: "Waive", tick: "Tick", reopen: "Ask again", approve_spec: "Approve" };

// Resume ledger (the owner, 2026-12-10: "add one more button in the ledge to auto resume the process of idea ledger"):
// one press sends the plan's session the ledger's next moves, worked out from the record alone, so the owner does not
// type them. The session's moves only: ask the open slots that are not asked yet (one round, one question per slot)
// and write a spec line for each feature with none. The owner's moves (an answer to a slot asked and waiting, a Tick, an
// Approve) are listed as waiting for the owner and never sent to the session. todo is [] when the session has nothing to
// do; then the button is off and says what waits for the owner.
export type Resume = { todo: string[]; owner: string[]; text: string };
export function resumeLedger(led: Ledger, features: string[]): Resume {
  const toAsk = led.slots.filter((s) => s.state === "open" && !s.askedRound);
  const asked = led.slots.filter((s) => s.state === "open" && !!s.askedRound);
  const rows = featureRows(led, features);
  const noLine = rows.filter((r) => !r.line).map((r) => r.feature);
  const todo: string[] = [];
  if (toAsk.length) todo.push(`ask ${toAsk.length} open slot${toAsk.length > 1 ? "s" : ""}: ${toAsk.map((s) => s.name).join(", ")}`);
  if (noLine.length) todo.push(`write ${noLine.length} spec line${noLine.length > 1 ? "s" : ""}: ${noLine.join(", ")}`);
  const owner: string[] = [];
  if (asked.length) owner.push(`your answer on ${asked.map((s) => `${s.name} (round ${s.askedRound})`).join(", ")}`);
  const tick = led.slots.filter((s) => s.state === "assumed" && !s.ticked).map((s) => s.name);
  if (tick.length) owner.push(`your Tick on ${tick.join(", ")}`);
  const approve = rows.filter((r) => r.line && !r.approved).map((r) => r.feature);
  if (approve.length) owner.push(`your Approve on ${approve.join(", ")}`);
  if (!todo.length) return { todo, owner, text: "" };
  const lines = [
    "Resume the idea ledger of this plan. Read it first with ledger(op=get); act on what it holds then, which may differ from this list.",
    ...(toAsk.length ? [
      "Ask these open slots in one round: one inbox_ask question per slot, with slot=<id>, each option with an example (a picture, a code diff with a benchmark, or a draft):",
      ...toAsk.map((s) => `- ${s.id}: ${s.asks}`),
    ] : []),
    ...(noLine.length ? [
      "Write the spec line of each feature with none, with ledger(op=spec, feature=<name>): what the feature must do, from the plan's steps and the owner's words:",
      ...noLine.map((f) => `- ${f}`),
    ] : []),
    "Never ask again a slot that is closed or asked and waiting, and never tick, waive or approve: those are the owner's moves.",
    ...(owner.length ? [`Waiting for the owner, not for you: ${owner.join("; ")}.`] : []),
    "End with what you did and what still locks Build.",
  ];
  return { todo, owner, text: lines.join("\n") };
}

// The status bar's refused phase move, as it stands now (the owner, 2026-12-10: "why this red line still on? the status
// need to reflect the real current one, not stale or deprecated"). A refused order stays in the store with the reason
// the bridge gave then; the bar shows it only while it still holds. "" when it no longer does:
// - the plan is in the asked phase now (a later order moved it);
// - a ledger lock: the reason is drawn again from the live ledger (buildLocked); none left, nothing shows; some left,
//   the lines of now replace the old ones. A ledger not read yet shows nothing rather than an old reason.
export const LEDGER_LOCK = "Build is locked by the idea ledger";
export function refusalNow(error: string, to: string | undefined, now: string, led: Ledger | null | undefined, features: string[]): string {
  if (!error || (to && to === now)) return "";
  if (!error.startsWith(LEDGER_LOCK)) return error;
  if (!led) return "";
  const live = buildLocked(led, features);
  return live.length ? `${LEDGER_LOCK}: ${live.join("; ")}. Only you close these, on the plan page.` : "";
}
