import { useLayoutEffect, useRef, type ReactNode } from "react";

// A text box the owner drags taller or shorter (the owner, 2026-12-04: "give me a resizable box in this place and all
// text box should have resize feature"). It opens at its whole text up to `max` px, scrolls past that, and the corner
// handle resizes it with no upper limit. It measures again only when `watch` (its text) changes, so a re-render keeps
// the height the owner dragged.
export function ResizeBox({ watch, max = 320, children }: { watch: string; max?: number; children: ReactNode }) {
  const box = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    const el = box.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = Math.min(el.scrollHeight + 2, max) + "px";
  }, [watch, max]);
  return <div ref={box} className="resize-box">{children}</div>;
}
