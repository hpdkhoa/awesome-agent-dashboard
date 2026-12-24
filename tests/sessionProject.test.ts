// A session's project chip (the owner, 2026-12-24: "in session list does not have the project display")
import { describe, expect, it } from "vitest";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { MoveSession, SessionChip } from "../web/src/SessionProject";
import type { ProjectStats } from "../web/src/projectData";

const blank = { sessions: 0, runs: 0, costUsd: 0, running: 0, held: 0, lastAt: "", top: [] };
const projects = [{ id: "kai", name: "core" }, { id: "game", name: "Game" }];
const stats: ProjectStats = { at: "", days: 30, projects: { kai: blank, game: blank }, free: blank, linked: { s1: "game" } };
const chip = (sessionId: string, over: Partial<Parameters<typeof SessionChip>[0]> = {}) =>
  renderToStaticMarkup(createElement(SessionChip, { stats, projects, sessionId, title: "t", moved: {}, onMove: () => undefined, onOpenProject: () => undefined, onOpenFree: () => undefined, ...over }));

describe("the project chip of a session row", () => {
  it("names the project of a session that has one", () => {
    expect(chip("s1")).toContain('data-session-project="game"');
    expect(chip("s1")).toContain(">Game<");
  });
  it("says no project, as a button that opens the move list, on a session with none", () => {
    const html = chip("s2");
    expect(html).toContain("no project");
    expect(html).toContain('aria-haspopup="menu"');
    expect(html).not.toContain("data-session-project");
  });
  it("shows the owner's move at once, before the bridge's count is read", () => {
    expect(chip("s2", { moved: { s2: "kai" } })).toContain(">core<");
    expect(chip("s1", { moved: { s1: "" } })).toContain("no project");
  });
  it("draws nothing while the links are not read, or come from an older bridge", () => {
    expect(chip("s1", { stats: undefined })).toBe("");
    expect(chip("s1", { stats: { ...stats, linked: undefined } })).toBe("");
    expect(chip("s1", { projects: null })).toBe("");
  });
  it("is a closed Move button on a project's session line", () => {
    const html = renderToStaticMarkup(createElement(MoveSession, { projects, current: "game", label: "Move", onMove: () => undefined }));
    expect(html).toContain(">Move<");
    expect(html).not.toContain("role=\"menu\"");
  });
});
