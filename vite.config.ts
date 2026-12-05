import { defineConfig, type Plugin } from "vite";
import react from "@vitejs/plugin-react";
import { fileURLToPath } from "node:url";
import { priceRoute } from "./worker/index";

// `npm run dev` only: answer the price routes with the same code the Worker runs, so the local page can sync rates.
function devRates(): Plugin {
  const store = new Map<string, { res: Response; at: number }>();
  const cache = {
    match: async (k: Request) => {
      const hit = store.get(k.url);
      return hit && Date.now() - hit.at < 300_000 ? hit.res.clone() : undefined;
    },
    put: async (k: Request, res: Response) => void store.set(k.url, { res, at: Date.now() }),
  };
  return {
    name: "dev-rates",
    configureServer(server) {
      server.middlewares.use("/api", async (req, res, next) => {
        const route = priceRoute("/api" + (req.url ?? "").split("?")[0], cache);
        if (!route) return next();
        const r = await route;
        res.statusCode = r.status;
        res.setHeader("content-type", r.headers.get("content-type") ?? "application/json");
        res.end(await r.text());
      });
    },
  };
}

// Packages go in their own files (the page split, 2026-12-05): a deploy that changes only the page's own code leaves
// them unchanged, so the browser keeps its cached copy. Firebase, React and the markdown reader are 78% of the page.
function packageFile(id: string): string | undefined {
  const p = id.replace(/\\/g, "/");
  if (!p.includes("/node_modules/")) return undefined;
  if (/\/node_modules\/(@firebase|firebase|idb|tslib)\//.test(p)) return "firebase";
  if (/\/node_modules\/(react|react-dom|scheduler)\//.test(p)) return "react";
  return "markdown";
}

// The page lives in web/; .env sits at the repo root; Cloudflare serves dist/ and runs worker/index.ts for /api/*.
export default defineConfig({
  root: fileURLToPath(new URL("web", import.meta.url)),
  envDir: "..",
  plugins: [react(), devRates()],
  build: { outDir: "../dist", emptyOutDir: true, rollupOptions: { output: { manualChunks: packageFile } } },
});
