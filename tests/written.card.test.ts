import { describe, expect, it } from "vitest";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { HeldNote, InboxList, InboxView, WrittenWork, heldFor, statusText } from "../web/src/Inbox";
import { PAGE, inboxShown, leftLive, missingParents, type InboxItem } from "../web/src/data";

// the owner, 2026-11-29: pick "A: mục Written", note "default is closed"; "Vẫn giữ, hiện rõ là đang giữ"
const item = {
  id: "r1", kind: "result", title: "r", text: "done", files: [], options: [], cwd: "", status: "answered", createdAt: "1",
  answer: { choice: "Reviewed, see note", text: "my note", at: "2" }, sessionId: "s", recommended: null,
  written: [{ title: "Ga", file: "K:/a/s.md", from: 81, to: 91, text: "Nguoi ta ke rang" },
    { title: "Thung", file: "K:/a/s.md", from: 132, to: 140, text: "O thung lung ay" }],
  report: { status: "Completed", bottom_line: "b.", created: [], updated: [], sent: [], decisions: [], skipped: [], next: "n",
    runId: "", startedAt: "", seconds: null, at: "2026-11-29T10:00:00Z" },
} as unknown as InboxItem;
const q = { id: "q1", kind: "question", reviewId: "r1", title: "Pick one", text: "", files: [], cwd: "", status: "open",
  createdAt: "2", options: [], answer: null } as unknown as InboxItem;

describe("result Written section", () => {
  it("starts closed, names each part, and is first on the card", () => {
    const html = renderToStaticMarkup(createElement(WrittenWork, { item }));
    expect(html).toContain('aria-expanded="false"');
    expect(html).not.toContain("Nguoi ta ke rang");
    expect(html).toContain("<li>Ga</li><li>Thung</li>");
    const card = renderToStaticMarkup(createElement(InboxView, { item, items: [item] }));
    expect(card.indexOf("data-written")).toBeGreaterThan(0);
    expect(card.indexOf("data-written")).toBeLessThan(card.indexOf("data-report-status"));
    expect(renderToStaticMarkup(createElement(WrittenWork, { item: { ...item, written: [] } }))).toBe("");
  });
});

describe("held review note", () => {
  it("shows what it waits for and Send now, only while held", () => {
    const html = renderToStaticMarkup(createElement(HeldNote, { item, items: [item, q] }));
    expect(html).toContain("Note held");
    expect(html).toContain("Pick one");
    expect(html).toContain("Send now");
    expect(html).toContain(">Cancel</button>");
    expect(heldFor({ ...item, sendNow: true }, [item, q])).toEqual([]);
    expect(heldFor(item, [item, { ...q, status: "answered" } as InboxItem])).toEqual([]);
    expect(heldFor({ ...item, status: "delivered" } as InboxItem, [item, q])).toEqual([]);
  });
  // the owner, 2026-11-29: the "Cancel" button "which does as reject the review message"
  it("once cancelled shows it is not sent, keeps the note, and has no buttons", () => {
    const c = { ...item, answer: { choice: "", text: "cancel", at: "3", note: "my note" } } as InboxItem;
    expect(heldFor(c, [c, q])).toEqual([]);
    const html = renderToStaticMarkup(createElement(HeldNote, { item: c, items: [c, q] }));
    expect(html).toContain("data-cancel-pending");
    expect(html).not.toContain("<button");
    const card = renderToStaticMarkup(createElement(InboxView, { item: c, items: [c, q] }));
    expect(card).toContain("Note before Cancel, not sent");
    expect(statusText(c)).toBe("failed"); // at once, also while the bridge is off
    const open = { ...q, id: "q9", reviewId: undefined, title: "Other question" } as InboxItem;
    const list = renderToStaticMarkup(createElement(InboxList, { items: [c, q, open], onPick: () => undefined }));
    expect(list.indexOf("Other question")).toBeLessThan(list.indexOf("failed")); // the cancelled one is below
    expect(list.match(/dot wait/g)).toHaveLength(1); // only the other question waits
    expect(list).not.toContain("questions waiting");
  });
  it("re-reads a Show more copy only when its row left the live list", () => {
    expect(leftLive(["a", "b", "c"], [{ id: "b" }], [{ id: "a" }, { id: "b" }])).toEqual(["a"]);
  });
});

// the owner, 2026-12-01: "question để trong review cha đi chứ tại sao lại hide luôn cả review chưa done vậy?"
describe("a review not done is never cut off the inbox", () => {
  const at = (n: number) => `2026-11-30T10:${String(n).padStart(2, "0")}:00+00:00`;
  const newer = Array.from({ length: 13 }, (_, n) => ({ ...q, id: `n${n}`, reviewId: undefined, title: `New ${n}`,
    status: "delivering", createdAt: at(20 + n) }) as unknown as InboxItem);
  const review = { ...item, title: "Old review", status: "open", answer: null, createdAt: at(1) } as unknown as InboxItem;
  const ask = { ...q, title: "Its question", createdAt: at(10) } as InboxItem;
  it("shows the old review with its question inside, not as its own message", () => {
    const shown = inboxShown([...newer, ask, review]);
    expect(shown).toHaveLength(PAGE + 2); // the newest 10, the open question, the review
    const list = renderToStaticMarkup(createElement(InboxList, { items: shown, onPick: () => undefined }));
    expect(list).toContain("Old review");
    expect(list).toContain("1 of 1 questions waiting");
    expect(list).not.toContain("Its question");
  });
  it("keeps a review answered but not done, and cuts an answered question past the newest 10", () => {
    const ids = inboxShown([...newer, { ...review, status: "answered" } as InboxItem]).map((i) => i.id);
    expect(ids).toContain("r1");
    expect(ids).not.toContain("n0");
  });
  it("asks for a question's review when it has left the live list", () => {
    expect(missingParents([ask, { ...ask, id: "q2" } as InboxItem])).toEqual(["r1"]);
    expect(missingParents([ask, review])).toEqual([]);
  });
});
