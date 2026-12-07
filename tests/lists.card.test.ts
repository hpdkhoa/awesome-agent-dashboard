import { describe, expect, it } from "vitest";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { ApproveLists } from "../web/src/Inbox";
import type { InboxItem } from "../web/src/data";

// the owner, 2026-12-07: "sửa luôn dashboard để câu hỏi cần duyệt như thế này thì show cái list cho tôi duyệt trong
// collapsed section đi, câu hỏi không có trích dẫn list thì tôi không duyệt được"
const q = {
  id: "q1", kind: "question", text: "Duyệt bảng?", files: [], cwd: "", options: [],
  lists: [
    { title: "Biến thể", columns: ["Tên", "Bậc"], file: "K:/game/bien-the.json", rows: [{ c: ["Sắc", "3"] }, { c: ["Nhẹ", "2"] }] },
    { title: "Tên thành phố", columns: [], rows: [{ c: ["Vọng Nguyệt Thành"] }] },
  ],
} as unknown as InboxItem;

describe("a question's lists to approve", () => {
  it("is one folded section with the count of lists and rows", () => {
    const html = renderToStaticMarkup(createElement(ApproveLists, { q }));
    expect(html).toContain("Lists to approve");
    expect(html).toContain("2 lists, 3 rows");
    expect(html).toContain('aria-expanded="false"');
    expect(html).not.toContain("Vọng Nguyệt Thành"); // folded: the rows are not drawn until it is opened
  });
  it("is absent when the question carries no list", () => {
    expect(renderToStaticMarkup(createElement(ApproveLists, { q: { ...q, lists: undefined } }))).toBe("");
    expect(renderToStaticMarkup(createElement(ApproveLists, { q: { ...q, lists: [] } }))).toBe("");
  });
});
