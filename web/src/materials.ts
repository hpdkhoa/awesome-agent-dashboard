// The board's Materials list (the owner's words, 2026-11-17: "Add material section in report board, in this section only
// keep the latest version of each file/material and stories"; picks "sửa web + bridge chọn session ghi", then "Cả hai":
// "Thêm tự gom từ báo cáo; file session chưa ghi hiện nhãn 'tự gom'"). The session's list (parts.board.materials) plus the
// files the plan's reports point to (step reports and replies, the newest evidence set of each step, the plan's results);
// one entry per file family (the name without its -vN), the newest version kept. Pure: no React, no store.
// With branches (plan 765e20f1 s4; the owner, 2026-11-30: "Latest per branch.") each branch has its own list, from its own
// runs only; a file in a run's copy is of the family of the real file it was copied from.
import { branch, branchName, chosen, others } from "./branches";
import type { InboxItem, Material, PlanCopy, PlanResult, PlanStep, StepEvidence } from "./data";

export type BoardMaterial = Material & { auto?: boolean }; // auto: gathered from a report, the session did not list it

// the page's file-link rules (FileView.tsx isLocal, looksLikeFile; bridge filelinks.py file_refs)
const FENCE = /^(```|~~~).*?^\1/gms;
const LINK = /!?\[[^\]]*\]\(\s*<?([^)\s>]+)>?(?:\s+"[^"]*")?\s*\)/g;
const CODE = /(?<!`)`([^`\n]+)`(?!`)/g;
const FILE_RE = /^[\w.\-\\/:~ ]+\.(png|jpe?g|gif|webp|svg|avif|html?|pdf|md|mp4|webm|mov|txt|log|jsonl?|csv|tsv|py|ts|tsx|js|mjs|go|rs|c|h|cpp|cu|css|ya?ml|toml|ini|sh|ps1|sql|xml)(:\d+)?$/i;
const isLocal = (h: string) => !!h && !h.startsWith("#") && (/^[a-zA-Z]:[\\/]/.test(h) || h.startsWith("file:") || !/^[a-z][a-z0-9+.-]*:/i.test(h));
const looksLikeFile = (s: string) => FILE_RE.test(s) && /[\\/.]/.test(s);

export function fileRefs(text: string): string[] {
  const body = (text || "").replace(FENCE, "");
  const out: string[] = [];
  for (const m of body.matchAll(LINK)) if (isLocal(m[1]) && !out.includes(m[1])) out.push(m[1]);
  for (const m of body.matchAll(CODE)) if (looksLikeFile(m[1]) && !out.includes(m[1])) out.push(m[1]);
  return out;
}

const SEP = /[\\/]/;
const VER = /[-_. ]?v(\d+)(?=\.[^.\\/]+$|$)/i;
const isAbs = (p: string) => /^[a-zA-Z]:[\\/]/.test(p) || p.startsWith("/") || p.startsWith("\\\\");

// a full path: no file: prefix, no :line ending, a relative one read from cwd
export function fullPath(ref: string, cwd: string): string {
  let p = ref.trim().replace(/^file:\/*/i, "").replace(/:\d+$/, "");
  try { p = decodeURI(p); } catch { /* keep as written */ }
  if (!isAbs(p) && cwd) p = cwd.replace(/[\\/]+$/, "") + "\\" + p.replace(/^\.[\\/]/, "");
  return p.replace(/\//g, "\\");
}

// (family key, version): the folder and the file name without its -vN, and N (0 when none); bridge inbox.py material_family
export function family(m: { name: string; path?: string }, real: (p: string) => string = (p) => p): [string, number] {
  const parts = real(m.path ?? "").split(SEP);
  const base = parts[parts.length - 1] || m.name;
  const hit = VER.exec(base);
  const key = hit ? base.slice(0, hit.index) + base.slice(hit.index + hit[0].length) : base;
  return [parts.slice(0, -1).join("/").toLowerCase() + "|" + key.toLowerCase().trim(), hit ? Number(hit[1]) : 0];
}

const strings = (x: unknown): string[] =>
  typeof x === "string" ? [x] : Array.isArray(x) ? x.flatMap(strings) : x && typeof x === "object" ? Object.values(x).flatMap(strings) : [];

// the files the plan's reports point to, full paths, once each, oldest report first
export function gathered(cwd: string, steps: PlanStep[], evidence: StepEvidence[], asked: InboxItem[], at: (resultId?: string | null) => string = () => cwd): string[] {
  const out: string[] = [];
  const add = (ref: string, from: string) => { const p = fullPath(ref, from); if (p && !out.some((x) => x.toLowerCase() === p.toLowerCase())) out.push(p); };
  for (const sv of steps) for (const v of sv.versions ?? []) for (const t of strings([v.reply, v.report])) fileRefs(t).forEach((r) => add(r, at(v.resultId)));
  for (const e of evidence) (e.sets?.[0]?.pictures ?? []).forEach((p) => add(p, cwd));
  for (const it of [...asked].filter((x) => x.kind === "result").sort((a, b) => a.createdAt.localeCompare(b.createdAt))) {
    (it.files ?? []).forEach((f) => add(f, it.cwd || cwd));
    fileRefs(it.text).forEach((r) => add(r, it.cwd || cwd));
  }
  return out;
}

// the session's list and the gathered files, one per family: the higher vN wins; the same N: the session's entry. A
// gathered file that wins over a session entry of its family keeps the session's kind and note.
// The same N in two runs' copies: the later run's file (at.rank); the real folder's comes before any copy's.
export function boardMaterials(listed: Material[], found: string[], at?: { real: (p: string) => string; rank: (p: string) => number }): BoardMaterial[] {
  const keep = new Map<string, { n: number; m: BoardMaterial }>();
  const rank = (m: BoardMaterial) => (at ? at.rank(m.path ?? "") : 0);
  const put = (m: BoardMaterial) => {
    const [k, n] = family(m, at?.real);
    const had = keep.get(k);
    if (!had) return void keep.set(k, { n, m });
    const later = rank(m) - rank(had.m);
    if (n === had.n && later > 0) keep.set(k, { n, m: m.auto ? { ...m, kind: had.m.kind, note: had.m.note } : m });
    else if (n > had.n) keep.set(k, { n, m: m.auto && !had.m.auto ? { ...m, kind: had.m.kind, note: had.m.note } : m });
    else if (n === had.n && later === 0 && !m.auto) keep.set(k, { n, m });
  };
  listed.forEach(put);
  found.forEach((p) => put({ name: p.split(SEP).pop() || p, path: p, kind: "file", auto: true }));
  return [...keep.values()].map((x) => x.m);
}

// where a file of a run's copy is in the real folder, and which of the branch's runs made that copy (-1: not in a copy)
function copyMap(copies: PlanCopy[], order: string[]) {
  const rows = copies.flatMap((c) => (c.folders ?? []).map((f) => ({ id: c.id, copy: f.copy.replace(/\//g, "\\"), real: f.real.replace(/\//g, "\\") })))
    .sort((a, b) => b.copy.length - a.copy.length);
  const hit = (p: string) => { const x = p.replace(/\//g, "\\").toLowerCase(); return rows.find((r) => x.startsWith(r.copy.toLowerCase() + "\\")); };
  return { real: (p: string) => { const r = hit(p); return r ? r.real + p.slice(r.copy.length) : p; }, rank: (p: string) => { const r = hit(p); return r ? order.indexOf(r.id) : -1; } };
}

export type BranchMaterials = { id: string; name: string; chosen: boolean; mats: BoardMaterial[] };

// each branch's own list: the chosen branch first (the one list, on a plan with no branch), then the others, newest first
export function branchMaterials(plan: { cwd: string }, listed: Material[], steps: PlanStep[], evidence: StepEvidence[], asked: InboxItem[],
  results: PlanResult[], copies: PlanCopy[], only?: string): BranchMaterials[] { // only: the one list of a result's branch ("" the chosen one)
  const tips = others(steps, results, listed.map((m) => m.from ?? "").filter(Boolean));
  const of = (id: string): BranchMaterials => {
    const ids = id ? branch(id, steps, results) : chosen(steps, results);
    const all = !tips.length; // no branch: everything the reports point to, as before branches
    const mine = (x?: string | null) => all || !x || ids.has(x);
    const order = results.filter((r) => ids.has(r.id)).sort((a, b) => a.startedAt.localeCompare(b.startedAt)).map((r) => r.id);
    const cwd = (x?: string | null) => (x && copies.find((c) => c.id === x)?.cwd) || plan.cwd;
    const at = copyMap(copies, order);
    const said = new Set<string>();
    const own = steps.map((s) => ({ ...s, versions: (s.versions ?? []).filter((v) => mine(v.resultId)) }));
    own.forEach((s) => s.versions.forEach((v) => v.resultId && said.add(v.resultId)));
    // a run no step shows any more has its own words on its result
    const apart = all ? [] : order.filter((x) => !said.has(x)).map((x) => results.find((r) => r.id === x)!)
      .map((r) => ({ stepId: r.stepId, versions: (r.versions ?? []).map((v) => ({ ...v, resultId: r.id })) }) as unknown as PlanStep);
    const sets = evidence.map((e) => ({ ...e, sets: (e.sets ?? []).filter((s) => mine(s.resultId)) }));
    const found = gathered(plan.cwd, [...own, ...apart], sets, asked.filter((i) => mine(i.resultId)), cwd);
    const mats = listed.filter((m) => (!m.from || ids.has(m.from)) && !(m.out ?? []).some((x) => ids.has(x)));
    return { id, name: id ? branchName(id, steps, results) : "", chosen: !id, mats: boardMaterials(mats, found, at) };
  };
  return (only === undefined ? ["", ...tips] : [only]).map(of);
}
