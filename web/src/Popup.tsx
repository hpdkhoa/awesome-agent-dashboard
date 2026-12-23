// One popup for the whole page (the owner, 2026-12-23: "do A + B + C and push"; B: one own Popup component for the 16
// popups). Every dialog and menu is drawn by this file, so a change to how popups behave is made here once:
// - it has a role and a name, and takes the focus when it opens
// - Escape closes it and gives the focus back to what opened it
// - focus that leaves it, or a press outside it, closes it (when asked)
// - a dim backdrop closes it on a press (never on a drag that started inside)
// - when it goes away with the focus inside, the focus goes back to what opened it, never to nothing
// The key rules of rows inside (Tab = pick, Up and Down) stay with each menu, in keyNav.ts.
import { useEffect, useRef, type FocusEvent, type HTMLAttributes, type KeyboardEvent as ReactKey, type ReactNode, type RefObject } from "react";
import { createPortal } from "react-dom";
import { focusInto } from "./keyNav";

export type PopupProps = {
  onClose: () => void;
  className: string;
  as?: "div" | "span" | "form";
  role?: "dialog" | "menu";
  /** its name for a screen reader: label, or the id of its heading */
  label?: string;
  labelledBy?: string;
  /** a modal keeps Tab inside: after its last control Tab goes to its first, and Shift + Tab the other way */
  modal?: boolean;
  /** while busy (a save runs) nothing closes it */
  busy?: boolean;
  /** class of a dim backdrop drawn around it; a press on the backdrop closes */
  back?: string;
  /** class of a backdrop drawn beside it (the key popups); a press on it closes */
  side?: string;
  /** clicks inside never reach what is behind (a popup drawn inside a row that opens on a click) */
  quiet?: boolean;
  /** drawn on the body, over the page */
  portal?: boolean;
  /** what takes the focus on open: its first control, the box itself, the first control one frame later, or nothing */
  focus?: "first" | "box" | "next" | false;
  /** focus that leaves closes it */
  leave?: boolean;
  /** a press outside closes it: a mouse press, or any pointer (touch, pen: for popups over a canvas) */
  outside?: "press" | "pointer";
  /** what also counts as inside: the opener's box, or a list of them (the opener and the popup together) */
  within?: RefObject<HTMLElement | null> | RefObject<HTMLElement | null>[];
  /** where the focus goes back to; by default what had the focus when it opened */
  returnTo?: RefObject<HTMLElement | null>;
  /** where Escape is heard: in the box, on the whole page, or on the page before anything else */
  escape?: "box" | "page" | "capture";
  /** the popup's own element, for a caller that measures or places it */
  boxRef?: { current: HTMLElement | null };
  onSubmit?: (e: React.FormEvent<HTMLFormElement>) => void;
  children: ReactNode;
} & Omit<HTMLAttributes<HTMLElement>, "role" | "className" | "onSubmit">;

export function Popup({ onClose, className, as = "div", role = "dialog", label, labelledBy, modal, busy = false, back, side, quiet, portal, focus = "first",
  leave = false, outside, within, returnTo, escape = "box", boxRef, children, onKeyDown, onBlur, ...rest }: PopupProps) {
  const box = useRef<HTMLElement | null>(null);
  const live = useRef({ onClose, busy, within, returnTo });
  live.current = { onClose, busy, within, returnTo };
  const giveBack = useRef<() => void>(() => undefined);
  const close = () => { if (!live.current.busy) live.current.onClose(); };
  const inside = (n: Node | null) => !!n && (!!box.current?.contains(n) || [live.current.within ?? []].flat().some((r) => !!r.current?.contains(n)));
  const esc = (e: { key: string; defaultPrevented: boolean; preventDefault: () => void; stopPropagation: () => void }) => {
    if (e.key !== "Escape" || e.defaultPrevented || live.current.busy) return;
    e.preventDefault(); e.stopPropagation();
    live.current.onClose(); giveBack.current();
  };
  // read at the first draw, before a control inside takes the focus by itself (autoFocus)
  const opener = useRef<HTMLElement | null>(typeof document === "undefined" ? null : (document.activeElement as HTMLElement | null));
  useEffect(() => {
    const from = opener.current;
    giveBack.current = () => {
      const to = live.current.returnTo?.current ?? (from && from !== document.body && from.isConnected ? from : null);
      to?.focus({ preventScroll: true });
    };
    let frame = 0;
    if (focus === "box") box.current?.focus({ preventScroll: true });
    else if (focus === "next") frame = requestAnimationFrame(() => focusInto(box.current));
    else if (focus) focusInto(box.current);
    return () => {
      cancelAnimationFrame(frame);
      const a = document.activeElement; // the popup is gone: focus that was inside it is on nothing now
      if (!a || a === document.body || !a.isConnected) giveBack.current();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps -- once per popup: what had the focus when it opened
  }, []);
  useEffect(() => {
    if (escape === "box") return;
    const first = escape === "capture";
    const key = (e: KeyboardEvent) => esc(e);
    const on: Window | Document = first ? document : window;
    on.addEventListener("keydown", key as EventListener, first);
    return () => on.removeEventListener("keydown", key as EventListener, first);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- esc reads only refs
  }, [escape]);
  useEffect(() => {
    if (!outside) return;
    const name = outside === "pointer" ? "pointerdown" : "mousedown";
    const out = (e: Event) => { if (!inside(e.target as Node | null)) close(); };
    document.addEventListener(name, out);
    return () => document.removeEventListener(name, out);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- inside and close read only refs
  }, [outside]);
  const blur = (e: FocusEvent<HTMLElement>) => {
    onBlur?.(e);
    if (!leave) return;
    const el = e.currentTarget;
    setTimeout(() => { if (el.isConnected && document.hasFocus() && !inside(document.activeElement)) close(); }, 0);
  };
  // the owner, 2026-12-23 ("do it", the Present settings sheet): Tab never walks out of a modal and leaves it open behind
  const wrapTab = (e: ReactKey<HTMLElement>) => {
    if (!modal || e.key !== "Tab" || e.defaultPrevented || e.ctrlKey || e.altKey || e.metaKey) return;
    const all = [...e.currentTarget.querySelectorAll<HTMLElement>("a[href], button, input, select, textarea, [tabindex]")]
      .filter((x) => x.tabIndex >= 0 && !(x as HTMLButtonElement).disabled && (x.checkVisibility?.() ?? x.offsetParent !== null));
    const first = all[0], last = all[all.length - 1], at = document.activeElement;
    if (!first) return e.preventDefault();
    if (e.shiftKey ? at === first || at === e.currentTarget : at === last) { e.preventDefault(); (e.shiftKey ? last : first).focus(); }
  };
  const keys = (e: ReactKey<HTMLElement>) => { onKeyDown?.(e); if (escape === "box") esc(e); wrapTab(e); };
  const Tag = as as "div";
  const set = (el: HTMLElement | null) => { box.current = el; if (boxRef) boxRef.current = el; };
  let out = (
    <Tag ref={set as (el: HTMLDivElement | null) => void} className={className} role={role} aria-label={label} aria-labelledby={labelledBy} aria-modal={modal || undefined}
      tabIndex={-1} onKeyDown={keys} onBlur={blur} {...(rest as HTMLAttributes<HTMLDivElement>)}>
      {children}
    </Tag>
  );
  // a press on the dim part closes; a click that ends there after a drag from inside does not, and no click reaches the row behind
  if (back) out = <div className={back} onMouseDown={(e) => e.target === e.currentTarget && close()} onClick={quiet ? (e) => e.stopPropagation() : undefined}>{out}</div>;
  if (side) out = <><div className={side} aria-hidden="true" onMouseDown={close} />{out}</>;
  return portal ? createPortal(out, document.body) : out;
}

/** The browser's own modal dialog (the Start form): the browser keeps the focus inside, Escape closes it and the focus
 * goes back to the button that opened it; a press on the dim backdrop (the dialog itself, outside its body) closes it too. */
export function ModalPopup({ open, onClose, className, labelledBy, children }: { open: boolean; onClose: () => void; className: string; labelledBy: string; children: ReactNode }) {
  const box = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const d = box.current;
    if (!d) return;
    if (open && !d.open) d.showModal();
    else if (!open && d.open) d.close();
  }, [open]);
  return (
    <dialog ref={box} className={className} aria-labelledby={labelledBy} onClose={onClose} onMouseDown={(e) => e.target === box.current && onClose()}>
      {children}
    </dialog>
  );
}
