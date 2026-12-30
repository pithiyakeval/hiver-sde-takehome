from pathlib import Path

import pandas as pd

from scripts.build_retrieval_corpus import build, sha256


def test_corpus_build_is_deterministic_and_excludes_golden(tmp_path: Path):
    raw = tmp_path / "twcs.csv"
    golden = tmp_path / "golden.csv"
    output = tmp_path / "corpus.csv"
    pd.DataFrame([
        {"tweet_id": "1", "author_id": "customerA", "inbound": "True", "in_response_to_tweet_id": "", "text": "Where is my sample order @AmazonHelp?"},
        {"tweet_id": "2", "author_id": "AmazonHelp", "inbound": "False", "in_response_to_tweet_id": "1", "text": "Check your order page @customerA"},
        {"tweet_id": "3", "author_id": "customerB", "inbound": "True", "in_response_to_tweet_id": "", "text": "My test parcel is late"},
        {"tweet_id": "4", "author_id": "AmazonHelp", "inbound": "False", "in_response_to_tweet_id": "3", "text": "Please view tracking https://example.com/order"},
        {"tweet_id": "5", "author_id": "customerC", "inbound": "True", "in_response_to_tweet_id": "", "text": "How can I check a demo return?"},
        {"tweet_id": "6", "author_id": "AmazonHelp", "inbound": "False", "in_response_to_tweet_id": "5", "text": "Please review return options"},
    ]).to_csv(raw, index=False)
    pd.DataFrame({"customer_text": ["Where is my sample order @AmazonHelp?"]}).to_csv(golden, index=False)
    manifest = build(raw, golden, output)
    assert manifest["corpus_rows"] == 2
    assert manifest["golden_overlaps_removed"] == 1
    assert "[link]" in output.read_text(encoding="utf-8")
    first_hash = sha256(output)
    first_manifest = output.with_suffix(".manifest.json").read_bytes()
    build(raw, golden, output)
    assert sha256(output) == first_hash
    assert output.with_suffix(".manifest.json").read_bytes() == first_manifest
