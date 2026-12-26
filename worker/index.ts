// The site's Worker. It serves the built page from ./dist.
// The price routes (/api/fx/*, /api/gold/*) moved to hpdkhoa/personal-tools with Money and Rates
// (the owner, 2026-12-26: "B. Tabs and routes out, hayaku moved"); /api/* answers 404 here.
type Env = { ASSETS: { fetch(request: Request): Promise<Response> } };

export default {
  async fetch(request: Request, env: Env): Promise<Response> {
    if (new URL(request.url).pathname.startsWith("/api/"))
      return new Response(JSON.stringify({ error: "not found" }), { status: 404, headers: { "content-type": "application/json; charset=utf-8" } });
    return env.ASSETS.fetch(request);
  },
};
