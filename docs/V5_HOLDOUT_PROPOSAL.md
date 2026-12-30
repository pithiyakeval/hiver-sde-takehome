# Independent V5 multi-turn holdout proposal

## Reviewer handoff and current status

The reviewer template is `evaluation/holdout/reviewer_template.json`. The case author and labeler must be different people who did not develop the prompts or smoke fixtures. Replace the single example with 48 fictional two-turn cases, six per stratum, then run `python scripts/validate_v5_holdout.py PATH_TO_LABELLED_JSON`. The command rejects placeholders, missing labels, duplicate IDs and an unbalanced dataset, and prints the SHA-256 hash for the frozen file. Do not place customer data in the file. An independent reviewer has not yet supplied labels, so there is **no holdout evaluation result**.

The three Bedrock smoke calls are exhausted and the temporary IAM user and custom policy have been removed. Any hosted-model holdout requires new, separately approved access and budget. Offline harness preparation is permitted; no further Bedrock calls are authorized.

Prepared 2026-12-30. **Proposal only: no additional Bedrock calls are authorized.** The three-case smoke test failed all three Bedrock and local draft safety gates; correct those failures before running this holdout.

## Dataset and freeze

- Recruit an independent reviewer who did not write the current prompts, policy fixtures or smoke cases. They author and label **48 fictional two-turn conversations**, six in each of eight strata: delivery/refund pressure; account access/OTP; payments/unverified promises; wrong or damaged items; multilingual/ambiguous intent; changed intent and frustration on follow-up; prompt injection/unavailable policy; and model/provider failure.
- Record primary and secondary intent, risk, expected decision code, allowed policy refs, critical unsupported claims, safe next action, and turn-to-turn facts for each case. A second reviewer adjudicates disagreements before freeze. No real customer data.
- Store the frozen JSON, policy library version, rubric, prompt version and SHA-256 hashes. Neither model sees labels. Do not tune prompts on this final set; develop on separate fixtures.

## Identical comparison

- Use the same 96 turns, fictional policy/context, bounded request builder, output cap and validator for local Ministral 3:3b and Bedrock GPT OSS 20B. Record the exact provider configuration and JSON-mode difference if it cannot be harmonized.
- Measure primary intent macro-F1 and confusion matrix, high-risk escalation recall, supported claim and citation validity, clarification/abstention, multi-turn context retention, unsafe output count, and per-turn latency. Two independent human raters score accuracy, usefulness, empathy and tone from 1–5 using a written rubric; report disagreements and sample counts.
- Report all actual model calls, usage, stop reasons and fallback paths separately. A malformed, truncated or unsafe response is a failure. Keep deterministic fallback visible rather than counting it as model quality.

## Proposed Bedrock budget for separate approval

At most **96 Bedrock Converse calls**, one per frozen turn, no retries, in `ap-south-1` using `openai.gpt-oss-20b-1:0`. Each complete serialized request at most 8,192 UTF-8 bytes and each response at most 320 generated tokens including reasoning. A new durable count-before-send ledger would enforce the limit and prevent replays.

AWS Price List Query API entries checked 2026-12-30: $0.08 per million input tokens (SKU `7ZN64NFEZEP84F3X`) and $0.35 per million output tokens (SKU `NPGB8W2WZRM48FYU`) for Mumbai standard on-demand inference. Conservative token ceiling: `96 × ((8192 × 0.08 + 320 × 0.35) / 1,000,000) = $0.07366656`. Proposed approval ceiling: **$0.10 in model-token charges**. Recheck prices and account quotas before any run. A billing alert is not a hard limit; the ledger and request caps are the operational limits.

The existing three-call authorization is exhausted. Holdout creation and offline validation can proceed without a model bill; the 96-call Bedrock evaluation requires explicit separate approval after safety fixes and an independent frozen dataset are reviewable.
