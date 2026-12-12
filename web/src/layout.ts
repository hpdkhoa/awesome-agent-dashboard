// The left and right panels: drag to resize, hide and show each (the owner's words, 2026-11-10: "I want the left and
// right panel can resize and hide each of panel"; the pick: "Drag handles and hide buttons"). Remembered in this browser.

// Widths are base px: px at a 16 px root. They are drawn in rem, so a panel grows with the text size (P1, the owner,
// 2026-12-12: "Side panels grow with text"): 320 base px is 20rem, 640 px at the 32 px root.
export type Layout = { left: number; right: number; leftHidden: boolean; rightHidden: boolean };

export const DEFAULT_LAYOUT: Layout = { left: 320, right: 300, leftHidden: false, rightHidden: false };
export const MIN_PANEL = 180;
const KEY = "aad.layout";

// A panel never gets narrower than MIN_PANEL or wider than 60% of the window, so the middle always keeps room.
// root: the page's root size in px now; the 60% is of the window as drawn, turned into base px.
export const clampWidth = (px: number, windowWidth: number, root = 16) =>
  Math.round(Math.max(MIN_PANEL, Math.min(px, Math.max(MIN_PANEL, (windowWidth * 0.6 * 16) / root))));

export function loadLayout(): Layout {
  try {
    const saved = JSON.parse(localStorage.getItem(KEY) ?? "{}");
    return { ...DEFAULT_LAYOUT, ...saved };
  } catch {
    return { ...DEFAULT_LAYOUT };
  }
}

export function saveLayout(l: Layout): void {
  try {
    localStorage.setItem(KEY, JSON.stringify(l));
  } catch {
    // private window or blocked storage: the layout still works for this page view
  }
}

// The grid columns for a layout: a hidden panel and its handle take no room.
export const gridColumns = (l: Layout) =>
  `${l.leftHidden ? "0 0" : `${w(l.left)} 6px`} 1fr ${l.rightHidden ? "0 0" : `6px ${w(l.right)}`}`;
// at most 35% of the window each, so on a window under 1920 px the middle keeps at least 30% (no effect at 1920 x 1080)
const w = (base: number) => `min(${base / 16}rem, 35vw)`;
