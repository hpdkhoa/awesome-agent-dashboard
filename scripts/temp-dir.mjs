// TEMP_DIR from the environment or .env (a worktree has none of its own: the main checkout's), as bridge/agent_bridge/
// config.py use_temp_dir does it for the bridge. Not set: nothing changes. Not usable: says so, the machine's own stays.
import { mkdirSync, mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, isAbsolute, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const text = (p) => { try { return readFileSync(p, "utf8"); } catch { return ""; } };
const fromEnv = (repo) => /^[ \t]*TEMP_DIR[ \t]*=[ \t]*([^\r\n]*)/m.exec(text(join(repo, ".env")))?.[1].trim().replace(/^['"]|['"]$/g, "") ?? "";

export function mainCheckout(repo) {
  const m = /^gitdir:\s*(.+)/.exec(text(join(repo, ".git")));
  const dir = m && resolve(repo, m[1].trim());
  return dir && /[\\/]worktrees[\\/][^\\/]+$/.test(dir) ? dirname(dirname(dirname(dir))) : repo;
}

export function useTempDir(repo = fileURLToPath(new URL("..", import.meta.url))) {
  const want = process.env.TEMP_DIR || fromEnv(repo) || fromEnv(mainCheckout(repo));
  if (!want) return;
  try {
    if (!isAbsolute(want)) throw new Error("not a full path");
    mkdirSync(want, { recursive: true });
    rmSync(mkdtempSync(join(want, "aad-try-")), { recursive: true });
  } catch (e) {
    console.warn(`TEMP_DIR ${want} can't be used (${e.message}); temp files stay in ${tmpdir()}`);
    return;
  }
  for (const name of ["TEMP", "TMP", "TMPDIR"]) process.env[name] = want;
}
