// The avatar (avatar/fb/entry.js) reads agent data from the bridges only (plan 1c08f4c2 s8): the bridge list is all it asks
// Firestore for; a bridge that stops answering is offline at once with none of its data.
import { beforeAll, expect, it, vi } from "vitest";
import { FakeBox } from "./fakeBox";

const state = vi.hoisted(() => ({ asked: [] as string[], list: [] as Record<string, unknown>[] }));
vi.mock("firebase/app", () => ({ initializeApp: () => ({}) }));
vi.mock("firebase/auth", () => ({
  initializeAuth: () => ({ currentUser: { getIdToken: async () => "t" } }), browserSessionPersistence: {}, signOut: async () => undefined,
  onIdTokenChanged: (_a: unknown, cb: (u: unknown) => void) => cb({ email: "o@x", emailVerified: true, toJSON: () => ({}) }),
}));
vi.mock("firebase/firestore", () => ({
  getFirestore: () => ({}), collection: (_d: unknown, c: string) => { state.asked.push(c); return { c }; }, doc: (_d: unknown, c: string) => { state.asked.push(c); return {}; },
  getDocs: async () => ({ size: state.list.length, docs: state.list.map((b) => ({ id: b.name, data: () => b })) }),
  limit: () => 0, orderBy: () => 0, query: () => 0, where: () => 0, onSnapshot: () => () => undefined, setDoc: async () => undefined,
}));

const a = new FakeBox("A", "http://a"), b = new FakeBox("B", "http://b");
const wait = (ms: number) => new Promise((r) => setTimeout(r, ms));
const until = async (ok: () => boolean, ms = 6000) => { for (let t = 0; t < ms && !ok(); t += 25) await wait(25); expect(ok()).toBe(true); };
let rows: { name: string; off?: boolean; avatar?: unknown }[] = [];
let FB: any;

beforeAll(async () => {
  vi.stubGlobal("sessionStorage", { setItem: () => undefined });
  vi.stubGlobal("window", { __TAURI__: { core: { invoke: async (_c: string, x: { url: string; body: string }) => {
    const box = [a, b].find((y) => y.url === x.url)!;
    if (box.off) throw new Error("no answer");
    const r = await box.answer(JSON.parse(x.body));
    if (box.off) throw new Error("no answer");
    return JSON.stringify(r);
  } } } });
  state.list = [a.entry(), b.entry()];
  for (const x of [a, b]) {
    x.put(`machines/${x.name}`, { name: x.name, seenAt: new Date().toISOString(), avatar: { status: "done" } });
    x.put(`inbox/q-${x.name}`, { id: `q-${x.name}`, status: "open" });
  }
  await import("../avatar/fb/entry.js");
  FB = (globalThis as any).window.FB;
});

it("every plugged bridge is followed; one stops: offline at once, its data gone; Firestore is asked for the bridge list only", async () => {
  await FB.start({ apiKey: "k", ownerEmail: "o@x" }, "", () => undefined, (ms: typeof rows) => { rows = ms; }, () => undefined);
  await until(() => rows.length === 2 && rows.every((r) => r.avatar));
  expect(await FB.send("B", { id: "c1", prompt: "hi" })).toBe("box");
  expect(b.get("commands/c1")).toBeTruthy();
  expect((await FB.runState("B", "c1")).prompt).toBe("hi");
  let items: { id: string }[] = [];
  FB.needsOpen((x: typeof items) => { items = x; }, () => undefined);
  await until(() => items.length === 2);
  b.off = true;
  await until(() => rows.some((r) => r.name === "B" && r.off && !r.avatar));
  expect(rows.find((r) => r.name === "A")?.avatar).toBeTruthy();
  await until(() => items.length === 1 && items[0].id === "q-A");
  FB.needsClose();
  await expect(FB.send("C", { id: "c2" })).rejects.toThrow("not plugged in");
  expect([...new Set(state.asked)]).toEqual(["bridges"]);
  await FB.stop();
});
