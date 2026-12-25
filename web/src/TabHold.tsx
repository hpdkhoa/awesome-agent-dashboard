import { useEffect, useRef, useState } from "react";
import { createPortal, flushSync } from "react-dom";
import { FOLD_EVENT, OPEN_EVENT, PAGE, arrowPage, badges, digitKey, firstNotDone, stepIndex, isPlainTab, loopAt, numberKey, pageStep, pages, tabHolder, HOLD_MS } from "./keyNav";

// s8 (the owner, 2026-12-14): "I'll need hotkey Tab to transverse through sections with smoother and lesser steps
// action"; "when hold tab I want all section folded, then with this the normal tab will move inside the section"
// (dec:741). Picks (dec:742): after a number "Stay folded"; plain Tab on the last control of the open section goes
// "Back to its first control".
// Hold Tab: every section of the body folds, the top bar is section 1 and the body's sections 2 to 9 in page order,
// each with a number badge. A number opens its section (the others stay folded) and puts the focus on its first
// control; then plain Tab and Shift + Tab go around inside it. Hold Tab again to leave. A quick tap stays a plain Tab.
// Q8 (the owner, 2026-12-15, "If more than 5 then I cannot see what out of the screen, I'm thinking of a popup to show
// the headers with number"; pick "A: popup, one key each", note "do 1 to 9 as one page, transverse through page with
// left + right arrow"): the hold also opens a popup listing the section heads with their keys, 9 to a page; Left and
// Right turn the page, the badges on the heads follow the page shown, and a click on a row picks it too.
// Sub-lists (the owner, 2026-12-15: "next improvement is the sub list will show after user select the parent, case
// study is the step section in plan, if 100 steps then 10 pages which is a lot to transverse. make the sub list into
// next popup first, then come to the step case study which I'll need to default page at the first not done step"):
// a key on a section with sections inside opens it and shows those in the next popup (the same keys and pages);
// Enter goes into the section itself, Backspace goes back to the popup before. A list of plan steps opens on the
// page of the first step not done, that row marked.
// Picks A and B (the owner, 2026-12-15, "Do A and B"): A, a step's key goes straight into the step (no popup of its
// own sections); B, in a popup that lists steps, "s" and the step's number ("s58") find the step: its page shows with
// the row marked, and Enter goes into it.

const CONTROL = 'a[href], button, input:not([type="hidden"]), select, textarea, summary, [contenteditable="true"], [tabindex]';

// what gets a number: a section, or a waiting card of the Inbox (WaitingCards.tsx)
const PLACE = "section.sec, .wait-card";
const headOf = (p: HTMLElement) => p.querySelector<HTMLElement>(":scope > .sec-wrap > .sec-head, :scope > .wait-head > button");
// a card has no fold event: its head is pressed, so it opens the way a click opens it
function openPlace(p: HTMLElement, on: boolean) {
  if (p.matches("section.sec")) p.dispatchEvent(new Event(on ? OPEN_EVENT : FOLD_EVENT));
  else if (p.matches(".wait-card") && (headOf(p)?.getAttribute("aria-expanded") === "true") !== on) flushSync(() => headOf(p)?.click());
}

// the controls a plain Tab reaches inside a place, in page order (the section's own head is left out: it would fold it)
function controls(place: HTMLElement): HTMLElement[] {
  const head = headOf(place);
  return [...place.querySelectorAll<HTMLElement>(CONTROL)].filter((c) =>
    c !== head && c.tabIndex >= 0 && !(c as HTMLButtonElement).disabled && !c.closest("[inert]") && (c.checkVisibility?.() ?? true));
}

// the numbered places: the top bar, then the body's sections that sit in no other section
function places(): HTMLElement[] {
  const top = document.querySelector<HTMLElement>("header.top");
  const main = document.querySelector<HTMLElement>("main.main");
  const secs = main ? [...main.querySelectorAll<HTMLElement>(PLACE)].filter((s) => !s.parentElement?.closest(PLACE) && (s.checkVisibility?.() ?? true)) : [];
  return top ? [top, ...secs] : secs;
}

// where a badge is drawn: a section's head, or the top bar itself
const badgeOn = (p: HTMLElement) => (p.matches(PLACE) ? headOf(p) : p);

// a popup (the search, the item list, a dialog) keeps Tab for itself
const inPopup = (el: Element | null) => !!el?.closest?.("[role=dialog], .key-pop");

type Row = { n: number; title: string; next?: boolean; match?: boolean };
type Mode = { kind: "off" } | { kind: "badges"; count: number; page: number; rows: Row[]; parent: string; back: boolean; steps: boolean; find: string | null; found: boolean } | { kind: "inside"; n: number };

// the name a place shows in the popup: a section's head text, or "Top bar"
// (its text pieces joined by spaces: a step head's chips ran into its name, "Tab splitnew v4")
function titleOf(p: HTMLElement): string {
  if (!p.matches(PLACE)) return "Top bar";
  const head = headOf(p)?.querySelector(".sec-title, .wait-title");
  // a plan step: its state and its "s3 · title", without the chips after it
  const step = head?.querySelector("[data-step]");
  if (step) return [step.querySelector(".step-state")?.textContent, step.querySelector("b")?.textContent].filter(Boolean).join(" · ");
  const parts: string[] = [];
  if (head) for (const w = document.createTreeWalker(head, NodeFilter.SHOW_TEXT); w.nextNode(); ) parts.push(w.currentNode.textContent ?? "");
  return parts.join(" ").replace(/\s+/g, " ").trim() || "Section";
}

// the sections right inside a place (in no section between), in page order, drawn on the page
const kids = (p: HTMLElement) =>
  [...p.querySelectorAll<HTMLElement>("section.sec")].filter((s) => s.parentElement?.closest("section.sec") === p && (s.checkVisibility?.() ?? true));
// a plan step's state ("done", "next", ...) read from its head, or null for a section that is no step
const stateOf = (p: HTMLElement) => p.querySelector(":scope > .sec-wrap > .sec-head [data-step] .step-state")?.textContent?.trim() ?? null;
// a plan step's id ("s58"), or null for a section that is no step
const stepOf = (p: HTMLElement) => p.querySelector(":scope > .sec-wrap > .sec-head [data-step]")?.getAttribute("data-step") ?? null;

type Level = { parent: HTMLElement | null; list: HTMLElement[]; page: number };

export function TabHold() {
  const [mode, setMode] = useState<Mode>({ kind: "off" });
  const shown = useRef<HTMLElement[]>([]); // the places of the page shown, in key order, while the popup shows
  const find = useRef<string | null>(null); // B: the step id typed so far ("s5"), while the popup finds a step
  const levels = useRef<Level[]>([]); // the popups so far: the body's sections, then each sub-list picked
  const pickRef = useRef<(n: number) => void>(() => {});
  const leaveRef = useRef<() => void>(() => {});
  const scope = useRef<HTMLElement | null>(null); // the open section a plain Tab goes around in
  const kind = useRef<Mode["kind"]>("off");
  const set = (m: Mode) => { kind.current = m.kind; setMode(m); };

  useEffect(() => {
    const hold = tabHolder(HOLD_MS);
    let timer = 0;
    const clearBadges = () => {
      for (const p of shown.current) badgeOn(p)?.removeAttribute("data-key");
      shown.current = [];
    };
    const leave = () => { clearBadges(); scope.current = null; set({ kind: "off" }); };
    const leaveAll = () => { levels.current = []; find.current = null; leave(); };
    const level = () => levels.current[levels.current.length - 1];

    // the badges and the popup rows of one page (9 places) of the popup on top
    const showPage = (at: number) => {
      const lv = level();
      if (!lv) return;
      clearBadges();
      lv.page = at;
      const numbered = badges(lv.list, at);
      for (const [p, n] of numbered) badgeOn(p)?.setAttribute("data-key", String(n));
      shown.current = numbered.map(([p]) => p);
      const mark = lv.parent ? firstNotDone(lv.list.map(stateOf)) : -1;
      const hit = find.current ? stepIndex(lv.list.map(stepOf), find.current) : -1;
      // the first section of the page shown comes on screen behind the popup, where its badge is
      if (lv.parent) badgeOn(numbered[0]?.[0] ?? lv.parent)?.scrollIntoView({ block: "start" });
      set({ kind: "badges", count: lv.list.length, page: at, parent: lv.parent ? titleOf(lv.parent) : "", back: levels.current.length > 1,
        steps: lv.list.some((p) => stepOf(p) !== null), find: find.current, found: hit >= 0,
        rows: numbered.map(([p, n], i) => ({ n, title: titleOf(p), next: at * PAGE + i === mark, match: at * PAGE + i === hit })) });
    };

    const foldAll = () => {
      clearBadges();
      scope.current = null;
      const list = places();
      for (const p of list) openPlace(p, false);
      // the focus leaves what folded away and waits on the body; the body goes back to its top, where the numbers are
      const main = document.querySelector<HTMLElement>("main.main");
      main?.focus({ preventScroll: true });
      main?.scrollTo({ top: 0 });
      window.scrollTo({ top: 0 });
      levels.current = [{ parent: null, list, page: 0 }];
      showPage(0);
    };

    // into a place: the loop of plain Tab goes around its controls
    const goInside = (p: HTMLElement, n: number) => {
      clearBadges();
      find.current = null;
      levels.current = [];
      scope.current = p;
      const first = controls(p)[0] ?? badgeOn(p);
      first?.focus();
      first?.scrollIntoView({ block: "nearest" });
      set({ kind: "inside", n });
    };

    const pick = (n: number) => {
      const p = shown.current[n - 1];
      if (!p?.isConnected) return;
      openPlace(p, true); // the others stay folded ("Stay folded")
      if (!p.matches("section.sec")) return goInside(p, n); // the top bar and a waiting card go straight in
      const sub = kids(p);
      if (!sub.length || stepOf(p) !== null) return goInside(p, n); // A: a step goes straight in
      // the next popup: the sections inside; plan steps open on the page of the first step not done
      const at = Math.max(0, firstNotDone(sub.map(stateOf)));
      levels.current.push({ parent: p, list: sub, page: Math.floor(at / PAGE) });
      showPage(Math.floor(at / PAGE));
    };

    const back = () => {
      const lv = levels.current.pop();
      lv?.parent?.dispatchEvent(new Event(FOLD_EVENT));
      const prev = level();
      if (!prev) return leave();
      prev.list = prev.list.filter((p) => p.isConnected);
      showPage(Math.min(prev.page, pages(prev.list.length) - 1));
    };

    const down = (e: KeyboardEvent) => {
      if (kind.current === "badges") {
        const stop = () => { e.preventDefault(); e.stopPropagation(); };
        const lv0 = level();
        // B: "s" starts finding a step by its id; digits add to it, Backspace takes one back, Enter goes in, Esc stops
        if (find.current !== null && lv0) {
          const d = digitKey(e);
          const typed = d ? find.current + d : e.key === "Backspace" ? find.current.slice(0, -1) : null;
          if (typed !== null) { stop(); find.current = typed || null; const i = stepIndex(lv0.list.map(stepOf), typed); showPage(i >= 0 ? Math.floor(i / PAGE) : lv0.page); return; }
          if (e.key === "Enter") { stop(); const p = lv0.list[stepIndex(lv0.list.map(stepOf), find.current)]; if (p) { p.dispatchEvent(new Event(OPEN_EVENT)); goInside(p, 0); } return; }
          if (e.key === "Escape") { stop(); find.current = null; showPage(lv0.page); return; }
        }
        if (find.current === null && lv0?.list.some((p) => stepOf(p) !== null) && e.code === "KeyS" && !e.ctrlKey && !e.altKey && !e.metaKey) {
          stop(); find.current = "s"; showPage(lv0.page); return;
        }
        const n = numberKey(e);
        if (n) { stop(); if (n <= shown.current.length) pick(n); return; }
        const by = arrowPage(e);
        const lv = level();
        if (by && lv) { stop(); showPage(pageStep(lv.page, lv.list.length, by)); return; }
        if (e.key === "Enter" && lv?.parent) { stop(); goInside(lv.parent, 0); return; }
        if (e.key === "Backspace" && !e.ctrlKey && levels.current.length > 1) { stop(); back(); return; }
        if (e.key === "Escape") { stop(); leaveAll(); return; }
        if (!isPlainTab(e) && !["Shift", "Control", "Alt", "Meta"].includes(e.key)) leaveAll(); // any other key: the numbers go, the key works
      }
            if (!isPlainTab(e) || inPopup(document.activeElement)) return;
      const r = hold.down(e, performance.now());
      if (r !== "tap") {
        e.preventDefault(); // a held Tab never moves the focus
        if (r === "hold") { clearTimeout(timer); foldAll(); }
        return;
      }
      clearTimeout(timer);
      timer = window.setTimeout(() => { if (hold.tick(performance.now())) foldAll(); }, HOLD_MS);
      const place = scope.current;
      if (!place) return; // outside a picked section a tap is the browser's own Tab
      if (!place.isConnected) { leave(); return; }
      e.preventDefault();
      const list = controls(place);
      const at = loopAt(list.indexOf(document.activeElement as HTMLElement), list.length, e.shiftKey);
      (list[at] ?? badgeOn(place))?.focus();
    };
    const up = (e: KeyboardEvent) => { if (hold.up(e)) clearTimeout(timer); };
    // a click or a popup that takes the focus out of the picked section ends the loop
    const focusIn = (e: FocusEvent) => {
      const place = scope.current;
      if (place && !place.contains(e.target as Node)) { scope.current = null; set({ kind: "off" }); }
    };
    const blur = () => { hold.reset(); clearTimeout(timer); };
    pickRef.current = pick;
    leaveRef.current = leaveAll;
    document.addEventListener("keydown", down, true);
    document.addEventListener("keyup", up, true);
    document.addEventListener("focusin", focusIn);
    window.addEventListener("blur", blur);
    return () => {
      clearTimeout(timer);
      document.removeEventListener("keydown", down, true);
      document.removeEventListener("keyup", up, true);
      document.removeEventListener("focusin", focusIn);
      window.removeEventListener("blur", blur);
      clearBadges();
    };
  }, []);

  // the hint sits in the top bar, in its flow as the mockup draws it (a floating hint was drawn over text on a phone)
  const bar = document.querySelector<HTMLElement>("header.top");
  if (mode.kind === "off" || !bar) return null;
  const many = mode.kind === "badges" ? pages(mode.count) : 1;
  const hint = createPortal(
    <span className="tab-hold-hint muted" role="status" aria-live="polite">
      {mode.kind === "badges"
        ? `${mode.parent ? `${mode.parent} opened` : "Sections folded"} · press 1 to ${mode.rows.length}${many > 1 ? " · ← → pages" : ""} · Esc hides the numbers`
        : `In section${mode.n ? ` ${mode.n}` : ""} · Tab next · Shift + Tab back · hold Tab to leave`}
    </span>,
    bar,
  );
  if (mode.kind !== "badges") return hint;
  // the popup: one page of section heads with their keys; the focus stays on the body, so the keys reach the handler
  return (
    <>
      {hint}
      {createPortal(
        <>
          <div className="key-pop-back tab-hold-back" onMouseDown={(e) => { e.preventDefault(); leaveRef.current(); }} />
          <div className="key-pop tab-hold-pop" aria-label={mode.parent || "Sections"}>
            <div className="tab-hold-pop-head muted">
              {mode.parent ? <><b className="tab-hold-parent">{mode.parent}</b> · </> : "Sections · "}{mode.count}{many > 1 ? ` · page ${mode.page + 1} of ${many} · ← → pages` : ""} · press the key to open one
              {mode.parent ? " · Enter opens this section" : ""}{mode.back ? " · Backspace back" : ""}{mode.steps ? " · s + number finds a step" : ""} · Esc closes
            </div>
            {mode.find !== null && (
              <div className="tab-hold-find" role="status">
                Find step: <b>{mode.find}</b>{mode.found ? " · Enter opens it" : mode.find.length > 1 ? " · no such step" : " · type its number"} · Backspace deletes · Esc stops
              </div>
            )}
            <ol className="tab-hold-list">
              {mode.rows.map((r) => (
                <li key={r.n} className={r.match ? "tab-hold-next tab-hold-match" : r.next && mode.find === null ? "tab-hold-next" : undefined}>
                  <button type="button" tabIndex={-1} className="tab-hold-row" onMouseDown={(e) => e.preventDefault()} onClick={() => pickRef.current(r.n)}>
                    <span className="tab-hold-key">{r.n}</span>
                    <span className="tab-hold-name">{r.title}</span>
                    {r.match ? <span className="tab-hold-mark">found · Enter</span> : r.next && mode.find === null && <span className="tab-hold-mark">first not done</span>}
                  </button>
                </li>
              ))}
            </ol>
          </div>
        </>,
        document.body,
      )}
    </>
  );
}
