import { useEffect, useRef, useState } from "react";

// The end row of a paged list loads the next rows by itself when it comes on screen; it stays a real button for keys
// and presses. The owner (2026-12-24): "For all the list view with the event load more record, do as infinite scroll
// effect which hold the view and only load more below, never bring the view back to begin of the list", and for the
// lists outside the item popup: "A. Yes, all of them". The rows are added above the end row, under the rows on screen,
// so the view stays where it is.
// load: reads or shows the next rows. on: older rows are left. step: a value that changes when a page came (never on
// an error). first: does a row already on screen at its first draw load at once (the item popup: yes; a list in a
// page: no, there it loads when a scroll brings it on screen, so a short list in a card does not open whole).
// After a page, a row still on screen in a list longer than its box loads the next one, at most CHAIN pages in a row
// (a filter can hide every new row; the count starts again when the row leaves the screen).
export const CHAIN = 5;
const scrollBox = (el: HTMLElement): Element => {
  for (let p = el.parentElement; p; p = p.parentElement) {
    const o = getComputedStyle(p).overflowY;
    if ((o === "auto" || o === "scroll") && p.scrollHeight > p.clientHeight + 1) return p;
  }
  return document.scrollingElement ?? document.documentElement;
};
export function useEndLoad<T extends HTMLElement>(load: () => void, on: boolean, step: unknown, first?: (el: T) => boolean) {
  // the end row itself, kept as state: a row drawn later (inside a fold that opens) is watched from that draw on
  const [el, at] = useState<T | null>(null);
  const now = useRef(load);
  now.current = load; // the observer calls the load of the last draw
  const chain = useRef(0);
  const was = useRef(step);
  useEffect(() => {
    if (!el || !on || typeof IntersectionObserver === "undefined") return;
    let init = true;
    const seen = new IntersectionObserver(([e]) => {
      const atFirst = init;
      init = false;
      if (!e.isIntersecting) { chain.current = 0; return; }
      if (atFirst && !first?.(el)) return;
      if (el.checkVisibility?.() ?? true) { chain.current = 0; now.current(); }
    });
    seen.observe(el);
    return () => seen.disconnect();
  }, [el, on]);
  useEffect(() => {
    if (was.current === step) return;
    was.current = step;
    if (!el || !on || chain.current >= CHAIN || !(el.checkVisibility?.() ?? true)) return;
    const box = scrollBox(el);
    const page = box === (document.scrollingElement ?? document.documentElement);
    const r = el.getBoundingClientRect(), b = page ? { top: 0, bottom: window.innerHeight } : box.getBoundingClientRect();
    if (box.scrollHeight > box.clientHeight + 1 && r.top < Math.min(b.bottom, window.innerHeight) && r.bottom > Math.max(b.top, 0)) {
      chain.current += 1;
      now.current();
    }
  }, [step]);
  return at;
}
