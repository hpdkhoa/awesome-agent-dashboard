// Plan 1c08f4c2 s8 (the owner, 2026-11-29): "I want the dashboard connect to bridges and show the data from these multiple
// bridge, when bridge off then just state it out, no more back up."
import { readdirSync, readFileSync } from "node:fs";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { FakeBox, fakeBridge } from "./fakeBox";

const state = vi.hoisted(() => ({ boxes: [] as never[], unplugged: new Set<string>(), cloud: 0 }));
vi.mock("../web/src/firebase", () => ({ db: {}, auth: {} }));
vi.mock("firebase/firestore", () => new Proxy({}, { get: (_t, k) => (k === "then" ? undefined : () => { state.cloud += 1; throw new Error(`Firestore ${String(k)}`); }), has: () => true }));
vi.mock("../web/src/bridge", () => fakeBridge(state as never));
const fs = await import("../web/src/fs");
const { boxStates, collection, deleteDoc, doc, getCountFromServer, getDoc, getDocs, isGone, limit, onSnapshot, orderBy, query, reloadBoxes, setDoc, updateDoc, where } = fs;
const wait = (ms: number) => new Promise((r) => setTimeout(r, ms));
const until = async (ok: () => boolean, ms = 8000) => { for (let t = 0; t < ms && !ok(); t += 25) await wait(25); expect(ok()).toBe(true); };

let a: FakeBox, b: FakeBox;
beforeEach(async () => {
  a = new FakeBox("A", "http://a");
  b = new FakeBox("B", "http://b");
  a.put("plans/p1", { id: "p1", title: "on A", updatedAt: "3" });
  a.put("plans/p3", { id: "p3", title: "on A too", updatedAt: "1" });
  b.put("plans/p2", { id: "p2", title: "on B", updatedAt: "2" });
  state.boxes = [a, b] as never[];
  state.unplugged.clear();
  state.cloud = 0;
  await reloadBoxes();
});
const plans = () => query(collection(null, "plans"), orderBy("updatedAt", "desc"));

describe("agent data from the bridges only", () => {
  it("two bridges are merged on the page; a change goes back to its bridge; no Firestore call", async () => {
    expect((await getDocs(plans())).docs.map((d) => d.id)).toEqual(["p1", "p2", "p3"]);
    expect((await getDocs(query(collection(null, "plans"), orderBy("updatedAt", "desc"), limit(2)))).docs.map((d) => d.id)).toEqual(["p1", "p2"]);
    expect((await getCountFromServer(collection(null, "plans"))).data().count).toBe(3);
    await updateDoc(doc(null, "plans", "p2"), { title: "changed" });
    expect(b.get("plans/p2")!.title).toBe("changed");
    await setDoc(doc(null, "commands", "c1"), { id: "c1", machine: "B" });
    expect([a.get("commands/c1"), b.get("commands/c1")]).toEqual([undefined, { id: "c1", machine: "B" }]);
    await setDoc(doc(null, "meta", "runs"), { permissionMode: "auto" }, { merge: true });
    expect(a.get("meta/runs")).toEqual(b.get("meta/runs"));
    await deleteDoc(doc(null, "commands", "c1"));
    expect(b.get("commands/c1")).toBeUndefined();
    expect(state.cloud).toBe(0);
  });

  it("one bridge stops: it is named as off and its records are gone; it comes back: they are back", async () => {
    const heard: string[][] = [];
    const stop = onSnapshot(plans(), (s) => heard.push(s.docs.map((d) => d.id)));
    await until(() => heard.at(-1)?.length === 3);
    b.off = true;
    await until(() => heard.at(-1)?.join() === "p1,p3");
    expect(boxStates()).toEqual([{ name: "A", url: "http://a", up: true }, { name: "B", url: "http://b", up: false }]);
    expect([isGone("plans", "p2"), isGone("plans", "p1")]).toEqual([true, false]); // a list read earlier leaves it out
    await expect(updateDoc(doc(null, "plans", "p2"), { title: "x" })).rejects.toThrow("The box B is off");
    b.off = false;
    await until(() => heard.at(-1)?.join() === "p1,p2,p3", 15000);
    expect(isGone("plans", "p2")).toBe(false);
    stop();
    expect(state.cloud).toBe(0);
  });

  it("every bridge stops: no data is shown, reads and writes say so; nothing comes from Firestore", async () => {
    const heard: number[] = [];
    const one: unknown[] = [];
    const stop = onSnapshot(plans(), (s) => heard.push(s.docs.length));
    const stop1 = onSnapshot(doc(null, "plans", "p1"), (s) => one.push(s.data()?.title));
    await until(() => heard.at(-1) === 3 && one.at(-1) === "on A");
    a.off = b.off = true;
    await until(() => heard.at(-1) === 0 && one.at(-1) === undefined);
    expect(boxStates().every((x) => !x.up)).toBe(true);
    await expect(getDocs(plans())).rejects.toThrow("Every bridge is off");
    await expect(getDoc(doc(null, "plans", "p1"))).rejects.toThrow("Every bridge is off");
    await expect(setDoc(doc(null, "commands", "c9"), { id: "c9" })).rejects.toThrow("Every bridge is off");
    expect(state.cloud).toBe(0);
    a.off = b.off = false;
    await until(() => heard.at(-1) === 3 && one.at(-1) === "on A", 15000);
    stop();
    stop1();
  });

  it("opened while every bridge is off: empty lists, not a page that loads for ever", async () => {
    a.off = b.off = true;
    const heard: number[] = [];
    const stop = onSnapshot(plans(), (s) => heard.push(s.docs.length));
    await until(() => heard.length === 1 && heard[0] === 0);
    stop();
  });

  it("no bridge plugged in: said so", async () => {
    state.unplugged = new Set(["A", "B"]);
    await reloadBoxes();
    await expect(getDocs(plans())).rejects.toThrow("No bridge is plugged in");
    expect(isGone("plans", "p1")).toBe(true); // an unplugged box's rows leave the page too
  });

  it("a burst of reads that overflows a bridge's queue does not turn it off, and every list still fills", async () => {
    b.busy = 4;
    const heard = new Map<number, number>();
    const offs: string[] = [];
    const watch = setInterval(() => boxStates().some((x) => !x.up) && offs.push("off"), 10);
    const stops = Array.from({ length: 25 }, (_, i) => onSnapshot(plans(), (s) => heard.set(i, s.docs.length)));
    await until(() => heard.size === 25 && [...heard.values()].every((n) => n === 3), 18000);
    clearInterval(watch);
    stops.forEach((f) => f());
    expect(offs).toEqual([]);
  }, 25000);

  it("one missed call does not turn a bridge off; a write is never sent twice", async () => {
    await getDocs(plans());
    b.failNext = 1;
    expect((await getDocs(plans())).docs.length).toBe(3);
    expect(boxStates().every((x) => x.up)).toBe(true);
    const sets = () => a.calls.filter((c) => c.op === "set").length;
    const before = sets();
    a.failNext = 1;
    await expect(setDoc(doc(null, "commands", "c2"), { id: "c2", machine: "A" })).rejects.toThrow("not saved");
    expect(sets()).toBe(before);
    expect(boxStates().every((x) => x.up)).toBe(true);
  });
});

describe("what may use Firestore in the page", () => {
  it("only Money, the bridge list, claims and the sign-in", () => {
    // every source file, sub folders too (web/src/office3d, plan 0fc31c73)
    const uses = (readdirSync("web/src", { recursive: true }) as string[]).map((f) => f.split(String.fromCharCode(92)).join("/")).filter((f) => /\.(ts|tsx|js)$/.test(f))
      .filter((f) => /from "firebase\/firestore"/.test(readFileSync(`web/src/${f}`, "utf8")));
    expect(uses.sort()).toEqual(["ClaimChip.tsx", "bridge.ts", "firebase.ts", "moneyData.ts", "owner.ts"]);
    const names = (f: string) => [...readFileSync(`web/src/${f}`, "utf8").matchAll(/(?:collection|doc|fbDoc)\(db, "(\w+)"/g)].map((m) => m[1]);
    expect([...new Set(names("bridge.ts"))]).toEqual(["bridges"]);
    expect([...new Set(names("owner.ts"))]).toEqual(["meta"]);
    expect(names("ClaimChip.tsx").sort()).toEqual(["boxClaims", "claims"]); // boxClaims goes through fs.ts, to its box
  });
  it("only the bridge list and the sign-in in the avatar (the rate board moved to personal-tools)", () => {
    const src = readFileSync("avatar/fb/entry.js", "utf8");
    const names = new Set([...src.matchAll(/(?:collection|doc)\(db, "(\w+)"/g)].map((m) => m[1]));
    expect([...names].sort()).toEqual(["bridges"]);
    expect([...src.matchAll(/(?:collection|doc)\(db, (\w+)\)/g)].map((m) => m[1])).toEqual([]);
  });
});
