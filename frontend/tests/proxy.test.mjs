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

test(
  "Next.js proxies cases with the server key and reports dependency status",
  { timeout: 30000 },
  async (t) => {
    const requests = [];
    const backend = createServer((req, res) => {
      requests.push({ path: req.url, key: req.headers["x-api-key"], idempotency: req.headers["idempotency-key"] });
      res.setHeader("content-type", "application/json");
      if (req.url === "/api/v1/system/diagnostics")
        return res.end(
          JSON.stringify({
            ready: true,
            database: "ok",
            retrieval_corpus: "ok",
            model: "ok",
            model_name: "fixture",
            model_latency_ms: 4,
          }),
        );
      if (req.url === "/api/v1/support/cases") return res.end("[]");
      if (req.url === "/api/v1/support/analyze") return res.end(JSON.stringify({ case_id: "CASE-FIXTURE" }));
      res.statusCode = 404;
      res.end(JSON.stringify({ message: "Not found" }));
    });
    backend.listen(0, "127.0.0.1");
    await once(backend, "listening");
    t.after(() => { if (backend.listening) backend.close(); });
    const backendPort = backend.address().port;
    const frontendPort = await freePort();
    const child = spawn(
      process.execPath,
      [join(process.cwd(), process.env.NEXT_DIST_DIR || ".next", "standalone/server.js")],
      {
        cwd: process.cwd(),
        env: {
          ...process.env,
          PORT: String(frontendPort),
          HOSTNAME: "127.0.0.1",
          API_BASE_URL: `http://127.0.0.1:${backendPort}`,
          API_KEY: "server-only-test-key",
        },
        stdio: "ignore",
      },
    );
    t.after(() => child.kill());
    let ready = false;
    for (let attempt = 0; attempt < 60; attempt++) {
      try {
        const response = await fetch(`http://127.0.0.1:${frontendPort}/`);
        if (response.ok) {
          ready = true;
          break;
        }
      } catch {
        /* booting */
      }
      await delay(200);
    }
    assert.ok(ready, "Next.js server did not start");
    const status = await fetch(
      `http://127.0.0.1:${frontendPort}/api/status`,
    ).then((r) => r.json());
    assert.equal(status.ready, true);
    const cases = await fetch(
      `http://127.0.0.1:${frontendPort}/api/backend/support/cases`,
    );
    assert.equal(cases.status, 200);
    assert.deepEqual(await cases.json(), []);
    assert.equal(requests.length, 2);
    assert.ok(
      requests.every((request) => request.key === "server-only-test-key"),
    );
    const analyzed = await fetch(`http://127.0.0.1:${frontendPort}/api/backend/support/analyze`, {
      method: "POST",
      headers: { "Content-Type": "application/json", "Idempotency-Key": "fixture-request-001" },
      body: JSON.stringify({ customer_message: "Synthetic order" }),
    });
    assert.equal(analyzed.status, 200);
    assert.equal(requests.at(-1).idempotency, "fixture-request-001");
    for (const [path, body] of [["cases/CASE-1/turns", { customer_message: "More", expected_revision: 1 }], ["cases/CASE-1/reply", { reply: "Hi" }], ["cases/CASE-1/reject", { reason: "Wrong policy", expected_revision: 1 }], ["cases/CASE-1/copilot", { command: "summarize" }]]) {
      await fetch(`http://127.0.0.1:${frontendPort}/api/backend/support/${path}`, { method: "POST", headers: { "Idempotency-Key": "fixture-request-002" }, body: JSON.stringify(body) });
      assert.equal(requests.at(-1).path, `/api/v1/support/${path}`);
      assert.equal(requests.at(-1).idempotency, /turns|copilot/.test(path) ? "fixture-request-002" : undefined);
    }
    await fetch(`http://127.0.0.1:${frontendPort}/api/backend/support/activity?limit=5`);
    assert.equal(requests.at(-1).path, "/api/v1/support/activity?limit=5");
    const blocked = await fetch(
      `http://127.0.0.1:${frontendPort}/api/backend/unknown`,
    );
    assert.equal(blocked.status, 404);
    backend.close();
    backend.closeAllConnections();
    const down = await fetch(`http://127.0.0.1:${frontendPort}/api/backend/support/cases`);
    assert.equal(down.status, 503);
    const failure = await down.json();
    assert.equal(failure.error.code, "BACKEND_UNAVAILABLE");
    assert.equal(failure.error.retryable, true);
    assert.equal(failure.request_id, down.headers.get("x-request-id"));
  },
);
