# Support intelligence product readiness

## Current operator journey

An operator submits a customer message, reviews the intent and historical examples, reads the proposed reply and escalation reason, then approves or escalates the case. The agent does not send messages to customers. Every case and lifecycle action is persisted for audit.

The Next.js interface also shows system diagnostics for the database, retrieval corpus, and configured Ollama model. Case export provides the API response and audit events as JSON for review. The UI and proxy have browser and HTTP integration tests using controlled fixtures.

The repository's backend regression suite uses a temporary database and a small historical retrieval sample. These fixtures validate behavior and API contracts; they do not measure live model accuracy. The real corpus and Ollama endpoint are still required for staging quality and latency gates.

## Quality gate before customer use

The README's reported scores are development-stage evidence and the generation correctness score is only 2.58/5. Before automated customer delivery, create an untouched, stratified holdout with independent human review. Measure intent accuracy by class, retrieval relevance, unsupported claims, safe escalation recall, and end-to-end latency at realistic concurrency. Define release thresholds before comparing candidates. Keep the human approval step until those thresholds are met.

## Performance and reliability gate

Load the exact production retrieval corpus and model endpoint in a staging environment. Measure cold start memory, p50/p95/p99 analysis latency, Ollama timeout rate, database transaction failures, and behavior when model inference is unavailable. The classifier and TF-IDF matrix are initialized once per API worker. Keep one worker per container until the memory footprint is measured. Do not increase task count without measuring Ollama capacity.

## Product gaps

- The data pipeline and corpus are not included in this checkout.
- The Ollama model is not provisioned by this repository.
- The queue currently loads all cases; add server pagination before high-volume use.
- Shared API key authentication suits a private demo; use named operator identities and role based access for a team deployment.
- Retrieval evidence comes from historical support text and may contain personal information; review the corpus and retention policy before cloud upload.
