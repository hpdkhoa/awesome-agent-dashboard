import { BoxTag, useLooks } from "./boxLook";
import { SendNow, turnWords } from "./TurnWait";
import { PersonalTag } from "./ViewSwitch";
import { lookFor } from "./look";
import { useEffect, useRef, useState } from "react";
import { useEndLoad } from "./endLoad";
import { useKept } from "./kept";
import { forSession, QUOTE_EVENT, takeQuote } from "./quote";
import {
  addRoot, localRun, newestFirst, PAGE, cancelMessage, checkSession, continueRun, forceMessage, sendNowMessage, setAutoContinue, planFromSession, PLAN_KINDS, searchRun, sendMessage, startRun, stopRun, clearJob, stopJob,
  useRunPrefs, type Fresh, type RunWith,
  type LocalModel, type Machine, type Run, type Session, type Job, useAgentsAtWork } from "./data";
import { keepFolder } from "./codes";
import { announce } from "./announce";
import { ClaudePicker, PlanSetupHints, RunTargetPicker, folderShort, shortModel, useBridges, useRunTarget, type Raw } from "./runTarget";
import { Pill, Rows, RunsOn } from "./RunsOn";
import { postTo, registry } from "./bridge";
import { boxFor } from "./eachBox";
import { num, usd } from "./Dashboard";
import { Md } from "./Markdown";
import { LiveText, PcText, RunPictures } from "./FileView";
import { RunAgents, RunMark, ThreadAgents, useAgentMarks } from "./RunAgents";
import { MoreMenu } from "./MoreMenu";
import { Section } from "./Section";
import { usePhone } from "./phone";
import { onSendKey, sendKeyHint } from "./sendKey";
import { useFamily, useProjects, useProjectSettings } from "./data";
import { defaultOf, inUse } from "./projectData";
import { AskProjects } from "./AskProjects";
import IntentBox, { filledIntent, useIntent } from "./IntentBox";
import { dt, tm, ago } from "./fmt";

const LIVE = new Set(["new", "waiting", "running", "stopping"]);


// The prompt behind "Start a plan" (the owner's choice, 2026-11-02: "Do 1"): one session runs the whole plan. Pictures
// come when the owner asks (2026-11-04: "when almost good or whenever I need I will ask to generate the images,
// diagrams, graph, screenshot, mockup, data"; choice "Drop the auto mockup, keep option examples"), through the plan's
// Generate (planCheck.ts); an option the owner will see still carries before and after pictures ("images ... will need
// to show me the before and after").
export const planPrompt = (topic: string) =>
  `Plan this with the owner: ${topic}

Open the plan with plan_start (a short title). Make images, diagrams, mockups, screenshots and data only when the owner
asks. When an option changes what the owner will see (a screen, a layout, a picture), its example is an image example
with before and after pictures. Ask each round of questions with inbox_ask, with options and one marked
recommended. After each round, post the whole plan with plan_version and one line on what changed. Keep asking until
the owner agrees. Only the owner closes a plan, on the page. Keep the whole plan in this one session.`;

// Model and effort for one run on a place tied to a Claude session or plan (the owner, 2026-12-09, "Places tied to a
// Claude session": "A: Claude only there"): the bridge is the session's, the provider Claude, the models that bridge's
// own list. Untouched, it shows that bridge's run setting (the owner's pick, 2026-11-10: "Setting plus a choice on each
// message"; exact names only, 2026-11-10: "I want exact option").
// A place on a thread that has run before (session: its session id) shows the thread's family instead (bridge family.py;
// the owner, 2026-12-27: "the child session/run inherit from the parent so no change model effort for a thread of
// work"): the bridge runs every message, answer and step of the thread with it, so the place offers no other pick.
export function RunWithPicker({ box, value, onChange, compact = false, fresh = false, session }: { box: string; value: RunWith; onChange: (w: RunWith) => void; compact?: boolean; fresh?: boolean; session?: string }) {
  const prefs = useRunPrefs();
  const fam = useFamily(session);
  return (
    <span className={"run-with" + (compact ? " compact" : "")} title={fam ? "This thread keeps the model and effort of its first run" : "Model and effort for this run, from this bridge's own list; starts on its run setting"}>
      {fam === undefined ? <span className="muted small">loading the thread's model</span>
        : fam ? <span className="family-kept small" data-family={fam.root}><BoxTag name={fam.box || box} /> {[fam.runner === "claude" ? "Claude" : fam.runner, shortModel(fam.model), fam.effort].join(" · ")} · kept from the first run</span>
        : <ClaudePicker box={box} value={value} onChange={onChange} compact={compact} />}
      {fresh && (
        <select value={value.fresh ?? "auto"} onChange={(e) => onChange({ ...value, fresh: e.target.value as Fresh })} aria-label="fresh session with a handoff"
          title="A fresh session with a handoff keeps turns fast; auto follows the size rule on the Runs tab">
          <option value="auto">auto</option>
          <option value="always">fresh</option>
          <option value="never">resume</option>
        </select>
      )}
      {fresh && <span className="muted small pick-full">handoff {value.fresh === "always" ? "fresh with a handoff" : value.fresh === "never" ? "resume as is" : `auto${prefs ? `: fresh over ${prefs.freshOver ? num(prefs.freshOver) : "off"}` : ""}`}</span>}
    </span>
  );
}

export const scoreText = (x: LocalModel) =>
  x.score ? `score ${x.score.pass}/${x.score.runs}${x.score.tokensPerSec != null ? `, ${x.score.tokensPerSec} tok/s` : ""}` : "no score yet";

// D1 (the owner, 2026-12-14: "One + Start button"): the form lives only in the Start popup (StartDialog.tsx), opened from
// the header and from Ctrl+K; the five copies in the left panels are gone.
// Start a session or a plan: Bridge, Provider, Model, Effort (the owner, 2026-12-09: "A: hayaku order everywhere"), then
// the picked bridge's own folders (Claude) or files (local). A plan is a Claude session, so its provider is Claude.
// personal: the Personal Home's "+ New task" (s5): the run, its session and its plans are marked personal by the bridge.
// text: opened by Check on an app row (ProjectApps.tsx): the check is written in the box; it has its own kept draft, so
// the owner's own unsent text of a plain start is never replaced
// office: opened over the Office: the same form as one text box, with the picks and the start button inside it (RunsOn)
export function StartForm({ plan = false, personal = false, project: preset = "", folder: presetFolder = "", text = "", office = false, onStarted }: { machines?: Machine[]; plan?: boolean; personal?: boolean; project?: string; folder?: string; text?: string; office?: boolean; onStarted?: () => void }) {
  const { t, setRaw, bridges } = useRunTarget("", plan);
  const folders = t.bridge?.folders ?? [];
  const local = t.provider === "local", phone = usePhone();
  const [files, setFiles] = useState<string[]>([]);
  const [folder, setFolder] = useState(presetFolder);
  const [keep, setKeep] = useState(true);
  const [prompt, setPrompt] = useKept(text ? "start.check" : plan ? "start.plan" : personal ? "start.personal" : "start.session");
  useEffect(() => { if (text) setPrompt(text); }, [text]); // eslint-disable-line react-hooks/exhaustive-deps
  const [error, setError] = useState("");
  useEffect(() => setError(""), [plan]); // the other kind's message
  const [busy, setBusy] = useState(false);
  const plainPath = (p: string) => p.replace(/\\/g, "/").toLowerCase(); // a plan keeps its folder as its own machine wrote it
  const path = (folder && folders.find((f) => plainPath(f.path) === plainPath(folder))?.path) || folders[0]?.path || "";
  // New plan picks its project (plan 54825b10 s4; the owner, 2026-12-15: "plan khi tạo sẽ phải chọn project nếu không thì vào
  // project mặc định ở setting"): the Settings default until another is picked; the bridge gives it to plan_start
  const every = useProjects(), projects = every && inUse(every), projectSettings = useProjectSettings();
  // preset: opened by Start here on the Projects page (the owner, 2026-12-22, fix B): the start carries that project,
  // a session's too, so its first run reads that project's KB and the Projects page counts it there
  const [pickedProject, setPickedProject] = useState(preset);
  const fallbackProject = defaultOf(projectSettings, projects ?? []);
  const project = projects?.some((p) => p.id === pickedProject) ? pickedProject : fallbackProject;
  // a session's own project (the owner, 2026-12-24: "A. Stays "no project" ...", note "with the option C where no
  // project is default"): the pick is always shown, "No project" is its first choice and is picked until he changes it
  const sessionProject = !plan && !local && projects?.some((p) => p.id === pickedProject) ? pickedProject : "";
  // way 2 (the owner, 2026-12-22: "A. Chips in the Start box + #project in /r", "this default collapsed"): the projects
  // a free session asks; the row is folded on every open and shows only on a free start (no plan, no Start here)
  const [ask, setAsk] = useState<string[]>([]);
  const canAsk = !plan && !local && !sessionProject && !!projects?.length;
  const asked = canAsk ? ask.filter((id) => projects!.some((p) => p.id === id)) : [];

  async function start() {
    if (t.why) return setError(t.why);
    if (!prompt.trim()) return setError(local ? "Write what the local model should do first." : "Write what the session should do first.");
    if (!local && !path) return setError(`No work folder on ${t.box}. Add one ${office ? "under Where it runs" : "below"}, or set WORK_ROOTS in its bridge's .env.`);
    setBusy(true);
    try {
      if (local) await localRun(t.box, t.model, prompt.trim(), files, t.server, t.effort, personal);
      else await startRun(t.box, path, plan ? planPrompt(prompt.trim()) : prompt.trim(), { model: t.model, effort: t.effort }, plan || keep, personal,
        plan && projects?.length ? { project } : sessionProject ? { project: sessionProject } : asked.length ? { askProjects: asked } : undefined);
      if (!local) keepFolder(path); // the folder /r and /p use when @ is left out (codes.ts)
      setPrompt("");
      setAsk([]);
      announce(plan ? "Plan started" : local ? "Local run started" : "Session started");
      onStarted?.();
    } catch (e) {
      setError(String((e as { code?: string }).code ?? e));
    }
    setBusy(false);
  }

  const m = t.models.find((x) => x.name === t.model);
  const addFolder = !plan && !local && <AddFolder machines={bridges.map((b) => ({ name: b.name }) as Machine)} onFail={office ? setError : undefined} />;
  const setTarget = (r: Raw) => (setRaw(r), setError(""), setFiles([]));
  const score = local && m && <p className="small model-score" data-mark="score">{t.box} / {m.name}{m.server ? ` · ${m.server}` : ""}{m.quant ? ` · ${m.quant}` : ""} · {scoreText(m)}</p>;
  const where = (
    <>
      <RunTargetPicker t={t} bridges={bridges} set={setTarget} claudeOnly={plan ? "a plan is a Claude session" : ""} />
      {score}
      {!local && (
        <select value={path} onChange={(e) => setFolder(e.target.value)} aria-label="work folder">
          {!folders.length && <option value="">no work folder on {t.box || "this bridge"}</option>}
          {folders.map((f) => (
            <option key={f.path} value={f.path}>{folderShort(f)}</option>
          ))}
        </select>
      )}
      {!local && path && <p className="muted small pick-full">{path}</p>}
    </>
  );
  const hints = plan && <PlanSetupHints t={t} hasFolder={!!path} />;
  const forProject = (
    <>
      {hints}
      {(plan || !local) && !!projects?.length && (
        <label className="start-project small" data-mark="project"><span>Project</span>{" "}
          <select value={plan ? project : sessionProject} onChange={(e) => setPickedProject(e.target.value)} aria-label={plan ? "The plan's project" : "The session's project"}>
            {!plan && <option value="">No project</option>}
            {projects.map((p) => <option key={p.id} value={p.id}>{p.name}{plan && p.id === fallbackProject ? " (default)" : ""}</option>)}
          </select>
        </label>
      )}
    </>
  );
  const pickFiles = local && t.box && <FilePicker key={t.box} machine={t.box} picked={files} onChange={setFiles} />;
  const extras = (
    <>
      {canAsk && <AskProjects projects={projects!} picked={asked} onChange={setAsk} />}
      {pickFiles}
      {!plan && !local && (
        <label className="small keep-session">
          <input type="checkbox" checked={keep} onChange={(e) => setKeep(e.target.checked)} /> keep the session
          <span className="muted guide"> (untick for a one-off job: nothing is saved, no session on the list, no message after)</span>
        </label>
      )}
    </>
  );
  const box = (
    <>
      <textarea
        rows={office ? 4 : 3}
        data-first
        value={prompt}
        placeholder={`${plan ? "What should the plan be about?" : local ? "What should the local model answer? The picked files go with it." : "What should the session do?"}${office && phone ? "" : ` (${sendKeyHint()})`}`}
        onKeyDown={onSendKey(start, busy || !!t.why)}
        onChange={(e) => {
          setPrompt(e.target.value);
          setError("");
        }}
      />
    </>
  );
  const failed = error && <p className="bad small">{error}</p>;
  const send = (
    <button className="primary" disabled={busy || !!t.why} title={t.why} onClick={start}>
      {busy ? "Starting" : local ? "Run locally" : office ? `Start ${plan ? "plan" : "session"}` : "Start"}
    </button>
  );
  const whyNot = t.why && <span className="muted small"> {t.why}</span>;
  const nameOf = (id: string) => projects?.find((p) => p.id === id)?.name ?? id;
  const inProject = plan ? project : sessionProject;
  const inBox = office && (
    <>
      <div className="oo-box">
        {box}
        <div className="oo-tools">
          {!local && !!projects?.length && (
            <Pill mark="project" label={plan ? "The plan's project" : "The session's project"} text={inProject ? <><em>in</em> {nameOf(inProject)}</> : "No project"}>
              {(close) => <Rows label="Project" value={inProject} onPick={(id) => (setPickedProject(id), close())}
                items={[...(plan ? [] : [{ v: "", text: "No project" }]), ...projects.map((p) => ({ v: p.id, text: p.name, sub: plan && p.id === fallbackProject ? "default" : "" }))]} />}
            </Pill>
          )}
          <RunsOn t={t} bridges={bridges} set={setTarget} claudeOnly={plan} folders={folders} path={path} onFolder={setFolder}>{addFolder}</RunsOn>
          {send}
        </div>
      </div>
      {failed}{whyNot}{hints}{score}
      {!local && ( /* a session's own row; for a plan it folds away (office-orch.css), so the dialog glides to its new height */
        <div className={"oo-fold" + (plan ? " shut" : "")}><div><div className="oo-tools">
          <label className="keep-session"><input type="checkbox" checked={keep} onChange={(e) => setKeep(e.target.checked)} /> Keep the session</label>
          {!!projects?.length && !projects.some((p) => p.id === pickedProject) && (
            <Pill label="Ask other projects" text={asked.length ? <><em>asks</em> {asked.map(nameOf).join(", ")}</> : "Ask other projects"}>
              {() => <Rows many label="Ask other projects" note="It reads what these projects know, read-only" value={asked} items={projects!.map((p) => ({ v: p.id, text: p.name })).sort((a, b) => a.text.toLowerCase().localeCompare(b.text.toLowerCase()))}
                onPick={(id) => setAsk(asked.includes(id) ? asked.filter((x) => x !== id) : [...asked, id])} />}
            </Pill>
          )}
          {!keep && <span className="muted">One-off: nothing is saved, no session on the list, no message after</span>}
        </div></div></div>
      )}
      {pickFiles}
    </>
  );
  return (
    <div className="start-form">
      {inBox || <>{where}{forProject}{extras}{box}{failed}</>}
      <p className="muted small guide">
        {plan
          ? "Starts one session on that bridge that plans with you: its questions come to the inbox, its versions show here."
          : local
            ? `Runs ${t.model || "the model"} on the ${m?.server === "vllm" ? "vLLM" : "Ollama"} of ${t.box} through its bridge, not Claude Code: prompt in, answer out, no tools. Files only from that bridge's work folders. Counted in tokens, $0.`
            : "Runs your own Claude Code on that bridge. Every tool call that needs approval comes to the inbox."}
      </p>
      {!office && <>{addFolder}<div className="start-end">{send}{whyNot}</div></>}
    </div>
  );
}

// plan 1c08f4c2 s5 file picker: browse a machine's work folders (bridge POST /list, files.py listing) and tick files
// for a local run. Secret files are never listed; a folder outside the work folders is refused by the bridge.
type Listing = { folder: string; parent: string | null; entries: { name: string; path: string; dir: boolean; size?: number }[]; more?: number };
async function listOn(machine: string, folder: string): Promise<Listing> {
  // that machine's bridge, also one on another box's database, and never another one's folders (2026-12-01)
  const kept = await registry();
  const list = kept.some((b) => b.name === machine) ? kept : await registry(true); // a box new since the list was read
  return postTo<Listing>(boxFor(list, machine).url, "/list", { folder });
}
const kb = (n?: number) => (n == null ? "" : n < 1024 ? `${n} B` : n < 1048576 ? `${(n / 1024).toFixed(1)} KB` : `${(n / 1048576).toFixed(1)} MB`);
export function FilePicker({ machine, picked, onChange }: { machine: string; picked: string[]; onChange: (p: string[]) => void }) {
  const [folder, setFolder] = useState("");
  const [list, setList] = useState<Listing | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    let live = true;
    setError("");
    setList(null); // never the last machine's folders under this one
    listOn(machine, folder).then((l) => live && setList(l)).catch((e) => live && setError(String((e as Error).message ?? e)));
    return () => { live = false; };
  }, [machine, folder]);
  const toggle = (p: string) => onChange(picked.includes(p) ? picked.filter((x) => x !== p) : [...picked, p]);
  return (
    <div className="file-picker" data-mark="files">
      <Section id="runs.files" title="Files for the model" extra={`${picked.length} picked`}>
      {picked.map((p) => (
        <p key={p} className="small picked"><button className="link" onClick={() => toggle(p)} title="remove">✕</button> {p}</p>
      ))}
      <p className="small muted">{list?.folder || "work folders"}{list && list.parent !== null && <> · <button className="link" onClick={() => setFolder(list.parent ?? "")}>up</button></>}</p>
      {error && <p className="bad small">{error}</p>}
      <div className="file-list">
        {(list?.entries ?? []).map((e) => e.dir ? (
          <p key={e.path} className="small"><button className="link" onClick={() => setFolder(e.path)}>📁 {e.name}</button></p>
        ) : (
          <label key={e.path} className="small"><input type="checkbox" checked={picked.includes(e.path)} onChange={() => toggle(e.path)} /> {e.name} <span className="muted">{kb(e.size)}</span></label>
        ))}
        {!!list?.more && <p className="muted small">{list.more} more not shown</p>}
      </div>
      </Section>
    </div>
  );
}

// s9 (plan c5cb9485, the owner's pick "A: top of the Runs tab"): ask the web through a machine's bridge (Gemini Flash +
// Google Search, bridge search.py). The answer streams in under the box; the search is also a run in the list below.
const secs = (ms?: number | null) => (ms == null ? "" : `${(ms / 1000).toFixed(1)} s`);
export function SearchBox({ machines, runs }: { machines: Machine[]; runs: Run[] }) {
  const [box, setBox] = useState("");
  const [q, setQ, sent] = useKept("search.web");
  const [mine, setMine] = useState<string | null>(null);
  const [error, setError] = useState("");
  const bridges = useBridges(); // every bridge with its state, as on the other pickers (2026-12-09)
  const looks = useLooks();
  const name = box || (bridges.find((b) => b.online) ?? bridges[0])?.name || machines[0]?.name || "";
  const r = runs.find((x) => x.id === mine);
  async function go() {
    if (!name) return setError("No machine yet: start a bridge first.");
    if (!q.trim()) return setError("Write a question first.");
    setError("");
    try {
      setMine(await searchRun(name, q.trim()));
      sent();
    } catch (e) {
      setError(String((e as { code?: string }).code ?? e));
    }
  }
  return (
    <Section id="runs.search" title="Search the web (Gemini Flash + Google Search)" extra={r ? r.status : ""}>
      <div className="search-row">
        <select value={name} onChange={(e) => setBox(e.target.value)}>
          {bridges.map((b) => <option key={b.name} value={b.name}>{lookFor(looks, b.name).label}</option>)}
        </select>
        <input value={q} placeholder="ask the web..." onChange={(e) => (setQ(e.target.value), setError(""))}
          onKeyDown={(e) => e.key === "Enter" && go()} />
        <button className="primary" disabled={!!r && LIVE.has(r.status)} onClick={go}>Search</button>
      </div>
      {name && <p className="muted small pick-full">{name} {bridges.find((b) => b.name === name)?.online ? "online" : "offline"}</p>}
      {error && <p className="bad small">{error}</p>}
      <p className="muted small guide">Runs on that machine's bridge with the Gemini key in its .env; the question goes to Google. Each search is a run.</p>
      {mine && !r && <p className="muted small">sent</p>}
      {r && (
        <div className="search-answer">
          <p className="small">
            <span className={"status " + r.status}>{r.status}</span>
            {r.model && <> · {r.model}</>}
            {r.firstTokenMs != null && <> · first token {secs(r.firstTokenMs)}</>}
            {r.totalMs != null && <> · total {secs(r.totalMs)}</>}
            {r.sources && <> · {r.sources.length} sources</>}
          </p>
          {r.status === "running" && <LiveText run={r.id} cwd="" />}
          {(r.status === "done" || r.status === "stopped") && <PcText run={r.id} cwd="" />}
          {r.error && <p className="bad small">{r.error}</p>}
        </div>
      )}
    </Section>
  );
}

// Step i4 (the owner's choice, 2026-11-12: "Bridge checks"): add a work folder on a machine; usable with no restart.
// onFail: given by the Office's form, where this sits in a list that closes when the focus leaves it: the form says a refusal too
function AddFolder({ machines, onFail }: { machines: Machine[]; onFail?: (why: string) => void }) {
  const [open, setOpen] = useState(false);
  const [machine, setMachine] = useState(machines[0]?.name ?? "");
  const [name, setName] = useKept("addfolder.name");
  const [folder, setFolder] = useKept("addfolder.path");
  const [note, setNote] = useState<{ ok: boolean; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  if (!open) return <p className="small"><button onClick={() => setOpen(true)}>Add a work folder</button></p>;
  async function add() {
    if (busy) return;
    const m = machine || machines[0]?.name;
    if (!m || !name.trim() || !folder.trim()) return setNote({ ok: false, text: "Pick a machine, give a name and the whole path." });
    setBusy(true);
    setNote({ ok: true, text: "asking the bridge" });
    const sent = Date.now();
    try {
      await addRoot(m, name.trim(), folder.trim(), (ok, why) => {
        setBusy(false);
        if (!ok) onFail?.(why);
        setNote({ ok, text: ok ? `Added ${why} in ${((Date.now() - sent) / 1000).toFixed(1)} s: pick it above.` : why });
        if (ok) (setName(""), setFolder(""));
      });
    } catch (e) {
      setBusy(false);
      setNote({ ok: false, text: String((e as { code?: string }).code ?? e) });
    }
  }
  return (
    <div className="add-folder">
      <p className="label">Add a work folder</p>
      {machines.length > 1 && (
        <select value={machine} onChange={(e) => setMachine(e.target.value)}>
          {machines.map((m) => (
            <option key={m.name} value={m.name}>{m.name}</option>
          ))}
        </select>
      )}
      <input autoFocus={!!onFail} value={name} placeholder="name, such as labs" onChange={(e) => (setName(e.target.value), setNote(null))} />
      <input value={folder} placeholder="whole path, such as K:\Projects\new" onChange={(e) => (setFolder(e.target.value), setNote(null))} />
      {note && <p className={(note.ok ? "muted" : "bad") + " small"}>{note.text}</p>}
      <p className="muted small guide">The bridge refuses a drive root, your user folder, AppData and .ssh.</p>
      <button aria-disabled={busy} onClick={add}>Add</button>{/* not disabled: that drops the focus, and the Office's list closes before the answer */}
    </div>
  );
}

// claude.ai names a Remote Control session "session_..."; the log names the same id "cse_...".
// Why a message waits (bridge/agent_bridge/runs.py wait_reason).
const ARCHIVE_LABEL: Record<string, string> = {
  asked: "the archiver is asked to free the session",
  archived: "session archived, sending now",
  unarchiving: "sent; unarchiving the session",
  done: "sent; the session is back in your list",
  refused: "the archiver could not free it",
  "unarchive failed": "sent; unarchive failed: unarchive it in the app",
};
const WAIT_LABEL: Record<string, string> = {
  turn: "waiting for the session's turn to end",
  app: "waiting: last used in the app or a terminal, send it with Remote Control",
  upgrade: "waiting: the plan is being moved to the latest format first",
  round: "waiting: this plan's round is over, open the next round on its page",
  resources: "waiting for free disk / RAM / GPU",
  copy: "its folder copy is being made",
  steps: "waiting: it touches a running step's work, it goes when that step ends",
  heavy: "waiting: a heavy step runs alone",
  server: "waiting: this box is slow to start the inbox server, the retry goes when it starts fast again",
};

// What the wait rule saw on the last "Check now" (the owner's choice, 2026-11-02: "do both").
function StatusLine({ check }: { check?: Run }) {
  const c = check?.check;
  if (!check) return <span className="muted">Status: not checked yet.</span>;
  if (!c) return <span className="muted">Status: asking the PC.</span>;
  const when = `checked ${ago(check.endedAt)}`;
  if (c.open === null) return <span>Status: the PC could not read its process list ({when}).</span>;
  const turn = c.turn ? "a turn is running" : "no turn running";
  const open = c.open
    ? `open in ${c.openIn === "app" ? "the app" : "a terminal"} since ${tm(c.openSince!)}: messages wait`
    : "closed: messages go now";
  return <span>Status: {open}, {turn} ({when}).</span>;
}

export const remoteUrl = (id: string) => `https://claude.ai/code/${id.replace(/^cse_/, "session_")}`;

export function MessageBox({ s, runs }: { s: Session; runs: Run[] }) {
  const [text, setText] = useKept(`session.${s.id}`);
  const box = useRef<HTMLTextAreaElement>(null);
  useEffect(() => {
    // "Ask about this" on words of this session or of its runs (SelectAsk.tsx): the quote lands here
    const fill = () => {
      const q = takeQuote(forSession(s.id));
      if (!q) return;
      setText((t) => (t.trim() ? t.trimEnd() + "\n\n" : "") + q.text + "\n\n");
      setTimeout(() => {
        const el = box.current;
        if (!el) return;
        el.scrollIntoView({ block: "center", behavior: "smooth" });
        el.focus();
        el.setSelectionRange(el.value.length, el.value.length);
      }, 0);
    };
    fill();
    window.addEventListener(QUOTE_EVENT, fill);
    return () => window.removeEventListener(QUOTE_EVENT, fill);
  }, [s.id]);
  const [w, setW] = useState<RunWith>({});
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const mine = runs.filter((r) => r.action === "message" && r.sessionId === s.id);
  const check = runs.find((r) => r.action === "check" && r.sessionId === s.id);

  async function send() {
    if (!text.trim()) return setError("Write a message first.");
    setBusy(true);
    try {
      await sendMessage(s.machine, s.id, s.cwd, text.trim(), w);
      setText("");
    } catch (e) {
      setError(String((e as { code?: string }).code ?? e));
    }
    setBusy(false);
  }

  return (
    <Section id="session.message" title="Send a message to this session" shut extra={mine.length ? `${mine.length} sent` : ""}>
      <textarea
        ref={box}
        rows={3}
        value={text}
        placeholder={`What should the session do next? (markdown works; ${sendKeyHint()})`}
        onKeyDown={onSendKey(send, busy)}
        onChange={(e) => {
          setText(e.target.value);
          setError("");
        }}
      />
      <RunWithPicker box={s.machine} value={w} onChange={setW} fresh session={s.id} />
      {error && <p className="bad small">{error}</p>}
      <p className="small">
        <StatusLine check={check} />{" "}
        <button onClick={() => checkSession(s.machine, s.id)} disabled={check?.status === "new"}>
          {check?.status === "new" ? "Checking" : "Check now"}
        </button>
      </p>
      {s.remoteId && (
        <p className="small">
          <a href={remoteUrl(s.remoteId)} target="_blank" rel="noreferrer">
            Open this session in Remote Control
          </a>
          <span className="guide">: what you type there shows in the open window and counts as you, approvals included. Needs Remote Control on in
          that window.</span>
        </p>
      )}
      <p className="muted small guide">
        Send here runs in the background and the reply shows on this page. The message waits while the session is in a
        turn, and goes when the turn ends. A session last used in the app or a terminal may still be open there, so a
        message to it waits: use Remote Control above instead.
      </p>
      <button className="primary" disabled={busy} onClick={send}>
        Send
      </button>
      {mine.length > 0 && <RunList runs={mine} title="Messages to this session" />}
    </Section>
  );
}

// Plan from a session (the owner's words, 2026-11-03: "get all the data from the session, read all real execution to
// start a plan"): the bridge reads the whole log in pages, notes each page, and a new session writes the plan.
export function PlanFromSession({ s, runs }: { s: Session; runs: Run[] }) {
  const [error, setError] = useState("");
  const [goal, setGoal] = useKept(`planfrom.${s.id}`);
  const [intent, setIntent, clearIntent] = useIntent(`planfrom.${s.id}`);
  const [w, setW] = useState<RunWith>({});
  const mine = runs.filter((r) => r.action === "plan" && r.sourceSessionId === s.id);
  const going = mine.some((r) => r.status === "new" || r.status === "running");
  return (
    <Section id="session.plan" title="Plan from this session" extra={mine.length ? `${mine.length} made` : ""} open={false}>
      <p className="muted small guide">
        Reads this session's whole record on your PC: your prompts, the replies, every tool call and output, and each
        subagent's final report. It writes notes per page, then a new session writes the plan: goal, summary, rules,
        lessons and where they were applied, leftover, and steps. Nothing is changed.
      </p>
      <textarea rows={3} value={goal} placeholder="Goal for the new plan (optional). The session's record is read as data and the plan focuses on this goal."
        onChange={(e) => (setGoal(e.target.value), setError(""))} />
      <IntentBox id={`planfrom.${s.id}`} value={intent} set={setIntent} skip={["goal"]} />
      <RunWithPicker box={s.machine} value={w} onChange={setW} session={s.id} />
      {error && <p className="bad small">{error}</p>}
      <button className="primary" disabled={going} onClick={() => planFromSession(s, goal, filledIntent(intent), w).then(() => (setGoal(""), clearIntent())).catch((e) => setError(String(e?.code ?? e)))}>
        {going ? "Reading" : "Plan from this session"}
      </button>
      {mine.length > 0 && <RunList runs={mine} title="Plans from this session" />}
    </Section>
  );
}

const KIND_NAME = Object.fromEntries(PLAN_KINDS) as Record<string, string>;

// Continue on a paused run, or a failed plan from a session (bridge runs.py continue_run): the leftover work only. The
// Every paused run continues by itself at the reset unless the owner turns its Auto off, and a continued run ends as
// stopped by itself (the owner, 2026-12-26: "every message will set default to on restart, then when it is continued the
// old session need to be stop instead of now I need to manually stop them").
function ContinueBar({ r }: { r: Run }) {
  const [sent, setSent] = useState<"" | "continue" | "auto">("");
  const [error, setError] = useState("");
  if (r.continuedBy) return <p className="muted small">Continued as run {r.continuedBy}.</p>;
  const paused = r.status === "paused";
  if (!paused && !(r.action === "plan" && r.status === "failed")) return null;
  const at = r.pausedUntilAt ? dt(r.pausedUntilAt) : "";
  const fail = (e: unknown) => (setSent(""), setError(String((e as { code?: string }).code ?? e)));
  return (
    <div className="actions">
      {paused && (
        <p className="small">
          {!at ? "Reset time unknown: press Continue after the limit lifts."
            : r.autoContinue ? `Continues by itself at ${at}${r.autoBy === "owner" ? " (your pick)" : ""}.`
            : `Waits for Continue (the limit resets ${at}).`}
        </p>
      )}
      <button className="primary" disabled={sent === "continue"}
        onClick={() => (setSent("continue"), continueRun(r.machine, r.id).catch(fail))}>
        {sent === "continue" ? "Continuing" : "Continue"}
      </button>
      {paused && at && (
        <button disabled={sent === "auto"} onClick={() => (setSent("auto"), setAutoContinue(r.machine, r.id, !r.autoContinue).then(() => setSent("")).catch(fail))}>
          {r.autoContinue ? "Auto at reset: on (turn off)" : "Auto at reset: off (turn on)"}
        </button>
      )}
      {error && <p className="bad small">{error}</p>}
    </div>
  );
}

// Where words of a run are quoted (SelectAsk.tsx): a plan's run to the plan's box, any other run to its session's box;
// a one-off run has no session to send to.
const quoteTarget = (r: Run): Record<string, string> =>
  r.planId ? { "data-quote-plan": r.planId } : r.sessionId && !r.noSession ? { "data-quote-session": r.sessionId } : {};

// paged: the newest PAGE rows, the rest behind Show more, PAGE more a click (the owner's words, 2026-11-14: "I want to
// see the messages newest and top 10, the rest show in show more"). The rows are already read, so Show more reads nothing.
// the kinds of run the Runs lists draw; the list filter counts the same ones, so its count is the list's
export const RUN_SHOWN = new Set(["start", "message", "plan", "search", "local"]);
// projectOf: a run's project id, "" for none, undefined while the links are not read (no tag then: never a wrong one);
// given on the Runs tab only (the owner, 2026-12-28: "item in run section got no project tag display")
export function RunList({ runs, title = "Runs from the dashboard", paged = false, projectOf, onOpenProject }: { runs: Run[]; title?: string; paged?: boolean;
  projectOf?: (r: Run) => { id: string; name: string } | null | undefined; onOpenProject?: (id: string) => void }) {
  // newest first wherever a list of runs shows: the Runs tab, messages to a session, messages on a plan (2026-11-14)
  // a run whose turn ended while its agents still work reads "agents at work (n)" and stays open (agentswork.py)
  const atWork = useAgentsAtWork();
  const aw = new Map(atWork.map((r) => [r.id, r.agentsAtWork ?? 0]));
  const all = newestFirst(runs.filter((r) => r.action === "start" || r.action === "message" || r.action === "plan" || r.action === "search" || r.action === "local"), "createdAt")
    .map((r) => (aw.get(r.id) && !LIVE.has(r.status) ? { ...r, agentsAtWork: aw.get(r.id) } : r.agentsAtWork && !aw.get(r.id) ? { ...r, agentsAtWork: 0 } : r));
  // the newest run of each session in this list shows the agents still at work from the session's other runs
  const newest = new Set<string>();
  const seen = new Set<string>();
  for (const r of all) if (r.sessionId && !seen.has(r.sessionId)) (seen.add(r.sessionId), newest.add(r.id));
  const [count, setCount] = useState(PAGE);
  const shown = paged ? all.slice(0, count) : all;
  const end = useEndLoad<HTMLButtonElement>(() => setCount((c) => c + PAGE), paged && shown.length < all.length, count);
  // the mark of each shown run's row: its agents by state, one read for the list (the owner, 2026-12-27: "I still
  // don't see the subagent section"; 2026-12-28, on the preview: "yes I want it so do and push")
  const marks = useAgentMarks(shown.filter((r) => r.action !== "search" && r.action !== "local" && r.status !== "waiting" && r.status !== "new").map((r) => r.id),
    shown.some((r) => r.status === "running"));
  return (
    <Section id={"runs.list." + title} title={title} extra={paged && all.length > PAGE ? `${shown.length} of ${all.length}` : all.length}>
      {shown.length === 0 && <p className="muted small">None yet.</p>}
      {shown.map((r) => (
        <Section
          key={r.id + (r.agentsAtWork ? ".aw" : "")}
          id={"run." + r.id}
          open={LIVE.has(r.status) || !!r.agentsAtWork || (r.status === "paused" && !r.continuedBy)}
          tools={<MoreMenu path={`commands/${r.id}`} />}
          title={
            <span className="run-head">
              {r.agentsAtWork ? <span className="status running" data-agents-at-work={r.agentsAtWork} title={`Its turn ended (${r.status}); ${r.agentsAtWork} of its agents still work`}>agents at work ({r.agentsAtWork})</span>
                : <span className={"status " + r.status}>{r.status === "waiting" ? WAIT_LABEL[r.waitReason ?? "turn"] : r.status === "paused" ? `paused until ${r.pausedUntil ?? "the limit resets"}` : r.status}</span>}
              <PersonalTag x={r} />
              {((pj) => pj === undefined ? null : pj
                ? <button type="button" className="pj-tag sp-in" data-run-project={pj.id} title={`This run belongs to project ${pj.name}. Press to open the project.`}
                    onClick={(e) => { e.stopPropagation(); onOpenProject?.(pj.id); }}>{pj.name}</button>
                : <span className="pj-tag pj-none run-pj-none" data-run-project="">no project</span>)(projectOf?.(r))}
              <span>{(r.prompt ?? "").split("\n")[0].slice(0, 90)}</span>
              {(r.headline || r.status === "running") && <Headline r={r} />}
              <RunMark m={marks[r.id]} />
              {r.endGuard && <EndGuard g={r.endGuard} />}
              {r.stuckCall && <StuckCall s={r.stuckCall} />}
              {(r.besideOverlap?.length ?? 0) > 0 && (
                <span className="end-guard" data-beside-overlap title={r.besideOverlap!.map((x) => ` (step )`).join("\n")}>
                  ⚠ {r.besideOverlap!.length} file{r.besideOverlap!.length > 1 ? "s" : ""} also written by a running step
                </span>
              )}
              {r.status === "waiting" && r.waitReason === "resources" && (r.resources?.low?.length ?? 0) > 0 && (
                <span className="end-guard" data-resources-wait>⚠ {r.resources!.low!.join("; ")}</span>
              )}
            </span>
          }
          extra={
            // the row line keeps the box, the model, the time and the cost; the rest of the line is the first line of the
            // run's Prompt fold (the owner, 2026-12-28: "the text in all area I see mostly no need display so first is optimize it"; his pick on the preview: "A. Build all as shown")
            <span data-run-line>
              {r.action === "plan" && r.status === "running" && r.stage ? <>{r.stage} · </> : null}
              <BoxTag name={r.machine} />{r.model && <> · {shortModel(r.model)}</>} · {ago(r.startedAt ?? r.createdAt)}
              {r.costUsd != null && <> · {usd(r.costUsd)}</>}
            </span>
          }
        >
          <div {...quoteTarget(r)}>
          {/* the agents board is the first part of an open run, above the Prompt (it sat 9 screens down, under it) */}
          {r.action !== "search" && r.action !== "local" && r.status !== "waiting" && r.status !== "new" && (
            <RunAgents run={r.id} cwd={r.cwd ?? r.folder ?? ""} live={r.status === "running" || !!r.agentsAtWork}
              owner={{ machine: r.machine, sessionId: r.noSession ? undefined : r.sessionId, cwd: r.cwd ?? r.folder ?? "" }} />
          )}
          {newest.has(r.id) && !r.noSession && <ThreadAgents sessionId={r.sessionId} except={r.id} cwd={r.cwd ?? r.folder ?? ""} id={`run.${r.id}.thread`} />}
          <KbLine r={r} />
          {/* the Prompt starts folded on every load; its first lines are the whole row line and the whole KB line */}
          <Section id="run.prompt" title="Prompt" shut>
            <p className="small muted" data-run-detail>{detailOf(r)}</p>
            <KbLine r={r} full />
            <Md text={r.prompt} cwd={r.cwd ?? r.folder ?? ""} />
          </Section>
          {r.action === "local" && (r.context ?? []).length > 0 && (
            <Section id="run.context" title="Context sent" extra={r.context!.length}>
              {r.context!.map((c) => (
                <p key={c.name} className="small">{c.name}: {num(c.sent)} of {num(c.chars)} chars{c.chunks ? ` (chunks ${c.chunks})` : ""}</p>
              ))}
            </Section>
          )}
          {r.stoppedOnRepeat && <p className="small bad">Stopped: the answer repeated itself.</p>}
          {(r.status === "done" || r.status === "lost") && (
            <Section id="run.result" title="Result">
              <PcText run={r.id} cwd={r.cwd ?? r.folder ?? ""} />
            </Section>
          )}
          </div>
          {r.action !== "search" && r.action !== "local" && r.status !== "waiting" && r.status !== "new" && (
            <RunPictures run={r.id} since={r.startedAt ?? r.createdAt} cwd={r.cwd ?? r.folder ?? ""} live={r.status === "running"} />
          )}
          {r.error && <p className="bad small">{r.error}</p>}
          {r.status === "running" && r.action !== "plan" && (
            <Section id="run.live" title="Live">
              <LiveText run={r.id} cwd={r.cwd ?? r.folder ?? ""} />
            </Section>
          )}
          {/* the owner's words, 2026-11-18: "the stop button always show when run item is not done or stopped or canceled" */}
          {r.status !== "done" && r.status !== "stopped" && r.status !== "cancelled" && (
            <div className="actions">
              <button onClick={() => stopRun(r.machine, r.id)}>Stop</button>
            </div>
          )}
          <ContinueBar r={r} />
          {r.status === "waiting" && (
            <div className="actions">
              <button onClick={() => cancelMessage(r.id)}>Cancel</button>
              {(r.waitReason ?? "turn") === "turn" && (
                <>
                  <span className="small" data-wait-turn>{turnWords(r.waitTurn)}</span>
                  <SendNow sent={r.sendNow} send={() => sendNowMessage(r.id)} />
                </>
              )}
              {r.waitReason === "app" && (
                <button onClick={() => forceMessage(r.id)} disabled={r.force}>
                  {r.force ? "Sending anyway" : "Send anyway (a second process: the open window won't see it)"}
                </button>
              )}
            </div>
          )}
        </Section>
      ))}
      {shown.length < all.length && (
        <button ref={end} className="link small" onClick={() => setCount(count + PAGE)}>
          Show more ({Math.min(PAGE, all.length - shown.length)} older of {all.length - shown.length} left)
        </button>
      )}
    </Section>
  );
}


// F11 run end guard (plan bf73af63; the step: "a run that ends on a promise ('I will ...') or with an open step is
// flagged"): shown on the run's head, so it is seen with the run folded
// F13: the stuck call flag: a tool call open over the limit; after it returned, how long it was stuck
function StuckCall({ s }: { s: NonNullable<Run["stuckCall"]> }) {
  return (
    <span className="end-guard" data-stuck-call={s.returnedAt ? "returned" : "open"} title={`since ${s.since}${s.pushed ? `, pushed to ${s.pushed} device(s)` : ""}`}>
      ⚠ {s.returnedAt ? `was stuck: ${s.tool} took ${s.minutes} min` : `stuck call: ${s.tool} open ${s.minutes} min`} (limit {s.limit} min){s.input ? `: ${s.input.slice(0, 100)}` : ""}
    </span>
  );
}

function EndGuard({ g }: { g: NonNullable<Run["endGuard"]> }) {
  if (g.error) return <span className="end-guard" data-end-guard="error" title={g.error}>⚠ end guard failed</span>;
  return (
    <span className="end-guard" data-end-guard={[g.promise ? "promise" : "", g.openStep ? "open-step" : ""].filter(Boolean).join(" ")}>
      {g.promise && <span title={g.promise.join(" / ")}>⚠ ends on a promise: "{g.promise[0].slice(0, 110)}"{g.promise.length > 1 ? ` (+${g.promise.length - 1})` : ""}</span>}
      {g.promise && g.openStep && " · "}
      {g.openStep && <span>⚠ no report on step {g.openStep} this run</span>}
    </span>
  );
}


// the whole line of a run (kind, work type, box, mode, handoff, model, effort, time, cost): the first line of its Prompt fold
function detailOf(r: Run) {
  return (
            <>
              {r.action === "message" ? (r.kind ? `plan message: ${KIND_NAME[r.kind]}` : "message")
                : r.action === "plan" ? `plan from session${r.status === "running" && r.stage ? ": " + r.stage : ""}`
                : r.action === "search" ? `search${r.firstTokenMs != null ? " · first token " + secs(r.firstTokenMs) : ""}${r.sources ? ` · ${r.sources.length} sources` : ""}`
                : r.action === "local" ? `local run${r.tokensPerSec != null ? ` · ${r.tokensPerSec} tok/s` : ""}${r.promptTokens != null ? ` · ${num(r.promptTokens)} in / ${num(r.outputTokens ?? 0)} out tokens` : ""} · $0`
                : "new session"}
              {r.archive ? ` · ${ARCHIVE_LABEL[r.archive] ?? r.archive}${r.archiveNote ? ": " + r.archiveNote : ""}` : ""}
              {r.quotes ? ` · quotes ${r.quotes.checked} checked, ${r.quotes.marked} marked` : ""}{" "}
              · {r.workType ?? ""} · <BoxTag name={r.machine} /> ·{" "}
              {r.permissionMode === "auto" && <>auto · </>}
              {r.noSession && <>one-off · </>}
              {r.freshFrom && <>fresh with a handoff from {r.freshFrom.slice(0, 8)} ({num(r.contextTokens ?? 0)} tok) · </>}
              {r.besideSteps && <>beside step {r.besideSteps.join(", ")} · </>}
              {r.besideWait && <>said BESIDE-WAIT ({r.besideWait}){r.besideAgain ? `, sent again as ` : ""} · </>}
              {r.model && <>{r.model} · </>}
              {r.effort && <>{r.effort} · </>}
              {ago(r.startedAt ?? r.createdAt)}
              {r.costUsd != null && <> · {usd(r.costUsd)}</>}
            </>
  );
}

// KB first on each run (plan bf73af63 F1): the records the bridge gave the run, which its report cited, and the rule
// versions it ran under (F3). A rule above v1 is named with its version, so an edited rule shows on the next run.
function KbLine({ r, full }: { r: Run; full?: boolean }) {
  if (!r.kb && !r.rulesAt) return null;
  const given = r.kb?.given ?? [];
  const cited = new Set(r.kb?.cited ?? []);
  const rules = Object.entries(r.rulesAt ?? {});
  const moved = rules.filter(([, v]) => v > 1).sort((a, b) => b[1] - a[1]);
  // the short line: two counts; a failed read and a new rule version stay whole (states are never cut). The whole line
  // (every record id, every rule version) is in the run's Prompt fold (the owner, 2026-12-28: "the text in all area I see mostly no need display so first is optimize it"; his pick on the preview: "A. Build all as shown")
  if (!full) return (
    <p className="small kb-line" data-kb-line>
      <b>KB</b>{" "}
      {r.kb?.error ? <span className="bad">records failed: {r.kb.error}</span> : <>{given.length}{r.kb?.cited ? ` (${cited.size} cited)` : ""}</>}
      {rules.length > 0 && <>{" · "}<b>rules</b> {rules.length}
        {(r.rulesChanged ?? []).length > 0 && <span className="warn"> · new version: {r.rulesChanged!.join(", ")}</span>}</>}
    </p>
  );
  return (
    <p className="small kb-line" data-kb-line-full>
      <b>KB</b>{" "}
      {r.kb?.error ? <span className="bad">records failed: {r.kb.error}</span>
        : given.length === 0 ? <span className="muted">no record matched</span>
        : <>{given.length} given ({given.map((g, i) => <span key={g}>{i ? ", " : ""}<span className={cited.has(g) ? "good" : ""}>{g}</span></span>)})
            {" · "}{r.kb?.cited ? `${cited.size} cited` : "not cited yet"}{r.kb?.how && r.kb.how !== "meaning+words" ? ` · ${r.kb.how}` : ""}</>}
      {rules.length > 0 && <>{" · "}<b>rules</b> {rules.length}{moved.length > 0 && <> ({moved.map(([k, v]) => `${k} v${v}`).join(", ")})</>}
        {(r.rulesChanged ?? []).length > 0 && <span className="warn"> · new version: {r.rulesChanged!.join(", ")}</span>}</>}
    </p>
  );
}


// F2 session headline (plan bf73af63; the source rule, rules-review.md section 15: "Update the headline at least every 5
// minutes: what you're doing now and next. Heavy work shows a percentage plus done/total units and an ETA"). The session
// writes it with the inbox tool headline; older than 5 minutes on a running run it shows as stale.
const STALE_MS = 5 * 60 * 1000;
function Headline({ r }: { r: Run }) {
  const [t, setT] = useState(Date.now());
  useEffect(() => {
    if (r.status !== "running") return;
    const i = setInterval(() => setT(Date.now()), 15000);
    return () => clearInterval(i);
  }, [r.status]);
  const h = r.headline;
  if (!h) return <span className="headline stale" data-headline="none">no headline yet</span>;
  const age = t - Date.parse(h.at);
  const stale = r.status === "running" && age > STALE_MS;
  const clock = (iso: string) => new Date(iso).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  return (
    <span className={stale ? "headline stale" : "headline"} data-headline={stale ? "stale" : "fresh"}>
      <b>Now</b> {h.now}{h.next && <> · <b>Next</b> {h.next}</>}
      {h.by === "bridge" && h.step != null && <span className="muted" data-headline-by="bridge"> · step {h.step} · {h.files ?? 0} {h.files === 1 ? "file" : "files"}</span>}
      {h.total != null && <> · {h.done}/{h.total} ({h.pct}%)<progress max={h.total} value={h.done} /></>}
      {h.eta && <> · ETA {clock(h.eta)}</>}
      <span className="muted"> · {Math.max(0, Math.round(age / 60000))} min ago{stale ? " (stale: over 5 min)" : ""}</span>
    </span>
  );
}

// F9 (plan bf73af63): the detached long jobs, read by the bridge from their folders. Each row: state, name, the job's
// own PROGRESS line (done / total or %), the last output line, how long it ran and the last beat; the files on the PC.
const JOB_STATE: Record<Job["state"], string> = { starting: "starting", running: "running", done: "done", failed: "failed", lost: "lost", stopped: "stopped" };
const mins = (s?: number) => (s == null ? "" : s < 90 ? `${s} s` : `${Math.round(s / 60)} min`);
export function JobList({ jobs }: { jobs: Job[] }) {
  const going = jobs.filter((j) => j.state === "running" || j.state === "starting").length;
  return (
    <Section id="runs.jobs" title="Detached jobs" extra={going ? `${going} going, ${jobs.length} shown` : jobs.length}>
      {jobs.length === 0 && <p className="muted small">None yet.<span className="guide"> A session starts one with job_start (any job over about 20 min).</span></p>}
      {jobs.map((j) => {
        const r = j.report;
        const pct = r?.pct ?? null;
        return (
          <Section key={j.id} id={"job." + j.id} open={j.state === "running" || j.state === "starting"}
            title={
              <span className="run-head">
                <span className={"status " + (j.state === "starting" ? "new" : j.state)}>{JOB_STATE[j.state] ?? j.state}</span>
                <span>{j.name}</span>
                {j.targetBox && <span className="chip second" data-job-target title={`Its work runs on ${j.targetBox}`}>on {j.targetBox}{j.targetWhat ? `: ${j.targetWhat}` : ""}</span>}
                {pct != null && <span className="headline" data-job-progress>{r?.done != null ? `${r.done}/${r.total} ` : ""}{pct}%{r?.note ? ` ${r.note}` : ""}</span>}
              </span>
            }
            extra={<>{mins(j.seconds)}{j.exit != null && j.state !== "running" ? ` · exit ${j.exit}` : ""}</>}>
            {pct != null && <div className="job-bar" aria-label={`${pct}%`}><span style={{ width: `${pct}%` }} /></div>}
            <ul className="list small">
              <li>Last line: <code>{j.lastLine || "(no output yet)"}</code></li>
              <li>Started {j.startedAt ? new Date(j.startedAt).toLocaleString() : ""}{j.beatAt && j.state === "running" ? `, last beat ${new Date(j.beatAt).toLocaleTimeString()}` : ""}{j.endedAt ? `, ended ${new Date(j.endedAt).toLocaleString()}` : ""}{j.expectMinutes ? `, expected ${j.expectMinutes} min` : ""}</li>
              {j.state === "lost" && <li className="end-guard">No done marker and the runner is gone: the job stopped without ending</li>}
              <li>Started by session {j.sessionId?.slice(0, 8) ?? "?"}{j.planId ? `, plan ${j.planId.slice(0, 8)}` : ""}{j.stepId ? ` step ${j.stepId}` : ""}{j.runId ? `, run ${j.runId.slice(0, 8)}` : ""}</li>
              <li>Command: <code>{j.command}</code></li>
              <li>Files: <code>{j.out}</code> · <code>{j.progress}</code> · <code>{j.doneMarker}</code></li>
            </ul>
            {(j.state === "running" || j.state === "starting") && j.machine && <JobStop machine={j.machine} id={j.id} />}
            {j.state !== "running" && j.state !== "starting" && j.machine &&
              <button data-job-clear title="Take this finished job off the board; its files stay on the PC"
                onClick={() => clearJob(j.machine!, j.id)}>Clear</button>}
          </Section>
        );
      })}
    </Section>
  );
}

// F9 extra (the owner, 2026-12-04: "do the extra for F9"): Stop asks once more, then the job's bridge ends it
function JobStop({ machine, id }: { machine: string; id: string }) {
  const [asking, setAsking] = useState(false);
  if (!asking) return <button data-job-stop onClick={() => setAsking(true)} title="End this job and its processes on the PC">Stop</button>;
  return (
    <span className="small">
      Stop this job? <button className="primary" data-job-stop-confirm onClick={() => { stopJob(machine, id); setAsking(false); }}>Stop now</button>{" "}
      <button onClick={() => setAsking(false)}>Keep it</button>
    </span>
  );
}

// Box chips on the Runs tab (the owner, 2026-12-02: "the dashboard need to have a way to check or filter which box is
// running"; picked "Box chips + count"): All plus one chip per box (registered bridges, machines and the boxes runs name),
// each with its running count; a tap shows only that box's runs.
// A job whose work runs on another box (job_start target_box) counts on that box too (the owner, 2026-12-03, "A + C").
export function BoxChips({ boxes, runs, jobs = [], picked, onPick }: { boxes: string[]; runs: Run[]; jobs?: Job[]; picked: string; onPick: (b: string) => void }) {
  const names = [...new Set([...boxes, ...runs.map((r) => r.machine), ...jobs.map((j) => j.targetBox ?? "")].filter(Boolean))].sort();
  const live = jobs.filter((j) => j.state === "running" || j.state === "starting");
  const looks = useLooks();
  const going = (b?: string) => runs.filter((r) => (LIVE.has(r.status) || !!r.agentsAtWork) && (!b || r.machine === b)).length
    + live.filter((j) => (b ? j.machine === b || j.targetBox === b : true)).length;
  return (
    <div className="chips" data-box-chips>
      <button className={"chip" + (picked ? "" : " on")} onClick={() => onPick("")} title="Every box">All · {going()} running</button>
      {names.map((b) => (
        <button key={b} className={"chip" + (picked === b ? " on" : "")} onClick={() => onPick(picked === b ? "" : b)}
          title={`Only the runs and jobs of ${b}; ${going(b)} going now, with the jobs of other boxes whose work runs on ${b}`}>
          <i className="box-dot" style={{ background: lookFor(looks, b).colour }} />{lookFor(looks, b).label} · {going(b)}
        </button>
      ))}
    </div>
  );
}
