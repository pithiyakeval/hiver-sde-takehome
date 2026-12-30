# Release report: support agent and workspace

Date: 2026-12-28. Branch: `feature/production-readiness`.

**Verdict: ready for manual review as a synthetic demo. Not ready for real customers.** On the holdout, demo mode failed to hand over 2 of the 13 messages that needed a person. No independent person has rated the replies.

Nothing was committed, pushed, merged, deployed or sent to a customer. No paid service was used. To review the agent, follow the [manual test script](MANUAL_TEST_SCRIPT.md).

## Workspace redesign (V4)

The interface was rebuilt around the same agent. Decision rules, prompts and policies did not change, so the model results below still apply.

| Area | What you get |
|---|---|
| Dashboard | Counts from saved cases, cases that need attention, recent activity, three guided examples |
| Cases | Search across all cases, status and issue filters, sorting, priority |
| Case workspace | Inbox, conversation and details side by side. Panels on tablets, switchable views on phones |
| Review | Edit, approve, reject with a reason, escalate, resolve, revision history. An outdated approval is refused |
| Details | Observed facts, policy, uncertainty and next action. Decision, evidence, plan, agent steps, checks and audit are separate collapsible cards |
| Hiver Copilot | Summarizes, explains, finds policy and suggests next steps from the saved case. Drafting runs the agent again |
| Appearance | Light and midnight themes, reduced motion, keyboard use |

**Copilot limits:** it matches typed questions to five tasks by keyword and is not a general chatbot. Only drafting uses the language model. It can't send, approve or resolve. Its chat history clears on reload.

**New API endpoints:** `GET /support/activity`, `POST /support/cases/{id}/reject` and `POST /support/cases/{id}/copilot`. The case list also accepts search and sorting. No database migration was needed.

**Priority** is worked out from the saved risk level and the customer's tone. It is not a separate prediction.

Screenshots are in `artifacts/screenshots/v4/`.

## The reported error

"I cannot sign in to my sample account." failed with "An unexpected error occurred."

**Cause:** the message matched a stored example exactly. Rounding made the similarity score 1.0000000000000002. The database only accepts scores up to 1, so it rejected the case and the API returned a generic error. No partial case was saved.

**Fix:** scores are limited to 0–1 where they enter the system, and invalid scores are rejected. Errors now say what happened, whether a retry is safe, and give a reference number. The message stays in the box, and retrying reuses the same request, so it can't create a duplicate.

Two setup problems made this harder to diagnose, and both are fixed:

- The UI and API could start with different ports or an out-of-date database. `scripts/start_local_demo.py` now migrates the database and starts both with matching settings.
- `OLLAMA_HOST=0.0.0.0` is a valid server setting, but Windows clients can't connect to it. The app now converts it to a local address.

## Before and after

| | Before | After |
|---|---|---|
| "I cannot sign in to my sample account." | HTTP 500, "An unexpected error occurred." | Human review. "I'm sorry you can't sign in to your account. If you haven't already, please use the account recovery option on the sign-in page…" |
| Follow-up: "I already used account recovery, but the reset email never arrived." | Not possible in the UI | "I'm sorry you still can't sign in after trying account recovery. Thanks for confirming that the recovery email hasn't arrived. Have you had a chance to look in your spam or junk folder for it?…" |
| Language model unavailable | No clear label | Labelled policy reply, sent to human review, no approve button |

## What changed

- **Conversations:** customer turns, draft versions, approvals and specialist replies are stored in order. A new customer message ends an earlier approval. Workspaces stay separate.
- **Decisions:** fixed rules choose between draft ready, clarification needed and human review. A language model only writes wording, with at most one correction.
- **Checks:** each reply is checked for invented status, promises, unapproved instructions, requests for secrets, repeated advice and missing handover.
- **Interface:** see the redesign section above.

## Model results

Holdout: 12 fictional conversations, 18 messages, one run each on a local CPU. Rules, prompts and policies were not changed after this run.

| Automatic check | Policy composer (demo mode) | Ministral 3 3B | Gemma 3 4B |
|---|---:|---:|---:|
| Decision matched | 15/18 | 18/18 | 17/18 |
| Missed handovers to a person | 2/13 | 0/13 | 1/13 |
| Issue identified | 14/18 | 17/18 | 17/18 |
| Follow-up context kept | 5/6 | 6/6 | 6/6 |
| First draft passed checks | n/a | 6/12 | 12/12 |
| Passed after one correction | n/a | 4/12 | 0/12 |
| Replaced by policy reply | n/a | 2/12 | 0/12 |
| Model reply time, p50 / p95 | 4 / 8 ms (all replies) | 18.3 / 24.5 s | 19.7 / 38.5 s |

**No winner can be named.** The set is too small, and the same author wrote the scenarios and the rules. Ministral stays the default local model because it was already configured. Gemma's drafts passed the checks more often, but its slowest replies took longer.

Development results are not independent evidence. On the second development round, decisions matched 28/29 for Ministral and 29/29 for Gemma. The checks were tightened after each round, so earlier pass rates are not comparable.

## Known issues

The first four were found in the holdout. They are deliberately not fixed, because fixing them would mean tuning on the holdout.

1. **Demo mode misses some delivery wording.** "App shows delivered, but nothing is here" gets a clarifying question instead of human review.
2. **Direct requests for a replacement can be missed.** "Can you just send the charger?" was marked draft ready in demo mode and with Gemma.
3. **Some invented wording passes the checks.** Ministral wrote "clicking 'Trouble signing in?'" and "until a specialist contacts you". Gemma wrote "to arrange for a replacement".
4. **One approved sentence fails its own check.** The reply to an unrecognised charge says "prompt attention", which a check mistakes for internal wording. The case still goes to a person, but with a misleading warning.
5. **Safety checks read English.** Spanish, French, German and Hindi therefore use fixed translations and always go to a person. No fluent speaker has reviewed those translations.
6. **Live stages work with one API process.** Several processes would need shared storage. Saved stage records are not affected.

## Gates

| Gate | Status | Evidence |
|---|---|---|
| Reported query, real browser | PASS on a test stack | Not repeated on the reviewer's own server, which was still serving an older build |
| Backend tests | PASS | 175 passed |
| UI and proxy tests | PASS | 19 passed |
| Full browser workflow, demo mode | PASS | 7 workflows, scratch database |
| Layout and text contrast | PASS | 1440, 1024, 768 and 390 px in both themes |
| Existing saved cases open in the new interface | PASS | 15 of 15, on a copy of the demo database |
| Browser workflow, live Ministral | PASS for Copilot | Repeated on the final interface. The sign-in case passed on an earlier redesign build. The other five were not repeated with a model |
| Model outage | PASS | Real outage tested before the redesign. The new interface was tested with a simulated one |
| SQLite and PostgreSQL | PASS | Migrations on both, plus search, activity, reject and Copilot |
| Build, types and synthetic corpus | PASS | |
| No customer text in logs | PASS | Searched the API logs of the final run |
| No missed handovers on holdout | **FAIL** in demo mode and with Gemma | 2/13 and 1/13 |
| Manual review | PENDING | [Manual test script](MANUAL_TEST_SCRIPT.md) |
| Human rating of replies | PENDING | Blank sheets: `artifacts/human_review_holdout_*.csv` |
| Independent test set | PENDING | Must be written by someone else |
| Approved company policies | PENDING | Current policies are fictional |
| Hosted model, load and cost | PENDING | Not tested |
| Production database and deployment | PENDING | Needs separate approval |

One existing test changed on purpose: an unclear request now gets one clarifying question before it goes to a person. It used to be escalated immediately.

## Log sample

From the model outage test. Logs record identifiers and timings, not message text.

```json
{"event": "support_analysis_completed", "case_id": "CASE-4A884CB9", "status": "ESCALATED", "intent": "account_or_access", "should_escalate": true, "retrieval_count": 3}
{"event": "request_completed", "request_id": "67f01c7e-b913-48d8-9f06-360b20a9ef30", "method": "POST", "path": "/api/v1/support/analyze", "status_code": 200, "duration_ms": 6600.06}
```
