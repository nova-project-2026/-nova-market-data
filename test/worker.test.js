import test from "node:test";
import assert from "node:assert/strict";
import worker from "../src/index.js";

const originalFetch = globalThis.fetch;

test.afterEach(() => {
  globalThis.fetch = originalFetch;
});

test("health endpoint reports read-only service", async () => {
  const response = await worker.fetch(new Request("https://nova.test/health"));
  const body = await response.json();
  assert.equal(response.status, 200);
  assert.equal(body.ok, true);
  assert.equal(body.trading_enabled, undefined);
  assert.equal(body.mode, "read-only");
});

test("unknown route returns 404", async () => {
  const response = await worker.fetch(new Request("https://nova.test/missing"));
  assert.equal(response.status, 404);
});

test("non-GET request is rejected", async () => {
  const response = await worker.fetch(new Request("https://nova.test/api/signals", { method: "POST" }));
  assert.equal(response.status, 405);
});

test("signals endpoint relays valid JSON and CORS headers", async () => {
  const payload = { generated_at: Date.now(), signals: [] };
  globalThis.fetch = async () => new Response(JSON.stringify(payload), { status: 200 });
  const response = await worker.fetch(new Request("https://nova.test/api/signals"));
  assert.equal(response.status, 200);
  assert.equal(response.headers.get("access-control-allow-origin"), "*");
  assert.deepEqual(await response.json(), payload);
});

test("upstream failure becomes 502", async () => {
  globalThis.fetch = async () => new Response("unavailable", { status: 503 });
  const response = await worker.fetch(new Request("https://nova.test/api/news"));
  assert.equal(response.status, 502);
  assert.equal((await response.json()).error, "upstream_unavailable");
});

test("invalid upstream JSON becomes 502", async () => {
  globalThis.fetch = async () => new Response("<html>error</html>", { status: 200 });
  const response = await worker.fetch(new Request("https://nova.test/api/news/state"));
  assert.equal(response.status, 502);
});

test("HEAD returns headers without a response body", async () => {
  globalThis.fetch = async () => new Response(JSON.stringify({ generated_at: Date.now(), signals: [] }), { status: 200 });
  const response = await worker.fetch(new Request("https://nova.test/api/signals", { method: "HEAD" }));
  assert.equal(response.status, 200);
  assert.equal(await response.text(), "");
  assert.equal(response.headers.get("content-type"), "application/json; charset=utf-8");
  assert.equal(response.headers.get("x-nova-freshness"), "fresh");
});

test("OPTIONS returns CORS preflight headers", async () => {
  const response = await worker.fetch(new Request("https://nova.test/api/signals", { method: "OPTIONS" }));
  assert.equal(response.status, 204);
  assert.equal(response.headers.get("access-control-allow-methods"), "GET, HEAD, OPTIONS");
});

test("stale market snapshot is rejected instead of relayed", async () => {
  globalThis.fetch = async () => new Response(JSON.stringify({
    generated_at: Date.now() - 26 * 60 * 1000,
    signals: []
  }), { status: 200 });
  const response = await worker.fetch(new Request("https://nova.test/api/signals"));
  assert.equal(response.status, 503);
  assert.equal((await response.json()).error, "snapshot_stale");
});

test("fresh snapshot exposes generation age headers", async () => {
  const generatedAt = Date.now() - 1000;
  globalThis.fetch = async () => new Response(JSON.stringify({
    generated_at: generatedAt,
    signals: []
  }), { status: 200 });
  const response = await worker.fetch(new Request("https://nova.test/api/signals"));
  assert.equal(response.status, 200);
  assert.equal(response.headers.get("x-nova-generated-at"), String(generatedAt));
  assert.equal(response.headers.get("x-nova-freshness"), "fresh");
});

test("snapshot without generated_at is rejected", async () => {
  globalThis.fetch = async () => new Response(JSON.stringify({ signals: [] }), { status: 200 });
  const response = await worker.fetch(new Request("https://nova.test/api/signals"));
  assert.equal(response.status, 502);
  assert.equal((await response.json()).error, "snapshot_timestamp_missing");
});
