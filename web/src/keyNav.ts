import type { FocusEvent } from "react";
import { hit, isTextBox } from "./keyMap";

// s11 (the owner, 2026-12-14): "the left panel can access via keyboard only: use Ctrl + Space to open the popup search
// tab and search action, then when choose tab then the search popup is closed and the popup to choose item inside tabs
// is opened to choose which item will comes in, then use Ctrl + Backspace to open the choose item popup again to
// transverse between items". Picks: "Outside text boxes" (Ctrl + Backspace keeps its word delete inside a text box),
// "Phone as now" (900 px and narrower keep the panel), "Ctrl + Space only" (Ctrl + K is gone).
type Key = { key: string; code?: string; ctrlKey: boolean; metaKey: boolean; altKey: boolean; shiftKey?: boolean; target?: EventTarget | null };

// Ctrl + Space (Cmd + Space is the Mac's own search, so only Ctrl): the search popup of tabs and actions. Every key below
// is read from the shortcut map (keyMap.ts), so a key changed in Settings works here; the comments name the default.
export const isSearchKey = (e: Key) => !!hit(e, "search");


// a place where Ctrl + Backspace deletes a word: a text box, a text area, a select or editable text (keyMap.ts)
export { isTextBox };

// Ctrl + Backspace outside a text box: the item popup of the tab shown, again
export const isItemKey = (e: Key) => !!hit(e, "items");

// the rows of a tab's list that a pick can open ("Show more" and empty-list lines are muted, never picked)
export const ROW = ".row:not(.muted)";

// rows whose words hold every word typed, in any order
export function matches(text: string, q: string): boolean {
  const words = q.toLowerCase().split(/\s+/).filter(Boolean);
  const t = text.toLowerCase();
  return words.every((w) => t.includes(w));
}

// The owner (2026-12-15): "search will only search and sort the list, I can move like old time"; pick "Rank + keep
// all": what is typed ranks the rows, nothing is hidden. score: 0 the text starts with what is typed, 1 a word starts
// with it, 2 the words are inside, -1 no match (drawn dimmed under the matches).
export function rank(text: string, q: string): number {
  const t = text.trim().toLowerCase().replace(/\s+/g, " ");
  const w = q.trim().toLowerCase().replace(/\s+/g, " ");
  if (!w) return 0;
  if (!matches(t, w)) return -1;
  if (t.startsWith(w)) return 0;
  return (" " + t).includes(" " + w) ? 1 : 2;
}

// rows in ranked order: matches best first (ties keep their place), then the rest; hit tells which matched
export function ranked<T>(rows: T[], q: string, text: (r: T) => string): { row: T; hit: boolean }[] {
  const s = rows.map((row, i) => ({ row, i, r: rank(text(row), q) }));
  const key = (x: { i: number; r: number }) => (x.r < 0 ? 3 : x.r) * 1e6 + x.i;
  return s.sort((a, b) => key(a) - key(b)).map((x) => ({ row: x.row, hit: x.r >= 0 }));
}

// The owner (2026-12-15): "I'll need the way to faster transverse in search box"; picks Ctrl + Up / Down (the page
// keys of the shortcut map) move the mark one screen of rows, Ctrl + Home / End to the first and last row. Returns the
// new mark, or null when the key is not one of these. per: rows that fit in one screen of the list (at least 1).
export function markJump(e: Key, at: number, n: number, per: number): number | null {
  if (!n) return null;
  if (e.ctrlKey && !e.altKey && e.key === "Home") return 0;
  if (e.ctrlKey && !e.altKey && e.key === "End") return n - 1;
  const by = pageKey(e);
  return by ? Math.max(0, Math.min(n - 1, at + by * Math.max(1, per))) : null;
}

// the next row index after an arrow; it stops at the first and the last row, never goes round (the owner, 2026-12-17:
// "keep all menu or selection popup stay at the top and the cursor won't move back to the end of the loop anymore")
export const nextAt = (at: number, n: number, by: 1 | -1) => (n ? Math.max(0, Math.min(n - 1, at + by)) : 0);

// The owner (2026-12-14): "I want the Ctrl + Up is to scroll up by 1 screen and Ctrl + Down is scroll down by one
// screen". -1 up, 1 down, 0 not this key. Pick "One-line boxes scroll" (2026-12-14): a one-line box (the popup search
// box too) scrolls; a text area or editable text keeps Ctrl + Up and Down for moving the cursor by a paragraph.
export const multiLine = (t: EventTarget | null | undefined) => isTextBox(t) && (t as HTMLElement).tagName !== "INPUT";
export const pageKey = (e: Key): -1 | 0 | 1 =>
  multiLine(e.target) ? 0 : hit(e, "pageUp") ? -1 : hit(e, "pageDown") ? 1 : 0;

// The owner (2026-12-17): "the Ctrl + Up and Ctrl + Down need a hold action to do page up and page down continously".
// A held key repeats about 30 times a second; each smooth scrollBy restarted from the half-moved spot, so a hold barely
// moved. The next stop counts from the last stop while the scroll still runs; a repeat waits until the running page is
// half done, so a hold pages on without a break and a let go stops within one screen. null: skip this repeat.
export function pageTop(o: { top: number; last: number | null; max: number; h: number; by: -1 | 1; repeat: boolean }): number | null {
  const moving = o.last !== null && Math.abs(o.last - o.top) > 1;
  if (o.repeat && moving && Math.abs(o.last! - o.top) > o.h / 2) return null;
  const from = moving ? o.last! : o.top;
  return Math.max(0, Math.min(o.max, from + o.by * o.h));
}

// what one screen scrolls: an open popup first (the menu scrolls its rows only, P21b), else the body when it scrolls itself (wide screens), else the page
export function screenBox(doc: Document): HTMLElement {
  const open = [...doc.querySelectorAll<HTMLElement>(".tab-menu-list.key-pop [role=listbox], aside.items-pop")].find((e) => e.checkVisibility?.());
  if (open) return open;
  const main = doc.querySelector<HTMLElement>("main.main");
  if (main && main.scrollHeight > main.clientHeight + 1 && getComputedStyle(main).overflowY !== "visible") return main;
  return (doc.scrollingElement as HTMLElement) ?? doc.documentElement;
}

// The owner (2026-12-14): "I want Alt when inside a text box means out focus of the textbox". A lone Alt: pressed and let
// go with no other key between (Alt + a key stays that key's shortcut; AltGr is Ctrl + Alt and never counts).
export function loneAlt() {
  let armed = false;
  return {
    down(e: Key) { armed = e.key === "Alt" && !e.ctrlKey && !e.metaKey && !e.shiftKey; },
    up(e: Key): boolean { const hit = armed && e.key === "Alt" && isTextBox(e.target); armed = false; return hit; },
  };
}

// the owner, 2026-12-14: "when out of focus of the popup ... correct behavior should be close the popup when out of
// focus": focus that leaves a popup for another place on the page closes it. A switch to another window keeps it
// open (the page itself lost focus; the browser puts focus back in the popup on return).
export function closeOnLeave(close: () => void) {
  return (e: FocusEvent<HTMLElement>) => {
    const box = e.currentTarget;
    setTimeout(() => { if (box.isConnected && document.hasFocus() && !box.contains(document.activeElement)) close(); }, 0);
  };
}

// The owner (2026-12-15): "when I open another popup example like this I'm typing (Start a session) and I open Ctrl +
// Space (Menu popup) then Menu popup is behind, which correct behavior is no Menu popup show up. So make sure that I can
// work with keyboard only (no point and click) but still can open or close any popup on the screen". One popup at a
// time: a key that opens a popup (Ctrl + Space, Ctrl + Backspace) does nothing while another popup is on screen.
// own: the popup of the key itself (its key on its own open popup is not "another"). jumps: popups the key may leave
// for its own (the owner, 2026-12-15: "allow 1 jump": Ctrl + Space from the item popup opens the menu; the item popup
// closes when the focus leaves it).
export const POPUP = "dialog[open], [role=dialog], [role=menu], .key-pop, .of-pop";
export function otherPopupOpen(doc: Document, own?: Element | null, jumps = ""): boolean {
  return [...doc.querySelectorAll<HTMLElement>(POPUP)].some((e) =>
    !(own && (own === e || own.contains(e))) && !(jumps && e.matches(jumps)) && (e.tagName === "DIALOG" || (e.checkVisibility?.() ?? e.offsetParent !== null)));
}

// a popup that opens takes the focus: its first control (or the popup itself), so Escape, Tab and closeOnLeave work
// from the keyboard without a press inside it first
export function focusInto(box: HTMLElement | null) {
  if (!box || box.contains(document.activeElement)) return;
  const first = box.querySelector<HTMLElement>("[autofocus], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), button:not([disabled]), a[href], [tabindex]:not([tabindex='-1'])");
  (first ?? box).focus({ preventScroll: true });
}

// The owner (2026-12-15): "do a focus shift when close the popup if multiple layers then focus on the next/behind popup
// not the body or unknowing focus section". topPopup: the popup on top now (a modal dialog first, it sits in the top
// layer; else the last open one in page order); a popup that holds another open popup is not the top.
const isOpen = (e: HTMLElement) => e.tagName === "DIALOG" ? (e as HTMLDialogElement).open : (e.checkVisibility?.() ?? e.offsetParent !== null);
export function topPopup(doc: Document): HTMLElement | null {
  const open = [...doc.querySelectorAll<HTMLElement>(POPUP)].filter(isOpen);
  const leaves = open.filter((e) => !open.some((o) => o !== e && e.contains(o)));
  const modal = leaves.filter((e) => e.tagName === "DIALOG" && e.matches(":modal"));
  return modal.at(-1) ?? leaves.at(-1) ?? null;
}

// watches the page: when the top popup closes (or leaves the page) and another popup is still open, the focus goes into
// the one behind, after the closing popup's own focus return (a native dialog gives focus back to its opener first).
// Returns the stop function.
export function focusBehind(doc: Document = document): () => void {
  let top = topPopup(doc);
  let frame = 0;
  const check = () => {
    frame = 0;
    const was = top;
    top = topPopup(doc);
    if (!was || was === top || (was.isConnected && isOpen(was))) return; // no popup closed
    if (top && !top.contains(doc.activeElement)) focusInto(top);
  };
  const seen = new MutationObserver(() => { if (!frame) frame = requestAnimationFrame(check); });
  seen.observe(doc.body, { subtree: true, childList: true, attributes: true, attributeFilter: ["open", "class", "style", "hidden", "role"] });
  return () => { seen.disconnect(); if (frame) cancelAnimationFrame(frame); };
}

// The owner (2026-12-14): "I also want to have the hotkey for Home and End to move the text cursor as some keyboard don't
// have it, maybe can take from vim to push the hotkey to its limit"; pick "Vim symbols with Alt": Alt + 6 (^) line start,
// Alt + 4 ($) line end, Alt + G (gg) top of the box, Alt + Shift + G (G) end of the box. Shift with 6 or 4 selects while
// moving, as Shift + Home and Shift + End. Inside a text box only; the digit is read from its key place (code), so
// Shift + 6 (^) and Shift + 4 ($) count on any layout. AltGr (Ctrl + Alt) never counts.
export type CursorTo = "lineStart" | "lineEnd" | "boxStart" | "boxEnd";
export function cursorKey(e: Key): { to: CursorTo; select: boolean } | null {
  if (!isTextBox(e.target) || (e.target as HTMLElement).tagName === "SELECT") return null;
  for (const to of ["lineStart", "lineEnd", "boxStart", "boxEnd"] as const) {
    const h = hit(e, to);
    if (h) return { to, select: h.select };
  }
  return null;
}

// where the cursor lands in a text: lines are split by line breaks (a long line wrapped on screen is one line)
export function cursorAt(text: string, at: number, to: CursorTo): number {
  if (to === "boxStart") return 0;
  if (to === "boxEnd") return text.length;
  if (to === "lineStart") return text.lastIndexOf("\n", at - 1) + 1;
  const end = text.indexOf("\n", at);
  return end < 0 ? text.length : end;
}

// moves the cursor in a text box or text area (select: the far end of the selection moves, the near end stays)
export function moveCursor(box: HTMLInputElement | HTMLTextAreaElement, to: CursorTo, select: boolean) {
  const back = box.selectionDirection === "backward";
  const from = select ? (back ? box.selectionEnd : box.selectionStart) ?? 0 : 0;
  const moving = (back ? box.selectionStart : box.selectionEnd) ?? 0;
  const at = cursorAt(box.value, moving, to);
  if (!select) box.setSelectionRange(at, at);
  else box.setSelectionRange(Math.min(from, at), Math.max(from, at), at < from ? "backward" : "forward");
}

// s8 (the owner, 2026-12-14): "I'll need hotkey Tab to transverse through sections with smoother and lesser steps
// action"; "when hold tab I want all section folded, then with this the normal tab will move inside the section"
// (dec:741). Picks (dec:742): after a number "Stay folded"; plain Tab on the last control of the open section goes
// "Back to its first control". The hook is TabHold.tsx; these are its pure parts.
export const FOLD_EVENT = "aad-fold"; // sent to a <section>: it folds (Section.tsx)
export const OPEN_EVENT = "aad-open"; // sent to a <section>: it opens
export const HOLD_MS = 300; // a Tab held this long is a hold; a quicker tap is a plain Tab

// Tab or Shift + Tab, with no Ctrl, Alt or Cmd (those stay the browser's and the system's)
export const isPlainTab = (e: Key) => e.key === "Tab" && !e.ctrlKey && !e.altKey && !e.metaKey;

// hold or tap. down: "tap" the first press (it moves as a plain Tab), "wait" a key repeat before the hold time,
// "hold" the press just became a hold, "held" a repeat after it. tick: the hold timer fired (true: it is a hold now).
// up: the key went up, "hold" when it was held. Times are ms, given by the caller, so tests need no clock.
type TabKey = Key & { repeat?: boolean };
export function tabHolder(ms = HOLD_MS) {
  let at: number | null = null, held = false;
  return {
    down(e: TabKey, t: number): "tap" | "wait" | "hold" | "held" | null {
      if (!isPlainTab(e)) return null;
      if (at === null || !e.repeat) { at = t; held = false; return "tap"; }
      if (held) return "held";
      if (t - at >= ms) { held = true; return "hold"; }
      return "wait";
    },
    tick(t: number): boolean {
      if (at === null || held || t - at < ms) return false;
      held = true;
      return true;
    },
    up(e: Key): "tap" | "hold" | null {
      if (e.key !== "Tab" || at === null) return null;
      const was = held;
      at = null; held = false;
      return was ? "hold" : "tap";
    },
    reset() { at = null; held = false; },
  };
}

// the number badges, one page of 9 at a time. Q8 (the owner, 2026-12-15, pick "A: popup, one key each": "do 1 to 9 as
// one page, transverse through page with left + right arrow"): page 0 holds sections 1 to 9 in page order, page 1 the
// next 9, each numbered 1 to 9 again
export const PAGE = 9;
export const pages = (n: number) => Math.max(1, Math.ceil(n / PAGE));
export const badges = <T>(secs: T[], page = 0): [T, number][] => secs.slice(page * PAGE, page * PAGE + PAGE).map((s, i) => [s, i + 1]);
// the row a sub-list opens on (the owner, 2026-12-15: "default page at the first not done step"): the first plan step
// whose state is not "done"; -1 when the list has no step left to do (it then opens on page 1)
export const firstNotDone = (states: (string | null)[]) => states.findIndex((s) => s !== null && s !== "done");
// B (the owner, 2026-12-15, "Do A and B"): the row of the step whose id was typed ("s58" finds s58, any case); -1 none
export const stepIndex = (ids: (string | null)[], typed: string) => ids.findIndex((id) => id !== null && id.toLowerCase() === typed.toLowerCase());
// a digit 0 to 9 on the top row or the number pad, no Ctrl, Alt or Cmd; else ""
export function digitKey(e: Key): string {
  if (e.ctrlKey || e.altKey || e.metaKey) return "";
  return /^(?:Digit|Numpad)([0-9])$/.exec(e.code ?? "")?.[1] ?? "";
}
// Right goes to the next page and Left to the one before; past the last page it goes round to the first, and back
export const pageStep = (page: number, n: number, by: 1 | -1) => { const p = pages(n); return p ? (page + by + p) % p : 0; };
// the arrow pressed while the popup shows: Right 1, Left -1, else 0 (no Ctrl, Alt or Cmd)
export const arrowPage = (e: Key): -1 | 0 | 1 =>
  e.ctrlKey || e.altKey || e.metaKey ? 0 : e.key === "ArrowRight" ? 1 : e.key === "ArrowLeft" ? -1 : 0;

// the number pressed while the badges show: 1 to 9 on the top row or the number pad, no Ctrl, Alt or Cmd; else 0
export function numberKey(e: Key): number {
  if (e.ctrlKey || e.altKey || e.metaKey) return 0;
  const m = /^(?:Digit|Numpad)([1-9])$/.exec(e.code ?? "");
  return m ? Number(m[1]) : 0;
}

// the next control inside the open section: Tab after the last goes back to the first, Shift + Tab before the first
// goes to the last; at -1 (the focus is not on one of them) Tab goes to the first and Shift + Tab to the last
export function loopAt(at: number, n: number, back: boolean): number {
  if (n <= 0) return -1;
  if (at < 0 || at >= n) return back ? n - 1 : 0;
  return back ? (at - 1 + n) % n : (at + 1) % n;
}
