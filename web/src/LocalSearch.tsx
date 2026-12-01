import { useState } from "react";
import { bridgePostEach } from "./FileView";
import { byId, fuse, silent, type FromBox } from "./eachBox";
import { Md } from "./Markdown";
import { Section } from "./Section";
import { dd } from "./fmt";

// Step i6 (the plan: "Ollama index of session logs; search box; daily digest"; the owner's choice, 2026-11-12: "Ollama
// on this PC"): the bridge searches every prompt of every session log with a local embedding model and keeps a digest
// per day written by a local model (bridge/agent_bridge/localsearch.py). Asked through the tunnel; nothing is stored.
// Several bridges (the owner, 2026-12-01: "build them all"): every plugged bridge searches its own logs; the hits are
// ranked together (eachBox.ts fuse), each with its box's name, and a bridge that did not answer is named.
type Hit = { session: string; score: number; meaning: number; words: number; exact: boolean; turn: number; at: string; prompt: string; project: string; turns: number; box?: string };
type Digest = { day: string; text: string; days: string[]; missing?: boolean };

const yesterday = () => {
  const d = new Date(Date.now() - 86400000);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
};

export function LocalSearch({ onPick, known }: { onPick: (id: string) => void; known: Set<string> }) {
  const [q, setQ] = useState("");
  const [hits, setHits] = useState<Hit[] | string | null>(null);
  const [off, setOff] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  async function go() {
    if (!q.trim()) return;
    setBusy(true);
    setOff([]);
    try {
      const all = await bridgePostEach<{ results: Hit[] }>("/text", { search: q });
      setOff(silent(all));
      const hits = all.flatMap((a) => (a.got?.results ?? []).map((h) => ({ ...h, box: a.box })));
      setHits(all.some((a) => a.got) ? fuse(byId(hits, (h) => h.session)) : null);
    } catch (e) {
      setHits(String((e as Error).message ?? e));
    }
    setBusy(false);
  }
  return (
    <div className="local-search">
      <input value={q} placeholder="Search all sessions (on every plugged box)" onChange={(e) => setQ(e.target.value)}
        onKeyDown={(e) => e.key === "Enter" && go()} />
      <button disabled={busy} onClick={go}>{busy ? "Searching" : "Search"}</button>
      {typeof hits === "string" && <p className="bad small">{hits}</p>}
      {off.length > 0 && <p className="bad small" data-search-off>Not searched: {off.join(" · ")}</p>}
      {Array.isArray(hits) && (
        <ul className="list hits">
          {hits.length === 0 && <li className="muted small">No match.</li>}
          {hits.map((h) => (
            <li key={h.session} className="row" onClick={() => known.has(h.session) && onPick(h.session)}
              title={known.has(h.session) ? "Open this session" : "Not in the session list (older than the list keeps)"}>
              <div className="grow">
                <div className="title">{h.prompt.split("\n")[0].slice(0, 120)}</div>
                <div className="muted small">
                  {h.box} · {h.project} · turn {h.turn} of {h.turns} · {h.at ? dd(h.at) : ""} · {h.exact ? "word for word" : `meaning ${h.meaning.toFixed(2)}`}
                  {!known.has(h.session) && <> · {h.session.slice(0, 8)}</>}
                </div>
              </div>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

export function DigestView() {
  const [day, setDay] = useState(yesterday());
  // each plugged box writes the digest of its own sessions (the owner, 2026-12-02: "Build all three")
  const [all, setAll] = useState<FromBox<Digest>[] | string | null>(null);
  const load = (d: string) =>
    bridgePostEach<Digest>("/text", { digest: d }).then(setAll, (e) => setAll(String((e as Error).message ?? e)));
  return (
    <Section id="sessions.digest" title="Daily digest" extra="one per box, written there by a local model" open={false}>
      <input type="date" value={day} onChange={(e) => setDay(e.target.value)} />{" "}
      <button onClick={() => load(day)}>Show</button>
      {typeof all === "string" && <p className="bad small">{all}</p>}
      {Array.isArray(all) && all.map(({ box, got, error }) => (
        <Section key={box} id={`sessions.digest.${box}`} title={box} extra={!got ? "no answer" : got.missing ? "none for this day" : got.day}>
          <div data-digest-box={box}>
            {!got ? (
              <p className="bad small">{error}</p>
            ) : got.missing ? (
              <p className="muted small">No digest for {got.day} yet. Days with one: {got.days.join(", ") || "none yet"}.</p>
            ) : (
              <Md text={got.text} cwd="" />
            )}
          </div>
        </Section>
      ))}
    </Section>
  );
}
