// A bridge's data API in memory (bridge/agent_bridge/dataapi.py), for the page's tests: find, get, set, update, delete,
// batch, many (gets), count, seq, changes. off = it does not answer.
export type Docs = Map<string, Record<string, unknown>>;

const at = (d: Record<string, unknown>, path: string) => path.split(".").reduce<unknown>((c, k) => (c as Record<string, unknown> | undefined)?.[k], d);
const merge = (a: Record<string, unknown>, b: Record<string, unknown>): Record<string, unknown> => {
  const out = { ...a };
  for (const [k, v] of Object.entries(b)) out[k] = v && typeof v === "object" && !Array.isArray(v) && out[k] && typeof out[k] === "object" ? merge(out[k] as never, v as never) : v;
  return out;
};

// the bridge's pick (dataapi.py picked): only the named fields; a name that crosses a list takes the field from every item
function take(src: any, parts: string[], dst: any) {
  const k = parts[0];
  if (!src || typeof src !== "object" || Array.isArray(src) || !(k in src)) return;
  const v = src[k];
  if (parts.length === 1) dst[k] = v;
  else if (Array.isArray(v)) { dst[k] ??= v.map(() => ({})); v.forEach((x, i) => take(x, parts.slice(1), dst[k][i])); }
  else if (v && typeof v === "object") take(v, parts.slice(1), (dst[k] ??= {}));
}
function slim(d: Record<string, unknown> | null, pick?: string[]) {
  if (!d || !pick) return d;
  const out = {};
  for (const p of pick) take(d, p.split("."), out);
  return out;
}
export class FakeBox {
  docs: Docs = new Map();
  log: { path: string; coll: string }[] = [];
  off = false;
  calls: { op: string }[] = [];
  busy = 0; // above 0: this many calls at a time, the rest refused (a short connection queue)
  inFlight = 0;
  failNext = 0; // this many calls get no answer, then it answers again
  constructor(public name: string, public url: string) {}
  entry = (extra: Record<string, unknown> = {}) => ({ name: this.name, url: this.url, db: "local", plugged: true, ...extra }) as never;
  put(path: string, data: Record<string, unknown>) {
    this.docs.set(path, data);
    this.log.push({ path, coll: path.split("/")[0] });
  }
  get = (path: string) => this.docs.get(path);

  one(b: Record<string, any>): Record<string, unknown> {
    if (b.op === "set") return this.put(b.path, b.merge ? merge(this.docs.get(b.path) ?? {}, b.data) : b.data), { ok: true };
    if (b.op === "update") {
      if (!this.docs.has(b.path)) return { ok: false };
      return this.put(b.path, { ...this.docs.get(b.path), ...b.fields }), { ok: true };
    }
    if (b.op === "delete") {
      const had = this.docs.delete(b.path);
      this.log.push({ path: b.path, coll: b.path.split("/")[0] });
      return { ok: had };
    }
    throw new Error(`op ${b.op}`);
  }
  async answer(b: Record<string, any>): Promise<unknown> {
    this.calls.push({ op: b.op });
    if (b.op === "batch") return b.writes.forEach((w: Record<string, unknown>) => this.one(w)), { ok: true };
    if (b.op === "get") return { doc: slim(this.docs.get(b.path) ?? null, b.pick) };
    if (b.op === "many") return { results: b.calls.slice(0, 40).map((c: Record<string, any>) => ({ doc: slim(this.docs.get(c.path) ?? null, c.pick) })) };
    if (b.op === "count") return { count: [...this.docs.keys()].filter((p) => p.startsWith(b.coll + "/")).length };
    if (b.op === "seq") return { seq: this.log.length };
    if (b.op === "changes") {
      for (let i = 0; i < 40 && this.log.length <= b.since && !this.off; i++) await new Promise((r) => setTimeout(r, 25));
      return { seq: this.log.length, changes: this.log.slice(b.since) };
    }
    if (b.op === "find") {
      let rows = [...this.docs].filter(([p]) => p.startsWith(b.coll + "/")).map(([p, data]) => ({ id: p.split("/")[1], data }));
      for (const [f, op, v] of b.filters ?? [])
        rows = rows.filter((r) => {
          const x = at(r.data, f) as never;
          return op === "==" ? x === v : op === "in" ? (v as unknown[]).includes(x) : op === ">=" ? x >= v : op === "array-contains" ? ((x as unknown[]) ?? []).includes(v) : true;
        });
      if (b.order) {
        rows = rows.filter((r) => at(r.data, b.order) !== undefined);
        rows.sort((x, y) => String(at(x.data, b.order)).localeCompare(String(at(y.data, b.order))) * (b.desc ? -1 : 1));
      }
      if (b.after) rows = rows.filter((r) => (b.desc ? String(at(r.data, b.order)) < String(b.after[0]) : String(at(r.data, b.order)) > String(b.after[0])));
      return { docs: (b.limit ? rows.slice(0, b.limit) : rows).map((r) => ({ id: r.id, data: slim(r.data, b.pick) })) };
    }
    return this.one(b);
  }
}

export class FakeBridgeDown extends Error {}
// What web/src/bridge.ts gives fs.ts, over these boxes.
export function fakeBridge(state: { boxes: FakeBox[]; unplugged?: Set<string> }) {
  return {
    BridgeDown: FakeBridgeDown,
    boxes: async () => state.boxes.filter((b) => !state.unplugged?.has(b.name)).map((b) => b.entry()),
    postTo: async (url: string, _path: string, body: Record<string, unknown>) => {
      const b = state.boxes.find((x) => x.url === url);
      if (!b || b.off) throw new FakeBridgeDown("off");
      if (b.busy > 0 && b.inFlight >= b.busy) throw new FakeBridgeDown("refused: queue full");
      if (b.failNext > 0) {
        b.failNext -= 1;
        throw new FakeBridgeDown("dropped");
      }
      b.inFlight += 1;
      await new Promise((r) => setTimeout(r, b.busy ? 20 : 0));
      const r = await b.answer(body).finally(() => { b.inFlight -= 1; });
      if (b.off) throw new FakeBridgeDown("off");
      return JSON.parse(JSON.stringify(r));
    },
    bridgePost: async () => ({}), bridgePostAny: async () => ({ answer: {}, url: "" }), filesUrl: async () => null, registry: async () => [], setPlugged: async () => [], setLook: async () => [],
  };
}
