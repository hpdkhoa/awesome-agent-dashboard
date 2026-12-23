// An approval's call read from the JSON the bridge posts (inbox.py inbox_approve cuts it at 3500 characters).
import { describe, expect, it } from "vitest";
import { callTitle, fieldName, readCall } from "../web/src/readCall";

describe("an approval's call", () => {
  const input = { file_path: "/tmp/a.txt", content: 'a "quote"\n\\ and \u0001 tab\t', edits: [{ on: true }], n: 1 };
  const text = JSON.stringify(input, null, 1);

  it("a whole call reads back as it was sent", () => {
    expect(readCall(text)).toEqual({ input, cut: false });
  });
  it("cut anywhere: never a wrong value, only a shorter one marked as cut, or null", () => {
    for (let n = 1; n < text.length; n++) {
      const got = readCall(text.slice(0, n));
      if (n <= text.indexOf(",")) continue; // before the first field ends there may be nothing to read
      if (!got) throw new Error(`not read when cut at ${n}`);
      expect(got.cut).toBe(true);
      if (typeof got.input.content === "string") expect(input.content.startsWith(got.input.content)).toBe(true);
    }
    const inContent = readCall(text.slice(0, text.indexOf("quote")));
    expect(inContent).toEqual({ input: { file_path: "/tmp/a.txt", content: 'a "' }, cut: true });
  });
  it("a text that is not a JSON object is left to the page as it came", () => {
    expect(readCall("rm -rf x")).toBeNull();
    expect(readCall("[1, 2]")).toBeNull();
    expect(readCall("")).toBeNull();
  });
  it("names the tool and its fields in words", () => {
    expect(callTitle("Bash")).toBe("Run a command");
    expect(callTitle("mcp__agent-inbox__plan_start")).toBe("Use plan start (agent-inbox)");
    expect(callTitle(undefined)).toBe("The call");
    expect([fieldName("file_path"), fieldName("dangerouslyDisableSandbox")]).toEqual(["File path", "Dangerously disable sandbox"]);
  });
});
