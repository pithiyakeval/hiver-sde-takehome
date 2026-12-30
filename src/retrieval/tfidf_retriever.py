import pandas as pd
import numpy as np
import os
from hashlib import sha256
from pathlib import Path

from sklearn.feature_extraction.text import TfidfVectorizer


DATA_PATH = Path(__file__).resolve().parents[2] / "data/processed/retrieval_pairs_safe.csv"


class TfidfRetriever:
    def __init__(self, data_path=DATA_PATH):
        path = Path(os.getenv("RETRIEVAL_DATA_PATH", str(data_path)))
        if not path.is_file():
            raise FileNotFoundError(f"Retrieval corpus is missing: {path}")
        self.index_version = "tfidf-v1:" + sha256(path.read_bytes()).hexdigest()[:12]
        self.df = pd.read_csv(path)
        required = {"conversation_id", "customer_text", "amazonhelp_text"}
        missing = required - set(self.df.columns)
        if missing:
            raise ValueError(f"Retrieval corpus missing columns: {sorted(missing)}")
        self.df = self.df.dropna(subset=["customer_text", "amazonhelp_text"])
        self.df = self.df[(self.df["customer_text"].str.strip() != "") & (self.df["amazonhelp_text"].str.strip() != "")]
        if len(self.df) < 2:
            raise ValueError("Retrieval corpus needs at least two valid examples")

        self.vectorizer = TfidfVectorizer(
            lowercase=True,
            ngram_range=(1, 2),
            min_df=2,
            max_features=50000,
        )

        self.matrix = self.vectorizer.fit_transform(
            self.df["customer_text"]
        )

    def search(self, query, top_k=5):
        query_vector = self.vectorizer.transform([query])

        scores = np.clip((query_vector @ self.matrix.T).toarray().ravel(), 0.0, 1.0)

        if top_k < 1:
            raise ValueError("top_k must be positive")
        count = min(top_k, len(scores))
        candidates = np.argpartition(scores, -count)[-count:]
        top_indices = candidates[np.argsort(-scores[candidates], kind="stable")]

        results = self.df.iloc[top_indices].copy()
        results["similarity"] = scores[top_indices]

        return results[
            [
                "conversation_id",
                "customer_text",
                "amazonhelp_text",
                "similarity",
            ]
        ].reset_index(drop=True)
