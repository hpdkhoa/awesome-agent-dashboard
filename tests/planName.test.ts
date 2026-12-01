// A plan's name and its link (the owner, 2026-12-01: "the link will need to use other identity and name will be the display")
import { describe, expect, it } from "vitest";
import { NAME_LIMIT, pageAddress, planLink, renameFields, tooLong } from "../web/src/planName";

describe("rename a plan", () => {
  it("writes the owner's name and keeps the first one, through a second rename too", () => {
    expect(renameFields({ title: "Old" }, "  New   name ")).toEqual({ title: "New name", firstTitle: "Old" });
    expect(renameFields({ title: "New name", firstTitle: "Old" }, "Third")).toEqual({ title: "Third", firstTitle: "Old" });
  });
  it("blank puts the first name back", () => {
    expect(renameFields({ title: "Third", firstTitle: "Old" }, " ")).toEqual({ title: "Old", firstTitle: "Old" });
    expect(renameFields({ title: "Old" }, "")).toBeNull();
  });
  it("the same name writes nothing", () => expect(renameFields({ title: "Old" }, "Old ")).toBeNull());
  it("too long is refused, never cut", () => {
    const at = "x".repeat(NAME_LIMIT);
    expect(renameFields({ title: "Old" }, at)?.title).toBe(at);
    expect(tooLong(at + "x")).toBe(true);
    expect(renameFields({ title: "Old" }, at + "x")).toBeNull();
  });
  it("touches neither the id nor the date", () =>
    expect(Object.keys(renameFields({ title: "Old" }, "New")!).sort()).toEqual(["firstTitle", "title"]));
});

describe("the plan's link", () => {
  it("holds the id", () => expect(planLink("35805ed5aa")).toBe("/?plan=35805ed5aa"));
  it("is the address while the plan is open; / on other tabs", () => {
    expect(pageAddress("plans", { id: "a" }, "a")).toBe("/?plan=a");
    expect(pageAddress("plans", { id: "b" }, null)).toBe("/?plan=b");
    expect(pageAddress("runs", { id: "a" }, "a")).toBe("/");
    expect(pageAddress("plans", undefined, null)).toBe("/");
  });
  it("stays while the plan is being read", () => expect(pageAddress("plans", undefined, "z")).toBe("/?plan=z"));
});
