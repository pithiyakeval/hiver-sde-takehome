# Production readiness audit

Date: 2026-12-27. Local branch: `feature/production-readiness`. Baseline and current HEAD: `744d7036a2efaa428e5169c37026543b4f605fff`. This working copy arrived without `.git`; Git metadata was anchored to the public baseline without overwriting files. The unrelated pre-existing change to `evaluation/results/llm_judge_results.csv` remains untouched. Work is uncommitted and unpushed.

## Baseline and evidence

- The existing repository contains a 13-intent hybrid classifier, TF-IDF retrieval, Ollama generation, response/escalation policy, FastAPI, repositories, Unit of Work, case lifecycle, Alembic and evaluation artifacts. These components were preserved.
- Original `bb3651646f94` attempted to add timing columns before creating tables; `48f046c88ea9` added the same columns again. The first migration was repaired for fresh installs. No deployed database schema or backup was supplied, so migration of an existing production database has not been claimed.
- Full `data/processed/retrieval_pairs_safe.csv` is absent. `demo/synthetic_cases.json` contains 16 versioned fictional cases. Its builder validates and reproduces the corpus and checksum manifest. No private corpus or real customer data was committed.
- Local verification: **92 backend tests passed, 3 warnings**; SQLite migration verifier passed; disposable PostgreSQL 17 fresh upgrade, parity, rollback, legacy fixture upgrade, restart persistence, conditional transition race and transaction rollback passed; Next production build passed; **3 browser integration tests passed**. A real local two-service Chrome workflow also passed against the synthetic API.
- A separate four-case local Ollama `gemma3:4b` diagnostic found an account-access escalation miss, which was fixed and rechecked. Final rerun: four expected intent labels, zero misses among three designated high-risk cases, local p50 8,567.1 ms and p95 32,858.4 ms. Sample size is too small for a quality or performance claim. No hosted model was called.
- Docker daemon was unavailable; no container build, security scan, Compose run, Render Blueprint sync, cloud resource or live deployment occurred.

## Risk register

| Priority | Current risk | Release impact |
|---|---|---|
| P0 | Operator tokens have roles, expiry and rotation overlap, but enterprise identity, centralized revocation, retention policy and independent adversarial review are not established | Private synthetic demo only; no real customer data |
| P0 | Approved full corpus and hosted endpoint/credentials are absent | Hosted-model and real-data release pending |
| P0 | Disposable migration paths pass; compatibility with an unknown existing production database is unproven | Inspect schema and verified backup before any live upgrade |
| P0 | Deterministic unsafe-claim regression and small local diagnostic pass after a fixed miss; broad model safety is not established | Human review required; no automatic sends |
| P1 | Case pagination and batched retrieval are implemented; realistic PostgreSQL load, startup memory and concurrency remain unmeasured | Capacity remains unverified |
| P1 | Bounded provider adapter and live-local Ollama work; hosted staging/outage behavior is untested | Cloud latency and failure risk |
| P1 | Database-backed idempotency and conditional transitions pass; rate limit is per process | Add a shared limiter before multiple API instances |
| P1 | PostgreSQL checks pass, but Docker daemon, image scan and Compose smoke were unavailable | Container release remains unverified |
| P2 | UI presents historical evaluation evidence, but no untouched holdout or persisted draft versioning exists | Portfolio quality story remains limited |
| P2 | Existing 160/40 development split was consulted during iteration | It cannot be called a fresh holdout |

## Architecture decisions

The Next.js frontend calls FastAPI through server-side routes. API/provider keys stay on servers. A private synthetic demo can run without a hosted model, using an explicitly labeled fixture provider. A future live-model deployment requires an approved HTTPS OpenAI-compatible endpoint and sanitized, licensed corpus. Cases are workspace scoped, review actions use authenticated actors, and no external customer message is sent. The proposed Render services and PostgreSQL database are in Singapore with auto-deploy off; costs and plan constraints must be confirmed before provisioning.

## Acceptance criteria and next gates

1. **Private synthetic demo:** pass the current offline tests, container builds/scans, Compose persistence and restart smoke, Render Blueprint validation, health check and cross-workspace browser test. Confirm operator token distribution/rotation and actual cost. Obtain explicit provisioning/deployment approval.
2. **Existing database:** obtain `alembic_version`, inspected schema and row counts, and a verified backup; rehearse upgrade and recovery on a restored copy. Disposable fixtures do not substitute for this.
3. **Hosted model and real corpus:** obtain approved source/provenance/checksum/license, endpoint/model and cost budget, then run real inference, prompt-injection/outage tests and latency at target concurrency. Never use synthetic metrics as production quality.
4. **Fresh evaluation:** freeze a conversation-disjoint stratified holdout from authorized data before tuning; check leakage; have humans review risky drafts; report per-intent precision/recall/F1, escalation false negatives, retrieval usefulness, unsupported claims, and p50/p95 latency with denominators. Keep the historical 160/40 and LLM-judge scores labeled as development evidence.
5. **Real customer data:** complete team identity/security review, retention and incident procedures. Keep human review and no automatic sends until a separate release decision.

See [implementation report](IMPLEMENTATION_REPORT.md), [data provenance](DATA_PROVENANCE.md), and [Render runbook](RENDER_RELEASE_RUNBOOK.md) for commands, exact environment variable names and recovery steps.

## Verdict

**CONDITIONAL PASS for a private synthetic portfolio demo after the infrastructure gate and explicit owner approval. FAIL for live customer data, hosted-model quality, or upgrading an unknown existing database.**
