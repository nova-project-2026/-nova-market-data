const ORIGIN = "https://raw.githubusercontent.com/nova-project-2026/-nova-market-data/main";
const MAX_SNAPSHOT_AGE_MS = 25 * 60 * 1000;

const SOURCES = {
  "/api/signals": { path: "/signals.json", ttl: 5, requireGeneratedAt: true, view: "all" },
  "/api/signals/confirmed": { path: "/signals.json", ttl: 5, requireGeneratedAt: true, view: "confirmed" },
  "/api/signals/waiting": { path: "/signals.json", ttl: 5, requireGeneratedAt: true, view: "waiting" },
  "/api/diagnostics": { path: "/signals.json", ttl: 5, requireGeneratedAt: true, view: "diagnostics" },
  "/api/news": { path: "/news/events.json", ttl: 10, requireGeneratedAt: true },
  "/api/news/state": { path: "/news/state.json", ttl: 10, requireGeneratedAt: false }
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
    if (request.method === "OPTIONS") return new Response(null, { status: 204, headers: cors() });
    if (request.method !== "GET" && request.method !== "HEAD") {
      return json({ ok: false, error: "method_not_allowed" }, 405, { allow: "GET, HEAD, OPTIONS" });
    }
    if (url.pathname === "/" || url.pathname === "/health") {
      return json({
        service: "NOVA Market Edge", ok: true, mode: "read-only",
        upstream: "GitHub raw public snapshots", endpoints: Object.keys(SOURCES),
        generated_at: new Date().toISOString()
      });
    }
    const source = SOURCES[url.pathname];
    if (!source) return json({ ok: false, error: "not_found" }, 404);

    try {
      const upstream = await fetch(ORIGIN + source.path, {
        headers: { accept: "application/json" },
        cf: { cacheTtl: source.ttl, cacheEverything: true }
      });
      if (!upstream.ok) {
        return json({ ok: false, error: "upstream_unavailable", upstream_status: upstream.status, endpoint: url.pathname }, 502);
      }
      const body = await upstream.text();
      let payload;
      try { payload = JSON.parse(body); }
      catch { return json({ ok: false, error: "invalid_upstream_json", endpoint: url.pathname }, 502); }
      if (!payload || typeof payload !== "object" || Array.isArray(payload)) {
        return json({ ok: false, error: "invalid_upstream_schema", endpoint: url.pathname }, 502);
      }

      let freshnessHeaders = {};
      if (source.requireGeneratedAt) {
        const generatedAt = Number(payload.generated_at);
        if (!Number.isFinite(generatedAt) || generatedAt <= 0) {
          return json({ ok: false, error: "snapshot_timestamp_missing", endpoint: url.pathname }, 502);
        }
        const ageMs = Date.now() - generatedAt;
        if (ageMs < -5 * 60 * 1000) {
          return json({ ok: false, error: "snapshot_timestamp_in_future", endpoint: url.pathname }, 502);
        }
        if (ageMs > MAX_SNAPSHOT_AGE_MS) {
          return json({
            ok: false, error: "snapshot_stale", endpoint: url.pathname,
            generated_at: generatedAt, age_seconds: Math.floor(ageMs / 1000),
            max_age_seconds: MAX_SNAPSHOT_AGE_MS / 1000
          }, 503, { "retry-after": "60" });
        }
        freshnessHeaders = {
          "x-nova-generated-at": String(generatedAt),
          "x-nova-age-seconds": String(Math.max(0, Math.floor(ageMs / 1000))),
          "x-nova-freshness": "fresh"
        };
      }
      let responsePayload = payload;
      if (source.view === "confirmed") {
        const signals = Array.isArray(payload.signals) ? payload.signals.filter(x => x && x.confirmed === true) : [];
        responsePayload = { ...payload, signals, signals_count: signals.length, confirmed_count: signals.length };
      } else if (source.view === "waiting") {
        const signals = Array.isArray(payload.signals) ? payload.signals.filter(x => x && x.confirmed !== true) : [];
        responsePayload = { ...payload, signals, signals_count: signals.length, waiting_count: signals.length };
      } else if (source.view === "diagnostics") {
        responsePayload = {
          generated_at: payload.generated_at,
          rejected_candidate_count: Number(payload.rejected_candidate_count || 0),
          rejected_candidates: Array.isArray(payload.rejected_candidates) ? payload.rejected_candidates : [],
          interval_status: payload.interval_status || {},
          symbol_errors: payload.symbol_errors || {}
        };
      }
      const responseBody = source.view && source.view !== "all" ? JSON.stringify(responsePayload) : body;
      return new Response(request.method === "HEAD" ? null : responseBody, {
        status: 200,
        headers: cors({
          "content-type": "application/json; charset=utf-8",
          "cache-control": "public, max-age=5, s-maxage=5",
          "x-nova-upstream": "github-raw",
          ...freshnessHeaders
        })
      });
    } catch {
      return json({ ok: false, error: "upstream_unreachable", endpoint: url.pathname }, 502);
    }
  }
};
