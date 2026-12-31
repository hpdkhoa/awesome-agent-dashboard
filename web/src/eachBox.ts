// What several bridges answered, put together: pure (the owner, 2026-12-01, the panels that asked only the first bridge:
// "build them all"). Usage check, session search, records search and the file picker use it.
import type { Box } from "./bridge";

export type FromBox<T> = { box: string; got?: T; error?: string };

// A list asked of every bridge: the bridges that did not answer are named, never left out in silence.
export const silent = (answers: FromBox<unknown>[]): string[] => answers.filter((a) => a.got === undefined).map((a) => `${a.box}: ${a.error}`);

// The search on one bridge ranks its own rows only (localsearch.py and records.py: reciprocal rank of meaning and words),
// so its score cannot be held against another bridge's. The rows of all bridges are ranked again the same way. RRF as there.
export const RRF = 60;
export function fuse<T extends { meaning?: number | null; words: number; exact?: boolean }>(rows: T[]): T[] {
  const rank = (sorted: T[]) => new Map(sorted.map((r, i) => [r, i]));
  const sem = rank(rows.filter((r) => r.meaning != null).sort((a, b) => b.meaning! - a.meaning!));
  const lex = rank([...rows].sort((a, b) => Number(!!b.exact) - Number(!!a.exact) || b.words - a.words || (b.meaning ?? 0) - (a.meaning ?? 0)));
  const score = (r: T) => (sem.has(r) ? 1 / (RRF + sem.get(r)! + 1) : 0) + 1 / (RRF + lex.get(r)! + 1);
  return [...rows].sort((a, b) => Number(!!b.exact) - Number(!!a.exact) || score(b) - score(a));
}

// One row per id: a record two bridges on one database both give is one record.
export function byId<T>(rows: T[], id: (r: T) => string): T[] {
  const seen = new Set<string>();
  return rows.filter((r) => !seen.has(id(r)) && !!seen.add(id(r)));
}

export type Counts = { reads?: number; writes?: number; deletes?: number };
// Every bridge counts its own calls to the one Firestore project, and the free tier is the project's: the sum is what
// is used. parts: each bridge's own share.
export function sumOf(answers: FromBox<{ today: Counts }>[], k: keyof Counts): { total: number; parts: { box: string; n: number }[] } {
  const parts = answers.flatMap((a) => (a.got ? [{ box: a.box, n: a.got.today[k] ?? 0 }] : []));
  return { total: parts.reduce((s, p) => s + p.n, 0), parts };
}

// The bridge of one machine, and only that one: another bridge's folders are never shown under this machine's name.
export function boxFor(list: Box[], machine: string): Box {
  const b = list.find((x) => x.name === machine);
  if (!b) throw new Error(`${machine} has not registered a bridge address: its files cannot be listed.`);
  if (b.plugged === false) throw new Error(`${machine} is unplugged: plug it in in the Resource manager.`);
  return b;
}
