// Fuel relay (Cloudflare Worker, free plan). Every 30 minutes it fetches every UK forecourt's prices from the
// government Fuel Finder API and stores each 500-station batch in KV untouched (no parsing, to stay inside the
// free CPU limit). Station details are refreshed once a day. The app downloads /prices and /stations and joins
// them by node_id. Fuel Finder answers Cloudflare but not GitHub's servers, so all fetching happens here.
// Secrets: FF_ID, FF_SECRET. KV binding: FUEL. Keys: p1..pN (prices, expire after 3 h), s1..sN (stations, 3 days).

const BASE = "https://www.fuel-finder.service.gov.uk";
const UA = "GCDevelopment-FuelPrices/1.0 (+https://gavla.github.io/gc-dev/)";

async function token(env) {
  const r = await fetch(`${BASE}/api/v1/oauth/generate_access_token`, {
    method: "POST", headers: { "content-type": "application/json", accept: "application/json", "user-agent": UA },
    body: JSON.stringify({ client_id: env.FF_ID, client_secret: env.FF_SECRET }),
  });
  if (!r.ok) throw new Error(`token ${r.status}`);
  const j = await r.json();
  return (j.data || j).access_token;
}

const sleep = ms => new Promise(r => setTimeout(r, ms));

// Streams batch 1, 2, 3... into KV until the API says the batch doesn't exist (404).
async function copyBatches(env, tok, path, prefix, ttl) {
  let n = 1;
  for (; n <= 40; n++) {
    let r;
    for (let attempt = 0; attempt < 3; attempt++) {
      r = await fetch(`${BASE}${path}?batch-number=${n}`, { headers: { authorization: `Bearer ${tok}`, accept: "application/json", "user-agent": UA } });
      if (r.status !== 429) break;
      await sleep(4000 * (attempt + 1));
    }
    if (r.status === 404) break;
    if (!r.ok) throw new Error(`${prefix}${n} ${r.status}`);
    await env.FUEL.put(`${prefix}${n}`, r.body, { expirationTtl: ttl });
    await sleep(700);   // one request at a time, well under 100 a minute
  }
  return n - 1;
}

async function refresh(env) {
  const tok = await token(env);
  await copyBatches(env, tok, "/api/v1/pfs/fuel-prices", "p", 3 * 3600);
  // station details: once a day (03:00-03:29 UTC run), or if they're missing
  const now = new Date();
  if ((now.getUTCHours() === 3 && now.getUTCMinutes() < 30) || !(await env.FUEL.get("s1", { type: "stream" }))) {
    await copyBatches(env, tok, "/api/v1/pfs", "s", 3 * 86400);
  }
}

// Serves [batch1,batch2,...] by streaming the stored batches back to back, with a short edge cache.
async function serve(env, prefix, ctx, request) {
  const cache = caches.default;
  const key = new Request(new URL(`/${prefix}-cache-v1`, request.url).toString());
  const hit = await cache.match(key);
  if (hit) return hit;
  const parts = [];
  for (let n = 1; n <= 40; n++) {
    const v = await env.FUEL.get(`${prefix}${n}`, { type: "arrayBuffer" });
    if (!v) break;
    parts.push(new Uint8Array(v));
  }
  const enc = new TextEncoder();
  const chunks = [enc.encode("[")];
  parts.forEach((p, i) => { if (i) chunks.push(enc.encode(",")); chunks.push(p); });
  chunks.push(enc.encode("]"));
  const body = new Blob(chunks);
  const res = new Response(body, { headers: { "content-type": "application/json", "cache-control": `public, max-age=${prefix === "p" ? 600 : 21600}`, "x-batches": String(parts.length) } });
  if (parts.length) ctx.waitUntil(cache.put(key, res.clone()));   // never cache "no data yet"
  return res;
}

export default {
  async scheduled(event, env, ctx) {
    ctx.waitUntil(refresh(env));
  },
  async fetch(request, env, ctx) {
    const url = new URL(request.url);
    if (request.method !== "GET") return new Response("GET only", { status: 405 });
    if (url.pathname === "/prices") return serve(env, "p", ctx, request);
    if (url.pathname === "/stations") return serve(env, "s", ctx, request);
    return new Response("not found", { status: 404 });
  },
};
