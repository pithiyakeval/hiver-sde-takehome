"""Build and validate the versioned fictional retrieval fixture."""

import argparse
import csv
import hashlib
import io
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "demo" / "synthetic_cases.json"
OUTPUT = ROOT / "demo" / "synthetic_retrieval.csv"
MANIFEST = ROOT / "demo" / "synthetic_manifest.json"
FIELDS = ("conversation_id", "customer_text", "amazonhelp_text")


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def build() -> tuple[bytes, bytes]:
    # Git checks out JSON with platform-specific line endings on some machines.
    # Hash canonical LF bytes so the committed manifest verifies on Linux too.
    source = SOURCE.read_bytes().replace(b"\r\n", b"\n")
    payload = json.loads(source)
    if payload.get("version") != "2" or "fictional" not in payload.get("provenance", "").lower():
        raise ValueError("Synthetic provenance/version is missing")
    rows = payload.get("cases")
    if not isinstance(rows, list) or not rows:
        raise ValueError("Synthetic cases are missing")
    seen = set()
    for row in rows:
        if not isinstance(row, dict) or set(row) != set(FIELDS) | {"intent"}:
            raise ValueError("Synthetic case schema is invalid")
        if not isinstance(row["intent"], str) or not row["intent"] or len(row["intent"]) > 64:
            raise ValueError("Synthetic intent annotation is invalid")
        if not re.fullmatch(r"demo-\d{3}", row["conversation_id"]):
            raise ValueError("Synthetic case ID is invalid")
        if row["conversation_id"] in seen:
            raise ValueError("Duplicate synthetic case ID")
        seen.add(row["conversation_id"])
        for field in FIELDS[1:]:
            text = row[field]
            if not isinstance(text, str) or not text.strip() or len(text) > 500:
                raise ValueError(f"Invalid {field}")
            if re.search(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}|https?://|\b\d{8,}\b", text, re.I):
                raise ValueError(f"Potential identifier in {field}")
    rows = sorted(rows, key=lambda row: row["conversation_id"])
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=FIELDS, lineterminator="\n")
    writer.writeheader()
    writer.writerows([{field: row[field] for field in FIELDS} for row in rows])
    output = buffer.getvalue().encode("utf-8")
    manifest = {
        "kind": "synthetic_fictional_fixture",
        "version": payload["version"],
        "provenance": payload["provenance"],
        "source": "demo/synthetic_cases.json",
        "source_sha256": digest(source),
        "output": "demo/synthetic_retrieval.csv",
        "output_sha256": digest(output),
        "row_count": len(rows),
        "schema": list(FIELDS),
    }
    return output, (json.dumps(manifest, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true", help="Fail if checked-in corpus/manifest differ")
    args = parser.parse_args()
    corpus, manifest = build()
    if args.check:
        if OUTPUT.read_bytes() != corpus or MANIFEST.read_bytes() != manifest:
            raise SystemExit("Synthetic corpus or manifest is out of date")
        print("Synthetic corpus and manifest match their source")
    else:
        OUTPUT.write_bytes(corpus)
        MANIFEST.write_bytes(manifest)
        print(f"Wrote {OUTPUT} ({len(corpus)} bytes)")


if __name__ == "__main__":
    main()
