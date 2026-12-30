# Retrieval data provenance

The full retrieval corpus is intentionally excluded from Git. It originates from the locally supplied Kaggle **Customer Support on Twitter** `twcs.csv` file and pairs inbound customer tweets with direct outbound `AmazonHelp` replies through `in_response_to_tweet_id`. The builder retains one row per unique customer/reply text pair and removes exact customer-text overlaps with `golden/golden_evaluation.csv` after normalization.

Run from the repository root:

```bash
python scripts/build_retrieval_corpus.py --raw data/raw/twcs/twcs.csv --golden golden/golden_evaluation.csv --output data/processed/retrieval_pairs_safe.csv
```

Optionally pass `--expected-sha256` to verify an approved raw-file checksum. The command writes an ignored `.manifest.json` beside the corpus with source, input and output SHA-256 hashes, row counts, schema, leakage removals and redaction notes. Repeating the build with identical inputs produces identical corpus and manifest bytes. The builder masks links, email addresses and social handles, but **does not guarantee removal of personal information**. Review permissions, license and content before any cloud upload.

`demo/synthetic_cases.json` contains 16 author-created fictional examples. Run `python scripts/build_synthetic_corpus.py` to regenerate `demo/synthetic_retrieval.csv` and its SHA-256 manifest; use `--check` in CI. The builder validates IDs, uniqueness, schema, nonempty text and simple identifier patterns. Set `DEMO_MODE=true` for the clearly labeled offline fixture provider, including a private synthetic cloud demo. The status API labels the mode `synthetic_demo`; no real model inference or full-dataset quality claim follows from it. For the separate local Ollama diagnostic, use `DEMO_MODE=false` with `RETRIEVAL_DATA_PATH=demo/synthetic_retrieval.csv`.
