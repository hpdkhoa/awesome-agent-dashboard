import type { Bench, Example as Ex } from "./data";
import { LocalImg, openFile } from "./FileView";
import { Md } from "./Markdown";

// An option's example (the owner's words, 2026-11-03: "images or vision blob file will need to show me the before and
// after; the code will need to show before and after code change with estimated benchmark and result; the document or
// text I will want to see the drafts").
const IMG = /\.(png|jpe?g|gif|webp|svg|avif|bmp)$/i;

function Shot({ path, label, cwd }: { path: string; label: string; cwd: string }) {
  return (
    <figure className="ex-shot">
      {IMG.test(path) ? (
        <LocalImg src={path} alt={label} cwd={cwd} />
      ) : (
        <code className="file-link" role="button" onClick={() => openFile(path, cwd)}>{path}</code>
      )}
      <figcaption className="small muted">{label}</figcaption>
    </figure>
  );
}

// A stored example can miss a field its type names: only a plan question's examples are checked whole (bridge
// inbox.py check_example), so a code example of a plain question can hold a diff and no benchmark rows. Each part is
// drawn only when the record holds it; a missing part never stops the page ("Cannot read properties of undefined
// (reading 'map')", the owner, 2026-12-26).
export function Example({ e: ex, cwd }: { e: Ex; cwd: string }) {
  const e = ex as { type: Ex["type"]; note?: string; svg?: string; before?: string; after?: string; diff?: string; bench?: Bench[]; draft?: string };
  const bench = Array.isArray(e.bench) ? e.bench : [];
  return (
    <div className="example">
      {e.type === "visual" && !!e.svg && (
        // shown as an image, so nothing in the drawing can run
        <img className="ex-visual" alt="drawing of this option" src={"data:image/svg+xml;charset=utf-8," + encodeURIComponent(e.svg)} />
      )}
      {e.type === "image" && (
        <div className="ex-pair">
          {e.before && <Shot path={e.before} label="Before" cwd={cwd} />}
          {e.after && <Shot path={e.after} label="After" cwd={cwd} />}
        </div>
      )}
      {e.type === "code" && (
        <>
          {!!e.diff && <pre className="ex-diff">
            {e.diff.split("\n").map((l, i) => (
              <div key={i} className={l.startsWith("+") && !l.startsWith("+++") ? "add" : l.startsWith("-") && !l.startsWith("---") ? "del" : ""}>
                {l || " "}
              </div>
            ))}
          </pre>}
          {bench.length > 0 && <table className="ex-bench">
            <thead>
              <tr><th>Benchmark</th><th>Before</th><th>After</th><th></th></tr>
            </thead>
            <tbody>
              {bench.map((b, i) => (
                <tr key={i}>
                  <td>{b.name}</td>
                  <td className="num">{b.before}</td>
                  <td className="num">{b.after}</td>
                  <td className={b.measured ? "small ok-fg" : "small wait-fg"} title={b.source}>
                    {b.measured ? `measured${b.source ? ": " + b.source : ""}` : "estimated"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>}
        </>
      )}
      {e.type === "text" && !!e.draft && <Md lines className="ex-draft" text={e.draft} cwd={cwd} />}
      {e.note && <Md className="small muted" text={e.note} cwd={cwd} />}
    </div>
  );
}
