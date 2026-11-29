// The inbox list with more than one row (the owner, 2026-11-29: "ReferenceError: Cannot access 'i' before
// initialization" after the review-card commit: the sort called a helper declared below it).
import { describe, expect, it, vi } from "vitest";
import { createElement } from "react";
import { renderToString } from "react-dom/server";

vi.mock("../web/src/firebase", () => ({ db: {}, auth: { currentUser: null } }));
const { InboxList } = await import("../web/src/Inbox");

const item = (id: string, status: string, extra: Record<string, unknown> = {}) =>
  ({ id, kind: "question", status, title: `t ${id}`, text: "", createdAt: `2026-11-29T0${id}:00:00Z`, sessionId: "s", machine: "PC", cwd: "", workType: "cc", options: [], answer: null, ...extra }) as never;

describe("inbox list", () => {
  it("renders several rows, the waiting one first", () => {
    const html = renderToString(createElement(InboxList, { items: [item("1", "delivered"), item("2", "open"), item("3", "open", { batchId: "b", batchIndex: 0 }), item("4", "open", { batchId: "b", batchIndex: 1 })], onPick: () => undefined }));
    expect(html).toContain("t 2");
    expect(html.indexOf("t 2")).toBeLessThan(html.indexOf("t 1"));
    expect(html).not.toContain("t 4"); // a batch shows as one row
  });
});
