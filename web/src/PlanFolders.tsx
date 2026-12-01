// The plan's folders and its runs' copies (plan 765e20f1 s2, bridge copies.py; the owner, 2026-11-30: "Only the plan's
// folders."; "You list skips once."; "can use the file like .gitignore and use per plan or per unit", unit "A folder.";
// "Always the real log."; "Close at once, ask after."). No folders: the plan's runs work in the plan's folder as before.
import { useState } from "react";
import { Section } from "./Section";
import { useKept } from "./kept";
import { dt } from "./fmt";
import { LIVE_DEFAULT, savePlanFolders, usePlanCopies, usePlanFolders, type Plan, type PlanCopy } from "./data";

export const lines = (t: string) => t.split(/\r?\n/).map((x) => x.trim()).filter(Boolean);
export const sizeText = (n: number) => {
  let i = 0;
  for (; n >= 1024 && i < 3; i++) n /= 1024;
  return `${i === 0 ? n : n.toFixed(i === 3 ? 2 : 1)} ${["B", "KB", "MB", "GB"][i]}`;
};
// a folder is a full path; two spellings of one path are one folder
export function folderProblem(fs: string[]): string {
  const rel = fs.find((f) => !/^([A-Za-z]:[\\/]|\/)/.test(f));
  if (rel) return `${rel}: give the whole path`;
  const key = (f: string) => f.replace(/\\/g, "/").replace(/\/+$/, "").toLowerCase();
  const twice = fs.find((f, i) => fs.findIndex((g) => key(g) === key(f)) !== i);
  return twice ? `${twice}: named twice` : "";
}

export function PlanFoldersSection({ plan }: { plan: Plan }) {
  const rec = usePlanFolders(plan.id);
  const copies = usePlanCopies(plan.id);
  const was = { folders: (rec?.folders ?? []).join("\n"), skip: rec?.skip ?? "", live: (rec?.live ?? LIVE_DEFAULT).join("\n") };
  const [folders, setFolders] = useKept(`folders.${plan.id}`, was.folders);
  const [skip, setSkip] = useKept(`folders.skip.${plan.id}`, was.skip);
  const [live, setLive] = useKept(`folders.live.${plan.id}`, was.live);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const bad = folderProblem(lines(folders));
  const changed = folders !== was.folders || skip !== was.skip || live !== was.live;
  const here = copies.filter((c) => c.state === "ready");
  const save = async () => {
    setBusy(true);
    setErr("");
    try {
      await savePlanFolders(plan, lines(folders), skip, lines(live));
      setFolders(lines(folders).join("\n"));
      setLive(lines(live).join("\n"));
    } catch (e) {
      setErr(String((e as { message?: string }).message ?? e));
    }
    setBusy(false);
  };
  return (
    <Section id="plan.folders" title="Folders and copies" extra={`${rec?.folders?.length ?? 0} folders · ${here.length} copies`}>
      <Section id="plan.folders.named" title="The plan's folders" extra={rec?.folders?.length ?? 0}>
        <div className="plan-folders">
          <label className="small">
            <span>Folders, one full path per line. Each run of a step works in its own copy of them; none: runs work in {plan.cwd}</span>
            <textarea className="mono" data-folders rows={Math.max(2, lines(folders).length)} value={folders} placeholder="K:\Projects\my-code"
              onChange={(e) => setFolders(e.target.value)} />
          </label>
          <label className="small">
            <span>Skip rules for folders without git, written like .gitignore, for this plan. A .copyskip file in a folder serves every plan that uses it</span>
            <textarea className="mono" data-skip rows={Math.max(2, skip.split("\n").length)} value={skip} placeholder={"*.bin\nrenders/"}
              onChange={(e) => setSkip(e.target.value)} />
          </label>
          <label className="small">
            <span>Live files, one name or path per line: never copied, runs write the real one</span>
            <textarea className="mono" data-live rows={Math.max(1, lines(live).length)} value={live} onChange={(e) => setLive(e.target.value)} />
          </label>
          <div className="actions">
            <button className="primary" data-save-folders disabled={busy || !changed || !!bad} onClick={save}>Save folders</button>
            {changed && <span className="muted small">not saved yet</span>}
            {bad && <span className="bad small">{bad}</span>}
            {err && <span className="bad small">{err}</span>}
          </div>
        </div>
      </Section>
      <Section id="plan.folders.copies" title="Runs' copies" extra={copies.length}>
        {copies.length === 0 && <p className="muted small">No run has a copy yet.</p>}
        {copies.map((c) => <CopyRow key={c.id} c={c} />)}
      </Section>
    </Section>
  );
}

const STATE: Record<string, string> = { making: "being made", sending: "being sent", ready: "here", failed: "not made", removed: "removed" };

function CopyRow({ c }: { c: PlanCopy }) {
  const last = c.checks?.[c.checks.length - 1];
  const hit = (c.checks ?? []).flatMap((k) => k.changed ?? []);
  return (
    <div className="copy-row small" data-copy={c.id} data-state={c.state}>
      <b>{c.fork ? "the fork's starting files" : `${c.stepId} run ${c.run}`}</b> {c.sentOf && <span className="tag" data-sent-from={c.from}>sent from {c.from}</span>} <span className={c.state === "failed" ? "tag bad" : "tag"}>{STATE[c.state] ?? c.state}</span> {c.machine} · {dt(c.createdAt)}
      {c.bytes !== undefined && <> · {c.files} files, {sizeText(c.bytes)}{c.total && !c.sentOf ? `, ${sizeText(c.total)} with git` : c.sentOf ? " with git, every hash equal" : ""}, {c.seconds} s</>}
      {c.state === "sending" && <> · {sizeText(c.got ?? 0)} of {c.total ? sizeText(c.total) : "its files are being listed"}</>}
      <ul>
        <li><code>{c.path}</code>{c.state === "removed" && c.keptFiles ? ` · ${c.keptFiles} files of reports kept` : ""}</li>
        {(c.folders ?? []).map((f) => (
          <li key={f.real}>{f.real} → {f.copy}{f.branch ? ` · branch ${f.branch}` : " · no git"}{f.links?.length ? ` · ${f.links.length} links left out` : ""}</li>
        ))}
        {c.error && <li className="bad">{c.error}</li>}
        {(c.checks ?? []).some((k) => k.put?.length) && <li data-real-put>put there by your button while a run went: {(c.checks ?? []).flatMap((k) => k.put ?? []).length} files</li>}
        {hit.length > 0 ? (
          <li className="bad" data-real-changed={hit.length}>real folder changed while a run went
            <ul>{hit.map((x) => <li key={x}>{x}</li>)}</ul>
            {(c.checks ?? []).some((k) => k.others?.length) && <span>another run was going too</span>}
          </li>
        ) : last ? <li data-real-same>{last.error ? `real folder not hashed: ${last.error}` : `real folder equal before and after, ${last.files} files hashed`}</li> : null}
      </ul>
    </div>
  );
}
