// A batch (the owner's words, 2026-11-07): your saved answers can change until the last question is saved; then all are
// sent, each with its latest answer, and the thread keeps every saved answer and question back.
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { InboxItem } from "../web/src/data";
import { FakeBox, fakeBridge } from "./fakeBox";

const state = vi.hoisted(() => ({ boxes: [] as never[] }));
vi.mock("../web/src/firebase", () => ({ db: {}, auth: {} }));
vi.mock("../web/src/bridge", () => fakeBridge(state as never));
const { reloadBoxes } = await import("../web/src/fs");
const { askBack, batchOf, saveDraft, sendBatch } = await import("../web/src/data");

let box: FakeBox;
beforeEach(async () => {
  box = new FakeBox("PC", "http://pc");
  state.boxes = [box] as never[];
  await reloadBoxes();
});

const get = async (id: string) => box.get(`inbox/${id}`) as unknown as InboxItem;
const q = (id: string, k: number) => ({ id, kind: "question", status: "open", title: id, text: "", options: [{ label: "A", detail: "" }, { label: "B", detail: "" }],
  recommended: 0, files: [], answer: null, batchId: "b1", batchIndex: k, batchSize: 2, createdAt: "x" }) as unknown as InboxItem;

describe("a batch", () => {
  it("keeps the latest saved answer, sends all once the last is saved, and keeps the thread", async () => {
    for (const x of [q("q2", 1), q("q1", 0)]) box.put(`inbox/${x.id}`, x as never);
    expect(batchOf(q("q2", 1), [q("q2", 1), q("q1", 0)]).map((i) => i.id)).toEqual(["q1", "q2"]);
    await saveDraft(await get("q1"), [await get("q1"), await get("q2")], "A", "");
    await saveDraft(await get("q1"), [await get("q1"), await get("q2")], "B", "because"); // changed: B wins
    expect((await get("q1")).status).toBe("open");
    await askBack(await get("q2"), "what is B?");
    await saveDraft(await get("q2"), [await get("q1"), await get("q2")], "", "my own answer");
    const [a, b] = [await get("q1"), await get("q2")];
    expect([a.status, a.answer?.choice, a.answer?.text]).toEqual(["answered", "B", "because"]);
    expect([b.status, b.answer?.choice, b.answer?.text]).toEqual(["answered", "", "my own answer"]);
    expect(a.thread?.map((t) => t.choice)).toEqual(["A", "B"]);
    expect(b.thread?.map((t) => t.kind)).toEqual(["ask", "answer"]);
  });

  // step i7, the owner's pick "Tap = save, go to next; Send at the end": on the phone the last save never sends
  it("phone: saving every question sends nothing until Send, then sends each latest answer", async () => {
    for (const x of [q("q1", 0), q("q2", 1)]) box.put(`inbox/${x.id}`, x as never);
    await saveDraft(await get("q1"), [await get("q1"), await get("q2")], "A", "", false);
    await expect(sendBatch([await get("q1"), await get("q2")])).rejects.toThrow("every question");
    await saveDraft(await get("q2"), [await get("q1"), await get("q2")], "B", "", false);
    await saveDraft(await get("q2"), [await get("q1"), await get("q2")], "A", "changed", false);
    expect([(await get("q1")).status, (await get("q2")).status]).toEqual(["open", "open"]);
    await sendBatch([await get("q1"), await get("q2")]);
    const [a, b] = [await get("q1"), await get("q2")];
    expect([a.status, a.answer?.choice, b.status, b.answer?.choice, b.answer?.text]).toEqual(["answered", "A", "answered", "A", "changed"]);
  });
});
