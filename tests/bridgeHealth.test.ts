// The owner, 2026-12-01: "the bridge health now is only 1 bridge and don't know which target is, improve it for now is
// multiple bridge phase".
import { describe, expect, it } from "vitest";
import type { Box } from "../web/src/bridge";
import { dataOf, loadOf, loadTone, otherName, pinged, size, summary, wordOf } from "../web/src/bridgeHealth";
import type { HealthAnswer, HealthState } from "../web/src/Health";

const box = (name: string, more: Partial<Box> = {}): Box => ({ name, url: `https://${name}`, plugged: true, db: "local", ...more });
const ok = (machine: string, more: Partial<HealthAnswer> = {}): HealthState => ({ kind: "ok", at: 1, h: { machine, newCode: false, ...more } as HealthAnswer });
const down = (last?: HealthAnswer): HealthState => ({ kind: "down", why: "x", since: 1, last });
const list = [box("PC"), box("linux"), box("host", { db: "host", dbHost: "https://PC" }), box("old", { plugged: false })];

describe("bridge health, several bridges", () => {
  it("every plugged bridge is pinged, one on another box's database too; an unplugged one never", () => {
    expect(pinged(list).map((b) => b.name)).toEqual(["PC", "linux", "host"]);
    expect(wordOf(list[3], ok("old"))).toBe("unplugged");
    expect([wordOf(list[0]), wordOf(list[0], ok("PC")), wordOf(list[0], down())]).toEqual(["checking", "on", "down"]);
  });

  it("the summary names the bridges: on, down, checking, new code", () => {
    expect(summary(list, { PC: ok("PC", { newCode: true }), linux: down(), old: down() })).toEqual({ total: 3, on: ["PC"], down: ["linux"], checking: ["host"], newCode: ["PC"] });
  });

  it("a bridge that calls itself otherwise is told, also while it is down", () => {
    expect(otherName(list[0], ok("linux"))).toBe("linux");
    expect(otherName(list[0], down((ok("linux") as { h: HealthAnswer }).h))).toBe("linux");
    expect([otherName(list[0], ok("PC")), otherName(list[0], down()), otherName(list[0])]).toEqual(["", "", ""]);
  });

  it("says where the data is", () => {
    expect(list.slice(0, 3).map((b) => dataOf(b, list))).toEqual(["its own database", "its own database", "on another box's database: PC"]);
    expect(dataOf(box("x", { db: undefined }), list)).toBe("old bridge, update it");
  });
});

// the owner, 2026-12-09: "the field lead icon in office not showing how many bridge currently online with each color and
// name from each bridge"
describe("office field leads, one per bridge", () => {
  it("every pinged bridge with its shown name, colour and state; unplugged left out; name order", async () => {
    const { fieldLeads } = await import("../web/src/bridgeHealth");
    const { looksOf } = await import("../web/src/look");
    const boxes = [box("linux", { label: "Linux box", color: "#6cc24a" }), box("PC"), box("old", { plugged: false })];
    const leads = fieldLeads(boxes, { PC: ok("PC"), linux: down() }, looksOf(boxes));
    expect(leads.map((l) => [l.name, l.label, l.word])).toEqual([["linux", "Linux box", "down"], ["PC", "PC", "on"]]);
    expect(leads[0].colour).toBe("#6cc24a");
    expect(new Set(leads.map((l) => l.colour)).size).toBe(2);
  });

  it("the status bar's load: percent used; nothing where the bridge does not say", () => {
    const resources = { disks: [], ramGB: 2, ramTotalGB: 8, gpus: [], limits: { diskGB: 5, ramGB: 2, gpuGB: 0 }, low: [] };
    expect(loadOf({ resources, usage: { cpuPct: 12.5, cores: 8, procs: [] } })).toEqual({ cpu: 12.5, ram: 75 });
    expect(loadOf({ resources, usage: undefined })).toEqual({ cpu: undefined, ram: 75 }); // an older bridge
    expect(loadOf({ resources: { error: "x" } as never, usage: { error: "x" } })).toEqual({ cpu: undefined, ram: undefined });
    expect([74, 75, 90].map(loadTone)).toEqual(["ok", "warn", "bad"]);
    expect([0.05, 1.44, 460.4].map(size)).toEqual(["51 MB", "1.4 GB", "460 GB"]);
  });
});
