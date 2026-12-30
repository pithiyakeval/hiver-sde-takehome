import { test } from "node:test";
import assert from "node:assert/strict";
import { createServer } from "node:http";
import { spawn } from "node:child_process";
import { once } from "node:events";
import { setTimeout as delay } from "node:timers/promises";
import { join } from "node:path";

async function freePort() {
  const server = createServer();
  server.listen(0, "127.0.0.1");
  await once(server, "listening");
  const port = server.address().port;
  server.close();
  await once(server, "close");
  return port;
}

test("operator session protects the API proxy", { timeout: 30000 }, async (t) => {
  const token = "synthetic-operator-token-for-local-test";
  const seen = [];
  const backend = createServer((req, res) => {
    seen.push({ url: req.url, authorization: req.headers.authorization, key: req.headers["x-api-key"] });
    res.setHeader("content-type", "application/json");
    if (req.headers.authorization !== `Bearer ${token}` || req.headers["x-api-key"] !== "private-server-key") {
      res.statusCode = 401;
      return res.end("{}");
    }
    if (req.url === "/api/v1/operator/me") return res.end(JSON.stringify({ id: "alice", workspace_id: "demo" }));
    if (req.url === "/api/v1/support/cases") return res.end("[]");
    res.statusCode = 404;
    res.end("{}");
  });
  backend.listen(0, "127.0.0.1");
  await once(backend, "listening");
  t.after(() => backend.close());
  const port = await freePort();
  const app = spawn(process.execPath, [join(process.cwd(), process.env.NEXT_DIST_DIR || ".next", "standalone/server.js")], {
    cwd: process.cwd(),
    env: { ...process.env, PORT: String(port), HOSTNAME: "127.0.0.1", API_BASE_URL: `http://127.0.0.1:${backend.address().port}`, API_KEY: "private-server-key", OPERATOR_AUTH_REQUIRED: "true", SESSION_SECRET: "a-long-local-test-secret-of-at-least-32-characters" },
    stdio: "ignore",
  });
  t.after(() => app.kill());
  for (let i = 0; i < 60; i++) {
    try { if ((await fetch(`http://127.0.0.1:${port}/`)).ok) break; } catch {}
    await delay(200);
  }
  const base = `http://127.0.0.1:${port}`;
  assert.equal((await fetch(`${base}/api/backend/support/cases`)).status, 401);
  assert.equal((await fetch(`${base}/api/session`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ token: "invalid-token-long-enough-for-validation" }) })).status, 401);
  const login = await fetch(`${base}/api/session`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ token }) });
  assert.equal(login.status, 200);
  assert.equal((await login.json()).id, "alice");
  const cookie = login.headers.get("set-cookie");
  assert.match(cookie, /HttpOnly/i);
  assert.match(cookie, /SameSite=strict/i);
  assert.equal((await fetch(`${base}/api/backend/support/cases`, { headers: { Cookie: cookie } })).status, 200);
  assert.equal((await fetch(`${base}/api/session`, { headers: { Cookie: cookie } })).status, 200);
  assert.equal(seen.at(-2).authorization, `Bearer ${token}`);
});
