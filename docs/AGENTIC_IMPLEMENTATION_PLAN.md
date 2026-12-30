# Evidence-driven workflow implementation plan

Date: 2026-12-28. Local branch: `feature/production-readiness`; HEAD `744d7036a2efaa428e5169c37026543b4f605fff`. The working tree contains substantial prior uncommitted work, including an unrelated edit to `evaluation/results/llm_judge_results.csv`. Preserve it.

## Actual starting point

- Baseline command `python -m pytest -q --disable-warnings --maxfail=1`: **92 passed, 3 warnings**. This is a behavior regression baseline, not a quality benchmark.
- `SupportAgent.handle` is a fixed classify → retrieve → response policy → generate → escalation sequence. Only the top retrieved example is sent to the generator. `grounded` means an example was present, which does not validate factual claims.
- Response policy permits LLM generation at 0.45 classifier score; escalation policy only treats scores below 0.08 as low confidence. Neither number is demonstrated to be calibrated. Historical examples and case-specific facts are not typed separately.
- Case/event persistence, workspace isolation, idempotency, role checks, conditional transitions, synthetic demo, PostgreSQL migration verifier and Next.js workspace already exist. The UI shows a reason string and timing, but no structured decision plan, editable versioned draft or durable stage history.
- Existing README development metrics and the four-case local `gemma3:4b` diagnostic are not fresh holdout evidence. No approved full corpus, hosted endpoint, or existing production database backup was supplied. Available local Ollama models include `ministral-3:3b` and `gemma3:4b`; compare on the same frozen synthetic diagnostics without calling paid services.

## Decisions

Use a typed in-process orchestrator with explicit conditional stages and a deterministic final gate. Keep the existing synchronous API and policies as adapters. A new LangGraph dependency and checkpoint store would add recovery state without a measured long-running job requirement; persist stage summaries and case revisions in the existing transaction instead. Revisit a durable job graph if measured concurrency/latency requires asynchronous work. Historical retrieval stays a distinct evidence type and never validates current order/account facts.

## Milestones and acceptance checks

1. **Typed assessment:** add versioned result schema, input redaction, explicit facts/missing information, safe evidence references, risk, uncalibrated confidence label, next-step plan, claim checks and trace ID. Preserve existing API fields. Test sensitive text, conflicting evidence and malformed provider output.
2. **Conditional workflow:** route high-risk/weak-evidence cases to clarification or human review before generation; use up to two historical examples for non-factual response style; run one bounded correction at most. One final deterministic gate handles all failure paths. Tests must show no unsafe promise or customer action.
3. **Durable human review:** persist structured result and draft revisions; editing invalidates approval; require expected revision on transitions; audit actor, revision and stage events atomically. Test stale/duplicate and foreign-workspace actions on SQLite and disposable PostgreSQL.
4. **Operator UI:** render actual persisted decision, evidence, missing details, plan and review version; add accessible edit/approve flows and useful errors. Browser test through the real API.
5. **Evaluation:** freeze a synthetic diagnostic set for old/new and both installed Ollama models; report denominators, failures and latency. Do not call this a holdout. Real stratified holdout and independently rated response quality remain pending approved data and human annotation.

The release targets in the user brief are proposed thresholds, not observed results. No live deployment, paid model call, push, or production database change is authorized.
