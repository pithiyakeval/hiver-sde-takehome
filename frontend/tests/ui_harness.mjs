// Runs the built UI against a small fixture API. Shared by the ui_*.test.mjs files.
import { test, before, after } from "node:test";
import assert from "node:assert/strict";
import { createServer } from "node:http";
import { spawn } from "node:child_process";
import { once } from "node:events";
import { setTimeout as delay } from "node:timers/promises";
import { join } from "node:path";
import { existsSync } from "node:fs";
import { chromium } from "playwright-core";

export const QUERY = "I cannot sign in to my sample account.";
const now = () => new Date().toISOString();
const stage = (name, status = "succeeded") => ({ name, outcome: "Fixture", duration_ms: 3, status });
const workflow = (turn, extra = {}) => ({
  trace_id: "fixture-trace-0001", decision: "HUMAN_REVIEW", decision_summary: "Account access needs a verified specialist.", risk_level: "high",
  reason_codes: ["sensitive_intent"], observed_facts: ["Cannot sign in"], missing_information: [], claim_validation: "passed", confidence_calibration: "uncalibrated",
  customer_goal: "Sign in again", turn, model_version: "DeterministicResponseGenerator", stages: [stage("understand"), stage("correct", "skipped")],
  decision_factors: [{ kind: "fact", text: "Cannot sign in", source_id: "customer-message" }, { kind: "policy", text: "Specialists handle account access.", source_id: "ACC-01" }],
  resolution_plan: [{ action: "Verify the customer", owner: "reviewer", condition: "Before any account help" }],
  validation_checks: [{ name: "tone", passed: true, detail: "Tone is fine" }], evidence: [
    { id: "ACC-01", source_type: "approved_policy", title: "Account access", version: "1.0", summary: "Specialists handle account access.", similarity: 0.4, limitation: "Fictional policy", cited: true },
    { id: "customer-message", source_type: "customer_message", title: "Latest message", summary: "Cannot sign in", limitation: "Unverified", cited: false }], ...extra,
});

export let state;
let app, backend, browser;
export let base;
const reset = () => { state = { case: null, messages: [], events: [], analyzeKeys: [], turnKeys: [], analyzeReplies: [], degraded: false, others: [], copilot: [], copilotCalls: 0, overviewDelay: 0, stopped: 0, listFails: 0, role: "reviewer" }; };
export const fail = (res, status, code, message, retryable, headers = {}) => {
  res.writeHead(status, { "content-type": "application/json", "x-request-id": "req-fixture-1", ...headers });
  res.end(JSON.stringify({ error: { code, message, retryable }, request_id: "req-fixture-1" }));
};
export function addTurn(text, status = "ESCALATED") {
  const revision = (state.case?.draft_revision ?? 0) + 1;
  const flow = workflow(revision, state.degraded ? { degraded: true, degraded_reason: "model_unavailable" } : {});
  state.case = {
    case_id: "CASE-TEST001", customer_message: state.case?.customer_message ?? text, status, intent: "account_or_access", intent_confidence: 0.9,
    classification_reason: "Sign-in problem.", draft_response: `Draft for turn ${revision}`, draft_revision: revision, generation_model: "fixture", grounded: true,
    escalation: { should_escalate: true, reason: "Needs a specialist.", reason_code: "sensitive_intent" }, retrieved_cases: [], workflow: flow, title: "Sign in again", risk_level: "high", priority: "high", created_at: now(), updated_at: now(),
    performance: { classification_ms: 1, retrieval_ms: 1, generation_ms: 1, escalation_ms: 1, total_ms: 4 },
  };
  const next = state.messages.length;
  state.messages.push({ id: `m${next}`, sequence: next + 1, kind: "CUSTOMER", provenance: "synthetic_customer", content: text, draft_revision: null, created_at: now() },
    { id: `m${next + 1}`, sequence: next + 2, kind: "AGENT_DRAFT", provenance: "agent_proposal", content: state.case.draft_response, draft_revision: revision, created_at: now(), workflow: flow });
  state.events.push({ event_type: "CASE_CREATED", actor: "system", created_at: now() });
}

before(async () => {
  reset();
  backend = createServer(async (req, res) => {
    let raw = "";
    for await (const chunk of req) raw += chunk;
    const body = raw ? JSON.parse(raw) : {};
    const url = req.url.replace("/api/v1", "");
    const json = (value) => { res.setHeader("content-type", "application/json"); res.end(JSON.stringify(value)); };
    if (url === "/system/diagnostics") return json({ ready: true, database: "ok", retrieval_corpus: "ok", model: "synthetic", model_name: "Policy composer (no language model)", model_latency_ms: null, mode: "synthetic_demo" });
    if (url === "/support/overview" && state.overviewDelay) await delay(state.overviewDelay);
    if (url === "/support/overview") return json({ total_cases: state.case ? 1 : 0, status_counts: state.case ? { [state.case.status]: 1 } : {}, escalation_rate: null, average_response_ms: null, scope: "workspace_all_time" });
    if (url.startsWith("/support/activity")) return json(state.events.map((event) => ({ ...event, case_id: "CASE-TEST001", title: "Sign in again", draft_revision: 1 })));
    if (url.startsWith("/support/cases?")) {
      if (state.listFails) { state.listFails--; return fail(res, 503, "BACKEND_UNAVAILABLE", "The support service isn't responding.", true); }
      const params = new URL(url, "http://x").searchParams;
      return json([state.case, ...state.others].filter((item) => item && (!params.get("status") || item.status === params.get("status")) && (!params.get("q") || `${item.title} ${item.customer_message}`.toLowerCase().includes(params.get("q").toLowerCase()))));
    }
    if (url.startsWith("/support/progress/")) return json([stage("understand"), stage("generate", "running"), stage("validate", "pending")]);
    if (url === "/support/analyze") {
      state.analyzeKeys.push(req.headers["idempotency-key"]);
      const reply = state.analyzeReplies.shift();
      if (reply) return reply(res);
      await delay(700);
      addTurn(body.customer_message);
      return json(state.case);
    }
    if (url.startsWith("/support/cases/CASE-TEST001") && state.case) {
      const action = url.split("/")[4];
      if (!action) return json(state.case);
      if (action === "messages") return json(state.messages);
      if (action === "events") return json(state.events);
      if (action === "copilot") {
        state.copilotCalls++;
        const next = state.copilot.shift();
        if (next) return next(res);
        const draft = body.command === "draft_reply";
        return json({ case_id: "CASE-TEST001", draft_revision: state.case.draft_revision, command: body.command ?? null, supported: !!body.command, answered_by: draft ? "policy_composer" : "case_record", text: body.command ? `Answer to ${body.command}` : "I can't do that.",
          sources: draft ? [{ id: "ACC-01", title: "Account access", version: "1.0", excerpt: "Specialists handle account access.", cited: true }] : [], suggestion: draft ? { reply: "A suggested reply", same_as_current: false, failed_checks: [] } : null });
      }
      if (action === "approve" || action === "reject") {
        if (body.expected_revision !== state.case.draft_revision) return fail(res, 409, "CONFLICT", "The draft changed. Reload the case.", false);
        state.case = { ...state.case, status: action === "approve" ? "AUTO_HANDLED" : "ESCALATED" };
        state.events.push({ event_type: action === "approve" ? "CASE_APPROVED" : "DRAFT_REJECTED", actor: "tester", created_at: now(), metadata: { reason: body.reason, draft_revision: state.case.draft_revision } });
        return json(state.case);
      }
      if (action === "turns") {
        state.turnKeys.push(req.headers["idempotency-key"]);
        if (body.expected_revision !== state.case.draft_revision) return fail(res, 409, "CASE_CHANGED", "This case changed since you opened it.", false);
        addTurn(body.customer_message);
        return json(state.case);
      }
    }
    return fail(res, 404, "NOT_FOUND", "Not found", false);
  });
  backend.listen(0, "127.0.0.1");
  await once(backend, "listening");
  const probe = createServer().listen(0, "127.0.0.1");
  await once(probe, "listening");
  const port = probe.address().port;
  probe.close();
  await once(probe, "close");
  app = spawn(process.execPath, [join(process.cwd(), process.env.NEXT_DIST_DIR || ".next", "standalone/server.js")], {
    env: { ...process.env, PORT: String(port), HOSTNAME: "127.0.0.1", API_BASE_URL: `http://127.0.0.1:${backend.address().port}` }, stdio: "ignore",
  });
  base = `http://127.0.0.1:${port}`;
  let ready = false;
  for (let i = 0; i < 100 && !ready; i++) { ready = await fetch(base).then((r) => r.ok, () => false); if (!ready) await delay(150); }
  assert.ok(ready, "Next.js did not start");
  const executablePath = [process.env.CHROME_PATH, "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe", "C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe", "/usr/bin/google-chrome", "/usr/bin/chromium"].find((path) => path && existsSync(path));
  assert.ok(executablePath, "Set CHROME_PATH to an installed Chrome or Chromium executable");
  browser = await chromium.launch({ executablePath, headless: true, args: ["--no-sandbox"] });
});
after(async () => { await browser?.close(); app?.kill(); backend?.close(); backend?.closeAllConnections(); });

export async function open({ role, keep, ...options } = {}) {
  if (!keep) reset();
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 }, ...options });
  const page = await context.newPage();
  page.setDefaultTimeout(8000);
  if (role) await page.route("**/api/session", (route) => route.fulfill({ json: { id: "tester", workspace_id: "demo", role } }));
  await page.goto(base);
  await page.getByRole("heading", { name: "Dashboard" }).waitFor();
  return page;
}
export const draft = (page) => page.locator(".draft-card > .reply-text");
export async function submitNew(page, text = QUERY) {
  await page.getByRole("button", { name: "New case" }).click();
  await page.getByRole("textbox", { name: "Customer message" }).fill(text);
  await page.getByRole("button", { name: "Analyze message" }).click();
}
export async function openSaved(options, status = "READY_FOR_REVIEW") {
  const page = await open(options);
  addTurn(QUERY, status);
  await page.goto(`${base}/?case=CASE-TEST001`);
  await draft(page).waitFor();
  return page;
}
export const inside = (page, selector) => page.evaluate((s) => !!document.activeElement?.closest(s), selector);
export const ui = (name, body) => test(name, { timeout: 40000 }, async () => { let page; try { page = await body(); } finally { for (const context of browser.contexts()) await context.close(); } });

