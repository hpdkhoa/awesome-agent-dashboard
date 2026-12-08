// Text boxes on a phone (the owner, 2026-12-08: "on mobile the input textbox is not resize, I need to place it on the
// screen good enough to stay on 1 screen with room for me to drag the page around the text box, use iphone 13 pro as
// default specs"). A phone browser draws no resize corner, so the box sizes itself: as tall as its text, up to
// BOX_SHARE of the screen that is visible now (the keyboard and the browser bars taken off). Past that the text scrolls
// inside the box, and the rest of the screen stays free to drag the page. A finger on the box's bottom strip drags it
// taller or shorter by hand; a dragged box keeps its height. The desktop keeps its resize corner.
import { PHONE_QUERY } from "./phone";

// iPhone 13 Pro, the owner's default phone: 390 x 844 CSS px.
export const PHONE_DEFAULT = { width: 390, height: 844 };
// Own choice: the box takes at most 40% of the visible screen, so 60% stays for the page (the phone inbox also keeps
// its Back bar and bottom bar, 105 px, on screen).
export const BOX_SHARE = 0.4;

// The tallest a box may be, in px, on a screen that shows `visible` px of the page.
export const boxCap = (visible: number) => Math.floor((visible > 0 ? visible : PHONE_DEFAULT.height) * BOX_SHARE);

// The box's height: its whole text (`need`, never under its empty height `rows`) up to the cap; a cap under the empty
// height never cuts the empty box. scroll: the text is taller than the box.
export function boxHeight(need: number, rows: number, cap: number): { height: number; scroll: boolean } {
  const top = Math.max(cap, rows);
  const want = Math.max(need, rows);
  return { height: Math.min(want, top), scroll: want > top };
}

// The drag handle (the owner, 2026-12-08, on review 333a612b: "I want drag handle"): the bottom GRIP px of a phone text
// box, drawn as a short bar (ui.css). A finger that starts there and moves DRAG_START px or more resizes the box; a tap
// there still places the cursor. 44 px is the iOS touch target (Apple HIG).
export const GRIP = 44;
export const DRAG_START = 4;
// Own choice: a box dragged by hand stops at 75% of the visible screen, so a strip of the page always stays to drag.
export const HAND_SHARE = 0.75;
export const inGrip = (y: number, bottom: number) => y <= bottom && y >= bottom - GRIP;
// The height while the finger drags: where it started plus the finger's move, from the empty box up to the hand cap.
export function handHeight(start: number, dy: number, rows: number, visible: number): number {
  const top = Math.max(rows, Math.floor((visible > 0 ? visible : PHONE_DEFAULT.height) * HAND_SHARE));
  return Math.round(Math.min(top, Math.max(rows, start + dy)));
}

const visibleNow = (win: Window) => win.visualViewport?.height ?? win.innerHeight;

// Size one box to its text. Measured from the box itself, never guessed from the text's length.
export function fitBox(t: HTMLTextAreaElement, win: Window = window): void {
  if (t.dataset.fit === "hand") { // dragged by the owner: the height stays, only kept on the screen (keyboard opens)
    const top = Math.floor(visibleNow(win) * HAND_SHARE);
    if (t.offsetHeight > top) t.style.height = top + "px";
    return;
  }
  const edge = t.offsetHeight - t.clientHeight; // its borders
  t.style.height = "auto";
  const rows = t.offsetHeight;
  const { height, scroll } = boxHeight(t.scrollHeight + edge, rows, boxCap(visibleNow(win)));
  t.style.height = height + "px";
  t.style.overflowY = scroll ? "auto" : "hidden";
  t.dataset.fit = "1";
}

// Keep every text box of the page fitted while the page is at phone width. Returns the stop function.
export function watchPhoneBoxes(win: Window = window): () => void {
  const doc = win.document;
  const mq = win.matchMedia(PHONE_QUERY);
  const all = () => {
    for (const t of doc.querySelectorAll("textarea")) {
      if (mq.matches) fitBox(t, win);
      else if (t.dataset.fit) (t.style.height = "", t.style.overflowY = "", delete t.dataset.fit); // back on a wide screen
    }
  };
  let timer = 0;
  const soon = () => { if (!timer) timer = win.setTimeout(() => (timer = 0, all()), 150); };
  const one = (e: Event) => {
    const t = e.target as HTMLElement | null;
    if (mq.matches && t?.tagName === "TEXTAREA") fitBox(t as HTMLTextAreaElement, win);
  };
  // the drag handle: a finger on the bottom strip of a box
  let drag: { t: HTMLTextAreaElement; y: number; h: number; rows: number; on: boolean } | null = null;
  const down = (e: TouchEvent) => {
    const t = e.target as HTMLTextAreaElement | null;
    if (!mq.matches || t?.tagName !== "TEXTAREA" || e.touches.length !== 1) return;
    const y = e.touches[0].clientY;
    if (!inGrip(y, t.getBoundingClientRect().bottom)) return;
    drag = { t, y, h: t.offsetHeight, rows: 0, on: false };
  };
  const move = (e: TouchEvent) => {
    if (!drag) return;
    const dy = e.touches[0].clientY - drag.y;
    if (!drag.on) {
      if (Math.abs(dy) < DRAG_START) return;
      const { t } = drag; // the empty box's height, measured once as the drag starts
      const was = t.style.height;
      t.style.height = "auto";
      const lines = parseFloat(win.getComputedStyle(t).lineHeight) || 20;
      drag.rows = Math.min(t.offsetHeight, Math.ceil(t.offsetHeight - t.clientHeight + GRIP + lines));
      t.style.height = was;
      drag.on = true;
      doc.documentElement.style.overflowAnchor = "none"; // the page stays still under the finger while the box changes
    }
    e.preventDefault(); // the page does not scroll while the box is dragged
    drag.t.style.height = handHeight(drag.h, dy, drag.rows, visibleNow(win)) + "px";
    drag.t.style.overflowY = "auto";
    drag.t.dataset.fit = "hand";
  };
  const up = (e: TouchEvent) => {
    if (drag?.on && e.cancelable) e.preventDefault(); // a drag is not a tap: no cursor move, no keyboard
    if (drag?.on) doc.documentElement.style.overflowAnchor = "";
    drag = null;
  };
  doc.addEventListener("touchstart", down, { passive: true });
  doc.addEventListener("touchmove", move, { passive: false });
  doc.addEventListener("touchend", up, { passive: false });
  doc.addEventListener("touchcancel", up);
  // a box the page adds, or empties after a send, is fitted too
  const seen = new MutationObserver(soon);
  seen.observe(doc.body, { childList: true, subtree: true });
  doc.addEventListener("input", one, true);
  doc.addEventListener("focusin", one, true);
  win.visualViewport?.addEventListener("resize", soon); // the keyboard opens or closes
  win.addEventListener("resize", soon);
  mq.addEventListener("change", all);
  all();
  return () => {
    seen.disconnect();
    doc.removeEventListener("touchstart", down);
    doc.removeEventListener("touchmove", move);
    doc.removeEventListener("touchend", up);
    doc.removeEventListener("touchcancel", up);
    win.clearTimeout(timer);
    doc.removeEventListener("input", one, true);
    doc.removeEventListener("focusin", one, true);
    win.visualViewport?.removeEventListener("resize", soon);
    win.removeEventListener("resize", soon);
    mq.removeEventListener("change", all);
  };
}
