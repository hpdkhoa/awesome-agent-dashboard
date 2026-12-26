import { describe, expect, it } from "vitest";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { Example } from "../web/src/Example";
import type { Example as Ex } from "../web/src/data";

// The owner, 2026-12-26: "Check and fix this error when I access to the dashboard: TypeError: Cannot read properties
// of undefined (reading 'map')". An open question (inbox 7b7fbc96309a4de88126) held a code example with a diff and no
// benchmark rows; only a plan question's examples are checked whole by the bridge. An example that misses a field
// draws what it holds and never stops the page.
const html = (e: unknown) => renderToStaticMarkup(createElement(Example, { e: e as Ex, cwd: "K:/Projects/x" }));

describe("an example that misses a field still draws", () => {
  it("code with a diff and no benchmark rows: the diff, no table", () => {
    const h = html({ type: "code", diff: "-a\n+b" });
    expect(h).toContain('class="add"');
    expect(h).not.toContain("ex-bench");
  });
  it("code with benchmark rows and no diff: the table", () => {
    const h = html({ type: "code", bench: [{ name: "load", before: "4 s", after: "50 ms", measured: true }] });
    expect(h).toContain("ex-bench");
    expect(h).not.toContain("ex-diff");
  });
  it("image with only the after file (stored questions of 2026-12-20): one picture, no empty Before", () => {
    const h = html({ type: "image", after: "K:/Projects/x/a.png", note: "n" });
    expect(h).toContain("After");
    expect(h).not.toContain("Before");
  });
  it("every type with only its type: no crash", () => {
    for (const type of ["visual", "image", "code", "text"]) expect(html({ type })).toContain('class="example"');
  });
  it("a whole code example draws as before", () => {
    const h = html({ type: "code", diff: "-a\n+b", bench: [{ name: "load", before: "4 s", after: "50 ms", measured: false }] });
    expect(h).toContain("ex-diff");
    expect(h).toContain("estimated");
  });
});
