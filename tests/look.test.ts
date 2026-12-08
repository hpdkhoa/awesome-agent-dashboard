import { describe, expect, it } from "vitest";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { BRIDGE_COLOURS, LABEL_MAX, NO_BRIDGE_COLOUR, cleanLabel, lookFor, looksOf } from "../web/src/look";
import { TurnRow } from "../web/src/OfficeView";
import type { InboxItem } from "../web/src/data";

// the owner, 2026-12-08: "the bridge need a name and each bridge need a color, via that color then which agent run on
// which bridge will need to have that bridge color"
describe("bridge name and colour", () => {
  it("every bridge has a colour and no two share one, with or without a pick", () => {
    const looks = looksOf([{ name: "WIN" }, { name: "linux", color: BRIDGE_COLOURS[0] }, { name: "mac" }]);
    const colours = Object.values(looks).map((l) => l.colour);
    expect(new Set(colours).size).toBe(3);
    expect(looks.linux).toMatchObject({ colour: BRIDGE_COLOURS[0], own: true });
    expect(looks.mac.colour).toBe(BRIDGE_COLOURS[1]); // the first free one, in name order
    expect(looks.WIN.own).toBe(false);
  });
  it("the shown name is the owner's, else the registered name; the id never changes", () => {
    const looks = looksOf([{ name: "DESKTOP-1", label: "  Game   PC " }, { name: "linux", label: "" }]);
    expect(looks["DESKTOP-1"]).toMatchObject({ name: "DESKTOP-1", label: "Game PC" });
    expect(looks.linux.label).toBe("linux");
    expect(cleanLabel("x".repeat(60)).length).toBe(LABEL_MAX);
  });
  it("a colour that is not a colour is not used; a name no bridge has is grey", () => {
    expect(looksOf([{ name: "a", color: "red; x" }]).a).toMatchObject({ colour: BRIDGE_COLOURS[0], own: false });
    expect(lookFor({}, "gone")).toMatchObject({ label: "gone", colour: NO_BRIDGE_COLOUR });
  });
  it("a bridge's own colour does not move when another bridge registers", () => {
    const one = looksOf([{ name: "b", color: "#e86a9a" }]), two = looksOf([{ name: "a" }, { name: "b", color: "#E86A9A" }]);
    expect(two.b.colour).toBe(one.b.colour);
  });
});

// the owner, 2026-12-08: "make a \"Details\" button which clicked will show a popup with full details of the inbox like
// in the inbox screen"
describe("Office line: Details", () => {
  const item = { id: "r1", kind: "result", title: "r", text: "done", files: [], cwd: "", status: "open", createdAt: "2026-12-08T00:00:00Z", options: [] } as unknown as InboxItem;
  const x = { id: "r1", kind: "result" as const, s: "abc", title: "r", a: 0 } as never;
  const acts = { answer: async () => undefined, approve: async () => undefined };
  it("a waiting line has Details when the screen can open it, and none when it cannot", () => {
    const withIt = renderToStaticMarkup(createElement(TurnRow, { x, T: 1, turn: { items: [item], onDetails: () => undefined, acts } }));
    expect(withIt).toContain('data-act="details"');
    expect(renderToStaticMarkup(createElement(TurnRow, { x, T: 1, turn: { items: [item], acts } }))).not.toContain('data-act="details"');
  });
});
