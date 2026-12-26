import { useEffect, useLayoutEffect, useRef, useState, type RefObject } from "react";

// The top bar keeps one row (the owner, 2026-12-26: "when the width not enough to show all element of topbar I'll want
// only the left menu, ... hamburger button to keep all the other, right panel open button, then all the middle can go
// to the ... hamburger button"). The bar is drawn whole first; when its items break to a second row, or run past its
// right edge, it turns tight: the caller draws only the menu button, the ⋯ button and the right panel button, and puts
// the middle into the ⋯ menu. It opens again when the bar is as wide as the whole bar asked for.
// sig: what the middle holds now; when it changes the whole bar is tried once more.
const OWN_ROW = ".code-note"; // a line that takes a row of its own by design

export function useOneRow<T extends HTMLElement>(sig: string): [RefObject<T>, boolean] {
  const ref = useRef<T>(null);
  const [tight, setTight] = useState(false);
  const live = useRef({ tight, need: 0, sig });
  live.current.tight = tight;
  const check = () => {
    const el = ref.current;
    if (!el) return;
    const w = el.clientWidth;
    if (!w) return; // not drawn (a hidden bar): nothing to judge
    const s = live.current;
    if (s.tight) {
      if (w >= s.need) setTight(false);
      return;
    }
    const kids = ([...el.children] as HTMLElement[]).filter((k) => !k.matches(OWN_ROW) && k.offsetParent !== null);
    if (kids.length < 2) return;
    const boxes = kids.map((k) => k.getBoundingClientRect());
    const row1 = boxes[0].bottom;
    const edge = el.getBoundingClientRect().right;
    const broken = boxes.some((b) => b.top >= row1 - 2) || boxes.some((b) => b.right > edge + 1);
    if (!broken) return;
    const cs = getComputedStyle(el);
    const gap = parseFloat(cs.columnGap) || 0;
    const asked = boxes.reduce((n, b) => n + b.width, 0) + gap * (kids.length - 1) + parseFloat(cs.paddingLeft) + parseFloat(cs.paddingRight);
    s.need = Math.max(Math.ceil(asked) + 1, w + 1); // it broke at w, so it needs more than w: no flip back at this width
    setTight(true);
  };
  // after every draw, before the paint: a broken bar is never seen
  useLayoutEffect(() => {
    const s = live.current;
    if (s.sig !== sig) { s.sig = sig; if (s.tight) { s.need = 0; } }
    check();
  });
  useEffect(() => {
    const el = ref.current;
    if (!el || typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver(() => check());
    ro.observe(el);
    return () => ro.disconnect();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  return [ref, tight];
}

// Where a menu under its button goes so it stays on the screen (the owner, 2026-12-26: "the hamburger button show need
// to go with responsive so it won't go out of the screen or block the view"): the shift to the right in px (negative:
// to the left) and the most height it may take down to the screen's bottom edge.
export function keepOnScreen(menu: { left: number; right: number; top: number }, screenW: number, screenH: number, pad = 8): { dx: number; maxH: number } {
  let dx = 0;
  if (menu.right > screenW - pad) dx = screenW - pad - menu.right;
  if (menu.left + dx < pad) dx = pad - menu.left; // wider than the screen: the left edge wins, the width cap does the rest
  return { dx: Math.round(dx), maxH: Math.max(96, Math.floor(screenH - menu.top - pad)) };
}
