// The owner, 2026-12-01: "the bridge health now is only 1 bridge and don't know which target is, improve it for now is
// multiple bridge phase".
import { describe, expect, it } from "vitest";
import type { Box } from "../web/src/bridge";
import { dataOf, otherName, pickOf, pinged, summary, wordOf } from "../web/src/bridgeHealth";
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

  it("shows the picked bridge; else the first that is down; else the first plugged", () => {
    expect(pickOf(list, { linux: down() }, "PC")?.name).toBe("PC");
    expect(pickOf(list, { linux: down() }, "removed")?.name).toBe("linux");
    expect(pickOf([list[3], list[0]], {}, null)?.name).toBe("PC");
    expect(pickOf(list, {}, "old")?.name).toBe("old");
    expect(pickOf([], {}, "PC")).toBeUndefined();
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
