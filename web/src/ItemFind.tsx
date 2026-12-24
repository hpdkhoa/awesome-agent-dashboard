import { keyName } from "./keyMap";
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { ROW, isPlainTab, markJump, nextAt, rank } from "./keyNav";

// s11 item popup head (the owner, 2026-12-14: "the popup to choose item inside tabs is opened to choose which item will
// comes in"): a search box over the rows of the tab's own list, drawn in the same popup. Typing hides the rows that do
// not hold the words; Up and Down move the mark; Enter opens the marked row and closes the popup; Escape closes it.
export function ItemFind({ tab, onClose }: { tab: string; onClose: () => void }) {
  const box = useRef<HTMLDivElement>(null);
  const find = useRef<HTMLInputElement>(null);
  const [q, setQ] = useState("");
  const [at, setAt] = useState(-1);
  // the row the mark is on: a redraw (Load 10 more, a live change, a new sort) keeps the mark on this row, never on
  // the index it had (the owner, 2026-12-17: "load more is triggered and the cursor move back to the end again")
  const marked = useRef<HTMLElement | null>(null);
  // the mark the view was last brought to. The view follows the mark only when the mark moves (a key, a search, the
  // open); a draw that only adds rows (Load 10 more, a live row) leaves the view where the owner scrolled it (the owner,
  // 2026-12-24: "hold the view and only load more below, never bring the view back to begin of the list")
  const brought = useRef<{ row: HTMLElement | null; q: string }>({ row: null, q: "" });
  const rows = () => [...(box.current?.parentElement?.querySelectorAll<HTMLElement>(ROW) ?? [])];
  // the owner, 2026-12-15: "search will only search and sort the list, I can move like old time" (pick "Rank + keep
  // all"): no row is hidden; in each list the rows that hold what is typed move up, best first (CSS order), the rest
  // stay under them dimmed. shown: every row in the order drawn, so Up and Down walk the whole list as before.
  const score = (r: HTMLElement) => { const k = rank(r.textContent ?? "", q); return k < 0 ? 3 : k; };
  const shown = () => {
    const all = rows().filter((r) => !r.hidden);
    const lists = [...new Set(all.map((r) => r.parentElement))];
    return all.map((r, i) => ({ r, i, l: lists.indexOf(r.parentElement), s: q.trim() ? score(r) : 0 }))
      .sort((a, b) => a.l - b.l || a.s - b.s || a.i - b.i).map((x) => x.r);
  };
  useEffect(() => {
    find.current?.focus();
    const on = shown().findIndex((r) => r.classList.contains("on")); // the item shown now is marked first
    setAt(on >= 0 ? on : 0);
    const list = box.current?.parentElement;
    return () => {
      list?.querySelectorAll<HTMLElement>(ROW).forEach((r) => { r.style.removeProperty("order"); r.classList.remove("at", "dim"); r.parentElement?.classList.remove("find-sort"); });
      list?.style.removeProperty("scroll-padding-top");
      list?.querySelectorAll<HTMLElement>(".more-row, li.muted").forEach((m) => m.style.removeProperty("order"));
    };
  }, []);
  // after every draw: hide what does not match, mark the row at the cursor (the list redraws live from the bridge)
  useLayoutEffect(() => {
    // the owner, 2026-12-14: "check the popup again because the search box covered the item list": the search head
    // sticks to the top of the list, so the list keeps that height free when it scrolls a marked row into view
    const list = box.current?.parentElement;
    if (list && box.current) list.style.scrollPaddingTop = `${box.current.offsetHeight}px`;
    const s = shown();
    const kept = marked.current ? s.indexOf(marked.current) : -1;
    if (kept >= 0 && kept !== at) { setAt(kept); return; } // rows came or moved above it: follow the row, draw again
    marked.current = s[at] ?? null;
    s.forEach((r, i) => { r.style.order = q.trim() ? String(i) : ""; r.classList.toggle("dim", !!q.trim() && score(r) === 3); r.parentElement?.classList.toggle("find-sort", !!q.trim()); });
    // the Load 10 more row (and "no older") stays under every row while a search sorts the list; with no order it sat
    // at the top, came on screen and loaded more while the mark was on the first row (the owner, 2026-12-17: "Up key
    // still move back to the end, fix it and push")
    list?.querySelectorAll<HTMLElement>(".more-row, li.muted").forEach((m) => { if (q.trim()) m.style.order = String(s.length + 1); else m.style.removeProperty("order"); });
    s.forEach((r, i) => r.classList.toggle("at", i === at));
    const row = s[at] ?? null;
    if (row === brought.current.row && q === brought.current.q) return; // the mark did not move: the view stays
    brought.current = { row, q };
    row?.scrollIntoView({ block: "nearest" });
    // the mark on the last row shows the end of the list too, so its Load 10 more row comes on screen (MoreRow)
    if (list && s.length && at === s.length - 1) list.querySelector(".more-row")?.scrollIntoView({ block: "nearest" });
  });
  function keys(e: React.KeyboardEvent) {
    const n = shown().length;
    if (e.key === "Escape") { e.preventDefault(); onClose(); }
    else if (markJump(e.nativeEvent, at, n, perScreen()) !== null) { e.preventDefault(); marked.current = null; e.stopPropagation(); setAt(markJump(e.nativeEvent, at, n, perScreen())!); }
    else if (e.key === "ArrowDown") { e.preventDefault(); marked.current = null; setAt((i) => nextAt(i, n, 1)); }
    else if (e.key === "ArrowUp" || (isPlainTab(e) && e.shiftKey)) { e.preventDefault(); marked.current = null; setAt((i) => nextAt(i, n, -1)); }
    // the owner, 2026-12-16: "undo it and do "Tab = pick"": Tab opens the marked row as Enter does, Shift + Tab marks the row before
    else if (e.key === "Enter" || (isPlainTab(e) && !e.shiftKey)) { const r = shown()[at]; if (r) { e.preventDefault(); r.click(); onClose(); } }
  }
  // rows that fit in one screen of the popup (under the search head): Ctrl + Up / Down moves the mark by this many
  function perScreen() {
    const list = box.current?.parentElement; const r = shown()[0];
    return list && r && r.offsetHeight ? Math.floor((list.clientHeight - (box.current?.offsetHeight ?? 0)) / r.offsetHeight) : 1;
  }
  const count = q.trim() ? shown().filter((r) => !r.classList.contains("dim")).length : shown().length;
  return (
    <div className="item-find" ref={box}>
      <input ref={find} type="search" className="item-find-box" placeholder={`Search ${tab}`} aria-label={`Search ${tab}`}
        value={q} onChange={(e) => { setQ(e.target.value); marked.current = null; setAt(0); }} onKeyDown={keys} />
      <p className="muted small item-find-keys">Up, Down · Enter or Tab opens · Ctrl + Up / Down one screen · Ctrl + Home / End first, last · Esc closes · {keyName("items")} opens it again{q && !count ? ` · nothing holds "${q}"` : ""}</p>
    </div>
  );
}
