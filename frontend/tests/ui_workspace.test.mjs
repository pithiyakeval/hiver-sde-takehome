import assert from "node:assert/strict";
import { setTimeout as delay } from "node:timers/promises";
import { draft, fail, inside, open, openSaved, state, ui } from "./ui_harness.mjs";

ui("Copilot shows its real state: waiting, stopped, failed, retried, answered", async () => {
  const page = await openSaved();
  await page.getByRole("button", { name: "Open Hiver Copilot" }).click();
  assert.ok(await inside(page, ".copilot"));
  let held;
  state.copilot = [(res) => { held = res; res.on("close", () => { state.stopped++; }); }, (res) => fail(res, 503, "BACKEND_UNAVAILABLE", "The support service isn't responding.", true)];
  await page.getByRole("button", { name: "Draft a polite response" }).click();
  await page.locator(".typing").getByText("Drafting a reply").waitFor();
  assert.equal(await page.locator("[data-supported]").count(), 0, "nothing is shown before the answer arrives");
  await page.getByRole("button", { name: "Stop" }).click();
  await page.getByText("Stopped. The case was not changed.").waitFor();
  for (let i = 0; i < 30 && !state.stopped; i++) await delay(100);
  assert.ok(held && state.stopped, "stopping also ends the request behind the proxy");
  await page.getByRole("button", { name: "Try again" }).click();
  await page.getByText("req-fixture-1").waitFor();
  await page.getByRole("button", { name: "Try again" }).last().click();
  await page.getByText("A suggested reply").waitFor();
  await page.getByText("From approved policy, no language model").waitFor();
  assert.equal(state.copilotCalls, 3);
  await page.getByRole("button", { name: "Use in editor" }).click();
  assert.equal(await page.getByRole("textbox", { name: "Edit draft reply" }).inputValue(), "A suggested reply");
  assert.deepEqual([state.case.draft_revision, state.case.status], [1, "READY_FOR_REVIEW"], "nothing was saved or approved");
  const ask = page.getByRole("textbox", { name: "Ask Copilot" });
  await ask.fill("one");
  await ask.press("Shift+Enter");
  assert.equal(await ask.inputValue(), "one\n");
  await ask.press("Enter");
  await page.locator('[data-supported="false"]').waitFor();
  await page.keyboard.press("Escape");
  await page.locator(".copilot").waitFor({ state: "detached" });
  await page.waitForFunction(() => document.activeElement?.getAttribute("aria-label") === "Open Hiver Copilot");
});

ui("a suggestion written for an older draft can't be used", async () => {
  const page = await openSaved();
  await page.getByRole("button", { name: "Open Hiver Copilot" }).click();
  await page.getByRole("button", { name: "Draft a polite response" }).click();
  await page.getByRole("button", { name: "Use in editor" }).waitFor();
  await page.getByRole("textbox", { name: "Simulated customer reply" }).fill("Another message");
  await page.getByRole("textbox", { name: "Simulated customer reply" }).press("Enter");
  await page.getByText("The case has changed since this was written.").waitFor();
  assert.equal(await page.getByRole("button", { name: "Use in editor" }).count(), 0);
});

ui("the expanded Copilot keeps focus inside it", async () => {
  const page = await openSaved();
  await page.getByRole("button", { name: "Open Hiver Copilot" }).click();
  await page.getByRole("button", { name: "Expand Copilot" }).click();
  for (let i = 0; i < 16; i++) { await page.keyboard.press("Tab"); assert.ok(await page.evaluate(() => document.activeElement === document.body || !!document.activeElement.closest(".copilot"))); }
});

ui("search, filters, and the theme work and are remembered", async () => {
  const page = await openSaved();
  await page.keyboard.press("Control+k");
  await page.keyboard.type("sign in");
  await page.getByRole("option", { name: /Sign in again/ }).waitFor();
  await page.keyboard.press("Enter");
  await draft(page).waitFor();
  await page.getByRole("button", { name: /^Cases/ }).click();
  await page.getByRole("combobox", { name: "Status" }).selectOption("RESOLVED");
  await page.getByText("No cases match").waitFor();
  await page.getByRole("button", { name: "Clear filters" }).click();
  await page.locator("tbody tr button").press("Enter");
  await draft(page).waitFor();
  await page.getByRole("button", { name: "Switch to midnight theme" }).click();
  await page.reload();
  assert.equal(await page.evaluate(() => document.documentElement.dataset.theme), "midnight");
  assert.equal(await page.evaluate(() => getComputedStyle(document.body).backgroundColor), "rgb(15, 23, 42)");
});

ui("the version, inbox and detail cards work and are remembered", async () => {
  const page = await openSaved();
  assert.match(await page.getByTestId("version").innerText(), /Hiver Studio V4\s*build \d{4}\.\d{4}/);
  await page.getByRole("group", { name: "Status" }).getByRole("button", { name: /Resolved/ }).click();
  await page.getByText("No cases match").waitFor();
  await page.getByRole("button", { name: "Clear filters" }).click();
  await page.locator('.case-list [aria-current="true"]').waitFor();
  const plan = page.locator("#card-plan").getByRole("button", { name: /Resolution plan/ });
  await plan.click();
  assert.equal(await plan.getAttribute("aria-expanded"), "false");
  await page.getByRole("navigation", { name: "Case details" }).getByRole("button", { name: "Plan" }).click();
  await page.locator('#card-plan [aria-expanded="true"]').waitFor();
  await page.getByRole("button", { name: "Collapse inbox" }).click();
  await page.reload();
  await page.getByRole("button", { name: "Expand inbox" }).waitFor();
  await page.locator(".rail-case").click();
  await draft(page).waitFor();
});

ui("empty and failed lists are explained, and can be retried", async () => {
  const page = await open();
  await page.getByText("Nothing is waiting").waitFor();
  await page.getByRole("button", { name: /^Cases/ }).click();
  await page.getByText("No cases yet").waitFor();
  state.listFails = 20;
  await page.reload();
  await page.locator(".failure").getByText("isn't responding").waitFor();
  state.listFails = 0;
  await page.getByRole("button", { name: "Try again" }).click();
  await page.getByText("Nothing is waiting").waitFor();
  assert.equal(await page.locator(".failure").count(), 0);
});

ui("a viewer can read a case but not decide it", async () => {
  const page = await openSaved({ role: "viewer" });
  for (const name of [/^Approve/, "Edit draft", "Reject", "Escalate", "New case", "Add customer reply"]) assert.equal(await page.getByRole("button", { name }).count(), 0, String(name));
  await page.getByRole("button", { name: "Open Hiver Copilot" }).click();
  assert.ok(await page.getByRole("button", { name: "Draft a polite response" }).isDisabled());
  assert.ok(await page.getByRole("button", { name: "Summarize this case" }).isEnabled());
});

ui("reduced motion stops the animations", async () => {
  const page = await open({ reducedMotion: "reduce" });
  await page.getByRole("button", { name: "Open Hiver Copilot" }).waitFor();
  await delay(300);
  assert.equal(await page.evaluate(() => document.getAnimations().filter((item) => item.playState === "running").length), 0);
  assert.equal(await page.locator(".halo:visible").count(), 0);
});

ui("activity, settings and evaluation pages open", async () => {
  const page = await openSaved();
  await page.getByRole("button", { name: "Activity", exact: true }).click();
  await page.locator(".activity button").first().click();
  await draft(page).waitFor();
  await page.getByRole("button", { name: "Settings" }).click();
  await page.getByText("Not used in demo mode").waitFor();
  await page.getByRole("button", { name: "Evaluation" }).click();
  await page.getByRole("heading", { name: "Conversation holdout" }).waitFor();
});
