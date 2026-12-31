// hayaku avatar packs (the owner's picks, 2026-11-17: "B+file", "only pictures", "Local only"): the bridge PC keeps
// named sets of the four status pictures (bridge avatarpacks.py, POST /packs). Here the owner sees them, uploads and
// downloads .hayaku files to share, renames, deletes, and picks the one hayaku shows ("Use on hayaku"; hayaku loads it
// within 30 s). Pictures stay on the bridge PC; a .hayaku download is their backup.
// Several boxes (the owner, 2026-12-02: "Build all three", packs with a box picker): the packs of the picked box show and
// every call goes to that box. hayaku loads those of its own PC's box, else of the first (avatar/fb/entry.js packs).
import { useCallback, useEffect, useRef, useState } from "react";
import { boxes, postTo, type Box } from "./bridge";
import { dt } from "./fmt";

const STATUSES = [["in_progress", "In progress"], ["done", "Done"], ["offline", "Offline"], ["needs_you", "Needs you"]] as const;
type Pack = { id: string; name: string; created: number; updated: number; statuses: Record<string, { ext: string; size: number }> };
type List = { packs: Pack[]; current: { id: string | null; at: number } | null };

type Call = <T>(body: unknown) => Promise<T>;
const mb = (n: number) => (n / 1024 / 1024).toFixed(n < 1024 * 1024 ? 2 : 1) + " MB";

function fileB64(f: File): Promise<string> {
  return new Promise((ok, bad) => {
    const r = new FileReader();
    r.onload = () => ok(String(r.result).replace(/^data:[^,]*,/, ""));
    r.onerror = () => bad(r.error);
    r.readAsDataURL(f);
  });
}

function download(name: string, b64: string) {
  const bin = atob(b64);
  const bytes = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([bytes], { type: "application/zip" }));
  a.download = name.replace(/[\\/:*?"<>|]/g, "_") + ".hayaku";
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 5000);
}

function Card({ p, box, current, busy, act, call }: { p: Pack; box: string; current: boolean; busy: boolean; act: (op: string, p: Pack) => void; call: Call }) {
  const [pics, setPics] = useState<Record<string, string> | null>(null);
  const [err, setErr] = useState("");
  useEffect(() => {
    let live = true;
    call<{ pictures: Record<string, string> }>({ op: "pictures", id: p.id })
      .then((r) => live && setPics(r.pictures), (e) => live && setErr(String(e.message ?? e)));
    return () => { live = false; };
  }, [p.id, p.updated, call]);
  const size = Object.values(p.statuses).reduce((a, s) => a + s.size, 0);
  return (
    <div className={current ? "pack on" : "pack"}>
      <div className="pack-head">
        <b>{p.name}</b>
        {current && <span className="chip on primary">On hayaku of {box}</span>}
        <span className="small muted">{Object.keys(p.statuses).length} of 4 pictures · {mb(size)} · {dt(p.updated * 1000)}</span>
      </div>
      <div className="pack-pics">
        {STATUSES.map(([k, label]) => (
          <figure key={k}>
            {p.statuses[k] ? (pics?.[k] ? <img src={pics[k]} alt={label} /> : <div className="pack-empty" aria-busy={!err}>{err ? "!" : "loading"}</div>)
              : <div className="pack-empty" title="no picture: hayaku shows its robot">robot</div>}
            <figcaption className="small">{label}</figcaption>
          </figure>
        ))}
      </div>
      {err && <p className="small bad">{err}</p>}
      <div className="pack-acts">
        <button className={current ? "chip" : "chip primary"} disabled={busy || current} onClick={() => act("select", p)}>Use on hayaku of {box}</button>
        <button className="chip" disabled={busy} onClick={() => act("get", p)}>Download .hayaku</button>
        <button className="chip" disabled={busy} onClick={() => act("rename", p)}>Rename</button>
        <button className="chip danger" disabled={busy} onClick={() => act("delete", p)}>Delete</button>
      </div>
    </div>
  );
}

const PICK = "aad.packs.pick";
export function AvatarPacks() {
  const [all, setAll] = useState<Box[] | null>(null);
  const [picked, setPicked] = useState<string | null>(() => { try { return localStorage.getItem(PICK); } catch { return null; } });
  useEffect(() => { boxes().then(setAll, () => setAll([])); }, []);
  const box = all?.find((b) => b.name === picked) ?? all?.[0];
  const pick = (name: string) => {
    setPicked(name);
    try { localStorage.setItem(PICK, name); } catch { /* private window: picked until the page is loaded again */ }
  };
  if (!all) return <p className="small muted">Loading</p>;
  if (!box) return <p className="small muted">No bridge that keeps packs is plugged in: plug one in in the Resource manager.</p>;
  return (
    <>
      <div className="bridge-picks" role="group" aria-label="Box of the packs">
        {all.map((b) => (
          <button key={b.name} className={b.name === box.name ? "chip on" : "chip"} aria-pressed={b.name === box.name} data-packs-box={b.name} onClick={() => pick(b.name)}>{b.name}</button>
        ))}
      </div>
      <BoxPacks key={box.url} box={box} />
    </>
  );
}

function BoxPacks({ box }: { box: Box }) {
  const call = useCallback<Call>((body) => postTo(box.url, "/packs", body), [box.url]);
  const [list, setList] = useState<List | null>(null);
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);
  const file = useRef<HTMLInputElement>(null);
  const load = () => call<List>({ op: "list" }).then(setList, (e) => setMsg(String(e.message ?? e)));
  useEffect(() => { void load(); }, []);

  const run = async (what: string, f: () => Promise<unknown>) => {
    setBusy(true);
    setMsg("");
    try {
      await f();
      setMsg(what);
      await load();
    } catch (e) {
      setMsg(String((e as Error).message ?? e));
    } finally {
      setBusy(false);
    }
  };
  const act = (op: string, p: Pack) => {
    if (op === "select") void run(`hayaku of ${box.name} shows "${p.name}" within 30 s.`, () => call({ op: "select", id: p.id }));
    if (op === "get") void run(`Downloaded ${p.name}.hayaku.`, async () => download(p.name, (await call<{ zip: string }>({ op: "get", id: p.id })).zip));
    if (op === "rename") {
      const name = prompt("New name", p.name)?.trim();
      if (name && name !== p.name) void run(`Renamed to ${name}.`, () => call({ op: "rename", id: p.id, name }));
    }
    if (op === "delete" && confirm(`Delete the pack "${p.name}" on ${box.name}? Its pictures leave ${box.name} (download it first to keep a copy).`))
      void run(`Deleted ${p.name}.`, () => call({ op: "delete", id: p.id }));
  };
  const upload = (f?: File) => {
    if (file.current) file.current.value = "";
    if (!f) return;
    if (f.size > 80 * 1024 * 1024) return setMsg(`${f.name} is ${mb(f.size)}: a pack is 80 MB at most.`);
    void run(`Added ${f.name} on ${box.name}.`, async () => call({ op: "put", zip: await fileB64(f) }));
  };
  const cur = list?.current?.id ?? null;

  return (
    <>
      <p className="small muted guide">These packs live on {box.name} (pictures only, never on Firestore). hayaku loads the packs of its own PC's box, else of the first box. Share one as a .hayaku file; hayaku also saves its current pictures as a pack from its Avatar menu.</p>
      <div className="pack-acts">
        <button className="chip primary" disabled={busy} onClick={() => file.current?.click()}>Upload .hayaku to {box.name}</button>
        <input ref={file} type="file" accept=".hayaku,application/zip" hidden onChange={(e) => upload(e.target.files?.[0])} />
        <button className="chip" disabled={busy || !cur} onClick={() => void run(`hayaku of ${box.name} keeps its own pictures from now.`, () => call({ op: "select", id: null }))}>Stop following a pack</button>
        <button className="chip" disabled={busy} onClick={() => void load()}>Refresh</button>
      </div>
      {msg && <p className="small">{msg}</p>}
      {!list ? <p className="small muted">Loading</p>
        : !list.packs.length ? <p className="small muted">No pack yet.<span className="guide"> Upload a .hayaku file, or use hayaku's Avatar › Save current as pack.</span></p>
        : list.packs.map((p) => <Card key={p.id} p={p} box={box.name} call={call} current={p.id === cur} busy={busy} act={act} />)}
    </>
  );
}
