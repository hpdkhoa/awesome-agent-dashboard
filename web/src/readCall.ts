// The call of an approval card, read for people: the bridge posts it as JSON (inbox.py inbox_approve).

/** A JSON text cut in the middle, closed again: at the cut (a half escape is dropped, then the open string and brackets
 *  end), and at its last comma, for a cut inside a field's name or before its value. */
function closeJson(s: string): string[] {
  const ends: string[] = [];
  const close = (body: string) => body + [...ends].reverse().join("");
  let inText = false, atComma = "";
  for (let i = 0; i < s.length; i++) {
    const c = s[i];
    if (inText && c === "\\") {
      const n = s[i + 1] === "u" ? 6 : 2;
      if (i + n > s.length) { s = s.slice(0, i); break; }
      i += n - 1;
    } else if (c === '"') inText = !inText;
    else if (inText) continue;
    else if (c === "{" || c === "[") ends.push(c === "{" ? "}" : "]");
    else if (c === "}" || c === "]") ends.pop();
    else if (c === ",") atComma = close(s.slice(0, i));
  }
  return [close(inText ? s + '"' : s), atComma];
}

/** The call's fields. cut: the bridge kept only the first 3500 characters, so the last field may end early or miss.
 *  null: not a JSON object, or cut before its first field ends; the page then shows the text as it came. */
export function readCall(text: string): { input: Record<string, unknown>; cut: boolean } | null {
  for (const [n, t] of [text, ...closeJson(text)].entries()) {
    try {
      const v: unknown = JSON.parse(t);
      return v && typeof v === "object" && !Array.isArray(v) ? { input: v as Record<string, unknown>, cut: n > 0 } : null;
    } catch { /* cut, or not JSON */ }
  }
  return null;
}

const SAYS: Record<string, string> = {
  Write: "Write a file", write_file: "Write a file", Edit: "Change a file", MultiEdit: "Change a file", NotebookEdit: "Change a notebook",
  Read: "Read a file", read_file: "Read a file", Bash: "Run a command", PowerShell: "Run a command", run_command: "Run a command",
  WebFetch: "Read a web page", WebSearch: "Search the web", Agent: "Start a subagent", Task: "Start a subagent",
};
/** What the call does, in words: "Run a command"; another tool by its name: "Use plan start (agent-inbox)". */
export function callTitle(tool?: string): string {
  if (!tool) return "The call";
  const mcp = /^mcp__(.+?)__(.+)$/.exec(tool);
  return SAYS[tool] ?? (mcp ? `Use ${mcp[2].replace(/_/g, " ")} (${mcp[1]})` : `Use ${tool}`);
}

/** A field's name in words: "file_path" and "runInBackground" read "File path" and "Run in background". */
export const fieldName = (k: string) => {
  const w = k.replace(/_/g, " ").replace(/([a-z])([A-Z])/g, "$1 $2").toLowerCase();
  return w.charAt(0).toUpperCase() + w.slice(1);
};
