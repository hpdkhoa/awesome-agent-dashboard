// Codes in the Ctrl + Space box (the owner's idea, 2026-12-21: "think about the Ctrl + Space can do something with code.
// example: /r <prompt> can direct start a new session with the input prompt. /p <prompt> start a new plan with input
// prompt."). A line that starts with "/" is a code; Enter runs it. The owner's picks: "B: /r @folder <prompt>, with the
// last folder used when @ is left out"; history "B: /h <text>"; history kept in "the dashboard database, shared by phone
// and PC"; Enter on a history row "puts the command in the box to edit, and a second Enter runs it, as fzf does"; in a
// code "Tab fills the marked row into the box and Enter runs" (outside a code Tab stays pick, 2026-12-16).
// History and auto complete follow the terminal tools the owner named ("I found fzf and zsh autocompletion"): the grey
// suggestion of zsh-autosuggestions (Right or End takes it), rows that follow what is typed (zsh-autocomplete), and the
// search words of fzf in /h. These are the pure parts; CodePane.tsx draws and runs them.
import { rank } from "./keyNav";

export type CodeId = "r" | "p" | "a" | "s" | "o" | "h" | "u" | "rp" | "?";
export type CodeDef = { code: CodeId; use: string; does: string; args: boolean; eg: string };
export const CODES: CodeDef[] = [
  { code: "r", use: "/r @folder #project <prompt>", does: "Start a session with this prompt", args: true, eg: "/r @dashboard fix the failing test" },
  { code: "p", use: "/p @folder <prompt>", does: "Start a plan with this prompt", args: true, eg: "/p @dashboard plan the new report page" },
  { code: "a", use: "/a @question <answer or option number>", does: "Answer a waiting inbox question", args: true, eg: "/a 2" },
  { code: "s", use: "/s @session <message>", does: "Send a message to a session", args: true, eg: "/s go on with the next step" },
  { code: "o", use: "/o <name>", does: "Open a project, a plan or a session", args: true, eg: "/o payments" },
  { code: "h", use: "/h <words>", does: "Search the command history", args: true, eg: "/h ^/r 'test" },
  { code: "u", use: "/u", does: "Check the Claude plan limits", args: false, eg: "/u" },
  { code: "rp", use: "/rp", does: "Report: runs, tokens, first reply and cost of today, 7 and 14 days", args: false, eg: "/rp" },
  { code: "?", use: "/?", does: "List every code", args: false, eg: "/?" },
];
// what /? adds under the codes: the things that are typed or pressed and are not codes
export const HELP_KEYS: [string, string][] = [
  ["!!", "Runs the last command again"],
  ["@word", "Narrows the targets of /r /p /a /s to the rows it names"],
  ["#project", "In /r, before the prompt: a project the new free session asks (named first in its map, its records go with the prompt)"],
  ["Up, Down", "Change the target (the marked row)"],
  ["Tab", "Fills the marked row into the box"],
  ["Enter", "Runs the code"],
  ["Right, End", "Takes the grey suggestion; Ctrl + Right takes one word"],
  ["/h words", "fzf words: plain = letters in order, 'word = the word itself, ^word = starts with, word$ = ends with, !word = without"],
];
const AT_CODES = new Set<CodeId>(["r", "p", "a", "s"]); // codes whose first word may be @target

// what is typed: not a code (null), the code list ("/", "/x" with no space yet), "!!" (the last command again), or a
// code with its @word and the rest. atOpen: the @word is still being typed (no space after it yet).
export type Parsed =
  | { mode: "list"; typed: string }
  | { mode: "bang" }
  | { mode: "code"; code: CodeId; at: string | null; atOpen: boolean; rest: string };

export const isCode = (q: string) => q.startsWith("/") || q.trim() === "!!";

export function parse(q: string): Parsed | null {
  if (!isCode(q)) return null;
  if (q.trim() === "!!") return { mode: "bang" };
  const m = /^\/(\S*)(\s+([\s\S]*))?$/.exec(q);
  if (!m) return { mode: "list", typed: "" };
  const def = CODES.find((c) => c.code === m[1]);
  if (!def) return { mode: "list", typed: m[1] };
  if (m[2] === undefined) return def.args ? { mode: "list", typed: m[1] } : { mode: "code", code: def.code, at: null, atOpen: false, rest: "" };
  const body = m[3] ?? "";
  if (AT_CODES.has(def.code)) {
    const a = /^@(\S*)(\s+)?([\s\S]*)$/.exec(body);
    if (a) return { mode: "code", code: def.code, at: a[1], atOpen: a[2] === undefined, rest: a[3] ?? "" };
  }
  return { mode: "code", code: def.code, at: null, atOpen: false, rest: body };
}

// ---- @word: which rows it names ----
const norm = (s: string) => s.toLowerCase().replace(/[_\-\s]+/g, " ").trim();
// the word a row is filled in as after @: its name with spaces as "_", so it stays one word
export const atKey = (name: string) => name.trim().replace(/\s+/g, "_");
// how well a word names a row by any of its texts: 0 the same, 1 starts with it, 2 a word starts with it, 3 inside,
// -1 not at all. An empty word names every row (0).
export function atScore(word: string, texts: string[]): number {
  const w = norm(word);
  if (!w) return 0;
  let best = -1;
  for (const t of texts) {
    const n = norm(t);
    const r = n === w ? 0 : rank(n, w) < 0 ? -1 : rank(n, w) + 1;
    if (r >= 0 && (best < 0 || r < best)) best = r;
  }
  return best;
}
// rows the word names first, best first (ties keep their place), then the rest; hit tells which were named
export function byAt<T>(rows: T[], word: string, texts: (r: T) => string[]): { row: T; hit: boolean }[] {
  const s = rows.map((row, i) => ({ row, i, r: atScore(word, texts(row)) }));
  const key = (x: { i: number; r: number }) => (x.r < 0 ? 9 : x.r) * 1e6 + x.i;
  return s.sort((a, b) => key(a) - key(b)).map((x) => ({ row: x.row, hit: x.r >= 0 }));
}

// ---- /r #project: the projects a free session asks ----
// The owner, 2026-12-22 (review a35f6191): "A. Chips in the Start box + #project in /r". The #words at the start of the
// prompt name projects by id or name ("@" stays the folder); a # later in the prompt is prompt text. ids: the projects
// named, in order, once each; unknown: the #words that name no project; rest: the prompt without them.
export function hashPicks(rest: string, projects: { id: string; name: string }[]): { ids: string[]; unknown: string[]; rest: string } {
  const ids: string[] = [], unknown: string[] = [];
  let left = rest;
  for (;;) {
    const m = /^\s*#(\S+)(\s+|$)/.exec(left);
    if (!m) break;
    const best = byAt(projects, m[1], (p) => [p.id, p.name, atKey(p.name)])[0];
    if (best?.hit) { if (!ids.includes(best.row.id)) ids.push(best.row.id); }
    else unknown.push(m[1]);
    left = left.slice(m[0].length);
  }
  return { ids, unknown, rest: ids.length || unknown.length ? left : rest };
}

// ---- /a: an option by its number ----
// "2" picks option 2; "1, 3" picks two when the question takes more than one. Returns the labels, null when the text is
// not numbers (it is a typed answer then), or an error when a number names no option.
export function optionPick(rest: string, options: { label: string }[], multi = false): { labels: string[] } | { error: string } | null {
  const t = rest.trim();
  if (!/^\d+(\s*,\s*\d+)*$/.test(t) || !options.length) return null;
  const ns = t.split(",").map((x) => Number(x.trim()));
  if (ns.length > 1 && !multi) return { error: "this question takes one option" };
  const bad = ns.find((n) => n < 1 || n > options.length);
  if (bad !== undefined) return { error: `no option ${bad}: the question has ${options.length}` };
  return { labels: [...new Set(ns)].map((n) => options[n - 1].label) };
}

// ---- history ----
export type Past = { id: string; text: string; target: string; at: string };
export const PAST_MAX = 200; // the newest commands the box reads
// one record per command text (a command run again moves to the top, as HIST_IGNORE_ALL_DUPS): FNV-1a, unsigned
export function pastId(text: string): string {
  let h = 0x811c9dc5;
  for (let i = 0; i < text.length; i++) { h ^= text.charCodeAt(i); h = Math.imul(h, 0x01000193) >>> 0; }
  return "c" + (h >>> 0).toString(16).padStart(8, "0") + text.length.toString(36);
}
export const newestPast = (past: Past[]) => [...past].sort((a, b) => (a.at < b.at ? 1 : a.at > b.at ? -1 : 0));

// the grey suggestion: what the newest command that starts with the typed text adds to it ("" none)
export function ghost(q: string, past: Past[]): string {
  if (!q || !isCode(q) || q.trim() === "!!") return "";
  const low = q.toLowerCase();
  const hit = newestPast(past).find((p) => p.text.length > q.length && p.text.toLowerCase().startsWith(low));
  return hit ? hit.text.slice(q.length) : "";
}
// the next word of a suggestion, with the spaces before it (Ctrl + Right takes one word)
export const ghostWord = (g: string) => /^\s*\S+/.exec(g)?.[0] ?? g;

// fzf search words: plain = its letters in order (fuzzy), 'word = the word itself, ^word = starts with, word$ = ends
// with, !word = without; every word must hold. Letter case never counts.
export function fzf(text: string, query: string): boolean {
  const t = text.toLowerCase();
  const inOrder = (w: string) => { let i = 0; for (const c of t) if (c === w[i]) i++; return i >= w.length; };
  const holds = (w: string): boolean =>
    w.startsWith("'") ? t.includes(w.slice(1))
    : w.startsWith("^") ? t.startsWith(w.slice(1))
    : w.endsWith("$") && w.length > 1 ? t.endsWith(w.slice(0, -1))
    : inOrder(w);
  return query.toLowerCase().split(/\s+/).filter(Boolean).every((w) =>
    w.startsWith("!") ? (w.length < 2 || (w[1] === "^" ? !t.startsWith(w.slice(2)) : w.endsWith("$") ? !t.endsWith(w.slice(1, -1)) : !t.includes(w.slice(1)))) : holds(w));
}

// the last folder a start used, in this browser ("the last folder used when @ is left out")
const FOLDER_KEY = "aad.code.folder";
export function lastFolder(): string { try { return localStorage.getItem(FOLDER_KEY) ?? ""; } catch { return ""; } }
export function keepFolder(path: string) { try { if (path) localStorage.setItem(FOLDER_KEY, path); } catch { /* blocked storage: the first folder is used */ } }
