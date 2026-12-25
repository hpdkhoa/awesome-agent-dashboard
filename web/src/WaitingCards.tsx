// The items that wait, one under the other as cards that fold, so all of them are in view before one is opened. For the
// wide page, where the inbox list is only in the Ctrl + Backspace popup. One item alone is simply shown.
import { useEffect, useState, type ReactNode } from "react";
import type { InboxItem } from "./data";
import { ago } from "./fmt";
import { KindTag, Topic, rowHead, rowWaits, statusText } from "./Inbox";
import "./waitingCards.css";

// shown: the item `children` draws; asked: the id that was picked by hand ("" when a card is folded)
export function WaitingCards({ items, shown, asked, onPick, children }: { items: InboxItem[]; shown: InboxItem; asked?: string | null; onPick: (id: string) => void; children: ReactNode }) {
  const isShown = (i: InboxItem) => i.id === shown.id || (!!i.batchId && i.batchId === shown.batchId);
  const cards = items.filter((i) => rowHead(i, items) && (rowWaits(i, items) || isShown(i)));
  const waits = rowWaits(shown, items);
  const alone = cards.length < 2;
  // a card is open for one state: once answered it folds by itself, and the next ones are in view
  const state = `${shown.id} ${waits}`;
  const [opened, setOpened] = useState(asked ? state : "");
  useEffect(() => { if (asked) setOpened(state); }, [asked, shown.id]);
  // the one that is being read stays: without this a newer item takes its place, under the same Allow button
  useEffect(() => { if (alone && waits && !asked) onPick(shown.id); }, [alone, waits, asked, shown.id]);
  return (
    <div className="wait-cards">
      {cards.map((i) => {
        const open = isShown(i) && (alone || opened === state);
        return (
          <section key={i.id} className={alone ? undefined : "wait-card"} data-open={open}>
            {!alone && (
              <h2 className="wait-head" data-kind={i.kind}>
                <button aria-expanded={open} onClick={(e) => {
                  const head = e.currentTarget;
                  setOpened(open ? "" : `${i.id} ${rowWaits(i, items)}`); // with the pick, not after it: Hold Tab goes in at once
                  onPick(open ? "" : i.id);
                  requestAnimationFrame(() => head.scrollIntoView({ block: "nearest" })); // the card above it folded
                }}>
                  <span className="wait-mark" aria-hidden="true">{open ? "▾" : "▸"}</span>
                  <span className="wait-title"><KindTag item={i} /><Topic item={i} />{i.title}</span>
                  <span className="muted small">{rowWaits(i, items) ? ago(i.editedAt ?? i.createdAt) : i.answer?.choice ? `your answer: ${i.answer.choice}` : statusText(i)}</span>
                </button>
              </h2>
            )}
            {open && children}
          </section>
        );
      })}
    </div>
  );
}
