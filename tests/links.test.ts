// Delete with linked records (the owner's choice, 2026-11-03): links go down only, the list is what gets deleted, and
// a deleted bridge record (a session) goes on meta/deleted so sync never writes it back.
import { beforeEach, describe, expect, it, vi } from "vitest";
import { FakeBox, fakeBridge } from "./fakeBox";

const state = vi.hoisted(() => ({ boxes: [] as never[] }));
vi.mock("../web/src/firebase", () => ({ db: {}, auth: {} }));
vi.mock("../web/src/bridge", () => fakeBridge(state as never));
const { reloadBoxes } = await import("../web/src/fs");
const { deleteRecords, linkedRecords, stopRunning } = await import("../web/src/links");
const { removeRows } = await import("../web/src/storeData");

let box: FakeBox;
beforeEach(async () => {
  box = new FakeBox("PC", "http://pc");
  state.boxes = [box] as never[];
  await reloadBoxes();
});

const put = async (p: string, d: Record<string, unknown>) => box.put(p, d);

describe("delete with linked records", () => {
  it("a session takes its runs, plans with their versions and steps, inbox items and heartbeat; a run never takes its session", async () => {
    await put("sessions/s1", { title: "work" });
    await put("liveSessions/s1", { beatAt: "x" });
    await put("commands/c1", { sessionId: "s1", prompt: "hello" });
    await put("commands/stop1", { action: "stop", target: "c1" });
    await put("commands/p1", { action: "plan", sourceSessionId: "s1" });
    await put("plans/pl1", { sessionId: "s2", title: "made from s1", source: { commandId: "p1" } });
    await put("planVersions/pl1_v1", { planId: "pl1", note: "v1" });
    await put("planSteps/pl1_s1", { planId: "pl1", stepId: "s1" });
    await put("inbox/i1", { sessionId: "s1", title: "q" });
    await put("sessions/s2", { title: "other" });

    const all = (await linkedRecords("sessions/s1")).map((x) => x.path).sort();
    expect(all).toEqual(["commands/c1", "commands/p1", "commands/stop1", "inbox/i1", "liveSessions/s1", "planSteps/pl1_s1",
      "planVersions/pl1_v1", "plans/pl1", "sessions/s1"]);
    expect((await linkedRecords("commands/c1")).map((x) => x.path).sort()).toEqual(["commands/c1", "commands/stop1"]);

    await deleteRecords(all);
    for (const p of all) expect(!!box.get(p)).toBe(false);
    expect(!!box.get("sessions/s2")).toBe(true);
    const gone = (box.get("meta/deleted")?.paths ?? {}) as Record<string, unknown>;
    expect(Object.keys(gone)).toEqual(["sessions/s1"]);
  });

  it("an inbox row takes its whole batch, answered or open; other batches stay", async () => {
    await put("inbox/b0", { batchId: "B", batchIndex: 0, status: "delivered", title: "F1" });
    await put("inbox/b1", { batchId: "B", batchIndex: 1, status: "open", title: "F2" });
    await put("inbox/b2", { batchId: "B", batchIndex: 2, status: "delivering", title: "F3" });
    await put("inbox/x0", { batchId: "X", batchIndex: 0, status: "open", title: "other" });
    expect((await linkedRecords("inbox/b1")).map((x) => x.path).sort()).toEqual(["inbox/b0", "inbox/b1", "inbox/b2"]);
    expect((await linkedRecords("inbox/x0")).map((x) => x.path)).toEqual(["inbox/x0"]);
  });

  it("marks running runs, sends them a deleting stop, and warns about a session open in the app", async () => {
    const fresh = new Date().toISOString();
    await put("sessions/app", { title: "in the app" });
    await put("liveSessions/app", { beatAt: fresh });
    await put("sessions/run", { title: "a bridge run" });
    await put("liveSessions/run", { beatAt: fresh });
    await put("commands/r1", { sessionId: "run", status: "running", machine: "PC", prompt: "work" });

    const app = await linkedRecords("sessions/app");
    expect(app.find((x) => x.path === "liveSessions/app")?.openInApp).toBe(true);
    const run = await linkedRecords("sessions/run");
    expect(run.find((x) => x.path === "liveSessions/run")?.openInApp).toBe(false);
    expect(run.find((x) => x.path === "commands/r1")?.running).toBe("PC");

    await stopRunning(run);
    const stops = [...box.docs].filter(([p, d]) => p.startsWith("commands/") && d.action === "stop").map(([, d]) => d);
    expect(stops.map((d) => [d.target, d.machine, d.deleting])).toEqual([["r1", "PC", true]]);
  });

  it("the Storage tab's bulk delete of sessions takes each session's heartbeat too", async () => {
    await put("sessions/a", { title: "a" });
    await put("liveSessions/a", { beatAt: "x" });
    await put("sessions/b", { title: "b" });
    await put("liveSessions/b", { beatAt: "x" });
    await put("liveSessions/c", { beatAt: "x" });
    await removeRows("sessions", ["sessions/a", "sessions/b"]);
    for (const p of ["sessions/a", "liveSessions/a", "sessions/b", "liveSessions/b"])
      expect(!!box.get(p)).toBe(false);
    expect(!!box.get("liveSessions/c")).toBe(true);
  });
});
