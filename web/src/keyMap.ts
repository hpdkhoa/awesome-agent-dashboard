// The shortcut map (the owner, 2026-12-15: "I want the shortcut mapping section, create it"; picks "List + remap" and
// "Settings + ? popup"). Every key of the dashboard is listed here once; each handler asks this map whether a key press is
// its key, so a key changed in Settings works everywhere at once. Changes are kept in this browser only (aad.keys).
// Keys that are not one press of keys (hold Tab, a lone Alt) or that belong to a popup while it shows (arrows, 1 to 9,
// Escape) are listed as fixed and cannot be changed.

type Key = { key: string; code?: string; ctrlKey: boolean; metaKey: boolean; altKey: boolean; shiftKey?: boolean; target?: EventTarget | null };

export type KeyId =
  | "search" | "items" | "pageUp" | "pageDown" | "work" | "details" | "keys"
  | "send" | "lineStart" | "lineEnd" | "boxStart" | "boxEnd";
// where a key works: anywhere, only outside a text box, or only inside one
export type Where = "anywhere" | "outside" | "inside";
export type Chord = { ctrl: boolean; alt: boolean; shift: boolean; code: string };
export type KeyDef = {
  id: KeyId; does: string; where: Where; chord: string;
  shiftSelects?: boolean; // Shift added to the key selects while moving (cursor line keys)
  cmd?: boolean; // Cmd on a Mac counts as Ctrl (the send key)
};

export const KEYS: KeyDef[] = [
  { id: "search", does: "Search tabs and actions (popup)", where: "anywhere", chord: "Ctrl+Space" },
  { id: "items", does: "Pick an item of the tab shown (popup)", where: "outside", chord: "Ctrl+Backspace" },
  { id: "pageUp", does: "Scroll up one screen (a popup list: mark up one screen)", where: "anywhere", chord: "Ctrl+ArrowUp" },
  { id: "pageDown", does: "Scroll down one screen (a popup list: mark down one screen)", where: "anywhere", chord: "Ctrl+ArrowDown" },
  { id: "work", does: "Plan page: Work tab", where: "outside", chord: "Alt+Digit1" },
  { id: "details", does: "Plan page: Details tab", where: "outside", chord: "Alt+Digit2" },
  { id: "keys", does: "This shortcut map (popup)", where: "outside", chord: "Shift+Slash" },
  { id: "send", does: "Send the message", where: "inside", chord: "Ctrl+Enter", cmd: true },
  { id: "lineStart", does: "Cursor to line start (Shift selects)", where: "inside", chord: "Alt+Digit6", shiftSelects: true },
  { id: "lineEnd", does: "Cursor to line end (Shift selects)", where: "inside", chord: "Alt+Digit4", shiftSelects: true },
  { id: "boxStart", does: "Cursor to the top of the box", where: "inside", chord: "Alt+KeyG" },
  { id: "boxEnd", does: "Cursor to the end of the box", where: "inside", chord: "Alt+Shift+KeyG" },
];

export const FIXED: { keys: string; does: string }[] = [
  { keys: "Hold Tab", does: "Fold every section, number badges popup" },
  { keys: "1 to 9", does: "Open a section (badges popup)" },
  { keys: "Left / Right", does: "Turn the badges page" },
  { keys: "Tab / Shift + Tab", does: "Next / back inside the open section" },
  { keys: "Alt (alone)", does: "Leave the text box" },
  { keys: "Up / Down / Enter", does: "Move and pick in a popup list" },
  { keys: "Tab", does: "Pick the marked row in a popup (as Enter)" },
  { keys: "/ in the search popup", does: "A code: /r /p start, /a answer, /s send, /o open, /h history, /? list" },
  { keys: "Tab (in a code)", does: "Fill the marked row into the box; Enter runs the code" },
  { keys: "Right / End (in a code)", does: "Take the grey suggestion; Ctrl + Right takes one word" },
  { keys: "Shift + Tab", does: "Row before in a popup" },
  { keys: "Ctrl + Home / End", does: "First / last row in a popup list" },
  { keys: "Esc", does: "Close a popup, leave Present" },
];

const WHERE_NAME: Record<Where, string> = { anywhere: "Anywhere", outside: "Outside text boxes", inside: "In a text box" };
export const whereName = (w: Where) => WHERE_NAME[w];

// ---- chords: "Ctrl+Shift+Space" <-> { ctrl, alt, shift, code } ----

export function parse(s: string): Chord {
  const parts = s.split("+");
  const code = parts.pop() ?? "";
  return { ctrl: parts.includes("Ctrl"), alt: parts.includes("Alt"), shift: parts.includes("Shift"), code };
}
export const text = (c: Chord) => [c.ctrl && "Ctrl", c.alt && "Alt", c.shift && "Shift", c.code].filter(Boolean).join("+");

const NAMES: Record<string, string> = {
  Space: "Space", ArrowUp: "Up", ArrowDown: "Down", ArrowLeft: "Left", ArrowRight: "Right", Slash: "/", Backslash: "\\",
  Comma: ",", Period: ".", Semicolon: ";", Quote: "'", BracketLeft: "[", BracketRight: "]", Minus: "-", Equal: "=", Backquote: "`",
};
export function codeName(code: string): string {
  if (/^Key[A-Z]$/.test(code)) return code.slice(3);
  if (/^Digit\d$/.test(code)) return code.slice(5);
  if (/^Numpad\d$/.test(code)) return `Num ${code.slice(6)}`;
  return NAMES[code] ?? code;
}
// shown as "Ctrl + Shift + Space"; Shift + / shows as ?
export function show(c: Chord): string {
  if (c.shift && !c.ctrl && !c.alt && c.code === "Slash") return "?";
  return [c.ctrl && "Ctrl", c.alt && "Alt", c.shift && "Shift", codeName(c.code)].filter(Boolean).join(" + ");
}

// the key place of a press; a test or an old browser may give the key only
export function codeOf(e: { key: string; code?: string }): string {
  if (e.code) return e.code;
  const k = e.key;
  if (k === " ") return "Space";
  if (/^[a-z]$/i.test(k)) return `Key${k.toUpperCase()}`;
  if (/^\d$/.test(k)) return `Digit${k}`;
  if (k === "/" || k === "?") return "Slash";
  return k;
}

const MODS = new Set(["Control", "Alt", "Shift", "Meta", "AltGraph", "OS"]);
// the chord a press makes; null for a lone modifier, or with Cmd (Cmd + keys are the Mac's own)
export function chordOf(e: Key): Chord | null {
  if (MODS.has(e.key) || e.metaKey) return null;
  return { ctrl: e.ctrlKey, alt: e.altKey, shift: !!e.shiftKey, code: codeOf(e) };
}

// ---- the saved changes (this browser) ----

const STORE = "aad.keys";
export const KEYS_EVENT = "aad-keys"; // sent on window when a key changes
let saved: Partial<Record<KeyId, string>> | null = null;

function read(): Partial<Record<KeyId, string>> {
  if (saved) return saved;
  try { saved = JSON.parse(globalThis.localStorage?.getItem(STORE) ?? "{}") ?? {}; } catch { saved = {}; }
  return saved!;
}
function write(next: Partial<Record<KeyId, string>>) {
  saved = next;
  try { globalThis.localStorage?.setItem(STORE, JSON.stringify(next)); } catch { /* blocked storage: this page view only */ }
  globalThis.dispatchEvent?.(new Event(KEYS_EVENT));
}

export const def = (id: KeyId) => KEYS.find((k) => k.id === id)!;
export const chordFor = (id: KeyId): Chord => parse(read()[id] ?? def(id).chord);
export const keyName = (id: KeyId) => show(chordFor(id));
export const changed = (id: KeyId) => read()[id] !== undefined && read()[id] !== def(id).chord;

// ---- matching ----

// a place where typing goes: a text box, a text area, a select or editable text
export function isTextBox(t: EventTarget | null | undefined): boolean {
  const el = t as HTMLElement | null;
  if (!el || !el.tagName) return false;
  if (el.isContentEditable) return true;
  if (el.tagName === "TEXTAREA" || el.tagName === "SELECT") return true;
  if (el.tagName !== "INPUT") return false;
  const type = ((el as HTMLInputElement).type || "text").toLowerCase();
  return !["button", "checkbox", "radio", "range", "color", "file", "submit", "reset", "image"].includes(type);
}

// is this press the key of id? where is checked here (inside or outside a text box); "select" tells Shift was added
export function hit(e: Key, id: KeyId): false | { select: boolean } {
  const d = def(id), c = chordFor(id);
  if (d.where === "outside" && isTextBox(e.target)) return false;
  if (d.where === "inside" && !isTextBox(e.target)) return false;
  const ctrl = d.cmd ? e.ctrlKey || e.metaKey : e.ctrlKey;
  if (!d.cmd && e.metaKey) return false;
  if (ctrl !== c.ctrl || e.altKey !== c.alt || codeOf(e) !== c.code) return false;
  const shift = !!e.shiftKey;
  if (shift === c.shift) return { select: false };
  if (d.shiftSelects && shift && !c.shift) return { select: true };
  return false;
}

// ---- changing a key ----

const overlap = (a: Where, b: Where) => a === "anywhere" || b === "anywhere" || a === b;
const same = (a: Chord, b: Chord) => a.ctrl === b.ctrl && a.alt === b.alt && a.shift === b.shift && a.code === b.code;
// presses the page, a popup or the browser keeps for itself
const BROWSER = new Set(["KeyC", "KeyV", "KeyX", "KeyA", "KeyZ", "KeyY", "KeyW", "KeyT", "KeyN", "KeyR", "KeyL", "KeyF", "KeyP", "KeyS", "Tab"]);
const KEPT = new Set(["Tab", "Escape", "Enter", "ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight", "Backspace", "Delete", "Home", "End", "PageUp", "PageDown"]);

// why a chord cannot be the key of id, or "" when it can
export function refuse(id: KeyId, c: Chord): string {
  const d = def(id);
  if (!c.code || /^(Control|Alt|Shift|Meta|OS)/.test(c.code)) return "Press a key with the modifiers, not a modifier alone";
  if (/^F\d+$/.test(c.code) && !c.ctrl && !c.alt) return "";
  if (!c.ctrl && !c.alt) {
    if (d.where !== "outside") return `${show(c)} would type in a text box: add Ctrl or Alt`;
    if (KEPT.has(c.code) || /^(Digit|Numpad)\d$/.test(c.code)) return `${show(c)} is kept for moving and popups: add Ctrl or Alt`;
  }
  if (c.ctrl && !c.alt && BROWSER.has(c.code)) return `${show(c)} is the browser's own key`;
  if (c.ctrl && c.alt) return "Ctrl + Alt is AltGr on many keyboards: use Ctrl or Alt";
  for (const o of KEYS) {
    if (o.id === id || !overlap(o.where, d.where)) continue;
    const oc = chordFor(o.id);
    const taken = same(oc, c) || (o.shiftSelects && !oc.shift && same({ ...oc, shift: true }, c)) || (d.shiftSelects && !c.shift && same({ ...c, shift: true }, oc));
    if (taken) return `${show(c)} is already "${o.does}"`;
  }
  return "";
}

export function setKey(id: KeyId, c: Chord): string {
  const why = refuse(id, c);
  if (why) return why;
  const next = { ...read() };
  if (text(c) === def(id).chord) delete next[id];
  else next[id] = text(c);
  write(next);
  return "";
}
export function resetKey(id: KeyId) { const next = { ...read() }; delete next[id]; write(next); }
export function resetAll() { write({}); }
export const changedCount = () => KEYS.filter((k) => changed(k.id)).length;
