import { describe, expect, it } from "vitest";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { HeldNote, InboxList, InboxView, WrittenWork, heldFor, statusText } from "../web/src/Inbox";
import { leftLive, type InboxItem } from "../web/src/data";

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
