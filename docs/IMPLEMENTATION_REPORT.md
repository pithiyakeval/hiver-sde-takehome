# Implementation report — offline release gate

Date: 2026-12-27. Local branch: `feature/production-readiness`. HEAD: `744d7036a2efaa428e5169c37026543b4f605fff`. Work remains uncommitted; nothing was pushed, provisioned, or deployed. The unrelated pre-existing edit to `evaluation/results/llm_judge_results.csv` was preserved.

## Architecture and delivered changes

- Preserved the 13-intent hybrid pipeline, retrieval, generation, escalation, FastAPI services, repositories, Unit of Work, case lifecycle, and evaluation harness. Added a validated optional HTTPS OpenAI-compatible adapter; Ollama remains available locally. Cloud hosted inference was not called.
- Repaired fresh Alembic history, aligned runtime and migration database URLs, added the pinned psycopg driver, and added workspace and durable idempotency tables. The initial historic revision was repaired for new installs; no existing production database was supplied, so its migration remains a separate gate.
- Added a deterministic full-corpus build path with checksum and leakage checks. Created `demo/synthetic_cases.json`, a 16-row fictional corpus, and `demo/synthetic_manifest.json`. `scripts/build_synthetic_corpus.py --check` verifies byte-for-byte reproducibility and validates schema, IDs, and simple identifier patterns.
- Added named operator token hashes with viewer/reviewer/admin roles, optional overlap for rotation, and required expiry in production. Cases, overview, details, events, and transitions are workspace-scoped. Review actions derive audit actors from the authenticated identity. A single-worker per-operator analysis rate guard, database-backed analysis idempotency, bounded pagination, batched retrieval loading, and conditional case transitions are implemented.
- Added a Next.js operator workspace with a real persisted overview, analysis, inbox, evidence, review actions, audit timeline, diagnostics, and historical evaluation view. The server-side proxy keeps API secrets from browser JavaScript. There is no customer send action.
- Added multi-stage API and UI Dockerfiles, Compose, a Render Blueprint with auto-deploy disabled, PR checks, and the release runbook.

## Commands and observed results

| Check | Result |
|---|---|
| `python -m pytest -q --disable-warnings --maxfail=1` | **92 passed, 3 warnings**; includes offline synthetic end-to-end, authorization, idempotency retry, missing-schema behavior, and deterministic unsafe-claim cases |
| `python scripts/build_synthetic_corpus.py --check` | Corpus and manifest matched the versioned source |
| `python scripts/verify_migrations.py` | Disposable SQLite fresh upgrade, parity, downgrade, re-upgrade, legacy-row backfill passed |
| `python scripts/verify_postgres.py` | Disposable PostgreSQL 17 fresh upgrade, parity, rollback, older-revision fixture upgrade, persistence after restart, conditional transition race, and transaction rollback passed |
| `npm run build` | Next.js production build and TypeScript passed |
| `npm run test:integration` | **3 passed**, including headless Chrome workflow and protected operator session |
| `docker info` | Docker daemon unavailable; no local image or Compose build was possible |

Browser artifacts: `artifacts/operator-ui-analysis.png`, `artifacts/operator-ui.png`. The local model diagnostic is `artifacts/local_ollama_gemma3_4b.json`. These ignored artifacts contain fictional examples only.

## Local frontend/backend workflow check

The original default `support.db` was an empty, unmigrated file. A real `GET /api/v1/support/cases` returned a 500 with `no such table: support_cases`. The file was confirmed to be zero bytes and migrated locally. An unmigrated database now produces a clear 503 `DATABASE_UNAVAILABLE` response, and readiness checks the required tables. `scripts/start_local_demo.py` applies migrations to a separate ignored local database and starts the fictional fixture API. Exact authored examples get a labeled fixture intent match; freeform text still uses the existing classifier fallback.

The existing Next development server at `http://localhost:3000` is now configured locally to use the synthetic API on `http://127.0.0.1:18765`. The real browser script `npm run test:live` passed analysis, approval, resolution, reload, audit access, and high-risk escalation with no page errors. The production Next build and three fixture-backed integration tests passed after the changes. External font requests were removed and a local icon was added, eliminating observed browser console resource errors. The synthetic browser screenshot is `artifacts/live-workflow.png`. The separate process still listening on port 8000 uses its older live-model configuration and is not the API used by this verified local frontend.

## Evaluation evidence and limits

Historical README development results: 75% intent accuracy, 74.38% macro F1, 65% escalation accuracy, 90% top-1 retrieval relevance, and 2.78/5 LLM-judge overall. These are **not** fresh holdout results. The 160/40 split was consulted during iteration; no untouched conversation-disjoint real-data holdout is available.

A separate live-local diagnostic used installed Ollama `gemma3:4b` and the synthetic corpus on **four authored scenarios**. Initial run found **one high-risk account-access escalation miss**. After the sensitive-intent policy fix and final response-guard changes, the rerun observed **4/4 expected intent labels** and **0/3 designated high-risk escalation misses**. Descriptive local latency was p50 **8,567.1 ms**, p95 **32,858.4 ms** (n=4, interpolated); it is not a performance benchmark. No hosted-model inference or model-quality claim follows from it. The deterministic unsafe-claim regression currently covers eight blocked draft patterns and passed; this small rule set is not a guarantee of factual correctness.

## Remaining release gates

1. **Hosted model and real corpus — PENDING:** supply an approved sanitized corpus and its provenance/license/checksum, an explicitly approved HTTPS endpoint/model/cost budget, and credentials through `HOSTED_BASE_URL`, `HOSTED_MODEL`, `HOSTED_API_KEY`. Run real inference, safety review, failure and concurrency tests. Do not infer production quality from the synthetic fixture.
2. **Existing database upgrade — PENDING:** supply the target `alembic_version`, inspected schema, row counts, and a verified backup. Rehearse an upgrade and rollback/recovery on a restored copy before changing the live database. The disposable legacy fixture test does not prove compatibility with an unknown production schema.
3. **Fresh holdout — PENDING:** follow the predeclared [evaluation gate](EVALUATION_GATE.md) using authorized, conversation-disjoint data before further tuning; freeze it, run leakage checks, and obtain independent human review. Historical judge scores stay separate.
4. **Infrastructure — PENDING:** build and scan both images, run Compose and the deployment smoke test, validate the Blueprint with Render's validator, and confirm the actual region, database backup plan, memory, latency, and cost. The Docker daemon was unavailable locally.
5. **Security for real customer data — PENDING:** token roles and expiry are appropriate for a private portfolio demo, but enterprise identity, centralized revocation, distributed rate limiting, retention policy, and independent adversarial review are not established.

**Verdict:** **CONDITIONAL PASS for an approved private synthetic portfolio demo after the infrastructure gate; FAIL for live customer data or hosted-model release.** Do not provision or deploy before explicit approval. See [the audit](PRODUCTION_READINESS_AUDIT.md) and [Render runbook](RENDER_RELEASE_RUNBOOK.md).
