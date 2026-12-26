// The rows, the target line and the run of a code typed in the Ctrl + Space box (codes.ts; the owner's idea,
// 2026-12-21). It is drawn only while a code is typed, so its lists are read only then.
// The owner asked: "answer me how these commands can target and let user know which is their target?". The answer built
// here: the rows under the box are the possible targets, the marked row is the target, Up and Down change it, "@word"
// narrows the rows, and one line under the box says in words what Enter will do before it is pressed.
import { forwardRef, useEffect, useImperativeHandle, useLayoutEffect, useRef, useState, type KeyboardEvent } from "react";
import { CODES, HELP_KEYS, PAST_MAX, atKey, byAt, fzf, ghost as ghostOf, keepFolder, lastFolder, newestPast, optionPick, hashPicks, parse, pastId } from "./codes";
import {
  batchOf, localRun, saveCodePast, saveDraft, sendMessage, startRun, useCodePast, useCodePlans, useCodeProjects, useCodeSessions,
  useProjectSettings, useRunPrefs, type InboxItem, type Plan, type Run, type Session,
} from "./data";
import { bridgePostEach } from "./bridge";
import type { FromBox } from "./eachBox";
import { ago, dt } from "./fmt";
import { limitFacts, limitRows, type ClaudeUsage, type Tone } from "./limits";
import { isPlainTab, markJump, nextAt, ranked } from "./keyNav";
import { Md } from "./Markdown";
import { defaultOf } from "./projectData";
import { planPrompt } from "./Runs";
import { folderShort, resolve, shortModel, useBridges } from "./runTarget";
import { useReport } from "./reportData";
import { rpFacts, rpRows, telRows } from "./telemetry";
import { isPersonal } from "./views";

// what the page gives a code to work on, and the ways it opens things (Dashboard.tsx)
export type CodeCtx = {
  inbox: InboxItem[]; waits: (i: InboxItem) => boolean;
  sessions: Session[]; runs: Run[];
  current?: Session; // the session shown in the body now (the Sessions tab is open)
  openSession: (s: Session) => void; openPlan: (p: Plan) => void; openProject: (id: string) => void;
  openItem: (id: string) => void; openRuns: () => void; openReport: () => void;
  note: (text: string, open?: () => void) => void; // the line that confirms where a code went, with a way to open it
};
export type CodeHandle = { key: (e: KeyboardEvent) => boolean };

type Row = { id: string; label: string; sub?: string; tag?: string; fill?: string; dim?: boolean; value?: string; pct?: number; tone?: Tone };
type Said = { text: string; bad?: boolean; preview?: string; cwd?: string };
type Done = { fill?: string; note?: string; open?: () => void; error?: string; stay?: boolean }; // stay: the box stays open (/u reads again)
type Shown = {
  key: string; // the mark stays on its row while this stays the same
  rows: Row[]; start: number; // the row marked first; -1 none
  say: (row?: Row) => Said; // the target line for the marked row
  enter: (row?: Row) => Done | Promise<Done>;
  pick: boolean; // a press on a row runs it (a list to pick from); else a press only marks the target
  reading?: boolean;
};

const lastPart = (path: string) => path.split(/[\\/]/).filter(Boolean).pop() ?? path;
const firstLine = (s: string) => s.trim().split("\n")[0] ?? "";
const dedupe = <T extends { id: string }>(rows: T[]) => rows.filter((r, i) => rows.findIndex((x) => x.id === r.id) === i);

export const CodePane = forwardRef<CodeHandle, {
  q: string; setQ: (v: string) => void; close: () => void; refocus: () => void; ctx: CodeCtx;
  onState: (s: { ghost: string; active: string }) => void;
}>(function CodePane({ q, setQ, close, refocus, ctx, onState }, ref) {
  const parsed = parse(q);
  const past = useCodePast(PAST_MAX);
  const pastRows = newestPast(past ?? []);
  // "!!" runs the last command again, so it needs what that command needs
  const real = parsed?.mode === "bang" ? parse(pastRows[0]?.text ?? "") : parsed;
  const need = real?.mode === "code" ? real.code : null;
  const bridges = useBridges();
  const prefs = useRunPrefs();
  const projectSettings = useProjectSettings();
  const projects = useCodeProjects(need === "o" || need === "p" || need === "r");
  const plans = useCodePlans(need === "o");
  const newest = useCodeSessions(need === "o" || need === "s", 50);
  const [mark, setMark] = useState<{ key: string; id: string } | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const list = useRef<HTMLDivElement>(null);
  useEffect(() => setError(""), [q]);
  // /u: the plan limits of every plugged box, read when the code is typed and again on each Enter; nothing is stored
  const [limits, setLimits] = useState<FromBox<ClaudeUsage>[] | string | null>(null);
  const [readNo, setReadNo] = useState(0);
  useEffect(() => {
    if (need !== "u") return;
    let on = true;
    setLimits(null);
    bridgePostEach<ClaudeUsage>("/usage", { what: "claude" }).then((a) => { if (on) setLimits(a); }, (e) => { if (on) setLimits(String((e as Error).message ?? e)); });
    return () => { on = false; };
  }, [need === "u", readNo]);

  // /rp: the runs of the last 14 days, read only while the code is typed; nothing is stored
  const rp = useReport(need === "rp", 14);

  const save = (text: string, target: string) => void saveCodePast(pastId(text), text, target).catch(() => undefined);
  const sessions = () => dedupe([...ctx.sessions, ...(newest ?? [])]).sort((a, b) => (a.lastAt < b.lastAt ? 1 : a.lastAt > b.lastAt ? -1 : 0));
  const stateOf = (s: Session) =>
    ctx.runs.some((r) => r.sessionId === s.id && r.status === "running") ? "running"
    : ctx.inbox.some((i) => i.sessionId === s.id && ctx.waits(i)) ? "waiting for you" : "idle";
  const nameOf = (s: Session) => s.title || firstLine(s.firstPrompt) || s.id;
  const pastRow = (h: (typeof pastRows)[number]): Row => ({ id: `past-${h.id}`, label: h.text, sub: `${h.target} · ${ago(h.at)}`, tag: "history", fill: h.text });

  function build(text: string, again = false): Shown {
    const p = parse(text);
    const none = (key: string, said: Said, reading = false): Shown => ({ key, rows: [], start: -1, say: () => said, enter: () => ({ error: said.text }), pick: false, reading });
    if (!p) return none("none", { text: "not a code" });

    if (p.mode === "bang") {
      if (past === null) return none("bang", { text: "reading the history" }, true);
      const last = pastRows[0];
      if (!last || again) return none("bang", { text: "no command in the history yet", bad: true });
      const v = build(last.text, true);
      return { ...v, key: "!!" + v.key, say: (row) => { const s = v.say(row); return { ...s, text: `runs again: ${last.text} · ${s.text}`, preview: ["Runs again: `" + last.text + "`", s.preview].filter(Boolean).join("\n\n") }; } };
    }

    // "/?": every code with an example, then what is typed or pressed and is not a code. The owner, 2026-12-21:
    // "/? does nothing now" (it drew the same rows as "/", so nothing changed on the screen).
    if (p.mode === "code" && p.code === "?") {
      const rows: Row[] = CODES.filter((c) => c.code !== "?").map((c) => ({ id: `code-${c.code}`, label: c.use, sub: `${c.does} · example: ${c.eg}`, tag: "code", fill: c.args ? `/${c.code} ` : `/${c.code}` }));
      const keys: Row[] = HELP_KEYS.map(([k, d], i) => ({ id: `key-${i}`, label: k, sub: d, tag: "key", fill: k === "!!" ? "!!" : undefined }));
      const all = [...rows, ...keys];
      return {
        key: "help", rows: all, start: 0, pick: true,
        say: (row) => ({ text: `help: ${rows.length} codes, then ${keys.length} keys · ` + (row?.fill !== undefined ? `Enter puts ${row.fill.trim()} in the box` : `${row?.label ?? ""}: a key, nothing to put in the box`) }),
        enter: (row) => (row?.fill !== undefined ? { fill: row.fill } : { error: "A key, not a code: nothing to put in the box." }),
      };
    }

    // "/", "/x" before its space: the codes, then the last commands that start the same way
    if (p.mode === "list") {
      const typed = p.typed.toLowerCase();
      const codes: Row[] = CODES.filter((c) => c.code.startsWith(typed)).map((c) => ({ id: `code-${c.code}`, label: c.use, sub: c.does, fill: c.args ? `/${c.code} ` : `/${c.code}` }));
      const olds = pastRows.filter((h) => h.text.toLowerCase().startsWith("/" + typed)).slice(0, 10).map(pastRow);
      const rows = [...codes, ...olds];
      return {
        key: `list|${typed}`, rows, start: rows.length ? 0 : -1, pick: true, reading: past === null,
        say: (row) => !row ? { text: `no code named /${typed}; /? lists every code`, bad: true }
          : row.id.startsWith("past-") ? { text: `puts in the box: ${row.label}` }
          : row.id === "code-?" ? { text: "opens the help: every code with an example, and the keys" }
          : { text: `${row.sub} (Enter puts it in the box)` },
        enter: (row) => {
          if (!row) return { error: `No code named /${typed}.` };
          return { fill: row.fill };
        },
      };
    }

    // "/u": the Claude plan limits as rows in the box (the owner's pick, 2026-12-21: "A. Rows in the box")
    if (p.code === "u") {
      if (limits === null) return none("u", { text: "reading the plan limits" }, true);
      if (typeof limits === "string") return { ...none("u", { text: limits, bad: true }), enter: () => { setReadNo((n) => n + 1); return { stay: true }; } };
      const rows: Row[] = limitRows(limits, dt);
      const facts = limitFacts(limits, dt);
      return {
        key: "u", rows, start: rows.length ? 0 : -1, pick: true,
        say: () => ({ text: "", preview: facts ? `${facts}
- Enter reads again` : undefined }),
        enter: () => { setReadNo((n) => n + 1); return { stay: true }; },
      };
    }

    // "/rp": the report as rows in the box, like /u (the owner, 2026-12-23: "the /rp will report this too"; the preview
    // he picked: "A. Build both as shown, push"); Enter opens the Report tab
    if (p.code === "rp") {
      if (rp.error && !rp.runs) return none("rp", { text: rp.error, bad: true });
      if (rp.runs === null) return none("rp", { text: "reading the runs of the last 14 days" }, true);
      const all = telRows(rp.runs, () => "");
      const rows: Row[] = rpRows(all);
      return {
        key: "rp", rows, start: 0, pick: true,
        say: () => ({ text: "", preview: rpFacts(all) }),
        enter: () => { ctx.openReport(); return {}; },
      };
    }

    if (p.code === "h") {
      const rows = pastRows.filter((h) => fzf(`${h.text} ${h.target}`, p.rest)).map(pastRow);
      return {
        key: `h|${p.rest}`, rows, start: rows.length ? 0 : -1, pick: true, reading: past === null,
        say: (row) => row ? { text: `puts in the box: ${row.label}` }
          : past === null ? { text: "reading the history" }
          : { text: pastRows.length ? "no command in the history holds these words" : "no command in the history yet", bad: true },
        enter: (row) => (row ? { fill: row.fill } : { error: "No command to take." }),
      };
    }

    if (p.code === "r" || p.code === "p") {
      const plan = p.code === "p", what = plan ? "plan" : "session";
      const t = resolve(bridges, prefs?.boxes ?? {}, {}, "", plan);
      const local = t.provider === "local";
      const folders = local ? [] : t.bridge?.folders ?? [];
      const lf = lastFolder();
      // no @: the last folder a start used comes first (the owner's pick B)
      const ordered = p.at === null ? [...folders].sort((a, b) => Number(b.path === lf) - Number(a.path === lf)) : folders;
      const named = byAt(ordered, p.at ?? "", (f) => [folderShort(f), lastPart(f.path)]);
      const rows: Row[] = named.map(({ row: f, hit }) => ({ id: `f-${f.path}`, label: folderShort(f), sub: f.path, dim: !hit, tag: f.path === lf ? "last used" : undefined, fill: `/${p.code} @${atKey(folderShort(f))} ${p.rest}` }));
      const withRun = `${t.box} · ${shortModel(t.model)}${t.effort ? ` · ${t.effort}` : ""}`;
      // /r #project: the projects the new free session asks (codes.ts hashPicks); /p keeps its # as prompt text
      const ask = plan || local ? { ids: [] as string[], unknown: [] as string[], rest: p.rest } : hashPicks(p.rest, projects ?? []);
      const askNames = ask.ids.map((id) => projects?.find((x) => x.id === id)?.name ?? id);
      const askSay = ask.unknown.length ? ` · no project named #${ask.unknown[0]}` : askNames.length ? ` · asks ${askNames.join(", ")}` : "";
      return {
        key: `${p.code}|${p.at ?? ""}`, rows, start: named[0]?.hit ? 0 : -1, pick: false, reading: !plan && !local && /^\s*#/.test(p.rest) && projects === null,
        say: (row) => t.why ? { text: `cannot start: ${t.why}`, bad: true }
          : local ? { text: `starts a local model run · ${withRun}`, preview: `Local model run · ${withRun}` }
          : !row ? { text: p.at ? `no work folder named @${p.at} on ${t.box}` : `no work folder on ${t.box}`, bad: true }
          : { text: `starts a ${what} in ${row.label} · ${withRun}${askSay}`, bad: !!ask.unknown.length,
              preview: `Starts a ${what} · ${withRun}\n\nFolder: \`${row.sub}\`` + (askNames.length ? `\n\nAsks projects: ${askNames.join(", ")}` : "") + (ask.rest.trim() ? `\n\nPrompt:\n\n${ask.rest.trim()}` : "") },
        enter: async (row) => {
          const prompt = ask.rest.trim();
          if (t.why) return { error: t.why };
          if (!plan && !local && /^\s*#/.test(p.rest) && projects === null) return { error: "Reading the projects; press Enter again." };
          if (ask.unknown.length) return { error: `No project named #${ask.unknown[0]}.` };
          if (!prompt) return { error: `Write the prompt after /${p.code}.` };
          if (local) {
            await localRun(t.box, t.model, prompt, [], t.server, t.effort);
            save(`/${p.code} ${prompt}`, `local run on ${t.box}`);
            return { note: `Started a local run on ${t.box}`, open: ctx.openRuns };
          }
          if (!row) return { error: p.at ? `No work folder named @${p.at} on ${t.box}.` : `No work folder on ${t.box}.` };
          const path = row.id.slice(2);
          await startRun(t.box, path, plan ? planPrompt(prompt) : prompt, { model: t.model, effort: t.effort }, true, false,
            plan && projects?.length ? { project: defaultOf(projectSettings, projects) } : ask.ids.length ? { askProjects: ask.ids } : undefined);
          keepFolder(path);
          save(`/${p.code} @${atKey(row.label)} ${ask.ids.map((id) => `#${id} `).join("")}${prompt}`, `${what} in ${row.label}`);
          return { note: `Started a ${what} in ${row.label}`, open: ctx.openRuns };
        },
      };
    }

    if (p.code === "a") {
      const qs = ctx.inbox.filter((i) => i.kind === "question" && ctx.waits(i) && !i.withdrawn).sort((a, b) => a.createdAt.localeCompare(b.createdAt)); // oldest first
      const nameQ = (i: InboxItem) => i.title || firstLine(i.text) || i.id;
      const named = byAt(qs, p.at ?? "", (i) => [i.id, nameQ(i), i.workType, lastPart(i.cwd)]);
      const rows: Row[] = named.map(({ row: i, hit }) => ({
        id: `q-${i.id}`, label: nameQ(i), dim: !hit, fill: `/a @${i.id.slice(0, 6)} ${p.rest}`,
        sub: `${i.workType} · asked ${ago(i.createdAt)}${i.options.length ? ` · ${i.options.length} options` : ""}`,
      }));
      const itemOf = (row?: Row) => qs.find((i) => `q-${i.id}` === row?.id);
      const leftOf = (i: InboxItem) => batchOf(i, ctx.inbox).filter((x) => x.status === "open" && !x.draft && x.id !== i.id).length;
      return {
        key: `a|${p.at ?? ""}`, rows, start: named[0]?.hit ? 0 : -1, pick: false,
        say: (row) => {
          const i = itemOf(row);
          if (!i) return { text: qs.length ? `no waiting question named @${p.at}` : "no question is waiting", bad: true };
          const o = optionPick(p.rest, i.options, !!i.multi), left = leftOf(i);
          const opts = i.options.map((x, k) => `${k + 1}. **${x.label}**${i.recommended === k ? " (recommended)" : ""}${x.detail ? `: ${x.detail}` : ""}`).join("\n");
          return {
            text: `answers: "${nameQ(i)}" · ${i.workType} · asked ${ago(i.createdAt)}`
              + (o && "labels" in o ? ` · picks ${o.labels.join(", ")}` : o ? ` · ${o.error}` : "")
              + (left && !(o && "error" in o) ? ` · saved now, sent when ${left === 1 ? "the other question" : `the other ${left} questions`} of its batch ${left === 1 ? "is" : "are"} answered` : ""),
            bad: !!o && "error" in o, cwd: i.cwd,
            preview: [
              o && "labels" in o ? `Picks: **${o.labels.join(", ")}**` : "",
              left && !(o && "error" in o) ? `Saved now, sent when ${left === 1 ? "the other question" : `the other ${left} questions`} of its batch ${left === 1 ? "is" : "are"} answered.` : "",
              i.text, opts,
            ].filter(Boolean).join("\n\n"),
          };
        },
        enter: async (row) => {
          const i = itemOf(row);
          if (!i) return { error: qs.length ? `No waiting question named @${p.at}.` : "No question is waiting." };
          if (!p.rest.trim()) return { error: "Write the answer or an option number after /a." };
          const o = optionPick(p.rest, i.options, !!i.multi);
          if (o && "error" in o) return { error: o.error };
          const left = leftOf(i);
          await saveDraft(i, batchOf(i, ctx.inbox), o ? o.labels.join(", ") : "", o ? "" : p.rest.trim());
          save(`/a @${i.id.slice(0, 6)} ${p.rest.trim()}`, `question "${nameQ(i)}"`);
          return { note: left ? `Answer saved: "${nameQ(i)}" (${left} more in its batch before it is sent)` : `Answered: "${nameQ(i)}"`, open: () => ctx.openItem(i.reviewId ?? i.id) };
        },
      };
    }

    if (p.code === "s") {
      const all = sessions();
      // no @: the session open in the body first, then the running ones, then the newest
      const weight = (s: Session) => (s.id === ctx.current?.id ? 0 : stateOf(s) === "running" ? 1 : 2);
      const ordered = p.at === null ? [...all].sort((a, b) => weight(a) - weight(b)) : all;
      const named = byAt(ordered, p.at ?? "", (s) => [s.id, nameOf(s), s.workType, lastPart(s.cwd)]);
      const rows: Row[] = named.map(({ row: s, hit }) => ({
        id: `s-${s.id}`, label: nameOf(s), dim: !hit, tag: s.id === ctx.current?.id ? "open now" : undefined,
        sub: `${s.workType} · ${stateOf(s)} · ${ago(s.lastAt)}`, fill: `/s @${s.id.slice(0, 6)} ${p.rest}`,
      }));
      const sOf = (row?: Row) => all.find((s) => `s-${s.id}` === row?.id);
      return {
        key: `s|${p.at ?? ""}`, rows, start: named[0]?.hit ? 0 : -1, pick: false, reading: newest === null,
        say: (row) => {
          const s = sOf(row);
          if (!s && newest === null) return { text: "reading the sessions" };
          if (!s) return { text: all.length ? `no session named @${p.at}` : "no session to send to", bad: true };
          return { text: `sends to: "${nameOf(s)}" · ${s.workType} · ${stateOf(s)}`, preview: s.lastReply ? `Its last reply:

${s.lastReply}` : s.lastPrompt ? `Your last message to it:

${s.lastPrompt}` : undefined, cwd: s.cwd };
        },
        enter: async (row) => {
          const s = sOf(row);
          if (!s) return { error: all.length ? `No session named @${p.at}.` : "No session to send to." };
          if (!p.rest.trim()) return { error: "Write the message after /s." };
          await sendMessage(s.machine, s.id, s.cwd, p.rest.trim(), undefined, isPersonal(s) ? { personal: true } : undefined);
          save(`/s @${s.id.slice(0, 6)} ${p.rest.trim()}`, `session "${nameOf(s)}"`);
          return { note: `Sent to: "${nameOf(s)}"`, open: () => ctx.openSession(s) };
        },
      };
    }

    // /o: projects, plans and sessions by name
    type Thing = { id: string; kind: "project" | "plan" | "session"; label: string; sub: string; go: () => void };
    const things: Thing[] = [
      ...(projects ?? []).map((x): Thing => ({ id: `o-project-${x.id}`, kind: "project", label: x.name, sub: "", go: () => ctx.openProject(x.id) })),
      ...[...(plans ?? [])].sort((a, b) => (a.updatedAt < b.updatedAt ? 1 : -1)).map((x): Thing => ({ id: `o-plan-${x.id}`, kind: "plan", label: x.title || x.id, sub: `${x.workType} · ${x.status} · ${ago(x.updatedAt)}`, go: () => ctx.openPlan(x) })),
      ...sessions().map((x): Thing => ({ id: `o-session-${x.id}`, kind: "session", label: nameOf(x), sub: `${x.workType} · ${stateOf(x)} · ${ago(x.lastAt)}`, go: () => ctx.openSession(x) })),
    ];
    const name = p.rest.trim();
    const found = ranked(things, name, (x) => x.label);
    const rows: Row[] = found.map(({ row: x, hit }) => ({ id: x.id, label: x.label, sub: x.sub, tag: x.kind, dim: !!name && !hit, fill: `/o ${x.label}` }));
    const thingOf = (row?: Row) => things.find((x) => x.id === row?.id);
    return {
      key: `o|${name}`, rows, start: found[0]?.hit ? 0 : -1, pick: true, reading: projects === null || plans === null || newest === null,
      say: (row) => {
        const x = thingOf(row);
        if (x) return { text: `opens: ${x.kind} "${x.label}"` };
        if (projects === null || plans === null || newest === null) return { text: "reading the projects, plans and sessions" }; // not read yet is never "nothing"
        return { text: name ? `nothing named "${name}"` : "nothing to open yet", bad: true };
      },
      enter: (row) => {
        const x = thingOf(row);
        if (!x) return { error: name ? `Nothing named "${name}".` : "Nothing to open yet." };
        x.go();
        save(`/o ${x.label}`, `${x.kind} "${x.label}"`);
        return {};
      },
    };
  }

  const v = build(q);
  const kept = mark && mark.key === v.key ? v.rows.findIndex((r) => r.id === mark.id) : -1;
  const at = kept >= 0 ? kept : v.start;
  const said = v.say(v.rows[at]);
  const g = past ? ghostOf(q, pastRows) : "";
  const active = at >= 0 ? `code-row-${at}` : "";
  useEffect(() => onState({ ghost: g, active }), [g, active]);
  useLayoutEffect(() => { if (active) document.getElementById(active)?.scrollIntoView({ block: "nearest" }); }, [active, v.key]);

  const markAt = (i: number) => v.rows[i] && setMark({ key: v.key, id: v.rows[i].id });
  async function run(row?: Row) {
    if (busy) return;
    setBusy(true);
    let d: Done;
    try { d = await v.enter(row); } catch (e) { d = { error: String((e as { code?: string }).code ?? e) }; }
    setBusy(false);
    if (d.error) return setError(d.error === said.text || said.text.endsWith(d.error) ? "" : d.error); // the target line already says it
    if (d.fill !== undefined) return setQ(d.fill);
    if (d.stay) return;
    close();
    if (d.note) ctx.note(d.note, d.open);
  }
  const perScreen = () => {
    const r = list.current?.querySelector<HTMLElement>(".tab-menu-item");
    return list.current && r && r.offsetHeight ? Math.floor(list.current.clientHeight / r.offsetHeight) : 1;
  };
  useImperativeHandle(ref, () => ({
    key(e) {
      const n = v.rows.length;
      const jump = markJump(e.nativeEvent, Math.max(0, at), n, perScreen());
      if (jump !== null) { markAt(jump); return true; }
      // the owner's pick, 2026-12-21: in a code "Tab fills the marked row into the box and Enter runs"
      if (isPlainTab(e) && !e.shiftKey) { const f = v.rows[at]?.fill; if (f !== undefined) setQ(f); return true; }
      if (e.key === "ArrowDown") { markAt(at < 0 ? 0 : nextAt(at, n, 1)); return true; }
      if (e.key === "ArrowUp" || (isPlainTab(e) && e.shiftKey)) { markAt(at < 0 ? 0 : nextAt(at, n, -1)); return true; }
      if (e.key === "Enter") { void run(v.rows[at]); return true; }
      return false;
    },
  }));

  return (
    <>
      {/* the owner, 2026-12-21: "the view now is full due to the text below the search and input ox like in /s I see the text
          "-> Send to" that line is useless so remove it." The marked row is the target; the line stays only to say why Enter
          cannot run (no target, a wrong option number). */}
      {said.bad && <p className="code-target bad" data-code-target role="alert">{said.text}</p>}
      {error && <p className="code-error bad small" data-code-error role="alert">{error}</p>}
      <div id="tab-menu-items" role="listbox" aria-label="Targets of the code" tabIndex={-1} ref={list}>
        {v.rows.map((r, i) => (
          <button key={r.id} id={`code-row-${i}`} role="option" aria-selected={i === at} tabIndex={-1} data-code-row={r.id} disabled={busy}
            className={"tab-menu-item code-row" + (i === at ? " at" : "") + (r.dim ? " dim" : "")}
            onClick={() => { markAt(i); if (v.pick) void run(r); else refocus(); }}>
            <span className="code-label">{r.label}</span>
            {r.tag && <span className="view-mark">{r.tag}</span>}
            {r.value && <b className="code-value">{r.value}</b>}
            {r.pct !== undefined && <span className="code-bar" aria-hidden="true"><i className={"ubar-fill " + (r.tone ?? "ok")} style={{ width: `${r.pct}%` }} /></span>}
            {r.sub && <span className="code-sub">{r.sub}</span>}
          </button>
        ))}
        {v.reading && <p className="muted small tab-menu-none">reading</p>}
      </div>
      {said.preview && <div className="code-preview" data-code-preview><Md lines text={said.preview} cwd={said.cwd} /></div>}
      <p className="muted small code-keys">Enter runs · Tab fills the marked row · Up and Down change the target · Right or End takes the grey text</p>
    </>
  );
});
