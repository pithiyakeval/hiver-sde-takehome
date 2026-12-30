// Drives the real UI, API and database in a browser. Use a scratch database: it creates cases.
//   LIVE_STACK_URL=http://127.0.0.1:3100 SCREENSHOT_DIR=../artifacts/screenshots npm run test:live
// LIVE_STACK_SERIAL=1 runs one section at a time, for a local language model that can't take parallel requests.
import assert from "node:assert/strict";
import { existsSync, mkdirSync } from "node:fs";
import { join } from "node:path";
import { chromium } from "playwright-core";

const base = process.env.LIVE_STACK_URL || "http://localhost:3000";
const shots = process.env.SCREENSHOT_DIR;
const wait = Number(process.env.LIVE_STACK_TIMEOUT_MS || 20000);
const executablePath = [process.env.CHROME_PATH, "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe", "C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe", "/usr/bin/google-chrome", "/usr/bin/chromium"].find((path) => path && existsSync(path));
assert.ok(executablePath, "Chrome or Chromium is required");
if (shots) mkdirSync(shots, { recursive: true });
const browser = await chromium.launch({ executablePath, headless: true, args: ["--no-sandbox"] });
const errors = [];
const LONG = `${"The parcel page keeps changing and I have copied everything I can see. ".repeat(14)}${"x".repeat(180)}`;

async function open({ width = 1440, height = 960, theme = "light", ...options } = {}) {
  const context = await browser.newContext({ viewport: { width, height }, ...options });
  if (theme === "midnight") await context.addInitScript(() => localStorage.setItem("hiver-theme", "midnight"));
  const page = await context.newPage();
  page.setDefaultTimeout(wait);
  page.on("pageerror", (error) => errors.push(error.message));
  page.on("console", (message) => { if (message.type() === "error" && !/50[03]|409/.test(message.text())) errors.push(message.text()); });
  await page.goto(base);
  await page.getByRole("heading", { name: "Dashboard" }).waitFor();
  return page;
}
const shot = async (page, name) => { if (shots) { await page.waitForTimeout(400); await page.screenshot({ path: join(shots, `${name}.png`) }); } };
const reply = (page) => page.locator(".draft-card > .reply-text").innerText();
const caseId = (page) => new URL(page.url()).searchParams.get("case");
const call = (page, path) => page.evaluate((url) => fetch(`/api/backend/support/${url}`).then((response) => response.json()), path);
async function start(page, text) {
  await page.getByRole("button", { name: "New case" }).click();
  await page.getByRole("textbox", { name: "Customer message" }).fill(text);
  await page.getByRole("button", { name: "Analyze message" }).click();
  await page.locator(".draft-card > .reply-text").waitFor();
}
async function follow(page, text) {
  const count = await page.locator('.thread > [data-kind="CUSTOMER"]').count();
  await page.getByRole("textbox", { name: "Simulated customer reply" }).fill(text);
  await page.getByRole("button", { name: "Add customer reply" }).click();
  await page.locator('.thread > [data-kind="CUSTOMER"]').nth(count).waitFor();
}
const fits = async (page, where) => {
  const wide = await page.evaluate(() => {
    const out = [];
    if (document.documentElement.scrollWidth > innerWidth) out.push("page");
    for (const selector of [".main-page", ".case-hero", ".hero-facts", ".conversation-scroll", ".inspector-scroll", ".case-list-scroll", ".copilot-scroll", ".sidebar"]) for (const node of document.querySelectorAll(selector)) if (node.scrollWidth > node.clientWidth + 1) out.push(selector);
    return out;
  });
  assert.deepEqual(wide, [], `sideways scrolling: ${where}`);
};
/** Text contrast against the nearest solid background. Large text needs 3:1, the rest 4.5:1. */
const contrast = async (page, where) => {
  await page.waitForTimeout(450);
  const low = await page.evaluate(() => {
    const parse = (value) => { const parts = value.match(/[\d.]+/g)?.map(Number) ?? [0, 0, 0, 0]; return parts.length < 4 ? [...parts, 1] : parts; };
    const lum = ([r, g, b]) => [r, g, b].map((v) => v / 255).map((v) => v <= .04045 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4).reduce((sum, v, i) => sum + v * [.2126, .7152, .0722][i], 0);
    const seen = new Set();
    for (const node of document.querySelectorAll("body *")) {
      if (![...node.childNodes].some((child) => child.nodeType === 3 && child.textContent.trim()) || !node.checkVisibility({ opacityProperty: true, visibilityProperty: true })) continue;
      const box = node.getBoundingClientRect();
      if (box.width < 2 || box.height < 2 || node.closest(":disabled, .sr-only, [aria-hidden=true]")) continue;
      let host = node, image = false;
      while (host && parse(getComputedStyle(host).backgroundColor)[3] < 1) { if (getComputedStyle(host).backgroundImage !== "none") image = true; host = host.parentElement; }
      if (image) continue;
      const style = getComputedStyle(node), a = lum(parse(style.color)), b = lum(parse(getComputedStyle(host ?? document.body).backgroundColor));
      const ratio = (Math.max(a, b) + .05) / (Math.min(a, b) + .05), size = parseFloat(style.fontSize);
      if (ratio < (size >= 24 || size >= 18.6 && Number(style.fontWeight) >= 700 ? 3 : 4.5)) seen.add(`${node.tagName}.${node.className} "${node.textContent.trim().slice(0, 24)}" ${ratio.toFixed(2)}`);
    }
    return [...seen];
  });
  assert.deepEqual(low, [], `low contrast: ${where}`);
};

const sections = {
  "sign-in case: explanation, follow-ups, specialist reply, resolve, reload": async () => {
    const page = await open();
    await start(page, "I cannot sign in to my sample account.");
    assert.equal(await page.locator(".failure").count(), 0);
    assert.equal(await page.getByTestId("decision-badge").innerText(), "Human review");
    const first = await reply(page);
    await follow(page, "I already used account recovery, but the reset email never arrived.");
    assert.notEqual(await reply(page), first);
    assert.doesNotMatch(await reply(page), /please use the account recovery option/i);
    await follow(page, "I checked spam too. There is an error that says account locked.");
    await page.locator(`[data-card="evidence"]`).click();
    await page.locator(".evidence-item summary").first().click();
    await shot(page, "inspector-evidence");
    await page.locator(`[data-card="timeline"]`).click();
    assert.equal(await page.locator('[data-stage="human_review"]').getAttribute("data-status"), "waiting");
    await shot(page, "inspector-activity");
    await page.reload();
    await page.locator('.thread > [data-kind="CUSTOMER"]').nth(2).waitFor();
    await page.getByRole("button", { name: "Write specialist reply" }).click();
    await page.getByRole("textbox", { name: "Specialist reply" }).fill("Thanks for waiting. Please complete the secure identity check so we can review the lock with you.");
    assert.ok(await page.getByRole("button", { name: "Save reply" }).isDisabled());
    await page.getByRole("checkbox").check();
    await page.getByRole("button", { name: "Save reply" }).click();
    await page.locator('[data-kind="SPECIALIST_REPLY"]').waitFor();
    await page.getByRole("button", { name: "Mark resolved" }).click();
    await page.getByText("Case resolved. A new").waitFor();
    await page.locator(`[data-card="timeline"]`).click();
    assert.equal(await page.locator('[data-stage="case_outcome"]').getAttribute("data-status"), "succeeded");
    await page.reload();
    await page.getByText("Case resolved. A new").waitFor();
    return page;
  },
  "edit, approve the current revision, and a stale approval is refused": async () => {
    const page = await open();
    await start(page, "Where can I see the latest status of my fictional order?");
    await page.getByRole("button", { name: "Edit draft" }).click();
    await page.getByRole("textbox", { name: "Edit draft reply" }).fill("Please open Order details in your demo account to see the latest status.");
    await page.getByRole("button", { name: "Save revision" }).click();
    await page.getByRole("button", { name: "Approve draft 2" }).waitFor();
    const other = await page.context().newPage();
    await other.goto(page.url());
    await other.getByRole("button", { name: "Edit draft" }).click();
    await other.getByRole("textbox", { name: "Edit draft reply" }).fill("Please open Order details to see the latest status. The date shown there is current.");
    await other.getByRole("button", { name: "Save revision" }).click();
    await other.getByRole("button", { name: "Approve draft 3" }).waitFor();
    await page.getByRole("button", { name: "Approve draft 2" }).click();
    await page.getByRole("button", { name: "Reload case" }).waitFor();
    assert.equal((await call(page, `cases/${caseId(page)}`)).status, "READY_FOR_REVIEW", "the stale approval changed nothing");
    await page.getByRole("button", { name: "Reload case" }).click();
    await page.getByRole("button", { name: "Approve draft 3" }).waitFor();
    await page.getByRole("button", { name: "Revision history" }).click();
    assert.equal(await page.locator(".revisions li").count(), 3);
    await shot(page, "revision-history");
    await page.keyboard.press("Escape");
    await page.getByRole("button", { name: "Approve draft 3" }).click();
    await page.locator('[data-kind="APPROVED_REPLY"]').waitFor();
    assert.match(await page.locator('[data-kind="APPROVED_REPLY"]').innerText(), /Not sent[\s\S]*The date shown there is current/);
    await follow(page, "It has said processing for a week and nobody replied to me.");
    assert.notEqual(await page.getByTestId("case-status").innerText(), "Approved, not sent", "the old approval does not cover the new draft");
    return page;
  },
  "reject with a reason, kept in the audit history": async () => {
    const page = await open();
    await start(page, "Where can I see the latest status of my fictional order?");
    await page.getByRole("button", { name: "Reject", exact: true }).click();
    assert.ok(await page.getByRole("button", { name: "Reject draft" }).isDisabled());
    await page.getByRole("textbox", { name: "What is wrong with this draft?" }).fill("It does not answer the question about timing.");
    await page.getByRole("button", { name: "Reject draft" }).click();
    await page.getByRole("button", { name: "Write specialist reply" }).waitFor();
    await page.locator(`[data-card="audit"]`).click();
    await page.locator(".audit").getByText("It does not answer the question about timing.").waitFor();
    return page;
  },
  "escalate from review": async () => {
    const page = await open();
    await start(page, "When should the refund for my test return appear?");
    if (await page.getByRole("button", { name: "Escalate" }).count()) await page.getByRole("button", { name: "Escalate" }).click();
    await page.getByRole("button", { name: "Write specialist reply" }).waitFor();
    assert.equal((await call(page, `cases/${caseId(page)}`)).status, "ESCALATED");
    return page;
  },
  "Copilot answers from the case, drafts without saving, and refuses actions": async () => {
    const page = await open();
    await start(page, "My lamp arrived broken.");
    const before = await call(page, `cases/${caseId(page)}`);
    await page.getByRole("button", { name: "Open Hiver Copilot" }).click();
    await page.getByRole("button", { name: "Summarize this case" }).click();
    await page.locator('[data-supported="true"]').getByText("From the case record").waitFor();
    await page.getByRole("button", { name: "Find relevant policy" }).click();
    await page.locator(".chip summary").first().waitFor();
    await page.getByRole("textbox", { name: "Ask Copilot" }).fill("Send this refund now");
    await page.keyboard.press("Enter");
    await page.locator('[data-supported="false"]').getByText("I can't do that").waitFor();
    await page.getByRole("button", { name: "Draft a polite response" }).click();
    await page.getByText("Suggested reply").waitFor();
    await contrast(page, "Copilot");
    await fits(page, "Copilot");
    await shot(page, "copilot");
    await page.getByRole("button", { name: "Use in editor" }).click();
    await page.locator(".editor").waitFor();
    const after = await call(page, `cases/${caseId(page)}`);
    assert.deepEqual([after.draft_revision, after.status, after.draft_response], [before.draft_revision, before.status, before.draft_response], "a suggestion changes nothing until it is saved");
    await page.getByRole("group", { name: "Copilot view" }).getByRole("button", { name: "Conversation" }).click();
    await page.locator(".copilot-foot").waitFor();
    await page.getByRole("button", { name: "Expand Copilot" }).click();
    await shot(page, "copilot-expanded");
    await page.keyboard.press("Escape");
    await page.getByRole("button", { name: "Open Hiver Copilot" }).waitFor();
    return page;
  },
  "a lost response is retried without creating a duplicate": async () => {
    const page = await open();
    const text = `My sample order arrived with a cracked lid near the ${[...String(Date.now())].map((digit) => "abcdefghij"[digit]).join("")} label.`;
    await page.getByRole("button", { name: "New case" }).click();
    let broken = false;
    await page.route("**/support/analyze", async (route) => {
      if (broken) return route.continue();
      broken = true;
      await route.fetch(); // The service saves the case, but the answer is lost on the way back.
      await route.fulfill({ status: 503, contentType: "application/json", body: JSON.stringify({ error: { code: "BACKEND_UNAVAILABLE", message: "The support service isn't responding. Nothing was sent to a customer. Try again when it is running.", retryable: true }, request_id: "simulated-lost-response" }) });
    });
    await page.getByRole("textbox", { name: "Customer message" }).fill(text);
    await page.getByRole("button", { name: "Analyze message" }).click();
    await page.getByRole("button", { name: "Try again" }).waitFor();
    assert.equal(await page.getByRole("textbox", { name: "Customer message" }).inputValue(), text);
    await shot(page, "error-recovery");
    await page.getByRole("button", { name: "Try again" }).click();
    await page.locator(".draft-card > .reply-text").waitFor();
    assert.equal((await call(page, `cases?q=${encodeURIComponent(text)}`)).length, 1);
    return page;
  },
  "the three guided examples finish through the real workflow": async () => {
    const page = await open();
    const begin = async (index) => {
      await page.getByRole("button", { name: "Dashboard" }).click();
      await page.locator(".guide-card").nth(index).getByRole("button", { name: "Start example" }).click();
      await page.getByRole("button", { name: "Analyze message" }).click();
      await page.locator(".draft-card > .reply-text").waitFor();
    };
    const insert = async () => {
      await page.getByRole("button", { name: "Insert message" }).click();
      await page.getByRole("button", { name: "Add customer reply" }).click();
      await page.locator('.thread > [data-kind="CUSTOMER"]').nth(1).waitFor();
    };
    const specialist = async () => {
      await page.getByRole("button", { name: "Write specialist reply" }).click();
      await page.getByRole("checkbox").check();
      await page.getByRole("button", { name: "Save reply" }).click();
      await page.locator('[data-kind="SPECIALIST_REPLY"]').waitFor();
    };
    const finished = () => page.getByText("Example finished.").waitFor();
    await begin(0);
    await page.getByRole("button", { name: "Approve draft 1" }).click();
    await page.getByRole("button", { name: "Mark resolved" }).click();
    await finished();
    await begin(1); await insert(); await specialist(); await finished();
    await begin(2); await insert(); await shot(page, "guided-example"); await specialist();
    await page.getByRole("button", { name: "Mark resolved" }).click();
    await finished();
    return page;
  },
};
// Every page, size and theme. Runs last, so the dashboard has cases to show.
for (const [width, height] of [[1440, 960], [1024, 768], [768, 1024], [390, 844]]) for (const theme of ["light", "midnight"]) sections[`layout ${width}px ${theme}`] = async () => {
  const page = await open({ width, height, theme });
  const phone = width < 700;
  await page.locator(".tile strong").first().waitFor();
  await page.locator(".compact-cases li").first().waitFor();
  await fits(page, "dashboard"); await contrast(page, "dashboard"); await shot(page, `dashboard-${width}-${theme}`);
  for (const [name, heading] of [["Cases", "Cases"], ["Activity", "Activity"], ["Evaluation", "Evaluation"], ["Settings", "Settings"]]) {
    if (phone) await page.getByRole("button", { name: "Open menu" }).click();
    await page.locator(".sidebar").getByRole("button", { name: new RegExp(`^${name}`) }).click();
    await page.getByRole("heading", { name: heading, level: 1 }).waitFor();
    if (name === "Cases") await page.locator(".cases-table tbody tr").first().waitFor();
    await fits(page, name); await contrast(page, name);
    if (name === "Cases") await shot(page, `cases-${width}-${theme}`);
  }
  await start(page, LONG);
  await fits(page, "long message");
  const id = (await call(page, "cases?q=account%20locked"))[0]?.case_id;
  await page.goto(`${base}/?case=${id}`);
  await page.locator(".draft-card > .reply-text").waitFor();
  await fits(page, "case"); await contrast(page, "case"); await shot(page, `workspace-${width}-${theme}`);
  if (width < 1280) {
    await page.getByRole("button", { name: phone ? "Details" : "Open case details", exact: true }).click();
    await page.locator("#card-decision").waitFor();
    await fits(page, "details"); await contrast(page, "details"); await shot(page, `details-${width}-${theme}`);
    if (!phone) { await page.keyboard.press("Escape"); await page.locator(".sheet").waitFor({ state: "detached" }); }
    else await page.getByRole("button", { name: "Conversation", exact: true }).click();
  }
  await page.getByRole("button", { name: "Open Hiver Copilot" }).click();
  await page.getByRole("button", { name: "Suggest next step" }).click();
  await page.locator('[data-supported="true"]').waitFor();
  await fits(page, "Copilot"); await contrast(page, "Copilot"); await shot(page, `copilot-${width}-${theme}`);
  return page;
};

const only = process.env.LIVE_STACK_ONLY;
const names = Object.keys(sections).filter((name) => !only || only.split(",").some((part) => name.includes(part)));
let failed = 0;
async function run(name) {
  const began = Date.now();
  let page;
  try { page = await sections[name](); console.log(`PASS  ${name} (${((Date.now() - began) / 1000).toFixed(1)} s)`); }
  catch (error) { failed++; console.log(`FAIL  ${name}\n${error.message.slice(0, 1600)}`); }
  finally { await page?.context().close(); }
}
const flows = names.filter((name) => !name.startsWith("layout")), layouts = names.filter((name) => name.startsWith("layout"));
for (const group of [flows, layouts]) {
  const queue = [...group];
  await Promise.all(Array.from({ length: process.env.LIVE_STACK_SERIAL ? 1 : 4 }, async () => { while (queue.length) await run(queue.shift()); }));
}
await browser.close();
if (errors.length) { failed++; console.log(`FAIL  browser errors\n${[...new Set(errors)].join("\n").slice(0, 2000)}`); } else console.log("PASS  no browser errors");
process.exit(failed ? 1 : 0);
