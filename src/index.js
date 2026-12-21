const ORIGIN = "https://raw.githubusercontent.com/nova-project-2026/-nova-market-data/main";

const SOURCES = {
  "/api/signals": { path: "/signals.json", ttl: 20 },
  "/api/news": { path: "/news/events.json", ttl: 60 },
  "/api/news/state": { path: "/news/state.json", ttl: 60 }
};

function cors(headers = {}) {
  return {
    ...headers,
    "access-control-allow-origin": "*",
    "access-control-allow-methods": "GET, HEAD, OPTIONS",
    "access-control-allow-headers": "content-type",
    "access-control-max-age": "86400"
  };
}

function json(data, status = 200, extra = {}) {
  return new Response(JSON.stringify(data), {
    status,
    headers: cors({
      "content-type": "application/json; charset=utf-8",
      "cache-control": "no-store",
      ...extra
    })
  });
}

export default {
  async fetch(request) {
    const url = new URL(request.url);

    if (request.method === "OPTIONS") {
      return new Response(null, { status: 204, headers: cors() });
    }

    if (request.method !== "GET" && request.method !== "HEAD") {
      return json({ ok: false, error: "method_not_allowed" }, 405, { allow: "GET, HEAD, OPTIONS" });
    }

    if (url.pathname === "/" || url.pathname === "/health") {
      return json({
        service: "NOVA Market Edge",
        ok: true,
        mode: "read-only",
        upstream: "GitHub raw public snapshots",
        endpoints: Object.keys(SOURCES),
        generated_at: new Date().toISOString()
      });
    }

    const source = SOURCES[url.pathname];
    if (!source) return json({ ok: false, error: "not_found" }, 404);

    const upstreamUrl = ORIGIN + source.path;
    try {
      const upstream = await fetch(upstreamUrl, {
        headers: { "accept": "application/json" },
        cf: { cacheTtl: source.ttl, cacheEverything: true }
      });

      if (!upstream.ok) {
        return json({
          ok: false,
          error: "upstream_unavailable",
          upstream_status: upstream.status,
          endpoint: url.pathname
        }, 502, { "cache-control": "no-store" });
      }

      const body = await upstream.text();
      // Validate JSON before relaying it; never turn an upstream HTML error page into a successful API response.
      JSON.parse(body);
      return new Response(request.method === "HEAD" ? null : body, {
        status: 200,
        headers: cors({
          "content-type": "application/json; charset=utf-8",
          "cache-control": `public, max-age=${source.ttl}, s-maxage=${source.ttl}`,
          "x-nova-upstream": "github-raw"
        })
      });
    } catch (error) {
      return json({
        ok: false,
        error: "invalid_or_unreachable_upstream",
        endpoint: url.pathname
      }, 502);
    }
  }
};
