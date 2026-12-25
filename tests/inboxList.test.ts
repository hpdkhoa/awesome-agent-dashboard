// The inbox list with more than one row (the owner, 2026-11-29: "ReferenceError: Cannot access 'i' before
// initialization" after the review-card commit: the sort called a helper declared below it).
import { describe, expect, it, vi } from "vitest";
import { createElement } from "react";
import { renderToString } from "react-dom/server";

vi.mock("../web/src/firebase", () => ({ db: {}, auth: { currentUser: null } }));
const { InboxList } = await import("../web/src/Inbox");
const { WaitingCards } = await import("../web/src/WaitingCards");

const item = (id: string, status: string, extra: Record<string, unknown> = {}) =>
  ({ id, kind: "question", status, title: `t ${id}`, text: "", createdAt: `2026-11-29T0${id}:00:00Z`, sessionId: "s", machine: "PC", cwd: "", workType: "cc", options: [], answer: null, ...extra }) as never;

describe("inbox list", () => {
  it("renders several rows, the waiting one first", () => {
    const html = renderToString(createElement(InboxList, { items: [item("1", "delivered"), item("2", "open"), item("3", "open", { batchId: "b", batchIndex: 0 }), item("4", "open", { batchId: "b", batchIndex: 1 })], onPick: () => undefined }));
    expect(html).toContain("t 2");
    expect(html.indexOf("t 2")).toBeLessThan(html.indexOf("t 1"));
    expect(html).not.toContain("t 4"); // a batch shows as one row
  });
  // the owner, 2026-12-15: "status change as temp, so the inbox message still there and no count for them"
  it("keeps a temp row listed, tagged, after the waiting rows and with no waiting dot", () => {
    const html = renderToString(createElement(InboxList, { items: [item("5", "temp"), item("6", "open")], onPick: () => undefined }));
    expect(html).toContain("t 5");
    expect(html).toContain("data-temp-row");
    expect(html.indexOf("t 6")).toBeLessThan(html.indexOf("t 5"));
    expect(html.match(/dot wait/g)?.length).toBe(1);
  });
  // the owner, 2026-12-16: "the order should be: 1. Pending/waiting 2. Sending 3. Temp 4. Done"
  it("orders rows waiting, sending, temp, done", () => {
    const items = [item("1", "delivered"), item("2", "temp"), item("3", "answered"), item("4", "closed"), item("5", "delivering"), item("6", "open"), item("7", "held")];
    const html = renderToString(createElement(InboxList, { items, onPick: () => undefined }));
    const at = (id: string) => html.indexOf(`t ${id}<`);
    const order = ["6", "7", "3", "5", "2", "1", "4"].map(at);
    expect(order.every((n) => n >= 0)).toBe(true);
    expect([...order].sort((a, b) => a - b)).toEqual(order);
  });
  it("never counts a temp item as waiting, and always loads it", async () => {
    const { isWaiting } = await import("../web/src/Inbox");
    const { INBOX_LIVE, inboxShown, PAGE } = await import("../web/src/data");
    expect(isWaiting(item("7", "temp"))).toBe(false);
    expect(INBOX_LIVE).toContain("temp");
    const many = Array.from({ length: PAGE + 3 }, (_, n) => item(String(n + 10), "delivered", { createdAt: `2026-12-1${n % 10}T00:00:${String(n).padStart(2, "0")}Z` }));
    const old = item("8", "temp", { createdAt: "2026-01-01T00:00:00Z" });
    expect(inboxShown([...many, old] as never).some((i) => i.id === "8")).toBe(true);
  });
});

describe("waiting cards", () => {
  const html = (items: never[], shown: number, asked?: string) => renderToString(createElement(WaitingCards, { items, shown: items[shown], asked, onPick: () => undefined }, "BODY"));
  it("shows every waiting item folded, and opens the one asked for", () => {
    const items = [item("1", "open"), item("2", "open"), item("3", "delivered")];
    const all = html(items, 0);
    expect(all).toContain("t 1");
    expect(all).toContain("t 2");
    expect(all).not.toContain("t 3");
    expect(all).not.toContain("BODY");
    const one = html(items, 1, "2");
    expect(one.match(/aria-expanded="true"/g)?.length).toBe(1);
    expect(one.indexOf("BODY")).toBeGreaterThan(one.indexOf("t 2"));
  });
  it("marks each card for Hold Tab, and one item alone not: its own sections get the numbers", () => {
    expect(html([item("1", "open"), item("2", "open")], 0).match(/class="wait-card"/g)?.length).toBe(2);
    expect(html([item("1", "open")], 0)).not.toContain("wait-card\"");
  });
  it("shows one item alone, or one batch, open with no head to fold", () => {
    expect(html([item("1", "open"), item("2", "delivered")], 0)).toMatch(/^(?!.*aria-expanded).*BODY/);
    expect(html([item("1", "open", { batchId: "b", batchIndex: 0 }), item("2", "open", { batchId: "b", batchIndex: 1 })], 1)).toMatch(/^(?!.*aria-expanded).*BODY/);
  });
});
