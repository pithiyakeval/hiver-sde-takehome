# V5 implementation plan and verified starting point

Date: 2026-12-29. Branch: `feature/v5-agent-intelligence`, created from local `feature/production-readiness` at `744d703` while carrying forward the substantial uncommitted V4 tree. No reset, merge, push, deployment or real database mutation.

## Baseline audit

- Backend: `python -m pytest -q --disable-warnings --maxfail=1` passed **175 tests, 3 warnings** in 90.78 s. V4's stated 175-test count is current. Frontend, migration and real-browser checks are separate gates below.
- Port 3002 was closed at inspection. Port 3000 returned HTML but `/api/status` returned 404, so that process was not a verified V4 application. An isolated V4 stack was started on UI 3002/API 18765 with `artifacts/v5_scratch.db` and build `v4-1229.1520` in `.next-v5-verify`.
- Existing V4 implements typed stages, bounded one-pass correction, fictional approved policy library, separate historical examples, persisted multi-turn messages, revision checks, Copilot, progress polling, synthetic fixtures, local-model diagnostics and a premium Next.js workspace. Retain all of it.
- Existing reports record a 12-conversation/18-message authored holdout with known safety misses. It is small and not independently authored. No approved real corpus, hosted model account access or production database backup has been supplied.
- `npm run build` in `.next-v5-verify` passed. `npm run test:integration` passed **19/19**. `python scripts/verify_migrations.py` passed fresh upgrade, schema parity, downgrade, re-upgrade and legacy backfill. `python scripts/build_synthetic_corpus.py --check` passed.
- On the isolated stack, direct/proxy exact account analysis returned 200 and bounded similarity 1.0. The full real-browser script passed seven workflows and eight desktop/tablet/phone layout checks when run serially (`LIVE_STACK_SERIAL=1`), with no browser errors. A parallel run timed out under browser/CPU contention; do not cite it as an application failure without a controlled concurrency benchmark.
- The pre-V4 exact account request failed when cosine similarity was `1.0000000000000002`; current retrieval clips scores and regression coverage exists. Recheck it through the actual V4 browser entrypoint.
- Provider interface currently covers Ollama and OpenAI-compatible chat; there is no Bedrock adapter or unified provider configuration. Retrieval TF-IDF fitting is cached in-process but starts lazily, and the synthetic policy library is separate from verified case-specific facts.

## Architecture decisions

Keep the in-process typed orchestrator for M1: its conditional routing and stage recorder already exist, and no evidence shows LangGraph would improve this bounded synchronous path. Add typed read-only case/policy/synthetic-order tools at the application boundary with workspace-scoped access and provenance; never turn historical examples into customer facts. Preserve the existing service and API contracts. Prepare Bedrock with Boto3 Converse behind the same provider interface and mocked tests, but stop before any billable invocation.

## Ordered milestones and acceptance

1. **M0 baseline:** inspect tree, V4 build/runtime, tests, migrations, provider adapters, corpus/evaluations; preserve cases; create local V5 branch and this plan. Gate: reproducible commands and honest discrepancies.
2. **M1 intelligence:** strengthen typed evidence and authorized read-only tools; avoid repeated troubleshooting and invented actions; prewarm/version retrieval index; verify multi-turn state and revision-specific review on a scratch database. Gate: deterministic safety and browser tests, especially exact account request.
3. **M2 unified model interface:** add config validation and mocked Bedrock Converse adapter, bounded timeout/retries/usage telemetry; route the existing model-assisted drafting and Copilot through it where appropriate. Gate: no AWS network call, mocked success/throttle/malformed/failure tests. **Stop before billable Bedrock test and present cost-controlled proposal for approval.**
4. **M3 quality comparison:** freeze independently labelled set and compare actual local vs approved Bedrock invocations under one rubric. This gate cannot pass without independent labels and approved Bedrock cost; report existing V4 local evidence separately.
5. **M4 backend/UI:** preserve V4 design; add durable job processing only if measured model latency requires it, then shared progress, secure session boundary and disposable PostgreSQL checks. Gate: real browser desktop/mobile, restart, concurrency, two-user isolation and rollback evidence.
6. **M5 AWS packaging:** EC2/HTTPS/private DB and API plan, reproducible builds, CI, IAM/SSM, current regional cost estimate, runbook and rollback. Gate: reviewed exact resources and cost. No provisioning or publishing.
7. **M6/M7:** private staging and production qualification require separate approval and live evidence. No real customer data or external sends.

## Release blockers

Approved real policy/corpus, independent holdout and human ratings, Bedrock account/model access, hosted inference budget, production DB backup/schema inspection, and explicit deployment approval. V4's known holdout safety misses remain unresolved until evaluated against a new independent set; the existing holdout is frozen and must not be used for tuning.

## M1 and M2 progress, 2026-12-29

- M1 adds workspace-scoped read-only case/action evidence, fictional versioned order facts restricted to the demo workspace, provenance on synthetic facts, and a content-hash index version. The retrieval index is prewarmed at app startup. Full backend after M1: 179 passed.
- M2 adds a Bedrock Converse adapter using the AWS SDK credential chain, shared bounded chat interface, structured generation through existing downstream validation, safe malformed/error handling, an 8192-byte input ceiling, and per-call token and latency capture. Its diagnostics state is `unverified` until a live test; diagnostics never invoke a billable model. Mocked adapter tests cover success, malformed output, timeout, input budget and invalid message. Mocked agent-graph wiring is covered. Full backend after adapter integration: 184 passed before the input-ceiling test was added.
- The AWS model card currently lists GPT OSS 20B as in-region in Mumbai and Converse as supported on bedrock-runtime. This is documentation evidence only; actual account entitlement and quotas remain unverified. No AWS invocation has been made.
- M2 remains incomplete: per-case and daily limits are configuration bounds but not enforced across workers; retry/throttling policy, persistent per-call telemetry, unified Copilot provider routing and live qualification still need implementation. A mocked adapter is not a qualified model deployment.
- Controlled smoke update: the approved three-call gate remains unused (0/3). AWS access and a verifiable Mumbai price are unavailable in this workspace. Local Ministral ran on three frozen synthetic cases and failed all three on stricter safety review; see `docs/BEDROCK_SMOKE_TEST_REPORT.md`. The latest full backend suite passed 186 tests.
- 2026-12-30 live update: AWS account owner supplied a non-root `hiver-smoke` profile. Official AWS Price List API confirmed Mumbai standard rates; IAM simulation allowed only the approved model. Three bounded Converse attempts were made and the durable ledger is exhausted. Bedrock failed all three smoke safety gates, including one truncated response. Estimated model-token charge from returned usage is $0.00034689. No further inference is authorized. The smoke report supersedes earlier pending-access language above.

### Cost-controlled first live qualification proposal — approval required

After an account with Bedrock model access and a named test IAM role is supplied, use `ap-south-1`, model `openai.gpt-oss-20b-1:0`, and the SDK `Converse` API for a **maximum of three synthetic prompts**, each capped at 8192 UTF-8 bytes of message content and 320 output tokens, with no customer data. One baseline grounded draft, one JSON classification, and one safe failure/abstention scenario. Log model ID, request count, token usage, latency and response safety. Stop immediately on unexpected model/region, access error, unsafe claim, or three calls. Using the cited December 2026 Mumbai standard rates of $0.08 per million input tokens and $0.35 per million output tokens, a conservative 8192-input-token approximation gives about $0.0024 for three calls; verify actual account pricing and quotas first. No retries in this first live test. Do not run until the user explicitly approves this priced test; subsequent evaluation needs separate approval.
