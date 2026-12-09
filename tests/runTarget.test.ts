// Where a run goes (the owner, 2026-12-09: "A: hayaku order everywhere"; "A: each bridge publishes its list"; "A: per
// bridge"; "A: Claude only there"; vLLM "A: list it"): the picks resolve only from what each bridge publishes.
import { describe, expect, it } from "vitest";
import { provOf, resolve, type Bridge } from "../web/src/runTarget";

const claude = { ok: true, why: "", models: [{ name: "claude-opus-5-5", efforts: ["low", "medium", "high"] }, { name: "claude-fable-5-2", efforts: ["low", "medium"] }] };
const pc: Bridge = { name: "pc", online: true, folders: [], providers: {
  claude, local: { ok: true, why: "", models: [{ name: "qwen3:4b", efforts: ["off", "on"], server: "ollama" }, { name: "Qwen/Qwen3-8B", efforts: [], server: "vllm" }] },
  cloud: { ok: false, why: "no provider added on this box", models: [] } } };
const linux: Bridge = { name: "linux", online: false, folders: [], providers: {
  claude: { ok: false, why: "no Claude CLI on this box", models: [] },
  local: { ok: true, why: "", models: [{ name: "qwen3:14b", efforts: ["off", "on"], server: "ollama" }] },
  cloud: { ok: false, why: "no provider added on this box", models: [] } } };
const old: Bridge = { name: "old", online: true, folders: [], providers: null };

describe("run target", () => {
  it("takes the first online bridge, Claude and the owner's first picks when nothing is set", () => {
    const t = resolve([linux, pc], {}, {});
    expect([t.box, t.provider, t.model, t.effort, t.why]).toEqual(["pc", "claude", "claude-opus-5-5", "medium", ""]);
  });
  it("no Claude CLI: Claude is off and a bridge falls to its local models", () => {
    const t = resolve([linux, pc], {}, { box: "linux" });
    expect(t.provider).toBe("local");
    expect(t.why).toBe("pick a model");
    expect(resolve([linux], {}, { box: "linux", provider: "claude" }).provider).toBe("local");
  });
  it("lists vLLM models under local, with their server and no effort", () => {
    const t = resolve([pc], {}, { provider: "local", model: "Qwen/Qwen3-8B" });
    expect([t.server, t.efforts, t.why]).toEqual(["vllm", [], ""]);
  });
  it("a local model with efforts needs one picked", () => {
    expect(resolve([pc], {}, { provider: "local", model: "qwen3:4b" }).why).toBe("pick an effort");
    expect(resolve([pc], {}, { provider: "local", model: "qwen3:4b", effort: "on" }).why).toBe("");
  });
  it("each bridge's own setting fills what the place did not pick", () => {
    const prefs = { pc: { provider: "local" as const, local: { model: "qwen3:4b", effort: "off" }, claude: { model: "claude-fable-5-2", effort: "low" } } };
    const t = resolve([pc], prefs, {});
    expect([t.provider, t.model, t.effort]).toEqual(["local", "qwen3:4b", "off"]);
    const c = resolve([pc], prefs, {}, "pc", true);
    expect([c.provider, c.model, c.effort]).toEqual(["claude", "claude-fable-5-2", "low"]);
  });
  it("a model the bridge does not list is never picked", () => {
    expect(resolve([pc], {}, { model: "claude-haiku-5-5" }).model).toBe("claude-opus-5-5");
  });
  it("a place tied to a session stays on its bridge and Claude, and says why when that bridge has no Claude", () => {
    const t = resolve([pc, linux], {}, { box: "pc" }, "linux", true);
    expect([t.box, t.provider, t.model]).toEqual(["linux", "claude", ""]);
    expect(t.why).toBe("pick a model");
  });
  it("a bridge on code before the lists says Claude on but lists nothing: it counts as off, with Update as the fix", () => {
    const st1: Bridge = { name: "st1", online: true, folders: [], providers: { claude: { ok: true, why: "" }, local: { ok: false, why: "no model on this box" } } };
    const t = resolve([st1], {}, {});
    expect(t.provider).toBe("");
    expect(provOf(st1, "claude").why).toMatch(/Update/);
  });
  it("a bridge too old to publish its list offers nothing and says to restart it", () => {
    const t = resolve([old], {}, {});
    expect(t.provider).toBe("");
    expect(t.why).toBe("nothing to run on old");
  });
});
