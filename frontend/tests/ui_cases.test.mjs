import assert from "node:assert/strict";
import { addTurn, draft, fail, open, openSaved, QUERY, state, submitNew, ui } from "./ui_harness.mjs";

ui("a failed analysis keeps the text, shows a reference, and retries with the same key", async () => {
  const page = await open();
  state.analyzeReplies = [(res) => fail(res, 500, "CASE_NOT_SAVED", "We couldn't save this case, so nothing was created.", true)];
  await submitNew(page);
  const alert = page.locator(".failure");
  await alert.waitFor();
  assert.match(await alert.innerText(), /couldn't save[\s\S]*req-fixture-1/);
  assert.equal(await page.getByRole("textbox", { name: "Customer message" }).inputValue(), QUERY);
  assert.equal(await page.locator(".thread").count(), 0, "no fake result is shown");
  await page.getByRole("button", { name: "Try again" }).click();
  await draft(page).getByText("Draft for turn 1").waitFor();
  assert.equal(state.analyzeKeys.length, 2);
  assert.equal(state.analyzeKeys[0], state.analyzeKeys[1]);
  assert.equal(await alert.count(), 0);
});

ui("a request that is still running is waited for, not duplicated", async () => {
  const page = await open();
  state.analyzeReplies = [(res) => fail(res, 409, "ANALYSIS_IN_PROGRESS", "Still running", true, { "retry-after": "1" })];
  await submitNew(page);
  await page.getByTestId("live-stages").locator('[data-status="running"]').waitFor();
  assert.equal(await page.getByTestId("live-stages").locator('[data-stage="validate"]').getAttribute("data-status"), "pending", "later stages are not shown as done");
  await draft(page).waitFor();
  assert.equal(new Set(state.analyzeKeys).size, 1);
  assert.equal(await page.locator(".failure").count(), 0);
});

ui("follow-ups build one conversation and explain each decision", async () => {
  const page = await open();
  await submitNew(page);
  await draft(page).getByText("Draft for turn 1").waitFor();
  assert.equal(await page.getByTestId("decision-badge").innerText(), "Human review");
  await page.getByText("It is uncalibrated, so it is not a probability").waitFor();
  assert.match(await page.locator(".case-hero").innerText(), /CASE-TEST001[\s\S]*Account or access[\s\S]*High[\s\S]*With a specialist[\s\S]*4 ms[\s\S]*Version 1/);
  state.overviewDelay = 1500; // Slow counts must not leave the "working" block beside the saved turn.
  await page.getByRole("textbox", { name: "Simulated customer reply" }).fill("I already used the reset link.");
  await page.getByRole("button", { name: "Add customer reply" }).click();
  await draft(page).getByText("Draft for turn 2").waitFor();
  assert.deepEqual(await page.locator(".thread > li[data-kind]").evaluateAll((rows) => rows.map((row) => row.dataset.kind)), ["CUSTOMER", "AGENT_DRAFT", "CUSTOMER", "AGENT_DRAFT"]);
  await page.getByText("Draft 1, replaced").click();
  await page.getByRole("button", { name: "See how this was decided" }).click();
  await page.getByText("Showing how draft 1 was decided").waitFor();
  await page.getByRole("button", { name: "Back to current draft" }).click();
  await page.locator('[data-reason="policy"]').getByRole("button", { name: "View source" }).click();
  await page.locator("#evidence-ACC-01[open]").waitFor();
  await page.locator(".citations button").click();
  await page.locator("#evidence-ACC-01.is-highlighted").waitFor();
  assert.equal(await page.locator('[data-stage="correct"]').getAttribute("data-status"), "skipped");
  assert.equal(await page.locator('[data-stage="case_outcome"]').getAttribute("data-status"), "waiting");
  await page.reload();
  await draft(page).getByText("Draft for turn 2").waitFor();
});

ui("a case with no approved policy says so", async () => {
  const page = await openSaved();
  state.case.workflow.evidence = [];
  await page.reload();
  await page.getByText("No verified policy source available.").first().waitFor();
  await page.locator("#card-evidence").getByText("No verified policy source available.").waitFor();
});

ui("a changed case is reported and can be reloaded without losing the reply", async () => {
  const page = await open();
  await submitNew(page);
  await draft(page).waitFor();
  addTurn("Added in another window");
  await page.getByRole("textbox", { name: "Simulated customer reply" }).fill("My other message");
  await page.getByRole("button", { name: "Add customer reply" }).click();
  await page.getByRole("button", { name: "Reload case" }).click();
  await draft(page).getByText("Draft for turn 2").waitFor();
  assert.equal(await page.getByRole("textbox", { name: "Simulated customer reply" }).inputValue(), "My other message");
});

ui("approving or editing from an outdated draft is caught", async () => {
  const page = await openSaved();
  await page.getByRole("button", { name: "Edit draft" }).click();
  await page.getByRole("textbox", { name: "Edit draft reply" }).fill("My unsaved edit");
  addTurn("Added in another window", "READY_FOR_REVIEW");
  await page.getByRole("button", { name: "Cancel" }).click();
  await page.getByRole("button", { name: "Approve draft 1" }).click();
  await page.locator(".failure").getByText("The draft changed").waitFor();
  assert.equal(state.case.status, "READY_FOR_REVIEW");
  await page.getByRole("button", { name: "Edit draft" }).click();
  await page.getByRole("textbox", { name: "Edit draft reply" }).fill("My unsaved edit");
  await page.getByRole("button", { name: "Reload case" }).click();
  await page.getByText("Draft 2 replaced the one you were writing from").waitFor();
  assert.equal(await page.getByRole("textbox", { name: "Edit draft reply" }).inputValue(), "My unsaved edit");
});

ui("rejecting needs a reason, keeps focus in the dialog, and is audited", async () => {
  const page = await openSaved();
  const reject = page.getByRole("button", { name: "Reject", exact: true });
  await reject.click();
  for (let i = 0; i < 8; i++) { await page.keyboard.press("Tab"); assert.ok(await page.evaluate(() => document.activeElement === document.body || !!document.activeElement.closest("dialog"))); }
  await page.keyboard.press("Escape");
  await page.locator("dialog").waitFor({ state: "detached" });
  assert.ok(await reject.evaluate((node) => node === document.activeElement), "focus returns to the button");
  await reject.click();
  await page.getByRole("textbox", { name: "What is wrong with this draft?" }).fill("Wrong policy");
  await page.getByRole("button", { name: "Reject draft" }).click();
  await page.getByRole("button", { name: "Write specialist reply" }).waitFor();
  await page.getByRole("navigation", { name: "Case details" }).getByRole("button", { name: "Audit" }).click();
  await page.locator(".audit").getByText("Wrong policy").waitFor();
});

ui("a model outage is labelled, and the page works on a phone", async () => {
  const page = await open({ viewport: { width: 390, height: 844 } });
  state.degraded = true;
  await page.getByRole("button", { name: "Open menu" }).click();
  await page.getByRole("button", { name: "Close menu" }).click();
  await page.locator(".sidebar").waitFor({ state: "hidden" });
  await submitNew(page);
  await page.getByText("The language model is unavailable.").waitFor();
  assert.equal(await page.getByRole("button", { name: /^Approve/ }).count(), 0);
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth), "no sideways scrolling");
  await page.getByRole("button", { name: "Details", exact: true }).click();
  await page.getByRole("heading", { name: "Why this decision?" }).waitFor();
  await page.getByRole("button", { name: "Conversation", exact: true }).click();
  await page.getByRole("button", { name: "Open Hiver Copilot" }).click();
  await page.locator(".copilot").evaluate((node) => Promise.all(node.getAnimations().map((item) => item.finished)));
  const size = await page.locator(".copilot").boundingBox();
  assert.deepEqual([size.width, size.height], [390, 844], "Copilot fills the phone screen");
  await page.keyboard.press("Escape");
  await page.locator(".copilot").waitFor({ state: "detached" });
  await page.waitForFunction(() => document.activeElement?.id === "open-copilot");
});

