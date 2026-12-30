"""Build an ignored, leakage-checked retrieval corpus from authorized raw data."""

import argparse
import hashlib
import json
import re
from collections import defaultdict
from pathlib import Path

import pandas as pd


ROOT = Path(__file__).resolve().parents[1]
REQUIRED = {"tweet_id", "author_id", "inbound", "in_response_to_tweet_id", "text"}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def clean(value: str) -> str:
    text = str(value).strip()
    text = re.sub(r"https?://\S+", "[link]", text)
    text = re.sub(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}", "[email]", text)
    text = re.sub(r"@[A-Za-z0-9_]+", "@user", text)
    return re.sub(r"\s+", " ", text).strip()


def build(raw: Path, golden: Path, output: Path, expected_sha256: str | None = None) -> dict:
    if not raw.is_file():
        raise FileNotFoundError(f"Raw dataset is missing: {raw}")
    if not golden.is_file():
        raise FileNotFoundError(f"Golden set is missing: {golden}")
    raw_hash = sha256(raw)
    if expected_sha256 and raw_hash.lower() != expected_sha256.lower():
        raise ValueError("Raw dataset checksum does not match --expected-sha256")
    headers = set(pd.read_csv(raw, nrows=0).columns)
    missing = REQUIRED - headers
    if missing:
        raise ValueError(f"Raw dataset missing columns: {sorted(missing)}")

    replies: dict[str, list[tuple[str, str]]] = defaultdict(list)
    rows_seen = 0
    for chunk in pd.read_csv(raw, usecols=list(REQUIRED), dtype=str, chunksize=100_000, keep_default_na=False):
        rows_seen += len(chunk)
        support = chunk[(chunk["author_id"] == "AmazonHelp") & (chunk["inbound"].str.lower() == "false")]
        for row in support.itertuples(index=False):
            parent = getattr(row, "in_response_to_tweet_id").strip()
            response = clean(getattr(row, "text"))
            if parent and response:
                replies[parent].append((getattr(row, "tweet_id"), response))

    golden_texts = {clean(value).casefold() for value in pd.read_csv(golden)["customer_text"].fillna("").astype(str)}
    records = []
    removed_for_leakage = 0
    seen_pairs = set()
    for chunk in pd.read_csv(raw, usecols=list(REQUIRED), dtype=str, chunksize=100_000, keep_default_na=False):
        customers = chunk[chunk["inbound"].str.lower() == "true"]
        for row in customers.itertuples(index=False):
            customer_id = getattr(row, "tweet_id")
            if customer_id not in replies:
                continue
            customer_text = clean(getattr(row, "text"))
            if not customer_text:
                continue
            if customer_text.casefold() in golden_texts:
                removed_for_leakage += len(replies[customer_id])
                continue
            for reply_id, response in replies[customer_id]:
                pair = (customer_text, response)
                if pair in seen_pairs:
                    continue
                seen_pairs.add(pair)
                records.append((f"amazonhelp_{reply_id}", customer_text, response))
    if len(records) < 2:
        raise ValueError("Corpus has fewer than two valid pairs after filtering")
    records.sort(key=lambda row: row[0])
    output.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(records, columns=["conversation_id", "customer_text", "amazonhelp_text"]).to_csv(output, index=False)
    manifest = {
        "builder": "scripts/build_retrieval_corpus.py",
        "source": "Customer Support on Twitter / AmazonHelp replies; supplied locally by operator",
        "raw_sha256": raw_hash,
        "golden_sha256": sha256(golden),
        "corpus_sha256": sha256(output),
        "raw_rows": rows_seen,
        "corpus_rows": len(records),
        "golden_overlaps_removed": removed_for_leakage,
        "schema": ["conversation_id", "customer_text", "amazonhelp_text"],
        "redactions": ["links", "email addresses", "social handles"],
        "warning": "Automated redaction is incomplete. Review for PII and license terms before cloud upload.",
    }
    output.with_suffix(".manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw", type=Path, default=ROOT / "data/raw/twcs/twcs.csv")
    parser.add_argument("--golden", type=Path, default=ROOT / "golden/golden_evaluation.csv")
    parser.add_argument("--output", type=Path, default=ROOT / "data/processed/retrieval_pairs_safe.csv")
    parser.add_argument("--expected-sha256")
    args = parser.parse_args()
    print(json.dumps(build(args.raw, args.golden, args.output, args.expected_sha256), indent=2))
